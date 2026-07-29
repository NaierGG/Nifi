# Phase 9 Security and Reliability Review

## Original Phase 9 baseline

- Review date: 2026-07-22
- Scope: complete repository source, tests, synthetic FMP fixtures, configuration, local
  persistence/export paths, provider transport, dependency metadata, and terminal rendering
- Runtime reviewed: 64-bit CPython 3.12.13 on Windows
- Result: complete; no open critical or high-severity finding
- Application version at this baseline: `0.9.0`

This review did not use a live market-data key, upload repository content to a scanning service, or
exercise a trading path. Automated provider tests remained offline and used HTTPX mock transports.
`pip-audit` made advisory/package-metadata lookups only.

## Nifi 1.4.0 engineering delta review

Review date: 2026-07-29. The Guided editor, localization, screening deadline, session-scoped fetch
reuse, dependency constraints, CI/release automation, packaging changes, and module decomposition
were reviewed against the Phase 9 security boundaries.

- The Guided Custom editor reuses the bounded parser and immutable `FilterService`; it does not
  evaluate expressions, execute shell input, or create a second validation path.
- Preferences schema 2 adds only an allow-listed `en|ko` language value. Atomic fixed-path storage,
  bounded reads, corruption recovery, owner-permission attempts, and the prohibition on secrets
  remain unchanged.
- Fetch reuse is scoped to one run and stores only canonical normalized records, statements, and
  histories. Cache identity and values contain no credential, authorization header, URL, raw
  provider body, export field, or diagnostic text.
- The monotonic run budget is bounded to `1..3600` seconds and checked between provider/screening
  stages. Expiry produces the sanitized `E_RUN_DEADLINE` cancellation path, preserves prior
  immutable state, and does not publish a misleading partial history snapshot.
- `.pip-audit-cache/` was removed from version control. Security commands now consistently exclude
  virtual environments, VCS data, tool caches, build trees, and generated artifacts without
  excluding application source or committed fixtures.
- Release automation builds unsigned artifacts truthfully, generates a CycloneDX SBOM, and creates
  a draft release only. It does not publish to PyPI, add credential material, weaken TLS, or grant
  an unapproved license. `LICENSE_PENDING.md` records that no public license is granted.
- Final delta verification passed with **499 tests and 90.14% branch-aware coverage**. Ruff and
  mypy passed; Bandit produced no findings; detect-secrets returned an empty `results` object;
  pip-audit found no known third-party dependency vulnerability; and pip check reported no broken
  requirements.

Residual risk: the deadline cannot preempt a synchronous provider request already in progress, so
the existing shorter HTTP transport timeout remains the inner bound. Constraints improve
repeatability but are not hash-locked, Windows artifacts remain unsigned, the SBOM is not signed,
and no live paid-provider account was used.

## Nifi 1.3.0 multi-provider delta review

Review date: 2026-07-28. The added Massive adapter was checked against the same transport,
credential, normalization, cache, and terminal boundaries as FMP.

- Authentication uses only `Authorization: Bearer` on the fixed verified-HTTPS Massive host.
  Credentials never enter URLs, cache identities, provider diagnostics, history, exports, fixtures,
  or persisted validation status.
- Reference pagination accepts only a bounded HTTPS `api.massive.com/v3/reference/tickers`
  `next_url`, extracts its bounded cursor, and never follows an arbitrary provider URL.
- Universe size, page count, snapshot batches, response bytes/items, history date range, retries,
  and candidate concurrency are bounded. Optional endpoint failures produce canonical sanitized
  partial diagnostics.
- DTOs reject NaN/infinity, canonical mappings preserve missing values and timestamps, and
  non-positive valuation multiples cannot silently pass low-positive valuation filters.
- The process-local credential status contains only `valid|rejected` and an opaque generation.
  Inconclusive retests clear prior assurance, while replacement/removal invalidates it.
- Final delta verification: Bandit had no findings, detect-secrets returned no findings,
  pip-audit found no known dependency vulnerabilities, `pip check` found no broken requirements,
  and both 484-test suites passed with 90.42% branch-aware aggregate coverage.

Residual risk: no live Massive account was used. Entitlements, quota behavior, licensed data
rights, response-schema drift, and provider availability must be confirmed with the user's own
account. A valid credential is not evidence that a required paid capability is available.

## Review method and scope

The review combined manual boundary inspection, hostile-input tests, repository searches, Bandit
static analysis, detect-secrets, pip-audit, type/lint/format checks, and the complete branch-aware
test suite. The inspected threat areas were hard-coded/fixture/log secrets, exception disclosure,
path and command injection, dynamic execution/deserialization, temporary-file and permission
behavior, TLS/retries/response bounds, dependency confusion, export disclosure, denial of service,
and terminal control injection.

