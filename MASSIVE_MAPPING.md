# Massive Provider Mapping

## 1. Contract status

- Adapter ID: `massive`
- Adapter schema: `massive-normalized-v1`
- Provider display name: `Massive (formerly Polygon.io)`
- Base URL: `https://api.massive.com/`
- Authentication: `Authorization: Bearer <credential>` over verified HTTPS
- Implemented universe: `us-common-stocks`
- Review date: 2026-07-28

The adapter uses only documented read-only REST endpoints. API keys never enter query strings,
logs, diagnostics, cache identities, histories, or exports. Automated tests use HTTPX mock
transports and synthetic response shapes; they do not contact Massive or contain a real key.

Official references:

- REST authentication and response conventions:
  `https://massive.com/docs/rest`
- active ticker reference:
  `https://massive.com/docs/rest/stocks/tickers/all-tickers`
- full-market snapshot:
  `https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot`
- ratios:
  `https://massive.com/docs/rest/stocks/fundamentals/ratios`
- income, balance-sheet, and cash-flow statements:
  `https://massive.com/docs/rest/stocks/fundamentals/`
- adjusted daily aggregates:
  `https://massive.com/docs/rest/stocks/aggregates/custom-bars`

Endpoint access, recency, licensing, quotas, and redistribution rights depend on the user's
Massive account. Nifi discovers actual account capabilities before a run and never fabricates a
capability from a valid credential alone.

## 2. Endpoint plan

| Canonical purpose | Massive route | Bounded behavior |
|---|---|---|
| credential validation | `GET /v3/reference/tickers` | `ticker=AAPL`, active stocks, one row |
| security universe | `GET /v3/reference/tickers` | active U.S. `type=CS`, 1,000 rows/page, at most 10,000 canonical identities |
| quote/snapshot | `GET /v2/snapshot/locale/us/markets/stocks/tickers` | at most 250 requested symbols per Nifi batch |
| ratios and 30-day average volume | `GET /stocks/financials/v1/ratios` | one bounded 10,000-row catalog per process/refresh plan |
| income statements | `GET /stocks/financials/v1/income-statements` | annual, descending period end, two or five rows per survivor |
| balance sheets | `GET /stocks/financials/v1/balance-sheets` | annual, descending period end, at most five rows per survivor |
| cash-flow statements | `GET /stocks/financials/v1/cash-flow-statements` | annual, descending period end, one or five rows per survivor |
| adjusted daily history | `GET /v2/aggs/ticker/{symbol}/range/1/day/{from}/{to}` | date-bounded, descending, at most 5,000 bars |

Reference pagination URLs are never followed as arbitrary URLs. The adapter accepts only an HTTPS
`api.massive.com/v3/reference/tickers` next URL, extracts the bounded opaque cursor, and makes a
new request through the fixed client. Nifi exposes only a short local numeric page offset to the
provider-independent universe port.

## 3. Identity mapping

| Massive field | Canonical field | Rule |
|---|---|---|
| `ticker` | `symbol` | uppercase, canonical symbol validation |
| `primary_exchange` | `exchange` | required ISO MIC-style provider value; missing values are rejected, never invented |
| `name` | `name` | bounded and terminal-sanitized by the canonical model |
| `type=CS` | `security_type=common_stock` | universe requests intentionally restrict to common stock |
| `type=ADRC...` | `security_type=adr` | used for direct-reference normalization |
| `type=REIT` | `security_type=reit` | direct-reference normalization |
| `type=ETF|ETV|ETN` | `security_type=etf` | direct-reference normalization |
| `locale=us` | `country=US` | locale is used only for the explicitly U.S. universe |

The stable instrument ID is `massive:<SYMBOL>:<PRIMARY_EXCHANGE>`. Rows without a usable exchange
cannot form a canonical identity and are skipped; an entirely unusable response is malformed.

## 4. Market and liquidity mapping

| Canonical metric | Massive source | Normalization |
|---|---|---|
| `price` | snapshot `day.c`, then ratio `price` fallback | exact `Decimal`, USD |
| `volume` | snapshot `day.v` | non-negative integral share count |
| `average_volume` | ratio `average_volume` | documented 30-trading-day average, non-negative integral count |
| `relative_volume` | `day.v / average_volume` | exact ratio; missing on zero/missing denominator |
| `dollar_volume` | `price * volume` | exact USD amount |
| `daily_change_pct` | snapshot `todaysChangePerc` | provider percent divided by 100 into canonical ratio |
| `daily_change_pct` fallback | current close and `prevDay.c` | `(current / previous) - 1`; missing on zero/missing denominator |
| `market_cap` | ratio `market_cap` | raw USD amount; no abbreviation scaling |

