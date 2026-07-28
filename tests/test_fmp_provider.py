"""FMP adapter contract tests using only sanitized synthetic HTTP fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from stock_screener.application.context import SessionState
from stock_screener.application.filters import FilterService
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    ProviderAuthenticationError,
    ProviderMalformedResponseError,
)
from stock_screener.domain.market_data import (
    FinancialStatementType,
    ProviderDiagnosticCode,
    ProviderFetchStatus,
)
from stock_screener.domain.observations import FreshnessStatus, MissingDataReason
from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
)
from stock_screener.domain.stocks import StockRecord
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.fmp import FmpProvider, FmpProviderSettings
from stock_screener.providers.fmp.adapter import SUPPORTED_METRICS
from stock_screener.providers.fmp.mapping import map_statement
from stock_screener.providers.fmp.models import FmpIncomeStatementDto
from stock_screener.storage.repositories import MemoryProviderCache
from tests.helpers import FixedClock

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "fmp"
TEST_KEY = "synthetic-fmp-key-never-real"


def fixture(name: str) -> bytes:
    return (FIXTURE_DIRECTORY / name).read_bytes()


class FixtureApi:
    """Route stable endpoint names to minimized sanitized fixtures."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.status_by_endpoint: dict[str, int] = {}
        self.body_by_endpoint: dict[str, bytes] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        endpoint = request.url.path.rsplit("/", maxsplit=1)[-1]
        status = self.status_by_endpoint.get(endpoint, 200)
        bodies = {
            "profile": fixture("profile.json"),
            "quote": fixture("quote.json"),
            "batch-quote": fixture("quote.json"),
            "ratios-ttm": fixture("ratios.json"),
            "key-metrics-ttm": fixture("key_metrics.json"),
            "income-statement": fixture("income.json"),
            "balance-sheet-statement": fixture("balance.json"),
            "cash-flow-statement": fixture("cash_flow.json"),
            "full": fixture("history.json"),
            "stock-list": fixture("stock_list.json"),
            "company-screener": fixture("profile.json"),
            "actively-trading-list": fixture("stock_list.json"),
        }
        body = self.body_by_endpoint.get(endpoint, bodies.get(endpoint, b"[]"))
        return httpx.Response(status, content=body, request=request)


def provider(
    api: FixtureApi,
    *,
    attempts: int = 1,
    cache: MemoryProviderCache | None = None,
) -> FmpProvider:
    return FmpProvider(
        FmpProviderSettings(
            maximum_attempts=attempts,
            minimum_request_interval_seconds=0,
            maximum_concurrency=2,
        ),
        transport=httpx.MockTransport(api),
        clock=FixedClock(),
        cache=cache,
        resource_cache=cache,
    )


def credential() -> SecretValue:
    return SecretValue(TEST_KEY)


def full_request() -> ProviderFetchRequest:
    return ProviderFetchRequest(
        symbols=("AAPL",),
        required_metrics=SUPPORTED_METRICS,
        include_statements=True,
        include_history=True,
        history_from=datetime(2025, 7, 18, tzinfo=UTC),
        history_to=datetime(2025, 7, 21, tzinfo=UTC),
    )


def test_successfully_maps_current_stable_responses_and_preserves_provenance() -> None:
    api = FixtureApi()
    adapter = provider(api)

    result = adapter.fetch_records(full_request(), credential())

    assert result.status is ProviderFetchStatus.COMPLETE
    assert result.diagnostics == ()
    record = result.records[0]
    assert record.identity.symbol == "AAPL"
    assert record.identity.exchange == "NASDAQ"
    assert record.market.price is not None
    assert record.market.price.value == Decimal("200.00")
    assert record.market.price.source_provider == "fmp"
    assert record.market.price.as_of == datetime.fromtimestamp(1753132800, tz=UTC)
    assert record.market.daily_change_pct is not None
    assert record.market.daily_change_pct.value == Decimal("0.025")
    assert record.market.relative_volume is not None
    assert record.market.relative_volume.value == Decimal("1.5")
    assert record.market.distance_from_52w_high_pct is not None
    assert record.market.distance_from_52w_high_pct.value == Decimal("-0.2")
    assert record.market.distance_from_52w_low_pct is not None
    assert record.market.distance_from_52w_low_pct.value == Decimal("1")
    assert record.fundamentals.roe is not None
    assert record.fundamentals.roe.value == Decimal("0.32")
    assert record.fundamentals.roe.financial_period is not None
    assert record.fundamentals.roe.financial_period.kind.value == "TTM"
    assert record.fundamentals.revenue_growth_yoy is not None
    assert record.fundamentals.revenue_growth_yoy.value == Decimal("0.2")
    assert record.fundamentals.free_cash_flow is not None
    assert record.fundamentals.free_cash_flow.currency == "USD"
    assert len(result.statements) == 5
    assert result.statements[0].financial_period.fiscal_year == 2025
    assert result.statements[0].financial_period.source_timestamp_text == "2025-10-31 06:01:26"
    assert len(result.histories) == 1
    assert result.histories[0].bars[0].adjusted_close == Decimal("199.5")
    assert all(request.headers["apikey"] == TEST_KEY for request in api.requests)
    assert all("apikey" not in request.url.params for request in api.requests)
    adapter.close()


