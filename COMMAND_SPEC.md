# Nifi Interactive Command Specification

## 1. Command language

Commands are entered inside the running application. They are not passed to CMD or PowerShell for evaluation.

General grammar:

```text
command-line := "/" command-name *(SP argument)
argument     := option | token | quoted-token
option       := "--" name ["=" value] | "--" name SP value
quoted-token := DQUOTE *(escaped-char | nonquote-char) DQUOTE
escaped-char := "\\\"" | "\\\\" | "\\n" | "\\t"
```

- Commands and option names are case-insensitive; strategy IDs, preset names, symbols, paths, and values preserve case where relevant.
- Whitespace separates tokens. Double quotes group spaces. Empty quoted text is allowed only where the command permits it.
- Unknown options, duplicate singleton options, missing values, malformed quotes, and trailing unexpected arguments are errors.
- Phase 3 `/filter` comparison operators are exactly `=`, `!=`, `<`, `<=`, `>`, `>=`, and `between`, restricted by metric type. Additional operators remain future extensions.
- Numeric suffixes: `K`, `M`, `B`, `T` for counts/currency; `%` is required or strongly preferred for percentage-point input. A bare value for a ratio metric is interpreted as percentage points and the normalized interpretation is echoed before saving (for example `15` -> `15%` -> `0.15`). Currency values use the instrument/reporting currency unless a metric explicitly has a base currency.
- Dates are ISO `YYYY-MM-DD`; timestamps are ISO 8601. Duration values use `m`, `h`, `d` (for example `30m`, `7d`).
- Destructive or secret-affecting actions prompt for confirmation unless `--yes` is explicitly supported. Those command confirmations use full `Yes` or `No` responses unless their command contract states otherwise. The startup Terms gate separately accepts `Yes`/`Y` and `No`/`N`, case-insensitive.
- Success output contains a stable summary line. Errors contain `[CODE] message`, a suggested correction when possible, and no traceback unless a developer diagnostic mode is explicitly enabled.

### 1.1 Interactive command palette

The production interactive reader uses `prompt_toolkit` behind `CommandReader`; deterministic
demo/test readers remain unchanged. `/` opens the registered command list with bounded
descriptions. Up/Down navigate candidates while the palette is open and bounded in-memory command
history otherwise. Tab completes, Enter selects a highlighted candidate, Escape closes the
palette, and Ctrl+Space reopens it. Prefix and fuzzy matching never changes command parsing or
execution semantics.

Context comes only from a local immutable snapshot prepared before each command prompt:

- `/scan` uses the strategy registry;
- `/provider select` uses registered provider descriptors;
- `/filter` uses its registered subcommands, `/filter add` uses the metric registry, and the next
  token uses that metric's allowed operators;
- `/detail` uses tickers in the current immutable result;
- `/preset load|show|delete` uses locally stored preset names;
- `/settings set` uses the preference allow-list and validator vocabulary;
- `/save` uses `csv|json`;
- `/sort` and `/columns add|remove` use canonical result fields.

Typing never invokes a provider or external API. Candidate count, description length, command
length, and in-memory history are bounded; candidate text is terminal-sanitized. No arbitrary path
completion exists. `/apikey` commands are not retained in history and credentials remain exclusive
to `read_secret`. Numbered choices and confirmations use a separate reader session and therefore do
not pollute slash-command history. The palette is a non-floating row above the prompt; its black
background and selected-row highlight extend across the full available terminal width. Failure to
initialize the enhanced reader falls back to the basic line reader.

## 2. State and common behavior

The prompt displays the selected provider, strategy, active-filter count, and whether results exist, subject to width. Commands that require state fail without changing state:

- provider required: `/run`, provider-backed `/usage`;
- strategy required: `/run`, `/preset save`, and `/columns reset`; filters may be defined first;
- result required: `/results`, `/next`, `/previous`, `/detail`, `/sort`, and `/save`;
- credential required: provider validation and `/run` when provider requires authentication.

On successful `/run`, the immutable result snapshot becomes current and a sanitized history record
is written. Changing provider, strategy, filters, or loading a preset clears the current session
result; its independently persisted history snapshot remains available. Loading historical results
labels them `Historical snapshot; not refreshed`; rerunning creates a new run/history ID.

