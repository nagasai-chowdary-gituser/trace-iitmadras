"""python investigate.py --signal alert.json

Inside the agent container this runs the investigation. On the host it only passes the request to that
container, because the platform's logs and Git history live in Docker volumes.
"""
import os
import subprocess
import sys
from pathlib import Path


def forward():
    args, stdin = sys.argv[1:], None
    if "--signal" in args[:-1]:
        i = args.index("--signal") + 1
        if args[i] != "-":
            stdin = Path(args[i]).read_bytes()
            args[i] = "-"
    command = ["docker", "compose", "exec", "-T", "agent", "python", "investigate.py", *args]
    sys.exit(subprocess.run(command, input=stdin, cwd=Path(__file__).resolve().parent).returncode)


if __name__ == "__main__":
    if os.environ.get("INSIDE_AGENT_CONTAINER"):
        from agent.main import main
        main()
    else:
        forward()
