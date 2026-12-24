"""Checks the SQL and code pages on the running platform. Uses no AI. Ends with a full reset.

    python tests/workbench_check.py        runs on the host, standard library only

Stop the agent first (docker compose stop agent), or it will wake up and investigate these changes.
"""
import json
import urllib.error
import urllib.request

SITE = "http://localhost:4000"
OWN = {"X-Workbench": "1"}
failed = []


def call(path, body=None, headers=OWN):
    request = urllib.request.Request(SITE + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=120) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"null")


def check(name, good, seen=""):
    print("ok  " if good else "FAIL", name, "" if good else seen)
    if not good:
        failed.append(name)


def sql(text):
    return call("/api/sql", {"sql": text})


def changes():
    return call("/api/tables")[1]["changes"]


def main():
    call("/reset", {})
    s, d = sql("SELECT * FROM orders ORDER BY 1 DESC LIMIT 3")
    check("a query returns rows and is not a change", s == 200 and len(d["rows"]) == 3 and not d["changed"], d)
    check("the change list starts empty", changes() == [])
    s, d = sql("UPDATE payments SET amount = NULL WHERE payment_id % 100 = 0")
    check("an update runs and is recorded once with its user", s == 200 and d["count"] > 10 and
          [(c["user"], c["statement"]) for c in changes()] == [("data_engineer", "UPDATE payments SET amount = NULL WHERE payment_id % 100 = 0")], (d, changes()))
    s, d = sql("WITH x AS (DELETE FROM shipments WHERE shipment_id = 1 RETURNING 1) SELECT * FROM x")
    check("a change hidden in a query is recorded", d.get("changed") and len(changes()) == 2, d)
    s, d = sql("ALTER TABLE payments RENAME COLUMN amount TO paid_amount")
    check("a structure change runs and is recorded once", s == 200 and len(changes()) == 3, d)
    check("the operations page survives it", call("/api/platform")[0] == 200)
    s, d = sql("DROP TABLE shipments")
    check("a table can be dropped and the operations page survives", s == 200 and call("/api/platform")[0] == 200, d)
    check("two statements at once are refused", sql("SELECT 1; SELECT 2") == (400, {"detail": "Run one statement at a time."}))
    s, d = sql("SELEC 1")
    check("a typing mistake gives the database's message", s == 400 and "syntax error" in d["detail"], d)
    for text in ("DELETE FROM ops.ddl_audit", "UPDATE ops.job_runs SET status = 'success'", "CREATE ROLE x SUPERUSER", "SET ROLE platform_admin",
                 "COPY orders TO PROGRAM 'id'", "ALTER ROLE agent_ro SUPERUSER"):
        s, d = sql(text)
        check(f"refused: {text}", s == 400, d)
    for name, headers in {"no page header": {}, "another website": {**OWN, "Origin": "http://evil.example"}, "another host name": {**OWN, "Host": "evil.example"}}.items():
        check(f"refused from {name}", call("/api/sql", {"sql": "SELECT 1"}, headers)[0] == 403)
    check("reset refused from another website", call("/reset", {}, {"Origin": "http://evil.example"})[0] == 403)

    files = {f["path"]: f for f in call("/api/code")[1]["files"]}
    check("only jobs and settings can be edited", set(files) == {f"jobs/{n}.py" for n in ("common", "orders", "payments", "shipments", "delivery_dashboard")}
          | {"config/platform.yaml", "config/calendar.yaml"}, set(files))
    f = files["config/platform.yaml"]
    change = {"path": f["path"], "content": f["content"].replace("0.012", "0.015"), "message": "Review premium", "base": f["version"]}
    s, d = call("/api/code", change)
    top = call("/api/code")[1]["commits"][0]
    check("a commit is made in the engineer's name", s == 200 and (top["id"], top["author"], top["message"]) == (d["commit"], "Data Engineer", "Review premium"), (d, top))
    check("an old copy of a file is refused", call("/api/code", {**change, "content": "x"})[0] == 409)
    for path in ("../../etc/passwd", "lineage.json", ".git/config", "jobs/../lineage.json"):
        check(f"cannot write {path}", call("/api/code", {**change, "path": path})[0] == 404)
    s, d = call("/api/code/undo", {"commit": top["id"]})
    after = call("/api/code")[1]
    check("undo restores the file with a new commit", s == 200 and {x["path"]: x["content"] for x in after["files"]}[f["path"]] == f["content"]
          and not any(c["can_undo"] for c in after["commits"]), d)
    check("full reset works", call("/reset", {})[0] == 200 and changes() == [] and all(c["author"] != "Data Engineer" for c in call("/api/code")[1]["commits"]))
    print(f"{len(failed)} failed")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
