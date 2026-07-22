"""Rich-based rendering for the interactive terminal."""

from __future__ import annotations

from decimal import Decimal

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from stock_screener.application.context_models import (
    CommandAction,
    CommandOutcome,
    FieldSummary,
    ResultDetailView,
    ResultPageView,
)
from stock_screener.application.exports import ExportReceipt
from stock_screener.domain.credentials import (
    CredentialStatus,
    CredentialStorageMode,
)
from stock_screener.domain.errors import ApplicationError
from stock_screener.domain.filters import FilterCondition, MetricUnit
from stock_screener.domain.market_data import ProviderFetchResult
from stock_screener.domain.observations import MetricObservation
from stock_screener.domain.persistence import (
    CacheCategory,
    CacheStatus,
    HistoryRecord,
    PresetRecord,
    StoredFilter,
)
from stock_screener.domain.providers import (
    CapabilityAssessment,
    CredentialValidation,
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderFeature,
    ProviderUsage,
)
from stock_screener.domain.screening import CandidateDisposition, ScreeningMatch, ScreeningResult
from stock_screener.domain.stocks import FundamentalMetrics, MarketSnapshot, TechnicalMetrics
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.domain.terms import TermsDocument
from stock_screener.screening.metrics import identity_value, observation_for


class RichTerminalRenderer:
    """Render safe application models without interpreting user markup."""

    def __init__(self, console: Console) -> None:
        self._console = console

    @property
    def prompt(self) -> str:
        """Return a stable plain-text prompt."""

        return "stockscreener> "

    def show_banner(self, *, application_name: str, version: str, demo_mode: bool) -> None:
        """Render deterministic startup information."""

        subtitle = "Deterministic offline demo" if demo_mode else "Interactive command shell"
        content = Text()
        content.append(f"{application_name} {version}\n", style="bold cyan")
        content.append(subtitle)
        content.append("\nRead-only informational software. Market data only; no trading.")
        self._console.print(Panel(content, title="Stock Screener", expand=False))

    def show_disclaimer(self, terms: TermsDocument) -> None:
        """Render the concise disclaimer before first acceptance."""

        content = Text(terms.disclaimer)
        content.append(f"\n\nTerms version: {terms.version}", style="dim")
        self._console.print(Panel(content, title="Terms of Use", expand=False))

    def show_terms(self, terms: TermsDocument) -> None:
        """Render the complete packaged Terms document literally."""

        content = Text(terms.body.rstrip())
        content.append(f"\n\nVersion: {terms.version}", style="dim")
        self._console.print(Panel(content, title="Current Terms of Use", expand=False))

    def show_consent_invalid(self) -> None:
        """Explain valid first-run responses."""

        self._console.print(Text("Please answer Yes, Y, No, or N.", style="yellow"))

    def show_consent_accepted(self, terms_version: str) -> None:
        """Confirm acceptance without displaying stored personal information."""

        self._console.print(Text(f"Terms of Use version {terms_version} accepted."))

    def show_consent_required(self) -> None:
        """Explain safe termination after rejection or cancelled input."""

        self._console.print(Text("Acceptance is required to use Stock Screener. Exiting."))

    def show_configuration_recovery(self, *, backup_created: bool) -> None:
        """Explain configuration recovery without exposing a local path."""

        if backup_created:
            message = "The local configuration was invalid and was backed up. Defaults restored."
        else:
            message = "The local configuration was invalid and was preserved. Defaults restored."
        self._console.print(Text(message, style="yellow"))

    def show_status(
        self,
        *,
        application_version: str,
        terms_version: str,
        terms_accepted: bool,
        demo_mode: bool,
        active_filter_count: int,
        active_provider_id: str | None,
        active_strategy_id: str | None,
        active_strategy_version: str | None,
    ) -> None:
        """Render non-sensitive local status only."""

        table = Table(title="Application status", show_header=False)
        table.add_row("Application version", application_version)
        table.add_row("Terms version", terms_version)
        table.add_row("Terms accepted", "Yes" if terms_accepted else "No")
        table.add_row("Mode", "Deterministic demo" if demo_mode else "Interactive")
        table.add_row("Active filters", str(active_filter_count))
        table.add_row("Market-data provider", active_provider_id or "Not selected")
        table.add_row(
            "Screening strategy",
            (
                f"{active_strategy_id} v{active_strategy_version}"
                if active_strategy_id is not None and active_strategy_version is not None
                else "Not selected"
            ),
        )
        table.add_row("Screening execution", "Available")
        self._console.print(table)

    def show_strategy(
        self,
        definition: StrategyDefinition | None,
        *,
        active_filter_count: int,
    ) -> None:
        """Render current strategy state without changing active filters."""

        if definition is None:
            self._console.print(Text("No screening strategy is selected."))
            self._console.print(Text("Enter /scan list to inspect available strategies."))
            return
        table = Table(title="Active screening strategy", show_header=False)
        table.add_row("ID", definition.strategy_id)
        table.add_row("Version", definition.version)
        table.add_row("Name", definition.display_name)
        table.add_row("Description", definition.description)
        table.add_row("Active filters", str(active_filter_count))
        table.add_row(
            "Score",
            (
                f"{definition.scoring.score_name} v{definition.scoring.score_version}"
                if definition.scoring.score_name is not None
                else "Unscored"
            ),
        )
        table.add_row("Score factors", str(len(definition.scoring.factors)))
        table.add_row("Default sort", ", ".join(item.field for item in definition.default_sort))
        self._console.print(table)

    def show_strategy_list(
        self,
        definitions: tuple[StrategyDefinition, ...],
        *,
        active_strategy_id: str | None,
        available_strategy_ids: frozenset[str] | None,
    ) -> None:
        """Render strategy IDs, versions, aliases, and provider availability."""

        table = Table(title="MVP screening strategies", show_header=True)
        table.add_column("Active")
        table.add_column("ID")
        table.add_column("Version")
        table.add_column("Name")
        table.add_column("Score")
        table.add_column("Provider")
        for definition in definitions:
            availability = (
                "not selected"
                if available_strategy_ids is None
                else "available"
                if definition.strategy_id in available_strategy_ids
                else "unsupported"
            )
            table.add_row(
                "*" if definition.strategy_id == active_strategy_id else "",
                definition.strategy_id,
                definition.version,
                definition.display_name,
                definition.scoring.score_name or "Unscored",
                availability,
            )
        self._console.print(table)

    def show_strategy_selected(
        self,
        definition: StrategyDefinition,
        *,
        replaced_filter_count: int,
        active_filters: tuple[FilterCondition, ...],
    ) -> None:
        """Render strategy selection followed by inspectable active filters."""

        score_version = (
            f" v{definition.scoring.score_version}"
            if definition.scoring.score_version is not None
            else ""
        )
        self._console.print(
            Text(
                f"Loaded strategy: {definition.display_name} "
                f"({definition.strategy_id} v{definition.version}); "
                f"score: {definition.scoring.score_name or 'Unscored'}"
                f"{score_version}."
            )
        )
        if replaced_filter_count:
            self._console.print(Text(f"Replaced {replaced_filter_count} active filter(s)."))
        self._console.print(Text("Review or edit these filters before /run:"))
        self.show_filters(active_filters)

    def show_screening_result(self, result: ScreeningResult) -> None:
        """Render deterministic matches plus distinct missing-data review rows."""

        counts = result.counts
        self._console.print(
            Text(
                f"Run {result.status.value} ({result.run_id}): "
                f"universe {counts.universe}, evaluated "
                f"{counts.evaluated}, matched {counts.matched}, returned {counts.returned}, "
                f"failed filters {counts.failed_filter}, excluded missing "
                f"{counts.excluded_missing}, shown missing {counts.shown_missing}, "
                f"data failures {counts.failed_data}."
            )
        )
        self._console.print(
            Text(
                "Pipeline: "
                + " -> ".join(f"{item.stage}={item.candidates}" for item in result.stage_counts)
            )
        )
        table = Table(
            title=(f"{result.request.strategy_id} v{result.request.strategy_version} results"),
            show_header=True,
        )
        table.add_column("Rank")
        table.add_column("Symbol")
        score_name = result.request.score_name
        score_version = result.request.score_version
        if score_name is None and result.matches:
            score_name = result.matches[0].score_name
            score_version = result.matches[0].score_version
        score_header = f"{score_name} v{score_version}" if score_name is not None else "Score"
        table.add_column(score_header)
        table.add_column("Score confidence")
        display_columns = tuple(
            item
            for item in result.request.columns
            if item not in {"rank", "symbol", "score", "score_coverage"}
        )
        for column in display_columns:
            table.add_column(column)
        table.add_column("Warnings")
        for match in result.matches:
            values = [
                str(match.rank),
                match.stock.identity.symbol,
                self._decimal_text(match.score) if match.score is not None else "n/a",
                f"{self._decimal_text(match.score_coverage * Decimal('100'))}%",
            ]
            for column in display_columns:
                identity = identity_value(match.stock, column)
                observation = observation_for(match.stock, column)
                if identity is not None:
                    values.append(identity)
                elif observation is None or observation.value is None:
                    values.append("missing")
                elif isinstance(observation.value, Decimal):
                    values.append(self._decimal_text(observation.value))
                else:
                    values.append(
                        str(observation.value).lower()
                        if isinstance(observation.value, bool)
                        else str(observation.value)
                    )
            values.append(", ".join(item.code for item in match.risk_warnings) or "-")
            table.add_row(*values)
        self._console.print(table)
        for match in result.matches:
            prefix = f"#{match.rank} {match.stock.identity.symbol}"
            self._console.print(
                Text(
                    f"{prefix} top reasons: "
                    f"{', '.join(item.code for item in match.top_reasons) or 'none'}"
                )
            )
            warning_line = Text(
                f"{prefix} risk warnings: "
                f"{', '.join(item.code for item in match.risk_warnings) or 'none'}"
            )
            if match.risk_warnings:
                warning_line.stylize("yellow")
            self._console.print(warning_line)
        if not result.matches:
            self._console.print(Text("No ranked matches were returned."))

        shown = tuple(
            item
            for item in result.candidate_audits
            if item.disposition is CandidateDisposition.SHOWN_MISSING
        )
        if shown:
            review = Table(title="Missing-data review (not ranked)", show_header=True)
            review.add_column("Symbol")
            review.add_column("Disposition")
            review.add_column("Unevaluable metrics")
            for item in shown:
                metrics = ", ".join(
                    evaluation.metric_name
                    for evaluation in item.evaluations
                    if evaluation.outcome.value.startswith("metric_")
                )
                review.add_row(item.identity.symbol, item.disposition.value, metrics)
            self._console.print(review)
        for diagnostic in result.diagnostics:
            self._console.print(Text(f"Partial-data diagnostic: {diagnostic}", style="yellow"))

    def show_result_page(self, view: ResultPageView) -> None:
        """Render one page without truncating numeric values ambiguously."""

        origin = (
            f"Historical snapshot {view.history_id}; data was not refreshed."
            if view.origin.value == "historical_snapshot"
            else "Refreshed result from the completed run."
        )
        origin_text = Text(origin)
        if view.history_id is not None:
            origin_text.stylize("yellow")
        self._console.print(origin_text)
        self._console.print(
            Text(
                f"Page {view.page}/{view.total_pages}; rows {view.first_row}-{view.last_row} "
                f"of {view.total_rows}. Sort: "
                + ", ".join(f"{item.field} {item.direction.value}" for item in view.sort)
            )
        )
        columns = tuple(item for item in view.columns if item not in {"rank", "symbol"})
        if self._console.width < 80:
            self._console.print(Text("Compact view: full numeric values; text wraps."))
            for match in view.matches:
                lines = [f"#{match.rank} {match.stock.identity.symbol}"]
                if match.score is not None:
                    lines.append(f"score: {self._decimal_text(match.score)}")
                lines.append(
                    f"score_coverage: {self._decimal_text(match.score_coverage * Decimal('100'))}%"
                )
                lines.append(f"data_as_of: {self._match_as_of_text(match)}")
                lines.extend(f"{column}: {self._result_value(match, column)}" for column in columns)
                lines.append(
                    "warnings: " + (", ".join(item.code for item in match.risk_warnings) or "none")
                )
                self._console.print(Panel(Text("\n".join(lines)), expand=False))
            return
        table = Table(
            title=f"{view.result.request.strategy_id} results",
            show_header=True,
        )
        table.add_column("Rank", no_wrap=True)
        table.add_column("Symbol", no_wrap=True)
        table.add_column("Score", no_wrap=True)
        table.add_column("Coverage", no_wrap=True)
        table.add_column("Data as of", no_wrap=True)
        for column in columns:
            table.add_column(column, no_wrap=self._is_numeric_column(column))
        table.add_column("Warnings")
        for match in view.matches:
            table.add_row(
                str(match.rank),
                match.stock.identity.symbol,
                self._decimal_text(match.score) if match.score is not None else "n/a",
                f"{self._decimal_text(match.score_coverage * Decimal('100'))}%",
                self._match_as_of_text(match),
                *(self._result_value(match, column) for column in columns),
                ", ".join(item.code for item in match.risk_warnings) or "-",
            )
        self._console.print(table)

    def show_result_detail(self, view: ResultDetailView) -> None:
        """Render selected/full canonical detail with explanations and provenance."""

        match = view.match
        identity = match.stock.identity
        snapshot = (
            f"Historical snapshot {view.history_id}; not refreshed."
            if view.history_id is not None
            else "Refreshed result snapshot."
        )
        snapshot_text = Text(snapshot)
        if view.history_id is not None:
            snapshot_text.stylize("yellow")
        self._console.print(snapshot_text)
        if view.section is None:
            table = Table(title=f"Detail: {identity.symbol}", show_header=False)
            table.add_row("Instrument", identity.instrument_id)
            table.add_row("Name", identity.name or "missing")
            table.add_row("Exchange", identity.exchange)
            table.add_row("Sector", identity.sector or "missing")
            table.add_row("Industry", identity.industry or "missing")
            table.add_row("Country", identity.country or "missing")
            table.add_row("Security type", identity.security_type.value)
            table.add_row(
                "Matched strategy",
                f"{view.result.request.strategy_id} v{view.result.request.strategy_version}",
            )
            table.add_row("Provider", view.result.request.provider_id or "missing")
            table.add_row("Data watermark", self._match_as_of_text(match))
            table.add_row("Ranking", str(match.rank))
            table.add_row(
                "Score",
                (
                    f"{match.score_name} v{match.score_version}: {self._decimal_text(match.score)}"
                    if match.score is not None
                    else "Unscored"
                ),
            )
            table.add_row(
                "Score coverage",
                f"{self._decimal_text(match.score_coverage * Decimal('100'))}%",
            )
            self._console.print(table)
        if view.section in {None, "market"}:
            self._show_observation_section(
                "Price and liquidity",
                tuple(MarketSnapshot.model_fields),
                match,
            )
        if view.section in {None, "valuation"}:
            self._show_observation_section(
                "Valuation",
                (
                    "trailing_pe",
                    "forward_pe",
                    "price_to_book",
                    "price_to_sales",
                    "ev_to_ebitda",
                    "free_cash_flow_yield",
                ),
                match,
            )
        if view.section in {None, "financials"}:
            valuation = {
                "trailing_pe",
                "forward_pe",
                "price_to_book",
                "price_to_sales",
                "ev_to_ebitda",
                "free_cash_flow_yield",
            }
            self._show_observation_section(
                "Profitability, growth, and financial stability",
                tuple(item for item in FundamentalMetrics.model_fields if item not in valuation),
                match,
            )
        if view.section in {None, "technical"}:
            self._show_observation_section(
                "Technical metrics", tuple(TechnicalMetrics.model_fields), match
            )
        if view.section is None:
            components = Table(title="Score components")
            components.add_column("Factor")
            components.add_column("Weight", no_wrap=True)
            components.add_column("Points", no_wrap=True)
            components.add_column("Available")
            components.add_column("Explanation")
            for component in match.score_contributions:
                components.add_row(
                    component.factor_code,
                    self._decimal_text(component.weight),
                    self._decimal_text(component.weighted_points),
                    "yes" if component.available else "no",
                    component.explanation,
                )
            self._console.print(components)
            self._console.print(
                Text(
                    "Inclusion reasons: "
                    + "; ".join(f"{item.code}: {item.message}" for item in match.top_reasons)
                )
            )
            self._console.print(
                Text("Missing data: " + (", ".join(match.missing_metric_names) or "none"))
            )
            self._console.print(
                Text("Stale data: " + (", ".join(match.stale_metric_names) or "none"))
            )
        if view.section in {None, "risks"}:
            warnings = Table(title="Risk warnings")
            warnings.add_column("Severity")
            warnings.add_column("Code")
            warnings.add_column("Rule")
            warnings.add_column("Message")
            for warning in match.risk_warnings:
                warnings.add_row(
                    warning.severity.value,
                    warning.code,
                    warning.rule_version,
                    warning.message,
                )
            self._console.print(warnings)
            if not match.risk_warnings:
                self._console.print(Text("No rule-based warnings were generated."))

    def show_columns(self, columns: tuple[str, ...]) -> None:
        visible = ("rank", *columns) if "symbol" in columns else ("rank", "symbol", *columns)
        self._console.print(Text("Active columns: " + ", ".join(visible)))
        self._console.print(
            Text(
                "rank and symbol are required; compact view keeps full numeric text and any "
                "wide-table truncation is marked with an ellipsis."
            )
        )

    def show_presets(self, presets: tuple[PresetRecord, ...]) -> None:
        table = Table(title="Saved presets")
        table.add_column("Name")
        table.add_column("Strategy")
        table.add_column("Filters")
        table.add_column("Updated")
        for item in presets:
            table.add_row(
                item.name,
                f"{item.strategy_id} v{item.strategy_version}",
                str(len(item.filters)),
                item.updated_at.isoformat(),
            )
        self._console.print(table)
        if not presets:
            self._console.print(Text("No presets are saved."))

    def show_preset(self, preset: PresetRecord, *, action: str) -> None:
        table = Table(title=f"Preset {action}: {preset.name}", show_header=False)
        table.add_row("Schema", str(preset.schema_version))
        table.add_row("Strategy", f"{preset.strategy_id} v{preset.strategy_version}")
        table.add_row("Filters", str(len(preset.filters)))
        table.add_row("Universe", preset.universe_id or "provider default")
        table.add_row(
            "Sort", ", ".join(f"{item.field} {item.direction.value}" for item in preset.sort)
        )
        table.add_row("Columns", ", ".join(preset.columns))
        table.add_row("Result limit", str(preset.result_limit))
        table.add_row("Missing-data policy", preset.missing_data_policy.value)
        table.add_row("Allow stale", "yes" if preset.allow_stale else "no")
        self._console.print(table)
        self._show_stored_filters(preset.filters, title="Preset filters")

    def show_history(self, records: tuple[HistoryRecord, ...]) -> None:
        table = Table(title="Screening history (immutable snapshots)")
        table.add_column("Run ID")
        table.add_column("Completed")
        table.add_column("Provider")
        table.add_column("Strategy")
        table.add_column("Scanned")
        table.add_column("Matched")
        for item in records:
            table.add_row(
                str(item.run_id),
                item.result_snapshot.completed_at.isoformat(),
                item.provider_id,
                f"{item.strategy_id} v{item.strategy_version}",
                str(item.number_scanned),
                str(item.number_matched),
            )
        self._console.print(table)
        if not records:
            self._console.print(Text("No screening history is stored."))

    def show_history_record(self, record: HistoryRecord, *, action: str) -> None:
        table = Table(title=f"History {action}", show_header=False)
        table.add_row("Run ID", str(record.run_id))
        table.add_row("Snapshot", "Historical; not refreshed")
        table.add_row("Provider", record.provider_id)
        table.add_row("Capabilities", record.capability_snapshot.capability_version)
        table.add_row("Strategy", f"{record.strategy_id} v{record.strategy_version}")
        table.add_row("Filters", str(len(record.filters)))
        table.add_row("Executed at", record.result_snapshot.completed_at.isoformat())
        table.add_row("Execution seconds", record.execution_time_seconds)
        table.add_row("Scanned", str(record.number_scanned))
        table.add_row("Matched", str(record.number_matched))
        table.add_row(
            "Data timestamps",
            ", ".join(item.isoformat() for item in record.data_timestamps) or "none",
        )
        self._console.print(table)
        self._show_stored_filters(record.filters, title="Historical filters")

    def show_export(self, receipt: ExportReceipt) -> None:
        self._console.print(
            Text(
                f"Saved {receipt.format.upper()} schema v{receipt.schema_version}: "
                f"{receipt.rows} row(s) to {receipt.path}"
            )
        )

    def show_cache_status(self, status: CacheStatus) -> None:
        table = Table(title="Normalized provider cache")
        table.add_column("Category")
        table.add_column("TTL seconds", no_wrap=True)
        table.add_column("Entries", no_wrap=True)
        table.add_column("Expired", no_wrap=True)
        for item in status.categories:
            table.add_row(
                item.category.value,
                str(item.ttl_seconds),
                str(item.entries),
                str(item.expired_entries),
            )
        self._console.print(table)
        self._console.print(
            Text(
                f"Total {status.total_entries}; expired {status.expired_entries}; providers: "
                + (", ".join(status.providers) or "none")
            )
        )
        if status.recovered_corruption:
            self._console.print(
                Text("A corrupt cache was preserved and a fresh cache was created.", style="yellow")
            )

    def show_cache_cleared(self, count: int, category: CacheCategory | None) -> None:
        scope = category.value if category is not None else "all categories"
        self._console.print(Text(f"Cleared {count} provider-cache entry/entries from {scope}."))

    def _show_observation_section(
        self,
        title: str,
        metrics: tuple[str, ...],
        match: ScreeningMatch,
    ) -> None:
        if self._console.width < 80:
            lines: list[str] = []
            for metric in metrics:
                observation = observation_for(match.stock, metric)
                lines.append(self._observation_line(metric, observation))
            self._console.print(Panel(Text("\n".join(lines)), title=title, expand=False))
            return
        table = Table(title=title)
        table.add_column("Metric")
        table.add_column("Value", no_wrap=True)
        table.add_column("Status")
        table.add_column("Provider")
        table.add_column("As of", no_wrap=True)
        table.add_column("Observed at", no_wrap=True)
        table.add_column("Derivation")
        for metric in metrics:
            observation = observation_for(match.stock, metric)
            if observation is None:
                table.add_row(metric, "missing", "MISSING", "-", "-", "-", "-")
            else:
                table.add_row(
                    metric,
                    self._observation_value(observation.value),
                    observation.freshness_status.value,
                    observation.source_provider,
                    observation.as_of.isoformat() if observation.as_of is not None else "-",
                    observation.observed_at.isoformat(),
                    observation.derivation_version or "-",
                )
        self._console.print(table)

    def _result_value(self, match: ScreeningMatch, column: str) -> str:
        identity = identity_value(match.stock, column)
        if identity is not None:
            return identity
        observation = observation_for(match.stock, column)
        return "missing" if observation is None else self._observation_value(observation.value)

    @classmethod
    def _observation_line(cls, metric: str, observation: MetricObservation | None) -> str:
        if observation is None:
            return f"{metric}: missing | MISSING | provider - | as-of - | observed-at -"
        return (
            f"{metric}: {cls._observation_value(observation.value)} | "
            f"{observation.freshness_status.value} | provider {observation.source_provider} | "
            f"as-of {observation.as_of.isoformat() if observation.as_of is not None else '-'} | "
            f"observed-at {observation.observed_at.isoformat()} | "
            f"derivation {observation.derivation_version or '-'}"
        )

    @staticmethod
    def _match_as_of_text(match: ScreeningMatch) -> str:
        value = max(
            (item.as_of for item in match.source_timestamps if item.as_of is not None),
            default=None,
        )
        return value.isoformat() if value is not None else "missing"

    @classmethod
    def _observation_value(cls, value: object | None) -> str:
        if value is None:
            return "missing"
        if isinstance(value, Decimal):
            return cls._decimal_text(value)
        if isinstance(value, bool):
            return str(value).lower()
        return str(value)

    @staticmethod
    def _is_numeric_column(column: str) -> bool:
        return column not in {"symbol", "exchange", "sector", "industry", "country", "warnings"}

    def show_confirmation_invalid(self) -> None:
        """Explain safe strategy-replacement responses."""

        self._console.print(Text("Please answer Yes, Y, No, or N.", style="yellow"))

    def show_provider(
        self,
        descriptor: ProviderDescriptor | None,
        credential_status: CredentialStatus | None,
    ) -> None:
        """Render active provider state without probing or displaying a key."""

        if descriptor is None:
            self._console.print(Text("No market-data provider is selected."))
            return
        table = Table(title="Active provider", show_header=False)
        table.add_row("ID", descriptor.provider_id)
        table.add_row("Name", descriptor.display_name)
        table.add_row("Description", descriptor.description)
        table.add_row("API key required", "Yes" if descriptor.requires_api_key else "No")
        if credential_status is not None:
            table.add_row("Credential state", credential_status.state.value)
            table.add_row(
                "Credential storage",
                credential_status.storage_mode.value
                if credential_status.storage_mode is not None
                else "n/a",
            )
        self._console.print(table)

    def show_provider_list(
        self,
        providers: tuple[ProviderDescriptor, ...],
        *,
        active_provider_id: str | None,
    ) -> None:
        """Render the explicit provider registry."""

        table = Table(title="Installed market-data providers", show_header=True)
        table.add_column("Active")
        table.add_column("ID")
        table.add_column("Name")
        table.add_column("API key")
        table.add_column("Mode")
        for descriptor in providers:
            table.add_row(
                "*" if descriptor.provider_id == active_provider_id else "",
                descriptor.provider_id,
                descriptor.display_name,
                "required" if descriptor.requires_api_key else "not required",
                "demo" if descriptor.is_demo else "provider",
            )
        self._console.print(table)

    def show_provider_selected(
        self,
        descriptor: ProviderDescriptor,
        credential_status: CredentialStatus,
        assessment: CapabilityAssessment,
    ) -> None:
        """Render provider selection and immediate capability assessment."""

        self._console.print(Text(f"Selected provider: {descriptor.provider_id}"))
        self._console.print(Text(f"Credential state: {credential_status.state.value}"))
        self.show_capability_assessment(assessment)

    def show_provider_capabilities(
        self,
        capabilities: ProviderCapabilities,
        assessment: CapabilityAssessment,
    ) -> None:
        """Render broad features plus canonical supported metrics."""

        table = Table(title=f"Provider capabilities: {capabilities.provider_id}")
        table.add_column("Capability")
        table.add_column("Available")
        for feature in ProviderFeature:
            table.add_row(
                feature.value,
                "Yes" if feature in capabilities.features else "No",
            )
        table.add_row("Universes", ", ".join(capabilities.universes) or "none")
        table.add_row("Canonical metrics", str(len(capabilities.supported_metrics)))
        table.add_row(
            "Maximum history",
            (
                f"{capabilities.maximum_history_years} years"
                if capabilities.maximum_history_years is not None
                else "unavailable"
            ),
        )
        self._console.print(table)
        self._console.print(
            Text("Supported metrics: " + ", ".join(sorted(capabilities.supported_metrics)))
        )
        for limitation in capabilities.limitations:
            suffix = f" Metrics: {', '.join(limitation.metrics)}." if limitation.metrics else ""
            self._console.print(
                Text(
                    f"Limitation [{limitation.reason.value}] "
                    f"{limitation.feature.value}: {limitation.message}{suffix}",
                    style="yellow",
                )
            )
        self.show_capability_assessment(assessment)

    def show_provider_probe(self, result: ProviderFetchResult) -> None:
        """Render only canonical normalized probe output and safe diagnostics."""

        table = Table(title=f"Provider mapping probe: {result.provider_id}", show_header=False)
        table.add_row("Status", result.status.value)
        table.add_row("Requested symbols", ", ".join(result.requested_symbols))
        table.add_row("Completed symbols", ", ".join(result.completed_symbols) or "none")
        table.add_row("Normalized records", str(len(result.records)))
        table.add_row("Statement snapshots", str(len(result.statements)))
        table.add_row("Historical series", str(len(result.histories)))
        self._console.print(table)
        for record in result.records:
            available = sum(
                observation is not None and observation.value is not None
                for group in (record.market, record.fundamentals, record.technical)
                for observation in (
                    getattr(group, field_name) for field_name in type(group).model_fields
                )
            )
            self._console.print(
                Text(
                    f"{record.identity.symbol} | {record.identity.exchange} | "
                    f"normalized available metrics: {available}"
                )
            )
        for diagnostic in result.diagnostics:
            symbol = f" ({diagnostic.symbol})" if diagnostic.symbol is not None else ""
            self._console.print(
                Text(
                    f"Partial result [{diagnostic.code.value}]{symbol}: {diagnostic.message}",
                    style="yellow",
                )
            )

    def show_credential_status(self, status: CredentialStatus, *, action: str) -> None:
        """Render key lifecycle status without fragments, hashes, or target names."""

        message = (
            f"API key {action} for provider {status.provider_id}. State: {status.state.value}."
        )
        self._console.print(Text(message))
        if status.replaced_existing:
            self._console.print(Text("The previous key was replaced."))
        if action == "removed" and status.storage_mode is CredentialStorageMode.EPHEMERAL:
            self._console.print(
                Text(
                    "Removed from ephemeral session memory; the unavailable OS keyring "
                    "was not modified.",
                    style="yellow",
                )
            )
        elif status.storage_mode is CredentialStorageMode.EPHEMERAL:
            self._console.print(
                Text(
                    "Secure keyring unavailable: the key is held only in ephemeral session memory.",
                    style="yellow",
                )
            )
        elif status.storage_mode is CredentialStorageMode.KEYRING:
            self._console.print(Text("Storage: operating-system keyring."))

    def show_credential_validation(self, validation: CredentialValidation) -> None:
        """Render only canonical validation state, never adapter text."""

        self._console.print(
            Text(f"API key test for provider {validation.provider_id}: {validation.state.value}.")
        )

    def show_provider_usage(self, usage: ProviderUsage) -> None:
        """Render provider usage with missing values labeled."""

        table = Table(title=f"Provider usage: {usage.provider_id}", show_header=False)
        table.add_row("Limit", str(usage.limit) if usage.limit is not None else "unavailable")
        table.add_row(
            "Remaining",
            str(usage.remaining) if usage.remaining is not None else "unavailable",
        )
        table.add_row(
            "Reset",
            usage.reset_at.isoformat() if usage.reset_at is not None else "unavailable",
        )
        table.add_row("Retrieved", usage.retrieved_at.isoformat())
        table.add_row("Source", usage.source.value)
        self._console.print(table)

    def show_capability_assessment(self, assessment: CapabilityAssessment) -> None:
        """Render preflight gaps distinctly from missing observations."""

        if assessment.unavailable_metrics:
            self._console.print(
                Text(
                    "Unavailable active-filter metrics: "
                    + ", ".join(assessment.unavailable_metrics),
                    style="yellow",
                )
            )
        elif assessment.required_metrics:
            self._console.print(Text("All active-filter metrics are supported."))
        else:
            self._console.print(Text("No active filters require provider data."))

    def show_filter_added(self, condition: FilterCondition) -> None:
        """Render a normalized addition and any range warning."""

        self._show_filter_change("Added", condition)

    def show_filter_edited(self, condition: FilterCondition) -> None:
        """Render a normalized atomic replacement."""

        self._show_filter_change("Updated", condition)

    def show_filter_removed(self, condition: FilterCondition) -> None:
        """Render the stable ID and condition removed."""

        self._console.print(Text(f"Removed {self._condition_text(condition)}"))

    def show_filter_reset(self, removed_count: int) -> None:
        """Render reset scope without implying persistent deletion."""

        self._console.print(
            Text(f"Reset active filters: {removed_count} removed. Combination: AND")
        )

    def show_filters(self, conditions: tuple[FilterCondition, ...]) -> None:
        """Render session-local filters in stable order."""

        table = Table(title="Active filters - Combination: AND", show_header=True)
        table.add_column("ID")
        table.add_column("Field")
        table.add_column("Operator")
        table.add_column("Normalized value")
        table.add_column("Unit")
        table.add_column("Warnings")
        for condition in conditions:
            table.add_row(
                condition.id,
                condition.metric_name,
                condition.operator.value,
                self._operand_text(condition),
                condition.unit.value,
                " | ".join(condition.validation_warnings) or "-",
            )
        self._console.print(table)
        if not conditions:
            self._console.print(Text("No active filters. Combination remains AND."))

    def show_fields(
        self,
        fields: tuple[FieldSummary, ...],
        *,
        categories: tuple[str, ...],
    ) -> None:
        """Render a detailed field or a compact registry/category listing."""

        if len(fields) == 1:
            field = fields[0]
            table = Table(title=f"Filter field: {field.canonical_name}", show_header=False)
            table.add_row("Display name", field.display_name)
            table.add_row("Aliases", ", ".join(field.aliases) or "-")
            table.add_row("Category", field.category)
            table.add_row("Data type", field.data_type)
            table.add_row("Unit", field.unit)
            table.add_row("Operators", ", ".join(field.operators))
            table.add_row("Valid range", field.valid_range)
            table.add_row("Recommended range", field.recommended_range)
            table.add_row("Range guidance", field.range_guidance)
            table.add_row("Provider capability", field.required_provider_capability)
            table.add_row("Null handling", field.null_handling)
            self._console.print(table)
            return

        table = Table(title="Supported filter fields", show_header=True)
        table.add_column("Field")
        table.add_column("Category")
        table.add_column("Type")
        table.add_column("Unit")
        table.add_column("Operators")
        for field in fields:
            table.add_row(
                field.canonical_name,
                field.category,
                field.data_type,
                field.unit,
                " ".join(field.operators),
            )
        self._console.print(table)
        self._console.print(Text(f"Categories: {', '.join(categories)}"))

    def show_outcome(self, outcome: CommandOutcome) -> None:
        """Render a validated command outcome."""

        if outcome.action is CommandAction.SHOW_HELP:
            self._show_help(outcome)
            return
        if outcome.action is CommandAction.EXIT:
            self._console.print(Text("Goodbye."))

    def show_error(self, error: ApplicationError) -> None:
        """Render only the exception's safe message and suggested action."""

        message = Text(f"[{error.code}] {error.message}", style="bold red")
        if error.suggestion is not None:
            message.append(f"\n{error.suggestion}", style="yellow")
        self._console.print(message)

    def show_interrupted(self) -> None:
        """Keep the session alive after an idle-prompt keyboard interrupt."""

        self._console.print(Text("Interrupted. Enter /exit to quit.", style="yellow"))

    def show_end_of_input(self) -> None:
        """Render graceful end-of-input shutdown."""

        self._console.print(Text("End of input. Exiting."))

    def clear(self) -> None:
        """Clear the terminal through Rich's console abstraction."""

        if self._console.is_terminal:
            self._console.clear()
        else:
            self._console.print()

    def _show_help(self, outcome: CommandOutcome) -> None:
        title = f"Help: /{outcome.topic}" if outcome.topic is not None else "Available commands"
        table = Table(title=title, show_header=True, header_style="bold")
        table.add_column("Command")
        table.add_column("Behavior")
        for item in outcome.help_items:
            table.add_row(Text(item.usage), Text(item.description))
        self._console.print(table)
        self._console.print(
            Text(
                "MVP scope: the local research workflow includes bounded inputs, sanitized "
                "rotating diagnostics, and hardened provider/export failure handling; results "
                "are informational only and the application never trades."
            )
        )

    def _show_stored_filters(
        self,
        filters: tuple[StoredFilter, ...],
        *,
        title: str,
    ) -> None:
        table = Table(title=title)
        table.add_column("Field")
        table.add_column("Operator")
        table.add_column("Operands")
        table.add_column("Null handling")
        for item in filters:
            table.add_row(
                item.metric_name,
                item.operator.value,
                " and ".join(self._format_operand(value, item.unit) for value in item.operands),
                item.null_handling.value,
            )
        self._console.print(table)
        if not filters:
            self._console.print(Text("No filters; combination remains AND."))

    def _show_filter_change(self, verb: str, condition: FilterCondition) -> None:
        message = Text(f"{verb} {self._condition_text(condition)}")
        for warning in condition.validation_warnings:
            message.append(f"\nWarning: {warning}", style="yellow")
        message.append("\nCombination: AND", style="dim")
        self._console.print(message)

    def _condition_text(self, condition: FilterCondition) -> str:
        return (
            f"{condition.id}: {condition.metric_name} {condition.operator.value} "
            f"{self._operand_text(condition)}"
        )

    def _operand_text(self, condition: FilterCondition) -> str:
        return " and ".join(
            self._format_operand(value, condition.unit) for value in condition.operands
        )

    @staticmethod
    def _format_operand(value: Decimal | int | str | bool, unit: MetricUnit) -> str:
        if isinstance(value, bool):
            return str(value).lower()
        if isinstance(value, Decimal):
            canonical = RichTerminalRenderer._decimal_text(value)
            if unit is MetricUnit.RATIO:
                percentage = RichTerminalRenderer._decimal_text(value * Decimal("100"))
                return f"{percentage}% (canonical {canonical})"
            return canonical
        return str(value)

    @staticmethod
    def _decimal_text(value: Decimal) -> str:
        """Format fixed-point decimals without insignificant fractional zeros."""

        rendered = format(value, "f")
        return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered
