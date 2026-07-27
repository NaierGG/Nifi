"""Secure HTTPX client timeout, retry, authentication, and quota tests."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import httpx
import pytest
from pydantic import ValidationError

from stock_screener.domain.errors import (
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseTooLargeError,
    ProviderTimeoutError,
)
from stock_screener.providers.http import HttpClientSettings, ProviderHttpClient

CANARY = "http-secret-canary-123456"


def client_for(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    maximum_attempts: int = 3,
    sleeper: Callable[[float], None] | None = None,
) -> ProviderHttpClient:
    return ProviderHttpClient(
        HttpClientSettings(
            base_url="https://api.example.test/v1",
            connect_timeout_seconds=1.25,
            read_timeout_seconds=9.5,
            maximum_attempts=maximum_attempts,
            backoff_base_seconds=0.25,
            maximum_retry_after_seconds=7,
        ),
        transport=httpx.MockTransport(handler),
        sleeper=sleeper or (lambda _delay: None),
    )


@pytest.mark.parametrize(
    "base_url",
    [
        "http://api.example.test",
        "api.example.test",
        "https://user:password@api.example.test",  # pragma: allowlist secret - invalid URL test
        "https://api.example.test?api_key=value",
        "https://api.example.test#fragment",
    ],
)
def test_settings_require_clean_https_base_url(base_url: str) -> None:
    with pytest.raises(ValidationError, match="base URL"):
        HttpClientSettings(base_url=base_url)


def test_settings_expose_no_tls_disable_option() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        HttpClientSettings.model_validate({"base_url": "https://api.example.test", "verify": False})


def test_ambient_socks_proxy_does_not_break_client_initialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.setenv(name, "socks5://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)

    with ProviderHttpClient(HttpClientSettings(base_url="https://api.example.test/v1")) as client:
        assert client is not None


def test_success_uses_https_and_explicit_connect_read_timeouts() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True})

    with client_for(handler) as client:
        response = client.request("GET", "quotes", params={"symbol": "TEST"})

    assert response.json() == {"ok": True}
    assert len(captured) == 1
    assert captured[0].url.scheme == "https"
    assert captured[0].url.host == "api.example.test"
    timeouts = captured[0].extensions["timeout"]
    assert isinstance(timeouts, dict)
    assert timeouts["connect"] == 1.25
    assert timeouts["read"] == 9.5


def test_transient_server_failure_retries_with_bounded_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503 if attempts < 3 else 200, request=request)

    with client_for(handler, sleeper=sleeps.append) as client:
        response = client.request("GET", "quotes")

    assert response.status_code == 200
    assert attempts == 3
    assert sleeps == [0.25, 0.5]


def test_timeouts_retry_only_to_configured_bound_then_translate_safely() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout(f"timed out with token={CANARY}", request=request)

    with (
        client_for(handler, maximum_attempts=3, sleeper=sleeps.append) as client,
        pytest.raises(ProviderTimeoutError) as captured,
    ):
        client.request("GET", "quotes", headers={"Authorization": f"Bearer {CANARY}"})

    assert attempts == 3
    assert sleeps == [0.25, 0.5]
    assert captured.value.__context__ is None
    assert CANARY not in str(captured.value)


def test_connection_errors_translate_after_bounded_retries() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError(f"url contained api_key={CANARY}", request=request)

    with (
        client_for(handler, maximum_attempts=2) as client,
        pytest.raises(ProviderRequestError) as captured,
    ):
        client.request("GET", "quotes")

    assert attempts == 2
    assert captured.value.retryable is True
    assert captured.value.__context__ is None
    assert CANARY not in str(captured.value)


@pytest.mark.parametrize("status_code", [401, 403])
def test_authentication_errors_are_never_retried_or_reflected(status_code: int) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, text=f"invalid key {CANARY}", request=request)

    with (
        client_for(handler) as client,
        pytest.raises(ProviderAuthenticationError) as captured,
    ):
        client.request("GET", "account")

    assert attempts == 1
    assert captured.value.retryable is False
    assert CANARY not in str(captured.value)


def test_rate_limit_honors_clamped_retry_after_then_returns_typed_error() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": "999"}, request=request)

    with (
        client_for(handler, maximum_attempts=2, sleeper=sleeps.append) as client,
        pytest.raises(ProviderRateLimitError) as captured,
    ):
        client.request("GET", "quota")

    assert attempts == 2
    assert sleeps == [7]
    assert captured.value.retryable is True


def test_invalid_retry_after_uses_exponential_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            429 if attempts == 1 else 200,
            headers={"Retry-After": "tomorrow"},
            request=request,
        )

    with client_for(handler, maximum_attempts=2, sleeper=sleeps.append) as client:
        assert client.request("GET", "quota").status_code == 200

    assert sleeps == [0.25]


@pytest.mark.parametrize("status_code", [302, 400, 404, 501])
def test_nontransient_or_redirect_responses_are_sanitized_without_retry(
    status_code: int,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, text=CANARY, request=request)

    with client_for(handler) as client, pytest.raises(ProviderRequestError) as captured:
        client.request("HEAD", "metadata")

    assert attempts == 1
    assert CANARY not in str(captured.value)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "quotes"),
        ("GET", ""),
        ("GET", "https://evil.example/steal"),
        ("GET", "//evil.example/steal"),
    ],
)
def test_client_rejects_write_methods_and_absolute_urls(method: str, path: str) -> None:
    with (
        client_for(lambda request: httpx.Response(200, request=request)) as client,
        pytest.raises(ValueError),
    ):
        client.request(method, path)


@pytest.mark.parametrize("declare_length", [True, False])
def test_response_size_bound_rejects_declared_or_actual_oversize_content(
    declare_length: bool,
) -> None:
    body = b"x" * 1_025

    def handler(request: httpx.Request) -> httpx.Response:
        headers = {"Content-Length": str(len(body))} if declare_length else {}
        return httpx.Response(200, headers=headers, content=body, request=request)

    client = ProviderHttpClient(
        HttpClientSettings(
            base_url="https://api.example.test/v1",
            maximum_attempts=1,
            maximum_response_bytes=1_024,
        ),
        transport=httpx.MockTransport(handler),
    )
    with client, pytest.raises(ProviderResponseTooLargeError):
        client.request("GET", "bulk")


def test_streamed_response_stops_reading_after_decoded_size_limit() -> None:
    chunks_read = 0

    class CountingStream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            nonlocal chunks_read
            for _ in range(5):
                chunks_read += 1
                yield b"x" * 600

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=CountingStream(), request=request)

    client = ProviderHttpClient(
        HttpClientSettings(
            base_url="https://api.example.test/v1",
            maximum_attempts=1,
            maximum_response_bytes=1_024,
        ),
        transport=httpx.MockTransport(handler),
    )
    with client, pytest.raises(ProviderResponseTooLargeError):
        client.request("GET", "stream")

    assert chunks_read == 2
