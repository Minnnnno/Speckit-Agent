"""Word and PowerPoint files that people can read: a summary or the full detail, of the parts they choose.

Standard library only. The content is made first as simple blocks (headings, paragraphs, lists, tables); then one writer
turns the blocks into a .docx and another into a .pptx.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date
from xml.sax.saxutils import escape

from requirements import PRIORITY, kind

SECTIONS = {
    "overview": "Overview and progress",
    "epics": "Epics and user stories",
    "requirements": "Functional and non-functional requirements",
    "tests": "Test plan",
    "apis": "APIs from other departments",
    "sprints": "Sprints and velocity",
    "trace": "Traceability",
    "questions": "Open questions and assumptions",
}


# --------------------------------------------------------------------------- what goes in

def blocks(data: dict, sections: list[str], detail: bool, live: dict | None) -> list[tuple]:
    """data: the project's state. live: what DevOps says now (see tracker.live), or None."""
    d = data["outputs"]["parsed"]
    title = data["title"]
    stories = d.get("user_stories", [])
    out: list[tuple] = [("title", title), ("p", f"{'Full detail' if detail else 'Summary'} · {date.today():%d %B %Y}"), ("p", d["feature"].get("summary", ""))]
    items = (live or {}).get("items") or {}
    trace = (live or {}).get("trace")

    if "overview" in sections:
        reqs = d.get("requirements", [])
        out += [("h1", SECTIONS["overview"]), ("table", ["What", "How many"], [
            ["Epics", len(d.get("epics", []))], ["User stories", len(stories)],
            ["Functional requirements", sum(kind(r) == "FR" for r in reqs)], ["Non-functional requirements", sum(kind(r) == "NFR" for r in reqs)],
            ["Tests", len(d.get("test_plan", []))], ["Open questions", len(d.get("open_questions", []))]])]
        steps = [["Requirements", "approved" if data["approvals"].get("requirements", {}).get("version") == data["version"] else "waiting for approval"]]
        for name, label in (("prototype", "Prototype"), ("api", "API contracts"), ("build", "Production code"), ("sprint", "Sprint plan")):
            a = data["agents"].get(name) or {}
            steps.append([label, {"done": "finished", "running": "working", "error": "stopped"}.get(a.get("status"), "not started")])
        out += [("h2", "Steps"), ("table", ["Step", "Status"], steps)]
        m = (live or {}).get("metrics")
        if m:
            out += [("h2", "Progress in Azure DevOps"), ("bullets", [
                f"{m['points_total'] - m['points_left']} of {m['points_total']} points done",
                f"Velocity: {m['velocity'] if m['velocity'] is not None else 'not known yet'}" + (" points a sprint" if m["velocity"] is not None else ""),
                f"{m['sprints_left']} sprints left" + (f", {'on track' if m['on_track'] else 'behind'}" if m["on_track"] is not None else "")])]
        if trace:
            done = sum(r["status"] == "done" for r in trace)
            out.append(("p", f"{done} of {len(trace)} requirements are done."))

    if "epics" in sections:
        out.append(("h1", SECTIONS["epics"]))
        for e in d.get("epics", []):
            mine = [u for u in stories if u.get("epic") == e["id"]]
            out += [("h2", f"{e['id']}: {e['name']} ({PRIORITY.get(e.get('priority'), e.get('priority'))})"), ("p", e.get("summary", ""))]
            if detail:
                out.append(("p", f"Why it matters: {e.get('business_value', '')}"))
                for u in mine:
                    state = (items.get(u["id"]) or {}).get("state")
                    out += [("h3", f"{u['id']}: {u['title']}" + (f" ({state})" if state else "")),
                            ("p", f"As a {u['as_a']}, I want {u['i_want']}, so that {u['so_that']}."), ("bullets", u["acceptance_criteria"])]
            else:
                out.append(("bullets", [f"{u['id']}: {u['title']}" for u in mine]))

    if "requirements" in sections:
        out.append(("h1", SECTIONS["requirements"]))
        for label, k in (("Functional requirements", "FR"), ("Non-functional requirements", "NFR")):
            rows = [r for r in d.get("requirements", []) if kind(r) == k]
            if detail:
                out += [("h2", label), ("table", ["ID", "Requirement", "Priority", "Status", "Source"],
                                        [[r["id"], r["statement"], r.get("priority", ""), r.get("status", ""), r.get("source", "")] for r in rows])]
            else:
                must = [r for r in rows if r.get("priority") == "must"]
                out += [("h2", f"{label} ({len(rows)})"), ("bullets", [f"{r['id']}: {r['statement']}" for r in must[:12]] +
                                                           ([f"and {len(rows) - min(12, len(must))} more"] if len(rows) > 12 or len(must) < len(rows) else []))]

    if "tests" in sections and d.get("test_plan"):
        tests = d["test_plan"]
        out.append(("h1", SECTIONS["tests"]))
        if detail:
            out.append(("table", ["ID", "Test", "Level", "Proves", "Expected"],
                        [[t["id"], t["title"], t.get("level", ""), ", ".join(x for x in [t.get("story"), *t.get("requirements", [])] if x), t.get("expected", "")] for t in tests]))
        else:
            levels: dict[str, int] = {}
            for t in tests:
                levels[t.get("level") or "other"] = levels.get(t.get("level") or "other", 0) + 1
            out += [("p", f"{len(tests)} tests, written before the code. Every acceptance criterion has one."),
                    ("table", ["Level", "Tests"], [[k, v] for k, v in sorted(levels.items())])]
        results = {t.get("id"): t.get("status") for t in ((data["agents"].get("build") or {}).get("report") or {}).get("tests", [])}
        if results:
            out.append(("p", f"Production code test report: {sum(v == 'passed' for v in results.values())} passed, "
                             f"{sum(v == 'failed' for v in results.values())} failed, {sum(v == 'not run' for v in results.values())} not run."))

    if "apis" in sections and data.get("api_index"):
        apis = data["api_index"].get("system_apis", [])
        out.append(("h1", SECTIONS["apis"]))
        if not apis:
            out.append(("p", "No other system is needed."))
        else:
            out.append(("table", ["ID", "System", "Department", "Status"] + (["Data we need"] if detail else []),
                        [[a["id"], a["system"], a.get("department", ""), data["api_status"].get(a["id"], "To request")] + (["; ".join(a.get("data_needed", []))] if detail else []) for a in apis]))

    if "sprints" in sections and data.get("board"):
        b = data["board"]
        sprints = ((live or {}).get("metrics") or {}).get("sprints") or b["sprints"]
        out.append(("h1", SECTIONS["sprints"]))
        out.append(("table", ["Sprint", "Dates", "Goal", "Points", "Done"],
                    [[s["number"], f"{s['start']} to {s['end']}", s.get("goal") or "", s.get("committed", sum(c["points"] for c in b["cards"] if c["sprint"] == s["number"])),
                      s.get("completed", "")] for s in sprints]))
        if detail:
            for s in b["sprints"]:
                cards = [c for c in b["cards"] if c["sprint"] == s["number"]]
                if cards:
                    out += [("h2", f"Sprint {s['number']}"), ("bullets", [f"{c['id']}: {c['title']} ({c['points']} points)" +
                                                                         (f", {(items.get(c['id']) or {}).get('state')}" if items.get(c["id"]) else "") for c in cards])]

    if "trace" in sections:
        out.append(("h1", SECTIONS["trace"]))
        if not trace:
            out.append(("p", "Send the project to Azure DevOps to see which requirements are done."))
        else:
            rows = trace if detail else [r for r in trace if r["status"] != "done"][:15]
            if not detail:
                out.append(("p", f"{sum(r['status'] == 'done' for r in trace)} of {len(trace)} requirements are done. The ones not done yet:"))
            out.append(("table", ["Requirement", "Type", "Stories", "Work done", "Tests", "Status"],
                        [[r["id"], r["type"], ", ".join(r["stories"]), f"{len(r['work_done'])} of {len(r['work'])}", f"{len(r['tests_passed'])} of {len(r['tests'])} passed", r["status"]] for r in rows]))

    if "questions" in sections:
        out.append(("h1", SECTIONS["questions"]))
        qs = d.get("open_questions", [])
        out += [("h2", "Open questions"), ("bullets", [f"{q['id']}: {q['question']}" + (f" Proposed: {q['proposed_answer']}" if detail and q.get("proposed_answer") else "") for q in qs] or ["None"])]
        if detail or len(d.get("assumptions", [])) <= 10:
            out += [("h2", "Assumptions"), ("bullets", [f"{a['id']}: {a['text']}" for a in d.get("assumptions", [])] or ["None"])]
        else:
            out.append(("p", f"{len(d['assumptions'])} assumptions. Download the full detail to see them."))
    return out


