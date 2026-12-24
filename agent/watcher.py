"""Watches the platform and wakes the agent. Plain Python: no model, and only symptoms, never causes.

Normal ranges are learned from the platform's own history. No table or job name appears here.
"""
import json
import queue
import re
import statistics
import threading
import time
import traceback
from collections import deque
from pathlib import Path

import psycopg
import yaml
from psycopg import sql

from agent.evidence import now
from agent.investigator import Investigation
from agent.masking import Masker
from agent.sources.live import LiveSource
from agent.status import set_status, write_atomic

CONFIG = Path(__file__).parent / "config" / "agent.yaml"
RECENT_ROWS, HISTORY_ROWS = 30, 3000


HARD = ("log_error", "job_status", "connectivity", "data_loss")  # something stopped working, as opposed to looking unusual


def signature(text):
    """An error message without its changing parts, so repeats are recognised."""
    text = re.sub(r"^\S*\d{4}-\d\d-\d\d\S*\s*", "", text)
    return re.sub(r"\s+", " ", re.sub(r"\b[\w-]*\d[\w.:-]*", "#", text))[:120]


def symptom(source, entity, text, observed, usual=None):
    detail = signature(observed) if source == "log_error" else text
    return {"key": f"{source}:{entity}:{detail}", "source": source, "entity": entity,
            "symptom": text, "observed": observed, "usual": usual}


# --- detectors: plain functions over rows, so they can be tested without a platform -------------
def check_jobs(rows, rules, clock, warm):
    """rows: newest first, each {job, status, at, counts: {column: value}}."""
    found, intervals, by_job = [], [], {}
    for r in rows:
        by_job.setdefault(r["job"], []).append(r)
    for job, runs in by_job.items():
        gaps = [(a["at"] - b["at"]).total_seconds() for a, b in zip(runs, runs[1:])]
        usual_gap = statistics.median(gaps) if gaps else None
        if usual_gap:
            intervals.append(usual_gap)
            age = (clock - runs[0]["at"]).total_seconds()
            if warm and len(gaps) >= 5 and age > max(30, 3 * usual_gap):
                found.append(symptom("freshness", job, "job has not started on time", f"last start {age:.0f} s ago",
                                     f"every {usual_gap:.0f} s"))
        done = [r for r in runs if r["status"].lower() not in rules["active_statuses"]]
        healthy = [r for r in done if r["status"].lower() in rules["healthy_statuses"]]
        if done and done[0] not in healthy:
            found.append(symptom("job_status", job, "job run did not succeed", f"status {done[0]['status']} at {done[0]['at']:%Y-%m-%dT%H:%M:%SZ}"))
            continue
        n = rules["confirm_runs"]
        for column in done[0]["counts"] if done else []:
            values = [r["counts"][column] for r in healthy if r["counts"].get(column) is not None]
            if len(values) < n + 10:
                continue
            usual = statistics.median(values[n:n + 60])
            for word, odd in (("low", lambda v: v < usual * rules["low_ratio"]), ("high", lambda v: v > usual * rules["high_ratio"])):
                if usual and all(odd(v) for v in values[:n]):
                    found.append(symptom("row_count", job, f"unusually {word} {column}", f"last {n} runs: {values[:n]}", f"about {usual:.0f}"))
    return found, statistics.median(intervals) if intervals else 60


def check_nulls(table, stats, rules):
    """stats: {column: (recent rows, recent nulls, earlier rows, earlier nulls)}."""
    found = []
    for column, (recent, bad, earlier, earlier_bad) in stats.items():
        if recent < 5 or earlier < 20:
            continue
        rate, usual = bad / recent, earlier_bad / earlier
        if rate - usual >= rules["null_jump"]:
            found.append(symptom("null_rate", table, f"more empty values than usual in column {column}",
                                 f"{rate:.0%} of the last {recent} rows", f"{usual:.0%}"))
    return found


