# Unit-unaware cold-chain check flags Fahrenheit readings as too warm

The check compares raw temperatures against 8.0 without using the unit, so two sites' Fahrenheit readings generated apparent breaches and shipment holds. All recorded readings are below 8 °C after conversion, although the limit's unit and actual site temperatures need independent confirmation.

| | |
|---|---|
| Incident | bundle-02 |
| Verdict | real incident |
| Domain | sql or transformation error |
| Severity | high |
| Confidence | 27% (low) |
| Evidence check | passed |

## Root cause

The check compares Fahrenheit feed values directly against its assumed Celsius limit after two sites switched units, generating spurious breaches and shipment holds. [E3] [E11] [E13]

- Component: cold_chain_check
- Triggering change: none identified
- Evidence:
  - **E3**: `transform/cold_chain_check.sql:5: WHERE temperature > 8.0;`
  - **E11**: `feed/supplier_readings.csv:176: 2026-10-06T19:00:00Z,cold-store-c,thermalink,4.2.1,2.2,C,79`
  - **E11**: `feed/supplier_readings.csv:180: 2026-10-06T20:00:00Z,cold-store-c,thermalink,5.0.0,36.1,F,98`
  - **E13**: `2026-10-06T20:00:00Z | cold-store-c | 36.1 | F | 2.28 | 1 | 0`
  - **E13**: `2026-10-06T20:00:00Z | cold-store-d | 36.5 | F | 2.5 | 1 | 0`

## Causal chain

1. **supplier_readings**: Both Thermalink sites' feed readings changed from Celsius under firmware 4.2.1 to Fahrenheit under firmware 5.0.0; the evidence does not establish why. [E10]
2. **cold_chain_check**: The check inserts breaches using a raw numeric threshold without converting or checking the unit. [E3] [E13]
3. **cold_chain_check**: The check reports two sites above the limit and says shipments were placed on hold. [E8]

## Timeline (UTC)

| Time | Event | Role | Evidence |
|---|---|---|---|
| 2026-10-06T19:00:00Z | Last readings before the switch were in Celsius and not flagged. | context | E9 |
| 2026-10-06T20:00:00Z | First observed Fahrenheit readings and firmware 5.0.0 at both Thermalink sites. | context | E11 |
| 2026-10-06T20:00:00Z | Both Fahrenheit readings exceed the raw threshold but convert to below 8 °C. | effect | E13 |
| 2026-10-07T23:00:00Z | The supplied feed still contains Fahrenheit readings for the two affected sites. | effect | E12 |

Last good: 2026-10-06T19:00:00Z [E9]. First bad: 2026-10-06T20:00:00Z [E9]

## Downstream impact

- **shipments** (observed): The log reports that shipments at two of four sites were placed on hold; the ticket reports every shipment from the two affected stores is held. [E8] [E1]
- **cold-store-c and cold-store-d shipments** (inferred): These are likely the two affected sites, based on the two flagged Fahrenheit readings; the shipment records themselves are not available. [E13] [E8]

## Explanations considered

- **rejected**: The recorded temperatures at the affected sites rose above 8 °C. All Fahrenheit readings convert to at most 5.5 °C; this does not independently verify the sensors or physical temperatures. [E12]
- **confirmed**: A unit change exposed a check that compares raw values without conversion. The feed changed to F, the SQL ignores the unit, and converting readings removes all raw breaches. [E3] [E10] [E12] [E13]
- **rejected**: A text or numeric-type comparison problem caused the flags. The affected temperatures are stored as real numbers and their numeric raw comparisons reproduce the flags. [E9]
- **open**: Firmware 5.0.0 caused the unit switch. The firmware and unit changes coincide, but there is no deployment record or vendor documentation establishing causation. [E10]

## Doubter

Outcome: **survived**. The raw-threshold mechanism, per-site unit change, complete hourly data, and error timing all align; no evidence found contradicts the diagnosis or establishes a better explanation. The spurious-breach conclusion remains conditional on the limit being Celsius and the sensor readings being accurate. [E18] [E19] [E17] [E20] [E16] [E15]

- Tested: Mechanism and alternative numeric or missing-unit explanations Result: The feed includes a unit field, but the SQL uses only the raw temperature threshold. Across the feed, only the two Fahrenheit site groups have raw flags, and none exceed 8 after conversion to Celsius (E18, E19, E17).
- Tested: Timing, persistence, and input completeness Result: All 72 hourly groups have four distinct sites; none contradict the predicted change from zero to two raw flags at 20:00 on October 6 (E20). The logs report two sites above the limit from 20:05 through 23:05 the next day (E16).
- Tested: Competing physical failure and downstream impact Result: The ticket reports holds and staff say the doors are shut and compressors sound normal, but neither confirms physical temperatures or the precise hold records (E15).
- Strongest remaining objection: The supplied SQL specifies 8 degrees but not Celsius, and neither the readings' accuracy nor the actual site temperatures are independently confirmed. The logs report holds but the runtime linkage and shipment records are not independently available.

