# Reasoning traces

**Level 2, with tested repairs, is in [level-2](level-2/README.md).** This page is Level 1.

Fifteen real investigations by the agent. The recorded content is unedited. Open `reasoning.md` in a folder to follow one step by step.

The names starting with `fault`, `both` and `bundle` are the blind test of 23 December 2026. The names starting with `sql` and `code` are mistakes made through the company's SQL and code pages on 24 December 2026.

| Investigation | Verdict | Confidence | Root cause | Time | Tool calls, agent + doubter | Tokens |
|---|---|---|---|---|---|---|
| [sql-renamed-column](sql-renamed-column/reasoning.md) | real incident | 85% | A live rename of payments.amount to paid_amount occurred while payments still inserted into amount, causing the next batch insert to fail. | 103 s | 28 + 8 | 127,202 |
| [sql-emptied-amounts](sql-emptied-amounts/reasoning.md) | real incident | 80% | A direct database UPDATE set amounts to NULL for payments from the preceding day, corrupting existing payment records. | 110 s | 31 + 7 | 113,676 |
| [code-misspelled-field](code-misspelled-field/reasoning.md) | real incident | 95% | Commit 070f072 changed the payment mapping to read nonexistent order key 'amout' instead of 'amount', causing payment processing to fail. | 87 s | 22 + 8 | 110,115 |
| [code-wrong-premium](code-wrong-premium/reasoning.md) | real incident | 94% | Commit 622f81e multiplied the already-decimal premium rate by 100, causing shipments to calculate premiums at 120% instead of 1.2%. | 118 s | 33 + 6 | 136,163 |
| [fault-renamed-field](fault-renamed-field/reasoning.md) | real incident | 95% | Commit e236d36 renamed orders.amount to total_amount, but payments still reads amount and writes null when the old key is absent. | 115 s | 30 + 4 | 124,690 |
| [fault-batch-size](fault-batch-size/reasoning.md) | real incident | 95% | Commit f9f43f7 raised the payments batch size from 20 to 60, causing a 34-item request that exceeded the provider's 25-item limit. | 88 s | 22 + 6 | 95,996 |
| [fault-lost-permission](fault-lost-permission/reasoning.md) | real incident | 95% | Revoking SELECT on payments from svc_shipments prevented the shipments job from reading its required input. | 88 s | 22 + 6 | 86,245 |
| [fault-holiday-false-alarm](fault-holiday-false-alarm/reasoning.md) | false alarm | 95% | An approved regional holiday closed three regions, causing orders to scale output to one open region and downstream shipment counts to fall. | 104 s | 28 + 6 | 143,238 |
| [both-renamed-field](both-renamed-field/reasoning.md) | real incident | 95% | Commit eed1541 renamed the orders amount column without updating payments, whose old-key lookup silently converts valid order values to null. | 110 s | 32 + 10 | 125,350 |
| [both-batch-size](both-batch-size/reasoning.md) | real incident | 95% | Commit 15d71d2 increased payments batch_size from 20 to 60, causing requests to exceed the provider's 25-item burst limit. | 100 s | 32 + 6 | 151,359 |
| [bundle-01](bundle-01/reasoning.md) | real incident | 54% | A project IAM policy change removed the loader service account's BigQuery Data Editor role, causing its writes to be denied. | 75 s | 11 + 6 | 82,568 |
| [bundle-02](bundle-02/reasoning.md) | real incident | 27% | The check compares Fahrenheit feed values directly against its assumed Celsius limit after two sites switched units, generating spurious breaches and shipment holds. | 90 s | 14 + 7 | 88,250 |
| [bundle-03](bundle-03/reasoning.md) | real incident | 43% | Commit 5be1f0c9a7 joined orders to qualifying parcels before summing order fees, multiplying fees for orders with multiple qualifying parcels. | 76 s | 15 + 7 | 65,694 |
| [bundle-04](bundle-04/reasoning.md) | inconclusive | 0% | The worker exited with code 137 for queued batches, preventing printing; the underlying reason for the exits is unknown. | 28 s | 4 + 0 | 25,278 |
| [bundle-05](bundle-05/reasoning.md) | real incident | 56% | REL-312 reduced route-planner's traffic API timeout from 5,000 ms to 50 ms, causing lookups to time out and triggering stale travel-time fallback. | 67 s | 15 + 7 | 88,056 |

| File | Content |
|---|---|
| `reasoning.md` | The steps in order, for people |
| `trace.jsonl` | The original record, with the full content of every piece of evidence |
| `diagnosis.md`, `diagnosis.json` | The final report |
| `usage.json` | Model, tokens, tool calls, time and limits |
