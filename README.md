# Nifi

Nifi is a Windows-friendly, interactive stock research tool for Command Prompt, Windows
PowerShell 5.1, and PowerShell 7. It retrieves read-only market data, normalizes provider fields,
applies validated filters, ranks eligible securities with versioned strategies, explains matches,
shows risk and data-quality warnings, and saves local CSV or JSON snapshots.

It never places, routes, simulates, or recommends trades. Results are informational and are not
investment, legal, tax, or financial advice.

## Highlights

- Guided and advanced interaction modes, a numbered first-run workflow, state-aware prompt, and
  contextual next actions for users who do not know slash commands.
- Seven screening modes: Rapid Movers, Volume Breakout, Technical Breakout, Undervalued, Growth,
  Quality, and Custom.
- Exact-Decimal filters and scores, explicit missing/stale data, deterministic tie-breaking, and
  provider/as-of provenance.
- Local SMA20/50/200, Wilder RSI14 and ATR14, ATR percentage, high breakouts, and relative volume.
- Paginated results, sectioned detail views, presets, immutable history snapshots, and atomic CSV/
  JSON exports.
- An offline deterministic demo plus account-aware Financial Modeling Prep (FMP) and Massive
  (formerly Polygon.io) adapters.
- Keyring-first credential storage, bounded HTTPS reads/retries, terminal-text sanitization, and
  redacted rotating local diagnostics.

## Requirements

- 64-bit CPython 3.12.x (3.13 is not yet in the supported CI matrix);
- Windows 10 or Windows 11;
- Command Prompt, Windows PowerShell, or PowerShell.

## Installation

### PowerShell

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
nifi
```

If script execution policy prevents activation, activation is optional:

```powershell
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\nifi.exe
```

### Command Prompt

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -e .
nifi
```

The equivalent module launch is:

```powershell
python -m stock_screener
```

Use `nifi --version` to verify the installed command. The former `stockscreener` command remains
available as a compatibility alias and launches the same Nifi application.

## First launch

The application displays its packaged local disclaimer and asks:

```text
Do you agree to the Terms of Use? [Yes/No]:
```

Enter `Yes`/`Y` to continue or `No`/`N` to exit. Acceptance stores only a boolean, the Terms
version, and an ISO-8601 timestamp in the platformdirs per-user configuration directory. The same
Terms version is remembered; a new version requires consent again. Rejecting does not create an
acceptance record.

After acceptance, a new installation asks once whether to use Guided or Advanced mode. Guided mode
opens a persistent numbered Home screen. From there a user can start a screen, browse the current
results, open a stock, switch to the Advanced command prompt, or exit without memorizing commands.
Preferences are stored separately from the Terms record.

```text
Choose how you want to use Nifi:

[1] Guided mode
[2] Advanced mode

Select [1/2]: 1

[1] Start a new stock screen
[8] Advanced command prompt
[0] Exit Nifi
```

Returning Guided users reopen the numbered Home screen; returning Advanced users reopen the slash
prompt. Use `/start` from Advanced mode to run the same guided workflow, `/home` for a read-only
session dashboard, and `/settings` to change preferences.

## Terminal examples

The following shortened examples represent the Rich terminal output; exact wrapping depends on
the terminal width.

```text
+----------------------------- Nifi ------------------------------+
| Nifi 1.4.0                                                      |
| Read-only informational software. Market data only; no trading. |
+-----------------------------------------------------------------+

NIFI [demo | no-strategy | 0F]> /scan rapid
Loaded strategy: Rapid Movers (rapid-movers v1.0.0)
Score: Momentum Score v1.0.0
Review or edit these filters before /run.

NIFI [demo | rapid | 5F]> /run
Run COMPLETED: universe 9, evaluated 9, matched 1, returned 1
Rank  Symbol  Score  Coverage  Price  Daily change  Relative volume
1     MOVE    89.26  100.0%    $14.80 +27.0%        8.5x
```

```text
NIFI [demo | rapid | 5F | 1R]> /detail MOVE risks
Risk warnings
HIGH_VOLATILITY            ATR14 is unusually high relative to price.
MISSING_FINANCIAL_DATA     One or more core financial observations are unavailable.
EARNINGS_DATA_UNAVAILABLE  No usable earnings observation is available in this result.
```

