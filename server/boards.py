"""GitLab and Jira: the other two boards, next to Azure DevOps (devops.py). Standard library only.

Each person connects with their own sign-in: a GitLab personal access token, or a Jira (Atlassian) email and API token.
The app writes the work itself, through their REST APIs, so the items always match the requirements. It reads them back in
the same shape as Azure DevOps, so the overview, the sprint board and traceability work the same for all three.

What goes where:
                     GitLab                                   Jira
  each epic          issue, label Epic                        Epic
  each user story    issue, label User story, linked to epic  Story, under its Epic
  each requirement   issue, labels Requirement and FR or NFR  Task, labels requirement and fr or nfr, linked to its stories
  each task          issue, label Task, linked to its story   Sub-task under its story (Task if it has none)
  each test          issue, label Test case                   Task, label test-case, linked to its story
  each sprint        milestone Sprint N                       sprint on the project's Scrum board
  points             label Points::N                          the Story points field
  in progress        label Doing                              a status in the In progress category
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from devops import DONE, DevOpsError, _open, _seal
from requirements import kind as req_kind

TOOLS = {"gitlab": "GitLab", "jira": "Jira"}
TYPE = {"epic": "Epic", "story": "User Story", "requirement": "Requirement", "task": "Task", "test": "Test Case"}  # as Azure DevOps names them
GITLAB_LABEL = {"epic": "Epic", "story": "User story", "requirement": "Requirement", "task": "Task", "test": "Test case"}
DOING = "Doing"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def site_url(tool: str, given: str) -> str:
    """The site's address, checked: https, and not an address inside the network the app runs in."""
    given = str(given or "").strip().rstrip("/")
    if tool == "gitlab" and not given:
        given = "https://gitlab.com"
    if given and "://" not in given:
        given = "https://" + given
    u = urllib.parse.urlparse(given)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise DevOpsError(f"Enter the {TOOLS[tool]} address, starting with https://" + (" (for Jira, like https://your-team.atlassian.net)" if tool == "jira" else ""))
    if tool == "jira" and not u.hostname.endswith(".atlassian.net"):
        raise DevOpsError("The app works with Jira Cloud: an address like https://your-team.atlassian.net")
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or 443)}
    except socket.gaierror:
        raise DevOpsError(f"Could not find {u.hostname}. Check the address.") from None
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            if os.environ.get("INTAKE_ALLOW_PRIVATE_SITES") != "1":
                raise DevOpsError(f"{u.hostname} is a private address, which the app does not call. Ask the app's administrator.")
    return f"https://{u.hostname}" + (f":{u.port}" if u.port else "")


# --------------------------------------------------------------------------- sign-ins

class Credentials:
    """Each person's GitLab and Jira sign-ins, encrypted, in data/board-tokens.json: {user: {tool: {site: {...}}}}."""

    def __init__(self, folder: Path):
        self.file, self.lock = folder / "board-tokens.json", threading.Lock()

    def _all(self) -> dict:
        return json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}

    def _save(self, data: dict):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.file)

    def sites(self, user: str, tool: str) -> dict:
        return ((self._all().get(user) or {}).get(tool)) or {}

    def status(self, user: str) -> dict:
        mine = self._all().get(user) or {}
        return {t: [{"name": site, "user": x.get("name", "")} for site, x in sorted((mine.get(t) or {}).items())] for t in TOOLS}

    def connect(self, user: str, tool: str, site: str, token: str, email: str = "") -> dict:
        if tool not in TOOLS:
            raise DevOpsError("Choose Azure DevOps, GitLab or Jira.")
        site = site_url(tool, site)
        token, email = str(token or "").strip(), str(email or "").strip()
        if not 16 <= len(token) <= 400 or not re.fullmatch(r"[A-Za-z0-9+/=._:-]+", token):
            raise DevOpsError(f"That does not look like a {TOOLS[tool]} token. Copy it again.")
        if tool == "jira" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise DevOpsError("Enter the email address of your Atlassian account.")
        client = make_client(tool, site, token, email)
        try:
            me = client.me()
        except DevOpsError as e:
            if "did not accept" in str(e):
                raise DevOpsError("GitLab did not accept that token. Check it, and that it has the api scope." if tool == "gitlab"
                                  else "Jira did not accept that email and API token. Check both, and that the account can open this site.") from None
            raise
        with self.lock:
            data = self._all()
            data.setdefault(user, {}).setdefault(tool, {})[site] = {"token": _seal(token), "email": email, "name": me, "at": now()}
            self._save(data)
        return self.status(user)

    def disconnect(self, user: str, tool: str, site: str):
        with self.lock:
            data = self._all()
            (data.get(user) or {}).get(tool, {}).pop(site, None)
            self._save(data)

    def can(self, user: str, tool: str, site: str) -> bool:
        return site in self.sites(user, tool)

    def client(self, user: str, tool: str, site: str):
        x = self.sites(user, tool).get(site)
        if not x:
            raise DevOpsError(f"Connect to {site} first, on the board page.")
        return make_client(tool, site, _open(x["token"]), x.get("email", ""))


