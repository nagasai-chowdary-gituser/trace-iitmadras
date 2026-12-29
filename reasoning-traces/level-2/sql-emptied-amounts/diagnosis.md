# Database update cleared 4,949 recent payment amounts

An audited database update set recent payment amounts to NULL, causing the null-rate alert. The affected payments had already been shipped, and subsequent payment, shipment, and dashboard runs succeeded.

| | |
|---|---|
| Incident | public-payments-20261229-031844 |
| Verdict | real incident |
| Domain | data quality or unexpected source data |
| Severity | high |
| Confidence | 74% (medium) |
| Evidence check | passed |

## Root cause

A direct database update set recent payment amounts to NULL, corrupting 4,949 existing payment records. [E15] [E9] [E16] [E26]

- Component: public.payments
- Triggering change: UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'
- Evidence:
  - **E15**: `2026-12-29T03:18:43Z | data_engineer | UPDATE | UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'`
  - **E9**: `database.log:1: 2026-12-29T03:18:43Z INFO database data_engineer ran UPDATE, 4949 rows`
  - **E16**: `before_update | 4949 | 4949 | 2026-12-29T02:47:28Z | 2026-12-29T03:18:31Z`
  - **E26**: `4949 | 4949 | 4949 | 4949 | 0`

## Causal chain

1. **payments**: Orders supplied non-null amounts, and the payments job uses the order amount when inserting payments. [E20] [E10]
2. **public.payments**: A direct update nulled recent existing payment amounts; its affected-row count matches the 4,949 older rows now null. [E15] [E9] [E16]
3. **public.payments**: The last 3,000 payment rows consequently contained many null amounts, while later payment inserts remained non-null. [E18] [E27]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-29T03:18:31Z | Payments run 498 completed successfully with 44 payments. | context | E7 |
| 2026-12-29T03:18:32Z | Shipments run 499 dispatched those 44 payments; its code rejects missing declared values. | context | E17 |
| 2026-12-29T03:18:43Z | The audited UPDATE set recent payment amounts to NULL. | cause | E15 |
| 2026-12-29T03:18:44Z | The next payment batch began producing 41 payments that retained non-null amounts. | effect | E27 |
| 2026-12-29T03:18:47Z | Shipments run 503 dispatched 41 parcels successfully. | effect | E17 |
| 2026-12-29T03:18:48Z | The delivery dashboard ran successfully after the update. | effect | E24 |

Last good: 2026-12-29T03:18:32Z [E17]. First bad: 2026-12-29T03:18:43Z [E15]

## Downstream impact

- **public.shipments** (observed): All 4,949 affected payments already had shipments with retained insured values; no unshipped affected payment was observed. [E19]
- **shipments** (inferred): A future unshipped payment with a null amount would cause the shipment batch to fail; subsequent observed runs instead succeeded. [E11] [E17]
- **delivery_dashboard** (observed): The dashboard continued to run successfully after the update; no dashboard failure is established. [E24]

## Explanations considered

- **confirmed**: The direct database update cleared valid payment amounts. The audited statement explicitly nulls amounts, its 4,949 affected rows match the older null payments, and all affected records retain matching order and shipment values. [E15] [E9] [E16] [E26]
- **rejected**: The provider or upstream orders supplied null amounts. Orders have no null amounts, the payments code inserts the order amount rather than a provider-returned amount, and new payment rows remain non-null. [E20] [E10] [E27]
- **rejected**: The alert is merely a faulty check or expected empty data. Actual payment rows are null despite matching retained order and insured values, and the shipments job explicitly rejects missing declared values. [E18] [E26] [E11]
- **rejected**: A recent code change introduced the symptom. No commits occurred on the incident date; the latest commits only added documentation and lineage, while the database update directly explains the observed rows. [E6] [E21] [E22] [E15]

## Doubter

Outcome: **survived**. The direct update, matching affected-row count, shipment timing, and subsequent null distribution support the diagnosed incident; the checks did not reveal a better explanation. [E15] [E9] [E33] [E34] [E11] [E35] [E13]

