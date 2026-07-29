# Nifi Test Strategy

## 1. Purpose and quality gates

Testing proves deterministic screening behavior, canonical provider isolation, secret safety, persistence compatibility, command completeness, and Windows terminal operation. Tests are organized by architectural boundary and favor pure fixtures over live paid APIs.

Release gates for the eventual MVP:

- all unit, contract, integration, CLI, security, schema, and architecture suites pass on CPython 3.12.x;
- Windows 10/11-representative CI passes in PowerShell and Command Prompt launch scenarios;
- every slash command has success and documented error coverage;
- all seven MVP strategies pass golden eligibility/ranking/explanation fixtures;
- no canary credential appears in any captured output/artifact;
- provider adapter contract tests pass for every shipped provider;
- export and persistence schema compatibility tests pass;
- no known critical/high dependency vulnerability without documented risk acceptance;
- manual Terms/terminal/accessibility smoke checklist passes for packaged artifact.

Coverage percentage is a diagnostic, not the sole gate. The repository enforces at least 90% branch-aware aggregate coverage; security, domain invariants, scoring, filtering, credential orchestration, and redaction still require exhaustive branch-focused tests regardless of the aggregate.

## 2. Test boundaries

### 2.1 Unit tests

Pure, fast tests with no network, real clock, OS credential store, or production database:

- lexer/parser tokenization, quoting, case rules, suffix/unit/date parsing, and every grammar rejection;
- metric catalogue typing and normalization, including ratios, currency, negative/zero denominators, NaN/Infinity rejection;
- `Observation` invariants and freshness transitions using an injected clock/calendar;
- predicate validation and three-state evaluation;
- flat-AND conservative missing-data behavior and rejection of MVP boolean groups; future expression nodes require their own contract suite when authorized;
- fetch-plan calculation from filters/strategy/warnings/columns;
- scoring transforms, coverage, non-renormalization/default policy, exact Decimal behavior, ties, cohort invariance;
- deterministic ranking and final tie-breakers;
- strategy requirement/default/score/warning definitions;
- match reason and risk-warning rules;
- typed error mapping and safe-message construction;
- session-state immutability and transition rules;
- preset/history/export schema serializers and migrations;
- cache-key construction with proof that credential material is absent.

### 2.2 Provider contract tests

The same black-box suite runs against every adapter using recorded/synthetic responses:

- descriptor and static/dynamic capabilities are canonical and stable;
- credentials are placed only in approved transport locations;
- pagination, batching, timeouts, cancellation, and retry/rate-limit translation;
- every mapped provider field becomes the correct canonical metric/type/unit/currency/as-of/status;
- missing/null/error/provider sentinel values never become zero;
- delayed, stale, estimated, restated, and ambiguous data flags;
- split-adjusted history consistency and fiscal-period mapping;
- malformed/extra/unexpected fields fail safely or are ignored by explicit policy;
- no provider DTO/type/field name escapes the adapter return boundary;
- sanitized exceptions contain no headers, URLs with secrets, payload dumps, or key fragments.

Recorded fixtures must be license-permitted, minimized, synthetic where possible, secret-scrubbed, and versioned with an adapter schema. Live smoke tests are opt-in, excluded from normal CI, use low-privilege read-only test keys, and must not assert volatile values.

### 2.3 Integration tests

Use fake providers, fake credential stores, real temporary SQLite databases, and real exporters:

- full pipeline from request through capability plan, cache, filtering, scoring, explanations, history, results, and export;
- cache hit/miss/expiry/stale/offline paths and adapter schema invalidation;
- partial batches, coverage threshold, rate limit then retry, cancellation, and resume via cache;
- database migrations, transactions, lock handling, corruption detection, and separate retention boundaries;
- preset save/load/merge with provider capability mismatch;
- history rerun reproducibility and version/capability drift;
- atomic export, existing-file policy, locked destination, Unicode/reserved Windows path cases;
- Terms gate prevents provider/credential/persistence use before acceptance.

### 2.4 CLI acceptance tests

Drive the interactive shell through a terminal abstraction with golden semantic output (not fragile spacing only):