Warnings report observed conditions and data limitations. They do not state that a security is
safe, unsafe, suitable, or a transaction candidate.

## Demo mode

Run the complete deterministic demonstration without a key, network request, or user-data write:

```powershell
nifi --demo
```

The demo uses nine fixed fictional records covering ordinary, low-priced, rapidly moving,
undervalued, growth, missing, stale, negative-earnings, and illiquid cases. It deterministically
exercises consent, Guided mode, Demo selection, a Rapid Movers scan, results, detail, Home, and a
confirmation-safe exit using only in-memory preferences/research/cache and no real user directory.

## API-key security

Start secure key setup and choose from registered providers that accept API keys:

```text
/apikey set
/apikey test
/provider capabilities
```

`/apikey set` first displays a numbered, registry-derived list of key-requiring providers. Choosing
one updates the active provider only after the key is stored successfully; choosing `0` or pressing
Ctrl+C cancels without changing provider state. The key itself is then read by a separate
non-echoing prompt. Never place a key after a slash command, in a process argument, `.env`,
configuration file, preset, history record, cache, export, or source file. Production storage uses
the operating-system keyring/Windows Credential Manager. If a secure keyring is unavailable, the
application offers only a clearly labeled in-memory session fallback; it never silently writes
plaintext.

In the enhanced terminal, API-key entry uses a dedicated password prompt: typed or pasted
characters appear only as masking marks, never as the key itself. Press Enter after pasting. This
secret prompt has no completion and no history; if it cannot initialize, Nifi falls back to the
standard terminal `getpass` implementation.

Keys, authorization headers, full URLs, provider bodies, raw command text, and result rows are
excluded from allow-listed rotating diagnostics. Central redaction runs before terminal, history,
export, and log sinks. Python and the operating system cannot guarantee protection against an
administrator, same-user malware, a debugger, clipboard monitoring, or a compromised keyring.

The production registry currently offers Financial Modeling Prep (`fmp`) and Massive, formerly
Polygon.io (`massive`), in addition to the offline Demo. Their endpoint availability, history
depth, snapshot recency, quotas, and rate limits depend on the user's provider account and may
change. `/provider capabilities` reports observed account access; `/usage` labels unavailable
information instead of guessing. Unsupported fields remain missing and incompatible filters are
identified before an expensive scan. Massive keys use the provider's documented Bearer header;
FMP keys use its documented HTTPS header. Neither key is placed in a URL.

Run `/apikey set` to choose FMP or Massive from a numbered menu, then enter that provider's key in
the separate hidden prompt. Keys are provider-specific and are not interchangeable. You can also
choose either live provider in `/start`; a missing key is requested and validated before strategy
selection. Demo remains the recommended first check when a live account does not include the
required stock-universe or fundamental endpoints.

In `/start`, live providers follow a strict order: choose the provider, enter a missing key through
the hidden prompt, validate it, discover account capabilities, and only then choose a screening
goal. A rejected key cannot reach the strategy or scan step; the user can retry, use Demo, or
cancel. The recovery panel distinguishes a provider rejection from a temporary verification
failure and offers direct hidden replacement, retry with the stored key, another registered data
source, or Demo without nesting the original key-entry menu. Accidental surrounding clipboard
whitespace is removed before secure storage. Strategies unsupported by the selected
provider/account are visibly disabled with a reason. If a valid key has no usable stock universe
or compatible screen, recovery actions are
placed before the unavailable strategy list: option `8` continues with the registered offline
Demo and option `9` returns to data-source selection, where another registered live provider can
be chosen. Cancelling `/start` restores the prior provider/strategy session, while a key already
written by the explicit secure storage step remains available and is not silently deleted. Demo
remains offline and needs no key.

## Slash-command reference

Commands are entered inside the application and are never evaluated by CMD or PowerShell.

