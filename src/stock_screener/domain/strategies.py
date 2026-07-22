"""Provider-independent, versioned strategy definition models."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stock_screener.domain.filters import FilterOperator
from stock_screener.domain.observations import MetricValue
from stock_screener.domain.providers import ProviderFeature
from stock_screener.domain.warnings import RiskSeverity


class ScoreTransform(StrEnum):
    """Deterministic factor transforms supported by the MVP scorer."""

    LINEAR_HIGHER = "linear_higher"
    LINEAR_LOWER = "linear_lower"
    BOOLEAN_TRUE = "boolean_true"
    RELATIVE_SPREAD = "relative_spread"


class SortDirection(StrEnum):
    """Stable result sort directions."""

    ASCENDING = "asc"
    DESCENDING = "desc"


class StrategyFilter(BaseModel):
    """Normalized default predicate before a session-local filter ID is assigned."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    operator: FilterOperator
    operands: tuple[MetricValue, ...]


class ScoreFactor(BaseModel):
    """One weighted, bounded contribution to a 0..100 strategy score."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=80)
    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    weight: Decimal = Field(gt=0, le=1)
    transform: ScoreTransform
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    comparison_metric: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9_]*$",
    )
    explanation: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def validate_transform(self) -> Self:
        bounded = self.transform in {
            ScoreTransform.LINEAR_HIGHER,
            ScoreTransform.LINEAR_LOWER,
            ScoreTransform.RELATIVE_SPREAD,
        }
        if bounded and (
            self.minimum is None or self.maximum is None or self.minimum >= self.maximum
        ):
            raise ValueError("linear score factors require ordered minimum and maximum")
        if self.transform is ScoreTransform.RELATIVE_SPREAD:
            if self.comparison_metric is None:
                raise ValueError("relative-spread factors require a comparison metric")
        elif self.comparison_metric is not None:
            raise ValueError("only relative-spread factors use a comparison metric")
        if self.transform is ScoreTransform.BOOLEAN_TRUE and (
            self.minimum is not None or self.maximum is not None
        ):
            raise ValueError("boolean score factors do not use numeric bounds")
        return self


class ScoringConfiguration(BaseModel):
    """Versioned score factors and the coverage-warning threshold."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    score_name: str | None = Field(default=None, min_length=1, max_length=80)
    score_version: str | None = Field(default=None, pattern=r"^\d+\.\d+\.\d+$")
    factors: tuple[ScoreFactor, ...] = ()
    minimum_coverage: Decimal = Field(default=Decimal("0"), ge=0, le=1)

    @model_validator(mode="after")
    def validate_weights_and_codes(self) -> Self:
        codes = tuple(item.code for item in self.factors)
        if len(codes) != len(set(codes)):
            raise ValueError("score factor codes must be unique")
        total = sum((item.weight for item in self.factors), Decimal("0"))
        if self.factors and total != Decimal("1"):
            raise ValueError("scored strategy factor weights must total exactly 1")
        if self.factors and (self.score_name is None or self.score_version is None):
            raise ValueError("scored strategies require a score name and version")
        if not self.factors and (self.score_name is not None or self.score_version is not None):
            raise ValueError("unscored strategies cannot declare score metadata")
        if not self.factors and self.minimum_coverage != 0:
            raise ValueError("unscored strategies cannot require score coverage")
        return self


class StrategyWarningRule(BaseModel):
    """One deterministic warning predicate independent of eligibility and score."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=80)
    severity: RiskSeverity
    message: str = Field(min_length=1, max_length=500)
    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    operator: FilterOperator
    operands: tuple[MetricValue, ...]


class StrategySort(BaseModel):
    """One default result ordering key."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    direction: SortDirection


class StrategyDefinition(BaseModel):
    """Complete immutable product behavior for one strategy version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    strategy_id: str = Field(pattern=r"^[a-z][a-z0-9-]*$", max_length=80)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    display_name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    aliases: tuple[str, ...] = ()
    default_filters: tuple[StrategyFilter, ...] = ()
    required_capabilities: frozenset[ProviderFeature]
    default_sort: tuple[StrategySort, ...]
    default_result_columns: tuple[str, ...]
    scoring: ScoringConfiguration
    warning_rules: tuple[StrategyWarningRule, ...] = ()

    @model_validator(mode="after")
    def validate_definition(self) -> Self:
        aliases = tuple(item.casefold() for item in self.aliases)
        if len(aliases) != len(set(aliases)):
            raise ValueError("strategy aliases must be unique")
        if not self.default_sort:
            raise ValueError("strategies require a deterministic default sort")
        if not self.default_result_columns:
            raise ValueError("strategies require default result columns")
        warning_codes = tuple(item.code for item in self.warning_rules)
        if len(warning_codes) != len(set(warning_codes)):
            raise ValueError("strategy warning codes must be unique")
        return self

    @property
    def required_metric_names(self) -> frozenset[str]:
        """Return every canonical metric referenced by product behavior."""

        names = {item.metric_name for item in self.default_filters}
        for factor in self.scoring.factors:
            names.add(factor.metric_name)
            if factor.comparison_metric is not None:
                names.add(factor.comparison_metric)
        names.update(item.metric_name for item in self.warning_rules)
        names.update(
            item
            for item in self.default_result_columns
            if item not in {"rank", "score", "score_coverage", "symbol", "exchange", "name"}
        )
        return frozenset(names)