# --------------------------------------------------------------------------- Word

def _run(text, bold=False) -> str:
    return f'<w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>'


def _para(text, style: str | None = None, bold=False) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{ppr}{_run(text, bold)}</w:p>"


def docx(content: list[tuple]) -> bytes:
    body = []
    for b in content:
        if b[0] == "title":
            body.append(_para(b[1], "Title"))
        elif b[0] in ("h1", "h2", "h3"):
            body.append(_para(b[1], f"Heading{b[0][1]}"))
        elif b[0] == "p":
            body.append(_para(b[1]))
        elif b[0] == "bullets":
            body += [_para(x, "ListBullet") for x in b[1]]
        elif b[0] == "table":
            head, rows = b[1], b[2]
            cell = lambda v, bold=False: f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/></w:tcPr>{_para(v, "TableText", bold)}</w:tc>'
            trs = [f'<w:tr><w:trPr><w:tblHeader/></w:trPr>{"".join(cell(h, True) for h in head)}</w:tr>'] + [f"<w:tr>{''.join(cell(v) for v in r)}</w:tr>" for r in rows]
            body.append('<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/><w:tblW w:w="5000" w:type="pct"/></w:tblPr>' + "".join(trs) + "</w:tbl>")
            body.append(_para(""))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{"".join(body)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
    font = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'

    def style(sid, name, size, bold=False, color=None, space=120, extra=""):
        return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/><w:qFormat/>'
                f'<w:pPr><w:spacing w:before="{space}" w:after="80"/>{extra}</w:pPr><w:rPr>{"<w:b/>" if bold else ""}{f"<w:color w:val={chr(34)}{color}{chr(34)}/>" if color else ""}<w:sz w:val="{size}"/></w:rPr></w:style>')

    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              f'<w:docDefaults><w:rPrDefault><w:rPr>{font}<w:sz w:val="21"/><w:lang w:val="en-SG"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
              + style("Title", "Title", 44, True, "1F3864", 0) + style("Heading1", "heading 1", 30, True, "1F3864", 360, '<w:keepNext/><w:outlineLvl w:val="0"/>')
              + style("Heading2", "heading 2", 25, True, "2E5597", 240, '<w:keepNext/><w:outlineLvl w:val="1"/>') + style("Heading3", "heading 3", 22, True, None, 200, '<w:keepNext/><w:outlineLvl w:val="2"/>')
              + style("ListBullet", "List Bullet", 21, extra='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:ind w:left="360" w:hanging="360"/>')
              + style("TableText", "Table Text", 18, space=0)
              + '<w:style w:type="table" w:styleId="Grid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>'
              + "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>' for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
              + '</w:tblBorders><w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style></w:styles>')
    numbering = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                 '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
                 '<w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                               '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                               '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                                        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/></Relationships>',
        "word/document.xml": doc, "word/styles.xml": styles, "word/numbering.xml": numbering,
    }
    return _zip(files)


