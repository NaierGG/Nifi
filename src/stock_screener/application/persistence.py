"""Shared allow-list projections for presets and history."""

from __future__ import annotations

from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.persistence import StoredFilter


def store_filters(filters: tuple[FilterCondition, ...]) -> tuple[StoredFilter, ...]:
    """Project filters without their transient session IDs."""

    return tuple(
        StoredFilter(
            metric_name=item.metric_name,
            operator=item.operator,
            operands=item.operands,
            data_type=item.data_type,
            unit=item.unit,
            null_handling=item.null_handling,
            enabled=item.enabled,
            validation_warnings=item.validation_warnings,
        )
        for item in filters
    )


def restore_filters(
    filters: tuple[StoredFilter, ...], start_sequence: int
) -> tuple[tuple[FilterCondition, ...], int]:
    """Restore semantic filters while preserving monotonic session ID allocation."""

    sequence = start_sequence
    restored: list[FilterCondition] = []
    for item in filters:
        restored.append(
            FilterCondition(
                id=f"F{sequence}",
                metric_name=item.metric_name,
                operator=item.operator,
                operands=item.operands,
                data_type=item.data_type,
                unit=item.unit,
                null_handling=item.null_handling,
                enabled=item.enabled,
                validation_warnings=item.validation_warnings,
            )
        )
        sequence += 1
    return tuple(restored), sequence
