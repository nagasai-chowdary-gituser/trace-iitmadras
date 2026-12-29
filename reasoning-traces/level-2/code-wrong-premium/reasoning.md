# Reasoning trace: code-wrong-premium

Made from `trace.jsonl`. Every evidence ID is there with its full content. These are the steps and statements the agent recorded, not the model's hidden internal reasoning.

[Report](diagnosis.md) | [Approval package](../../../approval-packages/level-2/code-wrong-premium/package.md) | [Raw trace](trace.jsonl) | [Usage](usage.json)

## Signal

`03:28:02` **public.shipments**: values in column premium are much larger than usual
> middle value of the last 30 rows is 2475.82

`03:28:06` **Investigator:** I’ll check the shipment data, recent jobs, and alert-related logs to establish whether the unusually large values are real.

- **E1** get_schema `name=public.shipments`
- **E2** get_job_history `since=2026-12-28T00:00:00Z, limit=40`
- **E3** search_logs `pattern=shipments|premium, since=2026-12-29T00:00:00Z, order=newest, limit=40`
- **E4** get_lineage `name=public.shipments`

`03:28:09` **Investigator:** The shipment job is completing, but the reported premium shift could still indicate bad data; I’ll file a preliminary assessment.


## Triage

`03:28:09` real incident, data quality or unexpected source data, severity high. The alert reports a roughly 80-fold increase in the recent shipment premium median, while the shipments and downstream dashboard jobs completed; the cause and actual impact remain to be verified.

`03:28:13` **Investigator:** I’ll test whether the shift originates in upstream payment data, shipment calculation or configuration, or an intended change in shipment mix.


## Hypotheses

- **open**: An upstream order or payment change inflated the inputs used to calculate shipment premiums.  *Test:* Compare recent payment and order values with previous runs, tracing matched shipment rows and examining upstream code and changes.
- **open**: The shipments job or its database configuration changed the premium calculation while its inputs stayed normal.  *Test:* Compare recent shipment premiums and matched inputs across runs; inspect the shipment code, configuration, database changes, and recent commits.
- **open**: A legitimate new shipment mix or documented pricing policy explains the larger premiums without a defect.  *Test:* Check recent region, insured value, and shipment distributions against earlier rows and inspect policy documentation or change descriptions.

## Evidence


`03:28:17` **Investigator:** I’ll inspect the calculation, recent changes, and the payment and order schemas alongside the shipment data.

- **E5** list_changes `since=2026-12-29T03:20:00Z, limit=40`
- **E6** list_files `everything`
- **E7** get_schema `everything`
- **E8** search_code `pattern=premium|insured_value`
- **E9** run_sql `query=SELECT shipped_at, count(*) AS n, min(premium) AS min_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, max(premium) AS max...`

`03:28:25` **Investigator:** The first bad batch has normal insured values but premiums about 100 times the prior rate; I’ll verify the exact change and trace its inputs.

- **E10** show_change `change=ef89781`
- **E11** read_file `path=jobs/shipments.py`
- **E12** read_file `path=config/platform.yaml`
- **E13** read_file `path=jobs/delivery_dashboard.py`
- **E14** read_file `path=jobs/payments.py`
- **E15** list_changes `limit=40`
- **E16** run_sql `query=SELECT s.shipped_at, count(*) AS n, count(*) FILTER (WHERE s.insured_value = p.amount) AS insured_matches_payment, count(*) FILTER (WHERE s.region = p.reg...`
- **E17** get_lineage `name=shipments`

`03:28:33` **Investigator:** The changed formula matches every bad row, while payment amounts remain comparable; I’ll check the documented rate, alert calculation, and downstream effects.

