# Financial Modeling Prep Provider Mapping

## Status and source contract

- Adapter ID: `fmp`
- Adapter schema version: `fmp-normalized-v1`
- API generation: current FMP stable API
- Base URL: `https://financialmodelingprep.com/stable/`
- Authentication: the API key is sent only in the HTTPS `apikey` request header. Query-string authentication is not used because URLs are more likely to be retained by intermediaries.
- Review date: 2026-07-28

The implementation was checked against FMP's [stable API reference](https://site.financialmodelingprep.com/developer/docs/stable), [stable API quickstart and error guidance](https://site.financialmodelingprep.com/developer/docs), [changelog](https://site.financialmodelingprep.com/developer/docs/changelog), and current official field guides for [quotes](https://site.financialmodelingprep.com/education/index-articles/instant-stock-intelligence-a-comprehensive-guide-to-fmps-quote-api), [TTM ratios](https://site.financialmodelingprep.com/how-to/beyond-pe-screening-scoring-and-ranking-stocks-with-fmp-ttm-ratios-api), and [income statements](https://site.financialmodelingprep.com/how-to/fundamentals-at-your-fingertips-fmp-income-statement-api-essentials). FMP plans, endpoint entitlements, history depth, and quotas can vary by account and can change. Static adapter capabilities therefore mean “implemented by this adapter,” while `/provider capabilities` performs an explicit account probe.

No licensed FMP response is committed. `tests/fixtures/fmp/` contains minimized, synthetic, sanitized payloads shaped like documented responses.

## Endpoint and access mapping

| Stable endpoint | Adapter use | Canonical output |
|---|---|---|
| `stock-list` | Preferred listed-security universe source, normalized-cache backed and exposed as bounded cursor pages | `SecurityIdentity` |
| `company-screener` | Account-compatible active-equity universe fallback and safe provider-side subset of prefilters | `SecurityIdentity` candidates |
| `actively-trading-list` | Third account-compatible universe fallback when both earlier routes reject the account; accepted only when every returned row can form a canonical identity | `SecurityIdentity` candidates |
| `profile?symbol=` | On-demand identity/classification and reported-currency enrichment; price/market-cap/average-volume fallback; credential validation | `SecurityIdentity`, profile-derived observations |
| `quote?symbol=` | Account capability probe and fallback when batch quote access is unavailable | Quote observations |
| `batch-quote?symbols=` | Bounded quote batches, maximum 100 by default; primary source for quote-only screening plans | Quote observations |
| `ratios-ttm?symbol=` | Valuation, margins, current ratio, leverage, and coverage | TTM fundamental observations |
| `key-metrics-ttm?symbol=` | EV/EBITDA, returns, and FCF yield | TTM fundamental observations |
| `income-statement?symbol=&period=annual&limit=` | Reported annual income data and comparable YoY growth | Statement snapshots and observations |
| `balance-sheet-statement?symbol=&period=annual&limit=` | Reported annual balance-sheet data | Statement snapshots |
| `cash-flow-statement?symbol=&period=annual&limit=` | Reported annual cash-flow data and FCF | Statement snapshots and observations |
| `historical-price-eod/full?symbol=&from=&to=` | Explicitly date-bounded daily OHLCV | `HistoricalPriceSeries` |

The provider's profile bulk download is documented as four `part` values and is rate-limited. The
adapter does not automatically download those four large parts. Account capability discovery first
probes `stock-list`; when a valid account returns an entitlement error, it probes the documented
`company-screener` endpoint, then the documented `actively-trading-list` endpoint as a third
account-compatible route. The selected route is retained only for the adapter process. Runtime
fallback occurs only after an authentication/entitlement rejection; transient and malformed
responses do not silently switch sources. `company-screener` requests active, non-ETF, non-fund
rows with a bounded `limit=10000`. `actively-trading-list` has no assumed undocumented pagination
parameter, so the existing decoded-byte and 100,000-item JSON limits bound its full-list response.
Every successful universe probe is validated through the canonical identity mapper before
`security_universe` is advertised.

The current official description guarantees symbol/name for actively traded entries but does not
guarantee an exchange field. Canonical `SecurityIdentity` requires a real exchange to prevent
ambiguous instrument IDs. Nifi therefore accepts this third route only when the response also
supplies a valid documented exchange alias; an empty response or symbol-only response is rejected
as unverified/malformed. It does not invent an `UNKNOWN` exchange and does not perform uncontrolled
per-symbol profile/quote enrichment. All accepted routes persist only the normalized tuple under
the existing logical `listed-stocks` cache identity. If none can form canonical identities, the
capability remains unavailable and no universe is fabricated. No validated provider DTO or raw
payload is written to disk.

## Provider-side prefiltering

Only documented, semantics-preserving filters are pushed to `company-screener`:

