"""Pure Massive-to-canonical translations with explicit units and provenance."""

from __future__ import annotations

from datetime import UTC, datetime, time
from decimal import Decimal

from stock_screener.domain.market_data import (
    FinancialLineItem,
    FinancialStatementSnapshot,
    FinancialStatementType,
    HistoricalPriceBar,
    HistoricalPriceSeries,
    HistoryAdjustmentStatus,
)
from stock_screener.domain.observations import (
    FinancialPeriod,
    FinancialPeriodKind,
    FreshnessStatus,
    MetricObservation,
    MissingDataReason,
)
from stock_screener.domain.stocks import (
    FundamentalMetrics,
    MarketSnapshot,
    SecurityIdentity,
    SecurityType,
    StockRecord,
    TechnicalMetrics,
)
from stock_screener.providers.massive.models import (
    MassiveAggregateBarDto,
    MassiveBalanceSheetDto,
    MassiveCashFlowStatementDto,
    MassiveIncomeStatementDto,
    MassiveRatioDto,
    MassiveSnapshotDto,
    MassiveStatementDto,
    MassiveTickerDto,
)

PROVIDER_ID = "massive"
MARKET_METRICS = frozenset(MarketSnapshot.model_fields)
FUNDAMENTAL_METRICS = frozenset(FundamentalMetrics.model_fields)
TECHNICAL_METRICS = frozenset(TechnicalMetrics.model_fields)
USD = "USD"


def map_ticker(dto: MassiveTickerDto) -> SecurityIdentity:
    """Map one active U.S. reference ticker without guessing a missing exchange."""

    if dto.primary_exchange is None or not dto.primary_exchange.strip():
        raise ValueError("Massive response omitted the required primary exchange")
    return SecurityIdentity(
        instrument_id=f"{PROVIDER_ID}:{dto.ticker.upper()}:{dto.primary_exchange.upper()}",
        symbol=dto.ticker,
        exchange=dto.primary_exchange,
        security_type=_security_type(dto.type),
        country="US" if dto.locale is not None and dto.locale.casefold() == "us" else None,
        name=dto.name,
    )


