# Reasoning trace: sql-emptied-amounts

Made from `trace.jsonl`. Every evidence ID is there with its full content. These are the steps and statements the agent recorded, not the model's hidden internal reasoning.

[Report](diagnosis.md) | [Approval package](../../../approval-packages/level-2/sql-emptied-amounts/package.md) | [Raw trace](trace.jsonl) | [Usage](usage.json)

## Signal

`03:18:45` **public.payments**: many values in column amount became empty
> 99% of the last 3000 rows

`03:18:49` **Investigator:** I’ll check the alert against recent job runs and logs to establish whether the change is real.

- **E1** get_job_history `since=2026-12-29T00:00:00Z, limit=30`
- **E2** search_logs `pattern=public.payments|amount|null_rate, since=2026-12-29T02:00:00Z, order=newest, limit=40`
- **E3** get_lineage `name=public.payments`

`03:18:52` **Investigator:** The alert reports a sharp null-rate change, although recent payment jobs succeeded; I’ll provisionally treat it as a data-quality incident.


## Triage

`03:18:52` real incident, data quality or unexpected source data, severity high. The alert reports 99% null payment amounts versus a usual 0%, while recent payments jobs report success; the source and downstream impact need verification.

`03:18:55` **Investigator:** I’ll test whether the nulls originate in the provider, the payments transformation, or the alert’s measurement.


## Hypotheses

- **open**: The payment provider or upstream orders supplied missing or changed amount data.  *Test:* Compare provider responses and orders inputs with payments output across the last good and first bad runs.
- **open**: A payments code, database, or configuration change converted valid amounts to null.  *Test:* Inspect payments logic and change history, database changes, and input/output values around the onset.
- **open**: The null-rate check is incorrect or the empty amounts are documented and expected.  *Test:* Inspect the check, schema, actual rows and documentation for expected amount semantics.

## Evidence


`03:18:59` **Investigator:** I’ll inspect the payments lineage, schema, recent changes, and component logs to locate where values first go wrong.

- **E4** get_lineage `name=payments`
- **E5** get_schema `everything`
- **E6** list_changes `since=2026-12-29T00:00:00Z, limit=50`
- **E7** search_logs `pattern=., service=payments, since=2026-12-29T02:30:00Z, order=newest, limit=60`
- **E8** list_files `everything`
- **E9** search_logs `pattern=., service=database, since=2026-12-29T02:30:00Z, order=newest, limit=60`

`03:19:07` **Investigator:** A database update explicitly cleared recent payment amounts; I’ll verify its scope, check the inputs and downstream effects, and rule out other changes.

- **E10** read_file `path=jobs/payments.py`
- **E11** read_file `path=jobs/shipments.py`
- **E12** read_file `path=jobs/delivery_dashboard.py`
- **E13** read_file `path=docs/runbook.md`
- **E14** list_changes `limit=30`
- **E15** run_sql `query=SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 30`
- **E16** run_sql `query=SELECT CASE WHEN paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before_update' ELSE 'after_update' END AS period, count(*) AS total, count(*) FILTER...`
- **E17** search_logs `pattern=., service=shipments, since=2026-12-29T03:17:00Z, order=newest, limit=30`

`03:19:17` **Investigator:** The update affected 4,949 older rows, while newly inserted payments retain amounts; I’ll check shipment records and the most recent code changes.

- **E18** run_sql `query=SELECT count(*) AS total, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM public.payments ORDER BY paid_at DESC, payment_i...`
- **E19** run_sql `query=SELECT CASE WHEN p.paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before_update' ELSE 'after_update' END AS period, count(*) AS payments, count(*) F...`
- **E20** run_sql `query=SELECT count(*) AS orders, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(created_at) AS first_order, max(created_at) AS last_order FROM publ...`
- **E21** show_change `change=07adcca`
- **E22** show_change `change=c30d7e8`
- **E23** read_file `path=db/migrations/001_schema.sql`
- **E24** get_job_history `job=delivery_dashboard, since=2026-12-29T03:18:00Z, limit=10`
- **E25** run_sql `query=SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard WHERE snapshot_at >= ...`

