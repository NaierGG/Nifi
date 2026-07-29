# Nifi Product Specification

## 1. Document status

- Phase: 0 — product specification and architecture
- Status: approved product baseline; Nifi 1.4 engineering stabilization is complete
- Product type: interactive, read-only stock screening terminal application
- Primary platforms: Windows 10 and Windows 11, in both Command Prompt and PowerShell
- Supported runtime: CPython 3.12.x, 64-bit
- Current implementation boundary: the provider foundation, staged local screening engine,
  `local-indicators-v2`, six separately named/versioned strategy scores, match explainability,
  `risk-warnings-v1`, responsive result/detail views, SQLite presets/history/cache, and atomic
  CSV/JSON exports, Phase 9 security/reliability controls, standard Python packaging, and an
  optional maintainable PyInstaller one-folder build, and a registry-backed Guided UX layer with
  persisted non-secret preferences, account-aware Demo recovery, canonical three-route FMP
  universe discovery, an account-aware Massive U.S. common-stock adapter, Guided Custom-filter
  editing, English-default localization with Korean fallback coverage, run-scoped normalized
  fetch reuse, and a bounded total run budget. Retention controls, production signing/updates,
  legal approval, and final provider licensing policy remain later work.

## 2. Product objective

The product helps a user discover and investigate publicly traded equities through an interactive terminal. It retrieves market and fundamental data from a user-selected provider, normalizes that data, applies validated filters, ranks matches with a selected strategy, explains each match, surfaces data and investment risks, and exports the result set. It never places, routes, simulates, or recommends a trade.

The application is informational software, not investment advice. Acceptance of the Terms of Use is required before provider selection, credential entry, data retrieval, or access to prior result details. Declining exits without changing credentials, settings, presets, or history.

## 3. Users and primary flow

The MVP serves an individual investor or analyst who may be entirely unfamiliar with slash
commands. Guided mode provides numbered menus; Advanced mode preserves direct command use.

First-run flow:

1. Start the application in CMD or PowerShell.
2. Display the Terms of Use version and require an explicit affirmative or negative response (`Yes`/`Y` or `No`/`N`, case-insensitive).
3. On rejection, exit successfully; on invalid input, explain valid responses and ask again; on acceptance, record only the acceptance boolean, accepted Terms version, and timestamp.
4. Choose Guided or Advanced mode once; the preference persists separately from consent.
5. In Guided mode, enter the persistent numbered Home and start the shared `/start` workflow.
6. Select a registered provider. For live providers, enter a missing API key through non-echoing
   input, validate it, and inspect account capabilities before any strategy can be selected; Demo
   requires neither a key nor network.
7. Choose an account-supported strategy goal, review its existing defaults, then run or finish.
   Custom uses a numbered registry-derived editor so Guided users need not type metric identifiers.
8. Inspect compact result pages and a selected ticker's focused detail, return Home, or enter the
   Advanced command prompt.
9. Advanced users may select strategies with `/scan`, manage filters, and execute `/run`.

Returning users must accept again when the Terms version changes. A stored credential never bypasses consent.

## 4. MVP scope

### 4.1 Strategies

The strategy registry ships with:

- Rapid Movers: ranks recent price acceleration and liquidity while warning about volatility and potentially stale intraday data.
- Volume Breakout: identifies unusual volume relative to a historical baseline, with liquidity and data-coverage warnings.
- Technical Breakout: identifies price breakouts using normalized technical observations such as moving averages and prior highs.
- Undervalued: ranks valuation discounts while considering profitability, leverage, and missing fundamental periods.
- Growth: ranks revenue and earnings growth with quality and valuation context.
- Quality: ranks profitability, return, cash generation, and financial stability.
- Custom Screener: applies user filters and an explicit, deterministic custom score configuration; with no custom score configuration, results use a stable symbol ordering.

All built-in strategy thresholds and score weights are versioned definitions, not hard-coded in orchestration or provider code.

### 4.2 Future strategy extension

The same registry and capability system must support later addition of Dividend, Oversold, Turnaround, Earnings Movers, Small-Cap Momentum, Short-Interest Candidates, Insider Activity, and News/event screening. Adding one must not require modifying the screening engine or CLI parser unless it introduces a new command or filter operator.

### 4.3 Screening dimensions

The filter catalogue covers:

- identity and classification: symbol, exchange, country, sector, industry, market capitalization;
- price and market activity: last price, absolute/percentage change, volume, average volume, relative volume, volatility;
- valuation: P/E, forward P/E, P/B, P/S, EV/EBITDA, free-cash-flow yield;
- profitability and quality: gross/operating/net margin, ROE, ROA, ROIC, free cash flow;
- growth: revenue and EPS growth over named periods;
- financial stability: debt/equity, net debt/EBITDA, current ratio, interest coverage;
- technical: moving averages, RSI, distance from highs, breakout values, and related derived observations.

