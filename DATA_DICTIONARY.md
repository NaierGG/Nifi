# Canonical Data Dictionary and Persistence Schemas

## 1. Canonical conventions

- Schema versions use positive integers. Additive compatible changes may retain a major schema with a minor metadata marker; breaking changes require a new integer version and migration/export reader behavior.
- All timestamps are timezone-aware ISO 8601 UTC strings ending in `Z` in persistence/export.
- Financial arithmetic uses decimal strings in JSON to avoid binary rounding; CSV uses invariant decimal text with `.` separator.
- Percent/ratio observations are stored as decimal ratios (`0.15` means 15%) and displayed/exported with explicit unit metadata. Percentage change of 2.5% is `0.025`, not `2.5`.
- Monetary observations carry ISO 4217 currency. No cross-currency comparisons occur without an explicit FX observation and conversion policy.
- Counts are integers; share volumes are shares; market capitalization and financial statement values are currency amounts, never abbreviated internally.
- Exchange identity uses ISO 10383 MIC where known. An instrument is identified by stable canonical ID, not symbol alone.
- Periodic fundamentals include fiscal period and filing/as-of timestamps. Trailing-twelve-month (`ttm`), annual (`fy`), quarterly (`fq`), and forward estimates are distinct metrics or dimensions.
- Missing is `null` plus status `MISSING` or `ERROR`; stale retains value plus `STALE`. Zero is a value.

## 2. Observation schema

Logical `Observation<T>` fields:

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `metric_name` | string | yes | Canonical metric identifier |
| `value` | typed/null | yes | Normalized value or null |
| `source_provider` | string | yes | Adapter/provider ID |
| `as_of` | UTC timestamp/null | yes | Time data describes; null only when unavailable |
| `observed_at` | UTC timestamp | yes | Time the application obtained/derived it |
| `freshness_status` | enum | yes | `AVAILABLE`, `MISSING`, `STALE`, `ERROR` |
| `missing_reason` | enum/null | yes | Required for `MISSING`/`ERROR`; absent for usable values |
| `currency` | string/null | yes | ISO-style normalized currency for currency-denominated values |
| `source_currency_text` | string/null | yes | Nonstandard provider currency text retained when no safe normalization exists |
| `financial_period` | object/null | yes | `FY|Q1|Q2|Q3|Q4|TTM`, fiscal year/end, filing/acceptance provenance, and reported currency |
| `derivation_version` | string/null | yes | Version of a local derivation; null for direct/provider-normalized values |

`AVAILABLE` and `STALE` require a value and `as_of`; `MISSING` and `ERROR` require a null value and a reason. Phase 5 adds optional currency and financial-period provenance without changing canonical metric names. A source timestamp or nonstandard source currency that cannot be normalized is preserved separately rather than assigned a guessed timezone/unit. Phase 7 local indicators retain the history provider as `source_provider` and store `local-indicators-v2` in `derivation_version`. Derived multi-source observations are not in the MVP.

## 3. MVP canonical metric catalogue

This is the minimum stable vocabulary. Providers may support a subset. Strategy definitions reference only these IDs or later canonically registered IDs.

