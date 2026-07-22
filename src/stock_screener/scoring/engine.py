"""Pure, exact-Decimal strategy scoring."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from stock_screener.domain.observations import FreshnessStatus, MetricObservation
from stock_screener.domain.screening import ScoreContribution
from stock_screener.domain.stocks import StockRecord
from stock_screener.domain.strategies import ScoreFactor, ScoreTransform, ScoringConfiguration
from stock_screener.screening.metrics import observation_for


@dataclass(frozen=True, slots=True)
class ScoreResult:
    """Calculated score, available-weight coverage, and factor audit."""

    name: str | None
    version: str | None
    score: Decimal | None
    coverage: Decimal
    contributions: tuple[ScoreContribution, ...]


def score_record(
    record: StockRecord,
    configuration: ScoringConfiguration,
    *,
    allow_stale: bool,
) -> ScoreResult:
    """Score one eligible record without renormalizing missing factor weights."""

    if not configuration.factors:
        return ScoreResult(
            name=None,
            version=None,
            score=None,
            coverage=Decimal("0"),
            contributions=(),
        )
    points = Decimal("0")
    coverage = Decimal("0")
    contributions: list[ScoreContribution] = []
    for factor in configuration.factors:
        normalized = _factor_value(record, factor, allow_stale=allow_stale)
        available = normalized is not None
        if normalized is not None:
            weighted = normalized * factor.weight * Decimal("100")
            coverage += factor.weight
            points += weighted
        else:
            weighted = Decimal("0")
        metric_names = (
            (factor.metric_name, factor.comparison_metric)
            if factor.comparison_metric is not None
            else (factor.metric_name,)
        )
        contributions.append(
            ScoreContribution(
                factor_code=factor.code,
                metric_names=metric_names,
                weight=factor.weight,
                normalized_value=(
                    normalized.quantize(Decimal("0.0001")) if normalized is not None else None
                ),
                weighted_points=weighted.quantize(Decimal("0.01")),
                available=available,
                explanation=factor.explanation,
            )
        )
    return ScoreResult(
        name=configuration.score_name,
        version=configuration.score_version,
        score=points.quantize(Decimal("0.01")),
        coverage=coverage.quantize(Decimal("0.0001")),
        contributions=tuple(contributions),
    )


def _factor_value(
    record: StockRecord,
    factor: ScoreFactor,
    *,
    allow_stale: bool,
) -> Decimal | None:
    primary = observation_for(record, factor.metric_name)
    primary_value = _usable_value(primary, allow_stale=allow_stale)
    if factor.transform is ScoreTransform.BOOLEAN_TRUE:
        return (
            Decimal("1")
            if primary_value is True
            else Decimal("0")
            if primary_value is False
            else None
        )
    if isinstance(primary_value, bool) or not isinstance(primary_value, (Decimal, int)):
        return None
    value = Decimal(primary_value)
    if factor.transform is ScoreTransform.RELATIVE_SPREAD:
        if factor.comparison_metric is None:
            return None
        compared = _usable_value(
            observation_for(record, factor.comparison_metric),
            allow_stale=allow_stale,
        )
        if isinstance(compared, bool) or not isinstance(compared, (Decimal, int)):
            return None
        benchmark = Decimal(compared)
        if benchmark <= 0:
            return None
        value = value / benchmark - Decimal("1")
    if factor.minimum is None or factor.maximum is None:
        return None
    if factor.transform is ScoreTransform.LINEAR_LOWER:
        raw = (factor.maximum - value) / (factor.maximum - factor.minimum)
    else:
        raw = (value - factor.minimum) / (factor.maximum - factor.minimum)
    return min(Decimal("1"), max(Decimal("0"), raw))


def _usable_value(
    observation: MetricObservation | None,
    *,
    allow_stale: bool,
) -> Decimal | int | str | bool | None:
    if observation is None or observation.value is None:
        return None
    if observation.freshness_status is FreshnessStatus.AVAILABLE:
        return observation.value
    if allow_stale and observation.freshness_status is FreshnessStatus.STALE:
        return observation.value
    return None
