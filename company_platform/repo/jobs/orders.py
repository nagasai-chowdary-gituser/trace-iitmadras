"""Creates the new customer orders for this run."""
import random
from datetime import datetime, timezone

from jobs.common import job_run, load_calendar, load_config

REGIONS = ["north", "south", "east", "west"]


def open_regions():
    """Regions that take orders today, according to the trading calendar."""
    today = datetime.now(timezone.utc).date()
    closed = {r for c in load_calendar()["closures"] if c["from"] <= today <= c["until"] for r in c["regions"]}
    return [r for r in REGIONS if r not in closed]


def new_order(run_id, regions):
    customer = random.randint(100000, 999999)
    return {
        "customer_name": f"Customer {customer}",
        "customer_email": f"customer{customer}@example.com",
        "customer_phone": f"+91-98{random.randint(0, 99999999):08d}",
        "region": random.choice(regions),
        "amount": round(random.uniform(200, 5000), 2),
        "currency": "INR",
        "run_id": run_id,
    }


def main():
    config = load_config()["orders"]
    with job_run("orders", "svc_orders") as run:
        regions = open_regions()
        count = round(random.randint(config["min_per_run"], config["max_per_run"]) * len(regions) / len(REGIONS))
        if not count:
            run.log("no region is open today")
            return
        orders = [new_order(run.run_id, regions) for _ in range(count)]
        columns = list(orders[0])
        run.conn.cursor().executemany(
            f"INSERT INTO orders ({', '.join(columns)}) VALUES ({', '.join(f'%({c})s' for c in columns)})",
            orders)
        run.rows_out = count
        run.log(f"created {count} orders from {len(regions)} open regions")


if __name__ == "__main__":
    main()
