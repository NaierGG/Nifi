"""Deterministic risk warning models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class RiskSeverity(StrEnum):
    """User-visible warning severity independent of score."""

    INFO = "info"
    CAUTION = "caution"
    HIGH = "high"


class RiskWarning(BaseModel):
    """A stable warning with supporting canonical metrics."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=80)
    severity: RiskSeverity
    message: str = Field(min_length=1, max_length=500)
    metric_names: tuple[str, ...] = ()
    rule_version: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._-]*$")
