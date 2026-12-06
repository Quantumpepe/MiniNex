# Package 10: repeatable release acceptance

This package prepares evidence; it does not approve, merge or deploy a release.
The branch stacks on packages 7/8 (PR 217), which stacks on package 6 (PR 216).
Package 5 (PR 215) remains separate. Main and production remain at
8708203c8b2eb206849c7baadbcf05de6dd81e9f (packages 1–4).

## Twelve related steps

1. Verified current main and Render's most recent LIVE deployment.
2. Kept the next changes on a separate branch above the existing draft stack.
3. Added an operator-only four-request GET smoke checker.
4. Required an exact expected backend commit; no moving branch names accepted.
5. Required an independent exact expected OTA commit and native ABI.
6. Reused the app's existing strict OTA parser without changing the updater.
7. Required fresh, no-store OTA metadata; metadata is not ZIP-byte verification.
8. Checked unauthenticated LIVE history rejection (401).
9. Checked unauthenticated PAPER history rejection (401).
10. Tested unavailable endpoints, wrong responses and missing expectations.
11. Ran backend regressions and focused polling/updater/checker tests.
12. Recorded dependency order, unresolved manual checks and release approval gates.

## Public production checks

At 14:05:03 Europe/Zurich on 6 December 2026, the four checks passed:
health 200 with exact expected commit; OTA 200 with validated metadata for that
commit and native ABI; both unauthenticated histories 401. No credentials,
owner IDs, tokens, request bodies, wallet reads or trading mutations are sent.
Requests are concurrent, GET-only, redirect-disabled and bounded to 15 seconds.
Failures return a failed report and nonzero exit code, not implicit readiness.
The checker never grants release approval or claims physical/on-chain proof.

The first GitHub backend run exposed a cold-boot telemetry bug inherited from
package 8: a zero monotonic timestamp suppressed the first log on hosts younger
than 60 seconds. An explicit unset timestamp now emits the first observation,
then preserves the 60-second limit. A deterministic 3-second-uptime regression
checks the first event, duplicate event, 59.99-second and 60-second boundaries.
No provider call rate, billing count or trading behavior changed.

From the repository root, with the reviewed expectations:

```text
node frontend/scripts/releaseSmoke.mjs <backend-40-hex-commit> <OTA-40-hex-commit> <native-64-hex-ABI>
```

On this Windows Node 24 environment, the initial attempt failed with
UNABLE_TO_VERIFY_LEAF_SIGNATURE. Using Node's --use-system-ca and --use-env-proxy
options enabled the machine's trusted certificate store and configured proxy;
all four checks then passed. TLS verification was never disabled. These flags
are environment-dependent; they are not added to production app configuration.

## Acceptance matrix

| Area | Evidence now | Still required |
| --- | --- | --- |
| Backend | Full local suite 5,830 passed, 12 skipped | CI PostgreSQL cases; release-head results in PR |
| Polling/updater/checker | 38 focused Node tests passed | Physical foreground/background, slow/offline and account-switch checks |
| Backend/OTA identities | Production versions match approved old release | Repeat with approved new SHAs after any future release |
| History isolation | Anonymous LIVE/PAPER access rejected; automated regression tests | Two authenticated accounts on physical devices, independent budgets and histories |
| Updater | Existing parser reused, existing OTA tests passed | Actual download/activation/restart/rollback on supported native shells |
| Wallets/on-chain | No manual transactions executed | Separately authorized real execution, nonce/capital reservations and final receipt reconciliation |
| Performance | Prior one-hour Render baseline recorded | Matched before/after measurements for the new packages |
| CoinGecko/Nexus | Package 8 counters/account audit prepared | Actual paid account usage, billing cycle and Nexus attribution |
| Strategy comparisons | 12-asset historical sales audited; missing mode provenance explicit | Matched 36-cell historical cohorts with net execution costs |
| Healthcheck | Package 5 semantics prepared | Explicitly approved Render HTTP health configuration |

## Release procedure after separate approval

Review all draft diffs and CI at their exact current heads. Integrate package 5
and the package 6 → 7/8 → 9/10 dependency chain without duplicating changes;
rerun appropriate checks on the final combined commit. Preserve backend-before-OTA
readiness gating. Record approved SHAs, observed deployment/OTA identities, errors
and manual device evidence in the Space. A green smoke report alone does not
authorize a merge, deployment, test transaction or performance claim.

No production environment setting, HTTP healthcheck configuration, OTA behavior,
UI, session, wallet, deposit/withdrawal, budget or financial ledger was changed.
