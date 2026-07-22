"""Input-adapter tests."""

from __future__ import annotations

import builtins

import pytest

from stock_screener.cli.readers import DemoCommandReader, InteractiveCommandReader


def test_interactive_reader_delegates_to_input(monkeypatch: pytest.MonkeyPatch) -> None:
    prompts: list[str] = []

    def fake_input(prompt: str) -> str:
        prompts.append(prompt)
        return "/exit"

    monkeypatch.setattr(builtins, "input", fake_input)

    assert InteractiveCommandReader().read_command("prompt> ") == "/exit"
    assert prompts == ["prompt> "]


def test_interactive_reader_delegates_secret_to_non_echoing_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return "synthetic-secret"

    monkeypatch.setattr("stock_screener.cli.readers.getpass", fake_getpass)

    assert InteractiveCommandReader().read_secret("hidden> ") == "synthetic-secret"
    assert prompts == ["hidden> "]


def test_demo_reader_is_ordered_and_finite() -> None:
    reader = DemoCommandReader(("/help", "/exit"))

    assert reader.read_command("ignored") == "/help"
    assert reader.read_command("ignored") == "/exit"
    with pytest.raises(EOFError):
        reader.read_command("ignored")
    with pytest.raises(EOFError):
        reader.read_secret("ignored")
