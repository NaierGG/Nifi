"""Phase 8 result pagination, sorting, columns, detail, and rendering tests."""

from __future__ import annotations

from decimal import Decimal
from io import StringIO

import pytest
from rich.console import Console

from stock_screener.application.context import SessionState
from stock_screener.application.results import ResultService
from stock_screener.domain.errors import (
    ColumnError,
    PageRangeError,
    ResultNotFoundError,
    ResultsNotAvailableError,
    SortColumnError,
)
from stock_screener.domain.screening import ScreeningStatus
from stock_screener.filters.registry import create_metric_registry
from stock_screener.rendering.terminal import RichTerminalRenderer
from stock_screener.screening.metrics import observation_for
from stock_screener.strategies import create_strategy_registry
from tests.phase8_helpers import demo_result_state


def test_pagination_sort_and_column_management_are_stable() -> None:
    service = ResultService(create_metric_registry())
    state = demo_result_state(page_size=3)

    first = service.current_page(state)
    second = service.move(state, 1)
    sorted_transition = service.sort(second.state, "price", "asc")

    assert (first.page, first.total_pages, first.first_row, first.last_row) == (1, 3, 1, 3)
    assert second.view.page == 2
    prices: list[Decimal] = []
    for item in sorted_transition.view.matches:
        observation = observation_for(item.stock, "price")
        assert observation is not None and isinstance(observation.value, Decimal)
        prices.append(observation.value)
    assert prices == sorted(prices)

    with_added = service.columns_add(sorted_transition.state, "roe")
    assert with_added.active_columns[-1] == "roe"
    removed = service.columns_remove(with_added, "roe")
    assert "roe" not in removed.active_columns
    reset = service.columns_reset(removed, create_strategy_registry().get("custom"))
    assert reset.active_columns == ("symbol", "exchange", "price")

    with pytest.raises(ColumnError):
        service.columns_remove(reset, "symbol")
    with pytest.raises(ColumnError):
        service.columns_add(reset, "score")
    with pytest.raises(PageRangeError):
        service.move(state, -1)


@pytest.mark.parametrize(
    "section", [None, "market", "valuation", "financials", "technical", "risks"]
)
def test_detail_supports_every_documented_section(section: str | None) -> None:
    view = ResultService(create_metric_registry()).detail(demo_result_state(), "MOVE", section)

    assert view.match.stock.identity.symbol == "MOVE"
    assert view.section == section
    assert view.origin.value == "refreshed"


def test_detail_rejects_ticker_absent_from_active_result() -> None:
    with pytest.raises(ResultNotFoundError):
        ResultService(create_metric_registry()).detail(demo_result_state(), "NONE", None)


def test_result_state_and_field_errors_are_structured() -> None:
    service = ResultService(create_metric_registry())
    state = demo_result_state()

    with pytest.raises(ResultsNotAvailableError):
        service.current_page(SessionState())
    with pytest.raises(SortColumnError):
        service.sort(state, "not_a_metric", "asc")
    with pytest.raises(SortColumnError):
        service.sort(state, "price", "sideways")
    with pytest.raises(ColumnError):
        service.columns_add(state, "not_a_metric")
    with pytest.raises(ColumnError):
        service.columns_remove(state, "roe")


def test_text_numeric_and_missing_sorts_keep_deterministic_ties() -> None:
    service = ResultService(create_metric_registry())
    state = demo_result_state(page_size=20)

    by_symbol = service.sort(state, "symbol", "desc").view.matches
    by_pe = service.sort(state, "trailing_pe", "asc").view.matches
    by_unscored = service.sort(state, "score", "desc").view.matches
    first_pe = observation_for(by_pe[0].stock, "trailing_pe")
    last_pe = observation_for(by_pe[-1].stock, "trailing_pe")

    assert [item.stock.identity.symbol for item in by_symbol] == sorted(
        (item.stock.identity.symbol for item in by_symbol), reverse=True
    )
    assert first_pe is not None and first_pe.value is not None
    assert last_pe is None or last_pe.value is None
    assert [item.stock.identity.symbol for item in by_unscored] == sorted(
        item.stock.identity.symbol for item in by_unscored
    )


def test_narrow_renderer_uses_wrapped_cards_without_numeric_ellipsis() -> None:
    stream = StringIO()
    renderer = RichTerminalRenderer(
        Console(file=stream, width=40, color_system=None, force_terminal=False)
    )
    renderer.show_result_page(
        ResultService(create_metric_registry()).current_page(demo_result_state())
    )

    output = stream.getvalue()
    assert "Compact view" in output
    assert "full numeric values" in output
    assert "data_as_of" in output
    assert "…" not in output


def test_standard_80_column_run_uses_compact_cards() -> None:
    stream = StringIO()
    renderer = RichTerminalRenderer(
        Console(file=stream, width=80, color_system=None, force_terminal=False)
    )
    state = demo_result_state()
    assert state.last_screening_result is not None

    renderer.show_screening_result(state.last_screening_result)

    output = stream.getvalue()
    assert "Compact result view" in output
    assert "#1" in output
    assert "…" not in output


def test_universe_limitation_is_prominent_before_ranked_output() -> None:
    stream = StringIO()
    renderer = RichTerminalRenderer(
        Console(file=stream, width=120, color_system=None, force_terminal=False)
    )
    state = demo_result_state()
    assert state.last_screening_result is not None
    result = state.last_screening_result.model_copy(
        update={
            "status": ScreeningStatus.PARTIAL,
            "diagnostics": (
                "universe_limitation: provider coverage is not guaranteed complete",
                "safety_limit: universe was truncated at 10000 securities",
            ),
        }
    )

    renderer.show_screening_result(result)

    output = stream.getvalue()
    assert output.count("Universe warning") == 2
    assert output.index("Universe warning") < output.index("custom v1.0.0 results")
    assert "Partial-data diagnostic: universe_limitation" not in output
    assert "Partial-data diagnostic: safety_limit" not in output


def test_full_detail_renders_explanations_warnings_and_provenance() -> None:
    stream = StringIO()
    renderer = RichTerminalRenderer(
        Console(file=stream, width=120, color_system=None, force_terminal=False)
    )
    renderer.show_result_detail(
        ResultService(create_metric_registry()).detail(demo_result_state(), "MOVE", None)
    )

    output = stream.getvalue()
    assert "Matched strategy" in output
    assert "Price and liquidity" in output
    assert "Valuation" in output
    assert "Technical metrics" in output
    assert "Score components" in output
    assert "Inclusion reasons" in output
    assert "Risk warnings" in output
    assert "provider" in output.casefold()
    assert "Observed at" in output
