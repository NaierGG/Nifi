# Nifi Security Model

## 1. Scope and security objectives

The application is a local, single-user, read-only market-data client. Its primary secrets are provider API credentials. Its sensitive local data includes screening history, presets, result snapshots, logs, and exported files, which may reveal research interests.

Objectives:

- require current Terms acceptance before functional use;
- keep API keys out of process arguments, terminal echo, ordinary files, caches, histories, exports, logs, and error messages;
- restrict provider operations to read-only data retrieval;
- preserve integrity and provenance of screening inputs/results;
- fail closed on unsupported capabilities, invalid data, or missing required observations;
- make destructive local maintenance explicit and scoped;
- avoid presenting informational output as trading advice.

The application does not claim to protect a credential from an administrator, malware running as the same user, a compromised provider, a debugger attached to the process, or a fully compromised OS.

## 2. Assets and trust boundaries

Assets:

- provider API keys and temporary authentication material;
- Terms consent record;
- normalized/cached market and fundamental observations;
- presets, history, saved result snapshots, settings, and exports;
- strategy definitions and application binaries;
- operational logs and correlation IDs.

Trust boundaries:

1. Terminal/user input -> CLI parser and non-echoing secret prompt.
2. Application -> Windows Credential Manager.
3. Application/provider adapter -> remote provider over TLS.
4. Provider payload -> normalization/validation boundary.
5. Application -> local SQLite/filesystem/export destination.
6. Application events -> redaction processor -> log sink.

Raw provider data is untrusted. Symbols, company names, classifications, error text, and headers must be treated as data, not terminal control sequences, commands, SQL, paths, or format strings.

## 3. Threats and controls

| Threat | Primary controls | Residual risk |
|---|---|---|
| API key exposed in command history/process list | `/apikey` never accepts inline value; non-echoing prompt; no environment-variable key by default | Clipboard and terminal software may still observe paste/input |
| Key written to plaintext disk | OS keyring/Windows Credential Manager adapter; labeled ephemeral-memory fallback only; repository schemas forbid secrets; tests scan outputs/storage | OS credential store is accessible to the logged-in identity and administrators |
| Key leaked in logs/errors | Central redaction before sinks; allow-listed fields; no raw HTTP bodies/URLs/headers; safe error models | Novel encoded secret shapes require regression tests |
| Malicious provider text injects terminal controls/formulas | Strip/escape control sequences; table renderer treats strings literally; CSV formula-injection defense | Spreadsheet import behavior varies |
| Network interception | HTTPS only, certificate/hostname verification, modern TLS through supported client, no “disable verify” setting | Compromised CA/host remains out of scope |
| Provider payload/schema corruption | Strict DTO validation, bounds/type checks, normalization errors, coverage thresholds | Semantically wrong upstream data may pass validation and is disclosed by provenance |
| SQL injection/corruption | Parameterized queries, migrations, transactions, integrity checks; no SQL from commands | Local file tampering by same user/admin |
| Path traversal/overwrite | Fixed per-user export directory, validated filename stem, no overwrite, same-directory exclusive publication, no provider-derived filename, Windows reserved-name checks | Same-user processes can still alter exported files after creation |
| Denial via rate limits or huge universe | Capability planning, pagination/batch/response bounds, paced request starts, per-request timeouts/retries, total run budget, row limits, cancellation | Provider outages and an in-flight request can still delay fresh results until its shorter HTTP timeout |
| Unauthorized trading | No brokerage dependency, port, command, order model, or outbound trade endpoint; architecture/security tests enforce boundary | User may independently act on information |
| Strategy definition tampering | Immutable code definitions and exact strategy/analytics versions recorded with each run; signed distribution decision pending | Unsigned development installs can be modified locally |
| Sensitive history exposure | Per-user app-data permissions, minimal sanitized schema, retention/clear commands | Same-user processes and copied exports can read data |
| Terms bypass | Consent gate occurs before the interactive shell; accepted boolean and exact packaged Terms version are checked on startup | Local code/data tampering out of scope without signed packaging |

## 4. Credential lifecycle

### 4.1 Entry

- `/apikey set` invokes a terminal non-echoing input primitive and replaces an existing active-provider key; `/apikey remove` deletes it.
- A credential value is never accepted as a slash-command argument, process argument, configuration value, preset, stdin redirection, or generic setting.
- The UI warns that pasting can be observable by clipboard managers and rejects empty/obviously malformed input using only local structural rules.
- The key exists as an immutable secret value for the shortest feasible scope. Python cannot guarantee memory zeroization; code must avoid copies, interpolation, repr, and long-lived storage.

### 4.2 Storage

