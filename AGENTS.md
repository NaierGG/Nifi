# Repository Instructions

## Project status and scope

This repository contains Phase 0 contracts and implementation through Phase 11A plus the authorized
context-aware command-palette enhancement: the Phase 10 Windows-friendly MVP, Guided/Advanced
modes, bounded persisted preferences, the numbered `/start` workflow, `/home`, `/settings`,
state-aware prompts, centralized metric-aware display formatting, contextual next actions, exit
confirmation, bounded in-memory command history, and registry-derived `prompt_toolkit`
autocomplete, followed by the Nifi 1.4 engineering stabilization described below. Before making
changes, read
`PROJECT_STATE.md`, `SPEC.md`, `ARCHITECTURE.md`, `COMMAND_SPEC.md`, `DATA_DICTIONARY.md`,
`FMP_MAPPING.md`, `MASSIVE_MAPPING.md`, `STRATEGY_DEFINITIONS.md`, `ANALYTICS_MODEL.md`, `SECURITY_MODEL.md`,
`TEST_STRATEGY.md`, `SECURITY_REVIEW.md`, and `RELEASE_CHECKLIST.md`.

Do not begin a new phase without explicit user authorization. Preserve the rule that the product never executes, routes, simulates, or recommends trades.

Phase 2 persists only `accepted`, `terms_version`, and `accepted_at` in the platformdirs per-user configuration directory. Preserve atomic replacement, corrupt-file backup/recovery, version-triggered re-consent, and the rule that rejection creates no false acceptance record.

Phase 3 keeps active filters in immutable session state only. Preserve the single authoritative metric registry, stable monotonic filter IDs, canonical `Decimal`/integer/text/boolean operands, explicit `AND` combination, conservative three-state missing evaluation, and explicit rejection of nested `AND`/`OR`/`NOT` syntax.

Phase 4 composes providers explicitly in bootstrap, keeps provider-specific fields outside canonical models, and performs filter/capability preflight before future scans. Credentials use keyring first and an explicitly labeled ephemeral-memory fallback only; they never enter configuration, command arguments, logs, history, exports, or fixtures. Preserve HTTPS-only injected HTTP transport, mandatory TLS verification/timeouts, bounded read retries, and no authentication retry.

Phase 5 keeps all FMP endpoints, fields, DTOs, authentication construction, and mapping aliases inside `providers/fmp/`. Preserve account capability discovery, date-bounded history, bounded quote batches/concurrency/pacing, normalized-only cache integration, safe provider-side prefilter semantics, independent partial results, and every mapping decision in `FMP_MAPPING.md`. Automated tests use only synthetic sanitized fixtures and never require a real key.

Post-1.1 audit hardening keeps successful quote-only FMP plans free of unconditional profile
requests, maps optional batch-quote average volume before profile fallback, and exposes the
provider-defined global-universe and TTM-timestamp limitations. Preserve the five-minute
process-local capability cache keyed by provider plus opaque credential generation, invalidation
on credential set/remove/test, forced refresh for explicit capability inspection, and the rule
that no credential material enters cache keys or values. Provider HTTP clients ignore ambient
proxy variables until a reviewed enterprise proxy/custom-CA policy exists.

FMP universe capability discovery probes the official `stock-list` route first and the official
`company-screener` route as an account-compatible fallback, then `actively-trading-list` as a
third route. Preserve entitlement-aware fallback, the bounded active/non-ETF/non-fund screener,
canonical identity mapping, one logical normalized cache identity, and explicit unavailability
when no route can form a real canonical identity. The active-list route may be used only when its
response contains a valid exchange; never invent one or launch uncontrolled per-symbol enrichment.

Phase 6 freezes strategy behavior in `STRATEGY_DEFINITIONS.md` and immutable strategy/request versions. Preserve capability preflight before universe acquisition, identity then cheap-market filtering before expensive enrichment, batches of at most 250 symbols, history-derived indicator versioning, candidate audit dispositions, exact-Decimal 0–100 scoring without missing-weight renormalization, deterministic ties, and independent warnings. `exclude` is the default missing policy; `include` ranks warned unknowns; `show` returns them as unranked review rows. Built-in strategy replacement requires confirmation when active filters exist, while Custom retains user filters and remains unscored.

Phase 7 freezes analytics details in `ANALYTICS_MODEL.md`. Preserve adjusted-history validation,
session-count lookbacks without interpolation, Wilder RSI/ATR, explicit zero-denominator and
insufficient-history missingness, named score versions, score coverage as confidence without
renormalization, component explanations, top reasons, consolidated missing/stale provenance, and
`risk-warnings-v1`. Warnings never state safety/suitability and remain independent from scores.

