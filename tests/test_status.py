import json
from concurrent.futures import ThreadPoolExecutor

from agent.status import set_status


def test_many_investigations_can_write_the_status_at_once(tmp_path):
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(lambda n: set_status(tmp_path, "INVESTIGATING", f"case-{n}"), range(300)))
    assert json.loads((tmp_path / "status.json").read_text())["incident"].startswith("case-")
    assert [p.name for p in tmp_path.iterdir()] == ["status.json"]


def test_a_status_that_cannot_be_written_does_not_raise(tmp_path):
    set_status(tmp_path / "missing", "DONE")
