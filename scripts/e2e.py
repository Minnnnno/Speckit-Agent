"""End-to-end check against a running server (python server/app.py).

  python scripts/e2e.py                 # full run, accepts every recommended option
  python scripts/e2e.py --empty-only    # only the "no requirements" checks (free, no Claude call)
  python scripts/e2e.py --agents        # full run, then the prototype, API, sprint and production agents (costs more)

Signs in with INTAKE_USER and INTAKE_PASSWORD. If the app has no accounts yet, it makes that one.

Writes a short report to findings/e2e-<session>.md.
"""
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = f"http://127.0.0.1:{os.environ.get('INTAKE_PORT', '8765')}"
BROWSER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "scripts" / "sample-input"


def call(method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
    try:
        with BROWSER.open(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def sign_in():
    who = {"username": os.environ.get("INTAKE_USER", ""), "password": os.environ.get("INTAKE_PASSWORD", ""), "name": "Test account"}
    _, me = call("GET", "/api/me")
    code, r = call("POST", "/api/first-account" if me["first_account"] else "/api/sign-in", who)
    if code != 200:
        sys.exit(f"Could not sign in: {r.get('error')} Set INTAKE_USER and INTAKE_PASSWORD.")


def run_agents(sid: str) -> list[str]:
    """Approve each step and run every agent, the production agent for the first epic only."""
    lines = ["", "## Agents", ""]
    call("POST", f"/api/sessions/{sid}/approve", {"what": "requirements"})
    for name in ("prototype", "api", "sprint", "build"):
        options = {}
        if name == "build":
            _, me = call("GET", "/api/me")
            _, st = call("GET", f"/api/sessions/{sid}")
            options = {"epic": st["outputs"]["parsed"]["epics"][0]["id"], **{k: v[0] for k, v in me["stacks"].items()}}
        t0 = time.time()
        code, st = call("POST", f"/api/sessions/{sid}/agents/{name}/run", options)
        if code != 200:
            lines.append(f"- {name}: did not start: {st.get('error')}")
            continue
        while st["agents"][name]["status"] == "running":
            time.sleep(10)
            _, st = call("GET", f"/api/sessions/{sid}")
        a = st["agents"][name]
        lines.append(f"- {name}: {a['status']} in {int(time.time() - t0)} s, about US${a.get('cost_usd', 0):.2f}. {a.get('error') or ''} Problems: {a.get('problems') or 'none'}")
        print(lines[-1], flush=True)
        if name in ("prototype", "api"):
            call("POST", f"/api/sessions/{sid}/approve", {"what": name})
    return lines


def make_docx(path: Path, paragraphs: list[str]):
    """A minimal valid .docx so the Word-upload path is exercised without any library."""
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{p}</w:t></w:r></w:p>" for p in paragraphs)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)


def empty_checks() -> list[str]:
    lines = []
    _, s = call("POST", "/api/sessions", {})
    code, r = call("POST", f"/api/sessions/{s['id']}/start", {"description": "   ", "auto": True})
    lines.append(f"- Start with an empty description and no documents: HTTP {code}, message: \"{r.get('error')}\"")
    code, r = call("POST", f"/api/sessions/{s['id']}/documents?name=empty.txt", raw=b"")
    lines.append(f"- Upload an empty file: HTTP {code}, message: \"{r.get('error')}\"")
    code, r = call("POST", f"/api/sessions/{s['id']}/documents?name=tool.exe", raw=b"MZ")
    lines.append(f"- Upload an unsupported file type: HTTP {code}, message: \"{r.get('error')}\"")
    code, r = call("POST", f"/api/sessions/{s['id']}/answer", {"answer": "A"})
    lines.append(f"- Answer when no question is waiting: HTTP {code}, message: \"{r.get('error')}\"")
    return lines


def main():
    sign_in()
    lines = ["# End-to-end run", "", "## No-requirements checks (app level)", ""] + empty_checks()
    print("\n".join(lines))
    if "--empty-only" in sys.argv:
        return

    SAMPLE.mkdir(parents=True, exist_ok=True)
    brief = SAMPLE / "lab-booking-brief.docx"
    make_docx(brief, [
        "Sample brief (made up for testing)",
        "Lab equipment booking",
        "Today students email the lab technician to borrow equipment such as oscilloscopes, 3D printers and VR headsets.",
        "Bookings are tracked in a shared spreadsheet. Double bookings happen every week and nobody knows who has what.",
        "Students should be able to see what is free and book a time slot. Technicians approve bookings for expensive items.",
        "Equipment must be returned at the end of the slot. Late returns should be followed up.",
        "The lab is open 9am to 6pm on weekdays. About 600 students and 6 technicians use it.",
    ])
    _, s = call("POST", "/api/sessions", {})
    sid = s["id"]
    code, d = call("POST", f"/api/sessions/{sid}/documents?name={brief.name}", raw=brief.read_bytes())
    print("upload", code, d)
    desc = ("Students and lab technicians at SIT need a simple way to book lab equipment instead of email and a "
            "spreadsheet. See the attached brief.")
    code, st = call("POST", f"/api/sessions/{sid}/start", {"description": desc, "auto": True, "project": {"duration_weeks": 8, "sprint_weeks": 2}})
    print("start", code, st.get("status"), st.get("error"))
    t0 = time.time()
    last = None
    while True:
        time.sleep(10)
        _, st = call("GET", f"/api/sessions/{sid}")
        msg = f"{st['status']:8} {st['stage']} | {st['activity'][-1]['text'] if st['activity'] else ''}"
        if msg != last:
            print(f"{int(time.time() - t0):5}s {msg}", flush=True)
            last = msg
        if st["status"] in ("done", "error", "waiting"):
            break
        if time.time() - t0 > 3600:
            print("timed out")
            break

    lines += ["", "## Full run", "", f"- Session: `sessions/{sid}`", f"- Description: {desc}",
              f"- Document: {brief.name} (text copy made: {bool(d.get('text_copy'))})",
              f"- Follow all recommended options: on", f"- Final status: **{st['status']}**",
              f"- Time: {int(time.time() - t0)} s, cost about US${st['cost_usd']:.2f}"]
    if st.get("error"):
        lines.append(f"- Error: {st['error']}")
    lines += ["", "### Decisions taken", ""]
    lines += [f"- [{x['stage']}] {x.get('question') or '(question)'} → {x['answer']} (recommended {x.get('recommended')})" for x in st["decisions"]] or ["- none"]
    o = st.get("outputs") or {}
    if o:
        lines += ["", "### Checks", "", f"- ok: {o['check']['ok']}", f"- counts: {o['check'].get('counts')}"]
        lines += [f"- problem: {p}" for p in o["check"]["problems"]]
        lines += ["", f"Outputs: `sessions/{sid}/workspace/{st['feature_dir']}/intake/`"]
    if "--agents" in sys.argv and st["status"] == "done":
        lines += run_agents(sid)
    out = ROOT / "findings" / f"e2e-{sid}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("report:", out)


if __name__ == "__main__":
    main()
