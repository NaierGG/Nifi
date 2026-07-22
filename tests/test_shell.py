"""Interactive shell behavior tests after current consent exists."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from tests.helpers import SequenceReader, application_context, shell_for


def test_help_terms_status_then_exit(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture
    reader = SequenceReader(("/help", "/terms", "/status", "/exit"))

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "/help [command]" in output
    assert "/terms" in output
    assert "/status" in output
    assert "LOCAL TERMS" in output
    assert "Application status" in output
    assert "Terms accepted" in output
    assert "Goodbye." in output


def test_detailed_help_is_rendered(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture

    assert (
        shell_for(application_context(console)).run(SequenceReader(("/help TERMS", "/exit"))) == 0
    )

    output = stream.getvalue()
    assert "Help: /terms" in output
    assert "Show the current local Terms of Use." in output


def test_exit_stops_without_reading_another_command(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("/exit", "/not-read"))

    assert shell_for(application_context(console)).run(reader) == 0

    assert reader.position == 1
    assert "Goodbye." in stream.getvalue()


def test_unsupported_command_suggests_and_session_continues(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("/statsu", "/exit"))

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_COMMAND_UNKNOWN] Unknown command." in output
    assert "Did you mean /status?" in output
    assert "statsu" not in output
    assert "Goodbye." in output


def test_keyboard_interruption_returns_to_prompt(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader((KeyboardInterrupt(), "/exit"))

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Interrupted. Enter /exit to quit." in output
    assert "Goodbye." in output


def test_end_of_input_exits_cleanly(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture

    assert shell_for(application_context(console)).run(SequenceReader(())) == 0

    assert "End of input. Exiting." in stream.getvalue()


def test_blank_input_is_ignored(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture

    assert shell_for(application_context(console)).run(SequenceReader(("  ", "/exit"))) == 0

    assert "E_COMMAND" not in stream.getvalue()


def test_command_error_does_not_terminate_session(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("status", "/terms extra", "/exit"))

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_COMMAND_PARSE] Commands must begin with '/'." in output
    assert "/terms does not accept arguments." in output
    assert "Goodbye." in output


def test_clear_command_has_redirected_output_fallback(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    assert shell_for(application_context(console)).run(SequenceReader(("/clear", "/exit"))) == 0

    assert "\n\nGoodbye." in stream.getvalue()


def test_filter_lifecycle_and_fields_are_rendered(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/filter add marketcap >= 500M",
            "/filter add roe >= 15%",
            "/filters",
            "/filter edit f1 price between 1 10",
            "/filter remove F2",
            "/filters",
            "/fields valuation",
            "/fields rsi14",
            "/filter reset",
            "/filters",
            "/status",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Added F1: market_cap >= 500000000" in output
    assert "Added F2: roe >= 15% (canonical 0.15)" in output
    assert "Updated F1: price between 1 and 10" in output
    assert "Removed F2: roe >= 15% (canonical 0.15)" in output
    assert "Active filters - Combination: AND" in output
    assert "Supported filter fields" in output
    assert "Filter field: rsi14" in output
    assert "Provider capability" in output
    assert "Reset active filters: 1 removed" in output
    assert "No active filters. Combination remains AND." in output
    assert "Active filters" in output
    assert "0" in output


def test_filter_errors_suggest_and_do_not_terminate_session(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/filter add revenuee >= 10%",
            "/filter add relative_volum >= 2",
            "/filter add price > NaN",
            "/filter remove F99",
            "/fields techncal",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_FILTER_METRIC] Unknown filter field." in output
    assert "Did you mean revenue_growth_yoy?" in output
    assert "Did you mean relative_volume?" in output
    assert "[E_FILTER_VALUE] NaN and infinity are not valid filter values." in output
    assert "[E_FILTER_NOT_FOUND] Active filter ID was not found." in output
    assert "Did you mean technical?" in output
    assert "Goodbye." in output


def test_filter_commands_are_case_insensitive_and_ignore_surrounding_whitespace(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("  /FiLtEr AdD PRICE <= 5  ", "/FiLtErS", "/EXIT"))

    assert shell_for(application_context(console)).run(reader) == 0

    assert "Added F1: price <= 5" in stream.getvalue()