`03:19:25` **Investigator:** The affected payments had already been shipped, and recent shipment and dashboard runs succeeded. I’ll compare retained order and shipment values before recommending recovery.

- **E26** run_sql `query=SELECT count(*) AS affected, count(*) FILTER (WHERE o.amount IS NOT NULL) AS with_order_amount, count(*) FILTER (WHERE s.insured_value IS NOT NULL) AS wit...`
- **E27** run_sql `query=SELECT o.run_id, count(*) AS payments, count(*) FILTER (WHERE p.amount IS NULL) AS null_amounts, count(*) FILTER (WHERE o.amount = s.insured_value) AS ord...`
- **E28** read_file `path=config/platform.yaml`
- **E29** search_logs `pattern=error|fail|warn, since=2026-12-29T03:18:43Z, order=newest, limit=30`

`03:19:33` **Investigator:** Orders and shipment values agree for all 4,949 affected payments, so I’ll record the confirmed cause and the remaining recovery checks.


## Hypotheses

- **rejected**: The payment provider or upstream orders supplied missing or changed amount data.  *Test:* Compare provider use and order amounts with affected payments and shipment values.
- **supported**: A database update cleared previously valid payment amounts.  *Test:* Match the audited SQL and affected-row count to payment nulls and pre-existing shipment values.
- **rejected**: The null-rate check is incorrect or the empty amounts are documented and expected.  *Test:* Compare actual payment nulls with order and shipment values and inspect the intended processing logic.

## Evidence


`03:19:56` **Investigator:** The evidence points to the audited database update rather than the payment provider or a faulty check; I’ll file the diagnosis now.


## Evidence check, in code

`03:19:56` Attempt 1: **passed**

## Diagnosis proposed

`03:19:56` A direct database update set recent payment amounts to NULL, corrupting 4,949 existing payment records. [E15] [E9] [E16] [E26]

## Doubter tries to disprove it


`03:20:00` **Doubter:** I’ll test whether the update was an intentional, documented operation and whether it actually committed.

- **E30** search_logs `pattern=data_engineer|UPDATE payments|maintenance|retention|redact|privacy|rollback|commit, since=2026-12-29T00:00:00Z, order=newest, limit=100`
- **E31** search_code `pattern=(?i)retention|redact|privacy|anonym|purge|payment.*amount|amount.*payment|data_engineer`

`03:20:06` **Doubter:** I’ll check for competing database changes, triggers, and the distribution of nulls around the update.

- **E32** run_sql `query=SELECT event_object_schema, event_object_table, trigger_name, action_timing, event_manipulation, action_statement FROM information_schema.triggers WHERE e...`
- **E33** run_sql `query=SELECT CASE WHEN paid_at < TIMESTAMPTZ '2026-12-29 03:18:43+00' THEN 'before' ELSE 'after' END AS period, count(*) AS rows, count(*) FILTER (WHERE amount ...`

`03:20:14` **Doubter:** I’ll test whether affected payments were already shipped before the update and whether the alert’s 99% is consistent with its timing.

- **E34** run_sql `query=SELECT count(*) AS affected, count(*) FILTER (WHERE s.shipped_at < TIMESTAMPTZ '2026-12-29 03:18:43+00') AS shipped_before_update, count(*) FILTER (WHERE ...`
- **E35** run_sql `query=SELECT count(*) AS total_before_alert, count(*) FILTER (WHERE amount IS NULL) AS null_before_alert, count(*) FILTER (WHERE paid_at = TIMESTAMPTZ '2026-12-...`
- **E36** search_logs `pattern=error|fail|warn|UPDATE|rollback, since=2026-12-29T02:45:00Z, until=2026-12-29T03:19:00Z, order=oldest, limit=100`

`03:20:24` **Doubter:** The update matches the affected rows and timing; I’ll file the review with the remaining uncertainty about intent and the exact alert sample.


