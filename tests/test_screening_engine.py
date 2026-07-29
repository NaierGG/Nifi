"""Deterministic staged screening, missingness, and partial-result tests."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from stock_screener.application.context import SessionState
from stock_screener.application.filters import FilterService
from stock_screener.application.strategies import StrategyService
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import ProviderCapabilityError, ScreeningDeadlineError
from stock_screener.domain.market_data import (
    HistoricalPriceBar,
    HistoricalPriceSeries,
    HistoryAdjustmentStatus,
    ProviderDiagnostic,
    ProviderDiagnosticCode,
    ProviderFetchResult,
    ProviderFetchStatus,
    ProviderUniversePage,
)
from stock_screener.domain.providers import (
    ProviderCapabilities,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
)
from stock_screener.domain.screening import (
    CandidateDisposition,
    MissingDataPolicy,
    ScreeningRequest,
    ScreeningStatus,
)
from stock_screener.domain.stocks import TechnicalMetrics
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.screening import ScreeningEngine
from stock_screener.strategies import create_strategy_registry

NOW = datetime(2026, 7, 21, 20, tzinfo=UTC)
REQUEST_ID = UUID("11111111-1111-1111-1111-111111111111")
RUN_ID = UUID("22222222-2222-2222-2222-222222222222")


def _state_for(strategy_name: str) -> tuple[SessionState, StrategyDefinition]:
    strategies = create_strategy_registry()
    definition = strategies.get(strategy_name)
    state = (
        StrategyService(strategies, create_metric_registry()).load(SessionState(), definition).state
    )
    return state, definition


def _run_strategy(strategy_name: str):  # type: ignore[no-untyped-def]
    state, definition = _state_for(strategy_name)
    provider = DemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        capability_version="1",
        universe_id="demo-us-equities",
        strategy_id=definition.strategy_id,
        strategy_version=definition.version,
        score_name=definition.scoring.score_name,
        score_version=definition.scoring.score_version,
        filters=state.active_filters,
        sort=definition.default_sort,
        columns=definition.default_result_columns,
    )
    return ScreeningEngine(create_metric_registry()).run(
        provider,
        None,
        provider.capabilities(),
        request,
        definition,
        run_id=RUN_ID,
    )


@pytest.mark.parametrize(
    ("strategy", "symbols"),
    [
        ("rapid", ("MOVE",)),
        ("volume", ("MOVE",)),
        ("breakout", ("MOVE",)),
        ("value", ("VALU",)),
        ("growth", ("GROW",)),
        ("quality", ("ORDN",)),
    ],
)
def test_every_scored_mvp_strategy_has_deterministic_demo_matches(
    strategy: str,
    symbols: tuple[str, ...],
) -> None:
    first = _run_strategy(strategy)
    second = _run_strategy(strategy)

    assert tuple(item.stock.identity.symbol for item in first.matches) == symbols
    assert first == second
    assert all(item.score is not None for item in first.matches)
    assert all(item.match_reasons for item in first.matches)
    assert all(
        item.score_name is not None and item.score_version == "1.0.0" for item in first.matches
    )
    assert all(item.top_reasons for item in first.matches)
    assert all(item.source_timestamps for item in first.matches)
    assert first.request.strategy_version == "1.0.0"
    assert first.request.score_version == "1.0.0"
    assert first.request.indicator_version == "local-indicators-v2"
    assert first.request.risk_warning_version == "risk-warnings-v1"


def test_provider_returning_zero_stocks_is_a_completed_empty_result() -> None:
    class EmptyUniverseProvider(DemoProvider):
        def security_universe(
            self,
            request: ProviderUniverseRequest,
            credential: SecretValue | None,
        ) -> ProviderUniversePage:
            del request, credential
            return ProviderUniversePage(
                provider_id="demo",
                securities=(),
                next_cursor=None,
                is_complete=True,
            )

    state, definition = _state_for("custom")
    provider = EmptyUniverseProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        capability_version="demo-v1",
        universe_id="demo-us-equities",
        strategy_id=definition.strategy_id,
        strategy_version=definition.version,
        filters=state.active_filters,
        sort=definition.default_sort,
        columns=definition.default_result_columns,
    )

    result = ScreeningEngine(create_metric_registry()).run(
        provider,
        None,
        provider.capabilities(),
        request,
        definition,
        run_id=RUN_ID,
    )

    assert result.status is ScreeningStatus.COMPLETED
    assert result.counts.universe == 0
    assert result.counts.matched == 0
    assert result.matches == ()


def test_custom_uses_only_user_filters_and_stable_symbol_order() -> None:
    result = _run_strategy("custom")

    assert tuple(item.stock.identity.symbol for item in result.matches) == (
        "GROW",
        "ILLI",
        "LOSS",
        "MISS",
        "MOVE",
        "ORDN",
        "PENY",
        "STAL",
        "VALU",
    )
    assert all(item.score is None for item in result.matches)
    assert all(item.score_coverage == 0 for item in result.matches)


@pytest.mark.parametrize(
    ("policy", "matched", "disposition", "count"),
    [
        (MissingDataPolicy.EXCLUDE, 2, CandidateDisposition.EXCLUDED_MISSING, 7),
        (MissingDataPolicy.INCLUDE, 9, CandidateDisposition.MATCHED_WITH_MISSING, 7),
        (MissingDataPolicy.SHOW, 2, CandidateDisposition.SHOWN_MISSING, 7),
    ],
)
def test_missing_data_policies_have_distinct_auditable_behavior(
    policy: MissingDataPolicy,
    matched: int,
    disposition: CandidateDisposition,
    count: int,
) -> None:
    metrics = create_metric_registry()
    filters = (
        FilterService(metrics).add(SessionState(), ("trailing_pe", "<=", "20")).state.active_filters
    )
    strategy = create_strategy_registry().get("custom")
    provider = DemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id="custom",
        strategy_version=strategy.version,
        filters=filters,
        missing_data_policy=policy,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
    )

    result = ScreeningEngine(metrics).run(
        provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
    )

    assert result.counts.matched == matched
    assert sum(item.disposition is disposition for item in result.candidate_audits) == count
    if policy is MissingDataPolicy.INCLUDE:
        assert any(
            "MISSING_DATA_INCLUDED" in {warning.code for warning in item.risk_warnings}
            for item in result.matches
        )


def test_stale_metric_is_excluded_unless_explicitly_allowed() -> None:
    metrics = create_metric_registry()
    state = FilterService(metrics).add(SessionState(), ("price", ">", "10")).state
    strategy = create_strategy_registry().get("custom")
    provider = DemoProvider()

    def execute(allow_stale: bool):  # type: ignore[no-untyped-def]
        request = ScreeningRequest(
            request_id=REQUEST_ID,
            requested_at=NOW,
            provider_id="demo",
            filters=state.active_filters,
            allow_stale=allow_stale,
            columns=strategy.default_result_columns,
            sort=strategy.default_sort,
        )
        return ScreeningEngine(metrics).run(
            provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
        )

    excluded = execute(False)
    included = execute(True)

    assert "STAL" not in {item.stock.identity.symbol for item in excluded.matches}
    stale_match = next(item for item in included.matches if item.stock.identity.symbol == "STAL")
    assert "STALE_DATA_USED" in {item.code for item in stale_match.risk_warnings}


def test_negative_earnings_never_satisfy_undervalued_positive_pe_filter() -> None:
    result = _run_strategy("value")
    loss = next(item for item in result.candidate_audits if item.identity.symbol == "LOSS")

    assert loss.disposition is CandidateDisposition.EXCLUDED_MISSING
    assert "LOSS" not in {item.stock.identity.symbol for item in result.matches}


class TrackingDemoProvider(DemoProvider):
    def __init__(self) -> None:
        self.fetch_requests: list[ProviderFetchRequest] = []
        self.universe_calls = 0

    def security_universe(
        self,
        request: ProviderUniverseRequest,
        credential: SecretValue | None,
    ) -> ProviderUniversePage:
        self.universe_calls += 1
        return super().security_universe(request, credential)

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        self.fetch_requests.append(request)
        return super().fetch_records(request, credential)


def test_run_scoped_memo_reuses_complete_cheap_records_for_enrichment() -> None:
    metrics = create_metric_registry()
    service = FilterService(metrics)
    state = service.add(SessionState(), ("price", ">=", "30")).state
    state = service.add(state, ("roe", ">=", "10%")).state
    strategy = create_strategy_registry().get("custom")
    provider = TrackingDemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        filters=state.active_filters,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
    )

    result = ScreeningEngine(metrics).run(
        provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
    )

    assert len(provider.fetch_requests) == 1
    assert len(provider.fetch_requests[0].symbols) == 9
    assert provider.fetch_requests[0].required_metrics == frozenset({"price"})
    assert tuple(item.stock.identity.symbol for item in result.matches) == ("GROW", "ORDN", "VALU")


def test_total_run_budget_stops_before_data_acquisition() -> None:
    state, strategy = _state_for("rapid")
    provider = TrackingDemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.version,
        filters=state.active_filters,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
        run_budget_seconds=1,
    )
    times = iter((0.0, 1.0))

    with pytest.raises(ScreeningDeadlineError) as raised:
        ScreeningEngine(
            create_metric_registry(),
            monotonic_clock=lambda: next(times),
        ).run(
            provider,
            None,
            provider.capabilities(),
            request,
            strategy,
            run_id=RUN_ID,
        )

    assert raised.value.code == "E_RUN_DEADLINE"
    assert raised.value.context == {"stage": "preflight"}
    assert provider.fetch_requests == []


class NarrowProvider(TrackingDemoProvider):
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_id="demo",
            capability_version="narrow",
            features=frozenset({ProviderFeature.SECURITY_UNIVERSE}),
            supported_metrics=frozenset({"symbol"}),
            universes=("demo-us-equities",),
        )


def test_capability_mismatch_stops_before_universe_or_fetch_calls() -> None:
    state, strategy = _state_for("growth")
    provider = NarrowProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.version,
        filters=state.active_filters,
    )

    with pytest.raises(ProviderCapabilityError, match="feature:financial_statements"):
        ScreeningEngine(create_metric_registry()).run(
            provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
        )
    assert provider.universe_calls == 0
    assert provider.fetch_requests == []


def test_strategy_availability_uses_the_run_preflight_metric_rules() -> None:
    strategies = create_strategy_registry()
    service = StrategyService(strategies, create_metric_registry())
    provider = DemoProvider()
    capabilities = provider.capabilities().model_copy(
        update={"supported_metrics": frozenset({"price"})}
    )

    missing = service.unavailable_requirements(strategies.get("rapid"), capabilities)

    assert "metric:daily_change_pct" in missing
    assert "metric:volume" in missing
    assert "metric:dollar_volume" in missing
    assert "metric:relative_volume" not in missing


class PartialDemoProvider(DemoProvider):
    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        result = super().fetch_records(request, credential)
        diagnostic = ProviderDiagnostic(
            provider_id="demo",
            code=ProviderDiagnosticCode.PROVIDER_FAILURE,
            message="One optional synthetic endpoint was unavailable.",
        )
        return result.model_copy(
            update={
                "status": ProviderFetchStatus.PARTIAL,
                "diagnostics": (*result.diagnostics, diagnostic),
            }
        )


def test_partial_provider_data_returns_ranked_partial_result() -> None:
    state, strategy = _state_for("rapid")
    provider = PartialDemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.version,
        filters=state.active_filters,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
    )

    result = ScreeningEngine(create_metric_registry()).run(
        provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
    )

    assert result.status is ScreeningStatus.PARTIAL
    assert tuple(item.stock.identity.symbol for item in result.matches) == ("MOVE",)
    assert "provider_failure" in result.diagnostics[0]


class HistoryDerivedDemoProvider(TrackingDemoProvider):
    def capabilities(self) -> ProviderCapabilities:
        base = super().capabilities()
        return base.model_copy(
            update={
                "supported_metrics": base.supported_metrics
                - frozenset(
                    {
                        "sma20",
                        "sma50",
                        "sma200",
                        "rsi14",
                        "atr14_pct",
                        "high_20d_breakout",
                        "high_52w_breakout",
                        "relative_volume",
                    }
                )
            }
        )

    def fetch_records(
        self,
        request: ProviderFetchRequest,
        credential: SecretValue | None,
    ) -> ProviderFetchResult:
        result = super().fetch_records(request, credential)
        records = tuple(
            item.model_copy(update={"technical": TechnicalMetrics()}) for item in result.records
        )
        if not request.include_history:
            return result.model_copy(update={"records": records})
        latest = date(2026, 7, 21)
        chronological = [Decimal("100")]
        for index in range(1, 201):
            chronological.append(
                chronological[-1] + (Decimal("2") if index % 2 == 0 else Decimal("-1"))
            )
        closes = tuple(reversed(chronological))
        bars = tuple(
            HistoricalPriceBar(
                session_date=latest - timedelta(days=index),
                open=close,
                high=close + Decimal("0.25"),
                low=close - Decimal("0.25"),
                close=close,
                volume=1_000_000,
            )
            for index, close in enumerate(closes)
        )
        histories = tuple(
            HistoricalPriceSeries(
                provider_id="demo",
                symbol=item.identity.symbol,
                currency="USD",
                adjustment_status=HistoryAdjustmentStatus.SPLIT_ADJUSTED,
                bars=(
                    bars[0].model_copy(
                        update={
                            "volume": 2_000_000 if item.identity.symbol == "MOVE" else 1_000_000
                        }
                    ),
                    *bars[1:],
                ),
                observed_at=NOW,
            )
            for item in records
        )
        return result.model_copy(update={"records": records, "histories": histories})


def test_engine_requests_history_and_calculates_unavailable_technical_metrics() -> None:
    state, strategy = _state_for("breakout")
    provider = HistoryDerivedDemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.version,
        filters=state.active_filters,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
    )

    result = ScreeningEngine(create_metric_registry()).run(
        provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
    )

    assert provider.fetch_requests[-1].include_history
    assert tuple(item.stock.identity.symbol for item in result.matches) == ("MOVE",)
    match = result.matches[0]
    assert match.stock.technical.sma200 is not None
    assert match.stock.technical.high_20d_breakout is not None
    assert match.stock.technical.atr14 is None
    assert match.stock.market.relative_volume is not None
    assert match.stock.market.relative_volume.value == Decimal("2")
    assert match.stock.market.relative_volume.derivation_version == "local-indicators-v2"
    assert match.score_coverage == Decimal("1.0000")


def test_match_explanation_exposes_failed_optional_score_criteria_and_provenance() -> None:
    strategy = create_strategy_registry().get("rapid").model_copy(update={"default_filters": ()})
    provider = DemoProvider()
    request = ScreeningRequest(
        request_id=REQUEST_ID,
        requested_at=NOW,
        provider_id="demo",
        strategy_id=strategy.strategy_id,
        strategy_version=strategy.version,
        score_name=strategy.scoring.score_name,
        score_version=strategy.scoring.score_version,
        columns=strategy.default_result_columns,
        sort=strategy.default_sort,
    )

    result = ScreeningEngine(create_metric_registry()).run(
        provider, None, provider.capabilities(), request, strategy, run_id=RUN_ID
    )
    ordinary = next(item for item in result.matches if item.stock.identity.symbol == "ORDN")

    assert {item.code for item in ordinary.failed_optional_filters} == {
        "DAILY_MOVE",
        "RELATIVE_VOLUME",
    }
    assert ordinary.top_reasons[0].code == "SCORE_ABSOLUTE_VOLUME"
    assert ordinary.missing_metric_names == ("dollar_volume",)
    assert ordinary.stale_metric_names == ()
    price_source = next(item for item in ordinary.source_timestamps if item.metric_name == "price")
    assert price_source.source_provider == "demo"
    assert price_source.as_of == NOW
