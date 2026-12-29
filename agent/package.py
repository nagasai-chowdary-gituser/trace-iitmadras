"""Writes the approval package: everything a person needs to decide, and the exact files they would use.

The agent's work ends here. It has no way to apply the files and it cannot see or record a decision.
"""
import hashlib
import json
from pathlib import Path

from agent.evidence import now

ENOUGH = 0.75


def one_line(text):
    return " ".join(str(text if text is not None else "").split())


def cites(items):
    return " ".join(f"[{i}]" for i in dict.fromkeys(c["id"] for c in items or []))


def cell(text):
    return one_line(text).replace("|", "/") or "-"


def fence(text, kind=""):
    marks = "`" * max(3, 1 + max((len(run) for run in text.replace("\n", " ").split(" ") if run and not run.strip("`")), default=0))
    return [marks + kind, text.rstrip("\n"), marks]


def digest(folder):
    """One fingerprint for the whole package. A decision is only valid for exactly these files."""
    total = hashlib.sha256()
    for path in sorted(p for p in Path(folder).iterdir() if p.is_file()):
        total.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def gates(r):
    """The checks a person sees before deciding: (text, passed, detail)."""
    fix = r["remediation"]
    test, checks = fix["test"], fix["test"].get("checks", [])
    undone = test.get("rollback")
    passed = sum(c["passed"] for c in checks)
    return [
        ("Every quote was found in the evidence", bool(r["evidence_check"]["passed"]), f"accepted at attempt {r['evidence_check']['attempts']}"),
        ("The doubter could not disprove the cause", (r["doubter"] or {}).get("outcome") == "survived", (r["doubter"] or {}).get("outcome", "not run")),
        ("The replay confirmed the cause", r["replay"]["outcome"] == "confirmed", r["replay"]["outcome"]),
        (f"Confidence is {ENOUGH:.0%} or more", r["confidence"]["score"] >= ENOUGH, f"{r['confidence']['score']:.0%}"),
        ("Risks, impact, validation and rollback are all there", True, "checked by code"),
        ("The fix worked on a private copy", test["outcome"] == "works", test["outcome"]),
        ("The rollback worked on a private copy", bool(undone) and not undone["not_restored"], undone["outcome"] if undone else "not tested"),
        ("The validation queries passed on the copy", bool(checks) and passed == len(checks), f"{passed} of {len(checks)}" if checks else "not tested")]


def advice(checks):
    failed = [text for text, ok, _ in checks if not ok]
    if not failed:
        return "All checks passed. Review the changes and decide."
    return f"Review with care: {len(failed)} of {len(checks)} checks did not pass. Look at these first: {'; '.join(failed)}."


