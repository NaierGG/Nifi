"""Single authoritative registry of Phase 3 filterable metrics."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal
from difflib import get_close_matches
from enum import StrEnum
from types import MappingProxyType
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from stock_screener.domain.errors import FieldQueryError, UnknownMetricError
from stock_screener.domain.filters import (
    FilterOperator,
    MetricDataType,
    MetricUnit,
    NullHandling,
)


class MetricCategory(StrEnum):
    """User-visible metric groups."""

    IDENTITY = "identity"
    PRICE_LIQUIDITY = "price_liquidity"
    VALUATION = "valuation"
    PROFITABILITY_GROWTH = "profitability_growth"
    FINANCIAL_STABILITY = "financial_stability"
    TECHNICAL = "technical"


class NumericRange(BaseModel):
    """Valid or recommended bounds for canonical numeric values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    minimum: Decimal | None = None
    maximum: Decimal | None = None
    minimum_inclusive: bool = True
    maximum_inclusive: bool = True

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.minimum is None and self.maximum is None:
            raise ValueError("a numeric range needs at least one bound")
        if self.minimum is not None and not self.minimum.is_finite():
            raise ValueError("range minimum must be finite")
        if self.maximum is not None and not self.maximum.is_finite():
            raise ValueError("range maximum must be finite")
        if self.minimum is not None and self.maximum is not None and self.minimum >= self.maximum:
            raise ValueError("range minimum must be less than maximum")
        return self

    def contains(self, value: Decimal) -> bool:
        """Return whether a finite value is inside both configured bounds."""

        if not value.is_finite():
            return False
        if self.minimum is not None and (
            value < self.minimum or (value == self.minimum and not self.minimum_inclusive)
        ):
            return False
        return not (
            self.maximum is not None
            and (value > self.maximum or (value == self.maximum and not self.maximum_inclusive))
        )

    def describe(self) -> str:
        """Return concise invariant range notation."""

        left = "[" if self.minimum_inclusive else "("
        right = "]" if self.maximum_inclusive else ")"
        minimum = str(self.minimum) if self.minimum is not None else "-inf"
        maximum = str(self.maximum) if self.maximum is not None else "+inf"
        return f"{left}{minimum}, {maximum}{right}"


