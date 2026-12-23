"""Serves the company's operations page and the fault controls on localhost:4000.

The controls' state and logs never reach the company logs, database or repository.
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import company_platform
from company_platform.bootstrap import rebuild
from company_platform.operations import snapshot
from fault_injector.faults import FAULTS, act

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/ui", StaticFiles(directory=Path(__file__).resolve().parents[1] / "ui"))


@app.get("/")
def page():
    return FileResponse(Path(company_platform.__file__).parent / "web" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/api/platform")
def platform():
    return snapshot()


@app.get("/faults")
def faults():
    return [{"key": f.key, "label": f.label, "detail": f.detail, "active": f.active()} for f in FAULTS.values()]


@app.post("/reset")
def full_reset():
    rebuild()
    return {"result": "done"}


@app.post("/faults/{key}/{action}")
def trigger(key: str, action: str):
    if key not in FAULTS or action not in ("break", "reset"):
        raise HTTPException(404)
    return {"result": act(key, action)}
