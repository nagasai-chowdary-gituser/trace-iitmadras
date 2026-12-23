import json

import pytest

from agent.masking import Masker
from agent.sources.base import Unavailable
from agent.sources.bundle import BundleSource
from conftest import NOTES, diagnosis


@pytest.fixture
def bundle(tmp_path):
    def make(files):
        for name, text in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return BundleSource(tmp_path, Masker(), {"sql_rows": 40})
    return make


def test_empty_bundle_says_everything_is_missing(bundle):
    source = bundle({})
    assert not any(source.availability().values())
    for call in (source.search_logs, source.job_history, source.list_changes, source.lineage, source.schema):
        with pytest.raises(Unavailable):
            call()


def test_missing_files_become_missing_evidence(investigate):
    result, _, folder = investigate({"app.log": "2030-01-01T10:00:00Z ERROR disk is full\n"}, lambda who, turn, tools, force: (
        [("search_logs", {})] if turn == 1 else [*NOTES, ("submit_diagnosis", diagnosis())] if who == "investigator" else
        [("submit_review", {"outcome": "survived", "tested": [], "strongest_objection": "", "reason": "", "evidence": []})]))
    assert "change history was not available" in result["missing_evidence"]
    assert "skipped" in result["replay"]["outcome"]
    assert {p.name for p in folder.iterdir()} == {"diagnosis.json", "diagnosis.md", "trace.jsonl", "usage.json"}


def test_every_format_is_read(bundle):
    gcp = {"timestamp": "2030-01-01T10:00:00.123456789Z", "severity": "ERROR", "logName": "projects/p/logs/x",
           "resource": {"type": "cloud_run_job"}, "protoPayload": {"status": {"code": 7, "message": "Access Denied"}}}
    source = bundle({
        "gcp.json": json.dumps([gcp]), "more.jsonl": json.dumps({"ts": 1893492000, "level": "warn", "msg": "slow"}) + "\nnot json\n",
        "plain.txt": "2030-01-01 10:02:00,123 ERROR boom\n  at line 3\n", "runs.csv": "job;status;started_at;rows\na;failed;2030-01-01T10:00:00Z;0\n",
        "conf.yaml": "limit: 5\n", "make.sql": "CREATE TABLE a (b int);", "map.json": json.dumps({"edges": [["a", "b"]]}),
        "changes.yaml": "- {commit: abc1234, message: tune, date: 2030-01-01T09:00:00Z}\n", "notes.md": "hello"})
    assert all(source.availability().values())
    logs = source.search_logs(order="oldest")
    assert "2030-01-01T10:00:00Z ERROR" in logs and "Access Denied" in logs and "slow" in logs and "at line 3" in logs
    assert "status=failed" in source.job_history(job="a")
    assert "tune" in source.show_change("abc1234")
    assert source.lineage().path("a", "b") == ["a", "b"]
    assert "0" in source.sql("SELECT sum(rows) FROM runs")


def test_broken_files_do_not_stop_the_reader(bundle):
    source = bundle({"a.json": '{"half": ', "b.yaml": "a: [1, 2", "c.csv": "", "d.jsonl": "{}\n[]\n3\n", "e.bin": "\x00\x01"})
    assert "could not be parsed" in source.notes()
    assert "half" in source.read_file("a.json")


@pytest.mark.parametrize("query", ["DELETE FROM t_1", "ATTACH 'x.db' AS x", "PRAGMA query_only = OFF", "SELECT load_extension('x')",
                                   "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT count(*) FROM r"])
def test_bundle_sql_is_harmless(bundle, query):
    source = bundle({"1.csv": "a,b\n1,2\n"})
    with pytest.raises(Exception):
        source.sql(query)
    assert "1 | 2" in source.sql("SELECT * FROM t_1")


def test_bundle_sql_masks_personal_columns(bundle):
    source = bundle({"people.csv": "full_name,city\nAsha Rao,Pune\n"})
    out = source.sql("SELECT full_name || '' AS x, city FROM people")
    assert "Asha" not in out and "Pune" in out


def test_files_outside_the_bundle_are_refused(bundle):
    with pytest.raises(ValueError):
        bundle({"a.log": "x"}).read_file("../../etc/passwd")
