# Payments SELECT revoke blocks shipments

A database administrator revoked the shipments service role’s SELECT access to payments immediately after the last successful shipments run. The next run failed, leaving 42 payments unshipped at alert time; dashboard figures may consequently be incomplete.

| | |
|---|---|
| Incident | shipments-20261223-170654 |
| Verdict | real incident |
| Domain | authentication permissions connectivity |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Revoking SELECT on payments from svc_shipments prevented the shipments job from reading its required input. [E17] [E11] [E5] [E1]

- Component: public.payments
- Triggering change: REVOKE SELECT ON payments FROM svc_shipments
- Evidence:
  - **E17**: `2026-12-23T17:06:37Z | platform_admin | REVOKE | REVOKE SELECT ON payments FROM svc_shipments`
  - **E11**: `jobs/shipments.py:10: with job_run("shipments", "svc_shipments") as run:`
  - **E11**: `jobs/shipments.py:12: "SELECT p.payment_id, p.region, p.amount AS declared_value FROM payments p "`
  - **E5**: `grants (role=privileges/grantor; r=select a=insert w=update d=delete): {platform_admin=arwdDxt/platform_admin,svc_payments=ar/platform_admin,agent_ro=r/platform_admin}`
  - **E1**: `shipments.log:14: 2026-12-23T17:06:52Z ERROR shipments run=499 permission denied for table payments`

## Causal chain

1. **payments**: Payments job successfully produced 42 rows for the next shipments run. [E6] [E18]
2. **public.payments**: An administrator revoked the shipments role's SELECT privilege on payments. [E17] [E12]
3. **shipments**: The shipments job's payment query ran as the affected role and failed with permission denied before producing rows. [E11] [E1]
4. **public.shipments**: At alert time, 42 payments remained unshipped. [E18]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:06:36Z | Shipments run 495 succeeded with 34 output rows. | context | E2 |
| 2026-12-23T17:06:37Z | platform_admin revoked SELECT on payments from svc_shipments. | cause | E17 |
| 2026-12-23T17:06:52Z | Payments run 498 succeeded with 42 output rows. | effect | E6 |
| 2026-12-23T17:06:52Z | Shipments run 499 failed with permission denied for payments. | effect | E2 |
| 2026-12-23T17:06:52Z | Delivery dashboard run 500 succeeded despite the shipments failure. | effect | E14 |

Last good: 2026-12-23T17:06:36Z [E2]. First bad: 2026-12-23T17:06:52Z [E2]

## Downstream impact

- **public.shipments** (observed): 42 payments were unshipped at the alert time. [E18]
- **delivery_dashboard** (inferred): Dashboard snapshots may understate parcels relative to payments awaiting shipment, despite the dashboard job succeeding. [E21] [E18] [E14]

## Explanations considered

- **confirmed**: A database permission change removed required payments access. The audit records the revoke after the last successful run, the current grant list omits the role, and the existing query fails on that table. [E17] [E5] [E11] [E2]
- **rejected**: A recent code or configuration change introduced a payments read. The two recent commits only change the carrier label and provider timeout; the shipments job already reads payments, and its code was not changed by those commits. [E9] [E10] [E11] [E20]
- **rejected**: An upstream payments or connectivity failure caused the shipments failure. Payments succeeded and the unshipped payments had no missing amounts; the shipments error explicitly reports a table permission denial. [E6] [E18] [E1]

## Doubter

Outcome: **survived**. The revoke, the failed payment-table read under svc_shipments, and the current effective privilege state provide a direct explanation that the timing and competing changes do not contradict. [E17] [E28] [E22] [E24] [E9] [E10] [E26] [E18]

- Tested: Mechanism and effective access Result: The job connects using its supplied service role, and that role currently lacks SELECT on payments while retaining access to shipments. The logged error names payments.
- Tested: Timing and recurrence Result: The revoke followed the last successful run; the next run and three subsequent runs failed with the same permission error.
- Tested: Concurrent changes and legitimate schedule Result: The simultaneous code changes adjust a carrier label and payment-provider timeout, not the shipments query. The runbook specifies shipments in the normal pipeline; the calendar lists no December closure.
- Tested: Impact and upstream motive Result: The supplied alert-time aggregate reports 42 unshipped payments, but it does not establish why the administrator revoked access.
- Strongest remaining objection: The administrator's reason for the revoke and whether it was an intentional security action are unknown; restoring access without reviewing that reason could be inappropriate.

