# Live payments column rename broke payment inserts and shipment reads

A live rename of payments.amount to paid_amount left both the payments insert and shipments query referencing a nonexistent column. Payments run 502 recorded 20 of 34 orders before failing; the remaining provider charges must be reconciled before retrying.

| | |
|---|---|
| Incident | payments-20261224-112802 |
| Verdict | real incident |
| Domain | schema or data contract change |
| Severity | high |
| Confidence | 85% (high) |
| Evidence check | passed |

## Root cause

A live rename of payments.amount to paid_amount occurred while payments still inserted into amount, causing the next batch insert to fail. [E4] [E5] [E6] [E18]

- Component: public.payments
- Triggering change: ALTER TABLE payments RENAME COLUMN amount TO paid_amount
- Evidence:
  - **E4**: `2026-12-24T11:28:01Z | data_engineer | ALTER TABLE payments RENAME COLUMN amount TO paid_amount`
  - **E5**: `columns: payment_id bigint not null, order_id bigint not null, region text not null, paid_amount numeric(12,2), currency text not null, status text not null, paid_at timestamp with time zone not null`
  - **E6**: `jobs/payments.py:46: "INSERT INTO payments (order_id, region, amount, currency, status) "`
  - **E18**: `payments.log:17: 2026-12-24T11:28:02Z ERROR payments run=502 column "amount" of relation "payments" does not exist at character 41`

## Causal chain

1. **public.orders**: The upstream orders run succeeded and produced 34 orders; their amounts were all present and positive. [E8] [E19]
2. **public.payments**: A database statement renamed the target column from amount to paid_amount during the payments run. [E4] [E1]
3. **payments**: The payments job continued to insert into the old amount column, which no longer existed. [E6] [E5] [E7]
4. **payments**: The run failed with a missing-column error after reporting 20 of 34 rows out; 14 orders had no recorded payment. [E2] [E20]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-24T11:27:47Z | Last healthy payments run 498 completed, recording 34 of 34 rows. | context | E2 |
| 2026-12-24T11:28:00Z | Orders run 501 completed successfully with 34 orders. | context | E8 |
| 2026-12-24T11:28:01Z | The database column amount was renamed to paid_amount. | cause | E4 |
| 2026-12-24T11:28:02Z | Payments run 502 failed on the missing amount column after reporting 20 rows out. | effect | E2 |
| 2026-12-24T11:28:02Z | Shipments run 503 also failed because its query referenced p.amount. | effect | E7 |

Last good: 2026-12-24T11:27:47Z [E2]. First bad: 2026-12-24T11:28:02Z [E2]

## Downstream impact

- **public.payments** (observed): Of the 34 orders from run 501, 20 have recorded payments and 14 do not; the recorded amounts and currencies match their orders. [E20] [E25]
- **shipments** (observed): Run 503 failed independently on the renamed column, producing no shipments in that run. [E7] [E15]
- **payment_provider_api** (inferred): The unrecorded batch may already have been charged: the job calls the provider before the failing insert. Retrying without reconciliation risks duplicate charges. [E6] [E20]
- **delivery_dashboard** (inferred): Continued shipment failures could make dashboard results incomplete or stale. [E3] [E7]

## Explanations considered

- **confirmed**: The live column rename broke the unchanged payments insert. The audited rename removed the name used in the job's insert, and the error identifies that exact missing column. [E4] [E5] [E6] [E2]
- **rejected**: A recent payments code or configuration change caused the failure independently of the rename. Both runs used the same code version, the payments job has no recent code changes, and the observed database rename directly explains the error. [E2] [E11] [E26] [E4]
- **rejected**: Bad upstream orders or a provider error caused the missing-column failure. The upstream run succeeded with 34 positive, non-null amounts; the observed error is the database insert's missing target column, not a provider or source-data error. [E8] [E19] [E6] [E2]

## Doubter

Outcome: **survived**. Independent checks of the code, schema-change record, migration registry, transaction mode, and subsequent runs found no better explanation for the missing-column errors. The impact and recommended reconciliation scope need updating. [E4] [E6] [E15] [E14] [E33] [E35]

- Tested: Mechanism and timing Result: The audited rename coincided with the first failure, and both the payment insert and shipment query still use the old name. The same payment code version succeeded immediately beforehand.
- Tested: Transaction behavior and migration procedure Result: The job uses autocommit, consistent with the first batch remaining recorded. The runbook requires migrations, but the migration registry lists no rename migration.
- Tested: Later failures and payment exposure Result: Subsequent scheduled payment runs continued to fail, and the later data snapshot showed 211 orders without recorded payments since run 501. The provider is called before each insert, so reconciliation must cover potentially charged orders from later retries too; provider outcomes and idempotency remain unverified.
- Strongest remaining objection: The diagnosis focuses reconciliation on the initial 14 unrecorded orders, but subsequent failed retries and newly unrecorded orders broaden the potential exposure. This does not contradict the rename as the root cause.

## Replay proof

