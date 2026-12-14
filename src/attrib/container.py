"""Builds the object graph for a mode (local or gcp). The only place that picks adapters."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import httpx

from attrib.adapters.duckdb_marts import DuckDbMarts
from attrib.adapters.lake import Lake
from attrib.adapters.local_queue import LocalQueue
from attrib.app.deliver import BatchHandler, Handler, destination_handler, warehouse_batch_handler, warehouse_handler
from attrib.app.spend import Account, LoadReport, ingest_spend
from attrib.domain.enrich import Stream
from attrib.domain.markov import ChannelEffect, PathCount
from attrib.domain.spend import Platform
from attrib.ports import (
    AttributionStore,
    DeadLetterSink,
    DeliveryLog,
    Destination,
    EventQueue,
    EventSink,
    ReportReader,
    SpendSource,
    SpendStore,
)
from attrib.settings import Settings

SUBSCRIPTIONS = ("warehouse", "ga4", "meta")


def http_client(timeout: float = 10.0) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=5.0), limits=httpx.Limits(max_connections=50))


def streams(settings: Settings) -> dict[str, Stream]:
    server = set(settings.server_streams)
    return {key: Stream(stream_id=sid, server=sid in server) for key, sid in settings.stream_keys.items()}


def accounts(settings: Settings) -> list[Account]:
    out = []
    for item in settings.ads_accounts:
        platform, _, account = item.partition(":")
        out.append(Account(Platform(platform), account))
    return out


class LocalAttributionStore:
    """Reads journeys from the dbt DuckDB file, writes Markov output to the lake."""

    def __init__(self, marts: DuckDbMarts, lake: Lake) -> None:
        self._marts = marts
        self._lake = lake

    def journey_paths(self) -> list[PathCount]:
        return self._marts.journey_paths()

    def write_markov(self, effects: Sequence[ChannelEffect], conversion_probability: float, journeys: int) -> None:
        self._lake.write_markov(effects, conversion_probability, journeys)


@dataclass
class Wiring:
    queue: EventQueue
    dlq: DeadLetterSink
    deliveries: DeliveryLog
    sink: EventSink
    spend_store: SpendStore
    attribution: AttributionStore
    reports: ReportReader
    local_queue: LocalQueue | None = None
    lake: Lake | None = None


def wire(settings: Settings) -> Wiring:
    if settings.mode == "local":
        lake = Lake(settings.lake_dir)
        lake.ensure_layout()
        q = LocalQueue(settings.queue_path, SUBSCRIPTIONS)
        marts = DuckDbMarts(settings.duckdb_path)
        return Wiring(q, q, q, lake, lake, LocalAttributionStore(marts, lake), marts, local_queue=q, lake=lake)

    from google.cloud import bigquery, firestore

    from attrib.adapters.bigquery_wh import BigQueryWarehouse
    from attrib.adapters.firestore_log import FirestoreDeliveryLog
    from attrib.adapters.pubsub import PubSubQueue

    if not settings.gcp_project:
        raise ValueError("ATTRIB_GCP_PROJECT is required in gcp mode")
    pubsub = PubSubQueue(settings.gcp_project, settings.pubsub_topic, settings.pubsub_dlq_topic)
    wh = BigQueryWarehouse(
        bigquery.Client(project=settings.gcp_project),
        settings.bq_raw_dataset,
        settings.bq_marts_dataset,
        settings.bq_intermediate_dataset,
    )
    log = FirestoreDeliveryLog(firestore.Client(project=settings.gcp_project))
    return Wiring(pubsub, pubsub, log, wh, wh, wh, wh)


def destinations(settings: Settings, client: httpx.Client) -> list[Destination]:
    from attrib.adapters.ga4_mp import Ga4Destination
    from attrib.adapters.meta_capi import MetaCapiDestination

    out: list[Destination] = []
    if settings.ga4_measurement_id and settings.ga4_api_secret:
        out.append(Ga4Destination(client, settings.ga4_measurement_id, settings.ga4_api_secret.get_secret_value()))
    if settings.meta_pixel_id and settings.meta_capi_token:
        out.append(
            MetaCapiDestination(
                client,
                settings.meta_pixel_id,
                settings.meta_capi_token.get_secret_value(),
                settings.meta_test_event_code,
            )
        )
    return out


class _NotConfigured:
    """Destination without credentials: acks everything so its subscription does not pile up."""

    def __init__(self, name: str) -> None:
        self.name = name

    def wants(self, event: object) -> bool:
        return False

    def send(self, event: object) -> None:  # pragma: no cover - never called
        raise AssertionError


def handlers(settings: Settings, w: Wiring, client: httpx.Client) -> tuple[dict[str, Handler], dict[str, BatchHandler]]:
    dests: dict[str, Destination] = {d.name: d for d in destinations(settings, client)}
    single: dict[str, Handler] = {"warehouse": warehouse_handler(w.sink, w.dlq)}
    for name in ("ga4", "meta"):
        single[name] = destination_handler(dests.get(name) or _NotConfigured(name), w.deliveries, w.dlq)
    return single, {"warehouse": warehouse_batch_handler(w.sink, w.dlq)}


def spend_sources(settings: Settings, client: httpx.Client) -> dict[Platform, SpendSource]:
    from attrib.adapters.google_ads import GoogleAdsSpend, OAuthToken
    from attrib.adapters.meta_ads import MetaAdsSpend

    out: dict[Platform, SpendSource] = {}
    if (
        settings.google_ads_developer_token
        and settings.google_ads_client_id
        and settings.google_ads_client_secret
        and settings.google_ads_refresh_token
    ):
        token = OAuthToken(
            client,
            settings.google_ads_client_id,
            settings.google_ads_client_secret.get_secret_value(),
            settings.google_ads_refresh_token.get_secret_value(),
        )
        out[Platform.GOOGLE_ADS] = GoogleAdsSpend(
            client, token, settings.google_ads_developer_token.get_secret_value(), settings.google_ads_login_customer_id
        )
    if settings.meta_ads_token:
        out[Platform.META_ADS] = MetaAdsSpend(
            client, settings.meta_ads_token.get_secret_value(), settings.meta_conversion_action
        )
    return out


def ingest(
    settings: Settings, w: Wiring, client: httpx.Client, start: date | None = None, end: date | None = None
) -> list[LoadReport]:
    return ingest_spend(spend_sources(settings, client), w.spend_store, accounts(settings), date.today(), start, end)
