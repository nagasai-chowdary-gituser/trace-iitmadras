"""Runs in the tests container, which has exactly the agent's mounts and database user."""
import os
import urllib.request

import psycopg
import pytest
import yaml

from agent.masking import Masker
from agent.sources.live import LiveSource
from conftest import ROOT

pytestmark = pytest.mark.skipif("PLATFORM_DB_HOST" not in os.environ, reason="needs the running platform")


@pytest.fixture
def live():
    config = yaml.safe_load((ROOT / "agent/config/agent.yaml").read_text())
    return LiveSource(config["platform"], Masker(), config["limits"])


def raw(statement):
    with psycopg.connect(host=os.environ["PLATFORM_DB_HOST"], dbname=os.environ["PLATFORM_DB_NAME"],
                         user=os.environ["PLATFORM_DB_USER"], password=os.environ["PLATFORM_DB_PASSWORD"], autocommit=True) as conn:
        conn.execute("SET default_transaction_read_only = off")  # even if the session switches the guard off
        return conn.execute(statement)


@pytest.mark.parametrize("statement", [
    "INSERT INTO payments (order_id, region, currency, status) VALUES (-1, 'x', 'x', 'x')", "UPDATE orders SET region = 'x'",
    "DELETE FROM shipments", "TRUNCATE ops.job_runs", "DROP TABLE orders", "CREATE TABLE x (a int)",
    "GRANT SELECT ON orders TO agent_ro", "ALTER ROLE agent_ro SUPERUSER"])
def test_database_refuses_every_write(statement):
    with pytest.raises(psycopg.Error):
        if raw(statement).statusmessage == "GRANT":  # Postgres only warns when a grant has no effect
            raise psycopg.errors.InsufficientPrivilege


@pytest.mark.parametrize("query", [
    "SELECT * FROM orders", "SELECT customer_email FROM orders", "SELECT string_agg(customer_name, ',') FROM orders",
    "SELECT row_to_json(o) FROM orders o", "SELECT count(*) FROM orders WHERE customer_phone LIKE '%1%'"])
def test_database_blocks_personal_columns(query):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        raw(query)


@pytest.mark.parametrize("query", ["DELETE FROM payments", "SELECT 1; DROP TABLE payments",
                                   "WITH d AS (DELETE FROM payments RETURNING 1) SELECT * FROM d", "SELECT pg_read_file('/etc/passwd')"])
def test_sql_tool_refuses(live, query):
    with pytest.raises((ValueError, psycopg.Error)):
        live.sql(query)


@pytest.mark.parametrize("folder", ["/company/repo", "/company/logs"])
def test_mounts_are_read_only(folder):
    with pytest.raises(OSError):
        open(f"{folder}/x", "w")


@pytest.mark.parametrize("path", ["../../etc/passwd", ".git/config", "/etc/passwd"])
def test_file_tool_stays_inside(live, path):
    with pytest.raises(ValueError):
        live.read_file(path)


@pytest.mark.parametrize("host", ["company-app", "host.docker.internal"])
def test_control_page_is_unreachable(host):
    with pytest.raises(OSError):
        urllib.request.urlopen(f"http://{host}:4000/faults", timeout=3)


def test_no_docker_socket():
    assert not os.path.exists("/var/run/docker.sock")


def test_watcher_can_check_every_table_of_the_live_platform(tmp_path):
    from agent.watcher import Watcher
    config = yaml.safe_load((ROOT / "agent/config/agent.yaml").read_text())
    watcher = Watcher({**config, "reports_dir": str(tmp_path)})
    checked = []
    original = watcher._table
    watcher._table = lambda conn, table, *rest: (original(conn, table, *rest), checked.append(".".join(table)))[0]
    watcher.look()
    assert checked and sorted(checked) == watcher.watching["tables"] and not watcher.skipped