- first-run Terms `Yes`/`Y`, `No`/`N`, mixed case, invalid-response retry, changed Terms version, corrupt configuration recovery, and EOF;
- every command listed in `COMMAND_SPEC.md`: minimal success, full option form, parse error, missing state, semantic error, and documented output fields;
- confirmations preserve state on `No`; `--yes` behavior only where specified;
- `/apikey` input is not echoed/captured and inline keys are rejected;
- command/state sequences: provider -> scan -> filters -> run -> results -> detail -> sort/columns -> save/history;
- stale/outdated result labeling after provider/strategy/filter changes;
- Ctrl+C during input, provider fetch/backoff, evaluation, and export-safe boundary; EOF and `/exit` cleanup;
- widths 40/80/120+, color/no-color, Unicode/ASCII fallback, redirected output where supported;
- commands work identically after launch from CMD, Windows PowerShell, and PowerShell.

### 2.5 Security tests

- canary secret exfiltration matrix across terminal output, structured/file logs, exceptions, history, cache, presets, exports, diagnostics, URLs, and nested provider errors;
- credential-store adapter target isolation, set/replace/delete/status, failure-without-plaintext-fallback;
- TLS verification configuration and rejection of non-HTTPS/unexpected redirect hosts;
- SQL injection strings in symbols, preset names, descriptions, filters, and provider text;
- terminal escape/control-sequence and format-string injection;
- CSV formula injection for `=`, `+`, `-`, `@`, tabs/control text, and quoted Unicode;
- path traversal, UNC/network-path warning behavior, reserved device names, symlink/reparse-point considerations, lock races, and overwrite confirmations;
- oversized command/payload/list/deep object limits and decompression/response bounds;
- architecture scan asserting no brokerage/order/trading dependency, command, endpoint, or domain model;
- dependency and packaged-artifact scanning, software bill of materials, and signed-build checks once packaging is chosen.

### 2.6 Performance and reliability tests

- benchmark pure filter+score+rank for 10,000 synthetic instruments against the 2-second target on a documented Windows reference runner;
- memory bounds for large universes and observation sets;
- provider batch/concurrency pacing under a deterministic fake clock;
- soak repeated runs for connection/database/resource leaks;
- property tests for arbitrary valid Decimal observations, filter ranges, sorting total order, serialization round trips, and score bounds;
- fault injection at every pipeline stage and before/after database/export commits.

## 3. Strategy golden fixtures

Each MVP strategy owns a compact human-reviewable fixture containing clear match, non-match, boundary, missing-required, missing-optional, stale, tied-score, and risk-warning instruments. Expected artifacts include:

- required and optional metric plan;
- filter pass/fail/unknown per instrument;
- exact factor transformations and contributions;
- score and coverage;
- stable final order;
- match reason and warning codes;
- provenance/as-of status in detail/export.

Property/metamorphic checks supplement goldens: raising a positive factor cannot lower an otherwise independent score; worsening a negative factor cannot improve it; filtering out an unrelated candidate must affect cohort-relative scores only when the strategy explicitly uses cohort normalization; input order never changes final order.

`STRATEGY_DEFINITIONS.md` approves version `1.0.0` thresholds, transforms, weights, coverage targets, and warnings. Phase 6 demo goldens are therefore release-blocking and cover every strategy, negative earnings, all missing-data modes, stable ordering, provider mismatch, partial results, and frozen strategy versions.

Phase 7 adds numerical goldens for every `local-indicators-v2` calculation and edge cases for
insufficient history, constant prices, zero volume/price denominators, missing calendar sessions,
unadjusted history, extreme score inputs, stale score inputs, and missing score components. Every
built-in score name/version, component weight/value/points, 0-through-100 bound, and reduced
coverage behavior is tested. `risk-warnings-v1` has direct threshold, stale, missing, earnings,
leverage, volatility, liquidity, size, and capability-limitation coverage. Screening integration
tests assert top reasons, failed optional criteria, missing/stale lists, and source timestamps.

Phase 8 adds deterministic tests for result pagination and boundaries, missing-last multi-key sorting,
required/default/custom columns, 40-column card rendering, detail section selection and provenance,
preset name/traversal validation and exact round trips, history snapshot labeling/rerun identity,
CSV/JSON schemas and formula defense, same-directory atomic export failure, SQLite transactions,
cache category expiry/clear/corruption recovery, and normalized FMP resource reuse across adapter
instances. Persistence/export assertions use only allow-listed models and check that key-shaped fields
and raw provider payloads are structurally absent. A result-level plaintext credential canary is
redacted before both history persistence and JSON export.

