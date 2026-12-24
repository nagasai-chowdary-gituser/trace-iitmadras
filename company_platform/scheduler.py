"""Runs the pipeline once per interval, always from the company repository's working tree."""
import json
import subprocess
import sys
import time

from company_platform.migrate import apply_migrations, log
from company_platform.settings import INTERVAL, REPO, cycle_lock


def crash(stderr):
    """Where and why, from the end of a Python traceback."""
    lines = [line.strip() for line in stderr.strip().splitlines()]
    place = next((line for line in reversed(lines) if line.startswith("File ") and str(REPO) in line), "")
    return " ".join(filter(None, [lines[-1][:300], place and f"at {place.replace(str(REPO) + '/', '')}"]))


def run_cycle():
    with cycle_lock():
        apply_migrations()
        jobs = json.loads((REPO / "lineage.json").read_text())["jobs"]
        for job in jobs:
            module = job["code"].removesuffix(".py").replace("/", ".")
            result = subprocess.run([sys.executable, "-m", module], cwd=REPO,
                                    capture_output=True, text=True, timeout=max(60, INTERVAL))
            if result.returncode:
                log(f"job {job['name']} exited with code {result.returncode}", "WARNING")
                if result.stderr.strip():  # it crashed before or outside its own error handling, so it logged nothing itself
                    log(f"job {job['name']} crashed: {crash(result.stderr)}", "ERROR")


def main():
    while True:
        started = time.monotonic()
        try:
            run_cycle()
        except Exception as exc:  # keep scheduling, like a real scheduler would
            log(f"cycle failed: {type(exc).__name__}: {exc}", "ERROR")
        time.sleep(max(1, INTERVAL - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
