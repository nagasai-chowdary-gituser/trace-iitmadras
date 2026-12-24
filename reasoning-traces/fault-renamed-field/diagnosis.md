# Orders amount rename leaves payments writing null amounts

An orders schema migration renamed amount to total_amount without updating the payments consumer, which silently maps the missing old field to null. The affected payments were marked captured locally, while the next shipment run failed because declared values were missing.

| | |
|---|---|
| Incident | public-payments-20261223-170051 |
| Verdict | real incident |
| Domain | schema or data contract change |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Commit e236d36 renamed orders.amount to total_amount, but payments still reads amount and writes null when the old key is absent. [E10] [E19] [E13] [E18]

- Component: public.orders
- Triggering change: e236d36
- Evidence:
  - **E10**: `+ALTER TABLE orders RENAME COLUMN amount TO total_amount;`
  - **E19**: `2026-12-23T17:00:49Z | platform_admin | ALTER TABLE | ALTER TABLE orders RENAME COLUMN amount TO total_amount;`
  - **E13**: `jobs/payments.py:23: amount = order.get("amount")`
  - **E13**: `jobs/payments.py:27: "amount": float(amount) if amount is not None else None,`
  - **E18**: `497 | 42 | 42 | 42 | 0 | 42`

## Causal chain

1. **public.orders**: The migration renamed the orders amount column, while the orders job was updated to populate the new field. [E10] [E18]
2. **payments**: The payments job selects the renamed order columns but still looks up the old amount key, turning its absence into null and inserting that batch. [E13]
3. **public.payments**: All 42 payments for the affected order batch have null amounts despite non-null order amounts. [E18] [E22]
4. **shipments**: Shipments uses payment amount as declared value and fails the batch when the value is missing. [E15] [E27]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:00:37Z | The last healthy payment batch finished with all 43 amounts present. | context | E18 |
| 2026-12-23T17:00:41Z | Commit e236d36 introduced the orders field rename and migration. | cause | E5 |
| 2026-12-23T17:00:49Z | The database applied the column rename. | effect | E19 |
| 2026-12-23T17:00:50Z | The first affected payment batch began writing null amounts for orders whose amounts were present. | effect | E18 |
| 2026-12-23T17:00:52Z | The shipment run failed on 42 missing declared values. | effect | E27 |
| 2026-12-23T17:00:53Z | The dashboard published a four-region snapshot after the failed shipment run. | effect | E9 |

Last good: 2026-12-23T17:00:37Z [E18]. First bad: 2026-12-23T17:00:50Z [E18]

## Downstream impact

- **shipments** (observed): The next run failed for all 42 affected parcels and produced no shipments. [E27] [E22]
- **delivery_dashboard** (inferred): The published rolling shipment snapshot omits the affected undelivered parcels; its run itself succeeded. [E21] [E22] [E9]
- **payment_provider_api** (inferred): The affected payment requests are constructed with null amounts; actual provider-side charge outcomes are not established. [E13] [E18]

## Explanations considered

- **confirmed**: The orders schema rename broke the payments mapping. The migration renames the field, the consumer still reads the old key, and matched rows show valid orders but null payment amounts. [E10] [E13] [E18]
- **rejected**: Missing order values or provider response data caused the stored nulls. All affected orders have values; the payment insertion uses the locally constructed batch and ignores the returned charge response. [E18] [E13]
- **rejected**: The nulls were intended or were solely a monitoring error. Payment rows actually have missing amounts and shipments failed because declared values were missing. [E22] [E27]
- **rejected**: The provider timeout or carrier label change caused the null amounts. The diffs only change a request timeout and shipment carrier label, while the field rename directly breaks the payment mapping. [E11] [E12] [E10] [E13]
- **rejected**: A separate uncommitted DDL or permission change caused the symptom. The audited database change is the migration's rename, and payments successfully read and wrote rows. [E19] [E10] [E1]

## Doubter

Outcome: **survived**. Independent aggregate data and migration timing match the code-level failure mechanism; the tested rival configuration changes do not explain the null mapping. [E34] [E33] [E32] [E13] [E16] [E12] [E11] [E17] [E15] [E27]

- Tested: Timing and alternative bad input Result: Across the examined window, 885 pre-rename payments had no null amounts; all 231 post-rename payments had null amounts despite priced matching orders. The first null followed the logged migration.
- Tested: Mechanism and row mapping Result: The current orders schema exposes total_amount rather than amount; the payments mapping reads the absent old key and inserts None, and the connection uses dict rows.
- Tested: Competing changes and legitimate workflow Result: The other simultaneous changes only adjust provider timeout and carrier label; the runbook documents that schema migrations are applied before the next cycle, not that null payments are intended.
- Tested: Downstream consequence Result: The shipment job explicitly rejects missing declared values, and the affected 42-row shipment run failed with that error.
- Strongest remaining objection: The alert's exact subsecond sample time is not established, and local captured status does not prove provider-side charges; neither uncertainty contradicts the schema-mapping cause of the stored nulls.

