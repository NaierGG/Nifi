"""Command parser and registry tests."""

from __future__ import annotations

import pytest

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.commands.dispatcher import (
    CommandDefinition,
    CommandRegistry,
    create_command_registry,
)
from stock_screener.commands.models import ParsedCommand
from stock_screener.commands.parser import parse_command
from stock_screener.domain.errors import CommandParseError, HelpTopicError, UnknownCommandError
from stock_screener.domain.screening import MissingDataPolicy


def test_parser_normalizes_case_and_surrounding_whitespace() -> None:
    command = parse_command('   /HeLP   "StAtUs"   ')

    assert command == ParsedCommand(name="help", arguments=("StAtUs",))


@pytest.mark.parametrize("line", ["", "   "])
def test_parser_rejects_empty_input(line: str) -> None:
    with pytest.raises(CommandParseError, match="empty"):
        parse_command(line)


def test_parser_requires_slash_and_name() -> None:
    with pytest.raises(CommandParseError, match="begin"):
        parse_command("help")
    with pytest.raises(CommandParseError, match="name"):
        parse_command("/")


def test_parser_rejects_malformed_quoting() -> None:
    with pytest.raises(CommandParseError, match="quoting"):
        parse_command('/help "status')


def test_parser_rejects_excessive_length_and_control_characters() -> None:
    with pytest.raises(CommandParseError, match="too long"):
        parse_command("/" + "x" * 4096)
    with pytest.raises(CommandParseError, match="control"):
        parse_command("/help\x00")


def test_registry_lists_and_resolves_detailed_help_case_insensitively() -> None:
    registry = create_command_registry()

    general = registry.dispatch(parse_command("/help"))
    detailed = registry.dispatch(parse_command("/HELP TERMS"))

    assert general.action is CommandAction.SHOW_HELP
    assert [item.name for item in general.help_items] == [
        "start",
        "home",
        "scan",
        "run",
        "results",
        "detail",
        "help",
        "terms",
        "status",
        "next",
        "previous",
        "sort",
        "columns",
        "preset",
        "history",
        "save",
        "cache",
        "filter",
        "filters",
        "fields",
        "provider",
        "apikey",
        "usage",
        "settings",
        "clear",
        "exit",
    ]
    assert detailed.topic == "terms"
    assert detailed.help_items[0].usage == "/terms"


def test_registry_dispatches_shell_commands() -> None:
    registry = create_command_registry()

    assert registry.dispatch(parse_command("/terms")).action is CommandAction.SHOW_TERMS
    assert registry.dispatch(parse_command("/status")).action is CommandAction.SHOW_STATUS
    assert registry.dispatch(parse_command("/clear")).action is CommandAction.CLEAR
    assert registry.dispatch(parse_command("/exit --YES")).action is CommandAction.EXIT


def test_scan_and_run_command_forms_produce_typed_options() -> None:
    registry = create_command_registry()

    assert registry.dispatch(parse_command("/scan")).action is CommandAction.SHOW_SCAN
    assert registry.dispatch(parse_command("/scan list")).action is CommandAction.SCAN_LIST
    available = registry.dispatch(parse_command("/scan list --available"))
    selected = registry.dispatch(parse_command("/scan rapid --defaults"))
    run = registry.dispatch(
        parse_command(
            "/run --universe demo-us-equities --limit 25 --missing include --allow-stale --refresh"
        )
    )

    assert available.scan_available_only
    assert selected.strategy_id == "rapid"
    assert selected.replace_defaults
    assert run.universe_id == "demo-us-equities"
    assert run.run_limit == 25
    assert run.missing_data_policy is MissingDataPolicy.INCLUDE
    assert run.allow_stale
    assert run.refresh


@pytest.mark.parametrize(
    "command",
    [
        "/scan list extra",
        "/scan rapid wrong",
        "/run --refresh --refresh",
        "/run --limit",
        "/run --limit many",
        "/run --timeout 0",
        "/run --timeout 3601",
        "/run --timeout many",
        "/run --unknown value",
    ],
)
def test_scan_and_run_reject_malformed_options(command: str) -> None:
    with pytest.raises(CommandParseError):
        create_command_registry().dispatch(parse_command(command))


def test_run_accepts_a_bounded_total_timeout() -> None:
    outcome = create_command_registry().dispatch(parse_command("/run --timeout 45"))

    assert outcome.action is CommandAction.RUN_SCREEN
    assert outcome.run_budget_seconds == 45


