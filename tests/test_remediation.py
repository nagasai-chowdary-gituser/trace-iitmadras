"""The recommendation, its checks and the approval package. The agent stops there and applies nothing."""
import copy
import json
from types import SimpleNamespace

import pytest

from agent import package, remediation
from agent.lineage import Lineage
from conftest import NOTES, diagnosis

LOG = {"app.log": "2030-01-01T10:00:00Z ERROR disk is full\n", "conf/app.yaml": "size: 60\nother: 60\n"}
REVIEW = {"outcome": "survived", "tested": [], "strongest_objection": "none", "reason": "holds", "evidence": []}
CITE = [{"id": "E1", "quote": "disk is full"}]
EMPTY = dict.fromkeys(("path", "old_text", "new_text", "statement", "rollback", "no_rollback_reason", "instructions"))


def edit(old="size: 60", new="size: 20", path="conf/app.yaml"):
    return {**EMPTY, "kind": "edit_file", "purpose": "Put the size back", "component": "app", "path": path, "old_text": old, "new_text": new}


def statement(text, back=None, why=None):
    return {**EMPTY, "kind": "run_sql", "purpose": "Repair rows", "component": "app", "statement": text, "rollback": back, "no_rollback_reason": why}


def plan(**changes):
    base = {"summary": "Put the size back to 20.", "why_this_way": "It removes the cause.", "changes": [edit()],
            "risks": [{"risk": "Slower runs", "likelihood": "low", "effect": "low", "reduced_by": "Watch the run time"}],
            "impact": {"components": [{"component": "app", "effect": "Runs again", "basis": "inferred", "evidence": []}], "while_applying": "Nothing", "stored_data": "Unchanged"},
            "validation": [{"check": "The next run", "expected": "No error", "query": None}],
            "rollback": {"when": "Runs fail again", "steps": ["Apply rollback.patch"], "limits": "Nothing is lost"}, "unknowns": [], "evidence": CITE}
    return {**copy.deepcopy(base), **changes}


def run(investigate, plans, files=LOG, **diag):
    plans = iter(plans)

    def script(who, turn, tools, force):
        if who == "planner":
            return [("submit_remediation", next(plans))]
        return [("submit_review", REVIEW)] if who == "doubter" else [("search_logs", {})] if turn == 1 else [*NOTES, ("submit_diagnosis", diagnosis(**diag))]
    return investigate(files, script)


def problems(p, has_database=False, files=LOG):
    evidence = SimpleNamespace(contains=lambda i, q: i == "E1" and q in LOG["app.log"])
    return remediation.check(p, evidence, files.get, has_database)


def test_a_complete_recommendation_becomes_a_package(investigate):
    result, _, folder = run(investigate, [plan()])
    fix = result["remediation"]
    assert fix["status"] == "ready" and fix["test"]["outcome"].startswith("not tested")
    assert "-size: 60\n+size: 20\n other: 60" in fix["files"]["fix.patch"] and "-size: 20\n+size: 60" in fix["files"]["rollback.patch"]
    text = (folder / "approval/package.md").read_text()
    for part in ("WAITING FOR APPROVAL", "## Risks", "## Impact", "## Validation", "## Rollback", "Nothing has been changed"):
        assert part in text
    assert result["package"]["sha256"] == package.digest(folder / "approval")
    assert [c["passed"] for c in result["package"]["checks"]].count(False) == 5 and "Review with care" in result["package"]["ask"]


@pytest.mark.parametrize("change, said", [
    ({"risks": []}, "risks"), ({"validation": []}, "validation"), ({"changes": []}, "changes"), ({"evidence": []}, "no evidence"),
    ({"impact": {"components": [], "while_applying": "Nothing", "stored_data": "Same"}}, "impact"),
    ({"rollback": {"when": "", "steps": [], "limits": ""}}, "rollback"), ({"evidence": [{"id": "E1", "quote": "never said"}]}, "not in E1"),
    ({"changes": [edit(old="60")]}, "occurs 2 times"), ({"changes": [edit(old="conf/app.yaml:1: size: 60")]}, "occurs 0 times"),
    ({"changes": [edit(path="nothing.yaml")]}, "no file"), ({"changes": [edit(new="size: [")]}, "no longer be valid"),
    ({"changes": [edit(old="", new="x")]}, "already exists"), ({"changes": [edit(new="size: [SECRET_1]")]}, "masked label"),
    ({"changes": [statement("UPDATE t SET a = 1; DROP TABLE t", "SELECT 1")]}, "exactly one statement"),
    ({"changes": [statement("UPDATE t SET a = 1")]}, "cannot be undone"),
    ({"validation": [{"check": "Look at it", "expected": "true", "query": "DELETE FROM t"}]}, "read-only")])
