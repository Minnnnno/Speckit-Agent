"""API contracts: checks the API agent's OpenAPI files, answers as a stand-in API, and writes the request document.

Layers: the frontend calls only the experience API (EAPI). The backend behind it calls the system APIs (SAPI),
which other departments own.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

METHODS = ("get", "post", "put", "patch", "delete")
EXPERIENCE = "experience.openapi.json"
SYSTEM_FILE_RE = re.compile(r"systems/[a-z0-9-]+\.openapi\.json")
REQUEST_STATES = ["To request", "Requested", "Agreed", "Live"]


def resolve(doc: dict, node):
    """Follow local $refs. Raises KeyError if one points nowhere."""
    for _ in range(20):
        if not (isinstance(node, dict) and "$ref" in node):
            return node
        ref = node["$ref"]
        if not str(ref).startswith("#/"):
            raise KeyError(ref)
        node = doc
        for part in ref[2:].split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
    raise KeyError("circular $ref")


def operations(doc: dict):
    for path, item in (doc.get("paths") or {}).items():
        for method in METHODS:
            if isinstance(item, dict) and isinstance(item.get(method), dict):
                yield path, method, item[method]


def _refs(node):
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str):
            yield node["$ref"]
        for v in node.values():
            yield from _refs(v)
    elif isinstance(node, list):
        for v in node:
            yield from _refs(v)


def _check_doc(name: str, doc: dict) -> tuple[list[str], set[str]]:
    problems, ids = [], set()
    if not str(doc.get("openapi", "")).startswith("3."):
        problems.append(f'{name}: "openapi" must be a 3.x version')
    if not (doc.get("info") or {}).get("title"):
        problems.append(f"{name}: info.title is missing")
    for ref in sorted(set(_refs(doc))):
        try:
            resolve(doc, {"$ref": ref})
        except (KeyError, TypeError, IndexError):
            problems.append(f"{name}: {ref} points to nothing")
    for path, method, op in operations(doc):
        where, oid = f"{name}: {method.upper()} {path}", op.get("operationId")
        if not oid or oid in ids:
            problems.append(f"{where} needs its own operationId")
        ids.add(oid)
        codes = [str(c) for c in op.get("responses") or {}]
        if not any(c.startswith("2") for c in codes):
            problems.append(f"{where} has no success response")
        if not any(c.startswith("4") for c in codes):
            problems.append(f"{where} has no error response")
    if not ids:
        problems.append(f"{name} has no operations")
    return problems, ids


def check(folder: Path, reqs: dict) -> list[str]:
    """Problems for the API agent to fix."""
    docs, problems = {}, []
    try:
        index = json.loads((folder / "apis.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return [f"apis.json cannot be read: {e}"]
    files = [EXPERIENCE]
    for a in index.get("system_apis", []):
        missing = [k for k in ("id", "system", "department", "purpose", "file", "data_needed") if not a.get(k)]
        if missing:
            problems.append(f"apis.json: {a.get('id', 'a system API')} is missing {', '.join(missing)}")
        elif not SYSTEM_FILE_RE.fullmatch(a["file"]):
            problems.append(f"apis.json: {a['id']} must use a file such as systems/<name>.openapi.json")
        else:
            files.append(a["file"])
    for f in files:
        try:
            docs[f] = json.loads((folder / f).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            problems.append(f"{f} cannot be read: {e}")
    if problems:
        return problems
    ids = {}
    for f, doc in docs.items():
        found, ids[f] = _check_doc(f, doc)
        problems += found
    system_ops = {f"{a['id']}.{o}" for a in index.get("system_apis", []) for o in ids[a["file"]]}
    known = {r["id"] for r in reqs.get("requirements", [])}
    served, called = set(), set()
    for path, method, op in operations(docs[EXPERIENCE]):
        where = f"{EXPERIENCE}: {method.upper()} {path}"
        if not op.get("x-requirements"):
            problems.append(f"{where} has no x-requirements")
        for r in op.get("x-requirements", []):
            served.add(r)
            if r not in known:
                problems.append(f"{where} names unknown requirement {r}")
        for c in op.get("x-calls", []):
            called.add(c)
            if c not in system_ops:
                problems.append(f"{where} calls {c}, which no system API has")
    problems += [f"{c} is in a system API but the experience API never calls it" for c in sorted(system_ops - called)]
    skipped = {x.get("id") for x in index.get("no_api_needed", [])}
    problems += [f"{r['id']} is not served by the experience API, or listed in no_api_needed with a reason"
                 for r in reqs.get("requirements", []) if r.get("type") == "functional" and r["id"] not in served | skipped]
    return problems


def example(doc: dict, schema, depth: int = 0):
    """A made-up value that fits a schema, for when the contract gives no example."""
    s = resolve(doc, schema or {})
    for key in ("example", "default", "const"):
        if key in s:
            return s[key]
    for key in ("examples", "enum"):
        if s.get(key):
            return s[key][0]
    if depth > 6:
        return None
    if s.get("allOf"):
        parts = [example(doc, p, depth + 1) for p in s["allOf"]]
        return {k: v for p in parts if isinstance(p, dict) for k, v in p.items()}
    for key in ("oneOf", "anyOf"):
        if s.get(key):
            return example(doc, s[key][0], depth + 1)
    kind = s.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), None)
    if kind == "object" or "properties" in s:
        return {k: example(doc, v, depth + 1) for k, v in (s.get("properties") or {}).items()}
    if kind == "array":
        return [example(doc, s.get("items"), depth + 1)]
    text = {"date": "2026-01-15", "date-time": "2026-01-15T09:00:00+08:00", "uuid": "00000000-0000-4000-8000-000000000001",
            "email": "person@example.com"}.get(s.get("format"), "text")
    return {"integer": 1, "number": 1.0, "boolean": True, "string": text}.get(kind)


def stand_in(doc: dict, method: str, path: str):
    """Answer a request the way the contract says the real API would. Returns (status, body)."""
    parts = path.strip("/").split("/")
    found, path_exists = None, False
    # Exact paths win over paths with {parameters}.
    for template, item in sorted((doc.get("paths") or {}).items(), key=lambda kv: kv[0].count("{")):
        want = template.strip("/").split("/")
        if len(want) == len(parts) and all(w == p or (w.startswith("{") and p) for w, p in zip(want, parts)):
            path_exists = True
            found = item.get(method.lower())
            if found:
                break
    if not found:
        return (405, {"error": "The contract has no such method here."}) if path_exists else (404, {"error": "The contract has no such path."})
    responses = {str(k): v for k, v in (found.get("responses") or {}).items()}
    code = min((c for c in responses if c.startswith("2")), default="200")
    status = int(code) if code.isdigit() else 200
    content = resolve(doc, responses.get(code, {})).get("content") or {}
    media = next((v for k, v in content.items() if "json" in k), None)
    if media is None:
        return status, None
    if "example" in media:
        return status, media["example"]
    if media.get("examples"):
        return status, resolve(doc, next(iter(media["examples"].values()))).get("value")
    return status, example(doc, media.get("schema"))


def requests_markdown(index: dict, title: str, states: dict) -> str:
    """What to send to each department that owns a system."""
    out = [f"# API requests: {title}", "", "One section per system. The contract files are drafts of what we need. "
           "The owning department confirms the real contract.", ""]
    for a in index.get("system_apis", []):
        out += [f"## {a['id']}: {a['system']}", f"- Department to ask: {a['department']}", f"- Status: {states.get(a['id'], REQUEST_STATES[0])}",
                f"- Why we need it: {a['purpose']}", f"- Draft contract: {a['file']}", f"- Personal data: {a.get('personal_data') or 'not stated'}",
                "- Data we need:", *[f"  - {d}" for d in a["data_needed"]], "- Questions for the department:",
                *([f"  - {q}" for q in a.get("questions", [])] or ["  - None"]), ""]
    return "\n".join(out)