Phase 8 freezes persistence/export schema version 1. Preserve immutable history snapshots and their
historical/not-refreshed label, transactional SQLite research writes, monotonic reallocation of
session filter IDs on preset/history restore, deterministic view sorting with missing values last,
required result columns, fixed per-user export paths, safe names, same-directory exclusive export
publication, CSV formula defense, and normalized-only provider cache entries. Cache categories and
default TTLs are contract data; corruption is preserved and recovered without exposing raw payloads
or credentials. Preserve result sanitization with the active opaque credential before session,
rendering, history, or export sinks. Production and demo dependency composition remain explicit
and separate.

Phase 9 centralizes resource bounds, sanitizes C0/C1 and invisible Unicode formatting characters,
streams decoded HTTP bodies through a hard size limit, publishes exports without overwrite races,
and uses allow-listed rotating JSON-lines diagnostics. Preserve correlation IDs, generic
user-facing internal errors, exception-type/frame-only diagnostics, central secret redaction,
best-effort owner permissions, and the no-command-text/no-provider-body logging boundary.

Phase 10 freezes application version `1.0.0`, the `stockscreener` and
`python -m stock_screener` entry paths, standard wheel/editable packaging, and the optional
PyInstaller one-folder build recipe. Preserve packaged Terms data, keep PyInstaller optional,
disable UPX, never commit generated build/binary artifacts, and do not describe the unsigned
standalone bundle as a signed or supported production release.

Phase 11A advances only the application/package release to `1.1.0`; strategy and score definitions
remain at their frozen `1.0.0` versions. Preserve immutable `UserPreferences` as a model separate
from `ApplicationSettings`, fixed-path bounded `preferences.json` persistence, atomic
replacement/corruption backup, in-memory demo/test repositories, and the prohibition on credentials
or research state in preferences. Guided flows must continue to use `CommandReader`, `TerminalPort`,
and existing services directly; never duplicate screening logic or synthesize executable command
strings. Preserve rollback on cancel/Ctrl+C/failure, validated compact prompt projections,
display-only number formatting, at-most-five contextual actions, full-word exit confirmation, and
Advanced command compatibility.

The command-palette enhancement keeps `prompt_toolkit` behind `CommandReader`, refreshes a bounded
local completion snapshot before each command prompt, and falls back to the basic reader when
initialization fails. Preserve registry-derived command/strategy/provider/metric/setting/preset/
result suggestions, no network activity while typing, terminal sanitization, candidate/history
bounds, memory-only history, and structural exclusion of `/apikey` commands from history.
Preserve the non-floating full-width palette row above the prompt, its explicit black/white
high-contrast style, and basic-reader fallback. `/apikey set` must keep its registry-derived
numbered provider choice, cancellation rollback, and separate hidden secret input; provider state
changes only after successful credential storage.

The Guided UX remediation keeps returning Guided users inside a persistent numbered Home until
they choose Advanced mode or exit. Preserve the staged `/start` order: provider, hidden live-key
entry and validation, account capability discovery, compatible strategy, condition review, then
run. Unsupported strategies remain visible but disabled with a safe reason. Guided result
browsing must reuse immutable `ResultService` projections and compact renderer methods. Menu,
consent, and confirmation input uses the separate non-history reader path. Keep the command palette
as a non-floating full-terminal-width row above the prompt; normal and selected row backgrounds
must both span the available width.

The 1.2 productization update makes `Nifi` the display brand and `nifi` the primary console
command while retaining `stockscreener`, `python -m stock_screener`, the Python package name,
`PlatformDirs(appname="StockScreener")`, keyring service IDs, log filenames, and legacy environment
aliases for compatibility. Terms version `2026-07-28` requires normal version-aware re-consent
without changing the consent schema. Preserve Guided all-strategies-disabled recovery: explain
that a validated credential can still lack data entitlements, keep unsupported strategies visible,
offer the registered Demo provider without hard-coding its ID, and distinguish session rollback
from independently stored secure credentials.

The 1.3 multi-provider update explicitly composes Massive (formerly Polygon.io) beside Demo and
FMP. Preserve provider-specific key isolation, documented Bearer-header authentication, host/path
validation for Massive pagination URLs, the bounded active U.S. common-stock universe, snapshot
batches of at most 250 symbols, process-local bounded ratios-catalog reuse, candidate-only bounded
statement/history enrichment, and exact mappings in `MASSIVE_MAPPING.md`. A successful credential
check never implies snapshot/fundamental/history entitlement; account discovery must continue to
gate strategies. In Guided all-strategies-disabled recovery, Demo and data-source-change actions
remain above the disabled strategy list so they are visible without scrolling.

