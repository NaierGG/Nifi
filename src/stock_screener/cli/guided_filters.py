"""Numbered Custom-screen filter editing built on the canonical filter service."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import GuidedMenuOption, GuidedMenuView
from stock_screener.application.filters import FilterService
from stock_screener.application.ports import TerminalPort
from stock_screener.cli.readers import CommandReader
from stock_screener.domain.errors import ApplicationError
from stock_screener.domain.filters import FilterOperator, MetricDataType
from stock_screener.filters.registry import MetricCategory, MetricDefinition, MetricRegistry
from stock_screener.localization import MessageKey, Translator
from stock_screener.rendering.formatting import MetricDisplayFormatter


class GuidedFilterCancelled(Exception):
    """Signal cancellation without committing the editor's working state."""


class GuidedFilterEnded(Exception):
    """Signal end-of-input during the editor."""


@dataclass(frozen=True, slots=True)
class GuidedFilterEditor:
    """Edit canonical filters through numbered choices and validated value input."""

    terminal: TerminalPort
    registry: MetricRegistry
    service: FilterService
    formatter: MetricDisplayFormatter

    def edit(self, state: SessionState, reader: CommandReader) -> SessionState:
        """Return a validated replacement state or raise a rollback signal."""

        current = state
        while True:
            self.terminal.show_filters(
                current.active_filters,
                number_format=current.preferences.number_format,
            )
            has_filters = bool(current.active_filters)
            action = self._choice(
                reader,
                GuidedMenuView(
                    title=Translator(current.preferences.language).text(MessageKey.CUSTOM_EDITOR),
                    summary=(
                        "Choose metrics and operators from numbered menus.",
                        "Values are validated by the same filter engine as Advanced mode.",
                    ),
                    options=(
                        GuidedMenuOption(number=1, label="Add a condition"),
                        GuidedMenuOption(
                            number=2,
                            label="Edit a condition",
                            enabled=has_filters,
                            unavailable_reason=(None if has_filters else "Add a condition first."),
                        ),
                        GuidedMenuOption(
                            number=3,
                            label="Remove a condition",
                            enabled=has_filters,
                            unavailable_reason=(None if has_filters else "Add a condition first."),
                        ),
                        GuidedMenuOption(
                            number=4,
                            label="Clear all conditions",
                            enabled=has_filters,
                            unavailable_reason=(
                                None if has_filters else "There are no conditions to clear."
                            ),
                        ),
                        GuidedMenuOption(
                            number=5,
                            label="Continue to review",
                            enabled=has_filters,
                            unavailable_reason=(
                                None
                                if has_filters
                                else "Add at least one condition before running."
                            ),
                        ),
                        GuidedMenuOption(number=0, label="Cancel setup"),
                    ),
                    prompt="Select an action: ",
                ),
            )
            if action == 0:
                raise GuidedFilterCancelled
            if action == 5:
                return current
            try:
                if action == 1:
                    current = self._add(current, reader)
                elif action == 2:
                    current = self._edit(current, reader)
                elif action == 3:
                    current = self._remove(current, reader)
                else:
                    current = self._clear(current, reader)
            except ApplicationError as error:
                self.terminal.show_error(error)

    def _add(self, state: SessionState, reader: CommandReader) -> SessionState:
        definition = self._select_metric(reader)
        tokens = self._condition_tokens(definition, reader)
        mutation = self.service.add(state, tokens)
        if mutation.condition is not None:
            self.terminal.show_filter_added(
                mutation.condition,
                number_format=state.preferences.number_format,
            )
        return mutation.state

    def _edit(self, state: SessionState, reader: CommandReader) -> SessionState:
        condition_id = self._select_existing(state, reader, "Choose a condition to edit")
        definition = self._select_metric(reader)
        tokens = self._condition_tokens(definition, reader)
        mutation = self.service.edit(state, condition_id, tokens)
        if mutation.condition is not None:
            self.terminal.show_filter_edited(
                mutation.condition,
                number_format=state.preferences.number_format,
            )
        return mutation.state

    def _remove(self, state: SessionState, reader: CommandReader) -> SessionState:
        condition_id = self._select_existing(state, reader, "Choose a condition to remove")
        mutation = self.service.remove(state, condition_id)
        if mutation.condition is not None:
            self.terminal.show_filter_removed(
                mutation.condition,
                number_format=state.preferences.number_format,
            )
        return mutation.state

    def _clear(self, state: SessionState, reader: CommandReader) -> SessionState:
        choice = self._choice(
            reader,
            GuidedMenuView(
                title="Clear all Custom conditions?",
                options=(
                    GuidedMenuOption(number=1, label="Yes, clear them"),
                    GuidedMenuOption(number=2, label="No, keep them"),
                ),
                prompt="Select [1/2]: ",
            ),
        )
        if choice == 2:
            return state
        mutation = self.service.reset(state)
        self.terminal.show_filter_reset(mutation.affected_count)
        return mutation.state

    def _select_existing(
        self,
        state: SessionState,
        reader: CommandReader,
        title: str,
    ) -> str:
        by_number = {
            number: condition.id for number, condition in enumerate(state.active_filters, start=1)
        }
        choice = self._choice(
            reader,
            GuidedMenuView(
                title=title,
                options=tuple(
                    GuidedMenuOption(
                        number=number,
                        label=(
                            f"{condition.id} - {self.formatter.label(condition.metric_name)} "
                            f"{condition.operator.value}"
                        ),
                    )
                    for number, condition in enumerate(state.active_filters, start=1)
                ),
                prompt="Select a condition: ",
            ),
        )
        return by_number[choice]

    def _select_metric(self, reader: CommandReader) -> MetricDefinition:
        categories = self.registry.categories()
        category_choice = self._choice(
            reader,
            GuidedMenuView(
                title="Choose a metric category",
                options=tuple(
                    GuidedMenuOption(
                        number=index,
                        label=self._category_label(category),
                    )
                    for index, category in enumerate(categories, start=1)
                ),
                prompt="Select a category: ",
            ),
        )
        category = categories[category_choice - 1]
        definitions = tuple(
            definition for definition in self.registry.all() if definition.category is category
        )
        metric_choice = self._choice(
            reader,
            GuidedMenuView(
                title=f"Choose a {self._category_label(category)} metric",
                options=tuple(
                    GuidedMenuOption(
                        number=index,
                        label=definition.display_name,
                        description=definition.range_guidance,
                    )
                    for index, definition in enumerate(definitions, start=1)
                ),
                prompt="Select a metric: ",
            ),
        )
        return definitions[metric_choice - 1]

    def _condition_tokens(
        self,
        definition: MetricDefinition,
        reader: CommandReader,
    ) -> tuple[str, ...]:
        operators = definition.allowed_operators
        operator_choice = self._choice(
            reader,
            GuidedMenuView(
                title=f"Choose how to compare {definition.display_name}",
                options=tuple(
                    GuidedMenuOption(
                        number=index,
                        label=self.formatter.operator_label(operator),
                        description=operator.value,
                    )
                    for index, operator in enumerate(operators, start=1)
                ),
                prompt="Select an operator: ",
            ),
        )
        operator = operators[operator_choice - 1]
        first = self._read_value(reader, definition, "Enter a value: ")
        values = [first]
        if operator is FilterOperator.BETWEEN:
            values.append(self._read_value(reader, definition, "Enter the upper value: "))
        return (definition.canonical_name, operator.value, *values)

    def _read_value(
        self,
        reader: CommandReader,
        definition: MetricDefinition,
        prompt: str,
    ) -> str:
        hint = self._value_hint(definition)
        while True:
            self.terminal.show_guided_menu(
                GuidedMenuView(
                    title=f"Set {definition.display_name}",
                    summary=(hint,),
                    options=(GuidedMenuOption(number=0, label="Enter the value below"),),
                    prompt=prompt,
                )
            )
            try:
                value = reader.read_choice(prompt).strip()
            except EOFError:
                raise GuidedFilterEnded from None
            except KeyboardInterrupt:
                raise GuidedFilterCancelled from None
            if value:
                return value
            self.terminal.show_guided_selection_invalid(())

    def _choice(self, reader: CommandReader, view: GuidedMenuView) -> int:
        self.terminal.show_guided_menu(view)
        allowed = tuple(option.number for option in view.options if option.enabled)
        while True:
            try:
                raw = reader.read_choice(view.prompt)
            except EOFError:
                raise GuidedFilterEnded from None
            except KeyboardInterrupt:
                raise GuidedFilterCancelled from None
            try:
                choice = int(raw.strip())
            except ValueError:
                self.terminal.show_guided_selection_invalid(allowed)
                continue
            if choice in allowed:
                return choice
            self.terminal.show_guided_selection_invalid(allowed)

    @staticmethod
    def _category_label(category: MetricCategory) -> str:
        return category.value.replace("_", " ").title()

    @staticmethod
    def _value_hint(definition: MetricDefinition) -> str:
        if definition.data_type is MetricDataType.BOOLEAN:
            return "Enter true or false."
        if definition.data_type is MetricDataType.TEXT:
            return "Enter one text value, such as NASDAQ or Technology."
        return "Enter a number. You may use %, $, K, M, B, or T where valid for this metric."
