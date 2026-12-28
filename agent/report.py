"""Writes diagnosis.json and diagnosis.md."""
import json


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def _cites(items):
    return " ".join(f"[{i}]" for i in dict.fromkeys(c["id"] for c in items))


def _quotes(items):
    return [f"  - **{c['id']}**: `{' '.join(c['quote'].split()).replace('`', chr(39))}`" for c in items]


def markdown(r):
    d, c, u = r["diagnosis"], r["confidence"], r["usage"]
    root = d["root_cause"]
    out = [f"# {d['title']}", "", d["summary"], "",
           "| | |", "|---|---|", f"| Incident | {r['id']} |", f"| Verdict | {d['verdict'].replace('_', ' ')} |",
           f"| Domain | {d['domain'].replace('_', ' ')} |", f"| Severity | {d['severity']} |",
           f"| Confidence | {c['score']:.0%} ({c['level']}) |",
           f"| Evidence check | {'passed' if r['evidence_check']['passed'] else 'FAILED' if r['evidence_check']['attempts'] else 'not reached'} |", "",
           "## Root cause", "", f"{root['statement']} {_cites(root['evidence'])}", "", f"- Component: {root['component']}",
           f"- Triggering change: {root['change_ref'] or 'none identified'}", "- Evidence:", *_quotes(root["evidence"]), "",
           "## Causal chain", ""]
    for n, s in enumerate(d["causal_chain"], 1):
        out += [f"{n}. **{s['component']}**: {s['step']} {_cites(s['evidence'])}"]
    out += ["", "## Timeline (UTC)", "", "| Time | Event | Role | Evidence |", "|---|---|---|---|"]
    out += [f"| {t['time']} | {t['event'].replace('|', '/')} | {t['role']} | {t['evidence_id']} |"
            for t in sorted(d["timeline"], key=lambda t: t["time"])]
    marks = [f"{label}: {d[key]['time']} [{d[key]['evidence_id']}]" for key, label in
             (("last_good", "Last good"), ("first_bad", "First bad")) if d[key]]
    out += ["", ". ".join(marks)] if marks else []
    out += ["", "## Downstream impact", ""]
    out += [f"- **{i['component']}** ({i['basis']}): {i['impact']} {_cites(i['evidence'])}" for i in d["downstream_impact"]] or ["None found."]
    out += ["", "## Explanations considered", ""]
    out += [f"- **{h['status']}**: {h['statement']} {h['reason']} {' '.join(f'[{i}]' for i in h['evidence_ids'])}" for h in d["hypotheses"]]
    review = r["doubter"]
    out += ["", "## Doubter", "", f"Outcome: **{review['outcome']}**. {review['reason']} {_cites(review['evidence'])}" if review else "Not run."]
    if review:
        out += ["", *(f"- Tested: {t['point']} Result: {t['result']}" for t in review["tested"]),
                f"- Strongest remaining objection: {review['strongest_objection']}"]
    proof = r["replay"]
    out += ["", "## Replay proof", "", f"Outcome: **{proof['outcome']}**." + (f" [{proof['evidence_id']}]" if proof.get("evidence_id") else "")]
    if proof["comparison"]:
        out += ["", "Run in the isolated sandbox, never on the platform.", "", "| Measure | With the change | Without the change |", "|---|---|---|"]
        out += [f"| {c['what']} | {str(c['with_change']).replace('|', '/')} | {str(c['without_change']).replace('|', '/')} |" for c in proof["comparison"]]
    out += ["", "## How the confidence was calculated", "", "| Factor | Points | Why |", "|---|---|---|"]
    out += [f"| {p['factor']} | {p['points']:.2f} of {p['out_of']:.2f} | {p['why']} |" for p in c["factors"]]
    out += ["", "## Missing evidence", ""]
    out += [f"- {m}" for m in r["missing_evidence"]] or ["Nothing important was missing."]
    if r["evidence_check"]["problems"]:
        out += ["", "## Evidence check problems", "", *[f"- {p}" for p in r["evidence_check"]["problems"]]]
    fix = r["remediation"]
    if fix["status"] == "ready":
        out += ["", "## Recommended repair (not applied)", "", fix["plan"]["summary"], "", f"Sandbox test: {fix['test']['outcome']}. Risk: {fix['risk']['level']}. "
                "The full package, with risks, impact, validation and rollback, is in `approval/package.md`. It waits for a person."]
    else:
        out += ["", "## Recommended repair", "", f"None: {fix['reason']}."]
        out += ["", f"First idea from the diagnosis, not worked out and not tested: {d['recommended_fix']}"] if d["recommended_fix"] else []
    out += ["", "## Evidence collected", "", "| ID | Tool | Request | Result |", "|---|---|---|---|"]
    for e in r["evidence_index"]:
        args = json.dumps(e["args"], ensure_ascii=False)
        args = " ".join((args[:160] + "..." if len(args) > 160 else args).split()).replace("|", "\\|")
        out.append(f"| {e['id']} | {e['tool']} | `{args}` | {'ok' if e['ok'] else 'failed'} |")
    out += ["", f"Model {u['served_model'] or u['model']}, {u['model_calls']} model calls, {u['tool_calls']} tool calls, {u['doubter_tool_calls']} by the doubter, "
                f"{u['total_tokens']:,} tokens, {u['seconds']} s. The full record is in trace.jsonl.", ""]
    return "\n".join(out)
