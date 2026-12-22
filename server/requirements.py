"""Checks requirements.json, and writes the epics and test plan documents from it."""
from __future__ import annotations

import json
import re

SOURCE_RE = re.compile(r"input-docs/|\bdescription\b|\bclarification\b|\bproject rules\b|\bedited in the app\b", re.I)
ANSWER_RE = re.compile(r"\bC-\d+\b")
PRIORITY = {"P1": "Must have", "P2": "Should have", "P3": "Nice to have"}
FUNCTIONAL = ("functional", "data")  # what the system does; the other types (non-functional, constraint) are how well, or within what limits


def kind(r: dict) -> str:
    """FR or NFR."""
    return "FR" if r.get("type") in FUNCTIONAL else "NFR"


def check_answers(d: dict, answers: list[dict]) -> list[str]:
    """Every answer the person gave must be used, and nothing may be decided from an answer they did not give."""
    states = {a["id"]: a.get("state", "closed") for a in answers if a.get("id")}
    if not states:
        return []
    problems = []
    for r in d.get("requirements", []):
        cited = ANSWER_RE.findall(str(r.get("source") or ""))
        for c in cited:
            if c not in states:
                problems.append(f"{r.get('id')} names answer {c}, which does not exist")
        if r.get("status") == "decided" and cited and not any(states.get(c) == "closed" for c in cited) and not re.search(r"input-docs/|description|project rules|edited in the app", str(r["source"]), re.I):
            problems.append(f"{r.get('id')} is marked decided, but the person has not decided it ({', '.join(cited)})")
    used = set(ANSWER_RE.findall(json.dumps({k: v for k, v in d.items() if k != "feature"})))
    problems += [f"Your answer {c} is not used anywhere" for c, s in states.items() if s == "closed" and c not in used]
    return problems


def check_sources(requirements: list[dict], documents: set[str]) -> list[str]:
    """A decided requirement must name a real source. spec.md does not count, because Claude wrote it."""
    problems = []
    for r in requirements:
        source = str(r.get("source") or "")
        if r.get("status") == "decided" and (not SOURCE_RE.search(source) or re.search(r"assum|accepted automatically", source, re.I)):
            problems.append(f"{r.get('id')} is marked decided but has no source. Treat it as an assumption.")
        if "input-docs/" in source and not any(f"input-docs/{name}" in source for name in documents):
            problems.append(f"{r.get('id')} names a document that was not uploaded")
    return problems


def check_epics(d: dict) -> list[str]:
    """Every user story belongs to one epic, and an epic groups several stories."""
    epics = {e.get("id") for e in d.get("epics", [])}
    used = [u.get("epic") for u in d.get("user_stories", [])]
    return ([f"{u.get('id')} is not in an epic" for u in d.get("user_stories", []) if u.get("epic") not in epics]
            + [f"{e} has no user stories" for e in sorted(epics - set(used), key=str)]
            + [f"{e} has only one user story. Split the story if it holds two goals, or join the epic with a related one"
               for e in sorted(epics, key=str) if used.count(e) == 1 and len(used) > 1])


def check_tests(d: dict, req_ids: set) -> list[str]:
    """Every acceptance criterion has a test before any code is written."""
    criteria = {(u.get("id"), n) for u in d.get("user_stories", []) for n in range(1, len(u.get("acceptance_criteria", [])) + 1)}
    problems, covered, ids = [], set(), set()
    for t in d.get("test_plan", []):
        if t.get("id") in ids:
            problems.append(f"{t.get('id')} is used for two tests")
        ids.add(t.get("id"))
        for r in t.get("requirements", []):
            if r not in req_ids:
                problems.append(f"{t.get('id')} points to unknown requirement {r}")
        if t.get("story"):
            key = (t["story"], t.get("criterion"))
            if key in criteria:
                covered.add(key)
            else:
                problems.append(f"{t.get('id')} points to a criterion that does not exist ({t['story']}, criterion {t.get('criterion')})")
    return problems + [f"{u} criterion {n} has no test" for u, n in sorted(criteria - covered)]