The interactive terminal uses a `prompt_toolkit` command palette. Type `/` to see registered
commands with short descriptions. Use Up/Down to navigate candidates or command history, Tab to
complete, Enter to select a highlighted candidate, Escape to close the palette, and Ctrl+Space to
reopen it. Prefix and fuzzy matching are supported. Suggestions become context-aware for
strategies, registered providers, filter metrics and their valid operators, current-result
tickers, saved presets, settings and values, export formats, and result fields.

The palette is rendered as a non-floating black panel directly above the input line. Every row,
including its selected highlight, is padded to the terminal's full available width; text is white
and the selected row is dark gray with bold white text.

Completion metadata is a bounded local snapshot. No provider request is made while typing, no
filesystem paths are completed, and command history is memory-only and bounded. `/apikey`
commands are excluded from history; the key itself continues to use the separate non-echoing
secret prompt. If the enhanced reader cannot initialize, Nifi falls back to the basic line reader.

| Command | Purpose |
|---|---|
| `/help [command]` | List commands or show exact help for one command. |
| `/start` | Run the numbered provider/strategy/review workflow. |
| `/home` | Show the non-sensitive current-session dashboard and next actions. |
| `/terms` | Display the current packaged Terms of Use. |
| `/status` | Show non-sensitive application, provider, strategy, and consent status. |
| `/provider [list\|select <name>\|capabilities\|probe <symbol>]` | Inspect/select providers or run an explicit one-symbol adapter mapping probe. |
| `/apikey <set\|remove\|test>` | Choose a key provider, then securely manage its credential without accepting it as an argument. |
| `/usage` | Show known provider usage/rate-limit information. |
| `/scan [list [--available]\|<strategy> [--defaults]]` | Inspect or load a versioned strategy. |
| `/filter add <field> <operator> <value...>` | Add one validated AND predicate. |
| `/filter edit <id> <field> <operator> <value...>` | Atomically replace a predicate while retaining its ID. |
| `/filter remove <id>` | Remove one session predicate. |
| `/filter reset` | Remove all session predicates without reusing IDs. |
| `/filters` | Show active normalized filters. |
| `/fields [category-or-field]` | List fields or inspect types, units, aliases, and operators. |
| `/run [--universe <id>] [--limit <n>] [--missing <mode>] [--allow-stale] [--refresh] [--timeout <seconds>]` | Execute the staged local screen with a bounded total run budget. |
| `/results`, `/next`, `/previous` | View the current result pages. |
| `/detail <ticker> [market\|valuation\|financials\|technical\|risks]` | Show canonical match details and provenance. |
| `/sort <field> <asc\|desc>` | Change the deterministic result view order. |
| `/columns [add <field>\|remove <field>\|reset]` | Inspect or change result columns. |
| `/preset <list\|save\|load\|show\|delete> [name]` | Manage versioned, secret-free presets. |
| `/history [show\|rerun\|results\|delete <id>]` | Inspect or reuse immutable run history. |
| `/save <csv\|json> [safe-name]` | Atomically export the active result to the fixed per-user export directory. |
| `/cache <status\|clear [category]>` | Inspect or clear normalized provider cache entries. |
| `/settings [get\|set\|reset ...]` | View or change guided mode, page size, exit confirmation, number format, hints, and language. |
| `/clear` | Clear the terminal without deleting state. |
| `/exit [--yes]` | Close providers/stores/logs and exit safely. |

`/settings` accepts only `interaction_mode`, `page_size` (5 through 100), `confirm_exit`,
`number_format`, `show_next_actions`, and `language` (`en|ko`). Boolean-like values are `yes` or
`no`. Resetting all settings requires confirmation unless `/settings reset all --yes` is used.
English remains the complete default catalog. Korean currently covers high-traffic Guided
navigation and command descriptions and falls back to English for untranslated strings.

## Guided and advanced use

Guided and advanced modes share the same immutable session, provider registry, strategy registry,
screening engine, results, and credential services. Guided mode does not generate or execute slash
commands. It uses a persistent numbered Home and a three-step workflow: data source, screening
goal, then condition review/run. A scan-start card appears before provider work; post-run menus use
compact result cards, numbered ticker selection, and next/previous page controls. Cancelling,
interrupting, or failing setup preserves the prior session state.

