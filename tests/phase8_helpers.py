"""Shared deterministic Phase 8 result fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from stock_screener.application.context import SessionState
from stock_screener.application.strategies import StrategyService
from stock_screener.domain.screening import ScreeningRequest, ScreeningResult
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.screening import ScreeningEngine
from stock_screener.strategies import create_strategy_registry

PHASE8_NOW = datetime(2026, 7, 22, 12, tzinfo=UTC)


def demo_result() -> ScreeningResult:
    """Return the complete deterministic Custom result."""

    metrics = create_metric_registry()
    strategies = create_strategy_registry()
    definition = strategies.get("custom")
    state = StrategyService(strategies, metrics).load(SessionState(), definition).state
    provider = DemoProvider()
    request = ScreeningRequest(
        request_id=UUID("88888888-8888-8888-8888-888888888881"),
        requested_at=PHASE8_NOW,
        strategy_id=definition.strategy_id,
        strategy_version=definition.version,
        provider_id="demo",
        capability_version=provider.capabilities().capability_version,
        universe_id="demo-us-equities",
        filters=state.active_filters,
        sort=definition.default_sort,
        columns=definition.default_result_columns,
        limit=100,
    )
    return ScreeningEngine(metrics).run(
        provider,
        None,
        provider.capabilities(),
        request,
        definition,
        run_id=UUID("88888888-8888-8888-8888-888888888882"),
    )


def demo_result_state(*, page_size: int = 3) -> SessionState:
    """Return a configured state holding the complete refreshed result."""

    result = demo_result()
    return SessionState(
        result_page_size=page_size,
        active_provider_id="demo",
        active_strategy_id=result.request.strategy_id,
        active_strategy_version=result.request.strategy_version,
        active_sort=result.request.sort,
        active_columns=result.request.columns,
    ).with_result(result)