def map_record(
    *,
    identity: SecurityIdentity,
    observed_at: datetime,
    required_metrics: frozenset[str],
    snapshot: MassiveSnapshotDto | None,
    ratio: MassiveRatioDto | None,
    income: tuple[MassiveIncomeStatementDto, ...] = (),
    cash_flow: tuple[MassiveCashFlowStatementDto, ...] = (),
) -> StockRecord:
    """Build one immutable normalized record; unavailable values remain missing."""

    snapshot_as_of = _snapshot_timestamp(snapshot, observed_at)
    ratio_as_of = (
        datetime.combine(ratio.date, time.min, tzinfo=UTC) if ratio is not None else observed_at
    )
    day = snapshot.day if snapshot is not None else None
    price = (
        day.close
        if day is not None and day.close is not None
        else ratio.price
        if ratio is not None
        else None
    )
    volume = _integer_count(day.volume if day is not None else None)
    average_volume = _integer_count(ratio.average_volume if ratio is not None else None)
    market: dict[str, MetricObservation] = {}
    fundamentals: dict[str, MetricObservation] = {}
    technical: dict[str, MetricObservation] = {}

    _put(market, "price", price, snapshot_as_of, observed_at, currency=USD)
    _put(
        market,
        "market_cap",
        ratio.market_cap if ratio is not None else None,
        ratio_as_of,
        observed_at,
        currency=USD,
    )
    _put(market, "volume", volume, snapshot_as_of, observed_at)
    _put(market, "average_volume", average_volume, ratio_as_of, observed_at)
    _put(
        market,
        "relative_volume",
        (
            Decimal(volume) / Decimal(average_volume)
            if volume is not None and average_volume is not None and average_volume != 0
            else None
        ),
        snapshot_as_of,
        observed_at,
    )
    _put(
        market,
        "dollar_volume",
        price * Decimal(volume) if price is not None and volume is not None else None,
        snapshot_as_of,
        observed_at,
        currency=USD,
    )
    daily_change = snapshot.today_change_pct if snapshot is not None else None
    if daily_change is None and snapshot is not None and day is not None:
        previous = snapshot.previous_day
        previous_close = previous.close if previous is not None else None
        if day.close is not None and previous_close is not None and previous_close != 0:
            daily_change = ((day.close / previous_close) - Decimal(1)) * Decimal(100)
    _put(
        market,
        "daily_change_pct",
        daily_change / Decimal(100) if daily_change is not None else None,
        snapshot_as_of,
        observed_at,
    )

    if ratio is not None:
        period = FinancialPeriod(
            kind=FinancialPeriodKind.TTM,
            period_end=ratio.date,
            reported_currency=USD,
        )
        _put_positive(
            fundamentals,
            "trailing_pe",
            ratio.price_to_earnings,
            ratio_as_of,
            observed_at,
            financial_period=period,
        )
        _put_positive(
            fundamentals,
            "price_to_book",
            ratio.price_to_book,
            ratio_as_of,
            observed_at,
            financial_period=period,
        )
        _put_positive(
            fundamentals,
            "price_to_sales",
            ratio.price_to_sales,
            ratio_as_of,
            observed_at,
            financial_period=period,
        )
        _put_positive(
            fundamentals,
            "ev_to_ebitda",
            ratio.ev_to_ebitda,
            ratio_as_of,
            observed_at,
            financial_period=period,
        )
        _put(
            fundamentals,
            "free_cash_flow_yield",
            (
                Decimal(1) / ratio.price_to_free_cash_flow
                if ratio.price_to_free_cash_flow is not None and ratio.price_to_free_cash_flow > 0
                else None
            ),
            ratio_as_of,
            observed_at,
            financial_period=period,
        )
        for name, value in (
            ("roe", ratio.return_on_equity),
            ("roa", ratio.return_on_assets),
            ("debt_to_equity", ratio.debt_to_equity),
            ("current_ratio", ratio.current),
        ):
            _put(
                fundamentals,
                name,
                value,
                ratio_as_of,
                observed_at,
                financial_period=period,
            )
        _put(
            fundamentals,
            "free_cash_flow",
            ratio.free_cash_flow,
            ratio_as_of,
            observed_at,
            currency=USD,
            financial_period=period,
        )

    ordered_income = tuple(sorted(income, key=lambda item: item.period_end, reverse=True))
    if ordered_income:
        latest = ordered_income[0]
        latest_as_of = datetime.combine(latest.period_end, time.min, tzinfo=UTC)
        period = map_financial_period(latest)
        for name, value in (
            ("gross_margin", _safe_divide(latest.gross_profit, latest.revenue)),
            ("operating_margin", _safe_divide(latest.operating_income, latest.revenue)),
            ("net_margin", _safe_divide(latest.net_income, latest.revenue)),
        ):
            _put(
                fundamentals,
                name,
                value,
                latest_as_of,
                observed_at,
                financial_period=period,
            )
        _put_growth(
            fundamentals,
            "revenue_growth_yoy",
            ordered_income,
            "revenue",
            observed_at,
        )
        _put_growth(
            fundamentals,
            "eps_growth_yoy",
            ordered_income,
            "eps",
            observed_at,
        )

    ordered_cash = tuple(sorted(cash_flow, key=lambda item: item.period_end, reverse=True))
    if ordered_cash:
        latest_cash = ordered_cash[0]
        _put(
            fundamentals,
            "free_cash_flow",
            latest_cash.free_cash_flow,
            datetime.combine(latest_cash.period_end, time.min, tzinfo=UTC),
            observed_at,
            currency=USD,
            financial_period=map_financial_period(latest_cash),
        )

    for metric_name in required_metrics:
        target = (
            market
            if metric_name in MARKET_METRICS
            else fundamentals
            if metric_name in FUNDAMENTAL_METRICS
            else technical
        )
        if metric_name in MARKET_METRICS | FUNDAMENTAL_METRICS | TECHNICAL_METRICS:
            target.setdefault(metric_name, _missing(metric_name, observed_at))
    return StockRecord(
        identity=identity,
        market=MarketSnapshot(**market),
        fundamentals=FundamentalMetrics(**fundamentals),
        technical=TechnicalMetrics(**technical),
    )


