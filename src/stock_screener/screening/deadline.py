"""Monotonic total-run deadline checks for the synchronous screening pipeline."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from stock_screener.domain.errors import ScreeningDeadlineError


@dataclass(frozen=True, slots=True)
class RunDeadline:
    """A monotonic deadline that contains no provider or credential data."""

    expires_at: float
    monotonic: Callable[[], float]

    @classmethod
    def start(cls, seconds: int, monotonic: Callable[[], float]) -> RunDeadline:
        """Start a bounded total-run budget."""

        return cls(expires_at=monotonic() + seconds, monotonic=monotonic)

    def check(self, stage: str) -> None:
        """Raise a safe typed cancellation once the budget is exhausted."""

        if self.monotonic() >= self.expires_at:
            raise ScreeningDeadlineError(stage)
