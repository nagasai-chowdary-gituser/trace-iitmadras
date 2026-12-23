"""Small state files that the console reads."""
import json
import os
from pathlib import Path

from agent.evidence import now


def write_atomic(path, data):
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(temp, path)


def set_status(reports, status, incident=None):
    write_atomic(Path(reports) / "status.json", {"status": status, "incident": incident, "since": now()})