- Tested: Mechanism and competing database changes Result: The audited statement explicitly sets recent amounts to NULL. The audit query returned no competing change, and the queried trigger metadata showed no triggers.
- Tested: Timing and prior values Result: All 4,949 currently null older payments were shipped before the update; shipment code rejects null amounts and records the declared value. Later payments remain non-null.
- Tested: Legitimate operation and alert size Result: The runbook documents auditing database changes, not a policy requiring amount removal. A reconstruction before the alert second found 3,000 nulls among the latest 3,000 payments, consistent with a large spike, though not an exact reproduction of the alert sample.
- Strongest remaining objection: The update's purpose and authorization remain unknown, and there is no saved pre-update amount snapshot or exact contemporaneous alert sample. A legitimate reason has not been established, but cannot be ruled out from these records alone.

## Replay proof

Outcome: **not reproduced**. [E37]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 41 | 40 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.19 of 0.25 | code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | same component |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | not reproduced |

## Missing evidence

- The reason and authorization for the database update are not established.
- A contemporaneous saved null-rate measurement immediately before and after the update is not available in the inspected evidence.

## Recommended repair (not applied)

Restore empty payment amounts from their retained shipment values, after backing up the affected rows and checking that shipment and order values agree. Do not rerun payments or shipments.

Sandbox test: works. Risk: medium. The full package, with risks, impact, validation and rollback, is in `approval/package.md`. It waits for a person.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"since": "2026-12-29T00:00:00Z", "limit": 30}` | ok |
| E2 | search_logs | `{"pattern": "public.payments\|amount\|null_rate", "since": "2026-12-29T02:00:00Z", "order": "newest", "limit": 40}` | ok |
| E3 | get_lineage | `{"name": "public.payments"}` | ok |
| E4 | get_lineage | `{"name": "payments"}` | ok |
| E5 | get_schema | `{}` | ok |
| E6 | list_changes | `{"since": "2026-12-29T00:00:00Z", "limit": 50}` | ok |
| E7 | search_logs | `{"pattern": ".", "service": "payments", "since": "2026-12-29T02:30:00Z", "order": "newest", "limit": 60}` | ok |
| E8 | list_files | `{}` | ok |
| E9 | search_logs | `{"pattern": ".", "service": "database", "since": "2026-12-29T02:30:00Z", "order": "newest", "limit": 60}` | ok |
| E10 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E11 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E12 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E13 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E14 | list_changes | `{"limit": 30}` | ok |
| E15 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 30"}` | ok |
| E16 | run_sql | `{"query": "SELECT CASE WHEN paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before_update' ELSE 'after_update' END AS period, count(*) AS total, count(*) F...` | ok |
| E17 | search_logs | `{"pattern": ".", "service": "shipments", "since": "2026-12-29T03:17:00Z", "order": "newest", "limit": 30}` | ok |
| E18 | run_sql | `{"query": "SELECT count(*) AS total, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM public.payments ORDER BY paid_at DESC, paym...` | ok |
| E19 | run_sql | `{"query": "SELECT CASE WHEN p.paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before_update' ELSE 'after_update' END AS period, count(*) AS payments, count...` | ok |
| E20 | run_sql | `{"query": "SELECT count(*) AS orders, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(created_at) AS first_order, max(created_at) AS last_order FROM...` | ok |
| E21 | show_change | `{"change": "07adcca"}` | ok |
| E22 | show_change | `{"change": "c30d7e8"}` | ok |
| E23 | read_file | `{"path": "db/migrations/001_schema.sql"}` | ok |
| E24 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-29T03:18:00Z", "limit": 10}` | ok |
| E25 | run_sql | `{"query": "SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard WHERE snapshot_a...` | ok |
| E26 | run_sql | `{"query": "SELECT count(*) AS affected, count(*) FILTER (WHERE o.amount IS NOT NULL) AS with_order_amount, count(*) FILTER (WHERE s.insured_value IS NOT NULL) A...` | ok |
| E27 | run_sql | `{"query": "SELECT o.run_id, count(*) AS payments, count(*) FILTER (WHERE p.amount IS NULL) AS null_amounts, count(*) FILTER (WHERE o.amount = s.insured_value) A...` | ok |
| E28 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E29 | search_logs | `{"pattern": "error\|fail\|warn", "since": "2026-12-29T03:18:43Z", "order": "newest", "limit": 30}` | ok |
| E30 | search_logs | `{"pattern": "data_engineer\|UPDATE payments\|maintenance\|retention\|redact\|privacy\|rollback\|commit", "since": "2026-12-29T00:00:00Z", "order": "newest", "limit": 1...` | ok |
| E31 | search_code | `{"pattern": "(?i)retention\|redact\|privacy\|anonym\|purge\|payment.*amount\|amount.*payment\|data_engineer"}` | ok |
| E32 | run_sql | `{"query": "SELECT event_object_schema, event_object_table, trigger_name, action_timing, event_manipulation, action_statement FROM information_schema.triggers WH...` | ok |
| E33 | run_sql | `{"query": "SELECT CASE WHEN paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before' ELSE 'after' END AS period, count(*) AS rows, count(*) FILTER (WHERE am...` | ok |
| E34 | run_sql | `{"query": "SELECT count(*) AS affected, count(*) FILTER (WHERE s.shipped_at < TIMESTAMPTZ '2026-12-29 03:18:43+00') AS shipped_before_update, count(*) FILTER (W...` | ok |
| E35 | run_sql | `{"query": "SELECT count(*) AS total_before_alert, count(*) FILTER (WHERE amount IS NULL) AS null_before_alert, count(*) FILTER (WHERE paid_at = TIMESTAMPTZ '202...` | ok |
| E36 | search_logs | `{"pattern": "error\|fail\|warn\|UPDATE\|rollback", "since": "2026-12-29T02:45:00Z", "until": "2026-12-29T03:19:00Z", "order": "oldest", "limit": 100}` | ok |
| E37 | replay | `{"undo": "UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'"}` | ok |
| E38 | run_sql | `{"query": "SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM public.payments"}` | ok |
| E39 | run_sql | `{"query": "SELECT COUNT(*) AS null_payments, COUNT(*) FILTER (WHERE o.order_id IS NOT NULL) AS with_order, COUNT(*) FILTER (WHERE s.payment_id IS NOT NULL) AS w...` | ok |
| E40 | run_sql | `{"query": "SELECT c.conrelid::regclass AS table_name, c.conname, pg_get_constraintdef(c.oid) AS definition FROM pg_constraint c WHERE c.conrelid IN ('public.pay...` | ok |
| E41 | read_file | `{"path": "jobs/shipments.py", "start": 1, "end": 100}` | ok |
| E42 | run_sql | `{"query": "SELECT COUNT(*) AS duplicate_order_ids FROM (SELECT order_id FROM public.orders GROUP BY order_id HAVING COUNT(*) > 1) x"}` | ok |
| E43 | run_sql | `{"query": "SELECT COUNT(*) AS duplicate_shipment_payment_ids FROM (SELECT payment_id FROM public.shipments GROUP BY payment_id HAVING COUNT(*) > 1) x"}` | ok |
| E44 | run_sql | `{"query": "SELECT COUNT(*) AS recoverable, SUM(s.insured_value) AS recovery_total FROM public.payments p JOIN public.orders o ON o.order_id=p.order_id JOIN publ...` | ok |
| E45 | run_sql | `{"query": "SELECT to_regclass('public.payments_null_amount_repair_backup') AS existing_backup"}` | ok |
| E46 | fix_test | `{"changes": 2}` | ok |

Model gpt-6.1-terra, 17 model calls, 29 tool calls, 7 by the doubter, 138,654 tokens, 190.8 s. The full record is in trace.jsonl.
