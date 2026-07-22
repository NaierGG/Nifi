"""Preset save, inspect, load, and delete use cases."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from stock_screener.application.context import SessionState
from stock_screener.application.persistence import restore_filters, store_filters
from stock_screener.application.ports import PresetRepository
from stock_screener.domain.errors import PresetNotFoundError, StrategyNotSelectedError
from stock_screener.domain.persistence import PresetRecord
from stock_screener.filters.registry import MetricRegistry
from stock_screener.strategies.registry import StrategyRegistry
from stock_screener.utilities.clock import Clock
from stock_screener.utilities.names import validate_safe_name


@dataclass(frozen=True, slots=True)
class PresetSave:
    """One saved preset and whether an existing name was updated."""

    preset: PresetRecord
    replaced: bool


class PresetService:
    """Persist only explicit, non-secret run configuration."""

    def __init__(
        self,
        repository: PresetRepository,
        strategies: StrategyRegistry,
        metrics: MetricRegistry,
        clock: Clock,
        *,
        uuid_factory: Callable[[], UUID] = uuid4,
    ) -> None:
        self._repository = repository
        self._strategies = strategies
        self._metrics = metrics
        self._clock = clock
        self._uuid_factory = uuid_factory

    def list(self) -> tuple[PresetRecord, ...]:
        return self._repository.list_presets()

    def get(self, name: str) -> PresetRecord:
        safe_name = validate_safe_name(name, kind="preset")
        preset = self._repository.get_preset(safe_name)
        if preset is None:
            raise PresetNotFoundError
        return preset

    def save(self, state: SessionState, name: str) -> PresetSave:
        safe_name = validate_safe_name(name, kind="preset")
        if state.active_strategy_id is None or state.active_strategy_version is None:
            raise StrategyNotSelectedError
        existing = self._repository.get_preset(safe_name)
        now = self._clock.now()
        preset = PresetRecord(
            preset_id=existing.preset_id if existing is not None else self._uuid_factory(),
            name=existing.name if existing is not None else safe_name,
            created_at=existing.created_at if existing is not None else now,
            updated_at=now,
            strategy_id=state.active_strategy_id,
            strategy_version=state.active_strategy_version,
            filters=store_filters(state.active_filters),
            sort=state.active_sort,
            columns=state.active_columns,
            result_limit=state.result_limit,
            missing_data_policy=state.missing_data_policy,
            allow_stale=state.allow_stale,
            universe_id=state.universe_id,
        )
        replaced = self._repository.save_preset(preset)
        return PresetSave(preset, replaced)

    def load(self, state: SessionState, name: str) -> tuple[SessionState, PresetRecord]:
        preset = self.get(name)
        definition = self._strategies.get(preset.strategy_id)
        if definition.version != preset.strategy_version:
            raise PresetNotFoundError
        for item in preset.filters:
            metric = self._metrics.resolve(item.metric_name)
            if metric.data_type is not item.data_type or metric.unit is not item.unit:
                raise PresetNotFoundError
        filters, next_sequence = restore_filters(
            preset.filters,
            state.next_filter_sequence,
        )
        return (
            state.with_preset_configuration(
                strategy_id=preset.strategy_id,
                strategy_version=preset.strategy_version,
                filters=filters,
                next_filter_sequence=next_sequence,
                sort=preset.sort,
                columns=preset.columns,
                result_limit=preset.result_limit,
                missing_data_policy=preset.missing_data_policy,
                allow_stale=preset.allow_stale,
                universe_id=preset.universe_id,
            ),
            preset,
        )

    def delete(self, name: str) -> PresetRecord:
        preset = self.get(name)
        if not self._repository.delete_preset(preset.name):
            raise PresetNotFoundError
        return preset
