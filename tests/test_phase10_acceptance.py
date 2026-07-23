"""Final MVP acceptance flows using isolated storage and synthetic providers."""

from __future__ import annotations

from collections.abc import Callable
from io import StringIO
from pathlib import Path

import httpx
import pytest
from rich.console import Console

from stock_screener.domain.errors import (
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from stock_screener.main import main
from stock_screener.providers.http import HttpClientSettings, ProviderHttpClient
from tests.helpers import FixedClock, SequenceReader, application_context, shell_for


def test_first_launch_rejection_and_versioned_acceptance_are_safe(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    rejected = tmp_path / "rejected"

    assert (
        main(
            [],
            console=console,
            reader=SequenceReader(("No",)),
            configuration_directory=rejected / "configuration",
            data_directory=rejected / "data",
            cache_directory=rejected / "cache",
            log_directory=rejected / "logs",
            clock=FixedClock(),
        )
        == 0
    )
    assert not (rejected / "configuration" / "config.json").exists()
    assert "Acceptance is required to use Stock Screener. Exiting." in stream.getvalue()

    accepted = tmp_path / "accepted"
    first = SequenceReader(("Yes", "2", "/exit --yes"))
    assert (
        main(
            [],
            console=console,
            reader=first,
            configuration_directory=accepted / "configuration",
            data_directory=accepted / "data",
            cache_directory=accepted / "cache",
            log_directory=accepted / "logs",
            clock=FixedClock(),
        )
        == 0
    )
    assert (accepted / "configuration" / "config.json").is_file()

    reopened = SequenceReader(("/exit --yes",))
    assert (
        main(
            [],
            console=console,
            reader=reopened,
            configuration_directory=accepted / "configuration",
            data_directory=accepted / "data",
            cache_directory=accepted / "cache",
            log_directory=accepted / "logs",
            clock=FixedClock(),
        )
        == 0
    )
    assert reopened.prompts == ["NIFI [no-provider | no-strategy | 0F]> "]


def test_demo_rapid_movers_acceptance_flow(
    console_capture: tuple[Console, StringIO],
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan rapid",
            "/filters",
            "/run",
            "/results",
            "/detail MOVE",
            "/exit",
        )
    )

    assert shell_for(application_context(console)).run(reader) == 0

    output = stream.getvalue()
    assert "Loaded strategy: Rapid Movers (rapid-movers v1.0.0)" in output
    assert "Run COMPLETED" in output
    assert "MOVE" in output
    assert "Momentum Score v1.0.0" in output
    assert "Inclusion reasons" in output
    assert "Risk warnings" in output


def test_custom_value_preset_export_and_history_acceptance_flow(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan custom",
            "/filter add price <= 10",
            "/filter add trailing_pe between 1 15",
            "/filter add roe >= 10%",
            "/filter add free_cash_flow > 0",
            "/run",
            "/preset save test_value",
            "/save csv test_value_results",
            "/history",
            "/exit",
        )
    )
    context = application_context(console, data_directory=tmp_path / "data")

    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "Combination: AND" in output
    assert "Run COMPLETED" in output
    assert "Preset saved: test_value" in output
    assert "Saved CSV schema v1" in output
    assert "Screening history (immutable snapshots)" in output
    assert (tmp_path / "data" / "exports" / "test_value_results.csv").is_file()
    assert len(context.history_repository.list_history()) == 1


def test_malformed_commands_fields_operators_units_and_filenames_do_not_end_session(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "not-a-slash-command",
            "/filter add not_a_field >= 1",
            "/filter add price contains 5",
            "/filter add market_cap >= 12Q",
            "/save csv ../escape",
            "/exit",
        )
    )

    assert (
        shell_for(application_context(console, data_directory=tmp_path / "data")).run(reader) == 0
    )

    output = stream.getvalue()
    assert "[E_COMMAND_PARSE]" in output
    assert "[E_FILTER_METRIC]" in output
    assert "[E_FILTER_OPERATOR]" in output
    assert "[E_FILTER_VALUE]" in output
    assert "[E_EXPORT_INVALID]" in output
    assert "Goodbye." in output


@pytest.mark.parametrize(
    ("handler", "expected_error"),
    [
        (
            lambda request: httpx.Response(401, text="synthetic rejection", request=request),
            ProviderAuthenticationError,
        ),
        (
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("synthetic", request=request)),
            ProviderTimeoutError,
        ),
        (
            lambda request: httpx.Response(
                429,
                headers={"Retry-After": "0"},
                request=request,
            ),
            ProviderRateLimitError,
        ),
    ],
)
def test_provider_failure_acceptance_uses_typed_sanitized_errors(
    handler: Callable[[httpx.Request], httpx.Response],
    expected_error: type[Exception],
) -> None:
    client = ProviderHttpClient(
        HttpClientSettings(
            base_url="https://provider.example.test/v1",
            maximum_attempts=1,
            backoff_base_seconds=0,
        ),
        transport=httpx.MockTransport(handler),
        sleeper=lambda _delay: None,
    )

    with client, pytest.raises(expected_error) as captured:
        client.request("GET", "quote")

    assert "synthetic" not in str(captured.value)
