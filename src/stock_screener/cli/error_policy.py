"""Safe shell diagnostics and unexpected-error presentation policy."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter

from stock_screener.application.observability import EventLogger, LogLevel
from stock_screener.application.ports import TerminalPort
from stock_screener.domain.errors import InternalApplicationError


@dataclass(frozen=True, slots=True)
class ShellErrorPolicy:
    """Keep diagnostic failures independent from user-facing shell behavior."""

    logger: EventLogger
    terminal: TerminalPort

    def emit(
        self,
        event_code: str,
        *,
        level: LogLevel,
        correlation_id: str,
        context: Mapping[str, object] | None = None,
    ) -> None:
        """Emit an allow-listed event on a best-effort basis."""

        try:
            self.logger.emit(
                event_code,
                level=level,
                correlation_id=correlation_id,
                component="cli.shell",
                context=context,
            )
        except Exception:
            return

    def show_internal(self, correlation_id: str) -> None:
        """Render only the opaque safe internal error."""

        self.terminal.show_error(InternalApplicationError(correlation_id))

    @staticmethod
    def duration_ms(started: float) -> float:
        """Return a bounded non-negative elapsed duration for diagnostics."""

        return round(max(0.0, (perf_counter() - started) * 1_000), 3)
