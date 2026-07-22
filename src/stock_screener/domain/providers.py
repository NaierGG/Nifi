"""Provider-independent capabilities, usage, and validation models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.limits import (
    MAX_ACTIVE_FILTERS,
    MAX_PROVIDER_FETCH_SYMBOLS,
    MAX_RESULT_LIMIT,
)
from stock_screener.domain.text import sanitize_untrusted_text


class ProviderFeature(StrEnum):
    """Broad read-only provider capabilities exposed to users."""

    SECURITY_UNIVERSE = "security_universe"
    QUOTE_DATA = "quote_data"
    COMPANY_PROFILES = "company_profiles"
    FUNDAMENTAL_RATIOS = "fundamental_ratios"
    FINANCIAL_STATEMENTS = "financial_statements"
    HISTORICAL_PRICES = "historical_prices"
    TECHNICAL_INPUT_DATA = "technical_input_data"
    USAGE_RATE_LIMITS = "usage_rate_limits"


class ProviderDescriptor(BaseModel):
    """Stable provider registration metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    display_name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=300)
    requires_api_key: bool
    is_demo: bool = False

    @field_validator("display_name", "description", mode="before")
    @classmethod
    def sanitize_display_text(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value


class CapabilityLimitationReason(StrEnum):
    """Why an advertised provider capability is unavailable or uncertain."""

    CREDENTIAL_REQUIRED = "credential_required"
    SUBSCRIPTION = "subscription"
    NOT_EXPOSED = "not_exposed"
    UNVERIFIED = "unverified"


class ProviderCapabilityLimitation(BaseModel):
    """Safe capability gap metadata without upstream response details."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    feature: ProviderFeature
    reason: CapabilityLimitationReason
    metrics: tuple[str, ...] = ()
    message: str = Field(min_length=1, max_length=240)

    @field_validator("message", mode="before")
    @classmethod
    def sanitize_message(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value


class ProviderCapabilities(BaseModel):
    """Frozen canonical capability report for one provider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    capability_version: str = Field(min_length=1, max_length=40)
    features: frozenset[ProviderFeature]
    supported_metrics: frozenset[str]
    universes: tuple[str, ...] = Field(max_length=100)
    maximum_history_years: int | None = Field(default=None, ge=1)
    reports_usage: bool = False
    limitations: tuple[ProviderCapabilityLimitation, ...] = ()

    @field_validator("supported_metrics")
    @classmethod
    def validate_metric_names(cls, values: frozenset[str]) -> frozenset[str]:
        for value in values:
            if not value or not value.replace("_", "a").isalnum() or not value[0].isalpha():
                raise ValueError("supported metrics must use canonical snake_case names")
        return values

    @field_validator("capability_version", mode="before")
    @classmethod
    def sanitize_capability_version(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value

    @field_validator("universes", mode="before")
    @classmethod
    def sanitize_universes(cls, value: object) -> object:
        if isinstance(value, (tuple, list)):
            return tuple(
                sanitize_untrusted_text(item).strip() if isinstance(item, str) else item
                for item in value
            )
        return value

    @model_validator(mode="after")
    def validate_usage_feature(self) -> Self:
        has_usage = ProviderFeature.USAGE_RATE_LIMITS in self.features
        if self.reports_usage != has_usage:
            raise ValueError("reports_usage must agree with the usage capability")
        return self

    def supports_metric(self, metric_name: str) -> bool:
        """Return whether the canonical metric is declared available."""

        return metric_name in self.supported_metrics


class ProviderUniverseRequest(BaseModel):
    """Bounded universe-page request with optional provider-safe prefilters."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    universe_id: str | None = Field(default=None, max_length=120)
    cursor: str | None = Field(default=None, max_length=32)
    filters: tuple[FilterCondition, ...] = Field(default=(), max_length=MAX_ACTIVE_FILTERS)
    limit: int = Field(default=1_000, ge=1, le=MAX_RESULT_LIMIT)
    refresh: bool = False


class ProviderFetchRequest(BaseModel):
    """Bounded canonical acquisition request used by all provider adapters."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    symbols: tuple[str, ...] = Field(min_length=1, max_length=MAX_PROVIDER_FETCH_SYMBOLS)
    required_metrics: frozenset[str] = frozenset()
    include_statements: bool = False
    include_history: bool = False
    history_from: datetime | None = None
    history_to: datetime | None = None
    refresh: bool = False

    @field_validator("symbols")
    @classmethod
    def validate_symbols(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(value.strip().upper() for value in values)
        if len(normalized) != len(set(normalized)):
            raise ValueError("provider fetch symbols must be unique")
        for value in normalized:
            if (
                not value
                or len(value) > 32
                or not all(character.isalnum() or character in ".-" for character in value)
            ):
                raise ValueError("provider fetch symbols are invalid")
        return normalized

    @field_validator("history_from", "history_to")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("history request timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_history_range(self) -> Self:
        if not self.include_history and (
            self.history_from is not None or self.history_to is not None
        ):
            raise ValueError("history bounds require include_history")
        if self.include_history and (self.history_from is None or self.history_to is None):
            raise ValueError("bounded history requests require both start and end timestamps")
        if (
            self.history_from is not None
            and self.history_to is not None
            and self.history_from > self.history_to
        ):
            raise ValueError("history start must not follow history end")
        return self


class CredentialValidationState(StrEnum):
    """Sanitized result of provider-side credential validation."""

    VALID = "valid"
    REJECTED = "rejected"
    UNVERIFIED = "unverified"
    NOT_REQUIRED = "not-required"


class CredentialValidation(BaseModel):
    """Credential validation result with no secret or upstream payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    state: CredentialValidationState
    message: str = Field(min_length=1, max_length=240)

    @field_validator("message", mode="before")
    @classmethod
    def sanitize_message(cls, value: object) -> object:
        return sanitize_untrusted_text(value).strip() if isinstance(value, str) else value


class ProviderUsageSource(StrEnum):
    """Confidence/source label for usage information."""

    PROVIDER = "provider"
    ESTIMATED = "estimated"
    DEMO = "demo"
    UNAVAILABLE = "unavailable"


class ProviderUsage(BaseModel):
    """Provider quota report with explicit unavailable values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    limit: int | None = Field(default=None, ge=0)
    remaining: int | None = Field(default=None, ge=0)
    reset_at: datetime | None = None
    retrieved_at: datetime
    source: ProviderUsageSource

    @field_validator("reset_at", "retrieved_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("provider usage timestamps must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_remaining(self) -> Self:
        if self.limit is not None and self.remaining is not None and self.remaining > self.limit:
            raise ValueError("remaining usage cannot exceed the limit")
        return self


class CapabilityAssessment(BaseModel):
    """Preflight result for canonical metric requirements."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    required_metrics: tuple[str, ...]
    unavailable_metrics: tuple[str, ...]

    @property
    def is_compatible(self) -> bool:
        return not self.unavailable_metrics
