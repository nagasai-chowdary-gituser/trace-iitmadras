"""Applies new files from db/migrations in the company repository, in name order."""
from datetime import datetime, timezone

from company_platform.settings import LOG_DIR, REPO, admin_conn


def log(message, level="INFO", service="scheduler"):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(LOG_DIR / f"{service}.log", "a", encoding="utf-8") as fh:
        fh.write(f"{ts} {level} {service} {message}\n")


def apply_migrations():
    with admin_conn() as conn:
        if not conn.execute("SELECT to_regclass('ops.schema_migrations')").fetchone()[0]:
            conn.execute("CREATE SCHEMA IF NOT EXISTS ops")
            conn.execute("CREATE TABLE ops.schema_migrations "
                         "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        done = {r[0] for r in conn.execute("SELECT name FROM ops.schema_migrations")}
        conn.commit()
        for path in sorted((REPO / "db" / "migrations").glob("*.sql")):
            if path.name in done:
                continue
            conn.execute(path.read_text(), prepare=False)
            conn.execute("INSERT INTO ops.schema_migrations (name) VALUES (%s)", (path.name,))
            conn.commit()
            log(f"applied migration {path.name}")
