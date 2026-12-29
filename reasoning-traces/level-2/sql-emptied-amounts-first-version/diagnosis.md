# Direct database update erased 4,962 payment amounts

At 02:56:04 UTC, a database update set recent payment amounts to NULL, corrupting 4,962 existing rows and explaining the alert. All affected payments already had shipments, and subsequent payments and shipment runs succeeded; the update’s intent and an independent pre-update backup remain unverified.

| | |
|---|---|
| Incident | public-payments-20261229-025605 |
| Verdict | real incident |
| Domain | data quality or unexpected source data |
| Severity | high |
| Confidence | 74% (medium) |
| Evidence check | passed |

## Root cause

A direct UPDATE set recent public.payments amounts to NULL, erasing 4,962 existing values. [E19] [E7] [E18] [E21] [E13]

- Component: public.payments
- Triggering change: UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'
- Evidence:
  - **E19**: `2026-12-29T02:56:04Z | data_engineer | UPDATE | UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'`
  - **E7**: `database.log:1: 2026-12-29T02:56:04Z INFO database data_engineer ran UPDATE, 4962 rows`
  - **E18**: `4962 | 2026-12-29T02:24:50Z | 2026-12-29T02:56:01Z | 4962`
  - **E21**: `4962 | 4962 | 0 | 4962 | 0`
  - **E13**: `jobs/shipments.py:16: unpriced = [p for p in payments if p["declared_value"] is None]`

## Causal chain

1. **payments**: Order amounts were present, and the payments job copied order amounts into payment records. [E17] [E12]
2. **public.payments**: A direct database update replaced recent payment amounts with NULL; the number of affected rows matches the observed nulls. [E19] [E7] [E18]
3. **public.payments**: An independent sample of the latest 3,000 payments existing by the update time has 3,000 null amounts, matching the alert symptom. [E23]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-29T02:56:01Z | Payments run 498 captured 42 payments successfully. | context | E27 |
| 2026-12-29T02:56:02Z | Shipments run 499 dispatched those 42 parcels; the shipment code rejects missing declared values. | context | E27 |
| 2026-12-29T02:56:04Z | The audited UPDATE set amounts of recent payments to NULL. | cause | E19 |
| 2026-12-29T02:56:15Z | A subsequent payments run completed successfully with 35 new payments. | effect | E20 |
| 2026-12-29T02:56:16Z | A subsequent shipment run and dashboard publication succeeded. | effect | E27 |

Last good: 2026-12-29T02:56:02Z [E27]. First bad: 2026-12-29T02:56:04Z [E19]

## Downstream impact

- **public.shipments** (observed): All 4,962 affected payments already have shipments, and all corresponding insured values match their order amounts; no missing shipment was observed for those payments. [E21]
- **shipments** (inferred): Subsequent shipment runs succeeded; a future unshipped payment with a null amount would instead cause the job to reject that batch. [E26] [E13]
- **delivery_dashboard** (observed): A dashboard snapshot was published successfully after the update; this alone does not prove every dashboard value is correct. [E27]

## Explanations considered

- **confirmed**: A direct database update erased existing payment amounts. The audited statement explicitly sets the amounts to NULL, the update affected 4,962 rows, and exactly 4,962 pre-update payments are now null. [E19] [E7] [E18]
- **rejected**: The payment provider or payments transformation generated the missing amounts. Order amounts exist; all affected payments already had shipments whose insured values match the orders, and the shipment job rejects missing payment amounts. The audited update accounts for the observed nulls. [E17] [E21] [E13] [E19]
- **rejected**: The alert is expected or the null-rate calculation is incorrect. An independent bounded sample has 3,000 null amounts, while matching orders and shipments preserve values; the audit records their erasure. [E23] [E21] [E19]

## Doubter

Outcome: **survived**. The pre-update shipment values and matching update count support the diagnosis; the unexplained audit provenance is a serious gap but does not by itself establish that the root cause is wrong or provide a better explanation. [E34] [E13] [E7] [E36] [E32] [E35] [E15]

