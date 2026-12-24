# Approval package: sql-renamed-column

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | payments-20261224-112802 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 85% |
| Triggering change | `ALTER TABLE payments RENAME COLUMN amount TO paid_amount` |
| Reasoning trace | [sql-renamed-column](../reasoning-traces/sql-renamed-column/reasoning.md) |
| SHA-256 of trace.jsonl | `9b85c4cfc75b81801b44c18edd33bc436359f8d035e4b8126c3c81dca2929b8b` |

## What happened

A live rename of payments.amount to paid_amount left both the payments insert and shipments query referencing a nonexistent column. Payments run 502 recorded 20 of 34 orders before failing; the remaining provider charges must be reconciled before retrying.

**Root cause:** A live rename of payments.amount to paid_amount occurred while payments still inserted into amount, causing the next batch insert to fail. [E4] [E5] [E6] [E18]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Coordinate an immediate pause of payment retries, reconcile the 14 unrecorded orders with the provider, and prevent duplicate charging. Restore compatibility with the old column or deploy a coordinated migration updating both payments and shipments, then verify recovery before resuming.

The sandbox ran a private copy with and without `ALTER TABLE payments RENAME COLUMN amount TO paid_amount`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.payments** (observed): Of the 34 orders from run 501, 20 have recorded payments and 14 do not; the recorded amounts and currencies match their orders.
- **shipments** (observed): Run 503 failed independently on the renamed column, producing no shipments in that run.
- **payment_provider_api** (inferred): The unrecorded batch may already have been charged: the job calls the provider before the failing insert. Retrying without reconciliation risks duplicate charges.
- **delivery_dashboard** (inferred): Continued shipment failures could make dashboard results incomplete or stale.
- Strongest objection from the doubter: The diagnosis focuses reconciliation on the initial 14 unrecorded orders, but subsequent failed retries and newly unrecorded orders broaden the potential exposure. This does not contradict the rename as the root cause.

## Still unknown

- Provider-side outcomes and idempotency guarantees for the 14 orders without recorded payments have not been verified.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
