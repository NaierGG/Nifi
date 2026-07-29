"""Validated, immutable user preferences stored separately from process settings."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InteractionMode(StrEnum):
    """Supported command-shell interaction styles."""

    GUIDED = "guided"
    ADVANCED = "advanced"


class NumberFormat(StrEnum):
    """Human-readable number display modes."""

    COMPACT = "compact"
    FULL = "full"


class Language(StrEnum):
    """Supported user-interface catalog languages."""

    ENGLISH = "en"
    KOREAN = "ko"


class PreferenceName(StrEnum):
    """Allow-listed settings exposed by ``/settings``."""

    INTERACTION_MODE = "interaction_mode"
    PAGE_SIZE = "page_size"
    CONFIRM_EXIT = "confirm_exit"
    NUMBER_FORMAT = "number_format"
    SHOW_NEXT_ACTIONS = "show_next_actions"
    LANGUAGE = "language"


class PreferenceSource(StrEnum):
    """Where an effective preference value came from."""

    DEFAULT = "default"
    USER = "user"


DEFAULT_PAGE_SIZE = 10


class UserPreferences(BaseModel):
    """Effective preferences plus explicit user-override provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: int = Field(default=2, ge=2, le=2)
    interaction_mode: InteractionMode = InteractionMode.GUIDED
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=5, le=100)
    confirm_exit: bool = True
    number_format: NumberFormat = NumberFormat.COMPACT
    show_next_actions: bool = True
    language: Language = Language.ENGLISH
    user_overrides: frozenset[PreferenceName] = frozenset()
    mode_selected: bool = False

    @model_validator(mode="after")
    def validate_mode_selection(self) -> Self:
        if PreferenceName.INTERACTION_MODE in self.user_overrides and not self.mode_selected:
            raise ValueError("an interaction-mode override requires completed mode selection")
        return self

    def source_for(self, name: PreferenceName) -> PreferenceSource:
        """Return the display source for one allow-listed setting."""

        return PreferenceSource.USER if name in self.user_overrides else PreferenceSource.DEFAULT

    def with_value(self, name: PreferenceName, value: object) -> UserPreferences:
        """Return a replacement with one explicit user value."""

        return self._replace(
            **{
                name.value: value,
                "user_overrides": self.user_overrides | {name},
                "mode_selected": self.mode_selected or name is PreferenceName.INTERACTION_MODE,
            }
        )

    def reset(self, name: PreferenceName) -> UserPreferences:
        """Return a replacement using the product default for one setting."""

        defaults = UserPreferences(mode_selected=True)
        return self._replace(
            **{
                name.value: getattr(defaults, name.value),
                "user_overrides": self.user_overrides - {name},
                "mode_selected": True,
            }
        )

    def reset_all(self) -> UserPreferences:
        """Return all product defaults while retaining completed onboarding."""

        return UserPreferences(mode_selected=True)

    def _replace(self, **updates: object) -> UserPreferences:
        values = self.model_dump()
        values.update(updates)
        return UserPreferences.model_validate(values)


class PreferenceRecovery(StrEnum):
    """Non-fatal recovery state for the separate preference file."""

    NONE = "none"
    CORRUPT_BACKED_UP = "corrupt_backed_up"
    CORRUPT_PRESERVED = "corrupt_preserved"


class PreferencesLoadResult(BaseModel):
    """Effective preferences plus file/recovery metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    preferences: UserPreferences = UserPreferences()
    file_exists: bool = False
    recovery: PreferenceRecovery = PreferenceRecovery.NONE
