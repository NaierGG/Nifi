"""Atomic, per-user Terms consent persistence."""

from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import ValidationError

from stock_screener.domain.errors import ConfigurationReadError, ConfigurationWriteError
from stock_screener.domain.limits import MAX_CONSENT_JSON_CHARACTERS
from stock_screener.domain.terms import (
    ConfigurationRecovery,
    ConsentLoadResult,
    ConsentRecord,
)
from stock_screener.security.filesystem import (
    restrict_directory_to_owner,
    restrict_file_to_owner,
)


class FileConsentStore:
    """Store only the minimal consent record in a local JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Return the configured local path for diagnostics and tests."""

        return self._path

    def load(self) -> ConsentLoadResult:
        """Load consent and recover malformed content without crashing."""

        if not self._path.exists():
            return ConsentLoadResult()
        try:
            with self._path.open(encoding="utf-8") as stream:
                text = stream.read(MAX_CONSENT_JSON_CHARACTERS + 1)
            if len(text) > MAX_CONSENT_JSON_CHARACTERS:
                return ConsentLoadResult(recovery=self._recover_corrupt_file())
            payload = json.loads(text)
            record = ConsentRecord.model_validate(payload)
        except (json.JSONDecodeError, UnicodeError, ValidationError, TypeError):
            return ConsentLoadResult(recovery=self._recover_corrupt_file())
        except OSError as error:
            raise ConfigurationReadError from error
        return ConsentLoadResult(record=record)

    def save(self, record: ConsentRecord) -> None:
        """Write through a same-directory temporary file and atomically replace."""

        temporary_path: Path | None = None
        published = False
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            restrict_directory_to_owner(self._path.parent)
            serialized = record.model_dump_json(indent=2) + "\n"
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
            raise ConfigurationWriteError from error
        finally:
            if not published and temporary_path is not None:
                with suppress(OSError):
                    temporary_path.unlink(missing_ok=True)

    def _recover_corrupt_file(self) -> ConfigurationRecovery:
        backup = self._next_backup_path()
        try:
            os.replace(self._path, backup)
        except OSError:
            return ConfigurationRecovery.CORRUPT_PRESERVED
        return ConfigurationRecovery.CORRUPT_BACKED_UP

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


class MemoryConsentStore:
    """Non-persistent store for deterministic demos and tests."""

    def __init__(self, record: ConsentRecord | None = None) -> None:
        self._record = record

    def load(self) -> ConsentLoadResult:
        """Return the in-memory record."""

        return ConsentLoadResult(record=self._record)

    def save(self, record: ConsentRecord) -> None:
        """Replace the in-memory record."""

        self._record = record
