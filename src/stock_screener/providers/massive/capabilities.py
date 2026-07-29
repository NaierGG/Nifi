"""Massive static capability and subscription limitation projections."""

from stock_screener.domain.providers import (
    CapabilityLimitationReason,
    ProviderCapabilities,
    ProviderCapabilityLimitation,
    ProviderFeature,
)


def fixed_limitations(
    unsupported_metrics: frozenset[str],
) -> tuple[ProviderCapabilityLimitation, ...]:
    """Return limitations independent from account probing."""

    return (
        ProviderCapabilityLimitation(
            feature=ProviderFeature.SECURITY_UNIVERSE,
            reason=CapabilityLimitationReason.UNVERIFIED,
            message=(
                "Nifi intentionally uses the active U.S. common-stock reference universe, "
                "bounded at 10,000 securities."
            ),
        ),
        ProviderCapabilityLimitation(
            feature=ProviderFeature.FUNDAMENTAL_RATIOS,
            reason=CapabilityLimitationReason.UNVERIFIED,
            metrics=tuple(sorted(unsupported_metrics)),
            message=(
                "Unsupported canonical metrics remain missing; provider ratios are mapped "
                "only from documented fields."
            ),
        ),
        ProviderCapabilityLimitation(
            feature=ProviderFeature.USAGE_RATE_LIMITS,
            reason=CapabilityLimitationReason.NOT_EXPOSED,
            message="Usage and quota details remain available in the provider dashboard.",
        ),
    )


def credential_required_capabilities(
    schema_version: str,
    fixed: tuple[ProviderCapabilityLimitation, ...],
) -> ProviderCapabilities:
    """Return the pre-credential capability report."""

    return ProviderCapabilities(
        provider_id="massive",
        capability_version=schema_version,
        features=frozenset(),
        supported_metrics=frozenset(),
        universes=(),
        reports_usage=False,
        limitations=(
            ProviderCapabilityLimitation(
                feature=ProviderFeature.SECURITY_UNIVERSE,
                reason=CapabilityLimitationReason.CREDENTIAL_REQUIRED,
                message="Set a Massive API key before probing account capabilities.",
            ),
            *fixed,
        ),
    )


def subscription_limitation(
    feature: ProviderFeature,
    metrics: frozenset[str],
) -> ProviderCapabilityLimitation:
    """Translate an account entitlement denial."""

    return ProviderCapabilityLimitation(
        feature=feature,
        reason=CapabilityLimitationReason.SUBSCRIPTION,
        metrics=tuple(sorted(metrics)),
        message="The current Massive account does not include this capability.",
    )