Choosing Custom in Guided mode opens a numbered filter editor. The user chooses a metric and valid
operator from registry-derived menus, enters only the value, and can add, edit, remove, or reset
conditions before continuing. It calls the same parser and immutable filter service as Advanced
mode; no second screening or validation path exists.

Numbered choices, Terms responses, confirmations, and other transient prompts use an input session
separate from slash-command history. API keys use the separate hidden secret reader. Guided result
detail intentionally shows populated, decision-useful fields and concise reasons/risk notes;
Advanced `/detail` retains the complete diagnostic view.

The prompt summarizes only validated, bounded session data:

```text
NIFI [no-provider | no-strategy | 0F]>
NIFI [demo | value | 6F]>
NIFI [fmp | growth | 5F | 18R]>
```

Compact number formatting is the default. `/settings set number_format full` switches large
display values from forms such as `$620.0M` to `$620,000,000`; it never changes domain, filter,
score, CSV, or JSON values. `/settings set show_next_actions no` hides contextual hints.
`/settings set language ko` selects the initial Korean application catalog.

## Strategies

| Alias | Strategy | What it ranks |
|---|---|---|
| `rapid` | Rapid Movers | Daily price change, relative/absolute volume, and dollar liquidity. |
| `volume` | Volume Breakout | Unusual volume with liquidity and positive price confirmation. |
| `breakout` | Technical Breakout | High breakout, price/SMA alignment, relative volume, and RSI. |
| `value` | Undervalued | Positive valuation multiples, FCF yield, profitability, and controlled debt. |
| `growth` | Growth | Revenue/EPS growth, operating margin, and positive free cash flow. |
| `quality` | Quality | ROE/ROA/ROIC, operating margin, cash generation, and debt control. |
| `custom` | Custom Screener | User-defined filters only; unscored and deterministically symbol-sorted. |

Each definition and score is versioned. Exact eligibility thresholds, factor ranges, weights, and
warning rules are documented in `STRATEGY_DEFINITIONS.md` and `ANALYTICS_MODEL.md`.

## Filters

MVP filters form one flat `AND` list. Nested `AND`, `OR`, and `NOT` groups are intentionally not
available.

```text
/scan custom
/filter add price <= 10
/filter add market_cap >= $500M
/filter add trailing_pe between 1 15
/filter add roe >= 10%
/filter add free_cash_flow > 0
/filter add exchange = NASDAQ
/filter add sector != Financials
/filters
/run --missing exclude --limit 100 --timeout 300
```

Supported operators are `<`, `<=`, `>`, `>=`, `=`, `!=`, and `between`, subject to field type.
Numbers accept optional `$` and `K`/`M`/`B`/`T`; percentages normalize to canonical ratios. Missing
data is never converted to zero. Use `/fields` to discover the authoritative metric registry.
The default run budget is 300 seconds and may be set per run from 1 through 3,600 seconds.
Exceeding it raises a sanitized cancellation-style error and preserves the previous immutable
result rather than publishing a misleading partial snapshot.

Missing-data modes are:

- `exclude` (default): remove candidates whose required filter cannot be evaluated;
- `include`: retain and warn eligible unknowns;
- `show`: return unknowns as unranked review rows.

## Presets, history, and exports

```text
/preset save test_value
/preset show test_value
/save csv test_value_results
/save json test_value_results
/history
/history show <run-id-prefix>
/history results <run-id-prefix>
/history rerun <run-id-prefix>
```

Preset and export names are bounded safe local names, not paths. Exports never overwrite existing
targets and use explicit schema version 1. CSV is UTF-8 with BOM/CRLF and formula defense; JSON is
UTF-8 with decimal strings, null/status distinctions, score explanations, warnings, and source
timestamps. Neither format contains API keys or raw provider payloads. The success message prints
the exact platformdirs export location.

Historical snapshots are labeled not refreshed. `/history rerun` obtains current provider data and
creates a new run ID; it does not alter the old snapshot.

## Troubleshooting

