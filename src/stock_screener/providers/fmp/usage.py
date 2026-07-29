"""FMP usage reporting policy."""

from datetime import datetime

from stock_screener.domain.providers import ProviderUsage, ProviderUsageSource


def unavailable_usage(retrieved_at: datetime) -> ProviderUsage:
    """Represent the absence of a documented stable usage endpoint."""

    return ProviderUsage(
        provider_id="fmp",
        limit=None,
        remaining=None,
        reset_at=None,
        retrieved_at=retrieved_at,
        source=ProviderUsageSource.UNAVAILABLE,
    )
