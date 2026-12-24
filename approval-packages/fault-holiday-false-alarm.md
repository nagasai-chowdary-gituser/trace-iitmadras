# Approval package: fault-holiday-false-alarm

> **Status: waiting for a person. Nothing has been applied.** Close as a false alarm. No change is needed.

| | |
|---|---|
| Incident | shipments-20261223-170951 |
| Verdict | false alarm |
| Severity | none |
| Confidence, calculated by code | 95% |
| Triggering change | `358bec7` |
| Reasoning trace | [fault-holiday-false-alarm](../reasoning-traces/fault-holiday-false-alarm/reasoning.md) |
| SHA-256 of trace.jsonl | `b4e8f0152c427172437fe6b951909590a3245e79000dcb62f229407014d0e58f` |

## What happened

An approved holiday closed three of four regions, so orders deliberately scaled down and payments and shipments processed the smaller volume. The low counts are expected; the runs succeeded and the dashboard continued publishing.

**Root cause:** An approved regional holiday closed three regions, causing orders to scale output to one open region and downstream shipment counts to fall. [E9] [E11] [E2]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

No pipeline repair is indicated. Consider making row-count alert expectations calendar-aware to reduce expected holiday alerts.

## Risks and impact to consider

- **payments** (observed): The first two reduced runs captured nine and 11 payments successfully.
- **shipments** (observed): The first two reduced runs dispatched nine and 11 parcels successfully, all in west.
- **delivery_dashboard** (observed): The dashboard continued publishing four-region snapshots; its five-minute input count was 777 on the first low cycle.
- Strongest objection from the doubter: The approval is asserted in the calendar entry itself, not independently verified; an erroneous or unauthorized closure would make the false-alarm verdict incorrect despite the technically sound mechanism.

## Still unknown

- The available database role cannot directly read public.orders, so order output was corroborated using job logs and downstream records rather than a direct orders-table query.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
