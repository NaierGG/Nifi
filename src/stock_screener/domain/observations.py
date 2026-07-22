"""Canonical metric observation envelopes with explicit missingness."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.text import sanitize_untrusted_text

MetricValue = Decimal | int | str | bool


class FinancialPeriodKind(StrEnum):
    """Canonical reporting periods used by normalized fundamentals."""

    FY = "FY"
    Q1 = "Q1"
    Q2 = "Q2"
    Q3 = "Q3"
    Q4 = "Q4"
    TTM = "TTM"


class FinancialPeriod(BaseModel):
    """Provider-independent fiscal provenance without invented timezone data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: FinancialPeriodKind
    fiscal_year: int | None = Field(default=None, ge=1800, le=3000)
    period_end: date | None = None
    filing_date: date | None = None
    accepted_at: datetime | None = None
    source_timestamp_text: str | None = Field(default=None, max_length=64)
    reported_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    source_currency_text: str | None = Field(default=None, max_length=12)

    @field_validator("source_timestamp_text", "source_currency_text", mode="before")
    @classmethod
    def sanitize_source_text(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value

    @field_validator("accepted_at")
    @classmethod
    def require_accepted_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("accepted timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def preserve_one_source_timestamp(self) -> Self:
        if self.accepted_at is not None and self.source_timestamp_text is not None:
            raise ValueError("use either normalized or timezone-unspecified source timestamp")
        if self.reported_currency is not None and self.source_currency_text is not None:
            raise ValueError("use either normalized or nonstandard source currency")
        return self


class FreshnessStatus(StrEnum):
    """Availability and freshness of one normalized observation."""

    AVAILABLE = "AVAILABLE"
    MISSING = "MISSING"
    STALE = "STALE"
    ERROR = "ERROR"


class MissingDataReason(StrEnum):
    """Canonical reasons why an observation has no usable value."""

    NOT_PROVIDED = "NOT_PROVIDED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    INVALID_SOURCE_VALUE = "INVALID_SOURCE_VALUE"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    STALE_BEYOND_POLICY = "STALE_BEYOND_POLICY"
    PROVIDER_ERROR = "PROVIDER_ERROR"


class MetricObservation(BaseModel):
    """A normalized value plus provider provenance and missing-data state."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    value: MetricValue | None
    source_provider: str = Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")
    as_of: datetime | None
    observed_at: datetime
    freshness_status: FreshnessStatus
    missing_reason: MissingDataReason | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    source_currency_text: str | None = Field(default=None, max_length=12)
    financial_period: FinancialPeriod | None = None
    derivation_version: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._-]*$")

    @field_validator("source_currency_text", mode="before")
    @classmethod
    def sanitize_source_currency_text(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value

    @field_validator("value", mode="before")
    @classmethod
    def reject_floats_and_nonfinite_values(cls, value: object) -> object:
        """Require exact decimal input and reject NaN/infinity."""

        if isinstance(value, float):
            raise ValueError("floating-point metric values are not accepted; use Decimal")
        if isinstance(value, Decimal) and not value.is_finite():
            raise ValueError("metric values must be finite")
        if isinstance(value, str):
            return sanitize_untrusted_text(value)
        return value

    @field_validator("as_of", "observed_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        """Reject ambiguous local timestamps."""

        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("observation timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_status_invariants(self) -> Self:
        """Keep a real zero distinct from missing data."""

        has_value = self.value is not None
        usable_status = self.freshness_status in {
            FreshnessStatus.AVAILABLE,
            FreshnessStatus.STALE,
        }
        if usable_status and (not has_value or self.as_of is None):
            raise ValueError("available or stale observations require value and as_of")
        if not usable_status and has_value:
            raise ValueError("missing or error observations cannot contain a value")
        if usable_status and self.missing_reason is not None:
            raise ValueError("usable observations cannot contain a missing-data reason")
        if not usable_status and self.missing_reason is None:
            raise ValueError("missing or error observations require a missing-data reason")
        if self.currency is not None and self.source_currency_text is not None:
            raise ValueError("use either normalized or nonstandard source currency")
        return self
