import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from agent.masking import Masker
from agent.replay.client import judge
from agent.sources.live import LiveSource

START = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
def platform(tmp_path):
    """One commit a minute, and a statement 30 seconds after each."""
    def git(*args, at=START):
        env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "GIT_AUTHOR_DATE": at.isoformat(), "GIT_COMMITTER_DATE": at.isoformat()}
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *args], cwd=tmp_path, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    commits, statements = [], []
    for n in range(4):
        at = START + timedelta(minutes=n)
        (tmp_path / "f.txt").write_text(str(n))
        git("add", "f.txt")
        git("commit", "-qm", f"change {n}", at=at)
        commits.append(git("rev-parse", "HEAD"))
        statements.append((at + timedelta(seconds=30), "admin", f"GRANT SELECT ON t{n} TO x"))
    source = LiveSource({"repo": str(tmp_path), "logs": str(tmp_path)}, Masker(), {})
    source._database_changes = lambda since=None: statements
    return source, commits


def test_the_copy_is_taken_from_the_moment_of_the_alert(platform):
    source, commits = platform
    plan = source.replay_plan(commits[1], "2030-01-01T12:02:10Z")
    assert plan["undo"] == {"commit": commits[1]} and plan["state"] == commits[2]
    assert [s["statement"][-6:-5] for s in plan["statements"]] == ["0", "1"]
    plan = source.replay_plan("GRANT SELECT ON t1 TO x", "2030-01-01T12:02:10Z")
    assert plan["undo"] == {"statement": 1} and len(plan["statements"]) == 2


def test_a_suspect_newer_than_the_alert_is_replayed_on_the_current_state(platform):
    source, commits = platform
    assert "state" not in source.replay_plan(commits[3], "2030-01-01T12:02:10Z")
    assert "state" not in source.replay_plan(commits[1])
    assert source.replay_plan("deadbeef", "2030-01-01T12:02:10Z") is None


def run(failed=0, rows=40, nulls=0.0):
    return {"jobs": {"a": {"runs": 2, "failed": failed, "rows": rows, "error": None}}, "nulls": {"t.c": nulls}}


@pytest.mark.parametrize("before, after, outcome", [
    (run(failed=2), run(), "confirmed"), (run(failed=2), run(failed=2), "refuted"), (run(), run(), "not reproduced"),
    (run(nulls=1.0), run(), "confirmed"), (run(rows=9), run(), "confirmed"), (run(failed=2, nulls=1.0), run(nulls=1.0), "partly confirmed"),
    (run(rows=9), run(failed=2), "not reproduced"),
    ({**run(), "middles": {"t.x": 3000}}, {**run(), "middles": {"t.x": 30}}, "confirmed"),
    ({**run(), "middles": {"t.x": 31}}, {**run(), "middles": {"t.x": 30}}, "not reproduced"),
    ({"jobs": {}, "nulls": {}}, run(), "confirmed")])  # crashed before it could record a run
def test_the_replay_is_judged_in_code(before, after, outcome):
    assert judge(before, after, None)["outcome"] == outcome
