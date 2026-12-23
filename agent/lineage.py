"""A directed graph of jobs and datasets, read from whatever lineage file the platform publishes."""
import json
import re


class Lineage:
    def __init__(self, edges=(), code=None):
        self.edges = {(str(a), str(b)) for a, b in edges}
        self.code = code or {}

    @classmethod
    def parse(cls, data):
        if isinstance(data, str):
            data = json.loads(data)
        edges, code = set(), {}
        if isinstance(data, dict):
            for job in data.get("jobs") or data.get("nodes") or []:
                if not isinstance(job, dict):
                    continue
                name = job.get("name") or job.get("id")
                if not name:
                    continue
                if job.get("code"):
                    code[name] = job["code"]
                for key in ("reads", "inputs", "upstream", "depends_on"):
                    edges |= {(s, name) for s in job.get(key) or [] if isinstance(s, str)}
                for key in ("writes", "outputs", "downstream"):
                    edges |= {(name, t) for t in job.get(key) or [] if isinstance(t, str)}
            for e in data.get("edges") or []:
                pair = (e.get("from") or e.get("source"), e.get("to") or e.get("target")) if isinstance(e, dict) else tuple(e[:2])
                if len(pair) == 2 and all(pair):
                    edges.add(pair)
        return cls(edges, code)

    @property
    def nodes(self):
        return sorted({n for e in self.edges for n in e})

    def find(self, name):
        """Match a component name to a node, or None. "a / b" is read as a list, first match wins."""
        for part in re.split(r"\s*[/,&]\s+|\s+and\s+", str(name or "")):
            node = self._match(part)
            if node:
                return node
        return None

    def _match(self, name):
        wanted = str(name).lower().strip()
        nodes = self.nodes
        for test in (lambda n: n.lower() == wanted,
                     lambda n: str(self.code.get(n, "")).lower() == wanted,
                     lambda n: n.lower().split(".")[-1] == wanted.split(".")[-1]):
            hits = [n for n in nodes if test(n)]
            if hits:
                return hits[0]
        return None

    def reach(self, node, direction):
        step = {}
        for a, b in self.edges:
            step.setdefault(a if direction == "downstream" else b, []).append(b if direction == "downstream" else a)
        found, queue = [], [(node, 0)]
        seen = {node}
        while queue:
            current, depth = queue.pop(0)
            for n in sorted(step.get(current, [])):
                if n not in seen:
                    seen.add(n)
                    found.append((n, depth + 1))
                    queue.append((n, depth + 1))
        return found

    def path(self, start, end):
        """The shortest route from start down to end, or None."""
        queue, seen = [[start]], {start}
        while queue:
            route = queue.pop(0)
            if route[-1] == end:
                return route
            for a, b in sorted(self.edges):
                if a == route[-1] and b not in seen:
                    seen.add(b)
                    queue.append([*route, b])
        return None

    def describe(self, name=None):
        if not self.edges:
            return "No lineage is available."
        if name:
            node = self.find(name)
            if not node:
                return f"{name} is not in the lineage. Known nodes: {', '.join(self.nodes)}"
            lines = [f"node: {node}" + (f" (code: {self.code[node]})" if node in self.code else "")]
            for d in ("upstream", "downstream"):
                hits = self.reach(node, d)
                lines.append(f"{d}, nearest first: " + (", ".join(f"{n} (distance {k})" for n, k in hits) or "none"))
            return "\n".join(lines)
        return "\n".join(f"{a} -> {b}" for a, b in sorted(self.edges)) + "\n" + "\n".join(
            f"code for {k}: {v}" for k, v in sorted(self.code.items()))
