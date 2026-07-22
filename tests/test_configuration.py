"""Atomic configuration persistence and corruption recovery tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO, Any

import pytest

from stock_screener.domain.errors import ConfigurationReadError, ConfigurationWriteError
from stock_screener.domain.terms import ConfigurationRecovery
from stock_screener.storage.configuration import FileConsentStore
from tests.helpers import current_consent


def test_missing_configuration_loads_valid_defaults(tmp_path: Path) -> None:
    result = FileConsentStore(tmp_path / "config.json").load()

    assert result.record is None
    assert result.recovery is ConfigurationRecovery.NONE


def test_save_uses_same_directory_atomic_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "nested" / "config.json"
    store = FileConsentStore(path)
    real_replace = os.replace
    replacements: list[tuple[Path, Path]] = []

    def observed_replace(source: Path, destination: Path) -> None:
        replacements.append((Path(source), Path(destination)))
        real_replace(source, destination)

    monkeypatch.setattr("stock_screener.storage.configuration.os.replace", observed_replace)

    store.save(current_consent())

    assert replacements[0][0].parent == path.parent
    assert replacements[0][1] == path
    assert list(path.parent.glob("*.tmp")) == []
    assert store.load().record == current_consent()


def test_failed_replace_preserves_existing_file_and_removes_temporary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "config.json"
    path.write_text("existing content", encoding="utf-8")
    store = FileConsentStore(path)

    def failed_replace(source: Path, destination: Path) -> None:
        del source, destination
        raise OSError("simulated lock")

    monkeypatch.setattr("stock_screener.storage.configuration.os.replace", failed_replace)

    with pytest.raises(ConfigurationWriteError):
        store.save(current_consent())

    assert path.read_text(encoding="utf-8") == "existing content"
    assert list(tmp_path.glob("*.tmp")) == []


def test_corrupt_backup_uses_unique_name(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    (tmp_path / "config.corrupt.json").write_text("older", encoding="utf-8")
    path.write_text("[]", encoding="utf-8")

    result = FileConsentStore(path).load()

    assert result.recovery is ConfigurationRecovery.CORRUPT_BACKED_UP
    assert (tmp_path / "config.corrupt-1.json").read_text(encoding="utf-8") == "[]"


def test_oversized_configuration_is_preserved_without_unbounded_read(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("x" * 20_000, encoding="utf-8")

    result = FileConsentStore(path).load()

    assert result.record is None
    assert result.recovery is ConfigurationRecovery.CORRUPT_BACKED_UP
    assert (tmp_path / "config.corrupt.json").stat().st_size == 20_000


def test_corrupt_file_is_preserved_when_backup_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "config.json"
    path.write_text("invalid", encoding="utf-8")

    def failed_replace(source: Path, destination: Path) -> None:
        del source, destination
        raise OSError("simulated lock")

    monkeypatch.setattr("stock_screener.storage.configuration.os.replace", failed_replace)

    result = FileConsentStore(path).load()

    assert result.recovery is ConfigurationRecovery.CORRUPT_PRESERVED
    assert path.read_text(encoding="utf-8") == "invalid"


def test_unreadable_configuration_becomes_structured_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "config.json"
    path.touch()
    original_open = Path.open

    def failed_open(
        self: Path,
        mode: str = "r",
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> IO[Any]:
        if self == path:
            raise OSError("simulated access failure")
        return original_open(self, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, "open", failed_open)

    with pytest.raises(ConfigurationReadError):
        FileConsentStore(path).load()


def test_path_property_is_the_configured_path(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    assert FileConsentStore(path).path == path
