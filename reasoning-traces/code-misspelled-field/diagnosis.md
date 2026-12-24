# Payments mapping typo prevents orders from being charged

Payments run 506 failed on a misspelled order field after the payment mapping was changed; all 42 orders from the upstream run remain unpaid. The following shipments run dispatched no parcels, while the dashboard continued to publish snapshots.

| | |
|---|---|
| Incident | payments-20261224-113447 |
| Verdict | real incident |
| Domain | framework or application code defect |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Commit 070f072 changed the payment mapping to read nonexistent order key 'amout' instead of 'amount', causing payment processing to fail. [E5] [E7] [E10] [E2]

- Component: payments
- Triggering change: 070f072
- Evidence:
  - **E5**: `- amount = order.get("amount")`
  - **E5**: `+ amount = order["amout"]`
  - **E7**: `region text not null, amount numeric(12,2) not null, currency text not null`
  - **E10**: `505 | 42 | 42 | 42`
  - **E2**: `506 | payments | 2026-12-24T11:34:46Z | 2026-12-24T11:34:46Z | failed | 42 | 0 | 'amout' | 070f072`

## Causal chain

1. **public.orders**: The orders job created 42 orders with populated amount and currency fields. [E8] [E10]
2. **payments**: The new payment mapping looks up the misspelled key rather than the existing amount column in dictionary rows. [E5] [E7] [E12]
3. **payments**: Batch mapping precedes the provider charge and insert, so run 506 failed with no payment output. [E6] [E1]
4. **public.payments**: The 42 orders from run 505 had no matching recorded payments. [E18]
5. **shipments**: The next shipments run had no payment inputs and dispatched no parcels. [E19] [E13]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-24T11:34:30Z | Orders run 501 successfully produced 37 orders. | context | E8 |
| 2026-12-24T11:34:32Z | Payments run 502 completed successfully with 37 outputs on version ab5a7ca. | context | E2 |
| 2026-12-24T11:34:33Z | Commit 070f072 changed the payment mapping. | cause | E4 |
| 2026-12-24T11:34:45Z | Orders run 505 successfully produced 42 orders. | effect | E8 |
| 2026-12-24T11:34:46Z | Payments run 506 failed with 'amout' and zero outputs. | effect | E2 |
| 2026-12-24T11:34:46Z | Shipments run 507 succeeded but processed no payments. | effect | E13 |
| 2026-12-24T11:34:46Z | The dashboard still published a snapshot for four regions. | effect | E17 |

Last good: 2026-12-24T11:34:32Z [E2]. First bad: 2026-12-24T11:34:46Z [E2]

## Downstream impact

- **public.payments** (observed): All 42 orders from run 505 have no matching recorded payment. [E18]
- **shipments** (observed): The next run processed zero payments and dispatched zero parcels. [E13] [E17]
- **delivery_dashboard** (inferred): The snapshot will not include shipments for orders that cannot yet be paid and dispatched, although snapshot publication succeeded. [E20] [E17] [E18]

## Explanations considered

- **confirmed**: The payment mapping change introduced the incorrect key. The deployed bad version changed amount to amout, the input schema has amount, and the logged error matches the new key. [E2] [E5] [E7]
- **rejected**: Malformed or changed incoming orders or a provider response caused the error. All 42 upstream orders have non-null amounts and currencies; the schema exposes amount, and mapping occurs before the provider call. [E7] [E10] [E6]
- **rejected**: A separate configuration or database change caused this failure. The recent change listing shows only the mapping commit and no database statements, the DDL audit is empty, and the code change directly explains the error. [E4] [E11] [E5] [E2]

## Doubter

Outcome: **survived**. The exact error, deployed change, order-field name, execution order, failure timing, and independently checked backlog all support the stated root cause; no better explanation emerged. [E5] [E16] [E6] [E23] [E28] [E29]

- Tested: Mechanism and rival provider failure Result: The changed mapper reads the nonexistent misspelled key while orders are created with amount. Mapping occurs before the provider call, making a provider response an unlikely explanation for this error.
- Tested: Timing and recurrence Result: The last healthy payment run used the earlier version; five subsequent runs on the changed version failed with the same error and no outputs.
- Tested: Impact and alternative downstream explanation Result: The order-to-payment join shows 42 unpaid orders from run 505 and a growing backlog of 187 across runs 505–521. Subsequent shipment runs processed zero payments.
- Strongest remaining objection: The database establishes absence of recorded payments, not independent proof from the provider that no external charges occurred. The application code does, however, place the failing mapping before its charge call.

