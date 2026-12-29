"""Tries a proposed fix, and its rollback, on a private throwaway copy of the platform.

Used only inside the sandbox container, through company_platform.replica. One copy goes through the whole story:
healthy, then the bad change, then the fix, then the rollback of the fix. It never connects to the real platform.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

from company_platform.replica import CYCLES, PAUSE, SOURCE, WORK, emit, prepare


# --- steps that run in a child process whose environment points at the copy -----------------------------------
def run_statements(items):
    """How many rows each statement changed, or None where that means nothing."""
    from company_platform.settings import admin_conn
    counts = []
    for text in items:
        with admin_conn(autocommit=True) as conn:
            done = conn.execute(text, prepare=False)
            writes = (done.statusmessage or "").split(" ")[0] in ("INSERT", "UPDATE", "DELETE", "MERGE", "SELECT")
            counts.append(done.rowcount if writes else None)
    return counts


def run_checks(queries):
    """Each query must return one true value when all is well. They run read-only."""
    from company_platform.settings import admin_conn
    out = []
    for query in queries:
        try:
            with admin_conn(options="-c statement_timeout=5000") as conn:
                conn.read_only = True
                row = conn.execute(query, prepare=False).fetchone()
            out.append(str(row[0]) if row else "no rows")
        except Exception as exc:
            out.append(f"error: {str(exc).strip().splitlines()[0][:200]}")
    return out


def rows_now():
    from company_platform.settings import admin_conn
    from psycopg import sql
    with admin_conn() as conn:
        names = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").fetchall()
        marker = conn.execute("SELECT txid_current(), clock_timestamp()").fetchone()
        return {"rows": {f"public.{t}": conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(t))).fetchone()[0] for t, in names},
                "marker": [marker[0], marker[1].isoformat()]}


def measure(marker):
    """What the pipeline did since the marker, and what is stored in total."""
    from company_platform.settings import admin_conn
    from psycopg import sql
    txid, since = marker
    jobs, new, stored, middles = {}, {}, {}, {}
    with admin_conn() as conn:
        for job, status, rows, error in conn.execute(
                "SELECT job, status, rows_out, error FROM ops.job_runs WHERE started_at >= %s ORDER BY run_id", (since,)):
            j = jobs.setdefault(job, {"runs": 0, "failed": 0, "error": None})
            j.update(runs=j["runs"] + 1, failed=j["failed"] + (status != "success"), rows=int(rows or 0),
                     last_failed=status != "success", error=error or j["error"])
        for table, column, kind, empty_allowed in conn.execute(
                "SELECT table_name, column_name, data_type, is_nullable = 'YES' FROM information_schema.columns "
                "WHERE table_schema = 'public'").fetchall():
            name, t, c = f"public.{table}.{column}", sql.Identifier(table), sql.Identifier(column)
            recent = sql.SQL("xmin::text::bigint >= {}").format(sql.Literal(txid))
            if empty_allowed:
                counts = conn.execute(sql.SQL("SELECT count(*), count(*) FILTER (WHERE {c} IS NULL), count(*) FILTER (WHERE {r}), "
                                              "count(*) FILTER (WHERE {r} AND {c} IS NULL) FROM {t}").format(c=c, r=recent, t=t)).fetchone()
                stored[name] = round(counts[1] / counts[0], 3) if counts[0] else None
                new[name] = round(counts[3] / counts[2], 3) if counts[2] else None
            if kind in ("numeric", "real", "double precision"):
                middles[name] = [float(f"{m:.6g}") if m is not None else None for m in conn.execute(sql.SQL(
                    "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY {c}::float) FILTER (WHERE {r}), "
                    "percentile_cont(0.5) WITHIN GROUP (ORDER BY {c}::float) FROM {t}").format(c=c, r=recent, t=t)).fetchone()]
    return {"jobs": jobs, "new_empty": new, "stored_empty": stored, "middles": middles}


def picture():
    """Everything a rollback has to bring back: files, structure with access rights, and stored rows."""
    from company_platform.settings import REPO, admin_conn
    from psycopg import sql
    files = {p.relative_to(REPO).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in REPO.rglob("*")
             if p.is_file() and not {".git", "__pycache__"} & set(p.relative_to(REPO).parts)}
    structure, data = {}, {}
    with admin_conn() as conn:
        def note(prefix, query):
            for name, value in conn.execute(query):
                structure[f"{prefix} {name}"] = str(value)
        note("column", "SELECT c.oid::regclass || '.' || a.attname, format_type(a.atttypid, a.atttypmod) || a.attnotnull || "
             "coalesce(pg_get_expr(d.adbin, d.adrelid), '') || coalesce(a.attacl::text, '') FROM pg_class c "
             "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum "
             "WHERE c.relkind IN ('r','p','v','m') AND c.relnamespace::regnamespace::text NOT IN ('pg_catalog','information_schema','pg_toast')")
        note("access", "SELECT c.oid::regclass::text, (SELECT string_agg(x, ' ' ORDER BY x) FROM (SELECT grantee::regrole || ':' || privilege_type AS x "
             "FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner)))) g) FROM pg_class c WHERE c.relkind IN ('r','p','v','m') "
             "AND c.relnamespace::regnamespace::text NOT IN ('pg_catalog','information_schema','pg_toast')")
        note("rule", "SELECT conrelid::regclass || '.' || conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid <> 0 AND connamespace::regnamespace::text NOT IN ('pg_catalog','information_schema')")
        note("index", "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname NOT IN ('pg_catalog','information_schema','pg_toast')")
        note("function", "SELECT oid::regprocedure::text, md5(prosrc) FROM pg_proc WHERE pronamespace::regnamespace::text NOT IN ('pg_catalog','information_schema')")
        note("user", "SELECT rolname, rolcanlogin::text || rolsuper || coalesce(rolconfig::text, '') FROM pg_roles WHERE rolname NOT LIKE 'pg\\_%'")
        for t, in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall():
            data[f"public.{t}"] = conn.execute(sql.SQL(
                "SELECT md5(coalesce(string_agg(j, '' ORDER BY j), '')) FROM (SELECT to_jsonb(x)::text AS j FROM {} x) r").format(sql.Identifier(t))).fetchone()[0]
    return {"files": files, "structure": structure, "data": data}


CHILD = {"statements": run_statements, "checks": run_checks, "rows": rows_now, "measure": measure, "picture": picture}


def child_main(action):
    argument = json.load(sys.stdin)
    if action == "build":
        return prepare(argument, -1)
    if action == "migrate":
        from company_platform.migrate import apply_migrations
        return apply_migrations()
    done = CHILD[action](*([] if argument is None else [argument]))
    print(json.dumps(done, default=str))


# --- the copy ----------------------------------------------------------------------------------------------------
class Copy:
    def __init__(self, plan):
        self.repo, logs = WORK / "trial" / "repo", WORK / "trial" / "logs"
        shutil.rmtree(WORK / "trial", ignore_errors=True)
        logs.mkdir(parents=True)
        shutil.copytree(SOURCE, self.repo)
        self.plan, self.fix = plan, plan["fix"]
        self.env = {**os.environ, "PLATFORM_REPO": str(self.repo), "PLATFORM_LOG_DIR": str(logs)}
        self.git("checkout", "-q", "-f", plan["state"])

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout

    def child(self, action, argument=None):
        done = subprocess.run([sys.executable, "-m", "company_platform.replica", "trial", action], env=self.env, text=True,
                              capture_output=True, input=json.dumps(argument, default=str), timeout=60)
        if done.returncode:
            raise RuntimeError((done.stderr.strip().splitlines() or ["the step failed"])[-1][:300])
        return json.loads(done.stdout) if done.stdout.strip() else None

    def cycles(self, title):
        """Returns the middle values that each run wrote."""
        by_run = []
        for n in range(1, CYCLES + 1):
            began = self.child("rows")["marker"]
            time.sleep(PAUSE)
            self.child("migrate")
            for job in json.loads((self.repo / "lineage.json").read_text())["jobs"]:
                subprocess.run([sys.executable, "-m", job["code"].removesuffix(".py").replace("/", ".")], cwd=self.repo, env=self.env,
                               capture_output=True, timeout=60)
            emit("step", message=f"{title}: pipeline run {n} of {CYCLES} finished")
            by_run.append({column: middle for column, (middle, _) in self.measure(began)["middles"].items()})
        return by_run

    def measure(self, marker):
        found = self.child("measure", marker)
        for job in json.loads((self.repo / "lineage.json").read_text())["jobs"]:
            found["jobs"].setdefault(job["name"], {"runs": CYCLES, "failed": CYCLES, "rows": 0, "last_failed": True, "error": "crashed before it recorded a run"})
        return found

    # --- the bad change ---
    def healthy(self):
        """The copy as it was before the bad change, with some data in it. False if that state cannot be built."""
        undo, statements = self.plan.get("undo"), self.plan["statements"]
        self.later = []
        if undo and "commit" in undo:
            try:
                self.git("revert", "--no-commit", undo["commit"])
            except subprocess.CalledProcessError:
                self.git("reset", "-q", "--hard", self.plan["state"])
                undo = None
                emit("step", message="The bad change cannot be separated from later ones, so there is no healthy state to compare with")
        elif undo:
            statements, self.later = statements[:undo["statement"]], statements[undo["statement"]:]
        self.child("build", {"statements": statements})
        return bool(undo)

    def bad_change(self):
        self.git("reset", "-q", "--hard", self.plan["state"])
        self.child("migrate")
        self.child("statements", [s["statement"] for s in self.later])

    # --- the fix ---
    def path(self, name):
        target = (self.repo / name).resolve()
        if not target.is_relative_to(self.repo.resolve()) or ".git" in target.relative_to(self.repo.resolve()).parts:
            raise RuntimeError("the fix names a file outside the repository")
        return target

    def edit(self, back):
        """back: put the old text back, in reverse order."""
        for e in reversed(self.fix["files"]) if back else self.fix["files"]:
            old, new = (e["new_text"], e["old_text"]) if back else (e["old_text"], e["new_text"])
            target = self.path(e["path"])
            text = target.read_bytes().decode("utf-8") if target.is_file() else ""
            if e["old_text"] == "":  # a new file
                if back:
                    target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(new.encode())
                continue
            place = text.find(old) if not back else e["at"]
            if place < 0 or not text.startswith(old, place):
                raise RuntimeError(f"the text to change is not in {e['path']}")
            e["at"] = place
            target.write_bytes((text[:place] + new + text[place + len(old):]).encode())

    def apply(self):
        self.edit(back=False)
        counts = self.child("statements", [s["statement"] for s in self.fix["statements"]])
        self.child("migrate")
        return counts

    def roll_back(self):
        self.child("statements", [s["rollback"] for s in reversed(self.fix["statements"]) if s.get("rollback")])
        self.edit(back=True)


def differences(before, after, parts):
    return sorted(name for part in parts for name in set(before[part]) | set(after[part]) if before[part].get(name) != after[part].get(name))[:8]


def trial(plan):
    copy = Copy(plan)
    out = {"healthy": None, "rollback": {}}
    seeded = copy.healthy()
    start = copy.child("rows")
    if seeded:
        emit("step", message="Built a healthy copy from before the bad change")
        runs = copy.cycles("Before the bad change")
        out["healthy"] = copy.measure(start["marker"])
        # Tells values that are steady from those that grow with every run, such as totals.
        out["healthy"]["middle_by_run"] = {c: [r.get(c) for r in runs] for c in runs[0]}
        start = copy.child("rows")
        copy.bad_change()
        emit("step", message="Made the same bad change in the copy")
    changed = copy.child("rows")
    copy.cycles("With the problem")
    out["broken"] = copy.measure(start["marker"])
    out["checks_before"] = copy.child("checks", plan.get("checks", []))
    before = copy.child("picture")
    waiting = copy.child("rows")
    out["rows_changed"] = copy.apply()
    emit("step", message="Applied the proposed fix in the copy")
    copy.roll_back()
    after = copy.child("picture")
    out["rollback"] = {"not_restored": differences(before, after, ("files", "structure")), "data_not_restored": differences(before, after, ("data",))}
    emit("step", message="Rolled the fix back in the copy and compared it with the state before")
    copy.apply()
    fixed = copy.child("rows")
    copy.cycles("With the fix")
    out["fixed"] = copy.measure(fixed["marker"])
    out["checks_after"] = copy.child("checks", plan.get("checks", []))
    out["lost_rows"] = {t: {"lost": n - changed["rows"].get(t, 0), "restored": max(0, fixed["rows"].get(t, 0) - waiting["rows"].get(t, 0))}
                        for t, n in start["rows"].items() if seeded and changed["rows"].get(t, 0) < n}
    try:  # a rollback is usually needed only after the fix has run for a while
        copy.roll_back()
        out["rollback"]["later"] = differences(before, copy.child("picture"), ("files", "structure"))
    except RuntimeError as exc:
        out["rollback"]["later"] = [str(exc)]
    emit("step", message="Rolled the fix back again after the pipeline had used it")
    emit("result", **out)
