"""Context-aware command-palette and safe-history tests."""

from __future__ import annotations

from io import StringIO
from types import SimpleNamespace
from typing import cast

import pytest
from prompt_toolkit import PromptSession
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from prompt_toolkit.input import DummyInput
from prompt_toolkit.key_binding.key_processor import KeyPressEvent
from prompt_toolkit.layout.containers import (
    ConditionalContainer,
    FloatContainer,
    HSplit,
    Window,
)
from prompt_toolkit.layout.menus import CompletionsMenu, MultiColumnCompletionsMenu
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from stock_screener.application.context import SessionState
from stock_screener.application.preferences import PreferenceService
from stock_screener.application.presets import PresetService
from stock_screener.cli.completion import (
    CompletionCandidate,
    CompletionContext,
    build_completion_context,
)
from stock_screener.cli.readers import (
    COMMAND_PALETTE_STYLE,
    InteractiveCommandReader,
    PromptToolkitCommandReader,
    SafeBoundedHistory,
    SlashCommandCompleter,
    _command_key_bindings,
    _FullWidthCompletionsMenuControl,
    _position_completion_menu_above,
    create_interactive_command_reader,
)
from stock_screener.commands.dispatcher import create_command_registry
from stock_screener.filters.registry import create_metric_registry
from stock_screener.strategies import create_strategy_registry
from tests.helpers import SequenceReader, application_context, shell_for


def _context() -> CompletionContext:
    return CompletionContext(
        commands=(
            CompletionCandidate("/start", "Guided setup"),
            CompletionCandidate("/home", "Session dashboard"),
            CompletionCandidate("/scan", "Choose strategy"),
            CompletionCandidate("/filter", "Manage filters"),
            CompletionCandidate("/exit", "Exit"),
        ),
        strategies=(
            CompletionCandidate("rapid-movers", "Rapid Movers"),
            CompletionCandidate("undervalued", "Undervalued"),
        ),
        providers=(
            CompletionCandidate("demo", "Offline"),
            CompletionCandidate("fmp", "Financial Modeling Prep"),
        ),
        metrics=tuple(
            CompletionCandidate(value)
            for value in (
                "relative_volume",
                "revenue_growth_yoy",
                "roe",
                "roa",
                "roic",
                "rsi14",
            )
        ),
        metric_operators=(
            (
                "roe",
                tuple(CompletionCandidate(value) for value in (">=", ">", "<=", "<", "between")),
            ),
        ),
        tickers=(
            CompletionCandidate("ALFA"),
            CompletionCandidate("VALUE"),
        ),
        presets=(
            CompletionCandidate("my_value"),
            CompletionCandidate("momentum"),
        ),
        settings=(
            CompletionCandidate("interaction_mode"),
            CompletionCandidate("page_size"),
            CompletionCandidate("confirm_exit"),
        ),
        setting_values=(
            (
                "interaction_mode",
                (
                    CompletionCandidate("guided"),
                    CompletionCandidate("advanced"),
                ),
            ),
            (
                "confirm_exit",
                (
                    CompletionCandidate("yes"),
                    CompletionCandidate("no"),
                ),
            ),
        ),
        result_fields=(
            CompletionCandidate("score"),
            CompletionCandidate("price"),
            CompletionCandidate("roe"),
        ),
    )


def _values(text: str) -> tuple[str, ...]:
    completer = SlashCommandCompleter(_context())
    return tuple(
        completion.text
        for completion in completer.get_completions(
            Document(text=text, cursor_position=len(text)),
            CompleteEvent(completion_requested=True),
        )
    )


def test_slash_lists_registered_commands_with_prefix_and_fuzzy_matching() -> None:
    assert _values("/")[:3] == ("/start", "/home", "/scan")
    assert _values("/sca")[0] == "/scan"
    assert _values("/strt")[0] == "/start"


def test_subcommand_strategy_and_provider_completion() -> None:
    assert _values("/filter ") == ("add", "edit", "remove", "reset")
    assert _values("/scan ")[:2] == ("rapid-movers", "undervalued")
    assert _values("/provider select ") == ("demo", "fmp")


def test_metric_and_valid_operator_completion() -> None:
    assert _values("/filter add r") == (
        "relative_volume",
        "revenue_growth_yoy",
        "roe",
        "roa",
        "roic",
        "rsi14",
    )
    assert _values("/filter add roe ") == (">=", ">", "<=", "<", "between")


def test_result_ticker_sort_and_column_completion() -> None:
    assert _values("/detail ") == ("ALFA", "VALUE")
    assert _values("/sort ") == ("score", "price", "roe")
    assert _values("/sort score ") == ("asc", "desc")
    assert _values("/columns add ") == ("score", "price", "roe")


