"""Keyring-first credential orchestration with explicit ephemeral fallback."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.ports import CredentialStore
from stock_screener.domain.credentials import (
    CredentialState,
    CredentialStatus,
    CredentialStorageMode,
    SecretValue,
)
from stock_screener.domain.errors import CredentialStoreError


@dataclass(frozen=True, slots=True)
class CredentialLookup:
    """Internal short-lived credential plus its safe storage label."""

    credential: SecretValue | None
    storage_mode: CredentialStorageMode | None


class CredentialManager:
    """Prefer the OS keyring and fall back only to process memory."""

    def __init__(self, primary: CredentialStore, ephemeral: CredentialStore) -> None:
        if ephemeral.storage_mode is not CredentialStorageMode.EPHEMERAL:
            raise ValueError("credential fallback must be ephemeral")
        self._primary = primary
        self._ephemeral = ephemeral
        self._blocked_primary: set[str] = set()
        self._generations: dict[str, int] = {}
        self._validation_states: dict[str, tuple[int, CredentialState]] = {}

    def get(self, provider_id: str) -> CredentialLookup:
        ephemeral = self._ephemeral.get(provider_id)
        if ephemeral is not None:
            return CredentialLookup(ephemeral, CredentialStorageMode.EPHEMERAL)
        if provider_id in self._blocked_primary:
            return CredentialLookup(None, None)
        try:
            primary = self._primary.get(provider_id)
        except CredentialStoreError:
            return CredentialLookup(None, None)
        return CredentialLookup(
            primary,
            self._primary.storage_mode if primary is not None else None,
        )

    def status(self, provider_id: str) -> CredentialStatus:
        lookup = self.get(provider_id)
        validation = self._validation_states.get(provider_id)
        validated_state = (
            validation[1]
            if validation is not None and validation[0] == self.generation(provider_id)
            else CredentialState.STORED_UNVERIFIED
        )
        return CredentialStatus(
            provider_id=provider_id,
            state=(validated_state if lookup.credential is not None else CredentialState.MISSING),
            storage_mode=lookup.storage_mode,
        )

    def mark_validation(self, provider_id: str, state: CredentialState) -> None:
        """Remember only safe process-local validation metadata for the current key generation."""

        if state not in {CredentialState.VALID, CredentialState.REJECTED}:
            raise ValueError("credential validation state must be valid or rejected")
        if self.get(provider_id).credential is None:
            return
        self._validation_states[provider_id] = (self.generation(provider_id), state)

    def clear_validation(self, provider_id: str) -> None:
        """Return a stored credential to unverified without changing the credential itself."""

        self._validation_states.pop(provider_id, None)

    def generation(self, provider_id: str) -> int:
        """Return an opaque process-local revision without inspecting credential content."""

        return self._generations.get(provider_id, 0)

    def set(self, provider_id: str, credential: SecretValue) -> CredentialStatus:
        replaced = self.get(provider_id).credential is not None
        try:
            self._primary.set(provider_id, credential)
        except CredentialStoreError:
            self._ephemeral.set(provider_id, credential)
            mode = CredentialStorageMode.EPHEMERAL
        else:
            self._ephemeral.remove(provider_id)
            self._blocked_primary.discard(provider_id)
            mode = self._primary.storage_mode
        self._advance_generation(provider_id)
        return CredentialStatus(
            provider_id=provider_id,
            state=CredentialState.STORED_UNVERIFIED,
            storage_mode=mode,
            replaced_existing=replaced,
        )

    def remove(self, provider_id: str) -> CredentialStatus:
        removed_ephemeral = self._ephemeral.remove(provider_id)
        try:
            removed_primary = self._primary.remove(provider_id)
        except CredentialStoreError:
            if not removed_ephemeral:
                raise
            self._blocked_primary.add(provider_id)
            self._advance_generation(provider_id)
            return CredentialStatus(
                provider_id=provider_id,
                state=CredentialState.MISSING,
                storage_mode=CredentialStorageMode.EPHEMERAL,
            )
        if not (removed_ephemeral or removed_primary):
            self._advance_generation(provider_id)
            return CredentialStatus(provider_id=provider_id, state=CredentialState.MISSING)
        self._blocked_primary.discard(provider_id)
        self._advance_generation(provider_id)
        return CredentialStatus(
            provider_id=provider_id,
            state=CredentialState.MISSING,
            storage_mode=(
                self._primary.storage_mode if removed_primary else CredentialStorageMode.EPHEMERAL
            ),
        )

    def _advance_generation(self, provider_id: str) -> None:
        self._generations[provider_id] = self.generation(provider_id) + 1
        self._validation_states.pop(provider_id, None)
