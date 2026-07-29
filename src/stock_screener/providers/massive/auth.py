"""Massive credential boundary helpers."""

from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import ProviderAuthenticationError


def require_credential(credential: SecretValue | None) -> SecretValue:
    """Return the opaque credential or fail without retaining secret context."""

    if credential is None:
        raise ProviderAuthenticationError
    return credential