## Replay proof

Outcome: **confirmed**. [E35]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 37 | 43 |
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 37 | 43 |
| shipments: failed runs | 2 of 2 (cannot calculate insurance premium for 74 of 74 parcels: declared value is missing) | 0 of 2 |
| public.payments.amount: empty values | 100% | 0% |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, job_history |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | public.orders feeds public.payments |
| Other explanations ruled out | 0.15 of 0.15 | 4 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

- Provider-side charge records are needed to establish whether any money was actually captured and to guide safe reconciliation.
- The watcher's precise subsecond evaluation time is not available: a query through exactly 17:00:51Z finds 20 nulls among 30 rows, while the sample through 17:00:52Z finds 30; payment timestamps are displayed at second precision (E23, E28).

## Suggested fix (not applied)

Coordinate a compatible orders/payments schema change: map total_amount explicitly, reject missing amounts before provider calls and inserts, and add cross-job schema-contract tests. Reconcile provider charge records and repair affected payments and shipments only after verifying actual charge outcomes.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"limit": 30}` | ok |
| E2 | search_logs | `{"pattern": "payments\|amount\|null_rate", "order": "newest", "limit": 40}` | ok |
| E3 | get_lineage | `{"name": "public.payments"}` | ok |
| E4 | get_schema | `{"name": "public.payments"}` | ok |
| E5 | list_changes | `{"since": "2026-12-23T16:45:00Z", "limit": 50}` | ok |
| E6 | list_files | `{}` | ok |
| E7 | get_schema | `{}` | ok |
| E8 | get_lineage | `{}` | ok |
| E9 | search_logs | `{"pattern": ".*", "since": "2026-12-23T16:59:30Z", "order": "newest", "limit": 100}` | ok |
| E10 | show_change | `{"change": "e236d36"}` | ok |
| E11 | show_change | `{"change": "06a3c1e"}` | ok |
| E12 | show_change | `{"change": "48f912c"}` | ok |
| E13 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E14 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E15 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E16 | read_file | `{"path": "jobs/common.py"}` | ok |
| E17 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E18 | run_sql | `{"query": "SELECT o.run_id, count(*) AS orders, count(o.total_amount) AS orders_with_amount, count(p.payment_id) AS payments, count(p.amount) AS payments_with_a...` | ok |
| E19 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 20;"}` | ok |
| E20 | run_sql | `{"query": "SELECT name, applied_at FROM ops.schema_migrations ORDER BY applied_at;"}` | ok |
| E21 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E22 | run_sql | `{"query": "SELECT o.run_id, count(*) AS orders, min(o.total_amount) AS min_order_amount, max(o.total_amount) AS max_order_amount, count(p.payment_id) AS payment...` | ok |
| E23 | run_sql | `{"query": "SELECT count(*) AS sampled_rows, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(paid_at) AS first_paid_at, max(paid_at) AS last_paid_at ...` | ok |
| E24 | run_sql | `{"query": "SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard WHERE snapshot_a...` | ok |
| E25 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E26 | search_code | `{"pattern": "amount\|provider\|charge\|005_orders_fields"}` | ok |
| E27 | get_job_history | `{"job": "shipments", "since": "2026-12-23T17:00:30Z", "until": "2026-12-23T17:01:00Z", "limit": 10}` | ok |
| E28 | run_sql | `{"query": "SELECT count(*) AS sampled_rows, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(paid_at) AS first_paid_at, max(paid_at) AS last_paid_at ...` | ok |
| E29 | run_sql | `{"query": "SELECT paid_at, count(*) AS payments, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM public.payments WHERE paid_at >= '2026-12-23T17:00:...` | ok |
| E30 | search_logs | `{"pattern": "provider\|HTTP\|timeout\|charge", "since": "2026-12-23T17:00:30Z", "until": "2026-12-23T17:00:53Z", "order": "oldest", "limit": 50}` | ok |
| E31 | get_job_history | `{"job": "payments", "since": "2026-12-23T16:45:00Z", "until": "2026-12-23T17:03:00Z", "limit": 50}` | ok |
| E32 | get_schema | `{"name": "public.orders"}` | ok |
| E33 | search_logs | `{"pattern": "provider\|HTTP\|timeout\|charge\|migration", "since": "2026-12-23T17:00:30Z", "until": "2026-12-23T17:01:10Z", "order": "oldest", "limit": 100}` | ok |
| E34 | run_sql | `{"query": "SELECT CASE WHEN paid_at < '2026-12-23T17:00:49Z' THEN 'before rename' ELSE 'after rename' END AS period, count(*) AS payments, count(*) FILTER (WHER...` | ok |
| E35 | replay | `{"undo": "e236d36"}` | ok |

Model gpt-6.1-terra, 12 model calls, 30 tool calls, 4 by the doubter, 124,690 tokens, 115.4 s. The full record is in trace.jsonl.
