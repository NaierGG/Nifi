"""Staged provider-independent local screening engine."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from time import monotonic
from uuid import UUID

from stock_screener.application.ports import MarketDataProvider
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import (
    ApplicationError,
    ProviderCapabilityError,
    ProviderRequestError,
)
from stock_screener.domain.filters import FilterCondition, FilterOperator
from stock_screener.domain.market_data import HistoricalPriceSeries, ProviderFetchStatus
from stock_screener.domain.observations import FreshnessStatus, MetricObservation, MissingDataReason
from stock_screener.domain.providers import (
    ProviderCapabilities,
    ProviderFeature,
    ProviderFetchRequest,
    ProviderUniverseRequest,
)
from stock_screener.domain.screening import (
    CandidateAudit,
    CandidateDisposition,
    FailedOptionalFilter,
    FilterEvaluation,
    FilterEvaluationOutcome,
    MatchReason,
    MetricSourceTimestamp,
    MissingDataPolicy,
    PipelineStageCount,
    ScreeningCounts,
    ScreeningMatch,
    ScreeningRequest,
    ScreeningResult,
    ScreeningStatus,
)
from stock_screener.domain.stocks import SecurityIdentity, StockRecord
from stock_screener.domain.strategies import StrategyDefinition, StrategyWarningRule
from stock_screener.domain.warnings import RiskSeverity, RiskWarning
from stock_screener.filters.evaluator import PredicateResult, evaluate_condition
from stock_screener.filters.registry import MetricCategory, MetricRegistry
from stock_screener.indicators import (
    DERIVED_MARKET_METRICS,
    DERIVED_METRICS,
    DERIVED_TECHNICAL_METRICS,
    add_required_indicators,
)
from stock_screener.risk import evaluate_risk_warnings
from stock_screener.scoring import ScoreResult, score_record
from stock_screener.screening.deadline import RunDeadline
from stock_screener.screening.metrics import (
    FUNDAMENTAL_METRICS,
    IDENTITY_METRICS,
    MARKET_METRICS,
    TECHNICAL_METRICS,
    identity_value,
    merge_records,
    observation_for,
    observations_for,
)
from stock_screener.screening.session_cache import SessionMemoizingProvider

MAX_UNIVERSE = 10_000
UNIVERSE_PAGE_SIZE = 1_000
FETCH_BATCH_SIZE = 250


@dataclass(slots=True)
class _Candidate:
    identity: SecurityIdentity
    record: StockRecord
    evaluations: list[FilterEvaluation] = field(default_factory=list)
    included_missing: bool = False


@dataclass(frozen=True, slots=True)
class _FetchBundle:
    records: dict[str, StockRecord]
    histories: dict[str, HistoricalPriceSeries]
    diagnostics: tuple[str, ...]
    partial: bool


def missing_capability_requirements(
    strategy: StrategyDefinition,
    capabilities: ProviderCapabilities,
    *,
    filter_metric_names: Iterable[str],
    universe_id: str | None = None,
) -> tuple[str, ...]:
    """Return canonical capability gaps using the same rules as run preflight."""

    missing = [
        f"feature:{feature.value}"
        for feature in sorted(strategy.required_capabilities - capabilities.features)
    ]
    if universe_id is not None and universe_id not in capabilities.universes:
        missing.append(f"universe:{universe_id}")
    history_available = {
        ProviderFeature.HISTORICAL_PRICES,
        ProviderFeature.TECHNICAL_INPUT_DATA,
    }.issubset(capabilities.features)
    required_filter_metrics = dict.fromkeys(filter_metric_names)
    for metric_name in required_filter_metrics:
        if (
            metric_name in IDENTITY_METRICS
            and ProviderFeature.SECURITY_UNIVERSE in capabilities.features
        ):
            continue
        if capabilities.supports_metric(metric_name):
            continue
        if metric_name in DERIVED_METRICS and history_available:
            continue
        missing.append(f"metric:{metric_name}")
    return tuple(missing)


def preflight_capabilities(
    request: ScreeningRequest,
    strategy: StrategyDefinition,
    capabilities: ProviderCapabilities,
) -> None:
    """Reject unavailable required features/filters before universe acquisition."""

    missing = missing_capability_requirements(
        strategy,
        capabilities,
        filter_metric_names=(item.metric_name for item in request.filters if item.enabled),
        universe_id=request.universe_id,
    )
    if missing:
        raise ProviderCapabilityError(missing)


class ScreeningEngine:
    """Execute deterministic staged screens against the canonical provider port."""

    def __init__(
        self,
        metric_registry: MetricRegistry,
        *,
        monotonic_clock: Callable[[], float] = monotonic,
    ) -> None:
        self._metrics = metric_registry
        self._monotonic = monotonic_clock

    def run(
        self,
        provider: MarketDataProvider,
        credential: SecretValue | None,
        capabilities: ProviderCapabilities,
        request: ScreeningRequest,
        strategy: StrategyDefinition,
        *,
        run_id: UUID,
    ) -> ScreeningResult:
        """Execute all stages after a no-data-call capability preflight."""

        preflight_capabilities(request, strategy, capabilities)
        deadline = RunDeadline.start(request.run_budget_seconds, self._monotonic)
        deadline.check("preflight")
        provider = SessionMemoizingProvider(provider)
        identities, diagnostics, partial = self._build_universe(
            provider, credential, request, deadline
        )
        candidates = [
            _Candidate(identity=item, record=StockRecord(identity=item)) for item in identities
        ]
        audits: list[CandidateAudit] = []
        stages = [PipelineStageCount(stage="eligible_universe", candidates=len(candidates))]

        candidates = self._apply_group(
            candidates,
            self._filters_for(request, MetricCategory.IDENTITY),
            request,
            audits,
            deadline,
        )
        stages.append(PipelineStageCount(stage="identity_filters", candidates=len(candidates)))

        required_metrics = self._required_metrics(request, strategy)
        cheap_metrics = frozenset(required_metrics & MARKET_METRICS)
        derive_market_metrics = frozenset(
            metric
            for metric in cheap_metrics & DERIVED_MARKET_METRICS
            if not capabilities.supports_metric(metric)
        )
        market_histories: dict[str, HistoricalPriceSeries] = {}
        if candidates and cheap_metrics:
            cheap = self._fetch(
                provider,
                credential,
                tuple(item.identity.symbol for item in candidates),
                required_metrics=cheap_metrics - derive_market_metrics,
                include_history=bool(derive_market_metrics),
                history_from=(
                    request.requested_at - timedelta(days=60) if derive_market_metrics else None
                ),
                history_to=request.requested_at if derive_market_metrics else None,
                refresh=request.refresh,
                deadline=deadline,
            )
            partial = partial or cheap.partial
            diagnostics += cheap.diagnostics
            market_histories = cheap.histories
            candidates = self._attach_records(candidates, cheap.records, audits)
            for candidate in candidates:
                history = market_histories.get(candidate.identity.symbol)
                if history is not None:
                    candidate.record = add_required_indicators(
                        candidate.record,
                        history,
                        derive_market_metrics,
                    )
        candidates = self._apply_group(
            candidates,
            self._filters_for(request, MetricCategory.PRICE_LIQUIDITY),
            request,
            audits,
            deadline,
        )
        stages.append(
            PipelineStageCount(stage="market_liquidity_filters", candidates=len(candidates))
        )

        additional_metrics = frozenset(required_metrics & (FUNDAMENTAL_METRICS | TECHNICAL_METRICS))
        histories: dict[str, HistoricalPriceSeries] = {}
        derive_metrics: frozenset[str] = frozenset()
        if candidates and additional_metrics:
            derive_metrics = frozenset(
                metric
                for metric in additional_metrics & DERIVED_TECHNICAL_METRICS
                if not capabilities.supports_metric(metric)
            )
            enriched = self._fetch(
                provider,
                credential,
                tuple(item.identity.symbol for item in candidates),
                required_metrics=additional_metrics,
                include_statements=(
                    ProviderFeature.FINANCIAL_STATEMENTS in strategy.required_capabilities
                ),
                include_history=bool(derive_metrics),
                history_from=(
                    request.requested_at - timedelta(days=400) if derive_metrics else None
                ),
                history_to=request.requested_at if derive_metrics else None,
                refresh=request.refresh,
                deadline=deadline,
            )
            partial = partial or enriched.partial
            diagnostics += enriched.diagnostics
            histories = enriched.histories
            candidates = self._merge_enrichment(candidates, enriched.records)
            for candidate in candidates:
                market_history = market_histories.get(candidate.identity.symbol)
                if market_history is not None:
                    candidate.record = add_required_indicators(
                        candidate.record,
                        market_history,
                        derive_market_metrics,
                    )
        stages.append(PipelineStageCount(stage="additional_data", candidates=len(candidates)))

        fundamental_filters = tuple(
            condition
            for condition in request.filters
            if condition.enabled
            and self._metrics.resolve(condition.metric_name).category
            in {
                MetricCategory.VALUATION,
                MetricCategory.PROFITABILITY_GROWTH,
                MetricCategory.FINANCIAL_STABILITY,
            }
        )
        candidates = self._apply_group(candidates, fundamental_filters, request, audits, deadline)
        stages.append(PipelineStageCount(stage="fundamental_filters", candidates=len(candidates)))

        for index, candidate in enumerate(candidates):
            if index % FETCH_BATCH_SIZE == 0:
                deadline.check("technical_calculation")
            history = histories.get(candidate.identity.symbol)
            if history is not None:
                candidate.record = add_required_indicators(
                    candidate.record,
                    history,
                    derive_metrics,
                )
        stages.append(PipelineStageCount(stage="technical_calculation", candidates=len(candidates)))
        candidates = self._apply_group(
            candidates,
            self._filters_for(request, MetricCategory.TECHNICAL),
            request,
            audits,
            deadline,
        )
        stages.append(PipelineStageCount(stage="technical_filters", candidates=len(candidates)))

        unranked: list[ScreeningMatch] = []
        for index, candidate in enumerate(candidates):
            if index % FETCH_BATCH_SIZE == 0:
                deadline.check("scoring")
            score = score_record(
                candidate.record,
                strategy.scoring,
                allow_stale=request.allow_stale,
            )
            warnings = self._warnings(
                candidate,
                strategy,
                score.coverage,
                request,
                capabilities,
                required_metrics,
            )
            disposition = (
                CandidateDisposition.MATCHED_WITH_MISSING
                if candidate.included_missing
                else CandidateDisposition.MATCHED
            )
            audits.append(
                CandidateAudit(
                    identity=candidate.identity,
                    disposition=disposition,
                    evaluations=tuple(candidate.evaluations),
                )
            )
            unranked.append(
                ScreeningMatch(
                    rank=1,
                    stock=candidate.record,
                    score_name=score.name,
                    score_version=score.version,
                    score=score.score,
                    score_coverage=score.coverage,
                    matched_filter_ids=tuple(
                        item.filter_id
                        for item in candidate.evaluations
                        if item.outcome is FilterEvaluationOutcome.PASSED
                    ),
                    match_reasons=tuple(
                        item.message for item in self._top_reasons(candidate, score)
                    ),
                    failed_optional_filters=self._failed_optional_filters(score),
                    top_reasons=self._top_reasons(candidate, score),
                    missing_metric_names=self._missing_metrics(candidate.record, score),
                    stale_metric_names=self._stale_metrics(candidate.record),
                    source_timestamps=self._source_timestamps(candidate.record),
                    filter_evaluations=tuple(candidate.evaluations),
                    score_contributions=score.contributions,
                    risk_warnings=warnings,
                )
            )
        ranked = self._rank(unranked, scored=bool(strategy.scoring.factors))
        returned = ranked[: request.limit]
        stages.append(PipelineStageCount(stage="scored_ranked", candidates=len(ranked)))
        return ScreeningResult(
            run_id=run_id,
            request=request,
            status=ScreeningStatus.PARTIAL if partial else ScreeningStatus.COMPLETED,
            completed_at=request.requested_at,
            matches=returned,
            candidate_audits=tuple(
                sorted(audits, key=lambda item: (item.identity.symbol, item.identity.instrument_id))
            ),
            counts=self._counts(len(identities), audits, len(ranked), len(returned)),
            stage_counts=tuple(stages),
            diagnostics=diagnostics,
        )

    def _build_universe(
        self,
        provider: MarketDataProvider,
        credential: SecretValue | None,
        request: ScreeningRequest,
        deadline: RunDeadline,
    ) -> tuple[tuple[SecurityIdentity, ...], tuple[str, ...], bool]:
        securities: list[SecurityIdentity] = []
        diagnostics: list[str] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        partial = False
        while len(securities) < MAX_UNIVERSE:
            deadline.check("eligible_universe")
            try:
                page = provider.security_universe(
                    ProviderUniverseRequest(
                        universe_id=request.universe_id,
                        cursor=cursor,
                        filters=tuple(item for item in request.filters if item.enabled),
                        limit=min(UNIVERSE_PAGE_SIZE, MAX_UNIVERSE - len(securities)),
                        refresh=request.refresh,
                    ),
                    credential,
                )
            except ApplicationError:
                if not securities:
                    raise
                partial = True
                diagnostics.append(
                    "provider_failure: universe acquisition stopped after a partial page"
                )
                break
            except Exception:
                if not securities:
                    raise ProviderRequestError from None
                partial = True
                diagnostics.append(
                    "provider_failure: universe acquisition stopped after a partial page"
                )
                break
            if page.provider_id != provider.descriptor().provider_id:
                raise ProviderRequestError
            securities.extend(page.securities)
            diagnostics.extend(
                self._diagnostic_text(item.code.value, item.symbol, item.message)
                for item in page.diagnostics
            )
            partial = partial or bool(page.diagnostics)
            if page.is_complete:
                break
            if page.next_cursor is None or page.next_cursor in seen_cursors:
                raise ProviderRequestError
            seen_cursors.add(page.next_cursor)
            cursor = page.next_cursor
        if len(securities) >= MAX_UNIVERSE and cursor is not None:
            partial = True
            diagnostics.append("safety_limit: universe was truncated at 10000 securities")
        unique: dict[str, SecurityIdentity] = {}
        for item in securities:
            unique.setdefault(item.symbol, item)
        if len(unique) != len(securities):
            partial = True
            diagnostics.append("duplicate_symbol: duplicate provider symbols were de-duplicated")
        return (
            tuple(sorted(unique.values(), key=lambda item: (item.symbol, item.instrument_id))),
            tuple(diagnostics),
            partial,
        )

    def _fetch(
        self,
        provider: MarketDataProvider,
        credential: SecretValue | None,
        symbols: tuple[str, ...],
        *,
        required_metrics: frozenset[str],
        include_statements: bool = False,
        include_history: bool = False,
        history_from: datetime | None = None,
        history_to: datetime | None = None,
        refresh: bool = False,
        deadline: RunDeadline,
    ) -> _FetchBundle:
        records: dict[str, StockRecord] = {}
        histories: dict[str, HistoricalPriceSeries] = {}
        diagnostics: list[str] = []
        partial = False
        for start in range(0, len(symbols), FETCH_BATCH_SIZE):
            deadline.check("provider_fetch")
            batch = symbols[start : start + FETCH_BATCH_SIZE]
            try:
                result = provider.fetch_records(
                    ProviderFetchRequest(
                        symbols=batch,
                        required_metrics=required_metrics,
                        include_statements=include_statements,
                        include_history=include_history,
                        history_from=history_from,
                        history_to=history_to,
                        refresh=refresh,
                    ),
                    credential,
                )
            except ApplicationError:
                if not records:
                    raise
                partial = True
                diagnostics.append("provider_failure: later data batch was not completed")
                break
            except Exception:
                if not records:
                    raise ProviderRequestError from None
                partial = True
                diagnostics.append("provider_failure: later data batch was not completed")
                break
            if result.provider_id != provider.descriptor().provider_id:
                raise ProviderRequestError
            if result.status is ProviderFetchStatus.FAILED and not records:
                raise ProviderRequestError
            partial = partial or result.status is not ProviderFetchStatus.COMPLETE
            records.update((item.identity.symbol, item) for item in result.records)
            histories.update((item.symbol, item) for item in result.histories)
            diagnostics.extend(
                self._diagnostic_text(item.code.value, item.symbol, item.message)
                for item in result.diagnostics
            )
        return _FetchBundle(records, histories, tuple(diagnostics), partial)

    def _apply_group(
        self,
        candidates: list[_Candidate],
        conditions: tuple[FilterCondition, ...],
        request: ScreeningRequest,
        audits: list[CandidateAudit],
        deadline: RunDeadline,
    ) -> list[_Candidate]:
        if not conditions:
            return candidates
        survivors: list[_Candidate] = []
        for index, candidate in enumerate(candidates):
            if index % FETCH_BATCH_SIZE == 0:
                deadline.check("filter_evaluation")
            evaluations = [self._evaluate(candidate.record, item, request) for item in conditions]
            candidate.evaluations.extend(evaluations)
            if any(item.outcome is FilterEvaluationOutcome.FAILED for item in evaluations):
                audits.append(self._audit(candidate, CandidateDisposition.FAILED_FILTER))
                continue
            unknown = any(
                item.outcome
                in {
                    FilterEvaluationOutcome.METRIC_UNAVAILABLE,
                    FilterEvaluationOutcome.METRIC_STALE,
                }
                for item in evaluations
            )
            if unknown and request.missing_data_policy is not MissingDataPolicy.INCLUDE:
                disposition = (
                    CandidateDisposition.SHOWN_MISSING
                    if request.missing_data_policy is MissingDataPolicy.SHOW
                    else CandidateDisposition.EXCLUDED_MISSING
                )
                audits.append(self._audit(candidate, disposition))
                continue
            candidate.included_missing = candidate.included_missing or unknown
            survivors.append(candidate)
        return survivors

    def _evaluate(
        self,
        record: StockRecord,
        condition: FilterCondition,
        request: ScreeningRequest,
    ) -> FilterEvaluation:
        definition = self._metrics.resolve(condition.metric_name)
        observation = observation_for(record, condition.metric_name)
        if condition.metric_name in IDENTITY_METRICS:
            value = identity_value(record, condition.metric_name)
            if value is not None:
                observation = MetricObservation(
                    metric_name=condition.metric_name,
                    value=value,
                    source_provider=request.provider_id or "unknown",
                    as_of=request.requested_at,
                    observed_at=request.requested_at,
                    freshness_status=FreshnessStatus.AVAILABLE,
                )
        if observation is None or observation.value is None:
            return FilterEvaluation(
                filter_id=condition.id,
                metric_name=condition.metric_name,
                outcome=FilterEvaluationOutcome.METRIC_UNAVAILABLE,
                freshness_status=observation.freshness_status if observation is not None else None,
                missing_reason=(
                    observation.missing_reason
                    if observation is not None
                    else MissingDataReason.NOT_PROVIDED
                ),
            )
        used_stale = observation.freshness_status is FreshnessStatus.STALE
        if used_stale and not request.allow_stale:
            return FilterEvaluation(
                filter_id=condition.id,
                metric_name=condition.metric_name,
                outcome=FilterEvaluationOutcome.METRIC_STALE,
                freshness_status=FreshnessStatus.STALE,
            )
        evaluated = observation
        if used_stale:
            evaluated = observation.model_copy(
                update={"freshness_status": FreshnessStatus.AVAILABLE}
            )
        result = evaluate_condition(condition, evaluated, definition)
        if result is PredicateResult.UNKNOWN:
            return FilterEvaluation(
                filter_id=condition.id,
                metric_name=condition.metric_name,
                outcome=FilterEvaluationOutcome.METRIC_UNAVAILABLE,
                freshness_status=observation.freshness_status,
                missing_reason=MissingDataReason.INVALID_SOURCE_VALUE,
                used_stale_value=used_stale,
            )
        return FilterEvaluation(
            filter_id=condition.id,
            metric_name=condition.metric_name,
            outcome=(
                FilterEvaluationOutcome.PASSED
                if result is PredicateResult.PASS
                else FilterEvaluationOutcome.FAILED
            ),
            freshness_status=observation.freshness_status,
            used_stale_value=used_stale,
        )

    def _attach_records(
        self,
        candidates: list[_Candidate],
        records: dict[str, StockRecord],
        audits: list[CandidateAudit],
    ) -> list[_Candidate]:
        attached: list[_Candidate] = []
        for candidate in candidates:
            record = records.get(candidate.identity.symbol)
            if record is None:
                audits.append(self._audit(candidate, CandidateDisposition.DATA_FAILED))
                continue
            candidate.record = merge_records(candidate.record, record)
            attached.append(candidate)
        return attached

    @staticmethod
    def _merge_enrichment(
        candidates: list[_Candidate],
        records: dict[str, StockRecord],
    ) -> list[_Candidate]:
        for candidate in candidates:
            update = records.get(candidate.identity.symbol)
            if update is not None:
                candidate.record = merge_records(candidate.record, update)
        return candidates

    def _filters_for(
        self,
        request: ScreeningRequest,
        category: MetricCategory,
    ) -> tuple[FilterCondition, ...]:
        return tuple(
            item
            for item in request.filters
            if item.enabled and self._metrics.resolve(item.metric_name).category is category
        )

    @staticmethod
    def _required_metrics(
        request: ScreeningRequest,
        strategy: StrategyDefinition,
    ) -> frozenset[str]:
        return frozenset(
            {item.metric_name for item in request.filters if item.enabled}
            | set(strategy.required_metric_names)
        )

    def _warnings(
        self,
        candidate: _Candidate,
        strategy: StrategyDefinition,
        coverage: Decimal,
        request: ScreeningRequest,
        capabilities: ProviderCapabilities,
        required_metrics: frozenset[str],
    ) -> tuple[RiskWarning, ...]:
        warnings = list(
            evaluate_risk_warnings(
                candidate.record,
                capabilities,
                relevant_metrics=required_metrics,
                relevant_features=strategy.required_capabilities,
            )
        )
        warnings.extend(
            RiskWarning(
                code=rule.code,
                severity=rule.severity,
                message=rule.message,
                metric_names=(rule.metric_name,),
                rule_version=f"strategy-{strategy.strategy_id}-{strategy.version}",
            )
            for rule in strategy.warning_rules
            if self._warning_matches(candidate.record, rule, request.allow_stale)
        )
        stale_metrics = tuple(
            sorted({item.metric_name for item in candidate.evaluations if item.used_stale_value})
        )
        if stale_metrics:
            warnings.append(
                RiskWarning(
                    code="STALE_DATA_USED",
                    severity=RiskSeverity.CAUTION,
                    message="One or more stale observations were explicitly allowed.",
                    metric_names=stale_metrics,
                    rule_version="screening-missing-policy-v1",
                )
            )
        missing_metrics = tuple(
            sorted(
                {
                    item.metric_name
                    for item in candidate.evaluations
                    if item.outcome
                    in {
                        FilterEvaluationOutcome.METRIC_UNAVAILABLE,
                        FilterEvaluationOutcome.METRIC_STALE,
                    }
                }
            )
        )
        if missing_metrics:
            warnings.append(
                RiskWarning(
                    code="MISSING_DATA_INCLUDED",
                    severity=RiskSeverity.CAUTION,
                    message="The match was included despite unevaluable filters.",
                    metric_names=missing_metrics,
                    rule_version="screening-missing-policy-v1",
                )
            )
        if strategy.scoring.factors and coverage < strategy.scoring.minimum_coverage:
            warnings.append(
                RiskWarning(
                    code="LOW_SCORE_COVERAGE",
                    severity=RiskSeverity.CAUTION,
                    message="The score has less metric coverage than the strategy target.",
                    metric_names=tuple(
                        sorted(item.metric_name for item in strategy.scoring.factors)
                    ),
                    rule_version=f"score-{strategy.scoring.score_version or 'unversioned'}",
                )
            )
        unique: dict[str, RiskWarning] = {}
        for warning in warnings:
            unique.setdefault(warning.code, warning)
        return tuple(unique.values())

    @staticmethod
    def _warning_matches(
        record: StockRecord,
        rule: StrategyWarningRule,
        allow_stale: bool,
    ) -> bool:
        observation = observation_for(record, rule.metric_name)
        if observation is None or observation.value is None:
            return False
        if observation.freshness_status is FreshnessStatus.STALE and not allow_stale:
            return False
        if observation.freshness_status not in {
            FreshnessStatus.AVAILABLE,
            FreshnessStatus.STALE,
        }:
            return False
        return _compare(observation.value, rule.operator, rule.operands)

    @staticmethod
    def _failed_optional_filters(score: ScoreResult) -> tuple[FailedOptionalFilter, ...]:
        return tuple(
            FailedOptionalFilter(
                code=item.factor_code,
                metric_names=item.metric_names,
                message=f"{item.explanation} The optional component earned no score points.",
            )
            for item in score.contributions
            if item.available and item.normalized_value == 0
        )

    @staticmethod
    def _top_reasons(candidate: _Candidate, score: ScoreResult) -> tuple[MatchReason, ...]:
        ranked_components = sorted(
            (item for item in score.contributions if item.available and item.weighted_points > 0),
            key=lambda item: (-item.weighted_points, item.factor_code),
        )
        reasons = [
            MatchReason(
                code=f"SCORE_{item.factor_code}",
                message=(
                    f"{item.explanation} This component contributed "
                    f"{item.weighted_points} score points."
                ),
                metric_names=item.metric_names,
            )
            for item in ranked_components[:3]
        ]
        if reasons:
            return tuple(reasons)
        passed = (
            item for item in candidate.evaluations if item.outcome is FilterEvaluationOutcome.PASSED
        )
        for item in passed:
            reasons.append(
                MatchReason(
                    code=f"FILTER_{item.filter_id}",
                    message=f"Required filter {item.filter_id} ({item.metric_name}) matched.",
                    metric_names=(item.metric_name,),
                )
            )
            if len(reasons) == 3:
                break
        return tuple(reasons) or (
            MatchReason(
                code="ELIGIBLE_WITHOUT_FILTERS",
                message="No eligibility filters were active; stable ordering was used.",
            ),
        )

    @staticmethod
    def _missing_metrics(record: StockRecord, score: ScoreResult) -> tuple[str, ...]:
        names = {
            item.metric_name
            for item in observations_for(record)
            if item.freshness_status in {FreshnessStatus.MISSING, FreshnessStatus.ERROR}
        }
        names.update(
            metric_name
            for item in score.contributions
            if not item.available
            for metric_name in item.metric_names
        )
        return tuple(sorted(names))

    @staticmethod
    def _stale_metrics(record: StockRecord) -> tuple[str, ...]:
        return tuple(
            item.metric_name
            for item in observations_for(record)
            if item.freshness_status is FreshnessStatus.STALE
        )

    @staticmethod
    def _source_timestamps(record: StockRecord) -> tuple[MetricSourceTimestamp, ...]:
        return tuple(
            MetricSourceTimestamp(
                metric_name=item.metric_name,
                source_provider=item.source_provider,
                as_of=item.as_of,
                observed_at=item.observed_at,
                freshness_status=item.freshness_status,
                derivation_version=item.derivation_version,
            )
            for item in observations_for(record)
        )

    @staticmethod
    def _rank(matches: list[ScreeningMatch], *, scored: bool) -> tuple[ScreeningMatch, ...]:
        if scored:
            matches.sort(
                key=lambda item: (
                    -(item.score or Decimal("0")),
                    -item.score_coverage,
                    item.stock.identity.symbol,
                    item.stock.identity.instrument_id,
                )
            )
        else:
            matches.sort(
                key=lambda item: (item.stock.identity.symbol, item.stock.identity.instrument_id)
            )
        return tuple(
            item.model_copy(update={"rank": index}) for index, item in enumerate(matches, 1)
        )

    @staticmethod
    def _counts(
        universe: int,
        audits: list[CandidateAudit],
        matched: int,
        returned: int,
    ) -> ScreeningCounts:
        return ScreeningCounts(
            universe=universe,
            evaluated=len(audits),
            matched=matched,
            returned=returned,
            failed_filter=sum(
                item.disposition is CandidateDisposition.FAILED_FILTER for item in audits
            ),
            excluded_missing=sum(
                item.disposition is CandidateDisposition.EXCLUDED_MISSING for item in audits
            ),
            shown_missing=sum(
                item.disposition is CandidateDisposition.SHOWN_MISSING for item in audits
            ),
            failed_data=sum(
                item.disposition is CandidateDisposition.DATA_FAILED for item in audits
            ),
        )

    @staticmethod
    def _audit(candidate: _Candidate, disposition: CandidateDisposition) -> CandidateAudit:
        return CandidateAudit(
            identity=candidate.identity,
            disposition=disposition,
            evaluations=tuple(candidate.evaluations),
        )

    @staticmethod
    def _diagnostic_text(code: str, symbol: str | None, message: str) -> str:
        target = f":{symbol}" if symbol is not None else ""
        return f"{code}{target}: {message}"


def _compare(
    value: Decimal | int | str | bool,
    operator: FilterOperator,
    operands: tuple[Decimal | int | str | bool, ...],
) -> bool:
    if isinstance(value, str):
        target = operands[0]
        equal = isinstance(target, str) and value.casefold() == target.casefold()
        return equal if operator is FilterOperator.EQUAL else not equal
    if isinstance(value, bool):
        target = operands[0]
        equal = isinstance(target, bool) and value is target
        return equal if operator is FilterOperator.EQUAL else not equal
    actual = Decimal(value)
    values = tuple(Decimal(item) for item in operands if not isinstance(item, (str, bool)))
    if len(values) != len(operands):
        return False
    if operator is FilterOperator.LESS_THAN:
        return actual < values[0]
    if operator is FilterOperator.LESS_THAN_OR_EQUAL:
        return actual <= values[0]
    if operator is FilterOperator.GREATER_THAN:
        return actual > values[0]
    if operator is FilterOperator.GREATER_THAN_OR_EQUAL:
        return actual >= values[0]
    if operator is FilterOperator.EQUAL:
        return actual == values[0]
    if operator is FilterOperator.NOT_EQUAL:
        return actual != values[0]
    return values[0] <= actual <= values[1]
