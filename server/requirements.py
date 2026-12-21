"""Checks requirements.json, and writes the epics and test plan documents from it."""
from __future__ import annotations

import json
import re

SOURCE_RE = re.compile(r"input-docs/|\bdescription\b|\bclarification\b|\bproject rules\b", re.I)
ANSWER_RE = re.compile(r"\bC-\d+\b")
PRIORITY = {"P1": "Must have", "P2": "Should have", "P3": "Nice to have"}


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
        if r.get("status") == "decided" and cited and not any(states.get(c) == "closed" for c in cited) and not re.search(r"input-docs/|description|project rules", str(r["source"]), re.I):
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
