"""Interactive provider, key, capability, and usage command tests."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from stock_screener.application.context import ApplicationContext
from stock_screener.application.credentials import CredentialManager
from stock_screener.application.provider_registry import ProviderRegistry
from stock_screener.providers.demo import DemoProvider
from stock_screener.security.credentials import EphemeralCredentialStore
from tests.helpers import SequenceReader, application_context, shell_for
from tests.provider_fakes import EXPECTED_TEST_KEY, KeyedTestProvider


def keyed_context(console: Console) -> tuple[ApplicationContext, KeyedTestProvider]:
    provider = KeyedTestProvider()
    credentials = CredentialManager(
        EphemeralCredentialStore(),
        EphemeralCredentialStore(),
    )
    context = application_context(
        console,
        provider_registry=ProviderRegistry((DemoProvider(), provider)),
        credential_manager=credentials,
    )
    return context, provider


def test_provider_key_and_usage_lifecycle_never_echoes_secrets(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, provider = keyed_context(console)
    replacement = "second-synthetic-secret-98765"
    reader = SequenceReader(
        (
            "/provider",
            "/provider list",
            "/provider select keyed",
            "/filter add roe >= 15%",
            "/provider capabilities",
            "/apikey set",
            "1",
            EXPECTED_TEST_KEY,
            "/apikey test",
            "/provider probe ORDN",
            "/usage",
            "/apikey set",
            "1",
            replacement,
            "/apikey remove",
            "/apikey test",
            "/provider select demo",
            "/apikey set",
            "0",
            "/usage",
            "/status",
            "/exit",
        )
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "No market-data provider is selected." in output
    assert "Installed market-data providers" in output
    assert "Selected provider: keyed" in output
    assert "Unavailable active-filter metrics: roe" in output
    assert "Provider capabilities: keyed" in output
    assert "API key stored for provider keyed" in output
    assert "ephemeral session memory" in output
    assert "API key test for provider keyed: valid" in output
    assert "Provider mapping probe: keyed" in output
    assert "Provider usage: keyed" in output
    assert "The previous key was replaced." in output
    assert "API key removed for provider keyed" in output
    assert "[E_CREDENTIAL_MISSING]" in output
    assert "Selected provider: demo" in output
    assert "Choose an API-key provider" in output
    assert "API key setup cancelled." in output
    assert "Provider usage: demo" in output
    assert "Market-data provider" in output
    assert EXPECTED_TEST_KEY not in output
    assert replacement not in output
    assert reader.secret_prompts == [
        "API key (input hidden): ",
        "API key (input hidden): ",
    ]
    assert provider.validation_calls == 1
    assert provider.usage_calls == 1


def test_rejected_key_is_reported_without_key_material(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, _ = keyed_context(console)
    rejected = "synthetic-rejected-secret"
    reader = SequenceReader(
        ("/provider select keyed", "/apikey set", "1", rejected, "/apikey test", "/exit")
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "API key test for provider keyed: rejected" in output
    assert rejected not in output


def test_inline_key_is_rejected_before_non_echoing_prompt(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, _ = keyed_context(console)
    reader = SequenceReader(("/provider select keyed", f"/apikey set {EXPECTED_TEST_KEY}", "/exit"))

    assert shell_for(context).run(reader) == 0

    assert "[E_COMMAND_PARSE]" in stream.getvalue()
    assert EXPECTED_TEST_KEY not in stream.getvalue()
    assert reader.secret_prompts == []


def test_cancelled_secret_input_is_safe_and_session_continues(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, _ = keyed_context(console)
    reader = SequenceReader(
        ("/provider select keyed", "/apikey set", "1", KeyboardInterrupt(), "/exit")
    )

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "[E_CREDENTIAL_INPUT]" in output
    assert "Goodbye." in output


def test_apikey_set_selects_provider_without_prior_provider_command(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, _ = keyed_context(console)
    reader = SequenceReader(("/apikey set", "invalid", "9", "1", EXPECTED_TEST_KEY, "/exit"))

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "Choose an API-key provider" in output
    assert "Keyed Test Provider" in output
    assert output.count("Please select one of: 0/1.") == 2
    assert "API key stored for provider keyed" in output
    assert EXPECTED_TEST_KEY not in output


def test_apikey_provider_choice_ctrl_c_cancels_without_state_change(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    context, _ = keyed_context(console)
    reader = SequenceReader(("/apikey set", KeyboardInterrupt(), "/status", "/exit"))

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "API key setup cancelled." in output
    assert output.count("Not selected") >= 2
    assert reader.secret_prompts == []


def test_provider_required_commands_fail_safely_without_selection(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(("/provider capabilities", "/apikey test", "/usage", "/exit"))

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert output.count("[E_PROVIDER_NOT_SELECTED]") == 3
    assert "Goodbye." in output
