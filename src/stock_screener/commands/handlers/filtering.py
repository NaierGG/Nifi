"""Filter and field command handlers."""

from __future__ import annotations

from difflib import get_close_matches
from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.handlers.common import require_no_arguments
from stock_screener.commands.registry import FILTER_SUBCOMMAND_NAMES
from stock_screener.domain.errors import CommandParseError

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_filter(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        raise CommandParseError("/filter requires add, edit, remove, or reset.")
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


def handle_filters(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("filters", arguments)
    return CommandOutcome(action=CommandAction.SHOW_FILTERS)


def handle_fields(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) > 1:
        raise CommandParseError("/fields accepts at most one category or field.")
    return CommandOutcome(
        action=CommandAction.SHOW_FIELDS,
        field_query=arguments[0] if arguments else None,
    )
