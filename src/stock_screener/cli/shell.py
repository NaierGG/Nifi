"""Interactive command loop with safe interruption handling."""

from __future__ import annotations

from collections.abc import Mapping
from time import perf_counter

from stock_screener.application.consent import ConsentService
from stock_screener.application.context import ApplicationContext, SessionState
from stock_screener.application.context_models import CommandAction, CommandOutcome, FieldSummary
from stock_screener.application.exports import ExportService
from stock_screener.application.filters import FilterService
from stock_screener.application.history import HistoryService
from stock_screener.application.observability import (
    LogLevel,
    new_correlation_id,
    safe_traceback_summary,
)
from stock_screener.application.presets import PresetService
from stock_screener.application.providers import ProviderService
from stock_screener.application.results import ResultService
from stock_screener.application.screening import ScreeningService
from stock_screener.application.strategies import StrategyService
from stock_screener.cli.consent import ConsentFlow
from stock_screener.cli.readers import CommandReader
from stock_screener.commands.dispatcher import CommandRegistry
from stock_screener.commands.parser import parse_command
from stock_screener.domain.errors import (
    ApplicationError,
    CacheCategoryError,
    ConfirmationDeclinedError,
    CredentialInputError,
    InternalApplicationError,
    StrategyNotSelectedError,
)
from stock_screener.domain.persistence import CacheCategory
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.filters.registry import MetricDefinition, MetricRegistry
from stock_screener.screening import ScreeningEngine
from stock_screener.strategies.registry import StrategyRegistry


