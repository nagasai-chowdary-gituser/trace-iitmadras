# Approval package: public-shipments-20261229-032802

> **WAITING FOR APPROVAL. Nothing has been changed.** All checks passed. Review the changes and decide.

| | |
|---|---|
| Incident | Shipment premium calculation multiplied the configured rate by 100 |
| Severity | high |
| Confidence in the cause, calculated by code | 94% |
| Risk of the repair, rated by code | medium |
| Triggering change | ef89781 |
| Written for code version | ef897817ff42 |

## What happened

A shipments code change multiplied the configured fractional premium rate by 100, producing premiums at 120% of insured value instead of 1.2%. The first affected run succeeded and wrote incorrect premium values; the delivery dashboard does not use that field.

**Root cause:** Commit ef89781 multiplied the configured fractional premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2% of payment value. [E10] [E12] [E11] [E16] [E21]

## Recommended repair

Restore the configured fractional premium rate and correct shipment premiums written with the 100-times rate. Confirm the pricing policy and check for external charges before applying. [E10] [E12] [E11] [E16] [E41] [E13]

**Why this way:** The job already has the correct insured value, so recalculating the affected premiums fixes stored data without redispatching shipments. Changing the configuration instead would obscure the rate error and leave existing premiums wrong.

### Changes, in order

1. **shipments**, manual step: Confirm the intended rate and assess external impact before changing records

   Confirm with the pricing owner that 0.012 means 1.2%, and check whether any external consumer or customer charge used the inflated premiums. Coordinate any external correction separately; do not proceed if the intended rate is different.

2. **shipments**, edit `jobs/shipments.py`: Use the configured fractional rate directly
3. **shipments**, manual step: Ensure no old-code run can add bad premiums after the backup

   Deploy the corrected file to all shipments workers and wait for any in-flight run using the old code to finish before taking the backup. Verify the next run uses the corrected code.

4. **public.shipments**, run a database statement: Save the original shipment rows matching the inflated formula

```sql
CREATE TABLE public.shipments_premium_repair_backup AS SELECT * FROM public.shipments WHERE premium = round(insured_value * 1.2, 2) AND premium <> round(insured_value * 0.012, 2)
-- to undo:
DROP TABLE public.shipments_premium_repair_backup
```

5. **public.shipments**, run a database statement: Recalculate only backed-up, unchanged inflated premiums using Python Decimal's half-even rounding

```sql
UPDATE public.shipments AS s SET premium = (floor(b.insured_value * 0.012 * 100) + CASE WHEN b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) > 0.5 OR (b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) = 0.5 AND mod(abs(floor(b.insured_value * 0.012 * 100)), 2) = 1) THEN 1 ELSE 0 END) / 100 FROM public.shipments_premium_repair_backup AS b WHERE s.shipment_id = b.shipment_id AND s.premium = b.premium AND s.insured_value = b.insured_value
-- to undo:
UPDATE public.shipments AS s SET premium = b.premium FROM public.shipments_premium_repair_backup AS b WHERE s.shipment_id = b.shipment_id AND s.insured_value = b.insured_value AND s.premium = (floor(b.insured_value * 0.012 * 100) + CASE WHEN b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) > 0.5 OR (b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) = 0.5 AND mod(abs(floor(b.insured_value * 0.012 * 100)), 2) = 1) THEN 1 ELSE 0 END) / 100
```


```diff
--- a/jobs/shipments.py
+++ b/jobs/shipments.py
@@ -6,7 +6,7 @@
 
 def main():
     config = load_config()["shipments"]
-    rate = Decimal(config["premium_rate"]) * 100
+    rate = Decimal(config["premium_rate"])
     with job_run("shipments", "svc_shipments") as run:
         payments = run.conn.execute(
             "SELECT p.payment_id, p.region, p.amount AS declared_value FROM payments p "
```

## Impact

| Component | Effect | Basis |
|---|---|---|
| shipments | The job will use the configured 1.2% rate for newly created shipments. [E11] [E12] | inferred |
| public.shipments | At the latest checked snapshot, 330 rows matched the inflated formula; the number can grow before deployment. [E41] | observed |
| delivery_dashboard | The dashboard aggregates parcel counts and insured values rather than premiums. [E13] | observed |

- **While it is carried out:** Deployment and draining may briefly delay new shipment processing. Readers may see inflated premiums until the backfill completes; the dashboard's insured-value totals should not change.
- **Stored data:** A new backup table retains full original affected rows. The update changes only premium on unchanged backed-up rows; shipment identities, insured values, and statuses remain intact.
- **Downstream, from the lineage:** delivery_dashboard, public.delivery_dashboard

## Risks

Rated **medium** by code from these facts:

- Sandbox test of the fix: works
- Sandbox test of the rollback: restored
- It changes the table structure
- It changes stored rows
- It has a manual step that could not be tested
- It changes 1 file
- Downstream of the changed parts: delivery_dashboard, public.delivery_dashboard

