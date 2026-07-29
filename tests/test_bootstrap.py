"""Composition-root and platform-directory tests."""

from __future__ import annotations

from datetime import UTC
from io import StringIO
from pathlib import Path

import pytest
from platformdirs import PlatformDirs
from rich.console import Console

from stock_screener.application.observability import LogLevel
from stock_screener.bootstrap import _log_level_from_environment, create_application_context
from stock_screener.providers.demo import DemoProvider
from stock_screener.providers.fmp import FmpProvider
from stock_screener.providers.massive import MassiveProvider
from stock_screener.storage.configuration import FileConsentStore, MemoryConsentStore
from stock_screener.utilities.clock import SystemClock


def test_production_context_uses_platformdirs_configuration(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, _ = console_capture

    context = create_application_context(console=console, demo_mode=False)

    expected = Path(
        PlatformDirs(appname="StockScreener", appauthor=False, roaming=False).user_config_dir
    )
    assert context.settings.configuration_directory == expected
    assert isinstance(context.consent_store, FileConsentStore)
    assert context.consent_store.path == expected / "config.json"
    assert isinstance(context.provider_registry.get("demo"), DemoProvider)
    assert isinstance(context.provider_registry.get("fmp"), FmpProvider)
    assert isinstance(context.provider_registry.get("massive"), MassiveProvider)
    assert tuple(
        item.descriptor().provider_id
        for item in context.provider_registry.all()
        if item.descriptor().requires_api_key
    ) == ("fmp", "massive")


def test_demo_context_uses_non_persistent_store(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, _ = console_capture

    context = create_application_context(console=console, demo_mode=True)

    assert context.settings.application_name == "Nifi"
    assert context.settings.version == "1.4.0"
    assert context.terms.version == "2026-07-28"
    assert context.terms.body.startswith("NIFI TERMS OF USE")
    assert isinstance(context.consent_store, MemoryConsentStore)
    assert context.consent_store.load().record is None
    assert context.provider_registry.get("demo").descriptor().requires_api_key is False
    assert tuple(item.descriptor().provider_id for item in context.provider_registry.all()) == (
        "demo",
    )


def test_production_api_key_menu_lists_each_registered_live_provider(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    context = create_application_context(
        console=console,
        demo_mode=False,
        configuration_directory=tmp_path / "config",
        data_directory=tmp_path / "data",
        cache_directory=tmp_path / "cache",
        log_directory=tmp_path / "logs",
    )
    providers = tuple(
        item.descriptor()
        for item in context.provider_registry.all()
        if item.descriptor().requires_api_key
    )

    try:
        context.terminal.show_api_key_provider_choices(providers, active_provider_id=None)
    finally:
        context.provider_registry.close()
        context.event_logger.close()

    output = stream.getvalue()
    assert "Financial Modeling Prep" in output
    assert "Massive (formerly Polygon.io)" in output
    assert "Cancel" in output


def test_system_clock_is_timezone_aware_utc() -> None:
    current = SystemClock().now()

    assert current.tzinfo is UTC


def test_nifi_log_level_precedes_the_legacy_environment_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STOCKSCREENER_LOG_LEVEL", "warning")
    monkeypatch.setenv("NIFI_LOG_LEVEL", "error")

    assert _log_level_from_environment() is LogLevel.ERROR


def test_legacy_log_level_environment_alias_remains_compatible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NIFI_LOG_LEVEL", raising=False)
    monkeypatch.setenv("STOCKSCREENER_LOG_LEVEL", "warning")

    assert _log_level_from_environment() is LogLevel.WARNING
