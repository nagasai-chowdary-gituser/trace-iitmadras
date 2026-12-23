-- Flags sites that are too warm. Limit is 8 degrees.
INSERT INTO breaches (site, reading_time, temperature)
SELECT site, reading_time, temperature
FROM supplier_readings
WHERE temperature > 8.0;
