"""Preset, history, export, and cache command handlers."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.registry import EXPORT_FORMAT_NAMES, PRESET_SUBCOMMAND_NAMES
from stock_screener.domain.errors import CommandParseError

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_preset(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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


def handle_history(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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


def handle_save(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not 1 <= len(arguments) <= 2 or arguments[0].casefold() not in EXPORT_FORMAT_NAMES:
        raise CommandParseError("Use /save <csv|json> [safe-name].")
    return CommandOutcome(
        action=CommandAction.SAVE_EXPORT,
        export_format=arguments[0].casefold(),
        export_name=arguments[1] if len(arguments) == 2 else None,
    )


def handle_cache(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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
