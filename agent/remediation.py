"""Turns a proven diagnosis into a recommendation that a person can approve. Nothing here can change the platform.

The model writes the plan. Code checks that every part is there, works out the diff and the way back, has the plan
tried in the sandbox, and rates the risk.
"""
import ast
import difflib
import json
import re

import yaml

from agent.replay import client as replay
from agent.sources.live import one_statement

LABEL = re.compile(r"\[[A-Z][A-Z_]*_\d+\]")
FAILED = ("does not work", "partly works", "causes a new problem")
EFFECTS = (  # what a statement does, read from its first words
    ("deletes stored data", r"^\s*(?:drop\s+(?:table|schema|database|view|materialized)|truncate|delete|alter\s+table.*\bdrop\s+(?!constraint|default|not|expression|identity)\w)"),
    ("changes stored rows", r"^\s*(?:update|insert|merge|with\b.*\b(?:update|insert|merge)\b)"),
    ("changes access rights", r"^\s*(?:grant|revoke|alter\s+(?:role|user|default)|create\s+(?:role|user)|drop\s+(?:role|user))"),
    ("changes the table structure", r"^\s*(?:alter|create|comment|drop)"))
WIDE = re.compile(r"\bto\s+public\b|\bsuperuser\b|\bgrant\s+all\b", re.I)


def single(statement):
    """True for one statement, ignoring semicolons inside quotes."""
    return ";" not in re.sub(r"'(?:[^']|'')*'", "", statement.strip().rstrip(";")) and bool(statement.strip())


def effect(statement):
    return next((name for name, pattern in EFFECTS if re.search(pattern, statement, re.I | re.S)), "runs another statement")


def new_contents(changes, read):
    """({path: (before, after)}, problems) for the file edits, applied one after the other in memory."""
    files, problems = {}, []
    for n, c in enumerate(changes, 1):
        if c["kind"] != "edit_file":
            continue
        where, path, old, new = f"change {n}", c["path"], c["old_text"], c["new_text"]
        if not path or old is None or new is None:
            problems.append(f"{where}: edit_file needs path, old_text and new_text")
            continue
        path = path.lstrip("/")
        try:
            before, now = files.get(path) or (read(path),) * 2
        except ValueError as exc:
            problems.append(f"{where}: {exc}")
            continue
        if old == new:
            problems.append(f"{where}: old_text and new_text are the same")
        elif old == "":
            if now is not None:
                problems.append(f"{where}: {path} already exists, so old_text must be copied from it")
            else:
                files[path] = (None, new)
        elif now is None:
            problems.append(f"{where}: there is no file {path}")
        elif now.count(old) != 1:
            problems.append(f"{where}: old_text occurs {now.count(old)} times in {path}; it must occur exactly once. Copy it without the line-number prefix")
        else:
            files[path] = (before, now.replace(old, new))
    for path, (_, after) in files.items():
        try:
            if path.endswith(".py"):
                ast.parse(after)
            elif path.endswith((".yaml", ".yml")):
                list(yaml.safe_load_all(after))
            elif path.endswith(".json"):
                json.loads(after)
        except (SyntaxError, ValueError, yaml.YAMLError) as exc:
            problems.append(f"{path} would no longer be valid after the change: {str(exc).splitlines()[0]}")
    return files, problems


