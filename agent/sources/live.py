"""Read-only view of a running platform: mounted logs and repo, plus a SELECT-only database user."""
import os
import re
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql as pgsql

from agent.lineage import Lineage
from agent.sources.base import Source, Unavailable

READ_ONLY_SQL = re.compile(r"^\s*(?:select|with|explain|show|table|values)\b", re.I)
TEXT_LIMIT = 400_000


def show(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if value.tzinfo else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return "NULL" if value is None else str(value)


def parse_time(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"not an ISO 8601 time: {text}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def matcher(pattern):
    if not pattern:
        return lambda line: True
    try:
        return re.compile(pattern[:300], re.I).search
    except re.error:
        return lambda line: pattern.lower() in line.lower()


class LiveSource(Source):
    name = "live platform"

    def __init__(self, config, masker, limits):
        self.config, self.masker, self.limits = config, masker, limits
        self.repo = Path(config["repo"]).resolve()
        self.logs_dir = Path(config["logs"]).resolve()

    def availability(self):
        database = True
        try:
            self._query("SELECT 1")
        except Exception:
            database = False
        git = (self.repo / ".git").exists()
        return {"logs": any(self.logs_dir.glob("*.log")), "job history": database and bool(self.config.get("job_history")),
                "SQL": database, "schema": database, "code and config": self.repo.exists(), "change history": git,
                "lineage": (self.repo / (self.config.get("lineage_file") or "?")).is_file()}

    # --- logs -----------------------------------------------------------------
    def search_logs(self, pattern=None, level=None, service=None, since=None, until=None, order="newest", limit=60):
        match, start, stop, hits = matcher(pattern), parse_time(since), parse_time(until), []
        files = sorted(self.logs_dir.rglob("*.log"))
        for path in files:
            if service and service.lower() not in path.stem.lower():
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                for number, line in enumerate(fh, 1):
                    line = line.rstrip("\n")
                    if level and not re.search(rf"\b{re.escape(level)}\b", line, re.I):
                        continue
                    if not match(line):
                        continue
                    stamp = re.match(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?", line)
                    at = parse_time(stamp[0]) if stamp else None
                    if at and ((start and at < start) or (stop and at > stop)):
                        continue
                    hits.append((stamp[0] if stamp else "", f"{path.name}:{number}: {line}"))
        hits.sort(key=lambda h: h[0])
        limit = max(1, min(limit or 60, 200))
        chosen = hits[:limit] if order == "oldest" else hits[-limit:]
        head = f"{len(hits)} matching lines, showing {len(chosen)} ({order}). Log files: {', '.join(p.name for p in files)}"
        return "\n".join([head, *(text for _, text in chosen)])

    # --- database -------------------------------------------------------------
    def _query(self, query, params=None):
        db = self.config["database"]
        with psycopg.connect(host=os.environ[db["host_env"]], dbname=os.environ[db["name_env"]],
                             user=os.environ[db["user_env"]], password=os.environ[db["password_env"]],
                             connect_timeout=5, options="-c statement_timeout=5000 -c timezone=UTC") as conn:
            conn.read_only = True
            cursor = conn.execute(query, params)
            names = [c.name for c in cursor.description or []]
            rows = cursor.fetchmany(self.limits["sql_rows"] + 1) if names else []
            origins = [(cursor.pgresult.ftable(i), cursor.pgresult.ftablecol(i)) for i in range(len(names))]
            real = {(t, c): n for t, c, n in conn.execute(
                "SELECT attrelid::bigint, attnum::int, attname FROM pg_attribute WHERE attrelid = ANY(%s::oid[])",
                ([t for t, _ in origins if t],))}
            # Mask by the real column too, so an alias cannot hide personal data.
            hints = [real.get(o, "") for o in origins]
            return names, [[self.masker.cell(h, v) if h else v for h, v in zip(hints, row)] for row in rows]

    def _table(self, names, rows):
        cap = self.limits["sql_rows"]
        lines = [" | ".join(names)]
        lines += [" | ".join(show(self.masker.cell(n, v)) for n, v in zip(names, row)) for row in rows[:cap]]
        lines.append(f"({min(len(rows), cap)} rows{', more were cut off' if len(rows) > cap else ''})")
        return "\n".join(lines)

    def sql(self, query):
        query = query.strip().rstrip(";")
        if not READ_ONLY_SQL.match(query) or ";" in re.sub(r"'(?:[^']|'')*'", "", query):
            raise ValueError("only one read-only statement (SELECT, WITH, EXPLAIN, SHOW) is allowed")
        return self._table(*self._query(query))

    def job_history(self, job=None, status=None, since=None, until=None, limit=30):
        spec = self.config["job_history"]
        column = lambda key: pgsql.Identifier(spec[key])
        where, params = [], []
        for key, value, op in (("job_column", job, "="), ("status_column", status, "="),
                               ("time_column", parse_time(since), ">="), ("time_column", parse_time(until), "<=")):
            if value:
                where.append(pgsql.SQL("{} " + op + " %s").format(column(key)))
                params.append(value)
        query = pgsql.SQL("SELECT * FROM {}{} ORDER BY {} DESC LIMIT %s").format(
            pgsql.Identifier(*spec["table"].split(".")),
            pgsql.SQL(" WHERE ") + pgsql.SQL(" AND ").join(where) if where else pgsql.SQL(""), column("time_column"))
        return self._table(*self._query(query, [*params, max(1, min(limit or 30, self.limits["sql_rows"]))]))

    def schema(self, name=None):
        # pg_catalog is used because information_schema hides what the current role cannot use.
        names, rows = self._query("""
            SELECT n.nspname || '.' || c.relname AS object, c.relkind::text, c.reltuples::bigint,
                   string_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod)
                              || CASE WHEN a.attnotnull THEN ' not null' ELSE '' END, ', ' ORDER BY a.attnum),
                   c.relacl::text
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE c.relkind IN ('r','p','v','m') AND n.nspname NOT IN ('pg_catalog','information_schema')
              AND n.nspname NOT LIKE 'pg_toast%%'
              AND (%s::text IS NULL OR lower(%s) IN (lower(c.relname), lower(n.nspname || '.' || c.relname)))
            GROUP BY 1, 2, 3, c.relacl::text ORDER BY 1""", (name, name))
        if not rows:
            return f"No table or view named {name}."
        return "\n\n".join(f"{r[0]} (about {r[2]} rows)\n  columns: {r[3]}\n  grants (role=privileges/grantor; r=select a=insert "
                           f"w=update d=delete): {r[4] or 'owner only'}" for r in rows)

    # --- code, config and changes ----------------------------------------------
    def _path(self, path):
        target = (self.repo / path.lstrip("/")).resolve()
        if not target.is_relative_to(self.repo) or ".git" in target.relative_to(self.repo).parts:
            raise ValueError("path is outside the repository")
        return target

    def _files(self, folder=None):
        base = self._path(folder or ".")
        return [p for p in sorted(base.rglob("*")) if p.is_file() and not p.is_symlink()
                and ".git" not in p.relative_to(self.repo).parts]

    def list_files(self, folder=None):
        return "\n".join(f"{p.relative_to(self.repo).as_posix()} ({p.stat().st_size} bytes)" for p in self._files(folder)[:300])

    def read_file(self, path, start=1, end=None):
        target = self._path(path)
        if not target.is_file():
            raise ValueError(f"no such file: {path}")
        lines = target.read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT].splitlines()
        start = max(1, start or 1)
        return "\n".join(f"{path}:{n}: {line}" for n, line in enumerate(lines[start - 1:end or None], start))

    def search_code(self, pattern):
        match, hits = matcher(pattern), []
        for p in self._files():
            if p.stat().st_size > TEXT_LIMIT:
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if match(line):
                    hits.append(f"{p.relative_to(self.repo).as_posix()}:{n}: {line.strip()[:300]}")
        return "\n".join([f"{len(hits)} matches", *hits[:100]])

    def _git(self, *args):
        done = subprocess.run(
            ["git", "-c", f"safe.directory={self.repo}", "--no-optional-locks", "--no-pager", "-C", str(self.repo), *args],
            capture_output=True, text=True, timeout=20, errors="replace",
            env={"PATH": os.environ["PATH"], "TZ": "UTC", "GIT_OPTIONAL_LOCKS": "0"})
        if done.returncode:
            raise ValueError(done.stderr.strip()[:500])
        return done.stdout

    def list_changes(self, path=None, since=None, limit=20):
        args = ["log", f"-n{max(1, min(limit or 20, 50))}", "--date=format-local:%Y-%m-%dT%H:%M:%SZ",
                "--format=%n%h %cd | %s", "--name-status"]
        if since:
            args.append(f"--since={parse_time(since).isoformat()}")
        if path:
            args += ["--", self._path(path).relative_to(self.repo).as_posix()]
        return self._git(*args).strip() or "No changes found."

    def show_change(self, change):
        if not re.fullmatch(r"[0-9a-fA-F]{4,40}", change):
            raise ValueError("give a commit ID from list_changes")
        return self._git("show", "--no-ext-diff", "--no-textconv", "--date=format-local:%Y-%m-%dT%H:%M:%SZ",
                         "--format=commit %h%ntime %cd%nmessage %B", "--patch", change)

    def lineage(self):
        path = self.config.get("lineage_file")
        if not path or not self._path(path).is_file():
            raise Unavailable("lineage is not available for this incident")
        return Lineage.parse(self._path(path).read_text())