| Metric ID | Type | Canonical unit | Meaning / period |
|---|---|---|---|
| `symbol` | text | none | Provider-normalized display symbol |
| `exchange` | text | none | Canonical listing exchange/MIC text |
| `sector` | text | none | Canonical sector label |
| `industry` | text | none | Canonical industry label |
| `security_type` | text | none | Canonical security classification |
| `country` | text | none | ISO 3166-1 alpha-2 country |
| `price` | decimal | currency/share | Latest eligible price |
| `market_cap` | decimal | currency | Price times shares per mapped provider definition |
| `volume` | integer | shares | Current/latest session volume |
| `average_volume` | integer | shares | Provider-period average volume |
| `relative_volume` | decimal | multiple | Current volume divided by average volume |
| `dollar_volume` | decimal | currency | Price times volume |
| `daily_change_pct` | decimal | ratio | Change from previous eligible close |
| `distance_from_52w_high_pct` | decimal | ratio | Price distance from 52-week high, normally -1 through 0 |
| `distance_from_52w_low_pct` | decimal | ratio | Price distance above 52-week low |
| `trailing_pe` | decimal | multiple | Price / trailing earnings; positive values only |
| `forward_pe` | decimal | multiple | Price / provider consensus forward earnings; positive values only |
| `price_to_book` | decimal | multiple | Price / book value; positive values only |
| `price_to_sales` | decimal | multiple | Market capitalization / sales; positive values only |
| `ev_to_ebitda` | decimal | multiple | Enterprise value / EBITDA; positive values only |
| `free_cash_flow_yield` | decimal | ratio | Free cash flow / market capitalization |
| `roe` | decimal | ratio | Return on equity |
| `roa` | decimal | ratio | Return on assets |
| `roic` | decimal | ratio | Return on invested capital |
| `gross_margin` | decimal | ratio | Gross profit / revenue |
| `operating_margin` | decimal | ratio | Operating income / revenue |
| `net_margin` | decimal | ratio | Net income / revenue |
| `revenue_growth_yoy` | decimal | ratio | Comparable year-over-year revenue growth |
| `eps_growth_yoy` | decimal | ratio | Comparable year-over-year EPS growth |
| `free_cash_flow` | decimal | currency | Operating cash flow less capital expenditure |
| `debt_to_equity` | decimal | multiple | Total debt / total equity |
| `current_ratio` | decimal | multiple | Current assets / current liabilities |
| `interest_coverage` | decimal | multiple | Earnings / interest expense under adapter mapping |
| `sma20` | decimal | currency/share | Split-adjusted 20-session simple moving average |
| `sma50` | decimal | currency/share | Split-adjusted 50-session simple moving average |
| `sma200` | decimal | currency/share | Split-adjusted 200-session simple moving average |
| `rsi14` | decimal | index | Wilder RSI from 0 through 100 |
| `atr14` | decimal | currency/share | Wilder 14-session average true range from split-adjusted OHLC |
| `atr14_pct` | decimal | ratio | 14-session ATR as a price ratio |
| `high_20d_breakout` | boolean | boolean | Whether price meets the registered 20-day breakout definition |
| `high_52w_breakout` | boolean | boolean | Whether price meets the registered 52-week breakout definition |

The runtime `MetricRegistry` is authoritative for aliases, display names, operators, valid/recommended ranges, provider capabilities, and null handling. Aliases such as `marketcap`, `pe`, `roe_ttm`, and `rsi_14` resolve at the command boundary and never enter the screening engine. Any ambiguity in provider calculations must be handled by adapter mapping and explicit missingness; the engine never assumes provider-specific field names.

## 4. Filter schema (version 1)

```json
{
  "id": "F1",
  "metric_name": "market_cap",
  "operator": "between",
  "operands": ["500000000", "5000000000"],
  "data_type": "decimal",
  "unit": "currency",
  "null_handling": "exclude",
  "enabled": true,
  "validation_warnings": []
}
```

The active and persisted filter tuple is bounded at 100 predicates and combines with `AND`. Stable IDs are monotonic within a session and are retained by edits. The future persisted expression schema is reserved as `{ "node": "all", "children": [predicate...] }`; future `any` and `not` nodes are extension points, while the MVP CLI rejects their syntax with `E_FILTER_GROUP_UNSUPPORTED`.

### 4.1 Phase 6 run and candidate audit fields

A `ScreeningRequest` freezes `strategy_id`, `strategy_version`, `provider_id`, provider capability version, universe ID, ordered filters, missing-data policy, `allow_stale`, cache-refresh intent, sort, columns, and result limit. Missing policy is one of `exclude|include|show`.

Each evaluated candidate has one terminal disposition: `matched`, `matched_with_missing`, `failed_filter`, `excluded_missing`, `shown_missing`, or `data_failed`. Each filter audit has the stable filter ID, canonical metric, outcome (`passed|failed|metric_unavailable|metric_stale`), source freshness/missing reason where known, and whether a stale value was explicitly used. These audit values, rather than a numeric sentinel, drive the run counts.

