"""Creates the company's Git repository, database and history, and can rebuild all three from nothing."""
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from psycopg import sql

from company_platform.migrate import apply_migrations
from company_platform.settings import INTERVAL, LOG_DIR, REPO, admin_conn, cycle_lock

SEED = Path(__file__).parent / "repo"
HISTORY_RUNS = 120
SERVICE_ROLES = ["svc_orders", "svc_payments", "svc_shipments", "svc_dashboard"]
ENGINEER = "data_engineer"  # the person behind the workbench: owns the business tables, but is no administrator


def git(*args, when=None):
    env = dict(os.environ)
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when.isoformat()
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, env=env,
                          capture_output=True, text=True).stdout


def seed_repo():
    if (REPO / ".git").exists():
        return
    REPO.mkdir(parents=True, exist_ok=True)
    git("init", "-b", "main")
    git("config", "user.name", "Platform Team")
    git("config", "user.email", "platform-team@example.com")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    # The history is built from the real files, one area at a time.
    steps = [
        (21, "Add database schema and access rules", ["db"]),
        (20, "Add orders and payments jobs", ["jobs/__init__.py", "jobs/common.py", "jobs/orders.py", "jobs/payments.py", "config"]),
        (14, "Add shipments job", ["jobs/shipments.py"]),
        (9, "Add delivery dashboard job", ["jobs/delivery_dashboard.py"]),
        (6, "Publish lineage for all jobs", ["lineage.json"]),
        (2, "Add runbook", ["docs"]),
    ]
    for days, message, paths in steps:
        for p in paths:
            src, dst = SEED / p, REPO / p
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy(src, dst)
        settings = REPO / "config" / "platform.yaml"
        if settings.exists():
            settings.write_text(re.sub(r"every_seconds: \d+", f"every_seconds: {INTERVAL}", settings.read_text()))
        git("add", "-A")
        git("commit", "-m", message, when=now - timedelta(days=days))


def create_roles(conn):
    for role, pw in [(r, os.environ["DB_SERVICE_PASSWORD"]) for r in [*SERVICE_ROLES, ENGINEER]] + [
            ("agent_ro", os.environ["AGENT_DB_PASSWORD"])]:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(pw)))
    conn.execute("ALTER ROLE agent_ro SET default_transaction_read_only = on")
    conn.execute("ALTER ROLE agent_ro SET statement_timeout = '5s'")
    conn.execute(f"ALTER ROLE {ENGINEER} SET statement_timeout = '15s'")
    conn.execute(f"ALTER ROLE {ENGINEER} SET lock_timeout = '10s'")


def give_tables_to_engineer(conn):
    for (table,) in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall():
        conn.execute(sql.SQL("ALTER TABLE {} OWNER TO {}").format(sql.Identifier(table), sql.Identifier(ENGINEER)))
    conn.execute(f"GRANT CREATE ON SCHEMA public TO {ENGINEER}")
    conn.execute(f"GRANT USAGE ON SCHEMA ops TO {ENGINEER}")
    conn.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA ops TO {ENGINEER}")


def empty_database(name):
    """Drop and create the database and its roles."""
    with admin_conn(dbname="postgres", autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        for role in [*SERVICE_ROLES, ENGINEER, "agent_ro"]:
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def seed_database():
    with admin_conn(autocommit=True) as conn:
        if conn.execute("SELECT to_regclass('ops.job_runs')").fetchone()[0]:
            return
        create_roles(conn)
    apply_migrations()
    with admin_conn() as conn:
        script = (Path(__file__).parent / "backfill.sql").read_text()
        conn.execute(script.replace(":interval", str(INTERVAL)).replace(":runs", str(HISTORY_RUNS)), prepare=False)
        give_tables_to_engineer(conn)
        conn.execute("TRUNCATE ops.ddl_audit")  # keep the generator itself out of the audit trail


def _empty(folder):
    for item in folder.iterdir():
        shutil.rmtree(item) if item.is_dir() and not item.is_symlink() else item.unlink()


def rebuild():
    """Throw away the database, logs and Git history, then create them again. No earlier event survives."""
    with cycle_lock():
        empty_database(os.environ["DB_NAME"])
        _empty(REPO)
        _empty(LOG_DIR)
        seed_repo()
        seed_database()


def interval_changed():
    settings = REPO / "config" / "platform.yaml"
    return settings.exists() and f"every_seconds: {INTERVAL}\n" not in settings.read_text()


def engineer_missing():
    """True for a database made before the workbench existed."""
    with admin_conn(dbname="postgres") as conn:
        return not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ENGINEER,)).fetchone()


def run():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if interval_changed() or engineer_missing():  # history made at another pace would give wrong normal ranges
        rebuild()
    seed_repo()
    seed_database()
