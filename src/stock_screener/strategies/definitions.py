"""Approved strategy definitions with Phase 7 score metadata."""

from __future__ import annotations

from decimal import Decimal

from stock_screener.domain.filters import FilterOperator as Op
from stock_screener.domain.providers import ProviderFeature as Feature
from stock_screener.domain.strategies import (
    ScoreFactor,
    ScoreTransform,
    ScoringConfiguration,
    SortDirection,
    StrategyDefinition,
    StrategyFilter,
    StrategySort,
    StrategyWarningRule,
)
from stock_screener.domain.warnings import RiskSeverity

VERSION = "1.0.0"


def _f(metric: str, operator: Op, *values: Decimal | int | str | bool) -> StrategyFilter:
    return StrategyFilter(metric_name=metric, operator=operator, operands=values)


def _score(
    code: str,
    metric: str,
    weight: str,
    low: str,
    high: str,
    explanation: str,
    *,
    lower_is_better: bool = False,
) -> ScoreFactor:
    return ScoreFactor(
        code=code,
        metric_name=metric,
        weight=Decimal(weight),
        transform=(
            ScoreTransform.LINEAR_LOWER if lower_is_better else ScoreTransform.LINEAR_HIGHER
        ),
        minimum=Decimal(low),
        maximum=Decimal(high),
        explanation=explanation,
    )


def _spread(code: str, benchmark: str, weight: str, high: str) -> ScoreFactor:
    return ScoreFactor(
        code=code,
        metric_name="price",
        comparison_metric=benchmark,
        weight=Decimal(weight),
        transform=ScoreTransform.RELATIVE_SPREAD,
        minimum=Decimal("0"),
        maximum=Decimal(high),
        explanation=f"Price alignment above {benchmark.upper()}.",
    )


def _warning(
    code: str,
    severity: RiskSeverity,
    message: str,
    metric: str,
    operator: Op,
    value: Decimal,
) -> StrategyWarningRule:
    return StrategyWarningRule(
        code=code,
        severity=severity,
        message=message,
        metric_name=metric,
        operator=operator,
        operands=(value,),
    )


SCORE_DESC = (
    StrategySort(field="score", direction=SortDirection.DESCENDING),
    StrategySort(field="score_coverage", direction=SortDirection.DESCENDING),
    StrategySort(field="symbol", direction=SortDirection.ASCENDING),
)
SYMBOL_ASC = (StrategySort(field="symbol", direction=SortDirection.ASCENDING),)

RAPID_MOVERS = StrategyDefinition(
    strategy_id="rapid-movers",
    version=VERSION,
    display_name="Rapid Movers",
    aliases=("rapid", "movers"),
    description="Large positive daily moves confirmed by unusual, tradeable volume.",
    default_filters=(
        _f("price", Op.GREATER_THAN_OR_EQUAL, Decimal("1")),
        _f("daily_change_pct", Op.GREATER_THAN_OR_EQUAL, Decimal("0.05")),
        _f("volume", Op.GREATER_THAN_OR_EQUAL, 500_000),
        _f("relative_volume", Op.GREATER_THAN_OR_EQUAL, Decimal("1.5")),
        _f("dollar_volume", Op.GREATER_THAN_OR_EQUAL, Decimal("5000000")),
    ),
    required_capabilities=frozenset(
        {Feature.SECURITY_UNIVERSE, Feature.QUOTE_DATA, Feature.COMPANY_PROFILES}
    ),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "daily_change_pct",
        "relative_volume",
        "volume",
        "dollar_volume",
    ),
    scoring=ScoringConfiguration(
        score_name="Momentum Score",
        score_version="1.0.0",
        factors=(
            _score("DAILY_MOVE", "daily_change_pct", "0.35", "0.05", "0.30", "Daily gain."),
            _score("RELATIVE_VOLUME", "relative_volume", "0.25", "1.5", "8", "Relative volume."),
            _score("ABSOLUTE_VOLUME", "volume", "0.15", "500000", "10000000", "Share volume."),
            _score(
                "DOLLAR_VOLUME",
                "dollar_volume",
                "0.25",
                "5000000",
                "150000000",
                "Dollar liquidity.",
            ),
        ),
        minimum_coverage=Decimal("1"),
    ),
    warning_rules=(
        _warning(
            "LOW_PRICE",
            RiskSeverity.CAUTION,
            "Low-priced securities can have elevated volatility and execution risk.",
            "price",
            Op.LESS_THAN,
            Decimal("5"),
        ),
        _warning(
            "EXTREME_DAILY_MOVE",
            RiskSeverity.HIGH,
            "The daily move is extreme and may reverse quickly.",
            "daily_change_pct",
            Op.GREATER_THAN_OR_EQUAL,
            Decimal("0.20"),
        ),
    ),
)

