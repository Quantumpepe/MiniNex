# Price references and worker isolation package 1

## Verified starting point

On 2026-12-06 GitHub `main` and Render's live deployment both referenced
`83590d073e2d86d01291b695facaba0a804e744e`. The separate development branch is
`codex/price-worker-package-1`. Render `mininex-backend` uses one Starter
instance (0.5 CPU / 512 MB), auto-deploys `main`, has previews disabled and
currently has no configured health-check path. No Render setting was changed.

## Completed package

1. Verified repository read/write access, current main and deployed commit.
2. Created an isolated checkout and development branch from that exact commit.
3. Created the requested ChatGPT Space and its living project log.
4. Recorded the existing regression baseline before integrating changes.
5. Centralized `/simple/price` into one process-wide batch for 12 coins and
   USDC/USDT, shared by market data, both policy paths and PAPER gas estimates.
6. Serialized concurrent refreshes; cache results are defensive copies, so a
   consumer cannot overwrite another consumer's prices or provider timestamps.
7. Applied shared cooldown to HTTP errors and HTTP 429, including Retry-After;
   repeated owner requests cannot bypass the provider retry deadline.
8. Invalidated cached data after endpoint, credential or interval changes.
9. Retained per-consumer freshness/peg validation: LIVE still rejects stale,
   future, missing, nonfinite or invalid prices. A failed refresh does not serve
   the previous successful batch. Partial data cannot authorize an invalid pair.
10. Removed the unnecessary USDC dependency from PAPER native-gas estimates;
    each chain still requires a fresh native-token reference and verified chain
    identity. Missing routes retain the existing labeled indicative fallback.
11. Moved capture-only historical token pricing into its own managed task;
    slow history capture cannot hold the LIVE signal loop. Startup is idempotent,
    shutdown cancels/awaits the task and a failed capture does not kill it.
12. Added deterministic tests for concurrency, failures, credential rotation,
    invalid prices, shared consumers, accounting isolation and task lifecycle;
    preserved checks for receipt-before-send and native settlement ordering.

## Safety and cost scope

The shared service contains market data only. LIVE/PAPER balances, executions,
ledgers, budget reservations and histories remain separate. No strategy, budget,
nonce, idempotency, fee model, OTA, wallet or frontend code was changed.
Send-capable reconciliation remains ordered in the original signal loop.

Existing CoinGecko server-only plan routing and configured polling intervals
are unchanged. At a 60-second interval, steady successful spot polling has an
upper bound of about 43,200 batches per 30 days per process (apart from config
changes/restarts), replacing duplicate spot calls. This is not a verified total
account credit budget: historical queries, other applications such as Nexus,
subscription credits and billing still require separate measurement. No new
service, paid provider or infrastructure upgrade was added.

Kraken/Bitstamp market-reference fallbacks retain their existing validation.
No new source is claimed as a validated replacement for policy USD references;
the policy path still fails closed if its required fresh CoinGecko data is absent.

## Validation and remaining work

Local baseline (Python 3.14.2, isolated environment): 5,695 passed, 10 skipped,
5 failed. The five failures are existing tests under `tests/`: small-budget buy,
two legacy strategy exits, an endpoint expecting only BTC/ETH, and an endpoint
expecting version 0.5.0 instead of 0.8.6. They are not silently redefined here.
The focused changed-area run passed all 169 tests. Final full-run and PR CI
results are recorded in the Space and PR.

Remaining: fair 20-session pagination, removal of the global gather barrier,
parallel read-only per-asset preparation with wallet-chain serialization and
atomic shared-capital reservations, 30-second loop scheduling and 60-second
signal dedup review, alternative policy reference evidence, provider credit
measurement, app polling/history, stale labels, healthcheck and historical net
strategy comparisons across 12 coins and LONG/SPOT_SHORT/AUTO. PAPER cooldown,
max additions and strategy thresholds are unchanged pending that comparison.

Physical-device tests, real PostgreSQL tests where skipped locally, production
resource measurements and real on-chain execution remain explicit open checks.
No real transaction, merge to main or live deployment is part of this package.
Release requires explicit user approval. The Space is updated at the end of
each completed package; no background maintenance is implied.
