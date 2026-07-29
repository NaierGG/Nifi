"""Provider and credential command handlers."""

from __future__ import annotations

import re
from difflib import get_close_matches
from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.handlers.common import require_no_arguments
from stock_screener.commands.registry import (
    API_KEY_SUBCOMMAND_NAMES,
    PROVIDER_SUBCOMMAND_NAMES,
)
from stock_screener.domain.errors import CommandParseError
from stock_screener.domain.limits import MAX_TICKER_LENGTH

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_provider(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_PROVIDER)
    subcommand = arguments[0].casefold()
    remaining = arguments[1:]
    if subcommand == "list":
        require_no_arguments("provider list", remaining)
        return CommandOutcome(action=CommandAction.PROVIDER_LIST)
    if subcommand == "select":
        if len(remaining) != 1:
            raise CommandParseError("/provider select requires exactly one provider name.")
        return CommandOutcome(action=CommandAction.PROVIDER_SELECT, provider_id=remaining[0])
    if subcommand == "capabilities":
        require_no_arguments("provider capabilities", remaining)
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
    matches = get_close_matches(subcommand, PROVIDER_SUBCOMMAND_NAMES, n=1, cutoff=0.5)
    suggestion = f" Did you mean /provider {matches[0]}?" if matches else ""
    raise CommandParseError(f"Unknown /provider subcommand.{suggestion}")


def handle_apikey(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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


def handle_usage(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("usage", arguments)
    return CommandOutcome(action=CommandAction.SHOW_USAGE)
