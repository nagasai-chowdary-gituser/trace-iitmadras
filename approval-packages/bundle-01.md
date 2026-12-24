# Approval package: bundle-01

> **Status: waiting for a person. Nothing has been applied.** Review with care. Not all four checks passed, so confirm the open points before any fix.

| | |
|---|---|
| Incident | bundle-01 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 54% |
| Triggering change | `SetIamPolicy` |
| Reasoning trace | [bundle-01](../reasoning-traces/bundle-01/reasoning.md) |
| SHA-256 of trace.jsonl | `dc94dd8d6b3d818c07ace49dcdf15b115a4d730190d8d50887eafe9a4c9d3780` |

## What happened

The hourly meter loader stopped writing after its service account's project-level BigQuery Data Editor role was removed. Three consecutive runs failed with write permission denials, and the target freshness monitor fired.

**Root cause:** A project IAM policy change removed the loader service account's BigQuery Data Editor role, causing its writes to be denied. [E4] [E5] [E7]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | no |
| Confidence is 75% or more | no |

## Proposed fix

Verify the target exists and restore the loader's required BigQuery write permission with an appropriately scoped grant; validate a new run and carefully replay missed input without duplicate appends.

This fix was **not** tested in the sandbox (replay: skipped: only files were given, so there is nothing to run).

## Risks and impact to consider

- **energy_raw.meter_readings** (observed): Freshness monitor reported the table had not been updated for over two hours after three zero-row failed loads.
- Strongest objection from the doubter: The denial does not distinguish a missing target table from a permission denial, and the files do not establish effective IAM before and after the removal. A coincident table deletion or another access change cannot be ruled out, though no such event appears in the supplied activity records.

## Still unknown

- Independent target-table existence and effective IAM policy snapshots are not included; the denial also says the table may not exist.
- Landing object contents and freshness are unavailable; object counts alone do not prove input data quality.
- No lineage graph or downstream consumer observations are included in the bundle.
- The bundle contains no post-alert recovery or later run observations.
- schema was not available
- lineage was not available

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
