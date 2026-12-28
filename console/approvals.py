"""The human approval gate. Shows the agent's packages and records what a person decides.

It applies nothing: this container has no connection to the platform, its code or its database. The agent cannot see
the decisions folder, so it can neither approve its own work nor act on an approval.
"""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from console.masking import Masker

DECISIONS = Path(os.environ.get("DECISIONS", "/decisions"))
FINAL = {"approve": "approved", "reject": "rejected"}
writing = threading.Lock()


class Refused(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status, self.reason = status, reason


def is_local(headers):
    """Another website open in the same browser must not be able to press Approve."""
    host, origin = headers.get("host", ""), headers.get("origin")
    return urlsplit(f"//{host}").hostname in ("localhost", "127.0.0.1") and (not origin or urlsplit(origin).netloc == host)


def digest(folder):
    """The same fingerprint that the agent calculates in agent/package.py. A test compares the two."""
    total = hashlib.sha256()
    for path in sorted(p for p in Path(folder).iterdir() if p.is_file()):
        total.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def decisions(name):
    try:
        lines = (DECISIONS / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines if line.strip()]


def state(folder):
    """None if there is nothing to decide. A final decision only counts for exactly the files it was made for."""
    package = folder / "approval"
    if not (package / "package.json").is_file():
        return None
    sha, made = digest(package), decisions(folder.name)
    final = next((d for d in made if d["decision"] in FINAL and d["package_sha256"] == sha), None)
    return {"id": folder.name, "sha256": sha, "state": FINAL[final["decision"]] if final else "waiting", "decisions": made,
            "changed": not final and any(d["decision"] in FINAL for d in made)}


def details(folder):
    found = state(folder)
    if found:
        package = folder / "approval"
        found["package"] = json.loads((package / "package.json").read_text(encoding="utf-8"))
        found["files"] = {p.name: p.read_text(encoding="utf-8") for p in sorted(package.iterdir()) if p.suffix in (".patch", ".sql")}
    return found


def overview(reports):
    """Every package with its state, newest first."""
    found = [state(p.parent.parent) for p in sorted(reports.glob("*/approval/package.json"), key=lambda p: -p.stat().st_mtime)]
    return [{k: f[k] for k in ("id", "state", "sha256")} | {"decisions": len(f["decisions"])} for f in found if f]


def record(folder, body):
    """Adds one line to the decision file. Nothing else happens, whatever the decision is."""
    decision, person, comment, sha = (str(body.get(k) or "").strip() for k in ("decision", "name", "comment", "sha256"))
    if decision not in (*FINAL, "ask"):
        raise Refused(400, "The decision must be approve, reject or ask.")
    if not 2 <= len(person) <= 80 or len(comment) > 2000:
        raise Refused(400, "Give your name, and a comment of at most 2000 characters.")
    with writing:
        now = details(folder)
        if not now:
            raise Refused(404, "This incident has no approval package.")
        if now["state"] != "waiting":
            raise Refused(409, f"This package was already {now['state']}. A final decision cannot be changed.")
        if sha != now["sha256"]:
            raise Refused(409, "The package is not the one you were shown. Open it again before you decide.")
        open_points = [c["text"] for c in now["package"]["checks"] if not c["passed"]]
        if not comment and (decision != "approve" or open_points):
            raise Refused(400, "Say why in the comment." if decision != "ask" else "Write what you want to know.")
        line = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "incident": folder.name, "decision": decision, "name": " ".join(person.split()),
                "comment": Masker().text(comment), "package_sha256": sha, "checks_not_passed": open_points, "applied": False}
        with open(DECISIONS / f"{folder.name}.jsonl", "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    return details(folder)