The review confirmed these existing controls remained intact:

- no `eval`, `exec`, shell command execution, pickle, unsafe YAML loading, brokerage dependency, or
  trade/order endpoint;
- parameterized SQLite statements and Pydantic validation of decoded JSON persistence;
- keyring-first credentials with explicit ephemeral-memory fallback and no plaintext file fallback;
- HTTPS-only provider base URLs, mandatory TLS verification, explicit timeouts, no redirects,
  read-only methods, bounded retries, and authentication non-retry;
- explicit secret-free preset/history/cache/export projections and result redaction before sinks;
- fixed export directory, validated local names, JSON NaN rejection, and CSV formula defense.

## Findings and remediation

| ID | Severity | Finding | Remediation and evidence | Status |
|---|---|---|---|---|
| P9-01 | Medium | The architecture required structured logging, but no local logging sink existed. | Added an injected, lazy per-user JSON-lines logger with fixed scalar fields, central redaction, opaque correlation IDs, 1 MB rotation and five backups. Demo mode injects a no-write sink. Unexpected errors show only `E_INTERNAL` plus the correlation ID; logs retain exception type and bounded frame metadata, not exception messages/source/locals. Canary and rotation tests pass. | Closed |
| P9-02 | Medium | HTTP response length was checked after HTTPX had materialized the body, allowing excess memory use and weak decompression-bomb resistance. | Responses are now streamed and decoded incrementally; reading stops above the configured byte limit. FMP also caps JSON array roots at 100,000 items and translates excessive nesting/recursion as malformed data. A counting-stream test proves unread chunks are not consumed. | Closed |
| P9-03 | Medium | Export publication checked existence before `os.replace`, leaving a same-user time-of-check/time-of-use overwrite race; Ctrl+C could leave a temp file. | Export publication now uses an exclusive same-volume hard link after flush/fsync. It cannot replace an existing target, and a `finally` block removes the temporary artifact after errors or Ctrl+C. Existing-target, injected failure, traversal, and interruption tests pass. | Closed |
| P9-04 | Medium | Text redaction removed C0 controls but not C1 escape controls or invisible bidirectional/format characters. | Added central untrusted-text normalization for C0/C1, surrogate-control, and Unicode format characters. Canonical identity/provider diagnostic fields and the redactor use it before terminal/log sinks. Direct adversarial tests cover ESC, C1 CSI, and bidirectional override text. | Closed |
| P9-05 | Low | Active filters and command token count had no independent collection bound; corrupt consent JSON could be read without a small-record cap. | Central limits now enforce 4,096 command characters, 128 tokens, 100 filters, 32-character tickers, 64-character local names, 10,000 results, 250-symbol provider fetches, 10,000 history bars, and a 16,384-character consent read. Request and persistence models repeat relevant limits so alternate entry paths cannot bypass them. | Closed |
| P9-06 | Low | CSV formula defense examined only the first character. | Formula triggers are checked after leading spaces/tabs/newlines, while preserving the original value behind the defensive apostrophe. Regression coverage uses leading whitespace. | Closed |
| P9-07 | Low | Local files relied only on inherited filesystem permissions. | Consent, database, log, export directory, temporary file, final export, and corrupt-cache backup paths now attempt owner-only modes (`0700` directories, `0600` files) without weakening Windows behavior when mode changes are unsupported. Platformdirs per-user locations remain the primary Windows boundary. | Closed with residual risk |
| P9-08 | Low | Generic unexpected failures could escape the shell, and several adapter translations intentionally discarded errors without an explanatory audit record. | The shell and startup boundary now translate unexpected failures to generic correlation-ID errors and safe structured diagnostics. Provider/keyring translations continue to raise outside their handlers so Python does not retain a secret-bearing `__context__`; narrow Bandit suppressions document this intentional security behavior. | Closed | <!-- pragma: allowlist secret -->
| P9-09 | Informational | Secret/static scanners initially reported command-action strings, a synthetic invalid basic-auth URL, the `pass` predicate outcome, and deliberate exception-discard handlers. | Each item was manually reviewed. Narrow inline annotations identify non-secret command/test strings and the non-password predicate value; targeted Bandit suppressions exist only where raising outside the handler prevents retention of a secret-bearing exception context. Final Bandit and detect-secrets results are clean. | Closed |

No hard-coded production secret, licensed provider payload, plaintext credential store, disabled TLS
verification, uncontrolled network retry loop, command execution primitive, unsafe deserializer, or
credential-bearing export/history/cache/log field was found.

## Reliability verification

