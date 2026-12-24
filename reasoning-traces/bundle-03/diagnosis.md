# Parcel join multiplies order fees in daily revenue

A SQL change joined order-level fees to individual parcels, counting each qualifying order fee once per parcel. The last three available revenue rows exceed their order-fee totals by 6,545, 3,617 and 3,748 respectively; the bundle does not include the finance ledger or downstream lineage.

| | |
|---|---|
| Incident | bundle-03 |
| Verdict | real incident |
| Domain | sql or transformation error |
| Severity | high |
| Confidence | 43% (low) |
| Evidence check | passed |

## Root cause

Commit 5be1f0c9a7 joined orders to qualifying parcels before summing order fees, multiplying fees for orders with multiple qualifying parcels. [E10] [E13] [E9]

- Component: daily_revenue
- Triggering change: 5be1f0c9a7
- Evidence:
  - **E10**: `+JOIN parcels p ON p.order_ref = o.order_ref`
  - **E10**: `+WHERE p.weight_kg > 0`
  - **E10**: `SELECT o.day, SUM(o.fee) AS revenue`
  - **E13**: `2026-09-19 | 7151 | 156 | 3 | 468`
  - **E9**: `2026-09-19 | 30 | 30 | 6778 | 6778 | 13323 | 14 | 0 | 13323`

## Causal chain

1. **orders**: Orders have unique references, stable daily counts and an order-level total of 6,778 on the first affected day; every order that day has a qualifying parcel. [E9]
2. **daily_revenue**: The SQL change joins each order to every positive-weight parcel before summing the order fee; one example triples a fee of 156 to 468. [E10] [E13]
3. **daily_revenue**: The resulting joined totals exactly equal the three inflated stored revenue rows rather than the order-level fee totals. [E9]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-09-19T06:00:00Z | Last presumed healthy daily run; the preceding day’s stored revenue matches the order total. | context | E1 |
| 2026-09-19T08:00:00Z | Unrelated worker memory increase. | context | E11 |
| 2026-09-20T03:00:00Z | Commit 5be1f0c9a7 adds the parcel join and positive-weight filter. | cause | E10 |
| 2026-09-20T06:00:00Z | First presumed affected daily run succeeds with the new image; the first inflated data day is September 19. | effect | E1 |
| 2026-09-22T06:00:00Z | The latest available run also reports success. | effect | E1 |

Last good: 2026-09-19T06:00:00Z [E1]. First bad: 2026-09-20T06:00:00Z [E1]

## Downstream impact

- **daily_revenue** (observed): The September 19, 20 and 21 rows exceed the corresponding order-fee totals by 6,545, 3,617 and 3,748; later downstream consumers are not documented in the bundle. [E15] [E8]

## Explanations considered

- **confirmed**: The new parcel join multiplies order-level fees. The change introduces the join, individual fees multiply by qualifying parcel count, and joined totals reproduce every affected stored row. [E10] [E13] [E9]
- **rejected**: Changed order volumes, duplicate order references or higher fees alone explain the spike. Each day has 30 distinct order references, and stored affected-day totals exceed their order-level sums while matching the joined sums. [E9]
- **rejected**: The discrepancy is an intended accounting result rather than a platform defect. The stated change intent is to skip orders without a weighed parcel, but qualifying multi-parcel orders have their order fee counted multiple times. The finance ledger is not included for independent reconciliation. [E10] [E13] [E8]
- **rejected**: The worker memory increase caused the discrepancy. Its diff only raises memory, whereas the later SQL join directly reproduces the affected totals. [E11] [E10] [E9]

## Doubter

Outcome: **survived**. The independent per-order calculation reproduces each affected row exactly, while earlier rows match the unjoined totals. The code change provides a direct mechanism consistent with the intended filter and observed timing; no better explanation was found. [E19] [E21] [E22] [E6] [E16]

- Tested: Mechanism and competing explanations Result: Independently calculated the excess from qualifying multi-parcel orders; it exactly matches the three stored discrepancies, with no excluded orders. Parcel references are unique, so duplicate parcel IDs do not explain the multiplication.
- Tested: Timing and historical counterfactual Result: All five earlier stored rows match order totals rather than joined totals, even though the same calculation predicts substantial join multiplication on those days. The first three inflated rows align with the three runs using the newer image after the SQL change.
- Tested: Intended behavior Result: The change description says to skip orders without a weighed parcel, not to count the fee once per qualifying parcel.
- Strongest remaining objection: The finance ledger and reconciliation rules are unavailable, and the snapshot does not explicitly map image contents or run timestamps to output dates; exact ledger impact and deployment attribution cannot be independently established.

## Replay proof