def test_normalized_resource_cache_reuses_full_fetch_and_universe_across_adapters() -> None:
    api = FixtureApi()
    cache = MemoryProviderCache()
    first_adapter = provider(api, cache=cache)

    first = first_adapter.fetch_records(full_request(), credential())
    first_request_count = len(api.requests)
    second = first_adapter.fetch_records(full_request(), credential())

    assert len(api.requests) == first_request_count
    assert second.records == first.records
    assert second.statements == first.statements
    assert second.histories == first.histories
    assert {item.code for item in second.diagnostics} == {ProviderDiagnosticCode.CACHE_HIT}

    first_adapter.security_universe(ProviderUniverseRequest(limit=10), credential())
    universe_request_count = len(api.requests)
    second_adapter = provider(api, cache=cache)
    page = second_adapter.security_universe(ProviderUniverseRequest(limit=10), credential())

    assert len(api.requests) == universe_request_count
    assert page.securities[0].symbol == "AAA"
    assert cache.status().total_entries == 4

    before_refresh = len(api.requests)
    refreshed = second_adapter.fetch_records(
        full_request().model_copy(update={"refresh": True}), credential()
    )
    second_adapter.security_universe(ProviderUniverseRequest(limit=10, refresh=True), credential())

    assert len(api.requests) > before_refresh
    assert ProviderDiagnosticCode.CACHE_HIT not in {item.code for item in refreshed.diagnostics}
    first_adapter.close()
    second_adapter.close()


def test_quarterly_period_remains_distinct_from_annual_period() -> None:
    statement = map_statement(
        FmpIncomeStatementDto.model_validate(
            {
                "date": "2025-03-29",
                "symbol": "AAPL",
                "reportedCurrency": "USD",
                "fiscalYear": 2025,
                "period": "Q1",
                "revenue": 100,
            }
        ),
        FinancialStatementType.INCOME,
        datetime(2025, 4, 1, tzinfo=UTC),
    )

    assert statement.financial_period.kind.value == "Q1"
    assert statement.financial_period.fiscal_year == 2025


def test_stock_list_is_locally_paginated_without_repeating_the_upstream_call() -> None:
    api = FixtureApi()
    adapter = provider(api)

    first = adapter.security_universe(ProviderUniverseRequest(limit=2), credential())
    second = adapter.security_universe(
        ProviderUniverseRequest(limit=2, cursor=first.next_cursor), credential()
    )

    assert tuple(item.symbol for item in first.securities) == ("AAA", "BBB")
    assert first.next_cursor == "2"
    assert first.is_complete is False
    assert first.diagnostics[0].code is ProviderDiagnosticCode.UNIVERSE_LIMITATION
    assert tuple(item.symbol for item in second.securities) == ("CCC",)
    assert second.is_complete is True
    assert second.diagnostics == ()
    assert sum(request.url.path.endswith("stock-list") for request in api.requests) == 1
    adapter.close()


