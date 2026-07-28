"""Read-only Massive (formerly Polygon.io) market-data provider adapter."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from threading import RLock
from time import sleep
from typing import Any, TypeVar
from urllib.parse import parse_qs, urlsplit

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
from stock_screener.providers.http import HttpClientSettings, ProviderHttpClient
from stock_screener.providers.massive.mapping import (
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
from stock_screener.utilities.clock import Clock, SystemClock

MASSIVE_BASE_URL = "https://api.massive.com/"
ADAPTER_SCHEMA_VERSION = "massive-normalized-v1"
UNIVERSE_ID = "us-common-stocks"
MAX_UNIVERSE_ROWS = 10_000
MAX_UNIVERSE_PAGES = 12

IDENTITY_METRICS = frozenset({"symbol", "exchange", "security_type", "country"})
SNAPSHOT_METRICS = frozenset({"price", "volume", "dollar_volume", "daily_change_pct"})
RATIO_MARKET_METRICS = frozenset({"market_cap", "average_volume", "relative_volume"})
RATIO_METRICS = frozenset(
    {
        "trailing_pe",
        "price_to_book",
        "price_to_sales",
        "ev_to_ebitda",
        "free_cash_flow_yield",
        "roe",
        "roa",
        "free_cash_flow",
        "debt_to_equity",
        "current_ratio",
    }
)
INCOME_METRICS = frozenset(
    {"gross_margin", "operating_margin", "net_margin", "revenue_growth_yoy", "eps_growth_yoy"}
)
CASH_FLOW_METRICS = frozenset({"free_cash_flow"})
SUPPORTED_METRICS = (
    IDENTITY_METRICS
    | SNAPSHOT_METRICS
    | RATIO_MARKET_METRICS
    | RATIO_METRICS
    | INCOME_METRICS
    | CASH_FLOW_METRICS
)
UNSUPPORTED_METRICS = frozenset(
    {
        "forward_pe",
        "roic",
        "interest_coverage",
        "distance_from_52w_high_pct",
        "distance_from_52w_low_pct",
    }
)


class MassiveProviderSettings(BaseModel):
    """Bounded adapter policy containing no credential material."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = MASSIVE_BASE_URL
    maximum_concurrency: int = Field(default=2, ge=1, le=8)
    snapshot_batch_size: int = Field(default=250, ge=1, le=250)
    maximum_response_bytes: int = Field(
        default=MAX_PROVIDER_RESPONSE_BYTES,
        ge=1_024,
        le=30_000_000,
    )
    maximum_json_items: int = Field(default=MAX_PROVIDER_JSON_ITEMS, ge=1, le=100_000)
    maximum_attempts: int = Field(default=3, ge=1, le=5)


@dataclass(frozen=True, slots=True)
class _SymbolOutcome:
    record: StockRecord | None
    statements: tuple[FinancialStatementSnapshot, ...] = ()
    history: HistoricalPriceSeries | None = None
    diagnostics: tuple[ProviderDiagnostic, ...] = ()


