# Approval package: public-payments-20261229-025605

> **WAITING FOR APPROVAL. Nothing has been changed.** Review with care: 5 of 8 checks did not pass. Look at these first: The replay confirmed the cause; Confidence is 75% or more; The fix worked on a private copy; The rollback worked on a private copy; The validation queries passed on the copy.

| | |
|---|---|
| Incident | Direct database update erased 4,962 payment amounts |
| Severity | high |
| Confidence in the cause, calculated by code | 74% |
| Risk of the repair, rated by code | high |
| Triggering change | UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day' |
| Written for code version | 2b23fada2d98 |

## What happened

At 02:56:04 UTC, a database update set recent payment amounts to NULL, corrupting 4,962 existing rows and explaining the alert. All affected payments already had shipments, and subsequent payments and shipment runs succeeded; the update’s intent and an independent pre-update backup remain unverified.

**Root cause:** A direct UPDATE set recent public.payments amounts to NULL, erasing 4,962 existing values. [E19] [E7] [E18] [E21] [E13]

## Recommended repair

As a durable administrator distinct from data_engineer, transfer payments ownership to the executing administrator, then restore the 4,962 amounts using matching order and pre-update shipment values. Save the affected rows before updating them. [E19] [E7] [E21] [E39] [E41] [E42] [E45]

**Why this way:** The account owns payments, so revoking UPDATE alone would not remove its owner rights. CURRENT_USER avoids depending on an administrator role name that is absent in the sandbox. Orders and pre-update shipments agree on the recovery values; an independently verified payment backup or provider record would be preferable but has not been established.

### Changes, in order

1. **public.payments**, run a database statement: Remove the engineer account's owner-level write access to payments. Execute as a durable privileged administrator other than data_engineer.

```sql
ALTER TABLE public.payments OWNER TO CURRENT_USER
-- to undo:
ALTER TABLE public.payments OWNER TO data_engineer
```

2. **public.payments**, run a database statement: Retain read access for the engineer without restoring write access.

```sql
GRANT SELECT ON public.payments TO data_engineer
-- to undo:
REVOKE SELECT ON public.payments FROM data_engineer
```

3. **public.payments**, run a database statement: Save incident-window null payments and matching recovery evidence before modifying stored rows.

```sql
CREATE TABLE public.payments_20261229_null_repair_backup AS SELECT p.*, o.amount AS recovery_order_amount, o.currency AS recovery_order_currency, s.insured_value AS recovery_insured_value, s.shipped_at AS recovery_shipped_at FROM public.payments p LEFT JOIN public.orders o ON o.order_id = p.order_id LEFT JOIN public.shipments s ON s.payment_id = p.payment_id WHERE p.amount IS NULL AND p.paid_at > TIMESTAMPTZ '2026-12-28 02:56:04+00' AND p.paid_at <= TIMESTAMPTZ '2026-12-29 02:56:04+00'
-- to undo:
DROP TABLE public.payments_20261229_null_repair_backup
```

4. **public.payments**, run a database statement: Restore only if all 4,962 saved rows have matching order and pre-update shipment values; do not overwrite a payment already corrected.

```sql
UPDATE public.payments p SET amount = b.recovery_order_amount FROM public.payments_20261229_null_repair_backup b WHERE p.payment_id = b.payment_id AND p.amount IS NULL AND (SELECT count(*) FROM public.payments_20261229_null_repair_backup) = 4962 AND NOT EXISTS (SELECT 1 FROM public.payments_20261229_null_repair_backup x WHERE x.recovery_order_amount IS NULL OR x.recovery_order_currency IS DISTINCT FROM x.currency OR x.recovery_insured_value IS DISTINCT FROM x.recovery_order_amount OR x.recovery_shipped_at IS NULL OR x.recovery_shipped_at > TIMESTAMPTZ '2026-12-29 02:56:04+00')
-- to undo:
UPDATE public.payments p SET amount = b.amount FROM public.payments_20261229_null_repair_backup b WHERE p.payment_id = b.payment_id AND p.amount = b.recovery_order_amount
```


## Impact

| Component | Effect | Basis |
|---|---|---|
| public.payments | Owner-level write access changes and incident-window null amounts are restored from corroborated values; original affected rows are saved in a backup table.  | inferred |
| payments | The service has SELECT and INSERT grants and should continue creating payments; check its next normal run after the ownership change.  | inferred |
| public.shipments | All 4,962 affected payments already had shipments whose insured values matched their orders; no shipment rows need changing on that evidence. [E21] | observed |
| delivery_dashboard | The dashboard reads shipment insured values rather than payment amounts, so this repair does not change its stored snapshots.  | inferred |

- **While it is carried out:** The ownership change and update may briefly lock payments; coordinate with payment and shipment jobs. The engineer retains read access but loses direct write and ownership rights.
- **Stored data:** A new backup table stores affected payment rows and corroborating values. The update fills only still-null amounts; shipments and dashboard snapshots are not changed.
- **Downstream, from the lineage:** delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

## Risks

Rated **high** by code from these facts:

- Sandbox test of the fix: partly works
- Sandbox test of the rollback: not fully restored
- It changes the table structure
- It changes access rights
- It changes stored rows
- Downstream of the changed parts: delivery_dashboard, public.delivery_dashboard, public.shipments, shipments

