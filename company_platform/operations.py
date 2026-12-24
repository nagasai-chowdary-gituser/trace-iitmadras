"""Live figures for the operations page. Everything comes from the company database; nothing is made up."""
import json
import statistics

import psycopg
from psycopg.rows import dict_row

from company_platform.settings import INTERVAL, REPO, admin_conn

LABELS = {"orders": "Orders", "payments": "Payments", "shipments": "Shipments", "delivery_dashboard": "Dashboard"}


def stage(name, runs):
    done = [r for r in runs if r["status"] != "running"]
    if not runs:
        return {"name": name, "label": LABELS.get(name, name), "state": "waiting"}
    last = done[0] if done else runs[0]
    usual = [r["rows_out"] for r in done[1:] if r["status"] == "success" and r["rows_out"]]
    usual = round(statistics.median(usual)) if usual else None
    rows = last["rows_out"]
    state = "failed" if last["status"] == "failed" else "ok"
    if state == "ok" and usual and rows is not None and rows < usual / 2:
        state = "low"
    return {"name": name, "label": LABELS.get(name, name), "state": state, "running": runs[0]["status"] == "running",
            "rows": rows, "usual": usual, "last_run": last["finished_at"] or last["started_at"], "error": last["error"]}


# to_jsonb keeps the page alive when someone renames or drops a column: the value is then simply missing.
ORDERS = """
    SELECT o.order_id, o.created_at, to_jsonb(o)->>'region' AS region,
           COALESCE(to_jsonb(o)->>'amount', to_jsonb(o)->>'total_amount')::float AS amount,
           p.order_id IS NOT NULL AS paid, (to_jsonb(p)->>'amount') IS NULL AS no_amount, s.payment_id IS NOT NULL AS shipped
    FROM (SELECT *, row_number() OVER (PARTITION BY run_id ORDER BY order_id DESC) AS n FROM orders
          WHERE order_id > (SELECT max(order_id) - 400 FROM orders)) o  -- a few orders from each of the latest runs
    LEFT JOIN payments p USING (order_id) LEFT JOIN shipments s USING (payment_id)
    WHERE o.n <= 3 ORDER BY o.order_id DESC LIMIT 15"""
WAITING = """
    SELECT count(*) AS n FROM orders o LEFT JOIN payments p USING (order_id)
    LEFT JOIN shipments s USING (payment_id) WHERE s.payment_id IS NULL"""


def attempt(conn, query):
    """Rows, or None when a table or column this query needs is gone."""
    try:
        with conn.transaction():
            return conn.execute(query).fetchall()
    except (psycopg.errors.ProgrammingError, psycopg.errors.DataError):
        return None


def snapshot():
    names = [j["name"] for j in json.loads((REPO / "lineage.json").read_text())["jobs"]]
    with admin_conn(row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        runs = conn.execute("SELECT job, status, started_at, finished_at, rows_out, error FROM ops.job_runs "
                            "ORDER BY run_id DESC LIMIT 260").fetchall()
        orders = attempt(conn, ORDERS) or []
        waiting = attempt(conn, WAITING)
        waiting = waiting[0]["n"] if waiting else None
        now = conn.execute("SELECT now() AS t").fetchone()["t"]
    by_job = {n: [r for r in runs if r["job"] == n] for n in names}
    stages = [stage(n, by_job[n]) for n in names]
    points = [{"at": r["started_at"], names[0]: r["rows_out"] or 0} for r in by_job[names[0]] if r["status"] != "running"][:40]
    parcels = [r for r in by_job["shipments"] if r["status"] != "running"]
    for p in points:  # the shipments run that belongs to the same cycle
        match = [r for r in parcels if 0 <= (r["started_at"] - p["at"]).total_seconds() < INTERVAL]
        p["shipments"] = (match[-1]["rows_out"] or 0) if match else None
    return {"now": now, "interval": INTERVAL, "stages": stages, "orders": orders, "waiting": waiting,
            "last_run": max((s["last_run"] for s in stages if s.get("last_run")), default=None), "throughput": points[::-1]}
