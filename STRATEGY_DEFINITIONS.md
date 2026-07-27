# MVP Strategy Definitions

## Contract

All strategies below remain definition version `1.0.0`. The six scored strategies also store an
independent score name and score version `1.0.0`; Custom is unscored. Thresholds use canonical units from
`DATA_DICTIONARY.md`: ratios are decimals (`0.15` is 15%), share counts and currency amounts are
unabbreviated, and all arithmetic uses `Decimal`. Any change to a default predicate, factor
transform, weight, coverage target, default sort/columns, or warning rule requires a new strategy
version. A completed `ScreeningRequest` freezes both strategy ID and version.

Eligibility filters use flat `AND`. Score is calculated only after eligibility. Every linear factor
is clamped to `[0, 1]`, multiplied by its weight and 100, and summed without renormalizing missing
factors. Coverage is the sum of available factor weights. Score ties use coverage descending,
symbol ascending, then instrument ID ascending. Custom is unscored and sorts by symbol then
instrument ID.

The coverage target creates `LOW_SCORE_COVERAGE`; it does not change eligibility. Coverage is the
score confidence/input-coverage indicator, not a probability. Risk warnings are independent from
score. `STALE_DATA_USED`, `MISSING_DATA_INCLUDED`, and the general `risk-warnings-v1` rules in
`ANALYTICS_MODEL.md` are generated in addition to the strategy rules below.

All `1.0.0` scores are transparent deterministic research heuristics. They have not been
empirically validated as forecasts of future returns and must not be described as investment
recommendations. Recalibration or a change in factor basis requires a new version.

## Rapid Movers 1.0.0

Score: Momentum Score `1.0.0`.

Default filters: price `>= 1`; daily change `>= 5%`; volume `>= 500,000`; relative volume `>= 1.5`;
dollar volume `>= 5,000,000`.

| Factor | Transform range | Weight |
|---|---:|---:|
| Daily change | higher, 5% to 30% | 35% |
| Relative volume | higher, 1.5 to 8.0 | 25% |
| Volume | higher, 500,000 to 10,000,000 | 15% |
| Dollar volume | higher, 5,000,000 to 150,000,000 | 25% |

Coverage target: 100%. Warnings: `LOW_PRICE` below 5; `EXTREME_DAILY_MOVE` at or above 20%.

## Volume Breakout 1.0.0

Score: Volume Score `1.0.0`.

Default filters: relative volume `>= 2`; volume `>= 750,000`; dollar volume `>= 10,000,000`; daily
change `> 0` as positive price confirmation.

| Factor | Transform range | Weight |
|---|---:|---:|
| Relative volume | higher, 2.0 to 8.0 | 40% |
| Volume | higher, 750,000 to 10,000,000 | 20% |
| Dollar volume | higher, 10,000,000 to 150,000,000 | 25% |
| Daily change | higher, 0% to 15% | 15% |

Coverage target: 100%. Warning: `EXTREME_DAILY_MOVE` at or above 20%.

## Technical Breakout 1.0.0

Score: Breakout Score `1.0.0`.

Default filters: 20-session high breakout is true; relative volume `>= 1.2`; RSI14 is between 50
and 75. SMA alignment is a scoring dimension because the MVP filter grammar compares a metric only
to literal operands; cross-metric `price > SMA` predicates are not exposed as hidden filters.

| Factor | Transform range | Weight |
|---|---:|---:|
| Price above SMA20 | relative spread, 0% to 15% | 20% |
| Price above SMA50 | relative spread, 0% to 25% | 20% |
| Price above SMA200 | relative spread, 0% to 50% | 20% |
| 20-session breakout | true = full factor | 20% |
| Relative volume | higher, 1.2 to 5.0 | 10% |
| RSI14 | higher, 50 to 70 | 10% |

Coverage target: 80%. Warning: `RSI_OVERHEATED` at or above 70.