Score contributions contain stable factor code, supporting canonical metric IDs, normalized factor or null, weighted points, availability, and explanation. Built-in scores are exact decimals from 0 through 100. Missing factors add no points and their weights are absent from `score_coverage`; Phase 7 does not renormalize them. Custom has `score: null` and coverage zero.

### 4.2 Phase 7 analytics and explanation fields

Application-created requests freeze `score_name`, `score_version`, `indicator_version`, and
`risk_warning_version`. Each scored match repeats the score name/version and stores
`score_coverage` as the available factor-weight total. Score contributions additionally store the
factor weight. A match exposes `failed_optional_filters`, typed `top_reasons`, explicit missing and
stale metric names, and a stable source-timestamp projection containing provider, as-of,
observed-at, freshness, and derivation version for every present observation.

Historical series declare `split_adjusted|unadjusted|unknown`. Only `split_adjusted` series are
eligible for Phase 7 local calculations. Supplied sessions are counted without calendar-date
interpolation. Exact formulas and warning schemas are in `ANALYTICS_MODEL.md`.

## 5. CSV export schema (version 1)

CSV exports contain one row per match and begin with columns in this fixed order; selected observation columns follow in user-selected order:

1. `schema_version`
2. `run_id`
3. `rank`
4. `strategy_id`
5. `strategy_version`
6. `score`
7. `score_coverage`
8. `instrument_id`
9. `symbol`
10. `exchange_mic`
11. `name`
12. `currency`
13. `data_as_of`
14. `run_status`
15. `match_reason_codes`
16. `risk_warning_codes`

For each selected field `<id>`, four adjacent columns are emitted: `<id>`, `<id>__source_provider`, `<id>__as_of`, `<id>__status`. Observation fields use their complete provenance. Selected identity fields use the run provider, have no invented as-of timestamp, and carry explicit `AVAILABLE|MISSING` status. Monetary fields additionally include `<id>__currency` if it can differ from the row currency. This preserves the observation value/provenance/freshness envelope even if a later release permits multi-provider enrichment. Lists use `|` between escaped stable codes. Missing/error values have an empty value cell and explicit status. Decimal ratios remain canonical decimals, not formatted percent strings. Header names are canonical English ASCII. Encoding is UTF-8 with BOM; delimiter is comma; quoting follows RFC 4180; newline is CRLF on Windows. Formula-injection defense prefixes string cells beginning with `=`, `+`, `-`, or `@` with a single quote; JSON remains authoritative for exact strings.

CSV has no embedded secrets or provider raw payloads. A sidecar is not required; provenance is present per field and fuller run metadata is available in JSON.

## 6. JSON result export schema (version 1)

Top-level fields:

```text
schema_version: 1
exported_at: timestamp
application_version: string
run: {
  run_id, status, requested_at, completed_at,
  provider_id, capability_version, universe_id,
  strategy_id, strategy_version, score_name, score_version,
  indicator_version, risk_warning_version, data_watermark,
  filter_expression, sort, columns,
  counts: {universe, evaluated, matched, returned, failed_filter, excluded_missing, shown_missing, failed_data},
  diagnostics
}
results: [StockMatch...]
candidate_audits: [CandidateAudit...]
```

Each `StockMatch` includes rank, canonical instrument identity, score (decimal string or null), score coverage (ratio decimal string), observations keyed by canonical metric with value, provider, as-of/observed-at, status, missing reason, currency, source-currency text, financial-period provenance, and derivation version; passed filter IDs; match reasons; score contributions; missing/stale metric IDs; and risk warnings. Match reason/warning objects contain stable code, severity where applicable, human-readable text, and supporting metric IDs. JSON is UTF-8 without BOM and uses `null` for missing values. It never includes credentials, authorization data, provider request URLs, or raw payloads.

## 7. Preset persistence schema (version 1)

```text
schema_version: 1
preset_id: UUID
name: string (1..64, case-insensitive unique key)
created_at: UTC timestamp
updated_at: UTC timestamp
strategy_id/strategy_version: string
universe_id: string|null
filters: [StoredFilter without session ID]
sort: [{field, direction}]
columns: [column_id]
result_limit: integer (1..10000)
missing_data_policy: exclude|include|show
allow_stale: boolean
```

