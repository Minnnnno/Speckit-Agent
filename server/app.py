"""Spec Kit intake: a small web server that drives Spec Kit through headless Claude Code.

Standard library only. Run:  python server/app.py  (then open http://127.0.0.1:8765)

Flow per session:
  1. copy engine/template (a Spec Kit project with our extensions) to sessions/<id>/workspace
  2. uploaded documents go to workspace/input-docs/ (.docx also gets a .docx.md text copy)
  3. detailed interview (the default):
       stage "interview" -> /speckit-intake-interview-run  (a checklist, one question per turn, as many as it takes)
       stage "specify"   -> /speckit-specify <description>, using the answers
       stage "outputs"   -> /speckit-intake-outputs-generate  (requirements.md/.json, user-stories.md, technical-stories.md)
     quick draft ("follow all recommended options"): "specify", then "clarify" (/speckit-clarify, up to 5 questions), then "outputs"
  Every question and answer is saved by this server, in the person's words, to workspace/clarifications.md.
  4. the outputs are copied to workspace/project/, the folder that the other agents read (see agents.py)
  Any turn that ends with an ```intake-question``` block pauses the session until the person answers,
  unless "follow all recommended options" is on, in which case the recommended answers are accepted for them.
"""
from __future__ import annotations

import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from xml.etree import ElementTree

import agents
import board
import boards
import claude
import contracts
import devops
import mirror
import office
import package
import tracker
from deploy import DeployError
from devops import DevOpsError
from auth import Accounts
from claude import find_claude
from pdf import pdf_to_images
from requirements import check_requirements, edit, epics_markdown, stories_markdown, tests_markdown
from speech import SpeechError, speech

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "engine" / "template"
HOME = Path(os.environ.get("INTAKE_HOME", ROOT))  # where projects and accounts are kept
mirror.restore(HOME)  # in the cloud: bring back the files saved before the container last stopped
SESSIONS = HOME / "sessions"
UI_DIST = ROOT / "ui" / "dist"
HOST = os.environ.get("INTAKE_HOST", "127.0.0.1")
PORT = int(os.environ.get("INTAKE_PORT", "8765"))
MAX_UPLOAD = 25 * 1024 * 1024
ALLOWED_EXT = {".pdf", ".docx", ".md", ".txt", ".csv", ".png", ".jpg", ".jpeg"}
TURN_TIMEOUT = int(os.environ.get("INTAKE_TURN_TIMEOUT", "1200"))
# The address people use when the app runs behind a web server with HTTPS, for example https://intake.example.edu.sg
PUBLIC_URL = os.environ.get("INTAKE_PUBLIC_URL", "").rstrip("/")
LOCAL_ONLY = HOST in ("127.0.0.1", "localhost") and not PUBLIC_URL
accounts = Accounts(HOME / "data", code_needed=not LOCAL_ONLY)
devops_link = tracker.Tracker(HOME / "data", LOCAL_ONLY)
PAGE = 12  # projects on one page of the list
RECENT = 8  # projects on the Recent tab
REQUIREMENT_FILES = ("requirements.md", "requirements.json", "epics.md", "user-stories.md", "technical-stories.md", "test-plan.md")
SPEC_TOOLS = "Read,Write,Edit,Glob,Grep,PowerShell,Skill,Bash(powershell:*),Bash(pwsh:*)"

STAGES = {"detailed": ["interview", "specify", "outputs"], "quick": ["specify", "clarify", "outputs"]}
STAGE_LABEL = {
    "interview": "Preparing the next question",
    "specify": "Writing the first draft of the spec",
    "clarify": "Asking clarification questions",
    "outputs": "Writing epics, stories, requirements and the test plan",
}

UI_DRIVER = """\
You are running behind a web app called Spec Kit intake, not a terminal. The person sees only the final
text of each of your turns, rendered as Markdown, and answers through buttons or a text box.

Rules for this session:
1. Ask at most ONE question per turn. Whenever your turn asks the person anything (a clarification question,
   a [NEEDS CLARIFICATION] item, or a confirmation), keep the normal Spec Kit wording AND end the message with
   one fenced block tagged intake-question that holds JSON in exactly this shape:
   ```intake-question
   {"number": 1, "of": 4, "question": "...?", "why": "one sentence on why it matters",
    "options": [{"key": "A", "label": "short label", "description": "what this means"}],
    "recommended": "A", "recommended_reason": "one or two sentences", "suggested_answer": ""}
   ```
   You may add "area": a two or three word topic. For a short-answer question with no sensible options, use "options": [] and put your suggestion in
   "suggested_answer" and "recommended": "suggested". Always give a recommendation.
2. If the person replies "recommended", "yes" or "suggested", use your recommendation as the answer.
   If they reply "ACCEPT ALL RECOMMENDED", accept your recommendation for this question and every remaining
   question in your queue without asking, record each one exactly as if they had answered it, and finish.
   If they reply "NOT DECIDED YET", record the question as open. Do not choose a value for it.
3. When a stage finishes without a question, end the message with:
   ```intake-status
   {"state": "stage-complete"}
   ```
4. Documents the person uploaded are in input-docs/ at the project root. Read every one of them before you
   write or change the spec (for a .docx read its .docx.md copy; for a .pdf read every page image in its
   .pdf.pages folder, not the .pdf) and treat them as requirements sources. Say which file, and which page or
   section, a requirement came from. Do not copy personal data (names, emails, ID numbers) into specs.
5. Write files with the Write and Edit tools. Do not use shell redirection to write files. Run Spec Kit
   scripts with PowerShell. Never ask about permissions, git branches or tooling; make the sensible choice.
6. Plain English, sentence case, no exclamation marks.
7. In the spec, end every requirement and success criterion with its source: (source: description),
   (source: input-docs/<file>, <page or section>), (source: clarification C-n), (source: project rules, <heading>) or
   (source: assumption). Use assumption for anything no source says, including numbers, limits and defaults you chose.
8. When sources disagree, or the person asks for something a document or project rule puts out of scope, do not pick
   a side. List it in the spec under "## Conflicts to resolve" with what each source says. It stays there until the
   person gives their own answer. "ACCEPT ALL RECOMMENDED" does not settle a conflict.
9. The app saves the person's answers, in their own words and numbered C-1, C-2 and so on, in clarifications.md at the
   project root. From the spec onwards, read it and follow it exactly. Never edit it.
"""

GAP_CHECK = """\
Before you finish, check for gaps. Go through the interview checklist again, item by item and phrase by phrase, against the
answers so far. Then walk through every journey, for every role, as a tester would. For each phrase, decide: answered, left
open by the person, settled by a source, or not applicable. "Not asked" and "I can assume it" are gaps. What you were about to
put in the read-back as your own wording, and no one said, is a gap too.
If there is any gap, ask about the first one now, then the others one at a time. Show the read-back again only when none is left.
If there is no gap, send the read-back again now. Do not mention this check."""

QUESTION_RE = re.compile(r"```intake-question\s*(\{.*?\})\s*```", re.S)
STATUS_RE = re.compile(r"```intake-status\s*(\{.*?\})\s*```", re.S)
RECOMMENDED_RE = re.compile(r"\*\*Recommended:\*\*\s*Option\s*([A-E])\s*[-–—:]\s*(.+)")
QUESTION_LINE_RE = re.compile(r"\*\*Question:\*\*\s*(.+)")
OPTION_ROW_RE = re.compile(r"^\|\s*([A-E])\s*\|\s*(.+?)\s*\|\s*$", re.M)