Local indicator definition `local-indicators-v2` uses provider-independent descending,
split-adjusted daily bars: SMA includes the current session; RSI14 and absolute ATR14 use Wilder
smoothing and require at least 15 bars; ATR14 percentage divides ATR14 by current adjusted close;
a breakout means current close is at or above the maximum high of the preceding 20 or 252
sessions; relative volume compares current volume with the preceding 20-session mean. Exact
lookbacks, adjustment/missing-session rules, and zero behavior are in `ANALYTICS_MODEL.md`.

## Undervalued 1.0.0

Score: Value Score `1.0.0`.

Default filters: trailing P/E between `0.01` and `15`; price-to-book `<= 3`; EV/EBITDA `<= 12`;
free-cash-flow yield `>= 3%`; ROE `>= 10%`; debt-to-equity `<= 1.5`. The strictly positive P/E
lower bound prevents negative earnings from qualifying as cheap.

| Factor | Transform range | Weight |
|---|---:|---:|
| Trailing P/E | lower, 5 to 15 | 25% |
| Price-to-book | lower, 0.5 to 3.0 | 15% |
| EV/EBITDA | lower, 4 to 12 | 20% |
| FCF yield | higher, 3% to 12% | 20% |
| ROE | higher, 10% to 30% | 10% |
| Debt-to-equity | lower, 0 to 1.5 | 10% |

Coverage target: 100%. Warning: `LEVERAGE_CAUTION` above debt-to-equity 1.0.

## Growth 1.0.0

Score: Growth Score `1.0.0`.

Default filters: revenue growth `>= 15%`; EPS growth `>= 15%`; operating margin `>= 10%`; free
cash flow `> 0`.

| Factor | Transform range | Weight |
|---|---:|---:|
| Revenue growth | higher, 15% to 60% | 30% |
| EPS growth | higher, 15% to 75% | 30% |
| Operating margin | higher, 10% to 35% | 20% |
| Free cash flow | higher, 0 to 100,000,000 | 20% |

Coverage target: 100%. Warning: `EXTREME_EPS_GROWTH` at or above 75% because comparison-base effects
may dominate.

## Quality 1.0.0

Score: Quality Score `1.0.0`.

Default filters: ROE `>= 15%`; ROA `>= 7%`; ROIC `>= 10%`; operating margin `>= 12%`; free cash
flow `> 0`; debt-to-equity `<= 1`.

| Factor | Transform range | Weight |
|---|---:|---:|
| ROE | higher, 15% to 35% | 20% |
| ROA | higher, 7% to 20% | 15% |
| ROIC | higher, 10% to 30% | 20% |
| Operating margin | higher, 12% to 35% | 20% |
| Free cash flow | higher, 0 to 100,000,000 | 15% |
| Debt-to-equity | lower, 0 to 1 | 10% |

Coverage target: 100%. Warning: `LEVERAGE_CAUTION` above debt-to-equity 0.8.

## Custom Screener 1.0.0

Custom has no default predicates, factors, or strategy-specific warning rules. It retains and uses
only session filters, returns `score: null` with zero score coverage, and uses stable symbol and
instrument-ID ordering. Configurable custom scoring is not part of Phase 6.

## Missing-data modes

- `exclude` (default): the first stage with a missing, error, invalid, or disallowed stale filter
  value stops that candidate as `excluded_missing`.
- `include`: an unevaluable filter is allowed to continue; an explicit failure still excludes the
  candidate. A final eligible row is `matched_with_missing` and carries `MISSING_DATA_INCLUDED`.
- `show`: an unevaluable candidate is not ranked and appears separately as `shown_missing` for
  review. This preserves the distinction from `include` while avoiding unnecessary later fetches.

When `--allow-stale` is set, a stale retained value can be evaluated, remains marked as used stale,
and generates `STALE_DATA_USED`. Provider acquisition failure remains a data failure or partial run,
not a missing metric and not a zero-match success.
