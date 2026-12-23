"""Charges every order that has no payment yet, in batches, through the payment provider."""
import json
import time
import urllib.error
import urllib.request

from jobs.common import job_run, load_config


def charge(batch, config):
    body = json.dumps({"charges": [
        {"reference": p["order_id"], "amount": p["amount"], "currency": p["currency"]} for p in batch]})
    request = urllib.request.Request(config["provider_url"], data=body.encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=config["request_timeout_seconds"]) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"payment provider returned HTTP {exc.code}: {exc.read().decode()}") from exc


def to_payment(order):
    amount = order.get("amount")
    return {
        "order_id": order["order_id"],
        "region": order["region"],
        "amount": float(amount) if amount is not None else None,
        "currency": order["currency"],
    }


def main():
    config = load_config()["payments"]
    with job_run("payments", "svc_payments") as run:
        orders = run.conn.execute(
            "SELECT o.* FROM orders o LEFT JOIN payments p USING (order_id) "
            "WHERE p.order_id IS NULL ORDER BY o.order_id LIMIT %s", (config["max_per_run"],)).fetchall()
        run.rows_in = len(orders)
        size = config["batch_size"]
        for start in range(0, len(orders), size):
            if start:
                time.sleep(config["pause_seconds"])
            batch = [to_payment(o) for o in orders[start:start + size]]
            charge(batch, config)
            run.conn.cursor().executemany(
                "INSERT INTO payments (order_id, region, amount, currency, status) "
                "VALUES (%(order_id)s, %(region)s, %(amount)s, %(currency)s, 'captured')", batch)
            run.rows_out += len(batch)
        run.log(f"captured {run.rows_out} payments in batches of {size}")


if __name__ == "__main__":
    main()
