"""Fixed-directory atomic export writer infrastructure."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from stock_screener.domain.errors import ExportWriteError
from stock_screener.security.filesystem import (
    restrict_directory_to_owner,
    restrict_file_to_owner,
)


def _publish_exclusive(source: Path, target: Path) -> None:
    """Atomically publish a complete same-volume file without replacing an existing target."""

    os.link(source, target)
    source.unlink()


class AtomicExportWriter:
    """Publish complete files without accepting a caller-controlled directory."""

    def __init__(
        self,
        directory: Path,
        *,
        replace: Callable[[Path, Path], None] | None = None,
    ) -> None:
        self._directory = directory
        self._publish = replace or _publish_exclusive

    def exists(self, filename: str) -> bool:
        return self._target(filename).exists()

    def write_atomic(self, filename: str, payload: bytes) -> Path:
        target = self._target(filename)
        temporary: Path | None = None
        published = False
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            restrict_directory_to_owner(target.parent)
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=target.parent,
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            restrict_file_to_owner(temporary)
            self._publish(temporary, target)
            published = True
            restrict_file_to_owner(target)
            return target.resolve()
        except ExportWriteError:
            raise
        except OSError as error:
            raise ExportWriteError from error
        finally:
            if not published and temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)

    def _target(self, filename: str) -> Path:
        candidate = Path(filename)
        if candidate.is_absolute() or candidate.name != filename:
            raise ExportWriteError
        return self._directory / filename
