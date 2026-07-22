"""Versioned local indicator calculation tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from stock_screener.domain.market_data import (
    HistoricalPriceBar,
    HistoricalPriceSeries,
    HistoryAdjustmentStatus,
)
from stock_screener.domain.observations import FreshnessStatus, MissingDataReason
from stock_screener.domain.stocks import SecurityIdentity, SecurityType, StockRecord
from stock_screener.indicators import INDICATOR_VERSION, add_required_indicators

OBSERVED = datetime(2026, 7, 21, 20, tzinfo=UTC)


def _history(count: int) -> HistoricalPriceSeries:
    latest = date(2026, 7, 21)
    bars = tuple(
        HistoricalPriceBar(
            session_date=latest - timedelta(days=index),
            open=Decimal(300 - index) - Decimal("0.25"),
            high=Decimal(300 - index) + Decimal("0.25"),
            low=Decimal(300 - index) - Decimal("0.50"),
            close=Decimal(300 - index),
            volume=1_000_000 + index,
        )
        for index in range(count)
    )
    return HistoricalPriceSeries(
        provider_id="synthetic",
        symbol="TCHN",
        currency="USD",
        adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
        bars=bars,
        observed_at=OBSERVED,
    )


def _record() -> StockRecord:
    return StockRecord(
        identity=SecurityIdentity(
            instrument_id="synthetic:TCHN",
            symbol="TCHN",
            exchange="XNAS",
            security_type=SecurityType.COMMON_STOCK,
            country="US",
        )
    )


def test_indicator_version_and_full_history_calculations_are_deterministic() -> None:
    required = frozenset(
        {
            "sma20",
            "sma50",
            "sma200",
            "rsi14",
            "atr14",
            "atr14_pct",
            "high_20d_breakout",
            "high_52w_breakout",
            "relative_volume",
        }
    )

    first = add_required_indicators(_record(), _history(253), required)
    second = add_required_indicators(_record(), _history(253), required)

    assert INDICATOR_VERSION == "local-indicators-v2"
    assert first == second
    assert first.technical.sma20 is not None
    assert first.technical.sma20.value == Decimal("290.5")
    assert first.technical.sma200 is not None
    assert first.technical.sma200.value == Decimal("200.5")
    assert first.technical.sma50 is not None
    assert first.technical.sma50.value == Decimal("275.5")
    assert first.technical.rsi14 is not None
    assert first.technical.rsi14.value == Decimal("100")
    assert first.technical.atr14 is not None
    assert first.technical.atr14.value == Decimal("1.25")
    assert first.technical.atr14_pct is not None
    assert first.technical.atr14_pct.value == Decimal("1.25") / Decimal("300")
    assert first.technical.high_20d_breakout is not None
    assert first.technical.high_20d_breakout.value is True
    assert first.technical.high_52w_breakout is not None
    assert first.technical.high_52w_breakout.value is True
    assert first.market.relative_volume is not None
    assert first.market.relative_volume.value == Decimal("1000000") / Decimal("1000010.5")
    assert first.technical.sma20.derivation_version == INDICATOR_VERSION


def test_insufficient_history_is_explicit_missing_not_zero() -> None:
    result = add_required_indicators(
        _record(),
        _history(10),
        frozenset(
            {
                "sma20",
                "rsi14",
                "atr14",
                "atr14_pct",
                "high_20d_breakout",
                "relative_volume",
            }
        ),
    )

    for observation in (
        result.technical.sma20,
        result.technical.rsi14,
        result.technical.atr14,
        result.technical.atr14_pct,
        result.technical.high_20d_breakout,
        result.market.relative_volume,
    ):
        assert observation is not None
        assert observation.value is None
        assert observation.freshness_status is FreshnessStatus.MISSING
        assert observation.missing_reason is MissingDataReason.INSUFFICIENT_HISTORY


def test_unrequested_indicator_fields_are_not_invented() -> None:
    result = add_required_indicators(_record(), _history(253), frozenset({"sma20"}))

    assert result.technical.sma20 is not None
    assert result.technical.sma50 is None
    assert result.technical.rsi14 is None


def test_constant_prices_define_neutral_rsi_and_wilder_atr() -> None:
    latest = date(2026, 7, 21)
    bars = tuple(
        HistoricalPriceBar(
            session_date=latest - timedelta(days=index),
            open=Decimal("10"),
            high=Decimal("11"),
            low=Decimal("9"),
            close=Decimal("10"),
            volume=100,
        )
        for index in range(21)
    )
    history = HistoricalPriceSeries(
        provider_id="synthetic",
        symbol="TCHN",
        currency="USD",
        adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
        bars=bars,
        observed_at=OBSERVED,
    )

    result = add_required_indicators(
        _record(), history, frozenset({"rsi14", "atr14", "atr14_pct", "relative_volume"})
    )

    assert result.technical.rsi14 is not None
    assert result.technical.rsi14.value == Decimal("50")
    assert result.technical.atr14 is not None
    assert result.technical.atr14.value == Decimal("2")
    assert result.technical.atr14_pct is not None
    assert result.technical.atr14_pct.value == Decimal("0.2")
    assert result.market.relative_volume is not None
    assert result.market.relative_volume.value == Decimal("1")


def test_relative_volume_zero_rules_distinguish_zero_from_unavailable() -> None:
    latest = date(2026, 7, 21)

    def history(current: int, baseline: int) -> HistoricalPriceSeries:
        volumes = (current, *(baseline for _ in range(20)))
        return HistoricalPriceSeries(
            provider_id="synthetic",
            symbol="TCHN",
            currency="USD",
            adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
            bars=tuple(
                HistoricalPriceBar(
                    session_date=latest - timedelta(days=index),
                    open=Decimal("10"),
                    high=Decimal("11"),
                    low=Decimal("9"),
                    close=Decimal("10"),
                    volume=volume,
                )
                for index, volume in enumerate(volumes)
            ),
            observed_at=OBSERVED,
        )

    real_zero = add_required_indicators(
        _record(), history(0, 100), frozenset({"relative_volume"})
    ).market.relative_volume
    invalid = add_required_indicators(
        _record(), history(100, 0), frozenset({"relative_volume"})
    ).market.relative_volume

    assert real_zero is not None and real_zero.value == 0
    assert invalid is not None and invalid.value is None
    assert invalid.missing_reason is MissingDataReason.INVALID_SOURCE_VALUE


def test_missing_calendar_dates_are_not_interpolated() -> None:
    contiguous = _history(20)
    spaced = contiguous.model_copy(
        update={
            "bars": tuple(
                bar.model_copy(update={"session_date": date(2026, 7, 21) - timedelta(index * 3)})
                for index, bar in enumerate(contiguous.bars)
            )
        }
    )

    first = add_required_indicators(_record(), contiguous, frozenset({"sma20", "rsi14"}))
    second = add_required_indicators(_record(), spaced, frozenset({"sma20", "rsi14"}))

    assert first.technical.sma20 is not None and second.technical.sma20 is not None
    assert first.technical.sma20.value == second.technical.sma20.value
    assert first.technical.rsi14 is not None and second.technical.rsi14 is not None
    assert first.technical.rsi14.value == second.technical.rsi14.value


def test_unadjusted_history_is_rejected_for_every_requested_indicator() -> None:
    history = _history(253).model_copy(
        update={"adjustment_status": HistoryAdjustmentStatus.UNADJUSTED}
    )
    result = add_required_indicators(
        _record(),
        history,
        frozenset({"sma20", "rsi14", "atr14", "high_52w_breakout", "relative_volume"}),
    )

    observations = (
        result.technical.sma20,
        result.technical.rsi14,
        result.technical.atr14,
        result.technical.high_52w_breakout,
        result.market.relative_volume,
    )
    assert all(item is not None and item.value is None for item in observations)
    assert all(
        item is not None and item.missing_reason is MissingDataReason.INVALID_SOURCE_VALUE
        for item in observations
    )


def test_zero_current_close_keeps_atr_but_makes_atr_percentage_missing() -> None:
    history = _history(15)
    current = history.bars[0].model_copy(
        update={
            "open": Decimal("0"),
            "high": Decimal("0"),
            "low": Decimal("0"),
            "close": Decimal("0"),
        }
    )
    history = history.model_copy(update={"bars": (current, *history.bars[1:])})

    result = add_required_indicators(_record(), history, frozenset({"atr14", "atr14_pct"}))

    assert result.technical.atr14 is not None
    assert result.technical.atr14.value is not None
    assert result.technical.atr14_pct is not None
    assert result.technical.atr14_pct.value is None
    assert result.technical.atr14_pct.missing_reason is MissingDataReason.INVALID_SOURCE_VALUE


def test_extreme_finite_decimal_history_remains_bounded_and_deterministic() -> None:
    latest = date(2026, 7, 21)
    history = HistoricalPriceSeries(
        provider_id="synthetic",
        symbol="TCHN",
        currency="USD",
        adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
        bars=tuple(
            HistoricalPriceBar(
                session_date=latest - timedelta(days=index),
                open=Decimal("1E+100"),
                high=Decimal("2E+100"),
                low=Decimal("5E+99"),
                close=Decimal("1E+100"),
                volume=10**30,
            )
            for index in range(21)
        ),
        observed_at=OBSERVED,
    )

    result = add_required_indicators(
        _record(), history, frozenset({"sma20", "rsi14", "atr14", "atr14_pct"})
    )

    assert result.technical.sma20 is not None
    assert result.technical.sma20.value == Decimal("1E+100")
    assert result.technical.rsi14 is not None
    assert result.technical.rsi14.value == Decimal("50")
    assert result.technical.atr14 is not None
    assert result.technical.atr14.value == Decimal("1.5E+100")
    assert result.technical.atr14_pct is not None
    assert result.technical.atr14_pct.value == Decimal("1.5")
