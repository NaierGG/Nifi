"""Result navigation, sorting, and detail command handlers."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.handlers.common import require_no_arguments
from stock_screener.commands.registry import (
    COLUMN_SUBCOMMAND_NAMES,
    DETAIL_SECTION_NAMES,
    SORT_DIRECTION_NAMES,
)
from stock_screener.domain.errors import CommandParseError
from stock_screener.domain.limits import MAX_TICKER_LENGTH

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_results(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("results", arguments)
    return CommandOutcome(action=CommandAction.SHOW_RESULTS)


def handle_next(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("next", arguments)
    return CommandOutcome(action=CommandAction.NEXT_RESULTS)


def handle_previous(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("previous", arguments)
    return CommandOutcome(action=CommandAction.PREVIOUS_RESULTS)


def handle_sort(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if len(arguments) != 2 or arguments[1].casefold() not in SORT_DIRECTION_NAMES:
        raise CommandParseError("Use /sort <field> <asc|desc>.")
    return CommandOutcome(
        action=CommandAction.SORT_RESULTS,
        result_field=arguments[0],
        sort_direction=arguments[1].casefold(),
    )


def handle_columns(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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


def handle_detail(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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
