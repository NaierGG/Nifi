# 2026-07-27 Code and Product Audit Remediation

## Scope

This maintenance pass responds to `Nifi_Code_Audit_2026-07-27.md` without changing frozen
strategy/score formulas, canonical metric meanings, persistence schemas, security boundaries, or
the `1.1.0` package version. Automated provider tests use synthetic fixtures and no real FMP key.

## Implemented

| Audit item | Resolution |
|---|---|
| FMP profile N+1 | Quote-only plans use batch quote data and request profiles only for required classification/fallback fields. Request-budget tests enforce zero profiles on a successful quote-only batch. |
| Repeated capability probes | Five-minute process-local cache keyed by provider plus opaque credential generation; set/remove/test invalidate it and explicit inspection refreshes it. |
| SOCKS environment startup failure | HTTPX provider clients use `trust_env=False`; HTTPS verification, explicit timeouts, response bounds, and retry policy remain unchanged. |
| Uncertain/global FMP universe | Capability and first-page diagnostics state that `stock-list` is global/provider-defined. Global coverage and 10,000-security truncation warnings render before ranked results. |
| Quote-only identity regression | Record merging preserves richer universe identity when a quote cannot supply classification fields. |
| 80-column result overload | Standard-width run output uses compact result cards without numeric ellipsis. |
| Score overclaiming | Run/results/detail output and strategy documentation label current scores as experimental deterministic research heuristics. |
| Stale current documentation | Security/contribution/release documents identify current `1.3.0` state or explicitly label historical Phase 10 evidence; `CHANGELOG.md` is maintained. |

## Deliberately deferred decisions

These findings require new versioned data/product contracts and were not guessed during a
maintenance pass:

1. `us-common-stocks-v1` inclusion/exclusion, exchange, security-type, and currency policy.
2. One canonical basis for provider versus locally calculated relative volume/SMA values.
3. Metric-specific market-calendar freshness profiles and an `unknown` freshness state.
4. Scale-free, currency-safe score `2.0` formulas and point-in-time empirical validation.
5. Live-account 50/500/5,000-symbol request/latency/quota validation.
6. Branding/package/command migration, source-file decomposition, CI, dependency lock/SBOM,
   public license, signed distribution, and enterprise proxy/custom-CA support.

Until those decisions are completed, Nifi must not claim complete U.S.-market coverage, verified
predictive scores, or production-supported live-provider performance.

## Verification

See the current section of `PROJECT_STATE.md` for commands and actual results from this workspace.
