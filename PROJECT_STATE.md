# Project State

## Current phase

**Nifi 1.4.0 engineering stabilization: Complete**

Authorized and completed on 2026-07-29. This release keeps Nifi read-only and non-trading while
adding Guided Custom-filter editing, an English-first localization boundary with an initial Korean
catalog, run-scoped normalized fetch reuse, an explicit total run budget, smaller command/CLI and
provider responsibility modules, reproducible constraints, repository automation, and release
engineering. Strategy, score, indicator, warning, Terms, consent, preset, history, cache, and
export schemas remain unchanged. Preferences migrate compatibly from schema 1 to schema 2 by
adding the non-secret `language` setting.

### Baseline reproduced

- The existing 1.3.0 source baseline passed Ruff, mypy, Bandit, detect-secrets, pip check, and
  **484 tests with 90.42% branch-aware coverage** before feature work.
- Bare `python` was not available on this PowerShell `PATH`; the repository's
  `.venv\Scripts\python.exe` was CPython 3.12.13 and was used for reproducible verification.
- pip-audit initially encountered a Windows legacy-code-page decode failure caused by the
  non-ASCII workspace path. Running Python in UTF-8 mode resolved the tooling issue and the audit
  found no vulnerability.
- The original standalone build could not remove an old OneDrive-backed PyInstaller work
  directory. The build now uses isolated temporary work/output directories, publishes only the
  final ignored ZIP, and performs version and deterministic-demo executable smoke tests.
- A committed `.pip-audit-cache/` tree was identified and removed; cache, build, tox/nox, and
  artifact paths are now ignored and consistently excluded from security scans.

### Delivered

- Split command registration from application/provider/filter/screening/result/persistence handler
  families. `commands/dispatcher.py` remains a compatibility facade. Split shell session control,
  prompt projection, action handling, and error policy while preserving immutable `SessionState`,
  injected `CommandReader`, and `TerminalPort`.
- Added provider-owned authentication, capability, universe, fetch, usage, and concern-specific
  mapping entry points for FMP and Massive. Provider DTOs and names remain outside the domain and
  application layers; adapter composition remains explicit.
- Added a numbered Guided Custom editor that discovers categories, fields, and operators from the
  canonical metric registry and applies changes through the existing parser and immutable
  `FilterService`. Cancel, failure, and Ctrl+C restore the pre-editor state.
- Repaired Guided live-key recovery observed in a real Windows terminal. A rejected or temporarily
  unverifiable key now offers direct hidden replacement, validation retry, another registered data
  source, Demo, or cancel without nesting the initial key menu. Surrounding clipboard whitespace
  is removed before secure storage; provider-specific isolation and redaction remain intact.
- Added `UserPreferences.language` with `en` default and `ko` selection, a typed catalog with
  English fallback, and localized high-traffic Guided/help strings. This is an extensible runtime
  scaffold, not an uncontrolled full-document translation.
- Added per-run canonical provider memoization. It reuses compatible security, statement, and
  history results only inside one screening run and never retains credentials, headers, URLs, or
  raw provider payloads.
- Added a monotonic total run deadline (`300` seconds by default, bounded to `1..3600`) and
  `/run --timeout <seconds>`. Deadline expiry returns a sanitized cancellation error and preserves
  the previous immutable result/history state. In-flight HTTP calls remain bounded by their
  shorter transport timeouts.
- Normalized package metadata at version `1.4.0`, declared CPython `>=3.12,<3.13`, retained `nifi`,
  `stockscreener`, and module launch compatibility, added a constraints workflow, and recorded the
  unresolved public-license decision in `LICENSE_PENDING.md`.
- Added Linux/Windows CI, draft tag-release automation, dependency updates, issue/PR templates,
  CODEOWNERS, wheel/sdist and unsigned Windows artifact builds, CycloneDX SBOM generation,
  Conventional Commit guidance, ADRs, and a release plan.

### Verification

- Ruff format check and lint passed; mypy reported no issues in 172 source files.
- The ResourceWarning-as-error branch-aware suite passed: **499 tests**, **90.14% aggregate
  coverage**.
- Bandit produced no findings. detect-secrets returned an empty `results` object. pip-audit found
  no known third-party dependency vulnerability and skipped only the unpublished local package;
  pip check found no broken requirements.
- Constrained editable installation, wheel/sdist build, CycloneDX SBOM generation, all three launch
  paths, and the deterministic offline Guided demo passed.
- The repaired Windows build produced and smoke-tested an unsigned one-folder executable and
  published `artifacts/windows/nifi-windows-onefolder-20260729-171036.zip`.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e ".[dev,standalone,release]" -c requirements\constraints-py312.txt
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache|dist|build|artifacts)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --progress-spinner off
.venv\Scripts\python.exe -m pip check
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m build
.venv\Scripts\cyclonedx-py.exe environment --output-format JSON --output-file artifacts\nifi-sbom.json
.venv\Scripts\nifi.exe --version
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
.venv\Scripts\python.exe -m stock_screener --demo
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Python python
git diff --check
```

### Known limitations and unresolved decisions

- Public-license intent remains unresolved. `LICENSE_PENDING.md` deliberately grants no public
  license; a maintainer/legal decision is required before describing the repository as open source.
- Python 3.13 is not claimed or tested. The supported and CI-validated line is 64-bit CPython
  3.12.x on Windows 10/11; Ubuntu CI is a fast compatibility/quality environment.
- Windows artifacts are unsigned. Release signing, provenance/attestation, trusted publishing, and
  a publication destination remain maintainer decisions; the release workflow creates drafts and
  does not publish to PyPI.
- No live FMP or Massive account was exercised. Endpoint entitlements, quotas, licensed-data
  redistribution, schema drift, latency, and provider availability remain account dependent.
- The Korean catalog intentionally covers primary runtime onboarding/help paths and falls back to
  English. A complete localization review and native-speaker copy approval remain future work.
- The deadline is checked between bounded screening stages; Python cannot preempt a synchronous
  provider call already executing. Per-request TLS/timeouts/retries remain the inner bound.
- Memoization is intentionally run-scoped and normalized-only. Persistent cache behavior and
  immutable historical snapshot semantics are unchanged.
- Command/shell responsibility boundaries and provider concern modules are established, but some
  legacy adapter/mapping compatibility cores remain sizeable. Further mechanical extraction should
  be a focused follow-up rather than mixed with behavior changes.

## Nifi 1.3.0 multi-provider reliability update (historical)

**Nifi 1.3.0 multi-provider reliability update: Complete**

Authorized on 2026-07-28. This scoped post-MVP update adds a second account-aware live provider
and fixes the Guided recovery action placement reported from a real Windows terminal. Strategy,
score, indicator, warning, Terms, consent, preferences, preset, history, cache, and export schema
versions remain unchanged.

Completion date: 2026-07-28

- Added Massive (formerly Polygon.io) as provider ID `massive`, explicitly composed beside Demo
  and FMP. `/start`, `/provider list|select`, `/apikey set|remove|test`, `/provider capabilities`,
  `/provider probe`, `/usage`, autocomplete, and screening reuse the existing registry and ports.
- Added provider-owned DTOs, canonical mapping, documented Bearer-header authentication, active
  U.S. common-stock reference pagination, bounded snapshot batches, process-local bounded
  ratios-catalog reuse, annual statements, and date-bounded adjusted daily history. Account
  discovery independently probes each capability; a valid key does not imply a compatible plan.
- Preserved missing-as-null behavior, exact ratios/percentages, negative-P/E exclusion, source
  timestamps and fiscal periods, provider-specific error translation, normalized-only persistent
  caches, bounded concurrency/retries/responses, and no query-string credential.
- Moved `Continue with Demo`, `Choose another data source`, and cancel recovery actions above the
  disabled strategy list when a live key is valid but its account has no compatible screen.
- Kept the latest explicit valid/rejected credential status for the current process and credential
  generation, while clearing stale assurance after an inconclusive retest. No validation metadata
  or credential fragment is persisted.
- Added `MASSIVE_MAPPING.md`, 14 focused synthetic adapter/mapping test functions, bootstrap registration,
  and a Guided ordering regression. No real credential, provider request, or licensed payload is
  used by automated verification.

### Verification

- Ruff formatting/check and lint passed; mypy reported no issues in 135 source/test files.
- The complete branch-aware suite and the ResourceWarning-as-error suite each passed:
  **484 tests**, **90.42% aggregate branch-aware coverage**.
- Bandit produced no findings. detect-secrets returned an empty `results` object.
- pip-audit found no known third-party dependency vulnerabilities and correctly skipped the
  unpublished local `stock-screener-cli 1.3.0`; `pip check` found no broken requirements.
- Editable installation completed after closing one old `nifi.exe` process that held the entry
  point open. `nifi`, `stockscreener`, and `python -m stock_screener` each reported `Nifi 1.3.0`.
- The deterministic offline `nifi --demo` completed Terms, Guided Home, Demo selection, Rapid
  Movers, conditions, scan, results, detail, Home, and exit with status 0.
- A production-composition regression verifies that the API-key menu lists FMP and Massive.
  Massive adapter verification uses only synthetic HTTPX fixtures; no live API key or network
  provider call was made.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|build|dist)([\\/]|$)' .
$auditCache = Join-Path ([IO.Path]::GetTempPath()) 'nifi-pip-audit-cache'
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --cache-dir $auditCache --progress-spinner off
.venv\Scripts\python.exe -m pip check
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\Nifi.exe --version
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
$env:NO_COLOR='1'; $env:PYTHONUTF8='1'; .venv\Scripts\Nifi.exe --demo
git diff --check
```

### Known limitations

- No live Massive or FMP account was exercised. Actual endpoint access, quotas, recency,
  licensing, latency, and schema drift remain provider/account dependent.
- Massive's ratios and financial statements currently require an eligible plan or the documented
  Financials & Ratios expansion. A valid key alone cannot enable a strategy whose required
  capability is absent.
- The Massive universe is intentionally limited to at most 10,000 active U.S. common stocks.
  Usage/quota figures are not guessed; `/usage` directs users to provider-side account data.
- FMP and Massive keys are independent. Nifi securely stores them under separate provider IDs and
  does not transfer or reuse a key between providers.
- The optional standalone bundle was not rebuilt for this scoped source update. Standard editable
  Python installation is verified; the prior unsigned-bundle residual risks remain.

## Nifi 1.2.0 productization and live-provider recovery (historical)

**Nifi 1.2.0 productization and live-provider recovery: Complete**

Completion date: 2026-07-28

The application/package version is `1.2.0`. Strategy and score definitions remain `1.0.0`;
persistence, history, cache, preset, and export schemas remain unchanged. Terms version advances
to `2026-07-28` and uses the existing version-aware re-consent schema.

### Delivered

- Made `nifi` the primary installed console command and Nifi the complete display brand.
  `stockscreener` and `python -m stock_screener` remain compatibility entry paths. Existing
  `PlatformDirs(appname="StockScreener")`, keyring service identifiers, databases, log filenames,
  and the legacy log-level environment variable remain stable so upgrading does not appear to lose
  settings, credentials, or research data. `NIFI_LOG_LEVEL` is the new primary environment name.
- Renamed the optional maintainable PyInstaller one-folder target to `nifi.exe`, removed the stale
  `stockscreener.spec`, retained UPX-off packaging, built the bundle, and exercised its complete
  offline Guided demo.
- Branded the packaged Terms heading for Nifi. A prior `2026-07-21` acceptance now correctly
  triggers one re-consent for `2026-07-28`; the stored schema still contains only acceptance,
  version, and timestamp.
- Added the official FMP `actively-trading-list` as a third account-compatible universe route after
  `stock-list` and `company-screener`. HTTP 200 responses must form at least one complete canonical
  identity before the capability is advertised. Empty or symbol-only responses are rejected; the
  adapter never invents an exchange or starts uncontrolled per-symbol enrichment.
- Unified strategy-menu availability with screening preflight for required features, default
  filter metrics, identity metrics, and locally derivable technical metrics.
- Replaced the all-strategies-disabled dead end with a numbered Guided recovery. A valid API key
  with insufficient account data is explained as such, unsupported strategies remain visible with
  human-readable reasons, option `8` selects the registered offline Demo without hard-coding its
  provider ID, and strategy selection resumes through the existing services.
- Clarified that cancelling `/start` restores immutable session state but does not silently delete
  a credential already written by an explicit secure-storage action.