| Risk | Likelihood | Effect | How to reduce it |
|---|---|---|---|
| Matching order and shipment amounts may not equal the actual provider charge, despite agreeing with each other. | low | high | Reconcile restored amounts with a verified pre-update backup or provider records; investigate discrepancies rather than overwriting automatically. |
| Changing ownership could interrupt an undocumented administrative workflow or affect access to the owned payment sequence. | medium | medium | Execute as a durable privileged administrator distinct from data_engineer, check service grants and run a normal payment and shipment cycle. |
| A concurrent correction could make the saved snapshot stale or be reverted by a later rollback. | low | medium | Coordinate the repair, inspect backup and update counts, and review later corrections before rollback. |

## Sandbox test of the fix and the rollback

Fix: **partly works**. Rollback: **not fully restored**. [E46]

Measured on a private, throwaway copy with its own data, never on the platform.

| Measure | Healthy | With the problem | With the fix |
|---|---|---|---|
| public.payments.amount: empty values in new rows | 0% | 51% | 0% |

- Left behind: public.payments.amount: 35% of all stored rows are still empty

- Not brought back by the rollback: access payments

## Validation, after a person has applied it

- [ ] Before applying, confirm the executing database user is a durable privileged administrator, is not data_engineer, and can transfer ownership. Keep the same administrator for all changes. **Expected:** The selected administrator can carry out and reverse the changes without relying on an ephemeral or engineer account.
- [ ] Before the update, inspect the backup count and each saved order value, currency, shipment value and shipment time; stop if there are not exactly 4,962 corroborated rows. **Expected:** Exactly 4,962 rows, each with matching non-null order and pre-update shipment values and matching payment/order currency.
- [ ] After the update, check the preserved rows, current values, owner and direct engineer update privilege. **Expected:** One true. A false result requires investigation, not a broader automatic update.
  ```sql
  SELECT (SELECT count(*) = 4962 FROM public.payments_20261229_null_repair_backup) AND NOT EXISTS (SELECT 1 FROM public.payments_20261229_null_repair_backup b LEFT JOIN public.payments p ON p.payment_id = b.payment_id WHERE p.payment_id IS NULL OR b.recovery_order_amount IS NULL OR b.recovery_order_currency IS DISTINCT FROM b.currency OR b.recovery_insured_value IS DISTINCT FROM b.recovery_order_amount OR b.recovery_shipped_at IS NULL OR b.recovery_shipped_at > TIMESTAMPTZ '2026-12-29 02:56:04+00' OR p.amount IS DISTINCT FROM b.recovery_order_amount) AND NOT has_table_privilege('data_engineer', 'public.payments', 'UPDATE') AND (SELECT pg_get_userbyid(relowner) <> 'data_engineer' FROM pg_class WHERE oid = 'public.payments'::regclass)
  ```
- [ ] Check the next normal payment and shipment runs and reconcile restored payments against a verified pre-update backup or the provider. **Expected:** Both jobs succeed, no affected amounts remain null, and provider or backup amounts agree; investigate any mismatch.

## Rollback

**Go back when:** Roll back if restored amounts are shown to be wrong or the ownership change breaks a required workflow that cannot be promptly corrected.

1. Stop and review later payment corrections before reverting amounts; use the saved backup to restore old values only where the current value still equals the recovery value.
2. After verifying the data rollback, drop the repair backup table only when it is no longer needed.
3. Revoke the added engineer SELECT grant and transfer payments ownership back to data_engineer; recheck service and sequence access.

**What it does not bring back:** The old affected amounts were already NULL, so rollback reintroduces the incident rather than recovering original values. The guarded rollback cannot distinguish a later correction that happens to equal the restored value, and dropping the backup removes the saved evidence.

## Checks before approval

| Check | Passed | Detail |
|---|---|---|
| Every quote was found in the evidence | yes | 1 attempt(s) |
| The doubter could not disprove the cause | yes | survived |
| The replay confirmed the cause | **no** | not reproduced |
| Confidence is 75% or more | **no** | 74% |
| Risks, impact, validation and rollback are all there | yes | checked by code |
| The fix worked on a private copy | **no** | partly works |
| The rollback worked on a private copy | **no** | not fully restored |
| The validation queries passed on the copy | **no** | 0 of 1 |

## Still unknown

- The reason for the direct update and the provenance of its audit entry remain unverified; the documented DDL event trigger would not normally audit UPDATE.
- No independent pre-update payment backup or provider reconciliation has been verified.
- Undocumented dependencies on data_engineer ownership and administrative writes have not been assessed.
- The intended durable administrator must be selected before execution; the sandbox does not have the production role named platform_admin.
- The reason the database user issued the update is not established.
- A pre-update payment snapshot or provider reconciliation has not been checked; order and shipment amounts provide corroborating recovery candidates.
- The watcher query and its own timestamped result are not available in the collected evidence; an independently reconstructed sample confirms the reported pattern.

Strongest objection that remains: The documented audit mechanism is a ddl_command_end event trigger, which does not normally record UPDATE statements, yet the audit table contains this UPDATE. The database log independently records a 4,962-row UPDATE at the same time and the pre-update shipments support the erased-values mechanism, but the audit entry's provenance should be investigated.

## Decision

The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes with `fix.sql`, `rollback.sql` from this folder.
