"""Immutable active-filter state transitions."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.context import SessionState
from stock_screener.domain.errors import FilterLimitError, FilterNotFoundError
from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.limits import MAX_ACTIVE_FILTERS
from stock_screener.filters.parser import parse_filter_condition
from stock_screener.filters.registry import MetricRegistry


@dataclass(frozen=True, slots=True)
class FilterMutation:
    """State transition plus the affected condition/count."""

    state: SessionState
    condition: FilterCondition | None = None
    affected_count: int = 0


class FilterService:
    """Add, replace, remove, and reset session-local AND filters."""

    def __init__(self, registry: MetricRegistry) -> None:
        self._registry = registry

    def add(self, state: SessionState, tokens: tuple[str, ...]) -> FilterMutation:
        if len(state.active_filters) >= MAX_ACTIVE_FILTERS:
            raise FilterLimitError
        filter_id = f"F{state.next_filter_sequence}"
        condition = parse_filter_condition(filter_id, tokens, self._registry)
        changed = state.with_filters(
            (*state.active_filters, condition),
            next_filter_sequence=state.next_filter_sequence + 1,
        )
        return FilterMutation(state=changed, condition=condition, affected_count=1)

    def edit(
        self,
        state: SessionState,
        filter_id: str,
        tokens: tuple[str, ...],
    ) -> FilterMutation:
        normalized_id = filter_id.strip().upper()
        index = self._find_index(state, normalized_id)
        condition = parse_filter_condition(normalized_id, tokens, self._registry)
        filters = list(state.active_filters)
        filters[index] = condition
        return FilterMutation(
            state=state.with_filters(tuple(filters)),
            condition=condition,
            affected_count=1,
        )

    def remove(self, state: SessionState, filter_id: str) -> FilterMutation:
        index = self._find_index(state, filter_id.strip().upper())
        condition = state.active_filters[index]
        filters = state.active_filters[:index] + state.active_filters[index + 1 :]
        return FilterMutation(
            state=state.with_filters(filters),
            condition=condition,
            affected_count=1,
        )

    def reset(self, state: SessionState) -> FilterMutation:
        count = len(state.active_filters)
        return FilterMutation(state=state.with_filters(()), affected_count=count)

    @staticmethod
    def _find_index(state: SessionState, filter_id: str) -> int:
        for index, condition in enumerate(state.active_filters):
            if condition.id == filter_id:
                return index
        raise FilterNotFoundError
