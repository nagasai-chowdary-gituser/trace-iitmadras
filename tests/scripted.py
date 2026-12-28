import json
import types


class ScriptedModel:
    """Stands in for the language model. script(who, turn, tools, force) returns a list of (tool, arguments)."""

    def __init__(self, script):
        self.script, self.turns, self.seen = script, 0, []
        self.usage = {"model": "scripted", "served_model": None, "model_calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

    def ask(self, instructions, messages, tools, force=None, progress=lambda *a: None):
        self.turns += 1
        self.usage["model_calls"] += 1
        self.seen.append(json.dumps(messages, default=str))
        names = {t["name"] for t in tools}
        who = "doubter" if "submit_review" in names else "planner" if "submit_remediation" in names else "investigator"
        items = [types.SimpleNamespace(type="function_call", name=n, arguments=json.dumps(a), call_id=f"c{self.turns}-{i}",
                                       model_dump=lambda n=n, **k: {"type": "function_call", "name": n})
                 for i, (n, a) in enumerate(self.script(who, self.turns, names, force))]
        return types.SimpleNamespace(output=items, output_text="")
