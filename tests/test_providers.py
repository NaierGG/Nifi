"""Provider registration, capability preflight, and demo fixture tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from stock_screener.application.context import SessionState
from stock_screener.application.credentials import CredentialManager
from stock_screener.application.filters import FilterService
from stock_screener.application.ports import MarketDataProvider
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.application.providers import ProviderService, assess_filter_capabilities
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    CredentialMissingError,
    ProviderCapabilityError,
    ProviderNotSelectedError,
    ProviderRequestError,
    ProviderUnknownError,
)
from stock_screener.domain.observations import FreshnessStatus, MissingDataReason
from stock_screener.domain.providers import (
    CredentialValidation,
    CredentialValidationState,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
)
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DEMO_RECORDS, DemoProvider
from stock_screener.security.credentials import EphemeralCredentialStore
from tests.provider_fakes import (
    EXPECTED_TEST_KEY,
    KeyedTestProvider,
    LeakyFailureProvider,
    MismatchedCapabilityProvider,
)


def credential_manager() -> CredentialManager:
    return CredentialManager(EphemeralCredentialStore(), EphemeralCredentialStore())


def test_provider_registry_is_explicit_ordered_and_case_insensitive() -> None:
    demo = DemoProvider()
    keyed = KeyedTestProvider()
    registry = ProviderRegistry((demo, keyed))

    assert registry.all() == (demo, keyed)
    assert registry.get(" DeMo ") is demo
    assert isinstance(demo, MarketDataProvider)


def test_provider_registry_rejects_duplicates_and_mismatched_reports() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        ProviderRegistry((DemoProvider(), DemoProvider()))
    with pytest.raises(ValueError, match="IDs must match"):
        ProviderRegistry((MismatchedCapabilityProvider(),))


def test_unknown_provider_has_safe_suggestion() -> None:
    with pytest.raises(ProviderUnknownError) as captured:
        ProviderRegistry((DemoProvider(),)).get("demoo")

    assert captured.value.suggestion == "Did you mean demo?"
    assert "demoo" not in str(captured.value)


def test_capability_preflight_finds_unavailable_active_filter_metrics() -> None:
    filter_service = FilterService(create_metric_registry())
    state = filter_service.add(SessionState(), ("price", ">", "1")).state
    state = filter_service.add(state, ("roe", ">", "15%")).state
    capabilities = KeyedTestProvider().capabilities()

    assessment = assess_filter_capabilities(state.active_filters, capabilities)

    assert assessment.required_metrics == ("price", "roe")
    assert assessment.unavailable_metrics == ("roe",)
    assert assessment.is_compatible is False


def test_provider_selection_preserves_filters_and_reports_gaps() -> None:
    registry = ProviderRegistry((KeyedTestProvider(),))
    service = ProviderService(registry, credential_manager())
    filter_service = FilterService(create_metric_registry())
    state = filter_service.add(SessionState(), ("roe", ">", "15%")).state

    selection = service.select(state, "KEYED")

    assert selection.state.active_provider_id == "keyed"
    assert selection.state.active_filters == state.active_filters
    assert selection.assessment.unavailable_metrics == ("roe",)
    assert selection.credential_status.state.value == "missing"
    with pytest.raises(ProviderCapabilityError):
        service.ensure_filter_compatibility(selection.state)


def test_provider_service_requires_active_provider_and_key() -> None:
    service = ProviderService(ProviderRegistry((KeyedTestProvider(),)), credential_manager())

    with pytest.raises(ProviderNotSelectedError):
        service.capabilities(SessionState())
    selected = service.select(SessionState(), "keyed").state
    with pytest.raises(CredentialMissingError):
        service.test_credential(selected)
    with pytest.raises(CredentialMissingError):
        service.usage(selected)


def test_provider_service_removes_accidental_credential_whitespace() -> None:
    provider = KeyedTestProvider()
    service = ProviderService(ProviderRegistry((provider,)), credential_manager())
    selected = service.select(SessionState(), "keyed").state

    service.set_credential(selected, f" \t{EXPECTED_TEST_KEY}\r\n")

    assert service.test_credential(selected).state is CredentialValidationState.VALID


class MutableClock:
    """Small deterministic clock for process-local capability cache expiry."""

    def __init__(self) -> None:
        self.value = datetime(2026, 7, 27, tzinfo=UTC)

    def now(self) -> datetime:
        return self.value


def test_screening_capabilities_are_cached_by_credential_generation_and_ttl() -> None:
    provider = KeyedTestProvider()
    manager = credential_manager()
    clock = MutableClock()
    service = ProviderService(
        ProviderRegistry((provider,)),
        manager,
        clock=clock,
        capability_cache_ttl=timedelta(minutes=5),
    )
    state = service.select(SessionState(), "keyed").state
    service.set_credential(state, EXPECTED_TEST_KEY)

    first = service.prepare_screening(state)
    second = service.prepare_screening(state)

    assert first.capabilities == second.capabilities
    assert provider.discovery_calls == 1

    service.set_credential(state, f"{EXPECTED_TEST_KEY}-replacement")
    service.prepare_screening(state)
    assert provider.discovery_calls == 2

    clock.value += timedelta(minutes=6)
    service.prepare_screening(state)
    assert provider.discovery_calls == 3


def test_explicit_capability_report_forces_a_fresh_account_probe() -> None:
    provider = KeyedTestProvider()
    manager = credential_manager()
    service = ProviderService(ProviderRegistry((provider,)), manager)
    state = service.select(SessionState(), "keyed").state
    service.set_credential(state, EXPECTED_TEST_KEY)

    service.capabilities(state, refresh=True)
    service.capabilities(state, refresh=True)

    assert provider.discovery_calls == 2


def test_credential_test_invalidates_cached_account_capabilities() -> None:
    provider = KeyedTestProvider()
    manager = credential_manager()
    service = ProviderService(ProviderRegistry((provider,)), manager)
    state = service.select(SessionState(), "keyed").state
    service.set_credential(state, EXPECTED_TEST_KEY)

    service.prepare_screening(state)
    validation = service.test_credential(state)
    service.prepare_screening(state)

    assert validation.state.value == "valid"
    assert service.credential_status(state).state.value == "valid"
    assert provider.discovery_calls == 2


def test_unverified_retest_clears_a_previous_valid_status() -> None:
    class UnverifiedProvider(KeyedTestProvider):
        def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
            del credential
            return CredentialValidation(
                provider_id="keyed",
                state=CredentialValidationState.UNVERIFIED,
                message="Synthetic provider was temporarily unavailable.",
            )

    provider = KeyedTestProvider()
    manager = credential_manager()
    service = ProviderService(ProviderRegistry((provider,)), manager)
    state = service.select(SessionState(), "keyed").state
    service.set_credential(state, EXPECTED_TEST_KEY)
    assert service.test_credential(state).state is CredentialValidationState.VALID
    assert service.credential_status(state).state.value == "valid"

    unverified_service = ProviderService(ProviderRegistry((UnverifiedProvider(),)), manager)
    assert unverified_service.test_credential(state).state is CredentialValidationState.UNVERIFIED
    assert unverified_service.credential_status(state).state.value == "stored-unverified"


def test_provider_exception_translation_has_no_leaky_context() -> None:
    provider = LeakyFailureProvider()
    manager = credential_manager()
    service = ProviderService(ProviderRegistry((provider,)), manager)
    state = service.select(SessionState(), "keyed").state
    service.set_credential(state, EXPECTED_TEST_KEY)

    with pytest.raises(ProviderRequestError) as validation_error:
        service.test_credential(state)
    with pytest.raises(ProviderRequestError) as usage_error:
        service.usage(state)

    assert validation_error.value.__context__ is None
    assert usage_error.value.__context__ is None
    assert EXPECTED_TEST_KEY not in str(validation_error.value)
    assert EXPECTED_TEST_KEY not in str(usage_error.value)


def test_demo_provider_is_deterministic_complete_and_keyless() -> None:
    first = DemoProvider()
    second = DemoProvider()
    fetch_request = ProviderFetchRequest(
        symbols=tuple(record.identity.symbol for record in DEMO_RECORDS)
    )
    universe_request = ProviderUniverseRequest()

    assert first.descriptor().requires_api_key is False
    assert first.fetch_records(fetch_request, None) == second.fetch_records(fetch_request, None)
    assert first.fetch_records(fetch_request, None).records == DEMO_RECORDS
    assert first.security_universe(universe_request, None) == second.security_universe(
        universe_request, None
    )
    assert len(first.security_universe(universe_request, None).securities) == 9
    assert first.validate_api_key(None).state.value == "not-required"
    assert first.usage(None) == second.usage(None)

    capabilities = first.capabilities()
    assert capabilities.features == frozenset(ProviderFeature)
    assert len(capabilities.supported_metrics) == 41
    assert capabilities.supports_metric("trailing_pe")


def test_demo_fixtures_cover_requested_market_scenarios() -> None:
    request = ProviderFetchRequest(symbols=tuple(record.identity.symbol for record in DEMO_RECORDS))
    records = {
        record.identity.symbol: record
        for record in DemoProvider().fetch_records(request, None).records
    }

    assert records["ORDN"].market.price is not None
    assert records["PENY"].market.price is not None
    assert records["PENY"].market.price.value == Decimal("0.72")
    assert records["MOVE"].market.daily_change_pct is not None
    assert records["MOVE"].market.daily_change_pct.value == Decimal("0.27")
    assert records["VALU"].fundamentals.trailing_pe is not None
    assert records["VALU"].fundamentals.trailing_pe.value == Decimal("7.8")
    assert records["GROW"].fundamentals.revenue_growth_yoy is not None
    assert records["GROW"].fundamentals.revenue_growth_yoy.value == Decimal("0.48")
    assert records["MISS"].fundamentals.roe is not None
    assert records["MISS"].fundamentals.roe.value is None
    assert records["STAL"].market.price is not None
    assert records["STAL"].market.price.freshness_status is FreshnessStatus.STALE
    assert records["LOSS"].fundamentals.trailing_pe is not None
    assert (
        records["LOSS"].fundamentals.trailing_pe.missing_reason is MissingDataReason.NOT_APPLICABLE
    )
    assert records["LOSS"].fundamentals.net_margin is not None
    assert records["LOSS"].fundamentals.net_margin.value == Decimal("-0.42")
    assert records["ILLI"].market.volume is not None
    assert records["ILLI"].market.volume.value == 120
