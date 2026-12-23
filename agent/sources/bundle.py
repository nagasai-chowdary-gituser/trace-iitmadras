"""Read-only view of a folder of files about one incident.

Nothing is assumed about names or completeness. Each file is recognised by its content: log entries, job runs,
changes, schema, lineage or plain data. Every table-like file can also be queried with SQL, in memory.
"""
import csv
import io
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import yaml

from agent.evidence import TIME, parse_time, squash
from agent.lineage import Lineage
from agent.sources.base import Source, Unavailable
from agent.sources.files import TEXT_LIMIT, FileTree, matcher, pick_lines
from agent.sources.live import as_table, one_statement

MAX_BYTES, MAX_RECORDS = 40_000_000, 200_000
CODE = {".py", ".sql", ".js", ".ts", ".java", ".scala", ".go", ".sh", ".tf", ".rb", ".cs", ".kt", ".r"}
CONFIG = {".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env", ".properties", ".hcl"}
TIME_KEYS = ("timestamp", "time", "ts", "datetime", "date", "at", "event_time", "logged_at", "created_at", "start_time",
             "started_at", "starttime", "start_date", "execution_date", "receivetimestamp", "updated_at", "committed_at", "merged_at",
             "deployed_at", "applied_at")
LEVEL_KEYS = ("severity", "level", "loglevel", "log_level", "levelname")
TEXT_KEYS = ("message", "msg", "textpayload", "log", "text", "event", "body")
LEVEL = re.compile(r"\b(DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|CRITICAL|FATAL|ALERT|EMERGENCY)\b")


def lowered(record):
    return {str(k).lower(): v for k, v in record.items()}


def first(record, keys):
    return next((record[k] for k in keys if record.get(k) not in (None, "")), None)


def to_time(value):
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"\d{10}(?:\d{3})?(?:\.\d+)?", value)):
        number = float(value)
        if 9e8 < number < 5e9 or 9e11 < number < 5e12:
            return datetime.fromtimestamp(number / (1000 if number > 1e11 else 1), timezone.utc)
        return None
    found = TIME.search(str(value or ""))
    try:
        return parse_time(found[0]) if found else None
    except ValueError:
        return None


