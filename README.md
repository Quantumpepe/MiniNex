# MiniNex — separate LIVE and PAPER trading

Current implementation as of 6 December 2026: twelve market assets, owner-scoped
LIVE routes and persistent private PAPER sessions. Shared verified market data
does not imply shared capital, execution, accounting or history. LIVE availability
depends on owner consent, session state, balances and fresh execution evidence.
The React/Capacitor app includes Privy wallets and a web-only OTA updater.
The 5% profitable-realized-trade fee model is unchanged.

- `/health` reports process liveness and deployed commit; it does not query
  databases, wallets or providers, and does not verify a trading session.
- `/api/system/status` describes service scope, separately from owner readiness.
- `/` retains deprecated public-demo flags for compatibility; they do not
  describe whether a user's LIVE session is enabled.
- `/api/trading/capabilities` is a legacy preparation preview. Current LIVE
  state comes from authenticated owner/session/permission endpoints.
- Backend API version, OTA version and native ABI are distinct identifiers.
- Private PAPER sessions persist; public demo portfolios are separate.

See [status and health semantics](docs/status-health-package-5.md) and
[mobile setup](frontend/README.md). A visible wallet, a price or HTTP 200 does
not authorize a trade. Device/on-chain execution requires separate evidence.

## Historical development notes (not current global status)

The following version/stage sections document earlier milestones. Statements
such as “still disabled” and “future integration” apply to that stage or the
public demo, not all current private sessions.

## V0.6 — BTC/ETH paper AUTO + Android/iOS app

Independent BTC/ETH market monitoring and **simulated**, paper-only AUTO
strategy. The local Capacitor mobile project is in [frontend/](frontend/README.md).

- FastAPI backend on Render supplies read-only BTC/ETH prices and a paper portfolio.
- React/Capacitor 8 app bundles UI for Android and iOS; DE/EN selectable.
- No public frontend website or Render Static Site is required.
- Android debug APK is built via GitHub Actions (when workflow succeeds).
- iOS install requires macOS/Xcode and Apple development signing.

**No wallet integration or real orders are enabled.** Paper balances reset on
server restart; estimated profits are demonstrations, not live trading results.

See [mobile setup](frontend/README.md). The repository is currently PUBLIC;
make it private under GitHub Settings if source-code privacy is required.

### V0.6 compact phone Home

The Home screen is designed to fit a phone viewport without vertical scrolling: DE/EN language switch, BTC/ETH selection, estimated demo portfolio, verified market sparkline, paper AUTO status and net P/L. More extensive Trade/Wallet/Settings pages can scroll when necessary. Real orders remain disabled; users can install only through the official stores after review and signing.

## V0.7.1 Privy identity verification
MiniNex now includes a fail-closed identity-only GET /api/auth/me endpoint. It requires a valid Privy JWT signed by the configured MiniNex public verification key; no real wallets, funds, trades or positions are enabled by this endpoint. Deployment requires setting MININEX_PRIVY_VERIFICATION_KEY in Render. See frontend/README.md.

## MiniNex V0.8 PostgreSQL persistence (identity-only)
- Configure `DATABASE_URL` in the Render MiniNex backend service with the Render Postgres **Internal Database URL**. Never paste the URL or credentials into GitHub, frontend, screenshots or chat.
- `GET /api/account` requires the valid MiniNex Privy JWT, registers that user's DID, and initializes private BTC/ETH fee ledgers without enabling deposits or live trading. A missing/unreachable database returns HTTP 503 and existing public paper-market endpoints remain separate.
- The ledger is backed by PostgreSQL and uses transaction-locked, idempotent event IDs to prevent double charging. Fee rate is fixed at 5% of cumulative realized net USD gains exceeding the previous HWM after loss recovery. Results are *assessed only*; no payout or collection exists.
- No public endpoint can append trade events. That write path must only be connected to a future fully verified live settlement engine. Paper engine balances/trades remain ephemeral and do **not** enter the live fee ledger.
- The HWM rules require correct verified realized-cost accounting and fiat normalization before future live use. Additional equity-HWM checks, deposits/withdrawals, trading authorization, native BTC handling and audit checks are still required.


