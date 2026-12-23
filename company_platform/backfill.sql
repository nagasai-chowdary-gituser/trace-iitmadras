-- Ordinary history, so that normal ranges exist from the first live run.
CREATE TEMP TABLE cycles ON COMMIT DROP AS
SELECT n, now() - make_interval(secs => :interval * (:runs + 1 - n)) AS at, 34 + floor(random() * 12)::int AS cnt
FROM generate_series(1, :runs) n;

INSERT INTO ops.job_runs (job, started_at, finished_at, status, rows_in, rows_out, code_version)
SELECT j.job, c.at + j.off, c.at + j.off + interval '1 second', 'success',
       CASE WHEN j.job = 'orders' THEN 0 ELSE c.cnt END,
       CASE WHEN j.job = 'delivery_dashboard' THEN 4 ELSE c.cnt END, 'backfill'
FROM cycles c
CROSS JOIN (VALUES ('orders', interval '1 second'), ('payments', interval '3 seconds'),
                   ('shipments', interval '7 seconds'), ('delivery_dashboard', interval '9 seconds')) j(job, off)
ORDER BY 2;

INSERT INTO orders (customer_name, customer_email, customer_phone, region, amount, currency, created_at, run_id)
SELECT 'Customer ' || (r.run_id * 100 + n), 'customer' || (r.run_id * 100 + n) || '@example.com',
       '+91-98' || lpad((random() * 99999999)::int::text, 8, '0'),
       (ARRAY['north','south','east','west'])[1 + floor(random() * 4)::int],
       round((200 + random() * 4800)::numeric, 2), 'INR', r.started_at, r.run_id
FROM ops.job_runs r CROSS JOIN LATERAL generate_series(1, r.rows_out) n
WHERE r.job = 'orders' ORDER BY r.run_id;

INSERT INTO payments (order_id, amount, currency, status, paid_at)
SELECT order_id, amount, currency, 'captured', created_at + interval '2 seconds' FROM orders ORDER BY order_id;

INSERT INTO shipments (payment_id, region, insured_value, premium, status, shipped_at)
SELECT p.payment_id, o.region, p.amount, round(p.amount * 0.012, 2), 'dispatched', p.paid_at + interval '4 seconds'
FROM payments p JOIN orders o USING (order_id) ORDER BY p.payment_id;

INSERT INTO delivery_dashboard (snapshot_at, region, parcels, insured_total)
SELECT r.started_at, s.region, count(*), sum(s.insured_value)
FROM ops.job_runs r JOIN shipments s
  ON s.shipped_at > r.started_at - interval '5 minutes' AND s.shipped_at <= r.started_at
WHERE r.job = 'delivery_dashboard' GROUP BY 1, 2 ORDER BY 1;

UPDATE ops.job_runs r SET rows_in = d.parcels
FROM (SELECT snapshot_at, sum(parcels) AS parcels FROM delivery_dashboard GROUP BY 1) d
WHERE r.job = 'delivery_dashboard' AND d.snapshot_at = r.started_at;
