"""Structured, user-safe application exceptions."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class ErrorCategory(StrEnum):
    """Stable top-level error categories from the architecture contract."""

    INPUT = "INPUT"
    STATE = "STATE"
    CAPABILITY = "CAPABILITY"
    AUTH = "AUTH"
    PROVIDER = "PROVIDER"
    DATA = "DATA"
    PERSISTENCE = "PERSISTENCE"
    EXPORT = "EXPORT"
    INTERNAL = "INTERNAL"
    CANCELLED = "CANCELLED"


class ApplicationError(Exception):
    """Base exception containing only safe, structured user context."""

    def __init__(
        self,
        *,
        code: str,
        category: ErrorCategory,
        message: str,
        suggestion: str | None = None,
        retryable: bool = False,
        context: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.category = category
        self.message = message
        self.suggestion = suggestion
        self.retryable = retryable
        self.context = MappingProxyType(dict(context or {}))


class InternalApplicationError(ApplicationError):
    """An unexpected failure represented without diagnostic or secret-bearing detail."""

    def __init__(self, correlation_id: str) -> None:
        super().__init__(
            code="E_INTERNAL",
            category=ErrorCategory.INTERNAL,
            message="The operation could not be completed safely.",
            suggestion=f"Review local diagnostics using correlation ID {correlation_id}.",
            context={"correlation_id": correlation_id},
        )


class CommandParseError(ApplicationError):
    """A slash command could not be tokenized or validated."""

    def __init__(self, message: str = "The command syntax is invalid.") -> None:
        super().__init__(
            code="E_COMMAND_PARSE",
            category=ErrorCategory.INPUT,
            message=message,
            suggestion="Enter /help to see the available commands.",
        )


class ScreeningDeadlineError(ApplicationError):
    """The total screening run budget expired at a safe stage boundary."""

    def __init__(self, stage: str) -> None:
        super().__init__(
            code="E_RUN_DEADLINE",
            category=ErrorCategory.CANCELLED,
            message="The screen stopped after reaching its total run-time limit.",
            suggestion=(
                "Retry with a narrower universe or use /run --timeout <seconds> "
                "within the allowed range."
            ),
            retryable=True,
            context={"stage": stage},
        )


class UnknownCommandError(ApplicationError):
    """The requested slash command is not available."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_COMMAND_UNKNOWN",
            category=ErrorCategory.INPUT,
            message="Unknown command.",
            suggestion=suggestion or "Enter /help to see the available commands.",
        )


class HelpTopicError(ApplicationError):
    """The requested help topic is not implemented in this phase."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_HELP_TOPIC",
            category=ErrorCategory.INPUT,
            message="Unknown help topic.",
            suggestion=suggestion or "Enter /help to list the available commands.",
        )


class ConfigurationReadError(ApplicationError):
    """Local configuration could not be read safely."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CONFIGURATION_READ",
            category=ErrorCategory.PERSISTENCE,
            message="The local configuration could not be read.",
            suggestion="Check access to the per-user application configuration directory.",
        )


class ConfigurationWriteError(ApplicationError):
    """Local configuration could not be replaced atomically."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CONFIGURATION_WRITE",
            category=ErrorCategory.PERSISTENCE,
            message="Terms acceptance could not be saved safely.",
            suggestion="Check access to the per-user application configuration directory.",
        )


class PreferenceReadError(ApplicationError):
    """The separate user-preference file could not be read safely."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PREFERENCE_READ",
            category=ErrorCategory.PERSISTENCE,
            message="User preferences could not be read safely.",
            suggestion="Check access to the per-user application configuration directory.",
        )


class PreferenceWriteError(ApplicationError):
    """User preferences could not be atomically persisted."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PREFERENCE_WRITE",
            category=ErrorCategory.PERSISTENCE,
            message="User preferences could not be saved safely.",
            suggestion="Check access to the per-user application configuration directory.",
        )


class SettingUnknownError(ApplicationError):
    """A setting name is outside the allow-listed preference model."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_SETTING_UNKNOWN",
            category=ErrorCategory.INPUT,
            message="Unknown setting name.",
            suggestion=suggestion or "Enter /settings to list supported settings.",
        )