def _zip(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


# --------------------------------------------------------------------------- PowerPoint

EMU = 12700  # per point
W, H = 12192000, 6858000  # 16:9
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
ROWS, LINES = 8, 9  # per slide, so text stays readable


def slides_from(content: list[tuple]) -> list[dict]:
    """Each heading starts a slide. Long lists and tables carry on, on more slides with the same heading."""
    slides: list[dict] = []
    head, sub = "", ""
    for b in content:
        if b[0] == "title":
            slides.append({"kind": "title", "title": b[1], "lines": []})
        elif b[0] == "h1":
            head, sub = b[1], ""
            slides.append({"kind": "section", "title": head, "lines": []})
        elif b[0] in ("h2", "h3"):
            sub = b[1]
            slides.append({"kind": "body", "title": f"{head}: {sub}" if head else sub, "lines": []})
        elif b[0] in ("p", "bullets"):
            lines = [b[1]] if b[0] == "p" else list(b[1])
            if slides and slides[-1]["kind"] == "title" and b[0] == "p":
                slides[-1]["lines"].append(b[1])
                continue
            for line in lines:
                cur = slides[-1] if slides else None
                if not cur or cur["kind"] == "title" or cur.get("table") or len(cur["lines"]) >= LINES:
                    if cur and cur["kind"] == "section" and not cur["lines"] and not cur.get("table"):
                        cur["kind"] = "body"
                    else:
                        slides.append({"kind": "body", "title": (f"{head}: {sub}" if sub else head) + (" (continued)" if cur and cur["kind"] != "title" else ""), "lines": []})
                slides[-1]["lines"].append(("bullet" if b[0] == "bullets" else "text", str(line)))
        elif b[0] == "table":
            rows, i = b[2], 0
            while i < max(1, len(rows)):
                cur = slides[-1] if slides else None
                # A short sentence and its table share a slide.
                if cur and cur["kind"] in ("section", "body") and not cur.get("table") and len(cur["lines"]) <= 2:
                    n = ROWS - len(cur["lines"])
                    cur.update(kind="body", table=(b[1], rows[i:i + n]))
                else:
                    n = ROWS
                    slides.append({"kind": "body", "title": (f"{head}: {sub}" if sub else head) + (" (continued)" if i else ""), "lines": [], "table": (b[1], rows[i:i + n])})
                i += n
    for s in slides:  # a section heading with nothing under it
        if s["kind"] == "section" and not s["lines"]:
            s["kind"] = "title"
    return slides


def _text_body(paragraphs: list[tuple[str, str]], size: int) -> str:
    ps = []
    for how, text in paragraphs:
        bullet = '<a:pPr marL="285750" indent="-285750"><a:buFont typeface="Arial"/><a:buChar char="•"/></a:pPr>' if how == "bullet" else '<a:pPr marL="0" indent="0"><a:buNone/></a:pPr>'
        ps.append(f'<a:p>{bullet}<a:r><a:rPr lang="en-SG" sz="{size}" dirty="0"/><a:t>{escape(text)}</a:t></a:r></a:p>')
    return f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0"><a:normAutofit/></a:bodyPr><a:lstStyle/>{"".join(ps) or "<a:p/>"}</p:txBody>'


def _shape(n: int, name: str, x: int, y: int, w: int, h: int, body: str) -> str:
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{n}" name="{name}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>{body}</p:sp>')


def _table(n: int, head: list, rows: list[list], x: int, y: int, w: int) -> str:
    cols = len(head)
    widths = [w // cols] * cols
    if cols > 2:  # the text column gets more room
        widths = [int(w * 0.12)] + [int(w * 0.88 / (cols - 1))] * (cols - 1)
        widths[1] = w - sum(widths) + widths[1]
    size = 1200 if len(rows) <= 6 else 1100

    def cell(v, header=False):
        fill = '<a:solidFill><a:srgbClr val="1F3864"/></a:solidFill>' if header else '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
        color = '<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>' if header else '<a:solidFill><a:srgbClr val="262626"/></a:solidFill>'
        line = "".join(f'<a:{e} w="6350"><a:solidFill><a:srgbClr val="BFBFBF"/></a:solidFill></a:{e}>' for e in ("lnL", "lnR", "lnT", "lnB"))
        text = escape(str(v))[:300]
        return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-SG" sz="{size}" b="{1 if header else 0}" dirty="0">{color}</a:rPr><a:t>{text}</a:t></a:r></a:p></a:txBody>'
                f'<a:tcPr marL="68580" marR="68580" marT="45720" marB="45720">{line}{fill}</a:tcPr></a:tc>')

    grid = "".join(f'<a:gridCol w="{x_}"/>' for x_ in widths)
    trs = f'<a:tr h="370840">{"".join(cell(h, True) for h in head)}</a:tr>' + "".join(f'<a:tr h="370840">{"".join(cell(v) for v in r)}</a:tr>' for r in rows)
    return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{n}" name="Table"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{370840 * (len(rows) + 1)}"/></p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            f'<a:tbl><a:tblPr firstRow="1" bandRow="0"/><a:tblGrid>{grid}</a:tblGrid>{trs}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')


