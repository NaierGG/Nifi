# Nifi Architecture

## 1. Architectural style and rules

The application uses a layered hexagonal architecture. Domain and application code depend on ports and canonical models; infrastructure adapters depend inward. CLI, providers, storage, cache, and exporters are replaceable adapters.

Dependency direction:

```text
CLI/rendering adapters ─┐
provider adapters ──────┤
credential/cache/db ────┼─> application use cases ─> domain + ports
export adapters ────────┘
```

Rules:

- Domain code imports no CLI, HTTP, database, credential, or provider SDK module.
- Application code imports domain types and port protocols, never concrete adapters.
- Infrastructure and CLI are composed only in the bootstrap layer.
- No global mutable application state. A single `ApplicationContext` object owns immutable configuration and injected services; a per-session `SessionState` value is replaced after state transitions.
- Provider DTOs are converted immediately to canonical domain models.
- Datetimes are timezone-aware UTC internally. Decimal-valued financial data uses `Decimal`; counts use integers.
- User-facing percentages use percentage points in syntax and rendering but are stored canonically as decimal ratios.

## 2. Supported platform

- Runtime: 64-bit CPython 3.12.x.
- OS: supported editions of Windows 10 and Windows 11.
- Shells: Command Prompt and Windows PowerShell/PowerShell after launching the executable. Slash commands are read by the application and are not shell commands.
- Storage paths: platform-appropriate per-user local application-data directory, resolved without assuming a shell environment variable.
- Encoding: UTF-8 for JSON/CSV; console encoding is detected. CSV defaults to UTF-8 with BOM for Excel compatibility.
- Distribution: standard `pyproject.toml` wheel/editable installation with primary `nifi`, legacy
  compatibility alias `stockscreener`, and `python -m stock_screener` entry paths. The optional
  Windows standalone target is an unsigned PyInstaller one-folder bundle built from
  `packaging/nifi.spec`; PyInstaller is isolated in the `standalone` extra and generated
  `build/`/`dist/` content is never source material.

Nifi is a display/entry-point brand migration, not a storage migration. The Python package,
`PlatformDirs(appname="StockScreener")`, keyring service identifiers, log filenames, databases,
and legacy environment aliases remain stable so an upgrade does not appear to lose consent,
preferences, credentials, presets, history, exports, or cache state. New configuration may use
`NIFI_LOG_LEVEL`; the legacy log-level variable remains a lower-precedence compatibility alias.

## 3. Current package and module structure

```text
src/stock_screener/
  main.py, __main__.py        # process entry, composition call only
  bootstrap.py                # dependency construction; no business rules
  cli/
    shell.py                  # interactive loop, state replacement, cancellation
    readers.py                # prompt_toolkit/basic/deterministic input adapters
    completion.py             # bounded registry/state completion projections
    consent.py                # Terms gate
    guided.py                 # numbered provider/strategy/review/post-run orchestration
  commands/
    parser.py                 # bounded command grammar -> command DTOs
    models.py                 # typed command/action/outcome DTOs
    dispatcher.py             # immutable command registry and handlers
  application/
    context.py                # immutable app/session context models
    ports.py                  # inward provider/credential/terminal protocols
    dashboard.py              # prompt and Home projections
    preferences.py            # validated preference use cases
    screening.py              # prepare and execute run
    filters.py                # manage active filter set
    results.py                # result queries/sort/columns
    providers.py              # provider selection/capability checks
    provider_registry.py      # explicit immutable provider composition
    credentials.py            # keyring-first orchestration and ephemeral fallback
    presets.py                # preset use cases
    history.py                # history use cases
    exports.py                # allow-listed atomic CSV/JSON export
    persistence.py            # preset/history filter projections
  domain/
    preferences.py            # immutable non-secret user preferences
    observations.py           # Observation[T], status, provenance
    stocks.py                 # identity and normalized metric groups
    filters.py                # condition/operator/value specifications
    market_data.py            # statements and price-history snapshots
    persistence.py            # versioned preset/history/cache DTOs
    providers.py              # provider capability/request contracts
    screening.py              # request/result/match snapshots
    strategies.py             # versioned strategy value objects
    warnings.py               # warning model/rules
    errors.py                 # typed domain/application error taxonomy
  rendering/
    terminal.py               # Rich adapter behind TerminalPort
    formatting.py             # canonical metric-aware display formatting
  filters/
    registry.py               # authoritative fields, types, units, ranges, capabilities
    parser.py                 # typed unit normalization and semantic validation
    evaluator.py              # three-state predicate evaluation
  screening/
    engine.py                 # staged acquisition/filter/audit/ranking pipeline
    metrics.py                # canonical record access and immutable merge helpers
  strategies/
    definitions.py            # approved versioned defaults/score/warning behavior
    registry.py               # ID/version -> definition
  scoring/
    engine.py                 # exact-Decimal transforms and contributions
  risk/
    engine.py                 # versioned general warning rules
  indicators/
    calculator.py             # local-indicators-v2 pure calculations
  providers/
    demo.py                   # deterministic synthetic canonical records
    http.py                   # HTTPS-only HTTPX transport foundation
    cache.py                  # normalized-record cache port default
    fmp/                      # FMP-owned DTOs, mapping, and adapter
    massive/                  # Massive-owned DTOs, mapping, and adapter
  security/
    credentials.py            # keyring and ephemeral store adapters
    redaction.py              # recursive secret masking before sinks
    logging.py                # rotating allow-listed JSON-lines diagnostics
    filesystem.py             # best-effort owner permission tightening
  storage/
    configuration.py          # atomic Terms configuration
    exports.py                # fixed-directory atomic export writer
    repositories.py           # SQLite/memory research and cache adapters
  rendering/
    terminal.py               # Rich terminal renderer
  domain/limits.py, text.py   # central resource bounds and safe untrusted text
  utilities/
    clock.py, names.py        # injected time and safe local names
  resources/
    terms.txt
tests/
  fixtures/fmp/               # minimized synthetic provider payloads
  test_*.py                   # unit/contract/integration/CLI/security tests
```

