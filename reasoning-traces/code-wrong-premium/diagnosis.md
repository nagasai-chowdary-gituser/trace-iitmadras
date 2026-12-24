# Shipment premiums inflated 100-fold by rate conversion

A shipment-code change multiplied the configured decimal premium rate by 100, producing incorrect premiums while payment amounts and insured values remained comparable. The first affected run wrote 34 inflated premiums; the delivery dashboard aggregates insured value and parcel counts, not premiums.

| | |
|---|---|
| Incident | public-shipments-20261224-113750 |
| Verdict | real incident |
| Domain | framework or application code defect |
| Severity | medium |
| Confidence | 94% (high) |
| Evidence check | passed |

## Root cause

Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%. [E11] [E14] [E13] [E28]

- Component: shipments
- Triggering change: 622f81e
- Evidence:
  - **E11**: `+ rate = Decimal(config["premium_rate"]) * 100`
  - **E14**: `config/platform.yaml:16: premium_rate: "0.012"`
  - **E13**: `jobs/shipments.py:24: (p["declared_value"] * rate).quantize(Decimal("0.01"))) for p in payments])`
  - **E28**: `2026-12-24T11:37:47Z | 34 | 34 | 34 | 111920.06 | 1119.15 | 387.83 | 4880.10`

## Causal chain

1. **public.payments**: The last good and first bad shipment runs received comparable payment amounts, and every shipment's insured value matched its payment. [E28]
2. **shipments**: The changed job multiplied the configured rate by 100 and applied it to the payment's declared value. [E11] [E13] [E14]
3. **public.shipments**: All 34 premiums in the first affected run matched 120% of the payment, inflating the values stored in shipments. [E28] [E17]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-24T11:37:32Z | Last good shipment run: 35 premiums matched the configured 1.2% calculation. | context | E17 |
| 2026-12-24T11:37:40Z | Commit 622f81e changed shipment premium-rate handling. | cause | E5 |
| 2026-12-24T11:37:47Z | First bad shipment run succeeded but all 34 premiums matched 120% of insured value. | effect | E17 |
| 2026-12-24T11:38:02Z | The next shipment run also produced 34 premiums matching 120% of insured value. | effect | E17 |

Last good: 2026-12-24T11:37:32Z [E17]. First bad: 2026-12-24T11:37:47Z [E17]

## Downstream impact

- **public.delivery_dashboard** (observed): Four regional snapshots were published in the first affected second. The dashboard query uses parcel counts and insured values, not premium, so inflated premiums are not reflected in its published measures. [E29] [E18]

## Explanations considered

- **confirmed**: A shipments transformation change inflated premiums despite normal inputs. The commit introduced a 100 multiplier, the configured rate is 0.012, and all first-bad-run premiums match 1.2 times payment amount. [E11] [E14] [E28]
- **rejected**: Upstream payment values caused the premium jump. Payment ranges were comparable across the two runs and all insured values matched their payments, while the premium formula changed. [E28] [E11]
- **rejected**: A documented special cohort or inappropriate baseline explains intended high premiums. The configured rate remained 0.012 and every first-bad-run premium followed the changed 120% calculation; the calendar lists no December closure. [E14] [E16] [E28]

## Doubter

Outcome: **survived**. The code change, deployment timing, stable configured rate and complete before/after formula shift strongly support the diagnosed 100-fold premium calculation defect; the remaining policy and sampling uncertainties do not contradict it. [E11] [E36] [E38] [E24] [E18]

- Tested: Timing and deployment Result: The last pre-change run used ec993a0; the first affected run used 622f81e, seven seconds after the commit.
- Tested: Alternative inputs or earlier failures Result: An independent all-row check found all 4,904 pre-change premiums matched 1.2% of insured value and all 223 post-change premiums matched 120%, within half a cent. This ratio shift cannot be explained by payment-size changes alone.
- Tested: Configuration and intended behavior Result: The configured rate was already 0.012 in the original configuration, and the change history shows no subsequent configuration commit. The runbook contains no pricing-policy justification for the increase.
- Tested: Dashboard impact Result: The dashboard query aggregates parcel count and insured value, not premiums.
- Strongest remaining objection: The commit message suggests a deliberate change to percentage handling, but no independent business pricing policy was found to confirm the intended rate. The watcher's exact last-30 selection also remains unreconciled with the separately calculated median.

## Replay proof

Outcome: **confirmed**. [E40]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| payments: failed runs | 0 of 2 | 0 of 2 |
| payments: rows per run | 37 | 38 |
| shipments: failed runs | 0 of 2 | 0 of 2 |
| shipments: rows per run | 37 | 38 |
| public.shipments.premium: middle value | 2572.06 | 30.24 |

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.19 of 0.25 | change, code, data |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.15 of 0.15 | shipments feeds public.shipments |
| Other explanations ruled out | 0.15 of 0.15 | 2 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.20 of 0.20 | confirmed |

## Missing evidence