## Replay proof

Outcome: **confirmed**. [E31]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 37 | 39 |
| payments: failed runs | 2 of 2 ('amout') | 0 of 2 |
| shipments: failed runs | 0 of 2 | 0 of 2 |
| shipments: rows per run | 0 | 39 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, job_history, logs, schema |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | same component |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

Nothing important was missing.

## Suggested fix (not applied)

Restore the amount lookup or roll back commit 070f072, add a mapping regression test using an order row, and verify payment and shipment catch-up after recovery.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"pattern": "payments\|amout", "since": "2026-12-24T10:00:00Z", "until": "2026-12-24T11:35:00Z", "order": "newest", "limit": 80}` | ok |
| E2 | get_job_history | `{"job": "payments", "limit": 30}` | ok |
| E3 | get_lineage | `{"name": "payments"}` | ok |
| E4 | list_changes | `{"since": "2026-12-24T11:25:00Z", "limit": 60}` | ok |
| E5 | show_change | `{"change": "070f072"}` | ok |
| E6 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E7 | get_schema | `{}` | ok |
| E8 | get_job_history | `{"job": "orders", "since": "2026-12-24T11:32:00Z", "limit": 20}` | ok |
| E9 | search_logs | `{"pattern": "order\|provider\|payment", "since": "2026-12-24T11:34:15Z", "until": "2026-12-24T11:35:00Z", "order": "oldest", "limit": 100}` | ok |
| E10 | run_sql | `{"query": "SELECT run_id, COUNT(*) AS orders, COUNT(amount) AS nonnull_amounts, COUNT(currency) AS nonnull_currencies FROM public.orders WHERE run_id IN (501,50...` | ok |
| E11 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-24T11:25:00Z' ORDER BY at DESC"}` | ok |
| E12 | read_file | `{"path": "jobs/common.py"}` | ok |
| E13 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:33:00Z", "limit": 15}` | ok |
| E14 | get_job_history | `{"job": "delivery_dashboard", "since": "2026-12-24T11:33:00Z", "limit": 15}` | ok |
| E15 | get_lineage | `{"name": "public.orders"}` | ok |
| E16 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E17 | search_logs | `{"pattern": "shipments\|delivery_dashboard\|provider", "since": "2026-12-24T11:34:00Z", "order": "oldest", "limit": 80}` | ok |
| E18 | run_sql | `{"query": "SELECT o.run_id, COUNT(*) AS orders, COUNT(p.order_id) AS paid, COUNT(*) FILTER (WHERE p.order_id IS NULL) AS unpaid FROM public.orders o LEFT JOIN p...` | ok |
| E19 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E20 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E21 | get_lineage | `{"name": "payment_provider_api"}` | ok |
| E22 | list_changes | `{"since": "2026-12-24T11:33:00Z", "limit": 100}` | ok |
| E23 | get_job_history | `{"job": "payments", "since": "2026-12-24T11:34:30Z", "limit": 30}` | ok |
| E24 | search_code | `{"pattern": "amout\|to_payment\|provider_url\|payments:"}` | ok |
| E25 | list_changes | `{"since": "2026-12-24T11:34:30Z", "limit": 40}` | ok |
| E26 | search_logs | `{"pattern": "amout\|payment provider\|payments run=", "since": "2026-12-24T11:34:30Z", "order": "oldest", "limit": 80}` | ok |
| E27 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E28 | run_sql | `{"query": "SELECT o.run_id, count(*) AS orders, count(p.order_id) AS recorded_payments, count(*) FILTER (WHERE p.order_id IS NULL) AS unpaid FROM public.orders ...` | ok |
| E29 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:34:30Z", "limit": 15}` | ok |
| E30 | search_logs | `{"pattern": "provider\|charge\|payment", "level": "ERROR", "since": "2026-12-24T11:30:00Z", "order": "oldest", "limit": 50}` | ok |
| E31 | replay | `{"undo": "070f072"}` | ok |

Model gpt-6.1-terra, 11 model calls, 22 tool calls, 8 by the doubter, 110,115 tokens, 86.9 s. The full record is in trace.jsonl.
