"""Ad spend rows: one per platform, account, campaign and day."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Platform(StrEnum):
    GOOGLE_ADS = "google_ads"
    META_ADS = "meta_ads"


class SpendRow(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    platform: Platform
    account_id: str = Field(min_length=1)
    campaign_id: str = Field(min_length=1)
    campaign_name: str
    date: date
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    cost: Decimal = Field(ge=0)
    impressions: int = Field(ge=0)
    clicks: int = Field(ge=0)
    platform_conversions: float = Field(ge=0)
    platform_conversion_value: float = Field(ge=0)


class SpendWindow(BaseModel):
    """The days to (re)load for one account. Platforms revise recent days, so loads replace a window."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    platform: Platform
    account_id: str
    start: date
    end: date
