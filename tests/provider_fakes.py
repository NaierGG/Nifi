"""Synthetic provider test doubles with no network or persistent credentials."""

from __future__ import annotations

from datetime import UTC, datetime

from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.market_data import ProviderFetchResult, ProviderUniversePage
from stock_screener.domain.providers import (
    CredentialValidation,
    CredentialValidationState,
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
    ProviderUsage,
    ProviderUsageSource,
)
from stock_screener.providers.demo import DemoProvider

EXPECTED_TEST_KEY = "synthetic-canary-key-12345"


class KeyedTestProvider:
    """Key-required fake with deliberately narrow metric capabilities."""

    def __init__(self) -> None:
        self.validation_calls = 0
        self.usage_calls = 0
        self.discovery_calls = 0

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id="keyed",
            display_name="Keyed Test Provider",
            description="Synthetic key-required provider for tests.",
            requires_api_key=True,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="keyed",
            capability_version="test-1",
            features=frozenset(
                {
                    ProviderFeature.SECURITY_UNIVERSE,
                    ProviderFeature.QUOTE_DATA,
                    ProviderFeature.USAGE_RATE_LIMITS,
                }
            ),
            supported_metrics=frozenset({"price"}),
            universes=("test-universe",),
            reports_usage=True,
        )

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        del credential
        self.discovery_calls += 1
        return self.capabilities()

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        return DemoProvider().security_universe(request, credential)

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        return (
            DemoProvider()
            .fetch_records(request, credential)
            .model_copy(update={"provider_id": "keyed"})
        )

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        self.validation_calls += 1
        valid = credential is not None and credential.reveal() == EXPECTED_TEST_KEY
        return CredentialValidation(
            provider_id="keyed",
            state=(
                CredentialValidationState.VALID if valid else CredentialValidationState.REJECTED
            ),
            message="Synthetic validation completed.",
        )

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        self.usage_calls += 1
        return ProviderUsage(
            provider_id="keyed",
            limit=100,
            remaining=75 if credential is not None else 0,
            reset_at=datetime(2026, 7, 22, tzinfo=UTC),
            retrieved_at=datetime(2026, 7, 21, tzinfo=UTC),
            source=ProviderUsageSource.PROVIDER,
        )

    def close(self) -> None:
        """Release no resources in the synthetic provider."""


class MismatchedCapabilityProvider(KeyedTestProvider):
    """Invalid registration whose capability report identifies another provider."""

    def capabilities(self) -> ProviderCapabilities:
        return super().capabilities().model_copy(update={"provider_id": "other"})


class LeakyFailureProvider(KeyedTestProvider):
    """Malicious fake used to prove adapter errors never cross the boundary."""

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        leaked = credential.reveal() if credential is not None else "none"
        raise RuntimeError(f"upstream reflected credential {leaked}")

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        leaked = credential.reveal() if credential is not None else "none"
        raise RuntimeError(f"upstream URL contained api_key={leaked}")
