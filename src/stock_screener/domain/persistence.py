"""Versioned, secret-free models for Phase 8 local persistence."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from stock_screener.domain.filters import (
    FilterOperator,
    MetricDataType,
    MetricUnit,
    NullHandling,
)
from stock_screener.domain.limits import MAX_ACTIVE_FILTERS, MAX_RESULT_LIMIT
from stock_screener.domain.market_data import FinancialStatementSnapshot, HistoricalPriceSeries
from stock_screener.domain.observations import MetricValue
from stock_screener.domain.providers import ProviderCapabilities
from stock_screener.domain.screening import MissingDataPolicy, ScreeningResult
from stock_screener.domain.stocks import SecurityIdentity
from stock_screener.domain.strategies import StrategySort


class ResultOrigin(StrEnum):
    """Whether the active result is fresh or a loaded immutable snapshot."""

    REFRESHED = "refreshed"
    HISTORICAL = "historical_snapshot"


class CacheCategory(StrEnum):
    """Provider-aware cache TTL categories exposed by `/cache`."""

    SECURITY_UNIVERSE = "security_universe"
    COMPANY_PROFILE = "company_profile"
    FINANCIAL_STATEMENTS = "financial_statements"
    RATIOS = "ratios"
    HISTORICAL_PRICES = "historical_prices"
    CURRENT_QUOTE = "current_quote"


class StoredFilter(BaseModel):
    """A filter projection without session-local IDs or provider data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    operator: FilterOperator
    operands: tuple[MetricValue, ...]
    data_type: MetricDataType
    unit: MetricUnit
    null_handling: NullHandling = NullHandling.EXCLUDE
    enabled: bool = True
    validation_warnings: tuple[str, ...] = ()


class PresetRecord(BaseModel):
    """Allow-listed preset schema; credentials and result data cannot enter it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(default=1, frozen=True)
    preset_id: UUID
    name: str = Field(min_length=1, max_length=64)
    created_at: datetime
    updated_at: datetime
    strategy_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")
    strategy_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    filters: tuple[StoredFilter, ...] = Field(max_length=MAX_ACTIVE_FILTERS)
    sort: tuple[StrategySort, ...]
    columns: tuple[str, ...]
    result_limit: int = Field(ge=1, le=MAX_RESULT_LIMIT)
    missing_data_policy: MissingDataPolicy
    allow_stale: bool = False
    universe_id: str | None = Field(default=None, max_length=120)

    @field_validator("created_at", "updated_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("preset timestamps must be timezone-aware")
        return value


class HistoryRecord(BaseModel):
    """Allow-listed run metadata plus one immutable canonical result snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(default=1, frozen=True)
    run_id: UUID
    execution_time_seconds: str = Field(pattern=r"^\d+(\.\d+)?$")
    strategy_id: str
    strategy_version: str
    filters: tuple[StoredFilter, ...] = Field(max_length=MAX_ACTIVE_FILTERS)
    provider_id: str
    capability_snapshot: ProviderCapabilities
    number_scanned: int = Field(ge=0)
    number_matched: int = Field(ge=0)
    data_timestamps: tuple[datetime, ...]
    result_snapshot: ScreeningResult

    @field_validator("data_timestamps")
    @classmethod
    def require_timestamp_timezones(cls, values: tuple[datetime, ...]) -> tuple[datetime, ...]:
        if any(value.tzinfo is None or value.utcoffset() is None for value in values):
            raise ValueError("history data timestamps must be timezone-aware")
        return values


class CacheCategoryStatus(BaseModel):
    """Safe aggregate cache status for one TTL category."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category: CacheCategory
    ttl_seconds: int = Field(ge=1)
    entries: int = Field(ge=0)
    expired_entries: int = Field(ge=0)


class CacheStatus(BaseModel):
    """Cache aggregates without keys, payloads, paths, or credentials."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_entries: int = Field(ge=0)
    expired_entries: int = Field(ge=0)
    providers: tuple[str, ...]
    categories: tuple[CacheCategoryStatus, ...]
    recovered_corruption: bool = False


class CachedUniverse(BaseModel):
    """Normalized cache payload for one provider universe snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    securities: tuple[SecurityIdentity, ...]


class CachedStatements(BaseModel):
    """Normalized cache payload for one symbol's statement set."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    statements: tuple[FinancialStatementSnapshot, ...]


class CachedHistory(BaseModel):
    """Normalized cache payload for one bounded historical series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    history: HistoricalPriceSeries
