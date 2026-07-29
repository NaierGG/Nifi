"""Phase 11A guided-shell, prompt, Home, settings, and exit tests."""

from __future__ import annotations

from dataclasses import replace
from io import StringIO
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError
from rich.console import Console

from stock_screener.application.context_models import PromptView
from stock_screener.application.dashboard import DashboardService
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.application.providers import ProviderService
from stock_screener.application.strategies import StrategyService
from stock_screener.domain.persistence import ResultOrigin
from stock_screener.domain.preferences import (
    InteractionMode,
    PreferenceName,
    UserPreferences,
)
from stock_screener.domain.providers import ProviderCapabilities, ProviderFeature
from stock_screener.filters.registry import create_metric_registry
from stock_screener.main import main
from stock_screener.providers.demo import DemoProvider
from stock_screener.rendering.terminal import RichTerminalRenderer
from stock_screener.storage.preferences import MemoryPreferenceRepository
from stock_screener.strategies import create_strategy_registry
from tests.helpers import (
    FixedClock,
    SequenceReader,
    application_context,
    shell_for,
)
from tests.phase8_helpers import demo_result, demo_result_state
from tests.provider_fakes import EXPECTED_TEST_KEY, KeyedTestProvider


def _advanced_preferences(*, confirm_exit: bool = False) -> UserPreferences:
    preferences = UserPreferences(mode_selected=True).with_value(
        PreferenceName.INTERACTION_MODE,
        InteractionMode.ADVANCED,
    )
    return preferences.with_value(PreferenceName.CONFIRM_EXIT, confirm_exit)


class _FailingCapabilitiesProvider(KeyedTestProvider):
    """Pass registration, then simulate a provider capability outage."""

    def __init__(self) -> None:
        super().__init__()
        self.capability_calls = 0

    def capabilities(self) -> ProviderCapabilities:
        self.capability_calls += 1
        if self.capability_calls > 1:
            raise RuntimeError("synthetic provider outage")
        return super().capabilities()


class _ValidKeyNoUniverseProvider(KeyedTestProvider):
    """Accept a credential while exposing no usable stock-universe capability."""

    def capabilities(self) -> ProviderCapabilities:
        return (
            super()
            .capabilities()
            .model_copy(
                update={
                    "features": frozenset(
                        {
                            ProviderFeature.QUOTE_DATA,
                            ProviderFeature.USAGE_RATE_LIMITS,
                        }
                    ),
                    "universes": (),
                }
            )
        )


