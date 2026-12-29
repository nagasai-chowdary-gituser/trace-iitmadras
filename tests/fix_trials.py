"""Free check of the fix test: known mistakes, with good and bad fixes written by hand. Uses no AI.

    python tests/fix_trials.py          starts one throwaway sandbox per case, a few at a time
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IMAGE = "self-healing-platform-sandbox"
FILL = "UPDATE payments p SET amount = o.{} FROM orders o WHERE o.order_id = p.order_id AND p.amount IS NULL"
RENAME = ("sed -i 's/\\bamount\\b/total_amount/g' jobs/orders.py; "
          "echo 'ALTER TABLE orders RENAME COLUMN amount TO total_amount;' > db/migrations/090_x.sql")
READ = {"path": "jobs/payments.py", "old_text": 'order.get("amount")', "new_text": 'order.get("total_amount")'}
BATCH = "sed -i 's/batch_size: 20/batch_size: 60/' config/platform.yaml"


def size(n):
    return {"path": "config/platform.yaml", "old_text": "batch_size: 60", "new_text": f"batch_size: {n}"}


# name: (shell change to commit, bad statement, file edits, [(statement, rollback)], check, expected result, expected rollback)
CASES = {
    "rename, complete fix": (RENAME, None, [READ], [(FILL.format("total_amount"), None)], "SELECT count(*) = 0 FROM payments WHERE amount IS NULL", "works", "restored, except stored data"),
    "rename, damaged rows forgotten": (RENAME, None, [READ], [], "SELECT count(*) = 0 FROM payments WHERE amount IS NULL", "partly works", "restored"),
    "batch size, good fix": (BATCH, None, [size(20)], [], None, "works", "restored"),
    "batch size, wrong fix": (BATCH, None, [size(45)], [], None, "does not work", "restored"),
    "lost access, good fix": (None, "REVOKE SELECT ON payments FROM svc_shipments", [], [("GRANT SELECT ON payments TO svc_shipments", "REVOKE SELECT ON payments FROM svc_shipments")], None, "works", "restored"),
    "lost access, bad rollback": (None, "REVOKE SELECT ON payments FROM svc_shipments", [], [("GRANT SELECT ON payments TO svc_shipments", "SELECT 1")], None, "works", "not fully restored"),
    "emptied amounts, good repair": (None, "UPDATE payments SET amount = NULL", [], [(FILL.format("amount"), None)], None, "works", "restored, except stored data"),
    "emptied amounts, no repair": (None, "UPDATE payments SET amount = NULL", [size(20) | {"old_text": "batch_size: 20", "new_text": "batch_size: 19"}], [], None, "partly works", "restored"),
    "fix that breaks another job": (BATCH, None, [size(20), {"path": "jobs/delivery_dashboard.py", "old_text": "def main():", "new_text": "def main():\n    raise ValueError('x')"}], [], None, "causes a new problem", "restored"),
}


def run(name):
    from agent.replay.client import judge_fix
    change, bad, files, statements, check, want, undo = CASES[name]
    plan = {"statements": [{"statement": bad}] if bad else [], "checks": [check] if check else [],
            "undo": {"statement": 0} if bad else {"commit": "HEAD"},
            "fix": {"files": files, "statements": [{"statement": s, "rollback": r} for s, r in statements]}}
    script = f"""set -e
cp -r /opt/company/company_platform/repo /work/src; cd /work/src; git init -q; git config user.name t; git config user.email t@example.com
git add -A; git commit -qm start
{change or 'echo "# note" >> docs/runbook.md'}
git add -A; git commit -qm change; HEAD=$(git rev-parse HEAD)
cd /opt/company; sh company_platform/sandbox.sh >/dev/null 2>&1 &
for i in $(seq 40); do sleep 0.5; python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000')" 2>/dev/null && break; done
cat /dev/stdin <&3 | sed "s/HEAD/$(git -C /work/src rev-parse HEAD)/g" | SOURCE_REPO=/work/src python3 -m company_platform.replica
"""
    done = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "--tmpfs", "/tmp", "--tmpfs", "/work:mode=1777",
                           *(x for k, v in {"DB_HOST": "127.0.0.1", "DB_NAME": "replica", "DB_ADMIN_USER": "platform_admin", "DB_ADMIN_PASSWORD": "x", "DB_SERVICE_PASSWORD": "x",
                                            "AGENT_DB_PASSWORD": "x", "REPLICA_COMMAND": "true", "HOME": "/tmp",
                                            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "*"}.items() for x in ("-e", f"{k}={v}")),
                           IMAGE, "bash", "-c", "exec 3<&0; " + script], input=json.dumps(plan | {"state": "HEAD"}), capture_output=True, text=True, timeout=200)
    events = [json.loads(x) for x in done.stdout.splitlines() if x.startswith("{")]
    if not events or events[-1]["type"] != "result":
        return name, False, (events[-1:] or done.stderr[-600:]), None
    verdict = judge_fix(events[-1])
    return name, (verdict["outcome"], verdict["rollback"]["outcome"]) == (want, undo), verdict, events[-1]


if __name__ == "__main__":
    wanted = sys.argv[1:] or list(CASES)
    failed = 0
    with ThreadPoolExecutor(5) as pool:
        for name, good, verdict, _ in pool.map(run, wanted):
            failed += not good
            print("ok  " if good else "FAIL", name, "->", (verdict["outcome"], verdict["rollback"]["outcome"], [c["passed"] for c in verdict["checks"]]) if good else json.dumps(verdict, indent=1), flush=True)
    sys.exit(bool(failed))
