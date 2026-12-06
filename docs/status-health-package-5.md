# Status labels and health semantics — 6 December 2026

Package 5, separate branch `codex/status-health-package-5`, from released main
`8708203c8b2eb206849c7baadbcf05de6dd81e9f`. No new release approval.
The user reported no visible app errors after OTA 0.8.1624. This is a first
visual smoke check, not evidence of successful real trades or long-term stability.

## Twelve related steps

1. Verified current main and unchanged Render service configuration.
2. Recorded the user's successful visual app check separately from open tests.
3. Inventoried hard-coded preparation/disabled labels and old documentation.
4. Replaced outdated compact-home “trading coming later” with a neutral reference
   label and separate LIVE-authorization requirement.
5. Applied the same wording to the desktop home without layout/CSS changes.
6. Corrected English and German grant/budget/wallet copy: those actions alone
   do not start a session, but do not imply all LIVE trading is globally off.
7. Scoped replay copy to the simulation's own lack of real orders.
8. Documented `paperSettingsReady` as a legacy layout flag, not LIVE readiness;
   did not change coin routing, styles or activation behavior.
9. Added public `/api/system/status` metadata with explicit non-verification of
   wallet authorization, market freshness and database readiness. No external I/O.
10. Scoped legacy root flags to the public demo and the old capabilities response
    to its preparation preview; retained existing values for compatibility.
11. Centralized safe deployed-commit parsing and made `/health` non-cacheable,
    preserving the existing status/commit contract and OTA readiness gate.
12. Updated current README/mobile guidance, clearly marked historical notes and
    documented healthcheck limits; ran regressions and updated the Space.

## Health and readiness

Render's configured `healthCheckPath` was still empty when inspected. Its default
TCP check confirms a listener, not application readiness. Existing `/health`
is a quick side-effect-free HTTP liveness endpoint; it returns 200 without waiting
for RPCs, prices, databases or wallet providers. Losing a price source should not
restart an otherwise functioning service or disable access to private histories.
HTTP 200 never means a quote is fresh, an owner has consented, a transaction is
final or a fee was paid. Those existing checks remain in their own routes.

Suggested next approved release configuration: set the Render HTTP health path
to `/health`, then verify startup, routing and exact deployed commit. This package
does not modify Render settings or deploy. Do not interpret this proposed setting
as a database/worker readiness check. The existing OTA publication gate additionally
requires the exact release commit and the LIVE-history API in OpenAPI.

## Compatibility and boundaries

Legacy root `trading=disabled`, `real_orders=false` and `paper_auto=enabled` remain
for existing consumers, now accompanied by `legacy_flags_scope=PUBLIC_DEMO_ONLY`
and the scoped status endpoint. New consumers must not treat these deprecated
flags as current LIVE-owner status. Similarly, capabilities `PREPARATION_ONLY`
is not a current per-owner session verdict. No new flag grants execution.

No changes to budgets, deposits/withdrawals, wallets, sessions, fees, strategies,
idempotency or LIVE/PAPER financial separation. Existing UI layout and OTA updater
are preserved. The release and feature-history docs remain historical records;
they are not silently rewritten to claim more production verification than exists.
