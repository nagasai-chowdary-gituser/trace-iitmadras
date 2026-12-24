# Label printing stopped after repeated worker exits

Printing succeeded at 09:22 UTC and failed from 09:23 through the last logged batch at 09:39, with worker exit code 137. The available bundle does not establish why the worker exited or whether the queued inputs were valid.

| | |
|---|---|
| Incident | bundle-04 |
| Verdict | inconclusive |
| Domain | other |
| Severity | high |
| Confidence | 0% (low) |
| Evidence check | passed |

## Root cause

The worker exited with code 137 for queued batches, preventing printing; the underlying reason for the exits is unknown. [E2] [E4]

- Component: label-printer
- Triggering change: none identified
- Evidence:
  - **E2**: `label-printer.log:47: 2026-08-03T09:23:00Z INFO label-printer batch 523 queued`
  - **E2**: `label-printer.log:48: 2026-08-03T09:23:00Z ERROR label-printer batch 523 not printed: worker exited with code 137`
  - **E4**: `label-printer.log:80: 2026-08-03T09:39:00Z ERROR label-printer batch 539 not printed: worker exited with code 137`

## Causal chain

1. **label-printer**: Batch 523 was queued. [E2]
2. **label-printer**: The worker exited with code 137, and batch 523 was not printed. [E2]
3. **label-printer**: Failures continued through batch 539. [E4]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-08-03T09:22:00Z | Batch 522 printed, the last successful batch in the supplied logs. | context | E2 |
| 2026-08-03T09:23:00Z | Batch 523 was queued and failed when the worker exited with code 137. | effect | E2 |
| 2026-08-03T09:39:00Z | Batch 539 failed with the same exit code. | effect | E4 |

Last good: 2026-08-03T09:22:00Z [E2]. First bad: 2026-08-03T09:23:00Z [E2]

## Downstream impact

- **label-printer** (observed): Batches 523 through 539 were reported not printed; no later outcome is present in the supplied logs. [E4]

## Explanations considered

- **open**: The worker exhausted its memory limit and was killed. Exit code 137 is observed, but the bundle provides no OOM event or memory measurements. [E2] [E4]
- **open**: An external termination or infrastructure event killed the worker for another reason. The log reports the exit code but does not identify the source or reason for termination. [E2]
- **open**: A change in batch content triggered the worker exits. The logs identify queued batches but do not provide their contents or application diagnostics. [E2]

## Doubter

Not run.

## Replay proof

Outcome: **not run**.

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.06 of 0.25 | logs |
| The change fits the start of the incident | 0.00 of 0.15 | no triggering change was timed |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.00 of 0.15 | 0 rejected with evidence, 3 still open |
| Survived the doubter | 0.00 of 0.10 | not run |
| Replay proof | 0.00 of 0.20 | not run |
| Unavailable sources | -0.15 of 0.00 | job history, SQL, schema, code and config, change history, lineage |
| Inconclusive verdict | 0.00 of 0.00 | capped at 30% |

## Missing evidence

- Worker, host and orchestrator termination events and OOM diagnostics around 2026-08-03T09:23:00Z.
- Memory usage and configured resource limits at the failure boundary.
- Batch contents and upstream lineage to determine whether inputs were valid and what changed.
- Deployment, configuration, infrastructure and database change history around the failure.
- Logs after 2026-08-03T09:39:00Z and any downstream batch reconciliation.
- job history was not available
- SQL was not available
- schema was not available
- code and config was not available
- change history was not available
- lineage was not available

## Suggested fix (not applied)

Investigate termination and memory diagnostics and compare batch inputs and configuration across the failure boundary; after identifying the cause, restore printing and reconcile affected batches.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"order": "newest", "limit": 100}` | ok |
| E2 | search_logs | `{"since": "2026-08-03T09:17:00Z", "until": "2026-08-03T09:24:00Z", "order": "oldest", "limit": 30}` | ok |
| E3 | read_file | `{"path": "alert.txt"}` | ok |
| E4 | search_logs | `{"pattern": "OOM\|kill\|memory\|signal\|restart\|limit\|deploy\|error", "order": "oldest", "limit": 100}` | ok |

Model gpt-6.1-terra, 5 model calls, 4 tool calls, 0 by the doubter, 25,278 tokens, 28.4 s. The full record is in trace.jsonl.
