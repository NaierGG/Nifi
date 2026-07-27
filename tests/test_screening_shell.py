"""Interactive /scan and /run acceptance tests."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from tests.helpers import SequenceReader, application_context, shell_for


def test_scan_list_select_and_run_demo_strategy(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan list --available",
            "/scan rapid",
            "/scan",
            "/run --limit 5 --missing exclude",
            "/status",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "MVP screening strategies" in output
    assert "Loaded strategy: Rapid Movers (rapid-movers v1.0.0)" in output
    assert "Active screening strategy" in output
    assert "Run COMPLETED" in output
    assert "MOVE" in output
    assert "rapid-movers v1.0.0 results" in output
    assert "Momentum Score v1.0.0" in output
    assert "experimental deterministic heuristic" in output
    assert "100%" in output
    assert "SCORE_DAILY_MOVE" in output
    assert "HIGH_VOLATILITY" in output
    assert "Screening execution" in output
    assert "Available" in output


def test_declined_strategy_replacement_preserves_filters_and_session(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/filter add price > 10",
            "/scan growth",
            "No",
            "/filters",
            "/scan",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_CONFIRMATION_DECLINED]" in output
    assert "F1" in output
    assert "price" in output
    assert "No screening strategy is selected." in output
    assert reader.choice_prompts[0] == "Replace active filters with strategy defaults? [Yes/No]: "


def test_invalid_confirmation_retries_then_loads_defaults(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/filter add price > 10",
            "/scan value --defaults",
            "maybe",
            "Y",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Please answer Yes, Y, No, or N." in output
    assert "Loaded strategy: Undervalued" in output
    assert "Replaced 1 active filter" in output
    assert "trailing_pe" in output


def test_show_policy_renders_missing_review_separately(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/filter add trailing_pe <= 20",
            "/scan custom",
            "/run --missing show",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "matched 2" in output
    assert "shown missing 7" in output
    assert "Missing-data review (not ranked)" in output
    assert "shown_missing" in output


def test_run_and_scan_errors_do_not_terminate_shell(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/run",
            "/scan rapdi",
            "/run --missing maybe",
            "/run --limit 0",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_STRATEGY_NOT_SELECTED]" in output
    assert "[E_STRATEGY_UNKNOWN]" in output
    assert output.count("[E_COMMAND_PARSE]") == 2
    assert "Goodbye." in output
