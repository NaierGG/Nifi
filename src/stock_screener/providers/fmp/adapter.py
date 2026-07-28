"""Current stable Financial Modeling Prep read-only provider adapter."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from threading import Lock, RLock
from time import monotonic, sleep
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from stock_screener.application.ports import NormalizedRecordCache, ProviderResourceCache
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    ApplicationError,
    ProviderAuthenticationError,
    ProviderMalformedResponseError,
    ProviderRateLimitError,
    ProviderRequestError,
)
from stock_screener.domain.filters import FilterOperator
from stock_screener.domain.limits import MAX_PROVIDER_JSON_ITEMS, MAX_PROVIDER_RESPONSE_BYTES
from stock_screener.domain.market_data import (
    FinancialStatementSnapshot,
    FinancialStatementType,
    HistoricalPriceSeries,
    ProviderDiagnostic,
    ProviderDiagnosticCode,
    ProviderFetchResult,
    ProviderFetchStatus,
    ProviderUniversePage,
)
from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    CredentialValidation,
    CredentialValidationState,
    ProviderCapabilities,
    ProviderCapabilityLimitation,
    ProviderDescriptor,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
    ProviderUsage,
    ProviderUsageSource,
)
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.providers.cache import NullNormalizedRecordCache, NullProviderResourceCache
from stock_screener.providers.fmp.mapping import (
    map_history,
    map_listed_stock,
    map_record,
    map_statement,
)
from stock_screener.providers.fmp.models import (
    FmpBalanceSheetDto,
    FmpCashFlowStatementDto,
    FmpHistoricalBarDto,
    FmpIncomeStatementDto,
    FmpKeyMetricsTtmDto,
    FmpListedStockDto,
    FmpProfileDto,
    FmpQuoteDto,
    FmpRatiosTtmDto,
)
from stock_screener.providers.http import HttpClientSettings, ProviderHttpClient
from stock_screener.utilities.clock import Clock, SystemClock

FMP_BASE_URL = "https://financialmodelingprep.com/stable/"
ADAPTER_SCHEMA_VERSION = "fmp-normalized-v1"

IDENTITY_METRICS = frozenset(
    {"symbol", "exchange", "sector", "industry", "security_type", "country"}
)
PROFILE_METRICS = frozenset({"price", "market_cap", "average_volume"}) | IDENTITY_METRICS
PROFILE_CLASSIFICATION_METRICS = frozenset({"sector", "industry", "security_type", "country"})
AVERAGE_VOLUME_METRICS = frozenset({"average_volume", "relative_volume"})
QUOTE_METRICS = frozenset(
    {
        "price",
        "market_cap",
        "volume",
        "relative_volume",
        "dollar_volume",
        "daily_change_pct",
        "distance_from_52w_high_pct",
        "distance_from_52w_low_pct",
        "sma50",
        "sma200",
    }
)
RATIO_METRICS = frozenset(
    {
        "trailing_pe",
        "price_to_book",
        "price_to_sales",
        "gross_margin",
        "operating_margin",
        "net_margin",
        "debt_to_equity",
        "current_ratio",
        "interest_coverage",
        "free_cash_flow_yield",
    }
)
KEY_METRICS = frozenset({"ev_to_ebitda", "roe", "roa", "roic", "free_cash_flow_yield"})
INCOME_METRICS = frozenset(
    {"revenue_growth_yoy", "eps_growth_yoy", "gross_margin", "operating_margin", "net_margin"}
)
CASH_FLOW_METRICS = frozenset({"free_cash_flow"})
SUPPORTED_METRICS = (
    PROFILE_METRICS
    | QUOTE_METRICS
    | RATIO_METRICS
    | KEY_METRICS
    | INCOME_METRICS
    | CASH_FLOW_METRICS
)
UNSUPPORTED_METRICS = frozenset(
    {
        "forward_pe",
        "sma20",
        "rsi14",
        "atr14",
        "atr14_pct",
        "high_20d_breakout",
        "high_52w_breakout",
    }
)


class FmpProviderSettings(BaseModel):
    """Bounded adapter policy; none of these fields may contain a credential."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = FMP_BASE_URL
    maximum_concurrency: int = Field(default=2, ge=1, le=8)
    quote_batch_size: int = Field(default=100, ge=1, le=250)
    minimum_request_interval_seconds: float = Field(default=0.05, ge=0, le=5)
    maximum_response_bytes: int = Field(
        default=MAX_PROVIDER_RESPONSE_BYTES, ge=1_024, le=30_000_000
    )
    maximum_json_items: int = Field(default=MAX_PROVIDER_JSON_ITEMS, ge=1, le=100_000)
    maximum_attempts: int = Field(default=3, ge=1, le=5)


@dataclass(frozen=True, slots=True)
class _SymbolPayload:
    profile: FmpProfileDto | None = None
    quote: FmpQuoteDto | None = None
    ratios: FmpRatiosTtmDto | None = None
    key_metrics: FmpKeyMetricsTtmDto | None = None
    income: tuple[FmpIncomeStatementDto, ...] = ()
    balance: tuple[FmpBalanceSheetDto, ...] = ()
    cash_flow: tuple[FmpCashFlowStatementDto, ...] = ()
    history: tuple[FmpHistoricalBarDto, ...] = ()


