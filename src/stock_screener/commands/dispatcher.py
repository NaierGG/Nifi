"""Reusable command registry and implemented slash-command handlers."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import get_close_matches
from types import MappingProxyType
from typing import Protocol

from stock_screener.application.context_models import (
    CommandAction,
    CommandHelp,
    CommandOutcome,
)
from stock_screener.commands.models import ParsedCommand
from stock_screener.domain.errors import CommandParseError, HelpTopicError, UnknownCommandError
from stock_screener.domain.limits import MAX_RESULT_LIMIT, MAX_TICKER_LENGTH
from stock_screener.domain.screening import MissingDataPolicy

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
            suggestion = self.suggest(command.name)
            raise UnknownCommandError(suggestion=suggestion)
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


def _require_no_arguments(command: str, arguments: tuple[str, ...]) -> None:
    if arguments:
        raise CommandParseError(f"/{command} does not accept arguments.")


def _handle_help(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    if len(arguments) > 1:
        raise CommandParseError("/help accepts at most one command name.")
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_HELP, help_items=registry.all_help())

    topic = arguments[0].casefold().removeprefix("/")
    definition = registry.get(topic)
    if definition is None:
        suggestion = registry.suggest(topic)
        message = suggestion or "Enter /help to list the available commands."
        raise HelpTopicError(suggestion=message)
    return CommandOutcome(
        action=CommandAction.SHOW_HELP,
        topic=topic,
        help_items=(definition.help_item(),),
    )


def _handle_terms(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("terms", arguments)
    return CommandOutcome(action=CommandAction.SHOW_TERMS)


def _handle_status(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("status", arguments)
    return CommandOutcome(action=CommandAction.SHOW_STATUS)


def _handle_start(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("start", arguments)
    return CommandOutcome(action=CommandAction.START_GUIDED)


def _handle_home(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("home", arguments)
    return CommandOutcome(action=CommandAction.SHOW_HOME)


def _handle_settings(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SETTINGS, settings_action="list")
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand == "get" and len(remaining) == 1:
        return CommandOutcome(
            action=CommandAction.SETTINGS,
            settings_action="get",
            setting_name=remaining[0],
        )
    if subcommand == "set" and len(remaining) == 2:
        return CommandOutcome(
            action=CommandAction.SETTINGS,
            settings_action="set",
            setting_name=remaining[0],
            setting_value=remaining[1],
        )
    if subcommand == "reset":
        if len(remaining) == 1:
            return CommandOutcome(
                action=CommandAction.SETTINGS,
                settings_action="reset",
                setting_name=remaining[0],
            )
        if (
            len(remaining) == 2
            and remaining[0].casefold() == "all"
            and remaining[1].casefold() == "--yes"
        ):
            return CommandOutcome(
                action=CommandAction.SETTINGS,
                settings_action="reset",
                setting_name="all",
                confirmation_bypass=True,
            )
    raise CommandParseError(
        "Use /settings, /settings get <name>, /settings set <name> <value>, "
        "or /settings reset <name|all> [--yes]."
    )


def _handle_filter(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        raise CommandParseError(
            "/filter requires add, edit, remove, or reset.",
        )
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand == "add":
        return CommandOutcome(action=CommandAction.FILTER_ADD, filter_tokens=remaining)
    if subcommand == "edit":
        if not remaining:
            raise CommandParseError("/filter edit requires a filter ID and replacement condition.")
        return CommandOutcome(
            action=CommandAction.FILTER_EDIT,
            filter_id=remaining[0],
            filter_tokens=remaining[1:],
        )
    if subcommand == "remove":
        if len(remaining) != 1:
            raise CommandParseError("/filter remove requires exactly one filter ID.")
        return CommandOutcome(action=CommandAction.FILTER_REMOVE, filter_id=remaining[0])
    if subcommand == "reset":
        if remaining:
            raise CommandParseError("/filter reset does not accept arguments in the MVP.")
        return CommandOutcome(action=CommandAction.FILTER_RESET)
    matches = get_close_matches(subcommand, FILTER_SUBCOMMAND_NAMES, n=1, cutoff=0.5)
    suggestion = f" Did you mean /filter {matches[0]}?" if matches else ""
    raise CommandParseError(f"Unknown /filter subcommand.{suggestion}")


def _handle_filters(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("filters", arguments)
    return CommandOutcome(action=CommandAction.SHOW_FILTERS)


def _handle_fields(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) > 1:
        raise CommandParseError("/fields accepts at most one category or field.")
    return CommandOutcome(
        action=CommandAction.SHOW_FIELDS,
        field_query=arguments[0] if arguments else None,
    )


def _handle_provider(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_PROVIDER)
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand == "list":
        _require_no_arguments("provider list", remaining)
        return CommandOutcome(action=CommandAction.PROVIDER_LIST)
    if subcommand == "select":
        if len(remaining) != 1:
            raise CommandParseError("/provider select requires exactly one provider name.")
        return CommandOutcome(
            action=CommandAction.PROVIDER_SELECT,
            provider_id=remaining[0],
        )
    if subcommand == "capabilities":
        _require_no_arguments("provider capabilities", remaining)
        return CommandOutcome(action=CommandAction.PROVIDER_CAPABILITIES)
    if subcommand == "probe":
        if (
            len(remaining) != 1
            or len(remaining[0]) > MAX_TICKER_LENGTH
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.\-]*", remaining[0]) is None
        ):
            raise CommandParseError("/provider probe requires exactly one valid ticker symbol.")
        return CommandOutcome(
            action=CommandAction.PROVIDER_PROBE,
            provider_symbol=remaining[0].upper(),
        )
    matches = get_close_matches(
        subcommand,
        PROVIDER_SUBCOMMAND_NAMES,
        n=1,
        cutoff=0.5,
    )
    suggestion = f" Did you mean /provider {matches[0]}?" if matches else ""
    raise CommandParseError(f"Unknown /provider subcommand.{suggestion}")


def _handle_apikey(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) != 1:
        raise CommandParseError(
            "/apikey requires exactly set, remove, or test; never include a key."
        )
    subcommand = arguments[0].casefold()
    actions = dict(
        zip(
            API_KEY_SUBCOMMAND_NAMES,
            (
                CommandAction.API_KEY_SET,
                CommandAction.API_KEY_REMOVE,
                CommandAction.API_KEY_TEST,
            ),
            strict=True,
        )
    )
    action = actions.get(subcommand)
    if action is None:
        matches = get_close_matches(subcommand, actions, n=1, cutoff=0.5)
        suggestion = f" Did you mean /apikey {matches[0]}?" if matches else ""
        raise CommandParseError(f"Unknown /apikey subcommand.{suggestion}")
    return CommandOutcome(action=action)


def _handle_usage(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("usage", arguments)
    return CommandOutcome(action=CommandAction.SHOW_USAGE)


def _handle_scan(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_SCAN)
    if arguments[0].casefold() == "list":
        if len(arguments) == 1:
            return CommandOutcome(action=CommandAction.SCAN_LIST)
        if len(arguments) == 2 and arguments[1].casefold() == "--available":
            return CommandOutcome(action=CommandAction.SCAN_LIST, scan_available_only=True)
        raise CommandParseError("/scan list accepts only the optional --available flag.")
    if len(arguments) > 2 or (len(arguments) == 2 and arguments[1].casefold() != "--defaults"):
        raise CommandParseError("Use /scan <strategy> [--defaults].")
    return CommandOutcome(
        action=CommandAction.SCAN_SELECT,
        strategy_id=arguments[0],
        replace_defaults=len(arguments) == 2,
    )


def _handle_run(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    universe_id: str | None = None
    limit: int | None = None
    missing: MissingDataPolicy | None = None
    allow_stale: bool | None = None
    refresh = False
    seen: set[str] = set()
    index = 0
    while index < len(arguments):
        option = arguments[index].casefold()
        if option in seen:
            raise CommandParseError(f"Duplicate /run option: {option}.")
        seen.add(option)
        if option in {"--allow-stale", "--refresh"}:
            if option == "--allow-stale":
                allow_stale = True
            refresh = refresh or option == "--refresh"
            index += 1
            continue
        if option not in {"--universe", "--limit", "--missing"} or index + 1 >= len(arguments):
            raise CommandParseError(
                "/run accepts --universe <id>, --limit <n>, --missing <exclude|include|show>, "
                "--allow-stale, and --refresh."
            )
        value = arguments[index + 1]
        if option == "--universe":
            if not value or len(value) > 120 or any(ord(item) < 32 for item in value):
                raise CommandParseError("The universe ID is invalid.")
            universe_id = value
        elif option == "--limit":
            try:
                limit = int(value)
            except ValueError:
                raise CommandParseError("/run --limit requires a whole number.") from None
            if not 1 <= limit <= MAX_RESULT_LIMIT:
                raise CommandParseError("/run --limit must be from 1 through 10000.")
        else:
            try:
                missing = MissingDataPolicy(value.casefold())
            except ValueError:
                raise CommandParseError(
                    "/run --missing must be exclude, include, or show."
                ) from None
        index += 2
    return CommandOutcome(
        action=CommandAction.RUN_SCREEN,
        universe_id=universe_id,
        run_limit=limit,
        missing_data_policy=missing,
        allow_stale=allow_stale,
        refresh=refresh,
    )


def _handle_results(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("results", arguments)
    return CommandOutcome(action=CommandAction.SHOW_RESULTS)


def _handle_next(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("next", arguments)
    return CommandOutcome(action=CommandAction.NEXT_RESULTS)


def _handle_previous(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("previous", arguments)
    return CommandOutcome(action=CommandAction.PREVIOUS_RESULTS)


def _handle_sort(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) != 2 or arguments[1].casefold() not in SORT_DIRECTION_NAMES:
        raise CommandParseError("Use /sort <field> <asc|desc>.")
    return CommandOutcome(
        action=CommandAction.SORT_RESULTS,
        result_field=arguments[0],
        sort_direction=arguments[1].casefold(),
    )


def _handle_columns(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_COLUMNS)
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand in COLUMN_SUBCOMMAND_NAMES[:2] and len(remaining) == 1:
        return CommandOutcome(
            action=(
                CommandAction.COLUMN_ADD if subcommand == "add" else CommandAction.COLUMN_REMOVE
            ),
            result_field=remaining[0],
        )
    if subcommand == "reset" and not remaining:
        return CommandOutcome(action=CommandAction.COLUMN_RESET)
    raise CommandParseError("Use /columns, /columns add <field>, remove <field>, or reset.")


def _handle_detail(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not 1 <= len(arguments) <= 2:
        raise CommandParseError(
            "Use /detail <ticker> [market|valuation|financials|technical|risks]."
        )
    ticker = arguments[0].upper()
    if len(ticker) > MAX_TICKER_LENGTH or re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]*", ticker) is None:
        raise CommandParseError("/detail requires a valid ticker symbol.")
    section = arguments[1].casefold() if len(arguments) == 2 else None
    if section is not None and section not in DETAIL_SECTION_NAMES:
        raise CommandParseError("Unknown detail section.")
    return CommandOutcome(
        action=CommandAction.SHOW_DETAIL,
        detail_ticker=ticker,
        detail_section=section,
    )


def _handle_preset(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        raise CommandParseError("/preset requires list, save, load, show, or delete.")
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand == "list" and not remaining:
        return CommandOutcome(action=CommandAction.PRESET, preset_action="list")
    if subcommand in PRESET_SUBCOMMAND_NAMES[1:] and len(remaining) == 1:
        return CommandOutcome(
            action=CommandAction.PRESET,
            preset_action=subcommand,
            preset_name=remaining[0],
        )
    raise CommandParseError("Use /preset <list|save|load|show|delete> [name].")


def _handle_history(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.HISTORY, history_action="list")
    if len(arguments) == 2 and arguments[0].casefold() in {
        "show",
        "rerun",
        "results",
        "delete",
    }:
        run_id = arguments[1].casefold()
        if re.fullmatch(r"[0-9a-f-]{4,36}", run_id) is None:
            raise CommandParseError("History IDs must be a UUID or an unambiguous UUID prefix.")
        return CommandOutcome(
            action=CommandAction.HISTORY,
            history_action=arguments[0].casefold(),
            history_id=run_id,
        )
    raise CommandParseError("Use /history [show|rerun|results|delete <id>].")


def _handle_save(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not 1 <= len(arguments) <= 2 or arguments[0].casefold() not in EXPORT_FORMAT_NAMES:
        raise CommandParseError("Use /save <csv|json> [safe-name].")
    return CommandOutcome(
        action=CommandAction.SAVE_EXPORT,
        export_format=arguments[0].casefold(),
        export_name=arguments[1] if len(arguments) == 2 else None,
    )


def _handle_cache(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) == 1 and arguments[0].casefold() == "status":
        return CommandOutcome(action=CommandAction.CACHE, cache_action="status")
    if arguments and arguments[0].casefold() == "clear" and len(arguments) <= 2:
        return CommandOutcome(
            action=CommandAction.CACHE,
            cache_action="clear",
            cache_category=arguments[1].casefold() if len(arguments) == 2 else None,
        )
    raise CommandParseError("Use /cache status or /cache clear [category].")


def _handle_clear(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    _require_no_arguments("clear", arguments)
    return CommandOutcome(action=CommandAction.CLEAR)


def _handle_exit(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    normalized = tuple(argument.casefold() for argument in arguments)
    if normalized not in ((), ("--yes",)):
        raise CommandParseError("/exit accepts only the optional --yes flag.")
    return CommandOutcome(
        action=CommandAction.EXIT,
        confirmation_bypass=normalized == ("--yes",),
    )


def create_command_registry() -> CommandRegistry:
    """Build the immutable guided-plus-advanced command registry."""

    return CommandRegistry(
        (
            CommandDefinition(
                name="start",
                usage="/start",
                description="Start the numbered guided screening workflow.",
                handler=_handle_start,
                group="Getting started",
            ),
            CommandDefinition(
                name="home",
                usage="/home",
                description="Show the current session dashboard and useful next actions.",
                handler=_handle_home,
                group="Getting started",
            ),
            CommandDefinition(
                name="scan",
                usage="/scan [list [--available]|<strategy> [--defaults]]",
                description="Inspect or load a versioned screening strategy.",
                handler=_handle_scan,
                group="Screening",
            ),
            CommandDefinition(
                name="run",
                usage=(
                    "/run [--universe <id>] [--limit <n>] "
                    "[--missing <exclude|include|show>] [--allow-stale] [--refresh]"
                ),
                description="Run the active strategy and inspect ranked local results.",
                handler=_handle_run,
                group="Screening",
            ),
            CommandDefinition(
                name="results",
                usage="/results",
                description="Show the active result page without changing its snapshot.",
                handler=_handle_results,
                group="Results",
            ),
            CommandDefinition(
                name="detail",
                usage="/detail <ticker> [market|valuation|financials|technical|risks]",
                description="Inspect one match with explanations, warnings, and provenance.",
                handler=_handle_detail,
                group="Results",
            ),
            CommandDefinition(
                name="help",
                usage="/help [command]",
                description="Show all commands or detailed help for one command.",
                handler=_handle_help,
                group="Getting started",
            ),
            CommandDefinition(
                name="terms",
                usage="/terms",
                description="Show the current local Terms of Use.",
                handler=_handle_terms,
                group="Application",
            ),
            CommandDefinition(
                name="status",
                usage="/status",
                description="Show non-sensitive application and consent status.",
                handler=_handle_status,
                group="Application",
            ),
            CommandDefinition(
                name="next",
                usage="/next",
                description="Show the next active result page.",
                handler=_handle_next,
                group="Results",
            ),
            CommandDefinition(
                name="previous",
                usage="/previous",
                description="Show the previous active result page.",
                handler=_handle_previous,
                group="Results",
            ),
            CommandDefinition(
                name="sort",
                usage="/sort <field> <asc|desc>",
                description="Sort the current result view with deterministic ties.",
                handler=_handle_sort,
                group="Results",
            ),
            CommandDefinition(
                name="columns",
                usage="/columns [add <field>|remove <field>|reset]",
                description="Inspect or change strategy-specific result columns.",
                handler=_handle_columns,
                group="Results",
            ),
            CommandDefinition(
                name="preset",
                usage="/preset <list|save|load|show|delete> [name]",
                description="Manage versioned, secret-free screening presets.",
                handler=_handle_preset,
                group="Saved research",
            ),
            CommandDefinition(
                name="history",
                usage="/history [show|rerun|results|delete <id>]",
                description="Inspect, reload, rerun, or delete sanitized run history.",
                handler=_handle_history,
                group="Saved research",
            ),
            CommandDefinition(
                name="save",
                usage="/save <csv|json> [safe-name]",
                description="Atomically export the active result to the local export directory.",
                handler=_handle_save,
                group="Saved research",
            ),
            CommandDefinition(
                name="cache",
                usage="/cache <status|clear [category]>",
                description="Inspect or clear normalized provider cache entries.",
                handler=_handle_cache,
                group="Application",
            ),
            CommandDefinition(
                name="filter",
                usage="/filter <add|edit|remove|reset> ...",
                description="Manage validated session-local AND filters.",
                handler=_handle_filter,
                group="Screening",
            ),
            CommandDefinition(
                name="filters",
                usage="/filters",
                description="List active filters and normalized values.",
                handler=_handle_filters,
                group="Screening",
            ),
            CommandDefinition(
                name="fields",
                usage="/fields [category-or-field]",
                description="List or inspect supported filter fields.",
                handler=_handle_fields,
                group="Screening",
            ),
            CommandDefinition(
                name="provider",
                usage="/provider [list|select <name>|capabilities|probe <symbol>]",
                description="Inspect or select a registered market-data provider.",
                handler=_handle_provider,
                group="Provider and security",
            ),
            CommandDefinition(
                name="apikey",
                usage="/apikey <set|remove|test>",
                description="Choose a provider and manage its key through non-echoing input.",
                handler=_handle_apikey,
                group="Provider and security",
            ),
            CommandDefinition(
                name="usage",
                usage="/usage",
                description="Show active-provider usage or rate-limit information.",
                handler=_handle_usage,
                group="Provider and security",
            ),
            CommandDefinition(
                name="settings",
                usage=("/settings [get <name>|set <name> <value>|reset <name|all> [--yes]]"),
                description="Inspect or update persistent non-secret user preferences.",
                handler=_handle_settings,
                group="Application",
            ),
            CommandDefinition(
                name="clear",
                usage="/clear",
                description="Clear the display without changing application state.",
                handler=_handle_clear,
                group="Application",
            ),
            CommandDefinition(
                name="exit",
                usage="/exit [--yes]",
                description="Exit the application cleanly.",
                handler=_handle_exit,
                group="Application",
            ),
        )
    )
