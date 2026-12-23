"""Leaves the healthy platform alone and reports every alert. Each one is a false alert.

    python tests/healthy_run.py [minutes]        default 30; runs on the host, standard library only
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "reports" / ".watcher"
QUIET = {"platform rebuilt, starting fresh", "watching"}


def main():
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    urllib.request.urlopen(urllib.request.Request("http://localhost:4000/reset", method="POST"), timeout=120).read()
    time.sleep(8)
    end, looks, stale, seen = time.monotonic() + minutes * 60, set(), 0, {}
    while time.monotonic() < end:
        time.sleep(5)
        try:
            looks.add(json.loads((FOLDER / "state.json").read_text(encoding="utf-8"))["looked_at"])
        except (OSError, ValueError):
            stale += 1
        events = FOLDER / "events.jsonl"
        for line in events.read_text(encoding="utf-8").splitlines() if events.exists() else []:
            if line not in seen and json.loads(line)["event"] not in QUIET:
                seen[line] = True
                print(line, flush=True)
    with urllib.request.urlopen("http://localhost:4000/api/platform", timeout=30) as reply:
        runs = json.load(reply)["throughput"]
    alerts = sum('"symptom detected"' in line for line in seen)
    print(f"{minutes:g} minutes, {alerts} false alerts, {len(seen)} watcher events in all. "
          f"The watcher was seen looking {len(looks)} times. Last pipeline run {runs[-1]['at']}.")
    sys.exit(1 if seen else 0)


if __name__ == "__main__":
    main()
