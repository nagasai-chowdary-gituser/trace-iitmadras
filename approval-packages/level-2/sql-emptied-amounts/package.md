# Approval package: public-payments-20261229-031844

> **WAITING FOR APPROVAL. Nothing has been changed.** Review with care: 2 of 8 checks did not pass. Look at these first: The replay confirmed the cause; Confidence is 75% or more.

| | |
|---|---|
| Incident | Database update cleared 4,949 recent payment amounts |
| Severity | high |
| Confidence in the cause, calculated by code | 74% |
| Risk of the repair, rated by code | medium |
| Triggering change | UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day' |
| Written for code version | 07adccab3891 |

## What happened

An audited database update set recent payment amounts to NULL, causing the null-rate alert. The affected payments had already been shipped, and subsequent payment, shipment, and dashboard runs succeeded.

**Root cause:** A direct database update set recent payment amounts to NULL, corrupting 4,949 existing payment records. [E15] [E9] [E16] [E26]

## Recommended repair

Restore empty payment amounts from their retained shipment values, after backing up the affected rows and checking that shipment and order values agree. Do not rerun payments or shipments. [E15] [E26] [E41] [E40] [E44]

**Why this way:** Shipments copied their insured values directly from payment amounts before the update, and all 4,949 affected values agree with their orders. Rerunning payment jobs would not restore the existing amounts and could create unnecessary external activity.

### Changes, in order

1. **public.payments**, manual step: Confirm the repair is authorized and the retained values are appropriate before writing.

   Confirm authorization with the incident owner and investigate the purpose of the update. Check that every empty payment amount has one matching order and shipment, with matching amounts, currency and region; compare with authoritative payment records where available. Stop and investigate any discrepancy before proceeding.

2. **public.payments**, run a database statement: Save the affected payment rows and the values proposed for restoration.

```sql
CREATE TABLE public.payments_null_amount_repair_backup AS SELECT p.*, s.insured_value AS restore_amount FROM public.payments p JOIN public.orders o ON o.order_id = p.order_id JOIN public.shipments s ON s.payment_id = p.payment_id WHERE p.amount IS NULL AND o.amount = s.insured_value AND p.currency = o.currency AND p.region = o.region AND p.region = s.region
-- to undo:
DROP TABLE public.payments_null_amount_repair_backup
```

3. **public.payments**, run a database statement: Restore backed-up empty amounts, provided the current source records still agree.

```sql
UPDATE public.payments p SET amount = b.restore_amount FROM public.payments_null_amount_repair_backup b JOIN public.orders o ON o.order_id = b.order_id JOIN public.shipments s ON s.payment_id = b.payment_id WHERE p.payment_id = b.payment_id AND p.order_id = b.order_id AND p.amount IS NULL AND o.amount = b.restore_amount AND s.insured_value = b.restore_amount AND p.currency = o.currency AND p.region = o.region AND p.region = s.region
-- to undo:
UPDATE public.payments p SET amount = b.amount FROM public.payments_null_amount_repair_backup b WHERE p.payment_id = b.payment_id AND p.amount = b.restore_amount
```


## Impact

| Component | Effect | Basis |
|---|---|---|
| public.payments | Empty amounts are restored; other payment fields and nonempty amounts are not intentionally changed. [E15] | inferred |
| public.shipments | Existing insured values are used as the recovery source; shipment rows are not changed. [E41] | inferred |
| delivery_dashboard | No dashboard rebuild is proposed; the observed dashboard run succeeded after the update.  | inferred |

- **While it is carried out:** The backup and update may briefly add database load or lock payment rows. Coordinate with running jobs and monitor them; no charges or shipments need to be recreated.
- **Stored data:** A new backup table retains copies of the selected payment rows and their proposed restored amounts. The update fills only still-empty amounts whose current order and shipment values agree; it does not delete rows.
- **Downstream, from the lineage:** delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

## Risks

Rated **medium** by code from these facts:

- Sandbox test of the fix: works
- Sandbox test of the rollback: restored
- It changes the table structure
- It changes stored rows
- It has a manual step that could not be tested
- Downstream of the changed parts: delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

