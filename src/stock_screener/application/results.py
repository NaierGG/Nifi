"""Pure result pagination, sorting, column, and detail-view use cases."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from functools import cmp_to_key

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import ResultDetailView, ResultPageView
from stock_screener.domain.errors import (
    ApplicationError,
    ColumnError,
    PageRangeError,
    ResultNotFoundError,
    ResultsNotAvailableError,
    SortColumnError,
)
from stock_screener.domain.observations import MetricValue
from stock_screener.domain.screening import ScreeningMatch, ScreeningResult
from stock_screener.domain.strategies import SortDirection, StrategyDefinition, StrategySort
from stock_screener.filters.registry import MetricRegistry
from stock_screener.screening.metrics import identity_value, observation_for

SPECIAL_FIELDS = frozenset({"rank", "symbol", "score", "score_coverage", "warnings"})
REQUIRED_COLUMNS = ("rank", "symbol")
IMPLICIT_COLUMNS = frozenset({"rank", "symbol", "score", "score_coverage", "warnings"})
DETAIL_SECTIONS = frozenset({"market", "valuation", "financials", "technical", "risks"})


@dataclass(frozen=True, slots=True)
class ResultTransition:
    """A replacement session state and its rendering projection."""

    state: SessionState
    view: ResultPageView


class ResultService:
    """Query immutable result snapshots without changing stored ranks."""

    def __init__(self, metrics: MetricRegistry) -> None:
        self._metrics = metrics

    def current_page(self, state: SessionState) -> ResultPageView:
        result = self._result(state)
        origin = state.result_origin
        if origin is None:
            raise ResultsNotAvailableError
        ordered = self._ordered_matches(result.matches, state.active_sort)
        total = len(ordered)
        total_pages = max(1, (total + state.result_page_size - 1) // state.result_page_size)
        if state.result_page > total_pages:
            raise PageRangeError
        start = (state.result_page - 1) * state.result_page_size
        page_matches = ordered[start : start + state.result_page_size]
        return ResultPageView(
            result=result,
            matches=page_matches,
            page=state.result_page,
            total_pages=total_pages,
            first_row=start + 1 if page_matches else 0,
            last_row=start + len(page_matches),
            total_rows=total,
            columns=state.active_columns or result.request.columns,
            sort=state.active_sort or result.request.sort,
            origin=origin,
            history_id=str(state.historical_run_id)
            if state.historical_run_id is not None
            else None,
            number_format=state.preferences.number_format,
        )

    def move(self, state: SessionState, offset: int) -> ResultTransition:
        current = self.current_page(state)
        new_page = state.result_page + offset
        if new_page < 1 or new_page > current.total_pages:
            raise PageRangeError
        new_state = state.with_view(page=new_page)
        return ResultTransition(new_state, self.current_page(new_state))

    def sort(self, state: SessionState, field: str, direction: str) -> ResultTransition:
        self._result(state)
        resolved = self._resolve_field(field, sort=True)
        try:
            resolved_direction = SortDirection(direction.casefold())
        except ValueError:
            raise SortColumnError from None
        new_state = state.with_view(
            page=1,
            sort=(StrategySort(field=resolved, direction=resolved_direction),),
        )
        return ResultTransition(new_state, self.current_page(new_state))

    def columns_add(self, state: SessionState, field: str) -> SessionState:
        resolved = self._resolve_field(field, sort=False)
        existing = state.active_columns
        if resolved in existing or resolved in IMPLICIT_COLUMNS:
            raise ColumnError(
                code="E_COLUMN_DUPLICATE", message="The result column is already active."
            )
        return state.with_view(columns=(*existing, resolved))

    def columns_remove(self, state: SessionState, field: str) -> SessionState:
        resolved = self._resolve_field(field, sort=False)
        if resolved in REQUIRED_COLUMNS:
            raise ColumnError(
                code="E_COLUMN_REQUIRED", message="Rank and symbol are required columns."
            )
        if resolved not in state.active_columns:
            raise ColumnError(code="E_COLUMN_UNKNOWN", message="The result column is not active.")
        return state.with_view(
            columns=tuple(item for item in state.active_columns if item != resolved)
        )

    @staticmethod
    def columns_reset(state: SessionState, definition: StrategyDefinition) -> SessionState:
        return state.with_view(columns=definition.default_result_columns)

    def detail(self, state: SessionState, ticker: str, section: str | None) -> ResultDetailView:
        result = self._result(state)
        origin = state.result_origin
        if origin is None:
            raise ResultsNotAvailableError
        normalized_section = section.casefold() if section is not None else None
        if normalized_section is not None and normalized_section not in DETAIL_SECTIONS:
            raise ResultNotFoundError
        matches = tuple(
            item for item in result.matches if item.stock.identity.symbol == ticker.strip().upper()
        )
        if len(matches) != 1:
            raise ResultNotFoundError
        return ResultDetailView(
            result=result,
            match=matches[0],
            section=normalized_section,
            origin=origin,
            history_id=str(state.historical_run_id)
            if state.historical_run_id is not None
            else None,
            number_format=state.preferences.number_format,
        )

    def export_projection(self, state: SessionState) -> ScreeningResult:
        """Project the active view order/columns without mutating its run snapshot."""

        result = self._result(state)
        request = result.request.model_copy(
            update={
                "sort": state.active_sort or result.request.sort,
                "columns": state.active_columns or result.request.columns,
            }
        )
        return result.model_copy(
            update={
                "request": request,
                "matches": self._ordered_matches(result.matches, request.sort),
            }
        )

    @staticmethod
    def _result(state: SessionState) -> ScreeningResult:
        if state.last_screening_result is None or state.result_origin is None:
            raise ResultsNotAvailableError
        return state.last_screening_result

    def _resolve_field(self, field: str, *, sort: bool) -> str:
        normalized = field.casefold()
        if normalized in SPECIAL_FIELDS:
            return normalized
        try:
            return self._metrics.resolve(normalized).canonical_name
        except ApplicationError as error:
            if sort:
                raise SortColumnError from error
            raise ColumnError(code="E_COLUMN_UNKNOWN", message="Unknown result column.") from error

    @classmethod
    def _ordered_matches(
        cls,
        matches: tuple[ScreeningMatch, ...],
        sort: tuple[StrategySort, ...],
    ) -> tuple[ScreeningMatch, ...]:
        if not sort:
            return matches

        def compare(left: ScreeningMatch, right: ScreeningMatch) -> int:
            for item in sort:
                left_value = cls._sort_value(left, item.field)
                right_value = cls._sort_value(right, item.field)
                if left_value is None or right_value is None:
                    if left_value is None and right_value is None:
                        continue
                    return 1 if left_value is None else -1
                outcome = cls._compare_present(left_value, right_value)
                if outcome == 0:
                    continue
                return outcome if item.direction is SortDirection.ASCENDING else -outcome
            left_tie = (left.stock.identity.symbol, left.stock.identity.instrument_id)
            right_tie = (right.stock.identity.symbol, right.stock.identity.instrument_id)
            return -1 if left_tie < right_tie else 1 if left_tie > right_tie else 0

        return tuple(sorted(matches, key=cmp_to_key(compare)))

    @staticmethod
    def _compare_present(
        left: MetricValue | Decimal,
        right: MetricValue | Decimal,
    ) -> int:
        if isinstance(left, str) and isinstance(right, str):
            return -1 if left < right else 1 if left > right else 0
        if not isinstance(left, str) and not isinstance(right, str):
            left_number = Decimal(left) if not isinstance(left, Decimal) else left
            right_number = Decimal(right) if not isinstance(right, Decimal) else right
            return -1 if left_number < right_number else 1 if left_number > right_number else 0
        left_text = str(left)
        right_text = str(right)
        return -1 if left_text < right_text else 1 if left_text > right_text else 0

    @staticmethod
    def _sort_value(match: ScreeningMatch, field: str) -> MetricValue | Decimal | None:
        if field == "rank":
            return match.rank
        if field == "score":
            return match.score
        if field == "score_coverage":
            return match.score_coverage
        if field == "warnings":
            return len(match.risk_warnings)
        identity = identity_value(match.stock, field)
        if identity is not None:
            return identity.casefold()
        observation = observation_for(match.stock, field)
        return observation.value if observation is not None else None