- Production Windows storage uses the OS keyring/Windows Credential Manager via a narrow `CredentialStore` port.
- Target name is namespaced by application and provider, for example `StockScreener/provider/<provider-id>`. User-visible output never includes secret data or hashes/fragments.
- Local SQLite/config stores only credential status and validation time, not a retrievable credential ID if that would reveal account metadata.
- File-based plaintext fallback is prohibited. If the OS keyring is unavailable, the application may hold the new key only in an explicitly labeled, process-local ephemeral store that is lost on exit. It never serializes that fallback.

### 4.3 Use, rotation, deletion

- The application retrieves the key immediately before adapter authentication/request construction and does not add it to shared context.
- Auth headers and signed URLs are created inside the provider/transport boundary.
- `set` replaces the stored credential atomically where the backend supports it and reports
  `stored-unverified`; explicit `/apikey test` reports `valid|rejected` without automatically
  deleting or retrying the credential. FMP validates against a bounded profile request; Massive
  validates against a one-row active-reference request. Both expose only canonical validation
  state, and credentials are isolated by provider ID.
- The latest explicit `valid|rejected` state is process-local metadata tied to an opaque credential
  generation. It contains no secret fragment, is not persisted, and is invalidated by key
  replacement or removal. An inconclusive retest clears an older result back to
  `stored-unverified`; a later process also correctly begins at `stored-unverified`.
- `remove` accepts no key/provider argument, removes only the visibly selected provider credential,
  invalidates credential validation metadata, and does not delete user research data.
- Provider-side revocation remains the user's responsibility and is documented.

## 5. Authentication and transport

- HTTPS is mandatory for provider endpoints. Redirects to non-HTTPS or unexpected hosts are rejected.
- Certificate and hostname validation cannot be disabled through user settings.
- Timeouts are mandatory. Retries follow the bounded idempotent policy in `ARCHITECTURE.md`.
- Authentication failures are not retried automatically and never echo upstream bodies that may reflect credentials.
- Provider base URLs are adapter constants/validated configuration, not arbitrary slash-command URLs.
- The FMP key is sent in the HTTPS `apikey` header. The Massive key is sent in the documented
  HTTPS `Authorization: Bearer` header. Neither is put in a URL query string. `/provider probe`
  retrieves the active provider's key through the credential port and never accepts secret
  command arguments.
- HTTP response bytes, symbol counts, batch sizes, concurrency, retries, and history date ranges are bounded. Account 403/429/5xx bodies are never rendered or logged.
- Ambient `HTTP_PROXY`, `HTTPS_PROXY`, and `ALL_PROXY` settings are deliberately ignored by the
  provider client. Enterprise proxy support, authenticated proxies, custom enterprise certificate
  stores, and certificate pinning require an explicit validated policy; no insecure bypass is
  permitted.

## 6. Logging and redaction standard

Default log level is `info`, with no raw request/response bodies, full URLs/query strings, HTTP authorization headers, credential-store payloads, CLI secret input, provider account IDs, or result row dumps.

The Phase 9 log pipeline:

1. Components emit structured events with allow-listed scalar fields.
2. A redaction processor recursively normalizes keys and replaces values for names matching `api_key`, `apikey`, `token`, `secret`, `authorization`, `cookie`, `signature`, and provider-declared secret aliases.
3. It replaces exact active credential values if present and sanitizes credential-shaped query parameters and URL user information.
4. It removes terminal control characters and bounds field/message length.
5. Only then may an event reach console/file sinks.

Production diagnostics are lazy per-user UTF-8 JSON Lines, rotate at 1 MB with five backups, and
attempt owner-only file/directory modes. Event context is a fixed scalar allow-list. Ordinary
command text and arguments, raw exception messages, source lines/locals, result rows, HTTP
metadata/bodies, and provider payloads are not event fields. Unexpected errors show an opaque
correlation ID; the log stores only exception type and bounded filename/line/function frames.
Demo mode uses a no-write event sink.

Redaction marker is `[REDACTED]`; do not retain secret length or prefix/suffix. Correlation IDs are random and contain no user/provider data. User errors show stable safe messages. Tracebacks are disabled in normal mode; a developer diagnostic bundle remains sanitized and requires explicit opt-in.

Security tests use canary secrets in commands, adapter failures, URLs, headers, nested exceptions, provider payloads, and persistence fields, then assert the canary and common encodings never appear in terminal output, logs, exports, history, cache metadata, or exception strings.

Before a completed screening result enters session state, rendering, history, or export, an injected
result-sanitizer recursively applies the central redactor with the short-lived active credential.
This masks exact/plain/encoded credential reflections, credential-shaped assignments, bearer text,
and control characters, then revalidates the canonical `ScreeningResult` schema.

## 7. Local data protection

