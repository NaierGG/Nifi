"""Secure, retry- and response-bounded HTTPX foundation for providers."""

from __future__ import annotations

from collections.abc import Callable
from time import sleep
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from stock_screener.domain.errors import (
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseTooLargeError,
    ProviderTimeoutError,
)
from stock_screener.domain.limits import MAX_PROVIDER_RESPONSE_BYTES

TRANSIENT_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
AUTH_STATUS_CODES = frozenset({401, 403})
READ_ONLY_METHODS = frozenset({"GET", "HEAD"})


class HttpClientSettings(BaseModel):
    """Validated transport policy with no insecure TLS override."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str
    connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    read_timeout_seconds: float = Field(default=20.0, gt=0, le=300)
    maximum_attempts: int = Field(default=3, ge=1, le=5)
    backoff_base_seconds: float = Field(default=0.1, ge=0, le=5)
    maximum_retry_after_seconds: float = Field(default=30, ge=0, le=120)
    maximum_response_bytes: int = Field(
        default=5_000_000, ge=1_024, le=MAX_PROVIDER_RESPONSE_BYTES + 5_000_000
    )

    @field_validator("base_url")
    @classmethod
    def require_https_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme.casefold() != "https" or not parsed.hostname:
            raise ValueError("provider base URL must use HTTPS and include a host")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("provider base URL cannot include credentials, query, or fragment")
        return value.rstrip("/") + "/"


class ProviderHttpClient:
    """Execute read-only requests with TLS, timeouts, and sanitized failures."""

    def __init__(
        self,
        settings: HttpClientSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = sleep,
    ) -> None:
        self._settings = settings
        self._sleeper = sleeper
        timeout = httpx.Timeout(
            connect=settings.connect_timeout_seconds,
            read=settings.read_timeout_seconds,
            write=settings.read_timeout_seconds,
            pool=settings.connect_timeout_seconds,
        )
        self._client = httpx.Client(
            base_url=settings.base_url,
            timeout=timeout,
            verify=True,
            follow_redirects=False,
            # Environment proxy support is intentionally disabled until the application has an
            # explicit, validated enterprise-proxy policy. Besides preventing ambient routing
            # changes, this keeps an unrelated SOCKS environment variable from making startup
            # depend on an undeclared optional transport package.
            trust_env=False,
            transport=transport,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Perform one bounded read-only request without exposing request detail."""

        normalized_method = method.upper()
        if normalized_method not in READ_ONLY_METHODS:
            raise ValueError("provider HTTP foundation permits only read-only methods")
        if not path or path.startswith(("http://", "https://", "//")):
            raise ValueError("provider request path must be relative")

        last_transport_failure: str | None = None
        for attempt in range(1, self._settings.maximum_attempts + 1):
            try:
                response = self._bounded_response(
                    normalized_method,
                    path,
                    headers=headers,
                    params=params,
                )
            except httpx.TimeoutException:
                last_transport_failure = "timeout"
                if attempt < self._settings.maximum_attempts:
                    self._backoff(attempt)
                continue
            except httpx.RequestError:
                last_transport_failure = "request"
                if attempt < self._settings.maximum_attempts:
                    self._backoff(attempt)
                continue

            if response.status_code in AUTH_STATUS_CODES:
                raise ProviderAuthenticationError
            if response.status_code == 429:
                if attempt < self._settings.maximum_attempts:
                    self._sleeper(self._retry_delay(response, attempt))
                    continue
                raise ProviderRateLimitError
            if response.status_code in TRANSIENT_STATUS_CODES:
                if attempt < self._settings.maximum_attempts:
                    self._backoff(attempt)
                    continue
                raise ProviderRequestError(retryable=True)
            if 300 <= response.status_code < 400 or response.status_code >= 400:
                raise ProviderRequestError
            return response
        if last_transport_failure == "timeout":
            raise ProviderTimeoutError
        if last_transport_failure == "request":
            raise ProviderRequestError(retryable=True)
        raise ProviderRequestError

    def _bounded_response(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None,
        params: dict[str, str] | None,
    ) -> httpx.Response:
        """Read a decoded response incrementally and stop at the configured byte bound."""

        with self._client.stream(method, path, headers=headers, params=params) as response:
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    declared_length = int(content_length)
                except ValueError:
                    declared_length = -1
                if declared_length > self._settings.maximum_response_bytes:
                    raise ProviderResponseTooLargeError

            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > self._settings.maximum_response_bytes:
                    raise ProviderResponseTooLargeError

            safe_headers = {
                key: value
                for key, value in response.headers.items()
                if key.casefold() not in {"content-encoding", "content-length", "transfer-encoding"}
            }
            return httpx.Response(
                response.status_code,
                headers=safe_headers,
                content=bytes(content),
                request=response.request,
                extensions=response.extensions,
            )

    def close(self) -> None:
        """Close the underlying HTTPX connection pool."""

        self._client.close()

    def __enter__(self) -> ProviderHttpClient:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _backoff(self, attempt: int) -> None:
        self._sleeper(self._settings.backoff_base_seconds * (2 ** (attempt - 1)))

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after is not None:
            try:
                parsed = float(retry_after)
            except ValueError:
                parsed = -1
            if parsed >= 0:
                return min(parsed, self._settings.maximum_retry_after_seconds)
        return float(self._settings.backoff_base_seconds * (2 ** (attempt - 1)))