class MassiveProvider:
    """Massive adapter with account-aware capabilities and normalized outputs."""

    def __init__(
        self,
        settings: MassiveProviderSettings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Clock | None = None,
        cache: NormalizedRecordCache | None = None,
        resource_cache: ProviderResourceCache | None = None,
        sleeper: Callable[[float], None] = sleep,
    ) -> None:
        self._settings = settings or MassiveProviderSettings()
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
        self._universe: tuple[SecurityIdentity, ...] | None = None
        self._identities: dict[str, SecurityIdentity] = {}
        self._ratio_catalog: dict[str, MassiveRatioDto] | None = None
        self._universe_lock = RLock()
        self._ratio_lock = RLock()

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id="massive",
            display_name="Massive (formerly Polygon.io)",
            description=(
                "Read-only U.S. stock data with account-dependent snapshots, fundamentals, "
                "and adjusted daily history."
            ),
            requires_api_key=True,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="massive",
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
            universes=(UNIVERSE_ID,),
            maximum_history_years=None,
            reports_usage=False,
            limitations=self._fixed_limitations(),
        )

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        if credential is None:
            return self._credential_required_capabilities()

        try:
            ticker_rows = self._get_many(
                "v3/reference/tickers",
                {
                    "ticker": "AAPL",
                    "market": "stocks",
                    "active": "true",
                    "limit": "1",
                },
                credential,
                MassiveTickerDto,
            )
            identity = self._first_identity(ticker_rows)
        except ProviderAuthenticationError:
            raise
        if identity is None:
            raise ProviderMalformedResponseError
        self._identities[identity.symbol] = identity

        features: set[ProviderFeature] = {
            ProviderFeature.SECURITY_UNIVERSE,
            ProviderFeature.COMPANY_PROFILES,
        }
        metrics: set[str] = set(IDENTITY_METRICS)
        limitations: list[ProviderCapabilityLimitation] = []

        probes: tuple[
            tuple[
                tuple[ProviderFeature, ...],
                str,
                dict[str, str],
                type[BaseModel],
                frozenset[str],
            ],
            ...,
        ] = (
            (
                (ProviderFeature.QUOTE_DATA,),
                "v2/snapshot/locale/us/markets/stocks/tickers",
                {"tickers": "AAPL"},
                MassiveSnapshotDto,
                SNAPSHOT_METRICS,
            ),
            (
                (ProviderFeature.FUNDAMENTAL_RATIOS,),
                "stocks/financials/v1/ratios",
                {"ticker": "AAPL", "limit": "1"},
                MassiveRatioDto,
                RATIO_MARKET_METRICS | RATIO_METRICS,
            ),
            (
                (ProviderFeature.FINANCIAL_STATEMENTS,),
                "stocks/financials/v1/income-statements",
                {"tickers": "AAPL", "timeframe": "annual", "limit": "2"},
                MassiveIncomeStatementDto,
                INCOME_METRICS,
            ),
            (
                (ProviderFeature.FINANCIAL_STATEMENTS,),
                "stocks/financials/v1/cash-flow-statements",
                {"tickers": "AAPL", "timeframe": "annual", "limit": "1"},
                MassiveCashFlowStatementDto,
                CASH_FLOW_METRICS,
            ),
            (
                (
                    ProviderFeature.HISTORICAL_PRICES,
                    ProviderFeature.TECHNICAL_INPUT_DATA,
                ),
                "v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-03",
                {"adjusted": "true", "sort": "desc", "limit": "2"},
                MassiveAggregateBarDto,
                frozenset(),
            ),
        )
        successful_statement_probes = 0
        for probe_features, path, params, model, probe_metrics in probes:
            try:
                rows = self._get_many(path, params, credential, model)
                if not rows:
                    raise ProviderMalformedResponseError
            except ProviderAuthenticationError:
                limitations.extend(
                    self._subscription_limitation(feature, probe_metrics)
                    for feature in probe_features
                )
            except ProviderRateLimitError:
                limitations.append(
                    ProviderCapabilityLimitation(
                        feature=probe_features[0],
                        reason=CapabilityLimitationReason.UNVERIFIED,
                        metrics=tuple(sorted(probe_metrics)),
                        message="Capability discovery stopped after a provider rate limit.",
                    )
                )
                break
            except ApplicationError:
                limitations.append(
                    ProviderCapabilityLimitation(
                        feature=probe_features[0],
                        reason=CapabilityLimitationReason.UNVERIFIED,
                        metrics=tuple(sorted(probe_metrics)),
                        message="The provider account capability could not be verified.",
                    )
                )
            else:
                if probe_features == (ProviderFeature.FINANCIAL_STATEMENTS,):
                    successful_statement_probes += 1
                    metrics.update(probe_metrics)
                    if successful_statement_probes == 2:
                        features.add(ProviderFeature.FINANCIAL_STATEMENTS)
                else:
                    features.update(probe_features)
                    metrics.update(probe_metrics)

        if successful_statement_probes != 2:
            metrics.difference_update(INCOME_METRICS | CASH_FLOW_METRICS)
        limitations.extend(self._fixed_limitations())
        return ProviderCapabilities(
            provider_id="massive",
            capability_version=ADAPTER_SCHEMA_VERSION,
            features=frozenset(features),
            supported_metrics=frozenset(metrics),
            universes=(UNIVERSE_ID,),
            maximum_history_years=None,
            reports_usage=False,
            limitations=tuple(limitations),
        )

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        active_credential = self._require_credential(credential)
        if request.universe_id not in {None, UNIVERSE_ID}:
            raise ProviderRequestError
        offset = self._parse_offset(request.cursor)
        securities = self._load_universe(active_credential, refresh=request.refresh)
        page = securities[offset : offset + request.limit]
        next_offset = offset + len(page)
        return ProviderUniversePage(
            provider_id="massive",
            securities=page,
            next_cursor=str(next_offset) if next_offset < len(securities) else None,
            is_complete=next_offset >= len(securities),
            diagnostics=(
                (
                    ProviderDiagnostic(
                        provider_id="massive",
                        code=ProviderDiagnosticCode.UNIVERSE_LIMITATION,
                        message=(
                            "The universe contains active U.S. common stocks and is bounded "
                            "by Nifi's 10,000-security safety limit."
                        ),
                    ),
                )
                if offset == 0
                else ()
            ),
        )

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        active_credential = self._require_credential(credential)
        observed_at = self._clock.now()
        cache_version = self._cache_version(request)
        outcomes: dict[str, _SymbolOutcome] = {}
        outstanding: list[str] = []
        for symbol in request.symbols:
            record = None if request.refresh else self._cache.get("massive", symbol, cache_version)
            statements = (
                self._resource_cache.get_statements("massive", symbol, cache_version)
                if request.include_statements and not request.refresh
                else ()
            )
            history = (
                self._resource_cache.get_history("massive", symbol, cache_version)
                if request.include_history and not request.refresh
                else None
            )
            resources_available = (not request.include_statements or statements is not None) and (
                not request.include_history or history is not None
            )
            if record is None or not resources_available:
                outstanding.append(symbol)
            else:
                outcomes[symbol] = _SymbolOutcome(
                    record=record,
                    statements=statements or (),
                    history=history,
                    diagnostics=(
                        ProviderDiagnostic(
                            provider_id="massive",
                            code=ProviderDiagnosticCode.CACHE_HIT,
                            message="Compatible normalized provider resources were reused.",
                            symbol=symbol,
                        ),
                    ),
                )

        snapshots: dict[str, MassiveSnapshotDto] = {}
        ratios: dict[str, MassiveRatioDto] = {}
        shared_diagnostics: dict[str, list[ProviderDiagnostic]] = {
            symbol: [] for symbol in outstanding
        }
        if outstanding and request.required_metrics & SNAPSHOT_METRICS:
            snapshots, diagnostics = self._fetch_snapshots(outstanding, active_credential)
            self._group_diagnostics(shared_diagnostics, diagnostics)
        if outstanding and request.required_metrics & (RATIO_MARKET_METRICS | RATIO_METRICS):
            try:
                catalog = self._load_ratio_catalog(
                    active_credential,
                    refresh=request.refresh,
                )
            except ApplicationError as error:
                diagnostics = tuple(
                    self._optional_diagnostic(
                        error,
                        symbol,
                        ProviderFeature.FUNDAMENTAL_RATIOS,
                    )
                    for symbol in outstanding
                )
                self._group_diagnostics(shared_diagnostics, diagnostics)
            else:
                ratios = {symbol: catalog[symbol] for symbol in outstanding if symbol in catalog}

        if outstanding:
            with ThreadPoolExecutor(max_workers=self._settings.maximum_concurrency) as executor:
                futures: dict[Future[_SymbolOutcome], str] = {
                    executor.submit(
                        self._fetch_symbol,
                        symbol,
                        request,
                        active_credential,
                        observed_at,
                        snapshots.get(symbol),
                        ratios.get(symbol),
                    ): symbol
                    for symbol in outstanding
                }
                for future in as_completed(futures):
                    symbol = futures[future]
                    try:
                        outcome = future.result()
                    except ProviderAuthenticationError:
                        raise
                    except ProviderRateLimitError:
                        outcome = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.RATE_LIMITED,
                            "The provider rate limit prevented this symbol from completing.",
                        )
                    except ProviderRequestError:
                        outcome = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.PROVIDER_FAILURE,
                            "The provider could not complete this symbol.",
                        )
                    except (ProviderMalformedResponseError, ValidationError, ValueError):
                        outcome = self._failure_outcome(
                            symbol,
                            ProviderDiagnosticCode.MALFORMED_RESPONSE,
                            "The provider data for this symbol could not be normalized safely.",
                        )
                    outcomes[symbol] = _SymbolOutcome(
                        record=outcome.record,
                        statements=outcome.statements,
                        history=outcome.history,
                        diagnostics=(
                            *shared_diagnostics.get(symbol, ()),
                            *outcome.diagnostics,
                        ),
                    )

        ordered = tuple((symbol, outcomes[symbol]) for symbol in request.symbols)
        records = tuple(outcome.record for _, outcome in ordered if outcome.record is not None)
        statements = tuple(item for _, outcome in ordered for item in outcome.statements)
        histories = tuple(outcome.history for _, outcome in ordered if outcome.history is not None)
        diagnostics = tuple(item for _, outcome in ordered for item in outcome.diagnostics)
        completed = tuple(record.identity.symbol for record in records)
        for symbol, outcome in ordered:
            if symbol not in outstanding:
                continue
            if outcome.record is not None:
                self._cache.put("massive", symbol, cache_version, outcome.record)
            if request.include_statements and outcome.statements:
                self._resource_cache.put_statements(
                    "massive",
                    symbol,
                    cache_version,
                    outcome.statements,
                )
            if request.include_history and outcome.history is not None:
                self._resource_cache.put_history(
                    "massive",
                    symbol,
                    cache_version,
                    outcome.history,
                )
        status = (
            ProviderFetchStatus.COMPLETE
            if len(completed) == len(request.symbols) and not self._has_failure(diagnostics)
            else ProviderFetchStatus.PARTIAL
            if completed
            else ProviderFetchStatus.FAILED
        )
        return ProviderFetchResult(
            provider_id="massive",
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
                provider_id="massive",
                state=CredentialValidationState.REJECTED,
                message="No provider credential was available.",
            )
        try:
            rows = self._get_many(
                "v3/reference/tickers",
                {"ticker": "AAPL", "market": "stocks", "active": "true", "limit": "1"},
                credential,
                MassiveTickerDto,
            )
            valid = self._first_identity(rows) is not None
        except ProviderAuthenticationError:
            state = CredentialValidationState.REJECTED
        except ApplicationError:
            state = CredentialValidationState.UNVERIFIED
        else:
            state = (
                CredentialValidationState.VALID if valid else CredentialValidationState.UNVERIFIED
            )
        return CredentialValidation(
            provider_id="massive",
            state=state,
            message="Provider credential validation completed.",
        )

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        del credential
        return ProviderUsage(
            provider_id="massive",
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
        snapshot: MassiveSnapshotDto | None,
        ratio: MassiveRatioDto | None,
    ) -> _SymbolOutcome:
        identity = self._identities.get(symbol)
        if identity is None:
            identity = self._reference_identity(symbol, credential)
        if identity is None:
            return self._failure_outcome(
                symbol,
                ProviderDiagnosticCode.SYMBOL_NOT_FOUND,
                "The provider returned no active U.S. common-stock identity.",
            )
        income: tuple[MassiveIncomeStatementDto, ...] = ()
        balance: tuple[MassiveBalanceSheetDto, ...] = ()
        cash: tuple[MassiveCashFlowStatementDto, ...] = ()
        diagnostics: list[ProviderDiagnostic] = []
        needs_income = request.include_statements or bool(request.required_metrics & INCOME_METRICS)
        needs_cash = request.include_statements or bool(
            request.required_metrics & CASH_FLOW_METRICS
        )
        if needs_income:
            income, diagnostic = self._optional_many(
                "stocks/financials/v1/income-statements",
                {
                    "tickers": symbol,
                    "timeframe": "annual",
                    "limit": "5" if request.include_statements else "2",
                    "sort": "period_end.desc",
                },
                credential,
                MassiveIncomeStatementDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        if request.include_statements:
            balance, diagnostic = self._optional_many(
                "stocks/financials/v1/balance-sheets",
                {
                    "tickers": symbol,
                    "timeframe": "annual",
                    "limit": "5",
                    "sort": "period_end.desc",
                },
                credential,
                MassiveBalanceSheetDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
        if needs_cash:
            cash, diagnostic = self._optional_many(
                "stocks/financials/v1/cash-flow-statements",
                {
                    "tickers": symbol,
                    "timeframe": "annual",
                    "limit": "5" if request.include_statements else "1",
                    "sort": "period_end.desc",
                },
                credential,
                MassiveCashFlowStatementDto,
                symbol,
                ProviderFeature.FINANCIAL_STATEMENTS,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)

        history: HistoricalPriceSeries | None = None
        if request.include_history:
            if request.history_from is None or request.history_to is None:
                raise ValueError("history request was not bounded")
            payload, diagnostic = self._optional_payload(
                (
                    f"v2/aggs/ticker/{symbol}/range/1/day/"
                    f"{request.history_from.date().isoformat()}/"
                    f"{request.history_to.date().isoformat()}"
                ),
                {"adjusted": "true", "sort": "desc", "limit": "5000"},
                credential,
                symbol,
                ProviderFeature.HISTORICAL_PRICES,
            )
            if diagnostic is not None:
                diagnostics.append(diagnostic)
            elif payload is not None:
                bars = self._validated_rows(
                    payload.get("results"),
                    MassiveAggregateBarDto,
                )
                history = map_history(
                    symbol,
                    bars,
                    observed_at,
                    adjusted=payload.get("adjusted") is True,
                )

        record = map_record(
            identity=identity,
            observed_at=observed_at,
            required_metrics=request.required_metrics,
            snapshot=snapshot,
            ratio=ratio,
            income=income,
            cash_flow=cash,
        )
        statements: list[FinancialStatementSnapshot] = []
        if request.include_statements:
            statements.extend(
                map_statement(item, FinancialStatementType.INCOME, observed_at) for item in income
            )
            statements.extend(
                map_statement(item, FinancialStatementType.BALANCE_SHEET, observed_at)
                for item in balance
            )
            statements.extend(
                map_statement(item, FinancialStatementType.CASH_FLOW, observed_at) for item in cash
            )
        return _SymbolOutcome(
            record=record,
            statements=tuple(statements),
            history=history,
            diagnostics=tuple(diagnostics),
        )

    def _load_universe(
        self,
        credential: SecretValue,
        *,
        refresh: bool,
    ) -> tuple[SecurityIdentity, ...]:
        with self._universe_lock:
            if refresh:
                self._universe = None
            if self._universe is not None:
                return self._universe
            cached = (
                None
                if refresh
                else self._resource_cache.get_universe(
                    "massive",
                    UNIVERSE_ID,
                    ADAPTER_SCHEMA_VERSION,
                )
            )
            if cached is not None:
                self._universe = cached
                self._identities.update({item.symbol: item for item in cached})
                return cached

            identities: dict[str, SecurityIdentity] = {}
            cursor: str | None = None
            for _ in range(MAX_UNIVERSE_PAGES):
                params = {
                    "market": "stocks",
                    "locale": "us",
                    "type": "CS",
                    "active": "true",
                    "sort": "ticker",
                    "order": "asc",
                    "limit": "1000",
                }
                if cursor is not None:
                    params["cursor"] = cursor
                payload = self._request_payload(
                    "v3/reference/tickers",
                    params,
                    credential,
                )
                rows = self._validated_rows(payload.get("results"), MassiveTickerDto)
                for row in rows:
                    try:
                        identity = map_ticker(row)
                    except ValueError:
                        continue
                    identities.setdefault(identity.symbol, identity)
                    if len(identities) >= MAX_UNIVERSE_ROWS:
                        break
                if len(identities) >= MAX_UNIVERSE_ROWS:
                    break
                cursor = self._next_cursor(payload.get("next_url"))
                if cursor is None:
                    break
            if not identities:
                raise ProviderMalformedResponseError
            self._universe = tuple(
                sorted(identities.values(), key=lambda item: (item.symbol, item.instrument_id))
            )
            self._identities.update(identities)
            self._resource_cache.put_universe(
                "massive",
                UNIVERSE_ID,
                ADAPTER_SCHEMA_VERSION,
                self._universe,
            )
            return self._universe

    def _load_ratio_catalog(
        self,
        credential: SecretValue,
        *,
        refresh: bool,
    ) -> dict[str, MassiveRatioDto]:
        with self._ratio_lock:
            if refresh:
                self._ratio_catalog = None
            if self._ratio_catalog is None:
                rows = self._get_many(
                    "stocks/financials/v1/ratios",
                    {"limit": "10000", "sort": "ticker.asc"},
                    credential,
                    MassiveRatioDto,
                )
                self._ratio_catalog = {row.ticker.upper(): row for row in rows}
            return self._ratio_catalog

    def _fetch_snapshots(
        self,
        symbols: list[str],
        credential: SecretValue,
    ) -> tuple[dict[str, MassiveSnapshotDto], tuple[ProviderDiagnostic, ...]]:
        snapshots: dict[str, MassiveSnapshotDto] = {}
        diagnostics: list[ProviderDiagnostic] = []
        for start in range(0, len(symbols), self._settings.snapshot_batch_size):
            batch = symbols[start : start + self._settings.snapshot_batch_size]
            try:
                rows = self._get_many(
                    "v2/snapshot/locale/us/markets/stocks/tickers",
                    {"tickers": ",".join(batch)},
                    credential,
                    MassiveSnapshotDto,
                    collection="tickers",
                )
            except ApplicationError as error:
                diagnostics.extend(
                    self._optional_diagnostic(
                        error,
                        symbol,
                        ProviderFeature.QUOTE_DATA,
                    )
                    for symbol in batch
                )
                continue
            snapshots.update({row.ticker.upper(): row for row in rows})
        return snapshots, tuple(diagnostics)

    def _reference_identity(
        self,
        symbol: str,
        credential: SecretValue,
    ) -> SecurityIdentity | None:
        rows = self._get_many(
            "v3/reference/tickers",
            {
                "ticker": symbol,
                "market": "stocks",
                "locale": "us",
                "active": "true",
                "limit": "1",
            },
            credential,
            MassiveTickerDto,
        )
        identity = self._first_identity(rows)
        if identity is not None:
            self._identities[identity.symbol] = identity
        return identity

    @staticmethod
    def _first_identity(rows: tuple[MassiveTickerDto, ...]) -> SecurityIdentity | None:
        for row in rows:
            try:
                return map_ticker(row)
            except ValueError:
                continue
        return None

    TDto = TypeVar("TDto", bound=BaseModel)

    def _get_many(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        model: type[TDto],
        *,
        collection: str = "results",
    ) -> tuple[TDto, ...]:
        payload = self._request_payload(path, params, credential)
        active_collection = (
            "tickers" if path == "v2/snapshot/locale/us/markets/stocks/tickers" else collection
        )
        return self._validated_rows(payload.get(active_collection), model)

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

    def _optional_payload(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
        symbol: str,
        feature: ProviderFeature,
    ) -> tuple[dict[str, Any] | None, ProviderDiagnostic | None]:
        try:
            return self._request_payload(path, params, credential), None
        except ApplicationError as error:
            return None, self._optional_diagnostic(error, symbol, feature)

    def _request_payload(
        self,
        path: str,
        params: dict[str, str],
        credential: SecretValue,
    ) -> dict[str, Any]:
        response = self._http.request(
            "GET",
            path,
            headers={"Authorization": f"Bearer {credential.reveal()}"},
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
        if not isinstance(payload, dict):
            raise ProviderMalformedResponseError
        status = payload.get("status")
        if isinstance(status, str):
            normalized = status.upper()
            if normalized in {"NOT_AUTHORIZED", "AUTH_ERROR", "UNAUTHORIZED"}:
                raise ProviderAuthenticationError
            if normalized not in {"OK", "DELAYED"}:
                raise ProviderRequestError
        return payload

    def _validated_rows(
        self,
        raw: object,
        model: type[TDto],
    ) -> tuple[TDto, ...]:
        if not isinstance(raw, list) or len(raw) > self._settings.maximum_json_items:
            raise ProviderMalformedResponseError
        try:
            return tuple(model.model_validate(item) for item in raw)
        except (ValidationError, TypeError, ValueError):
            raise ProviderMalformedResponseError from None

    @staticmethod
    def _next_cursor(raw: object) -> str | None:
        if raw is None:
            return None
        if not isinstance(raw, str) or len(raw) > 4_096:
            raise ProviderMalformedResponseError
        parsed = urlsplit(raw)
        if (
            parsed.scheme.casefold() != "https"
            or parsed.hostname != "api.massive.com"
            or parsed.path != "/v3/reference/tickers"
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ProviderMalformedResponseError
        values = parse_qs(parsed.query, strict_parsing=True).get("cursor")
        if values is None or len(values) != 1 or not values[0] or len(values[0]) > 2_048:
            raise ProviderMalformedResponseError
        return values[0]

    @staticmethod
    def _parse_offset(cursor: str | None) -> int:
        if cursor is None:
            return 0
        try:
            offset = int(cursor)
        except ValueError:
            raise ProviderRequestError from None
        if offset < 0 or str(offset) != cursor:
            raise ProviderRequestError
        return offset

    @staticmethod
    def _require_credential(credential: SecretValue | None) -> SecretValue:
        if credential is None:
            raise ProviderAuthenticationError
        return credential

    @staticmethod
    def _group_diagnostics(
        grouped: dict[str, list[ProviderDiagnostic]],
        diagnostics: tuple[ProviderDiagnostic, ...],
    ) -> None:
        for diagnostic in diagnostics:
            if diagnostic.symbol is not None and diagnostic.symbol in grouped:
                grouped[diagnostic.symbol].append(diagnostic)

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
            provider_id="massive",
            code=code,
            message=message,
            symbol=symbol,
            capability=feature.value,
        )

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
                    provider_id="massive",
                    code=code,
                    message=message,
                    symbol=symbol,
                ),
            ),
        )

    @staticmethod
    def _has_failure(diagnostics: tuple[ProviderDiagnostic, ...]) -> bool:
        return any(
            diagnostic.code
            not in {
                ProviderDiagnosticCode.CACHE_HIT,
                ProviderDiagnosticCode.UNIVERSE_LIMITATION,
            }
            for diagnostic in diagnostics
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
            message="The current Massive account does not include this capability.",
        )

    @staticmethod
    def _fixed_limitations() -> tuple[ProviderCapabilityLimitation, ...]:
        return (
            ProviderCapabilityLimitation(
                feature=ProviderFeature.SECURITY_UNIVERSE,
                reason=CapabilityLimitationReason.UNVERIFIED,
                message=(
                    "Nifi intentionally uses the active U.S. common-stock reference universe, "
                    "bounded at 10,000 securities."
                ),
            ),
            ProviderCapabilityLimitation(
                feature=ProviderFeature.FUNDAMENTAL_RATIOS,
                reason=CapabilityLimitationReason.UNVERIFIED,
                metrics=tuple(sorted(UNSUPPORTED_METRICS)),
                message=(
                    "Unsupported canonical metrics remain missing; provider ratios are mapped "
                    "only from documented fields."
                ),
            ),
            ProviderCapabilityLimitation(
                feature=ProviderFeature.USAGE_RATE_LIMITS,
                reason=CapabilityLimitationReason.NOT_EXPOSED,
                message="Usage and quota details remain available in the provider dashboard.",
            ),
        )

    @classmethod
    def _credential_required_capabilities(cls) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="massive",
            capability_version=ADAPTER_SCHEMA_VERSION,
            features=frozenset(),
            supported_metrics=frozenset(),
            universes=(),
            reports_usage=False,
            limitations=(
                ProviderCapabilityLimitation(
                    feature=ProviderFeature.SECURITY_UNIVERSE,
                    reason=CapabilityLimitationReason.CREDENTIAL_REQUIRED,
                    message="Set a Massive API key before probing account capabilities.",
                ),
                *cls._fixed_limitations(),
            ),
        )

    @staticmethod
    def _cache_version(request: ProviderFetchRequest) -> str:
        metrics = ",".join(sorted(request.required_metrics))
        history = (
            f"{request.history_from.isoformat()}:{request.history_to.isoformat()}"
            if request.include_history
            and request.history_from is not None
            and request.history_to is not None
            else "none"
        )
        return (
            f"{ADAPTER_SCHEMA_VERSION}|metrics={metrics}|"
            f"statements={request.include_statements}|history={history}"
        )


def _reject_json_constant(value: str) -> None:
    del value
    raise ValueError("non-finite JSON constants are not accepted")