def check(plan, evidence, read, has_database):
    """Problems that make a recommendation incomplete or unsafe to hand over. An empty list means it is complete."""
    problems = []

    def cites(where, items, required):
        if required and not items:
            problems.append(f"{where}: no evidence cited")
        for c in items:
            if len(c["quote"].strip()) < 4 or not evidence.contains(c["id"], c["quote"]):
                problems.append(f"{where}: this quote is not in {c['id']}: {c['quote'][:120]!r}")

    def filled(where, *texts):
        if any(len((t or "").strip()) < 3 for t in texts):
            problems.append(f"{where}: is not filled in")

    filled("summary", plan["summary"])
    filled("why_this_way", plan["why_this_way"])
    cites("evidence", plan["evidence"], True)
    if not plan["changes"]:
        problems.append("changes: list at least one")
    for n, c in enumerate(plan["changes"], 1):
        where = f"change {n}"
        filled(f"{where} purpose", c["purpose"])
        used = " ".join(str(c[k] or "") for k in ("path", "old_text", "new_text", "statement", "rollback"))
        if LABEL.search(used):
            problems.append(f"{where}: contains the masked label {LABEL.search(used)[0]}, which is not a real value")
        if c["kind"] == "manual_step":
            filled(f"{where} instructions", c["instructions"])
        if c["kind"] == "run_sql":
            if not single(c["statement"] or ""):
                problems.append(f"{where}: give exactly one statement; split several into several changes")
            if (c["rollback"] or "").strip():
                if not single(c["rollback"]):
                    problems.append(f"{where}: rollback must be exactly one statement")
            elif len((c["no_rollback_reason"] or "").strip()) < 3:
                problems.append(f"{where}: give a rollback statement, or say why it cannot be undone")
    problems += new_contents(plan["changes"], read)[1]
    if not plan["risks"]:
        problems.append("risks: list at least one")
    for r in plan["risks"]:
        filled("risks", r["risk"], r["reduced_by"])
    impact = plan["impact"]
    if not impact["components"]:
        problems.append("impact: name at least one component")
    for i in impact["components"]:
        filled("impact", i["component"], i["effect"])
        cites(f"impact on {i['component']}", i["evidence"], i["basis"] == "observed")
    filled("impact", impact["while_applying"], impact["stored_data"])
    if not plan["validation"]:
        problems.append("validation: list at least one check")
    for v in plan["validation"]:
        filled("validation", v["check"], v["expected"])
        if v["query"]:
            try:
                one_statement(v["query"])
            except ValueError as exc:
                problems.append(f"validation query: {exc}")
    if has_database and not any(v["query"] for v in plan["validation"]):
        problems.append("validation: give at least one read-only query that returns true when the platform is healthy")
    back = plan["rollback"]
    filled("rollback", back["when"], back["limits"], *back["steps"])
    if not back["steps"]:
        problems.append("rollback: list the steps")
    return problems


def diff(files, back=False):
    out = []
    for path, (before, after) in sorted(files.items()):
        a, b = (after, before) if back else (before, after)
        lines = difflib.unified_diff((a or "").splitlines(True), (b or "").splitlines(True), f"a/{path}" if a is not None else "/dev/null", f"b/{path}" if b is not None else "/dev/null")
        out += [line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines]
    return "".join(out)


def rate(plan, test, reach):
    """Risk of carrying out the plan, from facts and not from the model's opinion."""
    facts, level = [], 0

    def fact(points, text):
        nonlocal level
        facts.append(text)
        level = max(level, points)

    outcome = test["outcome"]
    fact({"works": 0}.get(outcome, 2 if outcome in FAILED else 1), f"Sandbox test of the fix: {outcome}")
    kinds = [c["kind"] for c in plan["changes"]]
    if test.get("rollback"):
        fact(1 if test["rollback"]["outcome"] == "not fully restored" else 0, f"Sandbox test of the rollback: {test['rollback']['outcome']}")
    for name in dict.fromkeys(effect(c["statement"]) for c in plan["changes"] if c["kind"] == "run_sql"):
        fact(2 if name.startswith("deletes") else 1, f"It {name}")
    if any(c["kind"] == "run_sql" and WIDE.search(c["statement"]) for c in plan["changes"]):
        fact(2, "It gives very wide access")
    if any(c["kind"] == "run_sql" and not (c["rollback"] or "").strip() for c in plan["changes"]):
        fact(2, "A part of it cannot be undone")
    if "manual_step" in kinds:
        fact(1, "It has a manual step that could not be tested")
    if "edit_file" in kinds:
        count = len({c["path"] for c in plan["changes"] if c["kind"] == "edit_file"})
        fact(0, f"It changes {count} {'file' if count == 1 else 'files'}")
    fact(0, f"Downstream of the changed parts: {', '.join(reach)}" if reach else "Nothing is known to depend on the changed parts")
    return {"level": ("low", "medium", "high")[level], "facts": facts}


