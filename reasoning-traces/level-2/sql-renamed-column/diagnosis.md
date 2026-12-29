# Payments column rename breaks payment inserts and shipments

A direct database change renamed payments.amount to paid_amount while the payments and shipments jobs still referenced amount. Payments inserts and shipments queries now fail, and retries may repeat provider charges before a payment record is saved.

| | |
|---|---|
| Incident | payments-20261229-025114 |
| Verdict | real incident |
| Domain | schema or data contract change |
| Severity | high |
| Confidence | 80% (high) |
| Evidence check | passed |

## Root cause

Renaming public.payments.amount to paid_amount without updating dependent jobs made the payments insert reference a nonexistent column. [E5] [E3] [E9] [E1]

- Component: public.payments
- Triggering change: ALTER TABLE payments RENAME COLUMN amount TO paid_amount
- Evidence:
  - **E5**: `2026-12-29T02:51:14Z | data_engineer | ALTER TABLE payments RENAME COLUMN amount TO paid_amount`
  - **E3**: `columns: payment_id bigint not null, order_id bigint not null, region text not null, paid_amount numeric(12,2), currency text not null, status text not null, paid_at timestamp with time zone not null`
  - **E9**: `"INSERT INTO payments (order_id, region, amount, currency, status) "`
  - **E1**: `2026-12-29T02:51:14Z ERROR payments run=502 column "amount" of relation "payments" does not exist`

## Causal chain

1. **public.payments**: The database column was renamed from amount to paid_amount. [E22] [E3]
2. **payments**: The unchanged payments job still inserts into amount, so its insert fails after selecting orders. [E9] [E1]
3. **shipments**: The shipments job independently queries the renamed column and fails before dispatching parcels. [E10] [E25]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-29T02:51:01Z | Last healthy payments run completed with 44 input and output rows. | context | E16 |
| 2026-12-29T02:51:13Z | The orders job created 34 orders for the next cycle. | context | E30 |
| 2026-12-29T02:51:14Z | A database user renamed payments.amount to paid_amount. | cause | E5 |
| 2026-12-29T02:51:14Z | Payments run 502 failed on the missing amount column. | effect | E1 |
| 2026-12-29T02:51:15Z | Shipments run 503 failed because p.amount no longer exists. | effect | E25 |
| 2026-12-29T02:51:29Z | Payments run 506 failed again with 68 input rows and no output. | effect | E16 |

Last good: 2026-12-29T02:51:01Z [E16]. First bad: 2026-12-29T02:51:14Z [E1]

## Downstream impact

- **public.payments** (observed): Run 502 produced no payment rows for 34 inputs; subsequent runs also failed and the pending input count grew. [E1] [E28]
- **shipments** (observed): Shipments runs failed on the same renamed column and dispatched no rows. [E25]
- **payment_provider_api** (inferred): Provider calls precede database inserts; repeated attempts may charge orders more than once without a corresponding payment row. Actual provider outcomes and deduplication are unverified. [E9] [E28] [E26]
- **delivery_dashboard** (inferred): The dashboard may become incomplete as shipments stop, although its post-incident runs are still succeeding. [E24] [E18] [E25]

## Explanations considered

- **confirmed**: The payments table column was renamed without updating consumers. The audit records the rename, the current schema exposes paid_amount, and the job still inserts into amount. [E5] [E3] [E9] [E1]
- **rejected**: A recent payments code change introduced the incompatible insert. The last good and first bad runs used the same code version, and the latest commit added only a runbook. [E2] [E27]
- **rejected**: Bad upstream order fields caused this failure. The affected order batch has no missing checked fields, while the error identifies a destination column that was renamed. [E26] [E1] [E5]
- **open**: A connection or routing change caused the job to use a different database. The audited rename directly explains the observed schema and error, but historical connection environment values were not available to independently exclude a routing change. [E5] [E3] [E12]

## Doubter