def test_settings_preset_and_export_completion() -> None:
    assert _values("/preset load ") == ("my_value", "momentum")
    assert _values("/settings set ") == (
        "interaction_mode",
        "page_size",
        "confirm_exit",
    )
    assert _values("/settings set interaction_mode ") == ("guided", "advanced")
    assert _values("/save ") == ("csv", "json")


def test_remaining_contextual_surfaces_and_unknown_context() -> None:
    assert _values("/provider ") == ("list", "select", "capabilities", "probe")
    assert _values("/detail ALFA ") == (
        "market",
        "valuation",
        "financials",
        "technical",
        "risks",
    )
    assert _values("/preset ") == ("list", "save", "load", "show", "delete")
    assert _values("/settings ") == ("get", "set", "reset")
    assert _values("/columns ") == ("add", "remove", "reset")
    assert _values("/apikey ") == ("set", "remove", "test")
    assert _values("/home ") == ()


def test_context_is_built_from_existing_registries_and_local_state() -> None:
    context = application_context(Console(file=StringIO(), force_terminal=False))
    metrics = create_metric_registry()
    strategies = create_strategy_registry()
    snapshot = build_completion_context(
        state=SessionState(),
        commands=create_command_registry(),
        strategies=strategies,
        providers=context.provider_registry,
        metrics=metrics,
        preferences=PreferenceService(context.preference_repository),
        presets=PresetService(
            context.preset_repository,
            strategies,
            metrics,
            context.clock,
        ),
    )

    assert snapshot.commands[0].value == "/start"
    assert any(item.value == "undervalued" for item in snapshot.strategies)
    assert tuple(item.value for item in snapshot.providers) == ("demo",)
    assert any(item.value == "roe" for item in snapshot.metrics)
    assert snapshot.operators_for("roe")
    assert snapshot.values_for("confirm_exit") == (
        CompletionCandidate("yes"),
        CompletionCandidate("no"),
    )
    assert any(item.value == "score" for item in snapshot.result_fields)


def test_history_is_bounded_and_never_records_apikey_commands() -> None:
    history = SafeBoundedHistory(limit=2)
    history.append_string("/home")
    history.append_string("/apikey set synthetic-never-store")
    history.append_string("/results")
    history.append_string("/exit")

    assert history.entries() == ("/results", "/exit")
    assert all("synthetic-never-store" not in item for item in history.get_strings())


def test_history_rejects_empty_and_oversized_values_and_loads_newest_first() -> None:
    history = SafeBoundedHistory(limit=3)
    history.store_string(" ")
    history.store_string("x" * 4_097)
    history.store_string("/home")
    history.store_string("/results")

    assert tuple(history.load_history_strings()) == ("/results", "/home")


def test_completion_text_and_description_are_terminal_sanitized_and_bounded() -> None:
    candidate = CompletionCandidate("/safe\x1b[31m", "description\x00" + "x" * 200)

    assert candidate.value == "/safe[31m"
    assert "\x00" not in candidate.description
    assert len(candidate.description) == 120


def test_completion_candidate_rejects_empty_or_multitoken_values() -> None:
    with pytest.raises(ValueError):
        CompletionCandidate("\x00")
    with pytest.raises(ValueError):
        CompletionCandidate("two words")


def test_prompt_reader_uses_context_sanitizes_commands_and_hides_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeSession:
        def prompt(self, prompt: str, **kwargs: object) -> str:
            if kwargs.get("is_password") is True:
                assert prompt == "Secret: "
                return "hidden-value"
            assert prompt == "NIFI> "
            return "/home\x1b"

    monkeypatch.setattr(
        "stock_screener.cli.readers.PromptSession",
        lambda **kwargs: FakeSession(),
    )
    reader = PromptToolkitCommandReader()
    reader.set_completion_context(_context())

    assert reader.read_command("NIFI> ") == "/home"
    assert reader.read_secret("Secret: ") == "hidden-value"


def test_numbered_choices_use_a_separate_non_history_prompt_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[dict[str, object]] = []

    class FakeSession:
        def __init__(self, **kwargs: object) -> None:
            created.append(kwargs)

        def prompt(self, prompt: str, **kwargs: object) -> str:
            del kwargs
            assert prompt == "Select: "
            return "1"

    history = SafeBoundedHistory()
    monkeypatch.setattr("stock_screener.cli.readers.PromptSession", FakeSession)

    reader = PromptToolkitCommandReader(history=history)

    assert reader.read_choice("Select: ") == "1"
    assert created[0]["history"] is history
    assert "history" not in created[1]
    assert "history" not in created[2]
    assert history.entries() == ()


