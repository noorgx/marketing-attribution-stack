"""Pub/Sub and Firestore adapters against the official emulators. Skipped unless the emulator env vars
are set (CI starts both: see .github/workflows/ci.yml)."""

from __future__ import annotations

import os
import uuid

import pytest

from tests.factories import enriched

pytestmark = pytest.mark.integration


@pytest.mark.skipif(not os.environ.get("PUBSUB_EMULATOR_HOST"), reason="needs the Pub/Sub emulator")
def test_pubsub_publish_fan_out_and_dlq():
    from google.cloud import pubsub_v1

    from attrib.adapters.pubsub import PubSubQueue

    project = "attrib-test"
    topic, dlq = f"events-{uuid.uuid4().hex[:6]}", f"dlq-{uuid.uuid4().hex[:6]}"
    pub = pubsub_v1.PublisherClient()
    sub = pubsub_v1.SubscriberClient()
    pub.create_topic(name=pub.topic_path(project, topic))
    pub.create_topic(name=pub.topic_path(project, dlq))
    subs = {}
    for name in ("warehouse", "ga4"):
        path = sub.subscription_path(project, f"{topic}-{name}")
        sub.create_subscription(name=path, topic=pub.topic_path(project, topic))
        subs[name] = path
    dlq_sub = sub.subscription_path(project, f"{dlq}-all")
    sub.create_subscription(name=dlq_sub, topic=pub.topic_path(project, dlq))

    q = PubSubQueue(project, topic, dlq)
    q.publish([enriched(), enriched(event_id="evt-00000002")])
    q.dead_letter("meta", b"{}", "bad payload")

    for path in subs.values():
        resp = sub.pull(subscription=path, max_messages=10, timeout=10)
        got = sorted(m.message.attributes["event_id"] for m in resp.received_messages)
        assert got == ["evt-00000001", "evt-00000002"]
    dead = sub.pull(subscription=dlq_sub, max_messages=10, timeout=10).received_messages
    assert dead[0].message.attributes["destination"] == "meta"


@pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="needs the Firestore emulator")
def test_firestore_delivery_log():
    from datetime import timedelta

    from google.cloud import firestore

    from attrib.adapters.firestore_log import FirestoreDeliveryLog

    log = FirestoreDeliveryLog(
        firestore.Client(project="attrib-test"), collection=f"d-{uuid.uuid4().hex[:6]}", claim_ttl=timedelta(seconds=0)
    )
    assert log.claim("ga4", "e1") is True
    log.mark_sent("ga4", "e1")
    assert log.claim("ga4", "e1") is False  # sent stays sent
    assert log.claim("ga4", "e2") is True
    assert log.claim("ga4", "e2") is True  # claim TTL 0: a stale claim can be taken over
    log.release("ga4", "e2")
    held = FirestoreDeliveryLog(firestore.Client(project="attrib-test"), collection=log._col.id)
    assert held.claim("meta", "e3") is True
    assert held.claim("meta", "e3") is False  # live claim held by another worker