Forbidden fields include API keys, credential IDs/tokens, provider selection, result data, raw provider fields, absolute export paths, and Terms acceptance. Loading validates the schema, canonical metrics, and exact strategy version; provider/capability checking remains visible at rerun time. Restored filters receive new monotonic session IDs rather than persisting stale UI identifiers.

## 8. History persistence schema (version 1)

```text
schema_version: 1
run_id: UUID
execution_time_seconds: invariant decimal string
strategy_id/strategy_version: string
filters: [StoredFilter without session ID]
provider_id: string
capability_snapshot: ProviderCapabilities
number_scanned/number_matched: nonnegative integer
data_timestamps: [UTC timestamp]
result_snapshot: ScreeningResult
```

`result_snapshot` is the complete immutable canonical result used by `/history results`; it is labeled historical/not refreshed when loaded. `/history rerun` reconstructs a new request from the sanitized snapshot and produces a distinct run ID. History excludes credentials, command-line input, raw provider payloads, stack traces, machine usernames, and export paths. Version 1 stores the snapshot inline; separate snapshot retention/reference storage is a compatible future extension only with an explicit migration.

## 9. Provider cache schema (version 1)

The SQLite primary key is `(provider_id, category, cache_key, adapter_schema_version)`. Rows contain only a validated canonical model payload plus UTC `stored_at` and `expires_at`; raw HTTP bodies, provider DTOs, URLs, headers, keys, and account metadata are forbidden. Resource keys are namespaced (`record:`, `universe:`, `statements:`, `history:`) and never include credentials.

Default TTLs are: `security_universe` 24 hours, `company_profile` 7 days,
`financial_statements` 24 hours, `ratios` 24 hours, `historical_prices` 24 hours, and
`current_quote` 5 minutes. Expired rows remain visible to status until cleared or replaced but are
never returned as a hit. FMP and Massive persist only normalized universe, record-plan results,
statement snapshots, and bounded historical series; unsupported category/resource combinations
correctly report zero entries. Provider-specific raw catalogues remain process-local and never
enter the normalized cache schema.

## 10. Preferences and consent schemas

User preferences are stored in a separate bounded UTF-8 JSON file:

```text
schema_version: 2
interaction_mode: guided|advanced
page_size: integer (5..100)
confirm_exit: boolean
number_format: compact|full
show_next_actions: boolean
language: en|ko
user_overrides: [allow-listed preference name]
mode_selected: boolean
```

`user_overrides` records whether each displayed value came from a user choice or the default; it
contains no arbitrary keys. `mode_selected` prevents repeated first-run questions and is not a
Terms or identity field. The file contains no credential, provider selection, filters, results,
history, export path, or command text. Reads are bounded and validated; writes use same-directory
atomic replacement and best-effort owner-only permissions. Corrupt or oversized input is preserved
as a backup where practical and replaced with validated defaults.
Schema 1 is read-compatible and migrates by adding `language: en`; no credential, research, or
consent schema changes are involved.

Consent record:

```text
accepted: boolean
terms_version: string
accepted_at: UTC timestamp
```

These are the only persisted consent fields. Application logic writes a record only for acceptance (`accepted: true`); declines are not persisted as acceptance. A record is current only when `accepted` is true and `terms_version` exactly matches the packaged version. Consent contains no name, account identifier, API key, application version, Terms digest, or financial search content.

## 11. Normalization and data-quality rules

- Split-sensitive price/history inputs must be consistently adjusted within a derived metric; mixed adjusted/unadjusted inputs yield `ERROR`.
- Fiscal-period comparisons require comparable periods; otherwise return missing with a quality flag or data diagnostic.
- Infinite/NaN values are invalid and normalize to `ERROR`, not large numbers or zero.
- Ratios with invalid denominators follow the metric rule and are missing. Negative numerators/denominators are preserved only where the metric is mathematically meaningful.
- Rounding occurs only for rendering; filtering and scoring use canonical precision.
- Staleness is a status derived from provider, metric, market calendar, as-of time, and run freshness profile. It is never inferred solely from retrieval time.