def make_client(tool: str, site: str, token: str, email: str = ""):
    return GitLab(site, token) if tool == "gitlab" else Jira(site, email, token)


# --------------------------------------------------------------------------- what the app keeps on a board

def wanted(reqs: dict, board_items: dict) -> list[dict]:
    """Every item, parents first, in plain words. The same for GitLab and Jira."""
    out = []
    stories = {u["id"]: u for u in reqs.get("user_stories", [])}
    for e in reqs.get("epics", []):
        out.append({"key": e["id"], "kind": "epic", "title": f"{e['id']}: {e['name']}", "parent": None, "related": [],
                    "text": f"{e.get('summary', '')}\n\nWhy it matters: {e.get('business_value', '')}", "labels": []})
    for u in stories.values():
        crit = "\n".join(f"- {c}" for c in u.get("acceptance_criteria", []))
        out.append({"key": u["id"], "kind": "story", "title": f"{u['id']}: {u['title']}", "parent": u.get("epic"), "related": [],
                    "text": f"As a {u.get('as_a', '')}, I want {u.get('i_want', '')}, so that {u.get('so_that', '')}.\n\nAcceptance criteria:\n{crit}", "labels": []})
    for r in reqs.get("requirements", []):
        k = req_kind(r)
        acc = "\n".join(f"- {a}" for a in r.get("acceptance", []))
        out.append({"key": r["id"], "kind": "requirement", "title": f"{r['id']}: {r['statement'][:200]}", "parent": None,
                    "related": [u["id"] for u in stories.values() if r["id"] in u.get("requirements", [])],
                    "text": f"{r['statement']}\n\n{acc}\n\nSource: {r.get('source', '')}".strip(), "labels": [k] + (["assumption"] if r.get("status") != "decided" else [])})
    for i in board_items.values():
        parent = (i["stories"] or [None])[0] if i["kind"] == "issue" else None
        out.append({"key": i["id"], "kind": "task", "title": f"{i['id']}: {i['title']}", "parent": parent, "points": i["points"],
                    "related": i["stories"][1:] + i.get("requirements", []), "text": i.get("description", ""),
                    "labels": [{"issue": "", "api-request": "API request", "nfr": "NFR"}[i["kind"]]] if i["kind"] != "issue" else []})
    for t in reqs.get("test_plan", []):
        story = stories.get(t.get("story") or "")
        n = t.get("criterion")
        criterion = story["acceptance_criteria"][n - 1] if story and isinstance(n, int) and 0 < n <= len(story["acceptance_criteria"]) else t["title"]
        out.append({"key": t["id"], "kind": "test", "title": f"{t['id']}: {t['title']}", "parent": None,
                    "related": ([t["story"]] if t.get("story") else []) + t.get("requirements", []),
                    "text": f"Set up: {t.get('data') or 'no special data'}\n\nCheck: {criterion}\n\nExpected: {t.get('expected', '')}", "labels": [t.get("level") or ""]})
    for w in out:
        w["labels"] = [x for x in w["labels"] if x]
    return out


def mark(w: dict) -> str:
    return hashlib.sha256(json.dumps({k: w.get(k) for k in ("title", "text", "labels", "parent")}, sort_keys=True).encode()).hexdigest()[:16]


