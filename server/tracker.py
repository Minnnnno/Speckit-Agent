"""Connects the app's projects to Azure DevOps: link a project, send the work, read it back, and make changes.

The work itself (requirements, stories, tasks, tests, sprints) lives in DevOps. The app keeps only which DevOps work item
is which of ours, in the project's state under "devops". Every call uses the signed-in person's own DevOps sign-in.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

import board
import devops
from devops import DevOpsError

SKIP = {"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "target", "bin", "obj", ".next", ".pytest_cache", "sit-canvas", "history", ".mcp-devops.json"}
BRANCH = "software-factory"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Tracker:
    def __init__(self, data_folder: Path, local_only: bool):
        self.creds = devops.Credentials(data_folder, local_only)
        self.cache: dict[tuple[str, str], tuple[float, dict]] = {}
        self.lock = threading.Lock()

    def client(self, user: str, org: str) -> devops.Client:
        if not org:
            raise DevOpsError("Choose the DevOps organisation first.")
        return devops.Client(org, self.creds.header(user, org))

    def me(self, user: str) -> dict:
        return self.creds.status(user)

    def connect(self, user: str, org: str, token: str | None) -> dict:
        return self.creds.connect(user, org, token)

    def projects(self, user: str, org: str) -> list[dict]:
        return self.client(user, devops.org_name(org)).projects()

    @staticmethod
    def check_project(client: devops.Client, name: str) -> dict:
        p = client.project(name)
        if not p:
            raise DevOpsError(f"There is no DevOps project called {name} in {client.org}, or you cannot see it.")
        types = {t["name"] for t in client.call("GET", f"{devops.q(name)}/_apis/wit/workitemtypes")["value"]}
        if devops.REQUIREMENT_TYPE not in types or "User Story" not in types:
            raise DevOpsError(f"{name} does not use the {devops.PROCESS_NAME} process, which the agents need. Make a new DevOps project instead.")
        return p

    def create_project(self, user: str, org: str, name: str) -> dict:
        """Our process (made in the organisation if needed) and a new project that uses it. DevOps decides who may do this."""
        c = self.client(user, devops.org_name(org))
        name = " ".join(str(name or "").split())[:64]
        if not name:
            raise DevOpsError("Enter a name for the DevOps project.")
        if c.project(name):
            raise DevOpsError(f"{org} already has a project called {name}. Choose it from the list, or use another name.")
        try:
            return c.create_project(name, c.ensure_process())
        except DevOpsError as e:
            if "permission" in str(e).lower() or "not authorized" in str(e).lower():
                raise DevOpsError(f"DevOps did not let you make a project in {org}. Ask its administrator to make one with the {devops.PROCESS_NAME} process, or to give you the right to.") from None
            raise

    # one app project
    def link(self, s, user: str, org: str, project: str, create: bool = False):
        org = devops.org_name(org)
        project = " ".join(str(project or "").split())[:64]
        if not project:
            raise DevOpsError("Choose the DevOps project.")
        c = self.client(user, org)
        p = self.create_project(user, org, project) if create else self.check_project(c, project)
        with s.mutex:
            old = s.data.get("devops") or {}
            same = old.get("org") == c.org and old.get("project") == p["name"]
            s.data["devops"] = {**(old if same else {}), "org": c.org, "project": p["name"], "linked_by": user, "linked": now(),
                                "url": f"https://dev.azure.com/{c.org}/{devops.q(p['name'])}"}
            s.save()

    def unlink(self, s):
        with s.mutex:
            if (s.data.get("devops") or {}).get("sync", {}).get("status") == "running":
                raise DevOpsError("Wait for the send to DevOps to finish.")
            s.data["devops"] = None
            s.save()

    def push(self, s, user: str, parts: tuple[str, ...] = ("items", "tests", "sprints")):
        """Send the project to DevOps, in the background. Safe to repeat: only what changed is sent."""
        d = s.data.get("devops")
        if not d:
            raise DevOpsError("Choose the DevOps project first.")
        if not s.data.get("outputs") or not (s.data["outputs"].get("parsed") or {}).get("epics"):
            raise DevOpsError("Finish the requirements first.")
        client = self.client(user, d["org"])  # fails now, not in the background, if the person is not connected
        with s.mutex:
            if (d.get("sync") or {}).get("status") == "running":
                d["again"] = sorted(set(d.get("again") or []) | set(parts))  # sent when this send ends, so no change is lost
                s.save()
                return
            d["sync"] = {"status": "running", "by": user, "started": now(), "activity": [], "error": None, "parts": list(parts)}
            s.save()
        threading.Thread(target=self._push, args=(s, client, parts), daemon=True).start()

    def _push(self, s, client: devops.Client, parts: tuple[str, ...]):
        d = s.data["devops"]
        sync = d["sync"]

        def log(text: str):
            with s.mutex:
                sync["activity"].append({"at": now(), "text": text})
                s.save()

        try:
            reqs = s.data["outputs"]["parsed"]
            apis = s.data.get("api_index")
            items = board.work_items(reqs, apis)
            log("Sending the work items")
            new = devops.push(client, d["project"], reqs, apis, s.data["title"], items, d, log)
            with s.mutex:
                d.update(new)
                s.save()
            if "tests" in parts:
                log("Making the test plan")
                found = devops.push_tests(client, d["project"], reqs, s.data["title"], d["ids"], log)
                with s.mutex:
                    d.update(found)
                    s.save()
            if "sprints" in parts and s.data.get("board"):
                log("Making the sprints")
                found = devops.push_sprints(client, d["project"], s.data["board"], d["ids"], log)
                with s.mutex:
                    d.update(found)
                    s.save()
            log("Writing the traceability page in the wiki")
            live = devops.read_board(client, d["project"], d["ids"], d.get("sprints") or {})
            tr = devops.trace(reqs, items, live, self.test_results(s))
            url = client.wiki_page(d["project"], "/Software Factory/Traceability", wiki_text(s.data["title"], reqs, tr, d))
            with s.mutex:
                d["wiki_url"] = url
                s.save()
            if "files" in parts:
                log("Sending the project files to the DevOps repository")
                url = push_files(client, d["project"], s.project, s.dir / "devops-repo", s.data["title"])
                with s.mutex:
                    d["repo_url"] = url
                    s.save()
            with s.mutex:
                sync.update(status="done", finished=now())
                again = d.pop("again", None)
                s.save()
            self.forget(s)
            if again:
                with s.mutex:
                    d["sync"] = sync = {"status": "running", "by": sync["by"], "started": now(), "activity": [], "error": None, "parts": again}
                    s.save()
                self._push(s, client, tuple(again))
        except Exception as e:  # noqa: BLE001
            with s.mutex:
                sync.update(status="error", error=str(e)[:800], finished=now())
                s.save()

    @staticmethod
    def test_results(s) -> dict:
        """The production agent's own test report: passed, failed or not run, by test ID."""
        report = (s.data["agents"].get("build") or {}).get("report") or {}
        return {t.get("id"): t.get("status") for t in report.get("tests", [])}

    def forget(self, s):
        with self.lock:
            self.cache = {k: v for k, v in self.cache.items() if k[0] != s.id}

    def live(self, s, user: str, fresh: bool = False) -> dict:
        """The project as DevOps has it now, with velocity and traceability. Kept for 20 seconds."""
        d = s.data.get("devops")
        if not d or not d.get("ids"):
            return {"linked": bool(d), "sent": False}
        key = (s.id, user)
        with self.lock:
            hit = self.cache.get(key)
        if hit and not fresh and hit[0] > time.time():
            return hit[1]
        c = self.client(user, d["org"])
        reqs = s.data["outputs"]["parsed"]
        items = board.work_items(reqs, s.data.get("api_index"))
        live = devops.read_board(c, d["project"], d["ids"], d.get("sprints") or {})
        tr = devops.trace(reqs, items, live, self.test_results(s))
        epics = reqs.get("epics", [])
        out = {"linked": True, "sent": True, "items": live, "members": c.members(d["project"]),
               "metrics": devops.metrics(live, s.data.get("board")), "trace": tr["requirements"],
               "graphs": {"all": devops.mermaid(reqs, tr), **{e["id"]: devops.mermaid(reqs, tr, e["id"]) for e in epics}},
               "read": now()}
        with s.mutex:  # the sprint agent plans with the measured velocity
            d["velocity"] = out["metrics"]["velocity"]
        with self.lock:
            self.cache[key] = (time.time() + 20, out)
        return out

    def change(self, s, user: str, key: str, change: dict) -> dict:
        d = s.data.get("devops") or {}
        item = (d.get("ids") or {}).get(key)
        if not item:
            raise DevOpsError("That work item is not in DevOps yet. Send the project first.")
        c = self.client(user, d["org"])
        members = c.members(d["project"]) if "assignee" in change else []
        devops.update(c, d["project"], item, change, members)
        self.forget(s)
        return self.live(s, user, fresh=True)


