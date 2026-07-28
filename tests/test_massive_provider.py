"""Massive adapter tests using synthetic responses and no live credential."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    ProviderAuthenticationError,
    ProviderMalformedResponseError,
    ProviderRequestError,
)
from stock_screener.domain.market_data import (
    FinancialStatementType,
    ProviderDiagnosticCode,
    ProviderFetchStatus,
)
from stock_screener.domain.observations import FreshnessStatus, MissingDataReason
from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    CredentialValidationState,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
    ProviderUsageSource,
)
from stock_screener.domain.stocks import SecurityType
from stock_screener.providers.massive import MassiveProvider, MassiveProviderSettings
from stock_screener.providers.massive.adapter import (
    ADAPTER_SCHEMA_VERSION,
    SUPPORTED_METRICS,
    UNIVERSE_ID,
)
from stock_screener.providers.massive.mapping import (
    map_financial_period,
    map_history,
    map_record,
    map_statement,
    map_ticker,
)
from stock_screener.providers.massive.models import (
    MassiveAggregateBarDto,
    MassiveBalanceSheetDto,
    MassiveCashFlowStatementDto,
    MassiveIncomeStatementDto,
    MassiveRatioDto,
    MassiveSnapshotDto,
    MassiveTickerDto,
)
from stock_screener.storage.repositories import MemoryProviderCache
from tests.helpers import FixedClock

TEST_KEY = "synthetic-massive-key-never-real"
NOW = datetime(2026, 7, 28, 12, 30, tzinfo=UTC)


def ticker_row(symbol: str = "AAPL", *, exchange: str | None = "XNAS") -> dict[str, Any]:
    row: dict[str, Any] = {
        "ticker": symbol,
        "name": f"{symbol} Synthetic Corp.",
        "currency_name": "usd",
        "locale": "us",
        "market": "stocks",
        "type": "CS",
        "active": True,
        "last_updated_utc": "2026-07-27T00:00:00Z",
    }
    if exchange is not None:
        row["primary_exchange"] = exchange
    return row


def snapshot_row(symbol: str = "AAPL") -> dict[str, Any]:
    return {
        "ticker": symbol,
        "day": {"c": 20, "h": 21, "l": 18, "o": 19, "v": 2_000_000},
        "prevDay": {"c": 16, "h": 17, "l": 15, "o": 16, "v": 1_500_000},
        "todaysChangePerc": 25,
        "updated": 1_753_132_800_000_000_000,
    }


def ratio_row(symbol: str = "AAPL") -> dict[str, Any]:
    return {
        "ticker": symbol,
        "date": "2026-07-27",
        "price": 20,
        "average_volume": 1_000_000,
        "market_cap": 2_000_000_000,
        "price_to_earnings": 10,
        "price_to_book": 2,
        "price_to_sales": 3,
        "price_to_free_cash_flow": 10,
        "return_on_assets": 0.12,
        "return_on_equity": 0.25,
        "debt_to_equity": 0.5,
        "current": 1.8,
        "ev_to_ebitda": 8,
        "free_cash_flow": 500_000_000,
    }


def income_rows(symbol: str = "AAPL") -> list[dict[str, Any]]:
    return [
        {
            "tickers": [symbol],
            "period_end": "2025-12-31",
            "filing_date": "2026-02-15",
            "fiscal_year": 2025,
            "timeframe": "annual",
            "revenue": 120,
            "gross_profit": 72,
            "operating_income": 36,
            "net_income_loss_attributable_common_shareholders": 24,
            "basic_earnings_per_share": 6,
        },
        {
            "tickers": [symbol],
            "period_end": "2024-12-31",
            "filing_date": "2025-02-15",
            "fiscal_year": 2024,
            "timeframe": "annual",
            "revenue": 100,
            "gross_profit": 50,
            "operating_income": 20,
            "net_income_loss_attributable_common_shareholders": 10,
            "basic_earnings_per_share": 4,
        },
    ]


def cash_rows(symbol: str = "AAPL") -> list[dict[str, Any]]:
    return [
        {
            "tickers": [symbol],
            "period_end": "2025-12-31",
            "filing_date": "2026-02-15",
            "fiscal_year": 2025,
            "timeframe": "annual",
            "net_cash_from_operating_activities": 60,
            "purchase_of_property_plant_and_equipment": -10,
        }
    ]


def balance_rows(symbol: str = "AAPL") -> list[dict[str, Any]]:
    return [
        {
            "tickers": [symbol],
            "period_end": "2025-12-31",
            "filing_date": "2026-02-15",
            "fiscal_year": 2025,
            "timeframe": "annual",
            "total_assets": 500,
            "total_liabilities": 200,
            "total_debt": 100,
            "equity_attributable_to_parent": 300,
            "cash_and_equivalents": 50,
        }
    ]


def aggregate_rows() -> list[dict[str, Any]]:
    return [
        {"c": 20, "h": 21, "l": 18, "o": 19, "t": 1_753_132_800_000, "v": 2_000_000},
        {"c": 16, "h": 17, "l": 15, "o": 16, "t": 1_753_046_400_000, "v": 1_000_000},
    ]


class MassiveFixtureApi:
    """Serve documented response shapes and allow per-route failures."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.status_by_suffix: dict[str, int] = {}
        self.raw_by_suffix: dict[str, bytes] = {}
        self.next_url = "https://api.massive.com/v3/reference/tickers?cursor=next-page"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        suffix = self._suffix(path)
        status = self.status_by_suffix.get(suffix, 200)
        if suffix in self.raw_by_suffix:
            return httpx.Response(status, content=self.raw_by_suffix[suffix], request=request)
        payload = self._payload(path, request)
        return httpx.Response(status, json=payload, request=request)

    @staticmethod
    def _suffix(path: str) -> str:
        if "/aggs/" in path:
            return "aggregates"
        return path.rsplit("/", maxsplit=1)[-1]

    def _payload(self, path: str, request: httpx.Request) -> dict[str, Any]:
        if path == "/v3/reference/tickers":
            ticker = request.url.params.get("ticker")
            cursor = request.url.params.get("cursor")
            if ticker:
                return {"status": "OK", "results": [ticker_row(ticker)]}
            if cursor:
                return {"status": "OK", "results": [ticker_row("MSFT")]}
            return {
                "status": "OK",
                "results": [ticker_row()],
                "next_url": self.next_url,
            }
        if path.endswith("/snapshots/full-market-snapshot"):
            raise AssertionError("obsolete endpoint")
        if path == "/v2/snapshot/locale/us/markets/stocks/tickers":
            symbols = request.url.params.get("tickers", "").split(",")
            return {"status": "OK", "tickers": [snapshot_row(symbol) for symbol in symbols]}
        if path == "/stocks/financials/v1/ratios":
            requested = request.url.params.get("ticker")
            symbols = [requested] if requested else ["AAPL", "MSFT"]
            return {"status": "OK", "results": [ratio_row(symbol) for symbol in symbols]}
        if path == "/stocks/financials/v1/income-statements":
            return {
                "status": "OK",
                "results": income_rows(request.url.params.get("tickers", "AAPL")),
            }
        if path == "/stocks/financials/v1/cash-flow-statements":
            return {
                "status": "OK",
                "results": cash_rows(request.url.params.get("tickers", "AAPL")),
            }
        if path == "/stocks/financials/v1/balance-sheets":
            return {
                "status": "OK",
                "results": balance_rows(request.url.params.get("tickers", "AAPL")),
            }
        if "/v2/aggs/ticker/" in path:
            return {
                "status": "OK",
                "adjusted": True,
                "results": aggregate_rows(),
            }
        raise AssertionError(f"unexpected synthetic route: {path}")