The exact canonical names and units are in `DATA_DICTIONARY.md`.

## 5. Functional requirements

### 5.1 Interactive shell

- Commands begin with `/` and are parsed consistently in CMD and PowerShell after the program starts.
- Quoted values, escape rules, command arguments, outputs, and errors follow `COMMAND_SPEC.md`.
- `/scan` selects a strategy. `/filter` changes the active filter expression. `/run` creates an immutable run record and result snapshot.
- The MVP combines all enabled filters using logical AND.
- The expression model reserves composite nodes for future nested AND/OR/NOT groups, but the MVP parser rejects group syntax.
- Keyboard interrupt cancels the current operation when safe; at the idle prompt it asks for exit confirmation or returns to the prompt according to settings.
- End-of-file exits cleanly.
- Every run has a bounded total budget (300 seconds by default, overridable from 1 through 3,600
  seconds). Deadline expiry preserves the previous immutable result and reports a sanitized
  cancellation-style error.

### 5.2 Results and explanations

- Each row contains a stable rank, strategy score when applicable, symbol, selected display fields, data timestamp summary, and warning indicator.
- `/detail` shows the inputs and weighted reasons that produced the match, filters passed, missing/stale observations, relevant strategy warnings, and provider/as-of provenance.
- Explanations describe rule and score contributions; they must not use language such as “buy,” “sell,” “should invest,” or imply suitability.
- Risk warnings are deterministic rules based on volatility, liquidity, leverage, valuation, missing/stale data, provider limitations, and strategy context. They are not a risk rating or recommendation.
- Technical, score, and warning behavior is independently versioned. Exact Phase 7 lookbacks,
  formulas, confidence behavior, explanation fields, and warning thresholds are defined in
  `ANALYTICS_MODEL.md`.

### 5.3 Provider selection and capabilities

- A provider adapter maps API-specific payloads to canonical domain observations.
- Capability discovery reports supported markets, universes, metrics, history depth, quote modes, freshness expectations, batching, and rate-limit information.
- Strategy/filter validation occurs against provider capabilities before a run. Unsupported required data is an error; unsupported optional score inputs are handled by the declared missing-data policy and disclosed.
- Provider-specific names and payload objects do not cross the adapter boundary.
- The shipped live choices are Financial Modeling Prep and Massive (formerly Polygon.io). Each
  credential is isolated by provider ID, and every strategy remains gated by observed account
  capabilities rather than provider name or successful key validation alone.

### 5.4 Credentials

- API keys are entered without terminal echo and stored through the OS keyring/Windows Credential Manager credential-store port. If secure storage is unavailable, the only fallback is explicitly labeled ephemeral process memory for that session.
- Keys never appear in configuration, presets, history, exports, cache keys, logs, tracebacks, or command echoes.
- `/apikey` supports setting, replacing, checking status, and deleting credentials. The remove form
  accepts no key or provider argument and deletes only the visibly active provider's credential.

### 5.5 Persistence and export

- Accepted Terms, research presets/history snapshots, and cached normalized data have distinct
  repositories; future user settings remain a separate contracted repository.
- Presets capture strategy, strategy version, filters, sort, columns, universe, and non-secret run settings.
- History captures completed/partial run metadata and an immutable sanitized canonical result
  snapshot, never credentials or raw provider failures.
- CSV and JSON exports use stable, versioned schemas and exclusive atomic publication as defined in `DATA_DICTIONARY.md`.

## 6. Non-functional requirements

- Determinism: the same normalized snapshot, strategy version, filter set, and settings produce the same ordered results.
- Security: follow `SECURITY_MODEL.md`; default logs contain no raw provider payloads or secrets.
- Resilience: retry only safe idempotent reads, respect rate-limit signals, retain partial-provider
  errors without silently treating them as no matches, reuse normalized fetches within one run,
  and make cancellation/deadline expiry safe.
- Performance target: after required data is available locally, filter and rank 10,000 instruments in under 2 seconds on a typical four-core Windows workstation. Network time is reported separately and excluded.
- Accessibility: do not rely on color alone; support `NO_COLOR`; keep a plain-text rendering mode; work with standard Windows terminal widths.
- Observability: structured application events with correlation/run IDs, provider request timing, cache statistics, retry counts, and redacted error context.
- Compatibility: no shell-dependent command evaluation, ANSI capability detection with safe fallback, Unicode with a plain ASCII option, `pathlib` for paths, and atomic persistence tolerant of Windows file locking.

## 7. Explicit exclusions

