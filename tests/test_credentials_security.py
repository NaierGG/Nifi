"""Keyring, ephemeral credential, opaque-secret, and redaction tests."""

from __future__ import annotations

import base64
from urllib.parse import quote

import pytest

from stock_screener.application.credentials import CredentialManager
from stock_screener.application.ports import CredentialStore
from stock_screener.domain.credentials import CredentialState, CredentialStorageMode, SecretValue
from stock_screener.domain.errors import CredentialStoreError
from stock_screener.security.credentials import (
    EphemeralCredentialStore,
    KeyringCredentialStore,
)
from stock_screener.security.redaction import REDACTION_MARKER, SecretRedactor

CANARY = "phase4-canary-key+/=123456789"


class FakeKeyringBackend:
    """In-memory mock of keyring's narrow module API."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], str] = {}
        self.set_calls: list[tuple[str, str]] = []
        self.delete_calls: list[tuple[str, str]] = []

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.values.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.values[(service_name, username)] = password
        self.set_calls.append((service_name, username))

    def delete_password(self, service_name: str, username: str) -> None:
        del self.values[(service_name, username)]
        self.delete_calls.append((service_name, username))


class FailingKeyringBackend(FakeKeyringBackend):
    """Mock unavailable keyring whose internal error attempts to leak a key."""

    def get_password(self, service_name: str, username: str) -> str | None:
        del service_name, username
        raise RuntimeError(f"keyring backend failed with {CANARY}")

    def set_password(self, service_name: str, username: str, password: str) -> None:
        del service_name, username
        raise RuntimeError(f"keyring rejected {password}")

    def delete_password(self, service_name: str, username: str) -> None:
        del service_name, username
        raise RuntimeError(f"keyring delete reflected {CANARY}")


class UnavailableCredentialStore(CredentialStore):
    """Primary store that consistently reports secure storage unavailable."""

    @property
    def storage_mode(self) -> CredentialStorageMode:
        return CredentialStorageMode.KEYRING

    def get(self, provider_id: str) -> SecretValue | None:
        del provider_id
        raise CredentialStoreError

    def set(self, provider_id: str, credential: SecretValue) -> None:
        del provider_id, credential
        raise CredentialStoreError

    def remove(self, provider_id: str) -> bool:
        del provider_id
        raise CredentialStoreError


def test_secret_value_never_displays_and_validates_input() -> None:
    secret = SecretValue(CANARY)

    assert secret.reveal() == CANARY
    assert str(secret) == REDACTION_MARKER
    assert repr(secret) == "SecretValue('[REDACTED]')"
    assert CANARY not in repr(secret)

    with pytest.raises(ValueError, match="between 1"):
        SecretValue("")
    with pytest.raises(ValueError, match="control"):
        SecretValue("bad\nkey")
    with pytest.raises(ValueError, match="4096"):
        SecretValue("x" * 4097)


def test_keyring_store_uses_namespaced_target_and_supports_replacement() -> None:
    backend = FakeKeyringBackend()
    store = KeyringCredentialStore(backend)

    assert store.storage_mode is CredentialStorageMode.KEYRING
    assert store.get("keyed") is None
    store.set("keyed", SecretValue(CANARY))
    retrieved = store.get("keyed")
    assert retrieved is not None
    assert retrieved.reveal() == CANARY
    assert backend.set_calls == [("StockScreener/provider", "keyed")]

    store.set("keyed", SecretValue("replacement-key"))
    replaced = store.get("keyed")
    assert replaced is not None
    assert replaced.reveal() == "replacement-key"
    assert store.remove("keyed") is True
    assert store.remove("keyed") is False
    assert backend.delete_calls == [("StockScreener/provider", "keyed")]


@pytest.mark.parametrize("operation", ["get", "set", "remove"])
def test_keyring_failures_translate_without_secret_exception_context(operation: str) -> None:
    store = KeyringCredentialStore(FailingKeyringBackend())

    with pytest.raises(CredentialStoreError) as captured:
        if operation == "get":
            store.get("keyed")
        elif operation == "set":
            store.set("keyed", SecretValue(CANARY))
        else:
            store.remove("keyed")

    assert captured.value.__context__ is None
    assert CANARY not in str(captured.value)


def test_ephemeral_store_lifecycle_never_writes_a_file() -> None:
    store = EphemeralCredentialStore()

    store.set("keyed", SecretValue(CANARY))
    retrieved = store.get("keyed")
    assert retrieved is not None
    assert retrieved.reveal() == CANARY
    assert store.storage_mode is CredentialStorageMode.EPHEMERAL
    assert store.remove("keyed") is True
    assert store.get("keyed") is None


def test_manager_falls_back_to_ephemeral_and_labels_replacement() -> None:
    fallback = EphemeralCredentialStore()
    manager = CredentialManager(UnavailableCredentialStore(), fallback)

    first = manager.set("keyed", SecretValue(CANARY))
    second = manager.set("keyed", SecretValue("replacement-key"))

    assert first.storage_mode is CredentialStorageMode.EPHEMERAL
    assert first.replaced_existing is False
    assert second.storage_mode is CredentialStorageMode.EPHEMERAL
    assert second.replaced_existing is True
    lookup = manager.get("keyed")
    assert lookup.credential is not None
    assert lookup.credential.reveal() == "replacement-key"
    assert manager.status("keyed").state.value == "stored-unverified"
    manager.mark_validation("keyed", CredentialState.VALID)
    assert manager.status("keyed").state is CredentialState.VALID
    manager.set("keyed", SecretValue("another-replacement"))
    assert manager.status("keyed").state is CredentialState.STORED_UNVERIFIED
    manager.mark_validation("keyed", CredentialState.REJECTED)
    assert manager.status("keyed").state is CredentialState.REJECTED
    manager.clear_validation("keyed")
    assert manager.status("keyed").state is CredentialState.STORED_UNVERIFIED
    assert manager.remove("keyed").state.value == "missing"
    assert manager.get("keyed").credential is None


def test_manager_rejects_non_validation_metadata_and_ignores_missing_key() -> None:
    manager = CredentialManager(EphemeralCredentialStore(), EphemeralCredentialStore())

    manager.mark_validation("missing", CredentialState.VALID)
    assert manager.status("missing").state is CredentialState.MISSING
    with pytest.raises(ValueError, match="valid or rejected"):
        manager.mark_validation("missing", CredentialState.STORED_UNVERIFIED)


def test_manager_prefers_keyring_and_clears_ephemeral_override() -> None:
    backend = FakeKeyringBackend()
    fallback = EphemeralCredentialStore()
    fallback.set("keyed", SecretValue("old-session-key"))
    manager = CredentialManager(KeyringCredentialStore(backend), fallback)

    result = manager.set("keyed", SecretValue(CANARY))

    assert result.storage_mode is CredentialStorageMode.KEYRING
    assert result.replaced_existing is True
    assert fallback.get("keyed") is None
    lookup = manager.get("keyed")
    assert lookup.credential is not None
    assert lookup.credential.reveal() == CANARY
    assert lookup.storage_mode is CredentialStorageMode.KEYRING


def test_redactor_masks_exact_encoded_and_credential_shaped_text() -> None:
    redactor = SecretRedactor()
    credential = SecretValue(CANARY)
    encoded = quote(CANARY, safe="")
    base64_value = base64.b64encode(CANARY.encode()).decode()
    source = (
        f"raw={CANARY} encoded={encoded} b64={base64_value} "
        f"api_key=reflected token:other Bearer third-value\x1b"
    )

    result = redactor.redact_text(source, credentials=(credential,))

    assert CANARY not in result
    assert encoded not in result
    assert base64_value not in result
    assert "other" not in result
    assert "third-value" not in result
    assert "\x1b" not in result
    assert result.count(REDACTION_MARKER) >= 5


def test_redactor_recursively_masks_sensitive_keys_exceptions_and_secret_objects() -> None:
    redactor = SecretRedactor()
    credential = SecretValue(CANARY)
    value = {
        "authorization": f"Bearer {CANARY}",
        "nested": [
            {"api-key": CANARY},
            RuntimeError(f"provider reflected token={CANARY}"),
            credential,
        ],
        "safe": "ordinary",
    }

    result = redactor.redact_value(value, credentials=(credential,))

    assert isinstance(result, dict)
    rendered = repr(result)
    assert CANARY not in rendered
    assert result["authorization"] == REDACTION_MARKER
    assert result["safe"] == "ordinary"