| Canonical condition | FMP parameter |
|---|---|
| `market_cap > value` | `marketCapMoreThan` |
| `price > value` | `priceMoreThan` |
| `price < value` | `priceLowerThan` |
| `sector = text` | `sector` |
| `country = text` | `country` |
| `exchange = text` | `exchange` |
| `security_type = etf` | `isEtf=true` |

`>=`, `<=`, `!=`, and `between` are not weakened or narrowed into provider parameters. They remain canonical client-side filters for a later screening phase.

## Canonical field mappings

Provider field aliases are accepted only inside `providers/fmp/`; none cross into the application or screening layers.

| Canonical metric | FMP source | Normalization |
|---|---|---|
| `symbol` | profile/quote/list `symbol` | Uppercase validated symbol |
| `exchange` | `exchangeShortName`, fallback `exchange` | Uppercase; record is rejected if absent because canonical identity requires it |
| `sector`, `industry` | profile fields | Trimmed text or missing |
| `security_type` | profile `isEtf`, `isFund`, `isAdr`; list `type` | Canonical enum; ambiguous list values become `other` |
| `country` | profile `country` | Only ISO-style alpha-2 values; otherwise missing |
| `price` | quote `price`, fallback profile `price` | Raw decimal currency/share; never abbreviated |
| `market_cap` | quote/profile `marketCap`, legacy documented profile alias `mktCap` | Raw decimal currency; no K/M/B scaling |
| `volume` | quote `volume` | Integer raw shares |
| `average_volume` | batch/single quote `avgVolume` or `averageVolume`; fallback profile `averageVolume` or legacy documented alias `volAvg` | Integer raw shares |
| `relative_volume` | mapped volume / mapped average volume | Exact decimal; missing for zero/unavailable denominator |
| `dollar_volume` | mapped price × mapped volume | Exact decimal in the mapped profile currency |
| `daily_change_pct` | quote `changePercentage` | FMP percentage points divided by 100; `2.5` becomes canonical `0.025` |
| `distance_from_52w_high_pct` | quote `price`, `yearHigh` | `price / yearHigh - 1` |
| `distance_from_52w_low_pct` | quote `price`, `yearLow` | `price / yearLow - 1` |
| `trailing_pe` | `priceToEarningsRatioTTM` | TTM multiple; zero/negative becomes missing `NOT_APPLICABLE` |
| `price_to_book` | `priceToBookRatioTTM` | TTM multiple; zero/negative is not a usable value-screen multiple |
| `price_to_sales` | `priceToSalesRatioTTM` | TTM multiple; zero/negative is not a usable value-screen multiple |
| `ev_to_ebitda` | `evToEBITDATTM` | TTM multiple; zero/negative becomes missing `NOT_APPLICABLE` |
| `free_cash_flow_yield` | `freeCashFlowYieldTTM`; fallback reciprocal of nonzero `priceToFreeCashFlowRatioTTM` | Canonical ratio, not percentage points |
| `roe`, `roa`, `roic` | `returnOnEquityTTM`/`roeTTM`, `returnOnAssetsTTM`/`roaTTM`, `returnOnInvestedCapitalTTM`/`roicTTM` | TTM ratios used as supplied; no divide by 100 |
| `gross_margin`, `operating_margin`, `net_margin` | TTM ratio fields; fallback latest annual statement numerator/revenue | Canonical ratios used as supplied or calculated exactly |
| `revenue_growth_yoy`, `eps_growth_yoy` | latest two requested annual income statements | `(current - prior) / abs(prior)`; missing when fewer than two comparable values or prior is zero |
| `free_cash_flow` | cash flow `freeCashFlow` | Exact reported currency amount and fiscal period |
| `debt_to_equity` | `debtToEquityRatioTTM` | TTM multiple used as supplied |
| `current_ratio` | `currentRatioTTM` | TTM multiple used as supplied |
| `interest_coverage` | `interestCoverageRatioTTM` | TTM multiple used as supplied |
| `sma50`, `sma200` | quote `priceAvg50`, `priceAvg200` | Provider-supplied decimal currency/share; not recomputed in Phase 5 |

FMP does not document a direct current stable forward-P/E field. `forward_pe` is therefore unsupported rather than estimated. The adapter also does not directly map `sma20`, `rsi14`, `atr14`, `atr14_pct`, `high_20d_breakout`, or `high_52w_breakout`. The screening engine calculates requested fields with `local-indicators-v2` from explicitly bounded canonical split-adjusted history after capability preflight; this remains outside the FMP DTO/mapping boundary. The adapter never substitutes a similarly named provider field.

## Fiscal, timestamp, and currency provenance