Snapshot `updated` accepts documented Unix timestamps and is normalized from seconds,
milliseconds, or nanoseconds by magnitude into timezone-aware UTC. A missing timestamp uses the
retrieval time as an explicit fallback; it is not described as an exchange timestamp.

`distance_from_52w_high_pct` and `distance_from_52w_low_pct` are not mapped from the current
snapshot contract. They remain missing instead of being approximated.

## 5. Ratios and fundamentals

| Massive ratio field | Canonical metric | Rule |
|---|---|---|
| `price_to_earnings` | `trailing_pe` | positive values only; zero/negative becomes `NOT_APPLICABLE` |
| `price_to_book` | `price_to_book` | positive values only |
| `price_to_sales` | `price_to_sales` | positive values only |
| `ev_to_ebitda` | `ev_to_ebitda` | positive values only |
| `price_to_free_cash_flow` | `free_cash_flow_yield` | reciprocal only when strictly positive |
| `return_on_equity` | `roe` | provider ratio is already canonical decimal ratio, not percent |
| `return_on_assets` | `roa` | provider ratio is already canonical decimal ratio |
| `debt_to_equity` | `debt_to_equity` | direct exact ratio |
| `current` | `current_ratio` | direct exact ratio |
| `free_cash_flow` | `free_cash_flow` | raw USD amount |

The ratio `date` becomes the observation as-of date and a `TTM` financial period with USD
reported currency. `forward_pe`, `roic`, and `interest_coverage` are not exposed by the mapped
contract and stay missing.

## 6. Statements and derived fundamentals

Nifi requests annual statement rows sorted by descending `period_end`. It preserves fiscal year,
fiscal quarter where supplied, period end, filing date, and USD reporting currency.

- `gross_margin = gross_profit / revenue`
- `operating_margin = operating_income / revenue`
- `net_margin = net_income_loss_attributable_common_shareholders / revenue`
- `revenue_growth_yoy = (latest revenue - prior revenue) / abs(prior revenue)`
- `eps_growth_yoy = (latest basic EPS - prior basic EPS) / abs(prior basic EPS)`
- `free_cash_flow = net_cash_from_operating_activities +
  purchase_of_property_plant_and_equipment`

Massive documents purchase of property, plant, and equipment as a normally negative cash outflow,
so addition implements operating cash flow minus the absolute capital expenditure. Missing or
zero denominators remain missing. Statement snapshots persist only the allow-listed canonical
line items documented in `DATA_DICTIONARY.md`.

## 7. Historical data

Daily aggregates are requested with `adjusted=true`. Each row maps `o/h/l/c/v/t` into exact OHLC,
integral volume, and a UTC-derived session date. The current documented adjustment applies to
splits, so the series is marked `split_adjusted` and adjusted close equals the returned adjusted
close value. Empty market sessions remain absent; Nifi does not interpolate. A provider response
that does not confirm `adjusted=true` is marked `unadjusted`.

Local SMA, RSI, ATR, breakout, and history-derived relative-volume calculations remain owned by
the existing indicator layer and retain `local-indicators-v2`; Massive does not change formulas.

## 8. Capability and failure behavior

Credential validation uses the reference-ticker endpoint because it is documented for all stock
plans. Account discovery then independently probes snapshot, ratios, both income and cash-flow
statements, and bounded adjusted history. A 403 after successful credential validation is treated
as an account/subscription limitation, not as proof that the key is invalid. A strategy is offered
only when all required features and default-filter metrics are available.

HTTP 401/403, 429, timeout/network, malformed JSON/schema, and 5xx failures translate to canonical
provider errors or per-symbol sanitized diagnostics. Bodies, request IDs, full URLs, and upstream
messages are never displayed or logged. Independent optional failures produce partial results;
missing data never becomes zero.

The adapter reports usage as unavailable because no stable read-only quota endpoint is mapped.
Users must consult their Massive dashboard for account-specific quota information.
