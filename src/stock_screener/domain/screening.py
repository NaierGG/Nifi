"""Immutable screening request, audit, match, and result models."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from stock_screener.domain.filters import FilterCondition, FilterLogic
from stock_screener.domain.limits import MAX_ACTIVE_FILTERS, MAX_RESULT_LIMIT
from stock_screener.domain.observations import FreshnessStatus, MissingDataReason
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.domain.strategies import StrategySort
from stock_screener.domain.warnings import RiskWarning


class ScreeningStatus(StrEnum):
    """Lifecycle status for immutable result snapshots."""

    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class MissingDataPolicy(StrEnum):
    """Run-level behavior when an enabled filter cannot be evaluated."""

    EXCLUDE = "exclude"
    INCLUDE = "include"
    SHOW = "show"


class FilterEvaluationOutcome(StrEnum):
    """Auditable result of one condition for one candidate."""

    PASSED = "passed"
    FAILED = "failed"
    METRIC_UNAVAILABLE = "metric_unavailable"
    METRIC_STALE = "metric_stale"


class CandidateDisposition(StrEnum):
    """Final eligibility disposition independent of provider run status."""

    MATCHED = "matched"
    MATCHED_WITH_MISSING = "matched_with_missing"
    FAILED_FILTER = "failed_filter"
    EXCLUDED_MISSING = "excluded_missing"
    SHOWN_MISSING = "shown_missing"
    DATA_FAILED = "data_failed"


class FilterEvaluation(BaseModel):
    """One filter outcome retaining missing and stale provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    filter_id: str = Field(pattern=r"^F[1-9][0-9]*$")
    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    outcome: FilterEvaluationOutcome
    freshness_status: FreshnessStatus | None = None
    missing_reason: MissingDataReason | None = None
    used_stale_value: bool = False


class CandidateAudit(BaseModel):
    """Final candidate disposition, including non-matches and review rows."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    identity: SecurityIdentity
    disposition: CandidateDisposition
    evaluations: tuple[FilterEvaluation, ...] = ()


class ScoreContribution(BaseModel):
    """One deterministic score contribution with explicit availability."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    factor_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    metric_names: tuple[str, ...]
    weight: Decimal = Field(ge=0, le=1)
    normalized_value: Decimal | None = Field(default=None, ge=0, le=1)
    weighted_points: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    available: bool
    explanation: str = Field(min_length=1, max_length=240)


class FailedOptionalFilter(BaseModel):
    """A non-eligibility score criterion that had data but earned no component credit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=80)
    metric_names: tuple[str, ...]
    message: str = Field(min_length=1, max_length=240)


class MatchReason(BaseModel):
    """One stable, human-readable reason for a match's inclusion or rank."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=80)
    message: str = Field(min_length=1, max_length=300)
    metric_names: tuple[str, ...] = ()


class MetricSourceTimestamp(BaseModel):
    """Compact per-observation provenance exposed with every match."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    source_provider: str = Field(min_length=1, max_length=80)
    as_of: datetime | None
    observed_at: datetime
    freshness_status: FreshnessStatus
    derivation_version: str | None = None

    @field_validator("as_of", "observed_at")
    @classmethod
    def require_timestamp_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("source timestamps must be timezone-aware")
        return value


class ScreeningCounts(BaseModel):
    """Stable stage and disposition counts for one run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    universe: int = Field(ge=0)
    evaluated: int = Field(ge=0)
    matched: int = Field(ge=0)
    returned: int = Field(ge=0)
    failed_filter: int = Field(default=0, ge=0)
    excluded_missing: int = Field(default=0, ge=0)
    shown_missing: int = Field(default=0, ge=0)
    failed_data: int = Field(default=0, ge=0)


