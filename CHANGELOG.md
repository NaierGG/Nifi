# Changelog

This file summarizes user-visible changes. Strategy, score, persistence, history, cache, and export
versions are called out separately when they change.

## 1.3.0 - 2026-07-28

### Added

- Added Massive (formerly Polygon.io) as a second account-aware live provider with secure Bearer
  authentication, an active U.S. common-stock universe, bounded snapshot batches, documented
  ratios and annual statements, and adjusted daily history.
- Added `MASSIVE_MAPPING.md` and a synthetic offline contract suite covering account entitlements,
  normalization, pagination, caching, partial failures, malformed data, and secret boundaries.

### Fixed

- Guided recovery actions now appear before a long disabled-strategy list when a live account has
  no compatible screen, so Demo and data-source change are visible without scrolling.
- A successful `/apikey test` is now reflected as `Credential state: valid` for the current
  credential generation instead of immediately reverting to the misleading
  `stored-unverified` display. An inconclusive retest clears stale assurance. Validation metadata
  is process-local and contains no key material.

Strategy, score, indicator, warning, Terms, consent, preference, preset, history, cache, and export
schema versions remain unchanged.

## 1.2.0 — 2026-07-28

### Changed

- FMP quote-only fetch plans no longer make unconditional per-symbol profile requests.
- Account capability discovery is reused for five minutes per provider/credential generation;
  explicit capability inspection still refreshes it.
- FMP global-universe and 10,000-security truncation limitations appear before ranked output.
- Results at 80 columns use compact cards without silently truncating numeric meaning.
- Ranked score output identifies version `1.0.0` scores as experimental deterministic heuristics.
- Provider HTTP clients ignore ambient proxy variables pending an explicit enterprise proxy and
  custom-CA policy.
- Nifi is now the primary display brand and installed `nifi` command; `stockscreener` remains a
  compatibility alias.
- The optional Windows developer bundle now builds as `nifi.exe`.
- The packaged Terms heading is branded for Nifi and advances to version `2026-07-28`, requiring
  version-aware re-consent without changing the consent schema.
- FMP universe discovery now has a third documented `actively-trading-list` fallback, accepted only
  when its response can form real canonical identities without invented exchange data.
- Guided setup now offers a numbered offline Demo recovery when a valid live key has no compatible
  universe or strategy, and explains secure-key persistence separately from session rollback.

### Fixed

- A host `ALL_PROXY=socks...` setting no longer makes Nifi startup depend on an undeclared SOCKS
  transport package.
- Quote-only record enrichment preserves richer identity fields already obtained from the universe.
- Strategy menus use the same default-filter metric compatibility rules as screening preflight,
  avoiding selections that would fail only after setup.
- Guided status and detail punctuation is strict-CP949 safe for legacy Korean Windows consoles.

The application version advances to `1.2.0`. Strategy, score, persistence, cache, history, and
export versions remain unchanged.

## 1.1.0 — 2026-07-23

- Added Guided and Advanced modes, first-run mode selection, `/start`, `/home`, `/settings`,
  dynamic prompts, exit confirmation, centralized display formatting, and contextual next actions.
- Added a bounded registry-derived `prompt_toolkit` command palette and in-memory command history.
- Added registry-derived provider selection before secure hidden `/apikey set` input.

## 1.0.0 — 2026-07-22

- Completed the Windows-friendly read-only MVP: provider adapters, local screening and analytics,
  results/detail views, presets/history, exports/cache, security hardening, packaging, and Phase 10
  acceptance.
