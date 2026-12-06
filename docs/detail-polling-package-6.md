# Package 6: detail-view read polling

Based on verified main and Render LIVE commit `8708203c8b2eb206849c7baadbcf05de6dd81e9f`.
Branch: `codex/detail-polling-package-6`. Package 5 remains a separate draft;
this package does not depend on it. No merge, deployment or real test transaction.

## Twelve related steps

1. Inventory recurring detail reads and verify the production baseline.
2. Reuse the existing single-flight, visibility-aware poller, keeping the
   existing 20-second cadence and 30-second read deadline.
3. Add deferred first polling for a view that already loaded its initial state;
   foreground return still refreshes immediately.
4. Split EVM permission/session, order journal and verified fills into independent
   polling lifecycles. A slow journal cannot hold back status or the other journal.
5. Wait for all sibling EVM status reads to settle after a failure, preventing
   the next cycle from overlapping requests left behind by Promise.all rejection.
6. Cancel native order-history reads on hide/unmount and discard late results.
7. Cancel passive budget reads and guard against a pre-mutation response
   overwriting the result of an explicit owner budget action.
8. Cancel wrapped-session reads and add the same mutation guard. Editable saved
   settings load only once per scope, with cancellation/deadline; resuming the
   view does not overwrite the user's draft settings.
9. Move active/pending-exit extra-coin session reads onto the shared poller,
   preserving eligibility and mutation guards; bound the initial read as well.
10. Move private PAPER home-history reads onto the same lifecycle and attach the
    authenticated owner ID to rendered state so another owner's rows cannot flash.
11. Add deterministic behavior tests for slow reads, cancellation, deadlines,
    foreground recovery, owner cleanup and mutations; adapt old wiring assertions.
12. Record checks, limitations and release status in the project log.

## Boundaries

All periodic work changed here is authenticated read-only work. Explicit wallet
approval, start/pause/exit/top-up commands and their verification paths remain
user-triggered. Read cancellation never cancels a submitted transaction or stops
the backend worker. LIVE/PAPER routes and validation stay separate. No changes to
budgets, fees, strategy thresholds, wallets, layout or OTA publishing.

Initial one-time settings/session loads are not periodic pollers; these now have
cleanup and deadlines but are not universally paused on document visibility.
The existing wallet-portfolio/balance readers, legacy BTC/ETH PAPER controls,
exchange-rate refresh and transaction receipt/reconciliation readers are outside
this package. No claim that every app timer has been migrated.

A token SDK promise that never settles cannot be forcibly cancelled. The poller
does not launch overlapping replacements; a late token is rejected before fetch.
Physical-device background/foreground behavior, authenticated multi-account
smoke tests and sustained request/resource measurements remain open. No real
on-chain test was initiated.

## Validation

Deterministic tests execute actual effect bodies with fake timers, tokens and
responses, without credentials or real network actions. Existing frontend suite,
GitHub production build and bundle checks are recorded in the PR and Space after
completion. Local Node 24 retains the two previously reproduced environment
failures: missing bitcoinjs-lib and the ICU Swiss-apostrophe expectation. The
backend code is unchanged in this package.
