"""End-to-end check against a running server (python server/app.py).

  python scripts/e2e.py                 # full run, accepts every recommended option
  python scripts/e2e.py --empty-only    # only the "no requirements" checks (free, no Claude call)

Writes a short report to findings/e2e-<session>.md.
"""
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

BASE = "http://127.0.0.1:8765"
ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "scripts" / "sample-input"


def call(method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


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
    code, st = call("POST", f"/api/sessions/{sid}/start", {"description": desc, "auto": True})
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
    out = ROOT / "findings" / f"e2e-{sid}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("report:", out)


if __name__ == "__main__":
    main()