# --------------------------------------------------------------------------- helpers

def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def docx_to_text(path: Path) -> str:
    """Plain text from a .docx using only zipfile and XML (paragraphs and table cells)."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    lines = []
    for p in root.iter(ns + "p"):
        text = "".join(t.text or "" for t in p.iter(ns + "t"))
        style = p.find(f"{ns}pPr/{ns}pStyle")
        if style is not None and (style.get(ns + "val") or "").lower().startswith("heading") and text.strip():
            text = "## " + text
        lines.append(text)
    out = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", out).strip() + "\n"


def short_title(text: str, limit: int = 60) -> str:
    """First sentence, cut at a word boundary."""
    text = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].rstrip(".")
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def safe_name(name: str) -> str:
    base = Path(name).name
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", stem).strip(" .") or "document"
    return f"{stem[:80]}{ext.lower()}"


def how_to_read(doc: dict) -> str:
    """Tells Claude which copy of an uploaded document to open."""
    if doc.get("text_copy"):
        return f" (text copy: input-docs/{doc['text_copy']})"
    if doc.get("pages"):
        folder = f"input-docs/{doc['name']}.pages"
        return f" ({doc['pages']} pages. Read every image from {folder}/page-001.png to page-{doc['pages']:03d}.png, not the .pdf)"
    return ""


def full_answer(question: dict, answer: str) -> str:
    """The answer as it should be read later: an option letter becomes the option's text."""
    def option(key: str) -> str:
        o = next((o for o in question.get("options", []) if o.get("key") == key), None)
        return ": ".join(x for x in (o.get("label"), o.get("description")) if x) if o else ""

    if answer == "recommended":
        text = option(question.get("recommended", "")) or question.get("suggested_answer") or "the recommended answer"
        return f"{text} (chose the recommended answer)"
    m = re.fullmatch(r"(?:Option )?([A-E])(?:\.\s+(.+))?", answer, re.S)
    if m and option(m.group(1)):
        return f"{m.group(2).strip()} (chose: {option(m.group(1)).rstrip('.')})" if m.group(2) else option(m.group(1))
    return answer


def parse_turn(text: str) -> dict:
    """Pull the question (if any) and status out of the agent's final message."""
    out: dict = {"question": None, "status": None, "display": text}
    m = None
    for m in QUESTION_RE.finditer(text):
        pass
    if m:
        try:
            q = json.loads(m.group(1))
            q.setdefault("options", [])
            q.setdefault("recommended", "")
            out["question"] = q
        except json.JSONDecodeError:
            out["question"] = None
    if out["question"] is None:
        # Fall back to Spec Kit's own clarify format.
        ql = QUESTION_LINE_RE.search(text)
        rec = RECOMMENDED_RE.search(text)
        if ql and rec:
            opts = [{"key": k, "label": v.split("|")[0].strip(), "description": ""} for k, v in OPTION_ROW_RE.findall(text)]
            out["question"] = {"question": ql.group(1).strip(), "why": "", "options": opts,
                               "recommended": rec.group(1), "recommended_reason": rec.group(2).strip(),
                               "parsed_from": "markdown"}
    s = STATUS_RE.search(text)
    if s:
        try:
            out["status"] = json.loads(s.group(1))
        except json.JSONDecodeError:
            pass
    display = QUESTION_RE.sub("", text)
    display = STATUS_RE.sub("", display).strip()
    out["display"] = display
    return out


# --------------------------------------------------------------------------- session