Outcome: **skipped: only files were given, so there is nothing to run**.

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.12 of 0.25 | change, data |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | skipped: only files were given, so there is nothing to run |
| Unavailable sources | -0.09 of 0.00 | logs, schema, lineage |

## Missing evidence

- The finance ledger and its reconciliation definitions are not included, so the exact ledger discrepancy cannot be independently verified.
- The snapshot does not explicitly map run timestamps to output days; last-good and first-bad runs assume the daily job processes the preceding day.
- Lineage and downstream consumer data are unavailable, so downstream impact beyond the stored dataset cannot be verified.
- The bundle ends with September runs and does not establish the live state at the supplied December current time.
- logs was not available
- schema was not available
- lineage was not available

## Suggested fix (not applied)

Change the parcel condition to an EXISTS filter or join to distinct qualifying order references so each qualifying order fee is summed once. Validate against order-level totals and finance definitions, then recompute affected dates after review.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"limit": 20}` | ok |
| E2 | read_file | `{"path": "signal.yaml"}` | ok |
| E3 | run_sql | `{"query": "SELECT * FROM warehouse_daily_revenue ORDER BY 1"}` | ok |
| E4 | read_file | `{"path": "sql/daily_revenue.sql"}` | ok |
| E5 | list_changes | `{"limit": 30}` | ok |
| E6 | read_file | `{"path": "git_log.txt"}` | ok |
| E7 | run_sql | `{"query": "SELECT 'orders' AS tbl, * FROM pragma_table_info('warehouse_orders') UNION ALL SELECT 'parcels', * FROM pragma_table_info('warehouse_parcels') UNION ...` | failed |
| E8 | list_files | `{}` | ok |
| E9 | run_sql | `{"query": "WITH parcel_counts AS (SELECT order_ref, COUNT(*) AS parcels, SUM(CASE WHEN weight_kg > 0 THEN 1 ELSE 0 END) AS positive_parcels FROM warehouse_parce...` | ok |
| E10 | show_change | `{"change": "5be1f0c9a7"}` | ok |
| E11 | show_change | `{"change": "91d27ab340"}` | ok |
| E12 | run_sql | `{"query": "SELECT o.day, COUNT(*) AS joined_rows, SUM(o.fee) AS joined_revenue FROM warehouse_orders o JOIN warehouse_parcels p ON p.order_ref=o.order_ref WHERE...` | ok |
| E13 | run_sql | `{"query": "SELECT o.day, o.order_ref, o.fee AS order_fee, COUNT(*) AS qualifying_parcels, SUM(o.fee) AS fee_after_join FROM warehouse_orders o JOIN warehouse_pa...` | ok |
| E14 | run_sql | `{"query": "SELECT COUNT(*) AS parcel_rows, SUM(CASE WHEN p.weight_kg > 0 THEN 1 ELSE 0 END) AS positive_weight_rows, SUM(CASE WHEN o.order_ref IS NULL THEN 1 EL...` | ok |
| E15 | run_sql | `{"query": "SELECT r.day, r.revenue AS stored_revenue, SUM(o.fee) AS order_total, r.revenue-SUM(o.fee) AS overstatement FROM warehouse_daily_revenue r JOIN wareh...` | ok |
| E16 | get_job_history | `{"limit": 30}` | ok |
| E17 | get_lineage | `{"name": "daily_revenue"}` | failed |
| E18 | get_schema | `{}` | ok |
| E19 | run_sql | `{"query": "WITH per_order AS (SELECT o.day, o.order_ref, o.fee, COUNT(CASE WHEN p.weight_kg > 0 THEN 1 END) AS n FROM warehouse_orders o LEFT JOIN warehouse_par...` | ok |
| E20 | run_sql | `{"query": "SELECT day, COUNT(*) AS rows, MIN(fee) AS min_fee, MAX(fee) AS max_fee, SUM(CASE WHEN fee <= 0 THEN 1 ELSE 0 END) AS nonpositive_fees FROM warehouse_...` | ok |
| E21 | run_sql | `{"query": "SELECT COUNT(*) AS parcel_rows, COUNT(DISTINCT parcel_ref) AS distinct_parcel_refs, COUNT(DISTINCT order_ref) AS represented_orders, SUM(CASE WHEN we...` | ok |
| E22 | run_sql | `{"query": "WITH expected AS (SELECT o.day, SUM(o.fee) AS order_total, SUM(o.fee * (SELECT COUNT(*) FROM warehouse_parcels p WHERE p.order_ref=o.order_ref AND p....` | ok |

Model gpt-6.1-terra, 12 model calls, 15 tool calls, 7 by the doubter, 65,694 tokens, 76.4 s. The full record is in trace.jsonl.
