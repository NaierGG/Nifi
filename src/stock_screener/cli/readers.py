"""Command input adapters for interactive and deterministic sessions."""

from __future__ import annotations

from collections.abc import Sequence
from getpass import getpass
from typing import Protocol


class CommandReader(Protocol):
    """Input boundary used by the interactive shell."""

    def read_command(self, prompt: str) -> str:
        """Read and return one command line."""

    def read_secret(self, prompt: str) -> str:
        """Read sensitive input without echo where the terminal supports it."""


class InteractiveCommandReader:
    """Read commands from the active terminal."""

    def read_command(self, prompt: str) -> str:
        """Read a command using Python's terminal-aware input function."""

        return input(prompt)

    def read_secret(self, prompt: str) -> str:
        """Read a key with the standard terminal non-echoing primitive."""

        return getpass(prompt)


class DemoCommandReader:
    """Return a fixed command sequence with deterministic exhaustion."""

    def __init__(self, commands: Sequence[str]) -> None:
        self._commands = tuple(commands)
        self._index = 0

    def read_command(self, prompt: str) -> str:
        """Return the next demo command, or signal end of input."""

        del prompt
        if self._index >= len(self._commands):
            raise EOFError
        command = self._commands[self._index]
        self._index += 1
        return command

    def read_secret(self, prompt: str) -> str:
        """Demo mode never contains or reads credentials."""

        del prompt
        raise EOFError
