# Route-planner traffic timeout reduced below normal API latency

Release REL-312 reduced the traffic lookup timeout to 50 ms, below the traffic API's reported 180 ms median latency, and route-planner began falling back to yesterday's travel times. The fallback continued through the final available logs; actual route delays attributable to it have not been verified.

| | |
|---|---|
| Incident | bundle-05 |
| Verdict | real incident |
| Domain | infrastructure or configuration change |
| Severity | medium |
| Confidence | 56% (medium) |
| Evidence check | passed |

## Root cause

REL-312 reduced route-planner's traffic API timeout from 5,000 ms to 50 ms, causing lookups to time out and triggering stale travel-time fallback. [E8] [E5] [E7]

- Component: route-planner
- Triggering change: REL-312
- Evidence:
  - **E8**: `releases.yaml: change_id=REL-312 | applied_at=2026-12-01T14:33:30Z | description=Performance tuning | files=config/route-planner.yaml | diff=timeout_ms: 5000 -> 50`
  - **E5**: `config/route-planner.yaml:3: timeout_ms: 50`
  - **E7**: `services.jsonl:70: 2026-12-01T14:34:04Z error traffic lookup failed: request timed out after 50 ms service=route-planner upstream=traffic-api`
  - **E7**: `services.jsonl:72: 2026-12-01T14:34:06Z info served service=traffic-api p50_ms=180 p99_ms=420 errors=0`

## Causal chain

1. **route-planner**: REL-312 reduced the traffic lookup timeout from 5,000 ms to 50 ms. [E8] [E5]
2. **traffic-api**: Traffic-api continued serving with a reported median latency of 180 ms, exceeding the new timeout. [E10] [E7]
3. **route-planner**: The planner's traffic lookup timed out and it used yesterday's travel times. [E7]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-12-01T14:12:00Z | REL-311 increased the fleet size; it preceded the last observed healthy upstream report. | context | E8 |
| 2026-12-01T14:33:06Z | Last pre-change traffic-api serving report showed normal latency and zero errors; no explicit planner success log is available. | context | E7 |
| 2026-12-01T14:33:30Z | REL-312 reduced timeout_ms from 5000 to 50. | cause | E8 |
| 2026-12-01T14:34:04Z | First recorded traffic lookup timeout at 50 ms. | effect | E7 |
| 2026-12-01T14:34:05Z | Planner reported using yesterday's travel times. | effect | E7 |
| 2026-12-01T14:41:00Z | REL-313 changed log rotation after failures began. | context | E8 |
| 2026-12-01T14:50:00Z | Fallback alert timestamp. | effect | E15 |
| 2026-12-01T14:59:05Z | Fallback remained in use in the last available cycle. | effect | E9 |

Last good: 2026-12-01T14:33:06Z [E7]. First bad: 2026-12-01T14:34:04Z [E7]

## Downstream impact

- **route-planner** (observed): Planning cycles used yesterday's travel times through the end of the available logs. [E7] [E9]
- **route-planner** (inferred): Routes may be late because plans use stale travel times; the ticket reports late evening routes but does not establish attribution. [E7] [E6]

## Explanations considered

- **confirmed**: REL-312 set the client timeout too low for normal traffic-api latency. The 5000-to-50 ms change immediately preceded repeated 50 ms timeouts, while reported upstream median latency was 180 ms. [E8] [E7] [E10]
- **rejected**: A new traffic-api latency or error degradation caused the failures. Reported p50, p99, and errors were unchanged across the transition. [E10]
- **rejected**: Network or authentication failure was the primary cause. The observed errors are 50 ms timeouts matching the changed configuration, and the upstream continued reporting successful serving; individual request traces are unavailable. [E7] [E8]
- **rejected**: The fleet-size increase or logging rotation caused this incident. The fleet change occurred before the healthy pre-incident period, and the logging change occurred after the first failure; their diffs do not alter the traffic timeout. [E8] [E7]

## Doubter

Outcome: **survived**. The observed discontinuity, matching timeout value, and repeated fallback immediately after the configuration change strongly support the diagnosis; no available evidence contradicts it or establishes a better explanation. [E20] [E11] [E19] [E22] [E4]

- Tested: Timing and recurrence Result: The available planner logs contain no lookup failures or fallbacks before REL-312 and 26 of each afterward, through 14:59.
- Tested: Mechanism Result: The release changed the timeout from 5,000 to 50 ms; the first subsequent cycle reports a 50 ms timeout followed by stale travel-time fallback.
- Tested: Competing upstream degradation and other changes Result: Reported upstream latency and errors were unchanged before and after; the other recorded releases changed fleet size earlier and log rotation later.
- Strongest remaining objection: Aggregate traffic-api latency does not establish the latency of the planner's individual requests, and the bundle has neither request traces, planner implementation, explicit pre-change lookup successes, nor a rollback test. A concurrent network problem cannot be ruled out definitively.

