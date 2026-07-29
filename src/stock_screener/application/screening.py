"""Screening-run orchestration and immutable request construction."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

from stock_screener.application.context import SessionState
from stock_screener.application.history import HistoryService
from stock_screener.application.ports import ResultSanitizer
from stock_screener.application.providers import ProviderService
from stock_screener.domain.errors import StrategyNotSelectedError
from stock_screener.domain.persistence import HistoryRecord
from stock_screener.domain.screening import MissingDataPolicy, ScreeningRequest, ScreeningResult
from stock_screener.indicators import INDICATOR_VERSION
from stock_screener.risk import RISK_WARNING_VERSION
from stock_screener.screening import ScreeningEngine
from stock_screener.strategies.registry import StrategyRegistry
from stock_screener.utilities.clock import Clock


@dataclass(frozen=True, slots=True)
class ScreeningRun:
    """Completed result plus replacement session state."""

    state: SessionState
    result: ScreeningResult
    history_record: HistoryRecord


class ScreeningService:
    """Freeze provider, strategy, filters, and run settings before execution."""

    def __init__(
        self,
        providers: ProviderService,
        strategies: StrategyRegistry,
        engine: ScreeningEngine,
        clock: Clock,
        history: HistoryService,
        sanitizer: ResultSanitizer,
        *,
        uuid_factory: Callable[[], UUID] = uuid4,
        default_run_budget_seconds: int = 300,
    ) -> None:
        self._providers = providers
        self._strategies = strategies
        self._engine = engine
        self._clock = clock
        self._history = history
        self._sanitizer = sanitizer
        self._uuid_factory = uuid_factory
        self._default_run_budget_seconds = default_run_budget_seconds

    def run(
        self,
        state: SessionState,
        *,
        universe_id: str | None,
        limit: int,
        missing_data_policy: MissingDataPolicy,
        allow_stale: bool,
        refresh: bool = False,
        run_budget_seconds: int | None = None,
    ) -> ScreeningRun:
        if state.active_strategy_id is None or state.active_strategy_version is None:
            raise StrategyNotSelectedError
        definition = self._strategies.get(state.active_strategy_id)
        if definition.version != state.active_strategy_version:
            raise StrategyNotSelectedError
        prepared = self._providers.prepare_screening(state)
        requested_at = self._clock.now()
        resolved_universe = universe_id or (
            prepared.capabilities.universes[0] if prepared.capabilities.universes else None
        )
        request = ScreeningRequest(
            request_id=self._uuid_factory(),
            requested_at=requested_at,
            strategy_id=definition.strategy_id,
            strategy_version=definition.version,
            score_name=definition.scoring.score_name,
            score_version=definition.scoring.score_version,
            indicator_version=INDICATOR_VERSION,
            risk_warning_version=RISK_WARNING_VERSION,
            provider_id=prepared.provider.descriptor().provider_id,
            capability_version=prepared.capabilities.capability_version,
            universe_id=resolved_universe,
            filters=state.active_filters,
            missing_data_policy=missing_data_policy,
            allow_stale=allow_stale,
            refresh=refresh,
            sort=state.active_sort or definition.default_sort,
            columns=state.active_columns or definition.default_result_columns,
            limit=limit,
            run_budget_seconds=(
                run_budget_seconds
                if run_budget_seconds is not None
                else self._default_run_budget_seconds
            ),
        )
        result = self._engine.run(
            prepared.provider,
            prepared.credential,
            prepared.capabilities,
            request,
            definition,
            run_id=self._uuid_factory(),
        )
        completed_at = max(self._clock.now(), requested_at)
        result = result.model_copy(update={"completed_at": completed_at})
        result = self._sanitizer.sanitize(
            result,
            credentials=(prepared.credential,) if prepared.credential is not None else (),
        )
        history_record = self._history.record(result, prepared.capabilities)
        return ScreeningRun(
            state=state.with_result(result),
            result=result,
            history_record=history_record,
        )