@dataclass(frozen=True, slots=True)
class _SymbolOutcome:
    record: StockRecord | None
    statements: tuple[FinancialStatementSnapshot, ...] = ()
    history: HistoricalPriceSeries | None = None
    diagnostics: tuple[ProviderDiagnostic, ...] = ()


class _RequestGate:
    """Serialize request starts at a configured minimum interval."""

    def __init__(
        self,
        interval: float,
        *,
        monotonic_clock: Callable[[], float],
        sleeper: Callable[[float], None],
    ) -> None:
        self._interval = interval
        self._clock = monotonic_clock
        self._sleeper = sleeper
        self._next_start = 0.0
        self._lock = Lock()

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            delay = self._next_start - now
            if delay > 0:
                self._sleeper(delay)
                now = self._clock()
            self._next_start = max(now, self._next_start) + self._interval


class FmpProvider:
    """FMP stable adapter with account discovery and canonical partial results."""

    def __init__(
        self,
        settings: FmpProviderSettings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Clock | None = None,
        cache: NormalizedRecordCache | None = None,
        resource_cache: ProviderResourceCache | None = None,
        sleeper: Callable[[float], None] = sleep,
        monotonic_clock: Callable[[], float] = monotonic,
    ) -> None:
        self._settings = settings or FmpProviderSettings()
        self._clock = clock or SystemClock()
        self._cache = cache or NullNormalizedRecordCache()
        self._resource_cache = resource_cache or NullProviderResourceCache()
        self._http = ProviderHttpClient(
            HttpClientSettings(
                base_url=self._settings.base_url,
                maximum_attempts=self._settings.maximum_attempts,
                maximum_response_bytes=self._settings.maximum_response_bytes,
            ),
            transport=transport,
            sleeper=sleeper,
        )
        self._gate = _RequestGate(
            self._settings.minimum_request_interval_seconds,
            monotonic_clock=monotonic_clock,
            sleeper=sleeper,
        )
        self._universe_cache: tuple[SecurityIdentity, ...] | None = None
        self._universe_endpoint: str | None = None
        self._universe_lock = RLock()

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id="fmp",
            display_name="Financial Modeling Prep",
            description="Read-only integration with the current FMP stable market-data API.",
            requires_api_key=True,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="fmp",
            capability_version=ADAPTER_SCHEMA_VERSION,
            features=frozenset(
                {
                    ProviderFeature.SECURITY_UNIVERSE,
                    ProviderFeature.QUOTE_DATA,
                    ProviderFeature.COMPANY_PROFILES,
                    ProviderFeature.FUNDAMENTAL_RATIOS,
                    ProviderFeature.FINANCIAL_STATEMENTS,
                    ProviderFeature.HISTORICAL_PRICES,
                    ProviderFeature.TECHNICAL_INPUT_DATA,
                }
            ),
            supported_metrics=SUPPORTED_METRICS,
            universes=("listed-stocks",),
            maximum_history_years=None,
            reports_usage=False,
            limitations=(
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.SECURITY_UNIVERSE,
                    reason=CapabilityLimitationReason.UNVERIFIED,
                    message=(
                        "The provider-defined stock-list or company-screener universe is not a "
                        "complete U.S. common-stock contract."
                    ),
                ),
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.COMPANY_PROFILES,
                    reason=CapabilityLimitationReason.UNVERIFIED,
                    message=(
                        "Endpoint access depends on the current FMP account and must be probed."
                    ),
                ),
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.FUNDAMENTAL_RATIOS,
                    reason=CapabilityLimitationReason.UNVERIFIED,
                    metrics=tuple(sorted(RATIO_METRICS | KEY_METRICS)),
                    message=(
                        "TTM endpoints may not expose an upstream as-of timestamp; retrieval "
                        "time does not prove freshness."
                    ),
                ),
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.TECHNICAL_INPUT_DATA,
                    reason=CapabilityLimitationReason.NOT_EXPOSED,
                    metrics=tuple(sorted(UNSUPPORTED_METRICS)),
                    message=(
                        "These canonical metrics are not mapped from a direct current FMP field."
                    ),
                ),
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.USAGE_RATE_LIMITS,
                    reason=CapabilityLimitationReason.NOT_EXPOSED,
                    message=(
                        "FMP documents account usage in its dashboard, not a stable usage endpoint."
                    ),
                ),
            ),
        )

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        if credential is None:
            return self._credential_required_capabilities()

        probes: tuple[tuple[ProviderFeature, str, dict[str, str], frozenset[str]], ...] = (
            (
                ProviderFeature.COMPANY_PROFILES,
                "profile",
                {"symbol": "AAPL"},
                PROFILE_METRICS,
            ),
            (ProviderFeature.SECURITY_UNIVERSE, "stock-list", {}, IDENTITY_METRICS),
            (
                ProviderFeature.SECURITY_UNIVERSE,
                "company-screener",
                {"limit": "1"},
                IDENTITY_METRICS,
            ),
            (
                ProviderFeature.SECURITY_UNIVERSE,
                "actively-trading-list",
                {},
                IDENTITY_METRICS,
            ),
            (ProviderFeature.QUOTE_DATA, "quote", {"symbol": "AAPL"}, QUOTE_METRICS),
            (
                ProviderFeature.FUNDAMENTAL_RATIOS,
                "ratios-ttm",
                {"symbol": "AAPL"},
                RATIO_METRICS,
            ),
            (
                ProviderFeature.FUNDAMENTAL_RATIOS,
                "key-metrics-ttm",
                {"symbol": "AAPL"},
                KEY_METRICS,
            ),
            (
                ProviderFeature.FINANCIAL_STATEMENTS,
                "income-statement",
                {"symbol": "AAPL", "period": "annual", "limit": "2"},
                INCOME_METRICS,
            ),
            (
                ProviderFeature.FINANCIAL_STATEMENTS,
                "cash-flow-statement",
                {"symbol": "AAPL", "period": "annual", "limit": "2"},
                CASH_FLOW_METRICS,
            ),
            (
                ProviderFeature.FINANCIAL_STATEMENTS,
                "balance-sheet-statement",
                {"symbol": "AAPL", "period": "annual", "limit": "1"},
                frozenset(),
            ),
            (
                ProviderFeature.HISTORICAL_PRICES,
                "historical-price-eod/full",
                {"symbol": "AAPL", "from": "2025-01-02", "to": "2025-01-03"},
                frozenset(),
            ),
        )
        available_features: set[ProviderFeature] = set()
        available_metrics: set[str] = set()
        limitations: list[ProviderCapabilityLimitation] = []
        profile_validated = False
        for feature, path, params, metrics in probes:
            if feature is ProviderFeature.SECURITY_UNIVERSE and feature in available_features:
                continue
            try:
                payload = self._request_array(path, params, credential)
            except ProviderAuthenticationError:
                if not profile_validated:
                    raise
                limitations.append(self._subscription_limitation(feature, metrics))
            except ProviderRateLimitError:
                limitations.append(
                    ProviderCapabilityLimitation(
                        feature=feature,
                        reason=CapabilityLimitationReason.UNVERIFIED,
                        metrics=tuple(sorted(metrics)),
                        message="Capability discovery stopped after a provider rate limit.",
                    )
                )
                break
            except ProviderRequestError:
                limitations.append(
                    ProviderCapabilityLimitation(
                        feature=feature,
                        reason=CapabilityLimitationReason.UNVERIFIED,
                        metrics=tuple(sorted(metrics)),
                        message=(
                            "Endpoint access could not be verified because the provider failed."
                        ),
                    )
                )
            else:
                if feature is ProviderFeature.SECURITY_UNIVERSE:
                    try:
                        self._canonical_universe_payload(path, payload)
                    except ProviderMalformedResponseError:
                        limitations.append(
                            ProviderCapabilityLimitation(
                                feature=feature,
                                reason=CapabilityLimitationReason.UNVERIFIED,
                                metrics=tuple(sorted(metrics)),
                                message=(
                                    "The endpoint response could not form canonical security "
                                    "identities."
                                ),
                            )
                        )
                        continue
                if path == "profile":
                    profile_validated = True
                if feature is ProviderFeature.SECURITY_UNIVERSE:
                    with self._universe_lock:
                        self._universe_endpoint = path
                available_features.add(feature)
                available_metrics.update(metrics)
        if ProviderFeature.HISTORICAL_PRICES in available_features:
            available_features.add(ProviderFeature.TECHNICAL_INPUT_DATA)
        limitations = [
            limitation.model_copy(
                update={
                    "metrics": tuple(
                        metric for metric in limitation.metrics if metric not in available_metrics
                    )
                }
            )
            for limitation in limitations
            if not (
                limitation.feature is ProviderFeature.SECURITY_UNIVERSE
                and ProviderFeature.SECURITY_UNIVERSE in available_features
            )
        ]
        limitations.extend(self._fixed_limitations())
        return ProviderCapabilities(
            provider_id="fmp",
            capability_version=ADAPTER_SCHEMA_VERSION,
            features=frozenset(available_features),
            supported_metrics=frozenset(available_metrics),
            universes=(
                ("listed-stocks",)
                if ProviderFeature.SECURITY_UNIVERSE in available_features
                else ()
            ),
            reports_usage=False,
            limitations=tuple(limitations),
        )

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        active_credential = self._require_credential(credential)
        screener_params = self._screener_params(request)
        if screener_params:
            profile_rows = self._validated_array(
                self._request_array("company-screener", screener_params, active_credential),
                FmpProfileDto,
            )
            securities = tuple(self._profile_identity(row) for row in profile_rows)
            return ProviderUniversePage(
                provider_id="fmp",
                securities=securities,
                is_complete=True,
                diagnostics=(self._universe_limitation(),),
            )

        offset = self._parse_cursor(request.cursor)
        listed_securities = self._listed_stock_securities(
            active_credential,
            refresh=request.refresh,
        )
        page_rows = listed_securities[offset : offset + request.limit]
        next_offset = offset + len(page_rows)
        return ProviderUniversePage(
            provider_id="fmp",
            securities=page_rows,
            next_cursor=str(next_offset) if next_offset < len(listed_securities) else None,
            is_complete=next_offset >= len(listed_securities),
            diagnostics=((self._universe_limitation(),) if offset == 0 else ()),
        )

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        active_credential = self._require_credential(credential)
        observed_at = self._clock.now()
        cached: dict[str, StockRecord] = {}
        cached_outcomes: dict[str, _SymbolOutcome] = {}
        outstanding: list[str] = []
        cache_version = self._cache_version(request)
        for symbol in request.symbols:
            record = None if request.refresh else self._cache.get("fmp", symbol, cache_version)
            statements = (
                self._resource_cache.get_statements("fmp", symbol, cache_version)
                if request.include_statements and not request.refresh
                else ()
            )
            history = (
                self._resource_cache.get_history("fmp", symbol, cache_version)
                if request.include_history and not request.refresh
                else None
            )
            resources_available = (not request.include_statements or statements is not None) and (
                not request.include_history or history is not None
            )
            if record is None or not resources_available:
                outstanding.append(symbol)
            else:
                cached[symbol] = record
                cached_outcomes[symbol] = _SymbolOutcome(
                    record=record,
                    statements=statements or (),
                    history=history,
                    diagnostics=(
                        ProviderDiagnostic(
                            provider_id="fmp",
                            code=ProviderDiagnosticCode.CACHE_HIT,
                            message="Compatible normalized provider resources were reused.",
                            symbol=symbol,
                        ),
                    ),
                )

        outcomes: dict[str, _SymbolOutcome] = dict(cached_outcomes)
        if outstanding:
            quotes, quote_diagnostics = self._fetch_quotes(outstanding, active_credential)
            with ThreadPoolExecutor(max_workers=self._settings.maximum_concurrency) as executor:
                futures: dict[Future[_SymbolOutcome], str] = {}
                for symbol in outstanding:
                    futures[
                        executor.submit(
                            self._fetch_symbol,
                            symbol,
                            request,
                            active_credential,
                            observed_at,
                            quotes.get(symbol),
                        )
                    ] = symbol
                for future in as_completed(futures):
                    symbol = futures[future]
                    try:
                        outcomes[symbol] = future.result()
                    except ProviderAuthenticationError:
                        raise
                    except ProviderRateLimitError:
                        outcomes[symbol] = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.RATE_LIMITED,
                            (
                                "The symbol could not be completed because the provider rate limit "
                                "was reached."
                            ),
                        )
                    except ProviderRequestError:
                        outcomes[symbol] = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.CAPABILITY_UNAVAILABLE,
                            "One or more required provider capabilities were unavailable.",
                        )
                    except (ProviderMalformedResponseError, ValidationError, ValueError):
                        outcomes[symbol] = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.MALFORMED_RESPONSE,
                            "The provider data for this symbol could not be normalized safely.",
                        )
            for diagnostic in quote_diagnostics:
                diagnostic_symbol = diagnostic.symbol
                if diagnostic_symbol is not None and diagnostic_symbol in outcomes:
                    existing = outcomes[diagnostic_symbol]
                    outcomes[diagnostic_symbol] = _SymbolOutcome(
                        record=existing.record,
                        statements=existing.statements,
                        history=existing.history,
                        diagnostics=(*existing.diagnostics, diagnostic),
                    )

        ordered = tuple((symbol, outcomes[symbol]) for symbol in request.symbols)
        records = tuple(outcome.record for _, outcome in ordered if outcome.record is not None)
        statements = tuple(item for _, outcome in ordered for item in outcome.statements)
        histories = tuple(outcome.history for _, outcome in ordered if outcome.history is not None)
        diagnostics = tuple(item for _, outcome in ordered for item in outcome.diagnostics)
        completed = tuple(record.identity.symbol for record in records)
        for symbol, outcome in ordered:
            if symbol in cached:
                continue
            if outcome.record is not None:
                self._cache.put("fmp", symbol, cache_version, outcome.record)
            if request.include_statements and outcome.statements:
                self._resource_cache.put_statements(
                    "fmp", symbol, cache_version, outcome.statements
                )
            if request.include_history and outcome.history is not None:
                self._resource_cache.put_history("fmp", symbol, cache_version, outcome.history)
        status = (
            ProviderFetchStatus.COMPLETE
            if len(completed) == len(request.symbols) and not self._has_failure(diagnostics)
            else ProviderFetchStatus.PARTIAL
            if completed
            else ProviderFetchStatus.FAILED
        )
        return ProviderFetchResult(
            provider_id="fmp",
            status=status,
            records=records,
            statements=statements,
            histories=histories,
            diagnostics=diagnostics,
            requested_symbols=request.symbols,
            completed_symbols=completed,
        )

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        if credential is None:
            return CredentialValidation(
                provider_id="fmp",
                state=CredentialValidationState.REJECTED,
                message="No provider credential was available.",
            )
        try:
            self._get_one("profile", {"symbol": "AAPL"}, credential, FmpProfileDto)
        except ProviderAuthenticationError:
            state = CredentialValidationState.REJECTED
        except ApplicationError:
            state = CredentialValidationState.UNVERIFIED
        else:
            state = CredentialValidationState.VALID
        return CredentialValidation(
            provider_id="fmp",
            state=state,
            message="Provider credential validation completed.",
        )

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        del credential
        return ProviderUsage(
            provider_id="fmp",
            limit=None,
            remaining=None,
            reset_at=None,
            retrieved_at=self._clock.now(),
            source=ProviderUsageSource.UNAVAILABLE,
        )

    def close(self) -> None:
        self._http.close()

    def _fetch_symbol(
        self,
        symbol: str,
        request: ProviderFetchRequest,
        credential: SecretValue,
        observed_at: datetime,
        quote: FmpQuoteDto | None,
    ) -> _SymbolOutcome:
        diagnostics: list[ProviderDiagnostic] = []
        profile: FmpProfileDto | None = None
        if self._profile_required(request, quote):
            profile = self._get_one("profile", {"symbol": symbol}, credential, FmpProfileDto)
        if profile is None and quote is None:
            return self._failure_outcome(
                symbol,
                ProviderDiagnosticCode.SYMBOL_NOT_FOUND,
                "The provider returned no profile or quote for this symbol.",
            )
        required = request.required_metrics
        payload = _SymbolPayload(profile=profile, quote=quote)
        payload, optional_diagnostics = self._fetch_optional_payload(
            symbol,
            request,
            credential,
            payload,
        )
        diagnostics.extend(optional_diagnostics)

        record = map_record(
            symbol=symbol,
            observed_at=observed_at,
            required_metrics=required,
            profile=payload.profile,
            quote=payload.quote,
            ratios=payload.ratios,
            key_metrics=payload.key_metrics,
            income=payload.income,
            cash_flow=payload.cash_flow,
        )
        statements: list[FinancialStatementSnapshot] = []
        if request.include_statements:
            statements.extend(
                map_statement(item, FinancialStatementType.INCOME, observed_at)
                for item in payload.income
            )
            statements.extend(
                map_statement(item, FinancialStatementType.BALANCE_SHEET, observed_at)
                for item in payload.balance
            )
            statements.extend(
                map_statement(item, FinancialStatementType.CASH_FLOW, observed_at)
                for item in payload.cash_flow
            )
        history = (
            map_history(
                symbol,
                payload.history,
                observed_at,
                payload.profile.currency if payload.profile is not None else None,
            )
            if request.include_history
            else None
        )
        return _SymbolOutcome(
            record=record,
            statements=tuple(statements),
            history=history,
            diagnostics=tuple(diagnostics),
        )

    @staticmethod
    def _profile_required(
        request: ProviderFetchRequest,
        quote: FmpQuoteDto | None,
    ) -> bool:
        """Fetch a per-symbol profile only when the requested data cannot use the batch quote."""

        if quote is None:
            return True
        if request.required_metrics & PROFILE_CLASSIFICATION_METRICS:
            return True
        return bool(
            request.required_metrics & AVERAGE_VOLUME_METRICS and quote.average_volume is None
        )

    def _fetch_optional_payload(
        self,
        symbol: str,
        request: ProviderFetchRequest,
        credential: SecretValue,
        payload: _SymbolPayload,
    ) -> tuple[_SymbolPayload, tuple[ProviderDiagnostic, ...]]:
        required = request.required_metrics
        fetch_ratios = bool(required & RATIO_METRICS)
        fetch_keys = bool(required & KEY_METRICS)
        fetch_income = request.include_statements or bool(required & INCOME_METRICS)
        fetch_cash = request.include_statements or bool(required & CASH_FLOW_METRICS)
        limit = "5" if request.include_statements else "2"
        diagnostics: list[ProviderDiagnostic] = []
        ratios: FmpRatiosTtmDto | None = None
        if fetch_ratios:
            ratios, diagnostic = self._optional_one(
                "ratios-ttm",
                {"symbol": symbol},
                credential,
                FmpRatiosTtmDto,
                symbol,
                ProviderFeature.FUNDAMENTAL_RATIOS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        key_metrics: FmpKeyMetricsTtmDto | None = None
        if fetch_keys:
            key_metrics, diagnostic = self._optional_one(
                "key-metrics-ttm",
                {"symbol": symbol},
                credential,
                FmpKeyMetricsTtmDto,
                symbol,
                ProviderFeature.FUNDAMENTAL_RATIOS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        statement_params = {"symbol": symbol, "period": "annual", "limit": limit}
        income: tuple[FmpIncomeStatementDto, ...] = ()
        if fetch_income:
            income, diagnostic = self._optional_many(
                "income-statement",
                statement_params,
                credential,
                FmpIncomeStatementDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        balance: tuple[FmpBalanceSheetDto, ...] = ()
        if request.include_statements:
            balance, diagnostic = self._optional_many(
                "balance-sheet-statement",
                statement_params,
                credential,
                FmpBalanceSheetDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        cash_flow: tuple[FmpCashFlowStatementDto, ...] = ()
        if fetch_cash:
            cash_flow, diagnostic = self._optional_many(
                "cash-flow-statement",
                statement_params,
                credential,
                FmpCashFlowStatementDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        history: tuple[FmpHistoricalBarDto, ...] = ()
        if request.include_history:
            if request.history_from is None or request.history_to is None:
                raise ValueError("history request was not bounded")
            history, diagnostic = self._optional_many(
                "historical-price-eod/full",
                {
                    "symbol": symbol,
                    "from": request.history_from.date().isoformat(),
                    "to": request.history_to.date().isoformat(),
                },
                credential,
                FmpHistoricalBarDto,
                symbol,
                ProviderFeature.HISTORICAL_PRICES,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        return (
            _SymbolPayload(
                profile=payload.profile,
                quote=payload.quote,
                ratios=ratios,
                key_metrics=key_metrics,
                income=income,
                balance=balance,
                cash_flow=cash_flow,
                history=history,
            ),
            tuple(diagnostics),
        )

    def _fetch_quotes(
        self,
        symbols: list[str],
        credential: SecretValue,
    ) -> tuple[dict[str, FmpQuoteDto], tuple[ProviderDiagnostic, ...]]:
        quotes: dict[str, FmpQuoteDto] = {}
        diagnostics: list[ProviderDiagnostic] = []
        for start in range(0, len(symbols), self._settings.quote_batch_size):
            batch = symbols[start : start + self._settings.quote_batch_size]
            try:
                rows = self._get_many(
                    "batch-quote",
                    {"symbols": ",".join(batch)},
                    credential,
                    FmpQuoteDto,
                )
            except ProviderAuthenticationError:
                rejected_symbols: list[str] = []
                credential_validated_by_quote = False
                for symbol in batch:
                    try:
                        quote = self._get_one(
                            "quote",
                            {"symbol": symbol},
                            credential,
                            FmpQuoteDto,
                        )
                    except ProviderAuthenticationError:
                        rejected_symbols.append(symbol)
                    else:
                        credential_validated_by_quote = True
                        if quote is not None:
                            quotes[quote.symbol.upper()] = quote
                if rejected_symbols and not credential_validated_by_quote:
                    # FMP uses 403 for both an invalid key and subscription restrictions. Probe
                    # one profile only after every quote route rejected the request so successful
                    # batch-quote screens never pay a per-symbol credential-validation cost.
                    self._get_one(
                        "profile",
                        {"symbol": batch[0]},
                        credential,
                        FmpProfileDto,
                    )
                diagnostics.extend(
                    ProviderDiagnostic(
                        provider_id="fmp",
                        code=ProviderDiagnosticCode.CAPABILITY_UNAVAILABLE,
                        message="Quote access is unavailable for the current provider account.",
                        symbol=symbol,
                        capability=ProviderFeature.QUOTE_DATA.value,
                    )
                    for symbol in rejected_symbols
                )
                continue
            except ProviderRateLimitError:
                diagnostics.extend(
                    ProviderDiagnostic(
                        provider_id="fmp",
                        code=ProviderDiagnosticCode.RATE_LIMITED,
                        message="The quote batch was rate limited.",
                        symbol=symbol,
                    )
                    for symbol in batch
                )
                continue
            except ProviderMalformedResponseError:
                diagnostics.extend(
                    ProviderDiagnostic(
                        provider_id="fmp",
                        code=ProviderDiagnosticCode.MALFORMED_RESPONSE,
                        message="The quote batch could not be normalized safely.",
                        symbol=symbol,
                    )
                    for symbol in batch
                )
                continue
            except ProviderRequestError:
                diagnostics.extend(
                    ProviderDiagnostic(
                        provider_id="fmp",
                        code=ProviderDiagnosticCode.PROVIDER_FAILURE,
                        message="The quote batch was unavailable after a provider failure.",
                        symbol=symbol,
                    )
                    for symbol in batch
                )
                continue
            for row in rows:
                quotes[row.symbol.upper()] = row
        return quotes, tuple(diagnostics)

    def _listed_stock_securities(
        self,
        credential: SecretValue,
        *,
        refresh: bool,
    ) -> tuple[SecurityIdentity, ...]:
        with self._universe_lock:
            if refresh:
                self._universe_cache = None
            if self._universe_cache is None:
                cached = (
                    None
                    if refresh
                    else self._resource_cache.get_universe(
                        "fmp", "listed-stocks", ADAPTER_SCHEMA_VERSION
                    )
                )
                if cached is None:
                    cached = self._load_universe(credential)
                    self._resource_cache.put_universe(
                        "fmp", "listed-stocks", ADAPTER_SCHEMA_VERSION, cached
                    )
                self._universe_cache = cached
            return self._universe_cache

    def _load_universe(self, credential: SecretValue) -> tuple[SecurityIdentity, ...]:
        """Load the documented primary universe or its account-compatible fallback."""

        if self._universe_endpoint == "company-screener":
            return self._company_screener_universe(credential)
        if self._universe_endpoint == "actively-trading-list":
            return self._actively_trading_universe(credential)
        try:
            rows = self._get_many("stock-list", {}, credential, FmpListedStockDto)
        except ProviderAuthenticationError:
            try:
                return self._company_screener_universe(credential)
            except ProviderAuthenticationError:
                return self._actively_trading_universe(credential)
        identities = self._listed_identities(rows)
        with self._universe_lock:
            self._universe_endpoint = "stock-list"
        return identities

    def _company_screener_universe(
        self,
        credential: SecretValue,
    ) -> tuple[SecurityIdentity, ...]:
        rows = self._get_many(
            "company-screener",
            {
                "isActivelyTrading": "true",
                "isEtf": "false",
                "isFund": "false",
                "limit": str(min(self._settings.maximum_json_items, 10_000)),
            },
            credential,
            FmpProfileDto,
        )
        identities = self._profile_identities(rows)
        with self._universe_lock:
            self._universe_endpoint = "company-screener"
        return identities

    def _actively_trading_universe(
        self,
        credential: SecretValue,
    ) -> tuple[SecurityIdentity, ...]:
        rows = self._get_many(
            "actively-trading-list",
            {},
            credential,
            FmpListedStockDto,
        )
        identities = self._listed_identities(rows)
        with self._universe_lock:
            self._universe_endpoint = "actively-trading-list"
        return identities

    def _canonical_universe_payload(
        self,
        path: str,
        payload: list[Any],
    ) -> tuple[SecurityIdentity, ...]:
        if path == "company-screener":
            return self._profile_identities(self._validated_array(payload, FmpProfileDto))
        if path in {"stock-list", "actively-trading-list"}:
            return self._listed_identities(self._validated_array(payload, FmpListedStockDto))
        raise ProviderMalformedResponseError

    @staticmethod
    def _listed_identities(
        rows: tuple[FmpListedStockDto, ...],
    ) -> tuple[SecurityIdentity, ...]:
        try:
            identities = tuple(map_listed_stock(row) for row in rows)
        except ValueError:
            raise ProviderMalformedResponseError from None
        if not identities:
            raise ProviderMalformedResponseError
        return identities

    @classmethod
    def _profile_identities(
        cls,
        rows: tuple[FmpProfileDto, ...],
    ) -> tuple[SecurityIdentity, ...]:
        try:
            identities = tuple(cls._profile_identity(row) for row in rows)
        except ValueError:
            raise ProviderMalformedResponseError from None
        if not identities:
            raise ProviderMalformedResponseError
        return identities

    @staticmethod
    def _profile_identity(row: FmpProfileDto) -> SecurityIdentity:
        return map_listed_stock(
            FmpListedStockDto(
                symbol=row.symbol,
                name=row.company_name,
                exchange=row.exchange,
                security_type=(
                    "etf" if row.is_etf or row.is_fund else "adr" if row.is_adr else "stock"
                ),
            )
        )

    def _request_array(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
    ) -> list[Any]:
        self._gate.wait()
        response = self._http.request(
            "GET",
            path,
            headers={"apikey": credential.reveal()},
            params=params,
        )
        try:
            payload = json.loads(
                response.content,
                parse_float=Decimal,
                parse_int=int,
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError, RecursionError):
            raise ProviderMalformedResponseError from None
        if not isinstance(payload, list):
            raise ProviderMalformedResponseError
        if len(payload) > self._settings.maximum_json_items:
            raise ProviderMalformedResponseError
        return payload

    TDto = TypeVar("TDto", bound=BaseModel)

    def _get_many(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        model: type[TDto],
    ) -> tuple[TDto, ...]:
        return self._validated_array(self._request_array(path, params, credential), model)

    def _get_one(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        model: type[TDto],
    ) -> TDto | None:
        rows = self._get_many(path, params, credential, model)
        return rows[0] if rows else None

    def _optional_one(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        model: type[TDto],
        symbol: str,
        feature: ProviderFeature,
    ) -> tuple[TDto | None, ProviderDiagnostic | None]:
        try:
            return self._get_one(path, params, credential, model), None
        except ApplicationError as error:
            return None, self._optional_diagnostic(error, symbol, feature)

    def _optional_many(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        model: type[TDto],
        symbol: str,
        feature: ProviderFeature,
    ) -> tuple[tuple[TDto, ...], ProviderDiagnostic | None]:
        try:
            return self._get_many(path, params, credential, model), None
        except ApplicationError as error:
            return (), self._optional_diagnostic(error, symbol, feature)

    @staticmethod
    def _optional_diagnostic(
        error: ApplicationError,
        symbol: str,
        feature: ProviderFeature,
    ) -> ProviderDiagnostic:
        if isinstance(error, ProviderAuthenticationError):
            code = ProviderDiagnosticCode.CAPABILITY_UNAVAILABLE
            message = "Optional data is not included in the current provider account."
        elif isinstance(error, ProviderRateLimitError):
            code = ProviderDiagnosticCode.RATE_LIMITED
            message = "Optional data was omitted after a provider rate limit."
        elif isinstance(error, ProviderMalformedResponseError):
            code = ProviderDiagnosticCode.MALFORMED_RESPONSE
            message = "Optional provider data could not be normalized safely."
        else:
            code = ProviderDiagnosticCode.PROVIDER_FAILURE
            message = "Optional provider data was omitted after a provider failure."
        return ProviderDiagnostic(
            provider_id="fmp",
            code=code,
            message=message,
            symbol=symbol,
            capability=feature.value,
        )

    @staticmethod
    def _validated_array(payload: list[Any], model: type[TDto]) -> tuple[TDto, ...]:
        try:
            return tuple(model.model_validate(item) for item in payload)
        except (ValidationError, TypeError, ValueError):
            raise ProviderMalformedResponseError from None

    def _screener_params(self, request: ProviderUniverseRequest) -> dict[str, str]:
        parameters: dict[str, str] = {}
        names = {
            ("market_cap", FilterOperator.GREATER_THAN): "marketCapMoreThan",
            ("price", FilterOperator.GREATER_THAN): "priceMoreThan",
            ("price", FilterOperator.LESS_THAN): "priceLowerThan",
            ("sector", FilterOperator.EQUAL): "sector",
            ("country", FilterOperator.EQUAL): "country",
            ("exchange", FilterOperator.EQUAL): "exchange",
        }
        for condition in request.filters:
            parameter = names.get((condition.metric_name, condition.operator))
            if parameter is not None:
                parameters[parameter] = _plain_value(condition.operands[0])
            if (
                condition.metric_name == "security_type"
                and condition.operator is FilterOperator.EQUAL
            ):
                normalized = str(condition.operands[0]).casefold()
                if normalized == "etf":
                    parameters["isEtf"] = "true"
        if parameters:
            parameters["limit"] = str(request.limit)
        return parameters

    def _credential_required_capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="fmp",
            capability_version=ADAPTER_SCHEMA_VERSION,
            features=frozenset(),
            supported_metrics=frozenset(),
            universes=(),
            reports_usage=False,
            limitations=(
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.COMPANY_PROFILES,
                    reason=CapabilityLimitationReason.CREDENTIAL_REQUIRED,
                    message="Set an FMP API key before probing account capabilities.",
                ),
                *self._fixed_limitations(),
            ),
        )

    @staticmethod
    def _fixed_limitations() -> tuple[ProviderCapabilityLimitation, ...]:
        return (
            ProviderCapabilityLimitation(
                feature=ProviderFeature.SECURITY_UNIVERSE,
                reason=CapabilityLimitationReason.UNVERIFIED,
                message=(
                    "The provider-defined stock-list or company-screener universe is not a "
                    "complete U.S. common-stock contract."
                ),
            ),
            ProviderCapabilityLimitation(
                feature=ProviderFeature.FUNDAMENTAL_RATIOS,
                reason=CapabilityLimitationReason.UNVERIFIED,
                metrics=tuple(sorted(RATIO_METRICS | KEY_METRICS)),
                message=(
                    "TTM endpoints may not expose an upstream as-of timestamp; retrieval time "
                    "does not prove freshness."
                ),
            ),
            ProviderCapabilityLimitation(
                feature=ProviderFeature.TECHNICAL_INPUT_DATA,
                reason=CapabilityLimitationReason.NOT_EXPOSED,
                metrics=tuple(sorted(UNSUPPORTED_METRICS)),
                message=(
                    "The adapter does not fabricate derived metrics without an indicator phase."
                ),
            ),
            ProviderCapabilityLimitation(
                feature=ProviderFeature.USAGE_RATE_LIMITS,
                reason=CapabilityLimitationReason.NOT_EXPOSED,
                message="No current stable FMP usage endpoint is documented.",
            ),
        )

    @staticmethod
    def _subscription_limitation(
        feature: ProviderFeature,
        metrics: frozenset[str],
    ) -> ProviderCapabilityLimitation:
        return ProviderCapabilityLimitation(
            feature=feature,
            reason=CapabilityLimitationReason.SUBSCRIPTION,
            metrics=tuple(sorted(metrics)),
            message="The valid FMP account did not permit this endpoint.",
        )

    @staticmethod
    def _require_credential(credential: SecretValue | None) -> SecretValue:
        if credential is None:
            raise ProviderAuthenticationError
        return credential

    @staticmethod
    def _parse_cursor(cursor: str | None) -> int:
        if cursor is None:
            return 0
        try:
            parsed = int(cursor)
        except ValueError:
            raise ProviderMalformedResponseError from None
        if parsed < 0:
            raise ProviderMalformedResponseError
        return parsed

    @staticmethod
    def _failure_outcome(
        symbol: str,
        code: ProviderDiagnosticCode,
        message: str,
    ) -> _SymbolOutcome:
        return _SymbolOutcome(
            record=None,
            diagnostics=(
                ProviderDiagnostic(
                    provider_id="fmp",
                    code=code,
                    message=message,
                    symbol=symbol,
                ),
            ),
        )

    @staticmethod
    def _universe_limitation() -> ProviderDiagnostic:
        return ProviderDiagnostic(
            provider_id="fmp",
            code=ProviderDiagnosticCode.UNIVERSE_LIMITATION,
            message=(
                "The FMP stock-list or active-equity company-screener fallback is "
                "provider-defined; it is not guaranteed to be a complete U.S. common-stock "
                "universe."
            ),
            capability=ProviderFeature.SECURITY_UNIVERSE.value,
        )

    @staticmethod
    def _has_failure(diagnostics: tuple[ProviderDiagnostic, ...]) -> bool:
        return any(item.code is not ProviderDiagnosticCode.CACHE_HIT for item in diagnostics)

    @staticmethod
    def _cache_version(request: ProviderFetchRequest) -> str:
        metrics = ",".join(sorted(request.required_metrics))
        history_bounds = (
            f":from={request.history_from.isoformat()}:to={request.history_to.isoformat()}"
            if request.include_history
            and request.history_from is not None
            and request.history_to is not None
            else ""
        )
        return (
            f"{ADAPTER_SCHEMA_VERSION}:{metrics}:"
            f"statements={request.include_statements}:history={request.include_history}"
            f"{history_bounds}"
        )


def _plain_value(value: Decimal | int | str | bool) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON numeric constant: {value}")
