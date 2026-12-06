# Package 9: historical PAPER performance and evidence coverage

Observed 6 December 2026, approximately 14:00 Europe/Zurich, against deployed
commit 8708203c8b2eb206849c7baadbcf05de6dd81e9f. Read-only Render PostgreSQL queries;
no owner identifiers, wallet addresses or transaction hashes exported.

## Findings

690 recorded PAPER sales across the current 12 assets: 475 positive, 215 negative.
Recorded realized PAPER net totals -22,162.55816126 indicative USD.
Applying the requested 5% model separately to each profitable realized sale
would add 452.4860330370 of hypothetical fees, leaving -22,615.0441942970.
This is a descriptive sum across accounts, budgets, periods and strategy versions,
NOT a percentage return, comparable strategy cohort, current-strategy verdict,
LIVE loss, bill or fee charge. Open positions and funding changes are not included.

| Asset | Sales | Positive | Negative | Recorded PAPER net | Hypothetical after 5% |
| --- | ---: | ---: | ---: | ---: | ---: |
| ARB | 89 | 66 | 23 | -2082.22 | -2176.61 |
| AVAX | 72 | 54 | 18 | -2248.79 | -2307.16 |
| BNB | 40 | 27 | 13 | -1422.85 | -1442.37 |
| BTC | 54 | 33 | 21 | -2932.08 | -2965.26 |
| ETH | 86 | 62 | 24 | -2821.43 | -2865.56 |
| LINK | 8 | 0 | 8 | -39.40 | -39.40 |
| POL | 52 | 35 | 17 | -2401.20 | -2428.11 |
| QNT | 70 | 49 | 21 | -2571.99 | -2637.58 |
| SOL | 59 | 38 | 21 | -906.93 | -916.02 |
| TRX | 8 | 4 | 4 | -962.67 | -965.69 |
| UNI | 106 | 75 | 31 | -3065.75 | -3154.19 |
| XRP | 46 | 32 | 14 | -707.24 | -717.09 |

Numbers above are rounded for display; fee calculations use exact decimals.
DOGE's 24 historical sales are excluded from the current twelve-asset total.
Rows span different periods (overall 8 November–6 December); no common benchmark
or matched exposure window is available. Small LINK/TRX samples each have 8 sales.

No historical event contains mode, horizon, rules, build or cost-model provenance.
All 36 asset × LONG/SPOT_SHORT/AUTO comparison cells therefore remain UNVERIFIED.
Joining old events to current session preferences would invent historical modes.
The queried EVM verified-fill table and native order-intent table are empty.
This does not prove that wallets have no external transfers or other activity.

Existing deterministic replay uses generic PAPER costs and controlled historical
feed assumptions, whereas personal PAPER sessions use route estimates when
available. It does not reproduce executable historical quotes or actual LIVE net
returns. Do not use its results to tune current thresholds without matched evidence.

## Twelve related steps

1. Verified current main, branch and deployed commit.
2. Inspected existing replay and its cost assumptions.
3. Inspected historical PAPER schema and event fields.
4. Counted sales and malformed/missing PnL per asset.
5. Separated legacy DOGE from the current twelve assets.
6. Audited availability of EVM fills and native intents separately.
7. Calculated recorded PnL without inventing return denominators.
8. Calculated the per-profitable-sale 5% scenario without charging it.
9. Identified missing provenance across all 36 mode comparisons.
10. Added decision-time mode, horizon, complete rule/cost snapshots and optional
    validated deployed commit to NEW automatic personal PAPER events.
11. Added an offline, read-only sales summary with unknown groups, empty-as-null
    results, exact decimal fee arithmetic and rejection of LIVE/invalid events.
12. Tested all 36 asset/mode metadata paths, legacy isolation and fee scenarios.

The new metadata describes the EXIT/ENTRY DECISION, not an entire position's
unchanged strategy cohort. Manual pause conversions remain unattributed.
No historical rows are backfilled. No API, schema migration, thresholds, 90-second
cooldown, three-addition setting, balances, reservations or fee charging changed.
The offline summary intentionally cannot authorize strategy changes.

## Validation

45 new tests; targeted shared-strategy suite 88 passed.
Full local backend suite: 5,830 passed, 12 skipped, one dependency deprecation
warning. Initial new test fixture omitted required settlement; corrected before
final run (36 parameterized fixture failures, no production regression).
CI, exact final commit and PR are recorded in the combined release package/Space.
