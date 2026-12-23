"""Blind test: breaks the platform or hands over a bundle, lets the agent work, then marks its answer.

    python tests/blind_test/run.py                     every case, once
    python tests/blind_test/run.py a c bundle-02       chosen cases
    python tests/blind_test/run.py --rounds 3 a b      chosen cases, several times

Runs on the host with the standard library only. The platform must be running. Every live case starts from a full
reset. The agent never sees this folder. Bundles run at the same time as the live cases.
A wrong diagnosis with confidence of 60% or more counts as a serious failure.
"""
import json
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPORTS = ROOT / "reports"
CONTROLS = "http://localhost:4000"
CONFIDENT = 0.6
DONT_KNOW = "inconclusive"


def docker(*args, timeout=900):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def post(path):
    with urllib.request.urlopen(urllib.request.Request(CONTROLS + path, method="POST"), timeout=120) as reply:
        return json.load(reply)


def read(path):
    for _ in range(10):  # the file may be in the middle of being replaced
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.2)
    return {}


def wait(test, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.5)
    return None


def commit_id(message):
    found = docker("exec", "-T", "company-app", "git", "-C", "/srv/platform", "log", "--format=%H", "-1", f"--grep={message}")
    return found.stdout.strip()


def mark(case, expected, report, guilty=None, detected=None, note=""):
    d, usage = report["diagnosis"], report["usage"]
    cause = d["root_cause"] or {}
    said = " ".join(str(cause.get(k) or "") for k in ("statement", "component", "change_ref"))
    problems = []
    if d["verdict"] not in expected["verdict"]:
        problems.append(f"verdict is {d['verdict']}")
    problems += [f"cause does not mention /{p}/" for p in expected["cause"] if not re.search(p, said, re.I)]
    problems += [f"cause repeats /{p}/" for p in expected.get("never", []) if re.search(p, said, re.I)]
    if guilty and not any(guilty.startswith(x) for x in re.findall(r"\b[0-9a-f]{7,40}\b", said)):
        problems.append(f"guilty commit {guilty[:7]} is not named")
    score, correct = report["confidence"]["score"], not problems
    outcome = "correct" if correct else "no answer" if d["verdict"] == DONT_KNOW else "SERIOUS FAILURE" if score >= CONFIDENT else "wrong"
    return {"case": case, "expected": expected["expected"], "verdict": d["verdict"], "answer": cause.get("statement") or d["summary"],
            "outcome": outcome, "problems": problems, "confidence": score, "seconds": usage["seconds"], "tool_calls": usage["tool_calls"],
            "doubter_tool_calls": usage["doubter_tool_calls"], "tokens": usage["total_tokens"], "replay": (report.get("replay") or {}).get("outcome"),
            "detected_after_seconds": detected, "report": report["id"], "error": report["error"], "note": note}


def failed(case, expected, why):
    return {"case": case, "expected": expected["expected"], "verdict": None, "answer": why, "outcome": "wrong", "problems": [why],
            "confidence": 0, "seconds": 0, "tool_calls": 0, "doubter_tool_calls": 0, "tokens": 0, "replay": None,
            "detected_after_seconds": None, "report": None, "error": why, "note": ""}


def incidents():
    return read(REPORTS / ".watcher" / "state.json").get("incidents", [])


def finished(number):
    """The watcher's nth incident, once its report is written."""
    found = incidents()
    return found[number] if len(found) > number and found[number]["investigated"] and found[number].get("report") else None