## Replay proof

Outcome: **confirmed**. [E29]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 37 | 45 |
| shipments: failed runs | 2 of 2 (permission denied for table payments) | 0 of 2 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | code, data, job_history, logs, schema |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | public.payments feeds shipments |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

- The reason the administrator revoked the privilege is not established.

## Suggested fix (not applied)

Have an authorized database administrator restore the intended SELECT grant to svc_shipments after reviewing the revoke, then rerun shipments and verify the backlog clears and dashboard snapshots recover.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"pattern": "shipments\|permission denied", "since": "2026-12-23T16:00:00Z", "until": "2026-12-23T17:06:54Z", "order": "newest", "limit": 50}` | ok |
| E2 | get_job_history | `{"job": "shipments", "limit": 20}` | ok |
| E3 | list_changes | `{"since": "2026-12-23T17:00:00Z", "limit": 50}` | ok |
| E4 | get_lineage | `{"name": "shipments"}` | ok |
| E5 | get_schema | `{"name": "payments"}` | ok |
| E6 | get_job_history | `{"job": "payments", "since": "2026-12-23T17:05:00Z", "limit": 20}` | ok |
| E7 | list_files | `{}` | ok |
| E8 | search_logs | `{"pattern": "grant\|revoke\|role\|permission\|payments", "since": "2026-12-23T17:05:00Z", "order": "newest", "limit": 100}` | ok |
| E9 | show_change | `{"change": "c3e8929"}` | ok |
| E10 | show_change | `{"change": "de5f328"}` | ok |
| E11 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E12 | read_file | `{"path": "db/migrations/003_access.sql"}` | ok |
| E13 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E14 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-23T17:05:00Z", "limit": 20}` | ok |
| E15 | get_schema | `{}` | ok |
| E16 | read_file | `{"path": "db/migrations/004_audit.sql"}` | ok |
| E17 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-23T16:50:00Z' AND at <= '2026-12-23T17:06:54Z' ORDER BY at"}` | ok |
| E18 | run_sql | `{"query": "SELECT count(*) AS payments_before_alert, count(*) FILTER (WHERE s.payment_id IS NULL OR s.shipped_at > '2026-12-23T17:06:54Z') AS unshipped_at_alert...` | ok |
| E19 | run_sql | `{"query": "SELECT count(*) AS recent_payments, count(*) FILTER (WHERE amount IS NULL) AS missing_amount, min(paid_at) AS first_payment, max(paid_at) AS last_pay...` | ok |
| E20 | list_changes | `{"limit": 60}` | ok |
| E21 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E22 | read_file | `{"path": "jobs/common.py"}` | ok |
| E23 | search_logs | `{"pattern": "revoke\|grant\|permission\|maintenance\|security\|shipments", "since": "2026-12-23T17:00:00Z", "order": "newest", "limit": 100}` | ok |
| E24 | get_job_history | `{"job": "shipments", "since": "2026-12-23T16:50:00Z", "limit": 50}` | ok |
| E25 | list_changes | `{"since": "2026-12-23T16:00:00Z", "limit": 50}` | ok |
| E26 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E27 | read_file | `{"path": "config/calendar.yaml"}` | ok |
| E28 | run_sql | `{"query": "SELECT has_table_privilege('svc_shipments', 'public.payments', 'SELECT') AS shipments_can_select_payments, has_table_privilege('svc_shipments', 'publ...` | ok |
| E29 | replay | `{"undo": "REVOKE SELECT ON payments FROM svc_shipments"}` | ok |

Model gpt-6.1-terra, 11 model calls, 22 tool calls, 6 by the doubter, 86,245 tokens, 88.1 s. The full record is in trace.jsonl.
