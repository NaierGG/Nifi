"""Filter parser, normalization, validation, and conservative evaluation tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from stock_screener.domain.errors import (
    FilterGroupUnsupportedError,
    FilterOperatorError,
    FilterRangeError,
    FilterValueError,
    UnknownMetricError,
)
from stock_screener.domain.filters import FilterOperator, MetricDataType, MetricUnit
from stock_screener.domain.observations import (
    FreshnessStatus,
    MetricObservation,
    MissingDataReason,
)
from stock_screener.filters.evaluator import PredicateResult, evaluate_all, evaluate_condition
from stock_screener.filters.parser import parse_filter_condition
from stock_screener.filters.registry import MetricRegistry, create_metric_registry

NOW = datetime(2026, 7, 21, tzinfo=UTC)


@pytest.fixture
def registry() -> MetricRegistry:
    return create_metric_registry()


@pytest.mark.parametrize(
    ("tokens", "metric", "operator", "operands"),
    [
        (("price", "<=", "5"), "price", FilterOperator.LESS_THAN_OR_EQUAL, (Decimal("5"),)),
        (
            ("market_cap", ">=", "500M"),
            "market_cap",
            FilterOperator.GREATER_THAN_OR_EQUAL,
            (Decimal("500000000"),),
        ),
        (("roe", ">=", "15%"), "roe", FilterOperator.GREATER_THAN_OR_EQUAL, (Decimal("0.15"),)),
        (
            ("price", "between", "1", "10"),
            "price",
            FilterOperator.BETWEEN,
            (Decimal("1"), Decimal("10")),
        ),
        (("exchange", "=", "NASDAQ"), "exchange", FilterOperator.EQUAL, ("NASDAQ",)),
        (("sector", "!=", "Financials"), "sector", FilterOperator.NOT_EQUAL, ("Financials",)),
    ],
)
def test_required_filter_examples(
    registry: MetricRegistry,
    tokens: tuple[str, ...],
    metric: str,
    operator: FilterOperator,
    operands: tuple[Decimal | str, ...],
) -> None:
    condition = parse_filter_condition("F1", tokens, registry)

    assert condition.metric_name == metric
    assert condition.operator is operator
    assert condition.operands == operands


@pytest.mark.parametrize(
    ("field", "token", "expected"),
    [
        ("price", "$5", Decimal("5")),
        ("market_cap", "$1.25B", Decimal("1250000000")),
        ("volume", "250K", 250_000),
        ("dollar_volume", "2T", Decimal("2000000000000")),
        ("roe", "15", Decimal("0.15")),
        ("roe", "15%", Decimal("0.15")),
    ],
)
def test_supported_units_normalize_to_canonical_values(
    registry: MetricRegistry,
    field: str,
    token: str,
    expected: Decimal | int,
) -> None:
    condition = parse_filter_condition("F7", (field, ">=", token), registry)

    assert condition.operands == (expected,)


def test_type_and_unit_metadata_are_carried_into_condition(registry: MetricRegistry) -> None:
    numeric = parse_filter_condition("F1", ("price", ">", "1"), registry)
    boolean = parse_filter_condition("F2", ("high_20d_breakout", "=", "TrUe"), registry)

    assert numeric.data_type is MetricDataType.DECIMAL
    assert numeric.unit is MetricUnit.CURRENCY_PER_SHARE
    assert boolean.operands == (True,)
    assert boolean.unit is MetricUnit.BOOLEAN


@pytest.mark.parametrize(
    "tokens",
    [
        ("price", "between", "1"),
        ("price", "between", "1", "2", "3"),
        ("price", "between", "10", "1"),
        ("price", "between", "1", "1"),
    ],
)
def test_between_requires_exactly_two_ordered_values(
    registry: MetricRegistry,
    tokens: tuple[str, ...],
) -> None:
    with pytest.raises((FilterValueError, FilterRangeError)):
        parse_filter_condition("F1", tokens, registry)


@pytest.mark.parametrize("operator", ["<", "<=", ">", ">=", "between"])
def test_text_metrics_reject_numeric_operators(
    registry: MetricRegistry,
    operator: str,
) -> None:
    tokens = (
        ("exchange", operator, "A", "Z")
        if operator == "between"
        else ("exchange", operator, "NASDAQ")
    )
    with pytest.raises(FilterOperatorError, match="not valid"):
        parse_filter_condition("F1", tokens, registry)


@pytest.mark.parametrize("token", ["yes", "1", "TRUEE", "none"])
def test_boolean_fields_accept_only_true_or_false(registry: MetricRegistry, token: str) -> None:
    with pytest.raises(FilterValueError, match="true or false"):
        parse_filter_condition("F1", ("high_52w_breakout", "=", token), registry)


@pytest.mark.parametrize(
    "tokens",
    [
        ("price", ">", "5%"),
        ("roe", ">", "$15"),
        ("rsi14", ">", "5M"),
        ("price", ">", "5Q"),
        ("market_cap", ">", "500MM"),
        ("volume", ">", "1.5"),
    ],
)
def test_invalid_units_and_fractional_integer_are_rejected(
    registry: MetricRegistry,
    tokens: tuple[str, ...],
) -> None:
    with pytest.raises(FilterValueError):
        parse_filter_condition("F1", tokens, registry)


@pytest.mark.parametrize(
    "token",
    ["NaN", "-NaN", "inf", "+inf", "infinity", "1e999", "9" * 81],
)
def test_nonfinite_or_unreasonably_large_input_is_rejected(
    registry: MetricRegistry,
    token: str,
) -> None:
    with pytest.raises(FilterValueError):
        parse_filter_condition("F1", ("price", ">", token), registry)


@pytest.mark.parametrize(
    "tokens",
    [
        ("price", ">", "-1"),
        ("rsi14", ">", "101"),
        ("distance_from_52w_high_pct", ">", "1%"),
        ("trailing_pe", "<", "-5"),
    ],
)
def test_impossible_values_are_validation_errors(
    registry: MetricRegistry,
    tokens: tuple[str, ...],
) -> None:
    with pytest.raises(FilterRangeError, match="possible range"):
        parse_filter_condition("F1", tokens, registry)


def test_unusual_but_possible_value_produces_explicit_warning(registry: MetricRegistry) -> None:
    condition = parse_filter_condition("F1", ("price", ">", "1000001"), registry)

    assert condition.validation_warnings
    assert "Outside recommended range" in condition.validation_warnings[0]


@pytest.mark.parametrize("field", ["revenuee", "relative_volum"])
def test_misspelled_metrics_produce_corrections(registry: MetricRegistry, field: str) -> None:
    with pytest.raises(UnknownMetricError) as captured:
        parse_filter_condition("F1", (field, ">", "1"), registry)

    assert captured.value.suggestion is not None
    assert "Did you mean" in captured.value.suggestion


@pytest.mark.parametrize(
    "payload",
    ["__import__('os')", "$(whoami)", "1;Remove-Item", "1||calc.exe", "../../../secret"],
)
def test_hostile_numeric_payloads_are_never_dynamic_expressions(
    registry: MetricRegistry,
    payload: str,
) -> None:
    with pytest.raises(FilterValueError):
        parse_filter_condition("F1", ("price", ">", payload), registry)


def test_hostile_text_is_preserved_as_inert_text(registry: MetricRegistry) -> None:
    payload = "__import__('os').system('calc')"
    condition = parse_filter_condition("F1", ("sector", "=", payload), registry)

    assert condition.operands == (payload,)


@pytest.mark.parametrize(
    "tokens",
    [
        ("price", ">", "1", "AND", "volume", ">", "100"),
        ("price", ">", "1", "OR", "price", "<", "0"),
        ("NOT", "price", ">", "1"),
        ("(price", ">", "1)"),
    ],
)
def test_reserved_boolean_group_syntax_is_explicitly_rejected(
    registry: MetricRegistry,
    tokens: tuple[str, ...],
) -> None:
    with pytest.raises(FilterGroupUnsupportedError):
        parse_filter_condition("F1", tokens, registry)


def test_negative_pe_observation_cannot_pass_low_pe_condition(registry: MetricRegistry) -> None:
    condition = parse_filter_condition("F1", ("trailing_pe", "<", "10"), registry)
    negative = MetricObservation(
        metric_name="trailing_pe",
        value=Decimal("-2"),
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.AVAILABLE,
    )

    assert (
        evaluate_condition(condition, negative, registry.resolve("trailing_pe"))
        is PredicateResult.UNKNOWN
    )


def test_missing_and_stale_observations_are_unknown(registry: MetricRegistry) -> None:
    condition = parse_filter_condition("F1", ("price", ">", "1"), registry)
    missing = MetricObservation(
        metric_name="price",
        value=None,
        source_provider="demo",
        as_of=None,
        observed_at=NOW,
        freshness_status=FreshnessStatus.MISSING,
        missing_reason=MissingDataReason.NOT_PROVIDED,
    )
    stale = MetricObservation(
        metric_name="price",
        value=Decimal("5"),
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.STALE,
    )

    definition = registry.resolve("price")
    assert evaluate_condition(condition, missing, definition) is PredicateResult.UNKNOWN
    assert evaluate_condition(condition, stale, definition) is PredicateResult.UNKNOWN


@pytest.mark.parametrize(
    ("operator", "thresholds", "actual", "expected"),
    [
        ("<", ("5",), "4", PredicateResult.PASS),
        ("<=", ("5",), "5", PredicateResult.PASS),
        (">", ("5",), "4", PredicateResult.FAIL),
        (">=", ("5",), "5", PredicateResult.PASS),
        ("=", ("5",), "5", PredicateResult.PASS),
        ("!=", ("5",), "6", PredicateResult.PASS),
        ("between", ("1", "10"), "10", PredicateResult.PASS),
    ],
)
def test_every_numeric_operator_has_deterministic_evaluation(
    registry: MetricRegistry,
    operator: str,
    thresholds: tuple[str, ...],
    actual: str,
    expected: PredicateResult,
) -> None:
    condition = parse_filter_condition("F1", ("price", operator, *thresholds), registry)
    item = MetricObservation(
        metric_name="price",
        value=Decimal(actual),
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.AVAILABLE,
    )

    assert evaluate_condition(condition, item, registry.resolve("price")) is expected


def test_text_and_boolean_equality_are_typed_and_case_insensitive(
    registry: MetricRegistry,
) -> None:
    text_condition = parse_filter_condition("F1", ("exchange", "=", "nasdaq"), registry)
    boolean_condition = parse_filter_condition("F2", ("high_20d_breakout", "!=", "false"), registry)
    text = MetricObservation(
        metric_name="exchange",
        value="NASDAQ",
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.AVAILABLE,
    )
    boolean = MetricObservation(
        metric_name="high_20d_breakout",
        value=True,
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.AVAILABLE,
    )

    assert (
        evaluate_condition(text_condition, text, registry.resolve("exchange"))
        is PredicateResult.PASS
    )
    assert (
        evaluate_condition(
            boolean_condition,
            boolean,
            registry.resolve("high_20d_breakout"),
        )
        is PredicateResult.PASS
    )


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ((PredicateResult.PASS, PredicateResult.PASS), PredicateResult.PASS),
        ((PredicateResult.PASS, PredicateResult.UNKNOWN), PredicateResult.UNKNOWN),
        ((PredicateResult.UNKNOWN, PredicateResult.FAIL), PredicateResult.FAIL),
    ],
)
def test_default_combination_is_three_state_and(
    results: tuple[PredicateResult, ...],
    expected: PredicateResult,
) -> None:
    assert evaluate_all(results) is expected