class SettingValueError(ApplicationError):
    """A setting value cannot be validated for its declared type."""

    def __init__(self, allowed: str) -> None:
        super().__init__(
            code="E_SETTING_VALUE",
            category=ErrorCategory.INPUT,
            message="The setting value is invalid.",
            suggestion=f"Allowed values: {allowed}.",
        )


class UnknownMetricError(ApplicationError):
    """A filter field is absent from the authoritative metric registry."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_FILTER_METRIC",
            category=ErrorCategory.INPUT,
            message="Unknown filter field.",
            suggestion=suggestion or "Enter /fields to list supported filter fields.",
        )


class FieldQueryError(ApplicationError):
    """A `/fields` category or field could not be resolved."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_FIELD_QUERY",
            category=ErrorCategory.INPUT,
            message="Unknown field or field category.",
            suggestion=suggestion or "Enter /fields to list supported fields.",
        )


class FilterOperatorError(ApplicationError):
    """An operator is unknown or invalid for the selected metric."""

    def __init__(self, message: str, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_FILTER_OPERATOR",
            category=ErrorCategory.INPUT,
            message=message,
            suggestion=suggestion,
        )


class FilterValueError(ApplicationError):
    """A filter operand cannot be normalized safely."""

    def __init__(self, message: str, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_FILTER_VALUE",
            category=ErrorCategory.INPUT,
            message=message,
            suggestion=suggestion,
        )


class FilterRangeError(ApplicationError):
    """Filter values are unordered or outside a possible range."""

    def __init__(self, message: str, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_FILTER_RANGE",
            category=ErrorCategory.INPUT,
            message=message,
            suggestion=suggestion,
        )


class FilterNotFoundError(ApplicationError):
    """An active filter ID does not exist."""

    def __init__(self) -> None:
        super().__init__(
            code="E_FILTER_NOT_FOUND",
            category=ErrorCategory.STATE,
            message="Active filter ID was not found.",
            suggestion="Enter /filters to list active filter IDs.",
        )


class FilterLimitError(ApplicationError):
    """The bounded active-filter collection is full."""

    def __init__(self) -> None:
        super().__init__(
            code="E_FILTER_LIMIT",
            category=ErrorCategory.INPUT,
            message="The active filter limit of 100 has been reached.",
            suggestion="Remove or reset a filter before adding another one.",
        )


class FilterGroupUnsupportedError(ApplicationError):
    """Boolean group syntax is reserved but unavailable in the MVP."""

    def __init__(self) -> None:
        super().__init__(
            code="E_FILTER_GROUP_UNSUPPORTED",
            category=ErrorCategory.INPUT,
            message="Nested AND, OR, NOT, and parenthesized filters are not supported.",
            suggestion="Add separate filters; active filters are combined with AND.",
        )


class ProviderUnknownError(ApplicationError):
    """A provider ID is absent from the composed registry."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_PROVIDER_UNKNOWN",
            category=ErrorCategory.INPUT,
            message="Unknown market-data provider.",
            suggestion=suggestion or "Enter /provider list to see installed providers.",
        )


class ProviderNotSelectedError(ApplicationError):
    """An operation requires an active provider."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_NOT_SELECTED",
            category=ErrorCategory.STATE,
            message="No market-data provider is selected.",
            suggestion="Enter /provider list, then /provider select <name>.",
        )


class ProviderCapabilityError(ApplicationError):
    """Required canonical metrics are unavailable from a provider."""

    def __init__(self, unavailable: tuple[str, ...] = ()) -> None:
        detail = ", ".join(unavailable)
        super().__init__(
            code="E_CAPABILITY_METRIC",
            category=ErrorCategory.CAPABILITY,
            message=(
                f"The provider cannot supply required screening data: {detail}."
                if detail
                else "The provider cannot supply all required filter metrics."
            ),
            suggestion="Inspect /provider capabilities or change the active filters/provider.",
        )


