"""Creates the new customer orders for this minute."""
import random

from jobs.common import job_run, load_config

REGIONS = ["north", "south", "east", "west"]


def new_order(run_id):
    customer = random.randint(100000, 999999)
    return {
        "customer_name": f"Customer {customer}",
        "customer_email": f"customer{customer}@example.com",
        "customer_phone": f"+91-98{random.randint(0, 99999999):08d}",
        "region": random.choice(REGIONS),
        "amount": round(random.uniform(200, 5000), 2),
        "currency": "INR",
        "run_id": run_id,
    }


def main():
    config = load_config()["orders"]
    with job_run("orders", "svc_orders") as run:
        count = random.randint(config["min_per_run"], config["max_per_run"])
        orders = [new_order(run.run_id) for _ in range(count)]
        columns = list(orders[0])
        run.conn.cursor().executemany(
            f"INSERT INTO orders ({', '.join(columns)}) VALUES ({', '.join(f'%({c})s' for c in columns)})",
            orders)
        run.rows_out = count
        run.log(f"created {count} orders")


if __name__ == "__main__":
    main()