def check_requirements(d: dict, documents: set[str], answers: list[dict]) -> dict:
    problems = check_sources(d.get("requirements", []), documents) + check_answers(d, answers)
    for key in ("feature", "actors", "epics", "requirements", "user_stories", "technical_stories", "test_plan", "assumptions", "open_questions"):
        if key not in d:
            problems.append(f"Missing key: {key}")
    req_ids = {r.get("id") for r in d.get("requirements", [])}
    us_ids = {u.get("id") for u in d.get("user_stories", [])}
    ts_ids = {t.get("id") for t in d.get("technical_stories", [])}
    if not any(r.get("type") == "non-functional" for r in d.get("requirements", [])):
        problems.append("There are no non-functional requirements")
    problems += check_epics(d) + check_tests(d, req_ids)
    for u in d.get("user_stories", []):
        for r in u.get("requirements", []):
            if r not in req_ids:
                problems.append(f"{u.get('id')} points to unknown requirement {r}")
        if not u.get("acceptance_criteria"):
            problems.append(f"{u.get('id')} has no acceptance criteria")
    covered = set()
    for t in d.get("technical_stories", []):
        for r in t.get("requirements", []):
            if r not in req_ids:
                problems.append(f"{t.get('id')} points to unknown requirement {r}")
        for u in t.get("user_stories", []):
            if u not in us_ids:
                problems.append(f"{t.get('id')} points to unknown user story {u}")
            covered.add(u)
        for dep in t.get("depends_on", []):
            if dep not in ts_ids:
                problems.append(f"{t.get('id')} depends on unknown {dep}")
    for u in sorted(us_ids - covered, key=str):
        problems.append(f"{u} has no technical story")
    return {"ok": not problems, "problems": problems,
            "counts": {"epics": len(d.get("epics", [])), "requirements": len(req_ids), "user_stories": len(us_ids),
                       "technical_stories": len(ts_ids), "tests": len(d.get("test_plan", [])),
                       "open_questions": len(d.get("open_questions", [])), "assumptions": len(d.get("assumptions", []))}}


def epics_markdown(d: dict) -> str:
    """For management: what the product does, by feature, without the detail."""
    stories = {u["id"]: u for u in d.get("user_stories", [])}
    out = [f"# Epics: {d['feature']['title']}", "", d["feature"].get("summary", ""), ""]
    for e in d.get("epics", []):
        mine = [u for u in stories.values() if u.get("epic") == e["id"]]
        out += [f"## {e['id']}: {e['name']}", f"- Priority: {PRIORITY.get(e.get('priority'), e.get('priority'))}", f"- What it does: {e.get('summary')}",
                f"- Why it matters: {e.get('business_value')}", "- User stories:", *[f"  - {u['id']}: {u['title']}" for u in mine], ""]
    return "\n".join(out)


def tests_markdown(d: dict) -> str:
    """Written before the code: each test fails until the feature works."""
    stories = {u["id"]: u for u in d.get("user_stories", [])}
    out = [f"# Test plan: {d['feature']['title']}", "", "Write each test first, see it fail, then write the code that makes it pass.", ""]
    for group in [*stories, None]:
        tests = [t for t in d.get("test_plan", []) if (t.get("story") or None) == group]
        if not tests:
            continue
        out += [f"## {group}: {stories[group]['title']}" if group else "## Quality and whole-system tests", ""]
        for t in tests:
            out += [f"### {t['id']}: {t['title']}", f"- Level: {t.get('level')}", f"- Requirements: {', '.join(t.get('requirements', [])) or 'none'}"]
            n = t.get("criterion")
            if group and isinstance(n, int) and 0 < n <= len(stories[group]["acceptance_criteria"]):
                out.append(f"- Proves: {stories[group]['acceptance_criteria'][n - 1]}")
            out += [f"- Test data: {t.get('data') or 'none'}", f"- Expected: {t.get('expected')}", ""]
    return "\n".join(out)


# --------------------------------------------------------------------------- edits that people make in the app

STORY_PRIORITIES = ("P1", "P2", "P3")
REQ_TYPES = ("functional", "data", "non-functional", "constraint")
REQ_PRIORITIES = ("must", "should", "could")
REQ_STATUSES = ("decided", "assumption", "open")


def _text(v, limit: int, what: str, empty_ok: bool = False) -> str:
    t = " ".join(str(v or "").split())[:limit]
    if not t and not empty_ok:
        raise ValueError(f"Enter {what}.")
    return t


def _lines(v, what: str) -> list[str]:
    items = [_text(x, 600, what) for x in (v if isinstance(v, list) else str(v or "").splitlines()) if str(x).strip()]
    if not items:
        raise ValueError(f"Add at least one {what}.")
    return items[:30]


def _next_id(existing: list[str], prefix: str) -> str:
    nums = [int(m.group(1)) for i in existing for m in [re.fullmatch(re.escape(prefix) + r"-(\d+)", i)] if m]
    width = max([len(i.split("-")[-1]) for i in existing if i.startswith(prefix + "-")] or [3 if prefix != "US" else 1])
    return f"{prefix}-{str(max(nums, default=0) + 1).zfill(width)}"


