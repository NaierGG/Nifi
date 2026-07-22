"""Validated state and structured error tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from stock_screener.application.context import ApplicationSettings, SessionState
from stock_screener.domain.errors import ApplicationError, ErrorCategory


def test_session_state_is_replaced_after_command() -> None:
    initial = SessionState()

    changed = initial.after_command(request_exit=True)

    assert initial.commands_processed == 0
    assert initial.exit_requested is False
    assert changed.commands_processed == 1
    assert changed.exit_requested is True


def test_application_settings_validate_semantic_version() -> None:
    with pytest.raises(ValidationError):
        ApplicationSettings(
            application_name="Stock Screener",
            version="development",
            data_directory=Path("data"),
            cache_directory=Path("cache"),
            configuration_directory=Path("configuration"),
            log_directory=Path("logs"),
        )


def test_application_error_has_structured_safe_context() -> None:
    error = ApplicationError(
        code="E_TEST",
        category=ErrorCategory.INTERNAL,
        message="Safe message.",
        retryable=False,
        context={"correlation_id": "test-id"},
    )

    assert str(error) == "Safe message."
    assert error.code == "E_TEST"
    assert error.category is ErrorCategory.INTERNAL
    assert error.context["correlation_id"] == "test-id"