| Risk | Likelihood | Effect | How to reduce it |
|---|---|---|---|
| A row matching the inflated formula might reflect an undocumented pricing exception rather than this defect. | low | high | Confirm the 1.2% policy and review the backup before approving the update; preserve the original rows. |
| An old-code run could insert inflated premiums after the backup, or another writer could change a backed-up row before update. | medium | medium | Deploy everywhere and drain old runs before backup; the update checks original premium and insured value, and validation checks for remaining inflated rows. |
| Recalculated ties could differ by a cent from the job if SQL uses ordinary rounding. | medium | low | Use explicit half-even rounding to match Decimal.quantize. |

## Sandbox test of the fix and the rollback

Fix: **works**. Rollback: **restored**. [E44]

Measured on a private, throwaway copy with its own data, never on the platform.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| public.shipments.premium: middle value of new rows | 29.875 | 3184.76 | 32.92 |

- Rows changed in the copy: 69. Save the original shipment rows matching the inflated formula
- Rows changed in the copy: 69. Recalculate only backed-up, unchanged inflated premiums using Python Decimal's half-even rounding

## Validation, after a person has applied it

- [ ] After deployment and draining, compare the backup count with the pre-update inflated-row count. At the latest snapshot, 330 rows matched; expect at least that many if no other repair occurred, potentially more as jobs continue. **Expected:** Every currently matching row is in the backup; investigate any count discrepancy before updating.
- [ ] Verify no rows still match the inflated formula after the update. **Expected:** One true; false means inflated premiums remain.
  ```sql
  SELECT NOT EXISTS (SELECT 1 FROM public.shipments WHERE premium = round(insured_value * 1.2, 2) AND premium <> round(insured_value * 0.012, 2))
  ```
- [ ] Compare every backed-up row with its half-even recalculated premium, and inspect any rows skipped by the guarded update. **Expected:** All backed-up rows have the expected premium; investigate any concurrent changes before further action.
  ```sql
  SELECT NOT EXISTS (SELECT 1 FROM public.shipments_premium_repair_backup b LEFT JOIN public.shipments s ON s.shipment_id = b.shipment_id WHERE s.shipment_id IS NULL OR s.insured_value <> b.insured_value OR s.premium <> (floor(b.insured_value * 0.012 * 100) + CASE WHEN b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) > 0.5 OR (b.insured_value * 0.012 * 100 - floor(b.insured_value * 0.012 * 100) = 0.5 AND mod(abs(floor(b.insured_value * 0.012 * 100)), 2) = 1) THEN 1 ELSE 0 END) / 100)
  ```
- [ ] Inspect the latest shipments run and test a known calculation, including a half-cent tie, against Decimal quantize. **Expected:** The latest run succeeds on the deployed version; for example, insured value 1.25 at 0.012 produces 0.02, and 3.75 produces 0.04.

## Rollback

**Go back when:** Roll back if the pricing owner rejects the rate or the repaired values fail validation and cannot be safely corrected.

1. Stop or drain shipments runs while deciding how to restore the prior behavior.
2. Run the update's rollback statement while the backup table still exists; inspect rows skipped because they changed after repair.
3. Revert the file edit and deploy the prior version only if explicitly approved, since it will produce inflated premiums again.
4. Keep the backup until restoration is verified, then run the backup creation rollback to drop it if approved.

**What it does not bring back:** Rollback restores the backed-up premiums only where the guarded values still match; it does not undo external charges or recover intervening changes. Reverting the code resumes the defective calculation.

## Checks before approval

| Check | Passed | Detail |
|---|---|---|
| Every quote was found in the evidence | yes | 1 attempt(s) |
| The doubter could not disprove the cause | yes | survived |
| The replay confirmed the cause | yes | confirmed |
| Confidence is 75% or more | yes | 94% |
| Risks, impact, validation and rollback are all there | yes | checked by code |
| The fix worked on a private copy | yes | works |
| The rollback worked on a private copy | yes | restored |
| The validation queries passed on the copy | yes | 2 of 2 |

## Still unknown

- Whether the intended policy really is 1.2%: the commit message describes a percentage interpretation, but independent policy confirmation is unavailable.
- Whether an external consumer used inflated premiums or charged customers; any external correction requires separate investigation.
- Any rows with an incorrect premium that do not match the 100-times formula are outside this targeted repair.
- Whether any external consumer used the inflated premiums or charged customers is not established.
- Independent confirmation of the intended pricing policy is not available beyond the configuration and prior implementation.

Strongest objection that remains: The commit message says to treat the rate as a percentage, but independent confirmation of the intended pricing policy is unavailable; an undocumented policy change cannot be completely excluded.

## Decision

The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes with `fix.patch`, `rollback.patch`, `fix.sql`, `rollback.sql` from this folder.