def markdown(r, checks, ask):
    d, c, fix = r["diagnosis"], r["confidence"], r["remediation"]
    plan, test, risk, root = fix["plan"], fix["test"], fix["risk"], d["root_cause"]
    out = [f"# Approval package: {r['id']}", "", f"> **WAITING FOR APPROVAL. Nothing has been changed.** {ask}", "",
           "| | |", "|---|---|", f"| Incident | {cell(d['title'])} |", f"| Severity | {d['severity']} |",
           f"| Confidence in the cause, calculated by code | {c['score']:.0%} |", f"| Risk of the repair, rated by code | {risk['level']} |",
           f"| Triggering change | {cell(root['change_ref'] or 'none identified')} |",
           f"| Written for code version | {fix['base'][:12] if fix['base'] else 'not known'} |", "",
           "## What happened", "", one_line(d["summary"]), "", f"**Root cause:** {one_line(root['statement'])} {cites(root['evidence'])}", "",
           "## Recommended repair", "", f"{one_line(plan['summary'])} {cites(plan['evidence'])}", "", f"**Why this way:** {one_line(plan['why_this_way'])}", "",
           "### Changes, in order", ""]
    for n, ch in enumerate(plan["changes"], 1):
        kind = {"edit_file": f"edit `{ch['path']}`", "run_sql": "run a database statement", "manual_step": "manual step"}[ch["kind"]]
        out += [f"{n}. **{ch['component']}**, {kind}: {one_line(ch['purpose'])}"]
        if ch["kind"] == "manual_step":
            out += ["", f"   {one_line(ch['instructions'])}", ""]
        if ch["kind"] == "run_sql":
            back = ch["rollback"] if (ch["rollback"] or "").strip() else f"-- cannot be undone: {one_line(ch['no_rollback_reason'])}"
            out += ["", *fence(f"{ch['statement'].strip()}\n-- to undo:\n{back.strip()}", "sql"), ""]
    if fix["files"].get("fix.patch"):
        out += ["", *fence(fix["files"]["fix.patch"], "diff")]
    out += ["", "## Impact", "", "| Component | Effect | Basis |", "|---|---|---|"]
    out += [f"| {cell(i['component'])} | {cell(i['effect'])} {cites(i['evidence'])} | {i['basis']} |" for i in plan["impact"]["components"]]
    out += ["", f"- **While it is carried out:** {one_line(plan['impact']['while_applying'])}", f"- **Stored data:** {one_line(plan['impact']['stored_data'])}",
            f"- **Downstream, from the lineage:** {', '.join(fix['reach']) or 'nothing known'}", "",
            "## Risks", "", f"Rated **{risk['level']}** by code from these facts:", "", *(f"- {f}" for f in risk["facts"]), "",
            "| Risk | Likelihood | Effect | How to reduce it |", "|---|---|---|---|"]
    out += [f"| {cell(x['risk'])} | {x['likelihood']} | {x['effect']} | {cell(x['reduced_by'])} |" for x in plan["risks"]]
    out += ["", "## Sandbox test of the fix and the rollback", "",
            f"Fix: **{test['outcome']}**. Rollback: **{test['rollback']['outcome'] if test.get('rollback') else 'not tested'}**." + (f" [{test['evidence_id']}]" if test.get("evidence_id") else "")]
    out += [f"Reason: {one_line(test['error'])}"] if test.get("error") else []
    if test["comparison"]:
        out += ["", "Measured on a private, throwaway copy with its own data, never on the platform.", "", "| Measure | Healthy | With the problem | With the fix |", "|---|---|---|---|",
                *(f"| {cell(x['what'])} | {cell(x['healthy'])} | {cell(x['problem'])} | {cell(x['fixed'])} |" for x in test["comparison"])]
    out += ["", *(f"- Rows changed in the copy: {x['rows']}. {one_line(x['purpose'])}" for x in test["rows_changed"])] if test.get("rows_changed") else []
    out += ["", *(f"- Left behind: {one_line(x)}" for x in test["left_behind"])] if test.get("left_behind") else []
    if test.get("rollback"):
        lost = test["rollback"]["not_restored"] + [f"stored rows in {t}" for t in test["rollback"]["data_not_restored"]]
        out += ["", f"- Not brought back by the rollback: {', '.join(lost)}"] if lost else []
    out += ["", "## Validation, after a person has applied it", ""]
    for v in plan["validation"]:
        out += [f"- [ ] {one_line(v['check'])} **Expected:** {one_line(v['expected'])}"]
        out += [*("  " + x for x in fence(v["query"], "sql"))] if v["query"] else []
    out += ["", "## Rollback", "", f"**Go back when:** {one_line(plan['rollback']['when'])}", "", *(f"{n}. {one_line(s)}" for n, s in enumerate(plan["rollback"]["steps"], 1)), "",
            f"**What it does not bring back:** {one_line(plan['rollback']['limits'])}", "",
            "## Checks before approval", "", "| Check | Passed | Detail |", "|---|---|---|", *(f"| {t} | {'yes' if ok else '**no**'} | {cell(x)} |" for t, ok, x in checks), "",
            "## Still unknown", "", *([f"- {one_line(m)}" for m in dict.fromkeys(plan["unknowns"] + r["missing_evidence"])] or ["- Nothing important was missing."]), ""]
    if (r["doubter"] or {}).get("strongest_objection"):
        out += [f"Strongest objection that remains: {one_line(r['doubter']['strongest_objection'])}", ""]
    names = [n for n in fix["files"]]
    out += ["## Decision", "", "The agent has stopped here. A person approves, rejects or asks for more on the incident console. The decision is stored outside the agent's reach, "
            "together with the fingerprint of these exact files. Approval does not apply anything: a person carries out the changes"
            + (f" with {', '.join(f'`{n}`' for n in names)} from this folder." if names else "."), ""]
    return "\n".join(out)


def write(folder, r):
    folder = Path(folder)
    folder.mkdir()
    checks = gates(r)
    ask = advice(checks)
    fix = r["remediation"]
    about = {"id": r["id"], "written_at": now(), "ask": ask, "checks": [{"text": t, "passed": ok, "detail": x} for t, ok, x in checks],
             "applied": False, "base": fix["base"], "risk": fix["risk"], "plan": fix["plan"], "test": fix["test"], "reach": fix["reach"]}
    (folder / "package.json").write_text(json.dumps(about, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    (folder / "package.md").write_text(markdown(r, checks, ask), encoding="utf-8", newline="\n")
    for name, text in fix["files"].items():
        (folder / name).write_text(text, encoding="utf-8", newline="")
    return {"sha256": digest(folder), "ask": ask, "checks": about["checks"], "files": sorted(p.name for p in folder.iterdir())}
