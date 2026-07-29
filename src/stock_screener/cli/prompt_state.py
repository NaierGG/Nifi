"""Command-prompt projections and local completion refresh."""

from __future__ import annotations

from stock_screener.application.context import SessionState
from stock_screener.application.dashboard import DashboardService
from stock_screener.application.ports import TerminalPort
from stock_screener.application.preferences import PreferenceService
from stock_screener.application.presets import PresetService
from stock_screener.cli.completion import build_completion_context
from stock_screener.cli.readers import CommandReader, CompletionAwareCommandReader
from stock_screener.commands.registry import CommandRegistry
from stock_screener.filters.registry import MetricRegistry
from stock_screener.providers.registry import ProviderRegistry
from stock_screener.strategies.registry import StrategyRegistry


def refresh_completion(
    reader: CommandReader,
    *,
    state: SessionState,
    commands: CommandRegistry,
    strategies: StrategyRegistry,
    providers: ProviderRegistry,
    metrics: MetricRegistry,
    preferences: PreferenceService,
    presets: PresetService,
) -> None:
    """Refresh the bounded no-network completion snapshot when supported."""

    if not isinstance(reader, CompletionAwareCommandReader):
        return
    reader.set_completion_context(
        build_completion_context(
            state=state,
            commands=commands,
            strategies=strategies,
            providers=providers,
            metrics=metrics,
            preferences=preferences,
            presets=presets,
        )
    )


def render_prompt(
    terminal: TerminalPort,
    dashboard: DashboardService,
    state: SessionState,
) -> str:
    """Build the prompt from the validated small dashboard projection."""

    return terminal.prompt(dashboard.prompt(state))
