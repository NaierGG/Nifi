"""Reusable numbered guided workflow built on existing application services."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import (
    GuidedConditionView,
    GuidedMenuOption,
    GuidedMenuView,
    GuidedRunSummary,
)
from stock_screener.application.dashboard import DashboardService
from stock_screener.application.ports import TerminalPort
from stock_screener.application.providers import ProviderService
from stock_screener.application.results import ResultService
from stock_screener.application.screening import ScreeningService
from stock_screener.application.strategies import StrategyService
from stock_screener.cli.guided_filters import (
    GuidedFilterCancelled,
    GuidedFilterEditor,
    GuidedFilterEnded,
)
from stock_screener.cli.readers import CommandReader
from stock_screener.domain.credentials import CredentialState
from stock_screener.domain.providers import (
    CredentialValidation,
    CredentialValidationState,
    ProviderCapabilities,
)
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.localization import MessageKey, Translator
from stock_screener.rendering.formatting import MetricDisplayFormatter


class _GuidedCancelled(Exception):
    """Internal control flow for safe menu cancellation."""


class _BackToProvider(Exception):
    """Internal control flow for one explicit wizard back action."""


class _UseDemoProvider(Exception):
    """Internal control flow for capability-recovery Demo selection."""


class _GuidedEnded(Exception):
    """Internal control flow for end-of-input in a guided interaction."""


@dataclass(frozen=True, slots=True)
class GuidedSessionOutcome:
    """Exit from the persistent Guided Home without overloading session state."""

    state: SessionState
    exit_requested: bool = False
    enter_advanced: bool = False
    end_of_input: bool = False


@dataclass(frozen=True, slots=True)
class GuidedFlow:
    """Coordinate menus while committing only validated replacement state."""

    terminal: TerminalPort
    providers: ProviderService
    strategies: StrategyService
    screening: ScreeningService
    results: ResultService
    dashboard: DashboardService
    formatter: MetricDisplayFormatter
    filter_editor: GuidedFilterEditor

    def home_session(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> GuidedSessionOutcome:
        """Keep Guided users in a numbered, state-aware Home experience."""

        current = state
        translator = Translator(current.preferences.language)
        try:
            while True:
                self.terminal.show_home(self.dashboard.home(current))
                translator = Translator(current.preferences.language)
                options = [
                    GuidedMenuOption(
                        number=1,
                        label=translator.text(MessageKey.START_SCREEN),
                    )
                ]
                if current.last_screening_result is not None:
                    options.extend(
                        (
                            GuidedMenuOption(
                                number=2,
                                label=translator.text(MessageKey.BROWSE_RESULTS),
                            ),
                            GuidedMenuOption(
                                number=3,
                                label=translator.text(MessageKey.OPEN_RESULT),
                            ),
                        )
                    )
                options.extend(
                    (
                        GuidedMenuOption(
                            number=8,
                            label=translator.text(MessageKey.ADVANCED_PROMPT),
                            description=translator.text(MessageKey.ADVANCED_PROMPT_DESCRIPTION),
                        ),
                        GuidedMenuOption(number=0, label=translator.text(MessageKey.EXIT)),
                    )
                )
                choice = self._choice(
                    reader,
                    GuidedMenuView(
                        title=translator.text(MessageKey.GUIDED_HOME_TITLE),
                        summary=(translator.text(MessageKey.GUIDED_HOME_SUMMARY),),
                        options=tuple(options),
                        prompt=translator.text(MessageKey.SELECT_ACTION),
                    ),
                )
                if choice == 0:
                    return GuidedSessionOutcome(current, exit_requested=True)
                if choice == 8:
                    return GuidedSessionOutcome(current, enter_advanced=True)
                if choice == 1:
                    current = self.run(current, reader)
                    continue
                if choice == 2:
                    current = self._browse_results(current, reader)
                    continue
                if choice == 3:
                    self._choose_result_detail(current, reader)
        except _GuidedCancelled:
            self.terminal.show_interrupted()
            return GuidedSessionOutcome(current)
        except _GuidedEnded:
            return GuidedSessionOutcome(current, end_of_input=True)

    def run(self, state: SessionState, reader: CommandReader) -> SessionState:
        """Run the guided setup and return either original or committed state."""

        original = state
        try:
            provider_selection = self._choose_provider(original, reader)
            if provider_selection is None:
                return original
            provider_state, capabilities = provider_selection
            while True:
                try:
                    definition = self._choose_strategy(reader, capabilities)
                except _BackToProvider:
                    provider_selection = self._choose_provider(original, reader)
                    if provider_selection is None:
                        return original
                    provider_state, capabilities = provider_selection
                    continue
                except _UseDemoProvider:
                    provider_selection = self._select_demo(original)
                    if provider_selection is None:
                        return original
                    provider_state, capabilities = provider_selection
                    continue
                if definition is None:
                    return original
                selection = self.strategies.load(provider_state, definition)
                candidate = selection.state
                if definition.strategy_id == "custom":
                    try:
                        candidate = self.filter_editor.edit(candidate, reader)
                    except GuidedFilterCancelled:
                        return original
                    except GuidedFilterEnded:
                        raise _GuidedEnded from None
                self._show_conditions(candidate, definition)
                action = self._choice(
                    reader,
                    GuidedMenuView(
                        title="Ready to continue",
                        step="Step 3 of 3 - Review and run",
                        summary=(
                            f"Data source: {provider_state.active_provider_id}",
                            f"Screen: {definition.display_name} v{definition.version}",
                            f"Conditions: {len(candidate.active_filters)}",
                        ),
                        options=(
                            GuidedMenuOption(
                                number=1,
                                label="Run this screen now",
                            ),
                            GuidedMenuOption(
                                number=2,
                                label="Load these conditions and return to the command prompt",
                            ),
                            GuidedMenuOption(
                                number=3,
                                label="Choose another strategy",
                            ),
                            GuidedMenuOption(number=9, label="Back to data source"),
                            GuidedMenuOption(number=0, label="Cancel"),
                        ),
                        prompt="Select an option: ",
                    ),
                )
                if action == 0:
                    return original
                if action == 9:
                    provider_selection = self._choose_provider(original, reader)
                    if provider_selection is None:
                        return original
                    provider_state, capabilities = provider_selection
                    continue
                if action == 3:
                    continue
                if action == 2:
                    self.terminal.show_strategy_selected(
                        definition,
                        replaced_filter_count=selection.replaced_filter_count,
                        active_filters=candidate.active_filters,
                        number_format=candidate.preferences.number_format,
                    )
                    if candidate.preferences.show_next_actions:
                        self.terminal.show_next_actions(("/run", "/filters", "/home"))
                    return candidate
                self.terminal.show_guided_run_started(
                    provider_name=provider_state.active_provider_id or "Not selected",
                    strategy_name=definition.display_name,
                    active_filter_count=len(candidate.active_filters),
                )
                run = self.screening.run(
                    candidate,
                    universe_id=candidate.universe_id,
                    limit=candidate.result_limit,
                    missing_data_policy=candidate.missing_data_policy,
                    allow_stale=candidate.allow_stale,
                )
                completed = run.state
                try:
                    self._post_run(completed, definition, reader)
                except _GuidedCancelled:
                    # The run and immutable history snapshot are already complete. Keep the
                    # validated result while treating interruption of only the follow-up menu
                    # as a safe return to the shell.
                    self.terminal.show_interrupted()
                return completed
        except _GuidedCancelled:
            self.terminal.show_interrupted()
            return original
        except _GuidedEnded:
            return original

    def _choose_provider(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> tuple[SessionState, ProviderCapabilities] | None:
        while True:
            try:
                return self._choose_provider_once(state, reader)
            except _BackToProvider:
                continue

    def _choose_provider_once(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> tuple[SessionState, ProviderCapabilities] | None:
        descriptors = self.providers.providers()
        options: list[GuidedMenuOption] = []
        by_number: dict[int, str] = {}
        for number, descriptor in enumerate(descriptors, start=1):
            mode = (
                "Offline demo; no API key or network connection required."
                if descriptor.is_demo
                else (
                    "Live market data; a valid API key is required before choosing a screen."
                    if descriptor.requires_api_key
                    else "Live market data; no API key is required."
                )
            )
            description = f"{mode} {descriptor.description}"
            options.append(
                GuidedMenuOption(
                    number=number,
                    label=descriptor.display_name,
                    description=description,
                )
            )
            by_number[number] = descriptor.provider_id
        keep_number: int | None = None
        if state.active_provider_id is not None:
            keep_number = len(options) + 1
            options.append(
                GuidedMenuOption(
                    number=keep_number,
                    label="Keep current provider",
                    description=f"Continue with {state.active_provider_id}.",
                )
            )
        options.append(GuidedMenuOption(number=0, label="Cancel"))
        choice = self._choice(
            reader,
            GuidedMenuView(
                title=Translator(state.preferences.language).text(MessageKey.CHOOSE_PROVIDER),
                step="Step 1 of 3 - Data source",
                options=tuple(options),
                prompt="Select a provider number, or 0 to cancel: ",
            ),
        )
        if choice == 0:
            return None
        if keep_number is not None and choice == keep_number:
            selected = self.providers.select(state, state.active_provider_id or "")
        else:
            selected = self.providers.select(state, by_number[choice])
        if (
            selected.descriptor.requires_api_key
            and selected.credential_status.state is CredentialState.MISSING
        ):
            credential_state = self._credential_required(state, selected.state, reader)
            if credential_state is None:
                return None
            selected = self.providers.select(
                credential_state, credential_state.active_provider_id or ""
            )
        elif selected.descriptor.requires_api_key:
            credential_state = self._validate_existing_credential(state, selected.state, reader)
            if credential_state is None:
                return None
            selected = self.providers.select(
                credential_state, credential_state.active_provider_id or ""
            )
        capabilities = self.providers.account_capabilities(selected.state)
        self.terminal.show_provider_selected(
            selected.descriptor,
            selected.credential_status,
            selected.assessment,
        )
        return selected.state, capabilities

    def _select_demo(
        self,
        state: SessionState,
    ) -> tuple[SessionState, ProviderCapabilities] | None:
        """Select the registered offline provider without hard-coding its ID."""

        demo = next(
            (descriptor for descriptor in self.providers.providers() if descriptor.is_demo),
            None,
        )
        if demo is None:
            return None
        selected = self.providers.select(state, demo.provider_id)
        capabilities = self.providers.account_capabilities(selected.state)
        self.terminal.show_provider_selected(
            selected.descriptor,
            selected.credential_status,
            selected.assessment,
        )
        return selected.state, capabilities

    def _credential_required(
        self,
        original: SessionState,
        selected: SessionState,
        reader: CommandReader,
    ) -> SessionState | None:
        demo = next(
            (descriptor for descriptor in self.providers.providers() if descriptor.is_demo),
            None,
        )
        options = [
            GuidedMenuOption(number=1, label="Enter an API key securely"),
        ]
        if demo is not None and demo.provider_id != selected.active_provider_id:
            options.append(
                GuidedMenuOption(
                    number=2,
                    label=f"Use {demo.display_name} instead",
                )
            )
        options.append(GuidedMenuOption(number=0, label="Cancel"))
        choice = self._choice(
            reader,
            GuidedMenuView(
                title="This provider requires an API key",
                options=tuple(options),
                prompt="Select an option: ",
            ),
        )
        if choice == 0:
            return None
        if choice == 2 and demo is not None:
            return self.providers.select(original, demo.provider_id).state
        validation = self._read_store_and_validate(selected, reader)
        if validation.state is CredentialValidationState.VALID:
            return selected
        return self._credential_retry(original, selected, reader, validation)

    def _validate_existing_credential(
        self,
        original: SessionState,
        selected: SessionState,
        reader: CommandReader,
    ) -> SessionState | None:
        validation = self.providers.test_credential(selected)
        self.terminal.show_credential_validation(validation)
        if validation.state is CredentialValidationState.VALID:
            return selected
        return self._credential_retry(original, selected, reader, validation)

    def _read_store_and_validate(
        self,
        selected: SessionState,
        reader: CommandReader,
    ) -> CredentialValidation:
        try:
            secret = reader.read_secret("API key (input hidden): ")
        except (EOFError, KeyboardInterrupt):
            raise _GuidedCancelled from None
        status = self.providers.set_credential(selected, secret)
        self.terminal.show_credential_status(status, action="stored")
        validation = self.providers.test_credential(selected)
        self.terminal.show_credential_validation(validation)
        return validation

    def _credential_retry(
        self,
        original: SessionState,
        selected: SessionState,
        reader: CommandReader,
        validation: CredentialValidation,
    ) -> SessionState | None:
        demo = next(
            (descriptor for descriptor in self.providers.providers() if descriptor.is_demo),
            None,
        )
        descriptor = self.providers.active_provider(selected).descriptor()
        while True:
            explanation: tuple[str, ...]
            if validation.state is CredentialValidationState.REJECTED:
                title = "The provider rejected this API key"
                explanation = (
                    f"Confirm that the key belongs to {descriptor.display_name} and is active "
                    "in that provider's dashboard.",
                    "Nifi removed accidental surrounding whitespace before validation.",
                )
            else:
                title = "The API key could not be verified"
                explanation = (
                    "The provider or network was temporarily unavailable; the stored key has "
                    "not been proven invalid.",
                )
            options = [
                GuidedMenuOption(number=1, label="Enter a different API key securely"),
                GuidedMenuOption(number=2, label="Retry validation with the stored key"),
            ]
            if demo is not None:
                options.append(GuidedMenuOption(number=3, label=f"Use {demo.display_name} instead"))
            options.extend(
                (
                    GuidedMenuOption(number=9, label="Choose a different data source"),
                    GuidedMenuOption(number=0, label="Cancel setup"),
                )
            )
            choice = self._choice(
                reader,
                GuidedMenuView(
                    title=title,
                    step="Step 1 of 3 - Data source",
                    summary=(
                        *explanation,
                        "No strategy or scan has been started.",
                    ),
                    options=tuple(options),
                    prompt="Select an option: ",
                ),
            )
            if choice == 0:
                return None
            if choice == 9:
                raise _BackToProvider
            if choice == 3 and demo is not None:
                return self.providers.select(original, demo.provider_id).state
            if choice == 1:
                validation = self._read_store_and_validate(selected, reader)
            else:
                validation = self.providers.test_credential(selected)
                self.terminal.show_credential_validation(validation)
            if validation.state is CredentialValidationState.VALID:
                return selected

    def _choose_strategy(
        self,
        reader: CommandReader,
        capabilities: ProviderCapabilities,
    ) -> StrategyDefinition | None:
        definitions = self.strategies.all()
        by_number: dict[int, StrategyDefinition] = {}
        options: list[GuidedMenuOption] = []
        for number, definition in enumerate(definitions, start=1):
            missing = self.strategies.unavailable_requirements(
                definition,
                capabilities,
            )
            enabled = not missing
            options.append(
                GuidedMenuOption(
                    number=number,
                    label=definition.display_name,
                    description=definition.description,
                    enabled=enabled,
                    unavailable_reason=(self._unavailable_reason(missing) if missing else None),
                )
            )
            if enabled:
                by_number[number] = definition
        summary = [f"Data source: {capabilities.provider_id}"]
        demo = next(
            (
                descriptor
                for descriptor in self.providers.providers()
                if descriptor.is_demo and descriptor.provider_id != capabilities.provider_id
            ),
            None,
        )
        if not by_number:
            active_descriptor = next(
                (
                    descriptor
                    for descriptor in self.providers.providers()
                    if descriptor.provider_id == capabilities.provider_id
                ),
                None,
            )
            if active_descriptor is not None and active_descriptor.requires_api_key:
                summary.append(
                    "The API key is valid and remains securely stored, but this account "
                    "cannot supply the data needed for a screen."
                )
            else:
                summary.append("This data source cannot supply the data needed for a screen.")
            summary.append(
                "Recovery actions are shown first. Unavailable screens remain listed below."
            )
            recovery_options: list[GuidedMenuOption] = []
            if demo is not None:
                recovery_options.append(
                    GuidedMenuOption(
                        number=8,
                        label=f"Continue with {demo.display_name}",
                        description=(
                            "Use deterministic offline sample data. No API key is required."
                        ),
                    )
                )
            recovery_options.extend(
                (
                    GuidedMenuOption(number=9, label="Choose another data source"),
                    GuidedMenuOption(
                        number=0,
                        label="Cancel setup",
                        description=(
                            "Restore the session from before /start. Stored credentials "
                            "are not deleted."
                        ),
                    ),
                )
            )
            options = [*recovery_options, *options]
        else:
            options.extend(
                (
                    GuidedMenuOption(number=9, label="Choose another data source"),
                    GuidedMenuOption(
                        number=0,
                        label="Cancel setup",
                        description=(
                            "Restore the session from before /start. Stored credentials "
                            "are not deleted."
                        ),
                    ),
                )
            )
        choice = self._choice(
            reader,
            GuidedMenuView(
                title="What kind of stocks do you want to find?",
                step="Step 2 of 3 - Screening goal",
                summary=tuple(summary),
                options=tuple(options),
                prompt=(
                    "Select an available number, or 0 to cancel: "
                    if by_number
                    else ("Select 8, 9, or 0: " if demo is not None else "Select 9 or 0: ")
                ),
            ),
        )
        if choice == 8 and demo is not None:
            raise _UseDemoProvider
        if choice in {0, 9}:
            if choice == 9:
                raise _BackToProvider
            return None
        return by_number[choice]

    def _unavailable_reason(self, missing: tuple[str, ...]) -> str:
        labels = tuple(self._requirement_label(item) for item in missing)
        visible = labels[:3]
        remaining = len(labels) - len(visible)
        suffix = f", and {remaining} more" if remaining else ""
        return f"Missing {', '.join(visible)}{suffix}."

    def _requirement_label(self, requirement: str) -> str:
        kind, separator, value = requirement.partition(":")
        if not separator:
            return "required provider data"
        if kind == "metric":
            return self.formatter.label(value).casefold()
        if kind == "universe":
            return "requested stock universe"
        feature_labels = {
            "security_universe": "stock universe",
            "quote_data": "quote data",
            "company_profiles": "company profiles",
            "fundamental_ratios": "fundamental ratios",
            "financial_statements": "financial statements",
            "historical_prices": "historical prices",
            "technical_input_data": "technical price history",
            "usage_rate_limits": "usage information",
        }
        return feature_labels.get(value, "required provider data")

    def _show_conditions(
        self,
        state: SessionState,
        definition: StrategyDefinition,
    ) -> None:
        rows = tuple(
            GuidedConditionView(
                position=index,
                metric_name=condition.metric_name,
                metric_label=self.formatter.label(condition.metric_name),
                operator_text=self.formatter.operator_label(condition.operator),
                value_text=self.formatter.format_filter_operands(
                    condition.metric_name,
                    tuple(condition.operands),
                    state.preferences.number_format,
                ),
            )
            for index, condition in enumerate(state.active_filters, start=1)
        )
        self.terminal.show_guided_conditions(definition.display_name, rows)

    def _post_run(
        self,
        state: SessionState,
        definition: StrategyDefinition,
        reader: CommandReader,
    ) -> None:
        result = state.last_screening_result
        if result is None:
            return
        top_match = min(result.matches, key=lambda item: item.rank) if result.matches else None
        self.terminal.show_guided_run_summary(
            GuidedRunSummary(
                strategy_name=definition.display_name,
                matched=result.counts.matched,
                returned=result.counts.returned,
                active_filter_count=len(state.active_filters),
                top_symbol=(top_match.stock.identity.symbol if top_match is not None else None),
            )
        )
        if not result.matches:
            self.terminal.show_guided_zero_results(active_filter_count=len(state.active_filters))
        while True:
            options: list[GuidedMenuOption] = []
            next_number = 1
            if result.matches:
                options.append(GuidedMenuOption(number=next_number, label="Browse the result list"))
                next_number += 1
            if top_match is not None:
                options.append(GuidedMenuOption(number=next_number, label="Open the first result"))
                detail_number = next_number
                next_number += 1
            else:
                detail_number = None
            options.extend(
                (
                    GuidedMenuOption(number=next_number, label="Finish this result review"),
                    GuidedMenuOption(number=8, label="Finish this guided screen"),
                )
            )
            home_number = next_number
            choice = self._choice(
                reader,
                GuidedMenuView(
                    title="What would you like to do next?",
                    options=tuple(options),
                    prompt="Select an option: ",
                ),
            )
            if result.matches and choice == 1:
                self.terminal.show_guided_result_page(self.results.current_page(state))
                continue
            if detail_number is not None and choice == detail_number and top_match is not None:
                self.terminal.show_guided_result_detail(
                    self.results.detail(state, top_match.stock.identity.symbol, None)
                )
                continue
            if choice == home_number:
                return
            return

    def _browse_results(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> SessionState:
        current = state
        while True:
            page = self.results.current_page(current)
            self.terminal.show_guided_result_page(page)
            options = [GuidedMenuOption(number=1, label="Open a result from this page")]
            if page.page < page.total_pages:
                options.append(GuidedMenuOption(number=2, label="Next page"))
            if page.page > 1:
                options.append(GuidedMenuOption(number=3, label="Previous page"))
            options.append(GuidedMenuOption(number=0, label="Back"))
            choice = self._choice(
                reader,
                GuidedMenuView(
                    title="Browse results",
                    summary=(
                        f"Page {page.page} of {page.total_pages}",
                        f"{page.total_rows} result(s)",
                    ),
                    options=tuple(options),
                    prompt="Select an action: ",
                ),
            )
            if choice == 0:
                return current
            if choice == 1:
                self._choose_result_detail(current, reader)
                continue
            if choice == 2 and page.page < page.total_pages:
                current = self.results.move(current, 1).state
                continue
            if choice == 3 and page.page > 1:
                current = self.results.move(current, -1).state

    def _choose_result_detail(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> None:
        page = self.results.current_page(state)
        if not page.matches:
            self.terminal.show_guided_zero_results(active_filter_count=len(state.active_filters))
            return
        by_number = {
            number: match.stock.identity.symbol
            for number, match in enumerate(page.matches, start=1)
        }
        options = (
            *(
                GuidedMenuOption(
                    number=number,
                    label=symbol,
                    description=f"Result #{page.matches[number - 1].rank}",
                )
                for number, symbol in by_number.items()
            ),
            GuidedMenuOption(number=0, label="Back"),
        )
        choice = self._choice(
            reader,
            GuidedMenuView(
                title="Choose a stock to open",
                options=options,
                prompt="Select a result: ",
            ),
        )
        if choice != 0:
            self.terminal.show_guided_result_detail(
                self.results.detail(state, by_number[choice], None)
            )

    def _choice(self, reader: CommandReader, view: GuidedMenuView) -> int:
        self.terminal.show_guided_menu(view)
        allowed = tuple(option.number for option in view.options if option.enabled)
        while True:
            try:
                raw = reader.read_choice(view.prompt)
            except EOFError:
                raise _GuidedEnded from None
            except KeyboardInterrupt:
                raise _GuidedCancelled from None
            try:
                choice = int(raw.strip())
            except ValueError:
                self.terminal.show_guided_selection_invalid(allowed)
                continue
            if choice in allowed:
                return choice
            self.terminal.show_guided_selection_invalid(allowed)