- Use the per-user local application-data directory with user-only access where Windows supports it; detect and warn on unexpectedly broad ACLs.
- Research and provider-cache SQLite databases are separate, transactional, schema-versioned stores. Credentials are absent. Research corruption fails closed; cache corruption is timestamp-backed-up and rebuilt because cache content is replaceable.
- CSV/JSON exports use owner-restricted temporary files in the fixed per-user export directory,
  flush and sync content, then publish through an exclusive same-volume hard link that cannot
  replace an existing target. A `finally` cleanup removes temporary artifacts after ordinary
  failures or Ctrl+C.
- Presets, history, cache payloads, and exports are sanitized by construction via explicit models/projections, not generic session serialization.
- Cache entries contain validated normalized values/provenance, adapter schema identity, and expiry, not HTTP headers, raw payloads, URLs, account data, or credentials.
- Exports are sensitive research artifacts. Phase 8 does not accept arbitrary paths or network destinations; users remain responsible for copies moved elsewhere.
- Default retention and optional at-rest encryption for history/cache/results remain unresolved. Credential security does not depend on database encryption.

## 8. Input/output safety

- Never invoke a shell to parse or execute slash commands.
- Use a typed lexer/parser, a 4,096-character/128-token command bound, 32-character tickers,
  64-character local names, 100 active filters, 10,000 results, numeric/date bounds, allow-listed
  metric/operator/setting names, and prepared SQL statements. Consent JSON is read through a
  16,384-character cap. Provider fetches and response arrays/decoded bytes are separately bounded.
- Provider/user strings are stripped of C0/C1 terminal controls, surrogate controls, and invisible
  Unicode formatting characters before rendering. Hyperlink escapes are disabled unless explicitly safe.
- CSV text beginning with spreadsheet formula trigger characters is neutralized as specified in `DATA_DICTIONARY.md`.
- JSON serialization disallows NaN/Infinity and escapes control characters.
- Phase 8 accepts only preset names and export filename stems, never directories. Separators, traversal, Windows device names, trailing dot/space, and invalid characters are rejected; provider values cannot select paths.

## 9. Consent and safe product behavior

- Consent text is packaged and versioned. Stored acceptance is valid only when its boolean is true and its version exactly matches the packaged Terms version; any Terms content change requires a version change.
- Phase 11A preferences are a separate fixed-path, bounded, validated JSON document containing
  only interaction mode, page size, exit confirmation, number format, hint visibility, language,
  explicit default/user sources, and the one-time mode-selection marker. It cannot contain credentials,
  provider state, filters, results, history, command text, or arbitrary paths. Atomic replacement,
  corrupt/oversized backup recovery, best-effort owner permissions, and in-memory demo/test
  composition apply.
- Run-scoped fetch memoization accepts canonical provider results only and is discarded when the
  run ends. Credentials, authentication state, URLs, request headers, and raw payloads are
  structurally absent from its keys and values.
- The monotonic total run budget records only its configured duration and sanitized stage name in
  errors/diagnostics. It does not reveal query, credential, provider body, or result-row data.
- Before consent, only Terms rendering, Yes/No input, basic accessibility rendering, and exit are available. Provider and credential services are not invoked.
- Declining exits normally and does not store acceptance.
- Output contains a concise informational-use notice and data timestamp/limitations. Risk warnings remain distinct from match scores.
- Score confidence means available input-weight coverage only. Warning messages describe observed
  rule conditions and must never label a security safe/unsafe, imply suitability, or recommend a
  transaction. Provider limitations and missing/stale source timestamps remain visible in match
  explainability.
- There is deliberately no trade/order/brokerage domain model, adapter port, command, or export instruction. Dependency and network tests reject known brokerage/order packages/endpoints if introduced accidentally.

## 10. Security incident and failure behavior

- Suspected credential exposure: stop further provider calls, display credential revocation/rotation guidance, and avoid repeating suspected material.
- Credential-store failure: do not fall back to plaintext. A new credential may use only the clearly disclosed ephemeral session store; a failed deletion never claims that an inaccessible keyring credential was removed.
- Persistence corruption: preserve the file for recovery, stop writes, create no destructive repair automatically, and provide a correlation ID.
- TLS validation failure: stop and provide safe clock/certificate remediation; never offer a disable-verification flag.
- Redaction failure detected in tests or diagnostics blocks release.

## 11. Security decisions required before implementation/release

1. Signing, installer/update verification, and reproducible hash-locked release model. Phase 10
   verifies standard Python packaging and an optional unsigned PyInstaller one-folder build only.
2. Enterprise proxy and custom CA support.
3. Default retention and whether non-secret local databases need optional DPAPI-backed encryption.
4. Exact Terms/privacy text and export privacy warning.
5. Provider-specific key formats, secret aliases, endpoint allow-lists, and revocation instructions.