## 3. Commands

### `/start`

Syntax:

```text
/start
```

Input: no arguments. Output: a three-step numbered workflow: registered data source, compatible
screening goal, then human-readable default-condition review. A credential-required live provider
must obtain a key through the non-echoing secret reader and validate it before the strategy menu is
shown. Account-aware capabilities disable unsupported strategies with a reason. A rejected key
offers direct hidden replacement, validation retry, another registered data source, Demo fallback
when registered, or cancellation without nesting the initial key-entry prompt. Accidental
leading/trailing clipboard whitespace is removed before secure storage; no key fragment, length,
store identifier, or upstream response body is displayed. `0` cancels and explicit back choices
return to an earlier step. Availability uses the same broad-feature, default-filter metric,
identity, and history-derived metric rules as run preflight. When no strategy is compatible, all
strategies remain visible and disabled with human-readable gaps; if a registered Demo exists,
option `8` switches to it and resumes strategy selection without a network call. Cancellation
explains that the prior immutable session is restored while an API key already stored by an
explicit secure action is not deleted. Running uses the existing screening service and immutable
result snapshot, first showing a scan-start status. Post-run choices show compact results, focused
detail, or finish the review; zero matches never offer or fabricate a ticker. The wizard commits
validated replacement state only; cancellation, Ctrl+C, provider failure, or credential failure
preserves the prior session state (credential storage itself remains an explicit independent
secure action). Errors use existing provider, credential, capability, screening, and persistence
codes. No generated slash-command text is executed.

Selecting Custom opens a numbered editor before condition review. Its categories, fields, labels,
operators, normalization, and errors come from the authoritative metric registry and existing
filter parser/service. Users can add, edit, remove, or reset flat `AND` conditions and must retain
at least one valid condition before continuing. Cancelling the editor restores the complete
pre-wizard filter state.

### `/home`

Syntax:

```text
/home
```

Input: no arguments. Output: active provider/readiness, strategy/version, filter count, latest
result count and refreshed/historical origin, page size, missing-data mode, stale-data setting,
and at most five contextual next actions when enabled. It never displays credentials, credential
store identifiers, local paths, or raw exceptions. No state change.

When the persisted interaction mode is Guided, application startup enters a numbered Home loop
after the banner. It offers new screen, result browsing/detail when results exist, Advanced mode,
and exit. Returning Guided users therefore do not fall through to an unexplained slash prompt.

### `/help`

Syntax:

```text
/help
/help <command>
```

Input: optional registered command name, with or without a leading slash. Output: all currently registered commands or exact usage and behavior for one command. Errors: `E_HELP_TOPIC` for an unknown topic, including a nearest-command suggestion when sufficiently similar. No state change. Metric metadata is available through `/fields`.

### `/terms`

Syntax:

```text
/terms
```

Input: none. Output: the complete packaged local Terms of Use and current Terms version. Errors: unexpected arguments produce `E_COMMAND_PARSE`. It does not change or renew acceptance and displays no personal or credential information.

### `/status`

Syntax:

```text
/status
```

Input: none. Output: application version, current Terms version and accepted state, execution mode, provider state, and screening availability. It does not display local paths, acceptance timestamp, personal information, credentials, or secret fragments. Errors: unexpected arguments produce `E_COMMAND_PARSE`. No state change.

### `/scan`

Syntax:

```text
/scan
/scan list [--available]
/scan <strategy-id>
/scan <strategy-id> --defaults
```