| Risk | Likelihood | Effect | How to reduce it |
|---|---|---|---|
| A concurrent change to a payment or its source records could cause a row to be skipped or a later legitimate amount to be overwritten on rollback. | low | high | Coordinate a quiet repair window; recheck source agreement before the update and reconcile every backed-up row afterwards. Before rollback inspect rows changed since repair; the rollback only resets amounts still equal to the restored value. |
| A matching order and shipment may not establish the payment provider's authoritative amount if another error affected both. | low | high | Confirm authorization and compare against authoritative payment records where available; stop on discrepancies. |

## Sandbox test of the fix and the rollback

Fix: **works**. Rollback: **restored**. [E46]

Measured on a private, throwaway copy with its own data, never on the platform.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| public.payments.amount: empty values in new rows | 0% | 49% | 0% |

- Rows changed in the copy: 70. Save the affected payment rows and the values proposed for restoration.
- Rows changed in the copy: 70. Restore backed-up empty amounts, provided the current source records still agree.

## Validation, after a person has applied it

- [ ] Before the update, compare the backup count and sum of restore_amount with the incident measurement, and confirm no empty payment was omitted. On the incident platform expect 4,949 rows totaling 12,953,567.23; stop if the current figures or source agreement do not reconcile. **Expected:** All empty payment rows are backed up, with agreeing source values; investigate any difference, including new data since diagnosis.
- [ ] Check that no payment amount remains empty. **Expected:** A single true.
  ```sql
  SELECT NOT EXISTS (SELECT 1 FROM public.payments WHERE amount IS NULL)
  ```
- [ ] Reconcile every backed-up row against its restored value, including any missing payment. **Expected:** A single true; on the incident platform expect 4,949 backed-up rows restored, totaling 12,953,567.23.
  ```sql
  SELECT NOT EXISTS (SELECT 1 FROM public.payments_null_amount_repair_backup b LEFT JOIN public.payments p ON p.payment_id = b.payment_id WHERE p.payment_id IS NULL OR p.amount IS DISTINCT FROM b.restore_amount)
  ```
- [ ] Check the latest payment and shipment runs and the current null-rate alert after the repair. **Expected:** Current runs succeed and the alert clears; old failed runs, if any, remain in history.

## Rollback

**Go back when:** Stop and roll back if restored amounts fail reconciliation, source records are found unreliable, or the update causes unacceptable disruption.

1. Inspect payment changes since the repair and resolve any conflicting legitimate updates with the incident owner.
2. Run the update's rollback statement to restore the backed-up prior amounts for rows still equal to the restored values; inspect any skipped rows separately.
3. Once the rollback is reconciled and the backup is no longer needed, run the backup table's rollback statement to drop it.

**What it does not bring back:** Rollback makes the affected amounts empty again and does not reverse external actions or recover legitimate changes overwritten after the repair. The conditional rollback deliberately skips values changed since restoration.

## Checks before approval

| Check | Passed | Detail |
|---|---|---|
| Every quote was found in the evidence | yes | 1 attempt(s) |
| The doubter could not disprove the cause | yes | survived |
| The replay confirmed the cause | **no** | not reproduced |
| Confidence is 75% or more | **no** | 74% |
| Risks, impact, validation and rollback are all there | yes | checked by code |
| The fix worked on a private copy | yes | works |
| The rollback worked on a private copy | yes | restored |
| The validation queries passed on the copy | yes | 2 of 2 |

## Still unknown

- The purpose and authorization of the original update are not established.
- A saved pre-update payment snapshot and exact contemporaneous null-rate sample are unavailable; confirm against the payment provider where possible.
- Separately consider safeguards for broad payment updates after the incident; access changes are outside this repair.
- The reason and authorization for the database update are not established.
- A contemporaneous saved null-rate measurement immediately before and after the update is not available in the inspected evidence.

Strongest objection that remains: The update's purpose and authorization remain unknown, and there is no saved pre-update amount snapshot or exact contemporaneous alert sample. A legitimate reason has not been established, but cannot be ruled out from these records alone.

## Decision

The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes with `fix.sql`, `rollback.sql` from this folder.