- Trade execution, brokerage connectivity, order creation, portfolio rebalancing, or automated action.
- Personalized investment advice, suitability assessment, price targets, or guaranteed outcomes.
- Real-time streaming in the MVP; providers may supply delayed or near-real-time snapshots.
- Nested boolean filter groups, user-authored Python expressions, plugins loaded from arbitrary code, multi-user/server operation, and cloud credential synchronization.
- Data redistribution beyond the user's local exports; provider licensing remains the user's responsibility.

## 8. Acceptance criteria for the eventual MVP

- Terms acceptance gates all functional use.
- Every command in `COMMAND_SPEC.md` behaves as specified and has automated success and error tests.
- All seven MVP strategies are discoverable, capability-validated, deterministic, explainable, and versioned.
- Filters cover every screening dimension in section 4.3; missing values are never converted to zero.
- Every staleness-sensitive datum is represented by an observation envelope with value, provider, as-of time, and availability/freshness status.
- A run can export conforming CSV and JSON, persist a preset, and create sanitized history.
- Provider payload names are absent from domain, engine, strategy, and scoring modules.
- No execution path can place a trade.

## 9. Requirement-to-component traceability

| MVP feature | Primary architectural component | Supporting contract |
|---|---|---|
| Terms Yes/No gate | CLI consent flow + settings repository | Security model |
| Provider selection | Provider service + adapter registry | Provider port/capabilities |
| Secure API key | Credential service/store adapter | Credential threat controls |
| Slash commands | CLI lexer/parser + command dispatcher | Command specification |
| Seven strategies | Strategy registry/definitions | Strategy and score contracts |
| Multi-dimensional filters | Filter parser/catalogue + screening engine | Data dictionary |
| AND combination | Domain filter expression root | Future composite extension |
| Ranking | Scoring service | Score normalization/explanations |
| Match reasons/warnings | Explanation and risk-rule services | Result schema |
| CSV/JSON export | Export service/adapters | Versioned export schemas |
| Presets/history | Persistence repositories | Versioned persistence schemas |
| No trades | Product boundary; no brokerage port/module | Security tests |

## 10. Guided UX Core requirements

- A new accepted installation receives one persisted `guided|advanced` choice; existing
  installations without a preference file are informed by the same one-time choice rather than
  silently changing behavior.
- `/start` is registry-driven, supports secure credential entry, reviews human-readable strategy
  defaults, and reuses the existing provider, strategy, screening, result, and credential services.
- Returning Guided users enter a persistent numbered Home instead of an unexplained slash prompt.
  Live provider setup validates the hidden credential and discovers account capabilities before
  showing the capability-aware strategy menu.
- `/home` is read-only and displays only non-sensitive readiness/session facts.
- The prompt shows bounded normalized provider/strategy/filter/result context and falls back safely
  at narrow widths.
- Preferences are immutable values stored separately from Terms and secrets with bounded validated
  JSON, atomic replacement, corruption recovery, and best-effort owner permissions.
- `/settings` changes only interaction mode, page size, exit confirmation, number formatting,
  next-action hints, and `en|ko` language selection. It cannot inspect or modify credentials.
- English is the complete default message catalog. The initial Korean catalog covers high-traffic
  application navigation/help and falls back to English for uncovered strings.
- Guided Custom screening edits flat `AND` filters through numbered registry-derived metric and
  operator choices while reusing the same parser and immutable filter service as Advanced mode.
- Human-friendly formatting is display-only. Canonical filter/scoring/persistence/export values and
  strategy, scoring, risk, indicator, provider-mapping, and history semantics remain unchanged.
- Guided cancellation, interruption, or provider failure preserves the previously valid immutable
  session. Advanced slash commands remain compatible.
- When a valid live-provider credential lacks every compatible screen, Guided mode keeps the
  unsupported strategies visible with human-readable reasons and offers a registry-discovered
  offline Demo recovery. Cancelling restores session state but does not delete an independently
  stored secure credential.
- Guided menus, confirmations, and consent do not enter slash-command history. The autocomplete
  palette is non-floating, appears above the prompt, and fills the full available terminal width.

## 11. Unresolved product decisions

These are intentionally deferred and do not block the architecture:

1. Which provider adapter follows FMP and Massive, and which additional production
   market/exchange universes will ship; selection affects licensing, field availability, quotas,
   and test fixtures.
2. Final Terms of Use and privacy wording, consent version, and whether legal counsel requires periodic re-consent.
3. Default cache/history/result retention durations and maximum disk usage within the policy bounds in the architecture.
4. Production signing, installer/update delivery, and whether a future official release publishes
   the verified Python wheel, a signed standalone bundle, or both. Phase 10 supports standard
   Python installation and an optional unsigned PyInstaller one-folder developer build.
5. Which exchanges' trading calendars and fundamental reporting conventions are authoritative.

Phase 6 decided the former strategy-definition items: `STRATEGY_DEFINITIONS.md` approves built-in version `1.0.0`, and Custom uses filters with stable symbol/instrument ordering and no configurable score.
