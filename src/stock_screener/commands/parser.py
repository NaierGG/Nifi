"""Shell-independent slash-command tokenizer and normalizer."""

from __future__ import annotations

import shlex

from stock_screener.commands.models import ParsedCommand
from stock_screener.domain.errors import CommandParseError
from stock_screener.domain.limits import MAX_COMMAND_LENGTH, MAX_COMMAND_TOKENS


def parse_command(line: str) -> ParsedCommand:
    """Parse a line without invoking or delegating to an operating-system shell."""

    if len(line) > MAX_COMMAND_LENGTH:
        raise CommandParseError("The command is too long.")
    if any(ord(character) < 32 and character not in "\t\r\n" for character in line):
        raise CommandParseError("Commands cannot contain control characters.")
    stripped = line.strip()
    if not stripped:
        raise CommandParseError("The command is empty.")
    if not stripped.startswith("/"):
        raise CommandParseError("Commands must begin with '/'.")

    try:
        tokens = shlex.split(stripped, posix=True)
    except ValueError as error:
        raise CommandParseError("The command contains malformed quoting.") from error

    if not tokens or not tokens[0].startswith("/"):
        raise CommandParseError()
    if len(tokens) > MAX_COMMAND_TOKENS:
        raise CommandParseError("The command contains too many arguments.")

    command_name = tokens[0][1:].casefold()
    if not command_name:
        raise CommandParseError("A command name is required after '/'.")
    return ParsedCommand(name=command_name, arguments=tuple(tokens[1:]))
