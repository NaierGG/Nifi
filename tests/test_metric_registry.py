"""Authoritative metric registry tests."""

from __future__ import annotations

import pytest

from stock_screener.domain.errors import FieldQueryError, UnknownMetricError
from stock_screener.domain.filters import FilterOperator, NullHandling
from stock_screener.filters.registry import MetricCategory, create_metric_registry

EXPECTED_FIELDS = {
    "symbol",
    "exchange",
    "sector",
    "industry",
    "security_type",
    "country",
    "price",
    "market_cap",
    "volume",
    "average_volume",
    "relative_volume",
    "dollar_volume",
    "daily_change_pct",
    "distance_from_52w_high_pct",
    "distance_from_52w_low_pct",
    "trailing_pe",
    "forward_pe",
    "price_to_book",
    "price_to_sales",
    "ev_to_ebitda",
    "free_cash_flow_yield",
    "roe",
    "roa",
    "roic",
    "gross_margin",
    "operating_margin",
    "net_margin",
    "revenue_growth_yoy",
    "eps_growth_yoy",
    "free_cash_flow",
    "debt_to_equity",
    "current_ratio",
    "interest_coverage",
    "sma20",
    "sma50",
    "sma200",
    "rsi14",
    "atr14",
    "atr14_pct",
    "high_20d_breakout",
    "high_52w_breakout",
}


def test_registry_contains_exactly_all_required_mvp_fields() -> None:
    registry = create_metric_registry()

    assert len(registry.all()) == 41
    assert {definition.canonical_name for definition in registry.all()} == EXPECTED_FIELDS
    assert set(registry.categories()) == set(MetricCategory)


def test_every_definition_has_complete_filter_metadata() -> None:
    for definition in create_metric_registry().all():
        assert definition.display_name
        assert definition.allowed_operators
        assert definition.range_guidance
        assert definition.required_provider_capability
        assert definition.null_handling is NullHandling.EXCLUDE


def test_aliases_resolve_to_canonical_definitions() -> None:
    registry = create_metric_registry()

    assert registry.resolve("marketcap").canonical_name == "market_cap"
    assert registry.resolve("MARKET-CAP").canonical_name == "market_cap"
    assert registry.resolve("ticker").canonical_name == "symbol"


@pytest.mark.parametrize(
    ("misspelling", "expected"),
    [
        ("revenuee", "revenue_growth_yoy"),
        ("relative_volum", "relative_volume"),
        ("marketcp", "market_cap"),
    ],
)
def test_unknown_field_has_useful_canonical_correction(
    misspelling: str,
    expected: str,
) -> None:
    with pytest.raises(UnknownMetricError) as captured:
        create_metric_registry().resolve(misspelling)

    assert captured.value.suggestion == f"Did you mean {expected}?"
    assert misspelling not in str(captured.value)


def test_query_supports_category_alias_or_single_field() -> None:
    registry = create_metric_registry()

    valuation = registry.query("valuation")
    one = registry.query("pe")

    assert valuation
    assert {item.category for item in valuation} == {MetricCategory.VALUATION}
    assert one[0].canonical_name == "trailing_pe"
    assert registry.resolve("exchange").allowed_operators == (
        FilterOperator.EQUAL,
        FilterOperator.NOT_EQUAL,
    )


def test_unknown_category_or_field_suggests_registry_name() -> None:
    with pytest.raises(FieldQueryError) as captured:
        create_metric_registry().query("techncal")

    assert captured.value.suggestion == "Did you mean technical?"
