"""Process entry point for the stock screener CLI."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from rich.console import Console

from stock_screener import __version__
from stock_screener.application.observability import (
    LogLevel,
    new_correlation_id,
    safe_traceback_summary,
)
from stock_screener.bootstrap import create_application_context
from stock_screener.cli.readers import CommandReader, DemoCommandReader, InteractiveCommandReader
from stock_screener.cli.shell import TerminalShell
from stock_screener.commands.dispatcher import create_command_registry
from stock_screener.domain.errors import InternalApplicationError
from stock_screener.filters.registry import create_metric_registry
from stock_screener.strategies import create_strategy_registry
from stock_screener.utilities.clock import Clock

DEMO_COMMANDS: tuple[str, ...] = (
    "Yes",
    "/help",
    "/provider list",
    "/provider select demo",
    "/filter add price <= 5",
    "/filter add market_cap >= 500M",
    "/filter add roe >= 15%",
    "/filters",
    "/fields valuation",
    "/provider capabilities",
    "/scan rapid",
    "Yes",
    "/run --limit 10",
    "/results",
    "/detail MOVE risks",
    "/columns",
    "/sort price asc",
    "/preset save demo-preset",
    "/preset list",
    "/history",
    "/cache status",
    "/usage",
    "/status",
    "/terms",
    "/exit",
)


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the process-level argument parser.

    Slash commands are intentionally not accepted here; they belong to the
    in-application command parser and are never evaluated by a system shell.
    """

    parser = argparse.ArgumentParser(
        prog="stockscreener",
        description="Read-only interactive stock screener for Windows.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="show the application version and exit",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="run a deterministic offline demonstration and exit",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    console: Console | None = None,
    reader: CommandReader | None = None,
    configuration_directory: Path | None = None,
    data_directory: Path | None = None,
    cache_directory: Path | None = None,
    log_directory: Path | None = None,
    clock: Clock | None = None,
) -> int:
    """Run the command-line application and return a process exit status."""

    arguments = build_argument_parser().parse_args(list(argv) if argv is not None else None)
    active_console = console if console is not None else Console()

    if arguments.version:
        active_console.print(f"stockscreener {__version__}", markup=False)
        return 0

    try:
        context = create_application_context(
            console=active_console,
            demo_mode=arguments.demo,
            configuration_directory=configuration_directory,
            data_directory=data_directory,
            cache_directory=cache_directory,
            log_directory=log_directory,
            clock=clock,
        )
    except Exception:
        active_console.print(
            "[E_INTERNAL] Application startup could not be completed safely.",
            markup=False,
        )
        return 1
    shell = TerminalShell(
        context,
        create_command_registry(),
        create_metric_registry(),
        create_strategy_registry(),
    )
    active_reader: CommandReader
    if reader is not None:
        active_reader = reader
    elif arguments.demo:
        active_reader = DemoCommandReader(DEMO_COMMANDS)
    else:
        active_reader = InteractiveCommandReader()
    try:
        try:
            return shell.run(active_reader)
        except Exception as error:
            correlation_id = new_correlation_id()
            with suppress(Exception):
                context.event_logger.emit(
                    "application.internal_failure",
                    level=LogLevel.ERROR,
                    correlation_id=correlation_id,
                    component="main",
                    context={
                        "exception_type": type(error).__name__,
                        "traceback": safe_traceback_summary(error),
                    },
                )
            context.terminal.show_error(InternalApplicationError(correlation_id))
            return 1
    finally:
        try:
            context.provider_registry.close()
        except Exception as error:
            with suppress(Exception):
                context.event_logger.emit(
                    "application.cleanup_failure",
                    level=LogLevel.ERROR,
                    correlation_id=new_correlation_id(),
                    component="main",
                    context={
                        "exception_type": type(error).__name__,
                        "traceback": safe_traceback_summary(error),
                    },
                )
        finally:
            with suppress(Exception):
                context.event_logger.close()