def provider(
    api: MassiveFixtureApi,
    *,
    cache: MemoryProviderCache | None = None,
    attempts: int = 1,
) -> MassiveProvider:
    return MassiveProvider(
        MassiveProviderSettings(
            maximum_attempts=attempts,
            maximum_concurrency=2,
            snapshot_batch_size=2,
        ),
        transport=httpx.MockTransport(api),
        clock=FixedClock(NOW),
        cache=cache,
        resource_cache=cache,
    )


def credential() -> SecretValue:
    return SecretValue(TEST_KEY)


def full_request(*, symbols: tuple[str, ...] = ("AAPL",)) -> ProviderFetchRequest:
    return ProviderFetchRequest(
        symbols=symbols,
        required_metrics=SUPPORTED_METRICS,
        include_statements=True,
        include_history=True,
        history_from=datetime(2025, 1, 1, tzinfo=UTC),
        history_to=NOW,
    )


def test_descriptor_static_capabilities_and_usage_are_explicit() -> None:
    api = MassiveFixtureApi()
    adapter = provider(api)

    descriptor = adapter.descriptor()
    capabilities = adapter.capabilities()
    usage = adapter.usage(credential())

    assert descriptor.provider_id == "massive"
    assert "Polygon.io" in descriptor.display_name
    assert descriptor.requires_api_key
    assert capabilities.capability_version == ADAPTER_SCHEMA_VERSION
    assert capabilities.universes == (UNIVERSE_ID,)
    assert ProviderFeature.SECURITY_UNIVERSE in capabilities.features
    assert ProviderFeature.HISTORICAL_PRICES in capabilities.features
    assert "trailing_pe" in capabilities.supported_metrics
    assert "roic" not in capabilities.supported_metrics
    assert usage.source is ProviderUsageSource.UNAVAILABLE
    assert usage.retrieved_at == NOW
    adapter.close()