- Removed non-CP949 punctuation from runtime UX after an actual Korean Windows console smoke
  exposed an encoding crash. A strict CP949 full-demo regression now protects this path.
- Updated `README.md`, contracts, FMP mapping, test strategy, security/status documentation, and
  repository guidance to match the implemented behavior.

### Verification

- Full branch-aware suite: **465 passed** on Windows, CPython 3.12.13.
- Aggregate branch-aware coverage: **90.29%**, above the required 90%.
- ResourceWarning-as-error suite: **465 passed**, with no resource warning.
- Ruff format/check, Ruff lint, and mypy passed for all 130 source/test files.
- Bandit produced no findings. Scoped detect-secrets returned an empty `results` object.
- pip-audit reported no known vulnerabilities; unpublished local
  `stock-screener-cli 1.2.0` was correctly skipped. `pip check` reported no broken requirements.
- Editable installation succeeded. `Nifi --version`, legacy `stockscreener --version`, and
  `python -m stock_screener --version` each reported `Nifi 1.2.0`.
- Both `.venv\Scripts\Nifi.exe --demo` and the generated `dist\nifi\nifi.exe --demo` completed the
  complete offline Terms, Guided Home, provider, strategy, conditions, screen, results, detail,
  Home, and exit flow with status 0 on the active CP949 Windows console.
- Synthetic no-universe tests proved valid-key Demo recovery, secret non-disclosure, and the
  distinction between session rollback and credential persistence. No real API key or live
  provider request was used.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|build|dist)([\\/]|$)' .
$auditCache = Join-Path ([IO.Path]::GetTempPath()) 'nifi-pip-audit-cache'
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --cache-dir $auditCache --progress-spinner off
.venv\Scripts\python.exe -m pip check
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip install --no-build-isolation -e .
.venv\Scripts\Nifi.exe --version
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
$env:NO_COLOR='1'; .venv\Scripts\Nifi.exe --demo
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Python .\.venv\Scripts\python.exe
$env:NO_COLOR='1'; .\dist\nifi\nifi.exe --demo
git diff --check
```

### Files added and retired

- Added `packaging/nifi.spec`.
- Retired `packaging/stockscreener.spec`; the installed `stockscreener` console alias remains.
- No generated `build/` or `dist/` artifact is tracked by Git.

### Known limitations

- No live FMP account was exercised. Endpoint availability, schema details, quotas, latency,
  delayed/real-time status, and licensing remain account/provider dependent.
- FMP's current active-list description does not guarantee exchange identity. Nifi therefore uses
  that fallback only when the actual response is canonicalizable; some accounts will still require
  the offline Demo or an account-plan change.
- Guided and Advanced UI copy remains English. Runtime output is now strict-CP949 safe, but Korean
  localization and a broader Windows accessibility/code-page matrix remain future work.
- Existing local storage/keyring/log identifiers intentionally retain `StockScreener` internally
  for upgrade compatibility. This is not a user-facing executable or display brand.
- The generated standalone bundle is unsigned. Real Windows Credential Manager use in that bundle
  was not tested with a live secret; automated credential tests use injected stores and synthetic
  canaries.
- Final Terms wording has not been represented as legal-counsel approved.

## Post-1.1 Guided UX and command-palette remediation (historical)

**Post-1.1 Guided UX and command-palette remediation: Complete**

Completion date: 2026-07-27

The application remains version `1.1.0`; strategy and score definitions remain `1.0.0`, and no
persistence, history, cache, preset, or export schema changed.

### Delivered

- Fixed an account-entitlement false negative in FMP universe discovery. The adapter now probes
  official `stock-list` first, falls back to official `company-screener` when a valid account
  cannot access that route, remembers the selected route in process, and enables strategies when
  either route supplies `security_universe`. The fallback is bounded to 10,000 active, non-ETF,
  non-fund rows and retains the existing canonical mapping/cache schema. If both endpoints reject
  the account, the capability remains unavailable rather than fabricating data.
- Replaced the one-time Guided welcome branch with a persistent numbered Guided Home. Returning
  Guided users can start a screen, browse current results, open a selected ticker, enter Advanced
  mode, or exit without slash commands.
- Reworked `/start` into visible data-source, screening-goal, and review/run steps with back and
  cancel actions, a current-choice summary, and plain provider mode descriptions.
- Enforced live-provider sequencing: hidden key entry, immediate provider validation, cached
  account-capability discovery, then a capability-aware strategy menu. Rejected credentials cannot
  start strategy selection or scanning; retry, registered Demo fallback, and cancel are explicit.
- Added disabled strategy entries with provider/account limitation reasons, an immediate scan-start
  status, compact Guided result cards, numbered ticker selection, page navigation, and focused
  detail that omits long irrelevant missing-data sections.
- Removed the Guided default table's canonical implementation-field column and corrected
  human-readable `between` condition grammar. Renamed the result leader to “First result” to avoid
  recommendation-like wording.
- Separated transient menu, consent, and confirmation input from slash-command history. The
  enhanced reader now uses a dedicated `prompt_toolkit` password session for API keys, so Windows
  focus remains reliable and masked placeholders provide input feedback without revealing the key;
  standard-library `getpass` remains the secure runtime fallback.
- Replaced the autocomplete menu content with a dedicated full-width control. The non-floating
  palette remains above the prompt; black/white normal rows and the selected highlight now pad to
  the terminal's full available width.
- Changed the complete Advanced detail renderer to use its compact layout at exactly 80 columns,
  not only below 80 columns.
- Updated `README.md`, `COMMAND_SPEC.md`, `ARCHITECTURE.md`, `SPEC.md`, `TEST_STRATEGY.md`, and
  `AGENTS.md` to match the implemented interaction and security contracts.

### Verification

- Complete suite: 454 tests passed on Windows, CPython 3.12.13.
- Branch-aware aggregate coverage: 90.27%, above the required 90%.
- ResourceWarning-as-error suite: 454 tests passed with no resource warning.
- Ruff formatting/lint and mypy checking passed for 130 source/test files.
- Bandit reported no findings after removal of the one low-severity assertion finding.
- Scoped detect-secrets returned an empty `results` object.
- pip-audit reported no known vulnerabilities; the unpublished local
  `stock-screener-cli 1.1.0` package was correctly skipped. `pip check` found no broken
  requirements.
- Deterministic Guided demo at an injected 80-column terminal exited 0, produced no line wider than
  80 columns, and reached Guided Home, all three setup steps, scan start/completion, compact
  results/detail, and safe exit.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q --no-cov
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --progress-spinner off --cache-dir .pip-audit-cache
.venv\Scripts\python.exe -m pip check
```

The 80-column manual verification used `main(["--demo"])` with an injected Rich
`Console(width=80)` and fixed clock; it reported `status=0`, `lines=213`, and `max_width=80`.

### Known limitations

- No real FMP key/account was used. Key sequencing, rejection, fallback, and capability gating are
  proven with synthetic providers. The `stock-list`-denied/`company-screener`-allowed account path
  is covered with sanitized HTTP fixtures, but licensed-plan behavior remains provider/account
  dependent.
- The scan-start card makes blocking work visible, but the provider/screening ports do not yet
  expose trustworthy per-stage or percentage progress events.
- A credential successfully stored during setup remains in the secure credential store if the user
  later cancels the wizard. This is an explicit credential action independent from transactional
  `SessionState`; it is never written to preferences, history, logs, or exports.
- Full interactive palette keyboard and resize behavior still needs a wider manual matrix across
  Windows 10/11 CMD, Windows PowerShell, PowerShell, code pages, and accessibility tools.
- Guided custom-filter editing remains an Advanced-mode task. Localization, autocomplete for
  arbitrary filter values, and live intraday monitoring remain outside this remediation.

## Post-1.1 code/product audit hardening record (historical)

**Post-1.1 code/product audit hardening: Complete**

Completion date: 2026-07-27

The application remains version `1.1.0`; strategy and score definitions remain `1.0.0`, and no
persistence, history, cache, preset, or export schema changed.

### Delivered

- Removed unconditional FMP per-symbol profile acquisition from successful quote-only fetch plans.
  A profile is now requested only for required classification/fallback data; batch quote average
  volume is used when supplied.
- Added a five-minute process-local account-capability cache keyed by provider ID and an opaque
  credential generation. Credential set/remove/test invalidates it; explicit capability inspection
  always refreshes it; no credential material is retained.
- Disabled ambient HTTPX proxy discovery until an explicit enterprise proxy/custom-CA contract is
  approved. A hostile/unavailable SOCKS environment no longer prevents application composition.
- Added FMP global/provider-defined universe limitations and TTM timestamp uncertainty to
  capability reports. FMP universe limitations and the 10,000-security safety truncation are shown
  before ranked output.
- Preserved richer universe identity across quote-only enrichment.
- Added an 80-column compact run view without numeric ellipsis and explicit experimental
  heuristic disclosure for scored run/result/detail output.
- Updated current security/contribution/release documentation, added `CHANGELOG.md`, and recorded
  implemented versus deferred audit items in `AUDIT_REMEDIATION.md`.

### Verification

- Complete suite: 447 tests passed on Windows, CPython 3.12.13.
- Branch-aware aggregate coverage: 91.10%.
- ResourceWarning-as-error suite: 447 tests passed with no resource warning.
- Ruff formatting/lint and mypy checking passed for 130 source/test files.
- Bandit reported no findings; the scoped detect-secrets scan reported zero finding files.
- pip-audit reported no known vulnerabilities; the unpublished local
  `stock-screener-cli 1.1.0` package was correctly skipped. `pip check` reported no broken
  requirements.
- Both console and module entry points reported `1.1.0`; the deterministic demo exited 0.
- Production dependency composition succeeded with deliberately invalid ambient SOCKS proxy
  variables, using isolated temporary application directories.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --progress-spinner off --cache-dir .pip-audit-cache
.venv\Scripts\python.exe -m pip check
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
.venv\Scripts\stockscreener.exe --demo
$env:ALL_PROXY='socks5://127.0.0.1:9'; $env:HTTP_PROXY='socks5://127.0.0.1:9'; $env:HTTPS_PROXY='socks5://127.0.0.1:9'; .venv\Scripts\python.exe -c "from pathlib import Path; from tempfile import TemporaryDirectory; from rich.console import Console; from stock_screener.bootstrap import create_application_context; d=TemporaryDirectory(); p=Path(d.name); c=create_application_context(console=Console(),demo_mode=False,configuration_directory=p/'cfg',data_directory=p/'data',cache_directory=p/'cache',log_directory=p/'log'); c.provider_registry.close(); c.event_logger.close(); d.cleanup(); print('proxy startup: ok')"
```

### Known limitations

- No live FMP key/account was used. Request-budget behavior is proven with synthetic fixtures, not
  a 50/500/5,000-symbol licensed-account latency/quota smoke.
- A complete `us-common-stocks-v1` contract is not defined. FMP `stock-list` remains global and
  provider-defined; the 10,000-security limit still produces a partial result, now with a
  prominent warning.
- Provider versus local technical/relative-volume meaning, metric-specific market-calendar
  freshness, and currency-safe scale-free score `2.0` formulas require new versioned contracts.
- Branding migration, large-file decomposition, Windows CI, dependency locking/SBOM, public
  licensing, signed distribution, and enterprise proxy/custom-CA support remain unresolved.
- The deterministic demo still prioritizes full feature coverage over the audit's proposed
  60–80-line first-success target.

## Context-aware command-palette record (historical)

**Context-aware slash-command autocomplete enhancement: Complete**

Completion date: 2026-07-26

The application remains version `1.1.0`; strategy, score, persistence, history, cache, and export
schema versions are unchanged.

### Delivered

- Added `prompt_toolkit` as a direct runtime dependency behind the existing `CommandReader`
  abstraction, with safe fallback to the original basic reader when initialization fails.
- Added an immutable bounded completion snapshot derived from the existing command help, strategy,
  provider, metric/operator, preference, preset, current-result, and result-field registries.
  Typing performs no provider or external API call.
- Added `/` discovery, prefix/fuzzy matching, context-aware subcommand/argument completion,
  Up/Down navigation, Tab completion, Enter selection, Escape close, and Ctrl+Space reopen.
- Added bounded process-memory command history with structural exclusion of `/apikey` commands.
  API-key values remain exclusively in the existing non-echoing secret-input flow.
- Added terminal-control sanitization and explicit bounds for history, candidates, and description
  text. No arbitrary path completion, dynamic evaluation, shell execution, or schema migration was
  introduced.
- Follow-up UX refinement replaces cursor-relative completion floats with a full-width conditional
  row above the input. The palette uses an explicit black background, white text, and dark-gray
  selected-row styling.
- `/apikey set` now presents numbered registered key-requiring providers before opening hidden
  input. Invalid choices retry; `0` and Ctrl+C cancel without state mutation; successful storage
  commits the selected provider.
- Added `src/stock_screener/cli/completion.py` and `tests/test_autocomplete.py`; updated
  readers, shell composition, shared limits, preference value metadata, dependency metadata,
  README, command contract, architecture, test strategy, agent guidance, and project state.

### Verification

- Focused autocomplete/readers suite: 19 tests passed.
- Complete suite: 438 tests passed on Windows, CPython 3.12.13.
- Branch-aware aggregate coverage: 90.89%.
- Ruff formatting/lint and mypy strict checking passed.
- ResourceWarning-as-error suite: 438 tests passed with no resource warning.
- Bandit 1.9.4 reported no findings; the scoped detect-secrets 1.5.0 scan returned an empty
  `results` object.
- pip-audit 2.10.1 reported no known vulnerabilities; the unpublished local
  `stock-screener-cli 1.1.0` package was correctly skipped. `pip check` reported no broken
  requirements.
- Editable installation rebuilt successfully with `prompt-toolkit 3.0.52`; both console and module
  version entry points reported `1.1.0`. The deterministic offline demo completed successfully.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --progress-spinner off --cache-dir .pip-audit-cache
.venv\Scripts\python.exe -m pip check
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
.venv\Scripts\stockscreener.exe --demo
```