def test_prompt_reader_masks_secret_and_does_not_store_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prompt_calls: list[tuple[str, dict[str, object]]] = []

    class FakeSession:
        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def prompt(self, prompt: str, **kwargs: object) -> str:
            prompt_calls.append((prompt, kwargs))
            return "synthetic-secret"

    history = SafeBoundedHistory()
    monkeypatch.setattr("stock_screener.cli.readers.PromptSession", FakeSession)
    reader = PromptToolkitCommandReader(history=history)

    assert reader.read_secret("API key (input hidden): ") == "synthetic-secret"
    assert prompt_calls == [
        ("API key (input hidden): ", {"is_password": True}),
    ]
    assert history.entries() == ()


def test_prompt_reader_secret_runtime_failure_uses_secure_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created = 0

    class FakeSession:
        def __init__(self, **kwargs: object) -> None:
            nonlocal created
            del kwargs
            self.index = created
            created += 1

        def prompt(self, prompt: str, **kwargs: object) -> str:
            del prompt, kwargs
            if self.index == 2:
                raise RuntimeError("synthetic prompt failure")
            return ""

    monkeypatch.setattr("stock_screener.cli.readers.PromptSession", FakeSession)
    monkeypatch.setattr(
        "stock_screener.cli.readers.getpass",
        lambda prompt: "fallback-secret" if prompt == "Secret: " else "",
    )

    assert PromptToolkitCommandReader().read_secret("Secret: ") == "fallback-secret"


def test_palette_key_bindings_cover_completion_and_history_navigation() -> None:
    calls: list[str] = []

    class FakeBuffer:
        complete_state: object | None = None

        def start_completion(self, *, select_first: bool) -> None:
            calls.append(f"start:{select_first}")

        def cancel_completion(self) -> None:
            calls.append("cancel")

        def validate_and_handle(self) -> None:
            calls.append("accept")

        def history_backward(self) -> None:
            calls.append("history-up")

        def history_forward(self) -> None:
            calls.append("history-down")

        def complete_previous(self) -> None:
            calls.append("complete-up")

        def complete_next(self) -> None:
            calls.append("complete-down")

        def apply_completion(self, completion: object) -> None:
            calls.append(f"apply:{completion}")

    buffer = FakeBuffer()
    event = cast(KeyPressEvent, SimpleNamespace(current_buffer=buffer))
    bindings = _command_key_bindings().bindings
    for binding in bindings:
        binding.handler(event)

    assert calls == [
        "start:False",
        "cancel",
        "start:True",
        "accept",
        "history-up",
        "history-down",
    ]

    calls.clear()
    buffer.complete_state = SimpleNamespace(current_completion="chosen")
    for binding in bindings[2:]:
        binding.handler(event)
    assert calls == ["apply:chosen", "apply:chosen", "complete-up", "complete-down"]


def test_palette_is_anchored_above_left_with_black_and_white_style() -> None:
    session: PromptSession[str] = PromptSession(
        input=DummyInput(),
        output=DummyOutput(),
    )
    _position_completion_menu_above(session)
    stack = [session.layout.container]
    top_menus: list[Window] = []
    while stack:
        container = stack.pop()
        if isinstance(container, FloatContainer):
            assert not any(
                isinstance(
                    item.content,
                    (CompletionsMenu, MultiColumnCompletionsMenu),
                )
                for item in container.floats
            )
            assert isinstance(container.content, HSplit)
            first = container.content.children[0]
            assert isinstance(first, ConditionalContainer)
            assert isinstance(first.content, Window)
            assert isinstance(first.content.content, _FullWidthCompletionsMenuControl)
            assert first.content.dont_extend_width() is False
            assert first.content.width is not None
            top_menus.append(first.content)
        stack.extend(container.get_children())

    assert top_menus
    rules = dict(COMMAND_PALETTE_STYLE.style_rules)
    assert rules["completion-menu"] == "bg:#000000 #ffffff"
    assert rules["completion-menu.completion.current"] == "bg:#303030 #ffffff bold"


def test_reader_factory_falls_back_to_basic_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail() -> None:
        raise RuntimeError("terminal initialization unavailable")

    monkeypatch.setattr("stock_screener.cli.readers.PromptToolkitCommandReader", fail)

    assert isinstance(create_interactive_command_reader(), InteractiveCommandReader)


def test_shell_refreshes_completion_context_before_command_prompt() -> None:
    class ContextReader(SequenceReader):
        def __init__(self) -> None:
            super().__init__(("/exit",))
            self.contexts: list[CompletionContext] = []

        def set_completion_context(self, context: CompletionContext) -> None:
            self.contexts.append(context)

    reader = ContextReader()
    console = Console(file=StringIO(), force_terminal=False)

    assert shell_for(application_context(console)).run(reader) == 0
    assert reader.contexts[0].commands[0].value == "/start"
