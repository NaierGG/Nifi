"""Canonical stock-record access and immutable merge helpers."""

from __future__ import annotations

from typing import cast

from stock_screener.domain.observations import MetricObservation
from stock_screener.domain.stocks import (
    FundamentalMetrics,
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
    TechnicalMetrics,
)

IDENTITY_METRICS = frozenset(
    {"symbol", "exchange", "sector", "industry", "security_type", "country"}
)
MARKET_METRICS = frozenset(MarketSnapshot.model_fields)
FUNDAMENTAL_METRICS = frozenset(FundamentalMetrics.model_fields)
TECHNICAL_METRICS = frozenset(TechnicalMetrics.model_fields)


def observation_for(record: StockRecord, metric_name: str) -> MetricObservation | None:
    """Return one canonical observation without provider-specific field knowledge."""

    if metric_name in MARKET_METRICS:
        return cast(MetricObservation | None, getattr(record.market, metric_name))
    if metric_name in FUNDAMENTAL_METRICS:
        return cast(MetricObservation | None, getattr(record.fundamentals, metric_name))
    if metric_name in TECHNICAL_METRICS:
        return cast(MetricObservation | None, getattr(record.technical, metric_name))
    return None


def observations_for(record: StockRecord) -> tuple[MetricObservation, ...]:
    """Return every present canonical observation in stable metric-name order."""

    observations: list[MetricObservation] = []
    for group in (record.market, record.fundamentals, record.technical):
        for field_name in type(group).model_fields:
            observation = cast(MetricObservation | None, getattr(group, field_name))
            if observation is not None:
                observations.append(observation)
    return tuple(sorted(observations, key=lambda item: item.metric_name))


def identity_value(record: StockRecord, metric_name: str) -> str | None:
    """Return one normalized identity value in filter-compatible text form."""

    value = getattr(record.identity, metric_name, None)
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def merge_records(base: StockRecord, update: StockRecord) -> StockRecord:
    """Merge canonical observations, preferring explicit later observations."""

    if base.identity.instrument_id != update.identity.instrument_id:
        raise ValueError("cannot merge records for different instruments")
    return StockRecord(
        identity=_merge_identity(base.identity, update.identity),
        market=cast(MarketSnapshot, _merge_group(base.market, update.market, MarketSnapshot)),
        fundamentals=cast(
            FundamentalMetrics,
            _merge_group(base.fundamentals, update.fundamentals, FundamentalMetrics),
        ),
        technical=cast(
            TechnicalMetrics,
            _merge_group(base.technical, update.technical, TechnicalMetrics),
        ),
    )


def _merge_identity(base: SecurityIdentity, update: SecurityIdentity) -> SecurityIdentity:
    """Retain richer universe identity fields when a quote-only update cannot supply them."""

    return SecurityIdentity(
        instrument_id=update.instrument_id,
        symbol=update.symbol,
        exchange=update.exchange,
        sector=update.sector or base.sector,
        industry=update.industry or base.industry,
        security_type=(
            update.security_type
            if update.security_type is not SecurityType.OTHER
            else base.security_type
        ),
        country=update.country or base.country,
        name=update.name or base.name,
    )


def _merge_group(
    base: MarketSnapshot | FundamentalMetrics | TechnicalMetrics,
    update: MarketSnapshot | FundamentalMetrics | TechnicalMetrics,
    model: type[MarketSnapshot] | type[FundamentalMetrics] | type[TechnicalMetrics],
) -> MarketSnapshot | FundamentalMetrics | TechnicalMetrics:
    values = {
        field_name: getattr(update, field_name) or getattr(base, field_name)
        for field_name in model.model_fields
    }
    return model.model_validate(values)