### Known limitations

- History is intentionally process-memory-only and is not restored after restart.
- Completion presents single-token command arguments only; it does not provide quoted-value,
  filename/path, natural-language, or arbitrary custom-filter value completion.
- `page_size` completion offers representative valid values while typed values from 5 through 100
  remain accepted by the authoritative validator.
- Full interactive keyboard behavior still needs a broader manual accessibility matrix across
  Windows 10/11 CMD, Windows PowerShell, PowerShell, redirected streams, and non-UTF-8 code pages.

## Phase 11A record (historical)

**Phase 11A: Complete**

Completion date: 2026-07-23

Phase 11A extends the tested Phase 10 MVP to application/package version `1.1.0` with Guided and
Advanced modes, a registry-backed numbered setup, persistent non-secret preferences, `/start`,
`/home`, `/settings`, a bounded state-aware prompt, centralized human-friendly display formatting,
contextual next actions, and exit confirmation. The implementation reuses existing provider,
credential, strategy, screening, result, and rendering ports; no strategy/scoring/risk/provider/
indicator/export/history behavior changed, and no unrelated or trading feature was added.

## Phase 11A deliverables

### Guided interaction and preferences

- Added immutable `UserPreferences`, explicit source tracking, typed setting validation, separate
  `PreferenceRepository`, fixed platformdirs `preferences.json`, bounded validated reads, atomic
  replacement, corruption/oversize backup recovery, best-effort owner permissions, and an injected
  in-memory demo/test repository.
- Added one-time Guided/Advanced selection after accepted Terms. Guided first launch offers the
  shared `/start` flow once; returning launches do not repeat the selection or welcome question.
- Added registry-driven provider and strategy menus, secure hidden credential entry/fallback,
  human-readable strategy-default review, run/load/choose-again/cancel behavior, immutable rollback
  on cancel/Ctrl+C/failure, actual-result top-stock detail, zero-result guidance, and post-run
  choices.
- Implemented `/settings` list/get/set/reset/reset-all, close-name suggestions, allowed-value
  errors, confirmation bypass, persistence, and safe page-size updates without filter/result loss.
- Implemented `/home` with non-sensitive provider readiness, strategy/version, filters, refreshed/
  historical result origin, page size, missing/stale policy, and preference-controlled actions.
- Replaced the static prompt with a validated `PromptView` such as
  `NIFI [demo | rapid | 5F | 1R]>`, including narrow-terminal fallback and control rejection.
- Added one centralized registry-aware display formatter for labels, currency, percentages,
  multiples, relative volume, K/M/B/T, negatives, missing/stale values, and compact/full modes.
  Canonical domain, history, CSV, and JSON values remain unchanged.
- Implemented full-word `/exit` confirmation, decline/retry/Ctrl+C behavior, `/exit --yes`, and
  `confirm_exit=no`.
- Reorganized help into Getting started, Screening, Results, Saved research, Provider and security,
  and Application, with beginner and advanced workflows and focused `/help start|home|settings`.

### Files added

- `src/stock_screener/domain/preferences.py`
- `src/stock_screener/application/preferences.py`
- `src/stock_screener/application/dashboard.py`
- `src/stock_screener/storage/preferences.py`
- `src/stock_screener/cli/guided.py`
- `src/stock_screener/rendering/formatting.py`
- `tests/test_phase11a_preferences.py`
- `tests/test_phase11a_formatting.py`
- `tests/test_phase11a_guided.py`

Phase 11A also updates context/ports/bootstrap, command models/dispatch/shell, result and terminal
views, error/resource bounds, deterministic demo input, existing startup/command helpers and
tests, package version, `README.md`, `COMMAND_SPEC.md`, `ARCHITECTURE.md`, `SPEC.md`,
`DATA_DICTIONARY.md`, `SECURITY_MODEL.md`, `TEST_STRATEGY.md`, and `AGENTS.md`.

## Phase 11A verification

- Focused Phase 11A suite: 61 passed.
- Complete suite: 420 passed on Windows 11, 64-bit CPython 3.12.13.
- Branch-aware aggregate coverage: 90.78%, above the required 90%.
- Resource-warning suite: 420 passed with `ResourceWarning` promoted to errors.
- Ruff format/check: 128 files formatted; final formatter check clean. Ruff lint: no findings.
- mypy strict/near-strict: no issues in 128 source/test files.
- Bandit 1.9.4: no reported findings.
- detect-secrets 1.5.0: scoped source/document/test scan returned an empty `results` object. The
  literal repository-root `--all-files` command also scanned ignored tool caches and `.venv`, so it
  reported only cache tags and installed dependency/tool examples; no project source finding was
  present.
- pip-audit 2.10.1: no known vulnerabilities. The unpublished local
  `stock-screener-cli 1.1.0` package was correctly skipped. `PYTHONUTF8=1` and a workspace-local
  temporary cache were required because pip-audit/pip-api otherwise failed on the non-ASCII
  workspace path and sandboxed user-cache/network access; the cache was removed afterward.
- `pip check`: no broken requirements.
- Standard editable installation built and installed `stock-screener-cli 1.1.0`; both
  `stockscreener --version` and `python -m stock_screener --version` reported `1.1.0`.
- The installed `stockscreener --demo` completed the full offline numbered flow: Terms, Guided
  selection, Demo provider, Rapid Movers review/run, results, actual MOVE detail, Home, and exit.

Exact successful commands:

```powershell
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -W error::ResourceWarning -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache|\.pip-audit-cache)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --progress-spinner off --cache-dir .pip-audit-cache
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\python.exe -m stock_screener --version
.venv\Scripts\stockscreener.exe --demo
```

## Phase 11A known limitations

- Guided Custom intentionally loads the current user filters; numbered custom-filter editing is
  deferred.
- Guided text is English only. Korean/English localization and first-run usability studies are not
  implemented. Command-palette autocomplete and process-memory history were added by the later
  authorized enhancement recorded above.
- No live FMP account or native Windows Credential Manager mutation was used in this phase;
  credential flows remain synthetic/mocked except for existing platform abstraction tests.
- Preferences are non-secret local JSON and are not encrypted. Same-user processes, administrators,
  malware, synchronized-folder behavior, and inherited Windows ACLs remain outside the boundary.
- Narrow terminal layout is deterministic and tested, but full CMD/PowerShell accessibility review
  across Windows 10, redirected streams, and non-UTF-8 code pages remains pending.
- Existing Phase 10 distribution, provider licensing, legal review, retention, signing, and
  enterprise transport residual risks remain unchanged.

## Recommended Phase 11B

If explicitly authorized, focus on Korean/English localization, richer guided Custom-filter
editing, persistent non-secret command-history policy, and structured first-run usability testing.
Do not begin Phase 11B without user authorization.

## Phase 10 record (historical)

Phase 10 completed the Windows-friendly MVP packaging, end-user documentation, and final acceptance
audit. Version `1.0.0` installed through standard Python tooling, supported both console and module
entry paths, built as a standard wheel, and included an optional maintainable unsigned PyInstaller
one-folder recipe.

## Phase 10 deliverables

### Packaging and launch paths

- Advanced the application/distribution version to `1.0.0`.
- Verified a clean CPython 3.12 virtual environment with upgraded pip and `pip install -e .`.
- Verified `stockscreener`, `python -m stock_screener`, interactive `/exit`, CMD launch, PowerShell
  launch, and the deterministic offline demo.
- Built and inspected `stock_screener_cli-1.0.0-py3-none-any.whl`; packaged Terms and entry-point
  metadata were present, tests were absent, the wheel installed, and its module demo completed.
- Added an optional `standalone` dependency extra containing PyInstaller only; runtime dependencies
  remain unchanged.
- Added an explicit PyInstaller one-folder spec and PowerShell build script. UPX is disabled,
  packaged Terms and keyring backends are collected, and the script performs a version smoke test.
- Built the optional bundle with PyInstaller 6.21.0 on Windows 11/Python 3.12.13. Its executable
  reported `1.0.0` and the full demo completed. The executable was confirmed unsigned and is not
  described as a supported signed production release.
- Generated `build/`, `dist/`, wheel-audit, and clean-venv directories were verified as
  workspace-local and deleted after testing. This directory is not a Git working tree, so commit/
  index inspection was unavailable; filesystem inspection confirmed artifact cleanup.

### Documentation and acceptance audit

- Replaced the phase-oriented README with a complete user/developer guide covering description,
  terminal examples, installation, first launch, security, demo, commands, strategies, filters,
  presets/history/exports, troubleshooting, limitations/disclaimer, development, standalone build,
  and provider extension boundaries.
- Explicitly documents that provider access, quotas, latency, history, and licensed cache/export
  rights depend on the user's account and provider terms.
- Added `RELEASE_CHECKLIST.md` with every actual command, packaging evidence, flow evidence, final
  results, cleanup status, limitations, residual risks, and release decision.
- Added a consolidated deterministic acceptance suite for: rejection; remembered versioned
  acceptance; demo Rapid Movers results/detail; exact Custom/value filters; preset/CSV/history;
  malformed command/field/operator/unit/filename input; and mocked authentication, timeout, and
  rate-limit failures.
- Resolved the MVP portion of ADR-001 as standard Python wheel/editable installation plus an
  optional unsigned PyInstaller one-folder developer bundle. Signing, installer/update delivery,
  reproducibility, locks, and SBOM remain deployment decisions.
- Reconciled product, architecture, command, security, testing, contributor, security-policy,
  repository-agent, README, release, and project-state documents. Removed stale claims that exports
  replace existing files or that a separate total run deadline exists.

### Files added

- `RELEASE_CHECKLIST.md`
- `packaging/stockscreener.spec`
- `scripts/build_windows.ps1`
- `tests/test_phase10_acceptance.py`

