"""Bounded, atomic persistence for non-secret user preferences."""

from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from stock_screener.domain.errors import PreferenceReadError, PreferenceWriteError
from stock_screener.domain.limits import MAX_PREFERENCES_JSON_CHARACTERS
from stock_screener.domain.preferences import (
    PreferenceRecovery,
    PreferencesLoadResult,
    UserPreferences,
)
from stock_screener.security.filesystem import (
    restrict_directory_to_owner,
    restrict_file_to_owner,
)


class FilePreferenceRepository:
    """Store the validated preference model at one composition-owned path."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Return the fixed path for composition and tests."""

        return self._path

    def load(self) -> PreferencesLoadResult:
        """Load bounded JSON or recover safe defaults from corrupt content."""

        if not self._path.exists():
            return PreferencesLoadResult()
        try:
            with self._path.open(encoding="utf-8") as stream:
                text = stream.read(MAX_PREFERENCES_JSON_CHARACTERS + 1)
            if len(text) > MAX_PREFERENCES_JSON_CHARACTERS:
                return self._recovered_defaults()
            payload = json.loads(text)
            if isinstance(payload, dict) and payload.get("schema_version") == 1:
                payload = {**payload, "schema_version": 2, "language": "en"}
            preferences = UserPreferences.model_validate(payload)
        except (json.JSONDecodeError, UnicodeError, ValidationError, TypeError):
            return self._recovered_defaults()
        except OSError as error:
            raise PreferenceReadError from error
        return PreferencesLoadResult(preferences=preferences, file_exists=True)

    def save(self, preferences: UserPreferences) -> None:
        """Atomically replace the complete allow-listed preference record."""

        temporary_path: Path | None = None
        published = False
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            restrict_directory_to_owner(self._path.parent)
            serialized = preferences.model_dump_json(indent=2) + "\n"
            with NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                dir=self._path.parent,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(serialized)
                temporary.flush()
                os.fsync(temporary.fileno())
            restrict_file_to_owner(temporary_path)
            os.replace(temporary_path, self._path)
            published = True
            restrict_file_to_owner(self._path)
        except OSError as error:
            raise PreferenceWriteError from error
        finally:
            if not published and temporary_path is not None:
                with suppress(OSError):
                    temporary_path.unlink(missing_ok=True)

    def _recovered_defaults(self) -> PreferencesLoadResult:
        backup = self._next_backup_path()
        try:
            os.replace(self._path, backup)
        except OSError:
            recovery = PreferenceRecovery.CORRUPT_PRESERVED
        else:
            recovery = PreferenceRecovery.CORRUPT_BACKED_UP
        return PreferencesLoadResult(
            file_exists=True,
            recovery=recovery,
        )

    def _next_backup_path(self) -> Path:
        base = self._path.with_name(f"{self._path.stem}.corrupt{self._path.suffix}")
        if not base.exists():
            return base
        index = 1
        while True:
            candidate = self._path.with_name(
                f"{self._path.stem}.corrupt-{index}{self._path.suffix}"
            )
            if not candidate.exists():
                return candidate
            index += 1


class MemoryPreferenceRepository:
    """Deterministic no-disk preference repository for demos and tests."""

    def __init__(
        self,
        preferences: UserPreferences | None = None,
        *,
        file_exists: bool | None = None,
    ) -> None:
        self._preferences = preferences or UserPreferences()
        self._file_exists = preferences is not None if file_exists is None else file_exists

    def load(self) -> PreferencesLoadResult:
        """Return the current immutable in-memory preference value."""

        return PreferencesLoadResult(
            preferences=self._preferences,
            file_exists=self._file_exists,
        )

    def save(self, preferences: UserPreferences) -> None:
        """Replace the in-memory value without creating user files."""

        self._preferences = preferences
        self._file_exists = True