class Session:
    lock = threading.Lock()
    all: dict[str, "Session"] = {}

    def __init__(self, sid: str, data: dict | None = None):
        self.id = sid
        self.dir = SESSIONS / sid
        self.ws = self.dir / "workspace"
        self.data = data or {
            "id": sid, "title": "", "created": now(), "status": "new", "stage": None,
            "auto": False, "description": "", "claude_session": None, "question": None,
            "transcript": [], "activity": [], "documents": [], "error": None, "cost_usd": 0.0,
            "outputs": None, "feature_dir": None, "decisions": [], "mode": "quick", "nudges": 0,
        }
        # Older intakes do not have these yet.
        for key, value in {"owner": None, "members": [], "project": board.clean_project({}), "version": 1 if self.data["outputs"] else 0,
                           "approvals": {}, "agents": {}, "api_index": None, "api_status": {}, "board": None, "cost_base": 0.0,
                           "devops": None, "category": "", "edits": [], "archived": None}.items():
            self.data.setdefault(key, value)
        self.project = self.ws / "project"  # the folder the agents share
        self.procs: dict = {}
        self.mutex = threading.RLock()

    # persistence
    def save(self):
        with self.mutex:
            self.dir.mkdir(parents=True, exist_ok=True)
            tmp = self.dir / "state.json.tmp"
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            for wait in (0.05, 0.2, 0.5, None):
                try:
                    return os.replace(tmp, self.dir / "state.json")
                except PermissionError:  # Windows: another program, such as a virus scanner, has the file open
                    if wait is None:
                        raise
                    time.sleep(wait)

    def visible_to(self, username: str) -> bool:
        """Intakes made before there were accounts belong to the administrator."""
        if self.data["owner"] is None:
            return accounts.users[username]["admin"]
        return username == self.data["owner"] or username in self.data["members"]

    def can_manage(self, username: str) -> bool:
        """Only the person who made a project archives or deletes it. The administrator may too."""
        return username == self.data["owner"] or accounts.users[username]["admin"]

    def archive(self, by: str, archived: bool):
        with self.mutex:
            if not self.can_manage(by):
                raise ValueError("Only the person who made this project can archive it.")
            self.data["archived"] = {"at": now(), "by": by} if archived else None
            self.save()

    def delete(self, by: str):
        """Removes the project and all its files for good. Refused while something runs or a sandbox is still up."""
        with self.mutex:
            if not self.can_manage(by):
                raise ValueError("Only the person who made this project can delete it.")
            running = self.data["status"] == "running" or any(a.get("status") == "running" for a in self.data["agents"].values()) \
                or ((self.data.get("devops") or {}).get("sync") or {}).get("status") == "running"
            if running:
                raise ValueError("Something is still running in this project. Wait for it to finish, or stop it, then delete.")
            sandbox = (self.data["agents"].get("deploy") or {}).get("deployment")
            if sandbox and sandbox.get("target") != "html":
                raise ValueError("This project still has a sandbox running. Remove it on the Deploy step first, so it stops costing money.")
            with Session.lock:
                Session.all.pop(self.id, None)
            gone = self.dir.with_name(f".deleted-{self.id}")
            os.replace(self.dir, gone)  # out of the list at once, even if a file is still open
            shutil.rmtree(gone, ignore_errors=True)
        devops_link.forget(self)

    def people(self) -> set[str]:
        return {self.data["owner"], *self.data["members"]} - {None}

    def share(self, username: str, by: str):
        with self.mutex:
            if by != self.data["owner"] and not (self.data["owner"] is None and accounts.users[by]["admin"]):
                raise ValueError("Only the person who made this project can share it.")
            if username not in accounts.users:
                raise ValueError("There is no account with that username.")
            if username != self.data["owner"] and username not in self.data["members"]:
                self.data["members"].append(username)
            self.save()

    @classmethod
    def create(cls, owner: str, title: str = "") -> "Session":
        sid = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        s = cls(sid)
        s.data.update(title=title.strip()[:120], owner=owner)
        shutil.copytree(TEMPLATE, s.ws, ignore=shutil.ignore_patterns(".cache"))
        (s.ws / "input-docs").mkdir(exist_ok=True)
        s.save()
        with cls.lock:
            cls.all[sid] = s
        return s

    @classmethod
    def get(cls, sid: str) -> "Session | None":
        if not re.fullmatch(r"[\w-]{6,64}", sid or ""):
            return None
        with cls.lock:
            if sid in cls.all:
                return cls.all[sid]
            f = SESSIONS / sid / "state.json"
            if not f.exists():
                return None
            s = cls(sid, json.loads(f.read_text(encoding="utf-8")))
            if s.data["status"] == "running":  # server restarted mid-turn
                s.data["status"] = "error"
                s.data["error"] = "The server stopped while this step was running. Start the step again."
            for a in s.data["agents"].values():
                if a["status"] == "running":
                    a.update(status="error", error="The server stopped while this agent was running. Run it again.")
            cls.all[sid] = s
            return s

    @property
    def stages(self) -> list[str]:
        return STAGES[self.data.get("mode", "quick")]

    def record(self, question: dict, answer: str, state: str):
        """Keep the question and answer, and write them all to clarifications.md for Claude to read.
        state: closed (the person answered), open (not decided) or automatic (recommended answer, nobody chose it)."""
        self.data["decisions"].append({
            "id": f"C-{len(self.data['decisions']) + 1}", "area": question.get("area", ""), "question": question.get("question"),
            "answer": answer, "state": state, "recommended": question.get("recommended"), "stage": self.data["stage"]})
        lines = ["# Clarifications", "", "Written by the app from the person's answers. Do not edit.", "",
                 "- closed: the person answered. Follow it exactly. \"chose\" is the option they picked with it: where the two differ, their own words win.",
                 "- open: not decided. Do not choose a value.",
                 "- automatic: a recommended answer that nobody chose. Treat it as an assumption.", ""]
        for d in self.data["decisions"]:
            lines += [f"## {d.get('id', '')} ({d.get('state', 'closed')})", f"- Area: {d.get('area') or 'not given'}",
                      f"- Question: {d['question']}", f"- Answer: {d['answer']}", ""]
        (self.ws / "clarifications.md").write_text("\n".join(lines), encoding="utf-8")

    def public(self) -> dict:
        with self.mutex:
            return self._public()

    def _public(self) -> dict:
        d = {k: v for k, v in self.data.items() if k not in ("claude_session", "request", "cost_base")}
        d["agents"] = agents.summary(self.data)
        d["approved"] = agents.approved(self.data, "requirements")
        d["cost_usd"] = round(self.data["cost_usd"] + sum(a.get("cost_usd", 0) for a in self.data["agents"].values()), 4)
        d["transcript"] = [{k: v for k, v in t.items() if k != "sent"} for t in d["transcript"]]
        d["people"] = [accounts.public(u) for u in sorted(self.people()) if u in accounts.users]
        if d["board"]:
            b = d["board"]
            d["board"] = {**b, "events": b["events"][-30:], "metrics": board.metrics(b), "statuses": board.STATUSES,
                          "sprints": [{**x, "burndown": board.burndown(b, x["number"])} for x in b["sprints"]]}
        if d["devops"]:
            x = d["devops"]
            d["devops"] = {**{k: v for k, v in x.items() if k not in ("ids", "sent")}, "count": len(x.get("ids") or {}),
                           "sync": {**x["sync"], "activity": x["sync"]["activity"][-8:]} if x.get("sync") else None}
        d["edits"] = d["edits"][-20:]
        d["activity"] = list(d["activity"][-40:])
        d["stage_label"] = STAGE_LABEL.get(d.get("stage") or "", "")
        d["stages"] = [{"id": st, "label": STAGE_LABEL[st]} for st in self.stages]
        return d

    def log(self, text: str):
        with self.mutex:
            self.data["activity"].append({"at": now(), "text": text})

    # documents
    def add_document(self, name: str, body: bytes) -> dict:
        fname = safe_name(name)
        ext = Path(fname).suffix.lower()
        if ext not in ALLOWED_EXT:
            raise ValueError(f"{ext or 'This file type'} is not supported. Upload PDF, Word, Markdown, text, CSV or an image.")
        dest = self.ws / "input-docs" / fname
        i = 2
        while dest.exists():
            dest = dest.with_name(f"{Path(fname).stem}-{i}{ext}")
            i += 1
        dest.write_bytes(body)
        doc = {"name": dest.name, "bytes": len(body), "type": ext.lstrip("."), "text_copy": None}
        if ext == ".docx":
            try:
                (dest.parent / (dest.name + ".md")).write_text(docx_to_text(dest), encoding="utf-8")
                doc["text_copy"] = dest.name + ".md"
            except Exception as e:  # noqa: BLE001
                doc["warning"] = f"Could not read the text inside this Word file ({e}). Claude will try the file itself."
        if ext == ".pdf":
            try:
                doc["pages"] = len(pdf_to_images(dest))
            except ValueError:
                dest.unlink()
                raise
        self.data["documents"].append(doc)
        self.save()
        return doc

    # running turns
    def start(self, description: str, auto: bool, project: dict):
        if self.data["status"] != "new":
            raise ValueError("This intake has already started.")
        self.data["project"] = board.clean_project(project or {})
        description = (description or "").strip()
        docs = self.data["documents"]
        if not description and not docs:
            raise ValueError("Add a short description of what you need, or upload at least one document.")
        self.data["description"] = description
        self.data["auto"] = bool(auto)
        if not self.data["title"]:
            self.data["title"] = short_title(description or docs[0]["name"])
        doc_list = "\n".join(f"- input-docs/{d['name']}{how_to_read(d)}" for d in docs)
        if description:
            request = description
            if docs:
                request += f"\n\nSupporting documents (read them all first):\n{doc_list}"
        else:
            request = ("Build the feature specification from the documents the person uploaded. "
                       "They gave no other description, so the documents are the only source.\n\n"
                       f"Documents (read them all first):\n{doc_list}")
        self.data["request"] = request
        self.data["mode"] = "quick" if auto else "detailed"
        self.data["stage"] = self.stages[0]
        self.run_turn(self.stage_prompt(self.data["stage"]), label=description or "Start from the uploaded documents", new=True)

    def stage_prompt(self, stage: str) -> str:
        if stage == "interview":
            return f"/speckit-intake-interview-run {self.data['request']}"
        if stage == "clarify":
            return "/speckit-clarify"
        if stage == "outputs":
            return "/speckit-intake-outputs-generate"
        prompt = f"/speckit-specify {self.data['request']}"
        if self.data["mode"] == "detailed":
            prompt += ("\n\nThe person has been interviewed. Read clarifications.md first: their answers are the main source. "
                       "Every closed answer must show up in the spec, with its C-n as the source. Leave open answers open, with no value. "
                       "Do not add features, roles, limits or numbers they did not give. Do not ask about anything already answered or left open.")
        return prompt

    def answer(self, answer: str):
        if self.data["status"] != "waiting":
            raise ValueError("There is no question waiting for an answer.")
        answer = (answer or "").strip()
        if not answer:
            raise ValueError("Choose an option or type an answer.")
        q = self.data.get("question") or {}
        choice = answer.lower()
        interview = self.data["stage"] == "interview"
        finish = interview and choice in ("finish", "accept_all", "accept all", "accept all recommended")
        if choice in ("accept_all", "accept all", "accept all recommended"):
            self.data["auto"] = True
            msg, shown = "ACCEPT ALL RECOMMENDED", "Accept all recommended answers"
            self.record(q, full_answer(q, "recommended").replace("(chose the recommended answer)", "(accepted automatically)"), "automatic")
        elif choice in ("recommended", "yes", "suggested"):
            msg, shown = "recommended", f"Use the recommended answer ({q.get('recommended', '')})"
            self.record(q, full_answer(q, "recommended"), "closed")
        elif choice in ("not_decided", "finish"):
            msg = "NOT DECIDED YET"
            shown = "Stop here and leave the rest open" if choice == "finish" else "Not decided yet"
            self.record(q, "Not decided yet", "open")
        else:
            msg, shown = answer, full_answer(q, answer)
            self.record(q, shown, "closed")
        self.data["question"] = None
        if finish:  # no need to ask Claude: go straight to the spec
            self.data["stage"] = self.next_stage()
            msg = self.stage_prompt(self.data["stage"])
        self.run_turn(msg, label=shown)

    def next_stage(self) -> str:
        return self.stages[self.stages.index(self.data["stage"]) + 1]

    def retry(self):
        if self.data["status"] != "error":
            raise ValueError("Only a step that failed can be retried.")
        last = next((t for t in reversed(self.data["transcript"]) if t["role"] == "person"), None)
        if not last:
            raise ValueError("Nothing to retry.")
        self.run_turn(last["sent"], label="Try again", new=self.data["claude_session"] is None or last.get("new", False))

    def change(self, text: str):
        """Change the requirements after they are finished. Their approval no longer counts, and later work is marked out of date."""
        text = (text or "").strip()
        if self.data["status"] != "done":
            raise ValueError("Wait until the requirements are finished.")
        if not text:
            raise ValueError("Describe what should change.")
        self.data["stage"] = "outputs"
        self.record({"question": "Change asked for after the stories were written", "area": "Change"}, text, "closed")
        cid = self.data["decisions"][-1]["id"]
        self.run_turn(f"/speckit-intake-outputs-generate The person asked for a change. It is answer {cid} in clarifications.md, and it wins over "
                      "earlier answers where they differ. First update spec.md to match. Then update all the output files. Keep the ID and wording "
                      "of everything that does not change. Never reuse the ID of something you remove. People may have edited "
                      "requirements.json in the app since spec.md was written: keep their edits unless this change says otherwise.", label=f"Change: {text}")

    def edit(self, body: dict, by: str):
        """A person changed one user story or requirement in the app. The files are written again by code, not by Claude.
        As with any change, the approval no longer counts and later work is marked out of date."""
        if self.data["status"] != "done" or not (self.data["outputs"].get("parsed") or {}).get("epics"):
            raise ValueError("Wait until the requirements are finished.")
        if self.data["agents"].get("sprint", {}).get("status") == "running" or self.data["agents"].get("build", {}).get("status") == "running":
            raise ValueError("Wait for the agents that are working to finish.")
        new, what = edit(self.data["outputs"]["parsed"], body, by, datetime.now().date().isoformat())
        intake = self.ws / self.data["feature_dir"] / "intake"
        out = self.data["outputs"]
        out["requirements.json"] = json.dumps(new, indent=2, ensure_ascii=False)
        (intake / "requirements.json").write_text(out["requirements.json"], encoding="utf-8")
        out["parsed"] = new
        self._embed_json(intake / "requirements.md", out)
        out["user-stories.md"] = stories_markdown(new)
        for name, text in (("user-stories.md", out["user-stories.md"]), ("epics.md", epics_markdown(new)), ("test-plan.md", tests_markdown(new))):
            (intake / name).write_text(text, encoding="utf-8")
        out["check"] = check_requirements(new, {d["name"] for d in self.data["documents"]}, self.data["decisions"])
        self.data["version"] += 1
        self._publish(intake)
        self.data["edits"].append({"at": now(), "by": by, "text": what})
        self.save()

    def upgrade(self):
        """Add epics and a test plan to an intake made before the app had them."""
        if self.data["status"] != "done" or (self.data["outputs"].get("parsed") or {}).get("epics"):
            raise ValueError("This intake already has epics.")
        self.data["stage"] = "outputs"
        self.run_turn("/speckit-intake-outputs-generate The output files already exist in an older format, without epics, NFR categories or a "
                      "test plan. Read them first. Keep every requirement, story, technical story, assumption and question with its ID and "
                      "wording. Only add what the new format needs, then write the files again. Split a story only "
                      "if its epic would otherwise have one story: the first part keeps the ID and the rest gets new ones.", label="Add epics and a test plan", new=True)

    def run_turn(self, prompt: str, label: str, new: bool = False):
        self.data["status"] = "running"
        self.data["error"] = None
        self.data["fixed"] = False
        self.data["transcript"].append({"role": "person", "text": label, "sent": prompt, "new": new, "stage": self.data["stage"], "at": now()})
        if new:  # a new conversation counts its cost from zero
            self.data["cost_base"] = self.data["cost_usd"]
        self.log(STAGE_LABEL.get(self.data["stage"], "Working"))
        self.save()
        threading.Thread(target=self._turn, args=(prompt, new), daemon=True).start()

    def _turn(self, prompt: str, new: bool):
        def log(text: str):
            self.log(text)
            self.save()

        try:
            if self.data["stage"] == "outputs":
                self._refresh_skill()
            out = claude.run(prompt, self.ws, self.dir / "stream.jsonl", UI_DRIVER, SPEC_TOOLS, TURN_TIMEOUT, log,
                             resume=None if new else self.data["claude_session"], env={"SPECIFY_INIT_DIR": str(self.ws)},
                             on_start=lambda p: self.procs.__setitem__("requirements", p),
                             on_session=lambda sid: self.data.__setitem__("claude_session", sid))
            self.data["claude_session"] = out["session"]
            self.data["cost_usd"] = max(self.data["cost_usd"], round(self.data["cost_base"] + out["cost"], 4))
            self._after_turn(out["text"])
        except Exception as e:  # noqa: BLE001
            self.data["status"] = "error"
            self.data["error"] = str(e)
            self.log("The step failed")
            self.save()
        finally:
            self.procs.pop("requirements", None)

    def _refresh_skill(self):
        """An older intake has an older copy of the output instructions."""
        skill = Path(".claude") / "skills" / "speckit-intake-outputs-generate" / "SKILL.md"
        shutil.copyfile(TEMPLATE / skill, self.ws / skill)

    def _after_turn(self, text: str):
        parsed = parse_turn(text)
        self.data["transcript"].append({"role": "agent", "text": parsed["display"], "stage": self.data["stage"], "at": now()})
        q = parsed["question"]
        if self.data["stage"] == "interview" and not self.data.get("gap_checked") and (parsed["status"] or (q and q.get("readback"))):
            # The first time the interview wants to end, send Claude back through the checklist.
            self.data["gap_checked"] = True
            self._turn_inline(GAP_CHECK, "Check the interview for gaps")
            return
        if q:
            self.data["question"] = q
            self.data["nudges"] = 0
            if self.data["auto"]:
                self.log("Accepting the recommended answers automatically")
                self.record(q, full_answer(q, "recommended").replace("(chose the recommended answer)", "(accepted automatically)"), "automatic")
                self.data["question"] = None
                self.save()
                self._turn_inline("ACCEPT ALL RECOMMENDED", "Accept all recommended answers (automatic)")
                return
            self.data["status"] = "waiting"
            self.log("Waiting for your answer")
            self.save()
            return
        if self.data["stage"] == "interview" and not parsed["status"] and self.data.get("nudges", 0) < 3:
            # Neither a question nor the end of the interview: do not cut the interview short because of a slip.
            self.data["nudges"] = self.data.get("nudges", 0) + 1
            self._turn_inline("Your last message had no valid intake-question or intake-status block. "
                              "Send the question again with its block, or end the interview with the intake-status block.", "Continue the interview")
            return
        # Stage finished: move on.
        if self.data["stage"] == "outputs":
            self._collect_outputs()
            return
        self.data["stage"] = self.next_stage()
        self.save()
        self._turn_inline(self.stage_prompt(self.data["stage"]),
                          {"specify": "Write the spec", "clarify": "Check the spec for gaps", "outputs": "Write the outputs"}[self.data["stage"]])

    def _turn_inline(self, prompt: str, label: str):
        self.data["transcript"].append({"role": "person", "text": label, "sent": prompt, "stage": self.data["stage"], "at": now()})
        self.log(STAGE_LABEL.get(self.data["stage"], "Working"))
        self.data["status"] = "running"
        self.save()
        self._turn(prompt, new=False)

    def _collect_outputs(self):
        feature = None
        fj = self.ws / ".specify" / "feature.json"
        if fj.exists():
            try:
                feature = json.loads(fj.read_text(encoding="utf-8")).get("feature_directory")
            except json.JSONDecodeError:
                feature = None
        cands = [Path(feature)] if feature else []
        cands += sorted((self.ws / "specs").glob("*"), key=lambda p: p.stat().st_mtime, reverse=True) if (self.ws / "specs").exists() else []
        intake = None
        for c in cands:
            c = c if c.is_absolute() else self.ws / c
            if (c / "intake" / "requirements.json").exists():
                intake = c / "intake"
                break
        if not intake:
            self.data["status"] = "error"
            self.data["error"] = "The outputs were not written. Try the step again."
            self.save()
            return
        out = {}
        for name in ("requirements.md", "requirements.json", "user-stories.md", "technical-stories.md"):  # the rest are made below
            f = intake / name
            out[name] = f.read_text(encoding="utf-8") if f.exists() else None
        spec = intake.parent / "spec.md"
        out["spec.md"] = spec.read_text(encoding="utf-8") if spec.exists() else None
        try:
            parsed = json.loads(out["requirements.json"] or "")
            out["parsed"] = parsed
            self._embed_json(intake / "requirements.md", out)
            if parsed.get("epics"):
                (intake / "epics.md").write_text(epics_markdown(parsed), encoding="utf-8")
                (intake / "test-plan.md").write_text(tests_markdown(parsed), encoding="utf-8")
            out["check"] = check_requirements(parsed, {d["name"] for d in self.data["documents"]}, self.data["decisions"])
            if isinstance(parsed.get("feature"), dict) and parsed["feature"].get("title"):
                self.data["title"] = str(parsed["feature"]["title"])[:120]
        except json.JSONDecodeError as e:
            out["parsed"] = None
            out["check"] = {"ok": False, "problems": [f"requirements.json does not parse: {e}"]}
        if not out["check"]["ok"] and not self.data.get("fixed"):
            self.data["fixed"] = True  # once for each run, so it cannot go round for ever
            self._turn_inline("The app checked your files and found these problems. Fix them all, then write the files again. Do not add anything "
                              "the sources do not support:\n\n" + "\n".join(f"- {p}" for p in out["check"]["problems"][:40]), "Fix what the checks found")
            return
        self.data["feature_dir"] = str(intake.parent.relative_to(self.ws)).replace("\\", "/")
        with self.mutex:
            self.data["outputs"] = out
            self.data["version"] += 1
            self._publish(intake)
            self.data["status"] = "done"
            self.data["stage"] = "done"
            self.log("Finished")
            self.save()

    def _publish(self, intake: Path):
        """Copy the requirements to the folder the other agents read. Earlier versions go to history/."""
        self.project.mkdir(exist_ok=True)
        if (self.project / "requirements.json").exists():
            old = self.project / "history" / f"v{self.data['version'] - 1}"
            old.mkdir(parents=True, exist_ok=True)
            for name in REQUIREMENT_FILES:
                if (self.project / name).exists():
                    shutil.copyfile(self.project / name, old / name)
        for name in REQUIREMENT_FILES:
            if (intake / name).exists():
                shutil.copyfile(intake / name, self.project / name)

    def _embed_json(self, path: Path, out: dict):
        """Put the full requirements.json in requirements.md. Copying it is a job for code, not for Claude."""
        md = out["requirements.md"]
        if md is None:
            return
        head = re.split(r"^## Machine-readable copy[ \t]*$", md, maxsplit=1, flags=re.M)[0].rstrip()
        fence = "`" * 3
        out["requirements.md"] = f"{head}\n\n## Machine-readable copy\n{fence}json\n{out['requirements.json'].strip()}\n{fence}\n"
        path.write_text(out["requirements.md"], encoding="utf-8")

    def stop(self, name: str):
        proc = self.procs.get(name)
        if proc:
            claude.kill_tree(proc)

    def update_board(self, body: dict, by: str):
        """One change to the board: a card, starting or finishing a sprint, or its notes."""
        with self.mutex:
            b = self.data["board"]
            if not b:
                raise ValueError("There is no board yet. Run the sprint agent first.")
            action = body.get("action")
            if action == "card":
                board.update_card(b, body.get("id"), body.get("change") or {}, by, self.people())
            elif action == "start":
                board.start_sprint(b, body.get("sprint"), by)
            elif action == "finish":
                board.close_sprint(b, body.get("sprint"), by)
            elif action == "retro":
                sprint = next((x for x in b["sprints"] if x["number"] == body.get("sprint")), None)
                if not sprint:
                    raise ValueError("That sprint does not exist.")
                sprint["retro"] = {k: str((body.get("retro") or {}).get(k) or "")[:2000] for k in ("well", "improve", "actions")}
            else:
                raise ValueError("The board cannot do that.")
            agents.write_sprint_files(self)
            self.save()

    def set_project(self, project: dict):
        with self.mutex:
            if any(x["state"] != "planned" for x in (self.data["board"] or {}).get("sprints", [])):
                raise ValueError("A sprint has started, so the dates cannot change.")
            if self.data["agents"].get("sprint", {}).get("status") == "running":
                raise ValueError("Wait for the sprint agent to finish.")
            self.data["project"] = board.clean_project(project)
            if self.data["board"]:  # the old plan was made for other dates
                self.data["board"] = None
                self.data["agents"].pop("sprint", None)
            self.save()


# --------------------------------------------------------------------------- HTTP

STATIC = {
    "/sit-canvas.css": "sit-canvas.css",
    "/app.js": "app.js",
    "/app.css": "app.css",
    "/logo.png": "logo.png",
    "/banner.jpg": "banner.jpg",
    "/api-docs": "api-docs.html",
    "/api-docs.js": "api-docs.js",
    "/swagger-ui.css": "swagger-ui.css",
    "/swagger-ui-bundle.js": "swagger-ui-bundle.js",
    "/echarts.min.js": "echarts.min.js",
}
API_DOCS_POLICY = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'"
# Prototypes are written by Claude, so they run apart from the app: no sign-in, no requests to the app or other sites.
PREVIEW_POLICY = ("sandbox allow-scripts allow-forms; default-src 'none'; script-src 'self'; img-src 'self' data:; "
                  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; frame-ancestors 'self'")
COOKIE = "intake_login"


class Handler(BaseHTTPRequestHandler):
    server_version = "SpecKitIntake/0.1"

    def log_message(self, fmt, *args):  # quieter console
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def send_json(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def fail(self, msg, status=400):
        self.send_json({"error": msg}, status)

    def read_body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_UPLOAD:
            raise ValueError("That file is larger than 25 MB. Upload a smaller file.")
        return self.rfile.read(n) if n else b""

    def read_json(self) -> dict:
        raw = self.read_body()
        body = json.loads(raw.decode("utf-8")) if raw else {}
        if not isinstance(body, dict):
            raise ValueError("That request is not in the right format.")
        return body

    def same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin in (PUBLIC_URL or None, f"http://{HOST}:{PORT}", f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}")

    def token(self) -> str | None:
        found = SimpleCookie(self.headers.get("Cookie") or "").get(COOKIE)
        return found.value if found else None

    def cookie(self, token: str, age: int) -> dict:
        secure = "; Secure" if PUBLIC_URL.startswith("https://") else ""
        return {"Set-Cookie": f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}{secure}"}

    def session(self, sid: str) -> Session | None:
        """The project, if the signed-in person may see it."""
        s = Session.get(sid)
        return s if s and s.visible_to(self.user) else None

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        if path in ("/", "/index.html") or path.startswith("/s/"):
            return self.file(UI_DIST / "index.html")
        if path in STATIC:
            return self.file(UI_DIST / STATIC[path], policy=API_DOCS_POLICY if path == "/api-docs" else None)
        m = re.fullmatch(r"/preview/([\w-]+)/([\w-]{20,})/([\w.-]*)", path)
        if m:  # the long random part is the key, because a sandboxed page cannot send the sign-in cookie
            s = Session.get(m.group(1))
            token = (s.data["agents"].get("prototype") or {}).get("token") if s else None
            if not token or not secrets.compare_digest(token, m.group(2)):
                return self.fail("Not found", 404)
            return self.file(s.project / "prototype" / "site" / (m.group(3) or "index.html"), policy=PREVIEW_POLICY)
        m = re.fullmatch(r"/package/([\w-]+)/([\w-]{20,})/(.*)", path)
        if m:  # the clickable HTML package, sandboxed like the prototype, with the same kind of key
            s = Session.get(m.group(1))
            token = ((s.data["agents"].get("deploy") or {}).get("package") or {}).get("token") if s else None
            if not token or not secrets.compare_digest(token, m.group(2)):
                return self.fail("Not found", 404)
            f = (s.dir / "package" / (unquote(m.group(3)) or "index.html")).resolve()
            if not f.is_relative_to((s.dir / "package").resolve()):
                return self.fail("Not found", 404)
            return self.file(f, policy=PREVIEW_POLICY)
        if path == "/api/health":
            return self.send_json({"ok": True, "dictation": speech.available})
        self.user = accounts.who(self.token())
        if path == "/api/me":
            return self.send_json({"user": accounts.public(self.user) if self.user else None, "first_account": not accounts.users,
                                   "code_needed": bool(accounts.code), "stacks": agents.STACKS})
        if not self.user:
            return self.fail("Sign in first.", 401)
        if path == "/api/people":
            return self.send_json({"people": accounts.people()})
        if path == "/api/sessions":
            return self.send_json(self.list_sessions(parse_qs(u.query)))
        try:
            if path == "/api/devops":
                return self.send_json(devops_link.me(self.user))
            if path == "/api/devops/projects":
                try:
                    qs = parse_qs(u.query)
                    return self.send_json({"projects": devops_link.projects(self.user, qs.get("org", [""])[0], qs.get("tool", ["azure"])[0])})
                except DevOpsError as e:
                    return self.fail(str(e), 400)
            m = re.fullmatch(r"/api/sessions/([\w-]+)(/.*)?", path)
            s = self.session(m.group(1)) if m else None
            if not s:
                return self.fail("Not found", 404)
            if m.group(2) == "/devops":
                return self.send_json(devops_link.live(s, self.user, fresh="fresh" in u.query))
            if m.group(2) == "/report":
                return self.report(s, parse_qs(u.query))
            return self.get_session(s, m.group(2) or "")
        except DevOpsError as e:
            return self.fail(str(e), 502)

    def list_sessions(self, query: dict) -> dict:
        """One page of the projects this person can see, with a search and a category. Three views: recent (the last
        changed, not archived), all (not archived, newest first) and archived."""
        text = (query.get("q") or [""])[0].strip().lower()[:80]
        category = (query.get("category") or [""])[0]
        view = (query.get("view") or ["all"])[0]
        try:
            page = max(1, int((query.get("page") or ["1"])[0]))
        except ValueError:
            page = 1
        items, categories, counts = [], set(), {"recent": 0, "all": 0, "archived": 0}
        files = sorted(SESSIONS.glob("*/state.json"), reverse=True)
        if view == "recent":
            files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files:
            s = Session.get(f.parent.name)
            if not s or not s.visible_to(self.user):
                continue
            d = s.data
            counts["archived" if d.get("archived") else "all"] += 1
            if bool(d.get("archived")) != (view == "archived"):
                continue
            if d.get("category"):
                categories.add(d["category"])
            if category and d.get("category") != category or text and text not in (d.get("title") or "").lower():
                continue
            items.append(s)
        counts["recent"] = min(RECENT, counts["all"])
        if view == "recent":
            items = items[:RECENT]
        pages = max(1, -(-len(items) // PAGE))
        page = min(page, pages)

        def row(s):
            d = s.data
            item = {k: d.get(k) for k in ("id", "title", "created", "status", "stage", "mode", "auto", "category", "archived")}
            changed = datetime.fromtimestamp((s.dir / "state.json").stat().st_mtime).isoformat(timespec="seconds")
            return {**item, "files": [x["name"] for x in d["documents"]], "devops": bool(d.get("devops")), "changed": changed,
                    "board": (d.get("devops") or {}).get("tool", "azure") if d.get("devops") else None, "mine": s.can_manage(self.user),
                    "answers": sum(a.get("state", "closed") == "closed" for a in d["decisions"])}

        return {"sessions": [row(s) for s in items[(page - 1) * PAGE:page * PAGE]], "total": len(items), "page": page, "pages": pages,
                "categories": sorted(categories, key=str.lower), "counts": counts, "view": view}

    def get_session(self, s: Session, rest: str):
        if not rest:
            return self.send_json(s.public())
        m = re.fullmatch(r"/download/([\w.-]+)", rest)
        if m and s.data.get("feature_dir"):
            name, base = m.group(1), s.ws / s.data["feature_dir"]
            f = base / "spec.md" if name == "spec.md" else s.ws / name if name == "clarifications.md" else base / "intake" / name
            if name in (*REQUIREMENT_FILES, "spec.md", "clarifications.md"):
                return self.file(f, download=name)
        m = re.fullmatch(r"/input/([^/]+)", rest)
        if m:  # a document the person uploaded, only if it is on this session's list
            name = unquote(m.group(1))
            if name in {d["name"] for d in s.data["documents"]}:
                return self.file(s.ws / "input-docs" / name, download=name)
        m = re.fullmatch(r"/project/(.+)", rest)
        if m:
            f = agents.project_file(s, unquote(m.group(1)))
            if f:
                return self.file(f, download=f.name)
        m = re.fullmatch(r"/spec/(.+\.openapi\.json)", rest)
        doc = self.contract(s, unquote(m.group(1))) if m else None
        if doc:  # for Swagger UI: "Try it out" goes to the stand-in API below
            doc["servers"] = [{"url": f"/api/sessions/{s.id}/mock/{unquote(m.group(1))}", "description": "Stand-in with example data"}]
            return self.send_json(doc)
        if rest.startswith("/mock/"):
            return self.mock(s, rest)
        if rest == "/code.zip":
            return self.code_zip(s)
        if rest == "/package.zip":
            folder = s.dir / "package"
            if not ((s.data["agents"].get("deploy") or {}).get("package") and (folder / "index.html").exists()):
                return self.fail("There is no HTML package yet.", 404)
            name = re.sub(r"[^A-Za-z0-9]+", "-", s.data["title"] or "app").strip("-")[:40] or "app"
            return self.send_file(package.zip_bytes(folder, f"{name}-html"), "application/zip", download=f"{name}-html-package.zip")
        return self.fail("Not found", 404)

    def report(self, s: Session, query: dict):
        """A Word or PowerPoint file of the parts the person chose, as a summary or in full."""
        if not (s.data.get("outputs") or {}).get("parsed"):
            return self.fail("The requirements are not ready yet.", 404)
        live = None
        if devops_link.can(self.user, s.data.get("devops")):
            try:
                live = devops_link.live(s, self.user)
            except DevOpsError:
                live = None  # the file is still useful without the DevOps progress
        try:
            body, name = office.make(s.data, (query.get("sections") or [""])[0].split(","), (query.get("level") or ["summary"])[0] == "detail",
                                     (query.get("format") or ["docx"])[0], live if live and live.get("sent") else None)
        except ValueError as e:
            return self.fail(str(e))
        ctype = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}[name.rsplit(".", 1)[1]]
        return self.send_file(body, ctype, download=name)

    def contract(self, s: Session, name: str) -> dict | None:
        f = agents.project_file(s, f"api/{name}")
        return agents.read_json(f) if f else None

    def mock(self, s: Session, rest: str):
        m = re.fullmatch(r"/mock/((?:systems/)?[a-z0-9-]+\.openapi\.json)(/.*)", rest)
        doc = self.contract(s, m.group(1)) if m else None
        if not doc:
            return self.fail("Not found", 404)
        try:
            status, body = contracts.stand_in(doc, self.command, unquote(m.group(2)))
        except (KeyError, TypeError, AttributeError):
            return self.fail("The contract for this operation is not complete.", 500)
        if body is None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            return self.end_headers()
        return self.send_json(body, status)

    def code_zip(self, s: Session):
        folder, out = s.project / "build", io.BytesIO()
        if not folder.exists() or s.data["agents"].get("build", {}).get("status") == "running":
            return self.fail("The code is not ready.", 404)
        skip = {"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "target", "bin", "obj", ".next", ".pytest_cache"}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for at, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if d not in skip]
                for name in (n for n in files if n == ".env.example" or not n.startswith(".env")):  # settings can hold passwords
                    f = Path(at) / name
                    z.write(f, f.relative_to(folder).as_posix())
        return self.send_file(out.getvalue(), "application/zip", download="code.zip")

    def other_method(self):
        """PUT, PATCH and DELETE exist only in the stand-in API."""
        if not self.same_origin():
            return self.fail("Cross-site request refused", 403)
        self.user = accounts.who(self.token())
        m = re.fullmatch(r"/api/sessions/([\w-]+)(/mock/.*)", urlparse(self.path).path)
        s = self.session(m.group(1)) if m and self.user else None
        self.read_body()
        return self.mock(s, m.group(2)) if s else self.fail("Not found", 404)

    do_PUT = do_PATCH = do_DELETE = other_method

    def do_POST(self):
        if not self.same_origin():
            return self.fail("Cross-site request refused", 403)
        u = urlparse(self.path)
        try:
            self.user = accounts.who(self.token())
            if u.path in ("/api/first-account", "/api/sign-in", "/api/sign-out"):
                return self.sign(u.path)
            if not self.user:
                return self.fail("Sign in first.", 401)
            if u.path == "/api/transcribe":
                return self.send_json({"text": speech.transcribe(self.read_body())})
            if u.path == "/api/people":
                body = self.read_json()
                if not accounts.users[self.user]["admin"]:
                    return self.fail("Only the administrator can manage accounts.", 403)
                if body.get("reset"):
                    accounts.set_password(body.get("username"), body.get("password"))
                else:
                    accounts.add(body.get("username"), body.get("name"), body.get("password"))
                return self.send_json({"people": accounts.people()}, 201)
            if u.path == "/api/sessions":
                return self.send_json(Session.create(self.user, self.read_json().get("title", "")).public(), 201)
            if u.path.startswith("/api/devops/"):
                return self.devops_settings(u.path, self.read_json())
            m = re.fullmatch(r"/api/sessions/([\w-]+)(/.+)", u.path)
            s = self.session(m.group(1)) if m else None
            if not s:
                self.read_body()  # read it anyway, or Windows may cut the connection before the answer arrives
                return self.fail("Not found", 404)
            if m.group(2).startswith("/mock/"):
                self.read_body()
                return self.mock(s, m.group(2))
            if m.group(2) == "/documents":
                return self.add_document(s, unquote((parse_qs(u.query).get("name") or [""])[0]))
            if m.group(2) == "/devops/item":
                body = self.read_json()
                return self.send_json(devops_link.change(s, self.user, str(body.get("key")), body.get("change") or {}))
            if not self.change_session(s, m.group(2), self.read_json()):
                return self.fail("Not found", 404)
            return self.send_json({"deleted": s.id} if m.group(2) == "/delete" else s.public())
        except (ValueError, SpeechError, DevOpsError, DeployError) as e:
            return self.fail(str(e))
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"{type(e).__name__}: {e}\n")
            return self.fail("Something went wrong. The window where the app runs shows the details.", 500)

    def send_to_devops(self, s: Session):
        """When the project is in DevOps, a change in the app goes there too. If it cannot, the DevOps page says so."""
        if devops_link.can(self.user, s.data.get("devops")):
            try:
                devops_link.push(s, self.user, ("items",))
            except DevOpsError:
                pass

    def devops_settings(self, path: str, body: dict):
        """Each person's own DevOps organisations. Their DevOps permissions decide what they can do there."""
        if path == "/api/devops/connect":
            return self.send_json(devops_link.connect(self.user, body.get("org"), body.get("token"), str(body.get("tool") or "azure"), str(body.get("email") or "")))
        if path == "/api/devops/disconnect":
            devops_link.disconnect(self.user, body.get("org") or None, str(body.get("tool") or "azure"))
            return self.send_json(devops_link.me(self.user))
        return self.fail("Not found", 404)

    def sign(self, path: str):
        if path == "/api/sign-out":
            accounts.sign_out(self.token())
            return self.send_json({}, headers=self.cookie("", 0))
        body = self.read_json()
        if path == "/api/first-account":
            accounts.set_up(body.get("username"), body.get("name"), body.get("password"), body.get("code"))
        token = accounts.sign_in(body.get("username"), body.get("password"))
        return self.send_json({"user": accounts.public(accounts.who(token))}, headers=self.cookie(token, 12 * 3600))

    def add_document(self, s: Session, name: str):
        if s.data["status"] != "new":
            return self.fail("Documents can only be added before you start.", 409)
        if not name:
            return self.fail("Missing file name")
        body = self.read_body()
        if not body:
            return self.fail("The file is empty.")
        return self.send_json(s.add_document(name, body), 201)

    def change_session(self, s: Session, action: str, body: dict) -> bool:
        """Returns False if there is no such action."""
        if action == "/delete":
            s.delete(self.user)
            return True
        if action == "/archive":
            s.archive(self.user, bool(body.get("archived", True)))
            return True
        if action == "/package/remove":
            agents.remove_package(s)
            return True
        if action == "/deploy/remove":
            agents.remove_deployment(s, body)
            return True
        m = re.fullmatch(r"/agents/(\w+)/(run|stop)", action)
        if m and m.group(1) in agents.NAMES:
            if m.group(2) == "run":
                agents.start(s, m.group(1), body, self.user)
            else:
                s.stop(m.group(1))
            return True
        with s.mutex:  # so that two people cannot answer the same question
            if action == "/start":
                s.start(body.get("description", ""), body.get("auto", False), body.get("project"))
            elif action == "/answer":
                s.answer(body.get("answer", ""))
            elif action == "/retry":
                s.retry()
            elif action == "/change":
                s.change(body.get("text", ""))
            elif action == "/upgrade":
                s.upgrade()
            elif action == "/approve":
                agents.approve(s, body.get("what"), self.user)
                if body.get("what") == "requirements":
                    self.send_to_devops(s)  # approved requirements go to DevOps straight away
            elif action == "/edit":
                s.edit(body, self.user)
                self.send_to_devops(s)
            elif action == "/category":
                s.data["category"] = " ".join(str(body.get("category") or "").split())[:40]
                s.save()
            elif action == "/devops/link":
                devops_link.link(s, self.user, str(body.get("org") or ""), str(body.get("project") or ""), bool(body.get("create")), str(body.get("tool") or "azure"))
            elif action == "/devops/unlink":
                devops_link.unlink(s)
            elif action == "/devops/push":
                parts = tuple(p for p in body.get("parts") or ("items", "tests", "sprints") if p in ("items", "tests", "sprints", "files"))
                devops_link.push(s, self.user, parts or ("items",))
            elif action == "/api-status":
                agents.set_api_status(s, body.get("id"), body.get("status"))
            elif action == "/project":
                s.set_project(body)
            elif action == "/board":
                s.update_board(body, self.user)
            elif action == "/share":
                s.share(body.get("username"), self.user)
            elif action == "/stop":
                s.stop("requirements")
            else:
                return False
        return True

    def file(self, f: Path, download: str | None = None, policy: str | None = None):
        if not f.is_file():
            return self.fail("Not found", 404)
        ctype = {".md": "text/markdown", ".js": "text/javascript", ".json": "application/json"}.get(f.suffix) or mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/json":
            ctype += "; charset=utf-8"
        return self.send_file(f.read_bytes(), ctype, download, policy)

    def send_file(self, data: bytes, ctype: str, download: str | None = None, policy: str | None = None):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-cache")
        # Other sites may not show the app in a frame, where they could trick people into pressing buttons.
        self.send_header("Content-Security-Policy", policy or "frame-ancestors 'self'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(data)


def after_agent(s: Session, name: str, by: str):
    """A new sprint plan, or new code, goes to DevOps when the project is linked."""
    if s.data.get("devops") and name in ("sprint", "build"):
        try:
            devops_link.push(s, by, ("items", "sprints") if name == "sprint" else ("items", "files"))
        except DevOpsError:
            pass


def devops_mcp(s: Session, by: str):
    """The board's own MCP server for the sprint agent, with the sign-in of the person who ran it: Microsoft's for Azure
    DevOps, Atlassian's for Jira. Returns (config file, environment, tools it may use, board name), or None. GitLab's MCP
    server signs in only through a browser, so the agent cannot use it; the app sends the work to GitLab itself."""
    d, node = s.data.get("devops"), agents.find_node()
    if not devops_link.can(by, d):
        return None
    tool = d.get("tool", "azure")
    try:
        if tool == "azure" and node:
            f, env = devops.mcp_config(d["org"], d["project"], s.dir, node, devops_link.creds.header(by, d["org"]))
            return f, env, devops.MCP_READ_TOOLS, f"Azure DevOps project {d['project']}"
        if tool == "jira":
            f, env = boards.jira_mcp_config(devops_link.of(by, d), s.dir)
            return f, env, boards.JIRA_READ_TOOLS, f"Jira project {d['project']} on {d['org']}"
    except DevOpsError:
        return None
    return None


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets a second copy share the port, and either copy may then answer.
    allow_reuse_address = os.name != "nt"


def main():
    if not TEMPLATE.exists():
        sys.exit("engine/template is missing. Run setup.ps1 first.")
    if share := mirror.start(HOME):
        print("Files are saved to", share)
    SESSIONS.mkdir(parents=True, exist_ok=True)
    try:
        srv = Server((HOST, PORT), Handler)
    except OSError as e:
        sys.exit(f"Could not use port {PORT} ({e.strerror}). The app may already be running: close that window, or press Ctrl+C in it, then try again.")
    print(f"Spec Kit intake is running at http://{HOST}:{PORT}  (Ctrl+C to stop)")
    try:
        print("Claude Code:", find_claude())
    except RuntimeError as e:
        print("Warning:", e)
    if accounts.code:
        print("Setup code for the first account:", accounts.code)
    agents.AFTER.append(after_agent)
    agents.DEVOPS_MCP = devops_mcp
    speech.start()
    print("Dictation:", f"whisper.cpp with {speech.model.name}" if speech.available else "off. Run setup.ps1 to add it.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
