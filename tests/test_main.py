"""Process startup tests."""

from __future__ import annotations

from io import StringIO
from pathlib import Path

from rich.console import Console

from stock_screener.main import build_argument_parser, main
from tests.helpers import FixedClock, SequenceReader


def test_version_output(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture

    status = main(["--version"], console=console)

    assert status == 0
    assert stream.getvalue() == "stockscreener 1.1.0\n"


def test_console_startup_in_deterministic_demo(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    status = main(["--demo"], console=console, clock=FixedClock())

    output = stream.getvalue()
    assert status == 0
    assert "Terms of Use version 2026-07-21 accepted." in output
    assert "Stock Screener 1.1.0" in output
    assert "Deterministic offline demo" in output
    assert "Choose how you want to use Nifi" in output
    assert "Welcome to Nifi" in output
    assert "Choose a data source" in output
    assert "Rapid Movers default conditions" in output
    assert "Screen complete" in output
    assert "MOVE details" in output
    assert "NIFI HOME" in output
    assert "Goodbye." in output


def test_injected_reader_uses_temporary_configuration(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("yes", "2", "/exit --yes"))

    status = main(
        [],
        console=console,
        reader=reader,
        configuration_directory=tmp_path,
        data_directory=tmp_path / "data",
        cache_directory=tmp_path / "cache",
        log_directory=tmp_path / "logs",
        clock=FixedClock(),
    )

    assert status == 0
    assert (tmp_path / "config.json").is_file()
    assert (tmp_path / "preferences.json").is_file()
    assert "Interactive command shell" in stream.getvalue()
    assert "Goodbye." in stream.getvalue()


def test_argument_parser_uses_expected_program_name() -> None:
    assert build_argument_parser().prog == "stockscreener"