class MetricDefinition(BaseModel):
    """Complete metadata and validation policy for one canonical field."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    canonical_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    aliases: tuple[str, ...] = ()
    display_name: str = Field(min_length=1, max_length=100)
    category: MetricCategory
    data_type: MetricDataType
    unit: MetricUnit
    allowed_operators: tuple[FilterOperator, ...]
    valid_range: NumericRange | None = None
    recommended_range: NumericRange | None = None
    range_guidance: str = Field(min_length=1, max_length=240)
    required_provider_capability: str = Field(min_length=1, max_length=120)
    null_handling: NullHandling = NullHandling.EXCLUDE

    @model_validator(mode="after")
    def validate_definition(self) -> Self:
        if not self.allowed_operators:
            raise ValueError("metric definitions need at least one operator")
        if self.data_type in {MetricDataType.TEXT, MetricDataType.BOOLEAN} and (
            self.valid_range is not None or self.recommended_range is not None
        ):
            raise ValueError("text and boolean fields cannot have numeric ranges")
        return self


NUMERIC_OPERATORS: tuple[FilterOperator, ...] = (
    FilterOperator.LESS_THAN,
    FilterOperator.LESS_THAN_OR_EQUAL,
    FilterOperator.GREATER_THAN,
    FilterOperator.GREATER_THAN_OR_EQUAL,
    FilterOperator.EQUAL,
    FilterOperator.NOT_EQUAL,
    FilterOperator.BETWEEN,
)
EQUALITY_OPERATORS: tuple[FilterOperator, ...] = (
    FilterOperator.EQUAL,
    FilterOperator.NOT_EQUAL,
)

POSITIVE = NumericRange(minimum=Decimal("0"), minimum_inclusive=False)
NONNEGATIVE = NumericRange(minimum=Decimal("0"))
RATIO_BROAD = NumericRange(minimum=Decimal("-10"), maximum=Decimal("10"))
RATIO_RECOMMENDED = NumericRange(minimum=Decimal("-2"), maximum=Decimal("2"))
MULTIPLE_BROAD = NumericRange(minimum=Decimal("0"), maximum=Decimal("10000"))
MULTIPLE_RECOMMENDED = NumericRange(minimum=Decimal("0"), maximum=Decimal("100"))


def _metric(
    canonical_name: str,
    display_name: str,
    category: MetricCategory,
    data_type: MetricDataType,
    unit: MetricUnit,
    capability: str,
    *,
    aliases: Sequence[str] = (),
    operators: tuple[FilterOperator, ...] = NUMERIC_OPERATORS,
    valid: NumericRange | None = None,
    recommended: NumericRange | None = None,
    guidance: str,
) -> MetricDefinition:
    return MetricDefinition(
        canonical_name=canonical_name,
        aliases=tuple(aliases),
        display_name=display_name,
        category=category,
        data_type=data_type,
        unit=unit,
        allowed_operators=operators,
        valid_range=valid,
        recommended_range=recommended,
        range_guidance=guidance,
        required_provider_capability=capability,
    )


def _text_metric(
    canonical_name: str,
    display_name: str,
    *,
    aliases: Sequence[str] = (),
    capability: str = "identity.basic",
) -> MetricDefinition:
    return _metric(
        canonical_name,
        display_name,
        MetricCategory.IDENTITY,
        MetricDataType.TEXT,
        MetricUnit.NONE,
        capability,
        aliases=aliases,
        operators=EQUALITY_OPERATORS,
        guidance="Provider-normalized categorical text; no numeric range.",
    )


MVP_METRICS: tuple[MetricDefinition, ...] = (
    _text_metric("symbol", "Symbol", aliases=("ticker",)),
    _text_metric("exchange", "Exchange", aliases=("exchange_mic", "venue")),
    _text_metric(
        "sector", "Sector", aliases=("gics_sector",), capability="identity.classification"
    ),
    _text_metric(
        "industry", "Industry", aliases=("gics_industry",), capability="identity.classification"
    ),
    _text_metric("security_type", "Security Type", aliases=("securitytype", "asset_type")),
    _text_metric("country", "Country", aliases=("country_code",)),
    _metric(
        "price",
        "Price",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY_PER_SHARE,
        "snapshot.quote",
        aliases=("last_price", "close"),
        valid=POSITIVE,
        recommended=NumericRange(minimum=Decimal("0.01"), maximum=Decimal("1000000")),
        guidance="Must be greater than zero; currency is supplied by the future observation.",
    ),
    _metric(
        "market_cap",
        "Market Capitalization",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY,
        "snapshot.market_cap",
        aliases=("marketcap", "mkt_cap", "capitalization"),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("100000"), maximum=Decimal("10000000000000")),
        guidance="Non-negative currency amount.",
    ),
    _metric(
        "volume",
        "Volume",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.INTEGER,
        MetricUnit.SHARES,
        "snapshot.volume",
        aliases=("daily_volume",),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("100000000000")),
        guidance="Non-negative whole share count.",
    ),
    _metric(
        "average_volume",
        "Average Volume",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.INTEGER,
        MetricUnit.SHARES,
        "history.daily.20",
        aliases=("avg_volume", "avg_volume_20d", "average_volume_20d"),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("100000000000")),
        guidance="Non-negative average whole-share volume over the provider period.",
    ),
    _metric(
        "relative_volume",
        "Relative Volume",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "derived.relative_volume",
        aliases=("relative_vol", "rel_volume", "relative_volume_20d"),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("100")),
        guidance="Non-negative current-to-average volume multiple.",
    ),
    _metric(
        "dollar_volume",
        "Dollar Volume",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY,
        "derived.dollar_volume",
        aliases=("turnover", "value_traded"),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("1000000000000")),
        guidance="Non-negative price-times-volume currency amount.",
    ),
    _metric(
        "daily_change_pct",
        "Daily Change",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "snapshot.previous_close",
        aliases=("change_pct", "price_change_1d"),
        valid=NumericRange(minimum=Decimal("-1"), maximum=Decimal("100")),
        recommended=NumericRange(minimum=Decimal("-0.5"), maximum=Decimal("0.5")),
        guidance="Canonical decimal ratio; -1 means -100%.",
    ),
    _metric(
        "distance_from_52w_high_pct",
        "Distance From 52-Week High",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "history.daily.252",
        aliases=("distance_from_high_52w", "distance_52w_high"),
        valid=NumericRange(minimum=Decimal("-1"), maximum=Decimal("0")),
        guidance="Canonical ratio from -1 to 0 inclusive.",
    ),
    _metric(
        "distance_from_52w_low_pct",
        "Distance From 52-Week Low",
        MetricCategory.PRICE_LIQUIDITY,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "history.daily.252",
        aliases=("distance_from_low_52w", "distance_52w_low"),
        valid=NumericRange(minimum=Decimal("0"), maximum=Decimal("100")),
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("10")),
        guidance="Canonical non-negative ratio relative to the 52-week low.",
    ),
    _metric(
        "trailing_pe",
        "Trailing P/E",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.valuation",
        aliases=("pe", "pe_ratio", "pe_ratio_ttm"),
        valid=POSITIVE,
        recommended=NumericRange(
            minimum=Decimal("0"), maximum=Decimal("200"), minimum_inclusive=False
        ),
        guidance="Must be positive; negative or undefined earnings produce missing data.",
    ),
    _metric(
        "forward_pe",
        "Forward P/E",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "estimates.forward_eps",
        aliases=("forward_pe_ratio",),
        valid=POSITIVE,
        recommended=NumericRange(
            minimum=Decimal("0"), maximum=Decimal("200"), minimum_inclusive=False
        ),
        guidance="Must be positive and based on provider estimates.",
    ),
    _metric(
        "price_to_book",
        "Price to Book",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.valuation",
        aliases=("pb", "pb_ratio"),
        valid=POSITIVE,
        recommended=MULTIPLE_RECOMMENDED,
        guidance="Must be positive; nonpositive book value is missing.",
    ),
    _metric(
        "price_to_sales",
        "Price to Sales",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.valuation",
        aliases=("ps", "ps_ratio", "ps_ratio_ttm"),
        valid=POSITIVE,
        recommended=MULTIPLE_RECOMMENDED,
        guidance="Must be positive.",
    ),
    _metric(
        "ev_to_ebitda",
        "EV to EBITDA",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.valuation",
        aliases=("ev_ebitda", "ev_ebitda_ttm"),
        valid=POSITIVE,
        recommended=MULTIPLE_RECOMMENDED,
        guidance="Must be positive; nonpositive EBITDA is missing.",
    ),
    _metric(
        "free_cash_flow_yield",
        "Free Cash Flow Yield",
        MetricCategory.VALUATION,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.cash_flow",
        aliases=("fcf_yield", "fcf_yield_ttm"),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio; may be negative.",
    ),
    _metric(
        "roe",
        "Return on Equity",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("roe_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio; 0.15 means 15%.",
    ),
    _metric(
        "roa",
        "Return on Assets",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("roa_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio.",
    ),
    _metric(
        "roic",
        "Return on Invested Capital",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("roic_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio.",
    ),
    _metric(
        "gross_margin",
        "Gross Margin",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("gross_margin_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio.",
    ),
    _metric(
        "operating_margin",
        "Operating Margin",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("operating_margin_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio.",
    ),
    _metric(
        "net_margin",
        "Net Margin",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.profitability",
        aliases=("net_margin_ttm",),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical decimal ratio.",
    ),
    _metric(
        "revenue_growth_yoy",
        "Revenue Growth YoY",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.growth",
        aliases=("revenue", "revenue_growth", "revenue_yoy"),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical year-over-year decimal ratio.",
    ),
    _metric(
        "eps_growth_yoy",
        "EPS Growth YoY",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "fundamentals.growth",
        aliases=("eps_growth", "eps_yoy"),
        valid=RATIO_BROAD,
        recommended=RATIO_RECOMMENDED,
        guidance="Canonical ratio; sign crossovers may be unavailable.",
    ),
    _metric(
        "free_cash_flow",
        "Free Cash Flow",
        MetricCategory.PROFITABILITY_GROWTH,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY,
        "fundamentals.cash_flow",
        aliases=("fcf", "free_cash_flow_ttm"),
        recommended=NumericRange(
            minimum=Decimal("-10000000000000"), maximum=Decimal("10000000000000")
        ),
        guidance="Currency amount; negative values are valid.",
    ),
    _metric(
        "debt_to_equity",
        "Debt to Equity",
        MetricCategory.FINANCIAL_STABILITY,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.balance_sheet",
        aliases=("de_ratio",),
        valid=NONNEGATIVE,
        recommended=MULTIPLE_RECOMMENDED,
        guidance="Non-negative multiple; nonpositive equity is unavailable.",
    ),
    _metric(
        "current_ratio",
        "Current Ratio",
        MetricCategory.FINANCIAL_STABILITY,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.balance_sheet",
        aliases=("liquidity_ratio",),
        valid=NONNEGATIVE,
        recommended=MULTIPLE_RECOMMENDED,
        guidance="Non-negative multiple.",
    ),
    _metric(
        "interest_coverage",
        "Interest Coverage",
        MetricCategory.FINANCIAL_STABILITY,
        MetricDataType.DECIMAL,
        MetricUnit.MULTIPLE,
        "fundamentals.income_statement",
        aliases=("interest_coverage_ratio",),
        valid=NONNEGATIVE,
        recommended=MULTIPLE_BROAD,
        guidance="Non-negative multiple; unavailable when denominator is not meaningful.",
    ),
    _metric(
        "sma20",
        "20-Day SMA",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY_PER_SHARE,
        "history.daily.20",
        aliases=("sma_20",),
        valid=POSITIVE,
        guidance="Positive currency-per-share moving average.",
    ),
    _metric(
        "sma50",
        "50-Day SMA",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY_PER_SHARE,
        "history.daily.50",
        aliases=("sma_50",),
        valid=POSITIVE,
        guidance="Positive currency-per-share moving average.",
    ),
    _metric(
        "sma200",
        "200-Day SMA",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY_PER_SHARE,
        "history.daily.200",
        aliases=("sma_200",),
        valid=POSITIVE,
        guidance="Positive currency-per-share moving average.",
    ),
    _metric(
        "rsi14",
        "14-Day RSI",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.INDEX,
        "history.daily.14",
        aliases=("rsi", "rsi_14"),
        valid=NumericRange(minimum=Decimal("0"), maximum=Decimal("100")),
        guidance="Index from 0 to 100 inclusive; not a percentage.",
    ),
    _metric(
        "atr14",
        "14-Day Average True Range",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.CURRENCY_PER_SHARE,
        "history.daily.15",
        aliases=("atr", "atr_14"),
        valid=NONNEGATIVE,
        guidance="Non-negative Wilder ATR in adjusted currency-per-share units.",
    ),
    _metric(
        "atr14_pct",
        "14-Day ATR Percentage",
        MetricCategory.TECHNICAL,
        MetricDataType.DECIMAL,
        MetricUnit.RATIO,
        "history.daily.15",
        aliases=("atr_pct", "atr14_percent"),
        valid=NONNEGATIVE,
        recommended=NumericRange(minimum=Decimal("0"), maximum=Decimal("1")),
        guidance="Non-negative canonical decimal ratio.",
    ),
    _metric(
        "high_20d_breakout",
        "20-Day High Breakout",
        MetricCategory.TECHNICAL,
        MetricDataType.BOOLEAN,
        MetricUnit.BOOLEAN,
        "history.daily.20",
        aliases=("breakout_20d",),
        operators=EQUALITY_OPERATORS,
        guidance="Boolean true or false.",
    ),
    _metric(
        "high_52w_breakout",
        "52-Week High Breakout",
        MetricCategory.TECHNICAL,
        MetricDataType.BOOLEAN,
        MetricUnit.BOOLEAN,
        "history.daily.252",
        aliases=("breakout_52w",),
        operators=EQUALITY_OPERATORS,
        guidance="Boolean true or false.",
    ),
)

CATEGORY_ALIASES = MappingProxyType(
    {
        "identity": MetricCategory.IDENTITY,
        "price_liquidity": MetricCategory.PRICE_LIQUIDITY,
        "price-and-liquidity": MetricCategory.PRICE_LIQUIDITY,
        "liquidity": MetricCategory.PRICE_LIQUIDITY,
        "valuation": MetricCategory.VALUATION,
        "profitability_growth": MetricCategory.PROFITABILITY_GROWTH,
        "profitability": MetricCategory.PROFITABILITY_GROWTH,
        "growth": MetricCategory.PROFITABILITY_GROWTH,
        "financial_stability": MetricCategory.FINANCIAL_STABILITY,
        "stability": MetricCategory.FINANCIAL_STABILITY,
        "technical": MetricCategory.TECHNICAL,
    }
)


class MetricRegistry:
    """Immutable canonical/alias lookup and typo-suggestion service."""

    def __init__(self, definitions: Iterable[MetricDefinition]) -> None:
        ordered = tuple(definitions)
        canonical: dict[str, MetricDefinition] = {}
        lookup: dict[str, MetricDefinition] = {}
        for definition in ordered:
            if definition.canonical_name in canonical:
                raise ValueError(f"duplicate canonical metric: {definition.canonical_name}")
            canonical[definition.canonical_name] = definition
            for name in (definition.canonical_name, *definition.aliases):
                normalized = self.normalize_name(name)
                if normalized in lookup:
                    raise ValueError(f"duplicate metric name or alias: {normalized}")
                lookup[normalized] = definition
        self._ordered = ordered
        self._canonical = MappingProxyType(canonical)
        self._lookup = MappingProxyType(lookup)

    @staticmethod
    def normalize_name(name: str) -> str:
        """Normalize safe field/category spelling without evaluating it."""

        return name.strip().casefold().replace("-", "_")

    def all(self) -> tuple[MetricDefinition, ...]:
        return self._ordered

    def resolve(self, name: str) -> MetricDefinition:
        normalized = self.normalize_name(name)
        definition = self._lookup.get(normalized)
        if definition is None:
            raise UnknownMetricError(self._metric_suggestion(normalized))
        return definition

    def query(self, query: str | None) -> tuple[MetricDefinition, ...]:
        """Return all metrics, one exact field, or one category."""

        if query is None:
            return self._ordered
        normalized = self.normalize_name(query)
        exact = self._lookup.get(normalized)
        if exact is not None:
            return (exact,)
        category = CATEGORY_ALIASES.get(normalized)
        if category is not None:
            return tuple(item for item in self._ordered if item.category is category)
        suggestion = self._field_query_suggestion(normalized)
        raise FieldQueryError(suggestion)

    def categories(self) -> tuple[MetricCategory, ...]:
        return tuple(MetricCategory)

    def _metric_suggestion(self, normalized: str) -> str | None:
        matches = get_close_matches(normalized, self._lookup.keys(), n=1, cutoff=0.5)
        if not matches:
            return None
        definition = self._lookup[matches[0]]
        return f"Did you mean {definition.canonical_name}?"

    def _field_query_suggestion(self, normalized: str) -> str | None:
        candidates = tuple(self._lookup.keys()) + tuple(CATEGORY_ALIASES.keys())
        matches = get_close_matches(normalized, candidates, n=1, cutoff=0.5)
        if not matches:
            return None
        match = matches[0]
        definition = self._lookup.get(match)
        suggested = definition.canonical_name if definition is not None else match
        return f"Did you mean {suggested}?"


def create_metric_registry() -> MetricRegistry:
    """Return the registry built from the one authoritative definition tuple."""

    return MetricRegistry(MVP_METRICS)
