"""Deterministic risk-warning evaluation independent from eligibility and score."""

from __future__ import annotations

from decimal import Decimal
from typing import cast

from stock_screener.domain.observations import FreshnessStatus, MetricObservation
from stock_screener.domain.providers import ProviderCapabilities, ProviderFeature
from stock_screener.domain.stocks import MarketSnapshot, StockRecord
from stock_screener.domain.warnings import RiskSeverity, RiskWarning

RISK_WARNING_VERSION = "risk-warnings-v1"

LOW_DOLLAR_VOLUME = Decimal("5000000")
LOW_ABSOLUTE_VOLUME = Decimal("500000")
HIGH_VOLATILITY_RATIO = Decimal("0.08")
LOW_PRICE = Decimal("5")
MICRO_CAP = Decimal("300000000")
HIGH_DEBT_TO_EQUITY = Decimal("2")
OVERBOUGHT_RSI = Decimal("70")

_CORE_FINANCIAL_METRICS = ("trailing_pe", "roe", "free_cash_flow", "debt_to_equity")
_EARNINGS_EVIDENCE_METRICS = ("trailing_pe", "net_margin", "eps_growth_yoy")


def evaluate_risk_warnings(
    record: StockRecord,
    capabilities: ProviderCapabilities,
    *,
    relevant_metrics: frozenset[str],
    relevant_features: frozenset[ProviderFeature],
) -> tuple[RiskWarning, ...]:
    """Return applicable cautions without producing a safety or suitability judgment."""

    warnings: list[RiskWarning] = []
    _append_below(
        warnings,
        record,
        "dollar_volume",
        LOW_DOLLAR_VOLUME,
        "LOW_DOLLAR_VOLUME",
        "Dollar volume is below the general liquidity reference threshold.",
    )
    _append_below(
        warnings,
        record,
        "volume",
        LOW_ABSOLUTE_VOLUME,
        "LOW_ABSOLUTE_VOLUME",
        "Share volume is below the general liquidity reference threshold.",
    )
    _append_at_or_above(
        warnings,
        record,
        "atr14_pct",
        HIGH_VOLATILITY_RATIO,
        "HIGH_VOLATILITY",
        "ATR14 is unusually high relative to the latest adjusted close.",
        RiskSeverity.HIGH,
    )
    _append_below(
        warnings,
        record,
        "price",
        LOW_PRICE,
        "LOW_PRICE",
        "The security has a low price and may experience larger percentage moves.",
    )
    _append_below(
        warnings,
        record,
        "market_cap",
        MICRO_CAP,
        "MICRO_CAP",
        "Market capitalization is within the configured micro-cap reference range.",
    )

    missing_financial = tuple(
        metric_name
        for metric_name in _CORE_FINANCIAL_METRICS
        if not _is_available(_observation_for(record, metric_name))
    )
    if missing_financial:
        warnings.append(
            _warning(
                "MISSING_FINANCIAL_DATA",
                RiskSeverity.CAUTION,
                "One or more core financial observations are unavailable in this result.",
                missing_financial,
            )
        )

    stale_market = tuple(
        item.metric_name
        for item in _observations_for(record)
        if item.metric_name in MarketSnapshot.model_fields
        and item.freshness_status is FreshnessStatus.STALE
    )
    if stale_market:
        warnings.append(
            _warning(
                "STALE_MARKET_DATA",
                RiskSeverity.CAUTION,
                "One or more market observations are stale and may not reflect current conditions.",
                stale_market,
            )
        )

    _append_below(
        warnings,
        record,
        "net_margin",
        Decimal("0"),
        "NEGATIVE_EARNINGS",
        "The available net-margin observation indicates negative earnings.",
        RiskSeverity.HIGH,
    )
    _append_below(
        warnings,
        record,
        "free_cash_flow",
        Decimal("0"),
        "NEGATIVE_FREE_CASH_FLOW",
        "The available free-cash-flow observation is negative.",
        RiskSeverity.CAUTION,
    )
    _append_above(
        warnings,
        record,
        "debt_to_equity",
        HIGH_DEBT_TO_EQUITY,
        "HIGH_DEBT",
        "Debt-to-equity is above the general leverage reference threshold.",
        RiskSeverity.HIGH,
    )
    _append_at_or_above(
        warnings,
        record,
        "rsi14",
        OVERBOUGHT_RSI,
        "RSI_OVERHEATED",
        "RSI14 is in the configured overbought reference range.",
    )

    if not any(
        _is_available(_observation_for(record, metric_name))
        for metric_name in _EARNINGS_EVIDENCE_METRICS
    ):
        warnings.append(
            _warning(
                "EARNINGS_DATA_UNAVAILABLE",
                RiskSeverity.INFO,
                "No usable earnings observation is available in this result.",
                _EARNINGS_EVIDENCE_METRICS,
            )
        )

    limited_metrics: set[str] = set()
    limited_features: set[str] = set()
    for limitation in capabilities.limitations:
        affected = set(limitation.metrics)
        if affected & relevant_metrics:
            limited_metrics.update(affected & relevant_metrics)
        if limitation.feature in relevant_features and not affected:
            limited_features.add(limitation.feature.value)
    if limited_metrics or limited_features:
        warning_metrics = tuple(sorted(limited_metrics))
        feature_text = ", ".join(sorted(limited_features))
        message = "The provider capability report limits data used by this screen."
        if feature_text:
            message = f"{message} Affected capabilities: {feature_text}."
        warnings.append(
            _warning(
                "PROVIDER_CAPABILITY_LIMITATION",
                RiskSeverity.CAUTION,
                message,
                warning_metrics,
            )
        )
    return _deduplicate(warnings)