def wiki_text(title: str, reqs: dict, tr: dict, d: dict) -> str:
    """The traceability page for the DevOps wiki. DevOps draws the Mermaid graphs itself."""
    rows = tr["requirements"]
    done = sum(r["status"] == "done" for r in rows)
    out = [f"# Traceability: {title}", "", f"Written by the Software Factory app on {now()[:10]}. Do not edit this page: the app writes it again each time it sends the project.", "",
           f"{done} of {len(rows)} requirements are done. A requirement is done when all its work items are closed and none of its tests failed.", "",
           "| Requirement | FR or NFR | User stories | Work done | Tests | Status |", "|---|---|---|---|---|---|"]
    ids = d.get("ids") or {}
    link = lambda k: f"#{ids[k]}" if k in ids else k
    for r in rows:
        out.append(f"| {link(r['id'])} {r['statement'][:80].replace('|', '/')} | {r['type']} | {', '.join(r['stories']) or 'none'} | "
                   f"{len(r['work_done'])} of {len(r['work'])} | {len(r['tests_passed'])} passed, {len(r['tests_failed'])} failed of {len(r['tests'])} | {r['status']} |")
    for e in reqs.get("epics", []):
        out += ["", f"## {e['id']}: {e['name']}", "", "::: mermaid", devops.mermaid(reqs, tr, e["id"]), ":::"]
    return "\n".join(out) + "\n"


