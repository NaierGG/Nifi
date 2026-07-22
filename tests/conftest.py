"""Shared deterministic terminal fixtures."""

from __future__ import annotations

from io import StringIO

import pytest
from rich.console import Console


@pytest.fixture
def console_capture() -> tuple[Console, StringIO]:
    """Return a non-terminal Rich console with deterministic width and no color."""

    stream = StringIO()
    console = Console(
        file=stream,
        color_system=None,
        force_terminal=False,
        width=100,
        legacy_windows=False,
    )
    return console, stream
