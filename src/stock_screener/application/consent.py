"""Terms acceptance orchestration independent of terminal and storage adapters."""

from __future__ import annotations

from dataclasses import dataclass

from stock_screener.application.ports import ConsentStore
from stock_screener.domain.terms import ConsentLoadResult, ConsentRecord, TermsDocument
from stock_screener.utilities.clock import Clock


@dataclass(frozen=True, slots=True)
class ConsentService:
    """Load and record consent for one immutable Terms document."""

    terms: TermsDocument
    store: ConsentStore
    clock: Clock

    def load(self) -> ConsentLoadResult:
        """Load the current local consent state."""

        return self.store.load()

    def is_current(self, result: ConsentLoadResult) -> bool:
        """Return whether the loaded record accepts the current Terms version."""

        return result.record is not None and result.record.is_current_for(self.terms)

    def accept(self) -> ConsentRecord:
        """Create and atomically persist a minimal current acceptance record."""

        record = ConsentRecord(
            accepted=True,
            terms_version=self.terms.version,
            accepted_at=self.clock.now(),
        )
        self.store.save(record)
        return record
