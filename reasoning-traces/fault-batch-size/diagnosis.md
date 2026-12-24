# Payments batch size exceeds provider burst limit

The payments job sent 34 charges in one request and failed when the provider enforced its 25-item burst limit. A configuration commit raised the batch size from 20 to 60 immediately after the last successful run, leaving 34 orders unpaid and no new shipments in that cycle.

| | |
|---|---|
| Incident | payments-20261223-170406 |
| Verdict | real incident |
| Domain | infrastructure or configuration change |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Commit f9f43f7 raised the payments batch size from 20 to 60, causing a 34-item request that exceeded the provider's 25-item limit. [E9] [E11] [E1]

- Component: payments
- Triggering change: f9f43f7
- Evidence:
  - **E9**: `- batch_size: 20`
  - **E9**: `+ batch_size: 60`
  - **E11**: `jobs/payments.py:39: size = config["batch_size"]`
  - **E11**: `jobs/payments.py:43: batch = [to_payment(o) for o in orders[start:start + size]]`
  - **E1**: `payments.log:14: 2026-12-23T17:04:05Z ERROR payments run=498 payment provider returned HTTP 429: {"error":"rate_limited","message":"burst limit is 25 items, request had 34"}`

## Causal chain

1. **public.orders**: The orders job produced 34 orders, within its configured range, with no invalid amounts or currencies in the checked fields. [E14] [E12] [E16]
2. **payments**: The batch-size change allowed all 34 unpaid orders into a single provider request. [E9] [E11] [E1]
3. **payments**: The provider rejected the request and the payments run failed with no output, leaving the orders unpaid. [E1] [E16]
4. **shipments**: Shipments had no new payment inputs and dispatched no parcels in the affected cycle. [E19] [E15]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:03:51Z | Payment run 494 succeeded with 40 payments in batches of 20. | context | E1 |
| 2026-12-23T17:03:52Z | Commit f9f43f7 changed the payment settings, raising batch size from 20 to 60. | cause | E4 |
| 2026-12-23T17:04:04Z | Orders run 497 created 34 orders. | effect | E15 |
| 2026-12-23T17:04:05Z | Payment run 498 failed when the provider rejected its 34-item request. | effect | E1 |
| 2026-12-23T17:04:05Z | Shipments run 499 dispatched no parcels; the dashboard still published a snapshot. | effect | E15 |

Last good: 2026-12-23T17:03:51Z [E1]. First bad: 2026-12-23T17:04:05Z [E1]

## Downstream impact

- **public.payments** (observed): The 34 orders from run 497 have no recorded payment. [E16] [E1]
- **shipments** (observed): The next shipment run succeeded but dispatched zero parcels. [E14] [E15]
- **delivery_dashboard** (inferred): The dashboard snapshot omits shipments not yet created for these orders; the dashboard job itself succeeded. [E20] [E15]

## Explanations considered

- **confirmed**: A payment batching configuration change caused the oversized request. The diff raised the batch size from 20 to 60; the batching code uses that value and the provider explicitly rejected the resulting 34-item request. [E9] [E11] [E1]
- **rejected**: A provider limit or service change alone caused previously valid requests to fail. The preceding run used batches of 20, whereas the failed request had 34 items; the observed 25-item limit and configuration change explain the failure without a provider change. An independent historical provider-limit record was not found. [E1] [E9] [E11]
- **rejected**: Unexpected or malformed upstream orders caused the failure without a batching defect. The 34 orders were within the configured range, had no invalid amounts or currencies in the checked fields, and an earlier 34-order run succeeded with 20-item batches. [E12] [E16] [E1]
- **rejected**: The simultaneous carrier label or timeout changes caused the rejection. The carrier change affects shipments; the timeout change adjusts the request timeout, while the provider explicitly reports an oversized request. [E8] [E10] [E11] [E1]

## Doubter

Outcome: **survived**. The changed configuration, direct configuration-loading code, explicit 34-item rejection, and subsequent 60-item rejections support the diagnosis. No tested rival better explains the observed failures. [E23] [E9] [E27] [E26] [E10] [E8]

