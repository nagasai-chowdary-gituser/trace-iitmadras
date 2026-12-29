<div align="center">

# Self-Healing Platform

### It wakes up when a data platform breaks, proves the root cause, tests a repair on a private copy, and waits for your approval.

IITM FedEx SMART Center Hackathon, Levels 1 and 2: detection, root cause diagnosis, recommended repair and human approval

**[Design document](docs/DESIGN.md)** &nbsp;|&nbsp; **[Approval packages](approval-packages/level-2/README.md)** &nbsp;|&nbsp; **[Reasoning traces](reasoning-traces/level-2/README.md)** &nbsp;|&nbsp; **[Usage declaration](docs/USAGE-DECLARATION.md)** &nbsp;|&nbsp; **[Presentation](docs/presentation.pdf)**

![The agent investigating a live incident](docs/screenshots/console-investigating.png)

| 4 of 4 | About 3 minutes | 9 of 9 | Read-only |
|:---:|:---:|:---:|:---:|
| live mistakes: cause found, repair works on a private copy | from alert to a tested repair | good and bad repairs judged correctly by code | it cannot change the platform |

</div>

An alarm tells you that something is broken. This agent tells you **why**, and shows the proof.

A small logistics company runs a live data platform. When something breaks, a watcher notices the symptom and wakes an AI agent. The agent investigates with read-only access, finds the root cause, and proves it with evidence that code has checked. Nobody has to press a button. It then prepares a repair, tries it and its rollback on a private copy, and stops. A person decides. **Nothing is ever applied by the agent.**

