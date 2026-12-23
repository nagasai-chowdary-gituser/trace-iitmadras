CREATE TABLE ops.job_runs (
  run_id bigserial PRIMARY KEY,
  job text NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status text NOT NULL,
  rows_in integer,
  rows_out integer,
  error text,
  code_version text
);
CREATE INDEX ON ops.job_runs (job, started_at DESC);
