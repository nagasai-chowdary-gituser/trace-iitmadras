# Orders amount rename caused null payments and blocked shipments

An orders schema migration renamed amount to total_amount without updating the payments reader, which silently wrote null amounts for valid orders. The first 20 bad payments produced the 67% alert, and shipment processing subsequently failed on missing declared values.

| | |
|---|---|
| Incident | public-payments-20261223-171251 |
| Verdict | real incident |
| Domain | schema or data contract change |
| Severity | high |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

Commit eed1541 renamed the orders amount column without updating payments, whose old-key lookup silently converts valid order values to null. [E11] [E14] [E18]

- Component: orders
- Triggering change: eed1541
- Evidence:
  - **E11**: `+ALTER TABLE orders RENAME COLUMN amount TO total_amount;`
  - **E14**: `jobs/payments.py:23: amount = order.get("amount")`
  - **E14**: `jobs/payments.py:27: "amount": float(amount) if amount is not None else None,`
  - **E18**: `497 | 38 | 38 | 0 | 38 | 0 | 2026-12-23T17:12:49Z | 2026-12-23T17:12:50Z`

## Causal chain

1. **orders**: The orders migration renamed amount to total_amount, while the orders job was updated to write the new field. [E11] [E5]
2. **public.orders**: Orders still had valid amounts: all 38 orders in the first affected run had total_amount populated. [E7] [E18]
3. **payments**: Payments selected the renamed order fields but looked up the old amount key and converted its absence to null; it sent that value to the provider and inserted it into payments. [E14]
4. **public.payments**: The first bad batch produced 20 nulls among the last 30 payments, matching the reported 67% rate. [E21] [E29]
5. **shipments**: Shipments uses payment amount as declared value and fails the entire batch if any declared value is missing. [E17] [E19]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:12:35Z | Last good payments run began; all 35 matched order and payment amounts were present and matched. | context | E18 |
| 2026-12-23T17:12:37Z | Commit eed1541 introduced the orders column rename migration and changed the orders writer. | cause | E11 |
| 2026-12-23T17:12:49Z | The orders column rename was applied in the database. | effect | E5 |
| 2026-12-23T17:12:50Z | The first bad payments batch contained 20 null amounts. | effect | E21 |
| 2026-12-23T17:12:51Z | Shipments run 499 failed for all 38 parcels because declared values were missing. | effect | E19 |
| 2026-12-23T17:13:06Z | Shipments run 503 failed for 76 parcels, showing that the backlog had grown. | effect | E19 |

Last good: 2026-12-23T17:12:35Z [E18]. First bad: 2026-12-23T17:12:50Z [E18]

## Downstream impact

- **shipments** (observed): Shipment runs failed; a read-only query found 119 unshipped payments, all with missing amounts. [E19] [E30]
- **delivery_dashboard** (inferred): The dashboard continues publishing historical shipment snapshots, but cannot include shipments blocked by this incident. [E24] [E25] [E19]
- **payment_provider_api** (inferred): The payments job sends null amounts to the provider; actual provider-side charge and settlement effects have not been verified. [E14]

## Explanations considered

- **confirmed**: The orders schema rename broke the payments transformation. The migration renamed the field while the payments code still reads the old name, and matched data shows the first affected orders have values but their payments do not. [E11] [E14] [E18]
- **rejected**: Order input or provider response was already missing the amount. All 38 first-bad orders had amounts; the payments job takes the amount from the order before calling the provider and does not use the provider response to populate the inserted amount. [E18] [E14]
- **rejected**: The nulls are intended or the reported 67% is a faulty calculation. The reconstructed sample has 20 nulls in 30 rows; valid order amounts became null and shipments failed. [E29] [E18] [E19]
- **rejected**: The concurrent timeout or carrier-label change caused the nulls. Those changes only adjusted provider timeout and the shipment carrier label; the stale field lookup directly explains the observed nulls. [E12] [E13] [E14] [E18]

## Doubter

Outcome: **survived**. The schema change precedes a sharp, complete break in payment amounts; joined order values and the stale-key lookup directly explain it. The later provider failure cannot explain nulls that began earlier. [E33] [E37] [E14] [E40] [E38]

- Tested: Timing and matched order values Result: Across all available payments, none of 4,908 before the rename had null amounts, while all 160 afterward did; every affected payment matched an order with a populated amount.
- Tested: Mechanism and competing initial changes Result: The reader selects all order columns but looks up the old key and maps its absence to null. The concurrent changes only altered provider timeout and carrier label.
- Tested: Later provider failure as a rival cause Result: A later batch-size increase to 60 preceded an HTTP 429 at 17:13:50, nearly a minute after the first nulls. It is a separate payment-processing issue, not an explanation for the original alert.
- Strongest remaining objection: The data and code support the local null-writing mechanism, but they do not establish actual provider-side charges or settlement. A later configuration change also caused a separate provider rate-limit failure that the diagnosis does not discuss.

## Replay proof

Outcome: **confirmed**. [E43]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 40 | 41 |
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 40 | 41 |
| shipments: failed runs | 2 of 2 (cannot calculate insurance premium for 79 of 79 parcels: declared value is missing) | 0 of 2 |
| public.payments.amount: empty values | 100% | 0% |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs, schema |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | orders feeds public.payments |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

- Provider-side charge records and settlement outcomes for affected orders have not been checked.
- The exact time of the 119-payment backlog query was not included in its result.

## Suggested fix (not applied)

