"""Best-effort local permission tightening without platform-specific dependencies."""

from __future__ import annotations

import os
from contextlib import suppress
from pathlib import Path


def restrict_file_to_owner(path: Path) -> None:
    """Apply owner read/write mode where the host filesystem supports it."""

    with suppress(OSError):
        os.chmod(path, 0o600)


def restrict_directory_to_owner(path: Path) -> None:
    """Apply owner-only directory mode where the host filesystem supports it."""

    with suppress(OSError):
        os.chmod(path, 0o700)
