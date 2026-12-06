# Wallet balance audit — 6 December 2026

## Scope and observed device state

Read-only audit of the 12 supported assets, USDC/USDT and four wrapped-native holdings. Android showed unavailable XRP, TRX and UNI twice; the other nine coin views and stablecoins displayed zero (formatted UI values, not independent proofs of exact zero). No private credentials were extracted, no wallet funded and no transaction signed or sent.

## Findings and fixes

1. UNI balance and explorer-history registries used `0x1f9840a85d5af5bf1d1762f925bddadc4201f984`, a transposed address. Official UNI is `0x1f9840a85d5af5bf1d1762f925bdaddc4201f984`, 18 decimals. Both read-only registries corrected. Send/swap configuration already used the correct address. Existing mocked transport tests repeated the erroneous constant; corrected and added a real UNI history event regression rejecting the old address.
2. XRP account absence was always unavailable. A plain `actNotFound` still cannot prove zero: resolve a validated ledger and repeat account_info pinned to that index. Only the matching echoed request with actNotFound establishes zero; a newly present account returns its verified balance. Wrong account/index, unvalidated ledger, transport and other RPC errors remain unavailable. This adds two read-only RPC calls only on the absence path; no signing or trading permission changes.
3. TRON Solidity GetAccount documents an exact empty object as account absence in confirmed state. Accept that as confirmed zero only after locally validating the requested Base58Check address. An identified account with omitted balance also has the documented default zero. HTTP errors, error objects, mismatched addresses and malformed quantities remain unavailable. A newly activated transfer may not yet be solidified: this is a confirmed-state balance, not a pending balance.
4. Preserve verified positive coin quantities even when a fresh market price is missing. Unknown USD value stays null and the wallet total remains unavailable. Do not fabricate prices or zero balances.

## Evidence

Official documentation:
- https://developers.uniswap.org/docs/ecosystem/governance/uni
- https://xrpl.org/docs/references/http-websocket-apis/public-api-methods/account-methods/account_info
- https://developers.tron.network/reference/walletsolidity-getaccount

Public read-only probes from this workstation, using synthetic fixture addresses / Ethereum zero address, not the user's account:
- Old UNI address: eth_call returned `0x`; official UNI address: a complete 32-byte zero balance.
- TRON fixture: HTTP 200 `{}`.
- XRP fixture: HTTP 200 actNotFound; separate ledger query returned validated ledger 108805211; pinned account query repeated actNotFound with the matching request.

These reproduce source semantics and the UNI defect, but do not establish the user's exact raw XRP/TRX responses or Render-specific networking conditions.

## Validation and limits

Targeted backend tests: 77 passed. Targeted frontend tests: 30 passed. Full backend and GitHub CI results are recorded in the living Space/PR after completion. Existing automated checks also cover network IDs, wrapped contracts, decimals, owner scoping, transport failures and LIVE/PAPER isolation. No strategy, capital reservation, budget, OTA updater or execution gate changed.

All changes remain on the separate PR branch; no merge or deployment. Physical validation of the corrected version and real funded-wallet/on-chain execution tests remain open. No claim that all historical audit items are complete.
