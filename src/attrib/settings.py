"""12-factor config. Every field reads ATTRIB_<NAME> from the environment."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split(v: object) -> object:
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    return v


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ATTRIB_", env_file=".env", extra="ignore")

    mode: Literal["local", "gcp"] = "local"
    data_dir: Path = Path("data")
    log_level: str = "INFO"
    otel_endpoint: str | None = None

    # Collector
    stream_keys: dict[str, str] = Field(default_factory=dict, description='{"<key>": "<stream_id>"}')
    server_streams: Annotated[list[str], NoDecode] = Field(default_factory=list)
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)
    trusted_proxy_hops: int = Field(default=1, ge=0, le=5)
    rate_limit_per_second: float = 20.0
    rate_limit_burst: int = 100
    max_body_bytes: int = 64 * 1024

    # GCP
    gcp_project: str | None = None
    pubsub_topic: str = "events"
    pubsub_dlq_topic: str = "events-dlq"
    bq_raw_dataset: str = "attrib_raw"
    bq_intermediate_dataset: str = "attrib_intermediate"
    bq_marts_dataset: str = "attrib_marts"

    # Destinations
    ga4_measurement_id: str | None = None
    ga4_api_secret: SecretStr | None = None
    meta_pixel_id: str | None = None
    meta_capi_token: SecretStr | None = None
    meta_test_event_code: str | None = None

    # Ad platforms
    ads_accounts: Annotated[list[str], NoDecode] = Field(
        default_factory=list, description="platform:account, e.g. google_ads:123-456-7890,meta_ads:act_42"
    )
    google_ads_developer_token: SecretStr | None = None
    google_ads_client_id: str | None = None
    google_ads_client_secret: SecretStr | None = None
    google_ads_refresh_token: SecretStr | None = None
    google_ads_login_customer_id: str | None = None
    meta_ads_token: SecretStr | None = None
    meta_conversion_action: str = "purchase"

    # Reports API
    report_api_keys: Annotated[list[SecretStr], NoDecode] = Field(default_factory=list)
    report_cache_ttl: float = 300.0

    # Pipeline
    dbt_project_dir: Path = Path("dbt")
    dbt_target: Literal["duckdb", "bigquery"] = "duckdb"

    _split_lists = field_validator(
        "server_streams", "allowed_origins", "ads_accounts", "report_api_keys", mode="before"
    )(_split)

    @field_validator("report_api_keys")
    @classmethod
    def _key_length(cls, v: list[SecretStr]) -> list[SecretStr]:
        if any(len(k.get_secret_value()) < 24 for k in v):
            raise ValueError("report API keys must be at least 24 characters")
        return v

    @property
    def lake_dir(self) -> Path:
        return self.data_dir / "lake"

    @property
    def queue_path(self) -> Path:
        return self.data_dir / "queue.db"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"