VOLUME_BREAKOUT = StrategyDefinition(
    strategy_id="volume-breakout",
    version=VERSION,
    display_name="Volume Breakout",
    aliases=("volume",),
    description="Exceptional share and dollar volume with positive price confirmation.",
    default_filters=(
        _f("relative_volume", Op.GREATER_THAN_OR_EQUAL, Decimal("2")),
        _f("volume", Op.GREATER_THAN_OR_EQUAL, 750_000),
        _f("dollar_volume", Op.GREATER_THAN_OR_EQUAL, Decimal("10000000")),
        _f("daily_change_pct", Op.GREATER_THAN, Decimal("0")),
    ),
    required_capabilities=frozenset(
        {Feature.SECURITY_UNIVERSE, Feature.QUOTE_DATA, Feature.COMPANY_PROFILES}
    ),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "relative_volume",
        "volume",
        "dollar_volume",
        "daily_change_pct",
    ),
    scoring=ScoringConfiguration(
        score_name="Volume Score",
        score_version="1.0.0",
        factors=(
            _score("RELATIVE_VOLUME", "relative_volume", "0.40", "2", "8", "Relative volume."),
            _score("ABSOLUTE_VOLUME", "volume", "0.20", "750000", "10000000", "Share volume."),
            _score(
                "DOLLAR_VOLUME",
                "dollar_volume",
                "0.25",
                "10000000",
                "150000000",
                "Dollar liquidity.",
            ),
            _score(
                "PRICE_CONFIRMATION",
                "daily_change_pct",
                "0.15",
                "0",
                "0.15",
                "Positive price confirmation.",
            ),
        ),
        minimum_coverage=Decimal("1"),
    ),
    warning_rules=(
        _warning(
            "EXTREME_DAILY_MOVE",
            RiskSeverity.HIGH,
            "The accompanying price move is extreme and may reverse quickly.",
            "daily_change_pct",
            Op.GREATER_THAN_OR_EQUAL,
            Decimal("0.20"),
        ),
    ),
)

TECHNICAL_BREAKOUT = StrategyDefinition(
    strategy_id="technical-breakout",
    version=VERSION,
    display_name="Technical Breakout",
    aliases=("breakout", "technical"),
    description=(
        "A 20-session price breakout with volume and RSI confirmation; alignment above "
        "SMA20, SMA50, and SMA200 increases the score."
    ),
    default_filters=(
        _f("high_20d_breakout", Op.EQUAL, True),
        _f("relative_volume", Op.GREATER_THAN_OR_EQUAL, Decimal("1.2")),
        _f("rsi14", Op.BETWEEN, Decimal("50"), Decimal("75")),
    ),
    required_capabilities=frozenset(
        {
            Feature.SECURITY_UNIVERSE,
            Feature.QUOTE_DATA,
            Feature.HISTORICAL_PRICES,
            Feature.TECHNICAL_INPUT_DATA,
        }
    ),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "sma20",
        "sma50",
        "sma200",
        "relative_volume",
        "rsi14",
        "high_20d_breakout",
    ),
    scoring=ScoringConfiguration(
        score_name="Breakout Score",
        score_version="1.0.0",
        factors=(
            _spread("ABOVE_SMA20", "sma20", "0.20", "0.15"),
            _spread("ABOVE_SMA50", "sma50", "0.20", "0.25"),
            _spread("ABOVE_SMA200", "sma200", "0.20", "0.50"),
            ScoreFactor(
                code="BREAKOUT_20D",
                metric_name="high_20d_breakout",
                weight=Decimal("0.20"),
                transform=ScoreTransform.BOOLEAN_TRUE,
                explanation="20-session high breakout confirmation.",
            ),
            _score(
                "RELATIVE_VOLUME",
                "relative_volume",
                "0.10",
                "1.2",
                "5",
                "Relative-volume confirmation.",
            ),
            _score("RSI_CONFIRMATION", "rsi14", "0.10", "50", "70", "RSI momentum confirmation."),
        ),
        minimum_coverage=Decimal("0.80"),
    ),
    warning_rules=(
        _warning(
            "RSI_OVERHEATED",
            RiskSeverity.CAUTION,
            "RSI is elevated and the breakout may be extended.",
            "rsi14",
            Op.GREATER_THAN_OR_EQUAL,
            Decimal("70"),
        ),
    ),
)

