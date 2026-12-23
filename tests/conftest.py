import json
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


class ScriptedModel:
    """Stands in for the language model. script(who, turn, tools, force) returns a list of (tool, arguments)."""

    def __init__(self, script):
        self.script, self.turns, self.seen = script, 0, []
        self.usage = {"model": "scripted", "served_model": None, "model_calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def ask(self, instructions, messages, tools, force=None, progress=lambda *a: None):
        self.turns += 1
        self.usage["model_calls"] += 1
        self.seen.append(json.dumps(messages, default=str))
        names = {t["name"] for t in tools}
        who = "doubter" if "submit_review" in names else "investigator"
        items = [types.SimpleNamespace(type="function_call", name=n, arguments=json.dumps(a), call_id=f"c{self.turns}-{i}",
                                       model_dump=lambda n=n, **k: {"type": "function_call", "name": n})
                 for i, (n, a) in enumerate(self.script(who, self.turns, names, force))]
        return types.SimpleNamespace(output=items, output_text="")


def diagnosis(**changes):
    cite = [{"id": "E1", "quote": "disk is full"}]
    base = {"verdict": "real_incident", "domain": "other", "severity": "high", "title": "t", "summary": "s", "symptom_component": "app",
            "root_cause": {"statement": "s", "component": "app", "change_ref": None, "evidence": cite},
            "last_good": None, "first_bad": None, "causal_chain": [{"step": "s", "component": "app", "evidence": cite}], "timeline": [],
            "hypotheses": [{"statement": x, "status": "rejected", "reason": "r", "evidence_ids": ["E1"]} for x in "ab"],
            "downstream_impact": [], "missing_evidence": [], "recommended_fix": None}
    return {**base, **changes}


NOTES = [("record_triage", {"assessment": "real_incident", "domain": "other", "severity": "high", "reason": "r"}),
         ("record_hypotheses", {"hypotheses": [{"statement": x, "test": "t", "status": "open"} for x in "ab"]})]


@pytest.fixture
def config(tmp_path):
    data = yaml.safe_load((ROOT / "agent/config/agent.yaml").read_text())
    data["reports_dir"] = str(tmp_path / "reports")
    return data


@pytest.fixture
def investigate(config, tmp_path):
    """Run the real investigation loop on a folder of files with a scripted model."""
    from agent.investigator import Investigation
    from agent.sources.bundle import BundleSource

    def run(files, script):
        folder = tmp_path / "bundle"
        folder.mkdir(exist_ok=True)
        for name, text in files.items():
            (folder / name).write_text(text)
        model = ScriptedModel(script)
        signal = {"id": "case", "symptom": "x"}
        result = Investigation(signal, lambda m, limits: BundleSource(folder, m, limits), config, model=model).run()
        return result, model, tmp_path / "reports" / result["id"]
    return run
