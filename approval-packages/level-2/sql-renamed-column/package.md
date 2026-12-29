# Approval package: payments-20261229-025114

> **WAITING FOR APPROVAL. Nothing has been changed.** All checks passed. Review the changes and decide.

| | |
|---|---|
| Incident | Payments column rename breaks payment inserts and shipments |
| Severity | high |
| Confidence in the cause, calculated by code | 80% |
| Risk of the repair, rated by code | medium |
| Triggering change | ALTER TABLE payments RENAME COLUMN amount TO paid_amount |
| Written for code version | 98b890c59d55 |

## What happened

A direct database change renamed payments.amount to paid_amount while the payments and shipments jobs still referenced amount. Payments inserts and shipments queries now fail, and retries may repeat provider charges before a payment record is saved.

**Root cause:** Renaming public.payments.amount to paid_amount without updating dependent jobs made the payments insert reference a nonexistent column. [E5] [E3] [E9] [E1]

## Recommended repair

Pause payments and shipments, restore payments.amount, and reconcile provider charges before replaying the backlog. Resume only after every uncertain charge is resolved. [E5] [E9] [E10] [E46]

**Why this way:** Reversing the direct rename restores both existing jobs and the original migration without changing stored values. Updating both consumers instead was considered, but would leave the migration and any other amount consumers incompatible and requires coordinated deployment.

### Changes, in order

1. **payments**, manual step: Stop repeated provider charges and prevent shipments during reconciliation.

   Pause scheduled and manual payments and shipments runs; wait for in-flight runs to finish. Keep both paused through reconciliation. Confirm no unlisted consumer requires paid_amount before changing the schema.

2. **public.payments**, run a database statement: Restore the column name used by payments and shipments without changing its values.

```sql
ALTER TABLE public.payments RENAME COLUMN paid_amount TO amount;
-- to undo:
ALTER TABLE public.payments RENAME COLUMN amount TO paid_amount;
```

3. **payment_provider_api**, manual step: Resolve possible duplicate and orphan provider charges before orders can be charged again.

   With payments still paused, obtain authoritative provider transaction and settlement records for every order attempted since the incident, including retries, timeouts and in-flight attempts, and compare references, amounts and currencies with orders and existing payments. Resolve pending or ambiguous outcomes with the provider. Have the provider void or refund all confirmed charges without a payment row, and any duplicate charges beyond the one represented by an existing payment; confirm the final outcome and retain an audit trail. Do not refund a valid recorded charge. If any outcome cannot be resolved or a refund cannot be confirmed, keep payments paused and escalate; do not replay those orders.

4. **payments**, manual step: Recover the payment and shipment backlog safely.

   Only after all unmatched charges are definitively voided or refunded and duplicate charges resolved, resume payments and run it until unpaid orders are cleared. Then resume shipments and run until unshipped payments are cleared; check the dashboard refresh. Monitor provider charges and stop payments immediately on any mismatch.


## Impact

| Component | Effect | Basis |
|---|---|---|
| public.payments | The column name is restored; existing payment values are retained. [E5] | inferred |
| payments | Payments have failed on the missing column and the pending backlog has grown. [E43] | observed |
| shipments | Shipment runs failed before dispatching rows. [E25] | observed |
| payment_provider_api | Some attempts may have charged customers without corresponding payment rows; refunds may be needed before replay. [E9] | inferred |
| delivery_dashboard | Dashboard totals may remain incomplete until shipments catch up and the dashboard refreshes. [E42] | inferred |

- **While it is carried out:** Payment capture and shipment dispatch are paused; orders and the backlog can continue to grow. Provider reconciliation and refunds may delay recovery.
- **Stored data:** The rename preserves stored payment values. Existing rows are not deleted or rewritten by the proposed SQL; replay creates missing payment and shipment rows. Provider refunds are external and require their own audit trail.
- **Downstream, from the lineage:** delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

## Risks

Rated **medium** by code from these facts:

- Sandbox test of the fix: works
- Sandbox test of the rollback: restored
- It changes the table structure
- It has a manual step that could not be tested
- Downstream of the changed parts: delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

