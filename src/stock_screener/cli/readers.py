"""Command input adapters for interactive and deterministic sessions."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from difflib import SequenceMatcher
from getpass import getpass
from typing import Protocol, runtime_checkable

from prompt_toolkit import PromptSession
from prompt_toolkit.application.current import get_app
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.filters import has_completions, is_done
from prompt_toolkit.formatted_text.base import StyleAndTextTuples
from prompt_toolkit.formatted_text.utils import fragment_list_width
from prompt_toolkit.history import History
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.key_processor import KeyPressEvent
from prompt_toolkit.layout.containers import (
    ConditionalContainer,
    Container,
    FloatContainer,
    HSplit,
    ScrollOffsets,
    Window,
)
from prompt_toolkit.layout.controls import UIContent
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.margins import ScrollbarMargin
from prompt_toolkit.layout.menus import (
    CompletionsMenu,
    CompletionsMenuControl,
    MultiColumnCompletionsMenu,
)
from prompt_toolkit.styles import Style

from stock_screener.cli.completion import (
    CompletionCandidate,
    CompletionContext,
    candidates_for,
)
from stock_screener.domain.limits import (
    MAX_COMMAND_HISTORY,
    MAX_COMMAND_LENGTH,
    MAX_COMPLETION_CANDIDATES,
)
from stock_screener.domain.text import sanitize_untrusted_text

COMMAND_PALETTE_STYLE = Style.from_dict(
    {
        "completion-menu": "bg:#000000 #ffffff",
        "completion-menu.completion": "bg:#000000 #ffffff",
        "completion-menu.completion.current": "bg:#303030 #ffffff bold",
        "completion-menu.meta.completion": "bg:#000000 #ffffff",
        "completion-menu.meta.completion.current": "bg:#303030 #ffffff bold",
        "scrollbar.background": "bg:#000000",
        "scrollbar.button": "bg:#ffffff",
    }
)


class CommandReader(Protocol):
    """Input boundary used by the interactive shell."""

    def read_command(self, prompt: str) -> str:
        """Read and return one command line."""

    def read_choice(self, prompt: str) -> str:
        """Read a transient menu/confirmation value without command completion or history."""

    def read_secret(self, prompt: str) -> str:
        """Read sensitive input without echo where the terminal supports it."""


@runtime_checkable
class CompletionAwareCommandReader(Protocol):
    """Optional extension implemented by readers with dynamic completion."""

    def set_completion_context(self, context: CompletionContext) -> None:
        """Replace the immutable metadata used for the next command prompt."""


class InteractiveCommandReader:
    """Read commands from the active terminal."""

    def read_command(self, prompt: str) -> str:
        """Read a command using Python's terminal-aware input function."""

        return input(prompt)

    def read_choice(self, prompt: str) -> str:
        """Read a transient menu value using the basic terminal input primitive."""

        return input(prompt)

    def read_secret(self, prompt: str) -> str:
        """Read a key with the standard terminal non-echoing primitive."""

        return getpass(prompt)


class SafeBoundedHistory(History):
    """In-memory command history that excludes credential commands."""

    def __init__(self, limit: int = MAX_COMMAND_HISTORY) -> None:
        super().__init__()
        self._limit = limit
        self._entries: deque[str] = deque(maxlen=limit)

    def load_history_strings(self) -> Iterable[str]:
        """Yield newest entries first as required by prompt_toolkit."""

        yield from reversed(self._entries)

    def store_string(self, string: str) -> None:
        """Store a bounded safe command, excluding the API-key surface."""

        safe = sanitize_untrusted_text(string).strip()
        if not safe or len(safe) > MAX_COMMAND_LENGTH or safe.casefold().startswith("/apikey"):
            return
        self._entries.append(safe)

    def append_string(self, string: str) -> None:
        """Add an accepted value to both bounded prompt and test-visible history."""

        safe = sanitize_untrusted_text(string).strip()
        if not safe or len(safe) > MAX_COMMAND_LENGTH or safe.casefold().startswith("/apikey"):
            return
        self._entries.append(safe)
        self._loaded_strings.insert(0, safe)
        del self._loaded_strings[self._limit :]

    def entries(self) -> tuple[str, ...]:
        """Return entries in oldest-to-newest order for deterministic tests."""

        return tuple(self._entries)


