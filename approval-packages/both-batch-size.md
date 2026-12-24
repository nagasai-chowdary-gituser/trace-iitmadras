# Approval package: both-batch-size

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | payments-20261223-171351 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `15d71d2` |
| Reasoning trace | [both-batch-size](../reasoning-traces/both-batch-size/reasoning.md) |
| SHA-256 of trace.jsonl | `0bd3164929217d3b0d45c12791d3bc52b5fda01c5f557ac4de2ef9754b3fc075` |

## What happened

Commit 15d71d2 raised the payment batch size from 20 to 60; the first subsequent run sent 45 charges against the provider's 25-item limit and failed. Unpaid orders are accumulating, while an earlier, separate schema mismatch has already produced null payment amounts and shipment failures.

**Root cause:** Commit 15d71d2 increased payments batch_size from 20 to 60, causing requests to exceed the provider's 25-item burst limit. [E9] [E14] [E2]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Restore a batch size no greater than the provider limit, such as 20, and enforce the limit in validation. Before replaying the backlog, fix the separate total_amount mapping, reconcile existing null-amount payments and provider transactions to avoid duplicate charges, then verify payment and shipment recovery.

The sandbox ran a private copy with and without `15d71d2`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.payments** (observed): No payment rows were produced by the first failed run; a later query found 236 unpaid orders with populated source amounts.
- **shipments** (inferred): New unpaid orders cannot reach shipment processing until payments are captured; shipment runs were already failing independently because existing captured payments have null amounts.
- **delivery_dashboard** (inferred): New unpaid orders cannot contribute to shipment-based dashboard snapshots until they are paid and shipped; the dashboard was already affected by the earlier shipment failure.
- Strongest objection from the doubter: The provider's historical burst limit and transaction records are unavailable; a coincident provider policy change or external charge effects cannot be independently excluded, and the earlier amount-mapping fault remains a serious separate issue.

## Still unknown

- The provider's historical burst-limit policy and transaction records were not available; prior limit changes and external charge side effects cannot be independently verified.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