Phase 10 also updated `pyproject.toml`, `.gitignore`, package version/process/help output, package
and startup tests, `README.md`, `AGENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, `COMMAND_SPEC.md`,
`SECURITY_MODEL.md`, `TEST_STRATEGY.md`, `SECURITY.md`, and `CONTRIBUTING.md`.

## Phase 10 acceptance and verification

The final host was Windows 11 (`10.0.26200`), 64-bit CPython 3.12.13.

- Consolidated acceptance suite: 7 passed in 0.51 seconds.
- Complete pytest suite: 359 passed in 5.56 seconds.
- Branch-aware aggregate coverage: 90.77%, above the required 90%.
- Ruff formatter: 119 files formatted; final check reported 119 already formatted.
- Ruff lint: passed with no findings.
- mypy strict/near-strict: no issues in 119 source/test files.
- Bandit 1.9.4: no reported findings.
- detect-secrets 1.5.0: empty `results` object.
- pip-audit 2.10.1: no known vulnerabilities in either the development/standalone environment or
  the exact isolated wheel environment; unpublished local `stock-screener-cli 1.0.0` was correctly
  skipped.
- `pip check`: no broken requirements in development or isolated wheel environments.
- Standard editable install, wheel install, console/module/CMD entry points, clean demo, installed
  wheel demo, and PyInstaller demo all exited successfully.
- The built wheel was 157,979 bytes; the complete standalone folder was 37,293,940 bytes. Hashes
  and the unsigned Authenticode result are recorded in `RELEASE_CHECKLIST.md`; artifacts were then
  removed.
- Microsoft Defender cmdlets were present but status access was denied in this execution context;
  no Defender scan result is claimed.

Exact commands and per-flow assertions are in `RELEASE_CHECKLIST.md`.

## Phase 10 known limitations and residual risks

- The wheel and standalone executable are unsigned. No installer/update channel, hash-locked
  dependency manifest, reproducible build, signed artifact, or SBOM is shipped.
- The bundled Windows Credential Manager set/replace/delete path was not exercised against a
  disposable Windows identity; automated credential behavior uses mocks to avoid replacing a real
  user key.
- No live FMP account was used. Entitlements, quotas, schema drift, adjusted history, licensing,
  caching, export, and redistribution remain explicit account/provider review items.
- Terms/non-advice wording is not represented as approved by legal counsel.
- Research history/cache still has no automatic retention/disk quota or optional encryption.
- Windows ACL inheritance, same-user/administrator access, synchronized folders, reparse points,
  malware, clipboard monitoring, and a compromised OS/keyring remain outside the security boundary.
- Scans are bounded and interruptible but have no separate full-run wall-clock deadline.
- Exchange calendar/fiscal taxonomy, enterprise proxy/custom CA, Windows 10/PowerShell 5.1,
  non-UTF-8/redirected terminal, locked-file, and isolated native-keyring CI remain unresolved or
  unverified on this single host.

See `RELEASE_CHECKLIST.md` for the complete final acceptance record and `SECURITY_REVIEW.md` for
the Phase 9 security finding matrix.

## Phase 9 record (historical)

Phase 9 completed the focused security and reliability hardening pass: bounded input/provider
payloads, streamed response enforcement, terminal-control normalization, exclusive atomic export
publication, owner-permission attempts, injected rotating diagnostics, opaque correlation IDs, and
adversarial interruption/empty-result coverage.

## Phase 9 deliverables

### Security and input hardening

- Application/package version advanced to `0.9.0`.
- Added one authoritative limits module and enforced limits at parser, command service, domain
  model, persistence, and provider boundaries: 4,096 command characters, 128 tokens, 100 filters,
  32-character tickers, 64-character local names, 10,000 results/bars, 250 symbols per provider
  fetch, 25,000,000 decoded FMP response bytes, and 100,000 JSON root items.
- Expanded untrusted-text normalization to remove C0/C1, surrogate-control, and Unicode format
  characters, including terminal escape and bidirectional-override payloads, before canonical
  identity, provider diagnostic, terminal, and log use.
- Strengthened CSV formula defense for leading whitespace, maintained safe validated filenames,
  and changed export publication from replace-after-check to an exclusive same-volume hard-link
  operation. Export temporary artifacts are removed on ordinary failure and `Ctrl+C`.
- Added best-effort owner-only directory/file modes for consent, SQLite, corrupt backups, logs, and
  exports without weakening safe failure behavior on Windows.
- Consent configuration reads are bounded; corrupted or oversized records continue to be backed up
  and rebuilt without creating a false Terms acceptance.
- HTTP responses are decoded incrementally and rejected before excess chunks are materialized.
  Existing HTTPS verification, timeouts, bounded idempotent retries, authentication non-retry,
  rate-limit handling, and provider-safe exception translation remain intact.
- FMP DTO numeric parsing rejects NaN/infinity; excessive nesting, excessive root arrays, malformed
  JSON, unknown/missing fields, partial endpoint failures, and zero-security universes have explicit
  safe behavior.

### Structured diagnostics and reliability

- Added an injected event-logging port and lazy per-user JSON-lines adapter with fixed allow-listed
  scalar fields, central redaction, opaque correlation IDs, 1 MB rotation, five backups, and
  owner-only permission attempts. Demo mode remains deterministic and injects a no-write logger.
- Added opaque correlation IDs that connect generic user-facing `E_INTERNAL` errors to safe local
  diagnostics. Diagnostic exception metadata contains the exception type and bounded traceback
  frame names only, never exception messages, source text, locals, raw commands, command arguments,
  HTTP payloads, headers, URLs, credentials, provider response bodies, or user-entered secrets.
- Unexpected command failures no longer terminate the interactive session. `Ctrl+C` during a scan
  abandons the in-flight state transition, preserves the prior immutable state, and returns control
  to the shell.
- Revalidated offline/DNS failure, timeout, invalid authentication, rate exhaustion, partial
  provider outage, malformed/missing provider data, cache corruption, interrupted export, narrow
  terminal rendering, and an empty provider universe.

### Files added

- `SECURITY_REVIEW.md`
- `src/stock_screener/application/observability.py`
- `src/stock_screener/domain/limits.py`
- `src/stock_screener/domain/text.py`
- `src/stock_screener/security/filesystem.py`
- `src/stock_screener/security/logging.py`
- `tests/test_phase9_security.py`

Phase 9 also updated the HTTP/FMP adapters, canonical/provider/domain models, filter service and
parser, shell/bootstrap/context/error boundaries, consent/SQLite/cache/export persistence,
rendering redaction, test fixtures, package metadata, contributor/security/readme documentation,
and the Phase 0/5/7 contracts that describe the affected boundaries.

## Phase 9 verification

The final gate used 64-bit CPython 3.12.13 on Windows and the repository virtual environment:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m bandit -q -r src -f txt
.venv\Scripts\python.exe -m detect_secrets scan --all-files --exclude-files '(^|[\\/])(\.venv|\.git|\.mypy_cache|\.pytest_cache|\.ruff_cache)([\\/]|$)' .
$env:PYTHONUTF8='1'; .venv\Scripts\python.exe -m pip_audit --local --cache-dir .pytest_cache\pip-audit-cache --progress-spinner off --format columns
.venv\Scripts\python.exe -m pip check
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Ruff formatting and linting passed for 118 files.
- mypy passed for 118 source/test files under the repository's strict/near-strict settings.
- pytest passed: 351 tests; 90.67% branch-aware aggregate coverage, above the 90% gate.
- Bandit 1.9.4 reported no findings after narrow, reviewed annotations.
- detect-secrets 1.5.0 returned an empty `results` object after reviewed non-secret annotations.
- pip-audit 2.10.1 found no known vulnerability in installed third-party packages. It correctly
  skipped the unpublished editable local package `stock-screener-cli 0.9.0`.
- `pip check` reported no broken requirements; the installed entry point reported `0.9.0`; the
  deterministic offline demo completed successfully without a key or network access.

## Phase 9 known limitations and residual risks

- Best-effort `chmod` cannot prove or repair Windows NTFS ACL inheritance. Platformdirs per-user
  paths remain the primary boundary; same-user processes, administrators, synchronized folders,
  reparse points, antivirus, and a compromised OS can still observe or interfere with local data.
- Compatible dependency ranges are bounded and the installed environment audited clean, but the
  project has no hash-locked release manifest, signed artifact, reproducible build, or SBOM yet.
- Python cannot reliably zero immutable secret strings; process-memory inspection and a compromised
  OS, clipboard manager, or keyring remain outside the application boundary.
- Research history has no automatic retention/disk quota and can reveal user research interests.
  History/cache/export at-rest encryption and retention remain product/privacy decisions.
- Per-request timeouts/retries are bounded, but a full screening run has no separate wall-clock
  deadline. Large licensed universes can still take a long, interruptible, bounded sequence.
- No live FMP key/account was used. Entitlements, schema drift, quotas, adjusted-data semantics,
  licensing, and redistribution need explicit manual production verification.
- Legal copy, signed distribution, enterprise proxy/custom CA policy, exchange calendars, and a
  diagnostic-bundle/retention policy remain unresolved release decisions.

See `SECURITY_REVIEW.md` for the complete finding matrix, reliability evidence, exact controls,
scanner context, and residual-risk analysis.

## Phase 8 record (historical)

Phase 8 completed the local research workflow: responsive paginated results, canonical detail
views, session sorting/columns, versioned presets and history, atomic CSV/JSON exports, and a
provider-aware normalized cache. It preserved provider independence, immutable run snapshots,
secret isolation, and the product's no-trading boundary.

## Phase 8 deliverables

### Results and detail workflow

- Application/package version advanced to `0.8.0`.
- Added `/results`, `/next`, and `/previous` with stable original ranks, page bounds, strategy
  columns, score/coverage, warnings, data watermark, current view sort, and explicit
  refreshed-versus-historical origin.
- Added deterministic `/sort <field> <asc|desc>` with canonical aliases, missing values last in
  both directions, and symbol/instrument tie-breaking. Sorting is a view operation and never
  changes the immutable result or stored rank.
- Added `/columns`, `add`, `remove`, and `reset`; required identity columns cannot be removed and
  strategy defaults remain versioned. Narrow terminals render wrapped cards with complete numeric
  strings rather than ambiguous clipping.
- Added full and sectioned `/detail` views for market, valuation, financials, technical metrics,
  and risks. Full detail exposes identity, strategy/rank, score identity/coverage/components,
  inclusion reasons, missing/stale data, warnings, provider, as-of/observed-at timestamps, and
  derivation provenance.

### Presets, history, and export

- Added versioned secret-free `PresetRecord` and `HistoryRecord` models plus inward repository
  ports, in-memory demo/test adapters, and a transactional standard-library SQLite production
  adapter in the per-user data directory.
- Added `/preset list|save|show|load|delete`. Names are case-insensitive, bounded, and reject path
  separators, traversal, Windows device names, trailing dot/space, and unsafe characters. Presets
  store the exact strategy/version, filter projections, sort, columns, limit, missing policy,
  stale policy, and universe; filters receive fresh monotonic session IDs when loaded.
  Loading over an active strategy requires explicit Yes/No confirmation and a decline preserves
  the complete active configuration.
- Every completed/partial `/run` writes a sanitized immutable inline result snapshot. Added
  `/history`, `show`, `results`, `rerun`, and `delete`; loaded snapshots are visibly historical and
  not refreshed, while reruns create new run/history IDs with current provider acquisition.
- Added `/save csv|json [safe-name]` to a fixed per-user export directory. Both schemas are
  explicit allow-list projections with source/status/timestamps and null distinct from zero. CSV
  uses UTF-8 BOM, CRLF, invariant decimals, and formula defense; JSON uses UTF-8, decimal strings,
  full observation/financial-period provenance, and NaN rejection. Writes use a same-directory
  temporary file, flush/fsync, atomic replacement, and no-overwrite behavior.
- Added an injected result-sanitization boundary before session/history/render/export sinks; it
  applies central redaction with the short-lived active credential and revalidates the canonical
  result. A canary regression proves plaintext reflections do not reach history or JSON export.

### Provider-aware cache

- Added schema-versioned SQLite cache entries keyed by provider, category, resource key, and
  adapter/fetch-plan schema. Payloads are validated canonical models only; credentials, raw HTTP
  bodies, provider DTOs, URLs, and headers are structurally absent.
- Added configurable category TTLs: security universe 24 hours, company profile 7 days, financial
  statements 24 hours, ratios 24 hours, historical prices 24 hours, and current quote 5 minutes.
  Expired entries are reported but never returned.
- Added `/cache status`, `/cache clear`, and category clear. Cache corruption is timestamp-backed-up
  and a fresh store is rebuilt; research/consent/credentials/exports are never affected.
- Wired `/run --refresh` through canonical universe/fetch requests so it bypasses compatible cache
  reads for that run and replaces successful entries without clearing unrelated resources.
- Integrated the FMP adapter with normalized universe, record-plan, statement, and bounded-history
  reuse across adapter instances, retaining adapter schema/date-bound invalidation and no-op
  defaults for isolated construction. Demo mode uses deterministic in-memory repositories/cache.

### Files added

- `src/stock_screener/domain/persistence.py`
- `src/stock_screener/application/persistence.py`
- `src/stock_screener/application/presets.py`
- `src/stock_screener/application/history.py`
- `src/stock_screener/application/results.py`
- `src/stock_screener/application/exports.py`
- `src/stock_screener/storage/repositories.py`
- `src/stock_screener/storage/exports.py`
- `src/stock_screener/utilities/names.py`
- `tests/phase8_helpers.py`
- `tests/test_results_workflow.py`
- `tests/test_phase8_persistence.py`
- `tests/test_phase8_shell.py`

Existing context/ports/session state, screening orchestration, provider cache ports/FMP adapter,
command parser/actions/dispatcher/shell, Rich renderer, bootstrap/demo, error taxonomy, package
version, existing tests, and all project contract/guidance documents were updated in place.

## Phase 8 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Ruff formatting/linting, near-strict mypy checking, the complete branch-aware pytest suite,
  editable install, and installed entry-point smoke tests passed in the final Phase 8 run.
- Pytest passed 342 tests with 90.47% branch-aware aggregate coverage, above the configured 90%
  gate.
- Installed `stockscreener --version` reported `0.8.0`; deterministic offline `--demo` completed
  without credential or network access and used only in-memory Phase 8 stores.

## Phase 8 known limitations

- Research history stores complete result snapshots inline and has no automatic retention or disk
  quota. Research database corruption fails closed rather than attempting lossy repair; cache
  corruption alone is safe to back up and rebuild automatically.
- Historical Phase 0 note resolved in Phase 11A: `/settings` now persists a page size from 5
  through 100 and safely updates the current view.
- Cache policy is category-configurable in dependency composition but has no user settings command.
  FMP caches normalized universe, record-plan results, statements, and bounded history; unsupported
  resource/category combinations remain empty rather than fabricating cache coverage.
- Export targets are intentionally restricted to the per-user export directory and never overwrite
  an existing filename. Move/copy and retention management remain the user's responsibility.
- No live FMP scan was run. Account entitlements, licensed cache/export/redistribution behavior,
  adjusted-history semantics, quotas, latency, and payload drift still require an explicit
  user-key/manual production review.

## Phase 8 completion review

- All requested slash commands have parser DTOs, use cases, renderers, structured state/errors,
  help/command contracts, and CLI tests. Invalid commands and storage/export errors do not expose
  secrets or terminate the interactive session.
- Tests cover pagination, deterministic sorting, column constraints, every detail section, safe
  preset names/traversal, preset/history round trips, rerun/snapshot distinction, export contents
  and atomic failure, cache expiry/category clear/corruption, and FMP normalized resource reuse.
- Every Phase 8 feature maps to an inward port/domain model, application service, infrastructure
  adapter, command action/dispatcher, and renderer without circular dependencies or global mutable
  application state.
- Product, architecture, command, data, provider mapping, security, testing, README, agent, and
  project-state documents were reviewed together; no blocking contradiction remains. Deferred
  product/deployment decisions remain listed separately below.

## Phase 7 record (historical)

Phase 7 completes the local technical indicator set, gives every built-in score an independent name
and version, expands match explainability/provenance, and adds a comprehensive versioned risk-rule
engine. It does not add persistent cache/history/presets/results, result-query commands, exports,
or any trading functionality. Phase 8 has not begun.

## Phase 7 deliverables

### Technical indicators and normalized history behavior

- Application/package version advanced to `0.7.0`.
- Added `local-indicators-v2`: SMA20/50/200, Wilder RSI14, absolute Wilder ATR14, ATR14 as a
  price ratio, 20-session and 252-session high breakouts, and current volume relative to the prior
  20-session mean.
- Added canonical `atr14`, observation `derivation_version`, and explicit history adjustment state.
  Local calculations accept only canonical split-adjusted OHLCV; unadjusted/unknown series,
  invalid denominators, and insufficient lookback become explicit missing observations rather
  than zero.
- Supplied trading sessions are counted without interpolation. Calendar gaps, weekends, holidays,
  and suspensions are not invented without an approved exchange calendar.
- The screening engine can derive relative volume from history when the active provider does not
  expose it directly, while retaining cheap-stage filtering before fundamental enrichment.

### Scoring, confidence, and explainability

- Added independent Momentum, Volume, Breakout, Value, Growth, and Quality score identities, each
  at score version `1.0.0`; Custom remains explicitly unscored.
- Scores remain exact-Decimal, deterministic, clamped to 0 through 100, strategy-specific, and
  non-renormalized. Missing important components reduce `score_coverage`, which is displayed and
  documented as input-coverage confidence rather than a probability.
- Score contributions now expose factor weight, normalized component value, weighted points,
  supporting metrics, availability, and explanation.
- Each match exposes passed filters, failed optional score criteria, deterministic top reasons,
  explicit missing/stale metric lists, score name/version, and per-observation provider/as-of/
  observed-at/freshness/derivation provenance.
- Rich `/run` rendering identifies the score/version and shows compact top-reason and warning codes.

### Risk warnings and contracts

- Added `risk-warnings-v1` rules for low dollar/share volume, high ATR volatility, low price,
  micro-cap size, missing financials, stale market data, negative earnings, negative free cash
  flow, high debt, overbought RSI, unavailable earnings data, and relevant provider capability
  limitations.
- Warning rules use available canonical values, remain independent from score/eligibility, carry a
  rule version, deduplicate stable codes, and never label a security safe/unsafe or imply a trade.
- Added `ANALYTICS_MODEL.md` as the exact lookback, formula, adjustment, zero/missing, score,
  explanation, threshold, and version contract. Product, architecture, command, data, provider
  mapping, security, test, README, agent, strategy, and project-state documents were aligned.

### Files added

- `ANALYTICS_MODEL.md`
- `src/stock_screener/risk/__init__.py`
- `src/stock_screener/risk/engine.py`
- `tests/test_scoring.py`
- `tests/test_risk_warnings.py`

Existing indicator, scoring, strategy, screening, domain, provider, renderer, application,
fixture, package-version, and documentation files were updated in place.

## Phase 7 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Ruff formatting/linting, mypy strict checking, the complete pytest suite, editable install, and
  installed entry-point smoke tests passed in the final Phase 7 verification run.
- Pytest passed 313 tests with 90.94% branch-aware aggregate coverage, above the configured 90%
  gate.
- Installed `stockscreener --version` reported `0.7.0`; deterministic offline `--demo` completed
  without a credential or network call.

## Phase 7 known limitations

- Score and warning thresholds are transparent initial product references, not investment
  recommendations; product/data review remains required before production release.
- Local indicators trust each provider adapter's canonical split-adjustment declaration. The FMP
  adjustment mapping still needs licensed live-data review across actual split events.
- Session-count lookbacks deliberately do not infer missing exchange sessions. Production
  intraday/session freshness still requires an approved trading-calendar source.
- General missing-financial/earnings warnings disclose what was acquired for the screen and do not
  trigger extra provider requests solely to populate warnings.
- Match explainability is available in immutable in-memory results and `/run` output, but `/detail`,
  persistent history/results, exports, presets, and persistent cache remain later phases.
- Score/risk/indicator versions are frozen in current request/match models; future persistence and
  export schemas must retain them and provide compatibility readers before becoming writable.
- No live FMP screen was run. Account entitlements, adjusted-history semantics, quotas, latency,
  licensing, and redistribution rules still require an explicit user-key/manual production review.

## Phase 7 completion review

- Numerical tests cover every indicator plus insufficient history, constant prices, zero
  denominators/volume, missing calendar sessions, unadjusted history, and deterministic provenance.
- Tests cover all six score identities/versions, exact components, score bounds, missing/stale
  confidence behavior, stable ranking, and match explanation fields.
- Every requested risk-warning family has direct rule coverage; provider limitation and stale
  behavior are tested independently from scores.
- The staged provider-independent pipeline, capability preflight, missing-data modes, negative-P/E
  behavior, secret isolation/redaction, and no-trading boundary remain intact.
- All project guidance documents were reviewed against the implementation; no blocking
  contradiction remains. Deferred decisions remain listed separately below.

## Phase 6 record (historical)

## Phase 6 deliverables

### Staged screening and auditability

- Application/package version advanced to `0.6.0`.
- Implemented capability preflight before universe acquisition, provider-safe universe prefilters, identity filtering, a first bounded market/liquidity fetch, cheap-filter elimination, survivor-only fundamental/history enrichment, fundamental filtering, technical calculation/filtering, scoring, warnings, deterministic ranking, and bounded results.
- Provider record fetches are limited to 250 symbols per batch; universe processing is bounded at 10,000. Provider errors are translated or represented as partial/data-failed results rather than ordinary zero matches.
- Added explicit candidate/filter audits distinguishing passed and failed predicates, unavailable metrics, stale metrics, failed-filter candidates, missing-data exclusions, missing-data review rows, missing-data matches, and provider data failures.
- Added run-level `exclude` (default), `include`, and `show` behavior. `include` produces warned ranked matches; `show` produces unranked review rows. Explicit filter failures always exclude.
- Immutable screening requests now freeze provider/capability version, universe, strategy ID/version, filters, missing/stale settings, sort, columns, and limit. The session holds only the latest immutable in-memory result and clears it when provider, strategy, or filters change.

### Strategies, scoring, indicators, and demo fixtures

- Added `STRATEGY_DEFINITIONS.md` and approved all seven MVP strategies at version `1.0.0`: Rapid Movers, Volume Breakout, Technical Breakout, Undervalued, Growth, Quality, and Custom.
- Each definition declares aliases, description, default filters, required broad capabilities, default sort/columns, exact factor transforms/weights, coverage target, and warning rules. Built-in scores use clamped absolute transforms, exact `Decimal`, no missing-weight renormalization, and stable score/coverage/symbol/instrument tie-breaking. Custom is unscored and symbol ordered.
- Added `local-indicators-v1` calculations for SMA20/50/200, Wilder RSI14, ATR14 as a price ratio, and 20/252-session breakout flags from canonical bounded daily history. Insufficient history is explicit missing data.
- Expanded deterministic demo records so every built-in strategy has a stable expected match while retaining missing, stale, negative-earnings, low-price, rapid-mover, and illiquid cases.
- Negative or unavailable earnings remain missing trailing P/E and cannot pass the Undervalued positive-P/E default filter.

### Interactive command behavior

- Implemented `/scan`, `/scan list [--available]`, strategy short aliases, and `/scan <strategy> [--defaults]`. Built-in defaults cannot replace active filters without case-insensitive Yes/No confirmation; a decline preserves all state. Custom retains current filters.
- Implemented `/run [--universe <id>] [--limit <1..10000>] [--missing <exclude|include|show>] [--allow-stale] [--refresh]` with typed option validation and safe nonterminating command errors.
- Rich output shows strategy versions/default filters, run ID/status/counts, ordered pipeline stage counts, ranked score/coverage/default columns, warnings, missing-data review rows, and sanitized partial diagnostics.
- `/status`, `/help`, deterministic `--demo`, command contracts, and renderer ports were updated for Phase 6.

### Files added

- `STRATEGY_DEFINITIONS.md`
- `src/stock_screener/application/screening.py`
- `src/stock_screener/application/strategies.py`
- `src/stock_screener/domain/strategies.py`
- `src/stock_screener/indicators/calculator.py`
- `src/stock_screener/scoring/__init__.py`
- `src/stock_screener/scoring/engine.py`
- `src/stock_screener/screening/engine.py`
- `src/stock_screener/screening/metrics.py`
- `src/stock_screener/strategies/definitions.py`
- `src/stock_screener/strategies/registry.py`
- `tests/test_indicators.py`
- `tests/test_screening_engine.py`
- `tests/test_screening_shell.py`
- `tests/test_strategies.py`

Existing domain screening models, provider service, application/session context, commands, shell, renderer, demo provider, bootstrap/main/version, tests, and project guidance documents were updated in place.

## Phase 6 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Ruff formatting and linting passed.
- mypy strict checking passed for all source and test files.
- pytest passed all 290 tests; branch-aware aggregate coverage was 90.27%, above the configured 90% gate.
- Editable install built and installed `stock-screener-cli 0.6.0`; `stockscreener --version` reported `0.6.0`.
- Deterministic offline `stockscreener --demo` completed successfully, selected Rapid Movers `1.0.0`, executed the local scan, and made no network or credential call.
- Automated tests remained offline and used synthetic data only; no live FMP request or real credential was used.

## Phase 6 known limitations

- Strategy `1.0.0` thresholds are transparent initial product defaults, not validated investment recommendations. Any behavior change requires a new version and updated goldens.
- The Technical Breakout MVP uses price/SMA alignment as score factors, not hidden eligibility filters, because the authorized filter grammar does not compare one metric to another.
- Provider acquisition is staged to avoid expensive enrichment for cheap-filter failures. The current provider port can cause a survivor's inexpensive quote/profile data to be requested again when a later enrichment plan is fetched; cross-plan normalized session reuse needs a future cache policy.
- Active provider, strategy, filters, capabilities, and results remain session-local. `/results`, `/detail`, persistent history/presets/cache, and CSV/JSON exports remain later phases.
- `--refresh` is accepted and capability discovery is already refreshed for each run; persistent cache-bypass behavior awaits the cache phase.
- The local indicator freshness/calendar policy uses canonical history provenance but does not yet incorporate an exchange calendar. Production intraday staleness remains unresolved.
- No live FMP screen was run. Account entitlements, universe size, quotas, history depth, latency, and licensing still require a user-key/manual production review.

## Phase 6 completion review

- Every requested pipeline stage maps to the screening engine and is represented in stage counts. Cheap filtering precedes survivor-only fundamental/history enrichment.
- Every MVP strategy has a complete versioned definition, deterministic demo golden, exact score contributions, independent warnings, default sort/columns, and capability requirements. Custom uses only active user filters.
- `/scan` and `/run` have typed parsing, state transitions, help/contract text, output, safe errors, confirmation tests, and CLI acceptance coverage.
- Missing, stale, failed filter, missing exclusion, shown missing, included missing, capability mismatch, partial provider results, stable ranking, strategy version persistence, and negative P/E behavior are covered.
- Provider-specific DTOs/fields remain inside adapters; the engine consumes only canonical ports and observations. Credentials never enter requests, results, diagnostics, history, exports, or strategy state.
- Product, architecture, command, data, FMP mapping, security, testing, README, agent, strategy, and project-state documents were reviewed. No blocking contradiction remains; unresolved decisions are listed separately below.

## Phase 5 record (historical)

## Phase 5 deliverables

### FMP adapter and canonical acquisition

- Application/package version advanced to `0.5.0`; production composition explicitly registers `demo` and `fmp`, while deterministic `--demo` registers only `demo` and remains offline.
- Added provider-owned FMP DTOs and pure mapping functions under `src/stock_screener/providers/fmp/`. Stable endpoint paths, provider aliases, authentication construction, and payload fields remain inside this adapter boundary.
- Implemented listed-stock universe retrieval, company-screener safe prefilters, profiles, batch/single quotes, ratios TTM, key metrics TTM, annual income/balance/cash-flow statements, and explicitly date-bounded full EOD history.
- Added canonical financial-period, statement, history, bounded universe page, bounded fetch request/result, fetch status, and safe partial-diagnostic models. Identity country can remain missing; no placeholder country is invented.
- Normalization preserves provider, source/retrieval timestamps, fiscal year/period/end/filing/acceptance provenance, reported currency, exact raw share/market-cap amounts, and missing reasons. FMP quote percentage points are divided by 100; TTM ratios are not. Negative/zero value-screen multiples are not treated as valid low multiples.
- `FMP_MAPPING.md` records every nontrivial endpoint, field, unit, fiscal, timestamp, currency, missingness, and non-mapping decision with current official FMP sources.

### Capabilities, efficiency, and partial results

- Extended the inward provider port with explicit account capability discovery, bounded universe/fetch DTOs, partial results, and deterministic resource cleanup. Static capabilities mean adapter support; `/provider capabilities` probes the current account and reports subscription/unverified/not-exposed limitations.
- Added safe provider-side prefilter translation only for documented semantics. `>=`, `<=`, `between`, and unsupported comparisons are retained for future canonical filtering rather than weakened into different provider predicates.
- Added bounded quote batches, a default two-worker concurrency limit, paced request starts, bounded retries and response bytes, single-quote fallback when batch access is unavailable, and independent endpoint continuation so one subscription gap does not block supported data.
- Added local cursor pagination over one validated in-memory stock-list response and an injected normalized-record cache port. The default cache is no-op; no raw payload, URL, header, or credential is persisted.
- Authentication failure is not retried. Account-limited endpoints, rate limits, malformed optional data, and server failures can produce safe partial results. A failed acquisition is never represented as zero matches.
- FMP usage is explicitly `unavailable` because no current stable usage endpoint was found in official documentation; no quota is guessed.

### Security and command surface

- FMP authentication uses only the HTTPS `apikey` header. The key is retrieved at the provider boundary from keyring or explicitly labeled ephemeral session memory and never enters a URL, command argument, configuration, fixture, exception, diagnostic, cache, export, or history.
- Added response-size enforcement to the common HTTP client and retained mandatory TLS verification, explicit timeouts, read-only methods, no redirects, sanitized errors, bounded transient retries, and authentication non-retry.
- Added `/provider probe <symbol>` as the optional manual integration command. It requires an explicitly selected provider and securely stored key, validates one ticker, renders only canonical counts/identity/partial diagnostics, and performs no screen, ranking, recommendation, persistence, or trade.
- `/provider capabilities` now distinguishes offline demo capabilities from key/account-specific discovery and lists limitation reasons plus affected canonical metrics.

### Files added

- `FMP_MAPPING.md`
- `src/stock_screener/domain/market_data.py`
- `src/stock_screener/providers/cache.py`
- `src/stock_screener/providers/fmp/__init__.py`
- `src/stock_screener/providers/fmp/models.py`
- `src/stock_screener/providers/fmp/mapping.py`
- `src/stock_screener/providers/fmp/adapter.py`
- `tests/fixtures/fmp/profile.json`
- `tests/fixtures/fmp/quote.json`
- `tests/fixtures/fmp/ratios.json`
- `tests/fixtures/fmp/key_metrics.json`
- `tests/fixtures/fmp/income.json`
- `tests/fixtures/fmp/balance.json`
- `tests/fixtures/fmp/cash_flow.json`
- `tests/fixtures/fmp/history.json`
- `tests/fixtures/fmp/stock_list.json`
- `tests/test_fmp_provider.py`

Existing ports, domain observations/providers/stocks/errors, demo provider, HTTP client, provider service/registry, commands, shell, renderer, bootstrap, package exports/version, tests, and project guidance documents were updated in place. No licensed FMP response or real credential is committed.

## Phase 5 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\ruff.exe check .
.venv\Scripts\mypy.exe src tests
.venv\Scripts\pytest.exe -q
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Editable install built and installed `stock-screener-cli 0.5.0`.
- Ruff formatter check reported all 81 Python files already formatted; Ruff lint passed.
- mypy strict checking reported no issues in 81 source/test files.
- pytest passed all 251 tests in 2.04 seconds in the final Windows verification run.
- Branch-aware coverage was 90.96%, exceeding the configured 90% minimum.
- Installed `stockscreener --version` reported `0.5.0`; deterministic offline `--demo` completed successfully without an FMP call or credential.
- No live FMP request was run because no real key was supplied. The opt-in manual path is `/provider select fmp`, `/apikey set`, then `/provider probe <symbol>`.

## Phase 5 known limitations

- FMP endpoint entitlements, quotas, history depth, latency, and payload availability remain account/plan dependent. Capability discovery reports the observed account result but itself consumes API calls.
- Automated verification uses only synthetic minimized fixtures. A user-key manual smoke and licensed-response review remain necessary before a production release.
- The adapter supports the documented fields recorded in `FMP_MAPPING.md`; additive fields are ignored and breaking provider schema changes require an adapter schema/version review.
- `forward_pe` is unsupported because no direct current stable FMP field was documented. `sma20`, RSI, ATR, and breakout flags await an authorized indicator phase; they are not approximated.
- FMP's nonstandard/minor-unit currency codes are not converted without an explicit conversion definition. Affected currency metrics remain missing with an explicit reason.
- The listed-stock response is cached only in process memory and locally paginated. Persistent cache retention, migrations, expiry, and disk limits remain undecided.
- `/usage` cannot report FMP quota counts from a stable API and labels values unavailable. Users must consult their FMP dashboard.
- Provider selection remains session-local. Keyring credentials may persist, but active provider, capability snapshots, and probe results do not.
- Screening, strategy ranking, results, exports, presets, history, and trading remain unavailable. The application never routes, simulates, or recommends trades.

## Phase 5 completion review

- Every requested FMP capability maps either to an implemented stable endpoint, a canonical model, and mocked contract coverage, or to an explicit unavailable limitation. No requested field is fabricated.
- `/provider probe` has defined parsing, credential/state requirements, complete/partial/failed output, sanitized errors, help text, renderer behavior, and CLI tests. Existing provider/key commands remain aligned with `COMMAND_SPEC.md`.
- Provider fields terminate inside `providers/fmp/`; missing remains missing rather than zero; percentage, raw-unit, fiscal-period, timestamp, and currency mappings are documented in `FMP_MAPPING.md`.
- All automatic tests are offline. The only live integration path requires explicit provider selection and secure user key entry.
- Product, architecture, command, data, security, testing, README, agent, mapping, and project-state documents were reviewed against the Phase 5 implementation. No blocking contradiction remains. Unresolved product decisions are listed separately below.

## Phase 4 record (historical)

## Phase 4 deliverables

### Provider architecture and capabilities

- Application/package version advanced to `0.4.0`.
- Added canonical `ProviderDescriptor`, `ProviderCapabilities`, `ProviderFeature`, `ProviderUsage`, `CredentialValidation`, and `CapabilityAssessment` models.
- Added the inward-owned read-only `MarketDataProvider` protocol covering descriptor/capabilities, security universe, normalized records, credential validation, and usage.
- Added explicit immutable `ProviderRegistry` composition with duplicate/ID validation, case-insensitive lookup, and safe typo suggestions; there is no import-time self-registration.
- Added `ProviderService` and immutable `SessionState.active_provider_id` selection. Selecting or inspecting a provider compares every enabled canonical filter metric to its capability report without fetching market data or deleting filters. The same `ensure_filter_compatibility` preflight is available to stop a future expensive scan with `E_CAPABILITY_METRIC`.
- Implemented structured translation for unknown/not-selected provider, unavailable metrics, missing credentials, credential-store/input, authentication, timeout, rate-limit, and sanitized provider request failures. Unexpected adapter exceptions never cross with their message/context.

### Secure credentials and redaction

- Added opaque `SecretValue`; `str`/`repr` are always `[REDACTED]`, validation rejects empty/oversized/control-character input, and reveal is restricted to credential/provider boundaries.
- Added `KeyringCredentialStore` using the `keyring` API with application/provider namespacing and set/replace/get/remove operations. It stores no user credential in configuration, `.env`, JSON, YAML, TOML, SQLite, source, fixtures, history, or exports; tests use synthetic redaction canaries only.
- Added `CredentialManager` with OS-keyring priority and an explicitly labeled `EphemeralCredentialStore` fallback. Ephemeral keys exist only in process memory, replace safely, and disappear at exit; no plaintext-file fallback exists.
- Added distinct `CommandReader.read_secret` input using `getpass` in the real terminal. `/apikey` rejects all inline/trailing values before prompting and never echoes a secret.
- Added recursive `SecretRedactor` masking sensitive keys, exact active credentials, URL/base64 encodings, bearer/credential-shaped text, exception strings, opaque secret objects, and control characters before future sinks.
- `/apikey set` replaces an existing key and records `stored-unverified`; `/apikey test` reports canonical `valid|rejected|not-required`; `/apikey remove` deletes the selected-provider credential without touching consent or research state.

### Demo provider and HTTP foundation

- Added deterministic offline `demo` provider with all 40 canonical metric capabilities, all eight broad provider features, fixed usage, no API-key requirement, and nine synthetic records covering ordinary, low-priced, rapid-mover, undervalued, growth, missing-metric, stale-metric, negative-earnings, and illiquid cases.
- All demo observations retain canonical values, provider/as-of/observed-at provenance, and explicit missing/stale state. Negative earnings produce missing trailing P/E rather than a misleading negative low-P/E value.
- Added `ProviderHttpClient` using HTTPX with clean HTTPS-only base URLs, mandatory TLS verification, explicit connect/read/write/pool timeouts, disabled redirect following, relative paths, and read-only methods.
- Transient timeout/connection/408/selected-5xx/429 responses retry with bounded attempts/backoff; `Retry-After` is bounded. Authentication and nontransient failures are never retried. Error messages contain no URL, response body, header, key, or chained transport exception.
- HTTP transport and sleeper are injected; all tests use `MockTransport` and make no live network call.

### Interactive commands

- Implemented `/provider`, `/provider list`, `/provider select <name>`, `/provider capabilities`, `/apikey set`, `/apikey remove`, `/apikey test`, and `/usage` with exact argument validation, help entries, safe Rich rendering, and nonterminating structured errors.
- `/status` now identifies the session's active provider. Filter add/edit commands immediately display active-provider capability compatibility.
- Deterministic `--demo` now exercises provider listing/selection, filter capability checks, provider capabilities, fixed usage, status, Terms, and exit without credentials, network, or user-configuration writes.

### Files added

- `src/stock_screener/domain/credentials.py`
- `src/stock_screener/domain/providers.py`
- `src/stock_screener/application/credentials.py`
- `src/stock_screener/application/provider_registry.py`
- `src/stock_screener/application/providers.py`
- `src/stock_screener/providers/base.py`
- `src/stock_screener/providers/registry.py`
- `src/stock_screener/providers/demo.py`
- `src/stock_screener/providers/http.py`
- `src/stock_screener/security/credentials.py`
- `src/stock_screener/security/redaction.py`
- `tests/provider_fakes.py`
- `tests/test_providers.py`
- `tests/test_credentials_security.py`
- `tests/test_http_client.py`
- `tests/test_provider_shell.py`

Existing context, ports, commands, readers, shell, renderer, bootstrap, package exports/version, tests, and project guidance documents were updated in place. No real provider endpoint, provider field map, licensed payload, brokerage dependency, or trade path was added.

## Phase 4 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

- Editable install completed successfully; the installed `stockscreener --version` reported `0.4.0`, and the deterministic `stockscreener --demo` smoke test exited successfully.
- Ruff formatted/checked all 74 files and reported no lint violations.
- mypy reported `Success: no issues found in 74 source files` under the repository's strict configuration.
- pytest collected and passed all 231 tests in 1.79 seconds on Windows.
- Coverage was 93.73%, exceeding the configured 90% minimum.

## Phase 4 known limitations

- Only the deterministic demo provider is registered. No real endpoint, authentication scheme, licensed universe, API field normalization map, pagination/batching, or live entitlement discovery is implemented.
- Provider selection and ephemeral credentials are intentionally session-local. Keyring credentials can persist, but the application stores no credential metadata or active provider in consent/configuration.
- Capability reports are static; authenticated/dynamic entitlements and strategy/display/history-depth planning remain later work.
- `/apikey test` does not automatically delete rejected keys. Provider-specific validation, revocation guidance, and key-format checks must be decided with the first real adapter.
- The HTTP foundation deliberately supports only read-only `GET`/`HEAD`, no proxy/custom-CA policy, no token bucket, and no cancellation-aware asynchronous transport yet.
- Demo records are synthetic and intentionally sparse; they validate provider/domain boundaries but do not implement `/run`, screening, ranking, results, cache, history, presets, or exports.
- Native Windows Credential Manager integration still requires isolated platform CI/manual validation; automated tests inject mock keyring and memory stores.
- Legal review, production packaging/signing, CMD/Windows PowerShell 5.1 packaged smoke, persistence/retention, and broader diagnostics remain unresolved.

## Phase 3 deliverables (historical)

### Domain and observation models

- Application/package version advanced to `0.3.0`; Python remains 3.12+ and the Terms version remains `2026-07-21`.
- Added `src/stock_screener/domain/observations.py` with immutable `MetricObservation`, exact typed values, provider/as-of/observed-at provenance, `AVAILABLE`/`MISSING`/`STALE`/`ERROR` freshness, and canonical missing-data reasons. Missing values remain `None`; zero remains a real value.
- Added `src/stock_screener/domain/stocks.py` with `SecurityIdentity`, `MarketSnapshot`, `FundamentalMetrics`, `TechnicalMetrics`, and `StockRecord`, including field-to-observation-name validation.
- Added `src/stock_screener/domain/filters.py`, `screening.py`, and `warnings.py` with `FilterCondition`, AND-only request metadata, `ScreeningRequest`, `ScreeningResult`, `ScreeningMatch`, and `RiskWarning`. These are validated snapshots only and do not execute a scan.

### Metric registry and filter language

- Added `src/stock_screener/filters/registry.py` as the authoritative immutable registry for all 40 requested MVP fields. Every entry defines canonical name, aliases, display name, category, type, unit, allowed operators, valid/recommended range guidance, required provider capability, and null handling.
- Added `src/stock_screener/filters/parser.py` with allow-listed operators, exact `Decimal`/integer parsing, optional `$`, `%` and `K`/`M`/`B`/`T` normalization, type/operator/range validation, bounded input, NaN/Infinity rejection, and no dynamic evaluation.
- Added `src/stock_screener/filters/evaluator.py` with pure three-state predicate evaluation. Missing, stale, invalid, and negative P/E observations cannot silently pass; active conditions combine with conservative `AND`.
- Canonical aliases and typo corrections cover examples including `marketcap`, `revenuee`, and `relative_volum`. Nested `AND`/`OR`/`NOT` and parenthesized syntax is reserved for a future expression layer and explicitly rejected in Phase 3.

### Interactive commands and session state

- Added immutable `FilterService` transitions for atomic add/edit/remove/reset. IDs are stable and monotonic (`F1`, `F2`, ...); edits retain IDs and removals/resets do not cause reuse within a session.
- Implemented `/filter add`, `/filter edit <id>`, `/filter remove <id>`, `/filter reset`, `/filters`, `/fields`, and `/fields <category-or-field>` in the reusable command registry and Rich shell.
- Commands are case-insensitive, preserve inert text values, keep the session alive after structured errors, show normalized units/warnings, and label the active combination as `AND`.
- Command input is capped at 4096 characters, rejects control characters, uses `shlex` only as an in-process tokenizer, and never invokes `eval`, `exec`, a shell, or dynamic Python expressions.
- Deterministic demo mode now exercises help, filter normalization/listing, field discovery, status, Terms, and exit without network, credentials, or user-configuration writes.

### Files added

- `src/stock_screener/domain/observations.py`
- `src/stock_screener/domain/stocks.py`
- `src/stock_screener/domain/filters.py`
- `src/stock_screener/domain/screening.py`
- `src/stock_screener/domain/warnings.py`
- `src/stock_screener/application/filters.py`
- `src/stock_screener/filters/registry.py`
- `src/stock_screener/filters/parser.py`
- `src/stock_screener/filters/evaluator.py`
- `tests/test_domain_models.py`
- `tests/test_metric_registry.py`
- `tests/test_filter_parser.py`
- `tests/test_filter_service.py`

Existing context, command, shell, ports, rendering, entry-point, error, package-export lists, tests, and project guidance documents were updated in place. No provider adapter or provider payload mapping was added.

### Contracts and test boundaries

- `COMMAND_SPEC.md` now defines the exact Phase 3 filter/field syntax, output, state effects, and structured errors while retaining later command contracts.
- `DATA_DICTIONARY.md` mirrors the 40 canonical registry names, Phase 3 observation envelope, typed condition schema, canonical ratio rules, and reserved future expression shape.
- `ARCHITECTURE.md`, `SECURITY_MODEL.md`, `TEST_STRATEGY.md`, `SPEC.md`, `AGENTS.md`, `README.md`, `SECURITY.md`, and `CONTRIBUTING.md` were aligned with the Phase 3 boundary.
- Added model invariant, registry completeness/alias/correction, parser normalization/validation/hostile-input, evaluator, immutable state, registry dispatch, Rich shell, and deterministic demo coverage.

## Phase 3 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

Final verified results:

- Editable distribution metadata/version: `stock-screener-cli 0.3.0`.
- Ruff formatter: all 58 Python source/test files formatted; formatter check passed.
- Ruff linter: all checks passed.
- mypy strict checking: no issues in 58 source/test files.
- pytest: 176 passed in 1.24 seconds.
- Branch-aware coverage: 94.15%, above the configured 90% minimum.
- Installed entry point: `stockscreener 0.3.0`; the deterministic consent/help/filter/fields/status/terms/exit demo completed with status 0 and made no network or credential call.

## Phase 3 known limitations

- No market-data API, provider adapter, capability discovery at runtime, credential entry/storage, network transport, screening pipeline, strategy registry/scoring, result view, persistence beyond Terms consent, cache, history, presets, or exports is implemented.
- Active filters and their monotonic ID counter are session-local and intentionally reset when the process exits; `/filter reset` does not persist or modify presets.
- Provider capability identifiers and financial definitions are registry metadata only until reviewed provider mappings exist. Apparently similar fundamentals may not yet be comparable across providers.
- Ratio input treats both `15` and `15%` as 15 percentage points (`0.15`) by the established command contract; rendering always shows the canonical interpretation.
- Nested boolean expression models/grammar are only a documented extension boundary. Phase 3 supports one flat `AND` list and rejects `AND`, `OR`, `NOT`, and parentheses in a condition.
- The packaged Terms text still lacks confirmed legal review; any change requires a version increment and re-consent.
- Dedicated CMD, Windows PowerShell 5.1, packaged wheel/executable, and abrupt-process consent-write CI remain future verification work.

## Phase 2 deliverables (historical)

### Terms and consent

- Application/package version advanced to `0.2.0`; current local Terms version is `2026-07-21`.
- `src/stock_screener/resources/terms.txt` — packaged local Terms displayed by `/terms`.
- `src/stock_screener/domain/terms.py` — validated immutable Terms, consent, load-result, and recovery models.
- `src/stock_screener/application/consent.py` — version comparison and acceptance orchestration using injected store and clock ports.
- `src/stock_screener/cli/consent.py` — first-run disclaimer, exact consent prompt, case-insensitive `Yes`/`Y` and `No`/`N` parsing, invalid-input retry, and safe reject/cancel behavior.
- Consent persistence contains exactly `accepted`, `terms_version`, and timezone-aware ISO-8601 `accepted_at`; it contains no personal information, application version, Terms digest, path, provider data, or secret.
- A current accepted record bypasses repeat prompting; a different Terms version requires new acceptance. Rejection/cancellation writes no false record.

### Configuration persistence

- `ApplicationSettings` now includes the platformdirs per-user configuration directory.
- `src/stock_screener/storage/configuration.py` — UTF-8 JSON consent store using a same-directory temporary file, flush, `fsync`, and `os.replace` atomic replacement.
- Missing configuration is a valid unaccepted default.
- Malformed or schema-invalid configuration is moved to `config.corrupt.json` (or the next numbered name) when practical, then rebuilt from unaccepted defaults without crashing.
- If backup is blocked, the corrupt source is preserved and defaults are used in memory. Read/write failures become safe structured application errors.
- Deterministic demo mode uses an injected in-memory consent store and makes no user-configuration write.

### Interactive shell

- `src/stock_screener/commands/dispatcher.py` now contains an immutable reusable registry, per-command help metadata, argument handlers, and nearest-name suggestions without import-time registration.
- `src/stock_screener/commands/parser.py` normalizes command names case-insensitively, ignores surrounding whitespace, safely tokenizes quotes, and never invokes a system shell.
- Implemented commands: `/help`, `/help <command>`, `/terms`, `/status`, `/clear`, and `/exit`.
- Unknown commands suggest a registered command when sufficiently similar; unknown input itself is not echoed. Command parse/handler errors return to the prompt.
- `/status` displays only non-sensitive application, Terms, mode, provider, and feature-availability state.
- Rich rendering includes disclaimer, full Terms, consent/recovery messages, dynamic help, and status views using literal text rather than user markup.

### Contracts and documentation

- `SPEC.md`, `COMMAND_SPEC.md`, `DATA_DICTIONARY.md`, `SECURITY_MODEL.md`, and `TEST_STRATEGY.md` were aligned with abbreviated consent responses, the three-field consent schema, `/terms`, `/status`, corrupt recovery, and command suggestions.
- `README.md` and `AGENTS.md` now describe the Phase 2 behavior and invariants.
- `pyproject.toml` includes packaged Terms resources.

### Phase 2 tests added or expanded

- `tests/helpers.py` — fixed UTC clock, deterministic readers, local Terms, contexts, and shell factory.
- `tests/test_bootstrap.py` — platformdirs production composition, no-write demo store, and UTC system clock.
- `tests/test_consent.py` — affirmative/negative variants and mixed case, invalid retry, first/repeated/changed-version launch, rejection, cancellation, corrupt recovery, exact schema/timestamp, and read/write failure behavior.
- `tests/test_configuration.py` — defaults, same-directory atomic replacement, temporary cleanup, failed-replace preservation, unique corrupt backups, blocked backup, and structured read errors.
- Existing main, command, shell, model, package, and reader tests were updated for version `0.2.0`, the consent gate, registry normalization, detailed help, `/terms`, `/status`, and suggestions.

## Phase 2 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands used:

```powershell
.venv\Scripts\python.exe -m pip install "setuptools>=75"
.venv\Scripts\python.exe -m pip install --no-build-isolation -e .
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

