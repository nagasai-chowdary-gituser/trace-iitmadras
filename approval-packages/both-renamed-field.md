# Approval package: both-renamed-field

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | public-payments-20261223-171251 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `eed1541` |
| Reasoning trace | [both-renamed-field](../reasoning-traces/both-renamed-field/reasoning.md) |
| SHA-256 of trace.jsonl | `2b28fe63d9b233dac06328706b0e67c5dbe334658cd2f3141ebd00be041c5a69` |

## What happened

An orders schema migration renamed amount to total_amount without updating the payments reader, which silently wrote null amounts for valid orders. The first 20 bad payments produced the 67% alert, and shipment processing subsequently failed on missing declared values.

**Root cause:** Commit eed1541 renamed the orders amount column without updating payments, whose old-key lookup silently converts valid order values to null. [E11] [E14] [E18]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Pause further affected payment processing, then update payments to use the renamed field or coordinate a compatible rollback; add non-null validation and schema-contract tests. Reconcile provider charges before repairing affected payment amounts from orders and safely retrying shipment processing.

The sandbox ran a private copy with and without `eed1541`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **shipments** (observed): Shipment runs failed; a read-only query found 119 unshipped payments, all with missing amounts.
- **delivery_dashboard** (inferred): The dashboard continues publishing historical shipment snapshots, but cannot include shipments blocked by this incident.
- **payment_provider_api** (inferred): The payments job sends null amounts to the provider; actual provider-side charge and settlement effects have not been verified.
- Strongest objection from the doubter: The data and code support the local null-writing mechanism, but they do not establish actual provider-side charges or settlement. A later configuration change also caused a separate provider rate-limit failure that the diagnosis does not discuss.

## Still unknown

- Provider-side charge records and settlement outcomes for affected orders have not been checked.
- The exact time of the 119-payment backlog query was not included in its result.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