- The watcher's exact sampling and ordering convention is unavailable: an independently selected last-30 cohort had a median of 3100.765 rather than the alert's 2948.8. The underlying inflation is independently verified.
- No evidence was checked for consumers outside the published lineage or for actual premium billing.

## Suggested fix (not applied)

Restore use of the configured decimal rate without the 100 multiplier, add a regression test for the premium formula, and assess and correct affected shipment records after validating the intended rate and downstream use.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_schema | `{"name": "public.shipments"}` | ok |
| E2 | get_job_history | `{"since": "2026-12-24T00:00:00Z", "limit": 30}` | ok |
| E3 | search_logs | `{"pattern": "public.shipments\|premium", "since": "2026-12-24T00:00:00Z", "order": "newest", "limit": 40}` | ok |
| E4 | get_lineage | `{"name": "public.shipments"}` | ok |
| E5 | list_changes | `{"since": "2026-12-24T11:30:00Z", "limit": 40}` | ok |
| E6 | list_files | `{}` | ok |
| E7 | get_schema | `{}` | ok |
| E8 | search_logs | `{"pattern": ".", "service": "shipments", "since": "2026-12-24T11:34:00Z", "order": "newest", "limit": 50}` | ok |
| E9 | run_sql | `{"query": "SELECT date_trunc('minute', shipped_at) AS minute, count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_...` | ok |
| E10 | get_lineage | `{"name": "shipments"}` | ok |
| E11 | show_change | `{"change": "622f81e"}` | ok |
| E12 | list_changes | `{"limit": 50}` | ok |
| E13 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E14 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E15 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E16 | read_file | `{"path": "config/calendar.yaml"}` | ok |
| E17 | run_sql | `{"query": "SELECT s.shipped_at, count(*) AS shipments, percentile_cont(0.5) WITHIN GROUP (ORDER BY s.premium) AS median_premium, percentile_cont(0.5) WITHIN GRO...` | ok |
| E18 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E19 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E20 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, min(shipped_at) AS first_shipped, max(shipped_at) AS la...` | ok |
| E21 | run_sql | `{"query": "SELECT s.shipped_at, count(*) AS shipments, count(*) FILTER (WHERE p.amount = s.insured_value) AS payment_matches, count(*) FILTER (WHERE s.premium =...` | ok |
| E22 | run_sql | `{"query": "SELECT snapshot_at, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM public.delivery_dashboard WHERE snapshot_a...` | ok |
| E23 | show_change | `{"change": "ec993a0"}` | ok |
| E24 | show_change | `{"change": "8848f9a"}` | ok |
| E25 | search_logs | `{"pattern": ".", "service": "payments", "since": "2026-12-24T11:37:25Z", "until": "2026-12-24T11:37:50Z", "order": "oldest", "limit": 20}` | ok |
| E26 | get_lineage | `{"name": "delivery_dashboard"}` | ok |
| E27 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, min(shipped_at) AS first_shipped, max(shipped_at) AS la...` | ok |
| E28 | run_sql | `{"query": "SELECT date_trunc('second',s.shipped_at) AS shipped_second, count(*) AS shipments, count(*) FILTER (WHERE p.amount = s.insured_value) AS payment_matc...` | ok |
| E29 | run_sql | `{"query": "SELECT date_trunc('second',snapshot_at) AS snapshot_second, count(*) AS regions, sum(parcels) AS parcels, sum(insured_total) AS insured_total FROM pu...` | ok |
| E30 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:37:25Z", "until": "2026-12-24T11:37:50Z", "limit": 10}` | ok |
| E31 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_disc(0.5) WITHIN GROUP (ORDER BY premium) AS...` | ok |
| E32 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_disc(0.5) WITHIN GROUP (ORDER BY premium) AS...` | ok |
| E33 | search_code | `{"pattern": "watcher\|value_size\|premium_rate\|premium"}` | ok |
| E34 | list_changes | `{"since": "2026-12-24T11:00:00Z", "limit": 50}` | ok |
| E35 | search_code | `{"pattern": "premium\|insurance\|rate\|percentage"}` | ok |
| E36 | get_job_history | `{"job": "shipments", "since": "2026-12-24T11:36:00Z", "until": "2026-12-24T11:39:00Z", "limit": 30}` | ok |
| E37 | list_files | `{"folder": "docs"}` | ok |
| E38 | run_sql | `{"query": "SELECT CASE WHEN shipped_at < '2026-12-24 11:37:40+00' THEN 'before change' ELSE 'after change' END AS period, count(*) AS n, count(*) FILTER (WHERE ...` | ok |
| E39 | list_changes | `{"path": "config/platform.yaml", "limit": 20}` | ok |
| E40 | replay | `{"undo": "622f81e"}` | ok |

Model gpt-6.1-terra, 14 model calls, 33 tool calls, 6 by the doubter, 136,163 tokens, 117.5 s. The full record is in trace.jsonl.
