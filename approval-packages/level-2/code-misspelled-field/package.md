# Approval package: payments-20261229-032329

> **WAITING FOR APPROVAL. Nothing has been changed.** All checks passed. Review the changes and decide.

| | |
|---|---|
| Incident | Payment mapping typo prevents charges and shipments |
| Severity | high |
| Confidence in the cause, calculated by code | 95% |
| Risk of the repair, rated by code | medium |
| Triggering change | 7f06251 |
| Written for code version | 7f0625176044 |

## What happened

A payments code change introduced a misspelled order field, causing payment runs to fail before charging. Orders accumulated without payments or shipments, although downstream jobs continued to report success.

**Root cause:** Commit 7f06251 changed the payments mapper to access nonexistent order key 'amout', causing a missing-key error before payment batches are charged. [E10] [E6] [E5] [E1]

## Recommended repair

Restore the payments amount lookup and process the unpaid backlog after checking the provider for existing charges. Add a focused mapper regression test. [E10] [E33] [E20] [E5] [E18]

**Why this way:** The mapper fails before charging, and the normal jobs already select unpaid orders and unshipped payments. Directly inserting payment rows would not charge the provider and could hide discrepancies or cause duplicate charges.

### Changes, in order

1. **payments**, manual step: Prevent automatic or overlapping charges while checking provider state.

   Pause the pipeline schedule, including orders, and wait for all in-flight jobs to finish. Compare every order without a payment row with provider charge records using the order reference, amount and currency. If any is already charged or the provider state cannot be verified, stop and reconcile it with the provider and database owners before any replay; do not charge it again. Confirm there are no other payment job instances running.

2. **payments**, edit `jobs/payments.py`: Restore the previously working order amount lookup.
3. **payments**, edit `tests/test_payments.py`: Check the mapper against the actual order field names.
4. **payments**, manual step: Deploy the fix and recover pending work without concurrent replay.

   Run python -m unittest discover -s tests and deploy the corrected code to the actual job runtime; verify that runtime uses the corrected file. With the scheduler still paused, run payments serially until no unpaid orders remain, then run shipments serially until no payments are unshipped, and run delivery_dashboard once. Check provider results and job status after each run; stop and reconcile before retrying any failed or ambiguous charge. Validate the drained backlog, then resume the normal schedule.


```diff
--- a/jobs/payments.py
+++ b/jobs/payments.py
@@ -20,7 +20,7 @@
 
 
 def to_payment(order):
-    amount = order["amout"]
+    amount = order.get("amount")
     return {
         "order_id": order["order_id"],
         "region": order["region"],
--- /dev/null
+++ b/tests/test_payments.py
@@ -0,0 +1,16 @@
+import unittest
+from decimal import Decimal
+
+from jobs.payments import to_payment
+
+
+class PaymentMappingTest(unittest.TestCase):
+    def test_maps_order_amount(self):
+        order = {"order_id": 1, "region": "north", "amount": Decimal("12.34"), "currency": "USD"}
+        self.assertEqual(to_payment(order), {
+            "order_id": 1, "region": "north", "amount": 12.34, "currency": "USD"
+        })
+
+
+if __name__ == "__main__":
+    unittest.main()
```

## Impact

| Component | Effect | Basis |
|---|---|---|
| payments | The mapper currently fails before calling the provider; the repair changes its amount lookup and replays pending orders. [E5] [E30] | observed |
| public.payments | Successful replay adds payment records for previously unpaid orders. [E5] | inferred |
| shipments | Shipment runs will dispatch the newly paid orders. [E18] | inferred |
| delivery_dashboard | A fresh snapshot will reflect recovered shipments within its rolling window. [E19] | inferred |
| orders | New order processing is temporarily paused during reconciliation and backlog recovery. [E31] | inferred |

- **While it is carried out:** The pipeline is paused; new orders and deliveries are delayed. Backlog charges and shipments are processed in serial runs before the schedule resumes.
- **Stored data:** Existing rows are not edited or deleted. Recovery adds payments, shipments and a fresh dashboard snapshot; earlier dashboard snapshots and failed run history remain unchanged.
- **Downstream, from the lineage:** delivery_dashboard, public.delivery_dashboard, public.payments, public.shipments, shipments

## Risks

Rated **medium** by code from these facts:

- Sandbox test of the fix: works
- Sandbox test of the rollback: restored
- It has a manual step that could not be tested
- It changes 2 files
- Downstream of the changed parts: delivery_dashboard, public.delivery_dashboard, public.payments, public.shipments, shipments

