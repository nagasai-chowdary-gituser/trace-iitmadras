"""Investigation tools offered to the model. All are read-only and all return numbered evidence."""
import json

from agent.sources.base import Unavailable


def spec(name, description, properties, required=()):
    """Strict schemas need every field listed, so optional ones are nullable."""
    props = {}
    for key, value in properties.items():
        value = dict(value)
        if key not in required and isinstance(value.get("type"), str):
            value["type"] = [value["type"], "null"]
            if "enum" in value:
                value["enum"] = [*value["enum"], None]
        props[key] = value
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}}


S, I = {"type": "string"}, {"type": "integer"}
TIME = {"type": "string", "description": "ISO 8601, UTC"}

# name -> (evidence kind, source method, specification)
TOOLS = {
    "search_logs": ("logs", "search_logs", spec(
        "search_logs", "Search log lines. pattern is a regular expression. order=oldest finds when something first appeared.",
        {"pattern": S, "level": S, "service": S, "since": TIME, "until": TIME,
         "order": {"type": "string", "enum": ["newest", "oldest"]}, "limit": I})),
    "get_job_history": ("job_history", "job_history", spec(
        "get_job_history", "Recent job runs, newest first, with status, row counts and errors.",
        {"job": S, "status": S, "since": TIME, "until": TIME, "limit": I})),
    "run_sql": ("data", "sql", spec(
        "run_sql", "Run one read-only SQL statement. Prefer aggregates over raw rows.", {"query": S}, ["query"])),
    "get_schema": ("schema", "schema", spec(
        "get_schema", "Tables, columns, types and access grants. Leave name empty for everything.", {"name": S})),
    "list_files": ("code", "list_files", spec("list_files", "List code and config files.", {"folder": S})),
    "read_file": ("code", "read_file", spec(
        "read_file", "Read a code or config file, with line numbers.", {"path": S, "start": I, "end": I}, ["path"])),
    "search_code": ("code", "search_code", spec(
        "search_code", "Search code and config with a regular expression.", {"pattern": S}, ["pattern"])),
    "list_changes": ("change", "list_changes", spec(
        "list_changes", "Change history with times and touched files, newest first.", {"path": S, "since": TIME, "limit": I})),
    "show_change": ("change", "show_change", spec(
        "show_change", "The full content of one change.", {"change": S}, ["change"])),
    "get_lineage": ("lineage", "lineage", spec(
        "get_lineage", "What feeds a job or dataset and what depends on it. Leave name empty for the whole graph.", {"name": S})),
}
SPECS = [t[2] for t in TOOLS.values()]


def call(source, evidence, name, args):
    """Run one tool. Failures are evidence too: a refused query or a missing file can matter."""
    kind, method, _ = TOOLS[name]
    args = {k: v for k, v in args.items() if v is not None}
    try:
        if name == "get_lineage":
            content = source.lineage().describe(args.get("name"))
        else:
            content = getattr(source, method)(**args)
        ok = True
    except Unavailable as exc:
        content, ok = f"UNAVAILABLE: {exc}", False
    except Exception as exc:  # the model sees the reason and can adjust
        content, ok = f"ERROR: {type(exc).__name__}: {exc}", False
    return evidence.add(name, args, kind, content, ok)


def cache_key(name, args):
    return name + json.dumps({k: v for k, v in args.items() if v is not None}, sort_keys=True)
