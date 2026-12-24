# Approval package: bundle-03

> **Status: waiting for a person. Nothing has been applied.** Review with care. Not all four checks passed, so confirm the open points before any fix.

| | |
|---|---|
| Incident | bundle-03 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 43% |
| Triggering change | `5be1f0c9a7` |
| Reasoning trace | [bundle-03](../reasoning-traces/bundle-03/reasoning.md) |
| SHA-256 of trace.jsonl | `c75dbb492ec318c6159563569b36f2aa9d6edeb7abf81a8b01da6a2adb506e7b` |

## What happened

A SQL change joined order-level fees to individual parcels, counting each qualifying order fee once per parcel. The last three available revenue rows exceed their order-fee totals by 6,545, 3,617 and 3,748 respectively; the bundle does not include the finance ledger or downstream lineage.

**Root cause:** Commit 5be1f0c9a7 joined orders to qualifying parcels before summing order fees, multiplying fees for orders with multiple qualifying parcels. [E10] [E13] [E9]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | no |
| Confidence is 75% or more | no |

## Proposed fix

Change the parcel condition to an EXISTS filter or join to distinct qualifying order references so each qualifying order fee is summed once. Validate against order-level totals and finance definitions, then recompute affected dates after review.

This fix was **not** tested in the sandbox (replay: skipped: only files were given, so there is nothing to run).

## Risks and impact to consider

- **daily_revenue** (observed): The September 19, 20 and 21 rows exceed the corresponding order-fee totals by 6,545, 3,617 and 3,748; later downstream consumers are not documented in the bundle.
- Strongest objection from the doubter: The finance ledger and reconciliation rules are unavailable, and the snapshot does not explicitly map image contents or run timestamps to output dates; exact ledger impact and deployment attribution cannot be independently established.

## Still unknown

- The finance ledger and its reconciliation definitions are not included, so the exact ledger discrepancy cannot be independently verified.
- The snapshot does not explicitly map run timestamps to output days; last-good and first-bad runs assume the daily job processes the preceding day.
- Lineage and downstream consumer data are unavailable, so downstream impact beyond the stored dataset cannot be verified.
- The bundle ends with September runs and does not establish the live state at the supplied December current time.
- logs was not available
- schema was not available
- lineage was not available

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
