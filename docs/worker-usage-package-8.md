# Package 8: independent reference preparation and usage evidence

Combined with package 7 on `codex/wallet-worker-packages-7-8`, based on package 6.
Main/Render LIVE remains `8708203`; OTA remains 0.8.1624. No release or real test
transaction. Starter and the user's USD35 CoinGecko budget remain constraints.

## Twelve related steps

1. Recheck current deployment and available read-only Render capabilities.
2. Measure the existing production CPU/memory window before this package.
3. Query all available matching CoinGecko-counter logs since the live deploy.
4. Audit INFO logging: Uvicorn's own logging does not guarantee application INFO
   output. Add an explicit handler for secret-free usage counters only.
5. Include a process identifier and uptime so resets can be distinguished; keep
   spot/history attempts and HTTP results separate from billed account credits.
6. Verify CoinGecko's official account/current-key usage schema.
7. Add an operator-only one-shot `/key` reader, with strict numeric allowlisting,
   header-only credential, fixed HTTPS host, timeout and no redirect following.
8. Bound read-only reference preparation across subsequent assets to eight active
   jobs per process, reusing the existing shared, validated provider caches.
9. Start the first coin immediately; prefer completed preparation for later coins
   but never wait for optional warming. Failed warming falls back to original checks.
10. Re-read the latest queued session after preparation, cancel/await child jobs
    on shutdown, and retain one executing operation per owner.
11. Keep owner locks, fresh signal/time checks, wallet/allowance RPC, original DEX
    quotes, durable atomic capital reservations and 60-second signal IDs intact.
12. Add 35 backend tests for lifecycle/concurrency, no owner access during warming,
    all-coin exit bypass, schema validation, redirects and secret-free telemetry.

## What is prepared

Only public USD reference data for actionable local token routes is warmed.
Owner exits, WAIT decisions, remote staged routes and native SELL paths bypass
unused optional reads. Preparation never reads wallet balances, sends approval,
chooses a nonce, reserves capital or constructs an executable quote. Execution
recomputes its signal and revalidates the original provider timestamps after RPC.
The first asset retains the original parallel wallet/price read path. Optional
warm reads retain the existing provider HTTP timeouts and may finish after the
owner's execution pass; they are coalesced per queued owner/asset and awaited on
worker shutdown. Ending a pass must not cancel a shared provider refresh and
impose its cache retry cooldown on other LIVE consumers. No new deadline is
applied to send operations.
This is not general parallel execution of coins sharing Ethereum capital.

## Measured production baseline

Render samples, 6 December 2026, 12:33-13:33 Europe/Zurich, five-minute resolution:
CPU 0.03296-0.03806 against a 0.5 CPU limit (about 6.6-7.6%); memory
161,570,820-168,067,070 bytes (about 154.1-160.3 MiB), limit 512 MiB.
These are observations of the existing release, not a before/after improvement
measurement or proof of capacity under future load.

The exact counter-log query from 10:49:59 UTC through 12:33:19 UTC returned zero
matching records with no further page. This does not establish zero consumption.
The existing INFO logger could be filtered by the default application logger;
the new explicit telemetry handler is tested under a WARNING root logger.

## Account usage remains unverified

Render connector exposes environment-variable names, not values or server-shell
execution. Local operator check returned `PAID_KEY_NOT_CONFIGURED`; that does not
describe the production key, whose variable name was previously confirmed.
The browser fallback failed to initialize with Windows process error 1920.
No key was requested in chat, copied, printed or placed in the frontend.

After an approved release, an operator can run
`python -m backend.coingecko_usage_audit` in the server environment. It performs
one authenticated read and outputs only validated counts plus observation time.
It is not a public endpoint, startup task or recurring request. Missing/invalid
data returns UNAVAILABLE, never zero. Provider bodies and exception details are
not output. No provider plan, rate interval, paid service or setting was changed.

Official documentation distinguishes account totals across all keys from
`api_key_*` totals. Neither proves Nexus attribution when applications share a
key, nor the dollar price or billing-cycle dates. Do not subtract process counters
from account totals without matched observation windows and reset accounting.
Nexus requires its own key-level dashboard evidence or application instrumentation.

Sources: [official API usage schema](https://docs.coingecko.com/reference/api-usage)
and [official dashboard report guide](https://support.coingecko.com/articles/8955212165-how-to-check-your-api-usage).

## Validation

Final focused backend tests: 55 passed. The earlier full local backend/root suite: 5,808 passed,
12 skipped and the same five legacy failures (three old strategy expectations,
BTC/ETH-only market expectation, version 0.5.0 expectation). A timing-sensitive
worker-isolation test initially timed out during Windows HTTP-client setup;
its network-free fixture now excludes SSL initialization from scheduling tests.
The unchanged three-second scheduling bound passes. Final GitHub checks are
recorded in the combined PR and Space. Real PostgreSQL cases skipped locally,
physical devices, actual on-chain execution and post-release measurements remain
separate evidence requirements.
