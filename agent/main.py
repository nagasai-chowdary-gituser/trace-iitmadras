"""Command line entry point, used inside the agent container."""
import argparse
import json
import sys
from pathlib import Path

import yaml

from agent.investigator import Investigation
from agent.sources.live import LiveSource

CONFIG = Path(__file__).parent / "config" / "agent.yaml"


def read_signal(path):
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"symptom": text.strip()}
    return data if isinstance(data, dict) else {"alerts": data}


def main():
    parser = argparse.ArgumentParser(description="Investigate one incident, read-only.")
    parser.add_argument("--signal", required=True, help="alert file with the symptom, or - for standard input")
    options = parser.parse_args()
    config = yaml.safe_load(CONFIG.read_text())
    result = Investigation(read_signal(options.signal),
                           lambda masker, limits: LiveSource(config["platform"], masker, limits), config).run()
    print(f"{result['diagnosis']['verdict']}: {result['diagnosis']['title']}")
    print(f"confidence: {result['confidence']['score']:.0%} ({result['confidence']['level']})")
    print(f"report: reports/{result['id']}/diagnosis.md")
    if result["error"]:
        sys.exit(f"The investigation stopped early: {result['error']}")


if __name__ == "__main__":
    main()
