"""Versioned Terms of Use and minimal consent persistence models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TermsDocument(BaseModel):
    """The packaged local Terms of Use shown to the user."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(min_length=1, max_length=40)
    disclaimer: str = Field(min_length=1, max_length=1_000)
    body: str = Field(min_length=1, max_length=20_000)


class ConsentRecord(BaseModel):
    """The complete and deliberately minimal persisted consent record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: bool
    terms_version: str = Field(min_length=1, max_length=40)
    accepted_at: datetime

    @field_validator("accepted_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        """Reject ambiguous local timestamps."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("accepted_at must be timezone-aware")
        return value

    def is_current_for(self, terms: TermsDocument) -> bool:
        """Return whether this record grants access for the supplied version."""

        return self.accepted and self.terms_version == terms.version


class ConfigurationRecovery(StrEnum):
    """Non-fatal recovery state reported by the configuration store."""

    NONE = "none"
    CORRUPT_BACKED_UP = "corrupt_backed_up"
    CORRUPT_PRESERVED = "corrupt_preserved"


class ConsentLoadResult(BaseModel):
    """Consent record plus safe configuration recovery information."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record: ConsentRecord | None = None
    recovery: ConfigurationRecovery = ConfigurationRecovery.NONE
