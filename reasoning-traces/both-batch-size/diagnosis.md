# Payments batch size exceeds provider burst limit

Commit 15d71d2 raised the payment batch size from 20 to 60; the first subsequent run sent 45 charges against the provider's 25-item limit and failed. Unpaid orders are accumulating, while an earlier, separate schema mismatch has already produced null payment amounts and shipment failures.

| | |
|---|---|
| Incident | payments-20261223-171351 |
| Verdict | real incident |
| Domain | api failure rate limit dependency |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Commit 15d71d2 increased payments batch_size from 20 to 60, causing requests to exceed the provider's 25-item burst limit. [E9] [E14] [E2]

- Component: payments
- Triggering change: 15d71d2
- Evidence:
  - **E9**: `- batch_size: 20`
  - **E9**: `+ batch_size: 60`
  - **E14**: `jobs/payments.py:43: batch = [to_payment(o) for o in orders[start:start + size]]`
  - **E14**: `jobs/payments.py:44: charge(batch, config)`
  - **E2**: `payments.log:26: 2026-12-23T17:13:50Z ERROR payments run=514 payment provider returned HTTP 429: {"error":"rate_limited","message":"burst limit is 25 items, request had 45"}`

## Causal chain

1. **public.orders**: Orders produced 45 records, within the configured 34–45 range, and all had amounts; none of these orders had payments when queried. [E17] [E15] [E20]
2. **payments**: The payments configuration increased the batch size from 20 to 60, and payments uses that setting to slice pending orders into requests. [E9] [E14]
3. **payment_provider_api**: The provider rejected the 45-item request because its burst limit was 25, and the payment run failed before writing any rows. [E2] [E14]
4. **public.payments**: Repeated failures left unpaid orders accumulating; later requests reached 60 items and were also rejected. [E27] [E30]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:12:49Z | An earlier database rename changed orders.amount to total_amount; this is context for a separate data-quality issue. | context | E28 |
| 2026-12-23T17:12:51Z | Shipments had already failed on missing declared values before the batch-size change. | context | E32 |
| 2026-12-23T17:13:37Z | Last payment run successful with respect to the 429 symptom, using batches of 20; its payment amounts were nevertheless null. | context | E2 |
| 2026-12-23T17:13:38Z | Commit 15d71d2 raised the payments batch size from 20 to 60. | cause | E9 |
| 2026-12-23T17:13:49Z | Orders run 513 successfully produced 45 orders. | effect | E17 |
| 2026-12-23T17:13:50Z | Payments run 514 first failed with a 429 for a 45-item request against a 25-item limit. | effect | E2 |
| 2026-12-23T17:15:05Z | Payments continued failing, with the run input reaching its configured cap of 200. | effect | E27 |

Last good: 2026-12-23T17:13:37Z [E2]. First bad: 2026-12-23T17:13:50Z [E2]

## Downstream impact

- **public.payments** (observed): No payment rows were produced by the first failed run; a later query found 236 unpaid orders with populated source amounts. [E2] [E30]
- **shipments** (inferred): New unpaid orders cannot reach shipment processing until payments are captured; shipment runs were already failing independently because existing captured payments have null amounts. [E3] [E23] [E32]
- **delivery_dashboard** (inferred): New unpaid orders cannot contribute to shipment-based dashboard snapshots until they are paid and shipped; the dashboard was already affected by the earlier shipment failure. [E24] [E18] [E30]

## Explanations considered

- **confirmed**: The payments batch-size change caused requests to exceed the provider limit. The configuration increased from 20 to 60, the code uses that value for each request, and the provider explicitly rejected 45 items against a 25-item limit. [E9] [E14] [E2]
- **rejected**: The provider independently lowered its limit or degraded and that alone caused the incident. The observed configured request size exceeds the reported current limit; no provider degradation is needed to explain the rejection. Historical provider limit information was not available. [E9] [E14] [E2]
- **rejected**: An abnormal upstream volume or malformed orders caused the 429. The first bad input of 45 is within configured volume and all 45 source amounts are populated; the provider explicitly identified the oversized request as the reason. [E15] [E17] [E20] [E2]
- **rejected**: A timeout or carrier-label change caused the 429. The nearby changes modified timeout and the shipment carrier label, while the provider reported an item-count limit and the batch size separately changed. [E8] [E10] [E9] [E2]
- **confirmed**: The earlier schema rename independently caused null amounts in successful payments and shipment failures. The database renamed amount to total_amount, but payment conversion still reads amount; source orders have values while their payments do not, and shipment failures began before this alert. [E28] [E14] [E20] [E32]

## Doubter

Outcome: **survived**. The 20-to-60 change, actual request construction, preceding successes, and explicit provider errors together explain the first failure and repeated subsequent failures better than the alternatives tested. [E9] [E36] [E14] [E37] [E35] [E10] [E38]

- Tested: Configuration mechanism and timing Result: The batch-size change precedes the first failing run; configuration is read from the platform YAML, and payment code slices orders by that size before calling the provider. The previous run succeeded with batches of 20.
- Tested: Competing simultaneous changes Result: The simultaneous provider change reduced the timeout, and the other changed a shipment carrier label; neither explains the provider's explicit item-count rejection as well as the batch increase.
- Tested: Earlier schema mismatch Result: The amount rename and shipment failures began before the batch-size change, but payment jobs continued to succeed until the oversized-request 429. This is a separate consequential issue, not a better explanation of the reported 429.
- Tested: Persistence and incident status Result: Subsequent runs continued failing with 60-item requests; the runbook does not document this behavior as expected.
- Strongest remaining objection: The provider's historical burst limit and transaction records are unavailable; a coincident provider policy change or external charge effects cannot be independently excluded, and the earlier amount-mapping fault remains a serious separate issue.