Outcome: **confirmed**. [E37]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 39 | 43 |
| payments: failed runs | 2 of 2 (column "amount" of relation "payments" does not exist
LINE 1: INSERT INTO payments (order_id, region, amount, currency, st...
                                                ^) | 0 of 2 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, job_history, logs, schema |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |

## Missing evidence

- Provider-side outcomes and idempotency guarantees for the 14 orders without recorded payments have not been verified.

## Suggested fix (not applied)

Coordinate an immediate pause of payment retries, reconcile the 14 unrecorded orders with the provider, and prevent duplicate charging. Restore compatibility with the old column or deploy a coordinated migration updating both payments and shipments, then verify recovery before resuming.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"pattern": "payments", "since": "2026-12-24T00:00:00Z", "order": "newest", "limit": 35}` | ok |
| E2 | get_job_history | `{"job": "payments", "limit": 20}` | ok |
| E3 | get_lineage | `{"name": "payments"}` | ok |
| E4 | list_changes | `{"since": "2026-12-23T00:00:00Z", "limit": 30}` | ok |
| E5 | get_schema | `{"name": "payments"}` | ok |
| E6 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E7 | search_logs | `{"pattern": "(ALTER TABLE\|payments\|payment_provider\|orders\|shipments\|delivery_dashboard)", "since": "2026-12-24T11:27:30Z", "order": "oldest", "limit": 100}` | ok |
| E8 | get_job_history | `{"job": "orders", "since": "2026-12-24T11:27:00Z", "limit": 20}` | ok |
| E9 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:27:00Z", "limit": 20}` | ok |
| E10 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-24T11:27:00Z", "limit": 20}` | ok |
| E11 | list_changes | `{"path": "jobs/payments.py", "limit": 20}` | ok |
| E12 | get_schema | `{"name": "public.orders"}` | ok |
| E13 | get_lineage | `{"name": "public.orders"}` | ok |
| E14 | read_file | `{"path": "jobs/common.py"}` | ok |
| E15 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E16 | list_files | `{}` | ok |
| E17 | get_schema | `{}` | ok |
| E18 | search_logs | `{"pattern": "(provider\|charge\|batch\|transaction\|RENAME\|ALTER TABLE\|run=502)", "since": "2026-12-24T11:27:30Z", "until": "2026-12-24T11:28:02Z", "order": "oldest...` | ok |
| E19 | run_sql | `{"query": "SELECT count(*) AS orders, count(amount) AS amounts_present, count(*) FILTER (WHERE amount <= 0) AS nonpositive_amounts, count(DISTINCT currency) AS ...` | ok |
| E20 | run_sql | `{"query": "SELECT COUNT(*) AS orders, COUNT(p.order_id) AS recorded_payments, COUNT(*) - COUNT(p.order_id) AS missing_payments FROM public.orders o LEFT JOIN pu...` | ok |
| E21 | show_change | `{"change": "9eb4663"}` | ok |
| E22 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E23 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E24 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-24T11:27:00Z' AND at <= '2026-12-24T11:28:02Z' ORDER BY at"}` | ok |
| E25 | run_sql | `{"query": "SELECT COUNT(*) AS recorded, COUNT(*) FILTER (WHERE p.paid_amount = o.amount AND p.currency = o.currency) AS matching_amount_currency, COUNT(*) FILTE...` | ok |
| E26 | list_changes | `{"limit": 30}` | ok |
| E27 | search_logs | `{"pattern": "provider\|HTTP\|charge", "since": "2026-12-24T11:27:30Z", "until": "2026-12-24T11:28:02Z", "order": "oldest", "limit": 100}` | ok |
| E28 | get_lineage | `{"name": "payment_provider_api"}` | ok |
| E29 | list_changes | `{"since": "2026-12-24T00:00:00Z", "limit": 30}` | ok |
| E30 | search_code | `{"pattern": "paid_amount\|RENAME COLUMN\|migration\|idempoten"}` | ok |
| E31 | get_job_history | `{"job": "payments", "since": "2026-12-24T11:28:00Z", "limit": 50}` | ok |
| E32 | search_logs | `{"pattern": "provider\|charge\|run=506\|run=502", "since": "2026-12-24T11:28:00Z", "order": "oldest", "limit": 100}` | ok |
| E33 | run_sql | `{"query": "SELECT COUNT(*) AS orders_since_501, COUNT(*) FILTER (WHERE p.order_id IS NULL) AS missing_payments, COUNT(*) FILTER (WHERE o.run_id = 501 AND p.orde...` | ok |
| E34 | run_sql | `{"query": "SELECT name, applied_at FROM ops.schema_migrations ORDER BY applied_at DESC"}` | ok |
| E35 | search_logs | `{"pattern": "run=(510\|514\|518\|522)\|provider\|HTTP", "since": "2026-12-24T11:28:30Z", "order": "oldest", "limit": 100}` | ok |
| E36 | read_file | `{"path": "db/migrations/001_schema.sql"}` | ok |
| E37 | replay | `{"undo": "ALTER TABLE payments RENAME COLUMN amount TO paid_amount"}` | ok |

Model gpt-6.1-terra, 12 model calls, 28 tool calls, 8 by the doubter, 127,202 tokens, 103.0 s. The full record is in trace.jsonl.