class StrategyUnknownError(ApplicationError):
    """A strategy name or alias is absent from the explicit registry."""

    def __init__(self, suggestion: str | None = None) -> None:
        super().__init__(
            code="E_STRATEGY_UNKNOWN",
            category=ErrorCategory.INPUT,
            message="Unknown screening strategy.",
            suggestion=suggestion or "Enter /scan list to see available strategies.",
        )


class StrategyNotSelectedError(ApplicationError):
    """A run was requested before selecting a strategy."""

    def __init__(self) -> None:
        super().__init__(
            code="E_STRATEGY_NOT_SELECTED",
            category=ErrorCategory.STATE,
            message="No screening strategy is selected.",
            suggestion="Enter /scan list, then /scan <strategy>.",
        )


class ConfirmationDeclinedError(ApplicationError):
    """A state-replacing command was safely declined."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CONFIRMATION_DECLINED",
            category=ErrorCategory.CANCELLED,
            message="The change was cancelled; active filters were preserved.",
        )


class ProviderSubscriptionError(ApplicationError):
    """A valid account lacks access to one required provider capability."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_SUBSCRIPTION",
            category=ErrorCategory.CAPABILITY,
            message="The provider account does not include this data capability.",
            suggestion="Inspect /provider capabilities and remove unsupported filters.",
        )


class CredentialMissingError(ApplicationError):
    """A key-required provider has no session or keyring credential."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CREDENTIAL_MISSING",
            category=ErrorCategory.AUTH,
            message="The selected provider has no stored API key.",
            suggestion="Enter /apikey set to provide one securely.",
        )


class CredentialNotRequiredError(ApplicationError):
    """A credential command targeted a provider that needs no key."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CREDENTIAL_NOT_REQUIRED",
            category=ErrorCategory.STATE,
            message="The selected provider does not require an API key.",
        )


class CredentialStoreError(ApplicationError):
    """The operating-system keyring could not complete an operation."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CREDENTIAL_STORE",
            category=ErrorCategory.AUTH,
            message="The operating-system credential store is unavailable.",
            suggestion="Use the offered ephemeral session storage or repair the OS keyring.",
        )


class CredentialInputError(ApplicationError):
    """Secret input was empty, malformed, or cancelled."""

    def __init__(self, message: str = "API-key entry was cancelled or invalid.") -> None:
        super().__init__(
            code="E_CREDENTIAL_INPUT",
            category=ErrorCategory.INPUT,
            message=message,
            suggestion="Enter /apikey set to try again; never put the key in the command itself.",
        )


class ProviderAuthenticationError(ApplicationError):
    """Provider authentication failed without exposing upstream detail."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_AUTH",
            category=ErrorCategory.AUTH,
            message="The provider rejected the API credential.",
            suggestion="Replace or verify the API key; authentication failures are not retried.",
        )


class ProviderRateLimitError(ApplicationError):
    """The provider denied a request because quota was exhausted."""

    def __init__(self, *, retryable: bool = True) -> None:
        super().__init__(
            code="E_PROVIDER_RATE_LIMIT",
            category=ErrorCategory.PROVIDER,
            message="The provider rate limit was reached.",
            suggestion="Wait until the provider quota resets, then retry.",
            retryable=retryable,
        )


class ProviderTimeoutError(ApplicationError):
    """A provider request exceeded a configured timeout."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_TIMEOUT",
            category=ErrorCategory.PROVIDER,
            message="The provider request timed out.",
            suggestion="Check connectivity and try again.",
            retryable=True,
        )


class ProviderRequestError(ApplicationError):
    """A sanitized generic provider failure."""

    def __init__(self, *, retryable: bool = False) -> None:
        super().__init__(
            code="E_PROVIDER_REQUEST",
            category=ErrorCategory.PROVIDER,
            message="The provider request could not be completed safely.",
            suggestion="Try again later or select another provider.",
            retryable=retryable,
        )


class ProviderMalformedResponseError(ApplicationError):
    """A provider response could not be validated as its documented schema."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_MALFORMED",
            category=ErrorCategory.DATA,
            message="The provider returned malformed or unsupported data.",
            suggestion="Try again later; no missing value was replaced with zero.",
        )