## Replay proof

Outcome: **skipped: only files were given, so there is nothing to run**.

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.25 of 0.25 | change, code, data, logs |
| The change fits the start of the incident | 0.15 of 0.15 | the change falls between the last good and the first bad observation |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.15 of 0.15 | 3 rejected with evidence, 0 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | skipped: only files were given, so there is nothing to run |
| Unavailable sources | -0.09 of 0.00 | job history, schema, lineage |

## Missing evidence

- No explicit pre-change successful route-planner lookup is logged; the last good timestamp uses the upstream serving report as a proxy.
- Individual request traces and direct measurements of affected route delays are unavailable.
- No lineage graph or live verification is available in the supplied bundle.
- job history was not available
- schema was not available
- lineage was not available

## Suggested fix (not applied)

Restore the traffic API timeout to the prior 5,000 ms, then verify successful live lookups, fallback cessation, and route freshness; set a measured timeout and guardrails before future tuning.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | search_logs | `{"service": "route-planner", "since": "2026-12-01T14:30:00Z", "until": "2026-12-01T14:51:00Z", "order": "newest", "limit": 30}` | ok |
| E2 | list_files | `{}` | ok |
| E3 | run_sql | `{"query": "SELECT * FROM services LIMIT 3"}` | ok |
| E4 | read_file | `{"path": "releases.yaml"}` | ok |
| E5 | read_file | `{"path": "config/route-planner.yaml"}` | ok |
| E6 | read_file | `{"path": "ticket.md"}` | ok |
| E7 | search_logs | `{"since": "2026-12-01T14:25:00Z", "until": "2026-12-01T14:42:00Z", "order": "oldest", "limit": 100}` | ok |
| E8 | list_changes | `{"limit": 30}` | ok |
| E9 | search_logs | `{"since": "2026-12-01T14:50:00Z", "order": "oldest", "limit": 100}` | ok |
| E10 | run_sql | `{"query": "SELECT CASE WHEN ts < '2026-12-01T14:33:30Z' THEN 'before' ELSE 'after' END AS period, COUNT(*) AS reports, MIN(p50_ms) AS min_p50, MAX(p50_ms) AS ma...` | ok |
| E11 | show_change | `{"change": "REL-312"}` | ok |
| E12 | show_change | `{"change": "REL-311"}` | ok |
| E13 | show_change | `{"change": "REL-313"}` | ok |
| E14 | search_logs | `{"pattern": "success\|recover\|fallback\|travel times\|lookup\|deploy\|timeout\|healthy", "service": "route-planner", "order": "oldest", "limit": 100}` | ok |
| E15 | read_file | `{"path": "alert.json"}` | ok |
| E16 | search_code | `{"pattern": "timeout\|fallback\|traffic\|maintenance\|latency"}` | ok |
| E17 | search_logs | `{"pattern": "timeout\|fallback\|travel times\|lookup\|error", "service": "route-planner", "until": "2026-12-01T14:34:00Z", "order": "oldest", "limit": 100}` | ok |
| E18 | get_schema | `{"name": "services"}` | ok |
| E19 | search_logs | `{"pattern": "error\|warn\|recover\|success", "since": "2026-12-01T14:25:00Z", "until": "2026-12-01T15:00:00Z", "order": "oldest", "limit": 100}` | ok |
| E20 | run_sql | `{"query": "SELECT CASE WHEN ts < '2026-12-01T14:33:30Z' THEN 'before' ELSE 'after' END AS period, COUNT(*) AS planner_logs, SUM(CASE WHEN msg LIKE '%traffic loo...` | ok |
| E21 | run_sql | `{"query": "SELECT service, level, COUNT(*) AS n, MIN(ts) AS first_seen, MAX(ts) AS last_seen FROM services WHERE level IN ('error','warn') GROUP BY service, lev...` | ok |
| E22 | run_sql | `{"query": "SELECT CASE WHEN ts < '2026-12-01T14:33:30Z' THEN 'before' ELSE 'after' END AS period, COUNT(*) AS reports, MIN(p50_ms) AS min_p50, MAX(p50_ms) AS ma...` | ok |

Model gpt-6.1-terra, 11 model calls, 15 tool calls, 7 by the doubter, 88,056 tokens, 67.4 s. The full record is in trace.jsonl.
