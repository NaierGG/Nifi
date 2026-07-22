"""Versioned strategy registry, defaults, and scoring contract tests."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from stock_screener.application.context import SessionState
from stock_screener.application.strategies import StrategyService
from stock_screener.domain.errors import StrategyUnknownError
from stock_screener.domain.strategies import (
    ScoreFactor,
    ScoreTransform,
    ScoringConfiguration,
    StrategyDefinition,
)
from stock_screener.filters.registry import create_metric_registry
from stock_screener.strategies import MVP_STRATEGIES, create_strategy_registry


def test_registry_resolves_every_required_short_command_alias() -> None:
    registry = create_strategy_registry()

    assert registry.get("rapid").strategy_id == "rapid-movers"
    assert registry.get("volume").strategy_id == "volume-breakout"
    assert registry.get("breakout").strategy_id == "technical-breakout"
    assert registry.get("value").strategy_id == "undervalued"
    assert registry.get("growth").strategy_id == "growth"
    assert registry.get("quality").strategy_id == "quality"
    assert registry.get("custom").strategy_id == "custom"
    assert len(registry.all()) == 7


def test_unknown_strategy_has_safe_canonical_suggestion() -> None:
    with pytest.raises(StrategyUnknownError) as caught:
        create_strategy_registry().get("rapdi")

    error = caught.value
    assert error.code == "E_STRATEGY_UNKNOWN"
    assert "rapid-movers" in (error.suggestion or "")


def test_loading_defaults_assigns_monotonic_ids_and_freezes_version() -> None:
    service = StrategyService(create_strategy_registry(), create_metric_registry())
    state = SessionState(next_filter_sequence=4)

    selection = service.load(state, service.get("rapid"))

    assert selection.state.active_strategy_id == "rapid-movers"
    assert selection.state.active_strategy_version == "1.0.0"
    assert [item.id for item in selection.state.active_filters] == ["F4", "F5", "F6", "F7", "F8"]
    assert selection.state.next_filter_sequence == 9


def test_custom_selection_retains_user_work_without_replacement() -> None:
    service = StrategyService(create_strategy_registry(), create_metric_registry())
    rapid = service.load(SessionState(), service.get("rapid")).state

    custom = service.load(rapid, service.get("custom"))

    assert custom.state.active_filters == rapid.active_filters
    assert custom.state.active_strategy_id == "custom"
    assert custom.replaced_filter_count == 0
    assert not service.requires_confirmation(rapid, custom.definition)
    assert service.requires_confirmation(rapid, service.get("growth"))


def test_every_strategy_definition_is_complete_and_versioned() -> None:
    for definition in MVP_STRATEGIES:
        assert definition.version == "1.0.0"
        assert definition.description
        assert definition.required_capabilities
        assert definition.default_sort
        assert definition.default_result_columns
        assert definition.scoring.minimum_coverage >= 0
        assert definition.required_metric_names.issuperset(
            item.metric_name for item in definition.default_filters
        )


def test_scoring_configuration_rejects_non_unit_weights_and_invalid_transforms() -> None:
    factor = ScoreFactor(
        code="ONLY",
        metric_name="price",
        weight=Decimal("0.5"),
        transform=ScoreTransform.LINEAR_HIGHER,
        minimum=Decimal("1"),
        maximum=Decimal("2"),
        explanation="Synthetic factor.",
    )
    with pytest.raises(ValidationError, match="total exactly 1"):
        ScoringConfiguration(
            score_name="Synthetic Score",
            score_version="1.0.0",
            factors=(factor,),
        )
    with pytest.raises(ValidationError, match="comparison metric"):
        ScoreFactor(
            code="SPREAD",
            metric_name="price",
            weight=Decimal("1"),
            transform=ScoreTransform.RELATIVE_SPREAD,
            minimum=Decimal("0"),
            maximum=Decimal("1"),
            explanation="Synthetic spread.",
        )


def test_registry_rejects_duplicate_ids_and_aliases() -> None:
    registry_type = type(create_strategy_registry())
    duplicate = MVP_STRATEGIES[0].model_copy(update={"aliases": ("volume",)})
    with pytest.raises(ValueError, match="duplicate strategy"):
        registry_type((MVP_STRATEGIES[0], MVP_STRATEGIES[0]))
    with pytest.raises(ValueError, match="alias"):
        registry_type((duplicate, MVP_STRATEGIES[1]))


def test_strategy_definition_requires_sort_and_columns() -> None:
    custom = create_strategy_registry().get("custom")
    with pytest.raises(ValidationError, match="default sort"):
        StrategyDefinition.model_validate({**custom.model_dump(), "default_sort": ()})
    with pytest.raises(ValidationError, match="result columns"):
        StrategyDefinition.model_validate({**custom.model_dump(), "default_result_columns": ()})


def test_scored_and_unscored_metadata_cannot_be_mixed() -> None:
    factor = ScoreFactor(
        code="ONLY",
        metric_name="price",
        weight=Decimal("1"),
        transform=ScoreTransform.LINEAR_HIGHER,
        minimum=Decimal("1"),
        maximum=Decimal("2"),
        explanation="Synthetic factor.",
    )
    with pytest.raises(ValidationError, match="score name and version"):
        ScoringConfiguration(factors=(factor,))
    with pytest.raises(ValidationError, match="unscored strategies"):
        ScoringConfiguration(score_name="Unexpected", score_version="1.0.0")
