"""First-run Terms acceptance flow."""

from __future__ import annotations

from stock_screener.application.consent import ConsentService
from stock_screener.application.ports import TerminalPort
from stock_screener.cli.readers import CommandReader
from stock_screener.domain.errors import ApplicationError
from stock_screener.domain.terms import ConfigurationRecovery

CONSENT_PROMPT = "Do you agree to the Terms of Use? [Yes/No]: "


def parse_consent_response(response: str) -> bool | None:
    """Normalize an accepted, rejected, or invalid response."""

    normalized = response.strip().casefold()
    if normalized in {"yes", "y"}:
        return True
    if normalized in {"no", "n"}:
        return False
    return None


class ConsentFlow:
    """Coordinate version checks, prompting, and safe persistence."""

    def __init__(self, service: ConsentService, terminal: TerminalPort) -> None:
        self._service = service
        self._terminal = terminal

    def ensure_accepted(self, reader: CommandReader) -> bool:
        """Return true only when current Terms acceptance exists or is saved."""

        try:
            loaded = self._service.load()
        except ApplicationError as error:
            self._terminal.show_error(error)
            loaded = None

        if loaded is not None:
            if loaded.recovery is ConfigurationRecovery.CORRUPT_BACKED_UP:
                self._terminal.show_configuration_recovery(backup_created=True)
            elif loaded.recovery is ConfigurationRecovery.CORRUPT_PRESERVED:
                self._terminal.show_configuration_recovery(backup_created=False)
            if self._service.is_current(loaded):
                return True

        self._terminal.show_disclaimer(self._service.terms)
        while True:
            try:
                response = reader.read_command(CONSENT_PROMPT)
            except (EOFError, KeyboardInterrupt):
                self._terminal.show_consent_required()
                return False

            accepted = parse_consent_response(response)
            if accepted is None:
                self._terminal.show_consent_invalid()
                continue
            if not accepted:
                self._terminal.show_consent_required()
                return False
            try:
                self._service.accept()
            except ApplicationError as error:
                self._terminal.show_error(error)
                self._terminal.show_consent_required()
                return False
            self._terminal.show_consent_accepted(self._service.terms.version)
            return True
