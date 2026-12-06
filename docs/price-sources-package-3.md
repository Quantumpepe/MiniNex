# Price sources and CoinGecko audit — 6 December 2026

Separate development branch `codex/price-worker-package-1`, draft PR #214.
Before this package, main and Render LIVE were verified at
`83590d073e2d86d01291b695facaba0a804e744e`; branch started at `b61e418`.
No deployment, real transaction, tariff change or main merge.

## Completed work (13 related steps)

1. Rechecked repository/main/deployed version and Render environment key names.
2. Searched repository code for all CoinGecko usage, including non-backend code.
3. Verified current official provider schemas and historical granularity limits.
4. Queried public Bitstamp markets/tickers and Coinbase products/ticker over TLS.
5. Added exact enabled spot/USD market discovery; no symbol migration guesses.
6. Added Bitstamp batch fallback with original timestamps and source attribution.
7. Added Coinbase fallback for discovered USD pairs with fresh last-trade times.
8. Validated finite positive price, bid/ask spread, last-price proximity, depeg,
   90-second maximum age and at most five seconds future skew.
9. Shared successful and failed alternative requests across consumers; metadata
   caches one hour, tickers 60 seconds, 429 cooldown at least five minutes.
10. Connected references to EVM/legacy ETH policies, native source budgets and
    PAPER gas estimates; financial state and execution remain separate.
11. Coalesced identical historical lookups, bounded cache to 128 entries for five
    minutes, negative caching and shared historical-provider 429 cooldown.
12. Added secret-free process counters for every spot/history transport attempt,
    HTTP status and transport failure; updated misleading reference source labels.
13. Added regression tests, corrected time-dependent test fixtures, updated docs
    and living Space log.

## Additional source verification

Read-only API probe on 6 December: Bitstamp listed enabled spot/USD markets and
provided quotes passing the parser for all 12 coins plus USDC/USDT. Coinbase
listed all except TRX and USDC; its ETH/USD ticker endpoint was also checked.
Listing is not proof of continuous quote availability. Deterministic tests cover
all 14 identifiers; they do not establish continuous production performance.
Coinbase is used only after Bitstamp cannot supply a requested fresh reference.
No assumed USDC/USD parity, USDT/USD conversion or MATIC/POL substitution.
Successful cached prices retain their provider timestamp and are revalidated.
Failed refreshes never return the previous successful response.

These sources supply policy/native capital and PAPER gas reference calculations.
The independent market/signal verification loop (Binance, Kraken, CoinGecko and
existing BTC/ETH Bitstamp fallback) is unchanged. DEX/bridge executable quotes,
balances, nonce coordination and atomic capital reservations remain mandatory.

## Entire MiniNex CoinGecko call inventory

| Transport | Consumers | Accounting / bound |
| --- | --- | --- |
| `/simple/price` | extra market loop, EVM policy, legacy ETH policy, native source evidence indirectly, PAPER gas model | One process-wide batch of 14 IDs; default authenticated 60s, unauthenticated 120s; original timestamp checks per consumer |
| `/coins/{id}/market_chart/range` | historical execution costs/fills, durable USD proof and accounting callers | Exact asset/block lookup coalescing; five-minute evidence/failure cache; original 180s observation gap retained |

Only these two production transport sites call CoinGecko. Endpoint allowlists
and header-only key routing remain in `coingecko_provider.py`. No frontend or
mobile API credential is introduced. Unused historical public-base constant
removed. Current price source labels now retain alternative provenance.

The Pro variable name exists on Render, independently confirmed by the user's
masked screenshots. Variable existence does not prove a valid key or tariff.
The tool exposes names only, not secret values or billing usage. A filtered
Render log query returned no records; this is not evidence of zero failures or
zero usage. No current account/month/Nexus totals could be verified here.

At uninterrupted 60s polling: about 43,200 spot batches per 30 days per process;
at 120s: about 21,600. Add history, restarts/config changes, other processes and
other applications. The requested $35 subscription is a constraint, not verified
credit capacity. New counters reset on process restart and are attempts/statuses,
not billed credits; no claim that they measure the full shared account. They
become operational only after an explicitly approved release. Account dashboard
or authenticated `/key` data remains needed to reconcile actual usage and Nexus.

Historical API auto-granularity can be hourly for past-day windows. Existing
180-second evidence requirements deliberately remain; coarse history must not
be converted into invented minute-level evidence or replaced by today's price.
No paid Enterprise interval, plan upgrade or new service has been introduced.

## Sources

- [Bitstamp official markets and ticker schemas](https://www.bitstamp.net/api/)
- [Coinbase official product ticker](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-ticker)
- [CoinGecko historical range granularity](https://docs.coingecko.com/reference/coins-id-market-chart-range)
- [CoinGecko account usage endpoint](https://support.coingecko.com/articles/1894202112-how-to-check-your-api-call-usage-via-endpoint)

## Validation and remaining release checks

Results are recorded in the PR and living Space log after the final run.
Physical devices, real on-chain execution, production latency/resource use and
account-wide credit reconciliation remain open. No strategy/OTA/UI/fee-model
changes. Fallbacks improve availability only where current evidence exists.
