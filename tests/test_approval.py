"""The approval gate: who can decide, what is recorded, and that nothing is ever carried out."""
import json
import re
import sys

import pytest
import yaml

import agent.masking
from agent import package
from conftest import ROOT

sys.modules["console.masking"] = agent.masking  # the console image gets a copy of this file
from fastapi.testclient import TestClient  # noqa: E402

from console import app as page  # noqa: E402
from console import approvals  # noqa: E402

HERE = {"host": "localhost:3000", "x-approval": "1"}


@pytest.fixture
def gate(tmp_path, monkeypatch):
    reports, made = tmp_path / "reports", tmp_path / "decisions"
    folder = reports / "case-1" / "approval"
    folder.mkdir(parents=True)
    made.mkdir()
    (folder / "package.json").write_text(json.dumps({"checks": [{"text": "The fix worked", "passed": True, "detail": "works"}]}))
    (folder / "fix.sql").write_text("SELECT 1;\n")
    monkeypatch.setattr(page, "REPORTS", reports)
    monkeypatch.setattr(approvals, "DECISIONS", made)
    client = TestClient(page.app)

    def decide(headers=HERE, **body):
        return client.post("/incidents/case-1/decision", headers=headers, json={"decision": "approve", "name": "Asha", "comment": "", "sha256": package.digest(folder), **body})
    return decide, folder, made / "case-1.jsonl", client


def test_an_approval_is_recorded_for_exactly_these_files_and_applies_nothing(gate):
    decide, folder, file, _ = gate
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    answer = decide().json()
    line = json.loads(file.read_text())
    assert answer["state"] == "approved" and line["package_sha256"] == package.digest(folder) and line["applied"] is False and line["name"] == "Asha"
    assert before == {p.name: p.read_bytes() for p in folder.iterdir()}


def test_a_final_decision_stands(gate):
    decide, _, file, _ = gate
    assert decide(decision="reject", comment="No").json()["state"] == "rejected"
    assert decide().status_code == 409 and len(file.read_text().splitlines()) == 1


def test_asking_for_more_keeps_the_package_open(gate):
    decide, *_ = gate
    assert decide(decision="ask").status_code == 400  # a question is needed
    assert decide(decision="ask", comment="How long does it take?").json()["state"] == "waiting"
    assert decide().json()["state"] == "approved"


def test_a_changed_package_cannot_be_approved_and_loses_its_approval(gate):
    decide, folder, _, client = gate
    seen = package.digest(folder)
    (folder / "fix.sql").write_text("DROP TABLE t;\n")
    assert decide(sha256=seen).status_code == 409
    assert decide().status_code == 200
    (folder / "fix.sql").write_text("SELECT 2;\n")
    now = client.get("/incidents/case-1/approval", headers=HERE).json()
    assert now["state"] == "waiting" and now["changed"]


def test_open_checks_need_a_reason(gate):
    decide, folder, file, _ = gate
    (folder / "package.json").write_text(json.dumps({"checks": [{"text": "The fix worked", "passed": False, "detail": "not tested"}]}))
    assert decide().status_code == 400
    assert decide(comment="Tested by hand").status_code == 200 and json.loads(file.read_text())["checks_not_passed"] == ["The fix worked"]


@pytest.mark.parametrize("headers", [{"host": "evil.example", "x-approval": "1"}, {**HERE, "origin": "https://evil.example"}, {"host": "localhost:3000"}])
def test_other_websites_cannot_decide(gate, headers):
    decide, _, file, _ = gate
    assert decide(headers).status_code == 403 and not file.exists()


@pytest.mark.parametrize("body", [{"name": ""}, {"decision": "apply"}, {"comment": "x" * 2001}])
def test_a_wrong_request_records_nothing(gate, body):
    decide, _, file, _ = gate
    assert decide(**body).status_code == 400 and not file.exists()


def test_secrets_in_a_comment_are_masked(gate):
    decide, _, file, _ = gate
    decide(comment="password=hunter2-secret for asha@example.com")
    assert "hunter2" not in file.read_text() and "asha@" not in file.read_text()


def test_only_the_console_can_write_decisions_and_it_cannot_reach_the_platform():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    assert [n for n, s in services.items() if "decisions" in str(s.get("volumes"))] == ["agent-console"]
    console = services["agent-console"]
    assert console["networks"] == ["console"] and not console.get("environment") and not any("company_repo" in v for v in console["volumes"])
    assert services["agent"]["restart"] == "no"


def test_the_agent_knows_nothing_about_decisions():
    code = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "agent").rglob("*.py"))
    assert not re.search(r"/decisions|\.jsonl\b.*decision|DECISIONS", code)
