"""Checks a submitted diagnosis against the evidence that was really collected."""
from agent.evidence import parse_time, squash, times_in


def _shows_change_at(content, ref, at):
    """True if the evidence shows this change with this time, on the same line or just below it."""
    lines = content.splitlines()
    return any(at in times_in("\n".join(lines[n:n + 4 if f"commit {ref}" in line else n + 1]))
               for n, line in enumerate(lines) if squash(ref) in squash(line))


def _timeline(diagnosis, evidence, problems):
    """Only the triggering change of the current incident may be the cause."""
    root, known = diagnosis["root_cause"], {}

    def moment(where, time, evidence_id):
        item = evidence.items.get(evidence_id)
        try:
            at = parse_time(time)
        except ValueError:
            at = None
        if not at:
            problems.append(f"{where}: {time!r} is not an ISO 8601 time")
        elif not item:
            problems.append(f"{where}: {evidence_id} does not exist")
        elif at.replace(microsecond=0) not in times_in(item["content"]):
            problems.append(f"{where}: {time} does not appear in {evidence_id}")
        else:
            return at.replace(microsecond=0)
        return None

    for key in ("last_good", "first_bad"):
        if diagnosis[key]:
            known[key] = moment(key, diagnosis[key]["time"], diagnosis[key]["evidence_id"])
    entries = [(t, moment("timeline", t["time"], t["evidence_id"])) for t in diagnosis["timeline"]]
    causes = [(t, at) for t, at in entries if t["role"] == "cause"]
    if len(causes) > 1:
        problems.append("timeline: only one entry can be the cause, the triggering change of the current incident. "
                        "Mark earlier incidents and rollbacks as context")
    if root["change_ref"] and not causes and diagnosis["verdict"] == "real_incident":
        problems.append("timeline: mark the triggering change as the cause")
    for t, at in causes:
        item = evidence.items.get(t["evidence_id"])
        if not at or not item:
            continue
        if root["change_ref"]:
            if not _shows_change_at(item["content"], root["change_ref"], at):
                problems.append(f"timeline: the cause must cite evidence that shows change {root['change_ref']} at {t['time']}")
        elif t["evidence_id"] not in {c["id"] for c in root["evidence"]}:
            problems.append("timeline: the cause must use evidence that the root cause cites")
        if known.get("first_bad") and at > known["first_bad"]:
            problems.append("timeline: the cause is later than first_bad, so it cannot have caused this incident")
        for other, when in entries:
            if other["role"] == "effect" and when and when < at:
                problems.append(f"timeline: {other['time']} is before the cause, so it is context, not effect")
    good, bad = known.get("last_good"), known.get("first_bad")
    if good and bad and good >= bad:
        problems.append("last_good must be earlier than first_bad")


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
        if not any(evidence.contains(i, root["change_ref"]) for i in cited if i in evidence.items):
            problems.append(f"root_cause: change_ref {root['change_ref']} is not in the cited evidence")
    if settled and not diagnosis["causal_chain"]:
        problems.append("causal_chain is empty")
    for n, step in enumerate(diagnosis["causal_chain"], 1):
        cites(f"causal_chain step {n}", step["evidence"])
    for impact in diagnosis["downstream_impact"]:
        cites(f"downstream_impact {impact['component']}", impact["evidence"], impact["basis"] == "observed")
    _timeline(diagnosis, evidence, problems)
    if len(diagnosis["hypotheses"]) < 2:
        problems.append("hypotheses: list at least two that were considered")
    for h in diagnosis["hypotheses"]:
        for i in h["evidence_ids"]:
            if i not in evidence.items:
                problems.append(f"hypotheses: {i} does not exist")
        if h["status"] != "open" and not h["evidence_ids"]:
            problems.append(f"hypotheses: {h['statement'][:60]!r} is {h['status']} without evidence")
    return problems


def salvage(diagnosis, evidence):
    """Keep only the parts of a rejected diagnosis whose citations are real. Used when time runs out."""
    def real(cites):
        return bool(cites) and all(evidence.contains(c["id"], c["quote"]) and len(c["quote"].strip()) >= 4 for c in cites)

    return {"causal_chain": [s for s in diagnosis["causal_chain"] if real(s["evidence"])],
            "downstream_impact": [i for i in diagnosis["downstream_impact"] if real(i["evidence"])],
            "hypotheses": [{**h, "status": "open", "evidence_ids": [i for i in h["evidence_ids"] if i in evidence.items]}
                           for h in diagnosis["hypotheses"]]}
