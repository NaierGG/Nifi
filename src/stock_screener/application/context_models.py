"""Validated response models crossing into rendering adapters."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from stock_screener.domain.persistence import ResultOrigin
from stock_screener.domain.screening import MissingDataPolicy, ScreeningMatch, ScreeningResult
from stock_screener.domain.strategies import StrategySort


class CommandAction(StrEnum):
    """Actions the shell can perform after dispatch."""

    SHOW_HELP = "show_help"
    SHOW_TERMS = "show_terms"
    SHOW_STATUS = "show_status"
    FILTER_ADD = "filter_add"
    FILTER_EDIT = "filter_edit"
    FILTER_REMOVE = "filter_remove"
    FILTER_RESET = "filter_reset"
    SHOW_FILTERS = "show_filters"
    SHOW_FIELDS = "show_fields"
    SHOW_PROVIDER = "show_provider"
    PROVIDER_LIST = "provider_list"
    PROVIDER_SELECT = "provider_select"
    PROVIDER_CAPABILITIES = "provider_capabilities"
    PROVIDER_PROBE = "provider_probe"
    API_KEY_SET = "api_key_set"  # pragma: allowlist secret - command action name
    API_KEY_REMOVE = "api_key_remove"  # pragma: allowlist secret - command action name
    API_KEY_TEST = "api_key_test"  # pragma: allowlist secret - command action name
    SHOW_USAGE = "show_usage"
    SHOW_SCAN = "show_scan"
    SCAN_LIST = "scan_list"
    SCAN_SELECT = "scan_select"
    RUN_SCREEN = "run_screen"
    SHOW_RESULTS = "show_results"
    NEXT_RESULTS = "next_results"
    PREVIOUS_RESULTS = "previous_results"
    SORT_RESULTS = "sort_results"
    SHOW_COLUMNS = "show_columns"
    COLUMN_ADD = "column_add"
    COLUMN_REMOVE = "column_remove"
    COLUMN_RESET = "column_reset"
    SHOW_DETAIL = "show_detail"
    PRESET = "preset"
    HISTORY = "history"
    SAVE_EXPORT = "save_export"
    CACHE = "cache"
    CLEAR = "clear"
    EXIT = "exit"


class CommandHelp(BaseModel):
    """Safe help metadata for one registered command."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    usage: str
    description: str


class FieldSummary(BaseModel):
    """Rendering-safe metadata projected from one metric definition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    canonical_name: str
    aliases: tuple[str, ...]
    display_name: str
    category: str
    data_type: str
    unit: str
    operators: tuple[str, ...]
    valid_range: str
    recommended_range: str
    range_guidance: str
    required_provider_capability: str
    null_handling: str


class CommandOutcome(BaseModel):
    """Validated output from command dispatch."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    action: CommandAction
    topic: str | None = None
    help_items: tuple[CommandHelp, ...] = ()
    filter_id: str | None = None
    filter_tokens: tuple[str, ...] = ()
    field_query: str | None = None
    provider_id: str | None = None
    provider_symbol: str | None = None
    strategy_id: str | None = None
    scan_available_only: bool = False
    replace_defaults: bool = False
    universe_id: str | None = None
    run_limit: int | None = None
    missing_data_policy: MissingDataPolicy | None = None
    allow_stale: bool | None = None
    refresh: bool = False
    result_field: str | None = None
    sort_direction: str | None = None
    detail_ticker: str | None = None
    detail_section: str | None = None
    preset_action: str | None = None
    preset_name: str | None = None
    history_action: str | None = None
    history_id: str | None = None
    export_format: str | None = None
    export_name: str | None = None
    cache_action: str | None = None
    cache_category: str | None = None


class ResultPageView(BaseModel):
    """Rendering projection for one immutable result page."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ScreeningResult
    matches: tuple[ScreeningMatch, ...]
    page: int
    total_pages: int
    first_row: int
    last_row: int
    total_rows: int
    columns: tuple[str, ...]
    sort: tuple[StrategySort, ...]
    origin: ResultOrigin
    history_id: str | None = None


class ResultDetailView(BaseModel):
    """Rendering projection for one ticker and optional detail section."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ScreeningResult
    match: ScreeningMatch
    section: str | None = None
    origin: ResultOrigin
    history_id: str | None = None
