"""Cache integration defaults for provider adapters."""

from __future__ import annotations

from stock_screener.domain.market_data import FinancialStatementSnapshot, HistoricalPriceSeries
from stock_screener.domain.stocks import SecurityIdentity, StockRecord


class NullNormalizedRecordCache:
    """No-op cache used until a persistence policy is authorized."""

    def get(self, provider_id: str, symbol: str, schema_version: str) -> StockRecord | None:
        del provider_id, symbol, schema_version
        return None

    def put(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        record: StockRecord,
    ) -> None:
        del provider_id, symbol, schema_version, record


class NullProviderResourceCache:
    """No-op normalized resource cache for explicitly unconfigured providers."""

    def get_universe(
        self, provider_id: str, universe_id: str, schema_version: str
    ) -> tuple[SecurityIdentity, ...] | None:
        del provider_id, universe_id, schema_version
        return None

    def put_universe(
        self,
        provider_id: str,
        universe_id: str,
        schema_version: str,
        securities: tuple[SecurityIdentity, ...],
    ) -> None:
        del provider_id, universe_id, schema_version, securities

    def get_statements(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> tuple[FinancialStatementSnapshot, ...] | None:
        del provider_id, symbol, schema_version
        return None

    def put_statements(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        statements: tuple[FinancialStatementSnapshot, ...],
    ) -> None:
        del provider_id, symbol, schema_version, statements

    def get_history(
        self, provider_id: str, symbol: str, schema_version: str
    ) -> HistoricalPriceSeries | None:
        del provider_id, symbol, schema_version
        return None

    def put_history(
        self,
        provider_id: str,
        symbol: str,
        schema_version: str,
        history: HistoricalPriceSeries,
    ) -> None:
        del provider_id, symbol, schema_version, history
