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
from stock_screener.cli.readers import CommandReader
from stock_screener.domain.credentials import CredentialState
from stock_screener.domain.strategies import StrategyDefinition
from stock_screener.rendering.formatting import MetricDisplayFormatter


class _GuidedCancelled(Exception):
    """Internal control flow for safe menu cancellation."""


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

    def run(self, state: SessionState, reader: CommandReader) -> SessionState:
        """Run the guided setup and return either original or committed state."""

        original = state
        try:
            provider_state = self._choose_provider(original, reader)
            if provider_state is None:
                return original
            while True:
                definition = self._choose_strategy(reader)
                if definition is None:
                    return original
                selection = self.strategies.load(provider_state, definition)
                candidate = selection.state
                self._show_conditions(candidate, definition)
                action = self._choice(
                    reader,
                    GuidedMenuView(
                        title="Ready to continue",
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
                            GuidedMenuOption(number=0, label="Cancel"),
                        ),
                        prompt="Select [0/1/2/3]: ",
                    ),
                )
                if action == 0:
                    return original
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

    def _choose_provider(
        self,
        state: SessionState,
        reader: CommandReader,
    ) -> SessionState | None:
        descriptors = self.providers.providers()
        options: list[GuidedMenuOption] = []
        by_number: dict[int, str] = {}
        for number, descriptor in enumerate(descriptors, start=1):
            capabilities = self.providers.static_capabilities(descriptor.provider_id)
            description = (
                f"{descriptor.description} "
                f"{len(capabilities.features)} capability groups available."
            )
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
                title="Choose a data source",
                options=tuple(options),
                prompt="Select a provider number, or 0 to cancel: ",
            ),
        )
        if choice == 0:
            return None
        if keep_number is not None and choice == keep_number:
            return state
        selected = self.providers.select(state, by_number[choice])
        if (
            selected.descriptor.requires_api_key
            and selected.credential_status.state is CredentialState.MISSING
        ):
            return self._credential_required(state, selected.state, reader)
        return selected.state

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
        try:
            secret = reader.read_secret("API key (input hidden): ")
        except (EOFError, KeyboardInterrupt):
            raise _GuidedCancelled from None
        status = self.providers.set_credential(selected, secret)
        self.terminal.show_credential_status(status, action="stored")
        return selected

    def _choose_strategy(self, reader: CommandReader) -> StrategyDefinition | None:
        definitions = self.strategies.all()
        options = (
            *(
                GuidedMenuOption(
                    number=number,
                    label=definition.display_name,
                    description=definition.description,
                )
                for number, definition in enumerate(definitions, start=1)
            ),
            GuidedMenuOption(number=0, label="Cancel"),
        )
        choice = self._choice(
            reader,
            GuidedMenuView(
                title="What kind of stocks do you want to find?",
                options=options,
                prompt="Select a screening goal, or 0 to cancel: ",
            ),
        )
        return None if choice == 0 else definitions[choice - 1]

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
            options = [
                GuidedMenuOption(number=1, label="View the result table"),
            ]
            if top_match is not None:
                options.append(GuidedMenuOption(number=2, label="Open the highest-ranked stock"))
            options.extend(
                (
                    GuidedMenuOption(number=3, label="Return to Home"),
                    GuidedMenuOption(number=4, label="Return to the command prompt"),
                )
            )
            choice = self._choice(
                reader,
                GuidedMenuView(
                    title="What would you like to do next?",
                    options=tuple(options),
                    prompt="Select an option: ",
                ),
            )
            if choice == 1:
                self.terminal.show_result_page(self.results.current_page(state))
                if state.preferences.show_next_actions:
                    self.terminal.show_next_actions(("/detail <ticker>", "/save csv", "/home"))
                continue
            if choice == 2 and top_match is not None:
                self.terminal.show_result_detail(
                    self.results.detail(state, top_match.stock.identity.symbol, None)
                )
                if state.preferences.show_next_actions:
                    self.terminal.show_next_actions(("/results", "/save csv", "/home"))
                continue
            if choice == 3:
                self.terminal.show_home(self.dashboard.home(state))
            return

    def _choice(self, reader: CommandReader, view: GuidedMenuView) -> int:
        self.terminal.show_guided_menu(view)
        allowed = tuple(option.number for option in view.options)
        while True:
            try:
                raw = reader.read_command(view.prompt)
            except (EOFError, KeyboardInterrupt):
                raise _GuidedCancelled from None
            try:
                choice = int(raw.strip())
            except ValueError:
                self.terminal.show_guided_selection_invalid(allowed)
                continue
            if choice in allowed:
                return choice
            self.terminal.show_guided_selection_invalid(allowed)
