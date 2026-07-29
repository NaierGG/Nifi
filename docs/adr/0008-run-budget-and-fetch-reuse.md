# ADR-0008: Run budget and normalized fetch reuse

- Status: Accepted
- Date: 2026-07-29

## Context

A staged screen can ask for data already present in an earlier stage, and a very large licensed
universe needs a bound beyond individual HTTP timeouts. Neither concern may weaken provider,
credential, or immutable-result boundaries.

## Decision

Each `ScreeningEngine.run` wraps its injected provider in a `SessionMemoizingProvider`. The wrapper
stores only canonical records, statements, and histories already returned during that run. It
delegates incomplete requests, merges canonical results, never stores authentication material or
raw provider data, and is discarded after completion.

Each run also owns an injected-monotonic `RunDeadline`. The default is 300 seconds; `/run --timeout`
accepts 1 through 3,600 seconds. The engine checks it at bounded pipeline boundaries. Expiry raises
the typed safe `E_RUN_DEADLINE` cancellation error, records only a sanitized stage, and does not
replace the current immutable result or write a partial history snapshot.

## Consequences

Compatible duplicate fetches are eliminated inside a run without changing persistent cache TTL or
licensing policy. A synchronous provider call cannot be preempted by the deadline; its shorter
HTTPX timeout remains the active-call bound. Partial provider failures continue to use the existing
partial-result policy, while deadline expiry fails the run atomically.

