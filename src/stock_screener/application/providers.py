"""Provider selection, capability preflight, credentials, and usage orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from stock_screener.application.context import SessionState
from stock_screener.application.credentials import CredentialManager
from stock_screener.application.ports import MarketDataProvider
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.domain.credentials import (
    CredentialState,
    CredentialStatus,
    SecretValue,
)
from stock_screener.domain.errors import (
    ApplicationError,
    CredentialInputError,
    CredentialMissingError,
    CredentialNotRequiredError,
    ProviderCapabilityError,
    ProviderNotSelectedError,
    ProviderRequestError,
)
from stock_screener.domain.filters import FilterCondition
from stock_screener.domain.market_data import ProviderFetchResult
from stock_screener.domain.providers import (
    CapabilityAssessment,
    CredentialValidation,
    CredentialValidationState,
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderFetchRequest,
    ProviderUsage,
)
from stock_screener.utilities.clock import Clock, SystemClock

DEFAULT_CAPABILITY_CACHE_TTL = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class PreparedProvider:
    """Frozen provider dependencies used for exactly one screening run."""

    provider: MarketDataProvider
    capabilities: ProviderCapabilities
    credential: SecretValue | None


@dataclass(frozen=True, slots=True)
class ProviderSelection:
    """Immutable selection transition plus its immediate filter preflight."""

    state: SessionState
    descriptor: ProviderDescriptor
    capabilities: ProviderCapabilities
    assessment: CapabilityAssessment
    credential_status: CredentialStatus


@dataclass(frozen=True, slots=True)
class _CapabilityCacheEntry:
    """One secret-free account-capability snapshot for the current process."""

    credential_generation: int
    expires_at: datetime
    capabilities: ProviderCapabilities


class ProviderService:
    """Coordinate providers without leaking adapter exceptions or API fields."""

    def __init__(
        self,
        registry: ProviderRegistry,
        credentials: CredentialManager,
        *,
        clock: Clock | None = None,
        capability_cache_ttl: timedelta = DEFAULT_CAPABILITY_CACHE_TTL,
    ) -> None:
        if capability_cache_ttl <= timedelta(0):
            raise ValueError("capability cache TTL must be positive")
        self._registry = registry
        self._credentials = credentials
        self._clock = clock or SystemClock()
        self._capability_cache_ttl = capability_cache_ttl
        self._capability_cache: dict[str, _CapabilityCacheEntry] = {}

    def providers(self) -> tuple[ProviderDescriptor, ...]:
        return tuple(provider.descriptor() for provider in self._registry.all())

    def static_capabilities(self, provider_id: str) -> ProviderCapabilities:
        """Return one registered provider's implemented capabilities without network I/O."""

        return self._safe_capabilities(self._registry.get(provider_id))

    def select(self, state: SessionState, provider_id: str) -> ProviderSelection:
        provider = self._registry.get(provider_id)
        descriptor = provider.descriptor()
        capabilities = self._safe_capabilities(provider)
        assessment = assess_filter_capabilities(state.active_filters, capabilities)
        credential_status = self.credential_status_for(descriptor)
        return ProviderSelection(
            state=state.with_provider(descriptor.provider_id),
            descriptor=descriptor,
            capabilities=capabilities,
            assessment=assessment,
            credential_status=credential_status,
        )

    def active_provider(self, state: SessionState) -> MarketDataProvider:
        if state.active_provider_id is None:
            raise ProviderNotSelectedError
        return self._registry.get(state.active_provider_id)

    def capabilities(
        self,
        state: SessionState,
        *,
        refresh: bool = False,
    ) -> tuple[ProviderCapabilities, CapabilityAssessment]:
        provider = self.active_provider(state)
        capabilities = (
            self._discover_account_capabilities(
                provider,
                self._optional_credential_for(provider),
                force=True,
            )
            if refresh
            else self._safe_capabilities(provider)
        )
        return capabilities, assess_filter_capabilities(state.active_filters, capabilities)

    def ensure_filter_compatibility(self, state: SessionState) -> CapabilityAssessment:
        provider = self.active_provider(state)
        capabilities = self._discover_account_capabilities(
            provider,
            self._optional_credential_for(provider),
        )
        assessment = assess_filter_capabilities(state.active_filters, capabilities)
        if not assessment.is_compatible:
            raise ProviderCapabilityError
        return assessment

    def account_capabilities(
        self,
        state: SessionState,
        *,
        refresh: bool = False,
    ) -> ProviderCapabilities:
        """Return cached account-aware capabilities without exposing credentials."""

        provider = self.active_provider(state)
        return self._discover_account_capabilities(
            provider,
            self._optional_credential_for(provider),
            force=refresh,
        )

    def credential_status(self, state: SessionState) -> CredentialStatus:
        return self.credential_status_for(self.active_provider(state).descriptor())

    def ensure_credential_required(self, state: SessionState) -> ProviderDescriptor:
        descriptor = self.active_provider(state).descriptor()
        if not descriptor.requires_api_key:
            raise CredentialNotRequiredError
        return descriptor

    def set_credential(self, state: SessionState, secret: str) -> CredentialStatus:
        descriptor = self.active_provider(state).descriptor()
        if not descriptor.requires_api_key:
            raise CredentialNotRequiredError
        try:
            # Clipboard copies commonly include one trailing newline or surrounding spaces.
            # Provider keys cannot meaningfully contain those characters, so normalize them
            # before the opaque credential crosses into storage or provider code.
            credential = SecretValue(secret.strip())
        except ValueError:
            raise CredentialInputError from None
        status = self._credentials.set(descriptor.provider_id, credential)
        self._capability_cache.pop(descriptor.provider_id, None)
        return status

    def remove_credential(self, state: SessionState) -> CredentialStatus:
        descriptor = self.active_provider(state).descriptor()
        if not descriptor.requires_api_key:
            raise CredentialNotRequiredError
        status = self._credentials.remove(descriptor.provider_id)
        self._capability_cache.pop(descriptor.provider_id, None)
        return status

    def test_credential(self, state: SessionState) -> CredentialValidation:
        provider = self.active_provider(state)
        descriptor = provider.descriptor()
        if not descriptor.requires_api_key:
            return self._safe_validate(provider, None)
        lookup = self._credentials.get(descriptor.provider_id)
        if lookup.credential is None:
            raise CredentialMissingError
        self._capability_cache.pop(descriptor.provider_id, None)
        validation = self._safe_validate(provider, lookup.credential)
        credential_state = (
            CredentialState.VALID
            if validation.state is CredentialValidationState.VALID
            else CredentialState.REJECTED
            if validation.state is CredentialValidationState.REJECTED
            else None
        )
        if credential_state is not None:
            self._credentials.mark_validation(descriptor.provider_id, credential_state)
        else:
            self._credentials.clear_validation(descriptor.provider_id)
        return validation

    def usage(self, state: SessionState) -> ProviderUsage:
        provider = self.active_provider(state)
        descriptor = provider.descriptor()
        credential = self._credential_for(provider)
        try:
            result = provider.usage(credential)
        except ApplicationError:
            raise
        except Exception:
            # Raise outside the handler so an upstream secret-bearing error is not retained.
            pass  # nosec B110
        else:
            if result.provider_id == descriptor.provider_id:
                return result
        raise ProviderRequestError

    def probe(self, state: SessionState, symbol: str) -> ProviderFetchResult:
        """Run one explicit bounded live-provider mapping probe."""

        provider = self.active_provider(state)
        credential = self._credential_for(provider)
        capabilities = self._safe_capabilities(provider)
        request = ProviderFetchRequest(
            symbols=(symbol,),
            required_metrics=capabilities.supported_metrics,
            include_statements=True,
        )
        try:
            result = provider.fetch_records(request, credential)
        except ApplicationError:
            raise
        except Exception:
            # Raise outside the handler so an upstream secret-bearing error is not retained.
            pass  # nosec B110
        else:
            if result.provider_id == provider.descriptor().provider_id:
                return result
        raise ProviderRequestError

    def prepare_screening(self, state: SessionState) -> PreparedProvider:
        """Freeze account capabilities and credential before any universe call."""

        provider = self.active_provider(state)
        credential = self._credential_for(provider)
        capabilities = self._discover_account_capabilities(provider, credential)
        return PreparedProvider(
            provider=provider,
            capabilities=capabilities,
            credential=credential,
        )

    def credential_status_for(self, descriptor: ProviderDescriptor) -> CredentialStatus:
        if not descriptor.requires_api_key:
            return CredentialStatus(
                provider_id=descriptor.provider_id,
                state=CredentialState.NOT_REQUIRED,
            )
        return self._credentials.status(descriptor.provider_id)

    def _credential_for(self, provider: MarketDataProvider) -> SecretValue | None:
        descriptor = provider.descriptor()
        if not descriptor.requires_api_key:
            return None
        lookup = self._credentials.get(descriptor.provider_id)
        if lookup.credential is None:
            raise CredentialMissingError
        return lookup.credential

    def _optional_credential_for(self, provider: MarketDataProvider) -> SecretValue | None:
        descriptor = provider.descriptor()
        if not descriptor.requires_api_key:
            return None
        return self._credentials.get(descriptor.provider_id).credential

    def _discover_account_capabilities(
        self,
        provider: MarketDataProvider,
        credential: SecretValue | None,
        *,
        force: bool = False,
    ) -> ProviderCapabilities:
        provider_id = provider.descriptor().provider_id
        generation = self._credentials.generation(provider_id)
        now = self._clock.now()
        cached = self._capability_cache.get(provider_id)
        if (
            not force
            and cached is not None
            and cached.credential_generation == generation
            and cached.expires_at > now
        ):
            return cached.capabilities
        capabilities = self._safe_discover(provider, credential)
        self._capability_cache[provider_id] = _CapabilityCacheEntry(
            credential_generation=generation,
            expires_at=now + self._capability_cache_ttl,
            capabilities=capabilities,
        )
        return capabilities

    @staticmethod
    def _safe_capabilities(provider: MarketDataProvider) -> ProviderCapabilities:
        try:
            result = provider.capabilities()
        except ApplicationError:
            raise
        except Exception:
            # Raise outside the handler so an upstream secret-bearing error is not retained.
            pass  # nosec B110
        else:
            if result.provider_id == provider.descriptor().provider_id:
                return result
        raise ProviderRequestError

    @staticmethod
    def _safe_validate(
        provider: MarketDataProvider,
        credential: SecretValue | None,
    ) -> CredentialValidation:
        try:
            result = provider.validate_api_key(credential)
        except ApplicationError:
            raise
        except Exception:
            # Raise outside the handler so an upstream secret-bearing error is not retained.
            pass  # nosec B110
        else:
            if result.provider_id == provider.descriptor().provider_id:
                return CredentialValidation(
                    provider_id=result.provider_id,
                    state=result.state,
                    message="Provider credential validation completed.",
                )
        raise ProviderRequestError

    @staticmethod
    def _safe_discover(
        provider: MarketDataProvider,
        credential: SecretValue | None,
    ) -> ProviderCapabilities:
        try:
            result = provider.discover_capabilities(credential)
        except ApplicationError:
            raise
        except Exception:
            # Raise outside the handler so an upstream secret-bearing error is not retained.
            pass  # nosec B110
        else:
            if result.provider_id == provider.descriptor().provider_id:
                return result
        raise ProviderRequestError


def assess_filter_capabilities(
    filters: tuple[FilterCondition, ...],
    capabilities: ProviderCapabilities,
) -> CapabilityAssessment:
    """Compare canonical enabled filter metrics before an expensive scan."""

    required = tuple(dict.fromkeys(item.metric_name for item in filters if item.enabled))
    unavailable = tuple(
        metric_name for metric_name in required if not capabilities.supports_metric(metric_name)
    )
    return CapabilityAssessment(
        provider_id=capabilities.provider_id,
        required_metrics=required,
        unavailable_metrics=unavailable,
    )
