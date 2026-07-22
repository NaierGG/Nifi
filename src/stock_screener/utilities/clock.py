"""Injectable UTC clock."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    """Time boundary for deterministic application behavior."""

    def now(self) -> datetime:
        """Return the current timezone-aware UTC time."""


class SystemClock:
    """Production UTC clock."""

    def now(self) -> datetime:
        """Return the current timezone-aware UTC time."""

        return datetime.now(UTC)
