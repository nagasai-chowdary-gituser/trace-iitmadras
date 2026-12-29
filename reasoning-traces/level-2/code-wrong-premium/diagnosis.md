# Shipment premium calculation multiplied the configured rate by 100

A shipments code change multiplied the configured fractional premium rate by 100, producing premiums at 120% of insured value instead of 1.2%. The first affected run succeeded and wrote incorrect premium values; the delivery dashboard does not use that field.

| | |
|---|---|
| Incident | public-shipments-20261229-032802 |
| Verdict | real incident |
| Domain | framework or application code defect |
| Severity | high |
| Confidence | 94% (high) |
| Evidence check | passed |

## Root cause

Commit ef89781 multiplied the configured fractional premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2% of payment value. [E10] [E12] [E11] [E16] [E21]

- Component: shipments
- Triggering change: ef89781
- Evidence:
  - **E10**: `+ rate = Decimal(config["premium_rate"]) * 100`
  - **E12**: `config/platform.yaml:16: premium_rate: "0.012"`
  - **E11**: `jobs/shipments.py:24: (p["declared_value"] * rate).quantize(Decimal("0.01"))) for p in payments])`
  - **E16**: `2026-12-29T03:28:02Z | 43 | 43 | 43 | 0 | 43 | 2015.79`
  - **E21**: `+ rate = Decimal(config["premium_rate"])`

## Causal chain

1. **shipments**: The configured fractional premium rate was 0.012; the prior implementation used it directly. [E12] [E21]
2. **shipments**: The new implementation multiplies that rate by 100 and applies it to each payment's declared value. [E10] [E11]
3. **public.shipments**: All 43 first-bad shipments retained their payment amounts as insured values but matched the 100-times premium formula rather than the configured-rate formula. [E16]
4. **public.shipments**: The latest 30 rows at the alert-time cutoff all used the inflated rate and had a median premium of 2475.815, matching the alert after rounding. [E29]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-29T03:27:46Z | The last healthy shipment batch used the previous code version and all 36 premiums matched the configured rate. | context | E16 |
| 2026-12-29T03:27:46Z | Commit ef89781 changed how the shipments premium rate is interpreted. | cause | E5 |
| 2026-12-29T03:28:02Z | The first bad shipment batch produced 43 premiums matching the inflated formula. | effect | E16 |
| 2026-12-29T03:28:17Z | The next shipment batch also produced premiums matching the inflated formula. | effect | E16 |

Last good: 2026-12-29T03:27:46Z [E16]. First bad: 2026-12-29T03:28:02Z [E16]

## Downstream impact

- **public.shipments** (observed): At the time of the query, 125 shipment rows had inflated premiums, totaling 364320.80 versus 3643.22 at the configured rate. [E24]
- **delivery_dashboard** (observed): The dashboard continued to run and aggregates parcel counts and insured values, not the incorrect premium field; no dashboard premium corruption is established. [E13] [E2]

## Explanations considered

- **rejected**: An upstream payment or order change inflated the shipment premium inputs. The first bad batch's payment median was lower than the last good batch, and every insured value matched its payment; the premium-to-value formula changed instead. [E16]
- **confirmed**: The shipment calculation changed while its inputs remained normal. The commit added a factor of 100 to the configured fractional rate, and every first-bad row matched the resulting formula. [E10] [E12] [E16]
- **rejected**: An intended shipment mix or documented policy explains the premium increase. The premium-to-insured-value ratio changed uniformly by 100, while the configuration still specifies 0.012 and the earlier implementation used it directly; the available runbook gives no pricing exception. [E16] [E12] [E21] [E18]

## Doubter

Outcome: **survived**. The independently checked premium ratios switch uniformly from the configured 1.2% formula to the 120% formula exactly when the new code version first runs. The code change supplies the matching factor of 100, and the available evidence does not show a better explanation. [E10] [E12] [E36] [E34] [E37] [E33]

- Tested: Mechanism and rival input changes Result: The configuration loader reads platform.yaml directly; the shipment code multiplies its fractional rate by 100. Independent batch checks show the premium-to-insured-value formula changed, so a change in payment size alone cannot explain the result.
- Tested: Timing and competing changes Result: The last healthy batch ran the previous code version; the first bad batch ran ef89781. No other code or database change appears in the relevant change history.
- Tested: Legitimate pricing exception Result: The available calendar and runbook do not document an applicable premium exception; however, they do not independently establish the intended pricing policy.
- Strongest remaining objection: The commit message says to treat the rate as a percentage, but independent confirmation of the intended pricing policy is unavailable; an undocumented policy change cannot be completely excluded.

## Replay proof

Outcome: **confirmed**. [E38]

Run in the isolated sandbox, never on the platform.

| Measure | With the change | Without the change |
|---|---|---|
| shipments: failed runs | 0 of 2 | 0 of 2 |
| shipments: rows per run | 41 | 40 |
| public.shipments.premium: middle value | 3498.95 | 34.95 |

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

- Whether any external consumer used the inflated premiums or charged customers is not established.
- Independent confirmation of the intended pricing policy is not available beyond the configuration and prior implementation.

## Recommended repair (not applied)

Restore the configured fractional premium rate and correct shipment premiums written with the 100-times rate. Confirm the pricing policy and check for external charges before applying.

