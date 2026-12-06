# App polling and aggregated LIVE history — 6 December 2026

Package 4 on `codex/price-worker-package-1`, draft PR 214. Base of this
package: `40c40d5`. Main and Render LIVE verified at `83590d0` before work.
No merge, deployment, OTA publication, real transaction or strategy change.

## Twelve related changes

1. Inventoried home polling, chart reads and twelve-coin LIVE journal requests.
2. Added authenticated `/api/live/home-history?scope=ALL|ASSET`.
3. Bound all sources to the bearer-derived owner; rejected unsupported scopes.
4. Reused one database connection for up to 16 journal reads instead of opening
   one connection per mobile request. No shared owner-response cache.
5. Retained existing EVM/native row verifiers and isolated SQL errors with
   transaction/savepoint rollback before continuing to another source.
6. Skipped unused net-valuation reads for home history only. Existing detailed
   journal endpoints retain valuations and their original behavior.
7. Replaced the mobile history fan-out with one request per 15-second tick.
8. Preserved EVM and original-native journals for BTC/SOL/XRP/TRX, deterministic
   sorting and duplicate removal. A failed native/EVM subsource now produces
   `partial` even if its companion succeeds; invalid sources never imply empty
   confirmed history or profit.
9. Hid old private rows synchronously on account/scope/view change, aborted
   obsolete HTTP reads, and handled missing access tokens explicitly.
10. Added reusable non-overlapping polling with request cancellation/deadline,
    hidden-document suspension and immediate foreground refresh.
11. Applied polling to home history, market/status reads and chart reads; charts
    load only on overview. Fresh WebSocket data suppresses redundant price REST
    requests; an older in-flight REST response cannot overwrite a newer stream.
    Removed the unused public demo-trade fetch: the home view already obtains
    its PAPER trades separately from account-scoped history.
12. Added runtime frontend tests, authenticated endpoint/connection tests and an
    ephemeral PostgreSQL savepoint-recovery test; updated PR and living Space.

## Boundaries and release order

LIVE/PAPER funds, journals, execution and UI remain separate. Only read paths
change. Design, OTA updater, wallet signing, user budgets and 5% fee model are
unchanged. Existing journal limits remain 20 per source and 60 displayed rows;
this is a recent-history window, not a complete tax/export history. The parser
retains a truncation flag. No pending native transfer counts as completed.

The shared connection reduces connection/authentication overhead; it does not
collapse the SQL into a single query or promise an atomic multi-source snapshot.
SQL reads run sequentially without increasing pool concurrency. Client abort
does not forcibly terminate an already executing server-side synchronous query.
Other detailed wallet/control polling and the WebSocket lifecycle are unchanged.
No production latency, bandwidth, battery or Starter-memory reduction has been
measured yet. Device background/foreground behavior still needs physical tests.

Release requires the new backend endpoint before the frontend bundle. This PR
does not publish either; main-only OTA publishing remains unchanged.

## Validation

Focused checks: 40 backend tests and 5 frontend runtime tests passed initially.
Local combined backend run: 5,770 passed, 11 skipped, the five previously
documented legacy root-test failures. The subsequently added PostgreSQL test
requires the ephemeral GitHub database. Final CI evidence is recorded in PR 214
and the Space.

Local frontend tests use Node 24 on Windows, while CI uses Node 22 on Linux.
Two local issues require separate reporting: missing installed `bitcoinjs-lib`
and ICU rendering a curly rather than straight Swiss grouping apostrophe.
Both were reproduced on the unchanged package-3 baseline: 388 passed, two
failed versus 393 passed and the same two failures after the five new tests.
Neither product formatting nor wallet dependencies are changed by this package.
