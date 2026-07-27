"""Pure translation from FMP DTOs into canonical domain models."""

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
from stock_screener.providers.fmp.models import (
    FmpCashFlowStatementDto,
    FmpHistoricalBarDto,
    FmpIncomeStatementDto,
    FmpKeyMetricsTtmDto,
    FmpListedStockDto,
    FmpProfileDto,
    FmpQuoteDto,
    FmpRatiosTtmDto,
    FmpStatementDto,
)

PROVIDER_ID = "fmp"
MARKET_METRICS = frozenset(MarketSnapshot.model_fields)
FUNDAMENTAL_METRICS = frozenset(FundamentalMetrics.model_fields)
TECHNICAL_METRICS = frozenset(TechnicalMetrics.model_fields)


def normalize_currency(value: str | None) -> str | None:
    """Keep only ISO-style three-letter codes; do not guess pence/cents conversions."""

    if value is None:
        return None
    if value in {"GBp", "ZAc", "ILA"}:
        return None
    normalized = value.strip().upper()
    return normalized if len(normalized) == 3 and normalized.isalpha() else None


def map_listed_stock(dto: FmpListedStockDto) -> SecurityIdentity:
    exchange = _required_exchange(dto.exchange)
    return SecurityIdentity(
        instrument_id=f"{PROVIDER_ID}:{dto.symbol.upper()}:{exchange}",
        symbol=dto.symbol,
        exchange=exchange,
        security_type=_security_type_text(dto.security_type),
        name=dto.name,
    )


