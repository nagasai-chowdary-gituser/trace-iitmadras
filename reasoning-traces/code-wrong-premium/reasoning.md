# Reasoning trace: code-wrong-premium

Made from `trace.jsonl`. Every evidence ID is there with its full content. These are the steps and statements the agent recorded, not the model's hidden internal reasoning.

[Report](diagnosis.md) | [Approval package](../../approval-packages/code-wrong-premium.md) | [Raw trace](trace.jsonl) | [Usage](usage.json)

## Signal

`11:37:50` **public.shipments**: values in column premium are much larger than usual
> middle value of the last 30 rows is 2948.8

`11:37:53` **Investigator:** I’ll check the recent shipment data and job activity to establish whether the alert reflects a real change.

- **E1** get_schema `name=public.shipments`
- **E2** get_job_history `since=2026-12-24T00:00:00Z, limit=30`
- **E3** search_logs `pattern=public.shipments|premium, since=2026-12-24T00:00:00Z, order=newest, limit=40`
- **E4** get_lineage `name=public.shipments`

`11:37:57` **Investigator:** The shipment job is succeeding, but the alert reports a large value shift; I’ll file a preliminary assessment and test both upstream data and shipment-calculation explanations.


## Triage

`11:37:57` real incident, data quality or unexpected source data, severity medium. The alert reports a roughly 94-fold increase in recent premiums while the shipments job continues to succeed; whether the values are erroneous and where they originated remain to be checked.

## Hypotheses

- **open**: A shipments transformation or configuration change incorrectly inflated premiums despite normal inputs.  *Test:* Compare shipment code and settings between the last normal and first abnormal runs, and compare each premium with its input payment and intended formula.
- **open**: Upstream payment or order values changed, causing legitimately larger or incorrectly propagated shipment premiums.  *Test:* Trace anomalous shipment records through payments and orders, compare with prior runs and source contracts.
- **open**: The high premiums are expected for a documented special cohort or the alert baseline is inappropriate.  *Test:* Check recent records, relevant business rules and alert configuration for an intended exceptional cohort.

## Evidence


`11:38:05` **Investigator:** I’ll compare recent changes and shipment records with their upstream inputs, and look for any documented exceptional pricing.

- **E5** list_changes `since=2026-12-24T11:30:00Z, limit=40`
- **E6** list_files `everything`
- **E7** get_schema `everything`
- **E8** search_logs `pattern=., service=shipments, since=2026-12-24T11:34:00Z, order=newest, limit=50`
- **E9** run_sql `query=SELECT date_trunc('minute', shipped_at) AS minute, count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_cont(...`
- **E10** get_lineage `name=shipments`

`11:38:13` **Investigator:** A shipment-code change preceded the value jump. I’ll inspect its exact formula and compare the last two runs’ inputs and outputs.

- **E11** show_change `change=622f81e`
- **E12** list_changes `limit=50`
- **E13** read_file `path=jobs/shipments.py`
- **E14** read_file `path=config/platform.yaml`
- **E15** read_file `path=docs/runbook.md`
- **E16** read_file `path=config/calendar.yaml`
- **E17** run_sql `query=SELECT s.shipped_at, count(*) AS shipments, percentile_cont(0.5) WITHIN GROUP (ORDER BY s.premium) AS median_premium, percentile_cont(0.5) WITHIN GROUP (O...`
- **E18** read_file `path=jobs/delivery_dashboard.py`
- **E19** read_file `path=jobs/payments.py`

`11:38:24` **Investigator:** The new multiplier matches the 100-fold jump, while payment amounts stayed comparable. I’ll verify the alert’s exact cohort and whether the dashboard actually uses premium.