Phase 9 retains the Phase 8 schemas and adds explicit resource bounds, decoded response streaming,
terminal-control sanitization, exclusive export publication, and injected local diagnostics.
Phase 8 added explicit result-query/view services, secret-free preset/history projections,
transactional SQLite repositories, provider-aware cache TTL categories, and atomic CSV/JSON
export adapters. Demo mode injects memory repositories and does not write user data.

## 4. Interactive command architecture

The shell reads a complete line, lexer converts it to tokens without invoking a system shell, parser produces a typed command DTO, and dispatcher invokes exactly one application use case. The use case returns a typed response model that a renderer displays. Parse errors never reach the application layer.

Before each normal command prompt, the shell projects registered command help, strategies,
providers, canonical metrics/operators, preference vocabulary, local preset names, current-result
tickers, and result fields into an immutable bounded `CompletionContext`. The `prompt_toolkit`
adapter consults only this snapshot while typing; it performs no provider/network call and offers
no filesystem completion. The same command metadata drives `/help`, dispatch, typo suggestions,
and top-level completion, while metric/operator completion reads the authoritative metric
registry. Reader initialization is isolated behind `CommandReader` and falls back to the original
basic input adapter.

Interactive history is bounded and process-memory-only. Credential commands are structurally
excluded, and API-key values still enter only through the separate non-echoing `read_secret`
method. Candidates and descriptions are bounded and terminal-control sanitized. Tab/Enter/Escape,
Ctrl+Space, completion navigation, and history navigation are key bindings of the adapter and do
not alter the parser or application state.

The enhanced reader owns three isolated prompt sessions: bounded slash-command history/completion,
non-history menu/confirmation input, and non-history password input. The password session uses
`prompt_toolkit` masking so Windows terminal focus stays within one input stack; it never exposes
the secret value. A runtime failure falls back to standard-library `getpass`, not visible input.

The completion menu is a normal conditional layout row placed before the prompt row, rather than a
cursor-relative float. A dedicated completion control pads every normal and selected row to the
layout width, so the black/white palette and dark-gray selection occupy the full terminal width
above the prompt. Failure anywhere in enhanced-reader construction still selects the basic reader.
`PromptToolkitCommandReader` uses a second, non-history prompt session for menu choices and
confirmations; only complete slash-command input reaches bounded command history.

`/apikey set` is CLI orchestration over public provider descriptors and existing provider/
credential services. It lists only registered descriptors with `requires_api_key=true`, collects a
number through `CommandReader`, and then uses `read_secret`. Provider state is replaced only after
credential storage succeeds; cancel/Ctrl+C retains the prior immutable state. No credential enters
the menu, command arguments, completion snapshot, or renderer.