| Risk | Likelihood | Effect | How to reduce it |
|---|---|---|---|
| A charge may exist at the provider without a database payment, or a replay may fail after the provider accepts a charge; an unchecked retry could charge twice. | medium | high | Pause and drain in-flight work, reconcile provider references before replay, run one payment job at a time, and stop to reconcile any ambiguous result before retrying. |
| The backlog can exceed a job's per-run limit or new work can arrive during recovery. | high | medium | Pause the schedule and repeat serial payment and shipment runs until the backlog checks are clear before resuming. |

## Sandbox test of the fix and the rollback

Fix: **works**. Rollback: **restored**. [E34]

Measured on a private, throwaway copy with its own data, never on the platform.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| payments: runs | 0 of 2 runs failed | 2 of 2 runs failed ('amout') | 0 of 2 runs failed |

## Validation, after a person has applied it

- [ ] Before replay, compare the unpaid-order count and provider records. At the last observed database check there were 297 unpaid orders, zero unshipped payments and zero orders with duplicate payment rows; counts may have grown. **Expected:** Every currently unpaid order is confirmed uncharged at the provider; otherwise stop for reconciliation.
- [ ] Run the mapper regression test and inspect the deployed runtime file. **Expected:** The test passes and the runtime mapper reads the amount field.
- [ ] With the scheduler paused after recovery, check that all orders have exactly one payment and each payment has exactly one shipment; the latest payments and shipments runs must have succeeded. **Expected:** A single true. Historical failed runs do not affect this check.
  ```sql
  SELECT NOT EXISTS (SELECT 1 FROM public.orders o WHERE (SELECT count(*) FROM public.payments p WHERE p.order_id = o.order_id) <> 1) AND NOT EXISTS (SELECT 1 FROM public.payments p WHERE (SELECT count(*) FROM public.shipments s WHERE s.payment_id = p.payment_id) <> 1) AND COALESCE((SELECT status = 'success' FROM ops.job_runs WHERE job = 'payments' ORDER BY run_id DESC LIMIT 1), false) AND COALESCE((SELECT status = 'success' FROM ops.job_runs WHERE job = 'shipments' ORDER BY run_id DESC LIMIT 1), false) AS healthy;
  ```
- [ ] Check the latest delivery dashboard run and compare its regional totals with shipments in the configured rolling window. **Expected:** The run succeeds and its latest snapshot matches the rolling-window shipment counts and values.

## Rollback

**Go back when:** Stop if the corrected runtime fails, creates incorrect mappings, or provider and database charge records disagree.

1. Pause the schedule and wait for in-flight work to stop; do not retry ambiguous charges.
2. Revert the payment mapper and remove the added test by reversing the file edits, then redeploy the previous code.
3. Reconcile all charges and shipments already made with the provider and database owners before deciding how to resume; the old mapper will still fail and must not be used for replay.

**What it does not bring back:** Reverting code cannot undo provider charges, dispatched shipments, appended database rows, or prior dashboard snapshots; refunds or other external corrections require separate reconciliation.

## Checks before approval

| Check | Passed | Detail |
|---|---|---|
| Every quote was found in the evidence | yes | 1 attempt(s) |
| The doubter could not disprove the cause | yes | survived |
| The replay confirmed the cause | yes | confirmed |
| Confidence is 75% or more | yes | 95% |
| Risks, impact, validation and rollback are all there | yes | checked by code |
| The fix worked on a private copy | yes | works |
| The rollback worked on a private copy | yes | restored |
| The validation queries passed on the copy | yes | 1 of 1 |

## Still unknown

- Provider-side charge state has not been independently checked; any mismatches need a separately approved reconciliation before replay.
- The recorded code version comes from Git HEAD, not a verified runtime artifact.
- The provider-call-before-insert design can leave an accepted charge without a payment row after an ambiguous failure; addressing that separate reliability issue is outside this repair.
- Historical dashboard snapshots are not reconstructed; confirm whether historical reporting requires a separate correction.

Strongest objection that remains: The recorded code version is obtained from Git HEAD, not a captured runtime artifact, and no independent provider-side charge records were checked. The exact exception, input shape and execution order nevertheless strongly support the diagnosis; provider state should be checked before replay.

## Decision

The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes with `fix.patch`, `rollback.patch` from this folder.
