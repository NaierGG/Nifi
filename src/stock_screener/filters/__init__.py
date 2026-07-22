"""Canonical metric registry, filter parser, validation, and evaluation."""

from stock_screener.filters.evaluator import PredicateResult, evaluate_all, evaluate_condition
from stock_screener.filters.parser import parse_filter_condition
from stock_screener.filters.registry import (
    MVP_METRICS,
    MetricCategory,
    MetricDefinition,
    MetricRegistry,
    create_metric_registry,
)

__all__ = [
    "MVP_METRICS",
    "MetricCategory",
    "MetricDefinition",
    "MetricRegistry",
    "PredicateResult",
    "create_metric_registry",
    "evaluate_all",
    "evaluate_condition",
    "parse_filter_condition",
]