- Tested: Pre-existing null amounts or an upstream payment failure Result: All 4,962 currently null payments had shipments before the update, and all those shipment values match their orders. The shipment code rejects missing payment amounts.
- Tested: Timing and matching update Result: The database log records an UPDATE affecting 4,962 rows at 02:56:04, matching both the audited statement and the null-payment count.
- Tested: Legitimate maintenance and competing changes Result: The operating calendar and runbook do not document a relevant maintenance or retention action; the change history identifies the UPDATE. Its actual intent remains unknown.
- Tested: Reliability of the audit mechanism Result: The migration and live catalog show a DDL event trigger, which does not ordinarily fire for UPDATE statements; the audit row's provenance is therefore unresolved.
- Strongest remaining objection: The documented audit mechanism is a ddl_command_end event trigger, which does not normally record UPDATE statements, yet the audit table contains this UPDATE. The database log independently records a 4,962-row UPDATE at the same time and the pre-update shipments support the erased-values mechanism, but the audit entry's provenance should be investigated.

## Replay proof

Outcome: **not reproduced**. [E37]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 39 | 40 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.19 of 0.25 | code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | same component |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | not reproduced |

## Missing evidence

- The reason the database user issued the update is not established.
- A pre-update payment snapshot or provider reconciliation has not been checked; order and shipment amounts provide corroborating recovery candidates.
- The watcher query and its own timestamped result are not available in the collected evidence; an independently reconstructed sample confirms the reported pattern.

## Recommended repair (not applied)

As a durable administrator distinct from data_engineer, transfer payments ownership to the executing administrator, then restore the 4,962 amounts using matching order and pre-update shipment values. Save the affected rows before updating them.