UNDERVALUED = StrategyDefinition(
    strategy_id="undervalued",
    version=VERSION,
    display_name="Undervalued",
    aliases=("value", "valuation"),
    description=(
        "Positive valuation multiples, cash-flow yield, profitability, and controlled debt."
    ),
    default_filters=(
        _f("trailing_pe", Op.BETWEEN, Decimal("0.01"), Decimal("15")),
        _f("price_to_book", Op.LESS_THAN_OR_EQUAL, Decimal("3")),
        _f("ev_to_ebitda", Op.LESS_THAN_OR_EQUAL, Decimal("12")),
        _f("free_cash_flow_yield", Op.GREATER_THAN_OR_EQUAL, Decimal("0.03")),
        _f("roe", Op.GREATER_THAN_OR_EQUAL, Decimal("0.10")),
        _f("debt_to_equity", Op.LESS_THAN_OR_EQUAL, Decimal("1.5")),
    ),
    required_capabilities=frozenset({Feature.SECURITY_UNIVERSE, Feature.FUNDAMENTAL_RATIOS}),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "trailing_pe",
        "price_to_book",
        "ev_to_ebitda",
        "free_cash_flow_yield",
        "roe",
        "debt_to_equity",
    ),
    scoring=ScoringConfiguration(
        score_name="Value Score",
        score_version="1.0.0",
        factors=(
            _score(
                "TRAILING_PE",
                "trailing_pe",
                "0.25",
                "5",
                "15",
                "Lower positive P/E.",
                lower_is_better=True,
            ),
            _score(
                "PRICE_TO_BOOK",
                "price_to_book",
                "0.15",
                "0.5",
                "3",
                "Lower price-to-book.",
                lower_is_better=True,
            ),
            _score(
                "EV_TO_EBITDA",
                "ev_to_ebitda",
                "0.20",
                "4",
                "12",
                "Lower EV/EBITDA.",
                lower_is_better=True,
            ),
            _score(
                "FCF_YIELD", "free_cash_flow_yield", "0.20", "0.03", "0.12", "Free-cash-flow yield."
            ),
            _score("ROE", "roe", "0.10", "0.10", "0.30", "Return on equity."),
            _score(
                "DEBT_CONTROL",
                "debt_to_equity",
                "0.10",
                "0",
                "1.5",
                "Lower debt-to-equity.",
                lower_is_better=True,
            ),
        ),
        minimum_coverage=Decimal("1"),
    ),
    warning_rules=(
        _warning(
            "LEVERAGE_CAUTION",
            RiskSeverity.CAUTION,
            "Debt-to-equity is near the strategy ceiling.",
            "debt_to_equity",
            Op.GREATER_THAN,
            Decimal("1"),
        ),
    ),
)

GROWTH = StrategyDefinition(
    strategy_id="growth",
    version=VERSION,
    display_name="Growth",
    aliases=("grow",),
    description="Strong year-over-year sales and EPS growth with margins and positive cash flow.",
    default_filters=(
        _f("revenue_growth_yoy", Op.GREATER_THAN_OR_EQUAL, Decimal("0.15")),
        _f("eps_growth_yoy", Op.GREATER_THAN_OR_EQUAL, Decimal("0.15")),
        _f("operating_margin", Op.GREATER_THAN_OR_EQUAL, Decimal("0.10")),
        _f("free_cash_flow", Op.GREATER_THAN, Decimal("0")),
    ),
    required_capabilities=frozenset(
        {Feature.SECURITY_UNIVERSE, Feature.FUNDAMENTAL_RATIOS, Feature.FINANCIAL_STATEMENTS}
    ),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "revenue_growth_yoy",
        "eps_growth_yoy",
        "operating_margin",
        "free_cash_flow",
    ),
    scoring=ScoringConfiguration(
        score_name="Growth Score",
        score_version="1.0.0",
        factors=(
            _score(
                "REVENUE_GROWTH", "revenue_growth_yoy", "0.30", "0.15", "0.60", "Revenue growth."
            ),
            _score("EPS_GROWTH", "eps_growth_yoy", "0.30", "0.15", "0.75", "EPS growth."),
            _score(
                "OPERATING_MARGIN", "operating_margin", "0.20", "0.10", "0.35", "Operating margin."
            ),
            _score(
                "FREE_CASH_FLOW",
                "free_cash_flow",
                "0.20",
                "0",
                "100000000",
                "Positive free cash flow.",
            ),
        ),
        minimum_coverage=Decimal("1"),
    ),
    warning_rules=(
        _warning(
            "EXTREME_EPS_GROWTH",
            RiskSeverity.CAUTION,
            "Very high EPS growth may reflect a low or unusual comparison base.",
            "eps_growth_yoy",
            Op.GREATER_THAN_OR_EQUAL,
            Decimal("0.75"),
        ),
    ),
)