def map_statement(
    dto: MassiveStatementDto,
    statement_type: FinancialStatementType,
    observed_at: datetime,
) -> FinancialStatementSnapshot:
    """Map only allow-listed statement fields used by Nifi."""

    symbol = dto.tickers[0].upper()
    values: tuple[tuple[str, Decimal | None], ...]
    if statement_type is FinancialStatementType.INCOME:
        if not isinstance(dto, MassiveIncomeStatementDto):
            raise ValueError("income statement mapping requires an income DTO")
        values = (
            ("revenue", dto.revenue),
            ("gross_profit", dto.gross_profit),
            ("operating_income", dto.operating_income),
            ("net_income", dto.net_income),
            ("eps", dto.eps),
        )
    elif statement_type is FinancialStatementType.BALANCE_SHEET:
        if not isinstance(dto, MassiveBalanceSheetDto):
            raise ValueError("balance-sheet mapping requires a balance DTO")
        values = (
            ("total_assets", dto.total_assets),
            ("total_liabilities", dto.total_liabilities),
            ("total_debt", dto.total_debt),
            ("total_stockholders_equity", dto.equity),
            ("cash_and_cash_equivalents", dto.cash_and_equivalents),
        )
    else:
        if not isinstance(dto, MassiveCashFlowStatementDto):
            raise ValueError("cash-flow mapping requires a cash-flow DTO")
        values = (
            ("operating_cash_flow", dto.operating_cash_flow),
            ("capital_expenditure", dto.capital_expenditure),
            ("free_cash_flow", dto.free_cash_flow),
        )
    return FinancialStatementSnapshot(
        provider_id=PROVIDER_ID,
        symbol=symbol,
        statement_type=statement_type,
        financial_period=map_financial_period(dto),
        line_items=tuple(FinancialLineItem(item_name=name, value=value) for name, value in values),
        observed_at=observed_at,
    )


def map_history(
    symbol: str,
    bars: tuple[MassiveAggregateBarDto, ...],
    observed_at: datetime,
    *,
    adjusted: bool,
) -> HistoricalPriceSeries:
    """Map documented daily aggregates; empty sessions remain absent."""

    unique = {_timestamp(item.timestamp_ms).date(): item for item in bars}
    return HistoricalPriceSeries(
        provider_id=PROVIDER_ID,
        symbol=symbol,
        currency=USD,
        adjustment_status=(
            HistoryAdjustmentStatus.SPLIT_ADJUSTED
            if adjusted
            else HistoryAdjustmentStatus.UNADJUSTED
        ),
        bars=tuple(
            HistoricalPriceBar(
                session_date=session_date,
                open=item.open,
                high=item.high,
                low=item.low,
                close=item.close,
                adjusted_close=item.close if adjusted else None,
                volume=_required_integer_count(item.volume),
            )
            for session_date, item in sorted(unique.items(), reverse=True)
        ),
        observed_at=observed_at,
    )


def map_financial_period(dto: MassiveStatementDto) -> FinancialPeriod:
    kind = _period_kind(dto)
    return FinancialPeriod(
        kind=kind,
        fiscal_year=dto.fiscal_year,
        period_end=dto.period_end,
        filing_date=dto.filing_date,
        reported_currency=USD,
    )


def _period_kind(dto: MassiveStatementDto) -> FinancialPeriodKind:
    timeframe = (dto.timeframe or "").casefold()
    if timeframe == "trailing_twelve_months":
        return FinancialPeriodKind.TTM
    if timeframe == "quarterly" and dto.fiscal_quarter is not None:
        return FinancialPeriodKind(f"Q{dto.fiscal_quarter}")
    return FinancialPeriodKind.FY


