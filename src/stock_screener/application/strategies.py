"""Immutable strategy selection and default-filter loading."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.context import SessionState
from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.providers import ProviderCapabilities
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.filters.registry import MetricRegistry
from stock_screener.screening import missing_capability_requirements
from stock_screener.strategies.registry import StrategyRegistry


@dataclass(frozen=True, slots=True)
class StrategySelection:
    """One strategy transition and whether defaults replaced filters."""

    state: SessionState
    definition: StrategyDefinition
    replaced_filter_count: int


class StrategyService:
    """Resolve strategies and assign stable session filter IDs to defaults."""

    def __init__(self, strategies: StrategyRegistry, metrics: MetricRegistry) -> None:
        self._strategies = strategies
        self._metrics = metrics

    def all(self) -> tuple[StrategyDefinition, ...]:
        return self._strategies.all()

    def get(self, name: str) -> StrategyDefinition:
        return self._strategies.get(name)

    @staticmethod
    def unavailable_requirements(
        definition: StrategyDefinition,
        capabilities: ProviderCapabilities,
    ) -> tuple[str, ...]:
        """Project default-screen gaps with the exact screening preflight rules."""

        return missing_capability_requirements(
            definition,
            capabilities,
            filter_metric_names=(condition.metric_name for condition in definition.default_filters),
        )

    @staticmethod
    def requires_confirmation(state: SessionState, definition: StrategyDefinition) -> bool:
        """Return whether selecting defaults would discard active user work."""

        return bool(state.active_filters and definition.default_filters)

    def load(self, state: SessionState, definition: StrategyDefinition) -> StrategySelection:
        """Load a strategy; Custom deliberately retains user-defined filters."""

        if not definition.default_filters:
            return StrategySelection(
                state=state.with_strategy(
                    definition.strategy_id,
                    definition.version,
                    filters=state.active_filters,
                    sort=definition.default_sort,
                    columns=definition.default_result_columns,
                ),
                definition=definition,
                replaced_filter_count=0,
            )
        filters: list[FilterCondition] = []
        sequence = state.next_filter_sequence
        for template in definition.default_filters:
            metric = self._metrics.resolve(template.metric_name)
            filters.append(
                FilterCondition(
                    id=f"F{sequence}",
                    metric_name=template.metric_name,
                    operator=template.operator,
                    operands=template.operands,
                    data_type=metric.data_type,
                    unit=metric.unit,
                    null_handling=metric.null_handling,
                )
            )
            sequence += 1
        previous = len(state.active_filters)
        return StrategySelection(
            state=state.with_strategy(
                definition.strategy_id,
                definition.version,
                filters=tuple(filters),
                sort=definition.default_sort,
                columns=definition.default_result_columns,
                next_filter_sequence=sequence,
            ),
            definition=definition,
            replaced_filter_count=previous,
        )