def test_officially_supported_filters_are_sent_to_company_screener() -> None:
    api = FixtureApi()
    adapter = provider(api)
    filters = FilterService(create_metric_registry())
    state = filters.add(SessionState(), ("price", ">", "10")).state
    state = filters.add(state, ("sector", "=", "Technology")).state

    page = adapter.security_universe(
        ProviderUniverseRequest(filters=state.active_filters, limit=25), credential()
    )

    request = api.requests[0]
    assert request.url.path.endswith("company-screener")
    assert request.url.params["priceMoreThan"] == "10"
    assert request.url.params["sector"] == "Technology"
    assert request.url.params["limit"] == "25"
    assert page.securities[0].symbol == "AAPL"
    adapter.close()


def test_missing_fields_remain_explicit_missing_observations() -> None:
    api = FixtureApi()
    api.body_by_endpoint["profile"] = b'[{"symbol":"AAPL","exchangeShortName":"NASDAQ"}]'
    api.body_by_endpoint["batch-quote"] = b'[{"symbol":"AAPL","exchange":"NASDAQ"}]'
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"price"})),
        credential(),
    )

    observation = result.records[0].market.price
    assert observation is not None
    assert observation.value is None
    assert observation.freshness_status is FreshnessStatus.MISSING
    assert observation.missing_reason is MissingDataReason.NOT_PROVIDED
    adapter.close()


def test_quote_only_batch_has_no_per_symbol_profile_requests() -> None:
    api = FixtureApi()
    api.body_by_endpoint["batch-quote"] = b"""[
        {"symbol":"AAA","exchange":"NYSE","price":10,"volume":1000},
        {"symbol":"BBB","exchange":"NASDAQ","price":20,"volume":2000},
        {"symbol":"CCC","exchange":"NYSE","price":30,"volume":3000}
    ]"""
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAA", "BBB", "CCC"),
            required_metrics=frozenset({"price", "volume"}),
        ),
        credential(),
    )

    assert result.status is ProviderFetchStatus.COMPLETE
    assert len(result.records) == 3
    assert sum(request.url.path.endswith("batch-quote") for request in api.requests) == 1
    assert not any(request.url.path.endswith("profile") for request in api.requests)
    assert not any(request.url.path.endswith("/quote") for request in api.requests)
    adapter.close()


def test_batch_quote_average_volume_avoids_profile_for_relative_volume() -> None:
    api = FixtureApi()
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAPL",),
            required_metrics=frozenset({"relative_volume"}),
        ),
        credential(),
    )

    relative_volume = result.records[0].market.relative_volume
    assert relative_volume is not None
    assert relative_volume.value == Decimal("1.5")
    assert not any(request.url.path.endswith("profile") for request in api.requests)
    adapter.close()


def test_negative_pe_is_not_a_usable_low_valuation() -> None:
    api = FixtureApi()
    api.body_by_endpoint["ratios-ttm"] = b'[{"symbol":"AAPL","priceToEarningsRatioTTM":-5}]'
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"trailing_pe"})),
        credential(),
    )

    observation = result.records[0].fundamentals.trailing_pe
    assert observation is not None
    assert observation.value is None
    assert observation.missing_reason is MissingDataReason.NOT_APPLICABLE
    adapter.close()


def test_invalid_key_is_not_retried_and_is_safely_reported() -> None:
    api = FixtureApi()
    for endpoint in ("batch-quote", "quote", "profile"):
        api.status_by_endpoint[endpoint] = 403
    adapter = provider(api, attempts=3)

    validation = adapter.validate_api_key(credential())

    assert validation.state.value == "rejected"
    assert len(api.requests) == 1
    with pytest.raises(ProviderAuthenticationError) as captured:
        adapter.fetch_records(
            ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"price"})),
            credential(),
        )
    assert TEST_KEY not in str(captured.value)
    assert len(api.requests) == 4
    adapter.close()


def test_capability_discovery_reports_subscription_gaps_without_fabrication() -> None:
    api = FixtureApi()
    for endpoint in (
        "stock-list",
        "company-screener",
        "actively-trading-list",
        "quote",
        "ratios-ttm",
        "key-metrics-ttm",
        "income-statement",
        "cash-flow-statement",
        "balance-sheet-statement",
        "full",
    ):
        api.status_by_endpoint[endpoint] = 403
    adapter = provider(api)

    capabilities = adapter.discover_capabilities(credential())

    assert capabilities.features == frozenset({ProviderFeature.COMPANY_PROFILES})
    assert capabilities.supports_metric("price")
    assert not capabilities.supports_metric("roe")
    assert any(
        limitation.reason is CapabilityLimitationReason.SUBSCRIPTION
        for limitation in capabilities.limitations
    )
    adapter.close()


