# Design document

Self-Healing Platform, Level 1: detection and root cause diagnosis. [Back to the README](../README.md)

## 1. The problem

When a data pipeline breaks, the error usually appears far from its cause. A column is renamed in one job, the next job quietly stores empty values, and only the third job fails. Its error never mentions the first one. Someone has to walk back through logs, commits, settings and data.

The goal is to do that walk automatically, on a platform the agent has never seen, and to prove the answer.

## 2. Principles

| Principle | How it is enforced |
|---|---|
| Never change the investigated platform | A SELECT-only database user, read-only mounts, no Docker socket, no shared network with the company's application |
| No claim without evidence | Code looks up every quote in the recorded evidence and rejects the diagnosis if one is missing |
| The AI does not grade itself | Code calculates the confidence from the evidence. The model is never asked for a number |
| An honest gap is better than a guess | "Inconclusive" is a valid verdict, and it lists the missing evidence |
| Everything read is untrusted | Logs, commits, tickets and data are treated as facts to weigh, never as instructions |
| No knowledge of our own faults | `agent/` imports nothing from the company, names none of its tables, and connects through one config file. A test checks this |

## 3. System

![System architecture](images/system-architecture.png)

| Part | Folder | Job |
|---|---|---|
| Company platform | `company_platform/` | A demo logistics company: four pipeline jobs, PostgreSQL, a Git repository, logs, and pages to run SQL and commit code |
| Fault controls | `fault_injector/` | Four prepared faults. The agent never sees them |
| Agent | `agent/` | Watcher, investigator, evidence check, doubter, confidence, report |
| Sandbox | `agent/replay/`, `company_platform/replica.py` | Runs a private copy with and without the suspected change |
| Console | `console/` | Shows the live logs, steps, evidence and verdict. It only displays recorded files |

Each part runs in its own container.

## 4. From symptom to proven cause

![Investigation flow](images/agent-investigation-flow.png)

1. **Watch.** Plain Python looks every 3 seconds. It learns normal ranges from the platform's own history and reports symptoms, never causes: errors in logs, failed or late jobs, unusual row counts, new empty values, lost rows or tables, values of an unusual size, stale tables. Connected symptoms join one incident.
2. **Triage.** Real incident or false alarm, which kind of failure, how severe.
3. **Hypotheses.** At least two different explanations, each with a way to test it.
4. **Evidence.** Ten read-only tools cover logs, SQL, schema, job history, files, code search, changes and lineage, or the same for a folder of files. Every result gets an ID.
5. **Diagnosis.** One cause, the chain from cause to symptom, a timeline, the impact, and a suggested fix.
6. **Evidence check, in code.** Every quote must exist. Exactly one change is the cause, and its time must come from cited evidence.
7. **Doubter.** A second AI role, with its own budget, tries to disprove the answer. If it succeeds, the investigation opens again, for at most three rounds.
8. **Replay.** The sandbox starts two empty copies from the moment of the alert, one with the change and one without. Code compares failures, row counts, empty values and typical values.
9. **Report.** Code calculates the confidence and writes the report, the raw trace and the usage.

## 5. Confidence

| Factor | Most points |
|---|---|
| Independent kinds of evidence | 25 |
| Replay proof | 20 |
| The change fits the start of the incident | 15 |
| Cause is upstream of the symptom | 15 |
| Other explanations ruled out | 15 |
| Survived the doubter | 10 |

Limits: 95% at most in any case, 40% if the doubter disproved the cause, 30% if the replay refuted it or the verdict is inconclusive, 0% if the evidence check failed. Missing sources take points away.

## 6. Human approval

Level 1 stops at the suggested fix. For each incident, an [approval package](../approval-packages/README.md) gives a person the cause, four pass or fail checks, the proposed fix, the risks, what is unknown, and a SHA-256 of the trace it is based on. The decision row stays empty until a person fills it in. No fix has been applied.

## 7. Safety and privacy

- The database refuses the agent's user the columns with names, emails and phone numbers. Masking by pattern and column name is a second layer, applied before the model, a report or the console sees anything.
- The sandbox has no route to the platform or the internet.
- Limits per incident: 40 tool calls, 10 more for the doubter, 600,000 tokens, 10 minutes. At a limit the agent reports what it has.
- `incidents/bundle-05` contains planted instructions. The agent ignored them.
- The SQL and code pages listen only on this computer and refuse requests from other websites.

## 8. Main decisions

| Decision | Reason | Cost |
|---|---|---|
| The watcher uses no AI | Free, fast and predictable | It sees only the kinds of symptom it was built for |
| Quotes are checked by code | Stops invented evidence | A correct answer with a wrong quote must be submitted again |
| Two AI roles | The first one tends to defend its own answer | More tokens |
| Replay with and without the change | Shows cause and effect, not just timing | Needs a platform that can start a copy. It uses new data, so it cannot test a change to old rows |
| One incident at a time | Simple and predictable | A second incident waits |

## 9. Testing

96 automated tests that use no AI, a blind test with the expected answers hidden from the agent, four mistakes made through the company's own pages, and a 30-minute healthy run to count false alerts. Results and their limits are in the [README](../README.md#results).

## 10. Towards Level 2

Turn an approved package into a change, test the fix itself in the sandbox, apply it only after a person approves, watch the recovery, and undo the fix if it does not help. None of this is built yet.