Input: one canonical strategy ID or Phase 6 alias: `rapid` -> `rapid-movers`, `volume` -> `volume-breakout`, `breakout` -> `technical-breakout`, `value` -> `undervalued`, plus `growth`, `quality`, and `custom`. With no argument, show current strategy and description. `list` shows versions and active-provider availability using required features and default-filter metrics; history-derived metrics are compatible only when both historical-price and technical-input features exist. `--available` hides incompatible entries. Selecting a built-in loads its versioned defaults. If active filters exist, confirmation is mandatory before they are replaced; a decline preserves the complete prior state. Custom has no defaults and retains current filters without confirmation. `--defaults` makes replacement intent explicit but does not bypass confirmation. Output: selected ID/version and the inspectable active filters. Exact definitions are in `STRATEGY_DEFINITIONS.md`. Errors: `E_STRATEGY_UNKNOWN`, `E_CONFIRMATION_DECLINED`, or provider errors while computing an availability list. Current active-filter compatibility is frozen and enforced by `/run` before universe acquisition as `E_CAPABILITY_METRIC`.

### `/filter add`

Syntax:

```text
/filter add <field> <operator> <value>
/filter add <field> between <lower> <upper>
```

Examples:

```text
/filter add price <= 5
/filter add market_cap >= 500M
/filter add roe >= 15%
/filter add price between 1 10
/filter add exchange = NASDAQ
/filter add sector != Financials
```

Input: a canonical field or registered alias, one type-compatible operator, and exactly one operand (two for `between`). `$` is optional for currency values; `%`, `K`, `M`, `B`, and `T` follow the unit rules above. Null handling is fixed to `exclude`. Output: a monotonic session ID (`F1`, `F2`, ...), canonical field, normalized value/unit, range warnings when applicable, and `Combination: AND`. At most 100 filters may be active. Errors: `E_FILTER_METRIC` with a safe correction when available, `E_FILTER_OPERATOR`, `E_FILTER_VALUE`, `E_FILTER_RANGE`, `E_FILTER_LIMIT`, or `E_FILTER_GROUP_UNSUPPORTED`. Validation is atomic and does not require a provider or strategy.

### `/filter edit`

Syntax:

```text
/filter edit <filter-id> <field> <operator> <value>
/filter edit <filter-id> <field> between <lower> <upper>
```

Input: an existing ID plus one complete replacement condition. IDs are case-insensitive and retain their original stable value. Output: the replacement predicate, normalized value/unit, warnings, and `Combination: AND`. Errors: `E_FILTER_NOT_FOUND`, the validation errors from `add`, or `E_COMMAND_PARSE`. Atomic: invalid edits preserve the original.

### `/filter remove`

Syntax:

```text
/filter remove <filter-id>
```

Input: exactly one existing ID. Output: the removed ID and predicate. Errors: `E_FILTER_NOT_FOUND` or `E_COMMAND_PARSE`. Removal is immediate because it affects only recoverable session state; remaining IDs are not renumbered and removed IDs are not reused during the session.

### `/filter reset`

Syntax:

```text
/filter reset
```

Input: none. Output: the number of session filters removed and `Combination: AND`. The next allocated filter ID remains monotonic. Unexpected arguments produce `E_COMMAND_PARSE`. Presets and persisted data are unaffected.

### `/filters`

Syntax:

```text
/filters
```

Input: none. Output: ordered stable IDs, canonical field, operator, normalized/display values, unit, validation warnings, and `Combination: AND`. An empty list is successful and explicitly retains AND combination semantics. Unexpected arguments produce `E_COMMAND_PARSE`. No state change.

### `/fields`

Syntax:

```text
/fields
/fields <category-or-field>
```

Input: no argument, one registered category, one canonical field, or one alias. `/fields` lists all supported fields with category, type, unit, and operators. A category lists its members. A single field or alias shows canonical name, aliases, display name, category, type, unit, operators, valid/recommended ranges, range guidance, required provider capability, and null handling. Errors: `E_FIELD_QUERY` with a safe correction when available, or `E_COMMAND_PARSE` for extra arguments. No state change.

### `/run`

Syntax:

```text
/run [--universe <universe-id>] [--refresh] [--allow-stale] [--limit <1..10000>] [--missing <exclude|include|show>] [--timeout <1..3600>]
```

