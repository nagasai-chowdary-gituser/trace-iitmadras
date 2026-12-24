"""Asks the sandbox to run a copy with and without the suspected change, and judges the result in code."""
import json
import urllib.request


def request(url, plan, seconds, on_step):
    """Send the plan and relay each real step as the sandbox reports it. Returns {"before": ..., "after": ...}."""
    call = urllib.request.Request(url + "/replay", data=json.dumps(plan, default=str).encode(),
                                  headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=seconds) as response:
        for line in response:
            event = json.loads(line)
            if event["type"] == "result":
                return event
            if event["type"] == "error":
                raise RuntimeError(event["message"])
            on_step(event["message"])
    raise RuntimeError("the sandbox stopped before finishing")


def judge(before, after, focus):
    """Compare the two runs. focus: the jobs and datasets the incident is about.

    confirmed: the problem shows with the change and is gone without it.
    refuted: the problem shows either way, so the change is not (all of) the cause.
    not reproduced: the copy never showed the problem, so the replay proves nothing.
    """
    rows, seen, fixed, broke = [], [], [], []

    def line(what, was, now, bad, cured):
        rows.append({"what": what, "with_change": was, "without_change": now})
        if bad:
            seen.append(what)
            if cured:
                fixed.append(what)

    for job in sorted(set(before["jobs"]) | set(after["jobs"])):
        b, a = before["jobs"].get(job), after["jobs"].get(job)
        if focus and job not in focus:
            continue
        # A job that crashes at once never records a run. That counts as failing if the other copy did record some.
        b, a = (x or {"runs": 1, "failed": 1, "rows": 0, "error": "crashed before it recorded a run"} for x in (b, a))
        failed, still = b["failed"] > 0, a["failed"] > 0
        line(f"{job}: failed runs", f"{b['failed']} of {b['runs']}" + (f" ({b['error']})" if b["error"] else ""),
             f"{a['failed']} of {a['runs']}" + (f" ({a['error']})" if a["error"] else ""), failed, not still)
        if still and not failed:
            broke.append(job)  # undoing the change caused a failure of its own
        if not failed and not still:
            low, high = sorted((b["rows"], a["rows"]))
            changed = high >= 5 and low <= high * 0.5
            line(f"{job}: rows per run", b["rows"], a["rows"], changed, changed)
    for column in sorted(set(before["nulls"]) | set(after["nulls"])):
        if focus and not any(column.startswith(f + ".") for f in focus):
            continue
        b, a = before["nulls"].get(column), after["nulls"].get(column)
        if b is not None and b >= 0.2:
            line(f"{column}: empty values", f"{b:.0%}", "no such column" if a is None else f"{a:.0%}", True, a is not None and a < 0.05)
    for column in sorted(set(before.get("middles", {})) & set(after.get("middles", {}))):
        if focus and not any(column.startswith(f + ".") for f in focus):
            continue
        low, high = sorted((before["middles"][column], after["middles"][column]))
        if low > 0 and high > 3 * low:
            line(f"{column}: middle value", before["middles"][column], after["middles"][column], True, True)
    outcome = "not reproduced" if not seen else "confirmed" if set(seen) == set(fixed) and not broke else "refuted" if not fixed else "partly confirmed"
    return {"outcome": outcome, "comparison": rows}