def map_record(
    *,
    symbol: str,
    observed_at: datetime,
    required_metrics: frozenset[str],
    profile: FmpProfileDto | None,
    quote: FmpQuoteDto | None,
    ratios: FmpRatiosTtmDto | None,
    key_metrics: FmpKeyMetricsTtmDto | None,
    income: tuple[FmpIncomeStatementDto, ...],
    cash_flow: tuple[FmpCashFlowStatementDto, ...],
) -> StockRecord:
    """Build one canonical record, retaining explicit missing observations."""

    exchange = _required_exchange(
        profile.exchange if profile is not None else quote.exchange if quote is not None else None
    )
    identity = SecurityIdentity(
        instrument_id=f"{PROVIDER_ID}:{symbol}:{exchange}",
        symbol=symbol,
        exchange=exchange,
        sector=profile.sector if profile is not None else None,
        industry=profile.industry if profile is not None else None,
        security_type=_profile_security_type(profile),
        country=_country(profile.country if profile is not None else None),
        name=(
            profile.company_name
            if profile is not None and profile.company_name
            else quote.name
            if quote is not None
            else None
        ),
    )
    quote_as_of = _quote_timestamp(quote, observed_at)
    source_currency = profile.currency if profile is not None else None
    currency = normalize_currency(source_currency)
    monetary_values_valid = source_currency is None or currency is not None
    market: dict[str, MetricObservation] = {}
    fundamentals: dict[str, MetricObservation] = {}
    technical: dict[str, MetricObservation] = {}
    ttm_period = FinancialPeriod(kind=FinancialPeriodKind.TTM)

    price = quote.price if quote is not None else profile.price if profile is not None else None
    market_cap = (
        quote.market_cap
        if quote is not None and quote.market_cap is not None
        else profile.market_cap
        if profile is not None
        else None
    )
    volume = quote.volume if quote is not None else None
    average_volume = (
        quote.average_volume
        if quote is not None and quote.average_volume is not None
        else profile.average_volume
        if profile is not None
        else None
    )
    average_volume_as_of = (
        quote_as_of if quote is not None and quote.average_volume is not None else observed_at
    )
    _put(
        market,
        "price",
        price if monetary_values_valid else None,
        quote_as_of,
        observed_at,
        currency=currency,
    )
    _put(
        market,
        "market_cap",
        market_cap if monetary_values_valid else None,
        quote_as_of,
        observed_at,
        currency=currency,
    )
    _put(market, "volume", volume, quote_as_of, observed_at)
    _put(market, "average_volume", average_volume, average_volume_as_of, observed_at)
    _put(
        market,
        "relative_volume",
        (
            _safe_divide(Decimal(volume), Decimal(average_volume))
            if volume is not None and average_volume is not None and average_volume != 0
            else None
        ),
        quote_as_of,
        observed_at,
    )
    _put(
        market,
        "dollar_volume",
        (
            Decimal(volume) * price
            if monetary_values_valid and volume is not None and price is not None
            else None
        ),
        quote_as_of,
        observed_at,
        currency=currency,
    )
    _put(
        market,
        "daily_change_pct",
        quote.change_percentage / Decimal("100")
        if quote is not None and quote.change_percentage is not None
        else None,
        quote_as_of,
        observed_at,
    )
    _put(
        market,
        "distance_from_52w_high_pct",
        _distance(price, quote.year_high if quote is not None else None),
        quote_as_of,
        observed_at,
    )
    _put(
        market,
        "distance_from_52w_low_pct",
        _distance(price, quote.year_low if quote is not None else None),
        quote_as_of,
        observed_at,
    )
    _put(
        technical,
        "sma50",
        quote.average_50 if monetary_values_valid and quote is not None else None,
        quote_as_of,
        observed_at,
        currency=currency,
    )
    _put(
        technical,
        "sma200",
        quote.average_200 if monetary_values_valid and quote is not None else None,
        quote_as_of,
        observed_at,
        currency=currency,
    )

    if ratios is not None:
        _put_positive(
            fundamentals,
            "trailing_pe",
            ratios.trailing_pe,
            observed_at,
            financial_period=ttm_period,
        )
        _put_positive(
            fundamentals,
            "price_to_book",
            ratios.price_to_book,
            observed_at,
            financial_period=ttm_period,
        )
        _put_positive(
            fundamentals,
            "price_to_sales",
            ratios.price_to_sales,
            observed_at,
            financial_period=ttm_period,
        )
        _put_ttm(fundamentals, "gross_margin", ratios.gross_margin, observed_at, ttm_period)
        _put_ttm(fundamentals, "operating_margin", ratios.operating_margin, observed_at, ttm_period)
        _put_ttm(fundamentals, "net_margin", ratios.net_margin, observed_at, ttm_period)
        _put_ttm(fundamentals, "current_ratio", ratios.current_ratio, observed_at, ttm_period)
        _put_ttm(fundamentals, "debt_to_equity", ratios.debt_to_equity, observed_at, ttm_period)
        _put(
            fundamentals,
            "interest_coverage",
            ratios.interest_coverage,
            observed_at,
            observed_at,
            financial_period=ttm_period,
        )
        if ratios.price_to_fcf is not None and ratios.price_to_fcf != 0:
            _put(
                fundamentals,
                "free_cash_flow_yield",
                Decimal(1) / ratios.price_to_fcf,
                observed_at,
                observed_at,
                financial_period=ttm_period,
            )
    if key_metrics is not None:
        _put_positive(
            fundamentals,
            "ev_to_ebitda",
            key_metrics.ev_to_ebitda,
            observed_at,
            financial_period=ttm_period,
        )
        _put_ttm(fundamentals, "roe", key_metrics.roe, observed_at, ttm_period)
        _put_ttm(fundamentals, "roa", key_metrics.roa, observed_at, ttm_period)
        _put_ttm(fundamentals, "roic", key_metrics.roic, observed_at, ttm_period)
        if key_metrics.free_cash_flow_yield is not None:
            _put(
                fundamentals,
                "free_cash_flow_yield",
                key_metrics.free_cash_flow_yield,
                observed_at,
                observed_at,
                financial_period=ttm_period,
            )

    latest_income = income[0] if income else None
    latest_cash = cash_flow[0] if cash_flow else None
    if latest_income is not None:
        period = map_financial_period(latest_income)
        period_as_of = datetime.combine(latest_income.date, time.min, tzinfo=UTC)
        _put_growth(fundamentals, "revenue_growth_yoy", income, "revenue", observed_at)
        _put_growth(fundamentals, "eps_growth_yoy", income, "eps", observed_at)
        for name, value in (
            ("gross_margin", _safe_divide(latest_income.gross_profit, latest_income.revenue)),
            (
                "operating_margin",
                _safe_divide(latest_income.operating_income, latest_income.revenue),
            ),
            ("net_margin", _safe_divide(latest_income.net_income, latest_income.revenue)),
        ):
            if name not in fundamentals and value is not None:
                _put(
                    fundamentals,
                    name,
                    value,
                    period_as_of,
                    observed_at,
                    financial_period=period,
                )
    if latest_cash is not None:
        period = map_financial_period(latest_cash)
        cash_currency = normalize_currency(latest_cash.reported_currency)
        if latest_cash.reported_currency is not None and cash_currency is None:
            fundamentals["free_cash_flow"] = _missing(
                "free_cash_flow", observed_at, MissingDataReason.INVALID_SOURCE_VALUE
            )
        else:
            _put(
                fundamentals,
                "free_cash_flow",
                latest_cash.free_cash_flow,
                datetime.combine(latest_cash.date, time.min, tzinfo=UTC),
                observed_at,
                currency=cash_currency,
                financial_period=period,
            )

    if source_currency is not None and currency is None:
        for metric_name in required_metrics & {
            "price",
            "market_cap",
            "dollar_volume",
            "sma50",
            "sma200",
        }:
            target = technical if metric_name.startswith("sma") else market
            target[metric_name] = _missing(
                metric_name,
                observed_at,
                MissingDataReason.INVALID_SOURCE_VALUE,
                source_currency_text=source_currency,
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
    dto: FmpStatementDto,
    statement_type: FinancialStatementType,
    observed_at: datetime,
) -> FinancialStatementSnapshot:
    names = {
        FinancialStatementType.INCOME: (
            "revenue",
            "gross_profit",
            "operating_income",
            "net_income",
            "eps",
        ),
        FinancialStatementType.BALANCE_SHEET: (
            "total_assets",
            "total_liabilities",
            "total_debt",
            "total_stockholders_equity",
            "cash_and_cash_equivalents",
        ),
        FinancialStatementType.CASH_FLOW: (
            "operating_cash_flow",
            "capital_expenditure",
            "free_cash_flow",
        ),
    }[statement_type]
    return FinancialStatementSnapshot(
        provider_id=PROVIDER_ID,
        symbol=dto.symbol.upper(),
        statement_type=statement_type,
        financial_period=map_financial_period(dto),
        line_items=tuple(
            FinancialLineItem(item_name=name, value=getattr(dto, name)) for name in names
        ),
        observed_at=observed_at,
    )