`SessionState` contains selected provider, selected strategy, active filter expression, last result ID, sort, columns, and transient usage counters. State transitions return a new value. Persistent changes occur through explicit use cases and repositories.

The filter boundary reserves this future expression shape:

```text
FilterExpression := Predicate | AllOf(children) | AnyOf(children) | Not(child)
```

Phase 3 stores an ordered tuple of `FilterCondition` values with `FilterLogic.AND`; it does not construct nested expression nodes. The parser rejects reserved nested/group tokens with `E_FILTER_GROUP_UNSUPPORTED`. A later expression parser can introduce `AllOf`, `AnyOf`, and `Not` models without altering individual predicate evaluation or provider adapters.

## 5. Core domain models

### 5.1 Observation envelope

Every potentially stale value is carried as:

```text
Observation[T]
  value: T | null
  metric_name: MetricId
  source_provider: ProviderId
  as_of: aware UTC datetime | null
  observed_at: aware UTC datetime
  freshness_status: AVAILABLE | MISSING | STALE | ERROR
  missing_reason: MissingDataReason | null
  currency: ISO 4217-style code | null
  source_currency_text: nonstandard provider code | null
  financial_period: FinancialPeriod | null
```

Invariants:

- `AVAILABLE` and `STALE` require a non-null value and `as_of`, and forbid a missing-data reason.
- `MISSING` and `ERROR` require a null value and a canonical missing-data reason; error detail is a sanitized diagnostic reference, not substituted data.
- Staleness is computed using the metric/provider freshness policy at evaluation time and recorded in the run snapshot.
- A literal numeric zero is valid only when supplied as a real value. Missing is never zero.

### 5.2 Other primary models

- `SecurityIdentity`: canonical instrument ID, symbol, exchange, security type, country, name, and classifications.
- `Universe`: stable ID, provider/market scope, membership as-of time.
- `ProviderCapabilities`: versioned metrics, universes, markets, quote freshness/mode, history depth/granularity, batching, quota/rate-limit semantics.
- `FilterCondition`: stable ID, canonical metric, operator, typed operands, data type/unit, null handling, enabled flag, and validation warnings.
- `StrategyDefinition`: stable strategy ID, version, requirements, default filters, score model, warning rules, default display.
- `ScreeningRequest`: immutable request ID/time, provider/capability version, universe, strategy ID/version, ordered AND filters, missing/stale settings, sort, columns, and limit.
- `ScreenRun`: run ID, request snapshot/hash, timestamps, status, capability snapshot, counts, sanitized diagnostics, data watermark.
- `ScreeningResult`: run ID, request snapshot, status, completion time, ordered matches, candidate audits, counts, stage counts, warnings, and sanitized diagnostics.
- `ScreeningMatch`: rank, normalized stock record, score name/version/coverage, filter evaluations,
  failed optional score criteria, top reasons, missing/stale metrics, source timestamps, score
  contributions, and risk warnings.
- `ScoreContribution`: factor ID, source metric(s), weight, normalized factor, points,
  availability, and explanation.
- `RiskWarning`: stable code, rule version, severity (`info|caution|high`), message template, and
  supporting metric IDs.

## 6. Provider port and capability detection

Conceptual provider interface:

```text
MarketDataProvider
  descriptor() -> ProviderDescriptor
  capabilities() -> ProviderCapabilities
  discover_capabilities(SecretValue | null) -> ProviderCapabilities
  security_universe(ProviderUniverseRequest, SecretValue | null) -> ProviderUniversePage
  fetch_records(ProviderFetchRequest, SecretValue | null) -> ProviderFetchResult
  validate_api_key(SecretValue | null) -> CredentialValidation
  usage(SecretValue | null) -> ProviderUsage
  close() -> null
```

Calls are read-only and return canonical observations plus structured diagnostics. The demo
implements the port without network or credentials. Each live adapter owns its authentication,
DTOs, endpoint names, field aliases, pagination/batching, timestamp and fiscal interpretation, and
error translation. FMP uses the documented HTTPS `apikey` header; Massive uses the documented
`Authorization: Bearer` header. No provider name, DTO, or field crosses into application services,
filters, or the engine. `FMP_MAPPING.md` and `MASSIVE_MAPPING.md` are the mapping review records.

