"""Versioned first-run Terms flow tests."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from pydantic import ValidationError
from rich.console import Console

from stock_screener.application.ports import ConsentStore
from stock_screener.cli.consent import CONSENT_PROMPT, parse_consent_response
from stock_screener.domain.errors import ConfigurationReadError, ConfigurationWriteError
from stock_screener.domain.terms import ConsentLoadResult, ConsentRecord
from stock_screener.storage.configuration import FileConsentStore
from tests.helpers import (
    ACCEPTED_AT,
    SequenceReader,
    application_context,
    current_consent,
    shell_for,
    terms_document,
)


@pytest.mark.parametrize("response", ["yes", "Y", "YeS", " yEs "])
def test_yes_y_and_mixed_case_inputs_are_accepted(response: str) -> None:
    assert parse_consent_response(response) is True


@pytest.mark.parametrize("response", ["no", "N", "nO", " n "])
def test_no_n_and_mixed_case_inputs_are_rejected(response: str) -> None:
    assert parse_consent_response(response) is False


@pytest.mark.parametrize("response", ["", "maybe", "true", "1"])
def test_other_consent_inputs_are_invalid(response: str) -> None:
    assert parse_consent_response(response) is None


@pytest.mark.parametrize("response", ["Yes", "y", "YES"])
def test_first_run_acceptance_persists_only_required_fields(
    response: str,
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    path = tmp_path / "config.json"
    reader = SequenceReader((response, "/exit"))
    context = application_context(console, accepted=False, store=FileConsentStore(path))

    assert shell_for(context).run(reader) == 0

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload == {
        "accepted": True,
        "terms_version": "2026-07-21",
        "accepted_at": "2026-07-21T12:30:00Z",
    }
    assert reader.choice_prompts[0] == CONSENT_PROMPT
    assert "Terms of Use version 2026-07-21 accepted." in stream.getvalue()


def test_invalid_input_explains_and_retries(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("maybe", "Y", "/exit"))
    context = application_context(
        console,
        accepted=False,
        store=FileConsentStore(tmp_path / "config.json"),
    )

    assert shell_for(context).run(reader) == 0

    assert reader.choice_prompts[:2] == [CONSENT_PROMPT, CONSENT_PROMPT]
    assert "Please answer Yes, Y, No, or N." in stream.getvalue()


def test_repeated_launch_does_not_repeat_current_consent(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, _ = console_capture
    store = FileConsentStore(tmp_path / "config.json")
    first = SequenceReader(("yes", "/exit"))

    assert shell_for(application_context(console, accepted=False, store=store)).run(first) == 0

    second = SequenceReader(("/exit",))
    assert shell_for(application_context(console, accepted=False, store=store)).run(second) == 0
    assert second.prompts == ["NIFI [no-provider | no-strategy | 0F]> "]


def test_changed_terms_version_requires_fresh_acceptance(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, _ = console_capture
    store = FileConsentStore(tmp_path / "config.json")
    store.save(current_consent(version="older-version"))
    reader = SequenceReader(("y", "/exit"))
    context = application_context(
        console,
        terms=terms_document(version="new-version"),
        store=store,
    )

    assert shell_for(context).run(reader) == 0

    loaded = store.load().record
    assert loaded is not None
    assert loaded.terms_version == "new-version"
    assert reader.choice_prompts[0] == CONSENT_PROMPT


@pytest.mark.parametrize("response", ["No", "n", "NO"])
def test_rejection_terminates_without_false_acceptance(
    response: str,
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    path = tmp_path / "config.json"
    reader = SequenceReader((response, "/help"))

    assert (
        shell_for(application_context(console, accepted=False, store=FileConsentStore(path))).run(
            reader
        )
        == 0
    )

    assert not path.exists()
    assert reader.position == 1
    output = stream.getvalue()
    assert "Acceptance is required to use Stock Screener. Exiting." in output
    assert "Available commands" not in output


@pytest.mark.parametrize("interruption", [EOFError(), KeyboardInterrupt()])
def test_cancelled_consent_terminates_without_acceptance(
    interruption: BaseException,
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    path = tmp_path / "config.json"

    assert (
        shell_for(application_context(console, accepted=False, store=FileConsentStore(path))).run(
            SequenceReader((interruption,))
        )
        == 0
    )

    assert not path.exists()
    assert "Acceptance is required" in stream.getvalue()


def test_corrupted_configuration_is_backed_up_and_rebuilt(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    path = tmp_path / "config.json"
    path.write_text("{not valid json", encoding="utf-8")
    reader = SequenceReader(("yes", "/exit"))
    store = FileConsentStore(path)

    assert shell_for(application_context(console, accepted=False, store=store)).run(reader) == 0

    backup = tmp_path / "config.corrupt.json"
    assert backup.read_text(encoding="utf-8") == "{not valid json"
    assert store.load().record is not None
    assert "invalid and was backed up. Defaults restored." in stream.getvalue()


def test_acceptance_timestamp_comes_from_injected_clock(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, _ = console_capture
    store = FileConsentStore(tmp_path / "config.json")

    assert (
        shell_for(application_context(console, accepted=False, store=store)).run(
            SequenceReader(("yes", "/exit"))
        )
        == 0
    )

    record = store.load().record
    assert record is not None
    assert record.accepted_at == ACCEPTED_AT


def test_naive_acceptance_timestamp_is_rejected() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        ConsentRecord(
            accepted=True,
            terms_version="2026-07-21",
            accepted_at=ACCEPTED_AT.replace(tzinfo=None),
        )


class ReadFailureThenMemoryStore(ConsentStore):
    """Simulate a read failure while allowing a subsequent safe save."""

    def __init__(self) -> None:
        self.record: ConsentRecord | None = None

    def load(self) -> ConsentLoadResult:
        raise ConfigurationReadError

    def save(self, record: ConsentRecord) -> None:
        self.record = record


class WriteFailureStore(ConsentStore):
    """Simulate an atomic persistence failure."""

    def load(self) -> ConsentLoadResult:
        return ConsentLoadResult()

    def save(self, record: ConsentRecord) -> None:
        del record
        raise ConfigurationWriteError


def test_configuration_read_error_is_clear_and_does_not_crash(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    store = ReadFailureThenMemoryStore()

    assert (
        shell_for(application_context(console, accepted=False, store=store)).run(
            SequenceReader(("yes", "/exit"))
        )
        == 0
    )

    assert store.record is not None
    assert "[E_CONFIGURATION_READ]" in stream.getvalue()
    assert "Goodbye." in stream.getvalue()


def test_configuration_write_error_prevents_false_session_acceptance(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("yes", "/help"))

    assert (
        shell_for(application_context(console, accepted=False, store=WriteFailureStore())).run(
            reader
        )
        == 0
    )

    output = stream.getvalue()
    assert "[E_CONFIGURATION_WRITE]" in output
    assert "Acceptance is required" in output
    assert "Available commands" not in output
    assert reader.position == 1
