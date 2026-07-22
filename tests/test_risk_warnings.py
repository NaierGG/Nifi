"""Versioned rule-based risk warning tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from stock_screener.domain.observations import FreshnessStatus, MetricObservation
from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    ProviderCapabilities,
    ProviderCapabilityLimitation,
    ProviderFeature,
)
from stock_screener.domain.stocks import (
    FundamentalMetrics,
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
    TechnicalMetrics,
)
from stock_screener.domain.warnings import RiskWarning
from stock_screener.risk import RISK_WARNING_VERSION, evaluate_risk_warnings

NOW = datetime(2026, 7, 21, 20, tzinfo=UTC)


def _observation(
    metric_name: str,
    value: Decimal | int,
    *,
    stale: bool = False,
) -> MetricObservation:
    return MetricObservation(
        metric_name=metric_name,
        value=value,
        source_provider="synthetic",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=FreshnessStatus.STALE if stale else FreshnessStatus.AVAILABLE,
    )


def _identity() -> SecurityIdentity:
    return SecurityIdentity(
        instrument_id="synthetic:RISK",
        symbol="RISK",
        exchange="XNAS",
        security_type=SecurityType.COMMON_STOCK,
        country="US",
    )


def _capabilities(
    *limitations: ProviderCapabilityLimitation,
) -> ProviderCapabilities:
    return ProviderCapabilities(
        provider_id="synthetic",
        capability_version="1",
        features=frozenset(ProviderFeature),
        supported_metrics=frozenset(),
        universes=("synthetic",),
        reports_usage=True,
        limitations=limitations,
    )


def _warnings(
    record: StockRecord,
    capabilities: ProviderCapabilities | None = None,
    *,
    metrics: frozenset[str] = frozenset(),
    features: frozenset[ProviderFeature] = frozenset(),
) -> tuple[RiskWarning, ...]:
    return evaluate_risk_warnings(
        record,
        capabilities or _capabilities(),
        relevant_metrics=metrics,
        relevant_features=features,
    )


def test_numeric_risk_rules_cover_liquidity_volatility_size_and_financials() -> None:
    record = StockRecord(
        identity=_identity(),
        market=MarketSnapshot(
            price=_observation("price", Decimal("4")),
            market_cap=_observation("market_cap", Decimal("100000000")),
            volume=_observation("volume", 100_000),
            dollar_volume=_observation("dollar_volume", Decimal("400000")),
        ),
        fundamentals=FundamentalMetrics(
            trailing_pe=_observation("trailing_pe", Decimal("10")),
            roe=_observation("roe", Decimal("0.05")),
            net_margin=_observation("net_margin", Decimal("-0.10")),
            free_cash_flow=_observation("free_cash_flow", Decimal("-1")),
            debt_to_equity=_observation("debt_to_equity", Decimal("3")),
        ),
        technical=TechnicalMetrics(
            atr14_pct=_observation("atr14_pct", Decimal("0.10")),
            rsi14=_observation("rsi14", Decimal("75")),
        ),
    )

    warnings = _warnings(record)
    codes = {item.code for item in warnings}

    assert {
        "LOW_DOLLAR_VOLUME",
        "LOW_ABSOLUTE_VOLUME",
        "HIGH_VOLATILITY",
        "LOW_PRICE",
        "MICRO_CAP",
        "NEGATIVE_EARNINGS",
        "NEGATIVE_FREE_CASH_FLOW",
        "HIGH_DEBT",
        "RSI_OVERHEATED",
    }.issubset(codes)
    assert "EARNINGS_DATA_UNAVAILABLE" not in codes
    assert all(item.rule_version == RISK_WARNING_VERSION for item in warnings)
    assert all("safe" not in item.message.casefold() for item in warnings)
    assert all("unsafe" not in item.message.casefold() for item in warnings)


def test_missing_financial_and_earnings_warnings_do_not_invent_values() -> None:
    warnings = _warnings(StockRecord(identity=_identity()))
    by_code = {item.code: item for item in warnings}

    assert set(by_code["MISSING_FINANCIAL_DATA"].metric_names) == {
        "trailing_pe",
        "roe",
        "free_cash_flow",
        "debt_to_equity",
    }
    assert by_code["EARNINGS_DATA_UNAVAILABLE"].metric_names == (
        "trailing_pe",
        "net_margin",
        "eps_growth_yoy",
    )


def test_stale_market_data_warns_but_does_not_trigger_value_threshold_rules() -> None:
    record = StockRecord(
        identity=_identity(),
        market=MarketSnapshot(
            price=_observation("price", Decimal("1"), stale=True),
            volume=_observation("volume", 10, stale=True),
        ),
    )

    codes = {item.code for item in _warnings(record)}

    assert "STALE_MARKET_DATA" in codes
    assert "LOW_PRICE" not in codes
    assert "LOW_ABSOLUTE_VOLUME" not in codes


def test_only_relevant_provider_capability_limitations_warn() -> None:
    relevant = ProviderCapabilityLimitation(
        feature=ProviderFeature.FUNDAMENTAL_RATIOS,
        reason=CapabilityLimitationReason.SUBSCRIPTION,
        metrics=("forward_pe", "roe"),
        message="Some ratios are unavailable.",
    )
    unrelated = ProviderCapabilityLimitation(
        feature=ProviderFeature.USAGE_RATE_LIMITS,
        reason=CapabilityLimitationReason.NOT_EXPOSED,
        message="Usage is not exposed.",
    )
    record = StockRecord(identity=_identity())

    matching = _warnings(record, _capabilities(relevant, unrelated), metrics=frozenset({"roe"}))
    not_matching = _warnings(record, _capabilities(unrelated), metrics=frozenset({"roe"}))

    assert "PROVIDER_CAPABILITY_LIMITATION" in {item.code for item in matching}
    assert "PROVIDER_CAPABILITY_LIMITATION" not in {item.code for item in not_matching}


def test_feature_only_provider_limitation_is_exposed_when_relevant() -> None:
    limitation = ProviderCapabilityLimitation(
        feature=ProviderFeature.FINANCIAL_STATEMENTS,
        reason=CapabilityLimitationReason.SUBSCRIPTION,
        message="Statements are unavailable.",
    )

    warnings = _warnings(
        StockRecord(identity=_identity()),
        _capabilities(limitation),
        features=frozenset({ProviderFeature.FINANCIAL_STATEMENTS}),
    )

    warning = next(item for item in warnings if item.code == "PROVIDER_CAPABILITY_LIMITATION")
    assert "financial_statements" in warning.message
