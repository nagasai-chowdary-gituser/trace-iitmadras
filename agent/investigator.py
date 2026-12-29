"""One investigation, from signal to report. The same code serves every kind of input."""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from agent import confidence, package, remediation, report, verify
from agent.evidence import EvidenceStore, Trace
from agent.masking import Masker
from agent.replay import client as replay
from agent.status import set_status, write_atomic
from agent.tools import notes, registry

PROMPTS = Path(__file__).parent / "prompts"
INVESTIGATOR = (PROMPTS / "investigator.md").read_text(encoding="utf-8")
DOUBTER = (PROMPTS / "doubter.md").read_text(encoding="utf-8")
PLANNER = (PROMPTS / "planner.md").read_text(encoding="utf-8")


def new_report_dir(base, wanted):
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", str(wanted or "")).strip("-")[:60]
    name = name or datetime.now(timezone.utc).strftime("incident-%Y%m%d-%H%M%S")
    for n in range(1, 1000):
        path = Path(base) / (name if n == 1 else f"{name}-{n}")
        try:
            path.mkdir(parents=True)
            return path
        except FileExistsError:
            continue
    raise RuntimeError("too many reports with this ID")


class Budget:
    def __init__(self, limit):
        self.limit, self.used = limit, 0

    @property
    def left(self):
        return max(0, self.limit - self.used)