def _is_available(observation: MetricObservation | None) -> bool:
    return (
        observation is not None
        and observation.value is not None
        and observation.freshness_status is FreshnessStatus.AVAILABLE
    )


def _decimal(record: StockRecord, metric_name: str) -> Decimal | None:
    observation = _observation_for(record, metric_name)
    if not _is_available(observation) or observation is None:
        return None
    value = observation.value
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        return None
    return Decimal(value)


def _append_below(
    warnings: list[RiskWarning],
    record: StockRecord,
    metric_name: str,
    threshold: Decimal,
    code: str,
    message: str,
    severity: RiskSeverity = RiskSeverity.CAUTION,
) -> None:
    value = _decimal(record, metric_name)
    if value is not None and value < threshold:
        warnings.append(_warning(code, severity, message, (metric_name,)))


def _append_above(
    warnings: list[RiskWarning],
    record: StockRecord,
    metric_name: str,
    threshold: Decimal,
    code: str,
    message: str,
    severity: RiskSeverity = RiskSeverity.CAUTION,
) -> None:
    value = _decimal(record, metric_name)
    if value is not None and value > threshold:
        warnings.append(_warning(code, severity, message, (metric_name,)))


def _append_at_or_above(
    warnings: list[RiskWarning],
    record: StockRecord,
    metric_name: str,
    threshold: Decimal,
    code: str,
    message: str,
    severity: RiskSeverity = RiskSeverity.CAUTION,
) -> None:
    value = _decimal(record, metric_name)
    if value is not None and value >= threshold:
        warnings.append(_warning(code, severity, message, (metric_name,)))


def _warning(
    code: str,
    severity: RiskSeverity,
    message: str,
    metric_names: tuple[str, ...],
) -> RiskWarning:
    return RiskWarning(
        code=code,
        severity=severity,
        message=message,
        metric_names=metric_names,
        rule_version=RISK_WARNING_VERSION,
    )


def _deduplicate(warnings: list[RiskWarning]) -> tuple[RiskWarning, ...]:
    unique: dict[str, RiskWarning] = {}
    for warning in warnings:
        unique.setdefault(warning.code, warning)
    return tuple(unique.values())


def _observation_for(record: StockRecord, metric_name: str) -> MetricObservation | None:
    for group in (record.market, record.fundamentals, record.technical):
        if metric_name in type(group).model_fields:
            return cast(MetricObservation | None, getattr(group, metric_name))
    return None


def _observations_for(record: StockRecord) -> tuple[MetricObservation, ...]:
    observations: list[MetricObservation] = []
    for group in (record.market, record.fundamentals, record.technical):
        for field_name in type(group).model_fields:
            observation = cast(MetricObservation | None, getattr(group, field_name))
            if observation is not None:
                observations.append(observation)
    return tuple(sorted(observations, key=lambda item: item.metric_name))