def test_validates_with_bearer_header_and_discovers_account_capabilities() -> None:
    api = MassiveFixtureApi()
    adapter = provider(api)

    validation = adapter.validate_api_key(credential())
    capabilities = adapter.discover_capabilities(credential())

    assert validation.state is CredentialValidationState.VALID
    assert capabilities.features == frozenset(
        {
            ProviderFeature.SECURITY_UNIVERSE,
            ProviderFeature.QUOTE_DATA,
            ProviderFeature.COMPANY_PROFILES,
            ProviderFeature.FUNDAMENTAL_RATIOS,
            ProviderFeature.FINANCIAL_STATEMENTS,
            ProviderFeature.HISTORICAL_PRICES,
            ProviderFeature.TECHNICAL_INPUT_DATA,
        }
    )
    assert "relative_volume" in capabilities.supported_metrics
    assert "revenue_growth_yoy" in capabilities.supported_metrics
    assert all(request.headers["Authorization"] == f"Bearer {TEST_KEY}" for request in api.requests)
    assert all("apiKey" not in request.url.params for request in api.requests)
    adapter.close()


def test_missing_invalid_and_unverified_credentials_are_distinguished() -> None:
    missing_adapter = provider(MassiveFixtureApi())
    missing_validation = missing_adapter.validate_api_key(None)
    missing_capabilities = missing_adapter.discover_capabilities(None)

    assert missing_validation.state is CredentialValidationState.REJECTED
    assert missing_capabilities.features == frozenset()
    assert (
        missing_capabilities.limitations[0].reason is CapabilityLimitationReason.CREDENTIAL_REQUIRED
    )
    with pytest.raises(ProviderAuthenticationError):
        missing_adapter.security_universe(ProviderUniverseRequest(), None)

    rejected_api = MassiveFixtureApi()
    rejected_api.status_by_suffix["tickers"] = 401
    rejected_adapter = provider(rejected_api)
    assert (
        rejected_adapter.validate_api_key(credential()).state is CredentialValidationState.REJECTED
    )
    with pytest.raises(ProviderAuthenticationError):
        rejected_adapter.discover_capabilities(credential())

    failed_api = MassiveFixtureApi()
    failed_api.status_by_suffix["tickers"] = 500
    failed_adapter = provider(failed_api)
    assert (
        failed_adapter.validate_api_key(credential()).state is CredentialValidationState.UNVERIFIED
    )


def test_subscription_probes_preserve_only_verified_reference_capabilities() -> None:
    api = MassiveFixtureApi()
    for suffix in ("tickers", "ratios", "income-statements", "cash-flow-statements", "aggregates"):
        if suffix != "tickers":
            api.status_by_suffix[suffix] = 403
    # The shared "tickers" suffix is used by reference and snapshot; make only snapshot reject.
    original = api.__call__

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v2/snapshot/"):
            return httpx.Response(403, request=request)
        return original(request)

    adapter = MassiveProvider(
        MassiveProviderSettings(maximum_attempts=1),
        transport=httpx.MockTransport(route),
        clock=FixedClock(NOW),
    )

    capabilities = adapter.discover_capabilities(credential())

    assert capabilities.features == frozenset(
        {ProviderFeature.SECURITY_UNIVERSE, ProviderFeature.COMPANY_PROFILES}
    )
    assert capabilities.supported_metrics == frozenset(
        {"symbol", "exchange", "security_type", "country"}
    )
    assert any(
        item.reason is CapabilityLimitationReason.SUBSCRIPTION for item in capabilities.limitations
    )


