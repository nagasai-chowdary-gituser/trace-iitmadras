# Approval package: bundle-05

> **Status: waiting for a person. Nothing has been applied.** Review with care. Not all four checks passed, so confirm the open points before any fix.

| | |
|---|---|
| Incident | bundle-05 |
| Verdict | real incident |
| Severity | medium |
| Confidence, calculated by code | 56% |
| Triggering change | `REL-312` |
| Reasoning trace | [bundle-05](../reasoning-traces/bundle-05/reasoning.md) |
| SHA-256 of trace.jsonl | `b54d7628697280306d6eee2a8ae531841747629d012c6a13ba8b47932da8e609` |

## What happened

Release REL-312 reduced the traffic lookup timeout to 50 ms, below the traffic API's reported 180 ms median latency, and route-planner began falling back to yesterday's travel times. The fallback continued through the final available logs; actual route delays attributable to it have not been verified.

**Root cause:** REL-312 reduced route-planner's traffic API timeout from 5,000 ms to 50 ms, causing lookups to time out and triggering stale travel-time fallback. [E8] [E5] [E7]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | no |
| Confidence is 75% or more | no |

## Proposed fix

Restore the traffic API timeout to the prior 5,000 ms, then verify successful live lookups, fallback cessation, and route freshness; set a measured timeout and guardrails before future tuning.

This fix was **not** tested in the sandbox (replay: skipped: only files were given, so there is nothing to run).

## Risks and impact to consider

- **route-planner** (observed): Planning cycles used yesterday's travel times through the end of the available logs.
- **route-planner** (inferred): Routes may be late because plans use stale travel times; the ticket reports late evening routes but does not establish attribution.
- Strongest objection from the doubter: Aggregate traffic-api latency does not establish the latency of the planner's individual requests, and the bundle has neither request traces, planner implementation, explicit pre-change lookup successes, nor a rollback test. A concurrent network problem cannot be ruled out definitively.

## Still unknown

- No explicit pre-change successful route-planner lookup is logged; the last good timestamp uses the upstream serving report as a proxy.
- Individual request traces and direct measurements of affected route delays are unavailable.
- No lineage graph or live verification is available in the supplied bundle.
- job history was not available
- schema was not available
- lineage was not available

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