- Quote Unix `timestamp` is converted to a timezone-aware UTC `as_of`. When an endpoint supplies no source timestamp, `observed_at` is used as the retrieval watermark; this does not claim an upstream event time.
- TTM endpoints attach `FinancialPeriod(kind=TTM)`.
- Statement `date` becomes the fiscal period end. `fiscalYear`, `period`, `filingDate`, and `reportedCurrency` are preserved. `FY`, `Q1`, `Q2`, `Q3`, and `Q4` are distinct canonical period kinds.
- An `acceptedDate` with an explicit offset is normalized to an aware timestamp. FMP examples without an offset are preserved verbatim in `source_timestamp_text`; the adapter does not invent a timezone.
- ISO-style three-letter currencies are normalized uppercase. Known FMP minor-unit/nonstandard codes `GBp`, `ZAc`, and `ILA` are preserved as nonstandard source text for statements and are not silently treated as GBP, ZAR, or ILS major units. Currency-denominated canonical metrics become missing `INVALID_SOURCE_VALUE` when conversion is not defined.
- Canonical historical OHLCV is marked `split_adjusted` under the reviewed Phase 5 mapping contract;
  provider `adjClose` is retained separately for provenance. Local Phase 7 calculations reject a
  history series marked `unadjusted` or `unknown` rather than guessing a split/dividend conversion.

## Missing data, access, and partial results

- Absent fields become missing observations with a canonical reason, never zero.
- Invalid numeric JSON (`NaN`, infinity), non-array roots, invalid DTOs, missing required identity exchange, and overlarge responses are rejected safely.
- Successful batch quotes do not trigger a per-symbol profile request. A profile is requested only
  when a requested classification is absent from the universe identity, average volume is required
  but absent from the quote, or both quote and profile fallback data are needed.
- If batch quote access returns 403, bounded single-symbol quote fallback is attempted. Only when
  every quote route rejects the request is one profile request used to distinguish an invalid
  credential from a quote-subscription limitation. The adapter never performs a profile request
  merely to validate an already successful quote batch.
- After a profile request validates the credential, a 403 from another endpoint is treated as an account/subscription capability gap. The adapter continues independent endpoint work and returns any canonical subset it can support.
- Authentication failure on the initial profile probe remains `E_PROVIDER_AUTH` and is not retried.
- 429 and transient failures follow the bounded HTTP policy. Per-symbol failures produce sanitized partial diagnostics rather than “zero matches.”
- `/provider capabilities` performs explicit endpoint probes and freezes only the features/metrics the account allowed during that probe. `/usage` reports `unavailable`; current official documentation exposes usage through the account dashboard rather than a stable usage endpoint.

## Efficiency and safety bounds

- Maximum fetch request: 250 unique validated symbols.
- Default quote batch: 100 symbols.
- A quote/liquidity-only fetch of up to 100 symbols requires one successful batch-quote request
  when the response supplies every requested quote field. Provider request-budget tests enforce
  this plan and ensure no hidden profile N+1 path returns.
- Account capability discovery is cached in process for five minutes and keyed by provider plus an
  opaque credential generation. Credential replacement/removal/test invalidates the snapshot;
  explicit `/provider capabilities` always probes again. No credential or derivative is cached.
- Default per-provider concurrency: 2 workers; configurable only within 1–8.
- Request starts are paced through a provider-instance gate; HTTP retries are bounded to 1–5 attempts.
- Decoded response content is streamed through the configured 25,000,000-byte adapter limit before
  JSON materialization; JSON array roots are additionally bounded at 100,000 items and excessive
  nesting/recursion is translated to a malformed-response error.
- History always requires explicit `from` and `to` bounds.
- `stock-list` is a provider-defined global listed-security feed. The account-compatible
  `company-screener` fallback is a provider-defined active, non-ETF, non-fund equity subset bounded
  at 10,000 rows. The third `actively-trading-list` route is a provider-defined set of active
  instruments bounded by response bytes/items and is usable only when canonical exchange identity
  is present. None is a guaranteed complete U.S. common-stock universe. The first universe page
  carries a structured limitation diagnostic and FMP screens render it prominently. No
  country/exchange/security-type completeness is inferred.
- TTM endpoints do not always expose an upstream observation timestamp. In that case the
  retrieval time remains an observation watermark, not proof that the underlying TTM values are
  fresh; the capability report discloses this limitation.
- Successful normalized records use injected provider/schema/fetch-plan cache keys. Full enrichment plans additionally cache canonical statement snapshots and explicitly bounded canonical history, allowing a later adapter instance to reuse them without repeating calls. The adapter's no-op default preserves isolated construction, while production bootstrap injects the Phase 8 SQLite cache.
- Cache categories use the Phase 8 TTL contract: universe 24 hours, statements/ratios/history 24 hours, quote-oriented records 5 minutes, and profiles 7 days. Only currently integrated resource types create entries; no raw response, DTO, header, URL, credential, or account metadata is cached.
- A provider request with `refresh=true` bypasses compatible normalized universe, record,
  statement, and history reads and replaces only resources successfully reacquired.
- The live adapter can be exercised only by explicitly selecting `fmp`, securely storing a key with `/apikey set`, and entering `/provider probe <symbol>`. Automated tests never require or read a real key.
