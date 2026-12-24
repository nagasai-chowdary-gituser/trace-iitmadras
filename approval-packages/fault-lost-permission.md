# Approval package: fault-lost-permission

> **Status: waiting for a person. Nothing has been applied.** Review and decide on the proposed fix. All four checks passed.

| | |
|---|---|
| Incident | shipments-20261223-170654 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 95% |
| Triggering change | `REVOKE SELECT ON payments FROM svc_shipments` |
| Reasoning trace | [fault-lost-permission](../reasoning-traces/fault-lost-permission/reasoning.md) |
| SHA-256 of trace.jsonl | `b8f6ee2d59d575da5a72030d79d8058c4b138f7703b0f5ba9eb0c82b386abc6c` |

## What happened

A database administrator revoked the shipments service role’s SELECT access to payments immediately after the last successful shipments run. The next run failed, leaving 42 payments unshipped at alert time; dashboard figures may consequently be incomplete.

**Root cause:** Revoking SELECT on payments from svc_shipments prevented the shipments job from reading its required input. [E17] [E11] [E5] [E1]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | yes |
| Confidence is 75% or more | yes |

## Proposed fix

Have an authorized database administrator restore the intended SELECT grant to svc_shipments after reviewing the revoke, then rerun shipments and verify the backlog clears and dashboard snapshots recover.

The sandbox ran a private copy with and without `REVOKE SELECT ON payments FROM svc_shipments`. Undoing that change removed the problem there. Other parts of the proposed fix, such as repairing stored data, were not tested.

## Risks and impact to consider

- **public.shipments** (observed): 42 payments were unshipped at the alert time.
- **delivery_dashboard** (inferred): Dashboard snapshots may understate parcels relative to payments awaiting shipment, despite the dashboard job succeeding.
- Strongest objection from the doubter: The administrator's reason for the revoke and whether it was an intentional security action are unknown; restoring access without reviewing that reason could be inappropriate.

## Still unknown

- The reason the administrator revoked the privilege is not established.

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
