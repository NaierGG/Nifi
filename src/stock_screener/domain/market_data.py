"""Canonical provider acquisition results and financial source snapshots."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.limits import (
    MAX_HISTORY_BARS,
    MAX_PROVIDER_FETCH_SYMBOLS,
    MAX_RESULT_LIMIT,
)
from stock_screener.domain.observations import FinancialPeriod
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.domain.text import sanitize_untrusted_text


class FinancialStatementType(StrEnum):
    """Financial statement families exposed by provider adapters."""

    INCOME = "income"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"


class HistoryAdjustmentStatus(StrEnum):
    """Whether canonical OHLCV bars are safe for split-sensitive calculations."""

    SPLIT_ADJUSTED = "split_adjusted"
    UNADJUSTED = "unadjusted"
    UNKNOWN = "unknown"


class FinancialLineItem(BaseModel):
    """One canonical statement value; absent stays null rather than zero."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    item_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    value: Decimal | int | None

    @field_validator("value", mode="before")
    @classmethod
    def reject_float_and_nonfinite(cls, value: object) -> object:
        if isinstance(value, float):
            raise ValueError("statement values must use exact decimals or integers")
        if isinstance(value, Decimal) and not value.is_finite():
            raise ValueError("statement values must be finite")
        return value


class FinancialStatementSnapshot(BaseModel):
    """Minimized, normalized statement data with reporting provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    symbol: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
    statement_type: FinancialStatementType
    financial_period: FinancialPeriod
    line_items: tuple[FinancialLineItem, ...]
    observed_at: datetime

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("statement observation time must be timezone-aware")
        return value

    @model_validator(mode="after")
    def require_unique_items(self) -> Self:
        names = tuple(item.item_name for item in self.line_items)
        if len(names) != len(set(names)):
            raise ValueError("statement line item names must be unique")
        return self


class HistoricalPriceBar(BaseModel):
    """Split-adjusted daily OHLCV input with explicit session-date provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    adjusted_close: Decimal | None = None
    volume: int = Field(ge=0)

    @field_validator("open", "high", "low", "close", "adjusted_close", mode="before")
    @classmethod
    def reject_float_and_nonfinite(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, float):
            raise ValueError("historical prices must use exact decimals")
        if isinstance(value, Decimal) and not value.is_finite():
            raise ValueError("historical prices must be finite")
        return value

    @model_validator(mode="after")
    def validate_ohlc(self) -> Self:
        if min(self.open, self.high, self.low, self.close) < 0:
            raise ValueError("historical prices cannot be negative")
        if self.high < self.low:
            raise ValueError("historical high cannot be below low")
        return self


class HistoricalPriceSeries(BaseModel):
    """One symbol's ordered provider-independent daily history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    symbol: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    source_currency_text: str | None = Field(default=None, max_length=12)
    adjustment_status: HistoryAdjustmentStatus
    bars: tuple[HistoricalPriceBar, ...] = Field(max_length=MAX_HISTORY_BARS)
    observed_at: datetime

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("history observation time must be timezone-aware")
        return value

    @model_validator(mode="after")
    def require_unique_descending_dates(self) -> Self:
        if self.currency is not None and self.source_currency_text is not None:
            raise ValueError("use either normalized or nonstandard source currency")
        dates = tuple(bar.session_date for bar in self.bars)
        if len(dates) != len(set(dates)):
            raise ValueError("historical session dates must be unique")
        if dates != tuple(sorted(dates, reverse=True)):
            raise ValueError("historical bars must be newest first")
        return self


class ProviderFetchStatus(StrEnum):
    """Terminal state for a bounded provider acquisition."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    FAILED = "failed"


class ProviderDiagnosticCode(StrEnum):
    """Safe, provider-independent partial-result diagnostics."""

    CAPABILITY_UNAVAILABLE = "capability_unavailable"
    SYMBOL_NOT_FOUND = "symbol_not_found"
    MALFORMED_RESPONSE = "malformed_response"
    PROVIDER_FAILURE = "provider_failure"
    RATE_LIMITED = "rate_limited"
    CACHE_HIT = "cache_hit"
    UNIVERSE_LIMITATION = "universe_limitation"


class ProviderDiagnostic(BaseModel):
    """Sanitized diagnostic without endpoint, payload, URL, or credential data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    code: ProviderDiagnosticCode
    message: str = Field(min_length=1, max_length=240)
    symbol: str | None = Field(default=None, pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,31}$")
    capability: str | None = Field(default=None, max_length=80)

    @field_validator("message", "capability", mode="before")
    @classmethod
    def sanitize_display_text(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value


class ProviderFetchResult(BaseModel):
    """Canonical records plus independently preserved source data and failures."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    status: ProviderFetchStatus
    records: tuple[StockRecord, ...] = Field(default=(), max_length=MAX_PROVIDER_FETCH_SYMBOLS)
    statements: tuple[FinancialStatementSnapshot, ...] = Field(
        default=(), max_length=MAX_PROVIDER_FETCH_SYMBOLS * 5
    )
    histories: tuple[HistoricalPriceSeries, ...] = Field(
        default=(), max_length=MAX_PROVIDER_FETCH_SYMBOLS
    )
    diagnostics: tuple[ProviderDiagnostic, ...] = Field(
        default=(), max_length=MAX_PROVIDER_FETCH_SYMBOLS * 4
    )
    requested_symbols: tuple[str, ...] = Field(max_length=MAX_PROVIDER_FETCH_SYMBOLS)
    completed_symbols: tuple[str, ...] = Field(max_length=MAX_PROVIDER_FETCH_SYMBOLS)

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        if not set(self.completed_symbols).issubset(self.requested_symbols):
            raise ValueError("completed symbols must be requested")
        if self.status is ProviderFetchStatus.COMPLETE and set(self.completed_symbols) != set(
            self.requested_symbols
        ):
            raise ValueError("complete fetches must complete every requested symbol")
        if self.status is ProviderFetchStatus.FAILED and self.completed_symbols:
            raise ValueError("failed fetches cannot report completed symbols")
        return self


class ProviderUniversePage(BaseModel):
    """One bounded page of a potentially large listed-security universe."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    securities: tuple[SecurityIdentity, ...] = Field(max_length=MAX_RESULT_LIMIT)
    next_cursor: str | None = Field(default=None, max_length=32)
    is_complete: bool
    diagnostics: tuple[ProviderDiagnostic, ...] = ()

    @model_validator(mode="after")
    def validate_cursor(self) -> Self:
        if self.is_complete == (self.next_cursor is not None):
            raise ValueError("only incomplete universe pages may have a next cursor")
        return self