`03:20:24` Result: **survived**. The direct update, matching affected-row count, shipment timing, and subsequent null distribution support the diagnosed incident; the checks did not reveal a better explanation.

- Mechanism and competing database changes: The audited statement explicitly sets recent amounts to NULL. The audit query returned no competing change, and the queried trigger metadata showed no triggers.
- Timing and prior values: All 4,949 currently null older payments were shipped before the update; shipment code rejects null amounts and records the declared value. Later payments remain non-null.
- Legitimate operation and alert size: The runbook documents auditing database changes, not a policy requiring amount removal. A reconstruction before the alert second found 3,000 nulls among the latest 3,000 payments, consistent with a large spike, though not an exact reproduction of the alert sample.
- Strongest objection: The update's purpose and authorization remain unknown, and there is no saved pre-update amount snapshot or exact contemporaneous alert sample. A legitimate reason has not been established, but cannot be ruled out from these records alone.

## Replay in the sandbox

`03:20:24` With and without `UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'`
- With the change: built an empty database
- With the change: pipeline run 1 of 2 finished
- With the change: pipeline run 2 of 2 finished
- Without the change: left out the statement UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'
- Without the change: built an empty database
- Without the change: pipeline run 1 of 2 finished
- Without the change: pipeline run 2 of 2 finished

Outcome: **not reproduced**

## Preparing the repair


`03:20:45` **Planner:** I’ll check the payment, order and shipment schemas and how they connect before choosing a repair.

- **E38** run_sql `query=SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM public.payments`

`03:20:51` **Planner:** I’ll verify that each empty amount has an unambiguous matching order and shipment, and check how shipments use it.

- **E39** run_sql `query=SELECT COUNT(*) AS null_payments, COUNT(*) FILTER (WHERE o.order_id IS NOT NULL) AS with_order, COUNT(*) FILTER (WHERE s.payment_id IS NOT NULL) AS with_s...`
- **E40** run_sql `query=SELECT c.conrelid::regclass AS table_name, c.conname, pg_get_constraintdef(c.oid) AS definition FROM pg_constraint c WHERE c.conrelid IN ('public.payments...`
- **E41** read_file `path=jobs/shipments.py, start=1, end=100`
- **E42** run_sql `query=SELECT COUNT(*) AS duplicate_order_ids FROM (SELECT order_id FROM public.orders GROUP BY order_id HAVING COUNT(*) > 1) x`
- **E43** run_sql `query=SELECT COUNT(*) AS duplicate_shipment_payment_ids FROM (SELECT payment_id FROM public.shipments GROUP BY payment_id HAVING COUNT(*) > 1) x`

`03:21:00` **Planner:** I’ll check the recovery total and whether the proposed backup table name is available.

- **E44** run_sql `query=SELECT COUNT(*) AS recoverable, SUM(s.insured_value) AS recovery_total FROM public.payments p JOIN public.orders o ON o.order_id=p.order_id JOIN public.sh...`
- **E45** run_sql `query=SELECT to_regclass('public.payments_null_amount_repair_backup') AS existing_backup`

`03:21:25` **Planner:** I’ll file a repair that backs up the affected rows and restores amounts only where the retained records agree.


`03:21:25` Completeness check, in code, attempt 1: **passed**

## The fix and its rollback, tried on a private copy

- Built a healthy copy from before the bad change
- Before the bad change: pipeline run 1 of 2 finished
- Before the bad change: pipeline run 2 of 2 finished
- Made the same bad change in the copy
- With the problem: pipeline run 1 of 2 finished
- With the problem: pipeline run 2 of 2 finished
- Applied the proposed fix in the copy
- Rolled the fix back in the copy and compared it with the state before
- With the fix: pipeline run 1 of 2 finished
- With the fix: pipeline run 2 of 2 finished
- Rolled the fix back again after the pipeline had used it

`03:21:56` Fix: **works**. Rollback: **restored**.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| public.payments.amount: empty values in new rows | 0% | 49% | 0% |

## Result

`03:21:56` real incident, confidence 74%. A direct database update set recent payment amounts to NULL, corrupting 4,949 existing payment records.