class TerminalShell:
    """Coordinate input, command dispatch, state replacement, and rendering."""

    def __init__(
        self,
        context: ApplicationContext,
        registry: CommandRegistry,
        metric_registry: MetricRegistry,
        strategy_registry: StrategyRegistry,
    ) -> None:
        self._context = context
        self._registry = registry
        self._metric_registry = metric_registry
        self._filter_service = FilterService(metric_registry)
        self._strategy_service = StrategyService(strategy_registry, metric_registry)
        self._result_service = ResultService(metric_registry)
        self._history_service = HistoryService(context.history_repository)
        self._preset_service = PresetService(
            context.preset_repository,
            strategy_registry,
            metric_registry,
            context.clock,
        )
        self._export_service = ExportService(
            context.export_writer,
            context.clock,
            context.settings.version,
        )
        self._provider_service = ProviderService(
            context.provider_registry,
            context.credential_manager,
        )
        self._screening_service = ScreeningService(
            self._provider_service,
            strategy_registry,
            ScreeningEngine(metric_registry),
            context.clock,
            self._history_service,
            context.result_sanitizer,
        )

    def run(self, reader: CommandReader) -> int:
        """Run until `/exit` or end-of-input and return a process status."""

        terminal = self._context.terminal
        settings = self._context.settings
        consent_service = ConsentService(
            terms=self._context.terms,
            store=self._context.consent_store,
            clock=self._context.clock,
        )
        if not ConsentFlow(consent_service, terminal).ensure_accepted(reader):
            return 0

        lifecycle_id = new_correlation_id()
        self._log(
            "application.started",
            level=LogLevel.INFO,
            correlation_id=lifecycle_id,
            context={"application_version": settings.version},
        )

        state = SessionState()
        terminal.show_banner(
            application_name=settings.application_name,
            version=settings.version,
            demo_mode=settings.demo_mode,
        )

        while not state.exit_requested:
            try:
                line = reader.read_command(terminal.prompt)
            except KeyboardInterrupt:
                terminal.show_interrupted()
                continue
            except EOFError:
                terminal.show_end_of_input()
                break

            if not line.strip():
                continue

            correlation_id = new_correlation_id()
            started = perf_counter()
            outcome: CommandOutcome | None = None
            try:
                outcome = self._registry.dispatch(parse_command(line))
                state = self._handle_outcome(state, outcome, reader)
            except KeyboardInterrupt:
                self._log(
                    "command.cancelled",
                    level=LogLevel.INFO,
                    correlation_id=correlation_id,
                    context={"duration_ms": self._duration_ms(started)},
                )
                terminal.show_interrupted()
                continue
            except ApplicationError as error:
                self._log(
                    "command.failed",
                    level=LogLevel.WARNING,
                    correlation_id=correlation_id,
                    context={
                        "command_action": outcome.action.value if outcome is not None else None,
                        "duration_ms": self._duration_ms(started),
                        "error_category": error.category.value,
                        "error_code": error.code,
                        "retryable": error.retryable,
                    },
                )
                terminal.show_error(error)
                continue
            except Exception as error:
                self._log(
                    "command.internal_failure",
                    level=LogLevel.ERROR,
                    correlation_id=correlation_id,
                    context={
                        "command_action": outcome.action.value if outcome is not None else None,
                        "duration_ms": self._duration_ms(started),
                        "exception_type": type(error).__name__,
                        "traceback": safe_traceback_summary(error),
                    },
                )
                terminal.show_error(InternalApplicationError(correlation_id))
                continue
            state = state.after_command(request_exit=outcome.action is CommandAction.EXIT)
            self._log(
                "command.completed",
                level=LogLevel.INFO,
                correlation_id=correlation_id,
                context={
                    "command_action": outcome.action.value,
                    "duration_ms": self._duration_ms(started),
                    "filters": len(state.active_filters),
                    "provider_id": state.active_provider_id,
                    "strategy_id": state.active_strategy_id,
                },
            )
        self._log(
            "application.stopped",
            level=LogLevel.INFO,
            correlation_id=lifecycle_id,
            context={"application_version": settings.version},
        )
        return 0

    def _log(
        self,
        event_code: str,
        *,
        level: LogLevel,
        correlation_id: str,
        context: Mapping[str, object] | None = None,
    ) -> None:
        """Keep diagnostics best-effort and independent from user-facing behavior."""

        try:
            self._context.event_logger.emit(
                event_code,
                level=level,
                correlation_id=correlation_id,
                component="cli.shell",
                context=context,
            )
        except Exception:
            return

    @staticmethod
    def _duration_ms(started: float) -> float:
        return round(max(0.0, (perf_counter() - started) * 1_000), 3)

    def _handle_outcome(
        self,
        state: SessionState,
        outcome: CommandOutcome,
        reader: CommandReader,
    ) -> SessionState:
        """Apply a typed command outcome and return replacement session state."""

        terminal = self._context.terminal
        action = outcome.action
        if action is CommandAction.CLEAR:
            terminal.clear()
        elif action is CommandAction.SHOW_TERMS:
            terminal.show_terms(self._context.terms)
        elif action is CommandAction.SHOW_STATUS:
            terminal.show_status(
                application_version=self._context.settings.version,
                terms_version=self._context.terms.version,
                terms_accepted=True,
                demo_mode=self._context.settings.demo_mode,
                active_filter_count=len(state.active_filters),
                active_provider_id=state.active_provider_id,
                active_strategy_id=state.active_strategy_id,
                active_strategy_version=state.active_strategy_version,
            )
        elif action is CommandAction.SHOW_SCAN:
            definition = (
                self._strategy_service.get(state.active_strategy_id)
                if state.active_strategy_id is not None
                else None
            )
            terminal.show_strategy(definition, active_filter_count=len(state.active_filters))
        elif action is CommandAction.SCAN_LIST:
            strategy_definitions = self._strategy_service.all()
            available_ids = self._available_strategy_ids(state, strategy_definitions)
            if outcome.scan_available_only and available_ids is not None:
                strategy_definitions = tuple(
                    item for item in strategy_definitions if item.strategy_id in available_ids
                )
            terminal.show_strategy_list(
                strategy_definitions,
                active_strategy_id=state.active_strategy_id,
                available_strategy_ids=available_ids,
            )
        elif action is CommandAction.SCAN_SELECT:
            definition = self._strategy_service.get(outcome.strategy_id or "")
            if self._strategy_service.requires_confirmation(state, definition):
                self._confirm_filter_replacement(reader)
            strategy_selection = self._strategy_service.load(state, definition)
            state = strategy_selection.state
            terminal.show_strategy_selected(
                strategy_selection.definition,
                replaced_filter_count=strategy_selection.replaced_filter_count,
                active_filters=state.active_filters,
            )
        elif action is CommandAction.RUN_SCREEN:
            screening_run = self._screening_service.run(
                state,
                universe_id=(
                    outcome.universe_id if outcome.universe_id is not None else state.universe_id
                ),
                limit=outcome.run_limit if outcome.run_limit is not None else state.result_limit,
                missing_data_policy=(
                    outcome.missing_data_policy
                    if outcome.missing_data_policy is not None
                    else state.missing_data_policy
                ),
                allow_stale=(
                    outcome.allow_stale if outcome.allow_stale is not None else state.allow_stale
                ),
                refresh=outcome.refresh,
            )
            state = screening_run.state
            terminal.show_screening_result(screening_run.result)
        elif action is CommandAction.SHOW_RESULTS:
            terminal.show_result_page(self._result_service.current_page(state))
        elif action is CommandAction.NEXT_RESULTS:
            transition = self._result_service.move(state, 1)
            state = transition.state
            terminal.show_result_page(transition.view)
        elif action is CommandAction.PREVIOUS_RESULTS:
            transition = self._result_service.move(state, -1)
            state = transition.state
            terminal.show_result_page(transition.view)
        elif action is CommandAction.SORT_RESULTS:
            transition = self._result_service.sort(
                state,
                outcome.result_field or "",
                outcome.sort_direction or "",
            )
            state = transition.state
            terminal.show_result_page(transition.view)
        elif action is CommandAction.SHOW_COLUMNS:
            terminal.show_columns(state.active_columns)
        elif action is CommandAction.COLUMN_ADD:
            state = self._result_service.columns_add(state, outcome.result_field or "")
            terminal.show_columns(state.active_columns)
        elif action is CommandAction.COLUMN_REMOVE:
            state = self._result_service.columns_remove(state, outcome.result_field or "")
            terminal.show_columns(state.active_columns)
        elif action is CommandAction.COLUMN_RESET:
            definition = self._active_strategy(state)
            state = self._result_service.columns_reset(state, definition)
            terminal.show_columns(state.active_columns)
        elif action is CommandAction.SHOW_DETAIL:
            terminal.show_result_detail(
                self._result_service.detail(
                    state,
                    outcome.detail_ticker or "",
                    outcome.detail_section,
                )
            )
        elif action is CommandAction.PRESET:
            state = self._handle_preset(state, outcome, reader)
        elif action is CommandAction.HISTORY:
            state = self._handle_history(state, outcome)
        elif action is CommandAction.SAVE_EXPORT:
            self._export_service.validate_request(
                outcome.export_format or "",
                outcome.export_name,
            )
            terminal.show_export(
                self._export_service.save(
                    self._result_service.export_projection(state),
                    outcome.export_format or "",
                    outcome.export_name,
                    columns=state.active_columns,
                )
            )
        elif action is CommandAction.CACHE:
            self._handle_cache(outcome)
        elif action is CommandAction.FILTER_ADD:
            mutation = self._filter_service.add(state, outcome.filter_tokens)
            if mutation.condition is not None:
                terminal.show_filter_added(mutation.condition)
            state = mutation.state
            self._show_capability_assessment_if_selected(state)
        elif action is CommandAction.FILTER_EDIT:
            mutation = self._filter_service.edit(
                state,
                outcome.filter_id or "",
                outcome.filter_tokens,
            )
            if mutation.condition is not None:
                terminal.show_filter_edited(mutation.condition)
            state = mutation.state
            self._show_capability_assessment_if_selected(state)
        elif action is CommandAction.FILTER_REMOVE:
            mutation = self._filter_service.remove(state, outcome.filter_id or "")
            if mutation.condition is not None:
                terminal.show_filter_removed(mutation.condition)
            state = mutation.state
        elif action is CommandAction.FILTER_RESET:
            mutation = self._filter_service.reset(state)
            terminal.show_filter_reset(mutation.affected_count)
            state = mutation.state
        elif action is CommandAction.SHOW_FILTERS:
            terminal.show_filters(state.active_filters)
        elif action is CommandAction.SHOW_FIELDS:
            metric_definitions = self._metric_registry.query(outcome.field_query)
            terminal.show_fields(
                tuple(self._field_summary(item) for item in metric_definitions),
                categories=tuple(category.value for category in self._metric_registry.categories()),
            )
        elif action is CommandAction.SHOW_PROVIDER:
            if state.active_provider_id is None:
                terminal.show_provider(None, None)
            else:
                provider = self._provider_service.active_provider(state)
                terminal.show_provider(
                    provider.descriptor(),
                    self._provider_service.credential_status(state),
                )
        elif action is CommandAction.PROVIDER_LIST:
            terminal.show_provider_list(
                self._provider_service.providers(),
                active_provider_id=state.active_provider_id,
            )
        elif action is CommandAction.PROVIDER_SELECT:
            provider_selection = self._provider_service.select(state, outcome.provider_id or "")
            state = provider_selection.state
            terminal.show_provider_selected(
                provider_selection.descriptor,
                provider_selection.credential_status,
                provider_selection.assessment,
            )
        elif action is CommandAction.PROVIDER_CAPABILITIES:
            capabilities, assessment = self._provider_service.capabilities(state, refresh=True)
            terminal.show_provider_capabilities(capabilities, assessment)
        elif action is CommandAction.PROVIDER_PROBE:
            terminal.show_provider_probe(
                self._provider_service.probe(state, outcome.provider_symbol or "")
            )
        elif action is CommandAction.API_KEY_SET:
            self._provider_service.ensure_credential_required(state)
            try:
                secret = reader.read_secret("API key (input hidden): ")
            except (EOFError, KeyboardInterrupt):
                raise CredentialInputError from None
            status = self._provider_service.set_credential(state, secret)
            terminal.show_credential_status(status, action="stored")
        elif action is CommandAction.API_KEY_REMOVE:
            status = self._provider_service.remove_credential(state)
            terminal.show_credential_status(status, action="removed")
        elif action is CommandAction.API_KEY_TEST:
            validation = self._provider_service.test_credential(state)
            terminal.show_credential_validation(validation)
        elif action is CommandAction.SHOW_USAGE:
            terminal.show_provider_usage(self._provider_service.usage(state))
        else:
            terminal.show_outcome(outcome)
        return state

    def _handle_preset(
        self,
        state: SessionState,
        outcome: CommandOutcome,
        reader: CommandReader,
    ) -> SessionState:
        action = outcome.preset_action or ""
        terminal = self._context.terminal
        if action == "list":
            terminal.show_presets(self._preset_service.list())
            return state
        name = outcome.preset_name or ""
        if action == "save":
            saved = self._preset_service.save(state, name)
            terminal.show_preset(saved.preset, action="updated" if saved.replaced else "saved")
            return state
        if action == "show":
            terminal.show_preset(self._preset_service.get(name), action="shown")
            return state
        if action == "load":
            if state.active_strategy_id is not None:
                self._confirm_replacement(
                    reader,
                    "Replace active strategy, filters, and view settings with this preset? "
                    "[Yes/No]: ",
                )
            new_state, preset = self._preset_service.load(state, name)
            terminal.show_preset(preset, action="loaded")
            return new_state
        preset = self._preset_service.delete(name)
        terminal.show_preset(preset, action="deleted")
        return state

    def _handle_history(self, state: SessionState, outcome: CommandOutcome) -> SessionState:
        action = outcome.history_action or ""
        terminal = self._context.terminal
        if action == "list":
            terminal.show_history(self._history_service.list())
            return state
        run_id = outcome.history_id or ""
        if action == "show":
            terminal.show_history_record(self._history_service.get(run_id), action="shown")
            return state
        if action == "delete":
            terminal.show_history_record(self._history_service.delete(run_id), action="deleted")
            return state
        if action == "results":
            loaded_state, record = self._history_service.load_snapshot(state, run_id)
            terminal.show_history_record(record, action="loaded snapshot")
            terminal.show_result_page(self._result_service.current_page(loaded_state))
            return loaded_state
        rerun_state, record = self._history_service.rerun_state(state, run_id)
        rerun = self._screening_service.run(
            rerun_state,
            universe_id=record.result_snapshot.request.universe_id,
            limit=record.result_snapshot.request.limit,
            missing_data_policy=record.result_snapshot.request.missing_data_policy,
            allow_stale=record.result_snapshot.request.allow_stale,
            refresh=True,
        )
        terminal.show_history_record(record, action="rerun source snapshot")
        terminal.show_screening_result(rerun.result)
        return rerun.state

    def _handle_cache(self, outcome: CommandOutcome) -> None:
        if outcome.cache_action == "status":
            self._context.terminal.show_cache_status(self._context.provider_cache.status())
            return
        category: CacheCategory | None = None
        if outcome.cache_category is not None:
            try:
                category = CacheCategory(outcome.cache_category)
            except ValueError:
                raise CacheCategoryError from None
        count = self._context.provider_cache.clear(category)
        self._context.terminal.show_cache_cleared(count, category)

    def _active_strategy(self, state: SessionState) -> StrategyDefinition:
        if state.active_strategy_id is None:
            raise StrategyNotSelectedError
        return self._strategy_service.get(state.active_strategy_id)

    def _confirm_filter_replacement(self, reader: CommandReader) -> None:
        self._confirm_replacement(
            reader,
            "Replace active filters with strategy defaults? [Yes/No]: ",
        )

    def _confirm_replacement(self, reader: CommandReader, prompt: str) -> None:
        while True:
            try:
                response = reader.read_command(prompt)
            except (EOFError, KeyboardInterrupt):
                raise ConfirmationDeclinedError from None
            normalized = response.strip().casefold()
            if normalized in {"yes", "y"}:
                return
            if normalized in {"no", "n"}:
                raise ConfirmationDeclinedError
            self._context.terminal.show_confirmation_invalid()

    def _available_strategy_ids(
        self,
        state: SessionState,
        definitions: tuple[StrategyDefinition, ...],
    ) -> frozenset[str] | None:
        if state.active_provider_id is None:
            return None
        capabilities, _ = self._provider_service.capabilities(state)
        return frozenset(
            definition.strategy_id
            for definition in definitions
            if definition.required_capabilities.issubset(capabilities.features)
        )

    def _show_capability_assessment_if_selected(self, state: SessionState) -> None:
        if state.active_provider_id is None:
            return
        try:
            _, assessment = self._provider_service.capabilities(state)
        except ApplicationError as error:
            self._context.terminal.show_error(error)
            return
        self._context.terminal.show_capability_assessment(assessment)

    @staticmethod
    def _field_summary(definition: MetricDefinition) -> FieldSummary:
        return FieldSummary(
            canonical_name=definition.canonical_name,
            aliases=definition.aliases,
            display_name=definition.display_name,
            category=definition.category.value,
            data_type=definition.data_type.value,
            unit=definition.unit.value,
            operators=tuple(operator.value for operator in definition.allowed_operators),
            valid_range=(
                definition.valid_range.describe() if definition.valid_range is not None else "n/a"
            ),
            recommended_range=(
                definition.recommended_range.describe()
                if definition.recommended_range is not None
                else "n/a"
            ),
            range_guidance=definition.range_guidance,
            required_provider_capability=definition.required_provider_capability,
            null_handling=definition.null_handling.value,
        )