def push(client, project: str, reqs: dict, title: str, board_items: dict, state: dict, log=lambda t: None) -> dict:
    """Create or update every item, then the links. Only what changed in the app since the last send is sent, so edits made
    on the board stay. Items for things that were removed from the requirements are closed, never deleted."""
    ids: dict = dict(state.get("ids") or {})
    sent: dict = dict(state.get("sent") or {})
    kinds: dict = dict(state.get("kinds") or {})
    want = wanted(reqs, board_items)
    there = client.existing(project, list(ids.values())) if ids else set()
    for k in [k for k, v in ids.items() if v not in there]:
        ids.pop(k)  # deleted on the board: make it again
    made = changed = 0
    for w in want:
        m = mark(w)
        kinds[w["key"]] = w["kind"]
        if w["key"] in ids and sent.get(w["key"]) == m:
            continue
        parent = ids.get(w["parent"]) if w.get("parent") else None
        ids[w["key"]] = client.save(project, w, ids.get(w["key"]), parent, first=w["key"] not in ids)
        made += w["key"] not in sent
        changed += w["key"] in sent
        sent[w["key"]] = m
    log(f"{client.NAME}: {made} items created, {changed} updated")
    links = {(ids[w["key"]], ids[k]) for w in want for k in ([w["parent"]] if w.get("parent") else []) + w["related"] if k in ids and k != w["key"]}
    added = client.link(project, links)
    if added:
        log(f"{client.NAME}: {added} links added")
    gone = [k for k in ids if k not in {w["key"] for w in want} and k not in (state.get("removed") or [])]
    for k in gone:
        client.close(project, ids[k], removed=True)
    if gone:
        log(f"{client.NAME}: {len(gone)} items closed as removed, because they are no longer in the requirements")
    revived = set(state.get("removed") or []) & {w["key"] for w in want}
    for k in revived:
        client.reopen(project, ids[k])
    return {**state, "ids": ids, "sent": sent, "kinds": kinds, "removed": sorted((set(state.get("removed", [])) - revived) | set(gone)), "pushed": now()}


def push_sprints(client, project: str, board_data: dict, ids: dict, log=lambda t: None) -> dict:
    found = client.sprints(project, board_data["sprints"])
    if not found:
        log(f"{client.NAME}: no sprints made. " + client.NO_SPRINTS)
        return {"sprints": {}}
    moved = 0
    for c in board_data["cards"]:
        if c["id"] in ids and not c.get("removed"):
            client.place(project, ids[c["id"]], found.get(str(c["sprint"])), c["points"])
            moved += 1
    log(f"{client.NAME}: {len(found)} sprints, {moved} tasks placed")
    return {"sprints": found}


# --------------------------------------------------------------------------- talking to them

