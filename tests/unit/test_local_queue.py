import pytest

from attrib.adapters.local_queue import LocalQueue
from tests.factories import enriched


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def q(tmp_path):
    queue = LocalQueue(tmp_path / "q.db", ("warehouse", "ga4"), max_attempts=3, lease_seconds=30, backoff_base=10)
    queue._now = Clock()
    yield queue
    queue.close()


def test_publish_fans_out_to_every_subscription(q):
    q.publish([enriched(), enriched(event_id="evt-00000002")])
    assert q.depth("warehouse") == 2 and q.depth("ga4") == 2


def test_lease_hides_message_until_it_expires(q):
    q.publish([enriched()])
    assert len(q.pull("warehouse")) == 1
    assert q.pull("warehouse") == []
    q._now.t += 31
    assert len(q.pull("warehouse")) == 1


def test_ack_removes(q):
    q.publish([enriched()])
    (m,) = q.pull("ga4")
    q.ack(m.id)
    assert q.depth("ga4") == 0 and q.depth("warehouse") == 1


def test_nack_backs_off_then_dead_letters(q):
    q.publish([enriched()])
    (m,) = q.pull("ga4")
    assert q.nack(m, "boom") is False
    assert q.pull("ga4") == []  # backoff of 10-20 s
    q._now.t += 25
    (m,) = q.pull("ga4")
    assert m.attempts == 1
    assert q.nack(m, "boom") is False
    q._now.t += 45
    (m,) = q.pull("ga4")
    assert q.nack(m, "boom again") is True
    assert q.depth("ga4") == 0
    assert q.dead_letters("ga4") == [(1, "ga4", "boom again")]
    assert q.requeue_dead("ga4") == 1
    assert q.depth("ga4") == 1


def test_backoff_grows_and_caps(q):
    assert 10 <= q.backoff(1) <= 20
    assert 40 <= q.backoff(3) <= 80
    assert q.backoff(30) <= q.backoff_max


def test_delivery_claims(q):
    assert q.claim("ga4", "e1") is True
    assert q.claim("ga4", "e1") is False  # live claim held
    q.release("ga4", "e1")
    assert q.claim("ga4", "e1") is True
    q.mark_sent("ga4", "e1")
    q._now.t += 10_000
    assert q.claim("ga4", "e1") is False  # sent stays sent
    assert q.claim("meta", "e1") is True  # per destination


def test_stale_claim_can_be_taken_over(q):
    assert q.claim("ga4", "e2") is True
    q._now.t += q.claim_ttl + 1
    assert q.claim("ga4", "e2") is True