def check_bulk(table, now_, before, rules):
    """Compares a table with the look before, a few seconds ago. Only a statement over many rows can move it this much.

    Each look: {"rows": all rows, "sample": rows examined, "nulls": {column: share}}.
    """
    found = []
    if not before or before["rows"] < 50:
        return found
    if now_["rows"] < before["rows"] * (1 - rules["row_loss"]):
        found.append(symptom("data_loss", table, "many rows disappeared", f"{now_['rows']} rows", f"{before['rows']} a moment ago"))
    if min(now_["sample"], before["sample"]) >= 50:
        for column, share in now_["nulls"].items():
            if share - before["nulls"].get(column, share) >= rules["null_jump"]:
                found.append(symptom("null_rate", table, f"many values in column {column} became empty",
                                     f"{share:.0%} of the last {now_['sample']} rows", f"{before['nulls'][column]:.0%} a moment ago"))
    return found


def check_values(table, middles, learned, rules):
    """middles: {column: (middle value of the recent rows, of the earlier rows, of the earlier rows one look ago)}.

    The size of a value is unusual when it fits neither the rows before it nor what was normal when watching began,
    so a repaired platform does not raise a second alert.
    """
    found, ratio = [], rules["value_ratio"]
    for column, (recent, earlier, just_before) in middles.items():
        usual = [v for v in (just_before if just_before is not None else earlier, learned.get(column)) if v is not None]
        if recent is None or not usual or min(usual) <= 0:
            continue
        for word, odd in (("smaller", all(recent < v / ratio for v in usual)), ("larger", all(recent > v * ratio for v in usual))):
            if odd:
                found.append(symptom("value_size", table, f"values in column {column} are much {word} than usual",
                                     f"middle value of the last {RECENT_ROWS} rows is {recent:.6g}", f"about {usual[0]:.6g}"))
    return found


class LogTail:
    """Finds new error lines. Starts at the end of each file, so old errors do not raise alerts."""

    def __init__(self, folder, levels):
        self.folder, self.offsets = Path(folder), {}
        self.error = re.compile(r"\b(?:" + "|".join(map(re.escape, levels)) + r")\b")
        self.poll()

    def restart(self):
        self.offsets = {p: 0 for p in self.folder.rglob("*.log")}

    def poll(self):
        found, first = {}, not self.offsets
        for path in sorted(self.folder.rglob("*.log")):
            size = path.stat().st_size
            start = self.offsets.get(path, size if first else 0)
            if size < start:
                start = 0
            with open(path, "rb") as fh:
                fh.seek(start)
                data = fh.read(2_000_000)
            data = data[:data.rfind(b"\n") + 1]
            self.offsets[path] = start + len(data)
            for line in data.decode("utf-8", "replace").splitlines():
                if self.error.search(line[:200]):
                    item = symptom("log_error", path.stem, "error in the log", line[:500])
                    found[item["key"]] = item
        return list(found.values())


