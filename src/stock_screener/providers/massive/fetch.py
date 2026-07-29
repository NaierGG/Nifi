"""Massive normalized fetch-plan helpers."""

from stock_screener.domain.market_data import ProviderDiagnostic, ProviderDiagnosticCode
from stock_screener.domain.providers import ProviderFetchRequest


def cache_version(request: ProviderFetchRequest, adapter_schema_version: str) -> str:
    """Build a credential-free normalized cache identity."""

    metrics = ",".join(sorted(request.required_metrics))
    history = (
        f"{request.history_from.isoformat()}:{request.history_to.isoformat()}"
        if request.include_history
        and request.history_from is not None
        and request.history_to is not None
        else "none"
    )
    return (
        f"{adapter_schema_version}|metrics={metrics}|"
        f"statements={request.include_statements}|history={history}"
    )


def has_failure(diagnostics: tuple[ProviderDiagnostic, ...]) -> bool:
    """Ignore only cache-hit and documented universe limitation diagnostics."""

    return any(
        diagnostic.code
        not in {
            ProviderDiagnosticCode.CACHE_HIT,
            ProviderDiagnosticCode.UNIVERSE_LIMITATION,
        }
        for diagnostic in diagnostics
    )