def flatten(value, prefix=""):
    """Nested values as {a.b: scalar}. Lists of scalars stay together."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out.update(flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out
    if isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value):
        out = {}
        for n, v in enumerate(value[:20]):
            out.update(flatten(v, f"{prefix}[{n}]"))
        return out
    return {prefix: ", ".join(map(str, value)) if isinstance(value, list) else value}


def as_numbers(rows):
    """CSV has no types. A column becomes numeric only if every filled value is a plain number."""
    for key in {k for r in rows[:50] for k in r}:
        filled = [r[key] for r in rows if r.get(key) not in (None, "")]
        if filled and all(re.fullmatch(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?", str(v).strip()) for v in filled):
            for r in rows:
                if r.get(key) not in (None, ""):
                    r[key] = float(r[key]) if "." in r[key] else int(r[key])


class File:
    def __init__(self, path, name):
        self.path, self.name, self.records, self.kinds, self.note = path, name, [], set(), ""
        self.text = path.read_bytes()[:MAX_BYTES].decode("utf-8-sig", "replace")
        if path.stat().st_size > MAX_BYTES:
            self.note = "only the first 40 MB were read"
        self.document = None
        try:
            self._parse()
        except Exception as exc:
            self.note = f"could not be parsed as {path.suffix or 'data'} ({squash(exc)[:100]}), kept as text"
        self.records = [r for r in self.records if isinstance(r, dict)][:MAX_RECORDS]
        self._classify()

    def _parse(self):
        suffix, text = self.path.suffix.lower(), self.text.strip()
        if suffix in CODE:
            return
        if suffix in (".csv", ".tsv"):
            dialect = "excel-tab" if suffix == ".tsv" else None
            if not dialect:
                try:
                    dialect = csv.Sniffer().sniff(text[:5000], ",;\t|")
                except csv.Error:
                    dialect = "excel"
            self.records = list(csv.DictReader(io.StringIO(text), dialect=dialect, restkey="extra_values"))
            for r in self.records:
                if isinstance(r.get("extra_values"), list):
                    r["extra_values"] = ", ".join(r["extra_values"])
        elif suffix in (".yaml", ".yml"):
            self.document = yaml.safe_load(text)
        elif text[:1] in "{[" and text:
            try:
                self.document = json.loads(text)
            except json.JSONDecodeError:  # one JSON value per line, possibly mixed with other lines
                bad = 0
                for line in text.splitlines():
                    if line.strip():
                        try:
                            self.records.append(json.loads(line))
                        except json.JSONDecodeError:
                            bad += 1
                if not self.records:
                    raise
                if bad:
                    self.note = f"{bad} lines were not valid JSON and can be read with read_file"
        if isinstance(self.document, list):
            self.records = self.document
        elif isinstance(self.document, dict):  # an envelope such as {"entries": [...]}
            lists = [v for v in self.document.values() if isinstance(v, list) and v and all(isinstance(r, dict) for r in v)]
            self.records = max(lists, key=len) if lists else []

    def _classify(self):
        suffix, name = self.path.suffix.lower(), self.name.lower()
        keys = {k for r in self.records[:50] for k in lowered(r)}
        document = self.document if isinstance(self.document, dict) else {}
        if keys:
            timed = bool(keys & set(TIME_KEYS))
            if keys & {"logname", "insertid", "protopayload", "textpayload", "jsonpayload"} or (
                    timed and keys & set(LEVEL_KEYS)) or (timed and keys & {"message", "msg"} and not keys & {"commit", "sha", "author"}):
                self.kinds.add("logs")
                if any("cloudaudit" in str(r.get("logName", "")) and "data_access" not in str(r.get("logName", "")) for r in self.records[:200]):
                    self.kinds.add("change history")  # admin activity records who changed what
            elif keys & {"column_name", "data_type", "column"} and keys & {"table_name", "table", "column_name"}:
                self.kinds.add("schema")
            elif keys & {"commit", "sha", "commit_id", "commit_hash", "change_id", "change", "pr", "revision"} and keys & {
                    "message", "title", "description", "summary", "subject", "author", "files", "diff"}:
                self.kinds.add("change history")
            elif keys & {"status", "state", "result"} and keys & {"job", "job_name", "job_id", "task", "task_id", "dag_id", "pipeline",
                                                                 "run_id", "name", "workflow", "step"}:
                self.kinds.add("job history")
        if document.keys() & {"edges", "jobs", "nodes"} and Lineage.parse(document).edges:
            self.kinds.add("lineage")
        if not self.records and re.search(r"(?m)^(?:commit [0-9a-f]{7,40}|diff --git |--- a/|\+\+\+ b/)", self.text):
            self.kinds.add("change history")
        if suffix == ".sql" or suffix == "" and re.match(r"\s*(?:create|alter|select|with)\b", self.text, re.I):
            self.kinds.add("schema" if re.search(r"\bcreate\s+(?:or\s+replace\s+)?(?:external\s+)?table\b", self.text, re.I) else "code and config")
        if suffix in CODE | CONFIG or (document and not self.kinds and not self.records):
            self.kinds.add("code and config")
        if not self.kinds and not self.records and suffix not in (".md", ".rst"):
            lines = self.text.splitlines()[:200]
            if suffix == ".log" or sum(bool(TIME.search(x[:60])) for x in lines) >= max(1, len(lines) * 0.3):
                self.kinds.add("logs")
        if not self.kinds:
            self.kinds.add("data" if self.records else "documents")
        if re.search(r"(?:^|/)(?:alert|signal|incident|symptom)[^/]*$", name):
            self.kinds.add("alert")


class BundleSource(FileTree, Source):
    name = "bundle"

    def __init__(self, folder, masker, limits):
        self.repo, self.masker, self.limits = Path(folder).resolve(), masker, limits
        self.files = [File(p, self._name(p)) for p in self._files()]
        self.db, self.tables = None, {}
        self._load_tables()

    def of(self, *kinds):
        return [f for f in self.files if f.kinds & set(kinds)]

    def availability(self):
        git = (self.repo / ".git").exists()
        return {"logs": bool(self.of("logs")), "job history": bool(self.of("job history")), "SQL": bool(self.tables),
                "schema": bool(self.of("schema")), "code and config": bool(self.of("code and config")),
                "change history": git or bool(self.of("change history")), "lineage": bool(self.of("lineage"))}

    def notes(self):
        lines = ["The incident comes as a folder of files; there is no live system. run_sql queries the tables below with SQLite, "
                 "CSV columns are numbers only if every value is a plain number; everything else is text as written in the file. Files:"]
        for f in self.files:
            table = next((f" (SQL table {t}, {len(f.records)} rows)" for t, (g, _) in self.tables.items() if g is f), "")
            lines.append(f"- {f.name}: {', '.join(sorted(f.kinds))}{table}" + (f"; {f.note}" if f.note else ""))
        return "\n".join(lines if self.files else ["The bundle is empty."])

    def alert(self):
        """The alert that came with the bundle, or a neutral request."""
        for f in self.of("alert"):
            value = f.document if isinstance(f.document, dict) else f.records[0] if f.records else {"symptom": f.text.strip()[:4000]}
            return {**value, "id": self.repo.name}
        return {"id": self.repo.name, "symptom": "No alert was supplied. Find out what went wrong, if anything, from these files."}

    # --- SQL ------------------------------------------------------------------
    def _load_tables(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        for f in self.files:
            if not f.records:
                continue
            rows = [flatten(r) for r in f.records]
            if f.path.suffix.lower() in (".csv", ".tsv"):
                as_numbers(rows)
            columns, taken = {}, set()
            for r in rows[:5000]:
                for k in r:
                    short = re.sub(r"\W+", "_", str(k)).strip("_") or "column"
                    if k not in columns and len(columns) < 200:
                        while short.lower() in taken:
                            short += "_"
                        taken.add(short.lower())
                        columns[k] = short
            if not columns:
                continue
            table = re.sub(r"\W+", "_", Path(f.name).with_suffix("").as_posix()).strip("_") or "data"
            table = f"t_{table}" if table[0].isdigit() else table
            while table in self.tables:
                table += "_"
            names = ", ".join(f'"{c}"' for c in columns.values())
            self.db.execute(f'CREATE TABLE "{table}" ({names})')
            self.db.executemany(f'INSERT INTO "{table}" VALUES ({", ".join("?" * len(columns))})',
                                [[v if isinstance(v := r.get(k), (int, float, str, type(None))) else str(v) for k in columns] for r in rows])
            self.tables[table] = (f, list(columns.values()))
        self.db.commit()
        self.db.execute("PRAGMA query_only = ON")
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        self.db.set_authorizer(lambda action, *a: sqlite3.SQLITE_OK if action in allowed and "load_extension" not in a else sqlite3.SQLITE_DENY)

    def sql(self, query):
        if not self.tables:
            raise Unavailable("there is no table-like file to query")
        query, steps = one_statement(query), [0]

        def tick():
            steps[0] += 1
            return steps[0] > 20_000  # stops runaway queries
        self.db.set_progress_handler(tick, 10_000)
        try:
            cursor = self.db.execute(query)
        except sqlite3.OperationalError as exc:
            raise ValueError(f"{exc}. Tables: " + "; ".join(f"{t}({', '.join(c[:30])})" for t, (_, c) in self.tables.items())) from exc
        names = [c[0] for c in cursor.description or []]
        cap = self.limits["sql_rows"]
        rows = cursor.fetchmany(cap + 1)
        known = {c.lower() for _, columns in self.tables.values() for c in columns}
        return as_table(names, self.masker.result([(n, n if n.lower() in known else None) for n in names], rows, query), cap)

    # --- logs -----------------------------------------------------------------
    def _entry(self, record):
        r = lowered(record)
        at, level, text = to_time(first(r, TIME_KEYS)), first(r, LEVEL_KEYS) or "", first(r, TEXT_KEYS)
        parts = []
        if text is not None and not isinstance(text, (dict, list)):
            parts.append(str(text))
        skip = {*TIME_KEYS, *LEVEL_KEYS, "insertid", "receivetimestamp"} | ({k for k in TEXT_KEYS if r.get(k) == text} if parts else set())
        parts += [f"{k}={v}" for k, v in flatten(self.masker.data({k: v for k, v in record.items() if str(k).lower() not in skip})).items()
                  if v not in (None, "")]
        stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ") if at else "(no time)"
        return at, str(level), squash(f"{stamp} {level} " + " ".join(parts))[:1500]

    def search_logs(self, pattern=None, level=None, service=None, since=None, until=None, order="newest", limit=60):
        files = self.of("logs")
        if not files:
            self._missing("logs")
        match, hits = matcher(pattern), []
        for f in files:
            if f.records:
                for n, record in enumerate(f.records, 1):
                    at, severity, line = self._entry(record)
                    if (level and level.lower() not in severity.lower()) or not match(line):
                        continue
                    if service and service.lower() not in (f.name + line).lower():
                        continue
                    hits.append((at, f"{f.name}:{n}: {line}"))
            else:
                last = None
                for n, line in enumerate(f.text.splitlines(), 1):
                    last = to_time(line[:80]) or last  # continuation lines keep the time of the entry above
                    if (level and not re.search(rf"\b{re.escape(level)}", line, re.I)) or not match(line):
                        continue
                    if service and service.lower() not in (f.name + line).lower():
                        continue
                    hits.append((last, f"{f.name}:{n}: {line[:1500]}"))
        return pick_lines(hits, f"Log files: {', '.join(f.name for f in files)}", since, until, order, limit)

    # --- records ----------------------------------------------------------------
    def _rows(self, files, since=None, until=None, keep=lambda r: True, limit=30):
        start, stop, out = parse_time(since), parse_time(until), []
        for f in files:
            for record in f.records:
                at = to_time(first(lowered(record), TIME_KEYS))
                if at and ((start and at < start) or (stop and at > stop)) or not keep(record):
                    continue
                flat = flatten(self.masker.data(record))
                out.append((at, f"{f.name}: " + " | ".join(f"{k}={squash(v)[:300]}" for k, v in flat.items() if v not in (None, ""))))
        out.sort(key=lambda r: r[0].timestamp() if r[0] else 0, reverse=True)
        limit = max(1, min(limit or 30, 100))
        return "\n".join([f"{len(out)} records, newest first" + (f", showing {limit}" if len(out) > limit else ""), *(t for _, t in out[:limit])])

    def job_history(self, job=None, status=None, since=None, until=None, limit=30):
        files = self.of("job history")
        if not files:
            self._missing("job history")

        def keep(record):
            values = [str(v).lower() for v in record.values()]
            return all(any(want.lower() in v for v in values) for want in (job, status) if want)
        return self._rows(files, since, until, keep, limit)

    def schema(self, name=None):
        out = []
        for f in self.of("schema"):
            text = self._rows([f], limit=100) if f.records else f.text
            if not name or name.split(".")[-1].lower() in text.lower():
                out.append(f"{f.name} says:\n{text}")
        for table, (f, columns) in self.tables.items():
            if not name or name.lower() in (table.lower(), f.name.lower()):
                out.append(f"SQL table {table}, from {f.name}, {len(f.records)} rows\n  columns: {', '.join(columns)}")
        if not out:
            if name:
                return f"Nothing describes {name}. SQL tables: {', '.join(self.tables) or 'none'}"
            self._missing("schema")
        return "\n\n".join(out)

    def list_files(self, folder=None):
        shown = {self._name(p) for p in self._files(folder)}
        return "\n".join(f"{f.name} ({f.path.stat().st_size} bytes): {', '.join(sorted(f.kinds))}" for f in self.files if f.name in shown) or "no files"

    # --- changes ------------------------------------------------------------------
    def list_changes(self, path=None, since=None, limit=20):
        out = []
        if (self.repo / ".git").exists():
            out.append(self._git_changes(path, since, limit))
        files = self.of("change history")
        records = [f for f in files if f.records]
        if records:
            out.append(self._rows(records, since, None, lambda r: not path or path.lower() in json.dumps(r, default=str).lower(), limit))
        for f in files:
            if not f.records:
                lines = [f"{f.name}:{n}: {x}" for n, x in enumerate(f.text.splitlines(), 1)
                         if re.match(r"(?:commit |Author|Date|diff --git|\s{4}\S|[0-9a-f]{7,40}\s)", x)]
                out.append("\n".join(lines[:120]))
        if not out:
            self._missing("change history")
        return "\n\n".join(out)

    def show_change(self, change):
        if (self.repo / ".git").exists() and re.fullmatch(r"[0-9a-fA-F]{4,40}", change):
            return self._git_change(change)
        files, out = self.of("change history"), []
        if not files:
            self._missing("change history")
        for f in files:
            if f.records:
                hits = [r for r in f.records if change.lower() in json.dumps(r, default=str).lower()]
                out += [f"{f.name}:\n" + "\n".join(f"{k}: {v}" for k, v in flatten(self.masker.data(r)).items()) for r in hits[:5]]
            elif change.lower() in f.text.lower() or change.lower() in f.name.lower():
                blocks = re.split(r"(?m)^(?=commit [0-9a-f]{7,40})", f.text)
                out += [f"{f.name}:\n{b}" for b in blocks if change.lower() in b.lower() or change.lower() in f.name.lower()][:3]
        if not out:
            raise ValueError(f"no change mentions {change}")
        return "\n\n".join(out)[:TEXT_LIMIT]

    def lineage(self):
        for f in self.of("lineage"):
            return Lineage.parse(f.document)
        raise Unavailable("lineage is not available for this incident")
