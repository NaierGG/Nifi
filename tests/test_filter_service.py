"""Session-local filter state transition tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from stock_screener.application.context import SessionState
from stock_screener.application.filters import FilterService
from stock_screener.domain.errors import FilterNotFoundError, FilterRangeError
from stock_screener.filters.registry import create_metric_registry


def test_filter_ids_are_stable_monotonic_and_never_renumbered() -> None:
    service = FilterService(create_metric_registry())
    initial = SessionState()

    first = service.add(initial, ("price", ">", "1"))
    second = service.add(first.state, ("volume", ">=", "100K"))
    removed = service.remove(second.state, "f1")
    third = service.add(removed.state, ("roe", ">=", "15%"))

    assert initial.active_filters == ()
    assert [item.id for item in second.state.active_filters] == ["F1", "F2"]
    assert [item.id for item in removed.state.active_filters] == ["F2"]
    assert [item.id for item in third.state.active_filters] == ["F2", "F3"]


def test_edit_is_full_atomic_replacement_that_preserves_id() -> None:
    service = FilterService(create_metric_registry())
    added = service.add(SessionState(), ("price", ">", "1"))

    edited = service.edit(added.state, "f1", ("marketcap", ">=", "500M"))

    assert edited.condition is not None
    assert edited.condition.id == "F1"
    assert edited.condition.metric_name == "market_cap"
    assert added.state.active_filters[0].metric_name == "price"

    with pytest.raises(FilterRangeError):
        service.edit(edited.state, "F1", ("price", ">", "-1"))
    assert edited.state.active_filters[0].metric_name == "market_cap"


def test_reset_clears_filters_without_reusing_allocated_ids() -> None:
    service = FilterService(create_metric_registry())
    added = service.add(SessionState(), ("price", ">", "1"))
    reset = service.reset(added.state)
    next_filter = service.add(reset.state, ("volume", ">", "1"))

    assert reset.affected_count == 1
    assert reset.state.active_filters == ()
    assert next_filter.condition is not None
    assert next_filter.condition.id == "F2"


def test_unknown_filter_id_is_structured_state_error() -> None:
    service = FilterService(create_metric_registry())

    with pytest.raises(FilterNotFoundError):
        service.remove(SessionState(), "F99")
    with pytest.raises(FilterNotFoundError):
        service.edit(SessionState(), "F99", ("price", ">", "1"))


def test_session_state_rejects_duplicate_or_reusable_filter_ids() -> None:
    service = FilterService(create_metric_registry())
    first = service.add(SessionState(), ("price", ">", "1"))
    condition = first.state.active_filters[0]

    with pytest.raises(ValidationError, match="IDs must be unique"):
        SessionState(active_filters=(condition, condition), next_filter_sequence=2)
    with pytest.raises(ValidationError, match="must exceed"):
        SessionState(active_filters=(condition,), next_filter_sequence=1)