class Watcher:
    def __init__(self, config):
        self.config, self.rules = config, config["watcher"]
        self.reports = Path(config["reports_dir"])
        self.folder = self.reports / ".watcher"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.state_file = self.folder / "state.json"
        self.masker = Masker()
        self.source = LiveSource(config["platform"], self.masker, config["limits"])
        self.tail = LogTail(config["platform"]["logs"], self.rules["error_levels"])
        self.incidents, self.database, self.interval = [], None, 60
        self.started, self.failures, self.running = time.time(), 0, None
        self.watching, self.skipped = {}, {}
        self.before, self.learned, self.known = {}, {}, set()  # the look before, first normal values, tables ever seen
        self.generation, self.queue, self.recent = 0, queue.Queue(), deque()
        try:
            saved = json.loads(self.state_file.read_text())
            self.incidents, self.database = saved["incidents"], saved["database"]
        except (OSError, ValueError, KeyError):
            pass
        for incident in self.incidents:  # an investigation cut off by a restart is done again
            if not incident["investigated"]:
                self.queue.put((self.generation, incident))

    def say(self, event, **fields):
        line = {"at": now(), "event": event, **self.masker.data(fields)}
        with open(self.folder / "events.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        print(json.dumps(line, ensure_ascii=False), flush=True)

    def save(self):
        write_atomic(self.state_file, {
            "database": self.database, "incidents": self.incidents, "running": self.running, "looked_at": now(),
            "watching": self.watching})

    # --- looking ------------------------------------------------------------
    def look(self):
        found = []
        with self.source.connect() as conn:
            identity = conn.execute("SELECT oid::bigint FROM pg_database WHERE datname = current_database()").fetchone()[0]
            if identity != self.database:
                self._new_platform(identity)
            clock = conn.execute("SELECT now()").fetchone()[0]
            warm = time.time() - self.started > max(60, 3 * self.interval)
            spec = self.config["platform"]["job_history"]
            counts = self.rules["count_columns"]
            rows = conn.execute(sql.SQL("SELECT {} FROM {} ORDER BY {} DESC LIMIT 400").format(
                sql.SQL(", ").join(map(sql.Identifier, [spec["job_column"], spec["status_column"], spec["time_column"], *counts])),
                sql.Identifier(*spec["table"].split(".")), sql.Identifier(spec["time_column"]))).fetchall()
            jobs, self.interval = check_jobs([{"job": r[0], "status": str(r[1]), "at": r[2], "counts": dict(zip(counts, r[3:]))}
                                              for r in rows if r[2]], self.rules, clock, warm)
            found += jobs
            tables = self._tables(conn)
            self.watching = {"jobs": sorted({r[0] for r in rows}), "tables": sorted(".".join(t) for t in tables),
                             "logs": sorted(p.name for p in self.tail.offsets), "every_seconds": self.rules["every_seconds"],
                             "job_interval_seconds": round(self.interval), "lineage": self._edges()}
            self.known |= set(tables)
            found += [symptom("data_loss", ".".join(t), "a table is gone", "no table with this name and a time column") for t in sorted(self.known - set(tables))]
            for table, (stamp, nullable, sizes) in tables.items():
                try:
                    with conn.transaction():
                        found += self._table(conn, table, stamp, nullable, sizes, clock, warm)
                    self.skipped.pop(table, None)
                except psycopg.Error as exc:  # for example a column renamed a moment ago; the next look will see it
                    self.skipped[table] = self.skipped.get(table, 0) + 1
                    if self.skipped[table] == 3:  # it lasts, so say that this table is not being watched
                        self.say("a table cannot be checked", table=".".join(table), reason=type(exc).__name__)
        # Log errors come first because they carry the most telling description of the symptom.
        return self.tail.poll() + found

    def _edges(self):
        try:
            return sorted(self.source.lineage().edges)
        except Exception:
            return []

    def _tables(self, conn):
        tables = {}
        for schema, name, column, kind, nullable in conn.execute(
                "SELECT table_schema, table_name, column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') AND NOT table_schema = ANY(%s) "
                "ORDER BY 1, 2, ordinal_position", (self.rules["ignore_schemas"],)):
            stamp, columns, sizes = tables.setdefault((schema, name), [None, [], []])
            if kind.startswith("timestamp") and not stamp:
                tables[(schema, name)][0] = column
            elif nullable == "YES":
                columns.append(column)
            if kind in ("numeric", "real", "double precision"):  # whole numbers are mostly identifiers and counters
                sizes.append(column)
        return {k: v for k, v in tables.items() if v[0]}

    def _table(self, conn, table, stamp, nullable, sizes, clock, warm):
        ident, at, name = sql.Identifier(*table), sql.Identifier(stamp), ".".join(table)
        picks = [sql.SQL("count(*) FILTER (WHERE _n <= {k} AND {c} IS NULL), count(*) FILTER (WHERE _n > {k} AND {c} IS NULL)")
                 .format(k=RECENT_ROWS, c=sql.Identifier(c)) for c in nullable]
        picks += [sql.SQL("percentile_cont(0.5) WITHIN GROUP (ORDER BY {c}::float) FILTER (WHERE _n {op} {k})")
                  .format(k=RECENT_ROWS, c=sql.Identifier(c), op=sql.SQL(op)) for c in sizes for op in ("<=", ">")]
        columns = list(dict.fromkeys([*nullable, *sizes]))
        row = conn.execute(sql.SQL(
            "WITH t AS (SELECT {cols}{at}, row_number() OVER (ORDER BY {at} DESC) AS _n, {at} - lead({at}) OVER (ORDER BY {at} DESC) AS _gap "
            "FROM {t} ORDER BY {at} DESC LIMIT {limit}) "
            "SELECT max({at}), (SELECT extract(epoch FROM _gap) FROM t WHERE _gap IS NOT NULL ORDER BY _gap DESC OFFSET 2 LIMIT 1), "
            "count(*) FILTER (WHERE _n <= {k}), count(*) FILTER (WHERE _n > {k}), (SELECT count(*) FROM {t}), "
            "max(extract(epoch FROM _gap)) FILTER (WHERE _n <= {limit} / 10), "
            "(SELECT percentile_cont(0.9) WITHIN GROUP (ORDER BY extract(epoch FROM _gap)) FROM t WHERE _gap > interval '1 second'){picks} FROM t").format(
                at=at, t=ident, cols=sql.SQL("").join(sql.SQL("{}, ").format(sql.Identifier(c)) for c in columns), limit=HISTORY_ROWS, k=RECENT_ROWS,
                picks=sql.SQL("").join(sql.SQL(", ") + p for p in picks))).fetchone()
        latest, gap, recent, earlier, total, pause, usual_pause, *rest = row
        nulls, middles = rest[:2 * len(nullable)], rest[2 * len(nullable):]
        found = check_nulls(name, {c: (recent, nulls[2 * i], earlier, nulls[2 * i + 1]) for i, c in enumerate(nullable)}, self.rules)
        look = {"rows": total, "sample": recent + earlier, "middles": dict(zip(sizes, middles[1::2])),
                "nulls": {c: (nulls[2 * i] + nulls[2 * i + 1]) / max(1, recent + earlier) for i, c in enumerate(nullable)}}
        before = self.before.get(table)
        found += check_bulk(name, look, before, self.rules)
        # After an interruption totals are low, then high while work is caught up. That is not a new problem.
        steady = pause is None or usual_pause is None or pause <= max(30, 3 * self.interval, 3 * usual_pause)
        if steady and recent == RECENT_ROWS and earlier >= 200:
            found += check_values(name, {c: (middles[2 * i], middles[2 * i + 1], before and before["middles"].get(c)) for i, c in enumerate(sizes)},
                                  self.learned.setdefault(table, look["middles"]), self.rules)
        self.before[table] = look
        if latest and gap and warm:
            age = (clock - latest).total_seconds()
            if age > max(30, 3 * float(gap), 3 * self.interval):
                found.append(symptom("freshness", name, "no new rows", f"newest row is {age:.0f} s old", f"new rows every {float(gap):.0f} s"))
        return found

    def _new_platform(self, identity):
        """The database was created again, so earlier incidents and learned state no longer apply."""
        if self.database is not None:
            self.generation += 1
            self.incidents, self.started = [], time.time()
            self.recent.clear()
            self.before, self.learned, self.known, self.skipped = {}, {}, set(), {}
            self.tail.restart()
            (self.folder / "events.jsonl").unlink(missing_ok=True)
            set_status(self.reports, "SLEEPING")
            self.say("platform rebuilt, starting fresh")
        self.database = identity
        self.save()

    # --- deciding -------------------------------------------------------------
    def belongs(self, item, incident, lineage, clock):
        """Is this new symptom part of an incident that is already open?

        Connected parts of the pipeline fail together, within a run or two. A part that kept working through that time
        and then stops with an error of its own has a new problem. Slow side effects, such as stale data, still join.
        """
        connected = False
        for entity in incident["entities"]:
            first, second = (lineage.find(item["entity"]), lineage.find(entity)) if lineage else (None, None)
            if not first or not second or first == second or any(
                    second in {n for n, _ in lineage.reach(first, d)} for d in ("upstream", "downstream")):
                connected = True
        settled = clock - incident["opened"] > 2 * self.interval + 10
        return connected and not (settled and item["source"] in HARD)

    def handle(self, symptoms):
        """One open incident per connected problem. Repeats and side effects join it."""
        clock, fresh = time.time(), []
        symptoms = [self.masker.data(s) for s in symptoms]
        try:
            lineage = self.source.lineage() if symptoms else None
        except Exception:
            lineage = None
        for s in symptoms:
            home = next((i for i in reversed(self.incidents) if s["key"] in i["keys"]), None)
            if not home:
                home = next((i for i in self.incidents if self.belongs(s, i, lineage, clock)), None)
                public = {k: v for k, v in s.items() if k != "key" and v is not None}
                if home:
                    home["keys"].append(s["key"])
                    if home in fresh:
                        home["signal"].setdefault("also_seen", []).append(public)
                    self.say("symptom joined the open incident", incident=home["signal"]["id"], **public)
                else:
                    stamp = now()
                    name = re.sub(r"[^A-Za-z0-9]+", "-", s["entity"])
                    home = {"keys": [s["key"]], "opened": clock, "investigated": False, "signal": {
                        "id": f"{name}-{stamp[:19].replace('-', '').replace(':', '').replace('T', '-')}",
                        "detected_at": stamp, "detected_by": "watcher", **public}}
                    self.incidents.append(home)
                    fresh.append(home)
                    self.say("symptom detected", incident=home["signal"]["id"], **public)
                home.setdefault("entities", []).append(s["entity"])
            home["last_seen"] = clock
        for incident in fresh:
            while self.recent and clock - self.recent[0] > 3600:
                self.recent.popleft()
            if len(self.recent) >= self.rules["max_incidents_per_hour"]:
                incident["investigated"] = True
                self.say("hourly limit reached, not investigated", incident=incident["signal"]["id"])
                continue
            self.recent.append(clock)
            waiting = self.running or self.queue.qsize()
            self.say("queued, the agent is busy" if waiting else "waking the agent", incident=incident["signal"]["id"])
            self.queue.put((self.generation, incident))
        quiet = max(30, 2.5 * self.interval)
        for incident in [i for i in self.incidents if i["investigated"] and clock - i["last_seen"] > quiet]:
            self.incidents.remove(incident)
            self.say("symptoms are gone, incident closed", incident=incident["signal"]["id"])
            if not self.incidents and not self.running:
                set_status(self.reports, "SLEEPING", incident.get("report"))
        self.save()

    # --- running ----------------------------------------------------------------
    def work(self):
        while True:
            generation, incident = self.queue.get()
            if generation != self.generation:
                continue
            self.running = incident["signal"]["id"]
            try:
                result = Investigation(incident["signal"], lambda m, limits: LiveSource(self.config["platform"], m, limits),
                                       self.config, cancelled=lambda g=generation: g != self.generation).run()
                incident["report"] = result["id"]
                if re.search("ConnectionError|TimeoutError|RateLimitError", result["error"] or "") and incident.get("tries", 0) < 2:
                    incident["tries"] = incident.get("tries", 0) + 1
                    self.say("the model could not be reached, trying again in 30 s", incident=self.running)
                    self.running = None
                    time.sleep(30)
                    self.queue.put((generation, incident))
                    continue
            except Exception:
                traceback.print_exc()
                self.say("the investigation could not run", incident=self.running)
                set_status(self.reports, "SLEEPING")
            incident["investigated"] = True
            self.running = None
            if generation != self.generation:
                set_status(self.reports, "SLEEPING")

    def step(self):
        try:
            symptoms = self.look()
            self.failures = 0
        except Exception as exc:
            self.failures += 1
            print(f"look failed: {type(exc).__name__}: {self.masker.text(exc)[:200]}", flush=True)
            symptoms = self.tail.poll()
            if self.failures * self.rules["every_seconds"] >= 20:
                symptoms.append(symptom("connectivity", "database", "the database cannot be read", self.masker.text(exc)[:200]))
        self.handle(symptoms)

    def run(self):
        set_status(self.reports, "SLEEPING")
        self.say("watching")
        threading.Thread(target=self.work, daemon=True).start()
        while True:
            began = time.monotonic()
            try:
                self.step()
            except Exception:  # whatever goes wrong in one look, the watcher must still be there for the next
                traceback.print_exc()
            time.sleep(max(0.5, self.rules["every_seconds"] - (time.monotonic() - began)))


if __name__ == "__main__":
    Watcher(yaml.safe_load(CONFIG.read_text())).run()
