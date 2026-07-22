"""Opaque credential values and safe credential-state models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class SecretValue:
    """A short-lived secret whose string representations are always redacted."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not value or len(value) > 4096:
            raise ValueError("API key must contain between 1 and 4096 characters")
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("API key cannot contain control characters")
        self._value = value

    def reveal(self) -> str:
        """Return the secret only at the credential/provider boundary."""

        return self._value

    def __str__(self) -> str:
        return "[REDACTED]"

    def __repr__(self) -> str:
        return "SecretValue('[REDACTED]')"


class CredentialStorageMode(StrEnum):
    """Where a credential is held without identifying a keyring target."""

    KEYRING = "operating-system keyring"
    EPHEMERAL = "ephemeral session memory"


class CredentialState(StrEnum):
    """Safe, user-visible credential state."""

    MISSING = "missing"
    STORED_UNVERIFIED = "stored-unverified"
    VALID = "valid"
    REJECTED = "rejected"
    NOT_REQUIRED = "not-required"


class CredentialStatus(BaseModel):
    """Credential metadata that never contains the credential value."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    state: CredentialState
    storage_mode: CredentialStorageMode | None = None
    replaced_existing: bool = False