Pause further affected payment processing, then update payments to use the renamed field or coordinate a compatible rollback; add non-null validation and schema-contract tests. Reconcile provider charges before repairing affected payment amounts from orders and safely retrying shipment processing.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"since": "2026-12-23T00:00:00Z", "limit": 30}` | ok |
| E2 | search_logs | `{"pattern": "payments\|amount\|null_rate", "since": "2026-12-23T15:00:00Z", "order": "newest", "limit": 60}` | ok |
| E3 | get_lineage | `{"name": "public.payments"}` | ok |
| E4 | get_schema | `{"name": "public.payments"}` | ok |
| E5 | list_changes | `{"since": "2026-12-23T17:00:00Z", "limit": 40}` | ok |
| E6 | list_files | `{}` | ok |
| E7 | get_schema | `{"name": "public.orders"}` | ok |
| E8 | get_lineage | `{"name": "payments"}` | ok |
| E9 | search_logs | `{"pattern": ".*", "service": "orders", "since": "2026-12-23T17:11:40Z", "order": "newest", "limit": 40}` | ok |
| E10 | run_sql | `{"query": "SELECT status, count(*) AS rows, count(*) FILTER (WHERE amount IS NULL) AS null_amounts, min(paid_at) AS earliest, max(paid_at) AS latest FROM public...` | ok |
| E11 | show_change | `{"change": "eed1541"}` | ok |
| E12 | show_change | `{"change": "eafe46b"}` | ok |
| E13 | show_change | `{"change": "1fecec7"}` | ok |
| E14 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E15 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E16 | read_file | `{"path": "jobs/common.py"}` | ok |
| E17 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E18 | run_sql | `{"query": "SELECT o.run_id, count(*) AS rows, count(o.total_amount) AS orders_with_amount, count(p.amount) AS payments_with_amount, count(*) FILTER (WHERE p.amo...` | ok |
| E19 | search_logs | `{"pattern": ".*", "service": "shipments", "since": "2026-12-23T17:12:30Z", "order": "newest", "limit": 30}` | ok |
| E20 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E21 | run_sql | `{"query": "SELECT o.run_id, p.paid_at, count(*) AS payments, count(*) FILTER (WHERE p.amount IS NULL) AS null_amounts FROM public.orders o JOIN public.payments ...` | ok |
| E22 | run_sql | `{"query": "SELECT count(*) AS total_rows, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM public.payments WHERE paid_at <= '2026...` | ok |
| E23 | search_logs | `{"pattern": "provider\|charge\|HTTP\|timeout", "since": "2026-12-23T17:12:30Z", "order": "newest", "limit": 50}` | ok |
| E24 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E25 | search_logs | `{"pattern": ".*", "service": "delivery_dashboard", "since": "2026-12-23T17:12:30Z", "order": "newest", "limit": 30}` | ok |
| E26 | get_schema | `{"name": "public.delivery_dashboard"}` | ok |
| E27 | get_job_history | `{"job": "payments", "until": "2026-12-23T17:12:50Z", "limit": 30}` | ok |
| E28 | list_changes | `{"limit": 30}` | ok |
| E29 | run_sql | `{"query": "SELECT count(*) AS total_rows, count(*) FILTER (WHERE amount IS NULL) AS null_amounts FROM (SELECT amount FROM public.payments WHERE paid_at < '2026-...` | ok |
| E30 | run_sql | `{"query": "SELECT count(*) AS unshipped_payments, count(*) FILTER (WHERE p.amount IS NULL) AS missing_amount FROM public.payments p LEFT JOIN public.shipments s...` | ok |
| E31 | get_lineage | `{"name": "orders"}` | ok |
| E32 | get_schema | `{"name": "ops.ddl_audit"}` | ok |
| E33 | run_sql | `{"query": "SELECT CASE WHEN paid_at < '2026-12-23T17:12:49Z' THEN 'before rename' ELSE 'after rename' END AS period, count(*) AS payments, count(*) FILTER (WHER...` | ok |
| E34 | search_code | `{"pattern": "INSERT INTO payments\|UPDATE payments\|to_payment\|CREATE TRIGGER\|CREATE RULE"}` | ok |
| E35 | get_job_history | `{"job": "payments", "since": "2026-12-23T17:11:00Z", "until": "2026-12-23T17:14:00Z", "limit": 30}` | ok |
| E36 | show_change | `{"change": "1471ce4"}` | ok |
| E37 | run_sql | `{"query": "SELECT CASE WHEN p.paid_at < '2026-12-23T17:12:49Z' THEN 'before rename' ELSE 'after rename' END AS period, count(*) AS payments, count(*) FILTER (WH...` | ok |
| E38 | search_logs | `{"pattern": "provider\|HTTP\|timeout\|rate.limit", "since": "2026-12-23T17:12:30Z", "until": "2026-12-23T17:14:00Z", "order": "oldest", "limit": 40}` | ok |
| E39 | list_changes | `{"since": "2026-12-23T17:12:30Z", "limit": 20}` | ok |
| E40 | show_change | `{"change": "15d71d2"}` | ok |
| E41 | search_code | `{"pattern": "burst limit\|rate_limited\|/v1/charges\|request had"}` | ok |
| E42 | show_change | `{"change": "d190120"}` | ok |
| E43 | replay | `{"undo": "eed1541"}` | ok |

Model gpt-6.1-terra, 13 model calls, 32 tool calls, 10 by the doubter, 125,350 tokens, 110.2 s. The full record is in trace.jsonl.
