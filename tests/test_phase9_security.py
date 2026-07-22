"""Phase 9 resource-bound, logging, terminal, and interruption security tests."""

from __future__ import annotations

import json
import re
from io import StringIO
from pathlib import Path

import pytest
from rich.console import Console

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.application.filters import FilterService
from stock_screener.application.observability import LogLevel
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.cli.shell import TerminalShell
from stock_screener.commands.dispatcher import (
    CommandDefinition,
    CommandRegistry,
    create_command_registry,
)
from stock_screener.commands.parser import parse_command
from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.errors import CommandParseError, FilterLimitError
from stock_screener.domain.limits import MAX_ACTIVE_FILTERS, MAX_COMMAND_TOKENS
from stock_screener.domain.market_data import ProviderUniversePage
from stock_screener.domain.providers import (
    ProviderCapabilities,
    ProviderDescriptor,
    ProviderUniverseRequest,
)
from stock_screener.domain.stocks import SecurityIdentity, SecurityType
from stock_screener.filters.registry import create_metric_registry
from stock_screener.providers.demo import DemoProvider
from stock_screener.security.logging import StructuredFileEventLogger
from stock_screener.security.redaction import REDACTION_MARKER, SecretRedactor
from stock_screener.storage.exports import AtomicExportWriter
from stock_screener.strategies import create_strategy_registry
from tests.helpers import FixedClock, SequenceReader, application_context

CANARY = "phase9-secret-canary-123456789"


def test_command_token_and_active_filter_counts_are_bounded() -> None:
    command = "/help " + " ".join("x" for _ in range(MAX_COMMAND_TOKENS))
    with pytest.raises(CommandParseError, match="too many arguments"):
        parse_command(command)

    service = FilterService(create_metric_registry())
    state = SessionState()
    for _ in range(MAX_ACTIVE_FILTERS):
        state = service.add(state, ("price", ">", "1")).state
    with pytest.raises(FilterLimitError) as captured:
        service.add(state, ("price", ">", "1"))
    assert captured.value.code == "E_FILTER_LIMIT"


def test_provider_text_and_redaction_remove_terminal_and_bidi_controls() -> None:
    hostile = "Acme\x1b[31m\x9b2J\u202eCorp"
    identity = SecurityIdentity(
        instrument_id="demo:SAFE:XNAS",
        symbol="SAFE",
        exchange="XNAS",
        name=hostile,
        security_type=SecurityType.COMMON_STOCK,
    )
    redacted = SecretRedactor().redact_text(hostile)

    assert identity.name == "Acme[31m2JCorp"
    assert redacted == "Acme[31m2JCorp"
    assert "\x1b" not in redacted
    assert "\x9b" not in redacted
    assert "\u202e" not in redacted


def test_structured_logging_is_lazy_rotating_allow_listed_and_redacted(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "stockscreener.jsonl"
    logger = StructuredFileEventLogger(path, FixedClock(), max_bytes=1_024, backup_count=2)
    credential = SecretValue(CANARY)
    assert not path.exists()

    for index in range(30):
        logger.emit(
            "provider.request_failed",
            level=LogLevel.ERROR,
            correlation_id=f"correlation-{index}",
            component="providers.fmp",
            context={
                "provider_id": f"api_key={CANARY}",
                "traceback": f"Bearer {CANARY}",
                "authorization": CANARY,
            },
            credentials=(credential,),
        )
    logger.close()

    artifacts = tuple(path.parent.glob("stockscreener.jsonl*"))
    combined = "".join(item.read_text(encoding="utf-8") for item in artifacts)
    assert path.exists()
    assert any(item.name.endswith(".1") for item in artifacts)
    assert CANARY not in combined
    assert "authorization" not in combined
    assert REDACTION_MARKER in combined
    records = [json.loads(line) for item in artifacts for line in item.read_text().splitlines()]
    assert all(
        set(record)
        == {"timestamp", "level", "event_code", "correlation_id", "component", "context"}
        for record in records
    )


def test_unexpected_command_failure_separates_user_error_from_diagnostics(
    tmp_path: Path,
) -> None:
    stream = StringIO()
    console = Console(file=stream, color_system=None, force_terminal=False)
    logger = StructuredFileEventLogger(tmp_path / "app.jsonl", FixedClock())

    def explode(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
        del arguments, registry
        raise RuntimeError(f"api_key={CANARY}")

    def exit_command(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
        del arguments, registry
        return CommandOutcome(action=CommandAction.EXIT)

    registry = CommandRegistry(
        (
            CommandDefinition("boom", "/boom", "Synthetic failure.", explode),
            CommandDefinition("exit", "/exit", "Exit.", exit_command),
        )
    )
    context = application_context(console, event_logger=logger)
    shell = TerminalShell(
        context,
        registry,
        create_metric_registry(),
        create_strategy_registry(),
    )

    assert shell.run(SequenceReader(("/boom", "/exit"))) == 0
    logger.close()

    output = stream.getvalue()
    diagnostics = (tmp_path / "app.jsonl").read_text(encoding="utf-8")
    match = re.search(r"correlation ID ([0-9a-f]{32})", output)
    assert match is not None
    assert "[E_INTERNAL]" in output
    assert "RuntimeError" not in output
    assert CANARY not in output
    assert CANARY not in diagnostics
    assert '"exception_type":"RuntimeError"' in diagnostics
    assert match.group(1) in diagnostics


def test_interrupted_export_removes_temporary_artifact(tmp_path: Path) -> None:
    def interrupt_publish(source: Path, target: Path) -> None:
        del source, target
        raise KeyboardInterrupt

    writer = AtomicExportWriter(tmp_path, replace=interrupt_publish)
    with pytest.raises(KeyboardInterrupt):
        writer.write_atomic("screen.json", b"complete payload")

    assert not (tmp_path / "screen.json").exists()
    assert not tuple(tmp_path.glob("*.tmp"))


def test_ctrl_c_during_scan_keeps_the_shell_usable(
    console_capture: tuple[Console, StringIO],
) -> None:
    class InterruptingProvider(DemoProvider):
        def descriptor(self) -> ProviderDescriptor:
            return (
                super()
                .descriptor()
                .model_copy(
                    update={"provider_id": "interrupt", "display_name": "Interrupting provider"}
                )
            )

        def capabilities(self) -> ProviderCapabilities:
            return super().capabilities().model_copy(update={"provider_id": "interrupt"})

        def security_universe(
            self,
            request: ProviderUniverseRequest,
            credential: SecretValue | None,
        ) -> ProviderUniversePage:
            del request, credential
            raise KeyboardInterrupt

    console, stream = console_capture
    context = application_context(
        console,
        provider_registry=ProviderRegistry((InterruptingProvider(),)),
    )
    shell = TerminalShell(
        context,
        create_command_registry(),
        create_metric_registry(),
        create_strategy_registry(),
    )

    status = shell.run(
        SequenceReader(("/provider select interrupt", "/scan custom", "/run", "/status", "/exit"))
    )

    output = stream.getvalue()
    assert status == 0
    assert "Interrupted. Enter /exit to quit." in output
    assert "Application status" in output
    assert "Goodbye." in output