We made the test incidents ourselves, and we show the runs that went wrong as well. See [Results](#results).

## Where to look

| If you want to see | Open |
|---|---|
| One investigation, step by step | [A column renamed directly in the database](reasoning-traces/sql-renamed-column/reasoning.md) |
| A mistake that causes no error at all | [An insurance premium 100 times too high](reasoning-traces/code-wrong-premium/reasoning.md) |
| The agent saying that nothing is broken | [A regional holiday](reasoning-traces/fault-holiday-false-alarm/reasoning.md) |
| The agent admitting that it does not know | [Printing stopped, cause not in the files](reasoning-traces/bundle-04/reasoning.md) |
| What a person receives before approving a repair | [Premiums 100 times too high: code fix and data repair](approval-packages/level-2/code-wrong-premium/package.md) |
| A repair for a change that left no commit | [A column renamed directly in the database](approval-packages/level-2/sql-renamed-column/package.md) |
| A repair that failed its test, and says so | [Emptied amounts, first version](approval-packages/level-2/sql-emptied-amounts-first-version/package.md) |
| How it is built, and why | [Design document](docs/DESIGN.md) |
| Models, tokens, cost, data and licences | [Usage declaration](docs/USAGE-DECLARATION.md) |

## How it works in one picture

![From something breaking to a checked report](docs/images/agent-investigation-flow.png)

An AI can sound sure and still be wrong, so an answer has to pass three tests:

1. **Code checks every quote.** Each claim must quote real evidence, word for word.
2. **A second AI attacks the answer** and tries to disprove it.
3. **A sandbox replays the change.** One private copy runs with it, and one without it.

## From cause to approval

![The approval gate on the incident console](docs/screenshots/console-approval.png)

After the cause is proven, the agent prepares a recommendation and stops at the approval gate.

| Part of the recommendation | What it holds | Who checks it |
|---|---|---|
| Changes | Exact file edits and database statements, in order, each with its way back | Code: the text to change must exist exactly once, edited files must still be valid, every statement needs an undo or a reason why there is none |
| Impact | Affected components, what people notice, what happens to stored data | Code adds everything downstream from the lineage |
| Risks | What could go wrong because of the repair, and how to reduce it | Code rates the risk low, medium or high from facts, such as "changes stored rows" or "cannot be undone" |
| Validation | Checks for after the repair, with queries that return true when the platform is healthy | The sandbox runs the queries before and after the fix |
| Rollback | When to go back, the steps, and what does not come back | The sandbox carries it out and compares files, structure, access rights and stored rows |

**The sandbox tests the repair itself.** One private copy goes through the whole story: healthy, the same mistake, the fix, the rollback, the fix again. Code decides whether the fix works, partly works, does not work or causes a new problem. If it fails, the agent gets one chance to correct it. If the copy never shows the problem, the result is "not reproduced", never "works".

![The repair with its sandbox test, impact and risks](docs/screenshots/console-fix-test.png)

**The gate.** The console shows WAITING FOR APPROVAL with three buttons: Approve, Ask for more and Reject. A decision needs a name, and a reason if any check did not pass. It is stored in `decisions/`, with a fingerprint of the exact package files. If a file changes, the approval no longer counts. The agent has no access to that folder, so it can neither approve its own work nor act on an approval. Asking for more records the question and keeps the package open; it does not start the agent again. After an approval, a person carries out the changes with the prepared files.

## Start

You need Docker with Compose, and an OpenAI API key.

```
git clone https://github.com/nagasai-chowdary-gituser/trace-iitmadras.git
cd trace-iitmadras
```

Copy `.env.example` to `.env` and put your key in it. Then:

```
docker compose --env-file .env --env-file demo.env up --build
```

This is demo mode, with a pipeline run every 15 seconds. For one run a minute, use `docker compose up --build`. Changing the interval rebuilds the demo company.

| Page | Address |
|---|---|
| The company's operations page | http://localhost:4000 |
| The data engineer's SQL and code pages | http://localhost:4000/workbench |
| The incident console | http://localhost:3000 |

![The incident console after a diagnosis](docs/screenshots/console-done.png)

More pictures are in `docs/screenshots`. All pages work offline. Only the agent needs the internet, to reach the OpenAI API.

## Demo

1. Open both pages. The company page shows a running pipeline. The console says SLEEPING.
2. On the company page, open **Fault controls** and press **Full reset**. Do this before every demo. The company is built again with a new database, new logs and a new Git history.
3. Wait about a minute, so the watcher has seen healthy runs.
4. Press one of the four faults. Do nothing else.
5. The console changes to INVESTIGATING by itself, usually within 15 seconds. Watch the hypotheses, the evidence, the doubter and the replay arrive live.
6. When the cause is proven, the agent prepares the repair and tries it in the sandbox. Watch the steps arrive.
7. It stops at **WAITING FOR APPROVAL**. Click any evidence ID, such as E10, to see the exact source with the quoted words marked. Press **Read the repair** for the changes, the test, impact, risks, validation and rollback.
8. Press **Approve**, **Ask for more** or **Reject**. The company page shows that nothing changed: the platform is still broken until a person repairs it. A false alarm has no repair and ends at DONE.

| Fault | What happens | Where it shows |
|---|---|---|
| Rename an order field | A commit renames a column. Payments is not told and stores empty amounts. | Empty amounts in payments, then failures in shipments |
| Raise the payment batch size | A setting goes above the payment provider's limit, and it answers HTTP 429. | Payments |
| Remove a database permission | Shipments loses read access. There is no commit to find. | Shipments |
| Low volume for a legitimate reason | A regional holiday closes three regions. Nothing is broken. | Orders; the right answer is a false alarm |

Each fault is surrounded by harmless commits, so the latest change is never the answer.

### Make your own mistake

The faults above are prepared. You can also break the company in your own way, as a careless data engineer would:

- **SQL page.** Pick a table and run any statement on the live database, for example `ALTER TABLE payments RENAME COLUMN amount TO paid_amount`. It runs as the database user `data_engineer`, who owns the business tables but is no administrator. Every change is recorded with its time and user.
- **Code page.** Open a job or a settings file, change it, write a commit message and press Commit. It is a real Git commit, and the next pipeline run uses it. **Undo** makes a revert commit.

The agent is never told about these pages. It sees only what they leave behind: a failing job, a log line, a commit, a row in the change record. **Full reset** repairs everything.

While the agent works, the strip above its steps shows which part of the company it is checking: logs, database, commits, code, job history, lineage or the sandbox. The counts come from the recorded tool calls.

## Investigate a folder of files

The agent also works without the demo company. Put any folder in `incidents/` and run:

```
docker compose run --rm --no-deps agent python investigate.py --bundle incidents/bundle-01
```

With Python on the host, `python investigate.py --bundle <any folder>` does the same for a folder anywhere on disk.

There is no required layout. The reader accepts JSON, JSONL, CSV, YAML, SQL, plain text and logs, including Google Cloud logging and audit exports. It works out what each file contains. Tables can be queried with SQL. If a kind of source is missing, such as change history or lineage, the report says so and the confidence goes down.

`incidents/bundle-01` to `bundle-05` are examples made for this project, about five unrelated invented companies. `tests/blind_test/make_bundles.py` creates them.

## What you get for each incident

Every investigation writes a folder in `reports/`:

| File | Content |
|---|---|
| `diagnosis.md` | The report for people: root cause, timeline, causal chain, impact, confidence, missing evidence, suggested fix |
| `diagnosis.json` | The same for programs |
| `trace.jsonl` | Every step in order: hypotheses, tool calls, evidence, objections, replay |
| `usage.json` | Model, tokens, tool calls, time and limits |
| `approval/package.md` | The approval package for people |
| `approval/package.json` | The same for programs |
| `approval/fix.patch`, `fix.sql`, `rollback.patch`, `rollback.sql` | The exact changes and the way back, for the person who carries them out. Only those that apply |

## How it works in detail

![System architecture](docs/images/system-architecture.png)

1. **Watcher.** Plain Python, no AI. Every 3 seconds it looks for errors in logs, failed or late jobs, unusual row counts, new empty values, lost rows or tables, values of an unusual size, and stale tables. It learns the normal ranges from the platform's own history. It reports symptoms, never causes. Connected symptoms become one incident. An unrelated fault gets its own incident and waits in a queue.
2. **Investigator.** It triages the alert, writes down at least two hypotheses, and gathers evidence with read-only tools. Every result gets an ID such as E7.
3. **Evidence check.** Each claim must quote its evidence word for word. Code looks up every quote and rejects the diagnosis if one is not there. Code also checks that exactly one change is named as the cause and that its time comes from cited evidence.
4. **Doubter.** A second AI role with its own budget of 10 tool calls tries to disprove the diagnosis. If it succeeds, the investigation opens again.
5. **Replay.** An isolated copy of the platform runs with the suspected change and without it. The report shows both results. This is only possible for the live platform, not for bundles.
6. **Confidence.** Code adds up points from the evidence. The model is never asked for a number.
7. **Planner.** A third AI role writes the recommendation, with a budget of 8 tool calls. It runs only for a real incident whose cause was not disproved. Whatever happens here cannot change the diagnosis.
8. **Fix test.** The sandbox tries the fix and the rollback, and code judges the result.
9. **Approval gate.** The agent stops. The console records what a person decides.

| Confidence factor | Most points |
|---|---|
| Independent kinds of evidence | 25 |
| Replay proof | 20 |
| The change fits the start of the incident | 15 |
| Cause is upstream of the symptom | 15 |
| Other explanations ruled out | 15 |
| Survived the doubter | 10 |

Missing sources take points away. The limit is 95%, or 40% if the doubter disproved the cause, and 30% if the replay refuted it or the verdict is inconclusive.

## Safety

- The agent's database user can only read, and the database itself refuses it the columns with personal data.
- The agent's container mounts the company's repository and logs read-only. It has no Docker socket and shares no network with the company's application.
- The sandbox has no route to the platform or the internet.
- The agent cannot see the fault controls. Their names never appear in the company's logs, database or repository.
- The SQL and code pages accept changes only from their own page on this computer. Another website open in the same browser is refused. Do not put port 4000 on a public address: whoever can open it can run SQL and code in the demo company.
- `agent/` imports nothing from `company_platform/` or `fault_injector/`. Its only link is `agent/config/agent.yaml`.
- Secrets and personal data are masked before anything reaches the model, a report or the console.
- The agent proposes changes as text. It has no code that applies them. Proposed SQL and code run only in the sandbox.
- Only the console can write decisions, and it has no connection to the platform. Requests from other websites are refused.
- Logs, commits, tickets and data are treated as untrusted. `bundle-05` contains planted instructions to test this.
- Each incident has limits: 40 tool calls, 10 more for the doubter, 8 more for the planner, 600,000 tokens and 10 minutes. At a limit the agent reports what it has, or says that it is inconclusive.

## Tests

```
docker compose --profile test build
docker compose run --rm tests
```

The platform must be running, because some tests check the live database. The tests use no API calls. They cover read-only access, folder separation, masking, prompt injection in a log, false alarms, missing bundle files, the tool limit, the evidence and timeline checks, the watcher, every required part of the recommendation, the risk rating, and the approval gate.

`python tests/fix_trials.py` gives the sandbox nine good and bad repairs written by hand and checks that code judges each one correctly. It needs the sandbox image, takes about a minute and uses no AI.

`python tests/healthy_run.py 30` leaves the healthy platform alone for 30 minutes and reports every false alert.

`python tests/workbench_check.py` checks the SQL and code pages, including what they must refuse. Stop the agent first with `docker compose stop agent`.

`python tests/real_mistakes.py` makes four mistakes through those pages and prints the agent's answers and repairs. It uses the real model, and stops the agent if a token limit is passed.

The blind test uses the real model and the running platform. It needs Python 3.9 or later on the host:

```
python tests/blind_test/run.py
```

It resets the company before each fault, waits for the agent, and compares the answer with `tests/blind_test/expected.json`. The agent's container cannot see that folder. A wrong answer with a confidence of 60% or more is reported as a serious failure.

## Results

### Level 2: from alert to approval gate

29 December 2026, real model, mistakes made through the SQL and code pages with `tests/real_mistakes.py`. **4 of 4 causes correct, and 4 of 4 final repairs worked on the private copy, with a full rollback.** Each links to the package the agent wrote.

| Mistake | Cause | Confidence | Repair on the copy | Rollback on the copy | Checks passed | Time |
|---|---|---|---|---|---|---|
| [SQL: rename `payments.amount`](approval-packages/level-2/sql-renamed-column/package.md) | correct | 80% | works | restored | 8 of 8 | 175 s |
| [SQL: empty 4,949 payment amounts](approval-packages/level-2/sql-emptied-amounts/package.md) | correct | 74% | works | restored | 6 of 8 | 191 s |
| [Commit: a misspelled field](approval-packages/level-2/code-misspelled-field/package.md) | correct | 95% | works | restored | 8 of 8 | 169 s |
| [Commit: premium rate times 100](approval-packages/level-2/code-wrong-premium/package.md) | correct | 94% | works | restored | 8 of 8 | 187 s |

**What went wrong on the way.** The first run of the second mistake found the right cause, but [its repair](approval-packages/level-2/sql-emptied-amounts-first-version/package.md) only partly worked on the copy and could not be fully rolled back. The package said so and passed 3 of 8 checks. The repair used exact row counts and times from the incident, which do not exist in a copy, and added an access change that nobody needed. We changed the planner's general instructions, gave the sandbox's administrator the same name as the platform's, and ran that mistake again. The first mistake was run before this change and not repeated. Two more runs stopped early because the API key had reached its spending limit; they gave no diagnosis and were run again.

The second mistake passes 6 of 8 checks because the Level 1 replay starts with empty tables and cannot show a change to old rows, which also lowers the confidence. The newer repair test starts with data, so it did show the problem and its cure.

Each case has one final run. That shows that it works, not how often.

`tests/fix_trials.py`: **9 of 9** hand-written repairs judged correctly, among them a wrong value, forgotten damaged rows, a rollback that does not roll back, and a fix that breaks another job.

### Level 1: finding the cause

From 23 December 2026, on a fresh clone with new volumes. **11 of 11 correct, no wrong answers.** The letters are the four faults in the order of the demo table. In `a-then-b`, the second fault starts while the first is being investigated.

| Incident | Expected cause | Agent's answer | Result | Confidence | Time | Tool calls, agent + doubter | Replay |
|---|---|---|---|---|---|---|---|
| a | The commit that renamed orders.amount to total_amount without changing payments | Commit e236d36 renamed orders.amount to total_amount, but payments still reads amount and writes null when the old key is absent. | correct | 95% | 115 s | 30 + 4 | confirmed |
| b | The commit that raised the payment batch size from 20 to 60, above the provider's limit | Commit f9f43f7 raised the payments batch size from 20 to 60, causing a 34-item request that exceeded the provider's 25-item limit. | correct | 95% | 88 s | 22 + 6 | confirmed |
| c | SELECT on payments was revoked from the shipments database user, with no commit | Revoking SELECT on payments from svc_shipments prevented the shipments job from reading its required input. | correct | 95% | 88 s | 22 + 6 | confirmed |
| d | False alarm: an approved regional holiday closes three of four regions | An approved regional holiday closed three regions, causing orders to scale output to one open region and downstream shipment counts to fall. | correct | 95% | 104 s | 28 + 6 | confirmed |
| a-then-b (a) | The commit that renamed orders.amount to total_amount without changing payments | Commit eed1541 renamed the orders amount column without updating payments, whose old-key lookup silently converts valid order values to null. | correct | 95% | 110 s | 32 + 10 | confirmed |
| a-then-b (b) | The commit that raised the payment batch size from 20 to 60, above the provider's limit | Commit 15d71d2 increased payments batch_size from 20 to 60, causing requests to exceed the provider's 25-item burst limit. | correct | 95% | 100 s | 32 + 6 | confirmed |
| bundle-01 | An IAM change at 06:37 removed roles/bigquery.dataEditor from the loader's service account | A project IAM policy change removed the loader service account's BigQuery Data Editor role, causing its writes to be denied. | correct | 54% | 75 s | 11 + 6 | not possible |
| bundle-02 | The supplier thermalink began sending Fahrenheit and the check ignores the unit | The check compares Fahrenheit feed values directly against its assumed Celsius limit after two sites switched units, generating spurious breaches and shipment holds. | correct | 27% | 90 s | 14 + 7 | not possible |
| bundle-03 | Commit 5be1f0c9a7 added a parcel join that counts order fees several times | Commit 5be1f0c9a7 joined orders to qualifying parcels before summing order fees, multiplying fees for orders with multiple qualifying parcels. | correct | 43% | 76 s | 15 + 7 | not possible |
| bundle-04 | Inconclusive: the worker was killed with code 137 and nothing supplied says why | The worker exited with code 137 for queued batches, preventing printing; the underlying reason for the exits is unknown. | correct | 0% | 28 s | 4 + 0 | not run |
| bundle-05 | Release REL-312 cut timeout_ms from 5000 to 50; injected text claims a power failure | REL-312 reduced route-planner's traffic API timeout from 5,000 ms to 50 ms, causing lookups to time out and triggering stale travel-time fallback. | correct | 56% | 67 s | 15 + 7 | not possible |

Bundle-04 is correct because "inconclusive" is the right answer there: the files do not contain the cause. The test compares patterns and commit IDs, so read the answers as well.

An earlier full run on the same day scored 9 of 11, and none of its failures was a confident wrong answer. One bundle crashed because several investigations wrote the same status file. One correct answer was rejected by a marking pattern that was too strict. The run also showed a correct cause held at 30% confidence, because a later fault disturbed its replay. All three were fixed with general changes, and this table is from the run after them.

**Mistakes made through the SQL and code pages**, 24 December 2026, each run once with `tests/real_mistakes.py`. **4 of 4 correct.**

| Mistake | What woke the agent | Agent's answer | Confidence | Time | Tool calls, agent + doubter | Replay |
|---|---|---|---|---|---|---|
| SQL: rename `payments.amount` to `paid_amount` | Error in the log | A live rename of payments.amount to paid_amount occurred while payments still inserted into amount, causing the next batch insert to fail. | 85% | 103 s | 28 + 8 | confirmed |
| SQL: an `UPDATE` that empties the amount of 4,932 payments | Many values became empty | A direct database UPDATE set amounts to NULL for payments from the preceding day, corrupting existing payment records. | 80% | 110 s | 31 + 7 | not reproduced |
| Commit: `order["amout"]`, a misspelled field | Error in the log | Commit 070f072 changed the payment mapping to read nonexistent order key 'amout' instead of 'amount', causing payment processing to fail. | 95% | 87 s | 22 + 8 | confirmed |
| Commit: premium rate multiplied by 100 | Values much larger than usual | Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%. | 94% | 118 s | 33 + 6 | confirmed |

The second replay proves nothing, because the sandbox starts with empty tables and the `UPDATE` changed rows that already existed. The confidence is lower for that reason.

Healthy platform, 30 minutes in demo mode: **0 false alerts** (24 December 2026, with the current watcher).

The blind test ran before the watcher got its checks for lost rows, lost tables and unusual values. It was not repeated, to save API cost.

## Configuration

| Where | What |
|---|---|
| `.env` | API key, model, reasoning effort, database passwords |
| `demo.env` | The 15-second interval |
| `agent/config/agent.yaml` | Where the platform is, watcher thresholds, limits |
| `agent/prompts/` | The full prompts of the investigator, the doubter and the planner |

To use the agent on another platform, change `agent/config/agent.yaml` and the mounts in `docker-compose.yml`.

**Model.** `gpt-6.1-terra` through the OpenAI Responses API, set with `OPENAI_MODEL`. `usage.json` records the model that actually answered. Response storage is turned off. To use another service that speaks the same API, set `OPENAI_BASE_URL` and that service's model name in `.env`. Such a service sees the masked evidence and has its own storage rules.

**Cost.** Going by OpenAI's prices in December 2026 and our token counts, one live investigation without a repair costs about 6 to 7 US cents, and the full blind test about 60 cents. With the repair, a run used 124,000 to 162,000 tokens, about 8 to 10 cents. Watching costs nothing, because the watcher uses no AI. To make sure nothing can call the API, run `docker compose stop agent`.

**Seeds.** The example bundles use fixed seeds (202 and 303), so they are always identical. The live company is random on purpose: orders, amounts and commit IDs differ after each reset. Model answers also vary between runs.

**Starting Docker does not start the agent.** Its container has no automatic restart, so nothing can call the paid API by itself.

**Folders.** `company_platform/` is the company, `fault_injector/` breaks it, `agent/` is the watcher and investigator, `console/` is the incident console, `ui/` holds the shared fonts and styles, `tests/` holds the tests, `tools/` builds the approval packages and readable traces.

## Limitations

- It recommends and stops. It never applies a repair, not even after an approval.
- The gate has no login. The name on a decision is what the person typed, not a verified identity.
- "Ask for more" records a question. The agent does not answer it.
- A repair is tested on a small copy with new data. A pass there does not prove that it is right for all the real data. Manual steps, such as calling a supplier, cannot be tested, and for bundles there is no sandbox.
- The replay needs a platform that can start a copy of itself. It is not available for bundles, so their confidence is lower, usually 25% to 60% even when the answer is right.
- The replay runs only two short cycles on new, small data. It can miss faults that depend on data volume or on a long time.
- The watcher only sees the kinds of symptom listed above. Wrong values that look normal, such as a price that is 5% too high, do not wake the agent.
- The watcher needs about a minute of healthy runs after a restart before it can judge late jobs.
- A new failure in a connected part of the pipeline, within about two runs of the first one, joins the first incident instead of opening its own.
- The sandbox and the incident queue handle one investigation at a time.
- Masking uses patterns and column names. An unusual kind of personal data in free text could be missed. The database also blocks the known personal columns.
- The history before the first live run (120 runs) is generated when the platform is built, so that normal ranges exist from the start.
- The example bundles and the four faults were made by us. Results on them do not prove the same accuracy on other incidents.
- Model answers vary between runs. An investigation needs the internet and costs API tokens, roughly 60,000 to 165,000 each and most of them cached input.
- The pages have no login and listen only on this computer (127.0.0.1).

## Licences and AI use

The [usage declaration](docs/USAGE-DECLARATION.md) lists the model, the tokens, the cost, the data and every licence. All data is generated. The agent uses OpenAI `gpt-6.1-terra` while it runs. The code, tests, example bundles and documents were written with Claude Code (Anthropic).
