# Approved regional holiday reduced shipment volume

An approved holiday closed three of four regions, so orders deliberately scaled down and payments and shipments processed the smaller volume. The low counts are expected; the runs succeeded and the dashboard continued publishing.

| | |
|---|---|
| Incident | shipments-20261223-170951 |
| Verdict | false alarm |
| Domain | other |
| Severity | none |
| Confidence | 95% (high) |
| Evidence check | passed |

## Root cause

An approved regional holiday closed three regions, causing orders to scale output to one open region and downstream shipment counts to fall. [E9] [E11] [E2]

- Component: orders
- Triggering change: 358bec7
- Evidence:
  - **E9**: `commit 358bec7`
  - **E9**: `+ regions: [north, south, east]`
  - **E9**: `+ reason: Regional holiday, approved by regional operations`
  - **E11**: `count = round(random.randint(config["min_per_run"], config["max_per_run"]) * len(regions) / len(REGIONS))`
  - **E2**: `orders.log:14: 2026-12-23T17:09:34Z INFO orders run=497 created 9 orders from 1 open regions`

## Causal chain

1. **orders**: The calendar added an approved holiday for north, south and east on December 23–24. [E9]
2. **orders**: Orders excludes closed regions and scales its generated count by the fraction remaining open; the first low run generated nine from one region. [E11] [E2]
3. **shipments**: Payments captured the reduced orders and shipments dispatched the corresponding payments without dropping rows. [E3] [E2] [E25]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-23T17:09:19Z | The last normal orders run created 42 orders from four open regions. | context | E2 |
| 2026-12-23T17:09:22Z | The last normal shipments run dispatched 42 parcels. | context | E2 |
| 2026-12-23T17:09:24Z | Commit 358bec7 added the approved regional holiday to the calendar. | cause | E9 |
| 2026-12-23T17:09:34Z | The first low orders run created nine orders from one open region. | effect | E2 |
| 2026-12-23T17:09:35Z | Payments and shipments each processed nine rows successfully. | effect | E2 |
| 2026-12-23T17:09:50Z | The next payments and shipments runs each processed 11 rows successfully. | effect | E2 |

Last good: 2026-12-23T17:09:22Z [E1]. First bad: 2026-12-23T17:09:35Z [E1]

## Downstream impact

- **payments** (observed): The first two reduced runs captured nine and 11 payments successfully. [E2]
- **shipments** (observed): The first two reduced runs dispatched nine and 11 parcels successfully, all in west. [E25] [E2]
- **delivery_dashboard** (observed): The dashboard continued publishing four-region snapshots; its five-minute input count was 777 on the first low cycle. [E7] [E16] [E15]

## Explanations considered

- **confirmed**: The low counts reflect the approved regional holiday. The approved closure applies on the alert date, the order generator scales by open regions, and the runs and regional shipment records match. [E9] [E11] [E2] [E25]
- **rejected**: A downstream carrier-label or payment-timeout change independently reduced rows. Those diffs change only a carrier label and provider timeout; the reduced count begins in orders and downstream jobs process all their inputs. [E8] [E10] [E2]
- **rejected**: An unintended calendar configuration excluded eligible regions. The calendar explicitly documents regional-operations approval for the holiday and closed regions, and observed regional output matches it. [E9] [E12] [E25]

## Doubter

Outcome: **survived**. The documented closure, scaling code, timing, observed regional output and downstream matching all support the diagnosis. The lack of independent approval evidence is a remaining uncertainty, not evidence contradicting it. [E9] [E11] [E15] [E31] [E32] [E33] [E34] [E12] [E10] [E8]

- Tested: Mechanism and magnitude Result: The calendar closes three of four regions, and the order generator scales the configured 34–45 range by the open-region fraction, yielding approximately 8–11 orders per run; observed runs produced 9–11.
- Tested: Timing and competing changes Result: The last pre-change run produced 42 orders; subsequent runs produced 9–11. The simultaneous changes altered a payment timeout and carrier label, not order volume.
- Tested: Downstream continuity Result: Across seven post-change runs, payments and shipments each processed 71 inputs and outputs. All 71 post-change payments had matching shipments with consistent regions, and all post-change shipments were dispatched in west.
- Tested: Holiday authorization Result: The calendar identifies regional operations as owner and asserts approval, but no independent approval record was found in the available repository or logs.
- Strongest remaining objection: The approval is asserted in the calendar entry itself, not independently verified; an erroneous or unauthorized closure would make the false-alarm verdict incorrect despite the technically sound mechanism.

## Replay proof

