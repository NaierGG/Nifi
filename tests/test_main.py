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
    assert stream.getvalue() == "stockscreener 1.0.0\n"


def test_console_startup_in_deterministic_demo(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    status = main(["--demo"], console=console, clock=FixedClock())

    output = stream.getvalue()
    assert status == 0
    assert "Terms of Use version 2026-07-21 accepted." in output
    assert "Stock Screener 1.0.0" in output
    assert "Deterministic offline demo" in output
    assert "Available commands" in output
    assert "Installed market-data providers" in output
    assert "Selected provider: demo" in output
    assert "Added F1: price <= 5" in output
    assert "Active filters - Combination: AND" in output
    assert "Supported filter fields" in output
    assert "Provider capabilities: demo" in output
    assert "Provider usage: demo" in output
    assert "Application status" in output
    assert "STOCK SCREENER TERMS OF USE" in output
    assert "Goodbye." in output


def test_injected_reader_uses_temporary_configuration(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("yes", "/exit"))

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
    assert "Interactive command shell" in stream.getvalue()
    assert "Goodbye." in stream.getvalue()


def test_argument_parser_uses_expected_program_name() -> None:
    assert build_argument_parser().prog == "stockscreener"