## V0.8.1 Privy + PostgreSQL Render-Shell system test
On your Render MiniNex backend **Shell**, run `python -m backend.diagnostics`. It safely validates:
1. A correctly formatted ES256 public verification key (without printing it).
2. Rejection of missing/invalid tokens.
3. An isolated temporary PostgreSQL account with separate BTC/ETH zeroed HWM rows.
4. Reading those rows from a fresh database connection, then deleting the temporary account.
The diagnostic **does not** prove that a real user can log in via Privy inside an Android/iOS Capacitor app; that still needs a real device with login allowed origins. It never accesses the user's wallet, makes trades, or collects fees. Actual schema is initialized by the prior DB setup.

## LIVE roadmap – ETH step 1 (quote preflight)

The backend now offers an authenticated, **read-only real Uniswap V3 Ethereum
mainnet quote** endpoint for ETH ⇄ USDC/USDT, with verified Privy wallet
ownership, independently fetched balances, exact base-unit input and strict
route/recipient checks. Requires a secret `MININEX_UNISWAP_API_KEY` on Render.
No transaction is sent, no live trade authority is granted and the demo trading
logic is unchanged. See [the full integration plan](backend/LIVE_ETH_INTEGRATION.md)
for the eight still-required LIVE execution components and safety gates.

### ETH LIVE stage 2 – independent risk controls (still disabled)

The backend also has dedicated user-scoped LIVE ETH capital/order/daily spending
caps and a `POST /api/live/eth/stop` kill switch. A saved limit is NOT a Privy
wallet authorization: all accounts start paused and no endpoint may enable
trading. See [LIVE ETH plan](backend/LIVE_ETH_INTEGRATION.md). The Android
frontend and the BTC/ETH simulation are unchanged.

### ETH LIVE stage 3 – server-verified Privy signer (read-only)

`GET /api/live/eth/authorization` now inspects the independent user-owned
Ethereum wallet and its exact additional signer / override-policy **ID**
directly in Privy's server records. A matching ID **does not prove the policy
rules are safe**, and the endpoint never enables trading. Before real
execution, MiniNex still needs an audited restrictive policy, explicit
user consent/revocation, an authenticated intent/order lifecycle, and
receipt reconciliation. See [ETH LIVE integration](backend/LIVE_ETH_INTEGRATION.md).

### ETH LIVE stage 4 – wallet-side safety controls

The mobile wallet now has an independent ETH LIVE section for persistent
capital/order/daily caps, verified Privy signer status, immediate backend stop,
and a separately confirmed Privy wallet signer revocation action. **Privy's
removeSigners removes all additional signers**; the screen warns before action.
There is no grant/enrollment button until the policy contents and execution
engine have passed security checks. ETH LIVE trading is not yet active.
Frontend changes are checked by GitHub CI with npm tests and a Vite build.

### LIVE stage 5 – shared BTC/ETH order history and reconciliation states

A new per-Privy-account, PostgreSQL-backed **LIVE order intent ledger** provides
a shared lifecycle for ETH and future native BTC execution:
RESERVED, SENDING, RECONCILIATION_REQUIRED, SUBMITTED, CONFIRMED, and
terminal failure/cancellation states. The authenticated
`GET /api/live/orders/{ETH|BTC}` API is **read-only**. A timed-out broadcast
cannot be blindly retried as a new transaction. Actual order creation,
wallet signing and live execution remain hard-disabled until the separate
authorization and receipt-verification engine is implemented.

### ETH LIVE stage 6 – Privy restricted policy inspection

