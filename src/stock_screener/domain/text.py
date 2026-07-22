"""Pure normalization for text that may cross a terminal or log boundary."""

from __future__ import annotations

import unicodedata


def sanitize_untrusted_text(value: str) -> str:
    """Remove terminal controls and invisible Unicode formatting characters."""

    return "".join(
        character
        for character in value
        if unicodedata.category(character) not in {"Cc", "Cf", "Cs"}
    )
