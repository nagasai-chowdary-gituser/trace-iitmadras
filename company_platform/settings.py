import os
from contextlib import contextmanager
from pathlib import Path

import psycopg

try:
    import fcntl
except ImportError:  # only the Linux container needs the lock
    fcntl = None

REPO = Path(os.environ.get("PLATFORM_REPO", "/srv/platform"))
LOG_DIR = Path(os.environ.get("PLATFORM_LOG_DIR", "/var/log/platform"))
LOCK = Path("/tmp/platform-cycle.lock")
INTERVAL = int(os.environ.get("JOB_INTERVAL_SECONDS", "60"))


def admin_conn(dbname=None, **kw):
    return psycopg.connect(
        host=os.environ["DB_HOST"], dbname=dbname or os.environ["DB_NAME"],
        user=os.environ["DB_ADMIN_USER"], password=os.environ["DB_ADMIN_PASSWORD"], **kw)


@contextmanager
def cycle_lock():
    """Held while a pipeline cycle runs, so releases never land halfway through one."""
    with open(LOCK, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield
