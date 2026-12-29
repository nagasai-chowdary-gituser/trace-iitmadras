"""Turns finished investigations into readable reasoning traces and approval packages for a person.

    python tools/make_packages.py [--level-2] <report folder>[=name] ...      standard library only, uses no AI

With --level-2 the agent has already written the approval packages. They are copied unchanged, into the level-2 folders.

Everything is copied or worked out from the recorded files. Nothing is applied to any system.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACES, PACKAGES = ROOT / "reasoning-traces", ROOT / "approval-packages"


def one_line(text):
    return " ".join(str(text).split())


def cites(items):
    return " ".join(f"[{i}]" for i in dict.fromkeys(c["id"] for c in items or []))


def reasoning(events):
    """The recorded steps in order, in plain Markdown."""
    out, calls = [], {}
    for e in events:
        kind, at = e["type"], e["at"][11:19]
        who = {"doubter": "Doubter", "planner": "Planner"}.get(e.get("who"), "Investigator")
        if kind == "signal":
            s = e["signal"]
            out += ["## Signal", "", f"`{at}` **{s.get('entity') or s.get('component') or s.get('service') or 'Alert'}**: "
                    f"{one_line(s.get('symptom') or s.get('title') or 'see the alert')}"]
            out += [f"> {one_line(s['observed'])}"] if s.get("observed") else []
        elif kind == "thought":
            out += ["", f"`{at}` **{who}:** {one_line(e['text'])}", ""]
        elif kind == "tool_call":
            calls[e["tool"], json.dumps(e["args"], sort_keys=True)] = who
        elif kind == "evidence" and e["tool"] not in ("replay", "fix_test"):
            args = ", ".join(f"{k}={one_line(v)}" for k, v in e["args"].items())
            out.append(f"- **{e['id']}** {e['tool']} `{(args[:160] + '...' if len(args) > 160 else args or 'everything').replace('`', chr(39))}`{'' if e['ok'] else ' (failed)'}")
        elif kind == "triage":
            out += ["", "## Triage", "", f"`{at}` {e['assessment'].replace('_', ' ')}, {e['domain'].replace('_', ' ')}, severity {e['severity']}. {one_line(e['reason'])}"]
        elif kind == "hypotheses":
            out += ["", "## Hypotheses", ""]
            out += [f"- **{h['status']}**: {one_line(h['statement'])} {' '.join(f'[{i}]' for i in h.get('evidence_ids') or [])}"
                    + (f" *Test:* {one_line(h['test'])}" if h.get("test") else "") for h in e["hypotheses"]]
            out += ["", "## Evidence", ""]
        elif kind == "evidence_check":
            out += ["", "## Evidence check, in code", "", f"`{at}` Attempt {e['attempt']}: **{'passed' if e['passed'] else 'rejected'}**", *(f"- {one_line(p)}" for p in e["problems"])]
        elif kind == "proposed":
            out += ["", "## Diagnosis proposed", "", f"`{at}` {one_line(e['root_cause']['statement'])} {cites(e['root_cause']['evidence'])}"]
        elif kind == "doubter_start":
            out += ["", "## Doubter tries to disprove it", ""]
        elif kind == "doubter_result":
            out += ["", f"`{at}` Result: **{e['outcome']}**. {one_line(e['reason'])}", "", *(f"- {one_line(t['point'])}: {one_line(t['result'])}" for t in e.get("tested") or [])]
            out += [f"- Strongest objection: {one_line(e['strongest_objection'])}"] if e.get("strongest_objection") else []
        elif kind == "reopened":
            out += ["", "## Investigation reopened", "", f"`{at}` {one_line(e['reason'])[:600]}", ""]
        elif kind == "replay_start":
            out += ["", "## Replay in the sandbox", "", f"`{at}` With and without `{one_line(e['change'])}`"]
        elif kind == "replay_step":
            out.append(f"- {one_line(e['message'])}")
        elif kind == "replay_result":
            out += ["", f"Outcome: **{e['outcome']}**"]
        elif kind == "remediation_start":
            out += ["", "## Preparing the repair", ""]
        elif kind == "remediation_check":
            out += ["", f"`{at}` Completeness check, in code, attempt {e['attempt']}: **{'passed' if e['passed'] else 'rejected'}**", *(f"- {one_line(p)}" for p in e["problems"])]
        elif kind == "fix_test_start":
            out += ["", "## The fix and its rollback, tried on a private copy", ""]
        elif kind == "fix_test_step":
            out.append(f"- {one_line(e['message'])}")
        elif kind == "fix_test_result":
            out += ["", f"`{at}` Fix: **{e['outcome']}**. Rollback: **{(e.get('rollback') or {}).get('outcome', 'not tested')}**." + (f" {one_line(e['error'])}" if e.get("error") else "")]
            out += ["", "| Measure | Healthy | With the problem | With the fix |", "|---|---|---|---|",
                    *("| " + " | ".join(one_line(r[k]).replace("|", "/") for k in ("what", "healthy", "problem", "fixed")) + " |" for r in e["comparison"])] if e["comparison"] else []
            out += [f"- Left behind: {one_line(x)}" for x in e.get("left_behind") or []]
        elif kind == "remediation_reopened":
            out += ["", "## Correcting the repair", "", f"`{at}` {one_line(e['reason'])}", ""]
        elif kind in ("limit", "error"):
            out += ["", f"**{kind.capitalize()}:** {one_line(e['message'])}"]
        elif kind == "diagnosis":
            out += ["", "## Result", "", f"`{at}` {e['verdict'].replace('_', ' ')}, confidence {e['confidence']['score']:.0%}. {one_line(e['root_cause']['statement'])}"]
    return out


def package(name, r, digest):
    d, c, proof = r["diagnosis"], r["confidence"], r["replay"]
    root, change = d["root_cause"], d["root_cause"].get("change_ref")
    survived = (r["doubter"] or {}).get("outcome") == "survived"
    gates = [("Every quote was found in the evidence", r["evidence_check"]["passed"]), ("The doubter could not disprove it", survived),
             ("The replay confirmed the cause", proof["outcome"] == "confirmed"), ("Confidence is 75% or more", c["score"] >= 0.75)]
    if d["verdict"] == "false_alarm":
        ask = "Close as a false alarm. No change is needed."
    elif d["verdict"] == "inconclusive":
        ask = "Do not approve a fix. Collect the missing evidence first."
    elif all(ok for _, ok in gates):
        ask = "Review and decide on the proposed fix. All four checks passed."
    else:
        ask = "Review with care. Not all four checks passed, so confirm the open points before any fix."
    out = [f"# Approval package: {name}", "", f"> **Status: waiting for a person. Nothing has been applied.** {ask}", "",
           "| | |", "|---|---|", f"| Incident | {r['id']} |", f"| Verdict | {d['verdict'].replace('_', ' ')} |", f"| Severity | {d['severity']} |",
           f"| Confidence, calculated by code | {c['score']:.0%} |", f"| Triggering change | {f'`{one_line(change)}`' if change else 'none identified'} |",
           f"| Reasoning trace | [{name}](../reasoning-traces/{name}/reasoning.md) |", f"| SHA-256 of trace.jsonl | `{digest}` |", "",
           "## What happened", "", one_line(d["summary"]), "", f"**Root cause:** {one_line(root['statement'])} {cites(root['evidence'])}", "",
           "## Checks before approval", "", "| Check | Result |", "|---|---|", *(f"| {t} | {'yes' if ok else 'no'} |" for t, ok in gates), ""]
    out += ["## Proposed fix", "", one_line(d["recommended_fix"]) if d["recommended_fix"] else "None. No change is recommended.", ""]
    if d["verdict"] == "real_incident" and proof["outcome"] == "confirmed":
        out += [f"The sandbox ran a private copy with and without `{one_line(change)}`. Undoing that change removed the problem there. "
                "Other parts of the proposed fix, such as repairing stored data, were not tested.", ""]
    elif d["verdict"] == "real_incident":
        out += [f"This fix was **not** tested in the sandbox (replay: {proof['outcome']}).", ""]
    out += ["## Risks and impact to consider", ""]
    risks = [f"- **{i['component']}** ({i['basis']}): {one_line(i['impact'])}" for i in d["downstream_impact"]]
    if survived and r["doubter"].get("strongest_objection"):
        risks.append(f"- Strongest objection from the doubter: {one_line(r['doubter']['strongest_objection'])}")
    out += [*(risks or ["- None recorded."]), "", "## Still unknown", "", *([f"- {one_line(m)}" for m in r["missing_evidence"]] or ["- Nothing important was missing."]), ""]
    out += ["## Decision", "", "| Approve, reject or ask for more | Name | Date and time | Comment |", "|---|---|---|---|", "| | | | |", ""]
    return out, ask


def level_2(items):
    """Copies the agent's own packages and writes a readable trace for each."""
    rows = []
    for item in items:
        folder, _, name = item.partition("=")
        folder, name = Path(folder), name or Path(folder).name
        trace, target = TRACES / "level-2" / name, PACKAGES / "level-2" / name
        for path in (trace, target):
            shutil.rmtree(path, ignore_errors=True)
        trace.mkdir(parents=True)
        shutil.copytree(folder / "approval", target)
        for part in ("trace.jsonl", "diagnosis.md", "diagnosis.json", "usage.json"):
            (trace / part).write_bytes((folder / part).read_bytes().replace(b"\r\n", b"\n"))
        events = [json.loads(line) for line in (trace / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
        head = [f"# Reasoning trace: {name}", "", "Made from `trace.jsonl`. Every evidence ID is there with its full content. "
                "These are the steps and statements the agent recorded, not the model's hidden internal reasoning.", "",
                f"[Report](diagnosis.md) | [Approval package](../../../approval-packages/level-2/{name}/package.md) | [Raw trace](trace.jsonl) | [Usage](usage.json)", ""]
        (trace / "reasoning.md").write_text("\n".join(head + reasoning(events)) + "\n", encoding="utf-8", newline="\n")
        about = json.loads((target / "package.json").read_text(encoding="utf-8"))
        r = json.loads((trace / "diagnosis.json").read_text(encoding="utf-8"))
        passed, u = sum(c["passed"] for c in about["checks"]), r["usage"]
        rows.append([f"[{name}](../../approval-packages/level-2/{name}/package.md)", f"[trace](../../reasoning-traces/level-2/{name}/reasoning.md)", f"{r['confidence']['score']:.0%}", about["test"]["outcome"],
                     about["test"]["rollback"]["outcome"], about["risk"]["level"], f"{passed} of {len(about['checks'])}", f"{round(u['seconds'])} s", f"{u['total_tokens']:,}"])
    table = ["| Package | Trace | Confidence in the cause | Fix on the copy | Rollback on the copy | Risk | Checks passed | Time | Tokens |", "|---|---|---|---|---|---|---|---|---|",
             *("| " + " | ".join(r) + " |" for r in rows), ""]
    (PACKAGES / "level-2" / "README.md").write_text("\n".join([
        "# Approval packages, Level 2", "", "Written by the agent during real runs on 29 December 2026 and copied here unchanged. Each folder holds `package.md` for people, `package.json` for programs, "
        "and the exact changes with their way back. **All of them wait for a person. Nothing has been applied.**", "", *table]), encoding="utf-8", newline="\n")
    (TRACES / "level-2" / "README.md").write_text("\n".join([
        "# Reasoning traces, Level 2", "", "Real runs of 29 December 2026, from the alert to the approval gate. The recorded content is unedited.", "", *table]), encoding="utf-8", newline="\n")


def main():
    if sys.argv[1:2] == ["--level-2"]:
        return level_2(sys.argv[2:])
    rows = []
    for item in sys.argv[1:]:
        folder, _, name = item.partition("=")
        folder = Path(folder)
        name = name or folder.name
        target = TRACES / name
        target.mkdir(parents=True, exist_ok=True)
        for part in ("trace.jsonl", "diagnosis.md", "diagnosis.json", "usage.json"):
            shutil.copy(folder / part, target / part)
        raw = (target / "trace.jsonl").read_bytes().replace(b"\r\n", b"\n")
        (target / "trace.jsonl").write_bytes(raw)
        events = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
        r = json.loads((target / "diagnosis.json").read_text(encoding="utf-8"))
        head = [f"# Reasoning trace: {name}", "", "Made from `trace.jsonl`. Every evidence ID is there with its full content. "
                "These are the steps and statements the agent recorded, not the model's hidden internal reasoning.", "",
                f"[Report](diagnosis.md) | [Approval package](../../approval-packages/{name}.md) | [Raw trace](trace.jsonl) | [Usage](usage.json)", ""]
        (target / "reasoning.md").write_text("\n".join(head + reasoning(events)) + "\n", encoding="utf-8", newline="\n")
        PACKAGES.mkdir(exist_ok=True)
        text, ask = package(name, r, hashlib.sha256(raw).hexdigest())
        (PACKAGES / f"{name}.md").write_text("\n".join(text), encoding="utf-8", newline="\n")
        u, v = r["usage"], r["diagnosis"]
        rows.append({"name": name, "verdict": v["verdict"].replace("_", " "), "score": f"{r['confidence']['score']:.0%}", "cause": one_line(v["root_cause"]["statement"]),
                     "ask": ask, "seconds": round(u["seconds"]), "tokens": u["total_tokens"], "calls": f"{u['tool_calls']} + {u['doubter_tool_calls']}"})
    (TRACES / "README.md").write_text("\n".join([
        "# Reasoning traces", "", "**Level 2, with tested repairs, is in [level-2](level-2/README.md).** This page is Level 1.", "", "Fifteen real investigations by the agent. The recorded content is unedited. Open `reasoning.md` in a folder to follow one step by step.", "",
        "The names starting with `fault`, `both` and `bundle` are the blind test of 23 December 2026. The names starting with `sql` and `code` are mistakes made through the company's SQL and code pages on 24 December 2026.", "",
        "| Investigation | Verdict | Confidence | Root cause | Time | Tool calls, agent + doubter | Tokens |", "|---|---|---|---|---|---|---|",
        *(f"| [{r['name']}]({r['name']}/reasoning.md) | {r['verdict']} | {r['score']} | {r['cause']} | {r['seconds']} s | {r['calls']} | {r['tokens']:,} |" for r in rows), "",
        "| File | Content |", "|---|---|", "| `reasoning.md` | The steps in order, for people |", "| `trace.jsonl` | The original record, with the full content of every piece of evidence |",
        "| `diagnosis.md`, `diagnosis.json` | The final report |", "| `usage.json` | Model, tokens, tool calls, time and limits |", ""]), encoding="utf-8", newline="\n")
    (PACKAGES / "README.md").write_text("\n".join([
        "# Approval packages", "", "**Level 2, with tested repairs, is in [level-2](level-2/README.md).** This page is Level 1.", "", "The agent never applies a fix. For each incident it hands a person what they need to decide: the cause, the proof, the proposed fix, the risks, and what is still unknown.", "",
        "`tools/make_packages.py` builds these files from the agent's recorded reports, without AI. The decision row at the end of each file is empty on purpose: no fix has been approved or applied.", "",
        "| Package | Confidence | What the person is asked |", "|---|---|---|", *(f"| [{r['name']}]({r['name']}.md) | {r['score']} | {r['ask']} |" for r in rows), ""]), encoding="utf-8", newline="\n")
    print(sum(r["tokens"] for r in rows), "tokens in", len(rows), "investigations")


if __name__ == "__main__":
    main()