Authenticated `GET /api/live/eth/policy` can independently retrieve Privy's
real ETH signer policy rules and compare them with an operator-pinned SHA-256,
strict Ethereum mainnet, recipient, calldata, amount, router and expiry checks.
The checks are deliberately conservative, not an external security audit:
**one shared policy is not sufficient for every user's wallet without binding
their own recipient and budget.** Adding signers and sending trades are still
disabled until user-specific policies, full authorization and the live
transaction executor are securely completed.

### Eight-coin LIVE roadmap and central GO LIVE gate

MiniNex's planned native LIVE order is **BTC, ETH, BNB, POL, SOL, XRP, ADA and
TRX last**. USDC/USDT remain settlement assets, not trading engines. The
authenticated `GET /api/live/readiness` lists each native network, candidate
settlements and twelve mandatory safety gates. Every engine and the future
single operator GO LIVE action remain locked. The existing BTC/ETH PAPER
features, account schema and ETH quote development are not reclassified as
LIVE. See [the eight-chain rollout specification](backend/LIVE_EIGHT_CHAIN_ROLLOUT.md).

### ETH LIVE stage 7 – unsigned Uniswap swap preview

An authenticated `POST /api/live/eth/swap-plan` can check an actual USDC/USDT
approval, request a fresh Uniswap ETH quote and request a simulated unsigned
swap using Universal Router 2.1.2. The backend only returns validated
outer-transaction metadata, NEVER raw calldata, signer authorization, or a
broadcasted transaction. Nested router command validation and real mainnet
receipt handling still block GO LIVE. See
[ETH LIVE integration](backend/LIVE_ETH_INTEGRATION.md).

### BTC LIVE stage 1 – native cross-chain quote (no transfers)

`POST /api/live/btc/quote` can request a **read-only indicative**
THORChain quote between native BTC and Ethereum USDC/USDT. The provider
never receives a wallet destination address and MiniNex never receives a
spendable deposit address or memo. The server checks each user's verified
Privy BTC/Ethereum wallets, balance/fee reserves, quote denominations
and excessive price impact. This is **not BTC LIVE**: no automatic signing,
fees guaranteed, receipt verification or transactions. The public quote
API is rate-limited and must be replaced or supplemented for production.

### Compact eight-coin wallet layout (planned)

Target selection order: **BTC · ETH · BNB · POL / SOL · XRP · ADA · TRX**.
The eventual Wallet trading selector uses a **4×2 grid** with a compact
scrollable area (no visible scrollbar) and a separately expandable real-wallet
balance summary. Each coin opens only its own settings. Current BTC/ETH UI,
PAPER settings, trading capital and user funds remain unchanged until native
wallet and execution adapters for each added coin are proven. **POL is
registered for LIVE preparation, not enabled for trades or wallet deposits.**

### Eight-coin compact phone UI – implemented in frontend, trading unaffected

Wallet trading preferences and the Home coin picker now use one shared 4×2
button grid in the exact order BTC, ETH, BNB, POL, SOL, XRP, ADA, TRX.
Each button stays clickable; the selector has its own bounded scrolling
viewport and hidden scrollbar. Selecting a coin opens a separate area
below it; clicking it again closes it, while typing or saving never closes
the settings. The existing account-bound BTC/ETH PAPER mode, budget and
stop controls are unchanged; the other six coins show **in preparation**,
with no fictitious prices, wallet balances or funding instructions.

The real verified-wallet balances card is now tap-to-expand, showing the
same blockchain-verified BTC/ETH/USDC/USDT units as before. Balances for
the additional chains are deliberately unavailable until each chain's
wallet and balance verification is integrated. This is a frontend/UI
milestone, not a live trading launch. No new backend execution route,
grant, deposit or operator GO LIVE control was introduced.

### Wallet addresses now shown per coin

The separate `Wallet-Adressen` accordion has been removed. Each of the
eight coin buttons opens its own information panel; **BTC and ETH**
show their own Privy-linked public address there, with existing
show-full-address and copy controls. BTC auto-wallet provisioning stays
active when an authenticated user opens Wallet, even without expanding
the BTC coin. The component scopes any freshly created BTC address to
the Privy user who created it to avoid account-switch mixups.