Outcome: **confirmed**. [E35]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| orders: failed runs | 0 of 2 | 0 of 2 |
| orders: rows per run | 10 | 43 |
| shipments: failed runs | 0 of 2 | 0 of 2 |
| shipments: rows per run | 10 | 43 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | orders feeds shipments |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |
| Upper limit | 0.00 of 0.00 | never above 95%, because evidence is not certainty |

## Missing evidence

- The available database role cannot directly read public.orders, so order output was corroborated using job logs and downstream records rather than a direct orders-table query.

## Suggested fix (not applied)

No pipeline repair is indicated. Consider making row-count alert expectations calendar-aware to reduce expected holiday alerts.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_job_history | `{"limit": 40}` | ok |
| E2 | search_logs | `{"pattern": "shipments\|payments\|orders", "order": "newest", "limit": 40}` | ok |
| E3 | get_lineage | `{}` | ok |
| E4 | list_changes | `{"since": "2026-12-23T16:30:00Z", "limit": 50}` | ok |
| E5 | list_files | `{}` | ok |
| E6 | get_schema | `{}` | ok |
| E7 | search_logs | `{"pattern": "region\|config\|deploy\|rollback\|holiday\|clos", "order": "newest", "limit": 100}` | ok |
| E8 | show_change | `{"change": "4dfa51b"}` | ok |
| E9 | show_change | `{"change": "358bec7"}` | ok |
| E10 | show_change | `{"change": "bf2af03"}` | ok |
| E11 | read_file | `{"path": "jobs/orders.py"}` | ok |
| E12 | read_file | `{"path": "config/calendar.yaml"}` | ok |
| E13 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E14 | read_file | `{"path": "jobs/common.py"}` | ok |
| E15 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E16 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E17 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E18 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E19 | run_sql | `{"query": "SELECT 'payments' AS dataset, CASE WHEN paid_at < '2026-12-23T17:09:24Z' THEN 'before' ELSE 'after' END AS period, region, count(*) AS rows FROM publ...` | ok |
| E20 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit WHERE at >= '2026-12-23T17:09:00Z' ORDER BY at DESC"}` | ok |
| E21 | get_job_history | `{"status": "failed", "since": "2026-12-23T17:09:00Z", "limit": 50}` | ok |
| E22 | search_logs | `{"pattern": ".", "level": "ERROR", "since": "2026-12-23T17:09:00Z", "order": "newest", "limit": 50}` | ok |
| E23 | list_changes | `{"path": "config/calendar.yaml", "limit": 30}` | ok |
| E24 | run_sql | `{"query": "SELECT paid_at, region, status, count(*) AS rows FROM public.payments WHERE paid_at >= '2026-12-23T17:09:19Z' GROUP BY paid_at, region, status ORDER ...` | ok |
| E25 | run_sql | `{"query": "SELECT shipped_at, region, status, count(*) AS rows FROM public.shipments WHERE shipped_at >= '2026-12-23T17:09:19Z' GROUP BY shipped_at, region, sta...` | ok |
| E26 | run_sql | `{"query": "SELECT snapshot_at, region, parcels FROM public.delivery_dashboard WHERE snapshot_at >= '2026-12-23T17:09:20Z' ORDER BY snapshot_at, region"}` | ok |
| E27 | search_code | `{"pattern": "watcher\|alert\|row_count\|holiday\|calendar"}` | ok |
| E28 | get_lineage | `{"name": "shipments"}` | ok |
| E29 | search_code | `{"pattern": "(?i)holiday\|closure\|calendar\|approval\|regional operations"}` | ok |
| E30 | search_logs | `{"pattern": "(?i)holiday\|calendar\|approval\|region\|closure", "order": "newest", "limit": 100}` | ok |
| E31 | get_job_history | `{"job": "orders", "limit": 30}` | ok |
| E32 | run_sql | `{"query": "SELECT j.job, j.status, count(*) AS runs, min(j.rows_out) AS min_out, max(j.rows_out) AS max_out, sum(j.rows_in) AS total_in, sum(j.rows_out) AS tota...` | ok |
| E33 | run_sql | `{"query": "SELECT count(*) AS payments_after, count(*) FILTER (WHERE s.payment_id IS NULL) AS payments_without_shipment, count(*) FILTER (WHERE s.payment_id IS ...` | ok |
| E34 | run_sql | `{"query": "SELECT region, count(*) AS shipments, count(*) FILTER (WHERE status <> 'dispatched') AS not_dispatched FROM public.shipments WHERE shipped_at >= '202...` | ok |
| E35 | replay | `{"undo": "358bec7"}` | ok |

Model gpt-6.1-terra, 14 model calls, 28 tool calls, 6 by the doubter, 143,238 tokens, 103.6 s. The full record is in trace.jsonl.