def test_universe_paginates_locally_and_reuses_normalized_cache() -> None:
    api = MassiveFixtureApi()
    cache = MemoryProviderCache()
    adapter = provider(api, cache=cache)

    first = adapter.security_universe(
        ProviderUniverseRequest(universe_id=UNIVERSE_ID, limit=1),
        credential(),
    )
    request_count = len(api.requests)
    second = adapter.security_universe(
        ProviderUniverseRequest(universe_id=UNIVERSE_ID, cursor=first.next_cursor, limit=1),
        credential(),
    )

    assert first.securities[0].symbol == "AAPL"
    assert first.next_cursor == "1"
    assert first.diagnostics[0].code is ProviderDiagnosticCode.UNIVERSE_LIMITATION
    assert second.securities[0].symbol == "MSFT"
    assert second.is_complete
    assert second.diagnostics == ()
    assert len(api.requests) == request_count

    second_adapter = provider(api, cache=cache)
    cached = second_adapter.security_universe(
        ProviderUniverseRequest(limit=2),
        credential(),
    )
    assert tuple(item.symbol for item in cached.securities) == ("AAPL", "MSFT")
    assert len(api.requests) == request_count

    refreshed = second_adapter.security_universe(
        ProviderUniverseRequest(limit=2, refresh=True),
        credential(),
    )
    assert len(refreshed.securities) == 2
    assert len(api.requests) > request_count


@pytest.mark.parametrize("cursor", ("-1", "01", "not-a-number"))
def test_universe_rejects_invalid_local_cursor(cursor: str) -> None:
    with pytest.raises(ProviderRequestError):
        provider(MassiveFixtureApi()).security_universe(
            ProviderUniverseRequest(cursor=cursor),
            credential(),
        )


def test_universe_rejects_unknown_universe_and_unsafe_next_url() -> None:
    adapter = provider(MassiveFixtureApi())
    with pytest.raises(ProviderRequestError):
        adapter.security_universe(
            ProviderUniverseRequest(universe_id="not-supported"),
            credential(),
        )

    api = MassiveFixtureApi()
    api.next_url = "https://evil.example/v3/reference/tickers?cursor=stolen"
    with pytest.raises(ProviderMalformedResponseError):
        provider(api).security_universe(ProviderUniverseRequest(), credential())


def test_full_fetch_maps_quotes_ratios_statements_history_and_cache() -> None:
    api = MassiveFixtureApi()
    cache = MemoryProviderCache()
    adapter = provider(api, cache=cache)
    adapter.security_universe(ProviderUniverseRequest(limit=10), credential())

    result = adapter.fetch_records(full_request(), credential())

    assert result.status is ProviderFetchStatus.COMPLETE
    assert result.diagnostics == ()
    record = result.records[0]
    assert record.identity.symbol == "AAPL"
    assert record.identity.exchange == "XNAS"
    assert record.market.price is not None
    assert record.market.price.value == Decimal(20)
    assert record.market.price.currency == "USD"
    assert record.market.daily_change_pct is not None
    assert record.market.daily_change_pct.value == Decimal("0.25")
    assert record.market.relative_volume is not None
    assert record.market.relative_volume.value == Decimal(2)
    assert record.market.dollar_volume is not None
    assert record.market.dollar_volume.value == Decimal(40_000_000)
    assert record.fundamentals.trailing_pe is not None
    assert record.fundamentals.trailing_pe.value == Decimal(10)
    assert record.fundamentals.free_cash_flow_yield is not None
    assert record.fundamentals.free_cash_flow_yield.value == Decimal("0.1")
    assert record.fundamentals.operating_margin is not None
    assert record.fundamentals.operating_margin.value == Decimal("0.3")
    assert record.fundamentals.revenue_growth_yoy is not None
    assert record.fundamentals.revenue_growth_yoy.value == Decimal("0.2")
    assert record.fundamentals.eps_growth_yoy is not None
    assert record.fundamentals.eps_growth_yoy.value == Decimal("0.5")
    assert record.fundamentals.free_cash_flow is not None
    assert record.fundamentals.free_cash_flow.value == Decimal(50)
    assert {item.statement_type for item in result.statements} == {
        FinancialStatementType.INCOME,
        FinancialStatementType.BALANCE_SHEET,
        FinancialStatementType.CASH_FLOW,
    }
    assert result.histories[0].bars[0].close == Decimal(20)
    assert result.histories[0].bars[0].adjusted_close == Decimal(20)

    request_count = len(api.requests)
    cached = adapter.fetch_records(full_request(), credential())
    assert len(api.requests) == request_count
    assert cached.records == result.records
    assert cached.statements == result.statements
    assert cached.histories == result.histories
    assert {item.code for item in cached.diagnostics} == {ProviderDiagnosticCode.CACHE_HIT}