class Planner:
    """Runs after the diagnosis has been settled. It uses the investigation's model, evidence and trace."""

    def __init__(self, investigation, diagnosis):
        self.inv, self.diagnosis = investigation, diagnosis
        self.limits, self.attempts, self.plan, self.problems = investigation.config["remediation"], 0, None, []
        self.base = investigation.source.base()

    def read(self, path):
        return self.inv.source.raw_file(path, self.base)

    def submit(self, args):
        self.attempts += 1
        self.problems = check(args, self.inv.evidence, self.read, self.inv.available.get("SQL") and self.inv.source.name == "live platform")
        self.inv.trace.write("remediation_check", attempt=self.attempts, passed=not self.problems, problems=self.problems)
        if self.problems:
            return "Rejected by the completeness check. Fix these and file it again:\n- " + "\n- ".join(self.problems[:20])
        self.plan = args
        return "Accepted. It will now be tried in the sandbox if there is one."

    def run(self, prompt, specs, final_spec):
        inv, d = self.inv, self.diagnosis
        cited = {c["id"] for c in d["root_cause"]["evidence"]} | {c["id"] for s in d["causal_chain"] for c in s["evidence"]}
        shown = "\n".join(inv._wrap(inv.evidence.items[i]) for i in sorted(cited, key=lambda i: int(i[1:])) if i in inv.evidence.items)
        notes = json.dumps({"replay": inv.replay_note, "strongest objection": (inv.review or {}).get("strongest_objection")}, ensure_ascii=False)
        messages = [{"role": "user", "content":
                     f"<alert>\n{inv._safe(json.dumps(inv.signal, ensure_ascii=False, default=str))}\n</alert>\n\n"
                     f"<diagnosis>\n{inv._safe(json.dumps(d, ensure_ascii=False))}\n{inv._safe(notes)}\n</diagnosis>\n\n"
                     f"Evidence it cites:\n{shown}\n\nInformation available: {json.dumps(inv.available)}\n{inv.masker.text(inv.source.notes())}\n"
                     f"You have {inv.calls['planner'].left} tool calls."}]
        inv.trace.write("remediation_start", budget=inv.calls["planner"].left)
        best = None
        for round_ in range(self.limits["rounds"]):
            self.plan = None
            self._write(messages, prompt, specs, final_spec)
            if not self.plan:
                break
            tested = self._try(self.plan)
            best = (self.plan, tested)  # the newest complete plan, always shown with its own test result
            complaint = self._complaint(tested)
            if not complaint or round_ + 1 == self.limits["rounds"] or inv.out_of_resources():
                break
            inv.trace.write("remediation_reopened", reason=complaint.split("\n")[0])
            messages.append({"role": "user", "content": f"{complaint}\nCorrect the recommendation and file submit_remediation again, complete."})
        if not best:
            return {"status": "none", "reason": "No complete recommendation was reached. " + "; ".join(self.problems[:3])}
        return self._result(*best)

    def _write(self, messages, prompt, specs, final_spec):
        inv, tries = self.inv, self.attempts + self.limits["submit_attempts"]
        for turn in range(self.limits["turns"]):
            inv.check_cancelled()
            last = not inv.calls["planner"].left or turn >= self.limits["turns"] - 3 or bool(inv.out_of_resources())
            inv._turn("planner", prompt, messages, [final_spec] if last else [*specs, final_spec], final_spec["name"] if last else None)
            if self.plan or self.attempts >= tries:
                return

    # --- sandbox --------------------------------------------------------------------------------
    def _try(self, plan):
        inv, spec = self.inv, self.inv.config.get("replay")
        parts = [c for c in plan["changes"] if c["kind"] != "manual_step"]
        why = ("not tested: there is no sandbox for this source" if not spec or inv.source.name != "live platform" else
               "not tested: every change is a manual step" if not parts else None)
        if why:
            inv.trace.write("fix_test_result", outcome=why, comparison=[])
            return {"outcome": why, "comparison": []}
        inv.trace.write("fix_test_start", message="Trying the fix and its rollback on a private copy")
        queries = [v for v in plan["validation"] if v["query"]]
        request = {**inv.source.trial_plan(self.diagnosis["root_cause"]["change_ref"], self.base), "checks": [v["query"].strip().rstrip(";") for v in queries],
                   "fix": {"files": [{k: c[k] for k in ("path", "old_text", "new_text")} for c in parts if c["kind"] == "edit_file"],
                           "statements": [{"statement": c["statement"], "rollback": (c["rollback"] or "").strip() or None} for c in parts if c["kind"] == "run_sql"]}}
        try:
            raw = replay.request(spec["url"], request, self.limits["test_seconds"], lambda text: inv.trace.write("fix_test_step", message=text))
            tested = replay.judge_fix(raw, inv._focus())
            for v, c in zip(queries, tested["checks"]):
                c["check"] = v["check"]
            statements = [c for c in parts if c["kind"] == "run_sql"]
            tested["rows_changed"] = [{"purpose": c["purpose"], "rows": n} for c, n in zip(statements, raw.get("rows_changed") or []) if n is not None]
        except Exception as exc:
            tested = {"outcome": "not tested: the sandbox could not carry it out", "comparison": [], "error": inv.masker.text(exc)[:300]}
        table = "\n".join([f"outcome: {tested['outcome']}", *([f"error: {tested['error']}"] if tested.get("error") else []), "what | healthy | with the problem | with the fix",
                           *(f"{r['what']} | {r['healthy']} | {r['problem']} | {r['fixed']}" for r in tested["comparison"]),
                           *(f"left behind: {x}" for x in tested.get("left_behind", [])),
                           *(f"rows changed in the copy: {c['rows']} by: {c['purpose']}" for c in tested.get("rows_changed", [])),
                           *(f"validation: {c['check']} | before the fix {c['before']} | after the fix {c['after']}" for c in tested.get("checks", [])),
                           *([f"rollback: {tested['rollback']['outcome']} {', '.join(tested['rollback']['not_restored'])}"] if tested.get("rollback") else [])])
        tested["evidence_id"] = inv.evidence.add("fix_test", {"changes": len(parts)}, "replay", table)["id"]
        tested["table"] = table
        inv.trace.write("fix_test_result", **{k: v for k, v in tested.items() if k != "table"})
        return tested

    def _complaint(self, tested):
        """What the sandbox found wrong, or None."""
        wrong = []
        if tested.get("error"):
            wrong.append("the sandbox could not carry out the changes")
        if tested["outcome"] in FAILED:
            wrong.append(f"the fix {tested['outcome']}")
        if (tested.get("rollback") or {}).get("not_restored"):
            wrong.append("the rollback did not bring back the earlier state")
        if any(not c["passed"] for c in tested.get("checks", [])):
            wrong.append("a validation query did not return true after the fix")
        return f"In the private copy, {' and '.join(wrong)}.\n<test>\n{self.inv._safe(tested['table'])}\n</test>" if wrong else None

    # --- result -----------------------------------------------------------------------------------
    def _reach(self, plan):
        lineage = self.inv.lineage
        if not lineage:
            return []
        touched = {lineage.find(c["component"]) for c in plan["changes"]} - {None}
        return sorted({n for t in touched for n, _ in lineage.reach(t, "downstream")} - touched)

    def _result(self, plan, tested):
        files, _ = new_contents(plan["changes"], self.read)
        statements = [c for c in plan["changes"] if c["kind"] == "run_sql"]

        def script(items):
            return "".join(f"{text.strip().rstrip(';')};\n" for text in items)
        reach = self._reach(plan)
        return {"status": "ready", "plan": plan, "base": self.base, "attempts": self.attempts, "test": {k: v for k, v in tested.items() if k != "table"},
                "risk": rate(plan, tested, reach), "reach": reach,
                "files": {k: v for k, v in {"fix.patch": diff(files), "rollback.patch": diff(files, back=True), "fix.sql": script(c["statement"] for c in statements),
                                            "rollback.sql": script(c["rollback"] for c in reversed(statements) if (c["rollback"] or "").strip())}.items() if v}}
