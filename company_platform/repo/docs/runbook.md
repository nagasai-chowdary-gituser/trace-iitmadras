# Runbook

The pipeline runs on the schedule in `config/platform.yaml`: orders, payments, shipments, delivery_dashboard.

- Logs: one file per job. Run history: `ops.job_runs`.
- Schema changes go through `db/migrations` and are applied before the next cycle.
- Database changes made by anyone are recorded in `ops.ddl_audit`.