def _slide(s: dict, number: int) -> str:
    margin = 609600
    shapes = []
    if s["kind"] == "title":
        shapes.append(_shape(2, "Title", margin, 2286000, W - 2 * margin, 1219200, _text_body([("text", s["title"])], 4000).replace('dirty="0"', 'b="1" dirty="0"')))
        if s["lines"]:
            shapes.append(_shape(3, "Subtitle", margin, 3581400, W - 2 * margin, 1524000, _text_body([("text", x) for x in s["lines"]], 1800)))
    else:
        shapes.append(_shape(2, "Title", margin, 381000, W - 2 * margin, 762000, _text_body([("text", s["title"])], 2600).replace('dirty="0"', 'b="1" dirty="0"')))
        y = 1295400
        if s["lines"]:
            h = min(H - y - 457200, 381000 * len(s["lines"]) + 228600) if s.get("table") else H - y - 457200
            shapes.append(_shape(3, "Text", margin, y, W - 2 * margin, h, _text_body(s["lines"], 1800)))
            y += h
        if s.get("table"):
            shapes.append(_table(4, s["table"][0], s["table"][1], margin, y, W - 2 * margin))
    foot = _shape(9, "Slide number", W - margin - 914400, H - 381000, 914400, 228600, _text_body([("text", str(number))], 1000))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld {A} {R} {P}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(shapes)}{foot}</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


