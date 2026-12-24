from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from agent.lineage import Lineage
from agent.watcher import LogTail, Watcher, check_bulk, check_jobs, check_nulls, check_values, signature, symptom
from conftest import ROOT

import yaml

RULES = yaml.safe_load((ROOT / "agent/config/agent.yaml").read_text())["watcher"]
NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
GRAPH = Lineage([("a", "ta"), ("ta", "b"), ("b", "tb"), ("tb", "c"), ("z", "tz")])


def runs(counts, status="success"):
    return [{"job": "a", "status": status if n == 0 else "success", "at": NOW - timedelta(seconds=15 * n), "counts": {"rows_out": c}}
            for n, c in enumerate(counts)]


def names(rows, clock=NOW):
    return [s["symptom"] for s in check_jobs(rows, RULES, clock, True)[0]]


def test_healthy_jobs_raise_nothing():
    assert names(runs([38, 45, 34] * 10)) == []


def test_failures_low_volume_and_silence_are_noticed():
    assert names(runs([40] * 20, "failed")) == ["job run did not succeed"]
    assert names(runs([9, 10] + [40] * 20)) == ["unusually low rows_out"]
    assert names(runs([9] + [40] * 20)) == []  # one odd run is not enough
    assert names(runs([40] * 20), NOW + timedelta(minutes=5)) == ["job has not started on time"]


def test_null_jump():
    assert check_nulls("t", {"x": (30, 30, 500, 0)}, RULES) and not check_nulls("t", {"x": (30, 3, 500, 40)}, RULES)


def look(rows=1000, **nulls):
    return {"rows": rows, "sample": rows, "nulls": nulls}


def test_one_statement_over_many_rows_is_noticed():
    def seen(now, before):
        return [s["symptom"] for s in check_bulk("t", now, before, RULES)]
    assert seen(look(1040, x=0), look(1000, x=0)) == [] and seen(look(1000, x=1), None) == []
    assert seen(look(1000, x=1), look(1000, x=0)) == ["many values in column x became empty"]
    assert seen(look(1000, x=1), look(1000, x=1)) == []  # reported once, not at every look
    assert seen(look(500, x=0), look(1000, x=0)) == ["many rows disappeared"]
    assert seen(look(950, x=0), look(1000, x=0)) == [] and seen(look(1, x=0), look(20, x=0)) == []


def test_unusual_values_are_noticed_but_a_repair_is_not():
    def seen(recent, earlier, just_before, learned):
        return [s["symptom"] for s in check_values("t", {"x": (recent, earlier, just_before)}, {"x": learned}, RULES)]
    assert seen(110, 100, 100, 100) == [] and seen(None, 100, 100, 100) == [] and seen(5, None, None, None) == []
    assert seen(1000, 100, 100, 100) == ["values in column x are much larger than usual"]
    assert seen(1000, 1000, 100, 100) == ["values in column x are much larger than usual"]  # every row was rewritten
    assert seen(1, 100, 100, 100) == ["values in column x are much smaller than usual"]
    assert seen(100, 1000, 1000, 100) == []  # back to normal after a long incident


def test_log_tail_skips_old_errors(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("ERROR old\n")
    tail = LogTail(tmp_path, ["ERROR"])
    log.write_text("ERROR old\nERROR new 7\nERROR new 8\nINFO x\n")
    assert [s["observed"] for s in tail.poll()] == ["ERROR new 8"]
    assert signature("2030-01-01T00:00:00Z ERROR a run=7 failed for 12 of 12") == signature("2030-01-01T00:01:00Z ERROR a run=9 failed for 80 of 80")


@pytest.mark.parametrize("entity, source, age, joins", [
    ("b", "log_error", 5, True),        # downstream part fails at the same time
    ("b", "freshness", 300, True),      # slow side effect
    ("b", "job_status", 300, False),    # worked for minutes, then failed in its own right
    ("z", "row_count", 5, False),       # not connected at all
])
def test_grouping(entity, source, age, joins):
    fake = SimpleNamespace(interval=15)
    incident = {"entities": ["a"], "opened": 1000}
    assert Watcher.belongs(fake, symptom(source, entity, "x", "y"), incident, GRAPH, 1000 + age) is joins


def test_the_watcher_survives_any_error(monkeypatch, tmp_path):
    class Stop(BaseException):
        pass
    calls = []

    def step():
        calls.append(1)
        if len(calls) == 3:
            raise Stop
        raise OSError("log folder is gone")
    fake = SimpleNamespace(step=step, reports=tmp_path, say=lambda *a, **k: None, work=lambda: None, rules={"every_seconds": 0})
    monkeypatch.setattr("agent.watcher.time.sleep", lambda s: None)
    with pytest.raises(Stop):
        Watcher.run(fake)
    assert len(calls) == 3