def test_company_screener_is_used_when_stock_list_is_not_in_account_plan() -> None:
    api = FixtureApi()
    api.status_by_endpoint["stock-list"] = 403
    adapter = provider(api)

    capabilities = adapter.discover_capabilities(credential())
    page = adapter.security_universe(ProviderUniverseRequest(limit=10), credential())

    assert ProviderFeature.SECURITY_UNIVERSE in capabilities.features
    assert capabilities.universes == ("listed-stocks",)
    assert page.securities[0].symbol == "AAPL"
    assert not any(
        limitation.feature is ProviderFeature.SECURITY_UNIVERSE
        and limitation.reason is CapabilityLimitationReason.SUBSCRIPTION
        for limitation in capabilities.limitations
    )
    screener_requests = [
        request for request in api.requests if request.url.path.endswith("company-screener")
    ]
    assert len(screener_requests) == 2
    assert screener_requests[0].url.params["limit"] == "1"
    assert screener_requests[1].url.params["limit"] == "10000"
    assert screener_requests[1].url.params["isActivelyTrading"] == "true"
    assert sum(request.url.path.endswith("stock-list") for request in api.requests) == 1
    assert not any(request.url.path.endswith("actively-trading-list") for request in api.requests)
    adapter.close()


def test_actively_trading_list_is_used_when_two_primary_routes_are_not_permitted() -> None:
    api = FixtureApi()
    api.status_by_endpoint["stock-list"] = 403
    api.status_by_endpoint["company-screener"] = 403
    adapter = provider(api)

    capabilities = adapter.discover_capabilities(credential())
    page = adapter.security_universe(ProviderUniverseRequest(limit=2), credential())

    assert ProviderFeature.SECURITY_UNIVERSE in capabilities.features
    assert capabilities.universes == ("listed-stocks",)
    assert tuple(item.symbol for item in page.securities) == ("AAA", "BBB")
    assert not any(
        limitation.feature is ProviderFeature.SECURITY_UNIVERSE
        and limitation.reason is CapabilityLimitationReason.SUBSCRIPTION
        for limitation in capabilities.limitations
    )
    active_requests = [
        request for request in api.requests if request.url.path.endswith("actively-trading-list")
    ]
    assert len(active_requests) == 2
    assert all(not request.url.params for request in active_requests)
    assert sum(request.url.path.endswith("stock-list") for request in api.requests) == 1
    assert sum(request.url.path.endswith("company-screener") for request in api.requests) == 1
    adapter.close()


@pytest.mark.parametrize(
    "body",
    [
        b"[]",
        b'[{"symbol":"AAA","name":"Alpha"}]',
    ],
)
def test_actively_trading_list_requires_a_canonical_exchange(body: bytes) -> None:
    api = FixtureApi()
    api.status_by_endpoint["stock-list"] = 403
    api.status_by_endpoint["company-screener"] = 403
    api.body_by_endpoint["actively-trading-list"] = body
    adapter = provider(api)

    capabilities = adapter.discover_capabilities(credential())

    assert ProviderFeature.SECURITY_UNIVERSE not in capabilities.features
    assert any(
        limitation.feature is ProviderFeature.SECURITY_UNIVERSE
        and limitation.reason is CapabilityLimitationReason.UNVERIFIED
        and "canonical security identities" in limitation.message
        for limitation in capabilities.limitations
    )
    with pytest.raises(ProviderMalformedResponseError):
        adapter.security_universe(ProviderUniverseRequest(limit=10), credential())
    adapter.close()


def test_rate_limit_returns_profile_as_a_partial_result() -> None:
    api = FixtureApi()
    api.body_by_endpoint["profile"] = b'[{"symbol":"AAPL","exchangeShortName":"NASDAQ"}]'
    api.status_by_endpoint["batch-quote"] = 429
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"price"})),
        credential(),
    )

    assert result.status is ProviderFetchStatus.PARTIAL
    assert result.records[0].market.price is not None
    assert result.records[0].market.price.value is None
    assert result.diagnostics[0].code is ProviderDiagnosticCode.RATE_LIMITED
    adapter.close()


