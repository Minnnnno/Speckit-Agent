"""Azure DevOps: the board, the test plan and the project files live there. Standard library only.

The app writes to DevOps itself, so the work items always match the requirements. Each person connects with their own
DevOps sign-in, so DevOps shows who made each change and allows only what that person may do. Agents can also read
DevOps through Microsoft's Azure DevOps MCP server (see mcp_config).

What goes where (Agile process, with one work item type of our own):
  the product            -> Epic
  each epic              -> Feature, under the Epic
  each user story        -> User Story, under its Feature
  each requirement       -> Requirement, with Requirement Kind Functional or Non-functional, related to its stories
  each technical story   -> Task, under its first user story, related to the others
  an NFR with no story   -> Task, related to the requirement
  each API request       -> Task, under the Epic
  each test              -> Test Case, tested by link from its story and requirements, in the test plan
  each sprint            -> Iteration
"""
from __future__ import annotations

import base64
import hashlib
import ctypes
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from requirements import kind

API = "7.1"
DEVOPS_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"  # Azure DevOps, for Microsoft Entra tokens
AGILE = "adcc42ab-9882-485e-a3ed-7678f01f66bc"
PROCESS_NAME = "Software Factory Agile"
REQUIREMENT_TYPE = "Requirement"
REQ_FIELD = "Custom.RequirementKind"  # "Requirement Type" is taken by CMMI
TAG = "software-factory"  # on every work item the app makes, so it can find them again
ORG_RE = re.compile(r"https://dev\.azure\.com/([A-Za-z0-9][A-Za-z0-9-]{0,49})/?")
PRIORITY = {"P1": 1, "P2": 2, "P3": 3, "must": 1, "should": 2, "could": 3}
DONE = {"Closed", "Done", "Resolved"}


class DevOpsError(Exception):
    """A message for the person."""


def org_name(url_or_name: str) -> str:
    text = str(url_or_name or "").strip()
    m = ORG_RE.match(text)
    name = m.group(1) if m else text
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,49}", name):
        raise DevOpsError("Enter the organisation as https://dev.azure.com/<name>, or just the name.")
    return name


# --------------------------------------------------------------------------- keeping each person's sign-in

def _basic(token: str) -> str:
    return "Basic " + base64.b64encode(f":{token}".encode()).decode()


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows keeps the key, tied to the Windows account that runs the app."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise DevOpsError("Windows could not read the saved DevOps sign-in. Connect to DevOps again.")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


def _fernet():
    """Off Windows: a key from INTAKE_SECRET_KEY (an Azure secret in the cloud), and the cryptography package."""
    secret = os.environ.get("INTAKE_SECRET_KEY", "")
    if len(secret) < 32:
        raise DevOpsError("This server cannot keep DevOps tokens safely: INTAKE_SECRET_KEY is not set.")
    from cryptography.fernet import Fernet  # in the container image; not needed on Windows
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _seal(text: str) -> str:
    raw = text.encode()
    if os.name == "nt":
        return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode()
    return "fernet:" + _fernet().encrypt(raw).decode()


def _open(sealed: str) -> str:
    how, _, body = sealed.partition(":")
    if how == "fernet":
        return _fernet().decrypt(body.encode()).decode()
    raw = base64.b64decode(body)
    return (_dpapi(raw, False) if how == "dpapi" else raw).decode()


