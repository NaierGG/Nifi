"""Validated response models crossing into rendering adapters."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from stock_screener.domain.persistence import ResultOrigin
from stock_screener.domain.preferences import NumberFormat, PreferenceSource
from stock_screener.domain.screening import MissingDataPolicy, ScreeningMatch, ScreeningResult
from stock_screener.domain.strategies import StrategySort


class CommandAction(StrEnum):
    """Actions the shell can perform after dispatch."""

    SHOW_HELP = "show_help"
    START_GUIDED = "start_guided"
    SHOW_HOME = "show_home"
    SETTINGS = "settings"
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
    group: str = "Application"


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
    run_budget_seconds: int | None = Field(default=None, ge=1, le=3600)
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
    settings_action: str | None = None
    setting_name: str | None = None
    setting_value: str | None = None
    confirmation_bypass: bool = False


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
    number_format: NumberFormat = NumberFormat.COMPACT


class ResultDetailView(BaseModel):
    """Rendering projection for one ticker and optional detail section."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    result: ScreeningResult
    match: ScreeningMatch
    section: str | None = None
    origin: ResultOrigin
    history_id: str | None = None
    number_format: NumberFormat = NumberFormat.COMPACT


class PromptView(BaseModel):
    """Small, validated projection used to build the state-aware prompt."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_label: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    strategy_label: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    filter_count: int = Field(ge=0, le=100)
    result_count: int | None = Field(default=None, ge=0, le=10_000)


class PreferenceSettingView(BaseModel):
    """One allow-listed preference row safe for terminal rendering."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    value: str = Field(min_length=1, max_length=32)
    source: PreferenceSource


class HomeView(BaseModel):
    """Non-sensitive current-session dashboard projection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    provider_status: str = Field(min_length=1, max_length=100)
    strategy: str = Field(min_length=1, max_length=120)
    strategy_version: str | None = Field(default=None, max_length=20)
    active_filter_count: int = Field(ge=0, le=100)
    result_count: int | None = Field(default=None, ge=0, le=10_000)
    result_origin: ResultOrigin | None = None
    # Historical/session state created before preferences may contain legacy view sizes.
    page_size: int = Field(ge=1, le=200)
    missing_data_policy: str = Field(min_length=1, max_length=20)
    allow_stale: bool
    next_actions: tuple[str, ...] = Field(default=(), max_length=5)


class GuidedMenuOption(BaseModel):
    """One numbered, bounded menu option."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int = Field(ge=0, le=100)
    label: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=400)
    enabled: bool = True
    unavailable_reason: str | None = Field(default=None, max_length=240)


class GuidedMenuView(BaseModel):
    """Reusable numbered menu rendered behind ``TerminalPort``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    step: str | None = Field(default=None, max_length=80)
    summary: tuple[str, ...] = Field(default=(), max_length=6)
    options: tuple[GuidedMenuOption, ...] = Field(min_length=1, max_length=20)
    prompt: str = Field(min_length=1, max_length=120)


class GuidedConditionView(BaseModel):
    """Human-readable strategy default shown before a guided commit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    position: int = Field(ge=1, le=100)
    metric_name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    metric_label: str = Field(min_length=1, max_length=100)
    operator_text: str = Field(min_length=1, max_length=40)
    value_text: str = Field(min_length=1, max_length=120)


class GuidedRunSummary(BaseModel):
    """Compact post-run projection without duplicating result logic."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    strategy_name: str = Field(min_length=1, max_length=100)
    matched: int = Field(ge=0, le=10_000)
    returned: int = Field(ge=0, le=10_000)
    active_filter_count: int = Field(ge=0, le=100)
    top_symbol: str | None = Field(default=None, max_length=32)
