"""Typed user-preference validation and persistence orchestration."""

from __future__ import annotations

from difflib import get_close_matches

from stock_screener.application.context_models import PreferenceSettingView
from stock_screener.application.ports import PreferenceRepository
from stock_screener.domain.errors import SettingUnknownError, SettingValueError
from stock_screener.domain.preferences import (
    InteractionMode,
    Language,
    NumberFormat,
    PreferenceName,
    PreferencesLoadResult,
    UserPreferences,
)


class PreferenceService:
    """Apply allow-listed preference transitions and persist complete replacements."""

    def __init__(self, repository: PreferenceRepository) -> None:
        self._repository = repository

    def load(self) -> PreferencesLoadResult:
        """Load the effective preference record."""

        return self._repository.load()

    def resolve_name(self, raw_name: str) -> PreferenceName:
        """Resolve a case-insensitive name with a safe close suggestion."""

        normalized = raw_name.strip().casefold()
        try:
            return PreferenceName(normalized)
        except ValueError:
            matches = get_close_matches(
                normalized,
                tuple(item.value for item in PreferenceName),
                n=1,
                cutoff=0.55,
            )
            suggestion = (
                f"Did you mean {matches[0]}? Enter /settings to list supported settings."
                if matches
                else None
            )
            raise SettingUnknownError(suggestion) from None

    def select_mode(
        self,
        preferences: UserPreferences,
        mode: InteractionMode,
    ) -> UserPreferences:
        """Persist the one-time interaction-mode choice."""

        selected = preferences.with_value(PreferenceName.INTERACTION_MODE, mode)
        self._repository.save(selected)
        return selected

    def set(
        self,
        preferences: UserPreferences,
        raw_name: str,
        raw_value: str,
    ) -> UserPreferences:
        """Validate and persist one explicit user value."""

        name = self.resolve_name(raw_name)
        value = self._parse_value(name, raw_value)
        updated = preferences.with_value(name, value)
        self._repository.save(updated)
        return updated

    def reset(
        self,
        preferences: UserPreferences,
        raw_name: str,
    ) -> UserPreferences:
        """Reset and persist one setting to its product default."""

        updated = preferences.reset(self.resolve_name(raw_name))
        self._repository.save(updated)
        return updated

    def reset_all(self, preferences: UserPreferences) -> UserPreferences:
        """Reset and persist every user setting while retaining onboarding."""

        updated = preferences.reset_all()
        self._repository.save(updated)
        return updated

    def views(
        self,
        preferences: UserPreferences,
        raw_name: str | None = None,
    ) -> tuple[PreferenceSettingView, ...]:
        """Return one or all setting rows in stable product order."""

        names = (self.resolve_name(raw_name),) if raw_name is not None else tuple(PreferenceName)
        return tuple(
            PreferenceSettingView(
                name=name.value,
                value=self.display_value(preferences, name),
                source=preferences.source_for(name),
            )
            for name in names
        )

    @staticmethod
    def display_value(preferences: UserPreferences, name: PreferenceName) -> str:
        """Return one safe canonical setting value for terminal rendering."""

        value = getattr(preferences, name.value)
        if isinstance(value, bool):
            return "yes" if value else "no"
        if isinstance(value, (InteractionMode, NumberFormat, Language)):
            return value.value
        return str(value)

    @staticmethod
    def allowed_values(name: PreferenceName) -> tuple[str, ...]:
        """Return the same canonical value vocabulary used by validation."""

        if name is PreferenceName.INTERACTION_MODE:
            return tuple(item.value for item in InteractionMode)
        if name is PreferenceName.NUMBER_FORMAT:
            return tuple(item.value for item in NumberFormat)
        if name is PreferenceName.LANGUAGE:
            return tuple(item.value for item in Language)
        if name in {PreferenceName.CONFIRM_EXIT, PreferenceName.SHOW_NEXT_ACTIONS}:
            return ("yes", "no")
        return ("5", "10", "20", "50", "100")

    @staticmethod
    def _parse_value(name: PreferenceName, raw_value: str) -> object:
        normalized = raw_value.strip().casefold()
        if name is PreferenceName.INTERACTION_MODE:
            try:
                return InteractionMode(normalized)
            except ValueError:
                raise SettingValueError("guided or advanced") from None
        if name is PreferenceName.NUMBER_FORMAT:
            try:
                return NumberFormat(normalized)
            except ValueError:
                raise SettingValueError("compact or full") from None
        if name is PreferenceName.LANGUAGE:
            try:
                return Language(normalized)
            except ValueError:
                raise SettingValueError("en or ko") from None
        if name in {PreferenceName.CONFIRM_EXIT, PreferenceName.SHOW_NEXT_ACTIONS}:
            if normalized == "yes":
                return True
            if normalized == "no":
                return False
            raise SettingValueError("yes or no")
        try:
            page_size = int(normalized)
        except ValueError:
            raise SettingValueError("a whole number from 5 through 100") from None
        if not 5 <= page_size <= 100:
            raise SettingValueError("a whole number from 5 through 100")
        return page_size
