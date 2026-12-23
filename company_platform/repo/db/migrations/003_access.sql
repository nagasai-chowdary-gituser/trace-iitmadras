GRANT USAGE ON SCHEMA ops TO svc_orders, svc_payments, svc_shipments, svc_dashboard, agent_ro;
GRANT SELECT, INSERT, UPDATE ON ops.job_runs TO svc_orders, svc_payments, svc_shipments, svc_dashboard;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA ops, public TO svc_orders, svc_payments, svc_shipments, svc_dashboard;
GRANT SELECT, INSERT ON orders TO svc_orders;
GRANT SELECT ON orders TO svc_payments;
GRANT SELECT, INSERT ON payments TO svc_payments;
GRANT SELECT ON payments TO svc_shipments;
GRANT SELECT, INSERT ON shipments TO svc_shipments;
GRANT SELECT ON shipments TO svc_dashboard;
GRANT SELECT, INSERT ON delivery_dashboard TO svc_dashboard;
-- The read-only account never gets customer name, email or phone. New tables stay hidden until granted here.
GRANT SELECT ON payments, shipments, delivery_dashboard, ops.job_runs, ops.schema_migrations TO agent_ro;
GRANT SELECT (order_id, region, amount, currency, created_at, run_id) ON orders TO agent_ro;
