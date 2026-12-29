# Approval packages

**Level 2, with tested repairs, is in [level-2](level-2/README.md).** This page is Level 1.

The agent never applies a fix. For each incident it hands a person what they need to decide: the cause, the proof, the proposed fix, the risks, and what is still unknown.

`tools/make_packages.py` builds these files from the agent's recorded reports, without AI. The decision row at the end of each file is empty on purpose: no fix has been approved or applied.

| Package | Confidence | What the person is asked |
|---|---|---|
| [sql-renamed-column](sql-renamed-column.md) | 85% | Review and decide on the proposed fix. All four checks passed. |
| [sql-emptied-amounts](sql-emptied-amounts.md) | 80% | Review with care. Not all four checks passed, so confirm the open points before any fix. |
| [code-misspelled-field](code-misspelled-field.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [code-wrong-premium](code-wrong-premium.md) | 94% | Review and decide on the proposed fix. All four checks passed. |
| [fault-renamed-field](fault-renamed-field.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [fault-batch-size](fault-batch-size.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [fault-lost-permission](fault-lost-permission.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [fault-holiday-false-alarm](fault-holiday-false-alarm.md) | 95% | Close as a false alarm. No change is needed. |
| [both-renamed-field](both-renamed-field.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [both-batch-size](both-batch-size.md) | 95% | Review and decide on the proposed fix. All four checks passed. |
| [bundle-01](bundle-01.md) | 54% | Review with care. Not all four checks passed, so confirm the open points before any fix. |
| [bundle-02](bundle-02.md) | 27% | Review with care. Not all four checks passed, so confirm the open points before any fix. |
| [bundle-03](bundle-03.md) | 43% | Review with care. Not all four checks passed, so confirm the open points before any fix. |
| [bundle-04](bundle-04.md) | 0% | Do not approve a fix. Collect the missing evidence first. |
| [bundle-05](bundle-05.md) | 56% | Review with care. Not all four checks passed, so confirm the open points before any fix. |