def test_first_run_guided_selection_retries_and_is_not_repeated(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    repository = MemoryPreferenceRepository()
    context = replace(
        application_context(console),
        preference_repository=repository,
    )
    first = SequenceReader(("invalid", "1", "0", "Yes"))

    assert shell_for(context).run(first) == 0
    assert repository.load().preferences.interaction_mode is InteractionMode.GUIDED
    assert repository.load().preferences.mode_selected
    assert "Please select 1 or 2." in stream.getvalue()
    assert "Welcome to Nifi." in stream.getvalue()
    assert "NIFI HOME" in stream.getvalue()

    second = SequenceReader(("0", "Yes"))
    assert shell_for(context).run(second) == 0
    assert "Select [1/2]: " not in second.prompts
    assert not any("Start a guided screen" in prompt for prompt in second.prompts)
    assert "Select an action: " in second.choice_prompts


def test_first_run_advanced_selection_skips_welcome(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context = replace(
        application_context(console),
        preference_repository=MemoryPreferenceRepository(),
    )

    assert shell_for(context).run(SequenceReader(("2", "/exit --yes"))) == 0

    output = stream.getvalue()
    assert "Choose how you want to use Nifi" in output
    assert "Welcome to Nifi." not in output


def test_settings_list_get_and_set_every_supported_field(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/settings",
            "/settings get PAGE_SIZE",
            "/settings set interaction_mode guided",
            "/settings set page_size 20",
            "/settings set confirm_exit no",
            "/settings set number_format full",
            "/settings set show_next_actions no",
            "/settings",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "User settings" in output
    assert "interaction_mode" in output
    assert "guided" in output
    assert "page_size" in output
    assert "20" in output
    assert "number_format" in output
    assert "full" in output
    assert "show_next_actions" in output
    assert output.count("user") >= 5


def test_settings_invalid_name_and_value_do_not_end_session(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/settings get page_sze",
            "/settings set page_size 4",
            "/settings set confirm_exit true",
            "/home",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "[E_SETTING_UNKNOWN]" in output
    assert "page_size" in output
    assert output.count("[E_SETTING_VALUE]") == 2
    assert "NIFI HOME" in output


def test_settings_reset_all_confirmation_and_bypass(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/settings set number_format full",
            "/settings reset all",
            "maybe",
            "No",
            "/settings get number_format",
            "/settings reset all --yes",
            "/settings get number_format",
            "/exit --yes",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Please answer Yes or No." in output
    assert "Settings reset cancelled." in output
    assert "full" in output
    assert "compact" in output


def test_page_size_update_keeps_filters_and_results(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan rapid",
            "/run",
            "/settings set page_size 20",
            "/filters",
            "/results",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Run COMPLETED" in output
    assert "Active filters - Combination: AND" in output
    assert "Refreshed result" in output
    assert "[E_RESULTS_NONE]" not in output


def test_dynamic_prompt_tracks_provider_strategy_filters_and_results(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, _ = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan rapid",
            "/run",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    assert reader.prompts[0] == "NIFI [no-provider | no-strategy | 0F]> "
    assert reader.prompts[1] == "NIFI [demo | no-strategy | 0F]> "
    assert reader.prompts[2] == "NIFI [demo | rapid | 5F]> "
    assert reader.prompts[3] == "NIFI [demo | rapid | 5F | 1R]> "


def test_prompt_has_narrow_fallback_and_rejects_controls() -> None:
    stream = StringIO()
    renderer = RichTerminalRenderer(
        Console(file=stream, width=20, color_system=None, force_terminal=False)
    )
    view = PromptView(
        provider_label="demo",
        strategy_label="rapid",
        filter_count=5,
        result_count=24,
    )

    assert renderer.prompt(view) == "NIFI> "
    with pytest.raises(ValidationError):
        PromptView(
            provider_label="demo\x1b",
            strategy_label="rapid",
            filter_count=0,
        )


def test_home_empty_provider_strategy_result_and_hint_preferences(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/home",
            "/provider select demo",
            "/home",
            "/scan rapid",
            "/home",
            "/run",
            "/home",
            "/settings set show_next_actions no",
            "/home",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert output.count("NIFI HOME") == 5
    assert "Provider status" in output
    assert "Ready" in output
    assert "Rapid Movers v1.0.0" in output
    assert "1 refreshed matches" in output
    assert "Start the guided setup with /start" in output


def test_home_projection_distinguishes_historical_snapshot() -> None:
    context = application_context(Console(file=StringIO(), color_system=None, force_terminal=False))
    dashboard = DashboardService(
        ProviderService(context.provider_registry, context.credential_manager),
        StrategyService(create_strategy_registry(), create_metric_registry()),
    )
    state = demo_result_state().with_result(
        demo_result(),
        origin=ResultOrigin.HISTORICAL,
        historical_run_id=UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
    )

    view = dashboard.home(state)

    assert view.result_origin is ResultOrigin.HISTORICAL
    assert view.result_count == len(demo_result().matches)
    assert view.page_size == state.result_page_size

    hidden_preferences = state.preferences.with_value(
        PreferenceName.SHOW_NEXT_ACTIONS,
        False,
    )
    hidden_view = dashboard.home(state.with_preferences(hidden_preferences))
    assert hidden_view.next_actions == ()


def test_start_can_cancel_without_mutating_session(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    assert (
        shell_for(application_context(console)).run(
            SequenceReader(("/start", "0", "/home", "/exit"))
        )
        == 0
    )

    output = stream.getvalue()
    assert "Choose a data source" in output
    assert "Provider" in output
    assert "Not selected" in output


def test_start_demo_run_results_detail_home_flow(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/start",
            "1",
            "4",
            "1",
            "1",
            "2",
            "3",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Undervalued default conditions" in output
    assert "Screen complete" in output
    assert "Freshly completed screen" in output
    assert "details" in output


def test_start_can_load_defaults_and_choose_another_strategy(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/start",
            "1",
            "1",
            "3",
            "4",
            "2",
            "/home",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Rapid Movers default conditions" in output
    assert "Undervalued default conditions" in output
    assert "Loaded strategy: Undervalued" in output
    assert "No results" in output


def test_start_zero_results_has_no_fabricated_ticker(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/filter add price > 1000000",
            "/start",
            "1",
            "7",
            "5",
            "1",
            "1",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "No stocks matched the active conditions." in output
    assert "Active conditions: 1." in output
    assert "Highest-ranked:" not in output


def test_guided_custom_editor_adds_and_edits_without_metric_identifiers(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/start",
            "1",  # Demo
            "7",  # Custom
            "1",  # Add
            "2",  # Price and liquidity
            "1",  # Price
            "4",  # >=
            "10",
            "2",  # Edit
            "1",  # F1
            "2",  # Price and liquidity
            "1",  # Price
            "2",  # <=
            "20",
            "5",  # Continue
            "1",  # Run
            "3",  # Finish result review
            "/filters",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Build a Custom screen" in output
    assert "Added F1" in output
    assert "Updated F1" in output
    assert "$20" in output
    assert "F2" not in output
    assert not reader.secret_prompts


def test_start_missing_credential_uses_hidden_input_without_leak(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            EXPECTED_TEST_KEY,
            "0",
            "/exit",
        )
    )
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), KeyedTestProvider())),
    )

    assert shell_for(context).run(reader) == 0

    assert reader.secret_prompts == ["API key (input hidden): "]
    assert EXPECTED_TEST_KEY not in stream.getvalue()
    assert "ephemeral session memory" in stream.getvalue()


def test_live_provider_validates_key_before_showing_strategy_menu(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = KeyedTestProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(("/start", "2", "1", EXPECTED_TEST_KEY, "0", "/exit"))

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert provider.validation_calls == 1
    assert reader.secret_prompts == ["API key (input hidden): "]
    assert output.index("API key test for provider keyed: valid.") < output.index(
        "What kind of stocks do you want to find?"
    )
    assert EXPECTED_TEST_KEY not in output


def test_rejected_live_key_can_fall_back_to_demo_before_strategy_choice(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = KeyedTestProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            "synthetic-rejected-key",
            "3",
            "1",
            "2",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert provider.validation_calls == 1
    assert "API key test for provider keyed: rejected." in output
    assert "The provider rejected this API key" in output
    assert "Selected provider: demo" in output
    assert "synthetic-rejected-key" not in output


def test_rejected_live_key_retry_reads_replacement_without_nested_menu(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = KeyedTestProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            "synthetic-rejected-key",
            "1",
            f"  {EXPECTED_TEST_KEY}  ",
            "0",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert provider.validation_calls == 2
    assert reader.secret_prompts == [
        "API key (input hidden): ",
        "API key (input hidden): ",
    ]
    assert output.count("This provider requires an API key") == 1
    assert "The provider rejected this API key" in output
    assert "API key test for provider keyed: valid." in output
    assert EXPECTED_TEST_KEY not in output


def test_rejected_live_key_can_return_to_provider_menu(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = KeyedTestProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            "synthetic-rejected-key",
            "9",
            "1",
            "0",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert output.count("Choose a data source") == 2
    assert "Selected provider: demo" in output
    assert "synthetic-rejected-key" not in output


def test_valid_live_key_without_a_universe_can_continue_with_demo(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = _ValidKeyNoUniverseProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            EXPECTED_TEST_KEY,
            "8",
            "1",
            "1",
            "3",
            "/home",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "The API key is valid and remains securely stored" in output
    assert "Credential state: valid" in output
    assert "Continue with Deterministic Demo" in output
    assert "Missing stock universe" in output
    assert output.index("Continue with Deterministic Demo") < output.index("[1] Rapid Movers")
    assert "Selected provider: demo" in output
    assert "Screen complete" in output
    assert EXPECTED_TEST_KEY not in output


def test_universe_recovery_cancel_restores_session_but_keeps_secure_credential(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    provider = _ValidKeyNoUniverseProvider()
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "1",
            EXPECTED_TEST_KEY,
            "0",
            "/home",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "Stored credentials are not deleted." in output
    assert "Not selected" in output
    assert context.credential_manager.get("keyed").credential is not None
    assert EXPECTED_TEST_KEY not in output


def test_start_missing_credential_can_choose_demo_instead(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), KeyedTestProvider())),
    )
    reader = SequenceReader(
        (
            "/start",
            "2",
            "2",
            "1",
            "2",
            "/home",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "Loaded strategy: Rapid Movers" in output
    assert "Provider" in output
    assert "demo" in output


def test_returning_guided_user_can_browse_without_slash_commands(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    guided = (
        UserPreferences(mode_selected=True)
        .with_value(PreferenceName.INTERACTION_MODE, InteractionMode.GUIDED)
        .with_value(PreferenceName.CONFIRM_EXIT, False)
    )
    context = replace(
        application_context(console),
        preference_repository=MemoryPreferenceRepository(guided),
    )
    events = ("1", "1", "1", "1", "3", "2", "0", "0")

    assert shell_for(context).run(SequenceReader(events)) == 0

    output = stream.getvalue()
    assert output.count("NIFI HOME") >= 2
    assert "Guided Home" in output
    assert "Browse results" in output
    assert "Freshly completed screen" in output
    assert all(not event.startswith("/") for event in events)


def test_api_key_validation_failure_shows_contextual_actions(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), KeyedTestProvider())),
    )
    reader = SequenceReader(
        (
            "/provider select keyed",
            "/apikey set",
            "1",
            "synthetic-rejected-key",
            "/apikey test",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "API key test for provider keyed: rejected." in output
    assert "Next: /apikey set | /provider capabilities | /home" in output
    assert "synthetic-rejected-key" not in output


def test_start_provider_failure_and_ctrl_c_preserve_prior_state(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    failing_context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), _FailingCapabilitiesProvider())),
    )

    assert shell_for(failing_context).run(SequenceReader(("/start", "2", "/home", "/exit"))) == 0
    assert "[E_PROVIDER_REQUEST]" in stream.getvalue()
    assert "Not selected" in stream.getvalue()

    interrupted_reader = SequenceReader(("/start", KeyboardInterrupt(), "/home", "/exit"))
    assert shell_for(application_context(console)).run(interrupted_reader) == 0
    assert "Interrupted." in stream.getvalue()


def test_start_post_run_ctrl_c_keeps_completed_result(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/start",
            "1",
            "1",
            "1",
            KeyboardInterrupt(),
            "/results",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Screen complete" in output
    assert "Interrupted." in output
    assert "Refreshed result" in output
    assert "[E_RESULTS_NONE]" not in output


def test_exit_confirmation_yes_no_invalid_bypass_disabled_and_ctrl_c(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    confirming = replace(
        application_context(console),
        preference_repository=MemoryPreferenceRepository(_advanced_preferences(confirm_exit=True)),
    )
    reader = SequenceReader(
        (
            "/exit",
            "No",
            "/home",
            "/exit",
            "invalid",
            "Yes",
        )
    )
    assert shell_for(confirming).run(reader) == 0
    assert "NIFI HOME" in stream.getvalue()
    assert "Please answer Yes or No." in stream.getvalue()

    bypass = SequenceReader(("/exit --yes",))
    assert shell_for(confirming).run(bypass) == 0
    assert all("Exit Nifi?" not in prompt for prompt in bypass.prompts)

    disabled = SequenceReader(("/exit",))
    assert shell_for(application_context(console)).run(disabled) == 0
    assert all("Exit Nifi?" not in prompt for prompt in disabled.prompts)

    interrupted = SequenceReader(("/exit", KeyboardInterrupt(), "/home", "/exit --yes"))
    assert shell_for(confirming).run(interrupted) == 0
    assert "Interrupted. Enter /exit to quit." in stream.getvalue()


def test_help_groups_discovery_commands_and_workflows(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture

    assert (
        shell_for(application_context(console)).run(
            SequenceReader(
                (
                    "/help",
                    "/help start",
                    "/help home",
                    "/help settings",
                    "/exit",
                )
            )
        )
        == 0
    )

    output = stream.getvalue()
    assert "Getting started" in output or "Available commands" in output
    assert "Screening" in output
    assert "Results" in output
    assert "Saved research" in output
    assert "Provider and security" in output
    assert "Beginner workflow" in output
    assert "/provider select demo" in output
    assert "Help: /start" in output
    assert "Help: /home" in output
    assert "Help: /settings" in output


def test_first_time_guided_acceptance_flow_uses_only_numbered_setup(
    console_capture: tuple[Console, StringIO],
    tmp_path: Path,
) -> None:
    console, stream = console_capture
    events = (
        "Yes",
        "1",
        "1",
        "1",
        "4",
        "1",
        "1",
        "2",
        "3",
        "0",
        "Yes",
    )
    reader = SequenceReader(events)

    assert (
        main(
            [],
            console=console,
            reader=reader,
            configuration_directory=tmp_path / "configuration",
            data_directory=tmp_path / "data",
            cache_directory=tmp_path / "cache",
            log_directory=tmp_path / "logs",
            clock=FixedClock(),
        )
        == 0
    )

    output = stream.getvalue()
    assert "Terms of Use version" in output
    assert "Undervalued default conditions" in output
    assert "Screen complete" in output
    assert "Freshly completed screen" in output
    assert "details" in output
    assert "NIFI HOME" in output
    assert all(
        not event.startswith(("/help", "/provider", "/filter", "/fields")) for event in events
    )
    assert (tmp_path / "configuration" / "preferences.json").is_file()
