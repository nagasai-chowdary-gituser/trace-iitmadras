"""Read-only view of a running platform: mounted logs and repo, plus a SELECT-only database user."""
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
from psycopg import sql as pgsql

from agent.evidence import TIME, parse_time, squash
from agent.lineage import Lineage
from agent.sources.base import Source, Unavailable
from agent.sources.files import FileTree, matcher, pick_lines

READ_ONLY_SQL = re.compile(r"^\s*(?:select|with|explain|show|table|values)\b", re.I)
COMMIT = re.compile(r"[0-9a-fA-F]{4,40}")


def show(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if value.tzinfo else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return "NULL" if value is None else str(value)


def one_statement(query):
    query = query.strip().rstrip(";")
    if not READ_ONLY_SQL.match(query) or ";" in re.sub(r"'(?:[^']|'')*'", "", query):
        raise ValueError("only one read-only statement (SELECT, WITH, EXPLAIN, SHOW) is allowed")
    return query


def as_table(names, rows, cap):
    lines = [" | ".join(names), *(" | ".join(show(v) for v in row) for row in rows[:cap])]
    return "\n".join([*lines, f"({min(len(rows), cap)} rows{', more were cut off' if len(rows) > cap else ''})"])


class LiveSource(FileTree, Source):
    name = "live platform"

    def __init__(self, config, masker, limits):
        self.config, self.masker, self.limits = config, masker, limits
        self.repo = Path(config["repo"]).resolve()
        self.logs_dir = Path(config["logs"]).resolve()

    def availability(self):
        try:
            self._query("SELECT 1")
            database = True
        except Exception:
            database = False
        return {"logs": any(self.logs_dir.glob("*.log")), "job history": database and bool(self.config.get("job_history")),
                "SQL": database, "schema": database, "code and config": self.repo.exists(),
                "change history": (self.repo / ".git").exists(),
                "lineage": (self.repo / (self.config.get("lineage_file") or "?")).is_file()}

    # --- logs -----------------------------------------------------------------
    def search_logs(self, pattern=None, level=None, service=None, since=None, until=None, order="newest", limit=60):
        match, hits = matcher(pattern), []
        files = sorted(self.logs_dir.rglob("*.log"))
        for path in files:
            if service and service.lower() not in path.stem.lower():
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                for number, line in enumerate(fh, 1):
                    line = line.rstrip("\n")
                    if (level and not re.search(rf"\b{re.escape(level)}\b", line, re.I)) or not match(line):
                        continue
                    stamp = TIME.match(line)
                    hits.append((parse_time(stamp[0]) if stamp else None, f"{path.name}:{number}: {line}"))
        return pick_lines(hits, f"Log files: {', '.join(p.name for p in files)}", since, until, order, limit)

    # --- database -------------------------------------------------------------
    def connect(self):
        db = self.config["database"]
        conn = psycopg.connect(host=os.environ[db["host_env"]], dbname=os.environ[db["name_env"]],
                               user=os.environ[db["user_env"]], password=os.environ[db["password_env"]],
                               connect_timeout=5, options="-c statement_timeout=5000 -c timezone=UTC")
        conn.read_only = True
        return conn

    def _query(self, query, params=None):
        """Column names and masked rows."""
        with self.connect() as conn:
            cursor = conn.execute(query, params)
            names = [c.name for c in cursor.description or []]
            rows = cursor.fetchmany(self.limits["sql_rows"] + 1) if names else []
            origins = [(cursor.pgresult.ftable(i), cursor.pgresult.ftablecol(i)) for i in range(len(names))]
            real = {(t, c): n for t, c, n in conn.execute(
                "SELECT attrelid::bigint, attnum::int, attname FROM pg_attribute WHERE attrelid = ANY(%s::oid[])",
                ([t for t, _ in origins if t],))}
        return names, self.masker.result([(n, real.get(o)) for n, o in zip(names, origins)], rows,
                                         query if isinstance(query, str) else "")

    def sql(self, query):
        try:
            names, rows = self._query(one_statement(query))
        except psycopg.errors.InsufficientPrivilege as exc:
            raise ValueError(f"{squash(exc)}. This limit applies to your own read-only account, not to the platform's jobs. "
                             "Columns marked blocked in get_schema cannot be read; name the other columns instead of using *") from exc
        return as_table(names, rows, self.limits["sql_rows"])

    def job_history(self, job=None, status=None, since=None, until=None, limit=30):
        spec = self.config["job_history"]
        where, params = [], []
        for key, value, op in (("job_column", job, "="), ("status_column", status, "="),
                               ("time_column", parse_time(since), ">="), ("time_column", parse_time(until), "<=")):
            if value:
                where.append(pgsql.SQL("{} " + op + " %s").format(pgsql.Identifier(spec[key])))
                params.append(value)
        query = pgsql.SQL("SELECT * FROM {}{} ORDER BY {} DESC LIMIT %s").format(
            pgsql.Identifier(*spec["table"].split(".")),
            pgsql.SQL(" WHERE ") + pgsql.SQL(" AND ").join(where) if where else pgsql.SQL(""),
            pgsql.Identifier(spec["time_column"]))
        cap = self.limits["sql_rows"]
        return as_table(*self._query(query, [*params, max(1, min(limit or 30, cap))]), cap)

    def schema(self, name=None):
        # pg_catalog is used because information_schema hides what the current role cannot use.
        names, rows = self._query("""
            SELECT n.nspname || '.' || c.relname, c.reltuples::bigint,
                   string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod)
                              || CASE WHEN a.attnotnull THEN ' not null' ELSE '' END
                              || CASE WHEN has_column_privilege(c.oid, a.attnum, 'SELECT') THEN '' ELSE ' (blocked for you)' END,
                              ', ' ORDER BY a.attnum),
                   c.relacl::text
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema')
              AND n.nspname NOT LIKE 'pg_toast%%'
              AND (%s::text IS NULL OR lower(%s) IN (lower(c.relname), lower(n.nspname || '.' || c.relname)))
            GROUP BY 1, 2, c.relacl::text ORDER BY 1""", (name, name))
        if not rows:
            return f"No table or view named {name}."
        return "\n\n".join(f"{r[0]} (about {r[1]} rows)\n  columns: {r[2]}\n  grants (role=privileges/grantor; r=select a=insert "
                           f"w=update d=delete): {r[3] or 'owner only'}" for r in rows)

    # --- changes ----------------------------------------------------------------
    def _database_changes(self, since=None):
        """(time, user, statement), oldest first, from the platform's own audit table if it has one."""
        spec = self.config.get("database_changes")
        if not spec:
            return []
        query = pgsql.SQL("SELECT {}, {}, {} FROM {} ORDER BY 1").format(
            *(pgsql.Identifier(spec[k]) for k in ("time_column", "user_column", "statement_column")),
            pgsql.Identifier(*spec["table"].split(".")))
        with self.connect() as conn:
            rows = conn.execute(query).fetchall()
        return [r for r in rows if not since or r[0] >= parse_time(since)]

    def list_changes(self, path=None, since=None, limit=20):
        out = ["Commits, newest first:", self._git_changes(path, since, limit) or "none"]
        if not path:
            rows = self._database_changes(since)[-20:]
            out += ["", "Statements that changed the database, newest first:",
                    *(f"{show(at)} | {user} | {squash(text)[:300]}" for at, user, text in reversed(rows))]
            if not rows:
                out.append("none")
        return "\n".join(out)

    def show_change(self, change):
        if COMMIT.fullmatch(change):
            return self._git_change(change)
        hits = [r for r in self._database_changes() if squash(change).lower() in squash(r[2]).lower()]
        if not hits:
            raise ValueError("give a commit ID or a database statement from list_changes")
        return "\n".join(f"{show(at)} | {user} | {squash(text)[:3000]}" for at, user, text in hits[-5:])

    def replay_plan(self, change_ref, as_of=None):
        """What the sandbox has to leave out. None if the change cannot be identified.

        as_of: when the alert was raised. The copy is taken from that moment, so an unrelated change made later
        cannot disturb the comparison.
        """
        plan = self._undo(change_ref)
        as_of = parse_time(as_of) + timedelta(seconds=1) if as_of else None  # alert times are whole seconds
        if not plan or not as_of:
            return plan
        undo, times = plan["undo"], [at for at, _, _ in self._database_changes()]
        state = self._git("log", "-n1", "--format=%H", f"--before={as_of.isoformat()}").strip()
        if not state:
            return plan
        if "commit" in undo:
            if undo["commit"] not in self._git("rev-list", state).split():
                return plan
        elif times[undo["statement"]] > as_of:
            return plan
        plan["statements"] = [s for s, at in zip(plan["statements"], times) if at <= as_of]
        return {**plan, "state": state}

    def trial_plan(self, change_ref, base):
        """How the sandbox rebuilds today's platform, with the bad change marked if it is known."""
        plan = self._undo(change_ref) or {"statements": [{"at": show(at), "statement": text} for at, _, text in self._database_changes()]}
        return {**plan, "state": base}

    def _undo(self, change_ref):
        statements = [{"at": show(at), "statement": text} for at, _, text in self._database_changes()]
        word = COMMIT.search(change_ref or "")
        for candidate in ([change_ref] if change_ref and COMMIT.fullmatch(change_ref) else [word[0]] if word and len(word[0]) >= 7 else []):
            try:
                return {"undo": {"commit": self._git("rev-parse", "--verify", f"{candidate}^{{commit}}").strip()}, "statements": statements}
            except ValueError:
                pass
        wanted = squash(change_ref or "").rstrip(";").lower()
        for n in range(len(statements) - 1, -1, -1):
            text = squash(statements[n]["statement"]).rstrip(";").lower()
            if wanted and (wanted in text or text in wanted):
                for p in self._files():  # a statement that came from a file is undone by undoing its commit
                    if p.suffix == ".sql" and squash(p.read_text(errors="replace")).rstrip(";").lower() == text:
                        commit = self._git("log", "-n1", "--diff-filter=A", "--format=%H", "--", self._name(p)).strip()
                        return {"undo": {"commit": commit}, "statements": statements}
                return {"undo": {"statement": n}, "statements": statements}
        return None

    def lineage(self):
        path = self.config.get("lineage_file")
        if not path or not self._path(path).is_file():
            raise Unavailable("lineage is not available for this incident")
        return Lineage.parse(self._path(path).read_text())