Input: optional provider-supported universe, refresh intent, maximum returned rows, stale permission,
run-level missing-data policy, and total run budget in seconds. `exclude` is the default and the
default budget is 300 seconds. `include` may rank an unevaluable candidate with warnings; `show`
keeps it unranked in a review table. Explicit failures exclude.
Output: frozen run/strategy/capability/analytics versions, score coverage, terminal status, pipeline
and disposition counts, ranked rows, top reasons/warnings, and sanitized diagnostics. A completed
or partial run writes a sanitized history record and immutable result snapshot. Errors:
provider/credential/strategy missing; invalid options; unsupported capability/metric;
provider/auth/rate-limit/data/persistence errors. Preflight precedes universe acquisition. The
budget is checked at bounded pipeline boundaries. Expiry raises `E_RUN_DEADLINE` in the cancelled
category, includes only a sanitized stage name, preserves the previous immutable result, and does
not publish a partial history snapshot. An in-flight provider request remains bounded by its
shorter HTTP client timeout.

### `/results`

Syntax:

```text
/results
/next
/previous
```

Input: no arguments. `/results` shows the current page; `/next` and `/previous` move one page.
Output: strategy columns, original stable rank, score/coverage, warnings, per-row data watermark,
current sort, page range, and `refreshed|historical snapshot` origin. Below 80 columns, rows become
wrapped cards; numeric values remain complete. Errors: `E_RESULTS_NONE`, `E_PAGE_RANGE`, or `E_COMMAND_PARSE`.
Pagination and rendering never mutate the immutable snapshot.

### `/detail`

Syntax:

```text
/detail <ticker>
/detail <ticker> market
/detail <ticker> valuation
/detail <ticker> financials
/detail <ticker> technical
/detail <ticker> risks
```

Input: exact ticker from the active result and optional allow-listed section. Full output includes
identity; price/liquidity; valuation; profitability/growth/stability; technical metrics; matched
strategy/version; original rank; score identity/coverage/components; inclusion reasons;
missing/stale data; warnings; and provider/status/as-of/observed-at/derivation provenance. Section forms restrict the
observation/warning family. Historical detail is labeled not refreshed. Errors:
`E_RESULTS_NONE`, `E_RESULT_NOT_FOUND`, or `E_COMMAND_PARSE`. Raw provider payloads are never shown.

### `/sort`

Syntax:

```text
/sort <field> <asc|desc>
```

Input: a special result field (`rank`, `score`, `score_coverage`, `warnings`) or canonical/aliased
metric and an exact direction. Output: first page under the new view sort. Missing values are last
in both directions; ties end with symbol/instrument ID. Errors: `E_RESULTS_NONE`,
`E_SORT_COLUMN`, or `E_COMMAND_PARSE`. Stored ranks and snapshots do not change.

### `/columns`

Syntax:

```text
/columns
/columns add <field>
/columns remove <field>
/columns reset
```

Input: no argument to inspect or one canonical/aliased metric. `reset` restores the active
strategy's defaults. Rank/symbol are required; score/coverage/warnings are implicit metadata.
Errors: `E_STRATEGY_NOT_SELECTED`, `E_COLUMN_UNKNOWN`, `E_COLUMN_REQUIRED`,
`E_COLUMN_DUPLICATE`, or `E_COMMAND_PARSE`. Changes affect session view and future preset/export
projections, not the current run snapshot.

### `/preset`

Syntax:

```text
/preset list
/preset save <name>
/preset show <name>
/preset load <name>
/preset delete <name>
```

Input: one 1-64 character safe name, quoted when it contains spaces. Matching is
case-insensitive; original display case is retained. Names reject separators, traversal, Windows
device names, trailing dot/space, and unsafe characters. `save` inserts or updates that name.
`load` asks for Yes/No confirmation when a strategy is already active, then atomically replaces
strategy/version, filters (with new monotonic session IDs), sort, columns, result limit, missing
policy, stale policy, and universe; declining preserves all prior state. It clears the current result.
`delete` immediately removes exactly the resolved named preset. Output: list or full secret-free
preset summary. Errors: `E_STRATEGY_NOT_SELECTED`, `E_PRESET_NOT_FOUND`, `E_PRESET_INVALID`,
`E_PERSISTENCE`, or `E_COMMAND_PARSE`. Presets never contain provider credentials.

### `/save`

Syntax:

```text
/save csv
/save json
/save csv <safe-name>
/save json <safe-name>
```