def edit(d: dict, body: dict, by: str, today: str) -> tuple[dict, str]:
    """Change, add or remove one user story or requirement. Returns the new requirements and what changed, in words.
    IDs never change, and the ID of something removed is never used again."""
    d = json.loads(json.dumps(d))  # a copy, so nothing changes if a check fails
    kind, item, remove = body.get("kind"), body.get("item") or {}, bool(body.get("remove"))
    stamp = f"edited in the app by {by} on {today}"
    if kind == "story":
        stories, req_ids = d["user_stories"], {r["id"] for r in d["requirements"]}
        old = next((u for u in stories if u["id"] == item.get("id")), None)
        if remove:
            if not old:
                raise ValueError("That user story does not exist.")
            d["user_stories"] = [u for u in stories if u is not old]
            d["test_plan"] = [t for t in d.get("test_plan", []) if t.get("story") != old["id"]]
            for t in d.get("technical_stories", []):
                t["user_stories"] = [x for x in t.get("user_stories", []) if x != old["id"]]
            return d, f"Removed {old['id']}: {old['title']}"
        epics = {e["id"] for e in d.get("epics", [])}
        epic = item.get("epic") or (old or {}).get("epic")
        if epic not in epics:
            raise ValueError("Choose the epic this story belongs to.")
        if item.get("priority") not in STORY_PRIORITIES:
            raise ValueError("Choose a priority.")
        links = [r for r in item.get("requirements", []) if r in req_ids]
        new = {**(old or {}), "epic": epic, "title": _text(item.get("title"), 120, "a title"), "as_a": _text(item.get("as_a"), 200, "who the story is for"),
               "i_want": _text(item.get("i_want"), 600, "what they want"), "so_that": _text(item.get("so_that"), 600, "why they want it"),
               "priority": item["priority"], "acceptance_criteria": _lines(item.get("acceptance_criteria"), "acceptance criterion"), "requirements": links}
        if old:
            changed = [k for k in ("epic", "title", "as_a", "i_want", "so_that", "priority", "acceptance_criteria", "requirements") if old.get(k) != new[k]]
            if not changed:
                raise ValueError("Nothing changed.")
            # A test proves one criterion. If the criteria changed, the tests that pointed at a removed one point at nothing.
            n = len(new["acceptance_criteria"])
            for t in d.get("test_plan", []):
                if t.get("story") == old["id"] and isinstance(t.get("criterion"), int) and t["criterion"] > n:
                    t["criterion"] = None
            old.clear()
            old.update(new)
            return d, f"Changed {new['id']} ({', '.join(c.replace('_', ' ') for c in changed)})"
        new["id"] = _next_id([u["id"] for u in stories] + list(d.get("retired_ids", [])), "US")
        stories.append(new)
        return d, f"Added {new['id']}: {new['title']}"
    if kind == "requirement":
        reqs = d["requirements"]
        old = next((r for r in reqs if r["id"] == item.get("id")), None)
        if remove:
            if not old:
                raise ValueError("That requirement does not exist.")
            d["requirements"] = [r for r in reqs if r is not old]
            for x in [*d["user_stories"], *d.get("technical_stories", []), *d.get("test_plan", [])]:
                x["requirements"] = [r for r in x.get("requirements", []) if r != old["id"]]
            d.setdefault("retired_ids", []).append(old["id"])
            return d, f"Removed {old['id']}"
        if item.get("type") not in REQ_TYPES or item.get("priority") not in REQ_PRIORITIES or item.get("status") not in REQ_STATUSES:
            raise ValueError("Choose the type, priority and status.")
        new = {**(old or {}), "type": item["type"], "category": _text(item.get("category"), 40, "", empty_ok=True) or None,
               "statement": _text(item.get("statement"), 1000, "the requirement"), "priority": item["priority"], "status": item["status"],
               "acceptance": _lines(item.get("acceptance"), "acceptance check")}
        if not new["category"]:
            new.pop("category")
        if old:
            changed = [k for k in ("type", "category", "statement", "priority", "status", "acceptance") if old.get(k) != new.get(k)]
            if not changed:
                raise ValueError("Nothing changed.")
            new["source"] = f"{old.get('source', '')}; {stamp}".strip("; ")
            old.clear()
            old.update(new)
            return d, f"Changed {new['id']} ({', '.join(changed)})"
        prefix = "FR" if new["type"] in FUNCTIONAL else "NFR"
        new["id"] = _next_id([r["id"] for r in reqs] + list(d.get("retired_ids", [])), prefix)
        new["source"] = stamp
        reqs.append(new)
        for sid in item.get("stories", []):  # link it to the stories that need it
            for u in d["user_stories"]:
                if u["id"] == sid and new["id"] not in u["requirements"]:
                    u["requirements"].append(new["id"])
        return d, f"Added {new['id']}: {new['statement'][:80]}"
    raise ValueError("You can edit a user story or a requirement.")


def stories_markdown(d: dict) -> str:
    """user-stories.md made from requirements.json, after an edit in the app."""
    out = [f"# {d['feature']['title']}: user stories", "", d["feature"].get("summary", ""), ""]
    for e in d.get("epics", []):
        out += [f"## {e['name']}", ""]
        for u in (u for u in d["user_stories"] if u.get("epic") == e["id"]):
            out += [f"### {u['id']}: {u['title']}", f"As a {u['as_a']}, I want {u['i_want']}, so that {u['so_that']}. Priority: {u['priority']}.", "",
                    *[f"- [ ] {a}" for a in u["acceptance_criteria"]], ""]
    return "\n".join(out)