QUALITY = StrategyDefinition(
    strategy_id="quality",
    version=VERSION,
    display_name="Quality",
    aliases=("quality-compounders",),
    description=(
        "Broad profitability, durable margins, positive cash flow, and controlled leverage."
    ),
    default_filters=(
        _f("roe", Op.GREATER_THAN_OR_EQUAL, Decimal("0.15")),
        _f("roa", Op.GREATER_THAN_OR_EQUAL, Decimal("0.07")),
        _f("roic", Op.GREATER_THAN_OR_EQUAL, Decimal("0.10")),
        _f("operating_margin", Op.GREATER_THAN_OR_EQUAL, Decimal("0.12")),
        _f("free_cash_flow", Op.GREATER_THAN, Decimal("0")),
        _f("debt_to_equity", Op.LESS_THAN_OR_EQUAL, Decimal("1")),
    ),
    required_capabilities=frozenset(
        {Feature.SECURITY_UNIVERSE, Feature.FUNDAMENTAL_RATIOS, Feature.FINANCIAL_STATEMENTS}
    ),
    default_sort=SCORE_DESC,
    default_result_columns=(
        "symbol",
        "price",
        "roe",
        "roa",
        "roic",
        "operating_margin",
        "free_cash_flow",
        "debt_to_equity",
    ),
    scoring=ScoringConfiguration(
        score_name="Quality Score",
        score_version="1.0.0",
        factors=(
            _score("ROE", "roe", "0.20", "0.15", "0.35", "Return on equity."),
            _score("ROA", "roa", "0.15", "0.07", "0.20", "Return on assets."),
            _score("ROIC", "roic", "0.20", "0.10", "0.30", "Return on invested capital."),
            _score(
                "OPERATING_MARGIN", "operating_margin", "0.20", "0.12", "0.35", "Operating margin."
            ),
            _score(
                "FREE_CASH_FLOW",
                "free_cash_flow",
                "0.15",
                "0",
                "100000000",
                "Positive free cash flow.",
            ),
            _score(
                "DEBT_CONTROL",
                "debt_to_equity",
                "0.10",
                "0",
                "1",
                "Lower debt-to-equity.",
                lower_is_better=True,
            ),
        ),
        minimum_coverage=Decimal("1"),
    ),
    warning_rules=(
        _warning(
            "LEVERAGE_CAUTION",
            RiskSeverity.CAUTION,
            "Debt-to-equity is near the quality strategy ceiling.",
            "debt_to_equity",
            Op.GREATER_THAN,
            Decimal("0.8"),
        ),
    ),
)

CUSTOM = StrategyDefinition(
    strategy_id="custom",
    version=VERSION,
    display_name="Custom Screener",
    aliases=("custom-screener",),
    description="Use only the current user-defined filters; no score is calculated.",
    required_capabilities=frozenset({Feature.SECURITY_UNIVERSE}),
    default_sort=SYMBOL_ASC,
    default_result_columns=("symbol", "exchange", "price"),
    scoring=ScoringConfiguration(),
)

MVP_STRATEGIES: tuple[StrategyDefinition, ...] = (
    RAPID_MOVERS,
    VOLUME_BREAKOUT,
    TECHNICAL_BREAKOUT,
    UNDERVALUED,
    GROWTH,
    QUALITY,
    CUSTOM,
)
