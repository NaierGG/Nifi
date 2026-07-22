"""Immutable strategy registration and alias resolution."""

from __future__ import annotations

from collections.abc import Iterable
from difflib import get_close_matches
from types import MappingProxyType

from stock_screener.domain.errors import StrategyUnknownError
from stock_screener.domain.strategies import StrategyDefinition


class StrategyRegistry:
    """Explicit versioned strategy registry without import-time self-registration."""

    def __init__(self, definitions: Iterable[StrategyDefinition]) -> None:
        ordered = tuple(definitions)
        by_name: dict[str, StrategyDefinition] = {}
        ids: set[str] = set()
        for definition in ordered:
            if definition.strategy_id in ids:
                raise ValueError(f"duplicate strategy ID: {definition.strategy_id}")
            ids.add(definition.strategy_id)
            for name in (definition.strategy_id, *definition.aliases):
                normalized = self.normalize(name)
                if normalized in by_name:
                    raise ValueError(f"duplicate strategy name or alias: {normalized}")
                by_name[normalized] = definition
        self._ordered = ordered
        self._by_name = MappingProxyType(by_name)

    @staticmethod
    def normalize(value: str) -> str:
        return value.strip().casefold().replace("_", "-")

    def all(self) -> tuple[StrategyDefinition, ...]:
        return self._ordered

    def get(self, name: str) -> StrategyDefinition:
        normalized = self.normalize(name)
        definition = self._by_name.get(normalized)
        if definition is not None:
            return definition
        matches = get_close_matches(normalized, self._by_name.keys(), n=1, cutoff=0.5)
        suggestion = (
            f"Did you mean /scan {self._by_name[matches[0]].strategy_id}?" if matches else None
        )
        raise StrategyUnknownError(suggestion)
