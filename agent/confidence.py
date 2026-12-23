"""Confidence worked out from the evidence. The model is never asked for a number."""
from agent.evidence import parse_time


MOST = 0.95


def timing(diagnosis):
    """Uses only the triggering change of the current incident, never earlier incidents."""
    cause = next((parse_time(t["time"]) for t in diagnosis["timeline"] if t["role"] == "cause"), None)
    good, bad = (parse_time(diagnosis[k]["time"]) if diagnosis[k] else None for k in ("last_good", "first_bad"))
    if not cause:
        return 0, "no triggering change was timed"
    if not bad:
        return 0, "the start of the incident is unknown"
    if cause > bad:
        return 0, "the change came after the incident began"
    if good and good <= cause:
        return 0.15, "the change falls between the last good and the first bad observation"
    return 0.07, "the change came first, but healthy results followed it" if good else "the change came first, but the last good time is unknown"


def score(diagnosis, evidence, lineage, availability, problems, doubter=None, replay=None):
    parts = []

    def add(name, points, most, why):
        parts.append({"factor": name, "points": round(points, 2), "out_of": most, "why": why})

    root = diagnosis["root_cause"]
    ids = {c["id"] for c in root["evidence"]} | {c["id"] for s in diagnosis["causal_chain"] for c in s["evidence"]}
    good = [evidence.items[i] for i in ids if i in evidence.items and evidence.items[i]["ok"]]
    kinds = sorted({e["kind"] for e in good if e["kind"] != "lineage"})
    add("Independent kinds of evidence", min(len(kinds), 4) * 0.0625, 0.25, ", ".join(kinds) or "none")

    points, why = timing(diagnosis)
    add("The change fits the start of the incident", points, 0.15, why)

    start, end = (lineage.find(root["component"]), lineage.find(diagnosis["symptom_component"])) if lineage else (None, None)
    linked = bool(start and end) and (start == end or start in {n for n, _ in lineage.reach(end, "upstream")})
    add("Cause is upstream of the symptom", 0.15 if linked else 0, 0.15,
        f"{start} feeds {end}" if linked and start != end else "same component" if linked else "not confirmed by the lineage")

    rejected = [h for h in diagnosis["hypotheses"] if h["status"] == "rejected" and h["evidence_ids"]]
    unresolved = [h for h in diagnosis["hypotheses"] if h["status"] == "open"]
    add("Other explanations ruled out", max(0, min(len(rejected), 2) * 0.075 - 0.05 * len(unresolved)), 0.15,
        f"{len(rejected)} rejected with evidence, {len(unresolved)} still open")

    add("Survived the doubter", 0.1 if doubter == "survived" else 0, 0.1, doubter or "not run")
    add("Replay proof", {"confirmed": 0.2, "partly confirmed": 0.1}.get(replay, 0), 0.2, replay or "not run")

    total = sum(p["points"] for p in parts)
    missing = [k for k, ok in availability.items() if not ok]
    if missing:
        cut = min(0.15, 0.03 * len(missing))
        total -= cut
        parts.append({"factor": "Unavailable sources", "points": -round(cut, 2), "out_of": 0, "why": ", ".join(missing)})
    if problems:
        total = 0
        parts.append({"factor": "Failed evidence check", "points": 0, "out_of": 0, "why": "confidence set to zero"})
    elif doubter == "disproved" and total > 0.4:
        total = 0.4
        parts.append({"factor": "Disproved by the doubter", "points": 0, "out_of": 0, "why": "capped at 40%"})
    elif replay == "refuted" and total > 0.3:
        total = 0.3
        parts.append({"factor": "Refuted by the replay", "points": 0, "out_of": 0, "why": "capped at 30%"})
    elif diagnosis["verdict"] == "inconclusive":
        total = min(total, 0.3)
        parts.append({"factor": "Inconclusive verdict", "points": 0, "out_of": 0, "why": "capped at 30%"})
    if total > MOST:
        parts.append({"factor": "Upper limit", "points": 0, "out_of": 0, "why": f"never above {MOST:.0%}, because evidence is not certainty"})
    total = round(max(0, min(MOST, total)), 2)
    return {"score": total, "level": "high" if total >= 0.75 else "medium" if total >= 0.5 else "low", "factors": parts}
