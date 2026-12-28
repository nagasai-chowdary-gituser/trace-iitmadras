import json
from pathlib import Path

import pytest
import yaml

from scripted import ScriptedModel

ROOT = Path(__file__).resolve().parents[1]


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
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text)
        model = ScriptedModel(script)
        signal = {"id": "case", "symptom": "x"}
        result = Investigation(signal, lambda m, limits: BundleSource(folder, m, limits), config, model=model).run()
        return result, model, tmp_path / "reports" / result["id"]
    return run
