"""Operating-system keyring and ephemeral credential-store adapters."""

from __future__ import annotations

from typing import Protocol

import keyring

from stock_screener.application.ports import CredentialStore
from stock_screener.domain.credentials import CredentialStorageMode, SecretValue
from stock_screener.domain.errors import CredentialStoreError


class KeyringBackend(Protocol):
    """Narrow injectable subset of the keyring module API."""

    def get_password(self, service_name: str, username: str) -> str | None:
        """Retrieve a password."""

    def set_password(self, service_name: str, username: str, password: str) -> None:
        """Store or replace a password."""

    def delete_password(self, service_name: str, username: str) -> None:
        """Delete a password."""


class KeyringCredentialStore(CredentialStore):
    """Store provider keys only through the operating-system keyring backend."""

    def __init__(
        self,
        backend: KeyringBackend = keyring,
        *,
        service_name: str = "StockScreener/provider",
    ) -> None:
        self._backend = backend
        self._service_name = service_name

    @property
    def storage_mode(self) -> CredentialStorageMode:
        return CredentialStorageMode.KEYRING

    def get(self, provider_id: str) -> SecretValue | None:
        try:
            raw = self._backend.get_password(self._service_name, provider_id)
            return SecretValue(raw) if raw is not None else None
        except Exception:
            # Raise outside the handler so a secret-bearing backend error is not retained.
            pass  # nosec B110
        raise CredentialStoreError

    def set(self, provider_id: str, credential: SecretValue) -> None:
        try:
            self._backend.set_password(self._service_name, provider_id, credential.reveal())
        except Exception:
            # Raise outside the handler so a secret-bearing backend error is not retained.
            pass  # nosec B110
        else:
            return
        raise CredentialStoreError

    def remove(self, provider_id: str) -> bool:
        try:
            if self._backend.get_password(self._service_name, provider_id) is None:
                return False
            self._backend.delete_password(self._service_name, provider_id)
            return True
        except Exception:
            # Raise outside the handler so a secret-bearing backend error is not retained.
            pass  # nosec B110
        raise CredentialStoreError


class EphemeralCredentialStore(CredentialStore):
    """Hold keys only in process memory for the current application session."""

    def __init__(self) -> None:
        self._credentials: dict[str, SecretValue] = {}

    @property
    def storage_mode(self) -> CredentialStorageMode:
        return CredentialStorageMode.EPHEMERAL

    def get(self, provider_id: str) -> SecretValue | None:
        return self._credentials.get(provider_id)

    def set(self, provider_id: str, credential: SecretValue) -> None:
        self._credentials[provider_id] = credential

    def remove(self, provider_id: str) -> bool:
        return self._credentials.pop(provider_id, None) is not None
