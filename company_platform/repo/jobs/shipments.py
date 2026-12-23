"""Books an insured parcel for every captured payment."""
import random
from decimal import Decimal

from jobs.common import job_run, load_config

REGIONS = ["north", "south", "east", "west"]


def main():
    config = load_config()["shipments"]
    rate = Decimal(config["premium_rate"])
    with job_run("shipments", "svc_shipments") as run:
        payments = run.conn.execute(
            "SELECT p.payment_id, p.amount AS declared_value FROM payments p "
            "LEFT JOIN shipments s USING (payment_id) WHERE s.payment_id IS NULL "
            "ORDER BY p.payment_id LIMIT %s", (config["max_per_run"],)).fetchall()
        run.rows_in = len(payments)
        unpriced = [p for p in payments if p["declared_value"] is None]
        if unpriced:
            raise ValueError(f"cannot calculate insurance premium for {len(unpriced)} of {len(payments)} "
                             "parcels: declared value is missing")
        run.conn.cursor().executemany(
            "INSERT INTO shipments (payment_id, region, insured_value, premium, status) "
            "VALUES (%s, %s, %s, %s, 'dispatched')",
            [(p["payment_id"], random.choice(REGIONS), p["declared_value"],
              (p["declared_value"] * rate).quantize(Decimal("0.01"))) for p in payments])
        run.rows_out = len(payments)
        run.log(f"dispatched {len(payments)} parcels by {config['default_carrier']} carrier")


if __name__ == "__main__":
    main()
