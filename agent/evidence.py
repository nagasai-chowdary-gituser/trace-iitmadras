"""The single gate for evidence: mask, shorten, number and write to the trace."""
import json
import re
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"not an ISO 8601 time: {text}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


TIME = re.compile(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?")


def times_in(text):
    """Every time written in the text, to the second, in UTC."""
    found = set()
    for m in TIME.findall(text):
        try:
            found.add(parse_time(m).replace(microsecond=0))
        except ValueError:
            continue
    return found


def squash(text):
    return re.sub(r"\s+", " ", str(text)).strip()


class Trace:
    """Append-only event file. The console shows these lines, so it can only show what happened."""

    def __init__(self, path, masker):
        self.path, self.masker, self.seq = path, masker, 0

    def write(self, event_type, **fields):
        self.seq += 1
        event = {"seq": self.seq, "at": now(), "type": event_type, **self.masker.data(fields)}
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            fh.flush()


class EvidenceStore:
    def __init__(self, trace, masker, max_chars):
        self.trace, self.masker, self.max_chars = trace, masker, max_chars
        self.items = {}

    def add(self, tool, args, kind, content, ok=True):
        text = self.masker.text(content).strip() or "(no results)"
        if len(text) > self.max_chars:
            half = self.max_chars // 2
            text = (text[:half] + f"\n... [{len(text) - self.max_chars} characters left out; narrow the request to see them] ...\n"
                    + text[-half:])
        eid = f"E{len(self.items) + 1}"
        self.items[eid] = {"id": eid, "at": now(), "tool": tool, "args": self.masker.data(args),
                           "kind": kind, "ok": ok, "content": text}
        self.trace.write("evidence", **self.items[eid])
        return self.items[eid]

    def contains(self, eid, quote):
        item = self.items.get(eid)
        return bool(item) and squash(quote) in squash(item["content"])