Final verified results:

- Editable distribution metadata/version: `stock-screener-cli 0.2.0`.
- Ruff formatter: all 45 Python source/test files formatted.
- Ruff linter: all checks passed.
- mypy strict checking: no issues in 45 source/test files.
- pytest: 73 passed in 0.94 seconds.
- Branch-aware coverage: 97.63%, above the configured 90% minimum.
- Installed entry point: version and deterministic consent/help/status/terms/exit demo completed with status 0.

## Phase 2 known limitations

- The packaged local Terms text is functional product copy but has not been represented as legally reviewed text; any content change must increment the Terms version and trigger re-consent.
- Only `/help`, `/terms`, `/status`, `/clear`, and `/exit` are registered. Provider, credential, screening, filtering, result, export, preset, and history commands remain unavailable.
- The JSON consent record is intentionally not encrypted because it contains only a boolean, Terms version, and timestamp. Credentials must never be added to it.
- Corrupt backups are retained locally and have no automated cleanup policy yet.
- There is no generic settings repository, application logging/redaction pipeline, or diagnostic bundle yet.
- Dedicated CMD, Windows PowerShell 5.1, abrupt-process atomicity, and packaged wheel/executable CI remain future verification work.
- Production packaging/signing and update verification remain undecided.

## Phase 1 deliverables

