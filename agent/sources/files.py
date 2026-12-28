"""Reading a folder of code and config, and its Git history if there is one. Shared by live and bundle sources."""
import os
import re
import subprocess

from agent.evidence import parse_time
from agent.sources.base import Unavailable

TEXT_LIMIT = 2_000_000


def matcher(pattern):
    if not pattern:
        return lambda line: True
    try:
        return re.compile(pattern[:300], re.I).search
    except re.error:
        return lambda line: pattern.lower() in line.lower()


def pick_lines(entries, total_label, since=None, until=None, order="newest", limit=60):
    """entries: (time or None, text). Filter by time, sort and cut."""
    start, stop = parse_time(since), parse_time(until)
    hits = [(at, text) for at, text in entries
            if not at or not ((start and at < start) or (stop and at > stop))]
    hits.sort(key=lambda h: (h[0] is not None, h[0].timestamp() if h[0] else 0))
    limit = max(1, min(limit or 60, 200))
    chosen = hits[:limit] if order == "oldest" else hits[-limit:]
    return "\n".join([f"{len(hits)} matching lines, showing {len(chosen)} ({order or 'newest'}). {total_label}", *(t for _, t in chosen)])


class FileTree:
    """Needs self.repo, a resolved Path."""

    def _path(self, path):
        target = (self.repo / str(path).lstrip("/")).resolve()
        if not target.is_relative_to(self.repo) or ".git" in target.relative_to(self.repo).parts:
            raise ValueError("path is outside the folder")
        return target

    def _files(self, folder=None):
        base = self._path(folder or ".")
        return [p for p in sorted(base.rglob("*")) if p.is_file() and not p.is_symlink()
                and ".git" not in p.relative_to(self.repo).parts]

    def _name(self, path):
        return path.relative_to(self.repo).as_posix()

    def list_files(self, folder=None):
        return "\n".join(f"{self._name(p)} ({p.stat().st_size} bytes)" for p in self._files(folder)[:300])

    def read_file(self, path, start=1, end=None):
        target = self._path(path)
        if not target.is_file():
            raise ValueError(f"no such file: {path}")
        lines = target.read_text(encoding="utf-8-sig", errors="replace")[:TEXT_LIMIT].splitlines()
        start = max(1, start or 1)
        return "\n".join(f"{path}:{n}: {line[:2000]}" for n, line in enumerate(lines[start - 1:end or None], start))

    def base(self):
        try:
            return self._git("rev-parse", "HEAD").strip()
        except (Unavailable, ValueError):
            return None

    def raw_file(self, path, base=None):
        target = self._path(path)
        if base:
            try:
                return self._git("show", f"{base}:{self._name(target)}", newline="")
            except ValueError:
                return None
        return target.read_bytes().decode("utf-8", "replace") if target.is_file() else None

    def search_code(self, pattern):
        match, hits = matcher(pattern), []
        for p in self._files():
            if p.stat().st_size > TEXT_LIMIT:
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if match(line):
                    hits.append(f"{self._name(p)}:{n}: {line.strip()[:300]}")
        return "\n".join([f"{len(hits)} matches", *hits[:100]])

    # --- Git ------------------------------------------------------------------
    def _git(self, *args, newline=None):
        if not (self.repo / ".git").exists():
            raise Unavailable("change history is not available for this incident")
        done = subprocess.run(  # bytes, because a diff needs the original line endings
            ["git", "-c", f"safe.directory={self.repo}", "-c", "core.fsmonitor=false", "--no-optional-locks", "--no-pager",
             "-C", str(self.repo), *args], capture_output=True, timeout=20,
            env={"PATH": os.environ["PATH"], "TZ": "UTC", "GIT_OPTIONAL_LOCKS": "0"})
        if done.returncode:
            raise ValueError(done.stderr.decode("utf-8", "replace").strip()[:500])
        text = done.stdout.decode("utf-8", "replace")
        return text if newline == "" else text.replace("\r\n", "\n")

    def _git_changes(self, path=None, since=None, limit=20):
        args = ["log", f"-n{max(1, min(limit or 20, 50))}", "--date=format-local:%Y-%m-%dT%H:%M:%SZ",
                "--format=%n%h %cd | %s", "--name-status"]
        if since:
            args.append(f"--since={parse_time(since).isoformat()}")
        if path:
            args += ["--", self._name(self._path(path))]
        return self._git(*args).strip()

    def _git_change(self, change):
        return self._git("show", "--no-ext-diff", "--no-textconv", "--date=format-local:%Y-%m-%dT%H:%M:%SZ",
                         "--format=commit %h%ntime %cd%nmessage %B", "--patch", change)