Input: exact format and optional safe filename stem; no directory/path is accepted. A matching
extension may be supplied once. Without a name, `screening-<run-id-prefix>` is used. Output:
absolute per-user export path, row count, and schema version. Existing targets are not overwritten.
CSV is UTF-8 with BOM and CRLF; JSON is UTF-8 without BOM. Both include provider/source/as-of/
status fields and preserve null separately from zero. Errors: `E_RESULTS_NONE`,
`E_EXPORT_INVALID`, or `E_EXPORT_WRITE`. Same-directory temporary write, flush/fsync, and exclusive
same-volume publication ensure failure leaves no partial target or overwrite race. The active view sort/columns are projected into
the export while original stable ranks remain unchanged. API keys and raw payloads are absent.

### `/history`

Syntax:

```text
/history
/history show <id>
/history rerun <id>
/history results <id>
/history delete <id>
```

Input: no argument to list, or one exact/unambiguous UUID prefix. `show` displays execution time,
strategy/version, provider, capability version, counts, and data timestamps. `results` loads the
stored immutable snapshot without provider I/O and labels it historical/not refreshed. `rerun`
reconstructs the stored request using the current credential and exact stored strategy version,
then creates a distinct refreshed run/history ID. `delete` immediately removes exactly the
resolved history record. Errors: `E_HISTORY_NOT_FOUND`, strategy/provider/capability/credential
errors on rerun, `E_PERSISTENCE`, or `E_COMMAND_PARSE`. History commands never touch credentials,
presets, cache, or exports.

### `/provider`

Syntax:

```text
/provider
/provider list
/provider select <name>
/provider capabilities
/provider probe <symbol>
```

Input: no argument to show the active provider; `list`; exactly one registered provider name after
`select`; `capabilities`; or one validated ticker after `probe`. The production registry ships
`demo`, `fmp`, and `massive` (Massive, formerly Polygon.io). Output: active provider and safe
credential state; registry; selection plus immediate local filter preflight; an explicit account
capability report with limitations/filter gaps; or one sanitized normalized mapping summary with
`complete|partial|failed` status and diagnostics. Selection remains session-local and never
deletes incompatible filters. The demo capability report is offline. A key-required provider uses
its securely retrieved provider-specific key for `capabilities` when present; without one,
capability output explicitly reports `credential_required`. `probe` requires a stored/session key.
Neither command accepts a key argument. `probe` is the optional manual integration command and
does not run a screen, rank a security, or store history. Errors: `E_PROVIDER_UNKNOWN`,
`E_PROVIDER_NOT_SELECTED`, `E_CREDENTIAL_MISSING` for `probe`, `E_PROVIDER_AUTH`,
`E_PROVIDER_RATE_LIMIT`, `E_PROVIDER_MALFORMED`, `E_PROVIDER_REQUEST`, or `E_COMMAND_PARSE`.

### `/apikey`

Syntax:

```text
/apikey set
/apikey remove
/apikey test
```

Input: no provider/key arguments. `set` displays a numbered list built from registered providers
whose descriptors require API keys; `0` or Ctrl+C cancels without changing provider/session state.
The current production choices are FMP and Massive; Demo is omitted because it needs no key.
After selection, `set` invokes the distinct non-echoing input method and sets or replaces that
provider's key. The selected provider becomes active only after storage succeeds. Inline/trailing
arguments are rejected before the menu or secret input. If no registered provider accepts a key,
the existing selected/not-required state error is returned. The OS keyring is preferred; if
unavailable, the key is kept only in an explicitly labeled in-memory session store and is never
written to a file. `remove` and `test` continue to require an active provider; `remove` deletes its
key and `test` validates a retrieved key without retrying rejection. Output contains only numbered
public provider descriptors, provider ID, `missing|stored-unverified|valid|rejected|not-required`,
safe storage mode, and whether replacement occurred—never a key fragment, length, hash, target
name, or provider message. Errors: `E_PROVIDER_NOT_SELECTED`, `E_CREDENTIAL_NOT_REQUIRED`,
`E_CREDENTIAL_MISSING`, `E_CREDENTIAL_INPUT`, `E_CREDENTIAL_STORE`, sanitized provider errors, or
`E_COMMAND_PARSE`.

