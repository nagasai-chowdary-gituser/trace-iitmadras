# Approval package: code-misspelled-field

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | payments-20261224-113447 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `070f072` |
| Reasoning trace | [code-misspelled-field](../reasoning-traces/code-misspelled-field/reasoning.md) |
| SHA-256 of trace.jsonl | `b75be08b30e5410aeaf5f1a39cfb67c7ac5054a5577635586cd576ae9639e2c3` |

## What happened

Payments run 506 failed on a misspelled order field after the payment mapping was changed; all 42 orders from the upstream run remain unpaid. The following shipments run dispatched no parcels, while the dashboard continued to publish snapshots.

**Root cause:** Commit 070f072 changed the payment mapping to read nonexistent order key 'amout' instead of 'amount', causing payment processing to fail. [E5] [E7] [E10] [E2]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Restore the amount lookup or roll back commit 070f072, add a mapping regression test using an order row, and verify payment and shipment catch-up after recovery.

The sandbox ran a private copy with and without `070f072`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.payments** (observed): All 42 orders from run 505 have no matching recorded payment.
- **shipments** (observed): The next run processed zero payments and dispatched zero parcels.
- **delivery_dashboard** (inferred): The snapshot will not include shipments for orders that cannot yet be paid and dispatched, although snapshot publication succeeded.
- Strongest objection from the doubter: The database establishes absence of recorded payments, not independent proof from the provider that no external charges occurred. The application code does, however, place the failing mapping before its charge call.

## Still unknown

- Nothing important was missing.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