## Replay proof

Outcome: **confirmed**. [E39]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 36 | 39 |
| payments: failed runs | 2 of 2 (payment provider returned HTTP 429: {"error":"rate_limited","message":"burst limit is 25 items, request had 60"}) | 0 of 2 |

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

- The provider's historical burst-limit policy and transaction records were not available; prior limit changes and external charge side effects cannot be independently verified.

## Suggested fix (not applied)

Restore a batch size no greater than the provider limit, such as 20, and enforce the limit in validation. Before replaying the backlog, fix the separate total_amount mapping, reconcile existing null-amount payments and provider transactions to avoid duplicate charges, then verify payment and shipment recovery.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"job": "payments", "limit": 15}` | ok |
| E2 | search_logs | `{"service": "payments", "since": "2026-12-23T16:45:00Z", "order": "newest", "limit": 60}` | ok |
| E3 | get_lineage | `{"name": "payments"}` | ok |
| E4 | list_changes | `{"since": "2026-12-23T17:00:00Z", "limit": 50}` | ok |
| E5 | list_files | `{}` | ok |
| E6 | get_schema | `{}` | ok |
| E7 | search_code | `{"pattern": "(?i)(batch\|burst\|payments\|429)"}` | ok |
| E8 | show_change | `{"change": "1471ce4"}` | ok |
| E9 | show_change | `{"change": "15d71d2"}` | ok |
| E10 | show_change | `{"change": "d190120"}` | ok |
| E11 | show_change | `{"change": "1fecec7"}` | ok |
| E12 | show_change | `{"change": "eed1541"}` | ok |
| E13 | show_change | `{"change": "eafe46b"}` | ok |
| E14 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E15 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E16 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E17 | get_job_history | `{"job": "orders", "since": "2026-12-23T17:11:00Z", "limit": 30}` | ok |
| E18 | get_job_history | `{"job": "shipments", "since": "2026-12-23T17:11:00Z", "limit": 30}` | ok |
| E19 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-23T17:11:00Z", "limit": 30}` | ok |
| E20 | run_sql | `{"query": "SELECT o.run_id, COUNT(*) AS orders, COUNT(o.total_amount) AS with_amount, MIN(o.total_amount) AS min_amount, MAX(o.total_amount) AS max_amount, COUN...` | ok |
| E21 | run_sql | `{"query": "SELECT date_trunc('minute', paid_at) AS minute, COUNT(*) AS payments, COUNT(*) FILTER (WHERE amount IS NULL) AS missing_amount FROM public.payments W...` | ok |
| E22 | search_logs | `{"pattern": "(?i)(provider\|burst\|rate\|429)", "since": "2026-12-23T17:10:00Z", "order": "oldest", "limit": 60}` | ok |
| E23 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E24 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E25 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E26 | list_changes | `{"path": "config/platform.yaml", "limit": 30}` | ok |
| E27 | get_job_history | `{"job": "payments", "limit": 30}` | ok |
| E28 | run_sql | `{"query": "SELECT at, db_user, statement FROM ops.ddl_audit WHERE at >= '2026-12-23T17:00:00Z' ORDER BY at;"}` | ok |
| E29 | read_file | `{"path": "jobs/common.py"}` | ok |
| E30 | run_sql | `{"query": "SELECT COUNT(*) AS unpaid_orders, COUNT(*) FILTER (WHERE o.total_amount IS NULL) AS unpaid_missing_amount, MIN(o.created_at) AS oldest_unpaid, MAX(o....` | ok |
| E31 | run_sql | `{"query": "SELECT COUNT(*) AS unshipped_payments, COUNT(*) FILTER (WHERE p.amount IS NULL) AS missing_amount, MIN(p.paid_at) AS oldest_paid_at, MAX(p.paid_at) A...` | ok |
| E32 | search_logs | `{"pattern": "run=(498\|510\|514\|515\|499)\\b", "order": "oldest", "limit": 50}` | ok |
| E33 | search_code | `{"pattern": "(?i)(burst.limit\|rate_limited\|4100\|batch_size\|load_config)"}` | ok |
| E34 | list_changes | `{"since": "2026-12-23T17:12:00Z", "limit": 50}` | ok |
| E35 | search_logs | `{"pattern": "(?i)(429\|rate.limit\|provider\|config\|deploy)", "since": "2026-12-23T17:12:30Z", "order": "oldest", "limit": 100}` | ok |
| E36 | read_file | `{"path": "jobs/common.py", "start": 1, "end": 90}` | ok |
| E37 | get_job_history | `{"job": "payments", "since": "2026-12-23T17:13:20Z", "limit": 20}` | ok |
| E38 | search_logs | `{"pattern": "(?i)(declared value\|429\|captured)", "since": "2026-12-23T17:12:35Z", "until": "2026-12-23T17:14:06Z", "order": "oldest", "limit": 50}` | ok |
| E39 | replay | `{"undo": "15d71d2"}` | ok |

Model gpt-6.1-terra, 13 model calls, 32 tool calls, 6 by the doubter, 151,359 tokens, 99.8 s. The full record is in trace.jsonl.
