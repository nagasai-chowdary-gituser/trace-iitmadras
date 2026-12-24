# Approval package: fault-batch-size

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | payments-20261223-170406 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `f9f43f7` |
| Reasoning trace | [fault-batch-size](../reasoning-traces/fault-batch-size/reasoning.md) |
| SHA-256 of trace.jsonl | `bbc615920c748176b329644d8016f932535f92abfb68edee406658a2959f0163` |

## What happened

The payments job sent 34 charges in one request and failed when the provider enforced its 25-item burst limit. A configuration commit raised the batch size from 20 to 60 immediately after the last successful run, leaving 34 orders unpaid and no new shipments in that cycle.

**Root cause:** Commit f9f43f7 raised the payments batch size from 20 to 60, causing a 34-item request that exceeded the provider's 25-item limit. [E9] [E11] [E1]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Restore a payment batch size no greater than the provider's 25-item limit, such as the prior value of 20, and add validation against that limit. Reconcile provider-side charge state and idempotency before retrying unpaid orders, then verify payment and shipment recovery.

The sandbox ran a private copy with and without `f9f43f7`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.payments** (observed): The 34 orders from run 497 have no recorded payment.
- **shipments** (observed): The next shipment run succeeded but dispatched zero parcels.
- **delivery_dashboard** (inferred): The dashboard snapshot omits shipments not yet created for these orders; the dashboard job itself succeeded.
- Strongest objection from the doubter: There is no independent historical record of the provider's burst limit, so a simultaneous provider-side limit change cannot be excluded; the failed run also did not log its loaded batch-size setting directly.

## Still unknown

- Independent historical provider-limit configuration was not available; a simultaneous provider change cannot be excluded, though it is not needed to explain the failure.
- Provider-side charge state and idempotency behavior have not been verified.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