def _put_growth(
    target: dict[str, MetricObservation],
    name: str,
    statements: tuple[MassiveIncomeStatementDto, ...],
    field_name: str,
    observed_at: datetime,
) -> None:
    if len(statements) < 2:
        return
    current, previous = statements[:2]
    current_value = getattr(current, field_name)
    previous_value = getattr(previous, field_name)
    if current_value is None or previous_value in (None, 0):
        return
    _put(
        target,
        name,
        (current_value - previous_value) / abs(previous_value),
        datetime.combine(current.period_end, time.min, tzinfo=UTC),
        observed_at,
        financial_period=map_financial_period(current),
    )


def _put(
    target: dict[str, MetricObservation],
    name: str,
    value: Decimal | int | None,
    as_of: datetime,
    observed_at: datetime,
    *,
    currency: str | None = None,
    financial_period: FinancialPeriod | None = None,
) -> None:
    if value is None:
        return
    target[name] = MetricObservation(
        metric_name=name,
        value=value,
        source_provider=PROVIDER_ID,
        as_of=as_of,
        observed_at=observed_at,
        freshness_status=FreshnessStatus.AVAILABLE,
        currency=currency,
        financial_period=financial_period,
    )


def _put_positive(
    target: dict[str, MetricObservation],
    name: str,
    value: Decimal | None,
    as_of: datetime,
    observed_at: datetime,
    *,
    financial_period: FinancialPeriod,
) -> None:
    if value is not None and value <= 0:
        target[name] = _missing(
            name,
            observed_at,
            MissingDataReason.NOT_APPLICABLE,
            financial_period=financial_period,
        )
        return
    _put(
        target,
        name,
        value,
        as_of,
        observed_at,
        financial_period=financial_period,
    )


def _missing(
    name: str,
    observed_at: datetime,
    reason: MissingDataReason = MissingDataReason.NOT_PROVIDED,
    *,
    financial_period: FinancialPeriod | None = None,
) -> MetricObservation:
    return MetricObservation(
        metric_name=name,
        value=None,
        source_provider=PROVIDER_ID,
        as_of=None,
        observed_at=observed_at,
        freshness_status=FreshnessStatus.MISSING,
        missing_reason=reason,
        financial_period=financial_period,
    )


def _security_type(value: str | None) -> SecurityType:
    normalized = (value or "").upper()
    if normalized == "CS":
        return SecurityType.COMMON_STOCK
    if normalized.startswith("ADR"):
        return SecurityType.ADR
    if normalized == "REIT":
        return SecurityType.REIT
    if normalized in {"ETF", "ETV", "ETN"}:
        return SecurityType.ETF
    if normalized in {"PFD", "PREFERRED"}:
        return SecurityType.PREFERRED_STOCK
    return SecurityType.OTHER


def _snapshot_timestamp(snapshot: MassiveSnapshotDto | None, fallback: datetime) -> datetime:
    if snapshot is None or snapshot.updated is None:
        return fallback
    return _timestamp(snapshot.updated)


def _timestamp(value: int) -> datetime:
    divisor = 1_000_000_000 if value >= 10**17 else 1_000 if value >= 10**12 else 1
    return datetime.fromtimestamp(value / divisor, tz=UTC)


def _integer_count(value: Decimal | None) -> int | None:
    if value is None:
        return None
    if value < 0 or value != value.to_integral_value():
        raise ValueError("Massive volume must be a non-negative whole-share count")
    return int(value)


def _required_integer_count(value: Decimal) -> int:
    normalized = _integer_count(value)
    if normalized is None:
        raise ValueError("Massive volume was unavailable")
    return normalized


def _safe_divide(
    numerator: Decimal | None,
    denominator: Decimal | None,
) -> Decimal | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator
