"""Normalized stock, observation, screening, and warning model tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from stock_screener.domain.observations import (
    FreshnessStatus,
    MetricObservation,
    MissingDataReason,
)
from stock_screener.domain.screening import (
    ScreeningMatch,
    ScreeningRequest,
    ScreeningResult,
    ScreeningStatus,
)
from stock_screener.domain.stocks import (
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
)
from stock_screener.domain.warnings import RiskSeverity, RiskWarning
from stock_screener.filters.parser import parse_filter_condition
from stock_screener.filters.registry import create_metric_registry

NOW = datetime(2026, 7, 21, 8, 30, tzinfo=UTC)


def observation(
    metric_name: str,
    value: Decimal | int | str | bool,
    *,
    status: FreshnessStatus = FreshnessStatus.AVAILABLE,
) -> MetricObservation:
    return MetricObservation(
        metric_name=metric_name,
        value=value,
        source_provider="demo",
        as_of=NOW,
        observed_at=NOW,
        freshness_status=status,
    )


def stock_record() -> StockRecord:
    return StockRecord(
        identity=SecurityIdentity(
            instrument_id="demo:AAPL",
            symbol=" aapl ",
            exchange=" nasdaq ",
            sector="Technology",
            industry="Consumer Electronics",
            security_type=SecurityType.COMMON_STOCK,
            country=" us ",
            name="Apple Inc.",
        ),
        market=MarketSnapshot(price=observation("price", Decimal("200.10"))),
    )


def test_observation_preserves_real_zero_with_provenance() -> None:
    item = observation("volume", 0)

    assert item.value == 0
    assert item.value is not None
    assert item.source_provider == "demo"
    assert item.as_of == NOW
    assert item.freshness_status is FreshnessStatus.AVAILABLE
    assert item.missing_reason is None


def test_missing_observation_is_explicit_and_never_becomes_zero() -> None:
    item = MetricObservation(
        metric_name="roe",
        value=None,
        source_provider="demo",
        as_of=None,
        observed_at=NOW,
        freshness_status=FreshnessStatus.MISSING,
        missing_reason=MissingDataReason.NOT_PROVIDED,
    )

    assert item.value is None
    with pytest.raises(ValidationError, match="cannot contain a value"):
        MetricObservation(
            metric_name="roe",
            value=Decimal("0"),
            source_provider="demo",
            as_of=NOW,
            observed_at=NOW,
            freshness_status=FreshnessStatus.MISSING,
            missing_reason=MissingDataReason.NOT_PROVIDED,
        )


def test_stale_observation_retains_value_and_as_of() -> None:
    item = observation("price", Decimal("5.25"), status=FreshnessStatus.STALE)

    assert item.value == Decimal("5.25")
    assert item.freshness_status is FreshnessStatus.STALE


@pytest.mark.parametrize("value", [float("nan"), float("inf"), Decimal("NaN")])
def test_observation_rejects_binary_float_and_nonfinite_value(value: object) -> None:
    with pytest.raises(ValidationError):
        MetricObservation.model_validate(
            {
                "metric_name": "price",
                "value": value,
                "source_provider": "demo",
                "as_of": NOW,
                "observed_at": NOW,
                "freshness_status": FreshnessStatus.AVAILABLE,
            }
        )


def test_observation_requires_timezone_aware_timestamps() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        MetricObservation(
            metric_name="price",
            value=Decimal("5"),
            source_provider="demo",
            as_of=datetime(2026, 7, 21),
            observed_at=NOW,
            freshness_status=FreshnessStatus.AVAILABLE,
        )


def test_stock_models_normalize_identity_and_guard_metric_names() -> None:
    stock = stock_record()

    assert stock.identity.symbol == "AAPL"
    assert stock.identity.exchange == "NASDAQ"
    assert stock.identity.country == "US"
    with pytest.raises(ValidationError, match="price observation"):
        MarketSnapshot(price=observation("volume", Decimal("5")))


def test_screening_models_are_validated_snapshots_without_execution() -> None:
    condition = parse_filter_condition("F1", ("price", "<=", "250"), create_metric_registry())
    request = ScreeningRequest(
        request_id=UUID("11111111-1111-1111-1111-111111111111"),
        requested_at=NOW,
        filters=(condition,),
    )
    warning = RiskWarning(
        code="LOW_LIQUIDITY",
        severity=RiskSeverity.CAUTION,
        message="Liquidity may be limited.",
        metric_names=("volume",),
    )
    match = ScreeningMatch(
        rank=1,
        stock=stock_record(),
        score_name="Synthetic Score",
        score_version="1.0.0",
        score=Decimal("82.5"),
        score_coverage=Decimal("0.8"),
        matched_filter_ids=("F1",),
        match_reasons=("Price is at or below 250.",),
        risk_warnings=(warning,),
    )
    result = ScreeningResult(
        run_id=UUID("22222222-2222-2222-2222-222222222222"),
        request=request,
        status=ScreeningStatus.COMPLETED,
        completed_at=NOW,
        matches=(match,),
    )

    assert result.request.filter_logic.value == "AND"
    assert result.matches[0].risk_warnings[0].code == "LOW_LIQUIDITY"


def test_screening_models_reject_duplicate_filter_ids_and_unordered_ranks() -> None:
    condition = parse_filter_condition("F1", ("price", ">", "1"), create_metric_registry())
    with pytest.raises(ValidationError, match="filter IDs must be unique"):
        ScreeningRequest(
            request_id=UUID("11111111-1111-1111-1111-111111111111"),
            requested_at=NOW,
            filters=(condition, condition),
        )

    request = ScreeningRequest(
        request_id=UUID("11111111-1111-1111-1111-111111111111"),
        requested_at=NOW,
    )
    second = ScreeningMatch(rank=2, stock=stock_record())
    first = ScreeningMatch(rank=1, stock=stock_record())
    with pytest.raises(ValidationError, match="rank ordered"):
        ScreeningResult(
            run_id=UUID("22222222-2222-2222-2222-222222222222"),
            request=request,
            status=ScreeningStatus.COMPLETED,
            completed_at=NOW,
            matches=(second, first),
        )
