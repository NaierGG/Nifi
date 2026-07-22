"""Composition-root and platform-directory tests."""

from __future__ import annotations

from datetime import UTC
from io import StringIO
from pathlib import Path

from platformdirs import PlatformDirs
from rich.console import Console

from stock_screener.bootstrap import create_application_context
from stock_screener.providers.demo import DemoProvider
from stock_screener.providers.fmp import FmpProvider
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


def test_demo_context_uses_non_persistent_store(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, _ = console_capture

    context = create_application_context(console=console, demo_mode=True)

    assert isinstance(context.consent_store, MemoryConsentStore)
    assert context.consent_store.load().record is None
    assert context.provider_registry.get("demo").descriptor().requires_api_key is False
    assert tuple(item.descriptor().provider_id for item in context.provider_registry.all()) == (
        "demo",
    )


def test_system_clock_is_timezone_aware_utc() -> None:
    current = SystemClock().now()

    assert current.tzinfo is UTC
