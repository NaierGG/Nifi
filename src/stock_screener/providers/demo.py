"""Deterministic offline provider with synthetic Phase 7 analytics fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.market_data import (
    ProviderDiagnostic,
    ProviderDiagnosticCode,
    ProviderFetchResult,
    ProviderFetchStatus,
    ProviderUniversePage,
)
from stock_screener.domain.observations import (
    FreshnessStatus,
    MetricObservation,
    MissingDataReason,
)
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
from stock_screener.domain.stocks import (
    FundamentalMetrics,
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
    TechnicalMetrics,
)
from stock_screener.filters.registry import MVP_METRICS

DEMO_AS_OF = datetime(2026, 7, 21, 20, tzinfo=UTC)
DEMO_STALE_AS_OF = datetime(2026, 7, 14, 20, tzinfo=UTC)


def _observation(
    metric_name: str,
    value: Decimal | int | str | bool,
    *,
    stale: bool = False,
) -> MetricObservation:
    return MetricObservation(
        metric_name=metric_name,
        value=value,
        source_provider="demo",
        as_of=DEMO_STALE_AS_OF if stale else DEMO_AS_OF,
        observed_at=DEMO_AS_OF,
        freshness_status=FreshnessStatus.STALE if stale else FreshnessStatus.AVAILABLE,
    )


def _missing(metric_name: str, reason: MissingDataReason) -> MetricObservation:
    return MetricObservation(
        metric_name=metric_name,
        value=None,
        source_provider="demo",
        as_of=None,
        observed_at=DEMO_AS_OF,
        freshness_status=FreshnessStatus.MISSING,
        missing_reason=reason,
    )


def _identity(symbol: str, name: str, sector: str, industry: str) -> SecurityIdentity:
    return SecurityIdentity(
        instrument_id=f"demo:{symbol}",
        symbol=symbol,
        exchange="XNAS",
        sector=sector,
        industry=industry,
        security_type=SecurityType.COMMON_STOCK,
        country="US",
        name=name,
    )


DEMO_RECORDS: tuple[StockRecord, ...] = (
    StockRecord(
        identity=_identity("ORDN", "Ordinary Industries", "Industrials", "Machinery"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("52.40")),
            volume=_observation("volume", 850_000),
            average_volume=_observation("average_volume", 900_000),
            relative_volume=_observation("relative_volume", Decimal("0.94")),
            daily_change_pct=_observation("daily_change_pct", Decimal("0.012")),
        ),
        fundamentals=FundamentalMetrics(
            trailing_pe=_observation("trailing_pe", Decimal("18.2")),
            roe=_observation("roe", Decimal("0.22")),
            roa=_observation("roa", Decimal("0.11")),
            roic=_observation("roic", Decimal("0.17")),
            operating_margin=_observation("operating_margin", Decimal("0.19")),
            free_cash_flow=_observation("free_cash_flow", Decimal("72000000")),
            debt_to_equity=_observation("debt_to_equity", Decimal("0.42")),
        ),
    ),
    StockRecord(
        identity=_identity("PENY", "Penny Works", "Industrials", "Tools"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("0.72")),
            volume=_observation("volume", 1_400_000),
            daily_change_pct=_observation("daily_change_pct", Decimal("0.04")),
        ),
    ),
    StockRecord(
        identity=_identity("MOVE", "Momentum Labs", "Technology", "Software"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("14.80")),
            volume=_observation("volume", 8_500_000),
            average_volume=_observation("average_volume", 1_000_000),
            relative_volume=_observation("relative_volume", Decimal("8.5")),
            daily_change_pct=_observation("daily_change_pct", Decimal("0.27")),
            dollar_volume=_observation("dollar_volume", Decimal("125800000")),
        ),
        technical=TechnicalMetrics(
            sma20=_observation("sma20", Decimal("13.20")),
            sma50=_observation("sma50", Decimal("12.40")),
            sma200=_observation("sma200", Decimal("10.10")),
            rsi14=_observation("rsi14", Decimal("72")),
            high_20d_breakout=_observation("high_20d_breakout", True),
            atr14=_observation("atr14", Decimal("1.776")),
            atr14_pct=_observation("atr14_pct", Decimal("0.12")),
        ),
    ),
    StockRecord(
        identity=_identity("VALU", "Value Manufacturing", "Industrials", "Manufacturing"),
        market=MarketSnapshot(price=_observation("price", Decimal("34.10"))),
        fundamentals=FundamentalMetrics(
            trailing_pe=_observation("trailing_pe", Decimal("7.8")),
            price_to_book=_observation("price_to_book", Decimal("0.9")),
            ev_to_ebitda=_observation("ev_to_ebitda", Decimal("6.4")),
            free_cash_flow_yield=_observation("free_cash_flow_yield", Decimal("0.11")),
            roe=_observation("roe", Decimal("0.16")),
            debt_to_equity=_observation("debt_to_equity", Decimal("0.35")),
        ),
    ),
    StockRecord(
        identity=_identity("GROW", "Growth Cloud", "Technology", "Cloud Software"),
        market=MarketSnapshot(price=_observation("price", Decimal("88.20"))),
        fundamentals=FundamentalMetrics(
            revenue_growth_yoy=_observation("revenue_growth_yoy", Decimal("0.48")),
            eps_growth_yoy=_observation("eps_growth_yoy", Decimal("0.62")),
            gross_margin=_observation("gross_margin", Decimal("0.76")),
            roe=_observation("roe", Decimal("0.24")),
            operating_margin=_observation("operating_margin", Decimal("0.24")),
            free_cash_flow=_observation("free_cash_flow", Decimal("95000000")),
        ),
    ),
    StockRecord(
        identity=_identity("MISS", "Missing Data Corp", "Utilities", "Utilities"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("21.00")),
            average_volume=_missing("average_volume", MissingDataReason.NOT_PROVIDED),
        ),
        fundamentals=FundamentalMetrics(
            trailing_pe=_missing("trailing_pe", MissingDataReason.NOT_PROVIDED),
            roe=_missing("roe", MissingDataReason.NOT_PROVIDED),
        ),
    ),
    StockRecord(
        identity=_identity("STAL", "Stale Quote Systems", "Technology", "Hardware"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("17.25"), stale=True),
            volume=_observation("volume", 600_000, stale=True),
        ),
    ),
    StockRecord(
        identity=_identity("LOSS", "Loss Making Biotech", "Health Care", "Biotechnology"),
        market=MarketSnapshot(price=_observation("price", Decimal("6.30"))),
        fundamentals=FundamentalMetrics(
            trailing_pe=_missing("trailing_pe", MissingDataReason.NOT_APPLICABLE),
            net_margin=_observation("net_margin", Decimal("-0.42")),
            eps_growth_yoy=_observation("eps_growth_yoy", Decimal("-0.75")),
            free_cash_flow=_observation("free_cash_flow", Decimal("-18000000")),
        ),
    ),
    StockRecord(
        identity=_identity("ILLI", "Illiquid Holdings", "Financials", "Capital Markets"),
        market=MarketSnapshot(
            price=_observation("price", Decimal("11.50")),
            volume=_observation("volume", 120),
            average_volume=_observation("average_volume", 250),
            relative_volume=_observation("relative_volume", Decimal("0.48")),
            dollar_volume=_observation("dollar_volume", Decimal("1380")),
        ),
    ),
)


class DemoProvider:
    """Synthetic provider that never performs network or credential I/O."""

    def descriptor(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id="demo",
            display_name="Deterministic Demo",
            description="Offline synthetic market data for development and evaluation.",
            requires_api_key=False,
            is_demo=True,
        )

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="demo",
            capability_version="1",
            features=frozenset(ProviderFeature),
            supported_metrics=frozenset(item.canonical_name for item in MVP_METRICS),
            universes=("demo-us-equities",),
            maximum_history_years=5,
            reports_usage=True,
        )

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        del credential
        return self.capabilities()

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        del credential
        if request.cursor is not None:
            return ProviderUniversePage(
                provider_id="demo",
                securities=(),
                is_complete=True,
            )
        return ProviderUniversePage(
            provider_id="demo",
            securities=tuple(record.identity for record in DEMO_RECORDS[: request.limit]),
            is_complete=True,
        )

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        del credential
        by_symbol = {record.identity.symbol: record for record in DEMO_RECORDS}
        records = tuple(by_symbol[symbol] for symbol in request.symbols if symbol in by_symbol)
        missing = tuple(symbol for symbol in request.symbols if symbol not in by_symbol)
        diagnostics = tuple(
            ProviderDiagnostic(
                provider_id="demo",
                code=ProviderDiagnosticCode.SYMBOL_NOT_FOUND,
                message="The demo symbol was not found.",
                symbol=symbol,
            )
            for symbol in missing
        )
        return ProviderFetchResult(
            provider_id="demo",
            status=ProviderFetchStatus.COMPLETE if not missing else ProviderFetchStatus.PARTIAL,
            records=records,
            diagnostics=diagnostics,
            requested_symbols=request.symbols,
            completed_symbols=tuple(record.identity.symbol for record in records),
        )

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        del credential
        return CredentialValidation(
            provider_id="demo",
            state=CredentialValidationState.NOT_REQUIRED,
            message="The demo provider does not require an API key.",
        )

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        del credential
        return ProviderUsage(
            provider_id="demo",
            limit=100_000,
            remaining=100_000,
            reset_at=datetime(2026, 7, 22, tzinfo=UTC),
            retrieved_at=DEMO_AS_OF,
            source=ProviderUsageSource.DEMO,
        )

    def close(self) -> None:
        """Release no resources; the demo provider is entirely in memory."""
