# Approval package: bundle-02

> **Status: waiting for a person. Nothing has been applied.** Review with care. Not all four checks passed, so confirm the open points before any fix.

| | |
|---|---|
| Incident | bundle-02 |
| Verdict | real incident |
| Severity | high |
| Confidence, calculated by code | 27% |
| Triggering change | none identified |
| Reasoning trace | [bundle-02](../reasoning-traces/bundle-02/reasoning.md) |
| SHA-256 of trace.jsonl | `a637eefef4e70e6bf448b201135a99fdc4d4c7d8bcf15fc40564c92f214c6509` |

## What happened

The check compares raw temperatures against 8.0 without using the unit, so two sites' Fahrenheit readings generated apparent breaches and shipment holds. All recorded readings are below 8 °C after conversion, although the limit's unit and actual site temperatures need independent confirmation.

**Root cause:** The check compares Fahrenheit feed values directly against its assumed Celsius limit after two sites switched units, generating spurious breaches and shipment holds. [E3] [E11] [E13]

## Checks before approval

| Check | Result |
|---|---|
| Every quote was found in the evidence | yes |
| The doubter could not disprove it | yes |
| The replay confirmed the cause | no |
| Confidence is 75% or more | no |

## Proposed fix

Confirm the threshold unit and independently verify site temperatures. Normalize supported units to Celsius before comparison and reject or quarantine unknown units; review holds under established food-safety procedures before any release.

This fix was **not** tested in the sandbox (replay: skipped: only files were given, so there is nothing to run).

## Risks and impact to consider

- **shipments** (observed): The log reports that shipments at two of four sites were placed on hold; the ticket reports every shipment from the two affected stores is held.
- **cold-store-c and cold-store-d shipments** (inferred): These are likely the two affected sites, based on the two flagged Fahrenheit readings; the shipment records themselves are not available.
- Strongest objection from the doubter: The supplied SQL specifies 8 degrees but not Celsius, and neither the readings' accuracy nor the actual site temperatures are independently confirmed. The logs report holds but the runtime linkage and shipment records are not independently available.

## Still unknown

- An explicit specification that the 8.0 limit is in Celsius; this is inferred from the earlier Celsius feed and the existing comparison.
- Independent temperature measurements and sensor accuracy checks at the affected stores.
- Firmware deployment or supplier change records explaining the unit switch; no commit ID or database change statement is available.
- Detailed shipment hold records and observations after the supplied logs end on 7 October.
- job history was not available
- schema was not available
- change history was not available
- lineage was not available

## Decision

| Approve, reject or ask for more | Name | Date and time | Comment |
|---|---|---|---|
| | | | |
