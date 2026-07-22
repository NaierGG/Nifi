"""Typed, non-executable parser for normalized filter conditions."""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from stock_screener.domain.errors import (
    FilterGroupUnsupportedError,
    FilterOperatorError,
    FilterRangeError,
    FilterValueError,
)
from stock_screener.domain.filters import (
    FilterCondition,
    FilterOperator,
    MetricDataType,
    MetricUnit,
)
from stock_screener.domain.observations import MetricValue
from stock_screener.filters.registry import MetricDefinition, MetricRegistry

MAX_VALUE_TOKEN_LENGTH = 80
MAX_TEXT_VALUE_LENGTH = 240
NUMERIC_PATTERN = re.compile(
    r"^(?P<currency>\$)?"
    r"(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+))"
    r"(?P<suffix>[KMBT])?"
    r"(?P<percent>%)?$",
    re.IGNORECASE,
)
MULTIPLIERS = {
    "": Decimal("1"),
    "K": Decimal("1000"),
    "M": Decimal("1000000"),
    "B": Decimal("1000000000"),
    "T": Decimal("1000000000000"),
}


def parse_filter_condition(
    filter_id: str,
    tokens: Sequence[str],
    registry: MetricRegistry,
) -> FilterCondition:
    """Parse ``field operator operands`` into one canonical condition."""

    if any(token.casefold() in {"and", "or", "not"} for token in tokens) or (
        bool(tokens) and ("(" in tokens[0] or ")" in tokens[0])
    ):
        raise FilterGroupUnsupportedError
    if len(tokens) < 3:
        raise FilterValueError(
            "A filter needs a field, operator, and value.",
            "Example: /filter add price <= 5",
        )
    definition = registry.resolve(tokens[0])
    operator = _parse_operator(tokens[1])
    if operator not in definition.allowed_operators:
        allowed = ", ".join(item.value for item in definition.allowed_operators)
        raise FilterOperatorError(
            "That operator is not valid for this field.",
            f"Allowed operators for {definition.canonical_name}: {allowed}",
        )

    value_tokens = tuple(tokens[2:])
    expected = 2 if operator is FilterOperator.BETWEEN else 1
    if len(value_tokens) != expected:
        raise FilterValueError(
            f"{operator.value} requires exactly {expected} value(s).",
            f"Usage: {definition.canonical_name} {operator.value} "
            + ("<lower> <upper>" if expected == 2 else "<value>"),
        )

    operands = tuple(_parse_value(token, definition) for token in value_tokens)
    if operator is FilterOperator.BETWEEN:
        _validate_between_order(operands)

    warnings = _validate_ranges(operands, definition)
    return FilterCondition(
        id=filter_id,
        metric_name=definition.canonical_name,
        operator=operator,
        operands=operands,
        data_type=definition.data_type,
        unit=definition.unit,
        null_handling=definition.null_handling,
        validation_warnings=warnings,
    )


def _parse_operator(token: str) -> FilterOperator:
    normalized = token.strip().casefold()
    if normalized == "==":
        raise FilterOperatorError("Operator '==' is not supported.", "Use '=' for equality.")
    try:
        return FilterOperator(normalized)
    except ValueError as error:
        raise FilterOperatorError(
            "Unknown filter operator.",
            "Use <, <=, >, >=, =, !=, or between.",
        ) from error


def _parse_value(token: str, definition: MetricDefinition) -> MetricValue:
    if len(token) > MAX_TEXT_VALUE_LENGTH:
        raise FilterValueError("Filter values are too long.")
    if any(ord(character) < 32 for character in token):
        raise FilterValueError("Filter values cannot contain control characters.")
    if definition.data_type is MetricDataType.TEXT:
        if not token:
            raise FilterValueError("Text filter values cannot be empty.")
        return token
    if definition.data_type is MetricDataType.BOOLEAN:
        normalized = token.casefold()
        if normalized not in {"true", "false"}:
            raise FilterValueError("Boolean filter values must be true or false.")
        return normalized == "true"
    return _parse_numeric_value(token, definition)


def _parse_numeric_value(token: str, definition: MetricDefinition) -> Decimal | int:
    if len(token) > MAX_VALUE_TOKEN_LENGTH:
        raise FilterValueError("Numeric filter values are too long.")
    lowered = token.casefold().removeprefix("$")
    if lowered in {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity"}:
        raise FilterValueError("NaN and infinity are not valid filter values.")
    match = NUMERIC_PATTERN.fullmatch(token)
    if match is None:
        raise FilterValueError(
            "Invalid numeric value or unit.",
            "Use a finite number with optional $, %, K, M, B, or T.",
        )

    currency_marker = match.group("currency") is not None
    percent_marker = match.group("percent") is not None
    suffix = match.group("suffix").upper() if match.group("suffix") else ""
    currency_unit = definition.unit in {MetricUnit.CURRENCY, MetricUnit.CURRENCY_PER_SHARE}
    if currency_marker and not currency_unit:
        raise FilterValueError("The $ prefix is valid only for currency fields.")
    if percent_marker and definition.unit is not MetricUnit.RATIO:
        raise FilterValueError("The % suffix is valid only for percentage fields.")
    if suffix and definition.unit not in {
        MetricUnit.CURRENCY,
        MetricUnit.CURRENCY_PER_SHARE,
        MetricUnit.SHARES,
    }:
        raise FilterValueError("K, M, B, and T suffixes are not valid for this field.")

    try:
        value = Decimal(match.group("number")) * MULTIPLIERS[suffix]
    except (InvalidOperation, KeyError) as error:
        raise FilterValueError("Invalid numeric value.") from error
    if not value.is_finite() or value.adjusted() > 30:
        raise FilterValueError("Numeric filter values must be finite and reasonably bounded.")
    if definition.unit is MetricUnit.RATIO:
        value /= Decimal("100")
    if definition.data_type is MetricDataType.INTEGER:
        integral = value.to_integral_value()
        if value != integral:
            raise FilterValueError("This field requires a whole-number value.")
        return int(integral)
    return value


def _validate_between_order(operands: tuple[MetricValue, ...]) -> None:
    lower, upper = operands
    if isinstance(lower, (str, bool)) or isinstance(upper, (str, bool)):
        raise FilterRangeError("between is available only for numeric fields.")
    if lower >= upper:
        raise FilterRangeError(
            "between values must be in ascending order.",
            "Provide a lower value followed by a higher value.",
        )


def _validate_ranges(
    operands: tuple[MetricValue, ...],
    definition: MetricDefinition,
) -> tuple[str, ...]:
    warnings: list[str] = []
    for operand in operands:
        if isinstance(operand, (str, bool)):
            continue
        decimal_value = Decimal(operand)
        if definition.valid_range is not None and not definition.valid_range.contains(
            decimal_value
        ):
            raise FilterRangeError(
                "A filter value is outside the possible range for this field.",
                f"Valid range for {definition.canonical_name}: {definition.valid_range.describe()}",
            )
        if definition.recommended_range is not None and not definition.recommended_range.contains(
            decimal_value
        ):
            warnings.append(f"Outside recommended range {definition.recommended_range.describe()}")
    return tuple(dict.fromkeys(warnings))