THEME = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:theme {A} name="Software Factory"><a:themeElements><a:clrScheme name="Software Factory">'
         '<a:dk1><a:srgbClr val="262626"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F3864"/></a:dk2><a:lt2><a:srgbClr val="EEF1F6"/></a:lt2>'
         '<a:accent1><a:srgbClr val="2E5597"/></a:accent1><a:accent2><a:srgbClr val="C00000"/></a:accent2><a:accent3><a:srgbClr val="548235"/></a:accent3>'
         '<a:accent4><a:srgbClr val="BF8F00"/></a:accent4><a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="7F7F7F"/></a:accent6>'
         '<a:hlink><a:srgbClr val="2E5597"/></a:hlink><a:folHlink><a:srgbClr val="7030A0"/></a:folHlink></a:clrScheme>'
         '<a:fontScheme name="Software Factory"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
         '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
         '<a:fmtScheme name="Software Factory"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
         '<a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
         '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
         '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>'
         '</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')
EMPTY_TREE = ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
              '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>')
MASTER = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {A} {R} {P}>'
          + EMPTY_TREE.replace("<p:cSld>", '<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
          + '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
          '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3200"/></a:lvl1pPr></p:titleStyle>'
          '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle><p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>')
LAYOUT = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {A} {R} {P} type="blank" preserve="1"><p:cSld name="Blank">{EMPTY_TREE[len("<p:cSld>"):]}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _rels(items: list[tuple[str, str, str]]) -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="{i}" Type="{REL}/{t}" Target="{target}"/>' for i, t, target in items) + "</Relationships>")


def pptx(content: list[tuple]) -> bytes:
    slides = slides_from(content)
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                               '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
                               '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
                               '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
                               + "".join(f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, len(slides) + 1))
                               + "</Types>",
        "_rels/.rels": _rels([("rId1", "officeDocument", "ppt/presentation.xml")]),
        "ppt/presentation.xml": (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {A} {R} {P} saveSubsetFonts="1">'
                                 '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'
                                 + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 2}"/>' for i in range(1, len(slides) + 1))
                                 + f'</p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle/></p:presentation>'),
        "ppt/_rels/presentation.xml.rels": _rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml"), ("rId2", "theme", "theme/theme1.xml"),
                                                  *[(f"rId{i + 2}", "slide", f"slides/slide{i}.xml") for i in range(1, len(slides) + 1)]]),
        "ppt/slideMasters/slideMaster1.xml": MASTER,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": LAYOUT,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]),
        "ppt/theme/theme1.xml": THEME,
    }
    for i, s in enumerate(slides, 1):
        files[f"ppt/slides/slide{i}.xml"] = _slide(s, i)
        files[f"ppt/slides/_rels/slide{i}.xml.rels"] = _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")])
    return _zip(files)


def make(data: dict, sections: list[str], detail: bool, fmt: str, live: dict | None) -> tuple[bytes, str]:
    chosen = [x for x in SECTIONS if x in sections]
    if not chosen:
        raise ValueError("Choose at least one part to put in the file.")
    if fmt not in ("docx", "pptx"):
        raise ValueError("Choose Word or PowerPoint.")
    content = blocks(data, chosen, detail, live)
    body = docx(content) if fmt == "docx" else pptx(content)
    safe = "".join(c if c.isalnum() or c in " -" else " " for c in data["title"]).strip()[:60] or "project"
    return body, f"{safe} - {'detail' if detail else 'summary'}.{fmt}"
