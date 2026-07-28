"""Application composition root."""

from __future__ import annotations

import os
from importlib.resources import files
from pathlib import Path

from platformdirs import PlatformDirs
from rich.console import Console

from stock_screener import __version__
from stock_screener.application.context import ApplicationContext, ApplicationSettings
from stock_screener.application.credentials import CredentialManager
from stock_screener.application.observability import LogLevel, NullEventLogger
from stock_screener.application.ports import (
    ConsentStore,
    CredentialStore,
    HistoryRepository,
    PreferenceRepository,
    PresetRepository,
    ProviderCache,
)
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.domain.terms import TermsDocument
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.providers.fmp import FmpProvider
from stock_screener.providers.massive import MassiveProvider
from stock_screener.rendering.terminal import RichTerminalRenderer
from stock_screener.security.credentials import (
    EphemeralCredentialStore,
    KeyringCredentialStore,
)
from stock_screener.security.logging import StructuredFileEventLogger
from stock_screener.security.redaction import RedactingResultSanitizer
from stock_screener.storage.configuration import FileConsentStore, MemoryConsentStore
from stock_screener.storage.exports import AtomicExportWriter
from stock_screener.storage.preferences import (
    FilePreferenceRepository,
    MemoryPreferenceRepository,
)
from stock_screener.storage.repositories import (
    MemoryProviderCache,
    MemoryResearchRepository,
    SqliteProviderCache,
    SqliteResearchRepository,
)
from stock_screener.utilities.clock import Clock, SystemClock

CURRENT_TERMS_VERSION = "2026-07-28"
TERMS_DISCLAIMER = (
    "This read-only tool provides informational screening only, not investment advice. "
    "Data may be delayed, incomplete, or inaccurate. The application never trades, and "
    "you remain responsible for decisions made outside it."
)


def create_application_context(
    *,
    console: Console,
    demo_mode: bool,
    configuration_directory: Path | None = None,
    data_directory: Path | None = None,
    cache_directory: Path | None = None,
    log_directory: Path | None = None,
    clock: Clock | None = None,
) -> ApplicationContext:
    """Construct immutable settings and injected terminal services."""

    directories = PlatformDirs(appname="StockScreener", appauthor=False, roaming=False)
    active_clock = clock or SystemClock()
    active_configuration_directory = configuration_directory or Path(directories.user_config_dir)
    active_data_directory = data_directory or Path(directories.user_data_dir)
    active_cache_directory = cache_directory or Path(directories.user_cache_dir)
    active_log_directory = log_directory or Path(directories.user_log_dir)
    settings = ApplicationSettings(
        application_name="Nifi",
        version=__version__,
        demo_mode=demo_mode,
        data_directory=active_data_directory,
        cache_directory=active_cache_directory,
        configuration_directory=active_configuration_directory,
        log_directory=active_log_directory,
    )
    terms = TermsDocument(
        version=CURRENT_TERMS_VERSION,
        disclaimer=TERMS_DISCLAIMER,
        body=files("stock_screener.resources").joinpath("terms.txt").read_text(encoding="utf-8"),
    )
    consent_store: ConsentStore
    credential_primary: CredentialStore
    preset_repository: PresetRepository
    history_repository: HistoryRepository
    preference_repository: PreferenceRepository
    provider_cache: ProviderCache
    if demo_mode:
        consent_store = MemoryConsentStore()
        preference_repository = MemoryPreferenceRepository()
        credential_primary = EphemeralCredentialStore()
        memory_research = MemoryResearchRepository()
        preset_repository = memory_research
        history_repository = memory_research
        provider_cache = MemoryProviderCache()
    else:
        consent_store = FileConsentStore(active_configuration_directory / "config.json")
        preference_repository = FilePreferenceRepository(
            active_configuration_directory / "preferences.json"
        )
        credential_primary = KeyringCredentialStore()
        research = SqliteResearchRepository(settings.data_directory / "research.sqlite3")
        preset_repository = research
        history_repository = research
        provider_cache = SqliteProviderCache(
            settings.cache_directory / "provider-cache.sqlite3",
            active_clock,
        )
    credential_manager = CredentialManager(
        credential_primary,
        EphemeralCredentialStore(),
    )
    return ApplicationContext(
        settings=settings,
        terminal=RichTerminalRenderer(console, create_metric_registry()),
        terms=terms,
        consent_store=consent_store,
        preference_repository=preference_repository,
        clock=active_clock,
        provider_registry=ProviderRegistry(
            (DemoProvider(),)
            if demo_mode
            else (
                DemoProvider(),
                FmpProvider(
                    clock=clock,
                    cache=provider_cache,
                    resource_cache=provider_cache,
                ),
                MassiveProvider(
                    clock=clock,
                    cache=provider_cache,
                    resource_cache=provider_cache,
                ),
            )
        ),
        credential_manager=credential_manager,
        preset_repository=preset_repository,
        history_repository=history_repository,
        provider_cache=provider_cache,
        export_writer=AtomicExportWriter(settings.data_directory / "exports"),
        result_sanitizer=RedactingResultSanitizer(),
        event_logger=(
            NullEventLogger()
            if demo_mode
            else StructuredFileEventLogger(
                settings.log_directory / "stockscreener.jsonl",
                active_clock,
                minimum_level=_log_level_from_environment(),
            )
        ),
    )


def _log_level_from_environment() -> LogLevel:
    raw = os.environ.get(
        "NIFI_LOG_LEVEL",
        os.environ.get("STOCKSCREENER_LOG_LEVEL", LogLevel.INFO.value),
    ).casefold()
    try:
        return LogLevel(raw)
    except ValueError:
        return LogLevel.INFO