### `/usage`

Syntax:

```text
/usage
```

Input: none; uses the active provider and its safely retrieved credential only when required. Output: provider ID, quota limit/remaining/reset, retrieval timestamp, and `provider|estimated|demo|unavailable` source with absent values labeled. Errors: `E_PROVIDER_NOT_SELECTED`, `E_CREDENTIAL_MISSING`, `E_PROVIDER_AUTH`, `E_PROVIDER_RATE_LIMIT`, `E_PROVIDER_TIMEOUT`, `E_PROVIDER_REQUEST`, or `E_COMMAND_PARSE`. The deterministic demo report is offline and fixed.

### `/cache`

Syntax:

```text
/cache status
/cache clear
/cache clear <category>
```

Input: `status`, or `clear` with optional exact category: `security_universe`, `company_profile`,
`financial_statements`, `ratios`, `historical_prices`, or `current_quote`. Output: provider list,
per-category TTL/entry/expired counts and corruption-recovery notice; or exact deletion count/scope.
Clear is immediate and cache-only. Errors: `E_CACHE_CATEGORY`, `E_PERSISTENCE`, or
`E_COMMAND_PARSE`. It never touches credentials, consent, presets, history, results, or exports.

### `/settings`

Syntax:

```text
/settings
/settings get <name>
/settings set <name> <value>
/settings reset <name>
/settings reset all
/settings reset all --yes
```

Supported names are `interaction_mode` (`guided|advanced`),
`page_size` (integer 5 through 100), `confirm_exit` (`yes|no`), `number_format`
(`compact|full`), `show_next_actions` (`yes|no`), and `language` (`en|ko`). Names are
case-insensitive. English is the complete default catalog; untranslated Korean entries fall back
to English. Output is a table of effective values and `default|user` sources. Setting page size
updates the current result view without deleting filters or results. Resetting one field restores
its default; reset all requires full `Yes`/`No` confirmation unless `--yes`. Preferences persist
separately from Terms, migrate schema 1 to schema 2 by adding the English default, and cannot
contain credentials or arbitrary paths. Errors: `E_SETTING_UNKNOWN` with a close suggestion,
`E_SETTING_VALUE` with allowed values, `E_PREFERENCE_READ`, `E_PREFERENCE_WRITE`, or
`E_COMMAND_PARSE`.

### `/clear`

Syntax:

```text
/clear
```

Input: none. Output: clears the terminal using terminal APIs where possible and redraws the prompt; if unsupported, prints blank separation. It does not clear application state, cache, history, filters, or results. Unexpected args produce `E_COMMAND_PARSE`.

### `/exit`

Syntax:

```text
/exit [--yes]
```

Input: optional confirmation bypass. If a run is active, cancellation/cleanup completes first. If `confirm_exit=yes` or transient unsaved session changes exist, ask `Yes`/`No` unless `--yes`. Output: brief shutdown message; flush sanitized logs and close stores. Errors: persistence/log flush failures are warnings and use a nonzero process status only when integrity is at risk. Declining returns to prompt unchanged.

## 4. Unsupported syntax reserved for later

Parentheses, boolean keywords (`AND`, `OR`, `NOT`), and nested filter groups are rejected with `E_FILTER_GROUP_UNSUPPORTED` and guidance that MVP filters are combined with AND. The parser boundary reserves these tokens so a future expression parser can map them to `AllOf`, `AnyOf`, and `Not` nodes without changing individual predicate syntax.

## 5. Command coverage matrix

Every listed command has defined input, success output, state change, and error behavior above.
Phase 8 implements `/results`, `/next`, `/previous`, `/detail`, `/sort`, `/columns`, `/preset`,
`/save`, `/history`, and `/cache` with success, parse/state/validation, persistence, traversal,
corruption, and atomic-write coverage. Phase 11A implements `/start`, `/home`, and `/settings`,
including numbered cancellation/rollback, persisted preferences, dynamic prompts, and exit
confirmation coverage.
