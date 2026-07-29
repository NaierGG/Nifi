"""Shared command-handler validation helpers."""

from __future__ import annotations

from stock_screener.domain.errors import CommandParseError


def require_no_arguments(command: str, arguments: tuple[str, ...]) -> None:
    """Reject unexpected arguments with a stable user-facing message."""

    if arguments:
        raise CommandParseError(f"/{command} does not accept arguments.")