Outcome: **survived**. No tested alternative better explains the audited rename, incompatible consumer SQL, and repeated matching errors after previously healthy runs. The incident diagnosis survives; the actual extent of provider charges remains unverified. [E33] [E9] [E10] [E32] [E34] [E35] [E37]

- Tested: Mechanism Result: The audited rename removes the column still named by both consumers; their errors identify those exact references.
- Tested: Timing and code-change rival Result: Payments and shipments succeeded before the rename and repeatedly failed afterward, with the same recorded code version. The first payments failure and rename share a one-second timestamp.
- Tested: Maintenance and routing alternatives Result: The runbook calls for migration-managed schema changes; no December closure appears in the calendar. Database host and name are environment-based, so historical routing cannot be independently ruled out.
- Tested: Provider impact Result: The code calls the provider before the failing insert, but provider logs and idempotency behavior were not established; duplicate charges remain a risk, not an observed fact.
- Strongest remaining objection: The rename and first failure have only second-level timestamps, and historical database routing is unavailable, so their precise ordering and shared connection target are not independently established. Provider outcomes are also unknown.

## Replay proof

Outcome: **confirmed**. [E40]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| payments: failed runs | 2 of 2 (column "amount" of relation "payments" does not exist
LINE 1: INSERT INTO payments (order_id, region, amount, currency, st...
                                                ^) | 0 of 2 |
| shipments: failed runs | 2 of 2 (column p.amount does not exist
LINE 1: SELECT p.payment_id, p.region, p.amount AS declared_value FR...
                                       ^) | 0 of 2 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs, schema |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.10 of 0.15 | 2 rejected with evidence, 1 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |

## Missing evidence

- Provider transaction records and idempotency behavior are needed to establish whether any charges were duplicated or settled without payment records.
- Historical database connection environment values are unavailable to independently rule out a routing change.

## Recommended repair (not applied)

Pause payments and shipments, restore payments.amount, and reconcile provider charges before replaying the backlog. Resume only after every uncertain charge is resolved.

Sandbox test: works. Risk: medium. The full package, with risks, impact, validation and rollback, is in `approval/package.md`. It waits for a person.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"pattern": "amount\|run=502", "service": "payments", "order": "newest", "limit": 40}` | ok |
| E2 | get_job_history | `{"job": "payments", "limit": 15}` | ok |
| E3 | get_schema | `{"name": "payments"}` | ok |
| E4 | get_lineage | `{"name": "payments"}` | ok |
| E5 | list_changes | `{"since": "2026-12-29T02:40:00Z", "limit": 50}` | ok |
| E6 | search_logs | `{"pattern": "ALTER\|DROP\|RENAME\|payments\|502", "service": "database", "since": "2026-12-29T02:45:00Z", "order": "oldest", "limit": 100}` | ok |
| E7 | search_code | `{"pattern": "payments\|INSERT INTO"}` | ok |
| E8 | list_files | `{}` | ok |
| E9 | read_file | `{"path": "jobs/payments.py", "start": 1, "end": 100}` | ok |
| E10 | read_file | `{"path": "jobs/shipments.py", "start": 1, "end": 100}` | ok |
| E11 | read_file | `{"path": "config/platform.yaml", "start": 1, "end": 100}` | ok |
| E12 | read_file | `{"path": "jobs/common.py", "start": 1, "end": 120}` | ok |
| E13 | list_changes | `{"limit": 50}` | ok |
| E14 | get_job_history | `{"job": "shipments", "since": "2026-12-29T02:48:00Z", "limit": 20}` | ok |
| E15 | get_job_history | `{"job": "orders", "since": "2026-12-29T02:48:00Z", "limit": 20}` | ok |
| E16 | search_logs | `{"pattern": ".*", "service": "payments", "since": "2026-12-29T02:50:50Z", "order": "oldest", "limit": 50}` | ok |
| E17 | get_schema | `{"name": "ops.ddl_audit"}` | ok |
| E18 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-29T02:48:00Z", "limit": 20}` | ok |
| E19 | get_schema | `{"name": "orders"}` | ok |
| E20 | search_logs | `{"pattern": "provider\|charge\|HTTP\|timeout", "since": "2026-12-29T02:50:50Z", "order": "oldest", "limit": 100}` | ok |
| E21 | run_sql | `{"query": "SELECT count(*) AS unmatched_orders, count(*) FILTER (WHERE o.amount IS NULL) AS null_amounts, count(*) FILTER (WHERE o.currency IS NULL OR o.region ...` | ok |
| E22 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 20"}` | ok |
| E23 | read_file | `{"path": "db/migrations/001_schema.sql", "start": 1, "end": 100}` | ok |
| E24 | read_file | `{"path": "jobs/delivery_dashboard.py", "start": 1, "end": 100}` | ok |
| E25 | search_logs | `{"pattern": ".*", "service": "shipments", "since": "2026-12-29T02:51:00Z", "order": "oldest", "limit": 40}` | ok |
| E26 | run_sql | `{"query": "SELECT run_id, count(*) AS orders, count(*) FILTER (WHERE amount IS NULL OR currency IS NULL OR region IS NULL) AS missing_fields, min(amount) AS min...` | ok |
| E27 | show_change | `{"change": "98b890c"}` | ok |
| E28 | get_job_history | `{"job": "payments", "since": "2026-12-29T02:51:00Z", "limit": 10}` | ok |
| E29 | get_lineage | `{"name": "payment_provider_api"}` | ok |
| E30 | search_logs | `{"pattern": ".*", "service": "orders", "since": "2026-12-29T02:51:10Z", "order": "oldest", "limit": 20}` | ok |
| E31 | search_logs | `{"pattern": "payments\|amount\|rename\|ALTER\|incident\|migration", "since": "2026-12-29T02:35:00Z", "order": "oldest", "limit": 120}` | ok |
| E32 | get_job_history | `{"job": "payments", "since": "2026-12-29T02:30:00Z", "limit": 50}` | ok |
| E33 | list_changes | `{"since": "2026-12-28T00:00:00Z", "limit": 50}` | ok |
| E34 | get_job_history | `{"job": "shipments", "since": "2026-12-29T02:30:00Z", "limit": 50}` | ok |
| E35 | read_file | `{"path": "docs/runbook.md", "start": 1, "end": 100}` | ok |
| E36 | read_file | `{"path": "config/calendar.yaml", "start": 1, "end": 100}` | ok |
| E37 | read_file | `{"path": "jobs/common.py", "start": 1, "end": 130}` | ok |
| E38 | search_logs | `{"pattern": "provider\|HTTP\|timeout\|connection\|maintenance", "since": "2026-12-29T02:49:00Z", "order": "oldest", "limit": 100}` | ok |
| E39 | read_file | `{"path": "db/migrations/004_audit.sql", "start": 1, "end": 100}` | ok |
| E40 | replay | `{"undo": "ALTER TABLE payments RENAME COLUMN amount TO paid_amount"}` | ok |
| E41 | get_schema | `{}` | ok |
| E42 | get_lineage | `{}` | ok |
| E43 | get_job_history | `{"since": "2026-12-29T02:51:00Z", "limit": 30}` | ok |
| E44 | search_code | `{"pattern": "paid_amount\|payments\|provider\|schedule"}` | ok |
| E45 | list_changes | `{"limit": 15}` | ok |
| E46 | run_sql | `{"query": "SELECT (SELECT count(*) FROM public.orders o WHERE NOT EXISTS (SELECT 1 FROM public.payments p WHERE p.order_id=o.order_id)) AS unpaid_orders, (SELEC...` | ok |
| E47 | fix_test | `{"changes": 1}` | ok |

Model gpt-6.1-terra, 15 model calls, 30 tool calls, 9 by the doubter, 148,813 tokens, 174.7 s. The full record is in trace.jsonl.