At selection and during local filter edits, the provider service uses static implemented capabilities without network I/O. Explicit `/provider capabilities` and `/run` use the securely retrieved credential to discover current account access. Account discovery is cached for five minutes in process, keyed by provider ID plus an opaque credential generation; set/remove/test invalidates it, explicit capability inspection forces refresh, and no credential material enters the cache. `/run` freezes that report once and validates required strategy features and enabled-filter metrics before universe acquisition. History-derived technical fields are compatible when historical-price and technical-input features are available. Hard gaps raise `E_CAPABILITY_METRIC`; independent provider gaps remain partial diagnostics.

Credential validation status is separate from the credential. After an explicit successful or
rejected test, the manager retains only `valid|rejected` plus the opaque current credential
generation in process memory so subsequent provider rendering does not regress to the misleading
`stored-unverified` label. An inconclusive retest clears an older validation label.
Replacement/removal advances the generation and clears this metadata. No validation state or
credential fragment is persisted.

For FMP, `security_universe` is an adapter capability rather than a single-endpoint assumption.
Discovery probes the official `stock-list` route first and, when that route is not included in a
valid account, the official `company-screener` route, then the official `actively-trading-list`
route. Runtime fallback occurs only for an authentication/entitlement rejection. Every HTTP 200
universe probe must first produce at least one valid canonical identity; a symbol-only active-list
response cannot satisfy the required exchange identity and is rejected without inventing a value
or triggering per-symbol enrichment. A successful route supplies a response-bounded
provider-defined universe through the same canonical port and logical cache identity. If no route
can form canonical identities, preflight keeps the capability unavailable and blocks dependent
strategies without fabricating records.

For Massive, the adapter requests the documented active U.S. stock reference catalogue restricted
to common stocks and maps the provider's MIC exchange value without invention. Provider pagination
URLs are host/path validated and reduced to an internal cursor; the canonical port exposes only a
short local page offset. Snapshot batches contain at most 250 requested symbols. A bounded,
process-local ratios catalogue supplies documented 30-day average volume and fundamental ratios
without per-universe-symbol N+1 requests. Annual statements and adjusted daily history are fetched
only for candidates surviving cheaper stages, with bounded concurrency and date ranges.
Credential validation and account capability discovery remain separate: a key can be valid while
snapshot, fundamentals, or history is unavailable under the account. `MASSIVE_MAPPING.md` records
the exact normalization and limitations.

## 7. Screening pipeline

After consent and typed command validation, the Phase 6 pipeline is explicit and stage-reported:

1. Discover and freeze capabilities, then build the eligible security universe.
2. Apply identity filters directly to universe identities.
3. Fetch only required market/liquidity observations and apply those inexpensive filters.
4. Request additional fundamental/history data only for survivors, in batches of at most 250.
5. Apply fundamental filters.
6. Calculate unavailable requested technical/relative-volume inputs locally from bounded,
   split-adjusted history.
7. Apply technical filters.
8. Calculate strategy-specific exact-Decimal scores and coverage.
9. Generate strategy, missing, stale, and coverage warnings.
10. Sort deterministically and return the bounded result plus every candidate's terminal audit.

A failed acquisition is reported as a provider error, `DATA_FAILED` candidate, or `PARTIAL` result
with counts and diagnostics; it is never presented as an ordinary zero-match success. The latest
completed result is immutable in session, and configuration changes clear it. Phase 8 writes a
separate sanitized history record and immutable result snapshot transactionally after each
completed/partial run.

## 8. Missing and stale data policy

- Predicate evaluation with missing/error/invalid or disallowed stale data yields an auditable unavailable/stale outcome.
- `exclude` is the default: an unevaluable enabled filter terminates the candidate as `EXCLUDED_MISSING`.
- `include` lets an unevaluable predicate continue while explicit failures still exclude; final rows are `MATCHED_WITH_MISSING` and warned.
- `show` does not rank an unevaluable candidate and returns it separately as `SHOWN_MISSING` for review, avoiding unnecessary later fetches.
- A strategy may declare a metric optional for scoring, never silently required. Missing optional factors contribute no points and reduce `score_coverage`; remaining weights are not automatically renormalized unless the versioned strategy explicitly declares renormalization.
- Required strategy eligibility metrics that are missing exclude the instrument and are counted.
- Stale data retains its real value but is treated as `unknown` for freshness-required filters. For filters that allow stale data, it can be evaluated and always produces a warning.
- The user cannot compare missing data to a number, and exports preserve null plus status.