Phase 9 adds adversarial tests for command token/filter limits, oversized consent recovery,
incremental decoded-response cutoff, zero-stock universes, Ctrl+C during acquisition and export,
exclusive no-overwrite publication, C0/C1/bidirectional terminal injection, leading-whitespace CSV
formula triggers, rotating allow-listed logs, correlation IDs, and separation of generic user
errors from exception-type/frame diagnostics. Release verification additionally runs Bandit,
detect-secrets, and pip-audit locally; scanner false positives require narrow reviewed annotations.

Phase 10 adds a consolidated acceptance suite for first-launch rejection, versioned consent
persistence, the Rapid Movers demo workflow, the specified Custom/value filter workflow, preset/
CSV/history persistence, malformed commands/fields/operators/units/filenames, and mocked
authentication/timeout/rate-limit failures. Release verification builds and inspects a wheel,
installs it in an isolated Python 3.12 virtual environment, exercises both entry paths from
PowerShell and CMD, and builds/smokes the optional PyInstaller one-folder bundle. Generated build
artifacts are removed after verification and are never committed.

## 4. Command coverage checklist

The CLI suite has named scenarios for:

| Command family | Required special cases beyond common matrix |
|---|---|
| `/help` | registered-command list, detailed command help, case normalization, suggestion for unknown topic; strategy/metric topics when implemented |
| `/terms`, `/status` | current packaged version/body, accepted state, secret/path absence, unexpected arguments |
| `/scan` | retained/incompatible filters, defaults confirmation, provider unsupported |
| `/filter add/edit/remove/reset`, `/filters` | unit echo, atomic edit, stable monotonic IDs, null handling, AND label, group rejection, malformed/hostile input |
| `/fields` | all/category/detail views, aliases, complete metadata, typo corrections, unexpected arguments |
| `/run` | validation-before-network, cache, partial, rate limit, cancel, prior-result preservation |
| `/results`, `/next`, `/previous`, `/detail` | pagination bounds, narrow rendering, historical/partial labels, section selection, full observation provenance |
| `/sort`, `/columns` | deterministic ties, required columns, reset |
| `/preset`, `/save` | case-insensitive replace/load/delete, safe names, schema, atomic export, secret absence |
| `/history` | list/show/results/delete, snapshot label, rerun identity/version/capability drift |
| `/provider`, `/apikey`, `/usage` | registry/selection, filter capability gaps, non-echo and inline-key rejection, keyring/ephemeral mode, replacement/removal/test, auth/rate-limit/unavailable usage |
| `/cache`, `/settings` | cache category deletion/expiry/corruption; settings confirmation and typed/readonly values when implemented |
| `/clear`, `/exit` | no state deletion, dirty/running state, cleanup |

No command is considered implemented until its syntax, success output, state transition, all documented stable errors, help text, and security expectations are tested.

## 5. Schema and compatibility testing

- JSON Schema or equivalent validators cover export, preset, history, consent, and observation envelopes.
- Golden v1 documents round-trip without semantic loss and reject unknown breaking structures according to reader policy.
- Migration tests begin from every supported stored schema version and are transactional/restartable.
- CSV tests assert fixed core column order, selected value/source/as-of/status column groups, CRLF, UTF-8 BOM, invariant decimals, RFC 4180 quoting, null/status representation, and formula defense.
- JSON tests assert decimal strings, UTC `Z`, null/status, deterministic ordering where promised, and rejection of NaN/Infinity.

## 6. Windows compatibility matrix

Required CI/reference coverage:

- CPython 3.12.x 64-bit on Windows Server runner representative of Windows 10/11 APIs;
- launch/smoke scripts from `cmd.exe`, Windows PowerShell 5.1 where supported by packaging, and current PowerShell 7;
- Windows Terminal/conhost behavior through the terminal abstraction and manual smoke;
- paths with spaces, non-ASCII characters (including Korean), long paths within supported policy, drive roots, relative paths, existing and locked files;
- console code pages with UTF-8 and non-UTF-8 fallback; `NO_COLOR` and redirected streams;
- Windows Credential Manager/keyring integration in a dedicated, isolated user/CI context, with injected mock-keyring and ephemeral-store tests remaining the default.