def test_fetch_batches_snapshots_and_directly_resolves_missing_identity() -> None:
    api = MassiveFixtureApi()
    adapter = provider(api)
    request = ProviderFetchRequest(
        symbols=("AAPL", "MSFT"),
        required_metrics=frozenset({"price", "daily_change_pct"}),
    )

    result = adapter.fetch_records(request, credential())

    assert result.status is ProviderFetchStatus.COMPLETE
    assert tuple(item.identity.symbol for item in result.records) == ("AAPL", "MSFT")
    snapshot_requests = [
        request
        for request in api.requests
        if request.url.path == "/v2/snapshot/locale/us/markets/stocks/tickers"
    ]
    assert len(snapshot_requests) == 1
    assert snapshot_requests[0].url.params["tickers"] == "AAPL,MSFT"


def test_runtime_optional_outages_return_sanitized_partial_diagnostics() -> None:
    api = MassiveFixtureApi()
    api.status_by_suffix["ratios"] = 500
    api.status_by_suffix["income-statements"] = 429
    api.status_by_suffix["cash-flow-statements"] = 403
    api.status_by_suffix["balance-sheets"] = 200
    api.raw_by_suffix["balance-sheets"] = b'{"status":"OK","results":"bad"}'
    api.status_by_suffix["aggregates"] = 500
    adapter = provider(api)

    result = adapter.fetch_records(full_request(), credential())

    assert result.status is ProviderFetchStatus.PARTIAL
    assert result.records[0].fundamentals.trailing_pe is not None
    assert result.records[0].fundamentals.trailing_pe.freshness_status is FreshnessStatus.MISSING
    assert (
        result.records[0].fundamentals.trailing_pe.missing_reason is MissingDataReason.NOT_PROVIDED
    )
    codes = {item.code for item in result.diagnostics}
    assert ProviderDiagnosticCode.PROVIDER_FAILURE in codes
    assert ProviderDiagnosticCode.RATE_LIMITED in codes
    assert ProviderDiagnosticCode.CAPABILITY_UNAVAILABLE in codes
    assert ProviderDiagnosticCode.MALFORMED_RESPONSE in codes
    assert TEST_KEY not in repr(result)


def test_malformed_json_status_and_nonfinite_values_are_rejected() -> None:
    for body in (
        b"{",
        b'{"status":"ERROR","results":[]}',
        b'{"status":"OK","results":[{"ticker":"AAPL","date":"2026-01-01","price":NaN}]}',
    ):
        api = MassiveFixtureApi()
        api.raw_by_suffix["tickers"] = body
        adapter = provider(api)
        with pytest.raises((ProviderMalformedResponseError, ProviderRequestError)):
            adapter.discover_capabilities(credential())


