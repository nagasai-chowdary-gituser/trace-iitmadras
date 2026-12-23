INSERT INTO daily_revenue (day, revenue)
SELECT o.day, SUM(o.fee) AS revenue
FROM orders o
JOIN parcels p ON p.order_ref = o.order_ref
WHERE p.weight_kg > 0
GROUP BY o.day;
