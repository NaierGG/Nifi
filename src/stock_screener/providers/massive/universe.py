"""Massive bounded local universe pagination helpers."""

from stock_screener.domain.errors import ProviderRequestError


def parse_offset(cursor: str | None) -> int:
    """Parse a canonical non-negative local universe offset."""

    if cursor is None:
        return 0
    try:
        offset = int(cursor)
    except ValueError:
        raise ProviderRequestError from None
    if offset < 0 or str(offset) != cursor:
        raise ProviderRequestError
    return offset