Sandbox test: partly works. Risk: high. The full package, with risks, impact, validation and rollback, is in `approval/package.md`. It waits for a person.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"since": "2026-12-28T20:00:00Z", "limit": 40}` | ok |
| E2 | search_logs | `{"pattern": "payments\|amount\|null_rate", "since": "2026-12-29T00:00:00Z", "order": "newest", "limit": 50}` | ok |
| E3 | get_lineage | `{"name": "public.payments"}` | ok |
| E4 | get_schema | `{"name": "public.payments"}` | ok |
| E5 | run_sql | `{"query": "SELECT count(*) AS total_rows, count(amount) AS nonnull_amounts, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(paid_at) AS earliest, ma...` | ok |
| E6 | run_sql | `{"query": "SELECT date_trunc('minute', paid_at) AS minute, count(*) AS rows, count(amount) AS nonnull_amounts, count(*) FILTER (WHERE amount IS NULL) AS null_am...` | ok |
| E7 | search_logs | `{"pattern": ".*", "service": "database", "since": "2026-12-29T00:00:00Z", "order": "newest", "limit": 100}` | ok |
| E8 | list_changes | `{"since": "2026-12-28T00:00:00Z", "limit": 50}` | ok |
| E9 | list_files | `{}` | ok |
| E10 | get_lineage | `{}` | ok |
| E11 | get_schema | `{}` | ok |
| E12 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E13 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E14 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E15 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E16 | search_logs | `{"pattern": ".*", "since": "2026-12-29T02:53:00Z", "order": "newest", "limit": 100}` | ok |
| E17 | run_sql | `{"query": "SELECT count(*) AS matched_rows, count(*) FILTER (WHERE p.amount IS NULL) AS null_payment_amounts, count(*) FILTER (WHERE o.amount IS NOT NULL) AS no...` | ok |
| E18 | run_sql | `{"query": "SELECT count(*) AS affected, min(paid_at) AS earliest, max(paid_at) AS latest, count(*) FILTER (WHERE paid_at <= '2026-12-29T02:56:04Z'::timestamptz)...` | ok |
| E19 | run_sql | `{"query": "SELECT * FROM ops.ddl_audit ORDER BY at DESC LIMIT 30"}` | ok |
| E20 | get_job_history | `{"job": "payments", "since": "2026-12-29T02:54:30Z", "limit": 20}` | ok |
| E21 | run_sql | `{"query": "SELECT count(*) AS null_payments, count(s.payment_id) AS with_shipment, count(*) FILTER (WHERE s.payment_id IS NULL) AS without_shipment, count(*) FI...` | ok |
| E22 | run_sql | `{"query": "SELECT count(*) AS payments, count(*) FILTER (WHERE p.amount IS NULL) AS null_amounts, count(*) FILTER (WHERE s.payment_id IS NOT NULL) AS shipped, c...` | ok |
| E23 | run_sql | `{"query": "SELECT count(*) AS sample_rows, count(amount) AS nonnull_amounts, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM pub...` | ok |
| E24 | read_file | `{"path": "db/migrations/001_schema.sql"}` | ok |
| E25 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E26 | get_job_history | `{"job": "shipments", "since": "2026-12-29T02:55:50Z", "limit": 20}` | ok |
| E27 | search_logs | `{"pattern": "run=49[789]\|run=500\|run=50[234]", "since": "2026-12-29T02:55:50Z", "order": "oldest", "limit": 30}` | ok |
| E28 | search_code | `{"pattern": "(?i)redact\|anonym\|privacy\|retention\|erase\|purge\|UPDATE payments\|amount.*NULL\|maintenance"}` | ok |
| E29 | search_logs | `{"pattern": "data_engineer\|UPDATE\|maintenance\|redact\|anonym\|privacy\|retention", "since": "2026-12-29T00:00:00Z", "order": "oldest", "limit": 100}` | ok |
| E30 | list_changes | `{"since": "2026-12-27T00:00:00Z", "limit": 50}` | ok |
| E31 | read_file | `{"path": "config/calendar.yaml"}` | ok |
| E32 | read_file | `{"path": "db/migrations/004_audit.sql"}` | ok |
| E33 | get_schema | `{"name": "public.shipments"}` | ok |
| E34 | run_sql | `{"query": "SELECT count(*) AS null_payments, count(*) FILTER (WHERE s.shipped_at < '2026-12-29T02:56:04Z'::timestamptz) AS shipped_before_update, count(*) FILTE...` | ok |
| E35 | run_sql | `{"query": "SELECT evtname, evtevent, evtenabled, evttags, evtfoid::regprocedure AS function FROM pg_event_trigger ORDER BY evtname"}` | ok |
| E36 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-29T02:50:00Z'::timestamptz AND at < '2026-12-29T03:00:00Z'::timestampt...` | ok |
| E37 | replay | `{"undo": "UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'"}` | ok |
| E38 | search_code | `{"pattern": "data_engineer\|GRANT\|REVOKE\|audit\|backup"}` | ok |
| E39 | run_sql | `{"query": "SELECT current_timestamp AS checked_at, count(*) AS all_nulls, count(*) FILTER (WHERE paid_at > TIMESTAMPTZ '2026-12-28 02:56:04+00' AND paid_at <= T...` | ok |
| E40 | run_sql | `{"query": "SELECT r.rolname, r.rolsuper, r.rolcreaterole, r.rolcanlogin, ARRAY(SELECT b.rolname FROM pg_auth_members m JOIN pg_roles b ON b.oid=m.roleid WHERE m...` | ok |
| E41 | run_sql | `{"query": "SELECT n.nspname, c.relname, c.relkind, pg_get_userbyid(c.relowner) AS owner FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspn...` | ok |
| E42 | read_file | `{"path": "db/migrations/003_access.sql"}` | ok |
| E43 | fix_test | `{"changes": 4}` | ok |
| E44 | run_sql | `{"query": "SELECT current_user, session_user, current_setting('is_superuser') AS is_superuser"}` | ok |
| E45 | run_sql | `{"query": "SELECT rolname, rolsuper, rolcanlogin FROM pg_roles WHERE rolsuper OR rolname IN ('data_engineer','platform_admin') ORDER BY rolname"}` | ok |
| E46 | fix_test | `{"changes": 4}` | ok |

Model gpt-6.1-terra, 17 model calls, 27 tool calls, 9 by the doubter, 162,398 tokens, 254.5 s. The full record is in trace.jsonl.
