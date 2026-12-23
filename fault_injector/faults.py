"""Break and reset actions. Each works like a real release: edit files, commit, let the platform pick it up."""
import re
import subprocess

from company_platform.settings import REPO, admin_conn, cycle_lock


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, text=True).stdout


def edit(path, pattern, replacement):
    target = REPO / path
    text, count = re.subn(pattern, replacement, target.read_text())
    if not count:
        raise RuntimeError(f"nothing to change in {path}")
    target.write_text(text)


def commit(message):
    git("add", "-A")
    git("commit", "-m", message)


def add_migration(name, statement):
    folder = REPO / "db" / "migrations"
    number = max(int(p.name[:3]) for p in folder.glob("*.sql")) + 1
    (folder / f"{number:03d}_{name}.sql").write_text(statement + "\n")


def toggle(path, key, first, second):
    """A harmless setting change, so the faulty commit is never the only or the latest one."""
    text = (REPO / path).read_text()
    old, new = (first, second) if f"{key}: {first}" in text else (second, first)
    edit(path, rf"{key}: {old}\b", f"{key}: {new}")


class RenamedField:
    key, label = "a", "Rename a field in the orders schema"

    def active(self):
        return "total_amount" in (REPO / "jobs/orders.py").read_text()

    def start(self):
        toggle("config/platform.yaml", "request_timeout_seconds", "10", "12")
        commit("Adjust provider timeout")
        edit("jobs/orders.py", r"\bamount\b", "total_amount")
        add_migration("orders_fields", "ALTER TABLE orders RENAME COLUMN amount TO total_amount;")
        commit("Tidy up orders module")
        toggle("config/platform.yaml", "default_carrier", "surface", "ground")
        commit("Update carrier label")

    def reset(self):
        edit("jobs/orders.py", r"\btotal_amount\b", "amount")
        add_migration("orders_fields", "ALTER TABLE orders RENAME COLUMN total_amount TO amount;")
        commit("Restore previous orders module")
        with admin_conn() as conn:  # repair rows written while broken
            conn.execute("UPDATE payments p SET amount = COALESCE(to_jsonb(o)->>'total_amount', "
                         "to_jsonb(o)->>'amount')::numeric FROM orders o "
                         "WHERE o.order_id = p.order_id AND p.amount IS NULL")


FAULTS = {f.key: f for f in [RenamedField()]}


def act(key, action):
    fault = FAULTS[key]
    with cycle_lock():
        if fault.active() == (action == "break"):
            return "no change needed"
        fault.start() if action == "break" else fault.reset()
    return "done"