## Replay proof

Outcome: **skipped: only files were given, so there is nothing to run**.

## How the confidence was calculated

| Factor | Points | Why |
|---|---|---|
| Independent kinds of evidence | 0.19 of 0.25 | code, data, logs |
| The change fits the start of the incident | 0.00 of 0.15 | no triggering change was timed |
| Cause is upstream of the symptom | 0.00 of 0.15 | not confirmed by the lineage |
| Other explanations ruled out | 0.10 of 0.15 | 2 rejected with evidence, 1 still open |
| Survived the doubter | 0.10 of 0.10 | survived |
| Replay proof | 0.00 of 0.20 | skipped: only files were given, so there is nothing to run |
| Unavailable sources | -0.12 of 0.00 | job history, schema, change history, lineage |

## Missing evidence

- An explicit specification that the 8.0 limit is in Celsius; this is inferred from the earlier Celsius feed and the existing comparison.
- Independent temperature measurements and sensor accuracy checks at the affected stores.
- Firmware deployment or supplier change records explaining the unit switch; no commit ID or database change statement is available.
- Detailed shipment hold records and observations after the supplied logs end on 7 October.
- job history was not available
- schema was not available
- change history was not available
- lineage was not available

## Suggested fix (not applied)

Confirm the threshold unit and independently verify site temperatures. Normalize supported units to Celsius before comparison and reject or quarantine unknown units; review holds under established food-safety procedures before any release.

## Evidence collected

| ID | Tool | Request | Result |
|---|---|---|---|
| E1 | read_file | `{"path": "ticket.txt"}` | ok |
| E2 | search_logs | `{"pattern": ".*", "order": "oldest", "limit": 100}` | ok |
| E3 | read_file | `{"path": "transform/cold_chain_check.sql"}` | ok |
| E4 | list_files | `{}` | ok |
| E5 | read_file | `{"path": "feed/supplier_readings.csv", "start": 1, "end": 18}` | ok |
| E6 | run_sql | `{"query": "PRAGMA table_info(feed_supplier_readings)"}` | failed |
| E7 | search_logs | `{"pattern": "ERROR", "order": "newest", "limit": 12}` | ok |
| E8 | search_logs | `{"pattern": "2026-10-06 (18\|19\|20\|21):", "order": "oldest", "limit": 20}` | ok |
| E9 | run_sql | `{"query": "SELECT reading_time, site, vendor, sensor_fw, temperature, unit, battery, typeof(temperature) AS temperature_type, temperature > 8.0 AS flagged FROM ...` | ok |
| E10 | run_sql | `{"query": "SELECT site, vendor, sensor_fw, unit, MIN(reading_time) AS first_reading, MAX(reading_time) AS last_reading, COUNT(*) AS n, MIN(temperature) AS min_t...` | ok |
| E11 | read_file | `{"path": "feed/supplier_readings.csv", "start": 169, "end": 190}` | ok |
| E12 | run_sql | `{"query": "SELECT site, unit, COUNT(*) AS n, MIN(reading_time) AS first_reading, MAX(reading_time) AS last_reading, ROUND(MIN(CASE WHEN unit='F' THEN (temperatu...` | ok |
| E13 | run_sql | `{"query": "SELECT reading_time, site, temperature, unit, ROUND((temperature-32)*5.0/9,2) AS temperature_c, temperature > 8.0 AS raw_breach, ((temperature-32)*5....` | ok |
| E14 | search_logs | `{"pattern": "ERROR\|WARN", "order": "oldest", "limit": 35}` | ok |
| E15 | read_file | `{"path": "ticket.txt", "start": 1}` | ok |
| E16 | search_logs | `{"pattern": "ERROR\|WARN", "order": "oldest", "limit": 100}` | ok |
| E17 | run_sql | `{"query": "SELECT site, unit, COUNT(*) AS n, MIN(reading_time) AS first_time, MAX(reading_time) AS last_time, SUM(temperature > 8.0) AS raw_flags, SUM(CASE WHEN...` | ok |
| E18 | read_file | `{"path": "transform/cold_chain_check.sql", "start": 1}` | ok |
| E19 | read_file | `{"path": "feed/supplier_readings.csv", "start": 1, "end": 6}` | ok |
| E20 | run_sql | `{"query": "SELECT COUNT(*) AS total_hours, SUM(CASE WHEN n != 4 OR sites != 4 THEN 1 ELSE 0 END) AS incomplete_or_duplicate_hours, SUM(CASE WHEN (reading_time <...` | ok |
| E21 | search_logs | `{"pattern": ".*", "order": "oldest", "limit": 8}` | ok |

Model gpt-6.1-terra, 11 model calls, 14 tool calls, 7 by the doubter, 88,250 tokens, 90.4 s. The full record is in trace.jsonl.
