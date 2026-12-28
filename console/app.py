"""Live view and approval gate. It relays files the platform and the agent have written and creates no steps.

The only thing it can write is a person's decision, in its own folder. See approvals.py.
"""
import asyncio
import json
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from console import approvals
from console.masking import Masker

LOGS = Path(os.environ.get("COMPANY_LOGS", "/company/logs"))
REPORTS = Path(os.environ.get("REPORTS", "/reports"))
HERE = Path(__file__).resolve().parent
STARTING_LINES = 200
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/ui", StaticFiles(directory=HERE.parent / "ui"))


@app.middleware("http")
async def only_from_this_computer(request, call_next):
    if not approvals.is_local(request.headers):
        return JSONResponse({"detail": "only for this computer"}, 403)
    return await call_next(request)


class Tail:
    """Returns complete new lines of one file."""

    def __init__(self, path):
        self.path, self.offset = path, 0

    def read(self):
        """(lines, restarted)"""
        try:
            size = self.path.stat().st_size
            restarted = size < self.offset
            if restarted:
                self.offset = 0
            if size == self.offset:
                return [], restarted
            with open(self.path, "rb") as fh:
                fh.seek(self.offset)
                data = fh.read()
        except FileNotFoundError:
            restarted, self.offset = self.offset > 0, 0
            return [], restarted
        data = data[:data.rfind(b"\n") + 1]
        self.offset += len(data)
        return data.decode("utf-8", "replace").splitlines(), restarted


def entries(lines):
    """Joins the later lines of a message that spans several lines, such as a database error, to its first line."""
    out = []
    for line in lines:
        if out and not re.match(r"\S*\d{4}-\d\d-\d\d", line):
            out[-1] += "\n" + line
        else:
            out.append(line)
    return out


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def message(kind, **data):
    return f"data: {json.dumps({'kind': kind, **data}, ensure_ascii=False)}\n\n"


async def stream():
    masker, logs = Masker(), {}
    status = trace = incident = live = watcher = gate = None
    first, idle, beat = True, 0, 0
    yield message("hello")
    while True:
        out, lines, restarted = [], [], False
        for path in LOGS.rglob("*.log"):
            logs.setdefault(path, Tail(path))
        for path, tail in logs.items():
            new, again = tail.read()
            restarted |= again
            lines += [(path.stem, text) for text in entries(new)]
        if restarted:
            out.append(message("logs_reset"))
        lines.sort(key=lambda item: item[1][:20])
        batch = []
        for name, text in lines[-STARTING_LINES:] if first else lines:
            level = re.search(r"\b(ERROR|CRITICAL|FATAL|WARNING|WARN)\b", text[:60])
            batch.append({"text": masker.text(text), "level": level[1] if level else "INFO", "source": name})
        if batch:
            out.append(message("logs", lines=batch))
        state = read_json(REPORTS / ".watcher" / "state.json")
        if state and state != watcher:
            watcher = state
            out.append(message("watcher", watching=state.get("watching"), looked_at=state.get("looked_at"), queue=[
                i["signal"] for i in state["incidents"] if not i["investigated"] and i["signal"]["id"] not in (state.get("running"), (read_json(REPORTS / "status.json") or {}).get("incident"))],
                also=[k for i in state["incidents"] if i["signal"]["id"] == state.get("running") for k in i["signal"].get("also_seen", [])]))
        if beat % 4 == 0:  # once a second is enough for people
            packages = approvals.overview(REPORTS)
            if packages != gate:
                gate = packages
                out.append(message("approvals", items=gate))
        beat += 1
        current = read_json(REPORTS / "status.json")
        if current and current != status:
            status = current
            if status.get("incident") != incident:
                incident = status.get("incident")
                trace = Tail(folder(incident) / "trace.jsonl") if incident and folder(incident) else None
                out.append(message("incident", id=incident))
            out.append(message("status", **status))
        if trace:
            events = [json.loads(e) for e in trace.read()[0]]
            if events:
                out.append(message("trace", events=events))
            now = read_json(trace.path.with_name("live.json"))
            if now != live:
                live = now
                out.append(message("live", now=live or None))
        first = False
        idle = 0 if out else idle + 1
        if idle >= 60:
            out, idle = [": still here\n\n"], 0
        for item in out:
            yield item
        await asyncio.sleep(0.25)


def folder(name):
    """The report folder, or None if the name is not a plain folder name."""
    return REPORTS / name if re.fullmatch(r"[A-Za-z0-9_-]+", name or "") and (REPORTS / name).is_dir() else None


@app.get("/")
def page():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/stream")
def events():
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.get("/incidents")
def incidents():
    """Finished reports, newest first."""
    found = []
    for path in REPORTS.glob("*/diagnosis.json"):
        r = read_json(path)
        if r and "diagnosis" in r:
            found.append({"id": path.parent.name, "at": path.stat().st_mtime, "title": r["diagnosis"]["title"],
                          "verdict": r["diagnosis"]["verdict"], "confidence": r["confidence"]["score"], "seconds": r["usage"]["seconds"]})
    return sorted(found, key=lambda r: -r["at"])[:200]


@app.get("/incidents/{name}")
def incident(name: str):
    path = folder(name)
    if not path or not (path / "trace.jsonl").is_file():
        raise HTTPException(404)
    return [json.loads(line) for line in (path / "trace.jsonl").read_text(encoding="utf-8").splitlines()]


@app.get("/incidents/{name}/approval")
def approval(name: str):
    """The package and its decisions, or null if there is nothing to decide."""
    path = folder(name)
    if not path:
        raise HTTPException(404)
    return approvals.details(path)


@app.post("/incidents/{name}/decision")
async def decide(name: str, request: Request):
    """Records what a person decided. It never carries anything out."""
    path = folder(name)
    if not path or request.headers.get("x-approval") != "1":
        raise HTTPException(404 if not path else 403)
    try:
        body = await request.json()
        return approvals.record(path, body if isinstance(body, dict) else {})
    except approvals.Refused as exc:
        return JSONResponse({"detail": exc.reason}, exc.status)
    except ValueError:
        return JSONResponse({"detail": "This was not a valid request."}, 400)


@app.get("/console.{kind}")
def asset(kind: str):
    if kind not in ("css", "js"):
        raise HTTPException(404)
    return FileResponse(HERE / f"console.{kind}", headers={"Cache-Control": "no-cache"})