Tests must not assume POSIX signals, permissions, separators, home paths, atomic rename semantics, or ANSI availability.

## 7. Test data, clocks, and determinism

- All ordinary tests use injected clocks, deterministic UUIDs/random sources where applicable,
  fixed market calendars, and fixed capability snapshots.
- Synthetic instruments are clearly fictional. Provider fixtures remove personal/account/secret data.
- Decimal contexts, sort locale, timezone, and encoding are explicit.
- Network is denied in unit/contract/integration suites except opt-in live smoke.
- Phase 5 FMP and HTTP tests use HTTPX `MockTransport` plus minimized sanitized synthetic fixtures to assert endpoint mapping, percentage/ratio normalization, timestamps/fiscal periods/currencies, pagination, safe prefilters, batching fallback, cache reuse, partial results, subscription gaps, timeouts, retry/response-size bounds, authentication non-retry, rate-limit translation, redirects, and secret redaction without live network access. Request-budget regressions assert that a successful quote-only batch does not perform profile N+1 calls, capability discovery honors its credential-generation/TTL cache, and hostile ambient SOCKS proxy variables cannot break client construction.
- FMP account-capability regressions deny `stock-list` while allowing `company-screener`, then deny
  both routes while allowing `actively-trading-list`. They verify canonical route selection and
  runtime reuse, plus empty/symbol-only active-list rejection so no exchange is fabricated.
- A manual FMP integration smoke is opt-in only: select `fmp`, enter the key through `/apikey set`, then run `/provider probe <symbol>`. It is excluded from the automated suite and must never record a credential or licensed response.
- Massive contract tests use only synthetic documented response shapes. They verify Bearer-header
  authentication with no query-string key, account/subscription capability separation, safe
  reference pagination, the active U.S. common-stock universe, snapshot batching, ratios-catalog
  reuse, exact percentage/ratio/currency mapping, negative-P/E missingness, annual
  statement/growth mapping, adjusted daily history, normalized cache reuse, partial diagnostics,
  malformed/non-finite rejection, and hostile next-URL rejection. A manual Massive smoke is
  opt-in: select `massive`, use hidden `/apikey set`, inspect `/provider capabilities`, then probe
  one ticker. Automated tests never contact the provider.
- Temporary paths are isolated and cleaned; failed tests preserve a sanitized artifact path when useful.

## 8. Manual validation before release

- Legal/Product review Terms display, non-advice wording, strategy descriptions, and warnings.
- Security review credential lifecycle, redaction canaries, provider endpoint configuration, dependency report, and packaged artifact.
- Data review a sample normalization map and strategy explanations against provider documentation.
- UX review a complete first-run and returning-user session at narrow and standard widths in CMD and PowerShell.
- Recovery review locked database/export, provider outage, quota exhaustion, corrupted cache, Ctrl+C, and abrupt restart.

## 9. Out-of-scope tests for MVP

No tests imply support for trade execution, brokerage connectivity, real-time streaming, nested boolean groups, server/multi-user operation, or arbitrary user code. Reserved expression-node deserialization may be unit-tested, but the CLI must reject it in MVP.

## 10. Phase 11A guided UX test boundary

The guided layer is tested with injected sequence/secret readers, Rich capture consoles, in-memory
preference repositories, fixed clocks, deterministic demo data, synthetic credential providers,
and temporary configuration directories. Tests never write preferences to a real user directory or
use a live credential/network.

Release-blocking coverage includes:

- immutable preference defaults, source tracking, every supported set/reset, bounds, atomic
  publication, failed replacement cleanup, corrupt/oversized recovery, and in-memory demo mode;
- one-time Guided/Advanced selection, invalid retry, and persisted no-repeat behavior;
- `/settings` list/get/set/reset/all confirmation, name suggestions, value errors, page-size view
  updates, and preservation of filters/results;
- prompt projections for empty/provider/strategy/filter/result states, narrow fallback, and control
  character rejection;
- `/home` for empty, ready, strategy, refreshed, and historical states with hints on/off;
- `/start` cancellation rollback, registry menus, Demo execution, choose-again/load-only, zero
  matches, persistent Guided Home, result browsing, secure credential input/fallback, validation
  before strategy selection, rejected-key recovery, account capability restrictions, provider
  failure, Ctrl+C, and secret non-disclosure. A valid-key/no-universe regression proves the
  numbered Demo recovery is rendered before the long unavailable-strategy list, and a
  cancellation regression distinguishes session rollback from the independently stored
  credential;
