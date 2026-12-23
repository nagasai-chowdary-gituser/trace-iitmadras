"""Checks a submitted diagnosis against the evidence that was really collected."""
import re

from agent.sources.live import parse_time


def _times(text):
    found = set()
    for m in re.findall(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?", text):
        found.add(parse_time(m).replace(microsecond=0))
    return found


def check(diagnosis, evidence, has_triage, has_hypotheses):
    """Return a list of problems. An empty list means every claim is backed by real evidence."""
    problems = []

    def cites(where, items, required=True):
        if required and not items:
            problems.append(f"{where}: no evidence cited")
        for c in items:
            item = evidence.items.get(c["id"])
            if not item:
                problems.append(f"{where}: {c['id']} does not exist")
            elif len(c["quote"].strip()) < 4:
                problems.append(f"{where}: the quote from {c['id']} is too short")
            elif not evidence.contains(c["id"], c["quote"]):
                problems.append(f"{where}: this quote is not in {c['id']}: {c['quote'][:120]!r}")

    if not has_triage:
        problems.append("record_triage has not been filed")
    if not has_hypotheses:
        problems.append("record_hypotheses has not been filed")
    settled = diagnosis["verdict"] != "inconclusive"
    root = diagnosis["root_cause"]
    cites("root_cause", root["evidence"], settled)
    usable = [evidence.items[c["id"]] for c in root["evidence"] if c["id"] in evidence.items]
    if settled and usable and not any(e["ok"] and e["kind"] != "lineage" for e in usable):
        problems.append("root_cause: cite direct evidence, not only lineage or failed lookups")
    if root["change_ref"]:
        cited = {c["id"] for c in root["evidence"]} | {c["id"] for s in diagnosis["causal_chain"] for c in s["evidence"]}
        if not any(root["change_ref"] in evidence.items[i]["content"] for i in cited if i in evidence.items):
            problems.append(f"root_cause: change_ref {root['change_ref']} is not in the cited evidence")
    if settled and not diagnosis["causal_chain"]:
        problems.append("causal_chain is empty")
    for n, step in enumerate(diagnosis["causal_chain"], 1):
        cites(f"causal_chain step {n}", step["evidence"])
    for impact in diagnosis["downstream_impact"]:
        cites(f"downstream_impact {impact['component']}", impact["evidence"], impact["basis"] == "observed")
    for entry in diagnosis["timeline"]:
        item = evidence.items.get(entry["evidence_id"])
        try:
            at = parse_time(entry["time"])
        except ValueError:
            at = None
        if not at:
            problems.append(f"timeline: {entry['time']!r} is not an ISO 8601 time")
        elif not item:
            problems.append(f"timeline: {entry['evidence_id']} does not exist")
        elif at.replace(microsecond=0) not in _times(item["content"]):
            problems.append(f"timeline: {entry['time']} does not appear in {entry['evidence_id']}")
    if len(diagnosis["hypotheses"]) < 2:
        problems.append("hypotheses: list at least two that were considered")
    for h in diagnosis["hypotheses"]:
        for i in h["evidence_ids"]:
            if i not in evidence.items:
                problems.append(f"hypotheses: {i} does not exist")
        if h["status"] != "open" and not h["evidence_ids"]:
            problems.append(f"hypotheses: {h['statement'][:60]!r} is {h['status']} without evidence")
    return problems
