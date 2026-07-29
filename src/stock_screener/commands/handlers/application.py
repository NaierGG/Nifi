"""Application, discovery, and preference command handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.handlers.common import require_no_arguments
from stock_screener.domain.errors import CommandParseError, HelpTopicError

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_help(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    """Render registry-derived help for all commands or one topic."""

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


def handle_terms(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("terms", arguments)
    return CommandOutcome(action=CommandAction.SHOW_TERMS)


def handle_status(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("status", arguments)
    return CommandOutcome(action=CommandAction.SHOW_STATUS)


def handle_start(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("start", arguments)
    return CommandOutcome(action=CommandAction.START_GUIDED)


def handle_home(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("home", arguments)
    return CommandOutcome(action=CommandAction.SHOW_HOME)


def handle_settings(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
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


def handle_clear(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    require_no_arguments("clear", arguments)
    return CommandOutcome(action=CommandAction.CLEAR)


def handle_exit(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    normalized = tuple(argument.casefold() for argument in arguments)
    if normalized not in ((), ("--yes",)):
        raise CommandParseError("/exit accepts only the optional --yes flag.")
    return CommandOutcome(
        action=CommandAction.EXIT,
        confirmation_bypass=normalized == ("--yes",),
    )
