# Loader lost BigQuery write access after project IAM change

The hourly meter loader stopped writing after its service account's project-level BigQuery Data Editor role was removed. Three consecutive runs failed with write permission denials, and the target freshness monitor fired.

| | |
|---|---|
| Incident | bundle-01 |
| Verdict | real incident |
| Domain | authentication permissions connectivity |
| Severity | high |
| Confidence | 54% (medium) |
| Evidence check | passed |

## Root cause

A project IAM policy change removed the loader service account's BigQuery Data Editor role, causing its writes to be denied. [E4] [E5] [E7]

- Component: meter-readings-load
- Triggering change: SetIamPolicy
- Evidence:
  - **E4**: `protoPayload.serviceData.policyDelta.bindingDeltas[1].action=REMOVE | protoPayload.serviceData.policyDelta.bindingDeltas[1].role=roles/bigquery.dataEditor | protoPayload.serviceData.policyDelta.bindingDeltas[1].member=serviceAccount:[EMAIL_4]`
  - **E5**: `job.yaml:4: service_account: [EMAIL_4]`
  - **E7**: `protoPayload.authenticationInfo.principalEmail=[EMAIL_4] protoPayload.status.code=7 protoPayload.status.message=Access Denied: Table acme-analytics:energy_raw.meter_readings: Permission bigquery.tables.updateData denied on table (or it may not exist).`

## Causal chain

1. **meter-readings-load**: The project IAM policy removed the loader service account's BigQuery Data Editor role. [E4] [E5]
2. **meter-readings-load**: The loader found landing objects but BigQuery denied its target write permission. [E7] [E5]
3. **energy_raw.meter_readings**: Three consecutive hourly runs failed without loading rows, and the target freshness monitor fired. [E10] [E8]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-11-17T03:14:00Z | Loader image and memory update; later runs succeeded. | context | E4 |
| 2026-11-17T05:03:00Z | Landing bucket lifecycle rule updated; the 06:00 loader run subsequently succeeded. | context | E4 |
| 2026-11-17T06:00:41Z | Last successful load completed with 121,655 rows. | context | E7 |
| 2026-11-17T06:37:00Z | SetIamPolicy removed the loader service account's project-level BigQuery Data Editor role. | cause | E4 |
| 2026-11-17T06:52:00Z | An independent tariff-sync job image update occurred. | context | E4 |
| 2026-11-17T07:01:35Z | First observed BigQuery write denial for the loader service account. | effect | E7 |
| 2026-11-17T07:01:36Z | First failed hourly load completed with zero rows. | effect | E1 |
| 2026-11-17T09:01:36Z | Third consecutive hourly load failed with zero rows. | effect | E1 |
| 2026-11-17T09:05:00Z | Freshness alert fired on the target table. | effect | E8 |

Last good: 2026-11-17T06:00:41Z [E7]. First bad: 2026-11-17T07:01:35Z [E7]

## Downstream impact

- **energy_raw.meter_readings** (observed): Freshness monitor reported the table had not been updated for over two hours after three zero-row failed loads. [E8] [E10]

## Explanations considered

- **confirmed**: Project IAM removal revoked the loader's BigQuery write access. The audit shows removal of the editor role from the configured service account between the last successful run and the first denial; the denial names that same principal and target write permission. [E4] [E5] [E7]
- **rejected**: A recent loader configuration or identity change caused the failures. The recorded loader update preceded multiple successful runs, and the failed request uses the service account specified in the job configuration; no later loader update appears in the supplied audit. [E4] [E5] [E7] [E10]
- **rejected**: A landing bucket lifecycle change caused the failed loads. The load succeeded after the lifecycle change, and failed runs still discovered 48 objects with zero deletions reported; the failures explicitly report BigQuery authorization denial. [E4] [E7] [E9]
- **open**: The target table was deleted or unavailable instead of an IAM failure. The denial message also allows for a nonexistent table; the supplied bundle has no independent table metadata or table deletion audit beyond the recorded activity. [E4] [E7]
- **rejected**: The tariff-sync deployment caused the meter load failures. The change names a different job and image, while the meter loader reports a direct BigQuery write authorization denial. [E4] [E7]

