"""Central human-readable formatting for canonical metric values."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from stock_screener.domain.filters import FilterOperator, MetricUnit
from stock_screener.domain.observations import MetricObservation
from stock_screener.domain.preferences import NumberFormat
from stock_screener.filters.registry import MetricRegistry

_COMPACT_SCALES: tuple[tuple[Decimal, str], ...] = (
    (Decimal("1000000000000"), "T"),
    (Decimal("1000000000"), "B"),
    (Decimal("1000000"), "M"),
    (Decimal("1000"), "K"),
)

_OPERATOR_LABELS = {
    FilterOperator.LESS_THAN: "less than",
    FilterOperator.LESS_THAN_OR_EQUAL: "or lower",
    FilterOperator.GREATER_THAN: "greater than",
    FilterOperator.GREATER_THAN_OR_EQUAL: "or higher",
    FilterOperator.EQUAL: "equal to",
    FilterOperator.NOT_EQUAL: "not equal to",
    FilterOperator.BETWEEN: "between",
}


class MetricDisplayFormatter:
    """Format display-only values using authoritative metric units and labels."""

    def __init__(self, registry: MetricRegistry) -> None:
        self._registry = registry

    def label(self, metric_name: str) -> str:
        """Return the canonical human-readable metric label."""

        return self._registry.resolve(metric_name).display_name

    @staticmethod
    def operator_label(operator: FilterOperator) -> str:
        """Return a concise human-readable operator phrase."""

        return _OPERATOR_LABELS[operator]

    def format_observation(
        self,
        metric_name: str,
        observation: MetricObservation | None,
        mode: NumberFormat,
    ) -> str:
        """Format one observation while retaining missing/stale visibility."""

        if observation is None or observation.value is None:
            return "missing"
        rendered = self.format_value(metric_name, observation.value, mode)
        if observation.freshness_status.value == "STALE":
            return f"{rendered} (stale)"
        return rendered

    def format_value(
        self,
        metric_name: str,
        value: object,
        mode: NumberFormat,
    ) -> str:
        """Format a typed value without changing its canonical representation."""

        definition = self._registry.resolve(metric_name)
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return value
        try:
            number = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return "invalid"
        if not number.is_finite():
            return "invalid"

        if definition.unit is MetricUnit.RATIO:
            sign = "+" if metric_name == "daily_change_pct" and number > 0 else ""
            return f"{sign}{self._fixed(number * Decimal('100'), 2, 1)}%"
        if definition.unit is MetricUnit.MULTIPLE:
            return f"{self._fixed(number, 2, 1)}x"
        if definition.unit is MetricUnit.CURRENCY_PER_SHARE:
            return self._currency(number, compact=False, decimal_places=2)
        if definition.unit is MetricUnit.CURRENCY:
            return self._currency(number, compact=mode is NumberFormat.COMPACT)
        if definition.unit is MetricUnit.SHARES:
            return self._plain_number(number, compact=mode is NumberFormat.COMPACT)
        if definition.unit is MetricUnit.INDEX:
            return self._fixed(number, 2, 1)
        return self._plain_number(number, compact=mode is NumberFormat.COMPACT)

    def format_filter_operands(
        self,
        metric_name: str,
        operands: tuple[object, ...],
        mode: NumberFormat,
    ) -> str:
        """Format one or two canonical filter operands."""

        return " and ".join(self.format_value(metric_name, value, mode) for value in operands)

    @classmethod
    def format_score(cls, value: Decimal | None) -> str:
        """Format a 0..100 score without changing its stored precision."""

        return "n/a" if value is None else cls._fixed(value, 2, 1)

    @classmethod
    def format_coverage(cls, value: Decimal) -> str:
        """Format a canonical ratio as percentage coverage."""

        if not value.is_finite():
            return "invalid"
        return f"{cls._fixed(value * Decimal('100'), 1, 0)}%"

    @classmethod
    def _currency(
        cls,
        number: Decimal,
        *,
        compact: bool,
        decimal_places: int = 0,
    ) -> str:
        sign = "-" if number < 0 else ""
        absolute = abs(number)
        if compact:
            scaled = cls._compact(absolute)
            return f"{sign}${scaled}"
        rendered = cls._grouped(absolute, max_places=max(2, decimal_places))
        if decimal_places:
            rendered = cls._fixed_grouped(absolute, decimal_places)
        return f"{sign}${rendered}"

    @classmethod
    def _plain_number(cls, number: Decimal, *, compact: bool) -> str:
        sign = "-" if number < 0 else ""
        absolute = abs(number)
        if compact:
            return sign + cls._compact(absolute)
        return sign + cls._grouped(absolute, max_places=4)

    @classmethod
    def _compact(cls, absolute: Decimal) -> str:
        for scale, suffix in _COMPACT_SCALES:
            if absolute >= scale:
                return f"{cls._fixed(absolute / scale, 1, 1)}{suffix}"
        return cls._grouped(absolute, max_places=2)

    @staticmethod
    def _fixed(value: Decimal, max_places: int, min_places: int) -> str:
        rendered = f"{value:.{max_places}f}"
        whole, _, fraction = rendered.partition(".")
        fraction = fraction.rstrip("0")
        if len(fraction) < min_places:
            fraction += "0" * (min_places - len(fraction))
        return whole if not fraction else f"{whole}.{fraction}"

    @staticmethod
    def _grouped(value: Decimal, *, max_places: int) -> str:
        rendered = f"{value:,.{max_places}f}"
        return rendered.rstrip("0").rstrip(".")

    @staticmethod
    def _fixed_grouped(value: Decimal, decimal_places: int) -> str:
        return f"{value:,.{decimal_places}f}"
