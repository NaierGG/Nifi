"""Massive usage reporting policy."""

from datetime import datetime

from stock_screener.domain.providers import ProviderUsage, ProviderUsageSource


def unavailable_usage(retrieved_at: datetime) -> ProviderUsage:
    """Represent provider-dashboard-only quota information."""

    return ProviderUsage(
        provider_id="massive",
        limit=None,
        remaining=None,
        reset_at=None,
        retrieved_at=retrieved_at,
        source=ProviderUsageSource.UNAVAILABLE,
    )
