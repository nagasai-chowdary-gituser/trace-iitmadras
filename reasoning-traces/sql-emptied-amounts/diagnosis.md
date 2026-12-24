# Direct database update erased payment amounts

At 11:31:13 UTC, a direct database update set 4,932 existing payment amounts to NULL, including all 3,000 rows in the alert window. New payments have valid amounts, and all affected payments had already been shipped before the update.

| | |
|---|---|
| Incident | public-payments-20261224-113114 |
| Verdict | real incident |
| Domain | data quality or unexpected source data |
| Severity | high |
| Confidence | 80% (high) |
| Evidence check | passed |

## Root cause

A direct database UPDATE set amounts to NULL for payments from the preceding day, corrupting existing payment records. [E7] [E9] [E11] [E28]

- Component: public.payments
- Triggering change: UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'
- Evidence:
  - **E7**: `2026-12-24T11:31:13Z | data_engineer | UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'`
  - **E9**: `database.log:1: 2026-12-24T11:31:13Z INFO database data_engineer ran UPDATE, 4932 rows`
  - **E11**: `before_or_at_update | 4932 | 4932 | 0 | 0`
  - **E28**: `3000 | 3000 | 3000`

## Causal chain

1. **public.orders**: Upstream orders retained non-null amounts for all affected payments. [E22]
2. **payments**: The payment job uses the order amount when writing payments; recent new payments still match their orders. [E14] [E11]
3. **public.payments**: The direct UPDATE nulled existing payment amounts, including the 3,000 most recent payments present at the time of the update. [E7] [E28]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-24T11:31:02Z | The last pre-update shipment run dispatched 40 parcels successfully; the shipment job rejects missing declared values. | context | E18 |
| 2026-12-24T11:31:13Z | The direct UPDATE set recent payment amounts to NULL. | cause | E7 |
| 2026-12-24T11:31:17Z | The next shipment run succeeded for 34 new payments. | effect | E26 |
| 2026-12-24T11:31:18Z | The first post-update dashboard run completed successfully. | effect | E30 |

Last good: 2026-12-24T11:31:02Z [E18]. First bad: 2026-12-24T11:31:13Z [E7]

## Downstream impact

- **shipments** (observed): All 4,932 affected payments had already been shipped before the update; their insured values match their orders. Subsequent shipment runs succeeded. [E20] [E29] [E26]
- **delivery_dashboard** (inferred): The dashboard reads shipment insured values rather than payment amounts, so this update is not expected to alter existing shipment totals; post-update dashboard runs succeeded. [E23] [E20] [E30]

## Explanations considered

- **confirmed**: A direct database update nulled existing payment amounts. The audited statement explicitly sets the field to NULL, its affected row count matches the null population, and the reconstructed alert window is entirely null. [E7] [E9] [E11] [E28]
- **rejected**: Upstream orders supplied missing amounts. All affected payments have matching orders with non-null amounts. [E22]
- **rejected**: A payment transformation or recent code change produced null amounts. New payments match their orders, the job copies order amounts, and the only recent code commit added the runbook. [E11] [E14] [E17] [E25]
- **rejected**: The null-rate check is wrong or the values are expected to be empty. The reconstructed window contains 3,000 actual nulls; the affected payments were already shipped with insured values matching their orders. [E28] [E20] [E29]

## Doubter

Outcome: **survived**. The direct update's explicit effect, matching row count and window, and independent pre-update shipment evidence support the diagnosis over an upstream or payment-job cause. No available documentation establishes that the nulling was expected. [E13] [E35] [E36] [E37] [E16]

- Tested: Mechanism and timing Result: The audited statement explicitly sets recent payment amounts to NULL; all 4,932 rows in its pre-update window are now null, while 226 later payments are non-null.
- Tested: Prior values and competing pipeline explanation Result: All 4,932 null payments had shipment records before the update, with non-null insured values. Shipment code reads payment amount and rejects missing declared values.
- Tested: Legitimate operation Result: The available runbook documents database auditing but does not establish a retention or redaction reason for this update. The operator's intent remains unknown.
- Strongest remaining objection: The audit establishes what was executed, not why. A deliberate, separately documented data-handling operation cannot be ruled out on the available evidence.

## Replay proof

Outcome: **not reproduced**. [E39]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 42 | 41 |
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 42 | 41 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | same component |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | not reproduced |

## Missing evidence

- The reason the data engineer executed the update is not established.
- Dashboard totals were not independently reconciled against every source shipment.

## Suggested fix (not applied)

