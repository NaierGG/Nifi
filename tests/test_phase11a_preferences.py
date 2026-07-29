"""Phase 11A preference model, service, and persistence tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from stock_screener.application.preferences import PreferenceService
from stock_screener.domain.errors import (
    PreferenceWriteError,
    SettingUnknownError,
    SettingValueError,
)
from stock_screener.domain.limits import MAX_PREFERENCES_JSON_CHARACTERS
from stock_screener.domain.preferences import (
    InteractionMode,
    Language,
    NumberFormat,
    PreferenceName,
    PreferenceRecovery,
    PreferenceSource,
    UserPreferences,
)
from stock_screener.storage.preferences import (
    FilePreferenceRepository,
    MemoryPreferenceRepository,
)


def test_default_preferences_are_guided_and_unselected() -> None:
    preferences = UserPreferences()

    assert preferences.interaction_mode is InteractionMode.GUIDED
    assert preferences.page_size == 10
    assert preferences.confirm_exit
    assert preferences.number_format is NumberFormat.COMPACT
    assert preferences.language is Language.ENGLISH
    assert preferences.show_next_actions
    assert not preferences.mode_selected
    assert all(preferences.source_for(name) is PreferenceSource.DEFAULT for name in PreferenceName)


@pytest.mark.parametrize("page_size", [4, 101])
def test_preference_page_size_is_bounded(page_size: int) -> None:
    with pytest.raises(ValidationError):
        UserPreferences(page_size=page_size)


def test_mode_override_requires_completed_selection() -> None:
    with pytest.raises(ValidationError, match="mode selection"):
        UserPreferences(user_overrides=frozenset({PreferenceName.INTERACTION_MODE}))


def test_memory_preferences_persist_all_supported_values() -> None:
    repository = MemoryPreferenceRepository()
    service = PreferenceService(repository)
    preferences = service.select_mode(UserPreferences(), InteractionMode.ADVANCED)
    preferences = service.set(preferences, "PAGE_SIZE", "20")
    preferences = service.set(preferences, "confirm_exit", "no")
    preferences = service.set(preferences, "number_format", "full")
    preferences = service.set(preferences, "show_next_actions", "no")
    preferences = service.set(preferences, "language", "ko")

    loaded = repository.load()
    assert loaded.file_exists
    assert loaded.preferences == preferences
    assert preferences.interaction_mode is InteractionMode.ADVANCED
    assert preferences.page_size == 20
    assert not preferences.confirm_exit
    assert preferences.number_format is NumberFormat.FULL
    assert not preferences.show_next_actions
    assert preferences.language is Language.KOREAN
    assert all(preferences.source_for(name) is PreferenceSource.USER for name in PreferenceName)


def test_v1_preferences_migrate_to_v2_with_english_default(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "interaction_mode": "advanced",
                "page_size": 20,
                "confirm_exit": False,
                "number_format": "full",
                "show_next_actions": False,
                "user_overrides": [
                    "interaction_mode",
                    "page_size",
                    "confirm_exit",
                    "number_format",
                    "show_next_actions",
                ],
                "mode_selected": True,
            }
        ),
        encoding="utf-8",
    )

    loaded = FilePreferenceRepository(path).load()

    assert loaded.preferences.schema_version == 2
    assert loaded.preferences.language is Language.ENGLISH
    assert loaded.preferences.page_size == 20


@pytest.mark.parametrize(
    ("name", "value", "allowed"),
    [
        ("interaction_mode", "simple", "guided or advanced"),
        ("page_size", "many", "whole number"),
        ("page_size", "4", "whole number"),
        ("page_size", "101", "whole number"),
        ("confirm_exit", "true", "yes or no"),
        ("number_format", "scientific", "compact or full"),
        ("show_next_actions", "maybe", "yes or no"),
    ],
)
def test_invalid_preference_values_report_allowed_values(
    name: str,
    value: str,
    allowed: str,
) -> None:
    with pytest.raises(SettingValueError) as captured:
        PreferenceService(MemoryPreferenceRepository()).set(
            UserPreferences(mode_selected=True),
            name,
            value,
        )

    assert allowed in (captured.value.suggestion or "")


def test_invalid_setting_name_has_close_suggestion() -> None:
    with pytest.raises(SettingUnknownError) as captured:
        PreferenceService(MemoryPreferenceRepository()).resolve_name("page_sze")

    assert "page_size" in (captured.value.suggestion or "")


def test_reset_one_and_reset_all_retain_completed_onboarding() -> None:
    service = PreferenceService(MemoryPreferenceRepository())
    preferences = UserPreferences(mode_selected=True)
    preferences = service.set(preferences, "page_size", "25")
    preferences = service.set(preferences, "number_format", "full")

    one_reset = service.reset(preferences, "PAGE_SIZE")
    assert one_reset.page_size == 10
    assert one_reset.number_format is NumberFormat.FULL
    assert one_reset.source_for(PreferenceName.PAGE_SIZE) is PreferenceSource.DEFAULT
    assert one_reset.mode_selected

    all_reset = service.reset_all(one_reset)
    assert all_reset == UserPreferences(mode_selected=True)
    assert all_reset.mode_selected


def test_setting_views_are_stable_and_source_aware() -> None:
    service = PreferenceService(MemoryPreferenceRepository())
    preferences = UserPreferences(mode_selected=True).with_value(
        PreferenceName.PAGE_SIZE,
        30,
    )

    rows = service.views(preferences)
    assert tuple(row.name for row in rows) == tuple(item.value for item in PreferenceName)
    assert service.views(preferences, "page_size")[0].model_dump() == {
        "name": "page_size",
        "value": "30",
        "source": PreferenceSource.USER,
    }


def test_file_preferences_use_atomic_replacement_and_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "configuration" / "preferences.json"
    repository = FilePreferenceRepository(path)
    replacements: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def recording_replace(source: str | Path, target: str | Path) -> None:
        replacements.append((Path(source), Path(target)))
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", recording_replace)
    preferences = UserPreferences(mode_selected=True).with_value(
        PreferenceName.NUMBER_FORMAT,
        NumberFormat.FULL,
    )

    repository.save(preferences)

    assert repository.load().preferences == preferences
    assert replacements and replacements[-1][1] == path
    assert replacements[-1][0].parent == path.parent
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["number_format"] == "full"
    assert "api_key" not in payload
    assert not tuple(path.parent.glob("*.tmp"))


@pytest.mark.parametrize(
    "content",
    [
        "{not-json",
        '{"schema_version": 1, "page_size": 2}',
        "x" * (MAX_PREFERENCES_JSON_CHARACTERS + 1),
    ],
)
def test_corrupt_or_oversized_preferences_are_backed_up(
    tmp_path: Path,
    content: str,
) -> None:
    path = tmp_path / "preferences.json"
    path.write_text(content, encoding="utf-8")

    result = FilePreferenceRepository(path).load()

    assert result.preferences == UserPreferences()
    assert result.recovery is PreferenceRecovery.CORRUPT_BACKED_UP
    assert not path.exists()
    assert tuple(tmp_path.glob("preferences.corrupt*.json"))


def test_preference_atomic_write_failure_cleans_temporary_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "preferences.json"
    path.write_text(
        UserPreferences(mode_selected=True).model_dump_json(),
        encoding="utf-8",
    )
    before = path.read_bytes()

    def failed_replace(source: str | Path, target: str | Path) -> None:
        del source, target
        raise OSError("synthetic lock")

    monkeypatch.setattr(os, "replace", failed_replace)
    with pytest.raises(PreferenceWriteError):
        FilePreferenceRepository(path).save(
            UserPreferences(
                interaction_mode=InteractionMode.ADVANCED,
                mode_selected=True,
            )
        )

    assert path.read_bytes() == before
    assert not tuple(tmp_path.glob("*.tmp"))


def test_memory_repository_is_no_disk_demo_storage(tmp_path: Path) -> None:
    repository = MemoryPreferenceRepository()
    service = PreferenceService(repository)

    service.select_mode(UserPreferences(), InteractionMode.GUIDED)

    assert repository.load().preferences.mode_selected
    assert not tuple(tmp_path.iterdir())
