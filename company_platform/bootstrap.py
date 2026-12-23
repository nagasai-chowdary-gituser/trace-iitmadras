"""First start only: create the company's own Git repository, database roles and history."""
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from psycopg import sql

from company_platform.migrate import apply_migrations
from company_platform.settings import LOG_DIR, REPO, admin_conn

SEED = Path(__file__).parent / "repo"
HISTORY_MINUTES = 120
SERVICE_ROLES = ["svc_orders", "svc_payments", "svc_shipments", "svc_dashboard"]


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
        git("add", "-A")
        git("commit", "-m", message, when=now - timedelta(days=days))


def seed_database():
    with admin_conn(autocommit=True) as conn:
        if conn.execute("SELECT to_regclass('ops.job_runs')").fetchone()[0]:
            return
        for role, pw in [(r, os.environ["DB_SERVICE_PASSWORD"]) for r in SERVICE_ROLES] + [
                ("agent_ro", os.environ["AGENT_DB_PASSWORD"])]:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(pw)))
        conn.execute("ALTER ROLE agent_ro SET default_transaction_read_only = on")
        conn.execute("ALTER ROLE agent_ro SET statement_timeout = '5s'")
    apply_migrations()
    with admin_conn() as conn:
        conn.execute((Path(__file__).parent / "backfill.sql").read_text(),
                     prepare=False)


def run():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    seed_repo()
    seed_database()