class SlashCommandCompleter(Completer):
    """Complete commands from a prebuilt local metadata snapshot."""

    def __init__(self, context: CompletionContext | None = None) -> None:
        self.context = context or CompletionContext()

    def get_completions(
        self,
        document: Document,
        complete_event: CompleteEvent,
    ) -> Iterator[Completion]:
        """Yield bounded prefix and fuzzy matches for the current token."""

        del complete_event
        text = sanitize_untrusted_text(document.text_before_cursor)[:MAX_COMMAND_LENGTH]
        prefix = "" if text.endswith(tuple(" \t")) else text.split()[-1] if text.split() else ""
        ranked = _rank_candidates(prefix, candidates_for(text, self.context))
        for candidate in ranked[:MAX_COMPLETION_CANDIDATES]:
            yield Completion(
                candidate.value,
                start_position=-len(prefix),
                display_meta=candidate.description,
            )


class PromptToolkitCommandReader:
    """Interactive command palette backed by prompt_toolkit."""

    def __init__(self, *, history: SafeBoundedHistory | None = None) -> None:
        self._history = history or SafeBoundedHistory()
        self._completer = SlashCommandCompleter()
        self._session: PromptSession[str] = PromptSession(
            completer=self._completer,
            complete_while_typing=True,
            history=self._history,
            key_bindings=_command_key_bindings(),
            reserve_space_for_menu=12,
            style=COMMAND_PALETTE_STYLE,
            include_default_pygments_style=False,
        )
        self._choice_session: PromptSession[str] = PromptSession(
            complete_while_typing=False,
            reserve_space_for_menu=0,
            include_default_pygments_style=False,
        )
        self._secret_session: PromptSession[str] = PromptSession(
            complete_while_typing=False,
            reserve_space_for_menu=0,
            include_default_pygments_style=False,
        )
        _position_completion_menu_above(self._session)

    def set_completion_context(self, context: CompletionContext) -> None:
        """Replace completion metadata without external calls while typing."""

        self._completer.context = context

    def read_command(self, prompt: str) -> str:
        """Read a command with palette completion and in-memory history."""

        return sanitize_untrusted_text(self._session.prompt(prompt))

    def read_choice(self, prompt: str) -> str:
        """Read menu/confirmation input without polluting slash-command history."""

        return sanitize_untrusted_text(self._choice_session.prompt(prompt))

    def read_secret(self, prompt: str) -> str:
        """Read a masked secret without command completion or history."""

        try:
            return self._secret_session.prompt(prompt, is_password=True)
        except (EOFError, KeyboardInterrupt):
            raise
        except Exception:
            # Preserve a secure standard-library fallback if the enhanced
            # password prompt fails after reader initialization.
            return getpass(prompt)


def create_interactive_command_reader() -> CommandReader:
    """Create the enhanced reader, falling back if initialization is unavailable."""

    try:
        return PromptToolkitCommandReader()
    except Exception:
        return InteractiveCommandReader()


class DemoCommandReader:
    """Return a fixed command sequence with deterministic exhaustion."""

    def __init__(self, commands: Sequence[str]) -> None:
        self._commands = tuple(commands)
        self._index = 0

    def read_command(self, prompt: str) -> str:
        """Return the next demo command, or signal end of input."""

        del prompt
        if self._index >= len(self._commands):
            raise EOFError
        command = self._commands[self._index]
        self._index += 1
        return command

    def read_choice(self, prompt: str) -> str:
        """Read one deterministic transient menu response."""

        return self.read_command(prompt)

    def read_secret(self, prompt: str) -> str:
        """Demo mode never contains or reads credentials."""

        del prompt
        raise EOFError


