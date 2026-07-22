"""Pure conservative predicate evaluation for normalized observations."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from enum import StrEnum

from stock_screener.domain.filters import FilterCondition, FilterOperator, MetricDataType
from stock_screener.domain.observations import FreshnessStatus, MetricObservation, MetricValue
from stock_screener.filters.registry import MetricDefinition


class PredicateResult(StrEnum):
    """Three-state result used by AND evaluation."""

    # This value is a filter outcome, not credential material.
    PASS = "pass"  # nosec B105
    FAIL = "fail"
    UNKNOWN = "unknown"


def evaluate_condition(
    condition: FilterCondition,
    observation: MetricObservation,
    definition: MetricDefinition,
) -> PredicateResult:
    """Evaluate a condition without treating invalid or missing values as zero."""

    if condition.metric_name != definition.canonical_name:
        raise ValueError("condition and metric definition do not match")
    if observation.metric_name != condition.metric_name:
        raise ValueError("condition and observation do not match")
    if not condition.enabled:
        return PredicateResult.PASS
    if observation.freshness_status is not FreshnessStatus.AVAILABLE:
        return PredicateResult.UNKNOWN
    value = observation.value
    if value is None or not _value_is_valid(value, definition):
        return PredicateResult.UNKNOWN
    return PredicateResult.PASS if _compare(value, condition) else PredicateResult.FAIL


def evaluate_all(results: Iterable[PredicateResult]) -> PredicateResult:
    """Combine predicate outcomes with the MVP's default AND logic."""

    saw_unknown = False
    for result in results:
        if result is PredicateResult.FAIL:
            return PredicateResult.FAIL
        if result is PredicateResult.UNKNOWN:
            saw_unknown = True
    return PredicateResult.UNKNOWN if saw_unknown else PredicateResult.PASS


def _value_is_valid(value: MetricValue, definition: MetricDefinition) -> bool:
    if definition.data_type is MetricDataType.TEXT:
        return isinstance(value, str)
    if definition.data_type is MetricDataType.BOOLEAN:
        return isinstance(value, bool)
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        return False
    decimal_value = Decimal(value)
    return definition.valid_range is None or definition.valid_range.contains(decimal_value)


def _compare(value: MetricValue, condition: FilterCondition) -> bool:
    operator = condition.operator
    operands = condition.operands
    if isinstance(value, str):
        target = operands[0]
        if not isinstance(target, str):
            return False
        equal = value.casefold() == target.casefold()
        return equal if operator is FilterOperator.EQUAL else not equal
    if isinstance(value, bool):
        target = operands[0]
        if not isinstance(target, bool):
            return False
        equal = value is target
        return equal if operator is FilterOperator.EQUAL else not equal

    actual = Decimal(value)
    numeric_operands = tuple(
        Decimal(item) for item in operands if not isinstance(item, (str, bool))
    )
    if len(numeric_operands) != len(operands):
        return False
    if operator is FilterOperator.LESS_THAN:
        return actual < numeric_operands[0]
    if operator is FilterOperator.LESS_THAN_OR_EQUAL:
        return actual <= numeric_operands[0]
    if operator is FilterOperator.GREATER_THAN:
        return actual > numeric_operands[0]
    if operator is FilterOperator.GREATER_THAN_OR_EQUAL:
        return actual >= numeric_operands[0]
    if operator is FilterOperator.EQUAL:
        return actual == numeric_operands[0]
    if operator is FilterOperator.NOT_EQUAL:
        return actual != numeric_operands[0]
    return numeric_operands[0] <= actual <= numeric_operands[1]