- Tested: Configuration loading and batching mechanism Result: The job loads platform.yaml directly, and subsequent failures report 60-item requests, consistent with the changed batch size.
- Tested: Timing and earlier failures Result: The last successful run preceded the change; the earliest matching rate-limit error found was the alerted run. Four later runs also failed.
- Tested: Simultaneous changes and legitimate operation Result: The other contemporaneous changes adjusted the timeout and shipment carrier label; neither explains an explicit oversized-request rejection. The runbook describes the ordinary pipeline, not an exception authorizing these failures.
- Strongest remaining objection: There is no independent historical record of the provider's burst limit, so a simultaneous provider-side limit change cannot be excluded; the failed run also did not log its loaded batch-size setting directly.

## Replay proof

Outcome: **confirmed**. [E29]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 38 | 40 |
| payments: failed runs | 2 of 2 (payment provider returned HTTP 429: {"error":"rate_limited","message":"burst limit is 25 items, request had 60"}) | 0 of 2 |
| shipments: failed runs | 0 of 2 | 0 of 2 |
| shipments: rows per run | 0 | 40 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, job_history, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | same component |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

- Independent historical provider-limit configuration was not available; a simultaneous provider change cannot be excluded, though it is not needed to explain the failure.
- Provider-side charge state and idempotency behavior have not been verified.

## Suggested fix (not applied)

Restore a payment batch size no greater than the provider's 25-item limit, such as the prior value of 20, and add validation against that limit. Reconcile provider-side charge state and idempotency before retrying unpaid orders, then verify payment and shipment recovery.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"pattern": "payments\|rate_limited", "since": "2026-12-23T16:30:00Z", "until": "2026-12-23T17:04:06Z", "order": "newest", "limit": 40}` | ok |
| E2 | get_job_history | `{"job": "payments", "limit": 15}` | ok |
| E3 | get_lineage | `{"name": "payments"}` | ok |
| E4 | list_changes | `{"since": "2026-12-23T16:45:00Z", "limit": 50}` | ok |
| E5 | search_code | `{"pattern": "batch\|burst\|rate.limit\|payments"}` | ok |
| E6 | get_schema | `{}` | ok |
| E7 | list_files | `{}` | ok |
| E8 | show_change | `{"change": "21e0c69"}` | ok |
| E9 | show_change | `{"change": "f9f43f7"}` | ok |
| E10 | show_change | `{"change": "e22093e"}` | ok |
| E11 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E12 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E13 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E14 | get_job_history | `{"since": "2026-12-23T17:03:00Z", "until": "2026-12-23T17:04:06Z", "limit": 40}` | ok |
| E15 | search_logs | `{"pattern": ".", "since": "2026-12-23T17:03:30Z", "until": "2026-12-23T17:04:06Z", "order": "oldest", "limit": 100}` | ok |
| E16 | run_sql | `{"query": "SELECT o.run_id, COUNT(*) AS orders, COUNT(*) FILTER (WHERE o.amount IS NULL OR o.amount <= 0 OR o.currency IS NULL) AS invalid_amount_or_currency, C...` | ok |
| E17 | list_changes | `{"path": "config/platform.yaml", "limit": 50}` | ok |
| E18 | search_logs | `{"pattern": "429\|burst limit\|rate_limit", "order": "oldest", "limit": 50}` | ok |
| E19 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E20 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E21 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-23T17:03:00Z' ORDER BY at"}` | ok |
| E22 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E23 | read_file | `{"path": "jobs/common.py", "start": 1, "end": 180}` | ok |
| E24 | list_changes | `{"since": "2026-12-23T17:03:40Z", "limit": 50}` | ok |
| E25 | search_code | `{"pattern": "burst limit\|rate_limited\|batch_size\|load_config\|4100"}` | ok |
| E26 | get_job_history | `{"job": "payments", "since": "2026-12-23T17:03:00Z", "limit": 40}` | ok |
| E27 | search_logs | `{"pattern": "429\|rate_limit\|burst limit", "service": "payments", "until": "2026-12-23T17:04:05Z", "order": "oldest", "limit": 100}` | ok |
| E28 | read_file | `{"path": "docs/runbook.md", "start": 1, "end": 200}` | ok |
| E29 | replay | `{"undo": "f9f43f7"}` | ok |

Model gpt-6.1-terra, 11 model calls, 22 tool calls, 6 by the doubter, 95,996 tokens, 88.2 s. The full record is in trace.jsonl.