- **E18** read_file `path=docs/runbook.md`
- **E19** show_change `change=ef87ecb`
- **E20** show_change `change=27fd324`
- **E21** show_change `change=315c0c7`
- **E22** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY insured_value) A...`
- **E23** run_sql `query=SELECT d.snapshot_at, count(*) AS regions, sum(d.parcels) AS parcels, sum(d.insured_total) AS insured_total FROM public.delivery_dashboard d WHERE d.snaps...`
- **E24** run_sql `query=SELECT count(*) AS affected_rows, min(shipped_at) AS first_affected, max(shipped_at) AS last_affected, sum(premium) AS recorded_premium, sum(round(insured...`
- **E25** get_lineage `name=delivery_dashboard`

`03:28:43` **Investigator:** The downstream dashboard uses insured value rather than premium. I’ll resolve the alert-time cutoff and verify which consumers actually see the bad field.

- **E26** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY insured_value) A...`
- **E27** run_sql `query=SELECT shipment_id, payment_id, shipped_at, insured_value, premium FROM public.shipments WHERE shipped_at >= '2026-12-29T03:27:45Z' AND shipped_at < '2026...`
- **E28** search_code `pattern=premium`
- **E29** run_sql `query=SELECT count(*) AS n, count(*) FILTER (WHERE premium = round(insured_value * 1.2,2)) AS bad_rate_rows, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium...`
- **E30** run_sql `query=SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 10`
- **E31** read_file `path=jobs/orders.py, start=1, end=60`

`03:28:49` **Investigator:** The alert median is reproduced exactly after rounding, and all 30 sampled rows use the inflated rate; I’ll record the findings and diagnosis.


## Hypotheses

- **rejected**: An upstream order or payment change inflated the inputs used to calculate shipment premiums.  *Test:* Compare payment amounts, insured values and calculated premiums across the last good and first bad runs.
- **supported**: The shipments job changed the premium calculation while its inputs stayed normal.  *Test:* Compare the deployed diff and configured rate with per-run payment and premium data.
- **rejected**: A legitimate new shipment mix or documented pricing policy explains the larger premiums without a defect.  *Test:* Compare premium-to-insured-value ratios and inspect rate configuration and available documentation.

## Evidence


## Evidence check, in code

`03:29:09` Attempt 1: **passed**

## Diagnosis proposed

`03:29:09` Commit ef89781 multiplied the configured fractional premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2% of payment value. [E10] [E12] [E11] [E16] [E21]

## Doubter tries to disprove it


`03:29:13` **Doubter:** I’ll test whether the rate change reflects an intended pricing policy and whether another change could explain the timing.

- **E32** search_code `pattern=(?i)premium|insurance|pricing|rate`
- **E33** list_changes `since=2026-12-29T03:20:00Z, limit=50`
- **E34** get_job_history `job=shipments, since=2026-12-29T03:25:00Z, until=2026-12-29T03:29:00Z, limit=30`

`03:29:19` **Doubter:** I’ll check for a scheduled pricing exception or configuration override, then independently compare premium ratios across the change.

- **E35** read_file `path=config/calendar.yaml`
- **E36** read_file `path=jobs/common.py`
- **E37** run_sql `query=SELECT shipped_at, count(*) AS n, count(*) FILTER (WHERE premium = round(insured_value * 0.012, 2)) AS at_configured_rate, count(*) FILTER (WHERE premium ...`

`03:29:28` **Doubter:** I’ll file the review: the version transition and independently checked ratios support the diagnosis, though the intended pricing policy remains unconfirmed.


`03:29:28` Result: **survived**. The independently checked premium ratios switch uniformly from the configured 1.2% formula to the 120% formula exactly when the new code version first runs. The code change supplies the matching factor of 100, and the available evidence does not show a better explanation.

- Mechanism and rival input changes: The configuration loader reads platform.yaml directly; the shipment code multiplies its fractional rate by 100. Independent batch checks show the premium-to-insured-value formula changed, so a change in payment size alone cannot explain the result.
- Timing and competing changes: The last healthy batch ran the previous code version; the first bad batch ran ef89781. No other code or database change appears in the relevant change history.
- Legitimate pricing exception: The available calendar and runbook do not document an applicable premium exception; however, they do not independently establish the intended pricing policy.
- Strongest objection: The commit message says to treat the rate as a percentage, but independent confirmation of the intended pricing policy is unavailable; an undocumented policy change cannot be completely excluded.

## Replay in the sandbox

`03:29:28` With and without `ef89781`
- With the change: built an empty database
- With the change: pipeline run 1 of 2 finished
- With the change: pipeline run 2 of 2 finished
- Without the change: undid commit ef89781 in the copy
- Without the change: built an empty database
- Without the change: pipeline run 1 of 2 finished
- Without the change: pipeline run 2 of 2 finished

Outcome: **confirmed**

## Preparing the repair


`03:29:51` **Planner:** I’ll check the current job, table structure, and downstream dependencies before proposing the repair.

- **E39** get_schema `name=shipments`
- **E40** get_job_history `job=shipments, limit=5`

`03:29:57` **Planner:** I’ll check the affected rows and rounding behavior so the backfill matches the job’s calculation.

- **E41** run_sql `query=SELECT count(*) AS total, count(*) FILTER (WHERE premium = round(insured_value * 1.2, 2) AND premium <> round(insured_value * 0.012, 2)) AS inflated, min(...`
- **E42** read_file `path=db/migrations/001_schema.sql`
- **E43** search_code `pattern=shipments|pytest|schedule`

`03:30:36` **Planner:** I’ll file the code fix and a guarded, reversible backfill, including a check for external impact.


`03:30:36` Completeness check, in code, attempt 1: **passed**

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

`03:31:10` Fix: **works**. Rollback: **restored**.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| public.shipments.premium: middle value of new rows | 29.875 | 3184.76 | 32.92 |

## Result

`03:31:10` real incident, confidence 94%. Commit ef89781 multiplied the configured fractional premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2% of payment value.
