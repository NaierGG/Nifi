"""Central Phase 11A display-formatting tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from stock_screener.domain.observations import FreshnessStatus, MetricObservation
from stock_screener.domain.preferences import NumberFormat
from stock_screener.filters.registry import create_metric_registry
from stock_screener.rendering.formatting import MetricDisplayFormatter

NOW = datetime(2026, 7, 23, 12, tzinfo=UTC)


@pytest.fixture
def formatter() -> MetricDisplayFormatter:
    return MetricDisplayFormatter(create_metric_registry())


@pytest.mark.parametrize(
    ("metric", "value", "expected"),
    [
        ("price", Decimal("4.21"), "$4.21"),
        ("daily_change_pct", Decimal("0.27"), "+27.0%"),
        ("daily_change_pct", Decimal("-0.035"), "-3.5%"),
        ("roe", Decimal("0.154"), "15.4%"),
        ("relative_volume", Decimal("8.5"), "8.5x"),
        ("trailing_pe", Decimal("8.2"), "8.2x"),
        ("market_cap", Decimal("620000000"), "$620.0M"),
        ("dollar_volume", Decimal("125800000"), "$125.8M"),
        ("volume", 12_400_000, "12.4M"),
        ("free_cash_flow", Decimal("-4200000"), "-$4.2M"),
    ],
)
def test_metric_specific_compact_formatting(
    formatter: MetricDisplayFormatter,
    metric: str,
    value: Decimal | int,
    expected: str,
) -> None:
    assert formatter.format_value(metric, value, NumberFormat.COMPACT) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1_000, "1.0K"),
        (1_000_000, "1.0M"),
        (1_000_000_000, "1.0B"),
        (1_000_000_000_000, "1.0T"),
    ],
)
def test_compact_boundaries_cover_k_m_b_t(
    formatter: MetricDisplayFormatter,
    value: int,
    expected: str,
) -> None:
    assert formatter.format_value("volume", value, NumberFormat.COMPACT) == expected


def test_full_number_mode_uses_grouping_without_abbreviation(
    formatter: MetricDisplayFormatter,
) -> None:
    assert (
        formatter.format_value(
            "market_cap",
            Decimal("620000000"),
            NumberFormat.FULL,
        )
        == "$620,000,000"
    )
    assert formatter.format_value("volume", 12_400_000, NumberFormat.FULL) == "12,400,000"


def test_missing_stale_and_nonfinite_values_are_explicit(
    formatter: MetricDisplayFormatter,
) -> None:
    stale = MetricObservation(
        metric_name="price",
        value=Decimal("4.21"),
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.STALE,
    )

    assert formatter.format_observation("price", None, NumberFormat.COMPACT) == "missing"
    assert formatter.format_observation("price", stale, NumberFormat.COMPACT) == "$4.21 (stale)"
    assert formatter.format_value("price", Decimal("NaN"), NumberFormat.COMPACT) == "invalid"
    assert formatter.format_value("price", Decimal("Infinity"), NumberFormat.COMPACT) == "invalid"


def test_formatting_does_not_mutate_canonical_value(
    formatter: MetricDisplayFormatter,
) -> None:
    canonical = Decimal("0.154321")

    assert formatter.format_value("roe", canonical, NumberFormat.COMPACT) == "15.43%"
    assert canonical == Decimal("0.154321")


def test_labels_and_operator_phrases_come_from_canonical_registry(
    formatter: MetricDisplayFormatter,
) -> None:
    definition = create_metric_registry().resolve("market_cap")

    assert formatter.label("marketcap") == definition.display_name
    assert "Market" in formatter.label("market_cap")