### Package and executable

- `pyproject.toml` — Python 3.12+ package metadata, runtime/development dependencies, `stockscreener` entry point, and pytest/Ruff/mypy/coverage configuration.
- `src/stock_screener/__init__.py`, `__main__.py`, `main.py`, `bootstrap.py`, and `py.typed` — version, process/module entry points, composition root, and typing marker.
- `src/stock_screener/application/` — validated immutable settings/session models, central injected application context, terminal port, and command outcome models.
- `src/stock_screener/commands/` — typed models, shell-independent parser, and dispatcher for `/help`, `/clear`, and `/exit`.
- `src/stock_screener/domain/errors.py` — stable structured application exception categories and safe command errors.
- `src/stock_screener/cli/` — interactive/deterministic readers and graceful command loop with Ctrl+C and EOF handling.
- `src/stock_screener/rendering/terminal.py` — Rich banner, help, safe errors, interruption messages, clearing, and shutdown rendering.
- `src/stock_screener/filters/`, `screening/`, `strategies/`, `providers/`, `indicators/`, `security/`, `storage/`, and `utilities/` — importable package boundaries only, with no future-phase behavior.

### Repository and contributor files

- `.gitignore` — excludes Python/build/tool caches, local environments, secrets, databases, logs, diagnostics, and exports.
- `.env.example` — non-secret variable names only (`NO_COLOR` and `STOCKSCREENER_LOG_LEVEL`); no API-key variables or values.
- `README.md` — Phase 1 status, installation, execution, demo, and quality commands.
- `SECURITY.md` — private reporting guidance and project security invariants.
- `CONTRIBUTING.md` — environment, architecture, scope, security, and verification expectations.

