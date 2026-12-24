# Approval package: fault-renamed-field

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | public-payments-20261223-170051 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `e236d36` |
| Reasoning trace | [fault-renamed-field](../reasoning-traces/fault-renamed-field/reasoning.md) |
| SHA-256 of trace.jsonl | `a42f29d0570864ac719e798d81aff1febaa88c3245aadf0abe38bb995a7288f5` |

## What happened

An orders schema migration renamed amount to total_amount without updating the payments consumer, which silently maps the missing old field to null. The affected payments were marked captured locally, while the next shipment run failed because declared values were missing.

**Root cause:** Commit e236d36 renamed orders.amount to total_amount, but payments still reads amount and writes null when the old key is absent. [E10] [E19] [E13] [E18]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Coordinate a compatible orders/payments schema change: map total_amount explicitly, reject missing amounts before provider calls and inserts, and add cross-job schema-contract tests. Reconcile provider charge records and repair affected payments and shipments only after verifying actual charge outcomes.

The sandbox ran a private copy with and without `e236d36`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **shipments** (observed): The next run failed for all 42 affected parcels and produced no shipments.
- **delivery_dashboard** (inferred): The published rolling shipment snapshot omits the affected undelivered parcels; its run itself succeeded.
- **payment_provider_api** (inferred): The affected payment requests are constructed with null amounts; actual provider-side charge outcomes are not established.
- Strongest objection from the doubter: The alert's exact subsecond sample time is not established, and local captured status does not prove provider-side charges; neither uncertainty contradicts the schema-mapping cause of the stored nulls.

## Still unknown

- Provider-side charge records are needed to establish whether any money was actually captured and to guide safe reconciliation.
- The watcher's precise subsecond evaluation time is not available: a query through exactly 17:00:51Z finds 20 nulls among 30 rows, while the sample through 17:00:52Z finds 30; payment timestamps are displayed at second precision (E23, E28).

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
