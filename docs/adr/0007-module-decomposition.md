# ADR-0007: Incremental module decomposition

- Status: Accepted
- Date: 2026-07-29

## Context

The command dispatcher, interactive shell, and live-provider adapters had accumulated unrelated
responsibilities. Replacing their public surfaces would create avoidable compatibility risk.

## Decision

- Keep `commands/dispatcher.py` as a compatibility facade.
- Own immutable command metadata in `commands/registry.py` and dispatch command families through
  `commands/handlers/`.
- Keep `cli/shell.py` as composition/action orchestration while moving the command loop, prompt
  projection, error policy, and localized help projection into focused CLI modules.
- Keep FMP and Massive implementation details inside each provider package. Expose focused
  authentication, capability, universe, fetch, usage, and mapping-by-concern entry points without
  leaking provider DTOs inward.
- Preserve explicit dependency construction in `bootstrap.py`; do not self-register at import
  time.

## Consequences

Existing imports, command syntax, provider contracts, and tests remain compatible. The remaining
large adapter/mapping implementations can be migrated behind the new entry points in smaller
reviewable changes. The compatibility modules are intentional boundaries, not duplicate business
logic.

