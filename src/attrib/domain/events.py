"""Event DTOs: what clients send to the collector and what goes on the queue."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

EVENT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
PARAM_NAME = EVENT_NAME
RESERVED_PREFIXES = ("_", "firebase_", "ga_", "google_", "gtag.")
MAX_EVENTS_PER_BATCH = 25  # same limit as the GA4 Measurement Protocol
MAX_PARAMS = 25
MAX_PARAM_VALUE = 100

ParamValue = str | int | float | bool
EventId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")]


class ConsentState(StrEnum):
    GRANTED = "granted"
    DENIED = "denied"


class Consent(BaseModel):
    """Google Consent Mode v2 signals. Missing means denied."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    analytics_storage: ConsentState = ConsentState.DENIED
    ad_storage: ConsentState = ConsentState.DENIED
    ad_user_data: ConsentState = ConsentState.DENIED
    ad_personalization: ConsentState = ConsentState.DENIED

    @property
    def analytics(self) -> bool:
        return self.analytics_storage is ConsentState.GRANTED

    @property
    def ads(self) -> bool:
        return self.ad_storage is ConsentState.GRANTED and self.ad_user_data is ConsentState.GRANTED


class UserData(BaseModel):
    """Raw identifiers. Hashed on arrival and never stored or queued in clear text."""

    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=32)


class Ecommerce(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(ge=0, le=10_000_000)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    transaction_id: str | None = Field(default=None, max_length=100)


class CollectEvent(BaseModel):
    """One event as sent by the browser tag or by server-side GTM."""

    model_config = ConfigDict(extra="forbid")

    event_id: EventId
    name: str
    client_id: str = Field(min_length=1, max_length=64)
    user_id: str | None = Field(default=None, max_length=256)
    session_id: int | None = Field(default=None, ge=0)
    timestamp_ms: int | None = Field(default=None, ge=0)
    page_location: str | None = Field(default=None, max_length=2048)
    page_referrer: str | None = Field(default=None, max_length=2048)
    page_title: str | None = Field(default=None, max_length=300)
    params: dict[str, ParamValue] = Field(default_factory=dict)
    consent: Consent = Field(default_factory=Consent)
    user_data: UserData | None = None
    ecommerce: Ecommerce | None = None
    fbc: str | None = Field(default=None, max_length=256)
    fbp: str | None = Field(default=None, max_length=256)
    # Only trusted server streams (server-side GTM) may pass the original client's IP and user agent.
    client_ip: str | None = Field(default=None, max_length=45)
    client_user_agent: str | None = Field(default=None, max_length=512)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not EVENT_NAME.match(v):
            raise ValueError("event name: letters, digits, underscore; starts with a letter; max 40")
        return v

    @field_validator("params")
    @classmethod
    def _params(cls, v: dict[str, ParamValue]) -> dict[str, ParamValue]:
        if len(v) > MAX_PARAMS:
            raise ValueError(f"at most {MAX_PARAMS} params")
        for key, value in v.items():
            if not PARAM_NAME.match(key) or key.startswith(RESERVED_PREFIXES):
                raise ValueError(f"invalid param name: {key}")
            if isinstance(value, str) and len(value) > MAX_PARAM_VALUE:
                raise ValueError(f"param {key} longer than {MAX_PARAM_VALUE}")
        return v


class HashedUserData(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    em: str | None = None
    ph: str | None = None
    external_id: str | None = None


class TrafficSource(BaseModel):
    """utm_* and click ids parsed from page_location on the server."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    campaign_id: str | None = None
    campaign: str | None = None
    source: str | None = None
    medium: str | None = None
    term: str | None = None
    content: str | None = None
    gclid: str | None = None
    dclid: str | None = None
    fbclid: str | None = None


class EnrichedEvent(BaseModel):
    """Queue message, schema v1. Contract: asyncapi.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    v: Literal[1] = 1
    event_id: str
    stream_id: str
    name: str
    client_id: str
    user_id: str | None
    session_id: int | None
    event_ts_us: int
    received_ts_us: int
    page_location: str | None
    page_referrer: str | None
    page_title: str | None
    params: dict[str, ParamValue]
    consent: Consent
    traffic: TrafficSource
    ecommerce: Ecommerce | None
    user_data: HashedUserData | None
    fbc: str | None
    fbp: str | None
    ip_truncated: str | None
    device_category: str | None
    browser: str | None
    # Full IP and user agent travel only when ad consent is granted (needed by Meta CAPI).
    ip: str | None
    user_agent: str | None