## 9. Scoring architecture

Strategies define score factors declaratively: canonical inputs, eligibility, direction, transform, caps/winsorization, weight, missing behavior, and explanation template. The scoring service is strategy-agnostic.

Phase 7 retains the Phase 6 absolute ranges and relative price/SMA spreads; no cohort-relative
factor exists. The six scores have independent names and version `1.0.0`. Scores are deterministic
decimal values from 0 through 100. The result records normalized factor values, weights, weighted
points, factor availability, total score, coverage/confidence, and score version. Missing factor
weights are not renormalized. Exact strategy definitions are in `STRATEGY_DEFINITIONS.md`; local
indicator and general warning contracts are in `ANALYTICS_MODEL.md`.

These scores are transparent deterministic research heuristics, not empirically validated
performance forecasts. Run, result, and detail rendering state this boundary. Any recalibration,
cross-sectional normalization, or factor-basis change requires a new score/strategy version and
golden fixtures rather than an in-place formula edit.

Risk warnings are separate from scores so a high score cannot erase a caution. General rules use
only available canonical values, disclose stale/missing data and relevant provider limitations,
and never state that a security is safe or unsafe. Filters decide eligibility; scores rank
eligible matches.

## 10. Cache and persistence

Phase 8 uses Python's standard-library `sqlite3` driver, parameterized SQL, transactions, and
`PRAGMA user_version` schema version 1. Research data and provider cache use separate database
files and repository ports. Credentials are never in SQLite. This resolves the initial SQLite
driver choice without committing the project to a third-party ORM; future schema versions require
transactional migrations and compatibility tests.

Cache keys include provider ID, provider entitlement/capability fingerprint (not the credential), canonical instrument ID, metric ID, period/granularity, and normalized request dimensions. Entries store the full observation envelope, retrieval time, expiry, and adapter schema version.

Initial configurable TTL-category defaults are:

- current quote: 5 minutes;
- company profile: 7 days;
- security universe, financial statements, ratios, and historical prices: 24 hours each.

Keys include provider, category, normalized cache key, and adapter/fetch-plan schema version.
Values contain normalized canonical models only, with exact Decimal type tagging; no raw payload,
URL, header, account value, or credential is accepted. These are conservative development
defaults, not final provider-license or market-calendar retention policy.

Expired entries are cache misses and remain visible in aggregate status until cleared; they never
silently masquerade as fresh. `/run --refresh` bypasses compatible universe/record/resource reads
for that run and replaces successful entries; it does not delete unrelated cache data.
`/cache clear [category]` deletes only normalized cache entries;
settings, history, presets, result snapshots, exports, and credentials are separate. A corrupt
cache database is closed, moved to a timestamped backup where Windows permits, and rebuilt empty.
Corrupt research storage is preserved and fails closed without automatic replacement. SQLite
writes use transactions; export files use same-directory temp-file, flush/fsync, then exclusive
same-volume publication that cannot replace an existing target, with actionable handling for
Windows locks.

## 11. Rate limits and network resilience

The injected `ProviderHttpClient` uses HTTPX. Base URLs must be clean HTTPS URLs; TLS verification
and hostname validation are always enabled; connect/read/write/pool timeouts are explicit;
redirects are not followed; decoded response bytes are incrementally bounded before
materialization; only read-only `GET`/`HEAD` methods and relative paths are accepted. Ambient HTTP
proxy environment variables are ignored (`trust_env=False`) until an explicit, validated
enterprise-proxy/custom-CA policy exists; this also prevents undeclared SOCKS support from breaking
ordinary startup. FMP uses a two-worker default concurrency limit, bounded quote batches,
request-start pacing, and date-bounded history. Its request planner uses batch quote data without
unconditional profile enrichment and requests per-symbol profiles only when the canonical fetch
plan needs data unavailable from the quote/universe. Massive uses at most 250 symbols per snapshot
batch, a bounded single-process ratios catalogue, and a two-worker limit for candidate-only
statement/history enrichment. Unit tests use `MockTransport`, so normal verification makes no live
request.

