"""Versioned local technical indicators calculated from canonical daily history."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal

from stock_screener.domain.market_data import (
    HistoricalPriceBar,
    HistoricalPriceSeries,
    HistoryAdjustmentStatus,
)
from stock_screener.domain.observations import FreshnessStatus, MetricObservation, MissingDataReason
from stock_screener.domain.stocks import MarketSnapshot, StockRecord, TechnicalMetrics

INDICATOR_VERSION = "local-indicators-v2"
DERIVED_MARKET_METRICS = frozenset({"relative_volume"})
DERIVED_TECHNICAL_METRICS = frozenset(
    {
        "sma20",
        "sma50",
        "sma200",
        "rsi14",
        "atr14",
        "atr14_pct",
        "high_20d_breakout",
        "high_52w_breakout",
    }
)
DERIVED_METRICS = DERIVED_MARKET_METRICS | DERIVED_TECHNICAL_METRICS


@dataclass(frozen=True, slots=True)
class _CalculatedValue:
    value: Decimal | bool | None
    missing_reason: MissingDataReason | None = None


def add_required_indicators(
    record: StockRecord,
    history: HistoricalPriceSeries,
    required_metrics: frozenset[str],
) -> StockRecord:
    """Return a record with requested, valid history-derived observations."""

    requested = required_metrics & DERIVED_METRICS
    if not requested:
        return record
    generated = {name: _calculate(name, history) for name in requested}
    market_values = {
        field_name: generated.get(field_name) or getattr(record.market, field_name)
        for field_name in MarketSnapshot.model_fields
    }
    technical_values = {
        field_name: generated.get(field_name) or getattr(record.technical, field_name)
        for field_name in TechnicalMetrics.model_fields
    }
    return record.model_copy(
        update={
            "market": MarketSnapshot.model_validate(market_values),
            "technical": TechnicalMetrics.model_validate(technical_values),
        }
    )


def _calculate(metric_name: str, history: HistoricalPriceSeries) -> MetricObservation:
    bars = history.bars
    if history.adjustment_status is not HistoryAdjustmentStatus.SPLIT_ADJUSTED:
        calculated = _CalculatedValue(None, MissingDataReason.INVALID_SOURCE_VALUE)
    elif metric_name.startswith("sma"):
        calculated = _sma(bars, int(metric_name.removeprefix("sma")))
    elif metric_name == "rsi14":
        calculated = _rsi14(bars)
    elif metric_name == "atr14":
        calculated = _atr14(bars)
    elif metric_name == "atr14_pct":
        calculated = _atr14_pct(bars)
    elif metric_name == "high_20d_breakout":
        calculated = _breakout(bars, 20)
    elif metric_name == "high_52w_breakout":
        calculated = _breakout(bars, 252)
    elif metric_name == "relative_volume":
        calculated = _relative_volume(bars, 20)
    else:  # pragma: no cover - guarded by the exported constant
        raise ValueError("unsupported derived technical metric")

    monetary = metric_name.startswith("sma") or metric_name == "atr14"
    if calculated.value is None:
        return MetricObservation(
            metric_name=metric_name,
            value=None,
            source_provider=history.provider_id,
            as_of=None,
            observed_at=history.observed_at,
            freshness_status=FreshnessStatus.MISSING,
            missing_reason=calculated.missing_reason or MissingDataReason.INSUFFICIENT_HISTORY,
            currency=history.currency if monetary else None,
            source_currency_text=history.source_currency_text if monetary else None,
            derivation_version=INDICATOR_VERSION,
        )
    return MetricObservation(
        metric_name=metric_name,
        value=calculated.value,
        source_provider=history.provider_id,
        as_of=datetime.combine(bars[0].session_date, time.min, tzinfo=UTC),
        observed_at=history.observed_at,
        freshness_status=FreshnessStatus.AVAILABLE,
        currency=history.currency if monetary else None,
        source_currency_text=history.source_currency_text if monetary else None,
        derivation_version=INDICATOR_VERSION,
    )


def _sma(bars: tuple[HistoricalPriceBar, ...], window: int) -> _CalculatedValue:
    if len(bars) < window:
        return _CalculatedValue(None, MissingDataReason.INSUFFICIENT_HISTORY)
    value = sum((bar.close for bar in bars[:window]), Decimal("0")) / Decimal(window)
    return _CalculatedValue(value)


def _rsi14(bars: tuple[HistoricalPriceBar, ...]) -> _CalculatedValue:
    if len(bars) < 15:
        return _CalculatedValue(None, MissingDataReason.INSUFFICIENT_HISTORY)
    chronological = tuple(reversed(bars))
    changes = tuple(
        chronological[index].close - chronological[index - 1].close
        for index in range(1, len(chronological))
    )
    average_gain = sum((max(item, Decimal("0")) for item in changes[:14]), Decimal("0")) / Decimal(
        "14"
    )
    average_loss = sum((max(-item, Decimal("0")) for item in changes[:14]), Decimal("0")) / Decimal(
        "14"
    )
    for change in changes[14:]:
        average_gain = (average_gain * Decimal("13") + max(change, Decimal("0"))) / Decimal("14")
        average_loss = (average_loss * Decimal("13") + max(-change, Decimal("0"))) / Decimal("14")
    if average_loss == 0:
        return _CalculatedValue(Decimal("100") if average_gain > 0 else Decimal("50"))
    relative_strength = average_gain / average_loss
    return _CalculatedValue(Decimal("100") - Decimal("100") / (Decimal("1") + relative_strength))


def _atr14(bars: tuple[HistoricalPriceBar, ...]) -> _CalculatedValue:
    if len(bars) < 15:
        return _CalculatedValue(None, MissingDataReason.INSUFFICIENT_HISTORY)
    chronological = tuple(reversed(bars))
    true_ranges = tuple(
        max(
            chronological[index].high - chronological[index].low,
            abs(chronological[index].high - chronological[index - 1].close),
            abs(chronological[index].low - chronological[index - 1].close),
        )
        for index in range(1, len(chronological))
    )
    average = sum(true_ranges[:14], Decimal("0")) / Decimal("14")
    for true_range in true_ranges[14:]:
        average = (average * Decimal("13") + true_range) / Decimal("14")
    return _CalculatedValue(average)


def _atr14_pct(bars: tuple[HistoricalPriceBar, ...]) -> _CalculatedValue:
    atr = _atr14(bars)
    if atr.value is None:
        return atr
    if not bars or bars[0].close <= 0:
        return _CalculatedValue(None, MissingDataReason.INVALID_SOURCE_VALUE)
    if isinstance(atr.value, bool):  # pragma: no cover - protected by _atr14's contract
        return _CalculatedValue(None, MissingDataReason.INVALID_SOURCE_VALUE)
    return _CalculatedValue(atr.value / bars[0].close)


def _breakout(bars: tuple[HistoricalPriceBar, ...], lookback: int) -> _CalculatedValue:
    if len(bars) < lookback + 1:
        return _CalculatedValue(None, MissingDataReason.INSUFFICIENT_HISTORY)
    return _CalculatedValue(bars[0].close >= max(bar.high for bar in bars[1 : lookback + 1]))


def _relative_volume(
    bars: tuple[HistoricalPriceBar, ...],
    baseline_sessions: int,
) -> _CalculatedValue:
    if len(bars) < baseline_sessions + 1:
        return _CalculatedValue(None, MissingDataReason.INSUFFICIENT_HISTORY)
    baseline = sum(
        (Decimal(bar.volume) for bar in bars[1 : baseline_sessions + 1]),
        Decimal("0"),
    ) / Decimal(baseline_sessions)
    if baseline <= 0:
        return _CalculatedValue(None, MissingDataReason.INVALID_SOURCE_VALUE)
    return _CalculatedValue(Decimal(bars[0].volume) / baseline)