- **`nifi` is not recognized:** activate the virtual environment or run
  `.venv\Scripts\nifi.exe` directly. Confirm `pip show stock-screener-cli`. The legacy
  `.venv\Scripts\stockscreener.exe` alias is also retained.
- **PowerShell will not activate the environment:** use the executable paths directly; changing
  machine execution policy is not required.
- **Terms appear again:** acceptance is version-specific, and a corrupt/invalid consent record is
  preserved as a backup before safe defaults are rebuilt.
- **Keyring is unavailable:** choose the explicitly labeled ephemeral session option. The key is
  lost at exit and is never written to plaintext.
- **A provider capability or filter is unavailable:** run `/provider capabilities`; the account
  plan may not expose the endpoint or metric. Select another supported strategy/filter or use the
  demo provider.
- **Authentication is rejected:** confirm the key belongs to the selected provider—FMP and
  Massive keys are not interchangeable—and is active in that provider's dashboard. Guided mode
  can replace it securely, retry the stored key, select another provider, or use Demo. A rejected
  key remains securely stored but marked rejected until replaced or removed.
- **Authentication cannot be verified:** this indicates a timeout, network failure, rate limit, or
  temporary provider problem rather than a proven bad key. Retry validation later or use Demo.
- **Timeout, DNS, or quota error:** requests and retries are bounded. Retry later, inspect
  `/usage`, or use cached/demo data. The application never fabricates missing results.
- **No results:** inspect `/filters`, choose the intended missing-data mode, and check capability,
  stale-data, and candidate-disposition messages. Zero matches is distinct from provider failure.
- **An export already exists:** choose a new safe name; exports intentionally do not overwrite.
- **Narrow or redirected terminal:** reduce selected columns or rely on wrapped card output.
  Numerical values remain complete and wide-table truncation is marked.
- **Internal error with a correlation ID:** local rotating diagnostics contain safe type/frame
  metadata, not command text, provider bodies, or credentials. Do not publish logs without review.

## Standalone Windows build (optional)

The normal Python package is the supported development distribution. An optional PyInstaller
one-folder build keeps bundling isolated from runtime dependencies and avoids one-file extraction
complexity:

```powershell
python -m pip install -e ".[standalone]"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Python python
```

The script builds from `packaging/nifi.spec`, includes the packaged Terms resource and
keyring backends, disables UPX, and runs version plus deterministic-demo smoke tests in an isolated
temporary directory.
It publishes `artifacts/windows/nifi-windows-onefolder*.zip`; `artifacts/`, `build/`, and `dist/`
are ignored and must not be committed. The generated executable is unsigned; release signing,
installer/update delivery, and SmartScreen reputation remain deployment responsibilities.

## Development

Install all development and release tools. `pyproject.toml` is authoritative; the CPython 3.12
constraints file freezes a reviewed CI/release resolution:

```powershell
python -m pip install -e ".[dev,standalone,release]" -c requirements\constraints-py312.txt
```

