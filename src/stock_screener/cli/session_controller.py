"""Advanced command-session loop separated from startup and action handling."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import CommandOutcome
from stock_screener.application.dashboard import DashboardService
from stock_screener.application.observability import (
    LogLevel,
    new_correlation_id,
    safe_traceback_summary,
)
from stock_screener.application.ports import TerminalPort
from stock_screener.application.preferences import PreferenceService
from stock_screener.application.presets import PresetService
from stock_screener.cli.error_policy import ShellErrorPolicy
from stock_screener.cli.prompt_state import refresh_completion, render_prompt
from stock_screener.cli.readers import CommandReader
from stock_screener.commands.parser import parse_command
from stock_screener.commands.registry import CommandRegistry
from stock_screener.domain.errors import ApplicationError
from stock_screener.filters.registry import MetricRegistry
from stock_screener.providers.registry import ProviderRegistry
from stock_screener.strategies.registry import StrategyRegistry

OutcomeHandler = Callable[
    [SessionState, CommandOutcome, CommandReader],
    tuple[SessionState, bool],
]
ErrorActionHandler = Callable[
    [SessionState, CommandOutcome | None, ApplicationError],
    None,
]


@dataclass(frozen=True, slots=True)
class InteractiveSessionController:
    """Own input-loop mechanics while delegating typed actions to the shell facade."""

    terminal: TerminalPort
    commands: CommandRegistry
    metrics: MetricRegistry
    strategies: StrategyRegistry
    providers: ProviderRegistry
    preferences: PreferenceService
    presets: PresetService
    dashboard: DashboardService
    errors: ShellErrorPolicy

    def run(
        self,
        state: SessionState,
        reader: CommandReader,
        handle_outcome: OutcomeHandler,
        handle_error_actions: ErrorActionHandler,
    ) -> SessionState:
        """Run until exit or EOF and return the final immutable state."""

        current = state
        while not current.exit_requested:
            try:
                refresh_completion(
                    reader,
                    state=current,
                    commands=self.commands,
                    strategies=self.strategies,
                    providers=self.providers,
                    metrics=self.metrics,
                    preferences=self.preferences,
                    presets=self.presets,
                )
                line = reader.read_command(render_prompt(self.terminal, self.dashboard, current))
            except KeyboardInterrupt:
                self.terminal.show_interrupted()
                continue
            except EOFError:
                self.terminal.show_end_of_input()
                break
            if not line.strip():
                continue

            correlation_id = new_correlation_id()
            started = perf_counter()
            outcome: CommandOutcome | None = None
            try:
                outcome = self.commands.dispatch(parse_command(line))
                current, request_exit = handle_outcome(current, outcome, reader)
            except KeyboardInterrupt:
                self.errors.emit(
                    "command.cancelled",
                    level=LogLevel.INFO,
                    correlation_id=correlation_id,
                    context={"duration_ms": self.errors.duration_ms(started)},
                )
                self.terminal.show_interrupted()
                continue
            except ApplicationError as error:
                self.errors.emit(
                    "command.failed",
                    level=LogLevel.WARNING,
                    correlation_id=correlation_id,
                    context={
                        "command_action": outcome.action.value if outcome is not None else None,
                        "duration_ms": self.errors.duration_ms(started),
                        "error_category": error.category.value,
                        "error_code": error.code,
                        "retryable": error.retryable,
                    },
                )
                self.terminal.show_error(error)
                handle_error_actions(current, outcome, error)
                continue
            except Exception as error:
                self.errors.emit(
                    "command.internal_failure",
                    level=LogLevel.ERROR,
                    correlation_id=correlation_id,
                    context={
                        "command_action": outcome.action.value if outcome is not None else None,
                        "duration_ms": self.errors.duration_ms(started),
                        "exception_type": type(error).__name__,
                        "traceback": safe_traceback_summary(error),
                    },
                )
                self.errors.show_internal(correlation_id)
                continue
            current = current.after_command(request_exit=request_exit)
            self.errors.emit(
                "command.completed",
                level=LogLevel.INFO,
                correlation_id=correlation_id,
                context={
                    "command_action": outcome.action.value,
                    "duration_ms": self.errors.duration_ms(started),
                    "filters": len(current.active_filters),
                    "provider_id": current.active_provider_id,
                    "strategy_id": current.active_strategy_id,
                },
            )
        return current