def push_files(client: devops.Client, project: str, folder: Path, repo: Path, title: str) -> str:
    """Copy the project files (requirements, prototype, API contracts, code, sprint documents) to the DevOps Git
    repository, on their own branch, so the team's own branches are never touched. Settings files with passwords stay out."""
    git = shutil.which("git")
    if not git:
        raise DevOpsError("Git is not installed, so the files cannot be sent to the DevOps repository.")
    repos = client.call("GET", f"{devops.q(project)}/_apis/git/repositories")["value"]
    if not repos:
        raise DevOpsError("The DevOps project has no Git repository.")
    remote = repos[0]["remoteUrl"]
    # The sign-in goes in the environment, never in the command line or in a file.
    env = {**os.environ, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraheader", "GIT_CONFIG_VALUE_0": f"Authorization: {client.auth}",
           "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}

    def run(*args: str, ok: bool = False) -> subprocess.CompletedProcess:
        r = subprocess.run([git, "-C", str(repo), *args], capture_output=True, text=True, env=env, timeout=300, stdin=subprocess.DEVNULL)
        if r.returncode and not ok:
            raise DevOpsError(f"Git could not send the files: {(r.stderr or r.stdout).strip()[-300:]}")
        return r

    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        run("init", "-q")
        run("config", "user.name", "Software Factory app")
        run("config", "user.email", "software-factory@localhost")
        run("remote", "add", "origin", remote)
    have = run("fetch", "-q", "origin", BRANCH, ok=True).returncode == 0
    for child in repo.iterdir():
        if child.name != ".git":
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    for at, dirs, files in os.walk(folder):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for name in files:
            if name.startswith(".env") and name != ".env.example":
                continue
            src = Path(at) / name
            dst = repo / src.relative_to(folder)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    if have:
        run("reset", "-q", "--soft", "FETCH_HEAD")
    run("add", "-A")
    if run("diff", "--cached", "--quiet", ok=True).returncode == 0 and have:
        return f"{remote.split('@')[-1] if '@' in remote else remote}?version=GB{BRANCH}"
    run("commit", "-q", "-m", f"Software Factory: {title}"[:200])
    run("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    web = repos[0].get("webUrl") or remote
    return f"{web}?version=GB{BRANCH}"