def _rank_candidates(
    prefix: str,
    candidates: tuple[CompletionCandidate, ...],
) -> tuple[CompletionCandidate, ...]:
    normalized = prefix.casefold()
    ranked: list[tuple[int, int, CompletionCandidate]] = []
    for index, candidate in enumerate(candidates):
        value = candidate.value.casefold()
        if not normalized or value.startswith(normalized):
            score = 0
        elif normalized in value:
            score = 100 + value.index(normalized)
        elif _is_subsequence(normalized, value):
            score = 200 + len(value) - len(normalized)
        else:
            similarity = SequenceMatcher(None, normalized, value).ratio()
            if similarity < 0.45:
                continue
            score = 1_000 - int(similarity * 100)
        ranked.append((score, index, candidate))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in ranked)


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return True
    iterator = iter(haystack)
    return all(character in iterator for character in needle)


def _command_key_bindings() -> KeyBindings:
    bindings = KeyBindings()

    @bindings.add("c-space")
    def reopen(event: KeyPressEvent) -> None:
        event.current_buffer.start_completion(select_first=False)

    @bindings.add("escape")
    def close(event: KeyPressEvent) -> None:
        event.current_buffer.cancel_completion()

    @bindings.add("tab")
    def complete(event: KeyPressEvent) -> None:
        buffer: Buffer = event.current_buffer
        if buffer.complete_state is None:
            buffer.start_completion(select_first=True)
        elif buffer.complete_state.current_completion is not None:
            buffer.apply_completion(buffer.complete_state.current_completion)

    @bindings.add("enter")
    def select_or_accept(event: KeyPressEvent) -> None:
        buffer: Buffer = event.current_buffer
        if (
            buffer.complete_state is not None
            and buffer.complete_state.current_completion is not None
        ):
            buffer.apply_completion(buffer.complete_state.current_completion)
        else:
            buffer.validate_and_handle()

    @bindings.add("up")
    def up(event: KeyPressEvent) -> None:
        buffer: Buffer = event.current_buffer
        if buffer.complete_state is not None:
            buffer.complete_previous()
        else:
            buffer.history_backward()

    @bindings.add("down")
    def down(event: KeyPressEvent) -> None:
        buffer: Buffer = event.current_buffer
        if buffer.complete_state is not None:
            buffer.complete_next()
        else:
            buffer.history_forward()

    return bindings


def _position_completion_menu_above(session: PromptSession[str]) -> None:
    """Place a full-width completion palette directly above the input line."""

    layout = getattr(session, "layout", None)
    if layout is None:
        return
    stack: list[Container] = [layout.container]
    while stack:
        container = stack.pop()
        if isinstance(container, FloatContainer):
            completion_floats = tuple(
                item
                for item in container.floats
                if isinstance(
                    item.content,
                    (CompletionsMenu, MultiColumnCompletionsMenu),
                )
            )
            if completion_floats:
                container.floats = [
                    item for item in container.floats if item not in completion_floats
                ]
                container.content = HSplit(
                    (
                        _full_width_completion_menu(),
                        container.content,
                    )
                )
        stack.extend(container.get_children())


class _FullWidthCompletionsMenuControl(CompletionsMenuControl):
    """Pad every completion row to the terminal width using its row style."""

    def create_content(self, width: int, height: int) -> UIContent:
        base = super().create_content(width, height)
        complete_state = get_app().current_buffer.complete_state
        selected = complete_state.complete_index if complete_state is not None else None

        def get_line(index: int) -> StyleAndTextTuples:
            fragments = list(base.get_line(index))
            remaining = max(0, width - fragment_list_width(fragments))
            style = (
                "class:completion-menu.completion.current"
                if index == selected
                else "class:completion-menu.completion"
            )
            if remaining:
                fragments.append((style, " " * remaining))
            return fragments

        return UIContent(
            get_line=get_line,
            line_count=base.line_count,
            cursor_position=base.cursor_position,
        )


def _full_width_completion_menu() -> ConditionalContainer:
    """Return a non-floating completion palette that fills the terminal width."""

    return ConditionalContainer(
        Window(
            content=_FullWidthCompletionsMenuControl(),
            width=Dimension(weight=1),
            height=Dimension(min=1, max=10),
            scroll_offsets=ScrollOffsets(top=1, bottom=1),
            right_margins=[ScrollbarMargin(display_arrows=True)],
            dont_extend_width=False,
            style="class:completion-menu",
            z_index=10**8,
        ),
        filter=has_completions & ~is_done,
    )
