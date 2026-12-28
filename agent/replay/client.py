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


def judge_fix(result, focus=None):
    """Did the proposed fix work in the copy, and can it be undone? Decided in code, from measurements only.

    works: every problem seen in the copy is gone, nothing new broke and no damaged data is left.
    partly works: some of it is still there. does not work: all of it is. causes a new problem: something else broke.
    not reproduced: the copy never showed the problem, so the test proves nothing.
    """
    healthy, broken, fixed = result.get("healthy") or {}, result["broken"], result["fixed"]
    rows, open_, cured, new, left = [], [], [], [], []

    def about(name):
        return not focus or any(name == f or name.startswith(f + ".") for f in focus)

    def line(what, was, bad, now, still, name):
        before = "" if was is None else was
        if bad and about(name):
            rows.append({"what": what, "healthy": before, "problem": bad if isinstance(bad, str) else str(bad), "fixed": str(now), "ok": not still})
            (open_ if still else cured).append(what)
        elif still and not bad:
            rows.append({"what": what, "healthy": before, "problem": "no problem", "fixed": str(now), "ok": False})
            new.append(what)

    def runs(j):
        return f"{j['failed']} of {j['runs']} runs failed" + (f" ({j['error']})" if j["error"] and j["failed"] else "")

    crashed = {"runs": 1, "failed": 1, "rows": 0, "last_failed": True, "error": "crashed before it recorded a run"}
    for job in sorted(set(healthy.get("jobs", {})) | set(broken["jobs"]) | set(fixed["jobs"])):
        h, b, f = healthy.get("jobs", {}).get(job), broken["jobs"].get(job, crashed), fixed["jobs"].get(job, crashed)
        if h and h["last_failed"] and f["last_failed"]:
            continue  # it already failed before this change, so it is another problem
        line(f"{job}: runs", runs(h) if h else None, runs(b) if b["failed"] else "", runs(f), f["last_failed"], job)
        if h and h["rows"] >= 5 and not b["last_failed"] and not f["last_failed"]:
            usual = h["rows"]
            bad = b["rows"] <= usual * 0.5 or b["rows"] > usual * 3
            line(f"{job}: rows in the last run", usual, str(b["rows"]) if bad else "", f["rows"], f["rows"] <= usual * 0.5 or f["rows"] > usual * 3, job)

    def percent(value):
        return "no such column" if value is None else f"{value:.0%}"

    for column in sorted(set(broken["new_empty"]) | set(fixed["new_empty"])):
        usual = (healthy.get("new_empty") or {}).get(column) or 0
        b, f, kept = broken["new_empty"].get(column), fixed["new_empty"].get(column), fixed["stored_empty"].get(column)
        bad = b is not None and b >= usual + 0.2
        still = f is not None and f >= usual + 0.05 if bad else f is not None and f >= usual + 0.2 and column in broken["new_empty"]
        line(f"{column}: empty values in new rows", percent(usual) if healthy else None, percent(b) if bad else "", percent(f), still, column)
        if bad and about(column) and kept is not None and kept >= usual + 0.05:
            left.append(f"{column}: {kept:.0%} of all stored rows are still empty")
    for column in sorted(set(healthy.get("middles", {})) & set(broken["middles"]) & set(fixed["middles"])):
        by_run = [abs(v) for v in healthy.get("middle_by_run", {}).get(column, []) if v]
        if by_run and max(by_run) > 1.3 * min(by_run):
            continue  # it moves from run to run even when all is well, for example a running total
        usual, b, f, kept = healthy["middles"][column][0], broken["middles"][column][0], *fixed["middles"][column]

        def odd(value):
            return bool(usual and value is not None and (min(abs(usual), abs(value)) * 3 < max(abs(usual), abs(value)) or usual * value < 0))
        line(f"{column}: middle value of new rows", usual, str(b) if odd(b) else "", f, odd(f), column)
        if odd(b) and about(column) and odd(kept):
            left.append(f"{column}: the middle value of all stored rows is still {kept}")
    for table, n in result.get("lost_rows", {}).items():
        line(f"{table}: rows lost by the change", 0, str(n["lost"]), max(0, n["lost"] - n["restored"]), n["restored"] < 0.95 * n["lost"], table)

    checks = [{"before": b, "after": a, "passed": a.lower() in ("true", "t")} for b, a in
              zip(result.get("checks_before", []), result.get("checks_after", []))]
    seen = open_ + cured
    if new:
        outcome = "causes a new problem"
    elif not seen:
        outcome = "not reproduced"
    elif not cured:
        outcome = "does not work"
    else:
        outcome = "partly works" if open_ or left else "works"
    undone = result["rollback"]
    missing = undone["not_restored"] + [x for x in undone.get("later", []) if x not in undone["not_restored"]]
    return {"outcome": outcome, "comparison": rows, "left_behind": left, "new_problems": new, "checks": checks,
            "rollback": {"outcome": "not fully restored" if missing else "restored, except stored data" if undone["data_not_restored"] else "restored",
                         "not_restored": missing, "data_not_restored": undone["data_not_restored"]}}