- full-word exit confirmation, decline, retry, bypass, disabled confirmation, and Ctrl+C;
- centralized display formatting for currency, percentage, multiples, relative volume,
  K/M/B/T boundaries, negatives, missing/stale/non-finite values, full mode, and canonical-value
  immutability;
- an end-to-end first installation that accepts Terms, selects Guided mode and Demo, runs a
  numbered strategy, views results/detail/Home, and exits without provider/filter/help commands or
  typed metric identifiers.

The complete suite remains branch-aware with an aggregate minimum of 90%. It is rerun under
`ResourceWarning`-as-error, and the established Ruff, mypy, Bandit, detect-secrets, pip-audit, and
dependency-consistency gates remain mandatory.

Packaging regressions assert primary `nifi` plus legacy `stockscreener` entry metadata, title-cased
Nifi version output, version-aware re-consent for Terms `2026-07-28`, and the optional `nifi.exe`
one-folder recipe with UPX disabled. The deterministic installed flow is rendered through a strict
CP949 text stream so non-encodable UX punctuation cannot regress legacy Windows consoles.

## 11. Context-aware command palette test boundary

The palette is tested independently from a real terminal by passing immutable completion snapshots
to the completer. Coverage includes top-level `/` discovery, prefix and fuzzy matching,
subcommands, registry-backed strategies/providers/metrics/operators, current-result tickers,
settings/value and preset names, export formats, result fields, keyboard bindings, bounded history,
API-key history exclusion, terminal-control sanitization, and basic-reader fallback. A shell test
proves the snapshot is refreshed before the command prompt. No completion test contacts a provider
or reads a real user directory.

Reader coverage separately proves password-mode invocation, absence of secret history, and secure
`getpass` fallback when the enhanced password session fails at runtime.

The layout test asserts that cursor-relative completion floats are removed, the conditional menu is
the row above the prompt, its window extends to full available width, and
black/white/current-selection style rules are explicit. Reader tests prove numbered/confirmation
input uses a separate non-history prompt session. Credential shell tests cover registry-derived
provider choices, invalid-choice retry, no-prior-selection setup, validation-before-strategy,
rejected-key recovery, cancel/Ctrl+C rollback, hidden secret input, replacement, and
non-disclosure.

## 12. Audit-hardening regression boundary

Post-1.1 audit regressions cover:

- FMP quote-only request counts, optional quote average-volume mapping, profile fallback, global
  universe limitation diagnostics, and subscription/authentication fallback;
- process-local capability reuse, forced explicit refresh, credential-generation invalidation, and
  TTL expiry without storing a credential;
- canonical identity preservation when quote-only records enrich a richer universe identity;
- 80-column compact run rendering without numeric ellipsis, prominent universe warnings, and
  explicit experimental-score disclosure;
- startup with malformed/unavailable ambient SOCKS proxy configuration while TLS verification and
  all existing transport bounds remain enabled.

## 13. Nifi 1.4 engineering regression boundary

- Guided Custom tests select category, metric, and operator from registry-derived numbered menus,
  add/edit/remove/reset through the existing filter service, run without typed metric identifiers,
  and prove cancellation rollback.
- Preference tests prove English default behavior, Korean catalog selection and fallback,
  schema-1-to-schema-2 migration, bounded/atomic storage, and no credential fields.
- Provider memoization tests count injected provider calls and prove a later compatible canonical
  enrichment reuses the current run's record while incomplete resources still delegate.
- Deadline tests use an injected monotonic clock and assert stage-bounded expiry, stable
  `E_RUN_DEADLINE`, no secret/raw diagnostics, and preservation of the previous result.
- Metadata tests keep `requires-python`, classifiers, primary/compatibility entry points,
  `LICENSE_PENDING.md`, and package version aligned.
- GitHub CI performs a fast Ubuntu quality/security job plus full Windows CPython 3.12 validation,
  wheel/sdist and unsigned standalone builds, version/demo smokes, and artifact upload. Paid live
  provider tests remain opt-in and outside default CI.
