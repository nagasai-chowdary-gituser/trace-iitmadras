"""Starts everything in the company-app container: vendor API, scheduler, control page."""
import subprocess
import sys
import time

from company_platform import bootstrap


def main():
    bootstrap.run()
    commands = [
        [sys.executable, "-m", "uvicorn", "company_platform.mock_payment_api:app",
         "--host", "127.0.0.1", "--port", "4100", "--log-level", "warning"],
        [sys.executable, "-m", "company_platform.scheduler"],
        [sys.executable, "-m", "uvicorn", "fault_injector.app:app",
         "--host", "0.0.0.0", "--port", "4000", "--log-level", "warning"],
    ]
    children = [subprocess.Popen(c) for c in commands]
    try:
        while all(c.poll() is None for c in children):
            time.sleep(1)
    finally:
        for c in children:
            c.terminate()
    sys.exit(1)


if __name__ == "__main__":
    main()