class Base:
    NAME = ""
    NO_SPRINTS = ""

    def __init__(self, site: str, headers: dict):
        self.site, self.headers = site, headers

    def call(self, method: str, url: str, body=None, ok404: bool = False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url if url.startswith("https://") else self.site + url, data=data, method=method,
                                     headers={**self.headers, "Content-Type": "application/json", "Accept": "application/json"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    text = r.read().decode("utf-8", "replace")
                    return json.loads(text) if text.strip().startswith(("{", "[")) else text
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:800]
                if e.code == 404 and ok404:
                    return None
                if e.code in (429, 503) and attempt < 2:
                    time.sleep(min(int(e.headers.get("Retry-After") or 3), 30))
                    continue
                if e.code == 401:
                    raise DevOpsError(f"{self.NAME} did not accept your sign-in. Connect your account again.") from None
                if e.code == 403:
                    raise DevOpsError(f"{self.NAME} did not allow that: your account does not have the right to do it in this project.") from None
                try:
                    j = json.loads(detail)
                    msg = j.get("message") or j.get("errorMessage") or j.get("error") or "; ".join(j.get("errorMessages") or []) or json.dumps(j.get("errors") or j)
                except (json.JSONDecodeError, AttributeError):
                    msg = detail
                raise DevOpsError(f"{self.NAME} said: {msg}"[:600]) from None
            except urllib.error.URLError as e:
                raise DevOpsError(f"Could not reach {self.site} ({e.reason}).") from None
        raise DevOpsError(f"{self.NAME} is busy. Try again in a minute.")


class GitLab(Base):
    NAME = "GitLab"
    NO_SPRINTS = ""

    def __init__(self, site: str, token: str):
        super().__init__(site, {"PRIVATE-TOKEN": token})
        self.token = token
        self._pid: dict[str, int] = {}

    def git_auth(self) -> str:
        return "Basic " + base64.b64encode(f"oauth2:{self.token}".encode()).decode()

    def me(self) -> str:
        u = self.call("GET", "/api/v4/user")
        return u.get("name") or u.get("username") or "you"

    def projects(self) -> list[dict]:
        out = self.call("GET", "/api/v4/projects?membership=true&min_access_level=30&per_page=100&order_by=last_activity_at&simple=true")
        return [{"name": p["path_with_namespace"], "ready": True} for p in out]

    def project(self, name: str) -> dict | None:
        return self.call("GET", f"/api/v4/projects/{urllib.parse.quote(name, safe='')}", ok404=True)

    def create_project(self, name: str) -> dict:
        p = self.call("POST", "/api/v4/projects", {"name": name, "visibility": "private", "initialize_with_readme": True})
        return {"name": p["path_with_namespace"], "url": p["web_url"]}

    def pid(self, project: str) -> int:
        if project not in self._pid:
            p = self.project(project)
            if not p:
                raise DevOpsError(f"There is no GitLab project {project}, or you cannot see it.")
            self._pid[project] = p["id"]
        return self._pid[project]

    def link_info(self, project: str) -> dict:
        p = self.project(project) or {}
        web = p.get("web_url") or f"{self.site}/{project}"
        return {"url": web, "links": [{"label": "Issues", "url": f"{web}/-/issues"}, {"label": "Board", "url": f"{web}/-/boards"},
                                      {"label": "Milestones (sprints)", "url": f"{web}/-/milestones"}]}

    def _issues(self, project: str, iids: list[int]) -> list[dict]:
        out = []
        for i in range(0, len(iids), 50):
            q = "&".join(f"iids[]={n}" for n in iids[i:i + 50])
            out += self.call("GET", f"/api/v4/projects/{self.pid(project)}/issues?{q}&per_page=100&scope=all")
        return out

    def existing(self, project: str, iids: list) -> set:
        return {x["iid"] for x in self._issues(project, [int(i) for i in iids])}

    def save(self, project: str, w: dict, iid, parent, first: bool) -> int:
        labels = [GITLAB_LABEL[w["kind"]], *w["labels"], "software-factory"]
        text = w["text"] + (f"\n\nPart of #{parent}" if parent else "")
        body = {"title": w["title"][:255], "description": text[:100000]}
        if first:
            body["labels"] = ",".join(labels + ([f"Points::{w['points']}"] if w.get("points") is not None else []))
            return self.call("POST", f"/api/v4/projects/{self.pid(project)}/issues", body)["iid"]
        body["add_labels"] = ",".join(labels)
        self.call("PUT", f"/api/v4/projects/{self.pid(project)}/issues/{iid}", body)
        return iid

    def link(self, project: str, pairs: set) -> int:
        pid, added, have = self.pid(project), 0, {}
        for a, b in sorted(pairs):
            if a not in have:
                have[a] = {x["iid"] for x in self.call("GET", f"/api/v4/projects/{pid}/issues/{a}/links")}
            if b in have[a]:
                continue
            try:
                self.call("POST", f"/api/v4/projects/{pid}/issues/{a}/links", {"target_project_id": pid, "target_issue_iid": b, "link_type": "relates_to"})
                added += 1
            except DevOpsError:
                pass  # already linked from the other side
            have[a].add(b)
            if b in have:
                have[b].add(a)
        return added

    def close(self, project: str, iid, removed: bool = False):
        self.call("PUT", f"/api/v4/projects/{self.pid(project)}/issues/{iid}", {"state_event": "close", **({"add_labels": "Removed"} if removed else {})})

    def reopen(self, project: str, iid):
        self.call("PUT", f"/api/v4/projects/{self.pid(project)}/issues/{iid}", {"state_event": "reopen", "remove_labels": "Removed"})

    def sprints(self, project: str, sprints: list[dict]) -> dict:
        pid, found = self.pid(project), {}
        have = {m["title"]: m["id"] for m in self.call("GET", f"/api/v4/projects/{pid}/milestones?per_page=100")}
        for s in sprints:
            name = f"Sprint {s['number']}"
            if name not in have:
                have[name] = self.call("POST", f"/api/v4/projects/{pid}/milestones", {"title": name, "start_date": s["start"], "due_date": s["end"],
                                                                                    "description": s.get("goal", "")})["id"]
            found[str(s["number"])] = have[name]
        return found

    def place(self, project: str, iid, sprint, points):
        old = next(iter(self._issues(project, [int(iid)])), {})
        stale = [x for x in old.get("labels", []) if x.startswith("Points::") and x != f"Points::{points}"]
        self.call("PUT", f"/api/v4/projects/{self.pid(project)}/issues/{iid}", {"milestone_id": sprint or 0, "add_labels": f"Points::{points}",
                                                                              "remove_labels": ",".join(stale)})

    def read(self, project: str, ids: dict, kinds: dict) -> dict:
        by = {int(v): k for k, v in ids.items()}
        out = {}
        for x in self._issues(project, list(by)):
            labels = x.get("labels", [])
            pts = next((int(n) for n in (re.fullmatch(r"Points::(\d+)", lab) for lab in labels) for n in ([n.group(1)] if n else [])), None)
            state = "Removed" if "Removed" in labels else "Closed" if x["state"] == "closed" else "Active" if DOING in labels else "New"
            who = (x.get("assignees") or [{}])[0] if x.get("assignees") else {}
            k = by[x["iid"]]
            out[k] = {"devops_id": x["iid"], "type": TYPE.get(kinds.get(k, ""), "Task"), "title": x["title"], "state": state,
                      "assignee": who.get("name", ""), "assignee_email": who.get("username", ""),
                      "iteration": f"{project}\\{(x.get('milestone') or {}).get('title', '')}" if x.get("milestone") else project, "points": pts,
                      "closed": (x.get("closed_at") or "")[:10] or None, "changed": (x.get("updated_at") or "")[:19], "changed_by": "", "url": x["web_url"]}
        return out

    def members(self, project: str) -> list[dict]:
        r = self.call("GET", f"/api/v4/projects/{self.pid(project)}/members/all?per_page=100")
        return sorted(({"id": m["id"], "name": m["name"], "email": m["username"]} for m in r if m.get("state") == "active"), key=lambda m: m["name"].lower())

    def update(self, project: str, iid, change: dict, members: list[dict], sprints: dict):
        body: dict = {}
        if "state" in change:
            st = change["state"]
            if st not in ("New", "Active", "Resolved", "Closed"):
                raise DevOpsError("That is not a state the app knows.")
            body.update({"state_event": "close"} if st in DONE else {"state_event": "reopen", **({"add_labels": DOING} if st == "Active" else {"remove_labels": DOING})})
        if "assignee" in change:
            m = next((m for m in members if m["email"] == change["assignee"]), None)
            if change["assignee"] and not m:
                raise DevOpsError("That person is not a member of the GitLab project. Add them in GitLab first.")
            body["assignee_ids"] = [m["id"]] if m else []
        if "sprint" in change:
            body["milestone_id"] = (sprints.get(str(change["sprint"])) or 0) if change["sprint"] else 0
        if "points" in change:
            if type(change["points"]) is not int or not 0 <= change["points"] <= 21:
                raise DevOpsError("Points must be a whole number from 0 to 21.")
            old = next(iter(self._issues(project, [int(iid)])), {})
            stale = [x for x in old.get("labels", []) if x.startswith("Points::") and x != f"Points::{change['points']}"]
            body["add_labels"] = ",".join(filter(None, [body.get("add_labels"), f"Points::{change['points']}"]))
            body["remove_labels"] = ",".join(filter(None, [body.get("remove_labels"), *stale]))
        if not body:
            raise DevOpsError("Nothing to change.")
        self.call("PUT", f"/api/v4/projects/{self.pid(project)}/issues/{iid}", body)

    def wiki_page(self, project: str, slug: str, text: str) -> str:
        pid = self.pid(project)
        path = f"/api/v4/projects/{pid}/wikis/{urllib.parse.quote(slug, safe='')}"
        title = slug.rsplit("/", 1)[-1]
        if self.call("GET", path, ok404=True):
            self.call("PUT", path, {"content": text, "title": title})
        else:
            self.call("POST", f"/api/v4/projects/{pid}/wikis", {"content": text, "title": slug})
        return f"{self.link_info(project)['url']}/-/wikis/{slug}"

    def repo(self, project: str) -> tuple[str, str]:
        p = self.project(project) or {}
        return p["http_url_to_repo"], p["web_url"]


class Jira(Base):
    NAME = "Jira"
    NO_SPRINTS = "The Jira project has no Scrum board. Make one in Jira (or use a Scrum project), then send the sprints again."

    def __init__(self, site: str, email: str, token: str):
        super().__init__(site, {"Authorization": "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()})
        self.auth = self.headers["Authorization"]
        self._fields: dict | None = None
        self._types: dict[str, set] = {}
        self._board: dict[str, int | None] = {}

    def me(self) -> str:
        return self.call("GET", "/rest/api/2/myself").get("displayName") or "you"

    def projects(self) -> list[dict]:
        out = self.call("GET", "/rest/api/2/project/search?maxResults=100&orderBy=name")
        return [{"name": p["key"], "label": f"{p['key']}: {p['name']}", "ready": True} for p in out.get("values", [])]

    def project(self, key: str) -> dict | None:
        p = self.call("GET", f"/rest/api/2/project/{urllib.parse.quote(key)}", ok404=True)
        return {**p, "name": p["key"]} if p else None

    def create_project(self, name: str) -> dict:
        raise DevOpsError("The app does not make Jira projects, because that needs a Jira administrator. Make one in Jira (Scrum, so it has sprints), then choose it here.")

    def link_info(self, project: str) -> dict:
        board = self.board(project)
        return {"url": f"{self.site}/browse/{project}", "links": [{"label": "Issues", "url": f"{self.site}/issues/?jql=project%3D{project}%20AND%20labels%3Dsoftware-factory"}]
                + ([{"label": "Board", "url": f"{self.site}/jira/software/c/projects/{project}/boards/{board}"},
                    {"label": "Backlog", "url": f"{self.site}/jira/software/c/projects/{project}/boards/{board}/backlog"}] if board else [])}

    def fields(self) -> dict:
        if self._fields is None:
            f = self.call("GET", "/rest/api/2/field")
            by = {x["name"].lower(): x["id"] for x in f}
            self._fields = {"points": by.get("story point estimate") or by.get("story points"), "sprint": by.get("sprint")}
        return self._fields

    def types(self, project: str) -> set:
        if project not in self._types:
            p = self.project(project) or {}
            self._types[project] = {t["name"] for t in p.get("issueTypes", [])}
        return self._types[project]

    def board(self, project: str):
        if project not in self._board:
            r = self.call("GET", f"/rest/agile/1.0/board?projectKeyOrId={urllib.parse.quote(project)}&type=scrum", ok404=True) or {}
            self._board[project] = (r.get("values") or [{}])[0].get("id")
        return self._board[project]

    def existing(self, project: str, keys: list) -> set:
        return set(self._search(keys, ["summary"]))

    def _search(self, keys: list, fields: list[str]) -> dict:
        out = {}
        for i in range(0, len(keys), 100):
            jql = f"key in ({','.join(keys[i:i + 100])})"
            token = None
            while True:
                q = {"jql": jql, "fields": ",".join(fields), "maxResults": 100, **({"nextPageToken": token} if token else {})}
                try:
                    r = self.call("GET", "/rest/api/3/search/jql?" + urllib.parse.urlencode(q))
                except DevOpsError as e:
                    if "does not exist" in str(e):  # a key that was deleted: look one by one
                        for k in keys[i:i + 100]:
                            x = self.call("GET", f"/rest/api/2/issue/{k}?fields={','.join(fields)}", ok404=True)
                            if x:
                                out[x["key"]] = x
                        break
                    raise
                out.update({x["key"]: x for x in r.get("issues", [])})
                token = r.get("nextPageToken")
                if not token:
                    break
        return out

    def _type(self, project: str, w: dict, parent) -> tuple[str, dict]:
        have = self.types(project)
        sub = next((t for t in ("Subtask", "Sub-task") if t in have), None)
        if w["kind"] == "epic" and "Epic" in have:
            return "Epic", {}
        if w["kind"] == "story" and "Story" in have:
            return "Story", {"parent": {"key": parent}} if parent else {}
        if w["kind"] == "task" and parent and sub:
            return sub, {"parent": {"key": parent}}
        return ("Task" if "Task" in have else sorted(have - {sub, "Epic"})[0]), {}

    def save(self, project: str, w: dict, key, parent, first: bool) -> str:
        labels = ["software-factory", {"requirement": "requirement", "test": "test-case"}.get(w["kind"], ""), *(x.lower().replace(" ", "-") for x in w["labels"])]
        fields = {"summary": w["title"][:250], "description": w["text"][:30000], "labels": [x for x in labels if x]}
        if first:
            name, extra = self._type(project, w, parent)
            fields.update(project={"key": project}, issuetype={"name": name}, **extra)
            pts = self.fields()["points"]
            if w.get("points") is not None and pts:
                fields[pts] = w["points"]
            try:
                return self.call("POST", "/rest/api/2/issue", {"fields": fields})["key"]
            except DevOpsError as e:
                if pts and pts in str(e):  # the points field is not on this issue type's screen
                    fields.pop(pts)
                elif "parent" in str(e).lower() and "parent" in fields and w["kind"] == "story":
                    fields.pop("parent")  # an older company-managed project: the link below still joins them
                else:
                    raise
                return self.call("POST", "/rest/api/2/issue", {"fields": fields})["key"]
        self.call("PUT", f"/rest/api/2/issue/{key}", {"fields": fields})
        return key

    def link(self, project: str, pairs: set) -> int:
        keys = sorted({k for p in pairs for k in p})
        have = {(k, ln.get("outwardIssue", ln.get("inwardIssue", {})).get("key")) for k, x in self._search(keys, ["issuelinks", "parent"]).items()
                for ln in x["fields"].get("issuelinks") or []}
        parents = {(k, (x["fields"].get("parent") or {}).get("key")) for k, x in self._search(keys, ["parent"]).items()}
        added = 0
        for a, b in sorted(pairs):
            if (a, b) in have or (b, a) in have or (a, b) in parents or (b, a) in parents:
                continue
            self.call("POST", "/rest/api/2/issueLink", {"type": {"name": "Relates"}, "inwardIssue": {"key": a}, "outwardIssue": {"key": b}})
            have.add((a, b))
            added += 1
        return added

    def _move(self, key: str, category: str):
        ts = self.call("GET", f"/rest/api/2/issue/{key}/transitions").get("transitions", [])
        t = next((t for t in ts if t["to"]["statusCategory"]["key"] == category), None)
        if t:
            self.call("POST", f"/rest/api/2/issue/{key}/transitions", {"transition": {"id": t["id"]}})

    def close(self, project: str, key, removed: bool = False):
        if removed:
            self.call("PUT", f"/rest/api/2/issue/{key}", {"update": {"labels": [{"add": "removed"}]}})
        self._move(key, "done")

    def reopen(self, project: str, key):
        self.call("PUT", f"/rest/api/2/issue/{key}", {"update": {"labels": [{"remove": "removed"}]}})
        self._move(key, "new")

    def sprints(self, project: str, sprints: list[dict]) -> dict:
        board = self.board(project)
        if not board:
            return {}
        have, at = {}, 0
        while True:
            r = self.call("GET", f"/rest/agile/1.0/board/{board}/sprint?startAt={at}&maxResults=50")
            have.update({s["name"]: s["id"] for s in r.get("values", [])})
            if r.get("isLast", True):
                break
            at += 50
        found = {}
        for s in sprints:
            name = f"Sprint {s['number']}"
            if name not in have:
                have[name] = self.call("POST", "/rest/agile/1.0/sprint", {"name": name, "originBoardId": board, "goal": s.get("goal", "")[:250],
                                                                         "startDate": f"{s['start']}T09:00:00.000+08:00", "endDate": f"{s['end']}T18:00:00.000+08:00"})["id"]
            found[str(s["number"])] = have[name]
        return found

    def place(self, project: str, key, sprint, points):
        if sprint:
            self.call("POST", f"/rest/agile/1.0/sprint/{sprint}/issue", {"issues": [key]})
        pts = self.fields()["points"]
        if pts and points is not None:
            try:
                self.call("PUT", f"/rest/api/2/issue/{key}", {"fields": {pts: points}})
            except DevOpsError:
                pass  # the field is not on this issue type

    def read(self, project: str, ids: dict, kinds: dict) -> dict:
        f = self.fields()
        by = {v: k for k, v in ids.items()}
        names = ["summary", "status", "assignee", "labels", "resolutiondate", "updated", *(x for x in (f["points"], f["sprint"]) if x)]
        out = {}
        for key, x in self._search(list(by), names).items():
            fl = x["fields"]
            cat = ((fl.get("status") or {}).get("statusCategory") or {}).get("key")
            state = "Removed" if "removed" in (fl.get("labels") or []) else {"done": "Closed", "indeterminate": "Active"}.get(cat, "New")
            sprint = [s for s in (fl.get(f["sprint"]) or []) if isinstance(s, dict)] if f["sprint"] else []
            who = fl.get("assignee") or {}
            k = by[key]
            out[k] = {"devops_id": key, "type": TYPE.get(kinds.get(k, ""), "Task"), "title": fl.get("summary", ""), "state": state,
                      "assignee": who.get("displayName", ""), "assignee_email": who.get("accountId", ""),
                      "iteration": f"{project}\\{sprint[-1]['name']}" if sprint else project,
                      "points": int(fl[f["points"]]) if f["points"] and isinstance(fl.get(f["points"]), (int, float)) else None,
                      "closed": (fl.get("resolutiondate") or "")[:10] or None, "changed": (fl.get("updated") or "")[:19], "changed_by": "",
                      "url": f"{self.site}/browse/{key}"}
        return out

    def members(self, project: str) -> list[dict]:
        r = self.call("GET", f"/rest/api/2/user/assignable/search?project={urllib.parse.quote(project)}&maxResults=200")
        return sorted(({"id": u["accountId"], "name": u.get("displayName", ""), "email": u["accountId"]} for u in r if u.get("accountType") == "atlassian"),
                      key=lambda m: m["name"].lower())

    def update(self, project: str, key, change: dict, members: list[dict], sprints: dict):
        did = False
        if "state" in change:
            st = change["state"]
            if st not in ("New", "Active", "Resolved", "Closed"):
                raise DevOpsError("That is not a state the app knows.")
            self._move(key, "done" if st in DONE else "indeterminate" if st == "Active" else "new")
            did = True
        if "assignee" in change:
            if change["assignee"] and change["assignee"] not in {m["email"] for m in members}:
                raise DevOpsError("That person cannot be assigned work in this Jira project.")
            self.call("PUT", f"/rest/api/2/issue/{key}/assignee", {"accountId": change["assignee"] or None})
            did = True
        if "sprint" in change:
            if change["sprint"] and sprints.get(str(change["sprint"])):
                self.call("POST", f"/rest/agile/1.0/sprint/{sprints[str(change['sprint'])]}/issue", {"issues": [key]})
            else:
                self.call("POST", "/rest/agile/1.0/backlog/issue", {"issues": [key]})
            did = True
        if "points" in change:
            if type(change["points"]) is not int or not 0 <= change["points"] <= 21:
                raise DevOpsError("Points must be a whole number from 0 to 21.")
            pts = self.fields()["points"]
            if not pts:
                raise DevOpsError("This Jira site has no story points field.")
            self.call("PUT", f"/rest/api/2/issue/{key}", {"fields": {pts: change["points"]}})
            did = True
        if not did:
            raise DevOpsError("Nothing to change.")


# --------------------------------------------------------------------------- MCP, for the agents

JIRA_MCP = "https://mcp.atlassian.com/v1/mcp"
JIRA_READ_TOOLS = ",".join(f"mcp__atlassian__{n}" for n in ("getJiraIssue", "searchJiraIssuesUsingJql", "getVisibleJiraProjects", "getAccessibleAtlassianResources"))


def jira_mcp_config(client: Jira, folder: Path) -> tuple[Path, dict]:
    """Atlassian's own MCP server (Rovo), with the person's API token. The token is only in the agent's environment;
    the file names the variable. Needs the site's administrator to allow API tokens for the Rovo MCP server."""
    cfg = {"mcpServers": {"atlassian": {"type": "http", "url": JIRA_MCP, "headers": {"Authorization": "${JIRA_MCP_AUTH}"}}}}
    f = folder / ".mcp-jira.json"
    f.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return f, {"JIRA_MCP_AUTH": client.auth}
