# Package 7: wallet, portfolio and remaining PAPER readers

Combined review with package 8 on `codex/wallet-worker-packages-7-8`, stacked on
package 6 (`cf626b8`, PR216). Main and Render LIVE verified at `8708203` before work.
No merge, deployment, wallet transaction or production configuration change.

## Twelve related steps

1. Inventory remaining interval-based wallet, portfolio and legacy PAPER reads.
2. Extend the existing poller with explicit refresh and enabled-view predicates.
3. Coalesce repeated confirmed-transfer events into one follow-up after a busy read;
   focus and interval events do not add redundant follow-up work.
4. Replace wallet timer-driven effect restarts with three independent source
   pollers. Preserve the 15-second cadence, source validation and error isolation.
5. Abort hidden/unmounted wallet reads, discard late account responses and guard
   published snapshots and displayed balances during the account-change render.
6. Migrate LIVE server portfolio history and realized return, preserving their
   60-second cadence, verified modes and prior-observation fallback behavior.
7. Migrate the 20-second wallet portfolio batch. A tab change preserves an active
   batch and previous observations; app backgrounding aborts the read. Confirmed
   transfers still prompt refresh. Partial batches never become new chart points.
8. Migrate PAPER portfolio reads and wait for all sibling reads even when one
   fails, preventing leftover requests from overlapping a new cycle.
9. Unify initial/periodic legacy BTC/ETH PAPER reads, guard against old read
   results overwriting commands, and scope display data to the signed-in owner.
10. Make per-asset PAPER availability failures recover on the next cycle and
    remount the control when the owner/asset changes. No strategy change.
11. Pause hourly display-FX reads while hidden and refresh on return; retain its
    ten-second read deadline and user-selected currency.
12. Add eleven behavioral tests and share the effect/timer test harness with
    package 6; update old implementation-specific wiring assertions.

## Evidence and boundaries

Local targeted frontend group: 39 passed. Broad local frontend: 414 passed,
two known environment failures (missing bitcoinjs-lib, Node24 ICU apostrophe).
Final GitHub checks and commits are recorded in the combined PR and Space.

Wallet/portfolio observations remain account-scoped and read-only. Cached values
are display history, never execution authority. Transfer submission, receipt
reconciliation, balances, budgets, fees, strategy thresholds, UI layout and OTA
updater are unchanged. Transaction receipt loops are deliberately not migrated to
visibility cancellation. Local one-second display timers do not call providers.

Physical-device/background tests, authenticated account switching and sustained
request-count comparisons remain open; deterministic tests are not device proof.
