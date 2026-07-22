"""Central secret and untrusted-text redaction utilities."""

from __future__ import annotations

import base64
import re
from collections.abc import Mapping, Sequence
from urllib.parse import quote

from stock_screener.domain.credentials import SecretValue
from stock_screener.domain.screening import ScreeningResult
from stock_screener.domain.text import sanitize_untrusted_text

REDACTION_MARKER = "[REDACTED]"
MAX_REDACTED_TEXT_LENGTH = 4000
SENSITIVE_ASSIGNMENT = re.compile(
    r"(?i)\b(api[_-]?key|apikey|token|secret|authorization|cookie|signature)"
    r"(\s*[:=]\s*)([^&\s,;]+)"
)
BEARER_VALUE = re.compile(r"(?i)\bbearer\s+[^\s,;]+")


class SecretRedactor:
    """Stateless redactor; callers supply only active opaque credentials."""

    def redact_text(
        self,
        value: str,
        *,
        credentials: Sequence[SecretValue] = (),
    ) -> str:
        """Mask exact/encoded credentials and credential-shaped assignments."""

        redacted = value
        for credential in credentials:
            secret = credential.reveal()
            encoded_values = {
                secret,
                quote(secret, safe=""),
                base64.b64encode(secret.encode()).decode(),
                base64.urlsafe_b64encode(secret.encode()).decode(),
            }
            for encoded in sorted(encoded_values, key=len, reverse=True):
                if encoded:
                    redacted = redacted.replace(encoded, REDACTION_MARKER)
        redacted = SENSITIVE_ASSIGNMENT.sub(
            lambda match: f"{match.group(1)}{match.group(2)}{REDACTION_MARKER}",
            redacted,
        )
        redacted = BEARER_VALUE.sub(f"Bearer {REDACTION_MARKER}", redacted)
        redacted = sanitize_untrusted_text(redacted)
        return redacted[:MAX_REDACTED_TEXT_LENGTH]

    def redact_value(
        self,
        value: object,
        *,
        credentials: Sequence[SecretValue] = (),
    ) -> object:
        """Recursively sanitize structured event-like values."""

        if isinstance(value, Mapping):
            sanitized: dict[str, object] = {}
            for key, item in value.items():
                normalized_key = str(key)
                if self._is_sensitive_key(normalized_key):
                    sanitized[normalized_key] = REDACTION_MARKER
                else:
                    sanitized[normalized_key] = self.redact_value(
                        item,
                        credentials=credentials,
                    )
            return sanitized
        if isinstance(value, (list, tuple)):
            return tuple(self.redact_value(item, credentials=credentials) for item in value)
        if isinstance(value, SecretValue):
            return REDACTION_MARKER
        if isinstance(value, BaseException):
            return self.redact_text(str(value), credentials=credentials)
        if isinstance(value, str):
            return self.redact_text(value, credentials=credentials)
        return value

    @staticmethod
    def _is_sensitive_key(key: str) -> bool:
        normalized = re.sub(r"[^a-z0-9]", "", key.casefold())
        return any(
            token in normalized
            for token in ("apikey", "token", "secret", "authorization", "cookie", "signature")
        )


class RedactingResultSanitizer:
    """Apply recursive central redaction before result state or persistence."""

    def __init__(self, redactor: SecretRedactor | None = None) -> None:
        self._redactor = redactor or SecretRedactor()

    def sanitize(
        self,
        result: ScreeningResult,
        *,
        credentials: tuple[SecretValue, ...] = (),
    ) -> ScreeningResult:
        sanitized = self._redactor.redact_value(
            result.model_dump(mode="python"),
            credentials=credentials,
        )
        return ScreeningResult.model_validate(sanitized)