class PipelineStageCount(BaseModel):
    """Candidate count after one named screening stage."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stage: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    candidates: int = Field(ge=0)


class ScreeningRequest(BaseModel):
    """Validated, reproducible screening request snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: UUID
    requested_at: datetime
    strategy_id: str = Field(default="custom", min_length=1, max_length=80)
    strategy_version: str = Field(default="1.0.0", pattern=r"^\d+\.\d+\.\d+$")
    score_name: str | None = Field(default=None, min_length=1, max_length=80)
    score_version: str | None = Field(default=None, pattern=r"^\d+\.\d+\.\d+$")
    indicator_version: str = Field(default="local-indicators-v2", min_length=1, max_length=80)
    risk_warning_version: str = Field(default="risk-warnings-v1", min_length=1, max_length=80)
    provider_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{0,63}$")
    capability_version: str | None = Field(default=None, max_length=80)
    universe_id: str | None = Field(default=None, max_length=120)
    filters: tuple[FilterCondition, ...] = Field(default=(), max_length=MAX_ACTIVE_FILTERS)
    filter_logic: FilterLogic = FilterLogic.AND
    missing_data_policy: MissingDataPolicy = MissingDataPolicy.EXCLUDE
    allow_stale: bool = False
    refresh: bool = False
    sort: tuple[StrategySort, ...] = ()
    columns: tuple[str, ...] = ()
    limit: int = Field(default=100, ge=1, le=MAX_RESULT_LIMIT)
    run_budget_seconds: int = Field(default=300, ge=1, le=3600)

    @field_validator("requested_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("requested_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def require_unique_filter_ids(self) -> Self:
        ids = tuple(condition.id for condition in self.filters)
        if len(ids) != len(set(ids)):
            raise ValueError("screening request filter IDs must be unique")
        if (self.score_name is None) != (self.score_version is None):
            raise ValueError("score name and version must be supplied together")
        return self


class ScreeningMatch(BaseModel):
    """One ranked match with reasons and independent warnings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rank: int = Field(ge=1)
    stock: StockRecord
    score_name: str | None = Field(default=None, min_length=1, max_length=80)
    score_version: str | None = Field(default=None, pattern=r"^\d+\.\d+\.\d+$")
    score: Decimal | None = Field(default=None, ge=0, le=100)
    score_coverage: Decimal = Field(default=Decimal("0"), ge=0, le=1)
    matched_filter_ids: tuple[str, ...] = ()
    match_reasons: tuple[str, ...] = ()
    failed_optional_filters: tuple[FailedOptionalFilter, ...] = ()
    top_reasons: tuple[MatchReason, ...] = ()
    missing_metric_names: tuple[str, ...] = ()
    stale_metric_names: tuple[str, ...] = ()
    source_timestamps: tuple[MetricSourceTimestamp, ...] = ()
    filter_evaluations: tuple[FilterEvaluation, ...] = ()
    score_contributions: tuple[ScoreContribution, ...] = ()
    risk_warnings: tuple[RiskWarning, ...] = ()

    @field_validator("score", "score_coverage")
    @classmethod
    def require_finite_decimals(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and not value.is_finite():
            raise ValueError("scores must be finite")
        return value

    @model_validator(mode="after")
    def require_score_metadata(self) -> Self:
        has_metadata = self.score_name is not None or self.score_version is not None
        if self.score is not None and (self.score_name is None or self.score_version is None):
            raise ValueError("scored matches require score name and version")
        if self.score is None and has_metadata:
            raise ValueError("unscored matches cannot declare score metadata")
        return self


class ScreeningResult(BaseModel):
    """Immutable screening output with ranked matches and full candidate audit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: UUID
    request: ScreeningRequest
    status: ScreeningStatus
    completed_at: datetime
    matches: tuple[ScreeningMatch, ...] = ()
    candidate_audits: tuple[CandidateAudit, ...] = ()
    counts: ScreeningCounts = Field(
        default_factory=lambda: ScreeningCounts(
            universe=0,
            evaluated=0,
            matched=0,
            returned=0,
        )
    )
    stage_counts: tuple[PipelineStageCount, ...] = ()
    risk_warnings: tuple[RiskWarning, ...] = ()
    diagnostics: tuple[str, ...] = ()

    @field_validator("completed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("completed_at must be timezone-aware")
        return value

    @model_validator(mode="after")
    def validate_match_ranks(self) -> Self:
        ranks = tuple(match.rank for match in self.matches)
        if len(ranks) != len(set(ranks)):
            raise ValueError("screening result ranks must be unique")
        if ranks != tuple(sorted(ranks)):
            raise ValueError("screening result matches must be rank ordered")
        return self
