"""Only the triggering change of the current incident can be the cause, and only it scores for timing."""
import copy

import pytest

from agent import confidence, verify
from agent.evidence import EvidenceStore, Trace
from agent.masking import Masker

HISTORY = ("ccc3333 2030-01-01T11:00:00Z | third\n\nbbb2222 2030-01-01T10:30:00Z | undo\n\naaa1111 2030-01-01T10:00:00Z | first")
RUNS = ("2030-01-01T11:01:00Z | failed\n2030-01-01T10:59:00Z | success\n2030-01-01T10:01:00Z | failed")


@pytest.fixture
def evidence(tmp_path):
    masker = Masker()
    store = EvidenceStore(Trace(tmp_path / "trace.jsonl", masker), masker, 6000)
    store.add("list_changes", {}, "change", HISTORY)
    store.add("get_job_history", {}, "job_history", RUNS)
    store.add("show_change", {}, "change", "commit ccc3333\ntime 2030-01-01T11:00:00Z\nmessage third\n\n+x")
    return store


def entry(time, role, eid):
    return {"time": time, "event": "e", "role": role, "evidence_id": eid}


@pytest.fixture
def diagnosis():
    cite = [{"id": "E3", "quote": "commit ccc3333"}]
    return {"verdict": "real_incident", "root_cause": {"statement": "s", "component": "c", "change_ref": "ccc3333", "evidence": cite},
            "causal_chain": [{"step": "s", "component": "c", "evidence": cite}], "downstream_impact": [],
            "last_good": {"time": "2030-01-01T10:59:00Z", "evidence_id": "E2"},
            "first_bad": {"time": "2030-01-01T11:01:00Z", "evidence_id": "E2"},
            "timeline": [entry("2030-01-01T10:00:00Z", "context", "E1"), entry("2030-01-01T10:30:00Z", "context", "E1"),
                         entry("2030-01-01T11:00:00Z", "cause", "E3"), entry("2030-01-01T11:01:00Z", "effect", "E2")],
            "hypotheses": [{"statement": str(n), "status": "rejected", "reason": "", "evidence_ids": ["E1"]} for n in range(2)]}


def problems(d, e):
    return " | ".join(verify.check(d, e, True, True))


def test_current_change_is_accepted_and_scores_fully(diagnosis, evidence):
    assert problems(diagnosis, evidence) == ""
    assert confidence.timing(diagnosis)[0] == 0.15


@pytest.mark.parametrize("n", [0, 1])
def test_earlier_break_or_rollback_cannot_also_be_a_cause(diagnosis, evidence, n):
    diagnosis["timeline"][n]["role"] = "cause"
    assert "only one entry can be the cause" in problems(diagnosis, evidence)


def test_cause_must_be_the_named_change(diagnosis, evidence):
    diagnosis["timeline"][0]["role"], diagnosis["timeline"][2]["role"] = "cause", "context"
    assert "must cite evidence that shows change ccc3333" in problems(diagnosis, evidence)


def test_effects_of_an_earlier_incident_are_rejected(diagnosis, evidence):
    diagnosis["timeline"].append(entry("2030-01-01T10:01:00Z", "effect", "E2"))
    assert "it is context, not effect" in problems(diagnosis, evidence)


def test_older_change_gets_no_full_timing_score(diagnosis):
    old = copy.deepcopy(diagnosis)
    old["timeline"][2]["time"] = "2030-01-01T10:00:00Z"
    assert confidence.timing(old)[0] < 0.1


def test_change_after_the_start_scores_nothing(diagnosis, evidence):
    diagnosis["first_bad"]["time"], diagnosis["last_good"] = "2030-01-01T10:01:00Z", None
    assert "later than first_bad" in problems(diagnosis, evidence)
    assert confidence.timing(diagnosis)[0] == 0
