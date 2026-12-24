"""Makes real mistakes through the SQL and code pages and shows what the agent concludes. Costs API money: four investigations.

    python tests/real_mistakes.py [case ...]        runs on the host, standard library only, demo mode

Each case starts from a full reset. Read the answers yourself; the expected cause is printed next to each one.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"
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


def main():
    for name in sys.argv[1:] or CASES:
        call("/reset", {})
        time.sleep(75)  # the watcher needs a few healthy runs
        known = {p.parent.name for p in REPORTS.glob("*/diagnosis.json")}
        done, start = make(CASES[name]), time.monotonic()
        new = []
        while not new and time.monotonic() - start < 700:
            time.sleep(2)
            new = [p for p in REPORTS.glob("*/diagnosis.json") if p.parent.name not in known]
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
        print("total", round(time.monotonic() - start), "s |", json.dumps(usage), flush=True)


if __name__ == "__main__":
    main()
