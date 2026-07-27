"""Provider-owned DTOs for current FMP stable response fields."""

from __future__ import annotations

from datetime import date as Date
from decimal import Decimal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class FmpDto(BaseModel):
    """Ignore additive upstream fields while validating every field we consume."""

    model_config = ConfigDict(
        frozen=True,
        extra="ignore",
        populate_by_name=True,
        allow_inf_nan=False,
    )


class FmpListedStockDto(FmpDto):
    symbol: str = Field(min_length=1, max_length=32)
    name: str | None = Field(default=None, max_length=240)
    exchange: str | None = Field(
        default=None,
        validation_alias=AliasChoices("exchangeShortName", "exchange"),
        max_length=80,
    )
    security_type: str | None = Field(default=None, alias="type", max_length=80)


class FmpProfileDto(FmpDto):
    symbol: str = Field(min_length=1, max_length=32)
    company_name: str | None = Field(
        default=None,
        validation_alias=AliasChoices("companyName", "name"),
        max_length=240,
    )
    currency: str | None = Field(default=None, max_length=12)
    exchange: str | None = Field(
        default=None,
        validation_alias=AliasChoices("exchangeShortName", "exchange"),
        max_length=80,
    )
    sector: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=160)
    country: str | None = Field(default=None, max_length=80)
    price: Decimal | None = None
    market_cap: Decimal | None = Field(
        default=None,
        validation_alias=AliasChoices("marketCap", "mktCap"),
    )
    average_volume: int | None = Field(
        default=None,
        validation_alias=AliasChoices("averageVolume", "volAvg"),
    )
    is_etf: bool = Field(default=False, alias="isEtf")
    is_adr: bool = Field(default=False, alias="isAdr")
    is_fund: bool = Field(default=False, alias="isFund")


class FmpQuoteDto(FmpDto):
    symbol: str = Field(min_length=1, max_length=32)
    name: str | None = Field(default=None, max_length=240)
    price: Decimal | None = None
    change_percentage: Decimal | None = Field(default=None, alias="changePercentage")
    volume: int | None = None
    average_volume: int | None = Field(
        default=None,
        validation_alias=AliasChoices("avgVolume", "averageVolume"),
    )
    year_high: Decimal | None = Field(default=None, alias="yearHigh")
    year_low: Decimal | None = Field(default=None, alias="yearLow")
    market_cap: Decimal | None = Field(default=None, alias="marketCap")
    average_50: Decimal | None = Field(default=None, alias="priceAvg50")
    average_200: Decimal | None = Field(default=None, alias="priceAvg200")
    exchange: str | None = Field(default=None, max_length=80)
    timestamp: int | None = Field(default=None, ge=0)


class FmpRatiosTtmDto(FmpDto):
    symbol: str = Field(min_length=1, max_length=32)
    gross_margin: Decimal | None = Field(default=None, alias="grossProfitMarginTTM")
    operating_margin: Decimal | None = Field(default=None, alias="operatingProfitMarginTTM")
    net_margin: Decimal | None = Field(default=None, alias="netProfitMarginTTM")
    current_ratio: Decimal | None = Field(default=None, alias="currentRatioTTM")
    trailing_pe: Decimal | None = Field(default=None, alias="priceToEarningsRatioTTM")
    price_to_book: Decimal | None = Field(default=None, alias="priceToBookRatioTTM")
    price_to_sales: Decimal | None = Field(default=None, alias="priceToSalesRatioTTM")
    price_to_fcf: Decimal | None = Field(default=None, alias="priceToFreeCashFlowRatioTTM")
    debt_to_equity: Decimal | None = Field(default=None, alias="debtToEquityRatioTTM")
    interest_coverage: Decimal | None = Field(default=None, alias="interestCoverageRatioTTM")


class FmpKeyMetricsTtmDto(FmpDto):
    symbol: str = Field(min_length=1, max_length=32)
    ev_to_ebitda: Decimal | None = Field(default=None, alias="evToEBITDATTM")
    roe: Decimal | None = Field(
        default=None,
        validation_alias=AliasChoices("returnOnEquityTTM", "roeTTM"),
    )
    roa: Decimal | None = Field(
        default=None,
        validation_alias=AliasChoices("returnOnAssetsTTM", "roaTTM"),
    )
    roic: Decimal | None = Field(
        default=None,
        validation_alias=AliasChoices("returnOnInvestedCapitalTTM", "roicTTM"),
    )
    free_cash_flow_yield: Decimal | None = Field(default=None, alias="freeCashFlowYieldTTM")


class FmpStatementDto(FmpDto):
    date: Date
    symbol: str = Field(min_length=1, max_length=32)
    reported_currency: str | None = Field(default=None, alias="reportedCurrency", max_length=12)
    filing_date: Date | None = Field(default=None, alias="filingDate")
    accepted_date: str | None = Field(default=None, alias="acceptedDate", max_length=64)
    fiscal_year: int | None = Field(default=None, alias="fiscalYear", ge=1800, le=3000)
    period: str = Field(min_length=1, max_length=8)


class FmpIncomeStatementDto(FmpStatementDto):
    revenue: Decimal | None = None
    gross_profit: Decimal | None = Field(default=None, alias="grossProfit")
    operating_income: Decimal | None = Field(default=None, alias="operatingIncome")
    net_income: Decimal | None = Field(default=None, alias="netIncome")
    eps: Decimal | None = None


class FmpBalanceSheetDto(FmpStatementDto):
    total_assets: Decimal | None = Field(default=None, alias="totalAssets")
    total_liabilities: Decimal | None = Field(default=None, alias="totalLiabilities")
    total_debt: Decimal | None = Field(default=None, alias="totalDebt")
    total_stockholders_equity: Decimal | None = Field(
        default=None,
        alias="totalStockholdersEquity",
    )
    cash_and_cash_equivalents: Decimal | None = Field(
        default=None,
        alias="cashAndCashEquivalents",
    )


class FmpCashFlowStatementDto(FmpStatementDto):
    operating_cash_flow: Decimal | None = Field(default=None, alias="operatingCashFlow")
    capital_expenditure: Decimal | None = Field(default=None, alias="capitalExpenditure")
    free_cash_flow: Decimal | None = Field(default=None, alias="freeCashFlow")


class FmpHistoricalBarDto(FmpDto):
    date: Date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    adjusted_close: Decimal | None = Field(default=None, alias="adjClose")
    volume: int = Field(ge=0)