class ProviderResponseTooLargeError(ApplicationError):
    """A response exceeded the configured safe byte bound."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PROVIDER_RESPONSE_TOO_LARGE",
            category=ErrorCategory.PROVIDER,
            message="The provider response exceeded the configured safety limit.",
            suggestion="Use a smaller universe page or narrower date range.",
        )


class ResultsNotAvailableError(ApplicationError):
    """A result-dependent command has no active immutable result."""

    def __init__(self) -> None:
        super().__init__(
            code="E_RESULTS_NONE",
            category=ErrorCategory.STATE,
            message="No screening result is available.",
            suggestion="Select a provider and strategy, then enter /run.",
        )


class ResultNotFoundError(ApplicationError):
    """A ticker is absent from the active result snapshot."""

    def __init__(self) -> None:
        super().__init__(
            code="E_RESULT_NOT_FOUND",
            category=ErrorCategory.STATE,
            message="The ticker is not present in the active result.",
            suggestion="Enter /results to list the active result page.",
        )


class PageRangeError(ApplicationError):
    """Result pagination attempted to move outside the valid page range."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PAGE_RANGE",
            category=ErrorCategory.INPUT,
            message="There is no result page in that direction.",
        )


class SortColumnError(ApplicationError):
    """A requested result sort field is unavailable."""

    def __init__(self) -> None:
        super().__init__(
            code="E_SORT_COLUMN",
            category=ErrorCategory.INPUT,
            message="Unknown result sort field.",
            suggestion="Enter /columns to inspect active result columns.",
        )


class ColumnError(ApplicationError):
    """A result column is unknown, duplicated, or required."""

    def __init__(self, *, code: str, message: str) -> None:
        super().__init__(
            code=code,
            category=ErrorCategory.INPUT,
            message=message,
            suggestion="Enter /columns to inspect the active columns.",
        )


class InvalidNameError(ApplicationError):
    """A preset/export name is unsafe or invalid on Windows."""

    def __init__(self, kind: str) -> None:
        super().__init__(
            code=f"E_{kind.upper()}_INVALID",
            category=ErrorCategory.EXPORT if kind == "export" else ErrorCategory.INPUT,
            message=f"The {kind} name is invalid or unsafe.",
            suggestion=(
                "Use 1-64 letters, numbers, spaces, dots, underscores, or hyphens; no paths."
            ),
        )


class PresetNotFoundError(ApplicationError):
    """A named preset does not exist."""

    def __init__(self) -> None:
        super().__init__(
            code="E_PRESET_NOT_FOUND",
            category=ErrorCategory.STATE,
            message="Preset not found.",
            suggestion="Enter /preset list to inspect saved presets.",
        )


class HistoryNotFoundError(ApplicationError):
    """A requested history ID does not exist."""

    def __init__(self) -> None:
        super().__init__(
            code="E_HISTORY_NOT_FOUND",
            category=ErrorCategory.STATE,
            message="History record not found.",
            suggestion="Enter /history to inspect saved run IDs.",
        )


class PersistenceError(ApplicationError):
    """A local research store failed without exposing local content."""

    def __init__(self, *, corrupt: bool = False) -> None:
        super().__init__(
            code="E_PERSISTENCE_CORRUPT" if corrupt else "E_PERSISTENCE",
            category=ErrorCategory.PERSISTENCE,
            message=(
                "The local research store is corrupt and was preserved."
                if corrupt
                else "The local research store operation could not be completed safely."
            ),
            suggestion="Close other application instances and inspect the local data directory.",
        )


class ExportWriteError(ApplicationError):
    """An atomic export could not be completed."""

    def __init__(self) -> None:
        super().__init__(
            code="E_EXPORT_WRITE",
            category=ErrorCategory.EXPORT,
            message="The export could not be written atomically.",
            suggestion="Check access and available space in the application export directory.",
        )


class CacheCategoryError(ApplicationError):
    """A cache category name is unknown."""

    def __init__(self) -> None:
        super().__init__(
            code="E_CACHE_CATEGORY",
            category=ErrorCategory.INPUT,
            message="Unknown cache category.",
            suggestion="Enter /cache status to list cache categories.",
        )
