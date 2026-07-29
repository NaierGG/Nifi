"""Immutable slash-command metadata registry and composition."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import get_close_matches
from types import MappingProxyType
from typing import Protocol

from stock_screener.application.context_models import CommandHelp, CommandOutcome
from stock_screener.commands.models import ParsedCommand
from stock_screener.domain.errors import UnknownCommandError

FILTER_SUBCOMMAND_NAMES = ("add", "edit", "remove", "reset")
PROVIDER_SUBCOMMAND_NAMES = ("list", "select", "capabilities", "probe")
PRESET_SUBCOMMAND_NAMES = ("list", "save", "load", "show", "delete")
COLUMN_SUBCOMMAND_NAMES = ("add", "remove", "reset")
SETTING_SUBCOMMAND_NAMES = ("get", "set", "reset")
DETAIL_SECTION_NAMES = ("market", "valuation", "financials", "technical", "risks")
EXPORT_FORMAT_NAMES = ("csv", "json")
SORT_DIRECTION_NAMES = ("asc", "desc")
API_KEY_SUBCOMMAND_NAMES = ("set", "remove", "test")


class CommandHandler(Protocol):
    """Handler contract used by immutable command definitions."""

    def __call__(
        self,
        arguments: tuple[str, ...],
        registry: CommandRegistry,
    ) -> CommandOutcome:
        """Validate arguments and produce a rendering-independent outcome."""


@dataclass(frozen=True, slots=True)
class CommandDefinition:
    """One registered slash command and its safe help metadata."""

    name: str
    usage: str
    description: str
    handler: CommandHandler
    group: str = "Application"

    def help_item(self) -> CommandHelp:
        """Return validated metadata for terminal rendering."""

        return CommandHelp(
            name=self.name,
            usage=self.usage,
            description=self.description,
            group=self.group,
        )


class CommandRegistry:
    """Resolve, suggest, document, and dispatch slash commands."""

    def __init__(self, definitions: Sequence[CommandDefinition]) -> None:
        by_name: dict[str, CommandDefinition] = {}
        for definition in definitions:
            normalized = definition.name.casefold()
            if normalized in by_name:
                raise ValueError(f"Duplicate command registration: {normalized}")
            by_name[normalized] = definition
        self._definitions = MappingProxyType(by_name)

    def dispatch(self, command: ParsedCommand) -> CommandOutcome:
        """Dispatch a normalized command or raise a safe suggested error."""

        definition = self._definitions.get(command.name)
        if definition is None:
            raise UnknownCommandError(suggestion=self.suggest(command.name))
        return definition.handler(command.arguments, self)

    def get(self, name: str) -> CommandDefinition | None:
        """Resolve a case-insensitive command name."""

        return self._definitions.get(name.casefold().removeprefix("/"))

    def all_help(self) -> tuple[CommandHelp, ...]:
        """Return help metadata in registration order."""

        return tuple(definition.help_item() for definition in self._definitions.values())

    def suggest(self, name: str) -> str | None:
        """Return a safe suggestion containing only a registered command name."""

        matches = get_close_matches(name.casefold(), self._definitions.keys(), n=1, cutoff=0.55)
        if not matches:
            return None
        return f"Did you mean /{matches[0]}?"


def create_command_registry() -> CommandRegistry:
    """Build the immutable guided-plus-advanced command registry."""

    from stock_screener.commands.handlers.application import (
        handle_clear,
        handle_exit,
        handle_help,
        handle_home,
        handle_settings,
        handle_start,
        handle_status,
        handle_terms,
    )
    from stock_screener.commands.handlers.filtering import (
        handle_fields,
        handle_filter,
        handle_filters,
    )
    from stock_screener.commands.handlers.persistence import (
        handle_cache,
        handle_history,
        handle_preset,
        handle_save,
    )
    from stock_screener.commands.handlers.provider import (
        handle_apikey,
        handle_provider,
        handle_usage,
    )
    from stock_screener.commands.handlers.results import (
        handle_columns,
        handle_detail,
        handle_next,
        handle_previous,
        handle_results,
        handle_sort,
    )
    from stock_screener.commands.handlers.screening import handle_run, handle_scan

    return CommandRegistry(
        (
            CommandDefinition(
                "start",
                "/start",
                "Start the numbered guided screening workflow.",
                handle_start,
                "Getting started",
            ),
            CommandDefinition(
                "home",
                "/home",
                "Show the current session dashboard and useful next actions.",
                handle_home,
                "Getting started",
            ),
            CommandDefinition(
                "scan",
                "/scan [list [--available]|<strategy> [--defaults]]",
                "Inspect or load a versioned screening strategy.",
                handle_scan,
                "Screening",
            ),
            CommandDefinition(
                "run",
                (
                    "/run [--universe <id>] [--limit <n>] "
                    "[--missing <exclude|include|show>] [--timeout <seconds>] "
                    "[--allow-stale] [--refresh]"
                ),
                "Run the active strategy and inspect ranked local results.",
                handle_run,
                "Screening",
            ),
            CommandDefinition(
                "results",
                "/results",
                "Show the active result page without changing its snapshot.",
                handle_results,
                "Results",
            ),
            CommandDefinition(
                "detail",
                "/detail <ticker> [market|valuation|financials|technical|risks]",
                "Inspect one match with explanations, warnings, and provenance.",
                handle_detail,
                "Results",
            ),
            CommandDefinition(
                "help",
                "/help [command]",
                "Show all commands or detailed help for one command.",
                handle_help,
                "Getting started",
            ),
            CommandDefinition(
                "terms", "/terms", "Show the current local Terms of Use.", handle_terms
            ),
            CommandDefinition(
                "status",
                "/status",
                "Show non-sensitive application and consent status.",
                handle_status,
            ),
            CommandDefinition(
                "next", "/next", "Show the next active result page.", handle_next, "Results"
            ),
            CommandDefinition(
                "previous",
                "/previous",
                "Show the previous active result page.",
                handle_previous,
                "Results",
            ),
            CommandDefinition(
                "sort",
                "/sort <field> <asc|desc>",
                "Sort the current result view with deterministic ties.",
                handle_sort,
                "Results",
            ),
            CommandDefinition(
                "columns",
                "/columns [add <field>|remove <field>|reset]",
                "Inspect or change strategy-specific result columns.",
                handle_columns,
                "Results",
            ),
            CommandDefinition(
                "preset",
                "/preset <list|save|load|show|delete> [name]",
                "Manage versioned, secret-free screening presets.",
                handle_preset,
                "Saved research",
            ),
            CommandDefinition(
                "history",
                "/history [show|rerun|results|delete <id>]",
                "Inspect, reload, rerun, or delete sanitized run history.",
                handle_history,
                "Saved research",
            ),
            CommandDefinition(
                "save",
                "/save <csv|json> [safe-name]",
                "Atomically export the active result to the local export directory.",
                handle_save,
                "Saved research",
            ),
            CommandDefinition(
                "cache",
                "/cache <status|clear [category]>",
                "Inspect or clear normalized provider cache entries.",
                handle_cache,
            ),
            CommandDefinition(
                "filter",
                "/filter <add|edit|remove|reset> ...",
                "Manage validated session-local AND filters.",
                handle_filter,
                "Screening",
            ),
            CommandDefinition(
                "filters",
                "/filters",
                "List active filters and normalized values.",
                handle_filters,
                "Screening",
            ),
            CommandDefinition(
                "fields",
                "/fields [category-or-field]",
                "List or inspect supported filter fields.",
                handle_fields,
                "Screening",
            ),
            CommandDefinition(
                "provider",
                "/provider [list|select <name>|capabilities|probe <symbol>]",
                "Inspect or select a registered market-data provider.",
                handle_provider,
                "Provider and security",
            ),
            CommandDefinition(
                "apikey",
                "/apikey <set|remove|test>",
                "Choose a provider and manage its key through non-echoing input.",
                handle_apikey,
                "Provider and security",
            ),
            CommandDefinition(
                "usage",
                "/usage",
                "Show active-provider usage or rate-limit information.",
                handle_usage,
                "Provider and security",
            ),
            CommandDefinition(
                "settings",
                "/settings [get <name>|set <name> <value>|reset <name|all> [--yes]]",
                "Inspect or update persistent non-secret user preferences.",
                handle_settings,
            ),
            CommandDefinition(
                "clear", "/clear", "Clear the display without changing state.", handle_clear
            ),
            CommandDefinition(
                "exit", "/exit [--yes]", "Exit the application cleanly.", handle_exit
            ),
        )
    )