- A bounded provider-instance pacing gate coordinates FMP request starts; no unbounded concurrent
  request source exists.
- Provider headers/body quota information updates a `RateLimitState` with limit, remaining, reset time, and source confidence.
- HTTP 429 and provider quota errors are translated to `E_PROVIDER_RATE_LIMIT`; honor a clamped
  `Retry-After`, otherwise use capped deterministic exponential backoff.
- Retry only idempotent reads for transient timeout, connection, 408, 429, and selected 5xx responses. Never retry authentication/authorization or schema errors automatically.
- Bound attempts and per-request timeouts; support cancellation between batches and waits. Each
  screening run also owns a monotonic `RunDeadline`, defaulting to 300 seconds and checked at
  preflight, universe-page, fetch, filtering, technical, and scoring boundaries. Expiry raises a
  typed sanitized cancellation error and leaves the previous immutable session result intact.
- Cache completed batches. A resumed manual run may reuse them; it never duplicates a completed request needlessly.
- `/usage` reports known usage and labels estimates distinctly.

## 12. Error model

Errors are typed and carry: stable code, category, safe user message, retryability, suggested action, correlation ID, and optional sanitized field context.

Categories and examples:

- `INPUT`: parse/type/range/unknown command (`E_COMMAND_PARSE`, `E_FILTER_VALUE`).
- `STATE`: missing provider/strategy/results (`E_PROVIDER_NOT_SELECTED`).
- `CAPABILITY`: unsupported metric/universe/history (`E_CAPABILITY_METRIC`).
- `AUTH`: missing/rejected credential (`E_CREDENTIAL_MISSING`, `E_PROVIDER_AUTH`).
- `PROVIDER`: timeout, rate limit, upstream, malformed response.
- `DATA`: normalization, insufficient coverage, stale-required data.
- `PERSISTENCE`: locked/corrupt/migration/write errors.
- `EXPORT`: invalid path, exists policy, locked/write errors.
- `INTERNAL`: invariant violation; safe message plus correlation ID.
- `CANCELLED`: user cancellation; not logged as an error.

CLI maps error models to concise messages and optional verbose diagnostics. Infrastructure exceptions do not cross adapter boundaries. Exit status is zero for normal `/exit`, declined Terms, and handled interactive errors that return to the prompt; nonzero startup/fatal failures use documented process codes in Phase 1.

## 13. Logging and observability

Logging is implemented as per-user UTF-8 JSON Lines with UTC timestamps, level, event code, opaque correlation ID, component, duration/count fields, and sanitized allow-listed context. The injected sink writes lazily, rotates at 1 MB with five backups, and tightens owner file mode where supported. A central redaction processor runs before the sink. Command text/arguments, raw exception messages, HTTP URLs/headers/bodies, provider payloads, result rows, and credential-store values are structurally excluded. Unexpected failures expose only a correlation ID to the user and record exception type plus bounded frame metadata. Demo mode injects a no-write sink. See `SECURITY_MODEL.md`.

## 14. Extensibility and dependency safety

- New provider: implement provider port, normalization maps, capability contract tests, and error mapping; no engine change.
- New strategy: add definition and registry entry plus tests; no provider or filtering change when using known metrics.
- New metric: extend canonical catalogue, typed normalization and provider maps; unknown providers report it unsupported.
- New exporter/storage: implement the corresponding port.
- Future boolean grammar exposes `AnyOf`/`Not` already in the domain model.

Imports are enforced with architecture tests. Registry construction occurs in bootstrap, avoiding self-registering import side effects and circular dependencies.

## 15. Phase 11A guided interaction architecture

Guided UX is adapter-layer orchestration over existing application services, not a second
screening path. `GuidedFlow` reads only through `CommandReader`, renders only through
`TerminalPort`, discovers providers and strategies from their registries, uses the existing
credential/provider/strategy/screening/result services, and returns immutable replacement state.
Its persistent Home session is a CLI navigation state, not domain or global mutable state. It never
synthesizes slash-command strings.