- **E20** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, min(shipped_at) AS first_shipped, max(shipped_at) AS last_sh...`
- **E21** run_sql `query=SELECT s.shipped_at, count(*) AS shipments, count(*) FILTER (WHERE p.amount = s.insured_value) AS payment_matches, count(*) FILTER (WHERE s.premium = roun...`
- **E22** run_sql `query=SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard WHERE snapshot_at >= ...`
- **E23** show_change `change=ec993a0`
- **E24** show_change `change=8848f9a`
- **E25** search_logs `pattern=., service=payments, since=2026-12-24T11:37:25Z, until=2026-12-24T11:37:50Z, order=oldest, limit=20`
- **E26** get_lineage `name=delivery_dashboard`

`11:38:32` **Investigator:** The stored timestamps include finer precision than the display, so I’ll use a one-second window to reproduce the alert cohort accurately.

- **E27** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, min(shipped_at) AS first_shipped, max(shipped_at) AS last_sh...`
- **E28** run_sql `query=SELECT date_trunc('second',s.shipped_at) AS shipped_second, count(*) AS shipments, count(*) FILTER (WHERE p.amount = s.insured_value) AS payment_matches, ...`
- **E29** run_sql `query=SELECT date_trunc('second',snapshot_at) AS snapshot_second, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public....`
- **E30** get_job_history `job=shipments, since=2026-12-24T11:37:25Z, until=2026-12-24T11:37:50Z, limit=10`

`11:38:44` **Investigator:** The first affected run wrote 34 inflated premiums from normal payment amounts. I’ll check the watcher’s “middle value” convention before filing the diagnosis.

- **E31** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_disc(0.5) WITHIN GROUP (ORDER BY premium) AS lowe...`
- **E32** run_sql `query=SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_disc(0.5) WITHIN GROUP (ORDER BY premium) AS lowe...`
- **E33** search_code `pattern=watcher|value_size|premium_rate|premium`

`11:38:48` **Investigator:** The exact alert median depends on an unavailable row-ordering convention, but both tested cohorts show inflated values. I’ll record the supported explanation and the remaining gap.


## Hypotheses

- **supported**: A shipments transformation or configuration change incorrectly inflated premiums despite normal inputs.  *Test:* Compare the change and configured rate with run-level payment and premium values.
- **rejected**: Upstream payment or order values changed, causing legitimately larger or incorrectly propagated shipment premiums.  *Test:* Compare payment values and payment-to-insured-value matches across the last good and first bad shipment runs.
- **rejected**: The high premiums are expected for a documented special cohort or the alert baseline is inappropriate.  *Test:* Check configured premium rate, calendar, and per-row premium formulas for the first bad run.

## Evidence


`11:39:09` **Investigator:** I’ll file the diagnosis with the code change, the good-to-bad run comparison, and the dashboard’s verified scope.


## Evidence check, in code

`11:39:09` Attempt 1: **passed**

## Diagnosis proposed

`11:39:09` Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%. [E11] [E14] [E13] [E28]

## Doubter tries to disprove it


`11:39:12` **Doubter:** I’ll test whether the rate change was intentional or accompanied by a configuration change, and whether the run timing supports the diagnosis.

- **E34** list_changes `since=2026-12-24T11:00:00Z, limit=50`
- **E35** search_code `pattern=premium|insurance|rate|percentage`
- **E36** get_job_history `job=shipments, since=2026-12-24T11:36:00Z, until=2026-12-24T11:39:00Z, limit=30`
- **E37** list_files `folder=docs`

`11:39:18` **Doubter:** I’ll check for earlier inflated premiums or post-change exceptions, and look for any documented business reason for the higher rate.

- **E38** run_sql `query=SELECT CASE WHEN shipped_at < '2026-12-24 11:37:40+00' THEN 'before change' ELSE 'after change' END AS period, count(*) AS n, count(*) FILTER (WHERE abs(p...`
- **E39** list_changes `path=config/platform.yaml, limit=20`

`11:39:23` **Doubter:** I’ll check the original rate configuration and dashboard query for a competing explanation or overlooked premium dependence.


`11:39:32` **Doubter:** The timing and formula checks support the diagnosis; I’ll file the remaining uncertainty about intended pricing and the watcher’s exact sample.


`11:39:32` Result: **survived**. The code change, deployment timing, stable configured rate and complete before/after formula shift strongly support the diagnosed 100-fold premium calculation defect; the remaining policy and sampling uncertainties do not contradict it.

- Timing and deployment: The last pre-change run used ec993a0; the first affected run used 622f81e, seven seconds after the commit.
- Alternative inputs or earlier failures: An independent all-row check found all 4,904 pre-change premiums matched 1.2% of insured value and all 223 post-change premiums matched 120%, within half a cent. This ratio shift cannot be explained by payment-size changes alone.
- Configuration and intended behavior: The configured rate was already 0.012 in the original configuration, and the change history shows no subsequent configuration commit. The runbook contains no pricing-policy justification for the increase.
- Dashboard impact: The dashboard query aggregates parcel count and insured value, not premiums.
- Strongest objection: The commit message suggests a deliberate change to percentage handling, but no independent business pricing policy was found to confirm the intended rate. The watcher's exact last-30 selection also remains unreconciled with the separately calculated median.

## Replay in the sandbox

`11:39:32` With and without `622f81e`
- With the change: built an empty database
- With the change: pipeline run 1 of 2 finished
- With the change: pipeline run 2 of 2 finished
- Without the change: undid commit 622f81e in the copy
- Without the change: built an empty database
- Without the change: pipeline run 1 of 2 finished
- Without the change: pipeline run 2 of 2 finished

Outcome: **confirmed**

## Result

`11:39:48` real incident, confidence 94%. Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%.
