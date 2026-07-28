"""Process startup tests."""

from __future__ import annotations

from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path

from rich.console import Console

from stock_screener.main import build_argument_parser, main
from stock_screener.storage.configuration import FileConsentStore
from tests.helpers import FixedClock, SequenceReader, current_consent


def test_version_output(console_capture: tuple[Console, StringIO]) -> None:
    console, stream = console_capture

    status = main(["--version"], console=console)

    assert status == 0
    assert stream.getvalue() == "Nifi 1.2.0\n"


def test_console_startup_in_deterministic_demo(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    status = main(["--demo"], console=console, clock=FixedClock())

    output = stream.getvalue()
    assert status == 0
    assert "Terms of Use version 2026-07-28 accepted." in output
    assert "Nifi 1.2.0" in output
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
    assert build_argument_parser().prog == "nifi"


def test_nifi_terms_change_requires_reconsent_for_legacy_acceptance(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, _ = console_capture
    configuration_directory = tmp_path / "configuration"
    store = FileConsentStore(configuration_directory / "config.json")
    store.save(current_consent(version="2026-07-21"))
    reader = SequenceReader(("Yes", "2", "/exit --yes"))

    status = main(
        [],
        console=console,
        reader=reader,
        configuration_directory=configuration_directory,
        data_directory=tmp_path / "data",
        cache_directory=tmp_path / "cache",
        log_directory=tmp_path / "logs",
        clock=FixedClock(),
    )

    assert status == 0
    assert reader.choice_prompts[0] == "Do you agree to the Terms of Use? [Yes/No]: "
    updated = store.load().record
    assert updated is not None
    assert updated.terms_version == "2026-07-28"


def test_deterministic_demo_is_strict_cp949_console_safe() -> None:
    raw = BytesIO()
    encoded = TextIOWrapper(raw, encoding="cp949", errors="strict")
    console = Console(
        file=encoded,
        color_system=None,
        force_terminal=False,
        width=80,
    )
    try:
        status = main(["--demo"], console=console)
        encoded.flush()
        output = raw.getvalue().decode("cp949")
    finally:
        encoded.close()

    assert status == 0
    assert "Step 1 of 3 - Data source" in output
    assert "Nifi 1.2.0" in output
