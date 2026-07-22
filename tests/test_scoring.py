"""Strategy-specific score normalization, versions, and confidence tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from stock_screener.domain.observations import FreshnessStatus, MetricObservation
from stock_screener.domain.stocks import (
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
)
from stock_screener.scoring import score_record
from stock_screener.strategies import create_strategy_registry

NOW = datetime(2026, 7, 21, 20, tzinfo=UTC)


def _observation(
    metric_name: str,
    value: Decimal | int,
    *,
    stale: bool = False,
) -> MetricObservation:
    return MetricObservation(
        metric_name=metric_name,
        value=value,
        source_provider="synthetic",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.STALE if stale else FreshnessStatus.AVAILABLE,
    )


def _record(**market: MetricObservation) -> StockRecord:
    return StockRecord(
        identity=SecurityIdentity(
            instrument_id="synthetic:SCORE",
            symbol="SCORE",
            exchange="XNAS",
            security_type=SecurityType.COMMON_STOCK,
            country="US",
        ),
        market=MarketSnapshot.model_validate(market),
    )


@pytest.mark.parametrize(
    ("strategy_id", "score_name"),
    [
        ("rapid-movers", "Momentum Score"),
        ("volume-breakout", "Volume Score"),
        ("technical-breakout", "Breakout Score"),
        ("undervalued", "Value Score"),
        ("growth", "Growth Score"),
        ("quality", "Quality Score"),
    ],
)
def test_every_strategy_has_a_distinct_versioned_score(
    strategy_id: str,
    score_name: str,
) -> None:
    scoring = create_strategy_registry().get(strategy_id).scoring

    assert scoring.score_name == score_name
    assert scoring.score_version == "1.0.0"
    assert sum((factor.weight for factor in scoring.factors), Decimal("0")) == 1


def test_missing_components_reduce_confidence_without_renormalizing_score() -> None:
    configuration = create_strategy_registry().get("rapid").scoring
    record = _record(daily_change_pct=_observation("daily_change_pct", Decimal("0.30")))

    result = score_record(record, configuration, allow_stale=False)

    assert result.name == "Momentum Score"
    assert result.version == "1.0.0"
    assert result.score == Decimal("35.00")
    assert result.coverage == Decimal("0.3500")
    assert sum(item.weighted_points for item in result.contributions) == Decimal("35.00")
    assert sum(item.available for item in result.contributions) == 1


def test_scores_clamp_extreme_values_to_zero_through_one_hundred() -> None:
    configuration = create_strategy_registry().get("rapid").scoring
    record = _record(
        daily_change_pct=_observation("daily_change_pct", Decimal("1E+40")),
        relative_volume=_observation("relative_volume", Decimal("1E+40")),
        volume=_observation("volume", 10**40),
        dollar_volume=_observation("dollar_volume", Decimal("1E+40")),
    )

    result = score_record(record, configuration, allow_stale=False)

    assert result.score == Decimal("100.00")
    assert result.coverage == Decimal("1.0000")
    assert all(
        Decimal("0") <= item.normalized_value <= Decimal("1")
        for item in result.contributions
        if item.normalized_value is not None
    )


def test_stale_score_input_is_missing_unless_explicitly_allowed() -> None:
    configuration = create_strategy_registry().get("rapid").scoring
    record = _record(daily_change_pct=_observation("daily_change_pct", Decimal("0.30"), stale=True))

    disallowed = score_record(record, configuration, allow_stale=False)
    allowed = score_record(record, configuration, allow_stale=True)

    assert disallowed.score == Decimal("0.00")
    assert disallowed.coverage == 0
    assert allowed.score == Decimal("35.00")
    assert allowed.coverage == Decimal("0.3500")


def test_score_components_expose_weight_normalized_value_points_and_explanation() -> None:
    configuration = create_strategy_registry().get("rapid").scoring
    record = _record(daily_change_pct=_observation("daily_change_pct", Decimal("0.175")))

    result = score_record(record, configuration, allow_stale=False)
    component = result.contributions[0]

    assert component.factor_code == "DAILY_MOVE"
    assert component.metric_names == ("daily_change_pct",)
    assert component.weight == Decimal("0.35")
    assert component.normalized_value == Decimal("0.5000")
    assert component.weighted_points == Decimal("17.50")
    assert component.explanation
