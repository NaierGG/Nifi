"""Versioned MVP strategy definitions."""

from stock_screener.strategies.definitions import MVP_STRATEGIES
from stock_screener.strategies.registry import StrategyRegistry


def create_strategy_registry() -> StrategyRegistry:
    """Compose the approved MVP strategy definitions explicitly."""

    return StrategyRegistry(MVP_STRATEGIES)


__all__ = ["MVP_STRATEGIES", "StrategyRegistry", "create_strategy_registry"]
