# Technical Indicators, Scores, Explainability, and Risk Warnings

## 1. Version contract

Phase 7 defines three independent analytics versions:

- local indicator algorithm: `local-indicators-v2`;
- each built-in strategy score: `1.0.0`, stored with its score name on the request and match;
- general risk-warning rules: `risk-warnings-v1`.

A formula, lookback, input basis, factor weight/range, or warning threshold change requires a new
corresponding version. Strategy definition version `1.0.0` remains unchanged because Phase 7 does
not change its Phase 6 eligibility predicates or score formulas; it adds explicit score identity,
confidence, provenance, explanations, and the general warning policy.

All arithmetic uses canonical `Decimal` or integer values. Missing data remains null with an
explicit status/reason. No analytics path substitutes zero for missing data.

## 2. Historical input policy

Local calculations consume canonical daily OHLCV bars in newest-first order. The history series
must declare `split_adjusted`. Provider adapters are responsible for producing internally
consistent split-adjusted OHLCV before the canonical boundary. A series declared `unadjusted` or
`unknown` produces missing derived observations with `INVALID_SOURCE_VALUE`; adjusted and
unadjusted inputs are never mixed silently. The optional source `adjusted_close` field is retained
for provenance and validation, while calculations use the canonical adjusted OHLCV fields.

Each supplied bar counts as one eligible trading session. Duplicate or non-descending session
dates are invalid. Weekends, holidays, suspensions, and other calendar gaps are not synthesized or
interpolated; only supplied sessions count toward a lookback. Without an approved exchange
calendar, the calculator cannot determine whether a missing calendar date should have traded.

The derived observation uses the history provider as its source, the newest session date as its
as-of marker, the history retrieval timestamp as `observed_at`, and `local-indicators-v2` as its
`derivation_version`.

## 3. Indicator definitions

| Indicator | Minimum bars | Phase 7 definition |
|---|---:|---|
| SMA20 | 20 | Arithmetic mean of the newest 20 adjusted closes, including the current session |
| SMA50 | 50 | Arithmetic mean of the newest 50 adjusted closes, including the current session |
| SMA200 | 200 | Arithmetic mean of the newest 200 adjusted closes, including the current session |
| RSI14 | 15 | Wilder RSI: seed average gain/loss with 14 chronological close changes, then Wilder-smooth every later supplied change |
| ATR14 | 15 | Wilder ATR: true range is the maximum of high-low, absolute high-previous-close, and absolute low-previous-close; seed 14 ranges, then Wilder-smooth later ranges |
| ATR14 percentage | 15 | ATR14 divided by the newest adjusted close; canonical ratio (`0.08` means 8%) |
| 20-day high breakout | 21 | Current adjusted close is at or above the maximum adjusted high of the preceding 20 supplied sessions |
| 52-week high breakout | 253 | Current adjusted close is at or above the maximum adjusted high of the preceding 252 supplied sessions |
| Relative volume | 21 | Current adjusted session volume divided by the arithmetic mean of the preceding 20 supplied session volumes |

Constant prices produce RSI14 of 50. A positive-gain series with zero average loss produces 100.
ATR14 may be zero when every real true range is zero. ATR14 percentage is missing when current
close is zero or negative. Relative volume is a real zero when current volume is zero and its
baseline is positive; it is missing when the 20-session baseline is zero. Insufficient lookback is
`MISSING/INSUFFICIENT_HISTORY`. Invalid adjustment state or denominator is
`MISSING/INVALID_SOURCE_VALUE`. Infinite and NaN inputs are rejected by canonical models.

## 4. Strategy-specific scores

There is no universal stock score. Each built-in strategy owns one independent score:

| Strategy | Score name | Score version |
|---|---|---|
| Rapid Movers | Momentum Score | `1.0.0` |
| Volume Breakout | Volume Score | `1.0.0` |
| Technical Breakout | Breakout Score | `1.0.0` |
| Undervalued | Value Score | `1.0.0` |
| Growth | Growth Score | `1.0.0` |
| Quality | Quality Score | `1.0.0` |
| Custom | unscored | none |

The version `1.0.0` scores are deterministic screening heuristics, not empirically validated
performance forecasts. Their absolute factor transforms are intentionally frozen for historical
reproducibility; future validation or recalibration must publish a new score version.

Exact factors, ranges, weights, and eligibility thresholds are in `STRATEGY_DEFINITIONS.md`.
Every linear factor is clamped to 0 through 1. A boolean confirmation is 1 for true and 0 for
false. Weighted component points are `normalized factor × weight × 100`; their sum is therefore
bounded from 0 through 100.

Only `AVAILABLE` inputs, or explicitly allowed `STALE` inputs, participate. An unavailable factor
contributes no points and its weight is removed from `score_coverage`. The remaining factors are
not renormalized. `score_coverage` is the score confidence/coverage indicator: 1 means all weighted
inputs were present, while a lower value discloses reduced input coverage. It is not a probability
or a statement that a security is safe.

Each contribution records factor code, supporting canonical metrics, weight, normalized component
value, weighted points, availability, and explanation. Scores and component points are rounded
only after exact calculation for stable rendering/storage. Ranking ties use score descending,
coverage descending, symbol ascending, then instrument ID ascending.

## 5. Match explainability

Every `ScreeningMatch` exposes:

- passed required filters through stable IDs and full filter evaluations;
- available optional score criteria that earned zero points as `failed_optional_filters`;
- all score contributions, including unavailable components;
- up to three deterministic `top_reasons`, ordered by component points then stable factor code,
  with passed filters used when a match is unscored;
- explicit missing and stale metric-name lists;
- per-observation provider, as-of timestamp, observed-at timestamp, freshness, and derivation
  version;
- independent risk warnings with stable codes and rule versions.

An optional score criterion is not an eligibility predicate. Its failure can lower a score but
cannot remove an otherwise eligible match. Explanations state observed rule/component behavior and
do not recommend a transaction.

## 6. General risk-warning rules

General rules are evaluated only against available canonical values. A stale market observation
creates `STALE_MARKET_DATA` but does not also trigger a threshold warning from its stale numeric
value. Strategy-specific warning rules remain additive; duplicate stable codes are emitted once.

| Code | Trigger | Severity |
|---|---|---|
| `LOW_DOLLAR_VOLUME` | dollar volume below 5,000,000 | caution |
| `LOW_ABSOLUTE_VOLUME` | session volume below 500,000 shares | caution |
| `HIGH_VOLATILITY` | ATR14 percentage at or above 8% | high |
| `LOW_PRICE` | price below 5 | caution |
| `MICRO_CAP` | market capitalization below 300,000,000 | caution |
| `MISSING_FINANCIAL_DATA` | any of trailing P/E, ROE, free cash flow, or debt/equity is unavailable in the result | caution |
| `STALE_MARKET_DATA` | any present market observation is stale | caution |
| `NEGATIVE_EARNINGS` | available net margin is below zero | high |
| `NEGATIVE_FREE_CASH_FLOW` | available free cash flow is below zero | caution |
| `HIGH_DEBT` | debt/equity is above 2.0 | high |
| `RSI_OVERHEATED` | RSI14 is at or above 70 | caution |
| `EARNINGS_DATA_UNAVAILABLE` | none of trailing P/E, net margin, or EPS growth is usable in the result | info |
| `PROVIDER_CAPABILITY_LIMITATION` | a reported limitation intersects a screen metric or required broad feature | caution |

These transparent initial thresholds are product reference points, not safety ratings or
investment recommendations. Missing financial/earnings warnings disclose the data present in the
result without forcing extra provider requests solely to populate warnings. Product/data review is
required before treating the thresholds as final production defaults.
