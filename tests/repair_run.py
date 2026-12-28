"""Free rehearsal of the whole flow on the real platform and sandbox. A script stands in for the AI, so it costs nothing.

It proves the machinery, not the agent's judgement: evidence checks, replay, fix test, correction, rollback and package.
Runs inside the agent image. The report folder must not be the real one. From the project folder:

    docker compose run --rm --no-deps -T -e OPENAI_API_KEY=none -v <empty folder>:/reports -v <project>/tests:/app/tests:ro agent python /app/tests/repair_run.py <time of the alert>
"""
import json
import re
import sys
from pathlib import Path

import yaml

sys.path[:0] = ["/app", "/app/tests"]
from agent.investigator import Investigation  # noqa: E402
from agent.sources.live import LiveSource  # noqa: E402
from scripted import ScriptedModel  # noqa: E402

config = yaml.safe_load(Path("/app/agent/config/agent.yaml").read_text())
EMPTY = dict.fromkeys(("path", "old_text", "new_text", "statement", "rollback", "no_rollback_reason", "instructions"))


def script(who, turn, tools, force):
    ev = run.evidence.items
    if who == "doubter":
        return [("submit_review", {"outcome": "survived", "tested": [{"point": "Another change", "result": "None fits"}], "strongest_objection": "The provider's own limit history is unknown", "reason": "The timing and the error fit.", "evidence": []})]
    if who == "planner":
        planned.append(1)
        size = 45 if len(planned) == 1 else 20  # the first idea is wrong on purpose, so the sandbox has something to catch
        return [("submit_remediation", {
            "summary": f"Set the payment batch size to {size}.", "why_this_way": "The provider refuses more than 25 items at once. Asking for a higher limit would take days.",
            "changes": [{**EMPTY, "kind": "edit_file", "purpose": "Send fewer payments per request", "component": "payments", "path": "config/platform.yaml", "old_text": "batch_size: 60", "new_text": f"batch_size: {size}"}],
            "risks": [{"risk": "The backlog takes a few runs to clear", "likelihood": "high", "effect": "low", "reduced_by": "Watch the number of unpaid orders"}],
            "impact": {"components": [{"component": "payments", "effect": "Charges are accepted again", "basis": "inferred", "evidence": []}], "while_applying": "The next scheduled run uses the new value. No downtime.", "stored_data": "Nothing stored is changed."},
            "validation": [{"check": "The newest payments run succeeded", "expected": "true", "query": "SELECT status = 'success' FROM ops.job_runs WHERE job = 'payments' ORDER BY run_id DESC LIMIT 1"}],
            "rollback": {"when": "Payments still fail after two runs", "steps": ["Apply rollback.patch and commit it", "Watch the next run"], "limits": "Payments made in between stay as they are."},
            "unknowns": ["Whether the provider will change its limit again"], "evidence": quote("batch_size: 60")})]
    if turn == 1:
        return [("record_triage", {"assessment": "real_incident", "domain": "api_failure_rate_limit_dependency", "severity": "high", "reason": "Payments fail"}),
                ("record_hypotheses", {"hypotheses": [{"statement": s, "test": "Read the changes", "status": "open"} for s in ("A setting changed", "The provider changed")]}),
                ("search_logs", {"pattern": "rate_limited", "order": "oldest"}), ("search_code", {"pattern": "batch_size"}), ("list_changes", {"path": "config/platform.yaml"})]
    commit = re.search(r"(\w{7,}) (\S+Z) \| Review payments", ev["E3"]["content"])
    if turn == 2:
        return [("show_change", {"change": commit[1]})]
    at = next(e for e in ev.values() if e["tool"] == "show_change")
    return [("submit_diagnosis", {
        "verdict": "real_incident", "domain": "api_failure_rate_limit_dependency", "severity": "high", "title": "Payments are refused by the provider",
        "summary": "A commit raised the payment batch size from 20 to 60. The provider accepts 25 items at once, so every request fails.", "symptom_component": "payments",
        "root_cause": {"statement": "A commit raised the payment batch size above the provider's limit.", "component": "payments", "change_ref": commit[1], "evidence": [*quote("batch_size: 60"), {"id": at["id"], "quote": commit[1]}, *quote("rate_limited")]},
        "last_good": None, "first_bad": None, "causal_chain": [{"step": "Requests with too many items are refused", "component": "payments", "evidence": quote("rate_limited")}],
        "timeline": [{"time": re.search(r"time (\S+)", at["content"])[1], "event": "Batch size raised", "role": "cause", "evidence_id": at["id"]}],
        "hypotheses": [{"statement": "A setting changed", "status": "confirmed", "reason": "Shown by the commit", "evidence_ids": [at["id"]]}, {"statement": "The provider changed", "status": "rejected", "reason": "Its limit is stated in the error", "evidence_ids": ["E1"]}],
        "downstream_impact": [{"component": "shipments", "impact": "No new parcels", "basis": "inferred", "evidence": []}], "missing_evidence": [], "recommended_fix": "Lower the batch size."})]


def quote(text):
    return [next({"id": e["id"], "quote": text} for e in run.evidence.items.values() if text in e["content"])]


planned = []
run = Investigation({"id": "rehearsal", "entity": "payments", "symptom": "job failed", "detected_at": sys.argv[1]}, lambda m, limits: LiveSource(config["platform"], m, limits), config, model=ScriptedModel(script))
result = run.run()
fix = result["remediation"]
print(json.dumps({"error": result["error"], "confidence": result["confidence"]["score"], "replay": result["replay"]["outcome"], "fix": fix["status"], "reason": fix.get("reason"), "test": fix.get("test", {}).get("outcome"),
                  "tries": len(planned), "package": {k: v for k, v in result.get("package", {}).items() if k in ("ask", "files")}}, indent=1))
sys.exit(not (len(planned) == 2 and fix["status"] == "ready" and fix["test"]["outcome"] == "works"))