Run the same release gates as Windows CI:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify.ps1 -Python python
```

Tests use deterministic clocks, in-memory stores, temporary SQLite databases, HTTPX mock
transports, minimized synthetic FMP fixtures, and synthetic Massive response shapes. Normal
verification does not require a real key or live provider request.

GitHub Actions runs a fast Ubuntu quality/security job and a full Windows CPython 3.12 validation,
package build, entry-point smoke, and standalone-bundle job. Tag releases build wheel, source
archive, unsigned Windows bundle, and CycloneDX SBOM as draft release artifacts. See
`docs/RELEASE_PLAN.md`; no workflow publishes to PyPI.

## Adding a provider

Provider extensions preserve the inward canonical boundary:

1. Implement the inward-owned `MarketDataProvider` protocol in `src/stock_screener/providers/<id>/`.
2. Keep endpoints, authentication construction, provider DTOs, raw field names, and mapping aliases
   inside that adapter package.
3. Map only documented semantics to canonical `MetricObservation`, identity, statement, and history
   models; unavailable data remains null with an explicit reason.
4. Declare static adapter capabilities and implement safe account capability discovery, pagination,
   bounded batches/retries, partial results, and sanitized error translation.
5. Register the adapter explicitly in `bootstrap.py`; never self-register at import time.
6. Add the common provider contract suite, synthetic sanitized fixtures, mapping documentation, and
   mocked auth/rate-limit/timeout/malformed-response tests.

Do not add credentials to environment defaults, fixtures, URLs, settings, caches, exports, or
history. New adapters remain read-only and cannot introduce trading or brokerage endpoints.

## Limitations and disclaimer

- FMP access, quotas, delayed/real-time status, universe size, history depth, and licensed export/
  cache rights depend on the user's account and provider terms.
- FMP universe access is account-dependent. Nifi prefers the official `stock-list` route and
  automatically uses the official `company-screener` route as a bounded active-equity fallback
  when the former is not included in a valid account, then tries `actively-trading-list` only when
  its response includes enough documented fields to form canonical identities. None of these
  provider-defined routes is claimed to be a complete U.S. common-stock universe; FMP runs show a
  prominent universe warning. If all routes are unavailable or the active list lacks exchange
  identity, Guided mode offers Demo rather than fabricating data.
- No live FMP account is exercised by the automated release suite; provider schemas and
  entitlements can change.
- Massive snapshot, fundamental, and history entitlements also depend on the account. Its shipped
  universe is deliberately limited to active U.S. common stocks and Nifi's 10,000-security safety
  cap. `roic`, `forward_pe`, `interest_coverage`, and 52-week-distance fields are not fabricated
  when unavailable, so the Quality strategy can remain disabled for this adapter.
- No live Massive account is exercised by the automated suite. Users must verify account quotas,
  data recency, licensing, caching, and local export rights in the provider dashboard and terms.
- Strategy thresholds, scores, and warnings are transparent deterministic research heuristics,
  not empirically validated performance forecasts, investment recommendations, suitability
  assessments, price targets, or guarantees.
- Ambient proxy environment variables are ignored. Authenticated enterprise proxies and custom
  CA stores need a future explicit security policy.
- Local indicator session counts do not synthesize missing exchange sessions; an authoritative
  exchange-calendar policy remains future work.
- Research history/cache has no automatic retention quota or optional at-rest encryption.
- The 300-second total run budget is checked between bounded pipeline operations. A single active
  HTTP request remains governed by its shorter HTTPX timeout; Python cannot preempt it mid-call.
- Normalized fetch reuse is scoped to one run. Cross-run reuse remains the responsibility of the
  provider-aware persistent cache and its TTL/license policy.
- The Korean catalog is an extensible initial scaffold, not a complete translation of every
  diagnostic, provider message, or document; missing entries deliberately fall back to English.
- Windows ACL inheritance, same-user processes, administrators, synchronized folders, clipboard
  managers, malware, and a compromised OS/keyring remain outside the application security boundary.
- The optional standalone build is unsigned, and the packaged Terms/non-advice copy has not been
  represented as legal counsel-approved text.
- No public software license has been approved. `LICENSE_PENDING.md` records the required
  maintainer/legal decision and grants no distribution rights by itself.

By using the application, you remain responsible for verifying provider data and for decisions
made outside the application. The software never executes, routes, simulates, or recommends trades.

## Project contracts

- `SPEC.md` and `ARCHITECTURE.md`: product and component boundaries;
- `COMMAND_SPEC.md` and `DATA_DICTIONARY.md`: command and schema contracts;
- `FMP_MAPPING.md` and `MASSIVE_MAPPING.md`: reviewed live-provider endpoints and normalization;
- `STRATEGY_DEFINITIONS.md` and `ANALYTICS_MODEL.md`: exact strategy/indicator/scoring/warning rules;
- `SECURITY_MODEL.md`, `SECURITY_REVIEW.md`, and `SECURITY.md`: threat model, review evidence, and
  vulnerability reporting;
- `TEST_STRATEGY.md` and `RELEASE_CHECKLIST.md`: quality gates and historical acceptance evidence;
- `docs/RELEASE_PLAN.md` and `docs/adr/`: release policy and current architectural decisions;
- `CHANGELOG.md` and `AUDIT_REMEDIATION.md`: current user-visible changes and the 2026-07-27
  audit disposition.
