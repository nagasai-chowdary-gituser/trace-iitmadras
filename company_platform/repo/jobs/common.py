"""Shared helpers: configuration, logging, database access and run history."""
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import yaml
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = Path(os.environ.get("PLATFORM_LOG_DIR", "/var/log/platform"))


def load_config():
    return yaml.safe_load((ROOT / "config" / "platform.yaml").read_text())


def load_calendar():
    return yaml.safe_load((ROOT / "config" / "calendar.yaml").read_text())


def code_version():
    return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


class Run:
    def __init__(self, job, conn, run_id):
        self.job, self.conn, self.run_id = job, conn, run_id
        self.rows_in = self.rows_out = 0

    def log(self, message, level="INFO"):
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(LOG_DIR / f"{self.job}.log", "a", encoding="utf-8") as fh:
            fh.write(f"{ts} {level} {self.job} run={self.run_id} {message}\n")


@contextmanager
def job_run(job, role):
    conn = psycopg.connect(host=os.environ["DB_HOST"], dbname=os.environ["DB_NAME"], user=role,
                           password=os.environ["DB_SERVICE_PASSWORD"], row_factory=dict_row, autocommit=True)
    with conn:
        run_id = conn.execute(
            "INSERT INTO ops.job_runs (job, status, code_version) VALUES (%s, 'running', %s) RETURNING run_id",
            (job, code_version())).fetchone()["run_id"]
        run = Run(job, conn, run_id)
        run.log("started")
        status, error = "success", None
        try:
            yield run
        except Exception as exc:
            status, error = "failed", str(exc).strip()
            run.log(error, "ERROR")
        conn.execute("UPDATE ops.job_runs SET finished_at = now(), status = %s, rows_in = %s, rows_out = %s, "
                     "error = %s WHERE run_id = %s", (status, run.rows_in, run.rows_out, error, run_id))
        run.log(f"finished status={status} rows_in={run.rows_in} rows_out={run.rows_out}")
    if error:
        sys.exit(1)
