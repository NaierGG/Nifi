"""Normalized identity, market, fundamental, technical, and stock models."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.observations import MetricObservation
from stock_screener.domain.text import sanitize_untrusted_text


class SecurityType(StrEnum):
    """Canonical MVP security classifications."""

    COMMON_STOCK = "common_stock"
    ADR = "adr"
    REIT = "reit"
    ETF = "etf"
    PREFERRED_STOCK = "preferred_stock"
    OTHER = "other"


class SecurityIdentity(BaseModel):
    """Provider-independent listing identity."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    instrument_id: str = Field(min_length=1, max_length=120)
    symbol: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
    exchange: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
    sector: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=160)
    security_type: SecurityType
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    name: str | None = Field(default=None, max_length=240)

    @field_validator("symbol", "exchange", "country", mode="before")
    @classmethod
    def normalize_uppercase(cls, value: object) -> object:
        """Normalize identifiers before pattern validation."""

        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("instrument_id", "sector", "industry", "name", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> object:
        """Remove accidental surrounding whitespace without inventing values."""

        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value


class ObservationGroup(BaseModel):
    """Base for groups whose field name must equal the canonical metric name."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    @model_validator(mode="after")
    def validate_metric_names(self) -> Self:
        for field_name in type(self).model_fields:
            observation = getattr(self, field_name)
            if observation is not None and observation.metric_name != field_name:
                raise ValueError(f"{field_name} must contain a {field_name} observation")
        return self


class MarketSnapshot(ObservationGroup):
    """Normalized price and liquidity observations."""

    price: MetricObservation | None = None
    market_cap: MetricObservation | None = None
    volume: MetricObservation | None = None
    average_volume: MetricObservation | None = None
    relative_volume: MetricObservation | None = None
    dollar_volume: MetricObservation | None = None
    daily_change_pct: MetricObservation | None = None
    distance_from_52w_high_pct: MetricObservation | None = None
    distance_from_52w_low_pct: MetricObservation | None = None


class FundamentalMetrics(ObservationGroup):
    """Normalized valuation, profitability, growth, and stability observations."""

    trailing_pe: MetricObservation | None = None
    forward_pe: MetricObservation | None = None
    price_to_book: MetricObservation | None = None
    price_to_sales: MetricObservation | None = None
    ev_to_ebitda: MetricObservation | None = None
    free_cash_flow_yield: MetricObservation | None = None
    roe: MetricObservation | None = None
    roa: MetricObservation | None = None
    roic: MetricObservation | None = None
    gross_margin: MetricObservation | None = None
    operating_margin: MetricObservation | None = None
    net_margin: MetricObservation | None = None
    revenue_growth_yoy: MetricObservation | None = None
    eps_growth_yoy: MetricObservation | None = None
    free_cash_flow: MetricObservation | None = None
    debt_to_equity: MetricObservation | None = None
    current_ratio: MetricObservation | None = None
    interest_coverage: MetricObservation | None = None


class TechnicalMetrics(ObservationGroup):
    """Normalized technical observations."""

    sma20: MetricObservation | None = None
    sma50: MetricObservation | None = None
    sma200: MetricObservation | None = None
    rsi14: MetricObservation | None = None
    atr14: MetricObservation | None = None
    atr14_pct: MetricObservation | None = None
    high_20d_breakout: MetricObservation | None = None
    high_52w_breakout: MetricObservation | None = None


class StockRecord(BaseModel):
    """One immutable normalized security snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    identity: SecurityIdentity
    market: MarketSnapshot = Field(default_factory=MarketSnapshot)
    fundamentals: FundamentalMetrics = Field(default_factory=FundamentalMetrics)
    technical: TechnicalMetrics = Field(default_factory=TechnicalMetrics)
