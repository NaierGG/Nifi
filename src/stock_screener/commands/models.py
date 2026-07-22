"""Validated slash-command data transfer models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ParsedCommand(BaseModel):
    """A validated command detached from its untrusted raw input."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    arguments: tuple[str, ...] = ()