BNB, POL, SOL, XRP, ADA and TRX show a clear "wallet address not yet
available" warning, never a fabricated or wrong-network deposit address.
Some EVM coins may reuse the ETH-address after their chain and signer
capabilities are proven, but this update does **not** enable deposits,
approvals or live trading.

### OTA activation fix: pending download does not mean installed

The manual Capgo flow intentionally uses `next({id})` after downloading a
checksum-verified GitHub ZIP; this only queues the new UI bundle for activation
when the app backgrounds, fully restarts or reloads. Keeping MiniNex open in
Settings could leave "activation pending" visible indefinitely. This is a
lifecycle/UX issue, **not** a second download.

Settings now offers **"Update jetzt aktivieren" / "Activate update now"**
once the already verified bundle is queued. A deliberate tap checks
`current()` and `getNextBundle()` again, verifies the queued bundle matches
the expected version, then calls Capgo `reload()` for an immediate controlled
WebView restart. The freshly loaded app confirms the active version from
native `current()`. This action never signs transactions, deposits funds,
changes native plugins or selects an arbitrary local bundle. Save unsaved
inputs before activation. Background/restart remains an alternative. A
pending update no longer shows a misleading endless loading spinner.

This improvement will only be available **after the first OTA containing it
has itself been activated** on a device running the older UI.


## Market reference rate limits (November 2026)

The ten extra-coin market previews are **read-only**; the BTC/ETH trading
strategies and live execution guards are separate and unchanged.

- Primary displayed spot feed: Binance USDT mini-tickers; Kraken USD market
  bid/ask is an independent reference when a verified exact Kraken spot
  USD market exists, otherwise CoinGecko is required.
- CoinGecko public/no-key usage: **one shared request for all twelve coins plus USDC/USDT per 120 seconds**
  (~21,600 requests over a 30-day month at continuous uptime), rather than
  a separate call per user or per coin.
- Authenticated spot polling defaults to 60 seconds (about 43,200 batches per
  30 days per process). Historical requests and other applications are additional;
  these estimates are not account credit measurements or a subscription guarantee.
- LIVE policy/native funding references and PAPER gas models can use verified
  Bitstamp USD or Coinbase USD markets when CoinGecko data is unavailable or
  stale. Original provider timestamps, exact enabled USD markets, spread and
  stablecoin checks are mandatory. Missing markets remain unavailable; USDT is
  never silently treated as USD. These sources do not authorize execution.
- Historical execution valuation stays separate: exact block-time evidence,
  shared short-lived lookup caching and provider-wide 429 cooldown. Process
  counters distinguish spot/history requests and HTTP results without secrets.
  See [the price-source and usage audit](docs/price-sources-package-3.md).
- On HTTP 429, retry only after an exponential cooldown (starting at five
  minutes, up to 30 minutes), respecting a longer valid `Retry-After` header.
  Network errors also back off. No source is marked verified after expiry.
- A Kraken USD reference can replace **expired** CoinGecko data only if its
  pair identifier was discovered from Kraken's official AssetPairs endpoint,
  its bid/ask prices are valid, and the quote remains fresh.
- Later on Render, configure **one** server-side environment variable:
  `MININEX_COINGECKO_DEMO_API_KEY` for the free registered Demo API,
  or `MININEX_COINGECKO_PRO_API_KEY` for a paid API plan. The backend
  automatically uses the correct official host/header for the selected key
  and polls at 60-second intervals. **Never** set an API key in Vite,
  Capacitor, GitHub source code, mobile app settings or public URLs.
- 429 rate limits can still occur on shared public IP addresses. This
  fallback increases resilience; it does not guarantee market data availability
  or create executable prices. No trade is authorized by a display quote.
