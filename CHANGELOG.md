# Changelog

This file summarizes user-visible changes. Strategy, score, persistence, history, cache, and export
versions are called out separately when they change.

## Unreleased — post-1.1 audit hardening

### Changed

- FMP quote-only fetch plans no longer make unconditional per-symbol profile requests.
- Account capability discovery is reused for five minutes per provider/credential generation;
  explicit capability inspection still refreshes it.
- FMP global-universe and 10,000-security truncation limitations appear before ranked output.
- Results at 80 columns use compact cards without silently truncating numeric meaning.
- Ranked score output identifies version `1.0.0` scores as experimental deterministic heuristics.
- Provider HTTP clients ignore ambient proxy variables pending an explicit enterprise proxy and
  custom-CA policy.

### Fixed

- A host `ALL_PROXY=socks...` setting no longer makes Nifi startup depend on an undeclared SOCKS
  transport package.
- Quote-only record enrichment preserves richer identity fields already obtained from the universe.

No application, strategy, score, persistence, cache, history, or export version changed.

## 1.1.0 — 2026-07-23

- Added Guided and Advanced modes, first-run mode selection, `/start`, `/home`, `/settings`,
  dynamic prompts, exit confirmation, centralized display formatting, and contextual next actions.
- Added a bounded registry-derived `prompt_toolkit` command palette and in-memory command history.
- Added registry-derived provider selection before secure hidden `/apikey set` input.

## 1.0.0 — 2026-07-22

- Completed the Windows-friendly read-only MVP: provider adapters, local screening and analytics,
  results/detail views, presets/history, exports/cache, security hardening, packaging, and Phase 10
  acceptance.
