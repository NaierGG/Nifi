"""Strategy selection and screening command handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from stock_screener.application.context_models import CommandAction, CommandOutcome
from stock_screener.domain.errors import CommandParseError
from stock_screener.domain.limits import MAX_RESULT_LIMIT
from stock_screener.domain.screening import MissingDataPolicy

if TYPE_CHECKING:
    from stock_screener.commands.registry import CommandRegistry


def handle_scan(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    if not arguments:
        return CommandOutcome(action=CommandAction.SHOW_SCAN)
    if arguments[0].casefold() == "list":
        if len(arguments) == 1:
            return CommandOutcome(action=CommandAction.SCAN_LIST)
        if len(arguments) == 2 and arguments[1].casefold() == "--available":
            return CommandOutcome(action=CommandAction.SCAN_LIST, scan_available_only=True)
        raise CommandParseError("/scan list accepts only the optional --available flag.")
    if len(arguments) > 2 or (len(arguments) == 2 and arguments[1].casefold() != "--defaults"):
        raise CommandParseError("Use /scan <strategy> [--defaults].")
    return CommandOutcome(
        action=CommandAction.SCAN_SELECT,
        strategy_id=arguments[0],
        replace_defaults=len(arguments) == 2,
    )


def handle_run(arguments: tuple[str, ...], registry: CommandRegistry) -> CommandOutcome:
    del registry
    universe_id: str | None = None
    limit: int | None = None
    missing: MissingDataPolicy | None = None
    allow_stale: bool | None = None
    refresh = False
    run_budget_seconds: int | None = None
    seen: set[str] = set()
    index = 0
    while index < len(arguments):
        option = arguments[index].casefold()
        if option in seen:
            raise CommandParseError(f"Duplicate /run option: {option}.")
        seen.add(option)
        if option in {"--allow-stale", "--refresh"}:
            if option == "--allow-stale":
                allow_stale = True
            refresh = refresh or option == "--refresh"
            index += 1
            continue
        if option not in {"--universe", "--limit", "--missing", "--timeout"} or index + 1 >= len(
            arguments
        ):
            raise CommandParseError(
                "/run accepts --universe <id>, --limit <n>, --missing <exclude|include|show>, "
                "--timeout <seconds>, --allow-stale, and --refresh."
            )
        value = arguments[index + 1]
        if option == "--universe":
            if not value or len(value) > 120 or any(ord(item) < 32 for item in value):
                raise CommandParseError("The universe ID is invalid.")
            universe_id = value
        elif option == "--limit":
            try:
                limit = int(value)
            except ValueError:
                raise CommandParseError("/run --limit requires a whole number.") from None
            if not 1 <= limit <= MAX_RESULT_LIMIT:
                raise CommandParseError("/run --limit must be from 1 through 10000.")
        elif option == "--missing":
            try:
                missing = MissingDataPolicy(value.casefold())
            except ValueError:
                raise CommandParseError(
                    "/run --missing must be exclude, include, or show."
                ) from None
        else:
            try:
                run_budget_seconds = int(value)
            except ValueError:
                raise CommandParseError("/run --timeout requires a whole number.") from None
            if not 1 <= run_budget_seconds <= 3600:
                raise CommandParseError("/run --timeout must be from 1 through 3600 seconds.")
        index += 2
    return CommandOutcome(
        action=CommandAction.RUN_SCREEN,
        universe_id=universe_id,
        run_limit=limit,
        missing_data_policy=missing,
        allow_stale=allow_stale,
        refresh=refresh,
        run_budget_seconds=run_budget_seconds,
    )