The 1.4 engineering stabilization keeps CPython 3.12.x as the explicit supported runtime and
preserves all legacy entry points. Guided Custom editing must remain registry-derived and reuse
the existing parser/immutable filter service. Preference schema 2 adds only `language`; English is
the complete default and Korean messages fall back to English. Preserve run-scoped canonical
fetch reuse without credential/raw-payload storage and the monotonic 1..3600-second run budget,
whose expiry leaves the previous immutable result intact. Command/shell/provider decomposition
must retain compatibility facades, explicit bootstrap composition, and inward dependencies.
Generated audit/build artifacts remain untracked. Releases remain unsigned and the public-license
decision remains explicitly pending in `LICENSE_PENDING.md`.

## Architectural guardrails

- Target 64-bit CPython 3.12.x and Windows 10/11, with interactive use from both CMD and PowerShell.
- Maintain inward dependencies: adapters/CLI -> application -> domain/ports. Domain must not import infrastructure, CLI, HTTP, database, OS credential, or provider SDK code.
- Compose dependencies in bootstrap. Do not use global mutable application state, import-time self-registration, or hidden service locators.
- Keep CLI/rendering, orchestration, domain, filter parsing/validation, engine, strategies, scoring, provider adapters, credentials, cache/persistence, and exports separate.
- Provider-specific DTOs and field names must remain inside their adapter package. Translate to canonical `MetricId` and `Observation` values at the boundary.
- Model missing/error data as null with explicit status, never numeric zero. Potentially stale data must carry provider, as-of timestamp, observed-at timestamp, and availability/freshness status.
- Internally use timezone-aware UTC datetimes, `Decimal` for financial/ratio arithmetic, integer counts, ISO currency/MIC identifiers, and canonical ratio units from `DATA_DICTIONARY.md`.
- MVP filters combine with AND. Keep `AllOf`/`AnyOf`/`Not` extension nodes, but do not expose nested boolean groups until authorized.
- Filters decide eligibility, scoring ranks eligible instruments, and warnings are independent. Keep all definitions deterministic and versioned.
- Ports are protocols owned by the inward layer; infrastructure exceptions and DTOs must not cross them.

## Security requirements

- Never accept an API key on a command line, in process arguments, settings, environment configuration by default, preset, or file.
- Use the credential-store port and OS keyring/Windows Credential Manager in production. If unavailable, allow only explicitly labeled ephemeral session memory; never add plaintext fallback storage.
- Never print, log, export, persist, hash for display, or include any part of a key in an error. Run central redaction before all sinks and use allow-listed event fields.
- Do not log raw HTTP bodies, authorization headers, signed/full URLs, provider payloads, or secret input.
- HTTPS verification is mandatory; do not add an insecure disable switch.
- Treat terminal/provider strings as untrusted. Use parameterized SQL, safe rendering, bounded parsing, JSON NaN rejection, CSV formula defense, and validated atomic paths.
- Do not add brokerage libraries, trading endpoints, order models, or trade commands.

## Command and schema compatibility

- `COMMAND_SPEC.md` is the command contract. A command change must update its help, parser DTO, use case, renderer, documented errors, and CLI tests in the same change.
- `DATA_DICTIONARY.md` is the canonical field/unit/schema contract. Do not reuse provider field names as canonical IDs.
- Persistence and export formats are versioned. Breaking changes require migrations/readers and updated golden fixtures.
- Presets/history/settings/export serializers must be explicit allow-list projections, never generic object dumps.
- Preserve immutable run snapshots and deterministic tie-breaking.
- Keep presets, history, exports, and caches in explicit allow-listed schemas. Provider cache keys
  contain provider/schema/resource/fetch-plan identity and never credentials.

## Implementation and testing expectations for later phases

- Keep changes scoped to the authorized phase. Do not scaffold unused future modules merely because they appear in the target tree.
- Prefer small typed value objects and pure domain functions. Inject clocks, UUID/random sources, transports, credential stores, repositories, and calendars.
- Validate commands before network calls. Use bounded idempotent retries, provider rate-limit signals, cancellation points, transactions, and exclusive atomic export publication.
- Add tests at the boundary changed: unit, provider contract, integration, CLI, schema, Windows, or security as specified in `TEST_STRATEGY.md`.
- Every provider adapter must pass the common contract suite. Live API tests are opt-in and may not contain committed keys or licensed payloads.
- Use synthetic/minimized fixtures and deterministic clocks/Decimal contexts. Never convert missing data to a default observation in fixtures.
- Before declaring work complete, run relevant tests, inspect changed files, review for contradictions with Phase 0 documents, and update `PROJECT_STATE.md` accurately.

## Documentation decisions

When an unresolved item in `PROJECT_STATE.md` is decided, record it in an ADR or the relevant contract document, remove it from the unresolved list, and note the decision/current phase in `PROJECT_STATE.md`. Do not silently choose provider, legal copy, strategy weights, distribution, retention, or credential-failure behavior.

If implementation discovers a conflict among documents, stop the conflicting change, document the conflict, and ask for a product/architecture decision. Security and “never trade” constraints take precedence over convenience.
