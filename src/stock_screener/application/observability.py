"""Inward-owned structured event logging boundary."""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from traceback import extract_tb
from typing import Protocol

from stock_screener.domain.credentials import SecretValue


class LogLevel(StrEnum):
    """Supported local diagnostic levels."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class EventLogger(Protocol):
    """Allow-listed structured local event sink."""

    def emit(
        self,
        event_code: str,
        *,
        level: LogLevel,
        correlation_id: str,
        component: str,
        context: Mapping[str, object] | None = None,
        credentials: tuple[SecretValue, ...] = (),
    ) -> None:
        """Write one sanitized event without command text or provider payloads."""

    def close(self) -> None:
        """Flush and close local logging resources."""


class NullEventLogger:
    """No-write sink for deterministic demo mode and isolated tests."""

    def emit(
        self,
        event_code: str,
        *,
        level: LogLevel,
        correlation_id: str,
        component: str,
        context: Mapping[str, object] | None = None,
        credentials: tuple[SecretValue, ...] = (),
    ) -> None:
        del event_code, level, correlation_id, component, context, credentials

    def close(self) -> None:
        return


def new_correlation_id() -> str:
    """Create an opaque random identifier containing no user or provider data."""

    return secrets.token_hex(16)


def safe_traceback_summary(error: BaseException) -> str:
    """Return frame metadata without exception text, source lines, or local values."""

    frames = extract_tb(error.__traceback__, limit=12) if error.__traceback__ is not None else ()
    return " > ".join(
        f"{Path(frame.filename).name}:{frame.lineno}:{frame.name}" for frame in frames
    )[:1_000]
