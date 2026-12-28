"""Builds a private, throwaway copy of the platform and runs it with and without one change.

Used only inside the sandbox container. It has its own Postgres, starts from an empty database, creates its own
orders and never connects to the real platform. Reads a plan from standard input:
{"undo": {"commit": "..."} or {"statement": index}, "statements": [{"statement": "..."}], "state": commit to start from}
With "fix" in the plan, a proposed fix and its rollback are tried instead: see trial.py.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SOURCE = Path(os.environ.get("SOURCE_REPO", "/company/repo"))
WORK = Path("/work")
CYCLES = 2
PAUSE = 2  # seconds between runs, so the copy does not hit limits that the real schedule would not


def emit(kind, **data):
    print(json.dumps({"type": kind, **data}, default=str), flush=True)


def flat(text):
    return " ".join(text.split()).rstrip(";").lower()


def prepare(plan, skip):
    """Runs in a child process whose environment points at the copy."""
    from company_platform.bootstrap import create_roles, empty_database
    from company_platform.migrate import apply_migrations
    from company_platform.settings import REPO, admin_conn
    empty_database(os.environ["DB_NAME"])
    with admin_conn(autocommit=True) as conn:
        create_roles(conn)
    apply_migrations()
    from_files = {flat(p.read_text()) for p in SOURCE.glob("db/migrations/*.sql")}
    with admin_conn(autocommit=True) as conn:
        for n, item in enumerate(plan["statements"]):
            if n != skip and flat(item["statement"]) not in from_files:
                conn.execute(item["statement"], prepare=False)


def measure():
    from company_platform.settings import admin_conn
    from psycopg import sql
    jobs, nulls, middles = {}, {}, {}
    with admin_conn() as conn:
        for job, runs, failed, rows, error in conn.execute(
                "SELECT job, count(*), count(*) FILTER (WHERE status <> 'success'), round(avg(rows_out)), max(error) "
                "FROM ops.job_runs GROUP BY job"):
            jobs[job] = {"runs": runs, "failed": failed, "rows": int(rows or 0), "error": error}
        for table, column in conn.execute("SELECT table_name, column_name FROM information_schema.columns "
                                          "WHERE table_schema = 'public' AND is_nullable = 'YES'").fetchall():
            total, empty = conn.execute(sql.SQL("SELECT count(*), count(*) FILTER (WHERE {c} IS NULL) FROM {t}").format(
                c=sql.Identifier(column), t=sql.Identifier(table))).fetchone()
            if total:
                nulls[f"public.{table}.{column}"] = round(empty / total, 3)
        for table, column in conn.execute("SELECT table_name, column_name FROM information_schema.columns "
                                          "WHERE table_schema = 'public' AND data_type IN ('numeric', 'real', 'double precision')").fetchall():
            middle = conn.execute(sql.SQL("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY {c}::float) FROM {t}").format(
                c=sql.Identifier(column), t=sql.Identifier(table))).fetchone()[0]
            if middle is not None:
                middles[f"public.{table}.{column}"] = float(f"{middle:.6g}")
    print(json.dumps({"jobs": jobs, "nulls": nulls, "middles": middles}))


def variant(name, title, plan, undo):
    repo, logs = WORK / name / "repo", WORK / name / "logs"
    shutil.rmtree(WORK / name, ignore_errors=True)
    logs.mkdir(parents=True)
    shutil.copytree(SOURCE, repo)
    env = {**os.environ, "PLATFORM_REPO": str(repo), "PLATFORM_LOG_DIR": str(logs)}
    if plan.get("state"):
        subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-f", plan["state"]], check=True, capture_output=True, text=True)
    if undo and "commit" in undo:
        done = subprocess.run(["git", "-C", str(repo), "revert", "--no-commit", undo["commit"]], capture_output=True, text=True)
        if done.returncode:
            raise RuntimeError(f"the change could not be undone cleanly: {done.stderr.strip()[:200]}")
        emit("step", message=f"{title}: undid commit {undo['commit'][:7]} in the copy")
    skip = undo.get("statement") if undo else None
    if skip is not None:
        emit("step", message=f"{title}: left out the statement {' '.join(plan['statements'][skip]['statement'].split())[:120]}")

    def child(*args, **kw):
        return subprocess.run([sys.executable, "-m", "company_platform.replica", *args], env=env, text=True,
                              capture_output=True, check=True, **kw).stdout

    child("prepare", str(-1 if skip is None else skip), input=json.dumps(plan))
    emit("step", message=f"{title}: built an empty database")
    jobs = json.loads((repo / "lineage.json").read_text())["jobs"]
    for cycle in range(1, CYCLES + 1):
        time.sleep(PAUSE)
        for job in jobs:
            subprocess.run([sys.executable, "-m", job["code"].removesuffix(".py").replace("/", ".")], cwd=repo, env=env,
                           capture_output=True, timeout=60)
        emit("step", message=f"{title}: pipeline run {cycle} of {CYCLES} finished")
    return json.loads(child("measure"))


def wait_for_provider():
    """The stand-in provider needs a moment after the sandbox starts."""
    for attempt in range(40):
        try:
            return urllib.request.urlopen("http://127.0.0.1:4100/docs", timeout=5).close()
        except OSError:
            if attempt == 39:
                raise
            time.sleep(0.5)


def main():
    if sys.argv[1:2] == ["prepare"]:
        return prepare(json.load(sys.stdin), int(sys.argv[2]))
    if sys.argv[1:2] == ["measure"]:
        return measure()
    if sys.argv[1:2] == ["trial"]:
        from company_platform.trial import child_main
        return child_main(sys.argv[2])
    try:
        plan = json.load(sys.stdin)
        wait_for_provider()
        if "fix" in plan:
            from company_platform.trial import trial
            return trial(plan)
        before = variant("with", "With the change", plan, None)
        after = variant("without", "Without the change", plan, plan["undo"])
        emit("result", before=before, after=after)
    except subprocess.CalledProcessError as exc:
        emit("error", message=(exc.stderr or str(exc)).strip().splitlines()[-1][:300])
    except Exception as exc:
        emit("error", message=str(exc)[:300])


if __name__ == "__main__":
    main()
