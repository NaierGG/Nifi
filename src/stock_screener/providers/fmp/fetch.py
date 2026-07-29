"""FMP normalized fetch-plan identity helpers."""

from stock_screener.domain.market_data import ProviderDiagnostic, ProviderDiagnosticCode
from stock_screener.domain.providers import ProviderFetchRequest


def cache_version(request: ProviderFetchRequest, adapter_schema_version: str) -> str:
    """Build a credential-free normalized cache identity."""

    metrics = ",".join(sorted(request.required_metrics))
    history_bounds = (
        f":from={request.history_from.isoformat()}:to={request.history_to.isoformat()}"
        if request.include_history
        and request.history_from is not None
        and request.history_to is not None
        else ""
    )
    return (
        f"{adapter_schema_version}:{metrics}:"
        f"statements={request.include_statements}:history={request.include_history}"
        f"{history_bounds}"
    )


def has_failure(diagnostics: tuple[ProviderDiagnostic, ...]) -> bool:
    """Return whether diagnostics contain more than a normalized cache hit."""

    return any(item.code is not ProviderDiagnosticCode.CACHE_HIT for item in diagnostics)
