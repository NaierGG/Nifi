"""Safe local artifact-name validation for Windows and other platforms."""

from __future__ import annotations

import re

from stock_screener.domain.errors import InvalidNameError
from stock_screener.domain.limits import MAX_LOCAL_NAME_LENGTH

_SAFE_NAME = re.compile(rf"^[A-Za-z0-9][A-Za-z0-9 _.-]{{0,{MAX_LOCAL_NAME_LENGTH - 1}}}$")
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


def validate_safe_name(value: str, *, kind: str) -> str:
    """Return a safe display/file stem or raise without echoing hostile input."""

    name = value.strip()
    stem = name.rsplit(".", 1)[0].upper()
    if (
        _SAFE_NAME.fullmatch(name) is None
        or ".." in name
        or name.endswith((".", " "))
        or stem in _WINDOWS_RESERVED
    ):
        raise InvalidNameError(kind)
    return name