def test_optional_server_failure_preserves_quote_and_reports_partial_result() -> None:
    api = FixtureApi()
    api.status_by_endpoint["ratios-ttm"] = 500
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAPL",), required_metrics=frozenset({"price", "trailing_pe"})
        ),
        credential(),
    )

    assert result.status is ProviderFetchStatus.PARTIAL
    assert result.records[0].market.price is not None
    assert result.records[0].market.price.value == Decimal("200.00")
    assert result.records[0].fundamentals.trailing_pe is not None
    assert result.records[0].fundamentals.trailing_pe.value is None
    assert result.diagnostics[0].code is ProviderDiagnosticCode.PROVIDER_FAILURE
    adapter.close()


def test_subscription_limited_ratio_does_not_block_supported_key_metrics() -> None:
    api = FixtureApi()
    api.status_by_endpoint["ratios-ttm"] = 403
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAPL",),
            required_metrics=frozenset({"trailing_pe", "roe"}),
        ),
        credential(),
    )

    assert result.status is ProviderFetchStatus.PARTIAL
    assert result.records[0].fundamentals.trailing_pe is not None
    assert result.records[0].fundamentals.trailing_pe.value is None
    assert result.records[0].fundamentals.roe is not None
    assert result.records[0].fundamentals.roe.value == Decimal("0.32")
    assert result.diagnostics[0].code is ProviderDiagnosticCode.CAPABILITY_UNAVAILABLE
    adapter.close()


def test_batch_quote_subscription_gap_falls_back_to_bounded_single_quotes() -> None:
    api = FixtureApi()
    api.status_by_endpoint["batch-quote"] = 403
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"volume"})),
        credential(),
    )

    assert result.status is ProviderFetchStatus.COMPLETE
    assert result.records[0].market.volume is not None
    assert result.records[0].market.volume.value == 1_500_000
    assert any(request.url.path.endswith("quote") for request in api.requests)
    adapter.close()


def test_malformed_profile_is_a_sanitized_failed_symbol_result() -> None:
    api = FixtureApi()
    api.body_by_endpoint["profile"] = b'{"unexpected":"object"}'
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAPL",),
            required_metrics=frozenset({"price", "country"}),
        ),
        credential(),
    )

    assert result.status is ProviderFetchStatus.FAILED
    assert result.records == ()
    assert result.diagnostics[0].code is ProviderDiagnosticCode.MALFORMED_RESPONSE
    assert TEST_KEY not in str(result)
    assert "unexpected" not in str(result)
    adapter.close()


def test_nonstandard_minor_unit_currency_is_not_treated_as_iso_major_currency() -> None:
    api = FixtureApi()
    api.body_by_endpoint["profile"] = fixture("profile.json").replace(b'"USD"', b'"GBp"')
    adapter = provider(api)

    result = adapter.fetch_records(
        ProviderFetchRequest(
            symbols=("AAPL",),
            required_metrics=frozenset({"price", "country"}),
        ),
        credential(),
    )

    observation = result.records[0].market.price
    assert observation is not None
    assert observation.value is None
    assert observation.missing_reason is MissingDataReason.INVALID_SOURCE_VALUE
    assert observation.source_currency_text == "GBp"
    adapter.close()


class MemoryRecordCache:
    """Small test cache proving the adapter's normalized cache integration."""

    def __init__(self) -> None:
        self.records: dict[tuple[str, str, str], StockRecord] = {}

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        return self.records.get((provider_id, symbol, schema_version))

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        self.records[(provider_id, symbol, schema_version)] = record


def test_repeated_ticker_request_can_reuse_only_normalized_cached_data() -> None:
    api = FixtureApi()
    cache = MemoryRecordCache()
    adapter = FmpProvider(
        FmpProviderSettings(maximum_attempts=1, minimum_request_interval_seconds=0),
        transport=httpx.MockTransport(api),
        clock=FixedClock(),
        cache=cache,
    )
    request = ProviderFetchRequest(symbols=("AAPL",), required_metrics=frozenset({"price"}))

    first = adapter.fetch_records(request, credential())
    call_count = len(api.requests)
    second = adapter.fetch_records(request, credential())

    assert first.records == second.records
    assert len(api.requests) == call_count
    assert second.diagnostics[0].code is ProviderDiagnosticCode.CACHE_HIT
    adapter.close()
