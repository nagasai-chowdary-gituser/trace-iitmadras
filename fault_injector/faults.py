"""Break and reset actions. Each works like a real release: edit files, commit, let the platform pick it up."""
import re
import subprocess
from datetime import datetime, timedelta, timezone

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


def surrounded(message, change):
    """Commit a change between two harmless ones."""
    toggle("config/platform.yaml", "request_timeout_seconds", "10", "12")
    commit("Adjust provider timeout")
    change()
    if message:
        commit(message)
    toggle("config/platform.yaml", "default_carrier", "surface", "ground")
    commit("Update carrier label")


class RenamedField:
    key, label = "a", "Rename an order field"
    detail = "Orders stores its amount under a new column name. Payments is not told."

    def active(self):
        return "total_amount" in (REPO / "jobs/orders.py").read_text()

    def start(self):
        def change():
            edit("jobs/orders.py", r"\bamount\b", "total_amount")
            add_migration("orders_fields", "ALTER TABLE orders RENAME COLUMN amount TO total_amount;")
        surrounded("Tidy up orders module", change)

    def reset(self):
        edit("jobs/orders.py", r"\btotal_amount\b", "amount")
        add_migration("orders_fields", "ALTER TABLE orders RENAME COLUMN total_amount TO amount;")
        commit("Restore previous orders module")
        with admin_conn() as conn:  # repair rows written while broken
            conn.execute("UPDATE payments p SET amount = COALESCE(to_jsonb(o)->>'total_amount', "
                         "to_jsonb(o)->>'amount')::numeric FROM orders o "
                         "WHERE o.order_id = p.order_id AND p.amount IS NULL")


class LargeBatches:
    key, label = "b", "Raise the payment batch size"
    detail = "Payments sends more items per request than the provider accepts, and gets HTTP 429."
    path = "config/platform.yaml"

    def active(self):
        return "batch_size: 60" in (REPO / self.path).read_text()

    def start(self):
        surrounded("Review payments settings", lambda: edit(self.path, r"batch_size: 20\b", "batch_size: 60"))

    def reset(self):
        edit(self.path, r"batch_size: 60\b", "batch_size: 20")
        commit("Restore payments settings")


class LostPermission:
    key, label = "c", "Remove a database permission"
    detail = "Shipments loses read access to the payments table. No code changes."

    def active(self):
        with admin_conn() as conn:
            return not conn.execute("SELECT has_table_privilege('svc_shipments', 'payments', 'SELECT')").fetchone()[0]

    def _run(self, statement):
        with admin_conn() as conn:
            conn.execute(statement)

    def start(self):
        surrounded(None, lambda: self._run("REVOKE SELECT ON payments FROM svc_shipments"))

    def reset(self):
        self._run("GRANT SELECT ON payments TO svc_shipments")


class QuietDay:
    key, label = "d", "Low volume for a legitimate reason"
    detail = "Three regions are closed today and the trading calendar says so. The agent should call it a false alarm."
    path = "config/calendar.yaml"

    def active(self):
        return "Regional holiday" in (REPO / self.path).read_text()

    def start(self):
        today = datetime.now(timezone.utc).date()

        def change():
            target = REPO / self.path
            target.write_text(target.read_text() + f"  - from: {today}\n    until: {today + timedelta(days=1)}\n"
                              "    regions: [north, south, east]\n    reason: Regional holiday, approved by regional operations\n")
        surrounded("Update trading calendar", change)

    def reset(self):
        edit(self.path, r"(?s)  - from: \S+\n    until: \S+\n    regions: [^\n]+\n    reason: Regional holiday[^\n]*\n", "")
        commit("Update trading calendar")


FAULTS = {f.key: f for f in [RenamedField(), LargeBatches(), LostPermission(), QuietDay()]}


def act(key, action):
    fault = FAULTS[key]
    with cycle_lock():
        if fault.active() == (action == "break"):
            return "no change needed"
        fault.start() if action == "break" else fault.reset()
    return "done"
