"""Inward-owned protocols implemented by terminal adapters."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from stock_screener.application.context_models import (
    CommandOutcome,
    FieldSummary,
    ResultDetailView,
    ResultPageView,
)
from stock_screener.domain.credentials import (
    CredentialStatus,
    CredentialStorageMode,
    SecretValue,
)
from stock_screener.domain.errors import ApplicationError
from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.market_data import (
    FinancialStatementSnapshot,
    HistoricalPriceSeries,
    ProviderFetchResult,
    ProviderUniversePage,
)
from stock_screener.domain.persistence import (
    CacheCategory,
    CacheStatus,
    HistoryRecord,
    PresetRecord,
)
from stock_screener.domain.providers import (
    CapabilityAssessment,
    CredentialValidation,
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderFetchRequest,
    ProviderUniverseRequest,
    ProviderUsage,
)
from stock_screener.domain.screening import ScreeningResult
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.domain.terms import ConsentLoadResult, ConsentRecord, TermsDocument

if TYPE_CHECKING:
    from stock_screener.application.exports import ExportReceipt


class ConsentStore(Protocol):
    """Persistence boundary for the minimal Terms acceptance record."""

    def load(self) -> ConsentLoadResult:
        """Load consent, recovering safely from corrupt local configuration."""

    def save(self, record: ConsentRecord) -> None:
        """Persist consent atomically."""


class CredentialStore(Protocol):
    """Secret-storage boundary; implementations must never use plaintext files."""

    @property
    def storage_mode(self) -> CredentialStorageMode:
        """Return a safe user-facing storage mode."""

    def get(self, provider_id: str) -> SecretValue | None:
        """Retrieve a provider secret or explicit absence."""

    def set(self, provider_id: str, credential: SecretValue) -> None:
        """Set or replace one provider secret."""

    def remove(self, provider_id: str) -> bool:
        """Remove one provider secret and return whether it existed."""


class NormalizedRecordCache(Protocol):
    """Optional cache boundary for normalized records, never raw provider payloads."""

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        """Return one compatible normalized record or explicit absence."""

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        """Store one allow-listed normalized record for later reuse."""


class PresetRepository(Protocol):
    """Persistence boundary for versioned, secret-free presets."""

    def list_presets(self) -> tuple[PresetRecord, ...]:
        """Return presets ordered by case-insensitive name."""

    def get_preset(self, name: str) -> PresetRecord | None:
        """Return one case-insensitive preset or explicit absence."""

    def save_preset(self, preset: PresetRecord) -> bool:
        """Insert/update a preset and return whether it replaced one."""

    def delete_preset(self, name: str) -> bool:
        """Delete exactly one case-insensitive preset."""


class HistoryRepository(Protocol):
    """Persistence boundary for sanitized immutable run snapshots."""

    def list_history(self) -> tuple[HistoryRecord, ...]:
        """Return newest-first history records."""

    def get_history(self, run_id: str) -> HistoryRecord | None:
        """Return an exact or unambiguous run-ID prefix."""

    def save_history(self, record: HistoryRecord) -> None:
        """Persist one immutable run record transactionally."""

    def delete_history(self, run_id: str) -> bool:
        """Delete one exact or unambiguous history ID."""


class ExportWriter(Protocol):
    """Filesystem boundary for fixed-directory atomic export writes."""

    def exists(self, filename: str) -> bool:
        """Return whether one validated local filename already exists."""

    def write_atomic(self, filename: str, payload: bytes) -> Path:
        """Publish complete bytes atomically and return the absolute target path."""


class ResultSanitizer(Protocol):
    """Security boundary applied before a result reaches any local sink."""

    def sanitize(
        self,
        result: ScreeningResult,
        *,
        credentials: tuple[SecretValue, ...] = (),
    ) -> ScreeningResult:
        """Return a secret/control-text-free canonical result projection."""


class ProviderCache(Protocol):
    """Provider-aware normalized cache plus maintenance operations."""

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        """Return one fresh compatible normalized record."""

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        """Cache one normalized record using its TTL category."""

    def status(self) -> CacheStatus:
        """Return safe cache aggregates."""

    def clear(self, category: CacheCategory | None = None) -> int:
        """Clear all entries or one category and return the count."""


class ProviderResourceCache(Protocol):
    """Typed cache boundary for normalized universe, statement, and history resources."""

    def get_universe(
        self, provider_id: str, universe_id: str, schema_version: str
    ) -> tuple[SecurityIdentity, ...] | None:
        """Return one fresh normalized universe snapshot."""

    def put_universe(
        self,
        provider_id: str,
        universe_id: str,
        schema_version: str,
        securities: tuple[SecurityIdentity, ...],
    ) -> None:
        """Store one normalized universe snapshot."""

    def get_statements(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> tuple[FinancialStatementSnapshot, ...] | None:
        """Return one fresh normalized statement set."""

    def put_statements(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        statements: tuple[FinancialStatementSnapshot, ...],
    ) -> None:
        """Store one normalized statement set."""

    def get_history(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> HistoricalPriceSeries | None:
        """Return one fresh bounded normalized history series."""

    def put_history(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        history: HistoricalPriceSeries,
    ) -> None:
        """Store one bounded normalized history series."""


@runtime_checkable
class MarketDataProvider(Protocol):
    """Canonical, read-only provider port with no API-specific fields."""

    def descriptor(self) -> ProviderDescriptor:
        """Return stable provider metadata without I/O."""

    def capabilities(self) -> ProviderCapabilities:
        """Return a frozen canonical capability report."""

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        """Probe current account access and return an immutable capability snapshot."""

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        """Return one bounded canonical universe page."""

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        """Return bounded canonical records with partial-result diagnostics."""

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        """Validate a key without returning or embedding it in errors."""

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        """Return usage information or an explicit unavailable report."""

    def close(self) -> None:
        """Release provider transport resources without raising secret-bearing errors."""


class TerminalPort(Protocol):
    """Rendering operations required by the interactive shell."""

    @property
    def prompt(self) -> str:
        """Return the plain input prompt."""

    def show_banner(self, *, application_name: str, version: str, demo_mode: bool) -> None:
        """Render startup information."""

    def show_disclaimer(self, terms: TermsDocument) -> None:
        """Render the concise first-run disclaimer."""

    def show_terms(self, terms: TermsDocument) -> None:
        """Render the current local Terms of Use."""

    def show_consent_invalid(self) -> None:
        """Explain the accepted consent responses."""

    def show_consent_accepted(self, terms_version: str) -> None:
        """Confirm persisted acceptance without personal information."""

    def show_consent_required(self) -> None:
        """Explain why the application is terminating."""

    def show_configuration_recovery(self, *, backup_created: bool) -> None:
        """Explain safe recovery from corrupt local configuration."""

    def show_status(
        self,
        *,
        application_version: str,
        terms_version: str,
        terms_accepted: bool,
        demo_mode: bool,
        active_filter_count: int,
        active_provider_id: str | None,
        active_strategy_id: str | None,
        active_strategy_version: str | None,
    ) -> None:
        """Render non-sensitive local application status."""

    def show_strategy(
        self,
        definition: StrategyDefinition | None,
        *,
        active_filter_count: int,
    ) -> None:
        """Render the selected strategy and versioned behavior summary."""

    def show_strategy_list(
        self,
        definitions: tuple[StrategyDefinition, ...],
        *,
        active_strategy_id: str | None,
        available_strategy_ids: frozenset[str] | None,
    ) -> None:
        """Render registered strategies and optional provider availability."""

    def show_strategy_selected(
        self,
        definition: StrategyDefinition,
        *,
        replaced_filter_count: int,
        active_filters: tuple[FilterCondition, ...],
    ) -> None:
        """Render strategy selection and inspectable loaded filters."""

    def show_screening_result(self, result: ScreeningResult) -> None:
        """Render ranked matches, missing review rows, warnings, and counts."""

    def show_result_page(self, view: ResultPageView) -> None:
        """Render one responsive page with an explicit snapshot origin."""

    def show_result_detail(self, view: ResultDetailView) -> None:
        """Render one match detail section with complete numeric values."""

    def show_columns(self, columns: tuple[str, ...]) -> None:
        """Render required and active strategy-specific columns."""

    def show_presets(self, presets: tuple[PresetRecord, ...]) -> None:
        """Render secret-free preset summaries."""

    def show_preset(self, preset: PresetRecord, *, action: str) -> None:
        """Render one preset and the completed preset action."""

    def show_history(self, records: tuple[HistoryRecord, ...]) -> None:
        """Render newest-first sanitized history summaries."""

    def show_history_record(self, record: HistoryRecord, *, action: str) -> None:
        """Render one history record or history action."""

    def show_export(self, receipt: ExportReceipt) -> None:
        """Render an atomic export receipt."""

    def show_cache_status(self, status: CacheStatus) -> None:
        """Render safe provider-cache aggregates and TTLs."""

    def show_cache_cleared(self, count: int, category: CacheCategory | None) -> None:
        """Render the exact cache-only deletion scope."""

    def show_confirmation_invalid(self) -> None:
        """Explain valid Yes/No confirmation responses."""

    def show_filter_added(self, condition: FilterCondition) -> None:
        """Render an added normalized condition."""

    def show_filter_edited(self, condition: FilterCondition) -> None:
        """Render an atomically replaced condition."""

    def show_filter_removed(self, condition: FilterCondition) -> None:
        """Render a removed condition."""

    def show_filter_reset(self, removed_count: int) -> None:
        """Render the number of session filters cleared."""

    def show_filters(self, conditions: tuple[FilterCondition, ...]) -> None:
        """Render active conditions with explicit AND logic."""

    def show_fields(
        self,
        fields: tuple[FieldSummary, ...],
        *,
        categories: tuple[str, ...],
    ) -> None:
        """Render authoritative metric registry metadata."""

    def show_provider(
        self,
        descriptor: ProviderDescriptor | None,
        credential_status: CredentialStatus | None,
    ) -> None:
        """Render the active provider without credential material."""

    def show_provider_list(
        self,
        providers: tuple[ProviderDescriptor, ...],
        *,
        active_provider_id: str | None,
    ) -> None:
        """Render explicitly registered providers."""

    def show_provider_selected(
        self,
        descriptor: ProviderDescriptor,
        credential_status: CredentialStatus,
        assessment: CapabilityAssessment,
    ) -> None:
        """Render selection and immediate filter preflight."""

    def show_provider_capabilities(
        self,
        capabilities: ProviderCapabilities,
        assessment: CapabilityAssessment,
    ) -> None:
        """Render canonical capabilities and unavailable filter metrics."""

    def show_provider_probe(self, result: ProviderFetchResult) -> None:
        """Render one sanitized live integration result and partial diagnostics."""

    def show_credential_status(self, status: CredentialStatus, *, action: str) -> None:
        """Render safe key storage/replacement/removal status."""

    def show_credential_validation(self, validation: CredentialValidation) -> None:
        """Render sanitized key validation state."""

    def show_provider_usage(self, usage: ProviderUsage) -> None:
        """Render provider usage with explicit unavailable fields."""

    def show_capability_assessment(self, assessment: CapabilityAssessment) -> None:
        """Render filter capability gaps without deleting filters."""

    def show_outcome(self, outcome: CommandOutcome) -> None:
        """Render a successful command outcome."""

    def show_error(self, error: ApplicationError) -> None:
        """Render a safe structured application error."""

    def show_interrupted(self) -> None:
        """Explain graceful keyboard interruption."""

    def show_end_of_input(self) -> None:
        """Explain graceful end-of-input shutdown."""

    def clear(self) -> None:
        """Clear the terminal display without changing application state."""