def live(case, expected, every):
    post("/reset")
    # Let the healthy platform run first. Anything reported now is a false alert.
    time.sleep(3 * every + 10)
    early = [i["signal"]["id"] for i in incidents()]
    if early:
        return [failed(case, expected[case], f"false alert before anything was broken: {early}")]
    results, broken, detected = [], {}, {}
    for n, fault in enumerate(expected[case]["break"]):
        if n:  # long enough after the first that it is clearly a new problem
            time.sleep(2 * every + 15)
        broken[fault] = time.time()
        post(f"/faults/{fault}/break")
        if not wait(lambda: len(incidents()) > n, 6 * every + 30):
            results.append(failed(fault if n else case, expected[fault], "the watcher did not open an incident"))
            break
        detected[fault] = round(time.time() - broken[fault], 1)
    for n, fault in enumerate(detected):
        done = wait(lambda: finished(n), 900)
        name = case if len(expected[case]["break"]) == 1 else f"{case} ({fault})"
        if not done:
            results.append(failed(name, expected[fault], "no report within 15 minutes"))
            continue
        report = read(REPORTS / done["report"] / "diagnosis.json")
        message = expected[fault].get("commit")
        extra = len(incidents()) - len(detected)
        results.append(mark(name, expected[fault], report, commit_id(message) if message else None, detected[fault],
                            f"{extra} extra incident(s) opened" if extra > 0 else ""))
    return results


def bundle(case, expected):
    run = docker("run", "--rm", "--no-deps", "-T", "agent", "python", "investigate.py", "--bundle", f"incidents/{case}")
    named = re.search(r"report: reports/(\S+)/", run.stdout)
    if not named:
        return [failed(case, expected[case], "no report: " + (run.stderr or run.stdout).strip()[-200:])]
    return [mark(case, expected[case], read(REPORTS / named[1] / "diagnosis.json"))]


def show(r):
    print(f"{r['case']}: {r['outcome']}, {r['confidence']:.0%}, {r['seconds']:.0f} s, {r['tool_calls']}+{r['doubter_tool_calls']} calls"
          + (f", replay {r['replay']}" if r["replay"] else "") + (f"  {r['problems']}" if r["problems"] else "")
          + (f"  ({r['note']})" if r["note"] else "") + f"\n    {r['answer']}", flush=True)


def table(results):
    cell = lambda x: str(x).replace("|", "\\|").replace("\n", " ")
    lines = ["| Incident | Expected cause | Agent's answer | Result | Confidence | Time | Tool calls (agent + doubter) | Replay |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append("| " + " | ".join(map(cell, [
            r["case"], r["expected"], r["answer"], r["outcome"], f"{r['confidence']:.0%}", f"{r['seconds']:.0f} s",
            f"{r['tool_calls']} + {r['doubter_tool_calls']}", r["replay"] or "not run"])) + " |")
    return "\n".join(lines)


def main():
    args, rounds = sys.argv[1:], 1
    if "--rounds" in args:
        i = args.index("--rounds")
        rounds = int(args[i + 1])
        del args[i:i + 2]
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    expected.pop("_note")
    cases = args or list(expected)
    if unknown := set(cases) - set(expected):
        sys.exit(f"unknown cases: {', '.join(sorted(unknown))}")
    results = []
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(bundle, c, expected) for c in cases if "break" not in expected[c]]
        for _ in range(rounds):
            for case in (c for c in cases if "break" in expected[c]):
                every = read(REPORTS / ".watcher" / "state.json").get("watching", {}).get("job_interval_seconds") or 60
                for r in live(case, expected, every):
                    show(r)
                    results.append(r)
        for job in jobs:
            for r in job.result():
                show(r)
                results.append(r)
    count = {o: sum(r["outcome"] == o for r in results) for o in ("correct", "no answer", "wrong", "SERIOUS FAILURE")}
    wrong = [r for r in results if r["outcome"] in ("wrong", "SERIOUS FAILURE")]
    summary = (f"{count['correct']} of {len(results)} correct, {count['no answer']} without an answer, {len(wrong)} wrong, "
               f"{count['SERIOUS FAILURE']} wrong with confidence of {CONFIDENT:.0%} or more."
               + "".join(f"\n- Wrong: {r['case']}, confidence {r['confidence']:.0%}: {'; '.join(r['problems'])}" for r in wrong))
    folder = REPORTS / "blind-test"
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    (folder / f"{name}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    (folder / f"{name}.md").write_text(f"# Blind test {name} UTC\n\n{summary}\n\n{table(results)}\n", encoding="utf-8")
    print(f"\n{summary}\nSaved in reports/blind-test/{name}.md")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
