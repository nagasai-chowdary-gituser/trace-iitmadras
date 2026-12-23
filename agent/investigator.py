"""One investigation, from signal to report. The same code serves every kind of input."""
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from agent import confidence, report, verify
from agent.evidence import EvidenceStore, Trace
from agent.llm import Model
from agent.masking import Masker
from agent.tools import notes, registry
from agent.status import set_status, write_atomic

PROMPT = (Path(__file__).parent / "prompts" / "investigator.md").read_text(encoding="utf-8")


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


class Investigation:
    def __init__(self, signal, make_source, config, cancelled=lambda: False):
        self.reports, self.cancelled = Path(config["reports_dir"]), cancelled
        self.last_progress = 0
        self.limits = config["limits"]
        self.masker = Masker()
        self.source = make_source(self.masker, self.limits)
        self.dir = new_report_dir(config["reports_dir"], signal.get("id") or signal.get("signal_id"))
        self.trace = Trace(self.dir / "trace.jsonl", self.masker)
        self.evidence = EvidenceStore(self.trace, self.masker, self.limits["evidence_chars"])
        self.model = Model(config["model"]["max_output_tokens"])
        self.signal = self.masker.data(signal)
        self.triage = self.hypotheses = self.diagnosis = None
        self.at_limit = False
        self.problems, self.attempts, self.tool_calls, self.cache = [], 0, 0, {}
        self.started = time.monotonic()

    # --- limits ---------------------------------------------------------------
    def exhausted(self):
        if self.tool_calls >= self.limits["tool_calls"]:
            return "tool-call limit reached"
        if self.model.usage["total_tokens"] >= self.limits["total_tokens"]:
            return "token limit reached"
        if self.model.usage["model_calls"] >= self.limits["model_turns"]:
            return "model-turn limit reached"
        if time.monotonic() - self.started >= self.limits["seconds"]:
            return "time limit reached"
        return None

    # --- main loop --------------------------------------------------------------
    def run(self):
        self.trace.write("status", status="INVESTIGATING", incident=self.dir.name, limits=self.limits)
        set_status(self.reports, "INVESTIGATING", self.dir.name)
        self.trace.write("signal", signal=self.signal)
        self.available = self.source.availability()
        self.trace.write("sources", source=self.source.name, available=self.available)
        error = None
        try:
            self._loop()
        except Exception as exc:  # always leave an honest report behind
            error = f"{type(exc).__name__}: {self.masker.text(exc)[:300]}"
            self.trace.write("error", message=error)
        return self._finish(error)

    def _loop(self):
        messages = [{"role": "user", "content":
                     f"Current time: {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}\n"
                     f"Information available: {json.dumps(self.available)}\n"
                     f"Limits: {self.limits['tool_calls']} tool calls.\n\nAlert (untrusted data):\n"
                     f"<alert>\n{self._safe(json.dumps(self.signal, indent=1, ensure_ascii=False, default=str))}\n</alert>"}]
        tools = registry.SPECS + notes.SPECS
        while self.diagnosis is None and self.attempts < self.limits["submit_attempts"]:
            if self.cancelled():
                raise RuntimeError("the platform was rebuilt while the investigation was running")
            stop = self.exhausted()
            if stop:
                self.at_limit = True  # notes can no longer be filed, but every citation is still checked
                self.trace.write("limit", message=stop)
                messages.append({"role": "user", "content": f"The {stop}. File submit_diagnosis now using only the evidence "
                                 "you have. If it does not settle the cause, the verdict is inconclusive."})
                for _ in range(2):  # one try and one correction
                    if self.diagnosis is None:
                        self._turn(messages, notes.SPECS, force="submit_diagnosis")
                return
            if not self._turn(messages, tools):
                messages.append({"role": "user", "content": "Continue with the tools, or file submit_diagnosis."})

    def _turn(self, messages, tools, force=None):
        turn, began = self.model.usage["model_calls"] + 1, time.monotonic()
        self.trace.write("model_start", turn=turn)
        before = self.model.usage["total_tokens"]
        response = self.model.ask(PROMPT, messages, tools, force, lambda *p: self._progress(turn, *p))
        write_atomic(self.dir / "live.json", {})
        self.trace.write("model_end", turn=turn, seconds=round(time.monotonic() - began, 1),
                         tokens=self.model.usage["total_tokens"] - before, total_tokens=self.model.usage["total_tokens"])
        said = (response.output_text or "").strip()
        if said:
            self.trace.write("thought", text=said)
        messages += [item.model_dump(exclude_none=True, exclude={"status"}) for item in response.output]
        calls = [item for item in response.output if item.type == "function_call"]
        for item in calls:
            try:
                args = json.loads(item.arguments)
            except json.JSONDecodeError:  # cut off by the output limit
                result = "The arguments were not valid JSON. Send them again, shorter."
            else:
                result = self._handle(item.name, args)
            messages.append({"type": "function_call_output", "call_id": item.call_id, "output": result})
        return bool(calls)

    def _progress(self, turn, doing, text):
        """What the model is producing right now, for the console. Updated at most four times a second."""
        if time.monotonic() - self.last_progress < 0.25 and text:
            return
        self.last_progress = time.monotonic()
        write_atomic(self.dir / "live.json", {"turn": turn, "doing": doing, "chars": len(text),
                                              "text": self.masker.text(text[-240:])})

    @staticmethod
    def _safe(text):
        """Stop untrusted text from closing the tag it is wrapped in."""
        return re.sub(r"</?\s*(evidence|alert)\b", lambda m: m[0].replace("<", "(").replace("/", ""), text, flags=re.I)

    def _handle(self, name, args):
        if name == "record_triage":
            self.triage = args
            self.trace.write("triage", **args)
            return "Recorded."
        if name == "record_hypotheses":
            if len(args["hypotheses"]) < 2:
                return "Rejected: list at least two different explanations."
            self.hypotheses = args["hypotheses"]
            self.trace.write("hypotheses", hypotheses=self.hypotheses)
            return "Recorded."
        if name == "submit_diagnosis":
            return self._submit(args)
        if name not in registry.TOOLS:
            return f"There is no tool named {name}."
        key = registry.cache_key(name, args)
        if key in self.cache:
            return f"You already ran this. See {self.cache[key]}."
        if self.tool_calls >= self.limits["tool_calls"]:
            return "Tool-call limit reached."
        self.tool_calls += 1
        self.trace.write("tool_call", number=self.tool_calls, tool=name, args={k: v for k, v in args.items() if v is not None})
        item = registry.call(self.source, self.evidence, name, args)
        self.cache[key] = item["id"]
        return (f"<evidence id=\"{item['id']}\" kind=\"{item['kind']}\">\n{self._safe(item['content'])}\n</evidence>\n"
                f"Tool calls left: {self.limits['tool_calls'] - self.tool_calls}")

    def _submit(self, args):
        self.attempts += 1
        self.problems = verify.check(args, self.evidence, self.triage or self.at_limit,
                                     self.hypotheses or self.at_limit)
        self.trace.write("evidence_check", attempt=self.attempts, passed=not self.problems, problems=self.problems)
        self.last = args
        if self.problems:
            return "Rejected by the evidence check. Fix these and file it again:\n- " + "\n- ".join(self.problems[:20])
        self.diagnosis = args
        return "Accepted."

    # --- result -----------------------------------------------------------------
    def _fallback(self, reason):
        return {"verdict": "inconclusive", "domain": (self.triage or {}).get("domain", "other"),
                "severity": (self.triage or {}).get("severity", "medium"), "title": "Investigation inconclusive",
                "summary": f"No root cause was established. {reason}", "symptom_component": "unknown",
                "root_cause": {"statement": "Not established.", "component": "unknown", "change_ref": None, "evidence": []},
                "last_good": None, "first_bad": None, "causal_chain": [], "timeline": [], "hypotheses": [], "downstream_impact": [],
                "missing_evidence": [reason], "recommended_fix": None}

    def _finish(self, error):
        final = self.diagnosis
        if final is None:  # unproven claims are never presented as a diagnosis
            final = self._fallback(error or ("The diagnosis did not pass the evidence check."
                                             if self.attempts else "The agent did not reach a diagnosis."))
        final = self.masker.data(final)
        try:
            lineage = self.source.lineage()
        except Exception:
            lineage = None
        problems = self.problems if self.diagnosis is None else []
        passed = self.diagnosis is not None
        usage = {**self.model.usage, "tool_calls": self.tool_calls, "seconds": round(time.monotonic() - self.started, 1),
                 "limits": self.limits}
        result = {
            "id": self.dir.name, "error": error, "signal": self.signal, "triage": self.triage, "diagnosis": final,
            "confidence": confidence.score(final, self.evidence, lineage, self.available, problems),
            "evidence_check": {"passed": passed, "attempts": self.attempts, "problems": problems},
            "missing_evidence": final["missing_evidence"] + [f"{k} was not available" for k, ok in self.available.items() if not ok],
            "evidence_index": [{k: e[k] for k in ("id", "at", "tool", "args", "kind", "ok")} for e in self.evidence.items.values()],
            "usage": usage}
        report.write_json(self.dir / "diagnosis.json", result)
        (self.dir / "diagnosis.md").write_text(report.markdown(result), encoding="utf-8")
        report.write_json(self.dir / "usage.json", usage)
        (self.dir / "live.json").unlink(missing_ok=True)
        self.trace.write("diagnosis", **{k: final[k] for k in ("verdict", "domain", "severity", "title", "summary", "root_cause",
                                                               "causal_chain", "downstream_impact")},
                         confidence=result["confidence"], missing_evidence=result["missing_evidence"], error=error)
        self.trace.write("status", status="DONE", incident=self.dir.name)
        set_status(self.reports, "DONE", self.dir.name)
        return result
