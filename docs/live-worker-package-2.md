# LIVE worker package 2

Built on package 1 commit `29d21b19851c199fc54c46d578d249182420806a`
on `codex/price-worker-package-1` / draft PR 214. Main and Render LIVE were
rechecked at `83590d073e2d86d01291b695facaba0a804e744e` on 2026-12-06.

## Completed work

1. Reviewed session scans, signal identity, shared funding reservations and
   all send-capable reconciliation paths involved in this worker.
2. Replaced offset/updated-time pagination with a stable `(privy_did, asset)`
   cursor. Removal or timestamp changes on earlier rows cannot shift later rows.
3. The continuous worker drains pages of 100 without sleeping 30 seconds after
   each page. Sessions inserted behind the cursor are eligible on the next scan.
4. Replaced the worker's global batch gather with managed per-owner tasks.
   An unrelated slow owner does not prevent free slots from handling later pages.
5. Coalesced queued work to the latest scanned row per owner/asset. Deleted or
   no-longer-eligible rows are discarded after a successful full scan; a failed
   query is not interpreted as proof that sessions disappeared.
6. Bounded active owner tasks to eight to protect Starter resources. This is
   provider/worker concurrency, not a user, capital, session or trade quota.
   Pending work remains eligible and completed owners release slots fairly.
7. Separated the reconciliation loop from the scanning/dispatch loop. Each
   reconciliation pass retains receipt, native completion and fee ordering.
8. Added shared reentrant owner coordination before reads/quotes/claims/sends
   in signals, original native completion/deposit, approvals, strategy execution,
   fee senders and Across/Stargate staged starts/advances. Child tasks do not
   inherit lock ownership; cancelled waiters cannot remove a held lock.
9. Kept all current central assets of an owner in one execution group because
   remote coin routes also use Ethereum settlement and shared capital. This
   corrects grouping solely by the coin's displayed destination chain.
10. Overlapped independent read-only wallet allowance and reference requests
    within a coin tick; executable quotes and capital claims stay coordinated.
11. Rechecked reference freshness after the network wait and account read,
    instead of treating the earlier signal timestamp as current price time.
12. Included scan runtime in the monotonic 30-second cadence, started scanning
    immediately, and retained the original 60-second durable signal identity.
    WAIT is not locally deduplicated: new evidence may make it actionable.
13. Added cancellation, slot fairness, queue coalescing, overlapping read,
    timestamp aging, multi-page scan and durable minute-identity tests, plus a
    real PostgreSQL cursor/deletion test for ephemeral CI.

## Safety boundaries

No change to the unique durable signal key, SQL capital reservations, SENDING
or ambiguous-send journals, user budgets, grant checks, strategy thresholds,
PAPER/LIVE financial separation, fees, OTA or UI. No automatic retry of failed
order work was added. Another scan may evaluate the session again; the original
durable claim remains the authority and cannot be bypassed by this queue.

Owner coordination is process-local, matching the currently verified single
backend instance. It supplements rather than replaces SQL safety. Multi-process
or multi-instance deployments need a separate distributed coordination review.
The eight active slots and latest-row queue require production CPU/memory and
provider measurements before release. Database scans can exceed 30 seconds on
large workloads; the implementation does not promise a fixed latency under load.

No parallel executable quoting or sending across coins of the same owner was
enabled. Independent wallet/reference reads overlap; further per-asset read
preparation can be considered only with explicit expiry and revalidation.

## Validation and open work

The initial complete backend run passed 5,706 tests locally, with 10 skips.
Final full local and Python 3.12/PostgreSQL CI results are recorded in the PR
and living Space. One disabled-fee-path regression found while adding the guard
was fixed by preserving the original early return before owner validation.
An initially invalid BNB/USDC test fixture was corrected to its supported pair.

Remaining work includes alternative verified policy price sources, aggregate
CoinGecko account credit measurement (including history and Nexus), app polling
and LIVE history aggregation, status labels and healthcheck. Strategy changes
still require historical net comparisons across all 12 assets and three modes.
Physical-device, real on-chain and production performance tests remain open.
No merge, live deploy or real transaction is authorized by this package.