Have an authorized operator reconcile and restore the 4,932 payment amounts from verified authoritative records; the corresponding orders and shipment insured values provide matching candidates. Verify the restored alert window, then restrict or require approval for broad payment updates and consider enforcing non-null amounts where appropriate.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_schema | `{"name": "public.payments"}` | ok |
| E2 | get_job_history | `{"since": "2026-12-24T09:00:00Z", "limit": 40}` | ok |
| E3 | get_lineage | `{"name": "public.payments"}` | ok |
| E4 | search_logs | `{"pattern": "payments\|amount\|null", "since": "2026-12-24T10:00:00Z", "order": "newest", "limit": 40}` | ok |
| E5 | run_sql | `{"query": "SELECT count(*) AS total, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(paid_at) AS earliest, max(paid_at) AS latest FROM public.paymen...` | ok |
| E6 | get_schema | `{}` | ok |
| E7 | list_changes | `{"since": "2026-12-24T00:00:00Z", "limit": 50}` | ok |
| E8 | list_files | `{}` | ok |
| E9 | search_logs | `{"pattern": ".", "service": "database", "since": "2026-12-24T00:00:00Z", "order": "newest", "limit": 100}` | ok |
| E10 | search_code | `{"pattern": "amount\|null_rate\|payments"}` | ok |
| E11 | run_sql | `{"query": "SELECT CASE WHEN p.paid_at <= '2026-12-24T11:31:13Z'::timestamptz THEN 'before_or_at_update' ELSE 'after_update' END AS payment_period, count(*) AS p...` | ok |
| E12 | run_sql | `{"query": "SELECT p.paid_at, count(*) AS payments, count(*) FILTER (WHERE p.amount IS NULL) AS null_amounts, count(*) FILTER (WHERE o.amount IS NOT NULL) AS ord...` | ok |
| E13 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 30"}` | ok |
| E14 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E15 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E16 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E17 | list_changes | `{"limit": 50}` | ok |
| E18 | search_logs | `{"pattern": ".", "service": "shipments", "since": "2026-12-24T11:29:00Z", "order": "newest", "limit": 60}` | ok |
| E19 | get_lineage | `{"name": "payments"}` | ok |
| E20 | run_sql | `{"query": "SELECT count(*) AS affected_payments, count(*) FILTER (WHERE s.payment_id IS NOT NULL) AS already_shipped, count(*) FILTER (WHERE s.payment_id IS NUL...` | ok |
| E21 | run_sql | `{"query": "SELECT count(*) AS last_3000, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM public.payments ORDER BY paid_at DESC, ...` | ok |
| E22 | run_sql | `{"query": "SELECT count(*) AS payments, count(*) FILTER (WHERE o.order_id IS NULL) AS missing_orders, count(*) FILTER (WHERE o.amount IS NULL) AS null_order_amo...` | ok |
| E23 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E24 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E25 | show_change | `{"change": "9c0d779"}` | ok |
| E26 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:30:00Z", "limit": 20}` | ok |
| E27 | get_lineage | `{"name": "shipments"}` | ok |
| E28 | run_sql | `{"query": "SELECT count(*) AS payments_in_alert_window, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, count(*) FILTER (WHERE paid_at > '2026-12-23T11:...` | ok |
| E29 | run_sql | `{"query": "SELECT count(*) AS affected_payments, min(s.shipped_at) AS first_shipped, max(s.shipped_at) AS last_shipped, count(*) FILTER (WHERE s.shipped_at <= '...` | ok |
| E30 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-24T11:30:45Z", "limit": 12}` | ok |
| E31 | run_sql | `{"query": "SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard GROUP BY snapsho...` | ok |
| E32 | search_code | `{"pattern": "(?i)retention\|redact\|privacy\|saniti[sz]\|null\|backfill\|payments"}` | ok |
| E33 | search_logs | `{"pattern": "UPDATE\|amount\|redact\|retention\|privacy\|maintenance", "since": "2026-12-24T10:30:00Z", "until": "2026-12-24T11:40:00Z", "order": "oldest", "limit": ...` | ok |
| E34 | list_changes | `{"since": "2026-12-23T00:00:00Z", "limit": 40}` | ok |
| E35 | run_sql | `{"query": "SELECT CASE WHEN paid_at > TIMESTAMPTZ '2026-12-24 11:31:13+00' - INTERVAL '1 day' AND paid_at <= TIMESTAMPTZ '2026-12-24 11:31:13+00' THEN 'inside_u...` | ok |
| E36 | run_sql | `{"query": "SELECT count(*) AS null_payments, count(*) FILTER (WHERE s.shipped_at < TIMESTAMPTZ '2026-12-24 11:31:13+00') AS shipped_before_update, count(*) FILT...` | ok |
| E37 | read_file | `{"path": "jobs/shipments.py", "start": 1, "end": 35}` | ok |
| E38 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:29:00Z", "until": "2026-12-24T11:32:00Z", "limit": 20}` | ok |
| E39 | replay | `{"undo": "UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'"}` | ok |

Model gpt-6.1-terra, 12 model calls, 31 tool calls, 7 by the doubter, 113,676 tokens, 109.9 s. The full record is in trace.jsonl.
