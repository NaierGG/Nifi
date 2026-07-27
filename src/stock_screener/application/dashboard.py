"""Safe prompt and Home dashboard projections from immutable session state."""

from __future__ import annotations

import re

from stock_screener.application.context import SessionState
from stock_screener.application.context_models import HomeView, PromptView
from stock_screener.application.providers import ProviderService
from stock_screener.application.strategies import StrategyService
from stock_screener.domain.credentials import CredentialState
from stock_screener.domain.preferences import InteractionMode


class DashboardService:
    """Build small rendering views without exposing complete domain state."""

    def __init__(
        self,
        providers: ProviderService,
        strategies: StrategyService,
    ) -> None:
        self._providers = providers
        self._strategies = strategies

    def prompt(self, state: SessionState) -> PromptView:
        """Return a bounded prompt projection with no credential metadata."""

        strategy_label = "no-strategy"
        if state.active_strategy_id is not None:
            definition = self._strategies.get(state.active_strategy_id)
            strategy_label = definition.aliases[0] if definition.aliases else definition.strategy_id
        return PromptView(
            provider_label=self._prompt_label(state.active_provider_id or "no-provider"),
            strategy_label=self._prompt_label(strategy_label),
            filter_count=len(state.active_filters),
            result_count=(
                len(state.last_screening_result.matches)
                if state.last_screening_result is not None
                else None
            ),
        )

    def home(self, state: SessionState) -> HomeView:
        """Return the current non-sensitive session dashboard."""

        provider = "Not selected"
        provider_status = "Not selected"
        if state.active_provider_id is not None:
            active_provider = self._providers.active_provider(state)
            descriptor = active_provider.descriptor()
            provider = descriptor.provider_id
            credential = self._providers.credential_status(state)
            if not descriptor.requires_api_key:
                provider_status = "Ready"
            elif credential.state is CredentialState.MISSING:
                provider_status = "API key required"
            else:
                provider_status = "Credential stored; validation occurs before use"

        strategy = "Not selected"
        strategy_version: str | None = None
        if state.active_strategy_id is not None:
            definition = self._strategies.get(state.active_strategy_id)
            strategy = definition.display_name
            strategy_version = definition.version

        return HomeView(
            provider=provider,
            provider_status=provider_status,
            strategy=strategy,
            strategy_version=strategy_version,
            active_filter_count=len(state.active_filters),
            result_count=(
                len(state.last_screening_result.matches)
                if state.last_screening_result is not None
                else None
            ),
            result_origin=state.result_origin,
            page_size=state.result_page_size,
            missing_data_policy=state.missing_data_policy.value,
            allow_stale=state.allow_stale,
            next_actions=self._next_actions(state),
        )

    @staticmethod
    def _prompt_label(value: str) -> str:
        normalized = re.sub(r"[^a-z0-9-]+", "-", value.casefold()).strip("-")
        return (normalized or "unknown")[:32]

    @staticmethod
    def _next_actions(state: SessionState) -> tuple[str, ...]:
        if not state.preferences.show_next_actions:
            return ()
        if state.preferences.interaction_mode is InteractionMode.GUIDED:
            # Guided Home is immediately followed by a numbered action menu.
            return ()
        if state.active_provider_id is None:
            return (
                "Start the guided setup with /start",
                "View providers with /provider list",
                "Try the offline demo provider with /provider select demo",
            )
        if state.active_strategy_id is None:
            return (
                "Choose a strategy with /start",
                "View available strategies with /scan list",
            )
        if state.last_screening_result is not None:
            return (
                "View results with /results",
                "Open a stock with /detail <ticker>",
                "Save results with /save csv",
                "Modify conditions with /filters",
            )
        return (
            "Run the active screen with /run",
            "Review conditions with /filters",
            "Return to Home with /home",
        )
