# Approval package: code-wrong-premium

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | public-shipments-20261224-113750 |
| Verdict | real incident |
| Severity | medium |
| Confidence, calculated by code | 94% |
| Triggering change | `622f81e` |
| Reasoning trace | [code-wrong-premium](../reasoning-traces/code-wrong-premium/reasoning.md) |
| SHA-256 of trace.jsonl | `890f1dcbd3a15f49da25b305f1b95b7082ef61d8f54b5e67ce9a6152ab02b9c4` |

## What happened

A shipment-code change multiplied the configured decimal premium rate by 100, producing incorrect premiums while payment amounts and insured values remained comparable. The first affected run wrote 34 inflated premiums; the delivery dashboard aggregates insured value and parcel counts, not premiums.

**Root cause:** Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%. [E11] [E14] [E13] [E28]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Restore use of the configured decimal rate without the 100 multiplier, add a regression test for the premium formula, and assess and correct affected shipment records after validating the intended rate and downstream use.

The sandbox ran a private copy with and without `622f81e`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.delivery_dashboard** (observed): Four regional snapshots were published in the first affected second. The dashboard query uses parcel counts and insured values, not premium, so inflated premiums are not reflected in its published measures.
- Strongest objection from the doubter: The commit message suggests a deliberate change to percentage handling, but no independent business pricing policy was found to confirm the intended rate. The watcher's exact last-30 selection also remains unreconciled with the separately calculated median.

## Still unknown

- The watcher's exact sampling and ordering convention is unavailable: an independently selected last-30 cohort had a median of 3100.765 rather than the alert's 2948.8. The underlying inflation is independently verified.
- No evidence was checked for consumers outside the published lineage or for actual premium billing.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