### Tests added

- `tests/conftest.py`
- `tests/test_package.py`
- `tests/test_main.py`
- `tests/test_readers.py`
- `tests/test_commands.py`
- `tests/test_shell.py`
- `tests/test_models_and_errors.py`

The tests cover package import, entry-point metadata, version/startup behavior, deterministic demo mode, `/help`, `/clear`, `/exit`, unsupported and malformed commands, immutable state, structured exceptions, end-of-input, and keyboard interruption.

## Phase 1 verification

Verification environment: Windows, CPython 3.12.13, repository-local `.venv`.

Commands run from the repository root:

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m ruff format .
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m mypy src tests
.venv\Scripts\python.exe -m pytest
.venv\Scripts\stockscreener.exe --version
.venv\Scripts\stockscreener.exe --demo
```

Final results:

- Ruff formatter: 34 Python files unchanged on the final pass.
- Ruff linter: all checks passed.
- mypy strict checking: no issues in 34 source/test files.
- pytest: 30 passed in 0.66 seconds.
- Branch-aware coverage: 96.89%, above the configured 90% minimum.
- Installed entry point: `stockscreener 0.1.0` version output and deterministic offline demo both completed with exit status 0.

## Phase 1 known limitations at completion

This section is retained as historical Phase 1 state; the Terms and command-shell limitations listed here were addressed by Phase 2.

- Only `/help`, `/clear`, and `/exit` are implemented. `/help` topics are limited to those commands.
- `/exit --yes` is accepted for command-contract compatibility, but confirmation/dirty-session behavior awaits settings and persistence work.
- Terms acceptance is not implemented because final legal copy remains unresolved; the Phase 1 shell exposes no provider, credential, screening, result, or history functionality.
- HTTPX, keyring, and platformdirs are declared as the approved baseline. Only platformdirs is used; no network or credential-store call exists.
- Platform-specific application directories are resolved but are not created and receive no writes.
- Provider adapters, capability detection, filters, indicators, strategies, scoring, cache, persistence, exports, logging/redaction, and API-key collection are absent.
- The installed executable was smoke-tested in the current PowerShell environment. Dedicated CMD, Windows PowerShell 5.1, and packaged-artifact CI remain future verification work.
- No production packaging/signing format or automated CI workflow has been selected.

## Phase 0 record

Phase 0 produced product, command, data, security, test, and architecture contracts only. It was completed on 2026-07-21 before the Phase 1 scaffold began.

## Phase 0 deliverables

- `SPEC.md` — product scope, flows, requirements, exclusions, acceptance criteria, component traceability, unresolved product decisions.
- `ARCHITECTURE.md` — layered boundaries, package design, domain models, provider port/capabilities, pipeline, scoring, caching, rate limits, errors, logging, Windows constraints.
- `COMMAND_SPEC.md` — exact syntax plus input, output, state, and error behavior for every required slash command.
- `DATA_DICTIONARY.md` — canonical metrics/units, observation envelope, CSV/JSON schemas, preset/history/settings/consent schemas.
- `SECURITY_MODEL.md` — threat model, credential lifecycle, transport, redaction, local-data and input/output controls.
- `TEST_STRATEGY.md` — test boundaries, command matrix, provider contracts, strategy goldens, schemas, security, performance, Windows matrix.
- `AGENTS.md` — repository guardrails and implementation conventions for later phases.
- `PROJECT_STATE.md` — this phase record.

## Completion review

### Requirement-to-architecture confirmation

Every MVP feature is mapped in `SPEC.md` section 9. The key paths are:

- consent -> CLI consent gate and consent/settings repository;
- slash commands -> CLI lexer/parser/dispatcher and application use cases;
- provider/key -> provider and credential ports/adapters;
- filters/AND -> canonical metric catalogue, filter AST/validation/evaluator;
- strategies/ranking -> strategy registry and generic scoring/ranking services;
- reasons/warnings -> explanation and risk-rule services;
- export/presets/history -> separate versioned ports and repositories;
- no trading -> explicit product, dependency, command, model, and security boundary.

### Command-contract confirmation

`COMMAND_SPEC.md` defines syntax, accepted input, success output, state effects, and stable error behavior for `/help`, `/terms`, `/status`, `/scan`, all `/filter` forms, `/filters`, `/fields`, `/run`, `/results`, `/detail`, `/sort`, `/columns`, `/preset`, `/save`, `/history`, `/provider` (including the Phase 5 probe), `/apikey`, `/usage`, `/cache`, `/settings`, `/clear`, and `/exit`. Common grammar, confirmations, units, state prerequisites, cancellation, and unsupported boolean syntax are also defined.

### Contradiction review

The documents were reviewed against these invariants:

- CPython 3.12.x, Windows 10/11, CMD and PowerShell are consistent throughout.
- Default filter combination is AND; nested AND/OR/NOT is a reserved extension boundary and is rejected by the MVP CLI.
- Missing is null/status and never zero; stale retains its value and explicit status.
- Potentially stale values carry provider and as-of provenance through observation envelopes and exports.
- Provider-specific fields terminate in adapters and cannot enter engine/strategy/scoring contracts.
- Credentials live only in OS keyring/Windows Credential Manager or explicitly labeled ephemeral process memory; all file/database/export schemas forbid keys.
- Filters determine eligibility; scoring ranks; warnings remain separate and cannot be canceled by score.
- Runs freeze strategy, capabilities, filters, freshness, and universe/data timestamps for reproducibility.
- No document introduces trade execution or brokerage connectivity.

No blocking contradiction was found. Deferred choices are listed below rather than silently assumed.

## Unresolved decisions for later phases

1. Decide the production FMP plan, licensed universe, permitted local caching/export/redistribution, and manual/live contract-test policy.
2. Obtain legal review of the packaged Terms/privacy/non-advice copy and define any re-consent policy beyond mandatory version changes.
3. Decide production signing, installer/update delivery, reproducible dependency locking/SBOM, and
   whether an official release publishes the verified wheel, a signed standalone bundle, or both.
   Phase 10 supports standard Python packaging and an optional unsigned developer bundle.
4. Define automatic retention, per-store disk limits, cache cleanup scheduling, and any future
   migration framework beyond the approved stdlib `sqlite3` schema-version boundary.
5. Define exchange/trading calendar and fiscal taxonomy sources.
6. Define enterprise proxy/custom CA support and whether local non-secret data gets optional encryption.
7. Set precise process exit codes and diagnostic bundle behavior.
8. Define a versioned U.S. common-stock universe, canonical provider/local technical metric basis,
   metric-specific freshness profiles, and currency-safe scale-free score validation before
   changing the frozen `1.0.0` strategy/score contract.

## Risks before later-phase implementation

- FMP licensing, quotas, historical depth, entitlement-specific fields, and redistribution terms may force universe, cache, and export scope changes.
- Capability probes consume calls and can themselves be rate-limited. The current process-local
  five-minute provider/credential-generation cache reduces repetition, but its TTL remains a
  conservative operational default rather than an entitlement-specific market-data guarantee.
- Batch quote access may be plan-gated. The bounded single-quote fallback preserves functionality but can increase call consumption materially.
- Public provider schemas can drift. Keep provider contract fixtures minimized, version adapter mappings, and review failures before accepting new aliases.
- The full stock-list is held in process memory for local pagination; production memory/refresh limits need measurement against the selected licensed universe.
- Fundamental definitions differ by provider; without reviewed mappings, apparently comparable ratios may not be comparable.
- Strategy `1.0.0` definitions are transparent and golden-tested, but need product/data review before being presented as production defaults.
- Windows Credential Manager, signing, installer/update delivery, and isolated packaged-artifact CI
  still affect the production release and upgrade path.
- Intraday freshness depends on exchange calendars, provider delay, and market state; a simplistic TTL would mislabel data.
- Scores use absolute versioned transforms, but match populations, component availability, and
  coverage can change when provider/account data coverage changes; preserve frozen snapshots and
  display score coverage.
- CSV exports opened in spreadsheets present formula-injection and locale risks; retain canonical JSON as the lossless format.
- Local history/results can reveal research interests even without credentials; retention/privacy defaults need an explicit decision.
- Same-user processes, synchronized folders, antivirus, and Windows file locks can still interrupt SQLite/export operations; retain transactional/atomic fault tests and surface safe retry guidance.

## Next phase gate

Do not begin another product phase until the user explicitly authorizes it. Production FMP
licensing/plan and redistribution rights, legal review, retention/disk policy, exchange calendars,
optional local-data encryption, enterprise transport, signed distribution/update design,
dependency locking/SBOM, and broader Windows CI remain unresolved and must not be silently inferred
from Phase 11A. The implemented preference allow-list is not a general retention, transport, or
security-settings framework.
