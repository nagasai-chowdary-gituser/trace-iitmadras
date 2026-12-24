# Approval package: sql-emptied-amounts

> **Status: waiting for a person. Nothing has been applied.** Review with care. Not all four checks passed, so confirm the open points before any fix.

| | |
|---|---|
| Incident | public-payments-20261224-113114 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 80% |
| Triggering change | `UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'` |
| Reasoning trace | [sql-emptied-amounts](../reasoning-traces/sql-emptied-amounts/reasoning.md) |
| SHA-256 of trace.jsonl | `94ac8c13c189368fbc022b700411ae4047af7fba5be1b162b7c544f22f08cdbc` |

## What happened

At 11:31:13 UTC, a direct database update set 4,932 existing payment amounts to NULL, including all 3,000 rows in the alert window. New payments have valid amounts, and all affected payments had already been shipped before the update.

**Root cause:** A direct database UPDATE set amounts to NULL for payments from the preceding day, corrupting existing payment records. [E7] [E9] [E11] [E28]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | no |
| Confidence is 75% or more | yes |

## Proposed fix

Have an authorized operator reconcile and restore the 4,932 payment amounts from verified authoritative records; the corresponding orders and shipment insured values provide matching candidates. Verify the restored alert window, then restrict or require approval for broad payment updates and consider enforcing non-null amounts where appropriate.

This fix was **not** tested in the sandbox (replay: not reproduced).

## Risks and impact to consider

- **shipments** (observed): All 4,932 affected payments had already been shipped before the update; their insured values match their orders. Subsequent shipment runs succeeded.
- **delivery_dashboard** (inferred): The dashboard reads shipment insured values rather than payment amounts, so this update is not expected to alter existing shipment totals; post-update dashboard runs succeeded.
- Strongest objection from the doubter: The audit establishes what was executed, not why. A deliberate, separately documented data-handling operation cannot be ruled out on the available evidence.

## Still unknown

- The reason the data engineer executed the update is not established.
- Dashboard totals were not independently reconciled against every source shipment.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
