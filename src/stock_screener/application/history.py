"""Sanitized run-history creation and immutable snapshot loading."""

from __future__ import annotations

from decimal import Decimal

from stock_screener.application.context import SessionState
from stock_screener.application.persistence import restore_filters, store_filters
from stock_screener.application.ports import HistoryRepository
from stock_screener.domain.errors import HistoryNotFoundError
from stock_screener.domain.persistence import HistoryRecord, ResultOrigin
from stock_screener.domain.providers import ProviderCapabilities
from stock_screener.domain.screening import ScreeningResult


class HistoryService:
    """Store and retrieve explicit history projections without credentials."""

    def __init__(self, repository: HistoryRepository) -> None:
        self._repository = repository

    def record(self, result: ScreeningResult, capabilities: ProviderCapabilities) -> HistoryRecord:
        execution = Decimal(
            str((result.completed_at - result.request.requested_at).total_seconds())
        )
        timestamps = tuple(
            sorted(
                {
                    item.as_of
                    for match in result.matches
                    for item in match.source_timestamps
                    if item.as_of is not None
                }
            )
        )
        record = HistoryRecord(
            run_id=result.run_id,
            execution_time_seconds=format(max(execution, Decimal("0")), "f"),
            strategy_id=result.request.strategy_id,
            strategy_version=result.request.strategy_version,
            filters=store_filters(result.request.filters),
            provider_id=result.request.provider_id or capabilities.provider_id,
            capability_snapshot=capabilities,
            number_scanned=result.counts.universe,
            number_matched=result.counts.matched,
            data_timestamps=timestamps,
            result_snapshot=result,
        )
        self._repository.save_history(record)
        return record

    def list(self) -> tuple[HistoryRecord, ...]:
        return self._repository.list_history()

    def get(self, run_id: str) -> HistoryRecord:
        record = self._repository.get_history(run_id)
        if record is None:
            raise HistoryNotFoundError
        return record

    def load_snapshot(self, state: SessionState, run_id: str) -> tuple[SessionState, HistoryRecord]:
        record = self.get(run_id)
        snapshot = record.result_snapshot
        restored_filters, next_sequence = restore_filters(
            record.filters,
            state.next_filter_sequence,
        )
        configured = state.with_preset_configuration(
            strategy_id=record.strategy_id,
            strategy_version=record.strategy_version,
            filters=restored_filters,
            next_filter_sequence=next_sequence,
            sort=snapshot.request.sort,
            columns=snapshot.request.columns,
            result_limit=snapshot.request.limit,
            missing_data_policy=snapshot.request.missing_data_policy,
            allow_stale=snapshot.request.allow_stale,
            universe_id=snapshot.request.universe_id,
        ).with_provider(record.provider_id)
        return (
            configured.with_result(
                snapshot,
                origin=ResultOrigin.HISTORICAL,
                historical_run_id=record.run_id,
            ),
            record,
        )

    def rerun_state(self, state: SessionState, run_id: str) -> tuple[SessionState, HistoryRecord]:
        record = self.get(run_id)
        restored_filters, next_sequence = restore_filters(
            record.filters,
            state.next_filter_sequence,
        )
        rerun = state.with_preset_configuration(
            strategy_id=record.strategy_id,
            strategy_version=record.strategy_version,
            filters=restored_filters,
            next_filter_sequence=next_sequence,
            sort=record.result_snapshot.request.sort,
            columns=record.result_snapshot.request.columns,
            result_limit=record.result_snapshot.request.limit,
            missing_data_policy=record.result_snapshot.request.missing_data_policy,
            allow_stale=record.result_snapshot.request.allow_stale,
            universe_id=record.result_snapshot.request.universe_id,
        ).with_provider(record.provider_id)
        return rerun, record

    def delete(self, run_id: str) -> HistoryRecord:
        record = self.get(run_id)
        if not self._repository.delete_history(str(record.run_id)):
            raise HistoryNotFoundError
        return record
