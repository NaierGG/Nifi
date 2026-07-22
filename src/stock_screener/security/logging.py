"""Rotating JSON-lines application logging with central redaction."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import UTC
from logging.handlers import RotatingFileHandler
from math import isfinite
from pathlib import Path
from threading import RLock

from stock_screener.application.observability import LogLevel
from stock_screener.domain.credentials import SecretValue
from stock_screener.security.filesystem import (
    restrict_directory_to_owner,
    restrict_file_to_owner,
)
from stock_screener.security.redaction import SecretRedactor
from stock_screener.utilities.clock import Clock

DEFAULT_LOG_MAX_BYTES = 1_000_000
DEFAULT_LOG_BACKUP_COUNT = 5
MAX_LOG_FIELD_LENGTH = 1_000
ALLOWED_CONTEXT_FIELDS = frozenset(
    {
        "application_version",
        "command_action",
        "duration_ms",
        "error_category",
        "error_code",
        "exception_type",
        "filters",
        "matched",
        "provider_id",
        "result_status",
        "retryable",
        "scanned",
        "strategy_id",
        "traceback",
    }
)
_LEVEL_VALUES = {LogLevel.INFO: 20, LogLevel.WARNING: 30, LogLevel.ERROR: 40}


class StructuredFileEventLogger:
    """Write bounded, redacted events to a lazy rotating local file."""

    def __init__(
        self,
        path: Path,
        clock: Clock,
        *,
        minimum_level: LogLevel = LogLevel.INFO,
        max_bytes: int = DEFAULT_LOG_MAX_BYTES,
        backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
        redactor: SecretRedactor | None = None,
    ) -> None:
        if max_bytes < 1_024 or backup_count < 1:
            raise ValueError("log rotation bounds are invalid")
        self._path = path
        self._clock = clock
        self._minimum_level = minimum_level
        self._max_bytes = max_bytes
        self._backup_count = backup_count
        self._redactor = redactor or SecretRedactor()
        self._lock = RLock()
        self._logger: logging.Logger | None = None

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
        if _LEVEL_VALUES[level] < _LEVEL_VALUES[self._minimum_level]:
            return
        event = {
            "timestamp": self._clock.now().astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "level": level.value,
            "event_code": self._safe_identifier(event_code, "invalid_event"),
            "correlation_id": self._safe_identifier(correlation_id, "invalid-correlation"),
            "component": self._safe_identifier(component, "unknown"),
            "context": self._safe_context(context or {}, credentials),
        }
        serialized = json.dumps(event, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        with self._lock:
            logger = self._ensure_logger()
            logger.log(_LEVEL_VALUES[level], serialized)
            for handler in logger.handlers:
                handler.flush()
            restrict_file_to_owner(self._path)

    def close(self) -> None:
        with self._lock:
            if self._logger is None:
                return
            for handler in tuple(self._logger.handlers):
                handler.flush()
                handler.close()
                self._logger.removeHandler(handler)
            self._logger = None

    def _ensure_logger(self) -> logging.Logger:
        if self._logger is not None:
            return self._logger
        self._path.parent.mkdir(parents=True, exist_ok=True)
        restrict_directory_to_owner(self._path.parent)
        logger = logging.Logger(f"stock_screener.local.{id(self)}", level=logging.INFO)
        logger.propagate = False
        handler = RotatingFileHandler(
            self._path,
            maxBytes=self._max_bytes,
            backupCount=self._backup_count,
            encoding="utf-8",
            delay=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        self._logger = logger
        return logger

    def _safe_context(
        self,
        context: Mapping[str, object],
        credentials: tuple[SecretValue, ...],
    ) -> dict[str, str | int | float | bool | None]:
        safe: dict[str, str | int | float | bool | None] = {}
        for key in sorted(set(context) & ALLOWED_CONTEXT_FIELDS):
            value = self._redactor.redact_value(context[key], credentials=credentials)
            if value is None or isinstance(value, (str, int, bool)):
                safe[key] = value[:MAX_LOG_FIELD_LENGTH] if isinstance(value, str) else value
            elif isinstance(value, float) and isfinite(value):
                safe[key] = value
            else:
                safe[key] = self._redactor.redact_text(str(value), credentials=credentials)[
                    :MAX_LOG_FIELD_LENGTH
                ]
        return safe

    def _safe_identifier(self, value: str, fallback: str) -> str:
        sanitized = self._redactor.redact_text(value)[:80]
        if sanitized and all(character.isalnum() or character in "._-" for character in sanitized):
            return sanitized
        return fallback