def map_history(
    symbol: str,
    bars: tuple[FmpHistoricalBarDto, ...],
    observed_at: datetime,
    currency: str | None,
) -> HistoricalPriceSeries:
    unique = {bar.date: bar for bar in bars}
    normalized_currency = normalize_currency(currency)
    return HistoricalPriceSeries(
        provider_id=PROVIDER_ID,
        symbol=symbol,
        currency=normalized_currency,
        source_currency_text=(
            currency if currency is not None and normalized_currency is None else None
        ),
        adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
        bars=tuple(
            HistoricalPriceBar(
                session_date=bar.date,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                adjusted_close=bar.adjusted_close,
                volume=bar.volume,
            )
            for bar in sorted(unique.values(), key=lambda item: item.date, reverse=True)
        ),
        observed_at=observed_at,
    )


def map_financial_period(dto: FmpStatementDto) -> FinancialPeriod:
    accepted_at: datetime | None = None
    source_timestamp_text: str | None = None
    if dto.accepted_date:
        parsed = _aware_datetime(dto.accepted_date)
        if parsed is None:
            source_timestamp_text = dto.accepted_date
        else:
            accepted_at = parsed
    currency = normalize_currency(dto.reported_currency)
    return FinancialPeriod(
        kind=_period_kind(dto.period),
        fiscal_year=dto.fiscal_year,
        period_end=dto.date,
        filing_date=dto.filing_date,
        accepted_at=accepted_at,
        source_timestamp_text=source_timestamp_text,
        reported_currency=currency,
        source_currency_text=(
            dto.reported_currency
            if dto.reported_currency is not None and currency is None
            else None
        ),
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
    observed_at: datetime,
    *,
    financial_period: FinancialPeriod | None = None,
) -> None:
    if value is not None and value <= 0:
        target[name] = _missing(
            name,
            observed_at,
            MissingDataReason.NOT_APPLICABLE,
            financial_period=financial_period,
        )
    else:
        _put(
            target,
            name,
            value,
            observed_at,
            observed_at,
            financial_period=financial_period,
        )


