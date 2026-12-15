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
  Any turn that ends with an ```intake-question``` block pauses the session until the person answers,
  unless "follow all recommended options" is on, in which case the recommended answers are accepted for them.
"""
from __future__ import annotations

import glob
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from xml.etree import ElementTree

from pdf import pdf_to_images
from speech import SpeechError, speech

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "engine" / "template"
SESSIONS = ROOT / "sessions"
UI_DIST = ROOT / "ui" / "dist"
HOST = os.environ.get("INTAKE_HOST", "127.0.0.1")
PORT = int(os.environ.get("INTAKE_PORT", "8765"))
MAX_UPLOAD = 25 * 1024 * 1024
ALLOWED_EXT = {".pdf", ".docx", ".md", ".txt", ".csv", ".png", ".jpg", ".jpeg"}
TURN_TIMEOUT = int(os.environ.get("INTAKE_TURN_TIMEOUT", "1200"))
MODEL = os.environ.get("INTAKE_MODEL")  # optional, e.g. claude-sonnet-5-5

STAGES = {"detailed": ["interview", "specify", "outputs"], "quick": ["specify", "clarify", "outputs"]}
STAGE_LABEL = {
    "interview": "Preparing the next question",
    "specify": "Writing the first draft of the spec",
    "clarify": "Asking clarification questions",
    "outputs": "Writing requirements and stories",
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


def find_claude() -> str:
    env = os.environ.get("CLAUDE_BIN")
    if env and Path(env).exists():
        return env
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    home = Path.home()
    pats = [
        str(home / ".vscode" / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude.exe"),
        str(home / ".vscode" / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude"),
        str(home / ".local" / "bin" / "claude"),
    ]
    found = [p for pat in pats for p in glob.glob(pat)]
    if not found:
        raise RuntimeError("Claude Code was not found. Set CLAUDE_BIN to the claude executable.")

    def ver(p: str):
        m = re.search(r"claude-code-(\d+)\.(\d+)\.(\d+)", p)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

    return sorted(found, key=ver)[-1]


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


def describe_tool(name: str, args: dict) -> str:
    p = args.get("file_path") or args.get("path") or args.get("pattern") or ""
    p = str(p).replace("\\", "/")
    p = p.split("/workspace/")[-1] if "/workspace/" in p else p
    if name == "Read":
        return f"Reading {p}"
    if name == "Write":
        return f"Writing {p}"
    if name == "Edit":
        return f"Updating {p}"
    if name in ("Glob", "Grep"):
        return f"Searching for {p}"
    if name in ("PowerShell", "Bash"):
        cmd = str(args.get("command", ""))
        m = re.search(r"([\w-]+\.ps1)", cmd)
        return f"Running {m.group(1)}" if m else "Running a command"
    if name == "Skill":
        return f"Using skill {args.get('skill', '')}"
    return f"Using {name}"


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
        self.proc: subprocess.Popen | None = None

    # persistence
    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / "state.json.tmp"
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.dir / "state.json")

    @classmethod
    def create(cls, title: str = "") -> "Session":
        sid = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        s = cls(sid)
        s.data["title"] = title.strip()[:120]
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
        d = dict(self.data)
        d["activity"] = d["activity"][-40:]
        d["stage_label"] = STAGE_LABEL.get(d.get("stage") or "", "")
        d["stages"] = [{"id": st, "label": STAGE_LABEL[st]} for st in self.stages]
        return d

    def log(self, text: str):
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
    def start(self, description: str, auto: bool):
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
        self.run_turn(last["sent"], label="Try again", new=self.data["claude_session"] is None)

    def run_turn(self, prompt: str, label: str, new: bool = False):
        self.data["status"] = "running"
        self.data["error"] = None
        self.data["transcript"].append({"role": "person", "text": label, "sent": prompt, "stage": self.data["stage"], "at": now()})
        self.log(STAGE_LABEL.get(self.data["stage"], "Working"))
        self.save()
        threading.Thread(target=self._turn, args=(prompt, new), daemon=True).start()

    def _cmd(self, prompt: str, new: bool) -> list[str]:
        cmd = [find_claude(), "-p", prompt, "--output-format", "stream-json", "--verbose",
               "--permission-mode", "acceptEdits", "--permission-prompts", "none",
               "--allowedTools", "Read,Write,Edit,Glob,Grep,PowerShell,Skill,Bash(powershell:*),Bash(pwsh:*)",
               "--disallowedTools", "WebFetch,WebSearch",
               "--append-system-prompt", UI_DRIVER]
        if MODEL:
            cmd += ["--model", MODEL]
        if not new and self.data["claude_session"]:
            cmd += ["--resume", self.data["claude_session"]]
        return cmd

    def _turn(self, prompt: str, new: bool):
        result_text, ok = "", False
        try:
            env = dict(os.environ)
            env.pop("CLAUDECODE", None)
            env["SPECIFY_INIT_DIR"] = str(self.ws)
            self.proc = subprocess.Popen(self._cmd(prompt, new), cwd=self.ws, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=env,
                                         text=True, encoding="utf-8", errors="replace")
            started = time.time()
            stderr_buf: list[str] = []
            threading.Thread(target=lambda: stderr_buf.extend(self.proc.stderr), daemon=True).start()
            with (self.dir / "stream.jsonl").open("a", encoding="utf-8") as raw:
                for line in self.proc.stdout:
                    raw.write(line)
                    if time.time() - started > TURN_TIMEOUT:
                        self.proc.kill()
                        raise RuntimeError(f"This step took longer than {TURN_TIMEOUT // 60} minutes and was stopped.")
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    t = ev.get("type")
                    if t == "system" and ev.get("session_id"):
                        self.data["claude_session"] = ev["session_id"]
                    elif t == "assistant":
                        for c in ev.get("message", {}).get("content", []):
                            if c.get("type") == "tool_use":
                                self.log(describe_tool(c.get("name", ""), c.get("input") or {}))
                                self.save()
                    elif t == "result":
                        result_text = ev.get("result") or ""
                        self.data["claude_session"] = ev.get("session_id") or self.data["claude_session"]
                        # A running total for the whole conversation, not the cost of this turn: do not add it up.
                        self.data["cost_usd"] = max(self.data["cost_usd"], round(float(ev.get("total_cost_usd") or 0), 4))
                        ok = not ev.get("is_error")
                        if ev.get("permission_denials"):
                            self.log(f"{len(ev['permission_denials'])} tool request(s) were refused by the safety settings")
            self.proc.wait()
            if not ok:
                tail = "".join(stderr_buf)[-600:]
                raise RuntimeError(result_text or tail or f"Claude Code stopped with exit code {self.proc.returncode}.")
            self._after_turn(result_text)
        except Exception as e:  # noqa: BLE001
            self.data["status"] = "error"
            self.data["error"] = str(e)
            self.log("The step failed")
            self.save()
        finally:
            self.proc = None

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
        for name in ("requirements.md", "requirements.json", "user-stories.md", "technical-stories.md"):
            f = intake / name
            out[name] = f.read_text(encoding="utf-8") if f.exists() else None
        spec = intake.parent / "spec.md"
        out["spec.md"] = spec.read_text(encoding="utf-8") if spec.exists() else None
        try:
            parsed = json.loads(out["requirements.json"] or "")
            out["parsed"] = parsed
            self._embed_json(intake / "requirements.md", out)
            out["check"] = check_requirements(parsed, {d["name"] for d in self.data["documents"]}, self.data["decisions"])
            if isinstance(parsed.get("feature"), dict) and parsed["feature"].get("title"):
                self.data["title"] = str(parsed["feature"]["title"])[:120]
        except json.JSONDecodeError as e:
            out["parsed"] = None
            out["check"] = {"ok": False, "problems": [f"requirements.json does not parse: {e}"]}
        self.data["feature_dir"] = str(intake.parent.relative_to(self.ws)).replace("\\", "/")
        self.data["outputs"] = out
        self.data["status"] = "done"
        self.data["stage"] = "done"
        self.log("Finished")
        self.save()

    def _embed_json(self, path: Path, out: dict):
        """Put the full requirements.json in requirements.md. Copying it is a job for code, not for Claude."""
        md = out["requirements.md"]
        if md is None:
            return
        head = re.split(r"^## Machine-readable copy[ \t]*$", md, maxsplit=1, flags=re.M)[0].rstrip()
        fence = "`" * 3
        out["requirements.md"] = f"{head}\n\n## Machine-readable copy\n{fence}json\n{out['requirements.json'].strip()}\n{fence}\n"
        path.write_text(out["requirements.md"], encoding="utf-8")

    def stop(self):
        if self.proc:
            self.proc.kill()


SOURCE_RE = re.compile(r"input-docs/|\bdescription\b|\bclarification\b|\bproject rules\b", re.I)
ANSWER_RE = re.compile(r"\bC-\d+\b")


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


def check_requirements(d: dict, documents: set[str], answers: list[dict]) -> dict:
    problems = check_sources(d.get("requirements", []), documents) + check_answers(d, answers)
    for key in ("feature", "actors", "requirements", "user_stories", "technical_stories", "assumptions", "open_questions"):
        if key not in d:
            problems.append(f"Missing key: {key}")
    req_ids = {r.get("id") for r in d.get("requirements", [])}
    us_ids = {u.get("id") for u in d.get("user_stories", [])}
    ts_ids = {t.get("id") for t in d.get("technical_stories", [])}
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
    for u in us_ids - covered:
        problems.append(f"{u} has no technical story")
    return {"ok": not problems, "problems": problems,
            "counts": {"requirements": len(req_ids), "user_stories": len(us_ids), "technical_stories": len(ts_ids),
                       "open_questions": len(d.get("open_questions", [])), "assumptions": len(d.get("assumptions", []))}}


# --------------------------------------------------------------------------- HTTP

STATIC = {
    "/sit-canvas.css": "sit-canvas.css",
    "/app.js": "app.js",
    "/app.css": "app.css",
    "/logo.png": "logo.png",
    "/banner.jpg": "banner.jpg",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "SpecKitIntake/0.1"

    def log_message(self, fmt, *args):  # quieter console
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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
        return json.loads(raw.decode("utf-8")) if raw else {}

    def same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return origin is None or origin in (f"http://{HOST}:{PORT}", f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}")

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        if path in ("/", "/index.html") or (path.startswith("/s/")):
            return self.file(UI_DIST / "index.html")
        if path in STATIC:
            return self.file(UI_DIST / STATIC[path])
        if path == "/api/health":
            try:
                return self.send_json({"ok": True, "claude": find_claude(), "template": TEMPLATE.exists(),
                                       "dictation": speech.available})
            except RuntimeError as e:
                return self.send_json({"ok": False, "error": str(e), "dictation": speech.available})
        if path == "/api/sessions":
            items = []
            for f in sorted(SESSIONS.glob("*/state.json"), reverse=True)[:30]:
                try:
                    d = json.loads(f.read_text(encoding="utf-8"))
                    item = {k: d.get(k) for k in ("id", "title", "created", "status", "stage", "mode", "auto")}
                    items.append({**item, "files": [x["name"] for x in d.get("documents", [])],
                                  "answers": sum(a.get("state", "closed") == "closed" for a in d.get("decisions", []))})
                except (OSError, json.JSONDecodeError):
                    continue
            return self.send_json({"sessions": items})
        m = re.fullmatch(r"/api/sessions/([\w-]+)", path)
        if m:
            s = Session.get(m.group(1))
            return self.send_json(s.public()) if s else self.fail("Session not found", 404)
        m = re.fullmatch(r"/api/sessions/([\w-]+)/download/([\w.-]+)", path)
        if m:
            s = Session.get(m.group(1))
            if not s or not s.data.get("feature_dir"):
                return self.fail("Not ready", 404)
            name = m.group(2)
            base = s.ws / s.data["feature_dir"]
            f = base / "spec.md" if name == "spec.md" else s.ws / name if name == "clarifications.md" else base / "intake" / name
            if name not in ("spec.md", "clarifications.md", "requirements.md", "requirements.json", "user-stories.md", "technical-stories.md") or not f.exists():
                return self.fail("Not found", 404)
            return self.file(f, download=name)
        self.fail("Not found", 404)

    def do_POST(self):
        if not self.same_origin():
            return self.fail("Cross-site request refused", 403)
        u = urlparse(self.path)
        path = u.path
        try:
            if path == "/api/sessions":
                body = self.read_json()
                return self.send_json(Session.create(body.get("title", "")).public(), 201)
            if path == "/api/transcribe":
                return self.send_json({"text": speech.transcribe(self.read_body())})
            m = re.fullmatch(r"/api/sessions/([\w-]+)/(documents|start|answer|retry|stop)", path)
            if not m:
                return self.fail("Not found", 404)
            s = Session.get(m.group(1))
            if not s:
                return self.fail("Session not found", 404)
            action = m.group(2)
            if action == "documents":
                if s.data["status"] not in ("new",):
                    return self.fail("Documents can only be added before you start.", 409)
                name = unquote((parse_qs(u.query).get("name") or [""])[0])
                if not name:
                    return self.fail("Missing file name")
                body = self.read_body()
                if not body:
                    return self.fail("The file is empty.")
                return self.send_json(s.add_document(name, body), 201)
            if action == "start":
                if s.data["status"] != "new":
                    return self.fail("This session has already started.", 409)
                body = self.read_json()
                s.start(body.get("description", ""), body.get("auto", False))
            elif action == "answer":
                s.answer(self.read_json().get("answer", ""))
            elif action == "retry":
                s.retry()
            elif action == "stop":
                s.stop()
            return self.send_json(s.public())
        except (ValueError, SpeechError) as e:
            return self.fail(str(e))
        except Exception as e:  # noqa: BLE001
            return self.fail(f"Something went wrong: {e}", 500)

    def file(self, f: Path, download: str | None = None):
        if not f.exists():
            return self.fail("Not found. Run setup.ps1 to build the interface.", 404)
        data = f.read_bytes()
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if f.suffix in (".md",):
            ctype = "text/markdown"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    # On Windows, address reuse lets a second copy share the port, and either copy may then answer.
    allow_reuse_address = os.name != "nt"


def main():
    if not TEMPLATE.exists():
        sys.exit("engine/template is missing. Run setup.ps1 first.")
    SESSIONS.mkdir(exist_ok=True)
    try:
        srv = Server((HOST, PORT), Handler)
    except OSError as e:
        sys.exit(f"Could not use port {PORT} ({e.strerror}). The app may already be running: close that window, or press Ctrl+C in it, then try again.")
    print(f"Spec Kit intake is running at http://{HOST}:{PORT}  (Ctrl+C to stop)")
    try:
        print("Claude Code:", find_claude())
    except RuntimeError as e:
        print("Warning:", e)
    speech.start()
    print("Dictation:", f"whisper.cpp with {speech.model.name}" if speech.available else "off. Run setup.ps1 to add it.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