def test_mapping_handles_missing_values_negative_pe_and_derived_change() -> None:
    identity = map_ticker(MassiveTickerDto.model_validate(ticker_row()))
    snapshot_payload = snapshot_row()
    snapshot_payload.pop("todaysChangePerc")
    ratio_payload = ratio_row()
    ratio_payload["price_to_earnings"] = -4
    ratio_payload["price_to_free_cash_flow"] = 0
    ratio = MassiveRatioDto.model_validate(ratio_payload)
    snapshot = MassiveSnapshotDto.model_validate(snapshot_payload)

    record = map_record(
        identity=identity,
        observed_at=NOW,
        required_metrics=frozenset({"trailing_pe", "free_cash_flow_yield", "forward_pe", "roic"}),
        snapshot=snapshot,
        ratio=ratio,
    )

    assert record.market.daily_change_pct is not None
    assert record.market.daily_change_pct.value == Decimal("0.25")
    assert record.fundamentals.trailing_pe is not None
    assert record.fundamentals.trailing_pe.value is None
    assert record.fundamentals.trailing_pe.missing_reason is MissingDataReason.NOT_APPLICABLE
    assert record.fundamentals.free_cash_flow_yield is not None
    assert record.fundamentals.free_cash_flow_yield.value is None
    assert record.fundamentals.forward_pe is not None
    assert record.fundamentals.roic is not None


def test_mapping_validates_security_types_periods_statements_and_history() -> None:
    type_cases = {
        "CS": SecurityType.COMMON_STOCK,
        "ADRC": SecurityType.ADR,
        "REIT": SecurityType.REIT,
        "ETF": SecurityType.ETF,
        "PFD": SecurityType.PREFERRED_STOCK,
        "UNIT": SecurityType.OTHER,
    }
    for source_type, expected in type_cases.items():
        payload = ticker_row()
        payload["type"] = source_type
        assert map_ticker(MassiveTickerDto.model_validate(payload)).security_type is expected

    missing_exchange = MassiveTickerDto.model_validate(ticker_row(exchange=None))
    with pytest.raises(ValueError, match="exchange"):
        map_ticker(missing_exchange)

    income = MassiveIncomeStatementDto.model_validate(income_rows()[0])
    quarter_payload = income_rows()[0]
    quarter_payload["timeframe"] = "quarterly"
    quarter_payload["fiscal_quarter"] = 3
    quarter = MassiveIncomeStatementDto.model_validate(quarter_payload)
    ttm_payload = income_rows()[0]
    ttm_payload["timeframe"] = "trailing_twelve_months"
    ttm = MassiveIncomeStatementDto.model_validate(ttm_payload)
    assert map_financial_period(income).kind.value == "FY"
    assert map_financial_period(quarter).kind.value == "Q3"
    assert map_financial_period(ttm).kind.value == "TTM"
    mapped_income = map_statement(income, FinancialStatementType.INCOME, NOW)
    assert mapped_income.line_items[0].value == Decimal(120)

    balance = MassiveBalanceSheetDto.model_validate(balance_rows()[0])
    cash = MassiveCashFlowStatementDto.model_validate(cash_rows()[0])
    assert map_statement(balance, FinancialStatementType.BALANCE_SHEET, NOW).line_items[
        2
    ].value == Decimal(100)
    assert map_statement(cash, FinancialStatementType.CASH_FLOW, NOW).line_items[
        -1
    ].value == Decimal(50)
    with pytest.raises(ValueError):
        map_statement(cash, FinancialStatementType.INCOME, NOW)

    bars = tuple(MassiveAggregateBarDto.model_validate(item) for item in aggregate_rows())
    history = map_history("AAPL", bars, NOW, adjusted=False)
    assert history.adjustment_status.value == "unadjusted"
    assert history.bars[0].adjusted_close is None


def test_invalid_volume_and_configuration_are_rejected() -> None:
    payload = snapshot_row()
    payload["day"]["v"] = Decimal("1.5")
    identity = map_ticker(MassiveTickerDto.model_validate(ticker_row()))
    with pytest.raises(ValueError, match="whole-share"):
        map_record(
            identity=identity,
            observed_at=NOW,
            required_metrics=frozenset({"volume"}),
            snapshot=MassiveSnapshotDto.model_validate(payload),
            ratio=None,
        )

    bars = aggregate_rows()
    bars[0]["v"] = Decimal("1.5")
    with pytest.raises(ValueError, match="whole-share"):
        map_history(
            "AAPL",
            tuple(MassiveAggregateBarDto.model_validate(item) for item in bars),
            NOW,
            adjusted=True,
        )

    with pytest.raises(ValidationError):
        MassiveProviderSettings(snapshot_batch_size=251)
