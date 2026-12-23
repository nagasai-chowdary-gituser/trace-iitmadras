"""Small state files that the console reads."""
import json
import os
import time
import uuid
from pathlib import Path

from agent.evidence import now


def write_atomic(path, data):
    """Several investigations may write the same file at once. This is only for display, so it never stops one."""
    path = Path(path)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    for attempt in range(5):
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
            os.replace(temp, path)
            return
        except OSError as exc:  # some shared folders refuse a replace while the file is being read
            problem = exc
            time.sleep(0.05 * (attempt + 1))
    temp.unlink(missing_ok=True)
    print(f"could not write {path.name}: {type(problem).__name__}", flush=True)


def set_status(reports, status, incident=None):
    write_atomic(Path(reports) / "status.json", {"status": status, "incident": incident, "since": now()})
