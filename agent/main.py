"""Command line entry point, used inside the agent container."""
import argparse
import json
import sys
from pathlib import Path

import yaml

from agent.investigator import Investigation
from agent.masking import Masker
from agent.sources.bundle import BundleSource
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
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--signal", help="alert file with the symptom, or - for standard input; investigates the live platform")
    group.add_argument("--bundle", help="folder with any mix of logs, job history, schema, config, code and changes")
    options = parser.parse_args()
    config = yaml.safe_load(CONFIG.read_text())
    if options.bundle:
        folder = Path(options.bundle)
        if not folder.is_dir():
            sys.exit(f"{folder} is not a folder. In Docker, put bundles in ./incidents and use incidents/<name>.")
        limits = config["limits"]
        signal = BundleSource(folder, Masker(), limits).alert()
        result = Investigation(signal, lambda masker, limits: BundleSource(folder, masker, limits), config).run()
    else:
        result = Investigation(read_signal(options.signal),
                               lambda masker, limits: LiveSource(config["platform"], masker, limits), config).run()
    print(f"{result['diagnosis']['verdict']}: {result['diagnosis']['title']}")
    print(f"confidence: {result['confidence']['score']:.0%} ({result['confidence']['level']})")
    print(f"report: reports/{result['id']}/diagnosis.md")
    if result["error"]:
        sys.exit(f"The investigation stopped early: {result['error']}")


if __name__ == "__main__":
    main()
