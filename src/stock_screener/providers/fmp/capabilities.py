"""FMP static capability and subscription limitation projections."""

from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    ProviderCapabilities,
    ProviderCapabilityLimitation,
    ProviderFeature,
)


def fixed_limitations(
    ratio_metrics: frozenset[str],
    key_metrics: frozenset[str],
    unsupported_metrics: frozenset[str],
) -> tuple[ProviderCapabilityLimitation, ...]:
    """Return limitations that do not depend on account probing."""

    return (
        ProviderCapabilityLimitation(
            feature=ProviderFeature.SECURITY_UNIVERSE,
            reason=CapabilityLimitationReason.UNVERIFIED,
            message=(
                "The provider-defined stock-list or company-screener universe is not a "
                "complete U.S. common-stock contract."
            ),
        ),
        ProviderCapabilityLimitation(
            feature=ProviderFeature.FUNDAMENTAL_RATIOS,
            reason=CapabilityLimitationReason.UNVERIFIED,
            metrics=tuple(sorted(ratio_metrics | key_metrics)),
            message=(
                "TTM endpoints may not expose an upstream as-of timestamp; retrieval time "
                "does not prove freshness."
            ),
        ),
        ProviderCapabilityLimitation(
            feature=ProviderFeature.TECHNICAL_INPUT_DATA,
            reason=CapabilityLimitationReason.NOT_EXPOSED,
            metrics=tuple(sorted(unsupported_metrics)),
            message="The adapter does not fabricate derived metrics without an indicator phase.",
        ),
        ProviderCapabilityLimitation(
            feature=ProviderFeature.USAGE_RATE_LIMITS,
            reason=CapabilityLimitationReason.NOT_EXPOSED,
            message="No current stable FMP usage endpoint is documented.",
        ),
    )


def credential_required_capabilities(
    schema_version: str,
    fixed: tuple[ProviderCapabilityLimitation, ...],
) -> ProviderCapabilities:
    """Return a secret-free report before a credential is present."""

    return ProviderCapabilities(
        provider_id="fmp",
        capability_version=schema_version,
        features=frozenset(),
        supported_metrics=frozenset(),
        universes=(),
        reports_usage=False,
        limitations=(
            ProviderCapabilityLimitation(
                feature=ProviderFeature.COMPANY_PROFILES,
                reason=CapabilityLimitationReason.CREDENTIAL_REQUIRED,
                message="Set an FMP API key before probing account capabilities.",
            ),
            *fixed,
        ),
    )


def subscription_limitation(
    feature: ProviderFeature,
    metrics: frozenset[str],
) -> ProviderCapabilityLimitation:
    """Translate account entitlement denial without upstream error text."""

    return ProviderCapabilityLimitation(
        feature=feature,
        reason=CapabilityLimitationReason.SUBSCRIPTION,
        metrics=tuple(sorted(metrics)),
        message="The valid FMP account did not permit this endpoint.",
    )
