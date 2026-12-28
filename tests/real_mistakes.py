"""Makes real mistakes through the SQL and code pages and shows what the agent concludes. Costs API money: four investigations.

    python tests/real_mistakes.py [--max-tokens N] [case ...]        runs on the host, standard library only, demo mode

The agent container is stopped at the end, and at once if all runs together use more than N tokens.

Each case starts from a full reset. Read the answers yourself; the expected cause is printed next to each one.
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
CASES = {
    "sql-rename": ("sql", "ALTER TABLE payments RENAME COLUMN amount TO paid_amount"),
    "sql-update": ("sql", "UPDATE payments SET amount = NULL WHERE paid_at > now() - interval '1 day'"),
    "code-typo": ("jobs/payments.py", 'order.get("amount")', 'order["amout"]', "Simplify payment mapping"),
    "code-premium": ("jobs/shipments.py", 'Decimal(config["premium_rate"])', 'Decimal(config["premium_rate"]) * 100', "Treat premium rate as a percentage"),
}


def call(path, body=None):
    request = urllib.request.Request("http://localhost:4000" + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Workbench": "1"})
    with urllib.request.urlopen(request, timeout=120) as reply:
        return json.load(reply)


def make(case):
    if case[0] == "sql":
        return call("/api/sql", {"sql": case[1]})["command"]
    path, old, new, message = case
    f = {x["path"]: x for x in call("/api/code")["files"]}[path]
    assert old in f["content"], path
    return call("/api/code", {"path": path, "content": f["content"].replace(old, new), "message": message, "base": f["version"]})["commit"]


def events(folder):
    try:
        return [json.loads(line) for line in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    except (OSError, ValueError):
        return []


def tokens(known):
    """Everything used by investigations that started after this script."""
    return sum(max((e["total_tokens"] for e in events(p) if e["type"] == "model_end"), default=0)
               for p in {t.parent for t in REPORTS.glob("*/trace.jsonl")} - known)


def stop_agent():
    subprocess.run(["docker", "stop", "-t", "2", "self-healing-platform-agent-1"], capture_output=True)


def main():
    args, limit = sys.argv[1:], 950_000
    if args[:1] == ["--max-tokens"]:
        limit, args = int(args[1]), args[2:]
    before = {t.parent for t in REPORTS.glob("*/trace.jsonl")}
    try:
        run(args or list(CASES), before, limit)
    finally:
        stop_agent()
        print("agent stopped, tokens used in total:", tokens(before))


def run(names, before, limit):
    for name in names:
        call("/reset", {})
        time.sleep(75)  # the watcher needs a few healthy runs
        known = {p.parent for p in REPORTS.glob("*/trace.jsonl")}
        done, start = make(CASES[name]), time.monotonic()
        new = []
        while not new and time.monotonic() - start < 700:
            time.sleep(2)
            if tokens(before) > limit:
                stop_agent()
                sys.exit("token limit reached")
            new = [p.parent / "diagnosis.json" for p in REPORTS.glob("*/trace.jsonl") if p.parent not in known  # DONE: it has stopped at the gate
                   and any(e["type"] == "status" and e["status"] == "DONE" for e in events(p.parent))]
        call("/reset", {})  # stop here, so that side effects do not start a second investigation
        print(f"\n== {name}: {' | '.join(CASES[name])} -> {done}")
        if not new:
            print("the agent gave no answer")
            continue
        time.sleep(1)
        d, usage = json.loads(new[0].read_text(encoding="utf-8")), json.loads((new[0].parent / "usage.json").read_text(encoding="utf-8"))
        print(new[0].parent.name, "| signal:", d.get("signal", {}).get("symptom"))
        c = d["diagnosis"]
        print(c["verdict"], f"{d['confidence']['score']:.0%}", "| replay:", d["replay"]["outcome"], "| change:", c["root_cause"].get("change_ref"))
        print(c["root_cause"]["statement"])
        fix = d["remediation"]
        if fix["status"] == "ready":
            print("repair:", fix["plan"]["summary"], "| sandbox:", fix["test"]["outcome"], "| rollback:", (fix["test"].get("rollback") or {}).get("outcome"), "| risk:", fix["risk"]["level"], "| attempts:", fix["attempts"])
            print(d.get("package", {}).get("ask") or "see approval/package.md")
        else:
            print("no repair:", fix["reason"])
        print("total", round(time.monotonic() - start), "s |", json.dumps(usage), flush=True)


if __name__ == "__main__":
    main()
