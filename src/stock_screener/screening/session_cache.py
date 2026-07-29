"""Run-scoped normalized provider fetch reuse.

This wrapper never stores credentials, raw provider payloads, URLs, or headers.  It is created
for one screening run and disappears with that run.
"""

from __future__ import annotations

from stock_screener.application.ports import MarketDataProvider
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.market_data import (
    FinancialStatementSnapshot,
    HistoricalPriceSeries,
    ProviderFetchResult,
    ProviderFetchStatus,
    ProviderUniversePage,
)
from stock_screener.domain.providers import (
    CredentialValidation,
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderFetchRequest,
    ProviderUniverseRequest,
    ProviderUsage,
)
from stock_screener.domain.stocks import StockRecord
from stock_screener.screening.metrics import merge_records, observation_for


class SessionMemoizingProvider:
    """Reuse compatible canonical fetch results within one screening run."""

    def __init__(self, provider: MarketDataProvider) -> None:
        self._provider = provider
        self._records: dict[str, StockRecord] = {}
        self._statements: dict[str, tuple[FinancialStatementSnapshot, ...]] = {}
        self._histories: dict[str, HistoricalPriceSeries] = {}

    def descriptor(self) -> ProviderDescriptor:
        return self._provider.descriptor()

    def capabilities(self) -> ProviderCapabilities:
        return self._provider.capabilities()

    def discover_capabilities(self, credential: SecretValue | None) -> ProviderCapabilities:
        return self._provider.discover_capabilities(credential)

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        return self._provider.security_universe(request, credential)

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        """Return cached compatible symbols and fetch only the remaining subset."""

        if request.refresh:
            result = self._provider.fetch_records(request, credential)
            self._remember(result)
            return result

        reusable = tuple(symbol for symbol in request.symbols if self._can_reuse(symbol, request))
        pending = tuple(symbol for symbol in request.symbols if symbol not in reusable)
        if not pending:
            return self._cached_result(request, reusable)

        delegated = self._provider.fetch_records(
            request.model_copy(update={"symbols": pending}),
            credential,
        )
        self._remember(delegated)
        completed = tuple(
            symbol
            for symbol in request.symbols
            if symbol in reusable or symbol in delegated.completed_symbols
        )
        status = (
            ProviderFetchStatus.COMPLETE
            if (
                len(completed) == len(request.symbols)
                and delegated.status is ProviderFetchStatus.COMPLETE
            )
            else (ProviderFetchStatus.PARTIAL if completed else ProviderFetchStatus.FAILED)
        )
        return ProviderFetchResult(
            provider_id=delegated.provider_id,
            status=status,
            records=tuple(
                self._records[symbol] for symbol in request.symbols if symbol in self._records
            ),
            statements=tuple(
                statement
                for symbol in request.symbols
                for statement in self._statements.get(symbol, ())
            ),
            histories=tuple(
                self._histories[symbol] for symbol in request.symbols if symbol in self._histories
            ),
            diagnostics=delegated.diagnostics,
            requested_symbols=request.symbols,
            completed_symbols=completed,
        )

    def validate_api_key(self, credential: SecretValue | None) -> CredentialValidation:
        return self._provider.validate_api_key(credential)

    def usage(self, credential: SecretValue | None) -> ProviderUsage:
        return self._provider.usage(credential)

    def close(self) -> None:
        """Do not close the shared provider; its composition owner controls lifetime."""

    def _can_reuse(self, symbol: str, request: ProviderFetchRequest) -> bool:
        record = self._records.get(symbol)
        if record is None or any(
            observation_for(record, metric_name) is None for metric_name in request.required_metrics
        ):
            return False
        if request.include_statements and not self._statements.get(symbol):
            return False
        if request.include_history:
            history = self._histories.get(symbol)
            if history is None or not history.bars:
                return False
            history_from = request.history_from
            history_to = request.history_to
            if history_from is None or history_to is None:
                return False
            newest = history.bars[0].session_date
            oldest = history.bars[-1].session_date
            if newest < history_to.date() or oldest > history_from.date():
                return False
        return True

    def _remember(self, result: ProviderFetchResult) -> None:
        for record in result.records:
            existing_record = self._records.get(record.identity.symbol)
            self._records[record.identity.symbol] = (
                merge_records(existing_record, record) if existing_record is not None else record
            )
        by_symbol: dict[str, list[FinancialStatementSnapshot]] = {}
        for statement in result.statements:
            by_symbol.setdefault(statement.symbol, []).append(statement)
        for symbol, statements in by_symbol.items():
            existing_statements = self._statements.get(symbol, ())
            unique = {
                (
                    item.statement_type,
                    item.financial_period.period_end,
                    item.financial_period.kind,
                ): item
                for item in (*existing_statements, *statements)
            }
            self._statements[symbol] = tuple(unique.values())
        for history in result.histories:
            self._histories[history.symbol] = history

    def _cached_result(
        self,
        request: ProviderFetchRequest,
        reusable: tuple[str, ...],
    ) -> ProviderFetchResult:
        return ProviderFetchResult(
            provider_id=self.descriptor().provider_id,
            status=ProviderFetchStatus.COMPLETE,
            records=tuple(self._records[symbol] for symbol in reusable),
            statements=tuple(
                statement for symbol in reusable for statement in self._statements.get(symbol, ())
            ),
            histories=tuple(
                self._histories[symbol] for symbol in reusable if symbol in self._histories
            ),
            requested_symbols=request.symbols,
            completed_symbols=request.symbols,
        )