def test_a_missing_or_wrong_part_is_sent_back(change, said):
    assert any(said in p for p in problems(plan(**change))), problems(plan(**change))
    assert not problems(plan())


def test_a_database_needs_a_query_that_shows_it_is_healthy():
    assert any("read-only query" in p for p in problems(plan(), has_database=True))
    assert not problems(plan(validation=[{"check": "Rows", "expected": "true", "query": "SELECT count(*) > 0 FROM t"}]), has_database=True)


def test_edits_build_on_each_other_and_can_make_a_new_file():
    files, wrong = remediation.new_contents([edit(), edit("size: 20\nother", "size: 20\nmore: 1\nother"), edit("", "SELECT 1;\n", "new.sql")], LOG.get)
    assert not wrong and files["conf/app.yaml"] == (LOG["conf/app.yaml"], "size: 20\nmore: 1\nother: 60\n") and files["new.sql"] == (None, "SELECT 1;\n")
    assert "--- /dev/null" in remediation.diff(files) and "+++ /dev/null" in remediation.diff(files, back=True)


def test_a_rejected_recommendation_can_be_corrected(investigate):
    result, model, _ = run(investigate, [plan(risks=[]), plan()])
    assert result["remediation"]["status"] == "ready" and result["remediation"]["attempts"] == 2


def test_an_incomplete_recommendation_never_becomes_a_package(investigate):
    result, _, folder = run(investigate, [plan(risks=[])] * 10)
    assert result["remediation"]["status"] == "none" and "risks" in result["remediation"]["reason"]
    assert not (folder / "approval").exists() and result["diagnosis"]["verdict"] == "real_incident"


def test_a_crash_while_planning_keeps_the_diagnosis(investigate):
    result, _, folder = run(investigate, [])  # the script has nothing to give
    assert result["remediation"]["status"] == "none" and result["error"] is None
    assert json.loads((folder / "diagnosis.json").read_text())["diagnosis"]["verdict"] == "real_incident"


@pytest.mark.parametrize("verdict, why", [("false_alarm", "no repair"), ("inconclusive", "not established")])
def test_no_repair_without_a_proven_incident(investigate, verdict, why):
    result, _, folder = run(investigate, [plan()], verdict=verdict)
    assert result["remediation"] == {"status": "none", "reason": result["remediation"]["reason"]} and why in result["remediation"]["reason"]
    assert not (folder / "approval").exists()


@pytest.mark.parametrize("text, name", [
    ("DROP TABLE t", "deletes stored data"), ("delete from t where a = 1", "deletes stored data"), ("ALTER TABLE t DROP COLUMN a", "deletes stored data"),
    ("ALTER TABLE t DROP CONSTRAINT c", "changes the table structure"), ("UPDATE t SET a = 1", "changes stored rows"),
    ("GRANT SELECT ON t TO u", "changes access rights"), ("CREATE TABLE b AS SELECT 1", "changes the table structure"), ("VACUUM", "runs another statement")])
def test_what_a_statement_does_is_read_by_code(text, name):
    assert remediation.effect(text) == name


def rated(changes, outcome="works", back="restored"):
    test = {"outcome": outcome, "rollback": {"outcome": back, "not_restored": [], "data_not_restored": []}}
    return remediation.rate(plan(changes=changes), test, [])["level"]


def test_the_risk_is_rated_from_facts():
    assert rated([edit()]) == "low" and rated([edit()], "not reproduced") == "medium" and rated([edit()], "does not work") == "high"
    assert rated([statement("UPDATE t SET a = 1", "UPDATE t SET a = 2")]) == "medium"
    assert rated([statement("UPDATE t SET a = 1", None, "gone")]) == "high" == rated([statement("GRANT ALL ON t TO PUBLIC", "REVOKE ALL ON t FROM PUBLIC")])


def test_the_reach_comes_from_the_lineage():
    planner = SimpleNamespace(inv=SimpleNamespace(lineage=Lineage({("a", "b"), ("b", "c")})))
    assert remediation.Planner._reach(planner, {"changes": [{"component": "a"}]}) == ["b", "c"]