def az_cli() -> str | None:
    found = shutil.which("az") or shutil.which("az.cmd")
    default = Path(r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd")
    return found or (str(default) if default.exists() else None)


class Credentials:
    """Each person's DevOps sign-ins, one per organisation, encrypted, in data/devops-tokens.json (not in the repository).
    One personal access token made for "all accessible organisations" works for every organisation the person is in.
    On your own computer, people with no token can use the Azure CLI sign-in of whoever runs the app."""

    def __init__(self, folder: Path, local_only: bool):
        self.file, self.local_only, self.lock = folder / "devops-tokens.json", local_only, threading.Lock()
        self.cli_cache: tuple[float, str] | None = None
        self.found: dict[str, tuple[float, list[str]]] = {}

    def _all(self) -> dict:
        data = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
        for user, saved in data.items():  # the first version kept one organisation per person
            if "orgs" not in saved:
                data[user] = {"orgs": {saved["org"]: {k: v for k, v in saved.items() if k != "org"}}}
        return data

    def _save(self, data: dict):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.file)

    def _mine(self, user: str) -> dict:
        return (self._all().get(user) or {}).get("orgs") or {}

    def connect(self, user: str, org: str, token: str | None) -> dict:
        """Add an organisation. With no token, the person's saved tokens are tried, then the Azure CLI sign-in."""
        org = org_name(org)
        token = str(token or "").strip()
        if token:
            if not 20 <= len(token) <= 200 or not re.fullmatch(r"[A-Za-z0-9+/=._-]+", token):
                raise DevOpsError("That does not look like a personal access token. Copy it again from DevOps.")
            tries = [token]
        else:
            tries = list(dict.fromkeys(_open(x["token"]) for x in self._mine(user).values()))
        for i, tok in enumerate(tries):
            try:
                me = Client(org, _basic(tok)).me()  # fails if the token is wrong or has no access to this organisation
            except DevOpsError:
                if i == len(tries) - 1 and token:
                    raise DevOpsError(f"DevOps did not accept that token for {org}. Check the organisation, and that the token is for it or for all organisations.") from None
                continue
            with self.lock:
                data = self._all()
                data.setdefault(user, {"orgs": {}})["orgs"][org] = {"token": _seal(tok), "name": me["name"], "id": me["id"], "at": datetime.now().isoformat(timespec="seconds")}
                self._save(data)
            self.found.pop(user, None)
            return self.status(user)
        if self.local_only and az_cli():
            Client(org, "Bearer " + self.cli_token()).me()
            return self.status(user)
        raise DevOpsError(f"Enter a personal access token for {org}.")

    def disconnect(self, user: str, org: str | None = None):
        with self.lock:
            data = self._all()
            mine = (data.get(user) or {}).get("orgs") or {}
            for o in ([org] if org else list(mine)):
                mine.pop(o, None)
            if user in data and not mine:
                data.pop(user)
            self._save(data)
        self.found.pop(user, None)

    def cli_ok(self) -> bool:
        if not (self.local_only and az_cli()):
            return False
        try:
            self.cli_token()
            return True
        except DevOpsError:
            return False

    def status(self, user: str) -> dict:
        mine = self._mine(user)
        cli = self.cli_ok()
        orgs = sorted(set(mine) | set(self.discover(user)), key=str.lower)
        return {"connected": bool(mine) or cli, "how": "token" if mine else "azure-cli" if cli else None,
                "name": next((x["name"] for x in mine.values()), None), "cli_allowed": self.local_only,
                "orgs": [{"name": o, "token": o in mine} for o in orgs]}

    def can(self, user: str, org: str) -> bool:
        return org in self._mine(user) or self.cli_ok()

    def header(self, user: str, org: str) -> str:
        saved = self._mine(user).get(org)
        if saved:
            return _basic(_open(saved["token"]))
        if self.local_only and az_cli():
            return "Bearer " + self.cli_token()
        raise DevOpsError(f"Connect to the DevOps organisation {org} first, on the Azure DevOps page.")

    def discover(self, user: str) -> list[str]:
        """Every organisation the person's sign-ins can see. Needs a token for all organisations, or the Azure CLI."""
        hit = self.found.get(user)
        if hit and hit[0] > time.time():
            return hit[1]
        auths = list(dict.fromkeys(_basic(_open(x["token"])) for x in self._mine(user).values()))
        if self.cli_ok():
            auths.append("Bearer " + self.cli_token())
        names: set[str] = set()
        for auth in auths:
            try:
                c = Client("x", auth)
                me = c.call("GET", "_apis/profile/profiles/me", base="https://app.vssps.visualstudio.com/")
                accounts = c.call("GET", f"_apis/accounts?memberId={me['id']}", base="https://app.vssps.visualstudio.com/")
                names |= {a["accountName"] for a in accounts.get("value") or []}
            except Exception:  # noqa: BLE001 - a token for one organisation cannot list the others; that is fine
                pass
        self.found[user] = (time.time() + 300, sorted(names))
        return self.found[user][1]

    def cli_token(self) -> str:
        if self.cli_cache and self.cli_cache[0] > time.time():
            return self.cli_cache[1]
        az = az_cli()
        if not az:
            raise DevOpsError("Connect your Azure DevOps account first. The Azure CLI is not installed, so it cannot be used instead.")
        r = subprocess.run([az, "account", "get-access-token", "--resource", DEVOPS_RESOURCE, "-o", "json"],
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        if r.returncode:
            raise DevOpsError("The Azure CLI is not signed in. Run az login, or connect with a personal access token.")
        t = json.loads(r.stdout)
        self.cli_cache = (time.time() + 600, t["accessToken"])
        return t["accessToken"]


# --------------------------------------------------------------------------- talking to DevOps

class Client:
    def __init__(self, org: str, auth: str):
        self.org, self.auth = org, auth
        self.base = f"https://dev.azure.com/{org}/"

    def call(self, method: str, path: str, body=None, ctype: str = "application/json", base: str | None = None, ok404: bool = False):
        url = (base or self.base) + path
        url += ("&" if "?" in url else "?") + f"api-version={API}" if "api-version=" not in url else ""
        data = json.dumps(body).encode() if body is not None and not isinstance(body, bytes) else body
        req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": self.auth, "Content-Type": ctype, "Accept": "application/json"})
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
                    time.sleep(int(e.headers.get("Retry-After") or 3))
                    continue
                if e.code in (401, 203):
                    raise DevOpsError("DevOps did not accept your sign-in. Connect your account again.") from None
                try:
                    msg = json.loads(detail).get("message") or detail
                except json.JSONDecodeError:
                    msg = detail
                raise DevOpsError(f"DevOps said: {msg}"[:600]) from None
            except urllib.error.URLError as e:
                raise DevOpsError(f"Could not reach Azure DevOps ({e.reason}).") from None
        raise DevOpsError("DevOps is busy. Try again in a minute.")

    def me(self) -> dict:
        r = self.call("GET", "_apis/connectionData", base=self.base)
        u = r.get("authenticatedUser") or {}
        if not u.get("id") or u.get("descriptor", "").startswith("System:PublicAccess"):
            raise DevOpsError("DevOps did not accept that sign-in for this organisation.")
        return {"id": u["id"], "name": u.get("providerDisplayName") or u.get("customDisplayName") or "you"}

    # projects and the process
    def project(self, name: str) -> dict | None:
        return self.call("GET", f"_apis/projects/{q(name)}?includeCapabilities=true", ok404=True)

    def projects(self) -> list[dict]:
        """Every project the person can see, and whether it uses our process, which the agents need."""
        names = sorted((p["name"] for p in self.call("GET", "_apis/projects?$top=500")["value"]), key=str.lower)
        procs = self.call("GET", "_apis/work/processes")["value"]
        mine = next((p for p in procs if p["name"] == PROCESS_NAME), None)
        ready = set()
        if mine:
            full = self.call("GET", f"_apis/work/processes/{mine['typeId']}?$expand=projects")
            ready = {p["name"] for p in full.get("projects") or []}
        return [{"name": n, "ready": n in ready} for n in names]

    def ensure_process(self) -> str:
        """Our process: Agile, plus a Requirement type, a Requirement Type field and story points on tasks. Made once per organisation."""
        procs = self.call("GET", "_apis/work/processes")["value"]
        mine = next((p for p in procs if p["name"] == PROCESS_NAME), None)
        pid = mine["typeId"] if mine else self.call("POST", "_apis/work/processes", {
            "name": PROCESS_NAME, "parentProcessTypeId": AGILE,
            "description": "Agile, with requirements (functional and non-functional) for the Software Factory agents."})["typeId"]
        types = {t["name"]: t for t in self.call("GET", f"_apis/work/processes/{pid}/workitemtypes")["value"]}
        req = types.get(REQUIREMENT_TYPE) or self.call("POST", f"_apis/work/processes/{pid}/workitemtypes", {
            "name": REQUIREMENT_TYPE, "color": "009CCC", "icon": "icon_list",
            "description": "A functional or non-functional requirement. User stories and tests link to it."})
        fields = {f["referenceName"] for f in self.call("GET", "_apis/wit/fields")["value"]}
        if REQ_FIELD not in fields:
            lists = self.call("GET", "_apis/work/processes/lists")["value"]
            lst = next((x for x in lists if x["name"] == "Requirement types"), None) or \
                self.call("POST", "_apis/work/processes/lists", {"name": "Requirement types", "type": "String", "items": ["Functional", "Non-functional"]})
            self.call("POST", "_apis/wit/fields", {"name": "Requirement Kind", "referenceName": REQ_FIELD, "type": "string",
                                                   "isPicklist": True, "picklistId": lst["id"], "usage": "workItem"})
        self._add_field(pid, req["referenceName"], REQ_FIELD)
        task = types.get("Task")
        if not task or not task["referenceName"].startswith(PROCESS_NAME.replace(" ", "")):
            task = self.call("POST", f"_apis/work/processes/{pid}/workitemtypes", {"name": "Task", "inheritsFrom": "Microsoft.VSTS.WorkItemTypes.Task", "color": "F2CB1D", "icon": "icon_clipboard"}) \
                if not task or task.get("customization") == "system" else task
        self._add_field(pid, task["referenceName"], "Microsoft.VSTS.Scheduling.StoryPoints")
        return pid

    def _add_field(self, pid: str, wit: str, field: str):
        have = {f["referenceName"] for f in self.call("GET", f"_apis/work/processes/{pid}/workItemTypes/{wit}/fields")["value"]}
        if field not in have:
            self.call("POST", f"_apis/work/processes/{pid}/workItemTypes/{wit}/fields", {"referenceName": field})
        try:  # show it on the form; DevOps keeps the value even if this fails
            layout = self.call("GET", f"_apis/work/processes/{pid}/workItemTypes/{wit}/layout")
            groups = [g for page in layout["pages"] for sec in page.get("sections", []) for g in sec.get("groups", [])]
            if not any(c.get("id") == field for g in groups for c in g.get("controls", [])):
                group = next((g for g in groups if g.get("label") in ("Planning", "Details")), groups[0])
                self.call("PUT", f"_apis/work/processes/{pid}/workItemTypes/{wit}/layout/groups/{group['id']}/controls/{field}",
                          {"id": field, "label": "", "visible": True})
        except (DevOpsError, KeyError, IndexError, StopIteration):
            pass

    def create_project(self, name: str, process_id: str) -> dict:
        op = self.call("POST", "_apis/projects", {"name": name, "visibility": "private", "description": "Made by the Software Factory app",
                                                  "capabilities": {"versioncontrol": {"sourceControlType": "Git"}, "processTemplate": {"templateTypeId": process_id}}})
        for _ in range(60):
            s = self.call("GET", f"_apis/operations/{op['id']}")
            if s["status"] == "succeeded":
                return self.project(name)
            if s["status"] in ("failed", "cancelled"):
                raise DevOpsError(f"DevOps could not create the project: {s.get('detailedMessage') or s['status']}")
            time.sleep(2)
        raise DevOpsError("DevOps is still creating the project. Try again in a minute.")

    # work items
    def wiql(self, project: str, query: str) -> list[int]:
        r = self.call("POST", f"{q(project)}/_apis/wit/wiql?$top=19999", {"query": query})
        return [w["id"] for w in r.get("workItems", [])]

    def items(self, ids: list[int], fields: list[str] | None = None, relations: bool = False) -> list[dict]:
        out = []
        for i in range(0, len(ids), 200):
            body = {"ids": ids[i:i + 200], "errorPolicy": "Omit"}
            if relations:
                body["$expand"] = "Relations"
            elif fields:
                body["fields"] = fields
            out += [w for w in self.call("POST", "_apis/wit/workitemsbatch", body)["value"] if w]
        return out

    def save_item(self, project: str, kind: str, fields: dict, item_id: int | None = None, links: list[tuple[str, int]] = ()) -> dict:
        ops = [{"op": "add", "path": f"/fields/{k}", "value": v} for k, v in fields.items() if v is not None]
        ops += [{"op": "add", "path": "/relations/-", "value": {"rel": rel, "url": f"{self.base}_apis/wit/workItems/{to}"}} for rel, to in links]
        if item_id:
            return self.call("PATCH", f"_apis/wit/workitems/{item_id}?bypassRules=false", ops, "application/json-patch+json")
        return self.call("POST", f"{q(project)}/_apis/wit/workitems/${q(kind)}", ops, "application/json-patch+json")

    def remove_links(self, item_id: int, indexes: list[int]):
        if indexes:
            ops = [{"op": "remove", "path": f"/relations/{i}"} for i in sorted(indexes, reverse=True)]
            self.call("PATCH", f"_apis/wit/workitems/{item_id}", ops, "application/json-patch+json")

    # sprints
    def iterations(self, project: str) -> list[dict]:
        root = self.call("GET", f"{q(project)}/_apis/wit/classificationnodes/iterations?$depth=2")
        return root.get("children", [])

    def ensure_sprint(self, project: str, team: str, name: str, start: str, end: str) -> str:
        """Returns the iteration path."""
        attrs = {"startDate": f"{start}T00:00:00Z", "finishDate": f"{end}T00:00:00Z"}
        found = next((n for n in self.iterations(project) if n["name"] == name), None)
        if found:
            node = self.call("PATCH", f"{q(project)}/_apis/wit/classificationnodes/iterations/{q(name)}", {"attributes": attrs})
        else:
            node = self.call("POST", f"{q(project)}/_apis/wit/classificationnodes/iterations", {"name": name, "attributes": attrs})
        try:
            self.call("POST", f"{q(project)}/{q(team)}/_apis/work/teamsettings/iterations", {"id": node["identifier"]})
        except DevOpsError as e:
            if "already" not in str(e).lower():
                raise
        return f"{project}\\{name}"

    def team(self, project: str) -> str:
        p = self.call("GET", f"_apis/projects/{q(project)}")
        return p["defaultTeam"]["name"]

    def members(self, project: str) -> list[dict]:
        team = self.team(project)
        r = self.call("GET", f"_apis/projects/{q(project)}/teams/{q(team)}/members?$top=500")
        return sorted(({"id": m["identity"]["id"], "name": m["identity"]["displayName"], "email": m["identity"].get("uniqueName", "")}
                       for m in r.get("value", [])), key=lambda m: m["name"].lower())

    # test plans (need the Test Plans licence; if DevOps refuses, the test cases are still work items)
    def ensure_plan(self, project: str, name: str, area: str, iteration: str) -> dict:
        plans = self.call("GET", f"{q(project)}/_apis/testplan/plans").get("value", [])
        found = next((p for p in plans if p["name"] == name), None)
        return found or self.call("POST", f"{q(project)}/_apis/testplan/plans", {"name": name, "areaPath": area, "iteration": iteration})

    def ensure_suite(self, project: str, plan: dict, name: str) -> dict:
        suites = self.call("GET", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/suites").get("value", [])
        found = next((s for s in suites if s["name"] == name), None)
        return found or self.call("POST", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/suites",
                                  {"suiteType": "staticTestSuite", "name": name, "parentSuite": {"id": plan["rootSuite"]["id"]}})

    def add_cases(self, project: str, plan: dict, suite: dict, ids: list[int]):
        have = {c["workItem"]["id"] for c in self.call("GET", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/Suites/{suite['id']}/TestCase").get("value", [])}
        new = [{"workItem": {"id": i}} for i in ids if i not in have]
        if new:
            self.call("POST", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/Suites/{suite['id']}/TestCase", new)

    def test_points(self, project: str, plan: dict) -> list[dict]:
        out = []
        for s in self.call("GET", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/suites").get("value", []):
            r = self.call("GET", f"{q(project)}/_apis/testplan/Plans/{plan['id']}/Suites/{s['id']}/TestPoint", ok404=True) or {}
            out += r.get("value", [])
        return out

    # wiki
    def wiki_page(self, project: str, path: str, text: str):
        wikis = self.call("GET", f"{q(project)}/_apis/wiki/wikis")["value"]
        wiki = next((w for w in wikis if w["type"] == "projectWiki"), None)
        if not wiki:
            p = self.project(project)
            wiki = self.call("POST", f"{q(project)}/_apis/wiki/wikis", {"name": f"{project}.wiki", "projectId": p["id"], "type": "projectWiki"})
        parts = [x for x in path.split("/") if x]
        for i in range(1, len(parts)):  # DevOps needs each parent page to exist first
            parent = "/" + "/".join(parts[:i])
            if self._wiki_etag(project, wiki["id"], parent) is None:
                self._wiki_put(project, wiki["id"], parent, f"# {parts[i - 1]}\n\nPages written by the Software Factory app.\n", None)
        self._wiki_put(project, wiki["id"], path, text, self._wiki_etag(project, wiki["id"], path))
        return f"https://dev.azure.com/{self.org}/{q(project)}/_wiki/wikis/{q(wiki['name'])}?pagePath={q(path)}"

    def _wiki_etag(self, project: str, wiki_id: str, path: str) -> str | None:
        url = f"{self.base}{q(project)}/_apis/wiki/wikis/{wiki_id}/pages?path={q(path)}&api-version={API}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": self.auth}), timeout=60) as r:
                return r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise DevOpsError(f"DevOps could not open the wiki page ({e.code}).") from None

    def _wiki_put(self, project: str, wiki_id: str, path: str, text: str, etag: str | None):
        url = f"{q(project)}/_apis/wiki/wikis/{wiki_id}/pages?path={q(path)}"
        body = json.dumps({"content": text}).encode()
        put = urllib.request.Request(self.base + url + f"&api-version={API}", data=body, method="PUT",
                                     headers={"Authorization": self.auth, "Content-Type": "application/json", **({"If-Match": etag} if etag else {})})
        try:
            urllib.request.urlopen(put, timeout=60).read()
        except urllib.error.HTTPError as e:
            raise DevOpsError(f"DevOps could not save the wiki page: {e.read().decode('utf-8', 'replace')[:300]}") from None


def q(text: str) -> str:
    return urllib.parse.quote(str(text), safe="")


# --------------------------------------------------------------------------- what the app sends

def html_list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(str(i))}</li>" for i in items) + "</ul>" if items else ""


def steps_xml(test: dict, criterion: str | None) -> str:
    """A test case's steps, in the format DevOps uses."""
    rows = [(f"Set up: {test.get('data') or 'no special data'}", ""), (criterion or test["title"], test.get("expected", ""))]
    inner = "".join(f'<step id="{i + 2}" type="ValidateStep"><parameterizedString isformatted="true">{escape(escape(a))}</parameterizedString>'
                    f'<parameterizedString isformatted="true">{escape(escape(b))}</parameterizedString><description/></step>' for i, (a, b) in enumerate(rows))
    return f'<steps id="0" last="{len(rows) + 1}">{inner}</steps>'


def tags(*parts) -> str:
    return "; ".join([TAG, *[str(p) for p in parts if p]])


def wanted_items(reqs: dict, apis: dict | None, title: str, board_items: dict) -> list[dict]:
    """Everything the app keeps in DevOps for one project, parents before children."""
    out = [{"key": "PRODUCT", "type": "Epic", "fields": {"System.Title": title, "System.Description": escape(reqs["feature"].get("summary", ""))}, "parent": None}]
    stories = {u["id"]: u for u in reqs.get("user_stories", [])}
    for e in reqs.get("epics", []):
        out.append({"key": e["id"], "type": "Feature", "parent": "PRODUCT", "fields": {
            "System.Title": f"{e['id']}: {e['name']}", "System.Description": f"<p>{escape(e.get('summary', ''))}</p><p><b>Why it matters:</b> {escape(e.get('business_value', ''))}</p>",
            "Microsoft.VSTS.Common.Priority": PRIORITY.get(e.get("priority"), 2), "System.Tags": tags(e["id"])}})
    for u in stories.values():
        out.append({"key": u["id"], "type": "User Story", "parent": u.get("epic"), "fields": {
            "System.Title": f"{u['id']}: {u['title']}",
            "System.Description": f"<p>As a {escape(u.get('as_a', ''))}, I want {escape(u.get('i_want', ''))}, so that {escape(u.get('so_that', ''))}.</p>",
            "Microsoft.VSTS.Common.AcceptanceCriteria": html_list(u.get("acceptance_criteria", [])),
            "Microsoft.VSTS.Common.Priority": PRIORITY.get(u.get("priority"), 2), "System.Tags": tags(u["id"], u.get("epic"))}})
    for r in reqs.get("requirements", []):
        nfr = kind(r) == "NFR"
        out.append({"key": r["id"], "type": REQUIREMENT_TYPE, "parent": None, "fields": {
            "System.Title": f"{r['id']}: {r['statement'][:200]}", REQ_FIELD: "Non-functional" if nfr else "Functional",
            "System.Description": f"<p>{escape(r['statement'])}</p>{html_list(r.get('acceptance', []))}<p><b>Source:</b> {escape(str(r.get('source', '')))}</p>",
            "Microsoft.VSTS.Common.Priority": PRIORITY.get(r.get("priority"), 2),
            "System.Tags": tags("NFR" if nfr else "FR", r.get("category"), "assumption" if r.get("status") != "decided" else None)},
            "related": [u["id"] for u in stories.values() if r["id"] in u.get("requirements", [])]})
    for i in board_items.values():
        parent = (i["stories"] or [None])[0] if i["kind"] == "issue" else "PRODUCT"
        out.append({"key": i["id"], "type": "Task", "parent": parent, "points": i["points"], "fields": {
            "System.Title": f"{i['id']}: {i['title']}", "System.Description": escape(i.get("description", "")),
            "System.Tags": tags(i["id"], *i["epics"], {"issue": None, "api-request": "API request", "nfr": "NFR"}[i["kind"]], *i.get("nfr", []))},
            "related": i["stories"][1:] + i.get("requirements", [])})
    for t in reqs.get("test_plan", []):
        story = stories.get(t.get("story") or "")
        n = t.get("criterion")
        criterion = story["acceptance_criteria"][n - 1] if story and isinstance(n, int) and 0 < n <= len(story["acceptance_criteria"]) else None
        out.append({"key": t["id"], "type": "Test Case", "parent": None, "test": t, "fields": {
            "System.Title": f"{t['id']}: {t['title']}", "Microsoft.VSTS.TCM.Steps": steps_xml(t, criterion),
            "System.Tags": tags(t["id"], t.get("level"), t.get("story"))},
            "tests": ([t["story"]] if t.get("story") else []) + t.get("requirements", [])})
    return out


LINKS = {"parent": "System.LinkTypes.Hierarchy-Reverse", "related": "System.LinkTypes.Related", "tests": "Microsoft.VSTS.Common.TestedBy-Reverse"}


def push(client: Client, project: str, reqs: dict, apis: dict | None, title: str, board_items: dict, state: dict, log=lambda t: None) -> dict:
    """Create or update every work item, then the links. `state` keeps which DevOps item is which of ours.
    Returns the new state. Work items of things that were removed are set to Removed, never deleted."""
    ids: dict[str, int] = dict(state.get("ids") or {})
    want = wanted_items(reqs, apis, title, board_items)
    existing = {w["id"]: w for w in client.items(list(ids.values()), relations=True)} if ids else {}
    for k in [k for k, v in ids.items() if v not in existing]:
        ids.pop(k)  # someone deleted it in DevOps: make it again
    made = changed = 0
    sent: dict[str, str] = dict(state.get("sent") or {})
    revived = set(state.get("removed") or []) & {w["key"] for w in want}
    for w in want:
        fields = dict(w["fields"])
        if w.get("points") is not None and w["key"] not in ids:  # after the first send, points belong to DevOps
            fields["Microsoft.VSTS.Scheduling.StoryPoints"] = w["points"]
        if w["key"] in revived:
            fields["System.State"] = "Design" if w["type"] == "Test Case" else "New"
        # Send only what changed on our side since the last send, so edits made in DevOps stay.
        mark = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:16]
        if w["key"] in ids and sent.get(w["key"]) == mark:
            continue
        old = existing.get(ids.get(w["key"]))
        r = client.save_item(project, w["type"], fields, ids.get(w["key"]))
        made += w["key"] not in ids
        changed += w["key"] in ids
        ids[w["key"]], sent[w["key"]] = r["id"], mark
        existing[r["id"]] = r if "relations" in r else {**r, "relations": old.get("relations", []) if old else []}
    log(f"DevOps: {made} work items created, {changed} updated")
    # links: add the ones missing, remove the ones we made that are no longer true
    url = lambda i: f"{client.base}_apis/wit/workItems/{i}".lower()
    related = {frozenset((w["key"], k)) for w in want for k in w.get("related", []) if k in ids and k != w["key"]}
    ours = set(ids.values())
    for w in want:
        me = ids[w["key"]]
        target = {(LINKS["parent"], ids[w["parent"]])} if w.get("parent") in ids else set()
        target |= {(LINKS["related"], ids[k]) for pair in related if w["key"] in pair for k in pair - {w["key"]}}
        target |= {(LINKS["tests"], ids[k]) for k in w.get("tests", []) if k in ids}
        rels = existing.get(me, {}).get("relations") or []
        have = {}
        for n, r in enumerate(rels):
            tail = r["url"].rsplit("/", 1)[-1]
            if r["rel"] in LINKS.values() and tail.isdigit():
                have[(r["rel"], int(tail))] = n
        # a link to something of ours that is no longer true; and any other parent, because an item has only one
        stale = [n for (rel, to), n in have.items() if (rel, to) not in target and (to in ours or rel == LINKS["parent"] and w.get("parent") in ids)]
        add = [(rel, to) for rel, to in target if (rel, to) not in have]
        client.remove_links(me, stale)
        if add:
            client.save_item(project, w["type"], {}, me, add)
            # the other end of a related link now has it too
            for rel, to in add:
                if rel == LINKS["related"] and to in existing:
                    existing[to].setdefault("relations", []).append({"rel": rel, "url": url(me)})
    gone = [k for k in ids if k not in {w["key"] for w in want} and k not in (state.get("removed") or [])]
    for k in gone:
        try:
            client.save_item(project, "", {"System.State": "Removed"}, ids[k])
        except DevOpsError:  # test cases and requirements have no Removed state
            client.save_item(project, "", {"System.State": "Closed", "System.Tags": tags("removed")}, ids[k])
    if gone:
        log(f"DevOps: {len(gone)} work items closed as removed, because they are no longer in the requirements")
    return {**state, "ids": ids, "sent": sent, "removed": sorted((set(state.get("removed", [])) - revived) | set(gone)), "pushed": datetime.now().isoformat(timespec="seconds")}


def _same_tags(old: dict, fields: dict) -> bool:
    a = {t.strip().lower() for t in str(old["fields"].get("System.Tags", "")).split(";") if t.strip()}
    b = {t.strip().lower() for t in str(fields.get("System.Tags", "")).split(";") if t.strip()}
    return b <= a


def push_tests(client: Client, project: str, reqs: dict, title: str, ids: dict, log=lambda t: None) -> dict:
    """The test plan, with one suite per epic. Returns {"plan": id} or {"plan": None, "why": ...}."""
    try:
        plan = client.ensure_plan(project, f"Test plan: {title}"[:256], project, project)
    except DevOpsError as e:
        why = "DevOps did not let the app make a test plan. Usually the Test Plans licence is needed. The test cases are still in DevOps as work items." \
            if any(w in str(e).lower() for w in ("licen", "access level", "permission", "not authorized", "basic + test")) else str(e)
        log(why)
        return {"plan": None, "why": why}
    epic_of = {u["id"]: u.get("epic") for u in reqs.get("user_stories", [])}
    names = {e["id"]: f"{e['id']}: {e['name']}" for e in reqs.get("epics", [])}
    groups: dict[str, list[int]] = {}
    for t in reqs.get("test_plan", []):
        if t["id"] in ids:
            groups.setdefault(names.get(epic_of.get(t.get("story") or ""), "Quality and whole-system tests"), []).append(ids[t["id"]])
    for name, case_ids in groups.items():
        client.add_cases(project, plan, client.ensure_suite(project, plan, name[:256]), case_ids)
    log(f"DevOps: test plan with {len(groups)} suites")
    return {"plan": plan["id"], "plan_url": f"https://dev.azure.com/{client.org}/{q(project)}/_testPlans/define?planId={plan['id']}"}


def push_sprints(client: Client, project: str, board_data: dict, ids: dict, log=lambda t: None) -> dict:
    """Make an iteration for each sprint and put each task in its sprint."""
    team = client.team(project)
    paths = {s["number"]: client.ensure_sprint(project, team, f"Sprint {s['number']}", s["start"], s["end"]) for s in board_data["sprints"]}
    moved = 0
    for c in board_data["cards"]:
        if c["id"] in ids and not c.get("removed"):
            path = paths.get(c["sprint"], project)
            client.save_item(project, "", {"System.IterationPath": path, "Microsoft.VSTS.Scheduling.StoryPoints": c["points"]}, ids[c["id"]])
            moved += 1
    log(f"DevOps: {len(paths)} sprints, {moved} tasks placed")
    return {"sprints": {str(k): v for k, v in paths.items()}}


# --------------------------------------------------------------------------- reading it back

FIELDS = ["System.Id", "System.WorkItemType", "System.Title", "System.State", "System.AssignedTo", "System.IterationPath", "System.Tags",
          "Microsoft.VSTS.Scheduling.StoryPoints", "Microsoft.VSTS.Common.ClosedDate", "System.ChangedDate", "System.ChangedBy", "System.Reason"]


def read_board(client: Client, project: str, ids: dict, sprints: dict) -> dict:
    """The work as it is in DevOps now: every item the app made, by its key, with who has it and where it is."""
    by_id = {v: k for k, v in ids.items()}
    found = client.items(list(by_id), FIELDS) if by_id else []
    out = {}
    for w in found:
        f = w["fields"]
        who = f.get("System.AssignedTo") or {}
        out[by_id[w["id"]]] = {"devops_id": w["id"], "type": f.get("System.WorkItemType"), "title": f.get("System.Title", ""), "state": f.get("System.State", ""),
                               "assignee": who.get("displayName", ""), "assignee_email": who.get("uniqueName", ""), "iteration": f.get("System.IterationPath", ""),
                               "points": f.get("Microsoft.VSTS.Scheduling.StoryPoints"), "closed": (f.get("Microsoft.VSTS.Common.ClosedDate") or "")[:10] or None,
                               "changed": (f.get("System.ChangedDate") or "")[:19], "changed_by": (f.get("System.ChangedBy") or {}).get("displayName", ""),
                               "url": f"https://dev.azure.com/{client.org}/{q(project)}/_workitems/edit/{w['id']}"}
    return out


def metrics(live: dict, board_data: dict | None, today: date | None = None) -> dict:
    """Velocity and burndown from what DevOps says is closed. A sprint counts once its last day has passed."""
    today = today or date.today()
    tasks = {k: v for k, v in live.items() if v["type"] == "Task" and v["state"] != "Removed"}
    sprints = []
    for s in (board_data or {}).get("sprints", []):
        mine = [t for t in tasks.values() if t["iteration"].endswith(f"\\Sprint {s['number']}")]
        total = sum(t["points"] or 0 for t in mine)
        done = sum(t["points"] or 0 for t in mine if t["state"] in DONE)
        start, end = date.fromisoformat(s["start"]), date.fromisoformat(s["end"])
        state = "closed" if end < today else "active" if start <= today else "planned"
        days = [d for d in (start + timedelta(days=i) for i in range((end - start).days + 1)) if d.weekday() < 5] or [end]
        burn = [{"day": "Start", "ideal": total, "left": total if state != "planned" else None}]
        for i, d in enumerate(days, 1):
            left = total - sum(t["points"] or 0 for t in mine if t["state"] in DONE and t["closed"] and t["closed"] <= d.isoformat())
            burn.append({"day": f"{d.day} {d:%b}", "ideal": round(total * (1 - i / len(days)), 1), "left": left if state != "planned" and d <= today else None})
        sprints.append({**{k: s[k] for k in ("number", "start", "end", "goal")}, "state": state, "committed": total, "completed": done, "burndown": burn})
    closed = [s["completed"] for s in sprints if s["state"] == "closed"][-3:]
    velocity = round(sum(closed) / len(closed), 1) if closed else None
    left = sum(t["points"] or 0 for t in tasks.values() if t["state"] not in DONE)
    total = sum(t["points"] or 0 for t in tasks.values())
    sprints_left = sum(s["state"] != "closed" for s in sprints)
    needed = -(-left // velocity) if velocity else None
    return {"sprints": sprints, "velocity": velocity, "points_left": left, "points_total": total, "sprints_left": sprints_left,
            "sprints_needed": needed, "on_track": None if needed is None else needed <= sprints_left}


def update(client: Client, project: str, item_id: int, change: dict, members: list[dict]) -> dict:
    """One change that a person made in the app: state, assignee, sprint or points."""
    fields = {}
    if "state" in change:
        if change["state"] not in ("New", "Active", "Resolved", "Closed"):
            raise DevOpsError("That is not a state in DevOps.")
        fields["System.State"] = change["state"]
    if "assignee" in change:
        if change["assignee"] and change["assignee"] not in {m["email"] for m in members}:
            raise DevOpsError("That person is not in the DevOps project team. Add them in DevOps first.")
        fields["System.AssignedTo"] = change["assignee"] or ""
    if "sprint" in change:
        fields["System.IterationPath"] = f"{project}\\Sprint {int(change['sprint'])}" if change["sprint"] else project
    if "points" in change:
        if type(change["points"]) is not int or not 0 <= change["points"] <= 21:
            raise DevOpsError("Points must be a whole number from 0 to 21.")
        fields["Microsoft.VSTS.Scheduling.StoryPoints"] = change["points"]
    if not fields:
        raise DevOpsError("Nothing to change.")
    return client.save_item(project, "", fields, item_id)


# --------------------------------------------------------------------------- traceability

def trace(reqs: dict, board_items: dict, live: dict, test_results: dict | None = None) -> dict:
    """For each requirement: its stories, the work for them and the tests, and whether each is done.
    A requirement is done when all its work is closed in DevOps and none of its tests has failed."""
    test_results = test_results or {}
    state = lambda k: (live.get(k) or {}).get("state", "")
    stories = {u["id"]: u for u in reqs.get("user_stories", [])}
    out = []
    for r in reqs.get("requirements", []):
        mine = [u for u in stories.values() if r["id"] in u.get("requirements", [])]
        ids = {u["id"] for u in mine}
        work = [i for i in board_items.values() if r["id"] in i.get("requirements", []) or ids & set(i["stories"])]
        tests = [t for t in reqs.get("test_plan", []) if r["id"] in t.get("requirements", []) or t.get("story") in ids]
        done_work = [i["id"] for i in work if state(i["id"]) in DONE]
        failed = [t["id"] for t in tests if test_results.get(t["id"]) == "failed"]
        passed = [t["id"] for t in tests if test_results.get(t["id"]) == "passed"]
        status = "done" if work and len(done_work) == len(work) and not failed else "in progress" if done_work or any(state(i["id"]) == "Active" for i in work) else "not started"
        if not work:
            status = "no work planned"
        out.append({"id": r["id"], "type": kind(r), "statement": r["statement"], "category": r.get("category"),
                    "stories": sorted(ids), "work": [i["id"] for i in work], "work_done": done_work, "tests": [t["id"] for t in tests],
                    "tests_passed": passed, "tests_failed": failed, "status": status, "devops": (live.get(r["id"]) or {}).get("url")})
    return {"requirements": out}


def mermaid(reqs: dict, tr: dict, epic: str | None = None) -> str:
    """The traceability graph in Mermaid, for the app and for the DevOps wiki. One epic at a time stays readable."""
    stories = {u["id"]: u for u in reqs.get("user_stories", [])}
    lines = ["flowchart LR", "  classDef done fill:#d8f0d8,stroke:#2e7d32", "  classDef progress fill:#fff4ce,stroke:#b58100",
             "  classDef todo fill:#f3f3f3,stroke:#888", "  classDef none fill:#fde7e9,stroke:#c50f1f"]
    cls = {"done": "done", "in progress": "progress", "not started": "todo", "no work planned": "none"}
    safe = lambda s: re.sub(r'["\[\]{}()<>|#;`]', " ", str(s))[:60]
    nid = lambda s: re.sub(r"\W", "_", s)
    shown = set()
    for r in tr["requirements"]:
        story_ids = [s for s in r["stories"] if not epic or stories[s].get("epic") == epic]
        if epic and not story_ids:
            continue
        lines.append(f'  {nid(r["id"])}["{r["type"]} {r["id"]}<br/>{safe(r["statement"])}"]:::{cls[r["status"]]}')
        for s in story_ids:
            if s not in shown:
                lines.append(f'  {nid(s)}(["{s}<br/>{safe(stories[s]["title"])}"])')
                shown.add(s)
            lines.append(f"  {nid(r['id'])} --> {nid(s)}")
        for t in r["tests"]:
            mark = "passed" if t in r["tests_passed"] else "failed" if t in r["tests_failed"] else "not run"
            if t not in shown:
                lines.append(f'  {nid(t)}{{{{"{t} {mark}"}}}}')
                shown.add(t)
            lines.append(f"  {nid(r['id'])} -.-> {nid(t)}")
    return "\n".join(lines)


MCP_READ_TOOLS = ",".join(f"mcp__azure-devops__{n}" for n in ("work", "wit_work_item", "wit_query", "wit_backlog"))  # reading only


def mcp_config(org: str, project: str, folder: Path, node: str, auth: str) -> tuple[Path, dict]:
    """Microsoft's Azure DevOps MCP server, for an agent. Returns the config file and the environment for the agent's
    process. The token is only in that environment, never in a file."""
    npx = Path(node).parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
    how, _, secret = auth.partition(" ")
    mode, env = ("pat", {"PERSONAL_ACCESS_TOKEN": secret}) if how == "Basic" else ("envvar", {"ADO_MCP_AUTH_TOKEN": secret})
    cfg = {"mcpServers": {"azure-devops": {"command": node, "args": [str(npx), "-y", "@azure-devops/mcp@2", org, "--authentication", mode,
                                                                    "-d", "core", "work", "work-items"]}}}
    f = folder / ".mcp-devops.json"
    f.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return f, env
