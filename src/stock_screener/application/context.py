"""Validated application settings and immutable application context."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stock_screener.application.credentials import CredentialManager
from stock_screener.application.observability import EventLogger
from stock_screener.application.ports import (
    ConsentStore,
    ExportWriter,
    HistoryRepository,
    PreferenceRepository,
    PresetRepository,
    ProviderCache,
    ResultSanitizer,
    TerminalPort,
)
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.limits import MAX_ACTIVE_FILTERS, MAX_RESULT_LIMIT
from stock_screener.domain.persistence import ResultOrigin
from stock_screener.domain.preferences import UserPreferences
from stock_screener.domain.screening import MissingDataPolicy, ScreeningResult
from stock_screener.domain.strategies import StrategySort
from stock_screener.domain.terms import TermsDocument
from stock_screener.utilities.clock import Clock


class ApplicationSettings(BaseModel):
    """Validated, immutable process configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    application_name: str = Field(min_length=1, max_length=80)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    demo_mode: bool = False
    data_directory: Path
    cache_directory: Path
    configuration_directory: Path
    log_directory: Path
    run_budget_seconds: int = Field(default=300, ge=1, le=3600)


class SessionState(BaseModel):
    """Immutable state for one interactive shell session."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preferences: UserPreferences = Field(default_factory=UserPreferences)
    exit_requested: bool = False
    commands_processed: int = Field(default=0, ge=0)
    active_filters: tuple[FilterCondition, ...] = Field(default=(), max_length=MAX_ACTIVE_FILTERS)
    next_filter_sequence: int = Field(default=1, ge=1)
    active_provider_id: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9-]{0,63}$",
    )
    active_strategy_id: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9-]{0,79}$",
    )
    active_strategy_version: str | None = Field(
        default=None,
        pattern=r"^\d+\.\d+\.\d+$",
    )
    last_screening_result: ScreeningResult | None = None
    result_origin: ResultOrigin | None = None
    historical_run_id: UUID | None = None
    result_page: int = Field(default=1, ge=1)
    result_page_size: int = Field(default=10, ge=1, le=200)
    active_sort: tuple[StrategySort, ...] = ()
    active_columns: tuple[str, ...] = ()
    result_limit: int = Field(default=100, ge=1, le=MAX_RESULT_LIMIT)
    missing_data_policy: MissingDataPolicy = MissingDataPolicy.EXCLUDE
    allow_stale: bool = False
    universe_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_filter_ids_and_sequence(self) -> Self:
        ids = tuple(condition.id for condition in self.active_filters)
        if len(ids) != len(set(ids)):
            raise ValueError("active filter IDs must be unique")
        maximum_sequence = max((int(filter_id[1:]) for filter_id in ids), default=0)
        if self.next_filter_sequence <= maximum_sequence:
            raise ValueError("next filter sequence must exceed every allocated filter ID")
        if (self.active_strategy_id is None) != (self.active_strategy_version is None):
            raise ValueError("strategy ID and version must be selected together")
        if (self.result_origin is None) != (self.last_screening_result is None):
            raise ValueError("result origin and result snapshot must be present together")
        if self.result_origin is ResultOrigin.HISTORICAL and self.historical_run_id is None:
            raise ValueError("historical results require a history run ID")
        if self.result_origin is not ResultOrigin.HISTORICAL and self.historical_run_id is not None:
            raise ValueError("only historical results can carry a history run ID")
        if len(self.active_columns) != len(set(self.active_columns)):
            raise ValueError("active result columns must be unique")
        return self

    def _replace(self, **updates: object) -> SessionState:
        values = self.model_dump()
        values.update(updates)
        return SessionState.model_validate(values)

    def after_command(self, *, request_exit: bool = False) -> SessionState:
        """Return the state reached after one successfully parsed command."""

        return self._replace(
            exit_requested=self.exit_requested or request_exit,
            commands_processed=self.commands_processed + 1,
        )

    def with_filters(
        self,
        filters: tuple[FilterCondition, ...],
        *,
        next_filter_sequence: int | None = None,
    ) -> SessionState:
        """Return a validated state with replacement filter configuration."""

        return self._replace(
            active_filters=filters,
            next_filter_sequence=(
                self.next_filter_sequence if next_filter_sequence is None else next_filter_sequence
            ),
            last_screening_result=None,
            result_origin=None,
            historical_run_id=None,
            result_page=1,
        )

    def with_provider(self, provider_id: str) -> SessionState:
        """Return validated state with a replacement active provider."""

        return self._replace(
            active_provider_id=provider_id,
            last_screening_result=None,
            result_origin=None,
            historical_run_id=None,
            result_page=1,
        )

    def with_strategy(
        self,
        strategy_id: str,
        version: str,
        *,
        filters: tuple[FilterCondition, ...],
        sort: tuple[StrategySort, ...] = (),
        columns: tuple[str, ...] = (),
        next_filter_sequence: int | None = None,
    ) -> SessionState:
        """Return state with a frozen strategy version and inspectable filters."""

        return self._replace(
            active_filters=filters,
            next_filter_sequence=(
                self.next_filter_sequence if next_filter_sequence is None else next_filter_sequence
            ),
            active_strategy_id=strategy_id,
            active_strategy_version=version,
            active_sort=sort,
            active_columns=columns,
            last_screening_result=None,
            result_origin=None,
            historical_run_id=None,
            result_page=1,
        )

    def with_result(
        self,
        result: ScreeningResult,
        *,
        origin: ResultOrigin = ResultOrigin.REFRESHED,
        historical_run_id: UUID | None = None,
    ) -> SessionState:
        """Attach the latest immutable run snapshot without changing configuration."""

        return self._replace(
            last_screening_result=result,
            result_origin=origin,
            historical_run_id=historical_run_id,
            result_page=1,
            active_sort=result.request.sort,
            active_columns=result.request.columns,
            result_limit=result.request.limit,
            missing_data_policy=result.request.missing_data_policy,
            allow_stale=result.request.allow_stale,
            universe_id=result.request.universe_id,
        )

    def with_view(
        self,
        *,
        page: int | None = None,
        sort: tuple[StrategySort, ...] | None = None,
        columns: tuple[str, ...] | None = None,
    ) -> SessionState:
        """Replace only result-view state; the immutable run remains unchanged."""

        return self._replace(
            result_page=self.result_page if page is None else page,
            active_sort=self.active_sort if sort is None else sort,
            active_columns=self.active_columns if columns is None else columns,
        )

    def with_preferences(self, preferences: UserPreferences) -> SessionState:
        """Apply preferences without discarding filters, results, or configuration."""

        return self._replace(
            preferences=preferences,
            result_page_size=preferences.page_size,
            result_page=(1 if preferences.page_size != self.result_page_size else self.result_page),
        )

    def with_preset_configuration(
        self,
        *,
        strategy_id: str,
        strategy_version: str,
        filters: tuple[FilterCondition, ...],
        next_filter_sequence: int,
        sort: tuple[StrategySort, ...],
        columns: tuple[str, ...],
        result_limit: int,
        missing_data_policy: MissingDataPolicy,
        allow_stale: bool,
        universe_id: str | None,
    ) -> SessionState:
        """Apply one validated preset without changing provider credentials."""

        return self._replace(
            active_strategy_id=strategy_id,
            active_strategy_version=strategy_version,
            active_filters=filters,
            next_filter_sequence=next_filter_sequence,
            active_sort=sort,
            active_columns=columns,
            result_limit=result_limit,
            missing_data_policy=missing_data_policy,
            allow_stale=allow_stale,
            universe_id=universe_id,
            last_screening_result=None,
            result_origin=None,
            historical_run_id=None,
            result_page=1,
        )


@dataclass(frozen=True, slots=True)
class ApplicationContext:
    """Injected process dependencies without mutable module-level state."""

    settings: ApplicationSettings
    terminal: TerminalPort
    terms: TermsDocument
    consent_store: ConsentStore
    preference_repository: PreferenceRepository
    clock: Clock
    provider_registry: ProviderRegistry
    credential_manager: CredentialManager
    preset_repository: PresetRepository
    history_repository: HistoryRepository
    provider_cache: ProviderCache
    export_writer: ExportWriter
    result_sanitizer: ResultSanitizer
    event_logger: EventLogger
