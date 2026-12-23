"""Read-only live view. It only relays files the platform and the agent have written; it creates no steps."""
import asyncio
import json
import os
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse

from console.masking import Masker

LOGS = Path(os.environ.get("COMPANY_LOGS", "/company/logs"))
REPORTS = Path(os.environ.get("REPORTS", "/reports"))
STARTING_LINES = 150
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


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


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def message(kind, **data):
    return f"data: {json.dumps({'kind': kind, **data}, ensure_ascii=False)}\n\n"


async def stream():
    masker, logs = Masker(), {}
    watcher, status, trace, incident, live = Tail(REPORTS / ".watcher" / "events.jsonl"), None, None, None, None
    first, idle = True, 0
    yield message("hello")
    while True:
        out, lines, restarted = [], [], False
        for path in LOGS.rglob("*.log"):
            logs.setdefault(path, Tail(path))
        for path, tail in logs.items():
            new, again = tail.read()
            restarted |= again
            lines += new
        if restarted:
            out.append(message("logs_reset"))
        lines.sort(key=lambda text: text[:20])
        for text in lines[-STARTING_LINES:] if first else lines:
            level = re.search(r"\b(ERROR|CRITICAL|FATAL|WARNING|WARN)\b", text[:60])
            out.append(message("log", text=masker.text(text), level=level[1] if level else "INFO"))
        events, again = watcher.read()
        if again:
            out.append(message("watch_reset"))
        out += [message("watch", event=json.loads(e)) for e in events]
        current = read_json(REPORTS / "status.json")
        if current and current != status:
            status = current
            if status.get("incident") != incident:
                incident = status.get("incident")
                safe = incident and re.fullmatch(r"[A-Za-z0-9_-]+", incident)
                trace = Tail(REPORTS / incident / "trace.jsonl") if safe else None
                out.append(message("incident", id=incident))
            out.append(message("status", **status))
        if trace:
            out += [message("trace", event=json.loads(e)) for e in trace.read()[0]]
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


@app.get("/")
def page():
    return FileResponse(Path(__file__).parent / "index.html")


@app.get("/stream")
def events():
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})
