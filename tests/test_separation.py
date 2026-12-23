"""The agent stands alone: no imports from the platform, no knowledge of it in code, no way to write to it."""
import ast
import re

import pytest
import yaml

from conftest import ROOT

AGENT = [p for p in (ROOT / "agent").rglob("*") if p.suffix in (".py", ".md")]


def imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module.split(".")[0]


@pytest.mark.parametrize("folder, forbidden", [
    ("agent", {"company_platform", "fault_injector", "console"}), ("console", {"company_platform", "fault_injector"}),
    ("company_platform", {"agent", "fault_injector", "console"}), ("fault_injector", {"agent", "console"})])
def test_folders_do_not_import_each_other(folder, forbidden):
    found = {(p.name, m) for p in (ROOT / folder).rglob("*.py") for m in imports(p)}
    assert not [(name, m) for name, m in found if m in forbidden]


def test_agent_code_and_prompts_do_not_name_the_platform():
    words = r"\b(?:payments?|shipments?|delivery_dashboard|total_amount|batch_size|premium|parcels?|holiday|calendar|429|svc_\w+)\b"
    hits = [(p.name, m) for p in AGENT for m in re.findall(words, p.read_text(encoding="utf-8"), re.I)]
    assert not hits


def test_agent_container_cannot_write_to_the_platform():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]
    assert "docker.sock" not in str(services)
    mounts = services["agent"]["volumes"]
    assert all(m.endswith(":ro") for m in mounts if not m.startswith("./reports"))
    assert not set(services["agent"]["networks"]) & set(services["company-app"]["networks"])
    assert not any("expected" in m or "tests" in m or "fault_injector" in m for m in mounts)


def test_agent_image_leaves_out_platform_faults_and_answers():
    text = (ROOT / "agent/Dockerfile").read_text()
    assert not re.search(r"COPY\s+(?:\.|company_platform|fault_injector|tests)", text)
