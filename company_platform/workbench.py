"""The data engineer's workbench: run SQL on the live database and commit changes to the pipeline code.

Nothing here is staged. The statement really runs, the commit is really used by the next pipeline run, and both leave
the traces any company would have: a row in the database's change audit, a log line, a commit.
Only for this computer: every change needs a local address and a header that another website cannot send.
"""
import datetime as dt
import os
import subprocess
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from company_platform.bootstrap import ENGINEER
from company_platform.migrate import log
from company_platform.settings import REPO, admin_conn, cycle_lock

EDITABLE = ("jobs/*.py", "config/*.yaml")
AUTHOR = "Data Engineer"
SHOWN = 200


def from_this_page(x_workbench: str = Header("")):
    if x_workbench != "1":
        raise HTTPException(403, "Changes are accepted only from the workbench page.")


router = APIRouter()
guard = [Depends(from_this_page)]


@router.get("/workbench")
def page():
    return FileResponse(Path(__file__).parent / "web" / "workbench.html", headers={"Cache-Control": "no-cache"})


# --- SQL -----------------------------------------------------------------------------------------------
class Query(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)


def engineer_conn():
    return psycopg.connect(host=os.environ["DB_HOST"], dbname=os.environ["DB_NAME"], user=ENGINEER,
                           password=os.environ["DB_SERVICE_PASSWORD"], connect_timeout=5)


def record(statement, command, began):
    """Structure changes are audited by the database itself. Data changes are added here."""
    with admin_conn() as conn:
        conn.execute("INSERT INTO ops.ddl_audit (db_user, command, statement) SELECT %(u)s, %(c)s, %(s)s WHERE NOT EXISTS "
                     "(SELECT 1 FROM ops.ddl_audit WHERE db_user = %(u)s AND statement = %(s)s AND at >= %(t)s)",
                     {"u": ENGINEER, "c": command, "s": statement, "t": began})


def cell(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, dt.datetime) else str(value)


@router.post("/api/sql", dependencies=guard)
def run_sql(query: Query):
    statement = query.sql.strip()
    try:
        with engineer_conn() as conn:
            began = conn.execute("SELECT clock_timestamp()").fetchone()[0]
            cursor = conn.execute(statement, prepare=True)  # a prepared statement can only be one statement
            columns = [c.name for c in cursor.description or []]
            rows = [[cell(v) for v in r] for r in cursor.fetchmany(SHOWN)] if columns else []
            command, count = cursor.statusmessage or "", cursor.rowcount
            changed = conn.execute("SELECT pg_current_xact_id_if_assigned() IS NOT NULL").fetchone()[0]
    except psycopg.Error as exc:
        text = exc.diag.message_primary or str(exc).strip()
        if isinstance(exc, psycopg.errors.SyntaxError) and "multiple commands" in text:
            raise HTTPException(400, "Run one statement at a time.")
        # A mistyped statement in a query window is not a platform failure, so it is a warning.
        log(f"statement by {ENGINEER} was refused: {type(exc).__name__}", "WARNING", "database")
        where = f" (at character {exc.diag.statement_position})" if exc.diag.statement_position else ""
        raise HTTPException(400, "\n".join(filter(None, [text + where, exc.diag.message_detail, exc.diag.message_hint])))
    if changed:
        word = command.split()[0] if command else "SQL"
        record(statement, word, began)
        log(f"{ENGINEER} ran {word}" + (f", {count} rows" if count >= 0 else ""), "INFO", "database")
    return {"command": command, "changed": changed, "columns": columns, "rows": rows, "count": count, "shown": SHOWN}


@router.get("/api/tables")
def tables():
    with admin_conn() as conn:
        found = {}
        for table, column, kind in conn.execute(
                "SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_class c "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
                "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p') ORDER BY c.oid, a.attnum"):
            found.setdefault(table, []).append({"name": column, "type": kind})
        changes = conn.execute("SELECT at, db_user, statement FROM ops.ddl_audit ORDER BY at DESC LIMIT 12").fetchall()
    return {"tables": [{"name": t, "columns": c} for t, c in found.items()],
            "changes": [{"at": at, "user": user, "statement": text} for at, user, text in changes]}


# --- code ----------------------------------------------------------------------------------------------
class Change(BaseModel):
    path: str
    content: str = Field(max_length=200_000)
    message: str = Field(min_length=1, max_length=200)
    base: str  # the content version the editor started from


class Undo(BaseModel):
    commit: str = Field(pattern="^[0-9a-f]{7,40}$")


def git(*args):
    done = subprocess.run(["git", "-C", str(REPO), "-c", f"user.name={AUTHOR}", "-c", "user.email=data-engineer@example.com", *args],
                          capture_output=True, text=True)
    if done.returncode:
        raise HTTPException(409, (done.stderr or done.stdout).strip()[:300])
    return done.stdout


def editable():
    return {p.relative_to(REPO).as_posix(): p for pattern in EDITABLE for p in sorted(REPO.glob(pattern))
            if p.name != "__init__.py" and p.is_file() and not p.is_symlink()}


def version(path):
    return git("hash-object", str(path)).strip()


@router.get("/api/code")
def code():
    fields = [line.split("\x1f") for line in git("log", "-n", "15", "--format=%h%x1f%aI%x1f%an%x1f%s%x1f%b%x1e").split("\x1e")]
    commits = [{"id": f[0].strip(), "at": f[1], "author": f[2], "message": f[3], "body": f[4]} for f in fields if len(f) == 5]
    undone = " ".join(c["body"] for c in commits)
    return {"files": [{"path": n, "version": version(p), "content": p.read_text(encoding="utf-8")} for n, p in editable().items()],
            "commits": [{**{k: c[k] for k in ("id", "at", "author", "message")},
                         "can_undo": c["author"] == AUTHOR and not c["message"].startswith("Revert ") and c["id"] not in undone}
                        for c in commits]}


@router.post("/api/code", dependencies=guard)
def commit(change: Change):
    message = " ".join(change.message.split())
    if not message:
        raise HTTPException(400, "Write a commit message.")
    with cycle_lock():  # like every release: never halfway through a pipeline run
        path = editable().get(change.path)
        if not path:
            raise HTTPException(404, "This file cannot be edited here.")
        if version(path) != change.base:
            raise HTTPException(409, "This file changed after you opened it. Reload it first.")
        content = change.content.replace("\r\n", "\n").rstrip("\n") + "\n"
        if content == path.read_text(encoding="utf-8"):
            raise HTTPException(400, "Nothing changed in this file.")
        path.write_text(content, encoding="utf-8")
        git("commit", "-m", message, "--", change.path)
        return {"commit": git("rev-parse", "--short", "HEAD").strip()}


@router.post("/api/code/undo", dependencies=guard)
def undo(target: Undo):
    with cycle_lock():
        try:
            git("revert", "--no-edit", target.commit)
        except HTTPException:
            subprocess.run(["git", "-C", str(REPO), "revert", "--abort"], capture_output=True)
            raise HTTPException(409, "A later change touches the same lines. Undo that one first, or use Full reset.")
        return {"commit": git("rev-parse", "--short", "HEAD").strip()}
