"""Provider-owned DTOs for the documented Massive REST response fields."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class MassiveDto(BaseModel):
    """Ignore additive upstream fields while validating every consumed value."""

    model_config = ConfigDict(frozen=True, extra="ignore", allow_inf_nan=False)


class MassiveTickerDto(MassiveDto):
    ticker: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=240)
    primary_exchange: str | None = Field(default=None, max_length=32)
    currency_name: str | None = Field(default=None, max_length=24)
    currency_symbol: str | None = Field(default=None, max_length=12)
    locale: str | None = Field(default=None, max_length=16)
    market: str | None = Field(default=None, max_length=16)
    type: str | None = Field(default=None, max_length=16)
    active: bool | None = None
    last_updated_utc: str | None = Field(default=None, max_length=64)


class MassiveSnapshotBarDto(MassiveDto):
    close: Decimal | None = Field(default=None, alias="c")
    high: Decimal | None = Field(default=None, alias="h")
    low: Decimal | None = Field(default=None, alias="l")
    open: Decimal | None = Field(default=None, alias="o")
    volume: Decimal | None = Field(default=None, alias="v")


class MassiveSnapshotDto(MassiveDto):
    ticker: str = Field(min_length=1, max_length=32)
    day: MassiveSnapshotBarDto | None = None
    previous_day: MassiveSnapshotBarDto | None = Field(default=None, alias="prevDay")
    today_change_pct: Decimal | None = Field(default=None, alias="todaysChangePerc")
    updated: int | None = Field(default=None, ge=0)


class MassiveRatioDto(MassiveDto):
    ticker: str = Field(min_length=1, max_length=32)
    date: date
    price: Decimal
    average_volume: Decimal | None = None
    market_cap: Decimal | None = None
    price_to_earnings: Decimal | None = None
    price_to_book: Decimal | None = None
    price_to_sales: Decimal | None = None
    price_to_free_cash_flow: Decimal | None = None
    return_on_assets: Decimal | None = None
    return_on_equity: Decimal | None = None
    debt_to_equity: Decimal | None = None
    current: Decimal | None = None
    ev_to_ebitda: Decimal | None = None
    free_cash_flow: Decimal | None = None


class MassiveStatementDto(MassiveDto):
    tickers: tuple[str, ...] = Field(min_length=1, max_length=20)
    period_end: date
    filing_date: date | None = None
    fiscal_year: int | None = Field(default=None, ge=1800, le=3000)
    fiscal_quarter: int | None = Field(default=None, ge=1, le=4)
    timeframe: str | None = Field(default=None, max_length=40)


class MassiveIncomeStatementDto(MassiveStatementDto):
    revenue: Decimal | None = None
    gross_profit: Decimal | None = None
    operating_income: Decimal | None = None
    net_income: Decimal | None = Field(
        default=None,
        alias="net_income_loss_attributable_common_shareholders",
    )
    eps: Decimal | None = Field(default=None, alias="basic_earnings_per_share")


class MassiveCashFlowStatementDto(MassiveStatementDto):
    operating_cash_flow: Decimal | None = Field(
        default=None,
        alias="net_cash_from_operating_activities",
    )
    capital_expenditure: Decimal | None = Field(
        default=None,
        alias="purchase_of_property_plant_and_equipment",
    )

    @property
    def free_cash_flow(self) -> Decimal | None:
        """Normalize the documented signed-capex convention without inventing zero."""

        if self.operating_cash_flow is None or self.capital_expenditure is None:
            return None
        return self.operating_cash_flow + self.capital_expenditure


class MassiveBalanceSheetDto(MassiveStatementDto):
    total_assets: Decimal | None = None
    total_liabilities: Decimal | None = None
    total_debt: Decimal | None = None
    equity: Decimal | None = Field(default=None, alias="equity_attributable_to_parent")
    cash_and_equivalents: Decimal | None = Field(default=None, alias="cash_and_equivalents")


class MassiveAggregateBarDto(MassiveDto):
    close: Decimal = Field(alias="c")
    high: Decimal = Field(alias="h")
    low: Decimal = Field(alias="l")
    open: Decimal = Field(alias="o")
    timestamp_ms: int = Field(alias="t", ge=0)
    volume: Decimal = Field(alias="v", ge=0)
