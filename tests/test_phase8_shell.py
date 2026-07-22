"""Interactive Phase 8 command workflow acceptance tests."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

from rich.console import Console

from tests.helpers import SequenceReader, application_context, shell_for


def test_phase8_shell_result_preset_history_export_and_cache_workflow(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/provider select demo",
            "/scan custom",
            "/run --limit 9 --missing include --allow-stale",
            "/results",
            "/next",
            "/previous",
            "/columns add roe",
            "/columns remove roe",
            "/columns reset",
            "/sort price asc",
            "/detail MOVE technical",
            "/preset save Alpha",
            "/preset show alpha",
            "/save json shell-export",
            "/preset load alpha",
            "Yes",
            "/run",
            "/preset list",
            "/history",
            "/cache status",
            "/exit",
        )
    )

    context = application_context(console, data_directory=tmp_path / "data")
    assert shell_for(context).run(reader) == 0

    output = stream.getvalue()
    assert "Refreshed result" in output
    assert "Active columns" in output
    assert "Technical metrics" in output
    assert "Preset saved: Alpha" in output
    assert "Saved presets" in output
    assert "Screening history (immutable snapshots)" in output
    assert "Normalized provider cache" in output
    assert "Saved JSON schema v1" in output
    exported = tmp_path / "data" / "exports" / "shell-export.json"
    document = json.loads(exported.read_text(encoding="utf-8"))
    assert document["run"]["strategy_id"] == "custom"
    assert document["run"]["sort"] == [{"direction": "asc", "field": "price"}]
    exported_prices = [
        row["observations"].get("price", {}).get("value") for row in document["results"]
    ]
    present_prices = [value for value in exported_prices if value is not None]
    assert present_prices == sorted(present_prices, key=float)
    assert exported_prices[len(present_prices) :] == [None] * (
        len(exported_prices) - len(present_prices)
    )
    restored_request = context.history_repository.list_history()[0].result_snapshot.request
    assert restored_request.limit == 9
    assert restored_request.missing_data_policy.value == "include"
    assert restored_request.allow_stale is True


def test_history_show_snapshot_rerun_and_delete_are_distinct(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    context = application_context(console, data_directory=tmp_path / "data")
    first = SequenceReader(
        (
            "/provider select demo",
            "/scan custom",
            "/run --limit 9",
            "/exit",
        )
    )
    assert shell_for(context).run(first) == 0
    source = context.history_repository.list_history()[0]
    prefix = str(source.run_id)[:8]
    second = SequenceReader(
        (
            f"/history show {prefix}",
            f"/history results {prefix}",
            "/results",
            f"/history rerun {prefix}",
            f"/history delete {prefix}",
            "/exit",
        )
    )

    assert shell_for(context).run(second) == 0

    output = stream.getvalue()
    assert "History shown" in output
    assert "Historical snapshot" in output
    assert "data was not refreshed" in output
    assert "History rerun source snapshot" in output
    assert "History deleted" in output
    assert len(context.history_repository.list_history()) == 1


def test_phase8_shell_validation_errors_do_not_end_session(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/results",
            "/detail BAD extra-section",
            "/preset save ../escape",
            "/save csv ../escape",
            "/cache clear unknown",
            "/sort price sideways",
            "/exit",
        )
    )

    assert (
        shell_for(application_context(console, data_directory=tmp_path / "data")).run(reader) == 0
    )
    output = stream.getvalue()
    assert "[E_RESULTS_NONE]" in output
    assert "[E_PRESET_INVALID]" in output
    assert "[E_EXPORT_INVALID]" in output
    assert "[E_CACHE_CATEGORY]" in output
    assert output.count("[E_COMMAND_PARSE]") == 2
    assert "Goodbye." in output


def test_declined_preset_load_preserves_active_user_work(
    console_capture: tuple[Console, StringIO], tmp_path: Path
) -> None:
    console, stream = console_capture
    reader = SequenceReader(
        (
            "/scan custom",
            "/preset save Alpha",
            "/filter add price > 1",
            "/preset load Alpha",
            "No",
            "/filters",
            "/exit",
        )
    )

    assert (
        shell_for(application_context(console, data_directory=tmp_path / "data")).run(reader) == 0
    )

    output = stream.getvalue()
    assert "[E_CONFIRMATION_DECLINED]" in output
    assert "F1" in output
    assert "price" in output