| Scenario | Verified behavior |
|---|---|
| No internet / DNS or connection failure | HTTPX connection errors retry only to the configured bound, then become safe retryable `E_PROVIDER_REQUEST`; no transport message or URL crosses the boundary. |
| Timeout | Explicit connect/read/write/pool timeouts; bounded retry followed by `E_PROVIDER_TIMEOUT`. |
| Invalid API key | 401/403 authentication failures are not retried and do not reflect response content. |
| Quota exhaustion | 429 honors a clamped `Retry-After`, uses bounded attempts, then becomes `E_PROVIDER_RATE_LIMIT`. |
| Partial provider outage | Independent optional FMP endpoints preserve normalized successful data and emit canonical partial diagnostics. |
| Malformed/extra/missing provider fields | Malformed roots/constants/nesting fail safely; additive unknown DTO fields are ignored by declared policy; missing values remain explicit missing observations, never zero. |
| Oversized provider response | Declared and decoded streamed byte limits plus bounded JSON array roots. |
| Cache corruption | Corrupt cache is timestamp-backed-up and rebuilt; corrupt research storage fails closed. |
| Interrupted export | The complete target is never partially visible; temporary artifacts are removed on Ctrl+C. |
| Ctrl+C during scanning | The in-flight state transition is abandoned, the prior immutable state remains, and the shell continues. |
| Terminal resize/narrow output | Existing 40- and 120-column renderer tests verify wrapped cards and complete numeric text without unmarked truncation. |
| Provider returns zero stocks | Produces a valid completed result with zero universe/matches, not a provider failure or fabricated row. |
| Unexpected internal failure | Session continues with a generic error and opaque correlation ID; diagnostics contain safe type/frame metadata only. |

## Input and storage limits

- command: 4,096 characters and 128 parsed tokens;
- ticker: 32 characters;
- preset/export stem: 64 characters, no separators/traversal/reserved device names;
- active/persisted/run filters: 100;
- returned result limit and universe page: 10,000;
- one provider fetch: 250 unique symbols;
- FMP decoded response: 25,000,000 bytes; JSON root: 100,000 items;
- canonical historical series: 10,000 bars;
- consent JSON read: 16,384 characters;
- log event string field: 1,000 characters; redactor text: 4,000 characters;
- local log rotation: 1,000,000 bytes with five backups.

## Tooling and commands used

All commands ran from the repository root. Scanner versions installed in the repository virtual
environment were Bandit 1.9.4, detect-secrets 1.5.0, and pip-audit 2.10.1.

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

## Verification evidence

- Ruff formatter check: 118 files already formatted.
- Ruff lint: passed with no findings.
- mypy strict/near-strict check: passed for 118 source/test files.
- pytest: 351 passed; 90.67% branch-aware aggregate coverage, above the 90% gate.
- Bandit: zero reported findings after narrow reviewed suppressions.
- detect-secrets: empty final `results` object after narrow reviewed non-secret annotations.
- pip-audit: no known vulnerabilities in installed third-party packages. The editable local
  `stock-screener-cli 0.9.0` package was correctly skipped because it is not published on PyPI.
- pip check: no broken requirements.
- installed entry point: version `0.9.0`; deterministic offline demo completed successfully.

## Residual risks

1. Windows `chmod` cannot prove or repair NTFS ACL inheritance. Data relies on platformdirs
   per-user locations; same-user processes, administrators, synchronized folders, antivirus, and
   reparse points remain able to observe or interfere. A future packaged release should inspect
   Windows ACLs explicitly.
2. Dependencies use a generated CPython 3.12 constraints file and release automation generates a
   CycloneDX SBOM, but neither is hash-locked or signed. Direct dependencies are public,
   unambiguous packages and the current environment audited clean; signing, attestations, and
   update verification remain release decisions.
3. Python cannot reliably zero immutable secret strings. Same-user malware, debuggers, clipboard
   managers, a compromised OS/keyring, and process-memory inspection remain out of scope.
4. Screening history has no automatic retention/disk quota and can reveal research interests.
   Logs are bounded, but history/cache/export privacy and optional at-rest encryption remain policy
   decisions.
5. A separately enforced monotonic total run deadline now stops work between bounded screening
   stages. It cannot preempt a synchronous provider request already executing, so a single call is
   still bounded by its explicit per-request timeout/retry policy.
6. No live FMP key/account test was run. Entitlements, provider schema drift, quotas, adjusted-data
   semantics, licensing, and redistribution behavior require an explicit manual production review.
7. The Terms and non-advice copy, signed distribution format, enterprise proxy/custom CA support,
   exchange calendars, and diagnostic-bundle policy remain unresolved product/release decisions.
