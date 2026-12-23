"""python investigate.py --signal alert.json     investigate the live platform
python investigate.py --bundle <folder>       investigate a folder of files

Inside the agent container this runs the investigation. On the host it only passes the request to Docker, because
the platform's logs and Git history live in Docker volumes. Python on the host is optional; the README shows the
plain docker commands.
"""
import os
import subprocess
import sys
from pathlib import Path


def forward():
    args, stdin, command = sys.argv[1:], None, ["docker", "compose", "exec", "-T", "agent"]
    if "--signal" in args[:-1]:
        i = args.index("--signal") + 1
        if args[i] != "-":
            stdin = Path(args[i]).read_bytes()
            args[i] = "-"
    if "--bundle" in args[:-1]:
        i = args.index("--bundle") + 1
        folder = Path(args[i]).resolve()
        if not folder.is_dir():
            sys.exit(f"{folder} is not a folder")
        inside = f"/bundles/{folder.name}"
        command = ["docker", "compose", "run", "--rm", "--no-deps", "-T", "-v", f"{folder}:{inside}:ro", "agent"]
        args[i] = inside
    sys.exit(subprocess.run([*command, "python", "investigate.py", *args], input=stdin,
                            cwd=Path(__file__).resolve().parent).returncode)


if __name__ == "__main__":
    if os.environ.get("INSIDE_AGENT_CONTAINER"):
        from agent.main import main
        main()
    else:
        forward()
