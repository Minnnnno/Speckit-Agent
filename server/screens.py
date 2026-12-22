"""Makes prototype/screens.md with the Canvas agent, a separate program that turns requirements.json into a screen plan.

The Canvas agent gives each user story a screen ID and lists its requirements, tests and open questions. It cannot know
what our own prototype looks like, so its lines about its own pages are taken out here. The prototype agent describes the
real screens in screen-notes.json, and merge() puts both together.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

CANVAS_AGENT = Path(os.environ.get("INTAKE_CANVAS_AGENT", r"C:\Work\canvas-agent\canvas-agent.cjs"))
HEADING = re.compile(r"^## (SCR-[\w.-]+)", re.M)
ITS_OWN_PAGES = ("[Open screen](", "- Primary action ·", "- Same-view navigation ·", "- Switch view ·", "**Simulation** ·", "Each section links to a screen")
NOTES = {"shows": "Shows", "actions": "What people can do", "next": "Next screen"}


def available() -> bool:
    return CANVAS_AGENT.is_file()


def plan(requirements: Path, node: str) -> str:
    """Run the Canvas agent in an empty folder, because it refuses to replace a prototype that it did not make."""
    with tempfile.TemporaryDirectory() as tmp:
        reqs = for_canvas(json.loads(requirements.read_text(encoding="utf-8")))
        (Path(tmp) / "requirements.json").write_text(json.dumps(reqs, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([node, str(CANVAS_AGENT), tmp], cwd=tmp, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip()[-400:] or "it stopped without a message")
        text = clean((Path(tmp) / "prototype" / "screens.md").read_text(encoding="utf-8"))
    if not HEADING.search(text):
        raise RuntimeError("its screens.md has no screens")
    return text


def for_canvas(reqs: dict) -> dict:
    """An open question may block a story, but the Canvas agent accepts only requirements there. Give it the story's requirements."""
    known = {r["id"] for r in reqs["requirements"]}
    stories = {u["id"]: u.get("requirements", []) for u in [*reqs["user_stories"], *reqs.get("technical_stories", [])]}
    questions = [{**q, "blocks": list(dict.fromkeys(r for b in q.get("blocks", []) for r in ([b] if b in known else stories.get(b, []))))}
                 for q in reqs.get("open_questions", [])]
    return {**reqs, "open_questions": questions}


def clean(text: str) -> str:
    out, skipping = [], False
    for line in text.splitlines():
        if line == "**Content**":  # repeats the acceptance criteria
            skipping = True
        elif line.startswith(("## ", "---")):
            skipping = False
        if not skipping and not line.startswith(ITS_OWN_PAGES):
            out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def sections(text: str) -> dict[str, str]:
    """Each screen's part of the plan, by screen ID."""
    parts = HEADING.split(text.split("\n---\n")[0])
    return dict(zip(parts[1::2], parts[2::2]))


def only(text: str, wanted: set[str]) -> str:
    """The plan with just the screens the person chose. The part before the first screen and after the last stays."""
    head, *rest = re.split(r"(?=^## SCR-)", text, flags=re.M)
    if not rest:
        return text
    tail = ""
    if "\n---\n" in rest[-1]:
        rest[-1], tail = rest[-1].split("\n---\n", 1)
        tail = "\n---\n" + tail
    keep = [part for part in rest if HEADING.match(part) and HEADING.match(part).group(1) in wanted]
    return head + "".join(keep).rstrip() + "\n" + tail


def merge(text: str, notes: dict) -> str:
    def add(m):
        note = notes["screens"].get(m.group(1), {})
        return m.group(0) + "\n\n" + "\n".join(f"- {label} · {' '.join(str(note.get(k, '')).split())}" for k, label in NOTES.items())

    text = re.sub(HEADING.pattern + r".*$", add, text, flags=re.M)
    missing = [f"- {i}: {' '.join(str(why).split())}" for i, why in notes.get("not_shown", {}).items()]
    return text.rstrip() + "\n\n## Not shown\n\n" + ("\n".join(missing) or "Every functional requirement has a screen.") + "\n"


def check(text: str, notes: dict | None, code: str, requirements: list[dict]) -> list[str]:
    """What is wrong with the notes, or with the prototype compared with the plan."""
    if not isinstance(notes, dict) or not isinstance(notes.get("screens"), dict) or not isinstance(notes.get("not_shown", {}), dict) \
            or not all(isinstance(n, dict) for n in notes["screens"].values()):
        return ["prototype/screen-notes.json is missing or does not have the shape in your instructions"]
    parts, problems = sections(text), []
    for i in parts:
        empty = [k for k in NOTES if not str(notes["screens"].get(i, {}).get(k) or "").strip()]
        if empty:
            problems.append(f"screen-notes.json: {i} needs {', '.join(empty)}")
        if not re.search(re.escape(i) + r"(?![\w.-])", code):
            problems.append(f'{i} is not in the prototype. Mark its screen with data-screen="{i}"')
    unknown = [i for i in notes["screens"] if i not in parts]
    if unknown:
        problems.append(f"screen-notes.json has screens that are not in the plan: {', '.join(unknown)}")
    shown = {i for line in re.findall(r"^- Requirements · (.*)$", "\n".join(parts.values()), re.M) for i in line.split(", ")}
    lost = [r["id"] for r in requirements if r["type"] == "functional" and r["id"] not in shown and not str(notes.get("not_shown", {}).get(r["id"]) or "").strip()]
    if lost:
        problems.append(f"screen-notes.json: say in not_shown why these requirements have no screen: {', '.join(lost)}")
    return problems