Sandbox test: works. Risk: medium. The full package, with risks, impact, validation and rollback, is in `approval/package.md`. It waits for a person.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | get_schema | `{"name": "public.shipments"}` | ok |
| E2 | get_job_history | `{"since": "2026-12-28T00:00:00Z", "limit": 40}` | ok |
| E3 | search_logs | `{"pattern": "shipments\|premium", "since": "2026-12-29T00:00:00Z", "order": "newest", "limit": 40}` | ok |
| E4 | get_lineage | `{"name": "public.shipments"}` | ok |
| E5 | list_changes | `{"since": "2026-12-29T03:20:00Z", "limit": 40}` | ok |
| E6 | list_files | `{}` | ok |
| E7 | get_schema | `{}` | ok |
| E8 | search_code | `{"pattern": "premium\|insured_value"}` | ok |
| E9 | run_sql | `{"query": "SELECT shipped_at, count(*) AS n, min(premium) AS min_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, max(premium) A...` | ok |
| E10 | show_change | `{"change": "ef89781"}` | ok |
| E11 | read_file | `{"path": "jobs/shipments.py"}` | ok |
| E12 | read_file | `{"path": "config/platform.yaml"}` | ok |
| E13 | read_file | `{"path": "jobs/delivery_dashboard.py"}` | ok |
| E14 | read_file | `{"path": "jobs/payments.py"}` | ok |
| E15 | list_changes | `{"limit": 40}` | ok |
| E16 | run_sql | `{"query": "SELECT s.shipped_at, count(*) AS n, count(*) FILTER (WHERE s.insured_value = p.amount) AS insured_matches_payment, count(*) FILTER (WHERE s.region = ...` | ok |
| E17 | get_lineage | `{"name": "shipments"}` | ok |
| E18 | read_file | `{"path": "docs/runbook.md"}` | ok |
| E19 | show_change | `{"change": "ef87ecb"}` | ok |
| E20 | show_change | `{"change": "27fd324"}` | ok |
| E21 | show_change | `{"change": "315c0c7"}` | ok |
| E22 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY insured_val...` | ok |
| E23 | run_sql | `{"query": "SELECT d.snapshot_at, count(*) AS regions, sum(d.parcels) AS parcels, sum(d.insured_total) AS insured_total FROM public.delivery_dashboard d WHERE d....` | ok |
| E24 | run_sql | `{"query": "SELECT count(*) AS affected_rows, min(shipped_at) AS first_affected, max(shipped_at) AS last_affected, sum(premium) AS recorded_premium, sum(round(in...` | ok |
| E25 | get_lineage | `{"name": "delivery_dashboard"}` | ok |
| E26 | run_sql | `{"query": "SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY premium) AS median_premium, percentile_cont(0.5) WITHIN GROUP (ORDER BY insured_val...` | ok |
| E27 | run_sql | `{"query": "SELECT shipment_id, payment_id, shipped_at, insured_value, premium FROM public.shipments WHERE shipped_at >= '2026-12-29T03:27:45Z' AND shipped_at < ...` | ok |
| E28 | search_code | `{"pattern": "premium"}` | ok |
| E29 | run_sql | `{"query": "SELECT count(*) AS n, count(*) FILTER (WHERE premium = round(insured_value * 1.2,2)) AS bad_rate_rows, percentile_cont(0.5) WITHIN GROUP (ORDER BY pr...` | ok |
| E30 | run_sql | `{"query": "SELECT at, db_user, command, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 10"}` | ok |
| E31 | read_file | `{"path": "jobs/orders.py", "start": 1, "end": 60}` | ok |
| E32 | search_code | `{"pattern": "(?i)premium\|insurance\|pricing\|rate"}` | ok |
| E33 | list_changes | `{"since": "2026-12-29T03:20:00Z", "limit": 50}` | ok |
| E34 | get_job_history | `{"job": "shipments", "since": "2026-12-29T03:25:00Z", "until": "2026-12-29T03:29:00Z", "limit": 30}` | ok |
| E35 | read_file | `{"path": "config/calendar.yaml"}` | ok |
| E36 | read_file | `{"path": "jobs/common.py"}` | ok |
| E37 | run_sql | `{"query": "SELECT shipped_at, count(*) AS n, count(*) FILTER (WHERE premium = round(insured_value * 0.012, 2)) AS at_configured_rate, count(*) FILTER (WHERE pre...` | ok |
| E38 | replay | `{"undo": "ef89781"}` | ok |
| E39 | get_schema | `{"name": "shipments"}` | ok |
| E40 | get_job_history | `{"job": "shipments", "limit": 5}` | ok |
| E41 | run_sql | `{"query": "SELECT count(*) AS total, count(*) FILTER (WHERE premium = round(insured_value * 1.2, 2) AND premium <> round(insured_value * 0.012, 2)) AS inflated,...` | ok |
| E42 | read_file | `{"path": "db/migrations/001_schema.sql"}` | ok |
| E43 | search_code | `{"pattern": "shipments\|pytest\|schedule"}` | ok |
| E44 | fix_test | `{"changes": 3}` | ok |

Model gpt-6.1-terra, 15 model calls, 31 tool calls, 6 by the doubter, 140,920 tokens, 187.4 s. The full record is in trace.jsonl.
