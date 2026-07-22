"""Explicit immutable provider registration and lookup."""

from __future__ import annotations

from collections.abc import Iterable
from difflib import get_close_matches
from types import MappingProxyType

from stock_screener.application.ports import MarketDataProvider
from stock_screener.domain.errors import ProviderUnknownError


class ProviderRegistry:
    """Resolve explicitly composed providers without import-time registration."""

    def __init__(self, providers: Iterable[MarketDataProvider]) -> None:
        ordered = tuple(providers)
        by_id: dict[str, MarketDataProvider] = {}
        for provider in ordered:
            provider_id = provider.descriptor().provider_id
            if provider_id in by_id:
                raise ValueError(f"duplicate provider registration: {provider_id}")
            if provider.capabilities().provider_id != provider_id:
                raise ValueError("provider descriptor and capability IDs must match")
            by_id[provider_id] = provider
        self._ordered = ordered
        self._by_id = MappingProxyType(by_id)

    def all(self) -> tuple[MarketDataProvider, ...]:
        return self._ordered

    def get(self, provider_id: str) -> MarketDataProvider:
        normalized = provider_id.strip().casefold()
        provider = self._by_id.get(normalized)
        if provider is None:
            matches = get_close_matches(normalized, self._by_id.keys(), n=1, cutoff=0.5)
            suggestion = f"Did you mean {matches[0]}?" if matches else None
            raise ProviderUnknownError(suggestion)
        return provider

    def close(self) -> None:
        """Release every explicitly composed provider resource."""

        for provider in self._ordered:
            provider.close()