def _put_ttm(
    target: dict[str, MetricObservation],
    name: str,
    value: Decimal | None,
    observed_at: datetime,
    financial_period: FinancialPeriod,
) -> None:
    _put(
        target,
        name,
        value,
        observed_at,
        observed_at,
        financial_period=financial_period,
    )


def _put_growth(
    target: dict[str, MetricObservation],
    name: str,
    statements: tuple[FmpIncomeStatementDto, ...],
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
        datetime.combine(current.date, time.min, tzinfo=UTC),
        observed_at,
        financial_period=map_financial_period(current),
    )


def _missing(
    name: str,
    observed_at: datetime,
    reason: MissingDataReason = MissingDataReason.NOT_PROVIDED,
    *,
    financial_period: FinancialPeriod | None = None,
    source_currency_text: str | None = None,
) -> MetricObservation:
    return MetricObservation(
        metric_name=name,
        value=None,
        source_provider=PROVIDER_ID,
        as_of=None,
        observed_at=observed_at,
        freshness_status=FreshnessStatus.MISSING,
        missing_reason=reason,
        source_currency_text=source_currency_text,
        financial_period=financial_period,
    )


def _distance(price: Decimal | None, boundary: Decimal | None) -> Decimal | None:
    quotient = _safe_divide(price, boundary)
    return quotient - Decimal(1) if quotient is not None else None


def _safe_divide(
    numerator: Decimal | None,
    denominator: Decimal | None,
) -> Decimal | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _required_exchange(value: str | None) -> str:
    if value is None or not value.strip():
        raise ValueError("FMP response omitted the required exchange")
    return value.strip().upper()


def _country(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().upper()
    return normalized if len(normalized) == 2 and normalized.isalpha() else None


def _profile_security_type(profile: FmpProfileDto | None) -> SecurityType:
    if profile is None:
        return SecurityType.OTHER
    if profile.is_etf or profile.is_fund:
        return SecurityType.ETF
    if profile.is_adr:
        return SecurityType.ADR
    return SecurityType.COMMON_STOCK


def _security_type_text(value: str | None) -> SecurityType:
    normalized = value.casefold() if value is not None else ""
    if "etf" in normalized or "fund" in normalized:
        return SecurityType.ETF
    if "adr" in normalized:
        return SecurityType.ADR
    if "preferred" in normalized:
        return SecurityType.PREFERRED_STOCK
    if "stock" in normalized:
        return SecurityType.COMMON_STOCK
    return SecurityType.OTHER


def _period_kind(value: str) -> FinancialPeriodKind:
    normalized = value.upper()
    aliases = {"ANNUAL": "FY"}
    return FinancialPeriodKind(aliases.get(normalized, normalized))


def _quote_timestamp(quote: FmpQuoteDto | None, fallback: datetime) -> datetime:
    if quote is None or quote.timestamp is None:
        return fallback
    return datetime.fromtimestamp(quote.timestamp, tz=UTC)


def _aware_datetime(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None
