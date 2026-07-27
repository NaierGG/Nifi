"""Deterministic test doubles for application boundaries."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from rich.console import Console

from stock_screener.application.context import ApplicationContext, ApplicationSettings
from stock_screener.application.credentials import CredentialManager
from stock_screener.application.observability import EventLogger, NullEventLogger
from stock_screener.application.ports import ConsentStore
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.cli.shell import TerminalShell
from stock_screener.commands.dispatcher import create_command_registry
from stock_screener.domain.preferences import InteractionMode, PreferenceName, UserPreferences
from stock_screener.domain.terms import ConsentRecord, TermsDocument
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.rendering.terminal import RichTerminalRenderer
from stock_screener.security.credentials import EphemeralCredentialStore
from stock_screener.security.redaction import RedactingResultSanitizer
from stock_screener.storage.configuration import MemoryConsentStore
from stock_screener.storage.exports import AtomicExportWriter
from stock_screener.storage.preferences import MemoryPreferenceRepository
from stock_screener.storage.repositories import MemoryProviderCache, MemoryResearchRepository
from stock_screener.strategies import create_strategy_registry

TERMS_VERSION = "2026-07-21"
ACCEPTED_AT = datetime(2026, 7, 21, 12, 30, tzinfo=UTC)


class FixedClock:
    """Return one fixed aware timestamp."""

    def __init__(self, value: datetime = ACCEPTED_AT) -> None:
        self._value = value

    def now(self) -> datetime:
        return self._value


class SequenceReader:
    """Read strings or raise supplied base exceptions in order."""

    def __init__(self, events: Sequence[str | BaseException]) -> None:
        self._events = tuple(events)
        self.position = 0
        self.prompts: list[str] = []
        self.choice_prompts: list[str] = []
        self.secret_prompts: list[str] = []

    def read_command(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.position >= len(self._events):
            raise EOFError
        event = self._events[self.position]
        self.position += 1
        if isinstance(event, BaseException):
            raise event
        return event

    def read_choice(self, prompt: str) -> str:
        self.choice_prompts.append(prompt)
        if self.position >= len(self._events):
            raise EOFError
        event = self._events[self.position]
        self.position += 1
        if isinstance(event, BaseException):
            raise event
        return event

    def read_secret(self, prompt: str) -> str:
        self.secret_prompts.append(prompt)
        if self.position >= len(self._events):
            raise EOFError
        event = self._events[self.position]
        self.position += 1
        if isinstance(event, BaseException):
            raise event
        return event


def terms_document(*, version: str = TERMS_VERSION) -> TermsDocument:
    return TermsDocument(
        version=version,
        disclaimer="Informational only. Data may be inaccurate. This application never trades.",
        body="LOCAL TERMS\n\nUse at your own risk.",
    )


def current_consent(*, version: str = TERMS_VERSION) -> ConsentRecord:
    return ConsentRecord(accepted=True, terms_version=version, accepted_at=ACCEPTED_AT)


def application_context(
    console: Console,
    *,
    accepted: bool = True,
    terms: TermsDocument | None = None,
    store: ConsentStore | None = None,
    demo_mode: bool = False,
    provider_registry: ProviderRegistry | None = None,
    credential_manager: CredentialManager | None = None,
    data_directory: Path = Path("data"),
    cache_directory: Path = Path("cache"),
    event_logger: EventLogger | None = None,
) -> ApplicationContext:
    active_terms = terms or terms_document()
    active_store = store or MemoryConsentStore(
        current_consent(version=active_terms.version) if accepted else None
    )
    settings = ApplicationSettings(
        application_name="Stock Screener",
        version="1.1.0",
        demo_mode=demo_mode,
        data_directory=data_directory,
        cache_directory=cache_directory,
        configuration_directory=Path("configuration"),
        log_directory=Path("logs"),
    )
    primary_credentials = EphemeralCredentialStore()
    research = MemoryResearchRepository()
    preferences = (
        UserPreferences(mode_selected=True)
        .with_value(PreferenceName.INTERACTION_MODE, InteractionMode.ADVANCED)
        .with_value(PreferenceName.CONFIRM_EXIT, False)
    )
    return ApplicationContext(
        settings=settings,
        terminal=RichTerminalRenderer(console, create_metric_registry()),
        terms=active_terms,
        consent_store=active_store,
        preference_repository=MemoryPreferenceRepository(preferences),
        clock=FixedClock(),
        provider_registry=provider_registry or ProviderRegistry((DemoProvider(),)),
        credential_manager=credential_manager
        or CredentialManager(primary_credentials, EphemeralCredentialStore()),
        preset_repository=research,
        history_repository=research,
        provider_cache=MemoryProviderCache(),
        export_writer=AtomicExportWriter(data_directory / "exports"),
        result_sanitizer=RedactingResultSanitizer(),
        event_logger=event_logger or NullEventLogger(),
    )


def shell_for(context: ApplicationContext) -> TerminalShell:
    return TerminalShell(
        context,
        create_command_registry(),
        create_metric_registry(),
        create_strategy_registry(),
    )