The setup state machine is `data source -> credential validation/account capabilities -> supported
strategy -> condition review -> run -> result review`. Live credentials are validated before
strategy choice. Strategy availability is derived from the account capability snapshot; no
provider call occurs while a user is typing. Setup choices remain local until a provider/strategy
action is validated, and cancel, Ctrl+C, or failure restores the prior session. A successfully
stored credential is an explicit secure-store side effect and is never copied into session state.
If every strategy is incompatible, the same availability projector keeps each one visible with a
human-readable gap and offers the registered Demo descriptor as an offline recovery. Demo
selection resumes the existing strategy and screening services; it does not synthesize commands or
provider data. The cancellation copy explicitly distinguishes immutable session rollback from the
credential-store side effect.
Guided result browsing calls `ResultService` for immutable page/detail projections and uses compact
TerminalPort methods rather than duplicating sorting or screening behavior.

`UserPreferences` is an immutable domain value separate from immutable `ApplicationSettings`.
`PreferenceService` owns validated name/value/reset behavior through a `PreferenceRepository`
port. Production composition uses a fixed platformdirs `preferences.json`; deterministic demo and
tests inject an in-memory repository. The JSON schema is bounded and allow-listed, atomic writes
use same-directory replacement and best-effort owner permissions, and corrupt/oversized files are
preserved where practical before validated defaults are returned. It stores no provider state,
credential, research, command, or path. Schema version 2 adds only the allow-listed `language`
preference. English is complete/default; Korean is an application-string catalog with
deterministic English fallback.

The shell supplies small validated projections rather than domain state to rendering:

- `PromptView` contains bounded normalized provider/strategy labels and counts;
- `HomeView` contains only non-sensitive session/readiness facts and contextual actions;
- guided menu/review/summary views contain registry-derived public metadata;
- `MetricDisplayFormatter` combines canonical registry labels/units with the display-only
  `number_format` preference.

Display compaction never mutates canonical Decimal/integer observations, filters, scores, history,
or export schemas. Both interaction modes use the same prompt, session, command registry, and
security boundaries. Contextual actions are capped at five and are preference-controlled.

## 16. Nifi 1.4 responsibility boundaries

The command layer now has a compatibility facade in `commands/dispatcher.py`, immutable metadata
in `commands/registry.py`, and command-family handlers under `commands/handlers/`. Help,
completion, and dispatch still consume the same definitions. Shell control is separated into
`session_controller.py`, `prompt_state.py`, `error_policy.py`, `action_handlers.py`, and the
`shell.py` composition facade. None of these modules owns screening rules or provider DTOs.

FMP and Massive retain provider-owned adapter boundaries while exposing focused authentication,
capability, universe, fetch, usage, and concern-specific mapping entry points within each provider
package. Compatibility mapping modules remain the canonical implementation during incremental
decomposition; outward adapter calls use the concern entry points and no provider name leaks
inward.

`SessionMemoizingProvider` is constructed inside each `ScreeningEngine.run`. It stores only
normalized canonical records, statements, and price histories already fetched during that run,
never credentials, URLs, headers, or raw payloads. It satisfies later enrichment only when the
cached canonical value covers the requested metric/resource; otherwise it delegates missing
symbols and merges canonical results. The wrapper is discarded at run completion and does not
replace the TTL-governed provider cache.

`RunDeadline` uses an injected monotonic clock. It is checked at bounded orchestration boundaries,
does not spawn a background timer, and cannot interrupt Python inside a synchronous HTTP call;
HTTPX's shorter connect/read/write/pool timeouts remain the active-call bound. Deadline failure
does not publish a misleading partial history/result snapshot.

## 17. Architectural decision status

- ADR-001: resolved for the MVP in Phase 10 as standard Python wheel/editable installation plus an
  optional unsigned PyInstaller one-folder developer bundle. Release signing, installer/update
  delivery, and reproducible hash-locked artifacts remain follow-up deployment decisions.
- ADR-002: first market-data provider(s) and licensing constraints.
- ADR-003: resolved in Phase 8 as stdlib `sqlite3`, `PRAGMA user_version`, transactional schema
  initialization, and future explicit migration/compatibility tests.
- ADR-004: strategy definition serialization versus Python value objects.
- ADR-005: Phase 8 development cache TTL defaults are recorded above; production licensing,
  cleanup scheduling, retention, and disk quotas remain unresolved.
- ADR-006: custom score configuration scope.
- ADR-007: Nifi 1.4 incremental command/shell/provider module decomposition.
- ADR-008: run-scoped canonical fetch reuse and monotonic total run budget.