| Risk | Likelihood | Effect | How to reduce it |
|---|---|---|---|
| A provider outcome remains unknown, or a refund fails, and replay charges an order twice. | medium | high | Keep payments paused until all incident attempts are reconciled and unmatched charges are definitively voided or refunded; escalate unresolved cases. |
| Another consumer relies on paid_amount and breaks when the rename is reversed. | medium | high | Check unlisted consumers and coordinate the schema change before applying it; pause and roll back if an incompatible consumer is found. |
| The old charging flow can still repeat charges if a future provider call succeeds but its database insert fails. | medium | high | Monitor provider-to-payment reconciliation and plan a separate provider-supported durable idempotency change; stop retries on uncertain outcomes. |

## Sandbox test of the fix and the rollback

Fix: **works**. Rollback: **restored**. [E47]

Measured on a private, throwaway copy with its own data, never on the platform.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| payments: runs | 0 of 2 runs failed | 2 of 2 runs failed (column "amount" of relation "payments" does not exist LINE 1: INSERT INTO payments (order_id, region, amount, currency, st... ^) | 0 of 2 runs failed |
| shipments: runs | 0 of 2 runs failed | 2 of 2 runs failed (column p.amount does not exist LINE 1: SELECT p.payment_id, p.region, p.amount AS declared_value FR... ^) | 0 of 2 runs failed |

## Validation, after a person has applied it

- [ ] Check current schema, latest job outcomes, and both backlogs after replay. **Expected:** One true; old failed runs do not affect the result.
  ```sql
  SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'payments' AND column_name = 'amount') AND NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'payments' AND column_name = 'paid_amount') AND COALESCE((SELECT status = 'success' AND finished_at >= TIMESTAMPTZ '2026-12-29 02:51:14+00' FROM ops.job_runs WHERE job = 'payments' ORDER BY started_at DESC, run_id DESC LIMIT 1), false) AND COALESCE((SELECT status = 'success' AND finished_at >= TIMESTAMPTZ '2026-12-29 02:51:14+00' FROM ops.job_runs WHERE job = 'shipments' ORDER BY started_at DESC, run_id DESC LIMIT 1), false) AND NOT EXISTS (SELECT 1 FROM public.orders o WHERE NOT EXISTS (SELECT 1 FROM public.payments p WHERE p.order_id = o.order_id)) AND NOT EXISTS (SELECT 1 FROM public.payments p WHERE NOT EXISTS (SELECT 1 FROM public.shipments s WHERE s.payment_id = p.payment_id)) AS healthy;
  ```
- [ ] Compare provider transaction and refund records against payment records for all incident attempts and inspect subsequent charges. **Expected:** No unresolved or duplicate settled charges; each replayed order has one valid charge and one payment record.
- [ ] Inspect a dashboard run after shipment recovery. **Expected:** The latest dashboard refresh succeeds and reflects the recovered shipments.

## Rollback

**Go back when:** An unlisted consumer breaks on the restored name, the schema change causes errors, or reconciliation reveals a safety issue.

1. Pause payments and shipments and wait for in-flight runs to finish.
2. If the column was renamed, run ALTER TABLE public.payments RENAME COLUMN amount TO paid_amount.
3. Keep affected jobs paused until their schema compatibility and provider outcomes are resolved; do not replay uncertain orders.

**What it does not bring back:** Renaming back does not undo provider charges or refunds, remove rows created by replay, or restore time lost during the pause. Reconcile any new external transactions before another retry.

## Checks before approval

| Check | Passed | Detail |
|---|---|---|
| Every quote was found in the evidence | yes | 1 attempt(s) |
| The doubter could not disprove the cause | yes | survived |
| The replay confirmed the cause | yes | confirmed |
| Confidence is 75% or more | yes | 80% |
| Risks, impact, validation and rollback are all there | yes | checked by code |
| The fix worked on a private copy | yes | works |
| The rollback worked on a private copy | yes | restored |
| The validation queries passed on the copy | yes | 1 of 1 |

## Still unknown

- Provider outcomes, pending transactions, refund availability, and provider idempotency behavior are not established.
- Historical database routing and any unlisted paid_amount consumers are unverified.
- Durable provider-supported idempotency and schema-change checks are separate follow-up work; the existing charge-before-insert flow remains vulnerable to future uncertain outcomes.
- Provider transaction records and idempotency behavior are needed to establish whether any charges were duplicated or settled without payment records.
- Historical database connection environment values are unavailable to independently rule out a routing change.

Strongest objection that remains: The rename and first failure have only second-level timestamps, and historical database routing is unavailable, so their precise ordering and shared connection target are not independently established. Provider outcomes are also unknown.

## Decision

The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes with `fix.sql`, `rollback.sql` from this folder.