## Doubter

Outcome: **survived**. No evidence contradicts the proposed cause or establishes a better explanation. The removal of the configured service account's Data Editor role falls between the last success and first failure, and subsequent failures consistently name its target write permission. [E12] [E5] [E15] [E17] [E16]

- Tested: Timing and competing loader deployment Result: Six meter runs succeeded through 06:00, including runs after the 03:14 deployment; the next three failed after the 06:37 IAM change.
- Tested: Write-denial mechanism and rival input or tariff causes Result: All three failed hours report the same target write denial; lifecycle checks report zero deletions, and tariff-sync succeeded after its own deployment.
- Tested: Target existence and effective permissions Result: The supplied files contain no independent table metadata or effective IAM snapshot, and lineage is unavailable. The error also allows a missing table.
- Strongest remaining objection: The denial does not distinguish a missing target table from a permission denial, and the files do not establish effective IAM before and after the removal. A coincident table deletion or another access change cannot be ruled out, though no such event appears in the supplied activity records.

## Replay proof

Outcome: **skipped: only files were given, so there is nothing to run**.

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.10 of 0.15 | 3 rejected with evidence, 1 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | skipped: only files were given, so there is nothing to run |
| Unavailable sources | -0.06 of 0.00 | schema, lineage |

## Missing evidence

- Independent target-table existence and effective IAM policy snapshots are not included; the denial also says the table may not exist.
- Landing object contents and freshness are unavailable; object counts alone do not prove input data quality.
- No lineage graph or downstream consumer observations are included in the bundle.
- The bundle contains no post-alert recovery or later run observations.
- schema was not available
- lineage was not available

## Suggested fix (not applied)

Verify the target exists and restore the loader's required BigQuery write permission with an appropriately scoped grant; validate a new run and carefully replay missed input without duplicate appends.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"limit": 30}` | ok |
| E2 | search_logs | `{"order": "newest", "limit": 50}` | ok |
| E3 | list_files | `{}` | ok |
| E4 | list_changes | `{"limit": 50}` | ok |
| E5 | read_file | `{"path": "job.yaml"}` | ok |
| E6 | read_file | `{"path": "activity.jsonl"}` | ok |
| E7 | search_logs | `{"pattern": "2026-11-17T0[567]", "order": "oldest", "limit": 50}` | ok |
| E8 | read_file | `{"path": "alert.json"}` | ok |
| E9 | search_logs | `{"pattern": "2026-11-17T0[89].*(found 48 objects\|lifecycle check\|Access Denied)", "order": "oldest", "limit": 20}` | ok |
| E10 | run_sql | `{"query": "SELECT job_name, started_at, finished_at, status, rows_loaded FROM scheduler_runs WHERE job_name = 'meter-readings-load' AND started_at >= '2026-11-1...` | ok |
| E11 | search_code | `{"pattern": "meter_readings\|meter-readings-load\|dataEditor"}` | ok |
| E12 | search_logs | `{"pattern": "(?i)delete\|not found\|iam\|access denied\|permission\|meter_readings", "order": "oldest", "limit": 100}` | ok |
| E13 | get_schema | `{}` | ok |
| E14 | search_code | `{"pattern": "(?i)meter_readings\|iam\|grant\|delete\|permission\|bigquery"}` | ok |
| E15 | get_job_history | `{"limit": 50}` | ok |
| E16 | get_lineage | `{"name": "energy_raw.meter_readings"}` | failed |
| E17 | run_sql | `{"query": "SELECT job_name, status, COUNT(*) AS runs, MIN(started_at) AS first_run, MAX(started_at) AS last_run, SUM(rows_loaded) AS total_rows FROM scheduler_r...` | ok |

Model gpt-6.1-terra, 10 model calls, 11 tool calls, 6 by the doubter, 82,568 tokens, 74.8 s. The full record is in trace.jsonl.
