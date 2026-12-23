"""Publishes a per-region snapshot of recently dispatched parcels."""
from jobs.common import job_run, load_config


def main():
    window = load_config()["dashboard"]["window_minutes"]
    with job_run("delivery_dashboard", "svc_dashboard") as run:
        rows = run.conn.execute(
            "SELECT region, count(*) AS parcels, sum(insured_value) AS total FROM shipments "
            "WHERE shipped_at > now() - make_interval(mins => %s) GROUP BY region", (window,)).fetchall()
        run.rows_in = sum(r["parcels"] for r in rows)
        for r in rows:
            run.conn.execute("INSERT INTO delivery_dashboard VALUES (now(), %s, %s, %s)",
                             (r["region"], r["parcels"], r["total"]))
        run.rows_out = len(rows)
        if rows:
            run.log(f"published snapshot for {len(rows)} regions, {run.rows_in} parcels")
        else:
            run.log(f"no parcels in the last {window} minutes, nothing published", "WARNING")


if __name__ == "__main__":
    main()