def test_registry_dispatches_filter_and_field_commands() -> None:
    registry = create_command_registry()

    added = registry.dispatch(parse_command("/filter add market_cap >= 500M"))
    edited = registry.dispatch(parse_command("/filter edit f3 roe >= 15%"))
    removed = registry.dispatch(parse_command("/filter remove F3"))
    reset = registry.dispatch(parse_command("/filter reset"))
    fields = registry.dispatch(parse_command("/fields valuation"))

    assert added.action is CommandAction.FILTER_ADD
    assert added.filter_tokens == ("market_cap", ">=", "500M")
    assert edited.action is CommandAction.FILTER_EDIT
    assert edited.filter_id == "f3"
    assert edited.filter_tokens == ("roe", ">=", "15%")
    assert removed.action is CommandAction.FILTER_REMOVE
    assert removed.filter_id == "F3"
    assert reset.action is CommandAction.FILTER_RESET
    assert fields.action is CommandAction.SHOW_FIELDS
    assert fields.field_query == "valuation"


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("/filter", "requires add"),
        ("/filter edit", "requires a filter ID"),
        ("/filter remove", "exactly one"),
        ("/filter reset now", "does not accept"),
        ("/fields one two", "at most one"),
    ],
)
def test_filter_command_argument_errors(command: str, message: str) -> None:
    with pytest.raises(CommandParseError, match=message):
        create_command_registry().dispatch(parse_command(command))


def test_filter_subcommand_typo_suggests_safe_correction() -> None:
    with pytest.raises(CommandParseError, match="Did you mean /filter remove"):
        create_command_registry().dispatch(parse_command("/filter remvoe F1"))


def test_registry_dispatches_provider_credential_and_usage_commands() -> None:
    registry = create_command_registry()

    assert registry.dispatch(parse_command("/provider")).action is CommandAction.SHOW_PROVIDER
    assert registry.dispatch(parse_command("/provider list")).action is CommandAction.PROVIDER_LIST
    selected = registry.dispatch(parse_command("/provider select DeMo"))
    assert selected.action is CommandAction.PROVIDER_SELECT
    assert selected.provider_id == "DeMo"
    assert (
        registry.dispatch(parse_command("/provider capabilities")).action
        is CommandAction.PROVIDER_CAPABILITIES
    )
    probe = registry.dispatch(parse_command("/provider probe aapl"))
    assert probe.action is CommandAction.PROVIDER_PROBE
    assert probe.provider_symbol == "AAPL"
    assert registry.dispatch(parse_command("/apikey set")).action is CommandAction.API_KEY_SET
    assert registry.dispatch(parse_command("/apikey remove")).action is CommandAction.API_KEY_REMOVE
    assert registry.dispatch(parse_command("/apikey test")).action is CommandAction.API_KEY_TEST
    assert registry.dispatch(parse_command("/usage")).action is CommandAction.SHOW_USAGE


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("/provider list extra", "does not accept"),
        ("/provider select", "exactly one"),
        ("/provider capabilities demo", "does not accept"),
        ("/provider probe", "one valid ticker"),
        ("/provider probe AAPL extra", "one valid ticker"),
        ("/provider probe bad/ticker", "one valid ticker"),
        ("/apikey", "exactly set"),
        ("/apikey set inline-secret", "never include a key"),
        ("/usage now", "does not accept"),
    ],
)
def test_provider_command_argument_errors_do_not_echo_values(
    command: str,
    message: str,
) -> None:
    with pytest.raises(CommandParseError, match=message) as captured:
        create_command_registry().dispatch(parse_command(command))

    assert "inline-secret" not in str(captured.value)


def test_provider_and_apikey_subcommand_typos_are_suggested() -> None:
    with pytest.raises(CommandParseError, match="/provider capabilities"):
        create_command_registry().dispatch(parse_command("/provider capabilites"))
    with pytest.raises(CommandParseError, match="/apikey remove"):
        create_command_registry().dispatch(parse_command("/apikey remvoe"))


def test_unknown_command_suggests_closest_registered_name_without_echo() -> None:
    registry = create_command_registry()

    with pytest.raises(UnknownCommandError) as captured:
        registry.dispatch(parse_command("/statsu"))

    assert captured.value.suggestion == "Did you mean /status?"
    assert "statsu" not in str(captured.value)


def test_unrelated_unknown_command_uses_general_help() -> None:
    with pytest.raises(UnknownCommandError) as captured:
        create_command_registry().dispatch(parse_command("/zzzzzz"))

    assert captured.value.suggestion == "Enter /help to see the available commands."


def test_help_rejects_invalid_arguments_and_suggests_topic() -> None:
    registry = create_command_registry()
    with pytest.raises(CommandParseError, match="at most one"):
        registry.dispatch(parse_command("/help terms status"))
    with pytest.raises(HelpTopicError) as captured:
        registry.dispatch(parse_command("/help statsu"))

    assert captured.value.suggestion == "Did you mean /status?"


@pytest.mark.parametrize("command", ["/terms now", "/status now", "/clear now"])
def test_no_argument_commands_reject_arguments(command: str) -> None:
    with pytest.raises(CommandParseError, match="does not accept"):
        create_command_registry().dispatch(parse_command(command))


def test_exit_accepts_only_optional_yes() -> None:
    registry = create_command_registry()
    assert registry.dispatch(parse_command("/exit")).action is CommandAction.EXIT
    with pytest.raises(CommandParseError, match="optional --yes"):
        registry.dispatch(parse_command("/exit --force"))


def test_registry_rejects_duplicate_names() -> None:
    def handler(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
        del arguments, registry
        return CommandOutcome(action=CommandAction.EXIT)

    definition = CommandDefinition("exit", "/exit", "Exit.", handler)
    with pytest.raises(ValueError, match="Duplicate"):
        CommandRegistry((definition, definition))
