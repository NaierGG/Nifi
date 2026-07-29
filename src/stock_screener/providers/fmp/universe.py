"""FMP universe cursor and safe provider-prefilter helpers."""

from decimal import Decimal

from stock_screener.domain.errors import ProviderMalformedResponseError
from stock_screener.domain.filters import FilterOperator
from stock_screener.domain.market_data import ProviderDiagnostic, ProviderDiagnosticCode
from stock_screener.domain.providers import ProviderFeature, ProviderUniverseRequest


def parse_cursor(cursor: str | None) -> int:
    """Parse the bounded local offset cursor."""

    if cursor is None:
        return 0
    try:
        parsed = int(cursor)
    except ValueError:
        raise ProviderMalformedResponseError from None
    if parsed < 0:
        raise ProviderMalformedResponseError
    return parsed


def screener_params(request: ProviderUniverseRequest) -> dict[str, str]:
    """Translate only allow-listed semantically safe provider-side predicates."""

    parameters: dict[str, str] = {}
    names = {
        ("market_cap", FilterOperator.GREATER_THAN): "marketCapMoreThan",
        ("price", FilterOperator.GREATER_THAN): "priceMoreThan",
        ("price", FilterOperator.LESS_THAN): "priceLowerThan",
        ("sector", FilterOperator.EQUAL): "sector",
        ("country", FilterOperator.EQUAL): "country",
        ("exchange", FilterOperator.EQUAL): "exchange",
    }
    for condition in request.filters:
        parameter = names.get((condition.metric_name, condition.operator))
        if parameter is not None:
            parameters[parameter] = plain_value(condition.operands[0])
        if (
            condition.metric_name == "security_type"
            and condition.operator is FilterOperator.EQUAL
            and str(condition.operands[0]).casefold() == "etf"
        ):
            parameters["isEtf"] = "true"
    if parameters:
        parameters["limit"] = str(request.limit)
    return parameters


def universe_limitation() -> ProviderDiagnostic:
    """Return the stable provider-defined universe disclosure."""

    return ProviderDiagnostic(
        provider_id="fmp",
        code=ProviderDiagnosticCode.UNIVERSE_LIMITATION,
        message=(
            "The FMP stock-list or active-equity company-screener fallback is "
            "provider-defined; it is not guaranteed to be a complete U.S. common-stock universe."
        ),
        capability=ProviderFeature.SECURITY_UNIVERSE.value,
    )


def plain_value(value: Decimal | int | str | bool) -> str:
    """Render one canonical filter operand for approved query parameters."""

    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)
