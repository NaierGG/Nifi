"""Bounded, registry-derived slash-command completion metadata."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.context import SessionState
from stock_screener.application.preferences import PreferenceService
from stock_screener.application.presets import PresetService
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.application.results import SPECIAL_FIELDS
from stock_screener.commands.dispatcher import (
    API_KEY_SUBCOMMAND_NAMES,
    COLUMN_SUBCOMMAND_NAMES,
    DETAIL_SECTION_NAMES,
    EXPORT_FORMAT_NAMES,
    FILTER_SUBCOMMAND_NAMES,
    PRESET_SUBCOMMAND_NAMES,
    PROVIDER_SUBCOMMAND_NAMES,
    SETTING_SUBCOMMAND_NAMES,
    SORT_DIRECTION_NAMES,
    CommandRegistry,
)
from stock_screener.domain.errors import ApplicationError
from stock_screener.domain.limits import (
    MAX_COMPLETION_CANDIDATES,
    MAX_COMPLETION_DESCRIPTION_LENGTH,
)
from stock_screener.domain.preferences import PreferenceName
from stock_screener.domain.text import sanitize_untrusted_text
from stock_screener.filters.registry import MetricRegistry
from stock_screener.strategies.registry import StrategyRegistry


@dataclass(frozen=True, slots=True)
class CompletionCandidate:
    """One safe display/completion value."""

    value: str
    description: str = ""

    def __post_init__(self) -> None:
        safe_value = sanitize_untrusted_text(self.value).strip()
        safe_description = sanitize_untrusted_text(self.description).strip()
        if not safe_value or any(character.isspace() for character in safe_value):
            raise ValueError("completion values must be non-empty single tokens")
        object.__setattr__(self, "value", safe_value)
        object.__setattr__(
            self,
            "description",
            safe_description[:MAX_COMPLETION_DESCRIPTION_LENGTH],
        )


@dataclass(frozen=True, slots=True)
class CompletionContext:
    """Immutable local metadata consulted while a user types."""

    commands: tuple[CompletionCandidate, ...] = ()
    strategies: tuple[CompletionCandidate, ...] = ()
    providers: tuple[CompletionCandidate, ...] = ()
    metrics: tuple[CompletionCandidate, ...] = ()
    metric_operators: tuple[tuple[str, tuple[CompletionCandidate, ...]], ...] = ()
    tickers: tuple[CompletionCandidate, ...] = ()
    presets: tuple[CompletionCandidate, ...] = ()
    settings: tuple[CompletionCandidate, ...] = ()
    setting_values: tuple[tuple[str, tuple[CompletionCandidate, ...]], ...] = ()
    result_fields: tuple[CompletionCandidate, ...] = ()

    def operators_for(self, metric_name: str) -> tuple[CompletionCandidate, ...]:
        """Return the valid operators for one canonical metric."""

        normalized = metric_name.strip().casefold().replace("-", "_")
        return dict(self.metric_operators).get(normalized, ())

    def values_for(self, setting_name: str) -> tuple[CompletionCandidate, ...]:
        """Return valid values for one setting."""

        return dict(self.setting_values).get(setting_name.strip().casefold(), ())


def build_completion_context(
    *,
    state: SessionState,
    commands: CommandRegistry,
    strategies: StrategyRegistry,
    providers: ProviderRegistry,
    metrics: MetricRegistry,
    preferences: PreferenceService,
    presets: PresetService,
) -> CompletionContext:
    """Project current local registries/state into a bounded completion snapshot."""

    command_items = tuple(
        CompletionCandidate(f"/{item.name}", item.description) for item in commands.all_help()
    )
    strategy_items = tuple(
        CompletionCandidate(item.strategy_id, item.description) for item in strategies.all()
    )
    provider_items = tuple(
        CompletionCandidate(
            provider.descriptor().provider_id,
            provider.descriptor().description,
        )
        for provider in providers.all()
    )
    metric_items = tuple(
        CompletionCandidate(item.canonical_name, item.display_name) for item in metrics.all()
    )
    operator_items = tuple(
        (
            item.canonical_name,
            tuple(CompletionCandidate(operator.value) for operator in item.allowed_operators),
        )
        for item in metrics.all()
    )
    ticker_items: tuple[CompletionCandidate, ...] = ()
    if state.last_screening_result is not None:
        ticker_items = tuple(
            CompletionCandidate(
                match.stock.identity.symbol,
                match.stock.identity.name or "",
            )
            for match in state.last_screening_result.matches
        )
    try:
        preset_items = tuple(CompletionCandidate(item.name) for item in presets.list())
    except ApplicationError:
        preset_items = ()
    setting_items = tuple(CompletionCandidate(item.value) for item in PreferenceName)
    setting_values = tuple(
        (
            name.value,
            tuple(CompletionCandidate(value) for value in preferences.allowed_values(name)),
        )
        for name in PreferenceName
    )
    result_fields = tuple(
        CompletionCandidate(value)
        for value in (
            *sorted(SPECIAL_FIELDS),
            *(item.canonical_name for item in metrics.all()),
        )
    )
    return CompletionContext(
        commands=command_items[:MAX_COMPLETION_CANDIDATES],
        strategies=strategy_items[:MAX_COMPLETION_CANDIDATES],
        providers=provider_items[:MAX_COMPLETION_CANDIDATES],
        metrics=metric_items[:MAX_COMPLETION_CANDIDATES],
        metric_operators=operator_items[:MAX_COMPLETION_CANDIDATES],
        tickers=ticker_items[:MAX_COMPLETION_CANDIDATES],
        presets=preset_items[:MAX_COMPLETION_CANDIDATES],
        settings=setting_items[:MAX_COMPLETION_CANDIDATES],
        setting_values=setting_values[:MAX_COMPLETION_CANDIDATES],
        result_fields=result_fields[:MAX_COMPLETION_CANDIDATES],
    )


FILTER_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in FILTER_SUBCOMMAND_NAMES)
PROVIDER_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in PROVIDER_SUBCOMMAND_NAMES)
PRESET_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in PRESET_SUBCOMMAND_NAMES)
SETTING_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in SETTING_SUBCOMMAND_NAMES)
COLUMN_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in COLUMN_SUBCOMMAND_NAMES)
DETAIL_SECTIONS = tuple(CompletionCandidate(value) for value in DETAIL_SECTION_NAMES)
EXPORT_FORMATS = tuple(CompletionCandidate(value) for value in EXPORT_FORMAT_NAMES)
SORT_DIRECTIONS = tuple(CompletionCandidate(value) for value in SORT_DIRECTION_NAMES)
API_KEY_SUBCOMMANDS = tuple(CompletionCandidate(value) for value in API_KEY_SUBCOMMAND_NAMES)


def candidates_for(text: str, context: CompletionContext) -> tuple[CompletionCandidate, ...]:
    """Return context-sensitive candidates without evaluating command text."""

    before = sanitize_untrusted_text(text)
    stripped = before.lstrip()
    if not stripped.startswith("/"):
        return ()
    trailing_space = bool(before) and before[-1].isspace()
    tokens = stripped.split()
    if not tokens:
        return context.commands
    if len(tokens) == 1 and not trailing_space:
        return context.commands

    command = tokens[0].casefold()
    position = len(tokens) if trailing_space else len(tokens) - 1
    if command == "/scan" and position == 1:
        return (*context.strategies, CompletionCandidate("list"))
    if command == "/provider":
        if position == 1:
            return PROVIDER_SUBCOMMANDS
        if (
            position == 2
            and len(tokens) > 1
            and tokens[1].casefold() == PROVIDER_SUBCOMMAND_NAMES[1]
        ):
            return context.providers
    if command == "/filter":
        if position == 1:
            return FILTER_SUBCOMMANDS
        if len(tokens) > 1 and tokens[1].casefold() == FILTER_SUBCOMMAND_NAMES[0]:
            if position == 2:
                return context.metrics
            if position == 3 and len(tokens) > 2:
                return context.operators_for(tokens[2])
    if command == "/detail":
        if position == 1:
            return context.tickers
        if position == 2:
            return DETAIL_SECTIONS
    if command == "/preset":
        if position == 1:
            return PRESET_SUBCOMMANDS
        if (
            position == 2
            and len(tokens) > 1
            and tokens[1].casefold() in PRESET_SUBCOMMAND_NAMES[2:]
        ):
            return context.presets
    if command == "/settings":
        if position == 1:
            return SETTING_SUBCOMMANDS
        if len(tokens) > 1 and tokens[1].casefold() in SETTING_SUBCOMMAND_NAMES:
            if position == 2:
                return context.settings
            if (
                position == 3
                and tokens[1].casefold() == SETTING_SUBCOMMAND_NAMES[1]
                and len(tokens) > 2
            ):
                return context.values_for(tokens[2])
    if command == "/save" and position == 1:
        return EXPORT_FORMATS
    if command == "/apikey" and position == 1:
        return API_KEY_SUBCOMMANDS
    if command == "/sort":
        if position == 1:
            return context.result_fields
        if position == 2:
            return SORT_DIRECTIONS
    if command == "/columns":
        if position == 1:
            return COLUMN_SUBCOMMANDS
        if (
            position == 2
            and len(tokens) > 1
            and tokens[1].casefold() in COLUMN_SUBCOMMAND_NAMES[:2]
        ):
            return context.result_fields
    return ()