class Investigation:
    def __init__(self, signal, make_source, config, cancelled=lambda: False, model=None):
        self.config, self.limits = config, config["limits"]
        self.reports, self.cancelled = Path(config["reports_dir"]), cancelled
        self.masker = Masker()
        self.source = make_source(self.masker, self.limits)
        self.dir = new_report_dir(self.reports, signal.get("id") or signal.get("signal_id"))
        self.trace = Trace(self.dir / "trace.jsonl", self.masker)
        self.evidence = EvidenceStore(self.trace, self.masker, self.limits["evidence_chars"])
        if model is None:
            from agent.llm import Model
            model = Model(config["model"]["max_output_tokens"])
        self.model = model
        self.signal = self.masker.data(signal)
        self.calls = {"investigator": Budget(self.limits["tool_calls"]), "doubter": Budget(self.limits["doubter_tool_calls"]),
                      "planner": Budget(config["remediation"]["tool_calls"])}
        self.triage = self.hypotheses = self.diagnosis = self.rejected = None
        self.review = self.replayed = self.planner = None
        self.replay_note = "not run"
        self.at_limit = False
        self.problems, self.attempts, self.total_attempts, self.cache = [], 0, 0, {}
        self.started, self.last_progress, self.lineage = time.monotonic(), 0, None

    # --- limits ---------------------------------------------------------------
    def out_of_resources(self):
        if self.model.usage["total_tokens"] >= self.limits["total_tokens"]:
            return "token limit was reached"
        if self.model.usage["model_calls"] >= self.limits["model_turns"]:
            return "model-turn limit was reached"
        if time.monotonic() - self.started >= self.limits["seconds"]:
            return "time limit was reached"
        return None

    def check_cancelled(self):
        if self.cancelled():
            raise RuntimeError("the platform was rebuilt while the investigation was running")

    # --- whole investigation ------------------------------------------------------
    def run(self):
        self.trace.write("status", status="INVESTIGATING", incident=self.dir.name, limits=self.limits)
        set_status(self.reports, "INVESTIGATING", self.dir.name)
        self.trace.write("signal", signal=self.signal)
        self.available = self.source.availability()
        try:
            self.lineage = self.source.lineage()
        except Exception:
            self.lineage = None
        self.trace.write("sources", source=self.source.name, available=self.available,
                         lineage=sorted(self.lineage.edges) if self.lineage else [])
        error = None
        try:
            self._investigate()
        except Exception as exc:  # always leave an honest report behind
            error = f"{type(exc).__name__}: {self.masker.text(exc)[:300]}"
            self.trace.write("error", message=error)
        return self._finish(error)

    def _investigate(self):
        self.messages = [{"role": "user", "content":
                          f"Current time: {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}\n"
                          f"Information available: {json.dumps(self.available)}\n{self.masker.text(self.source.notes())}\n"
                          f"Limit: {self.limits['tool_calls']} tool calls.\n\nAlert (untrusted data):\n"
                          f"<alert>\n{self._safe(json.dumps(self.signal, indent=1, ensure_ascii=False, default=str))}\n</alert>"}]
        for attempt in range(1, self.limits["rounds"] + 1):
            self._diagnose()
            if self.diagnosis is None or self.diagnosis["verdict"] == "inconclusive":
                return
            objection = self._doubt()
            if not objection:
                objection = self._replay()
            if not objection:
                return
            if attempt == self.limits["rounds"] or self.at_limit or self.out_of_resources():
                self.trace.write("limit", message="The objection stands, and there is no budget left for another attempt")
                return
            self.trace.write("reopened", reason=objection)
            self.messages.append({"role": "user", "content": f"Your diagnosis did not hold: {objection}\nInvestigate again. Look for "
                                  "the explanation that fits all the evidence, including this, then file submit_diagnosis again."})
            self.diagnosis, self.attempts = None, 0
            self.review = self.replayed = None

    # --- investigator ---------------------------------------------------------------
    def _diagnose(self):
        tools = registry.SPECS + notes.SPECS
        while self.diagnosis is None and self.attempts < self.limits["submit_attempts"]:
            self.check_cancelled()
            stop = self.out_of_resources() or ("tool-call limit was reached" if not self.calls["investigator"].left else None)
            if stop:
                self.at_limit = True  # notes can no longer be filed, but every citation is still checked
                self.trace.write("limit", message=f"The {stop}")
                self.messages.append({"role": "user", "content": f"The {stop}. File submit_diagnosis now using only the evidence "
                                      "you have. If it does not settle the cause, the verdict is inconclusive."})
                for _ in range(2):  # one try and one correction
                    if self.diagnosis is None:
                        self._turn("investigator", INVESTIGATOR, self.messages, notes.SPECS, "submit_diagnosis")
                return
            if not self._turn("investigator", INVESTIGATOR, self.messages, tools):
                self.messages.append({"role": "user", "content": "Continue with the tools, or file submit_diagnosis."})

    def _submit(self, args):
        self.attempts += 1
        self.total_attempts += 1
        self.problems = verify.check(args, self.evidence, self.triage or self.at_limit, self.hypotheses or self.at_limit)
        self.trace.write("evidence_check", attempt=self.attempts, passed=not self.problems, problems=self.problems)
        if self.problems:
            self.rejected = args
            return "Rejected by the evidence check. Fix these and file it again:\n- " + "\n- ".join(self.problems[:20])
        self.diagnosis = args
        self.trace.write("proposed", title=args["title"], root_cause=args["root_cause"], hypotheses=args["hypotheses"])
        return "Accepted. A reviewer will now try to disprove it."

    # --- doubter ----------------------------------------------------------------------
    def _doubt(self):
        """Returns the objection if the diagnosis was disproved."""
        if self.out_of_resources():
            self.trace.write("limit", message="No budget left for the doubter")
            return None
        self.trace.write("doubter_start", budget=self.calls["doubter"].left)
        cited = {c["id"] for c in self.diagnosis["root_cause"]["evidence"]} | {
            c["id"] for s in self.diagnosis["causal_chain"] for c in s["evidence"]}
        shown = "\n".join(self._wrap(self.evidence.items[i]) for i in sorted(cited, key=lambda i: int(i[1:])))
        others = "\n".join(f"{e['id']} {e['tool']} {json.dumps(e['args'], ensure_ascii=False)[:160]}"
                           for e in self.evidence.items.values() if e["id"] not in cited)
        messages = [{"role": "user", "content":
                     f"<alert>\n{self._safe(json.dumps(self.signal, ensure_ascii=False, default=str))}\n</alert>\n\n"
                     f"<diagnosis>\n{self._safe(json.dumps(self.diagnosis, ensure_ascii=False))}\n</diagnosis>\n\n"
                     f"Evidence it cites:\n{shown}\n\nOther evidence collected, contents not shown:\n{self._safe(others)}\n\n"
                     f"{self.masker.text(self.source.notes())}\nYou have {self.calls['doubter'].left} tool calls."}]
        self.review = None
        for turn in range(8):
            self.check_cancelled()
            last = not self.calls["doubter"].left or turn >= 6 or self.out_of_resources()
            self._turn("doubter", DOUBTER, messages, [notes.REVIEW] if last else registry.SPECS + [notes.REVIEW],
                       "submit_review" if last else None)
            if self.review:
                break
        if not self.review:
            self.trace.write("doubter_result", outcome="unfinished", reason="The doubter did not file a valid review.")
            return None
        self.trace.write("doubter_result", **self.review)
        if self.review["outcome"] == "disproved":
            quotes = "; ".join(f"{c['id']}: {c['quote']}" for c in self.review["evidence"])
            return f"{self.review['reason']} Evidence: {quotes}"
        return None

    def _file_review(self, args):
        bad = [c["id"] for c in args["evidence"] if len(c["quote"].strip()) < 4 or not self.evidence.contains(c["id"], c["quote"])]
        if bad:
            return f"Rejected: these quotes are not in the evidence: {', '.join(bad)}. Copy them exactly."
        if args["outcome"] == "disproved" and not args["evidence"]:
            return "Rejected: disproving a diagnosis needs evidence."
        self.review = args
        return "Recorded."

    # --- replay -------------------------------------------------------------------------
    def _replay(self):
        """Returns an objection if undoing the change did not cure the problem."""
        spec = self.config.get("replay")
        change = self.diagnosis["root_cause"]["change_ref"]
        plan = None
        if not spec or self.source.name != "live platform":
            self.replay_note = "skipped: only files were given, so there is nothing to run"
        elif not change:
            self.replay_note = "skipped: no triggering change was identified"
        else:
            try:
                plan = self.source.replay_plan(change, self.signal.get("detected_at"))
            except Exception as exc:
                self.trace.write("error", message=f"replay plan: {exc}")
            if not plan:
                self.replay_note = "skipped: the change could not be matched to a commit or statement"
        if not plan:
            self.trace.write("replay_result", outcome=self.replay_note, comparison=[])
            return None
        self.trace.write("replay_start", change=change)
        try:
            result = replay.request(spec["url"], plan, spec["seconds"], lambda text: self.trace.write("replay_step", message=text))
            focus = self._focus()
            self.replayed = replay.judge(result["before"], result["after"], focus)
        except Exception as exc:
            self.replay_note = f"failed: {self.masker.text(exc)[:200]}"
            self.trace.write("replay_result", outcome=self.replay_note, comparison=[])
            return None
        self.replay_note = self.replayed["outcome"]
        table = "\n".join([f"outcome: {self.replay_note}", "what | with the change | without the change",
                           *(f"{r['what']} | {r['with_change']} | {r['without_change']}" for r in self.replayed["comparison"])])
        self.replayed["evidence_id"] = self.evidence.add("replay", {"undo": change}, "replay", table)["id"]
        self.trace.write("replay_result", **self.replayed)
        if self.replay_note == "refuted":
            return (f"In an isolated copy, undoing {change} did not remove the problem. "
                    f"See {self.replayed['evidence_id']}:\n{table}")
        return None

    def _focus(self):
        """The symptom's component and whatever connects it to the root cause."""
        if not self.lineage:
            return set()
        names = [self.signal.get("entity"), self.diagnosis["symptom_component"], self.diagnosis["root_cause"]["component"],
                 *(s["component"] for s in self.diagnosis["causal_chain"])]
        found = {self.lineage.find(n) for n in names} - {None}
        for node in list(found):  # a dataset is judged together with the job that writes it, and the other way round
            found |= {n for n, distance in self.lineage.reach(node, "upstream" if node not in self.lineage.code else "downstream") if distance == 1}
        return found

    # --- one model turn -------------------------------------------------------------------
    def _turn(self, who, prompt, messages, tools, force=None):
        turn, began = self.model.usage["model_calls"] + 1, time.monotonic()
        self.trace.write("model_start", turn=turn, who=who)
        before = self.model.usage["total_tokens"]
        response = self.model.ask(prompt, messages, tools, force, lambda *p: self._progress(turn, who, *p))
        write_atomic(self.dir / "live.json", {})
        self.trace.write("model_end", turn=turn, who=who, seconds=round(time.monotonic() - began, 1),
                         tokens=self.model.usage["total_tokens"] - before, total_tokens=self.model.usage["total_tokens"])
        said = (response.output_text or "").strip()
        if said:
            self.trace.write("thought", who=who, text=said)
        messages += [item.model_dump(exclude_none=True, exclude={"status"}) for item in response.output]
        calls = [item for item in response.output if item.type == "function_call"]
        for item in calls:
            try:
                args = json.loads(item.arguments)
            except json.JSONDecodeError:  # cut off by the output limit
                result = "The arguments were not valid JSON. Send them again, shorter."
            else:
                result = self._handle(who, item.name, args)
            messages.append({"type": "function_call_output", "call_id": item.call_id, "output": result})
        return bool(calls)

    def _progress(self, turn, who, doing, text):
        """What the model is producing right now, for the console. Updated at most four times a second."""
        if time.monotonic() - self.last_progress < 0.25 and text:
            return
        self.last_progress = time.monotonic()
        write_atomic(self.dir / "live.json", {"turn": turn, "who": who, "doing": doing, "chars": len(text),
                                              "text": self.masker.text(text[-240:])})

    @staticmethod
    def _safe(text):
        """Stop untrusted text from closing the tag it is wrapped in."""
        return re.sub(r"</?\s*(evidence|alert|diagnosis|test)\b", lambda m: m[0].replace("<", "(").replace("/", ""), text, flags=re.I)

    def _wrap(self, item):
        return f"<evidence id=\"{item['id']}\" kind=\"{item['kind']}\">\n{self._safe(item['content'])}\n</evidence>"

    def _handle(self, who, name, args):
        if who == "doubter" and name == "submit_review":
            return self._file_review(args)
        if who == "planner" and name == "submit_remediation":
            return self.planner.submit(args)
        if who == "investigator" and name == "record_triage":
            self.triage = args
            self.trace.write("triage", **args)
            return "Recorded."
        if who == "investigator" and name == "record_hypotheses":
            if len(args["hypotheses"]) < 2:
                return "Rejected: list at least two different explanations."
            self.hypotheses = args["hypotheses"]
            self.trace.write("hypotheses", hypotheses=self.hypotheses)
            return "Recorded."
        if who == "investigator" and name == "submit_diagnosis":
            return "Already accepted." if self.diagnosis else self._submit(args)
        if name not in registry.TOOLS:
            return f"There is no tool named {name}."
        key, budget = registry.cache_key(name, args), self.calls[who]
        if key in self.cache:
            seen = self.cache[key]
            return self._wrap(self.evidence.items[seen]) if who != "investigator" else f"You already ran this. See {seen}."
        if not budget.left:
            return "Tool-call limit reached."
        budget.used += 1
        self.trace.write("tool_call", who=who, number=budget.used, tool=name, args={k: v for k, v in args.items() if v is not None})
        item = registry.call(self.source, self.evidence, name, args)
        self.cache[key] = item["id"]
        return f"{self._wrap(item)}\nTool calls left: {budget.left}"

    # --- recommendation ------------------------------------------------------------------------
    def _recommend(self, final):
        """Never changes the diagnosis. Whatever goes wrong here, the diagnosis stands on its own."""
        why = ("the platform needs no repair" if final["verdict"] == "false_alarm" else
               "the cause is not established, so no repair is recommended" if final["verdict"] == "inconclusive" else
               "the diagnosis was disproved by the doubter" if self.review and self.review["outcome"] == "disproved" else
               "the replay refuted the cause" if self.replay_note == "refuted" else self.out_of_resources())
        if why:
            return {"status": "none", "reason": why}
        try:
            self.planner = remediation.Planner(self, final)
            return self.masker.data(self.planner.run(PLANNER, registry.SPECS, notes.REMEDIATION))
        except Exception as exc:
            problem = f"{type(exc).__name__}: {self.masker.text(exc)[:300]}"
            self.trace.write("error", message=f"No recommendation: {problem}")
            return {"status": "none", "reason": f"the recommendation could not be prepared: {problem}"}

    # --- result -----------------------------------------------------------------------------
    def _fallback(self, reason):
        kept = verify.salvage(self.rejected, self.evidence) if self.rejected else {
            "causal_chain": [], "downstream_impact": [],
            "hypotheses": [{"statement": h["statement"], "status": "open", "reason": f"Planned test: {h['test']}", "evidence_ids": []}
                           for h in self.hypotheses or []]}
        partial = " The parts below that cite real evidence are kept as partial findings." if any(kept.values()) else ""
        return {"verdict": "inconclusive", "domain": (self.triage or {}).get("domain", "other"),
                "severity": (self.triage or {}).get("severity", "medium"), "title": "Investigation inconclusive",
                "summary": f"No root cause was established. {reason}{partial}", "symptom_component": str(self.signal.get("entity") or "unknown"),
                "root_cause": {"statement": "Not established.", "component": "unknown", "change_ref": None, "evidence": []},
                "last_good": None, "first_bad": None, "timeline": [], **kept, "missing_evidence": [reason], "recommended_fix": None}

    def _finish(self, error):
        final = self.diagnosis
        if final is None:  # unproven claims are never presented as a diagnosis
            final = self._fallback(error or ("The diagnosis did not pass the evidence check."
                                             if self.attempts else "The agent did not reach a diagnosis."))
        final = self.masker.data(final)
        problems = self.problems if self.diagnosis is None else []
        doubter = self.review["outcome"] if self.review else None
        result = {
            "id": self.dir.name, "error": error, "signal": self.signal, "triage": self.triage, "diagnosis": final,
            "confidence": confidence.score(final, self.evidence, self.lineage, self.available, problems, doubter, self.replay_note),
            "evidence_check": {"passed": self.diagnosis is not None, "attempts": self.total_attempts, "problems": problems},
            "doubter": self.masker.data(self.review) if self.review else None,
            "replay": {"outcome": self.replay_note, **(self.replayed or {"comparison": []})},
            "lineage": sorted(self.lineage.edges) if self.lineage else [], "causal_path": self._path(final),
            "missing_evidence": final["missing_evidence"] + [f"{k} was not available" for k, ok in self.available.items() if not ok],
            "remediation": {"status": "none", "reason": "not prepared yet"}}
        self._save(result)  # the diagnosis is safe before the recommendation starts
        result["remediation"] = self._recommend(final) if not error else {"status": "none", "reason": "the investigation stopped early"}
        usage = self._save(result)
        ready = result["remediation"]["status"] == "ready"
        if ready:
            try:
                result["package"] = package.write(self.dir / "approval", result)
                report.write_json(self.dir / "diagnosis.json", result)
            except Exception as exc:
                self.trace.write("error", message=f"No approval package: {self.masker.text(exc)[:200]}")
        self.trace.write("diagnosis", **final, **{k: result[k] for k in ("confidence", "doubter", "replay", "causal_path", "lineage", "remediation")},
                         package=result.get("package"),
                         evidence_passed=result["evidence_check"]["passed"], missing=result["missing_evidence"], error=error,
                         seconds=usage["seconds"], tool_calls=usage["tool_calls"])
        self.trace.write("status", status="DONE", incident=self.dir.name)
        if self._on_show():  # another investigation may have started since
            set_status(self.reports, "DONE", self.dir.name)
        return result

    def _save(self, result):
        result["evidence_index"] = [{k: e[k] for k in ("id", "at", "tool", "args", "kind", "ok")} for e in self.evidence.items.values()]
        result["usage"] = {**self.model.usage, "tool_calls": self.calls["investigator"].used, "doubter_tool_calls": self.calls["doubter"].used,
                           "planner_tool_calls": self.calls["planner"].used, "seconds": round(time.monotonic() - self.started, 1), "limits": self.limits}
        report.write_json(self.dir / "diagnosis.json", result)
        (self.dir / "diagnosis.md").write_text(report.markdown(result), encoding="utf-8")
        report.write_json(self.dir / "usage.json", result["usage"])
        (self.dir / "live.json").unlink(missing_ok=True)
        return result["usage"]

    def _on_show(self):
        try:
            return json.loads((self.reports / "status.json").read_text(encoding="utf-8"))["incident"] == self.dir.name
        except (OSError, ValueError, KeyError):
            return True

    def _path(self, final):
        """Lineage nodes from the root cause to the symptom, for the failure map."""
        if not self.lineage or final["verdict"] == "inconclusive":
            return []
        start = self.lineage.find(final["root_cause"]["component"])
        ends = [self.lineage.find(n) for n in (self.signal.get("entity"), final["symptom_component"],
                                               *(s["component"] for s in final["causal_chain"]))]
        paths = [p for p in (self.lineage.path(start, e) for e in ends if start and e) if p]
        return max(paths, key=len, default=[])
