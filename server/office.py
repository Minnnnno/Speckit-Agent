"""Word and PowerPoint files that people can read: a summary or the full detail, of the parts they choose.

Standard library only. The content is made first as blocks: pictures of each part (number tiles, the steps, the map of
epics, a page per epic, charts, a sprint timeline, cards) and, for the full detail, plain headings, lists and tables in an
appendix. Then one writer turns the blocks into a .docx and another into a .pptx. Charts are real Office charts, with
their numbers in an embedded sheet, so people can click and change them.

Nothing may run off a slide: text is measured and made smaller, or shortened, to fit its box, and long tables carry on
onto more slides by height, not by a fixed number of rows.
"""
from __future__ import annotations

import io
import math
import re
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
BOARDS = {"azure": "Azure DevOps", "gitlab": "GitLab", "jira": "Jira"}

NAVY, BLUE, PALE, LINE, TEXT, GREY = "1F3864", "2E5597", "EEF1F6", "C9D1DE", "262626", "6B6B6B"
GREEN, AMBER, RED, LIGHT, SKY = "548235", "BF8F00", "C00000", "9DC3E6", "DCE6F2"

# Requirement types, put in three groups that a manager can tell apart.
GROUPS = (("Functional", ("functional", "data")), ("Constraints", ("constraint", "compliance")), ("Quality and success measures", ()))
GROUP_NOTE = "Functional: what the app does. Constraints: limits it must keep. Quality and success measures: how well it must work, and how success is checked."
STATUSES = (("decided", "Decided", BLUE), ("assumption", "Assumption", LIGHT), ("open", "Open", AMBER))
RESULTS = (("passed", "Passed", GREEN), ("failed", "Failed", RED), ("not run", "Not run", "A6A6A6"))


def group(r: dict) -> str:
    for label, types in GROUPS[:2]:
        if r.get("type") in types:
            return label
    return GROUPS[2][0]


SHALL = re.compile(r"^the (?:system|app|application)\s+(?:shall|must|will|should)(?:\s*,\s*|\s+)(not\s+)?", re.I)
MID_SHALL = re.compile(r"\bthe (?:system|app|application)\s+(?:shall|must|will|should)(?:\s*,\s*|\s+)(not\s+)?", re.I)


def short(statement: str) -> str:
    """'The system shall show X.' becomes 'Show X'. 'shall not' becomes 'Never'. 'When Y, the system shall X' becomes 'When Y, X'."""
    s = str(statement or "").strip().rstrip(".")
    m = SHALL.match(s)
    if m:
        rest = s[m.end():]
        s = "Never " + rest if m.group(1) else rest[:1].upper() + rest[1:]
    return MID_SHALL.sub(lambda m: "never " if m.group(1) else "", s)


def clip(text: str, n: int) -> str:
    """At most n characters, cut at a word."""
    text = str(text)
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def day(iso: str) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return f"{d.day} {d:%b}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# --------------------------------------------------------------------------- what goes in

def blocks(data: dict, sections: list[str], detail: bool, live: dict | None) -> list[tuple]:
    """data: the project's state. live: what the board says now (see tracker.live), or None."""
    d = data["outputs"]["parsed"]
    stories = d.get("user_stories", [])
    reqs = d.get("requirements", [])
    tests = d.get("test_plan", [])
    epics = d.get("epics", [])
    by_id = {r["id"]: r for r in reqs}
    items = (live or {}).get("items") or {}
    trace = (live or {}).get("trace")
    metrics = (live or {}).get("metrics")
    board_name = BOARDS.get(((data.get("devops") or {}).get("tool")) or "azure", "the board") if data.get("devops") else None
    results = {t.get("id"): t.get("status") for t in ((data["agents"].get("build") or {}).get("report") or {}).get("tests", [])}
    counts = {k: sum(v == k for v in results.values()) for k, _, _ in RESULTS}

    out: list[tuple] = [("cover", {"title": data["title"], "meta": f"{'Full detail' if detail else 'Summary'} · {date.today():%d %B %Y}",
                                   "summary": d["feature"].get("summary", "")})]
    appendix: list[tuple] = []

    if "overview" in sections:
        steps = [("Requirements", *(("approved", GREEN) if data["approvals"].get("requirements", {}).get("version") == data["version"] else ("waiting for approval", AMBER)))]
        for name, label in (("prototype", "Prototype"), ("api", "API contracts"), ("build", "Production code"), ("sprint", "Sprint plan")):
            st = (data["agents"].get(name) or {}).get("status")
            steps.append((label, *{"done": ("finished", GREEN), "running": ("working", AMBER), "error": ("stopped", RED)}.get(st, ("not started", "A6A6A6"))))
        fr = sum(kind(r) == "FR" for r in reqs)
        tiles = [(len(epics), "Epics", "big pieces of work"), (len(stories), "User stories", "what people can do"),
                 (len(reqs), "Requirements", f"{fr} functional"),
                 (len(tests), "Tests", f"{counts['passed']} passed" if results else "written before the code"),
                 (len(d.get("open_questions", [])), "Open questions", "need a decision")]
        on_board = []
        if metrics:
            v = metrics.get("velocity")
            on_board = [(f"{metrics['points_total'] - metrics['points_left']} of {metrics['points_total']}", "Points done", ""),
                        (v if v is not None else "–", "Velocity", "points a sprint" if v is not None else "not known yet"),
                        (metrics["sprints_left"], "Sprints left", "" if metrics.get("on_track") is None else ("on track" if metrics["on_track"] else "behind"))]
        if trace:
            on_board.append((f"{sum(r['status'] == 'done' for r in trace)} of {len(trace)}", "Requirements done", ""))
        attention = [(len(d.get("open_questions", [])), "open questions", "need a decision"),
                     (sum(r.get("status") == "open" for r in reqs), "open requirements", "wait on those decisions"),
                     (sum(r.get("status") == "assumption" for r in reqs), "assumptions", "need a yes before the build relies on them")]
        if data.get("api_index"):
            attention.append((sum(data["api_status"].get(a["id"], "To request") != "Agreed" for a in data["api_index"].get("system_apis", [])),
                              "APIs from other departments", "still to agree"))
        out += [("h1", SECTIONS["overview"]), ("overview", {"tiles": tiles, "steps": steps, "results": counts if results else None,
                                                             "board": on_board, "board_name": board_name, "attention": [a for a in attention if a[0]]})]

    if "epics" in sections and epics:
        out.append(("h1", SECTIONS["epics"]))
        out.append(("epicmap", {"objective": d["feature"].get("objective") or d["feature"].get("summary", ""),
                                "epics": [{"id": e["id"], "name": e["name"], "priority": PRIORITY.get(e.get("priority"), e.get("priority") or ""),
                                           "stories": [(u["id"], u["title"]) for u in stories if u.get("epic") == e["id"]]} for e in epics]}))
        for e in epics:
            mine = [u for u in stories if u.get("epic") == e["id"]]
            journey = [{"id": u["id"], "title": u["title"], "want": f"I want {u['i_want']}.", "state": (items.get(u["id"]) or {}).get("state"),
                        "functional": [(i, short(by_id[i]["statement"])) for i in u.get("requirements", []) if i in by_id and group(by_id[i]) == GROUPS[0][0]]}
                       for u in mine]
            linked = {i for u in mine for i in u.get("requirements", []) if i in by_id}
            mine_ids = {u["id"] for u in mine}
            et = [t for t in tests if t.get("story") in mine_ids]
            out.append(("epic", {"id": e["id"], "name": e["name"], "summary": e.get("summary", ""), "priority": PRIORITY.get(e.get("priority"), e.get("priority") or ""),
                                 "value": e.get("business_value", ""), "journey": journey, "tests": len(et),
                                 "others": sum(group(by_id[i]) != GROUPS[0][0] for i in linked),
                                 "passed": sum(results.get(t["id"]) == "passed" for t in et) if results else None}))
            if detail:
                for u in mine:
                    state = (items.get(u["id"]) or {}).get("state")
                    if not any(b == ("h2", "User stories and acceptance criteria") for b in appendix):
                        appendix.append(("h2", "User stories and acceptance criteria"))
                    appendix += [("sub", f"{u['id']}: {u['title']}" + (f" ({state})" if state else "")),
                                 ("p", f"As a {u['as_a']}, I want {u['i_want']}, so that {u['so_that']}."), ("bullets", u["acceptance_criteria"])]

    if "requirements" in sections and reqs:
        out.append(("h1", SECTIONS["requirements"]))
        groups = []
        for label, _ in GROUPS:
            rows = [r for r in reqs if group(r) == label]
            if rows:
                groups.append((f"{label} ({len(rows)})", [sum((r.get("status") or "decided") == k or (k == "decided" and r.get("status") not in ("assumption", "open")) for r in rows)
                                                          for k, _, _ in STATUSES]))
                if detail:
                    appendix += [("h2", f"{label} requirements"), ("table", ["ID", "Requirement", "Priority", "Status", "Source"],
                                                                 [[r["id"], r["statement"], r.get("priority", ""), r.get("status", ""), r.get("source", "")] for r in rows])]
        prio = {p: sum(r.get("priority") == p for r in reqs) for p in ("must", "should", "could")}
        out.append(("reqs", {"total": len(reqs), "priority": prio, "groups": groups,
                             "open": [(r["id"], short(r["statement"])) for r in reqs if r.get("status") == "open"],
                             "assumptions": sum(r.get("status") == "assumption" for r in reqs)}))

    if "tests" in sections and tests:
        out.append(("h1", SECTIONS["tests"]))
        levels: dict[str, int] = {}
        for t in tests:
            levels[t.get("level") or "other"] = levels.get(t.get("level") or "other", 0) + 1
        epic_of = {u["id"]: u.get("epic") for u in stories}
        cats = [e["id"] for e in epics] + (["Whole app"] if any(t.get("story") not in epic_of for t in tests) else [])
        per = {c: [0, 0, 0, 0] for c in cats}
        for t in tests:
            c = epic_of.get(t.get("story")) or "Whole app"
            if c in per:
                st = results.get(t["id"])
                per[c][[k for k, _, _ in RESULTS].index(st) if st in counts else 3] += 1
        out.append(("tests", {"total": len(tests), "levels": sorted(levels.items(), key=lambda x: -x[1]), "results": counts if results else None,
                              "by_epic": [(c, per[c]) for c in cats]}))
        if detail:
            appendix += [("h2", "Every test"), ("table", ["ID", "Test", "Level", "Proves", "Expected"] + (["Result"] if results else []),
                                                [[t["id"], t["title"], t.get("level", ""), ", ".join(x for x in [t.get("story"), *t.get("requirements", [])] if x), t.get("expected", "")]
                                                 + ([results.get(t["id"], "")] if results else []) for t in tests])]

    if "apis" in sections and data.get("api_index"):
        apis = data["api_index"].get("system_apis", [])
        out += [("h1", SECTIONS["apis"]), ("apis", {"systems": [{"id": a["id"], "system": a["system"], "department": a.get("department") or "To be confirmed",
                                                                 "status": data["api_status"].get(a["id"], "To request"), "needs": a.get("data_needed", [])} for a in apis]})]

    if "sprints" in sections and data.get("board"):
        b = data["board"]
        sprints = ((live or {}).get("metrics") or {}).get("sprints") or b["sprints"]
        rows = [{"n": s["number"], "start": s["start"], "end": s["end"], "goal": s.get("goal") or "", "state": s.get("state", "planned"),
                 "points": s.get("committed", sum(c["points"] for c in b["cards"] if c["sprint"] == s["number"])), "done": s.get("completed")} for s in sprints]
        out += [("h1", SECTIONS["sprints"]), ("sprints", {"sprints": rows, "velocity": (metrics or {}).get("velocity")})]
        if detail:
            out.append(("sprintwork", {"sprints": [{"n": s["number"], "start": s["start"], "end": s["end"],
                                                     "cards": [(c["id"], c["title"], c["points"], (items.get(c["id"]) or {}).get("state")) for c in b["cards"] if c["sprint"] == s["number"]]}
                                                    for s in b["sprints"]]}))

    if "trace" in sections and reqs:
        out.append(("h1", SECTIONS["trace"]))
        ids = [r["id"] for r in reqs]
        storied = {i for u in stories for i in u.get("requirements", [])}
        tested: dict[str, list] = {}
        for t in tests:
            for i in t.get("requirements", []):
                tested.setdefault(i, []).append(results.get(t["id"]))
        bars = [("Linked to a user story", sum(i in storied for i in ids)), ("Checked by a test", sum(i in tested for i in ids))]
        if results:
            bars.append(("All its tests passed", sum(i in tested and all(x == "passed" for x in tested[i]) for i in ids)))
        if trace:
            bars.append((f"Done on {board_name or 'the board'}", sum(r["status"] == "done" for r in trace)))
        out.append(("trace", {"total": len(reqs), "bars": bars, "linked": bool(trace), "board_name": board_name,
                              "loose": [(i, short(by_id[i]["statement"])) for i in ids if i not in storied and i not in tested]}))
        if detail and trace:
            appendix += [("h2", "Traceability, requirement by requirement"), ("table", ["Requirement", "Type", "Stories", "Work done", "Tests", "Status"],
                                                                              [[r["id"], r["type"], ", ".join(r["stories"]), f"{len(r['work_done'])} of {len(r['work'])}",
                                                                                f"{len(r['tests_passed'])} of {len(r['tests'])} passed", r["status"]] for r in trace])]

    if "questions" in sections:
        out.append(("h1", SECTIONS["questions"]))
        assumptions = d.get("assumptions", [])
        out.append(("questions", {"questions": [{"id": q["id"], "text": q["question"], "proposed": q.get("proposed_answer") or "", "affects": q.get("blocks", [])}
                                                for q in d.get("open_questions", [])], "assumptions": len(assumptions), "detail": detail}))
        if detail and assumptions:
            appendix += [("h2", "Assumptions"), ("bullets", [f"{a['id']}: {a['text']}" for a in assumptions])]

    if appendix:
        out += [("divider", "Appendix: full detail")] + appendix
    return out


# --------------------------------------------------------------------------- measuring text

def wrap_lines(text, width: float, size: float, bold=False) -> int:
    """How many lines the text takes in a box `width` points wide. Errs on the side of more lines."""
    cpl = max(1, int(width / (size * (0.54 if bold else 0.5))))
    n = 0
    for para in str(text).split("\n"):
        n += 1
        cur = 0
        for w in para.split(" "):
            ln = len(w)
            while ln > cpl:  # a very long word breaks
                n += 1 if cur else 0
                ln -= cpl
                cur = 0
            if cur and cur + 1 + ln > cpl:
                n += 1
                cur = ln
            else:
                cur += (1 if cur else 0) + ln
    return n


def fit(text, w: float, h: float, hi: float, lo: float, bold=False, gap=1.25) -> tuple[float, str]:
    """The biggest size from hi down to lo at which the text fits; below that, the text is shortened."""
    text = str(text)
    s = hi
    while s >= lo:
        if wrap_lines(text, w, s, bold) * s * gap <= h:
            return s, text
        s -= 0.5
    words = text.split(" ")
    while len(words) > 1 and wrap_lines(" ".join(words) + "…", w, lo, bold) * lo * gap > h:
        words.pop()
    return lo, " ".join(words).rstrip(",.;:") + "…"


def fit_list(lines: list[str], w: float, h: float, hi: float, lo: float, space=3.0, gap=1.2) -> tuple[float, int]:
    """The size, and how many lines are shown, for a list in a box. Lines that do not fit are dropped from the end."""
    def height(s, k):
        return sum(wrap_lines(x, w, s) * s * gap + space for x in lines[:k])
    s = hi
    while s >= lo:
        if height(s, len(lines)) <= h:
            return s, len(lines)
        s -= 0.5
    k = len(lines)
    while k > 1 and height(lo, k) + lo * gap > h:
        k -= 1
    return lo, k


# --------------------------------------------------------------------------- charts (shared by Word and PowerPoint)

C_NS = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
OVERLAP = '<c:overlap val="100"/>'
EMPTY_P = '<a:p><a:endParaRPr lang="en-SG"/></a:p>'
CHART_TYPE = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"


def chart(cats: list, series: list[tuple], dir="col", stacked=False, legend=None, font=10.0, vmax=None, gap=60) -> dict:
    """series: (name, values, colour) each."""
    return {"cats": [str(c) for c in cats], "series": series, "dir": dir, "stacked": stacked,
            "legend": len(series) > 1 if legend is None else legend, "font": font, "max": vmax, "gap": gap}


def _txpr(size: float, color=GREY, bold=False) -> str:
    return (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{int(size * 100)}" b="{int(bold)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="Calibri"/></a:defRPr></a:pPr><a:endParaRPr lang="en-SG"/></a:p></c:txPr>')


def chart_xml(spec: dict) -> str:
    cats, n = spec["cats"], len(spec["cats"])
    cat_cache = f'<c:ptCount val="{n}"/>' + "".join(f'<c:pt idx="{i}"><c:v>{escape(c)}</c:v></c:pt>' for i, c in enumerate(cats))
    sers = []
    for k, (name, values, color) in enumerate(spec["series"]):
        col = chr(ord("B") + k)
        pts = "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values) if v is not None)
        labels = (f'<c:dLbls><c:numFmt formatCode="0;;;" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>'
                  f'{_txpr(spec["font"], "FFFFFF" if spec["stacked"] else TEXT, True)}<c:dLblPos val="{"ctr" if spec["stacked"] else "outEnd"}"/>'
                  '<c:showLegendKey val="0"/><c:showVal val="1"/><c:showCatName val="0"/><c:showSerName val="0"/><c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbls>')
        sers.append(f'<c:ser><c:idx val="{k}"/><c:order val="{k}"/><c:tx><c:strRef><c:f>Sheet1!${col}$1</c:f><c:strCache><c:ptCount val="1"/><c:pt idx="0"><c:v>{escape(name)}</c:v></c:pt></c:strCache></c:strRef></c:tx>'
                    f'<c:spPr><a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln></c:spPr><c:invertIfNegative val="0"/>{labels}'
                    f'<c:cat><c:strRef><c:f>Sheet1!$A$2:$A${n + 1}</c:f><c:strCache>{cat_cache}</c:strCache></c:strRef></c:cat>'
                    f'<c:val><c:numRef><c:f>Sheet1!${col}$2:${col}${n + 1}</c:f><c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="{n}"/>{pts}</c:numCache></c:numRef></c:val></c:ser>')
    bar = spec["dir"] == "bar"
    grid = '<c:majorGridlines><c:spPr><a:ln w="6350"><a:solidFill><a:srgbClr val="E4E8EF"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'
    vmax = f'<c:max val="{spec["max"]}"/>' if spec.get("max") else ""
    legend = f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>{_txpr(spec["font"])}</c:legend>' if spec["legend"] else ""
    return (f'{XML}<c:chartSpace {C_NS} {A} {R}><c:roundedCorners val="0"/><c:chart><c:autoTitleDeleted val="1"/><c:plotArea><c:layout/>'
            f'<c:barChart><c:barDir val="{spec["dir"]}"/><c:grouping val="{"stacked" if spec["stacked"] else "clustered"}"/><c:varyColors val="0"/>{"".join(sers)}'
            f'<c:gapWidth val="{spec["gap"]}"/>{OVERLAP if spec["stacked"] else ""}<c:axId val="1001"/><c:axId val="1002"/></c:barChart>'
            f'<c:catAx><c:axId val="1001"/><c:scaling><c:orientation val="{"maxMin" if bar else "minMax"}"/></c:scaling><c:delete val="0"/><c:axPos val="{"l" if bar else "b"}"/>'
            '<c:numFmt formatCode="General" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="BFBFBF"/></a:solidFill></a:ln></c:spPr>{_txpr(spec["font"], TEXT)}'
            '<c:crossAx val="1002"/><c:crosses val="autoZero"/><c:auto val="1"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/><c:noMultiLvlLbl val="0"/></c:catAx>'
            f'<c:valAx><c:axId val="1002"/><c:scaling><c:orientation val="minMax"/>{vmax}<c:min val="0"/></c:scaling><c:delete val="1"/><c:axPos val="{"t" if bar else "l"}"/>{grid}'
            '<c:numFmt formatCode="General" sourceLinked="1"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="nextTo"/>'
            '<c:crossAx val="1001"/><c:crosses val="autoZero"/><c:crossBetween val="between"/></c:valAx>'
            f'<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr></c:plotArea>{legend}<c:plotVisOnly val="1"/><c:dispBlanksAs val="gap"/></c:chart>'
            f'<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{_txpr(spec["font"])}<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>')


def chart_sheet(spec: dict) -> bytes:
    """The chart's numbers as a small workbook, so Office can edit them."""
    def cell(ref, v):
        if isinstance(v, (int, float)):
            return f'<c r="{ref}"><v>{v}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
    cols = [chr(ord("A") + i) for i in range(len(spec["series"]) + 1)]
    rows = [[""] + [s[0] for s in spec["series"]]] + [[c] + [s[1][i] for s in spec["series"]] for i, c in enumerate(spec["cats"])]
    sheet = "".join(f'<row r="{r + 1}">' + "".join(cell(f"{cols[k]}{r + 1}", v) for k, v in enumerate(row) if v is not None) + "</row>" for r, row in enumerate(rows))
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    files = {
        "[Content_Types].xml": f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                               '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": _rels([("rId1", "officeDocument", "xl/workbook.xml")]),
        "xl/workbook.xml": f'{XML}<workbook xmlns="{main}" {R}><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _rels([("rId1", "worksheet", "worksheets/sheet1.xml")]),
        "xl/worksheets/sheet1.xml": f'{XML}<worksheet xmlns="{main}"><sheetData>{sheet}</sheetData></worksheet>',
    }
    return _zip(files)


def _rels(items: list[tuple[str, str, str]]) -> str:
    return (f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="{i}" Type="{REL}/{t}" Target="{target}"/>' for i, t, target in items) + "</Relationships>")


def _zip(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return out.getvalue()


def _add_charts(files: dict, overrides: list, folder: str, charts: list[dict]) -> None:
    for i, spec in enumerate(charts, 1):
        files[f"{folder}/charts/chart{i}.xml"] = chart_xml(spec)
        files[f"{folder}/charts/_rels/chart{i}.xml.rels"] = _rels([("rId1", "package", f"../embeddings/Chart_data_{i}.xlsx")])
        files[f"{folder}/embeddings/Chart_data_{i}.xlsx"] = chart_sheet(spec)
        overrides.append(f'<Override PartName="/{folder}/charts/chart{i}.xml" ContentType="{CHART_TYPE}"/>')


# --------------------------------------------------------------------------- PowerPoint

PT = 12700  # EMU per point
SW, SH, M = 960, 540, 48  # slide size and margin, in points (16:9)
CW = SW - 2 * M


def E(v: float) -> int:
    return int(round(v * PT))


def run(text, size, bold=False, color=TEXT, italic=False) -> str:
    return (f'<a:r><a:rPr lang="en-SG" sz="{int(size * 100)}" b="{int(bold)}" i="{int(italic)}" dirty="0"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
            f'<a:latin typeface="Calibri"/><a:cs typeface="Calibri"/></a:rPr><a:t>{escape(str(text))}</a:t></a:r>')


def para(runs, align="l", bullet=False, before=0.0, size=12.0) -> str:
    runs = runs if isinstance(runs, list) else [runs]
    spc = f'<a:spcBef><a:spcPts val="{int(before * 100)}"/></a:spcBef>' if before else ""
    bu = (f'<a:buClr><a:srgbClr val="{BLUE}"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="•"/>' if bullet else "<a:buNone/>")
    mar = f' marL="{E(size * 0.9)}" indent="{-E(size * 0.9)}"' if bullet else ' marL="0" indent="0"'
    return f'<a:p><a:pPr algn="{align}"{mar}><a:lnSpc><a:spcPct val="100000"/></a:lnSpc>{spc}{bu}</a:pPr>{"".join(runs)}<a:endParaRPr lang="en-SG" sz="{int(size * 100)}"/></a:p>'


class Slide:
    def __init__(self, deck: "Deck", bg: str | None = None):
        self.deck, self.bg, self.parts, self.charts, self.n = deck, bg, [], [], 1

    def _id(self) -> int:
        self.n += 1
        return self.n

    def box(self, x, y, w, h, paras="", fill=None, line=None, geom="rect", anchor="t", inset=(0, 0, 0, 0), lw=0.75, adj=None) -> None:
        f = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        ln = f'<a:ln w="{E(lw)}"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>' if line else "<a:ln><a:noFill/></a:ln>"
        av = f'<a:gd name="adj" fmla="val {adj}"/>' if adj is not None else ""
        paras = "".join(paras) if isinstance(paras, list) else paras
        i = self._id()
        self.parts.append(f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Shape {i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{E(x)}" y="{E(y)}"/>'
                          f'<a:ext cx="{E(w)}" cy="{E(h)}"/></a:xfrm><a:prstGeom prst="{geom}"><a:avLst>{av}</a:avLst></a:prstGeom>{f}{ln}</p:spPr>'
                          f'<p:txBody><a:bodyPr wrap="square" lIns="{E(inset[0])}" tIns="{E(inset[1])}" rIns="{E(inset[2])}" bIns="{E(inset[3])}" anchor="{anchor}" rtlCol="0">'
                          f'<a:noAutofit/></a:bodyPr><a:lstStyle/>{paras or EMPTY_P}</p:txBody></p:sp>')

    def line(self, x1, y1, x2, y2, color=BLUE, w=1.25, arrow=False) -> None:
        flip = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
        tail = '<a:tailEnd type="triangle" w="med" len="med"/>' if arrow else ""
        i = self._id()
        self.parts.append(f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{i}" name="Line {i}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr><p:spPr><a:xfrm{flip}>'
                          f'<a:off x="{E(min(x1, x2))}" y="{E(min(y1, y2))}"/><a:ext cx="{E(abs(x2 - x1))}" cy="{E(abs(y2 - y1))}"/></a:xfrm>'
                          f'<a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom><a:ln w="{E(w)}"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>{tail}</a:ln></p:spPr></p:cxnSp>')

    def chart(self, x, y, w, h, spec: dict) -> None:
        self.deck.charts.append(spec)
        rid = f"rId{len(self.charts) + 2}"
        self.charts.append((rid, len(self.deck.charts)))
        i = self._id()
        self.parts.append(f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{i}" name="Chart {i}"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
                          f'<p:xfrm><a:off x="{E(x)}" y="{E(y)}"/><a:ext cx="{E(w)}" cy="{E(h)}"/></p:xfrm><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                          f'<c:chart {C_NS} r:id="{rid}"/></a:graphicData></a:graphic></p:graphicFrame>')

    def table(self, x, y, widths: list[float], head: list, rows: list[tuple[list, float]], head_h: float, size: float) -> None:
        def cell(v, header=False):
            fill = NAVY if header else "FFFFFF"
            color = "FFFFFF" if header else TEXT
            ln = "".join(f'<a:{e} w="6350"><a:solidFill><a:srgbClr val="BFBFBF"/></a:solidFill></a:{e}>' for e in ("lnL", "lnR", "lnT", "lnB"))
            return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-SG" sz="{int(size * 100)}" b="{int(header)}" dirty="0"><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                    f'<a:latin typeface="Calibri"/></a:rPr><a:t>{escape(cell_text(v))}</a:t></a:r></a:p></a:txBody>'
                    f'<a:tcPr marL="{E(5)}" marR="{E(5)}" marT="{E(3)}" marB="{E(3)}">{ln}<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill></a:tcPr></a:tc>')
        grid = "".join(f'<a:gridCol w="{E(w)}"/>' for w in widths)
        trs = f'<a:tr h="{E(head_h)}">{"".join(cell(h, True) for h in head)}</a:tr>' + "".join(f'<a:tr h="{E(h)}">{"".join(cell(v) for v in r)}</a:tr>' for r, h in rows)
        i = self._id()
        self.parts.append(f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{i}" name="Table {i}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
                          f'<p:xfrm><a:off x="{E(x)}" y="{E(y)}"/><a:ext cx="{E(sum(widths))}" cy="{E(head_h + sum(h for _, h in rows))}"/></p:xfrm>'
                          f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr firstRow="1" bandRow="0"/><a:tblGrid>{grid}</a:tblGrid>{trs}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')

    def xml(self, number: int | None) -> str:
        if number:
            self.box(SW - M - 60, SH - 28, 60, 16, para(run(number, 10, color=GREY), "r"))
        bg = f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{self.bg}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>' if self.bg else ""
        return (f'{XML}<p:sld {A} {R} {P}><p:cSld>{bg}<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                f'<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>{"".join(self.parts)}</p:spTree></p:cSld>'
                '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def cell_text(v) -> str:
    return str(v if v is not None else "")[:400]


class Deck:
    def __init__(self):
        self.slides: list[Slide] = []
        self.charts: list[dict] = []

    def new(self, title: str | None = None, tag: str | None = None, subtitle: str | None = None, bg: str | None = None) -> Slide:
        s = Slide(self, bg)
        self.slides.append(s)
        if title:
            tw = CW - (190 if tag else 0)
            size, text = fit(title, tw, 40, 26, 18, bold=True)
            s.box(M, 24, tw, 42, para(run(text, size, True, NAVY), size=size), anchor="b")
            if tag:
                s.box(SW - M - 180, 30, 180, 30, para(run(tag, 14, True, BLUE), "r"), anchor="b")
            if subtitle:
                size, text = fit(subtitle, CW, 34, 16, 12)
                s.box(M, 70, CW, 36, para(run(text, size, color=TEXT), size=size))
        return s


def tile_row(s: Slide, tiles: list[tuple], y: float, h: float) -> None:
    n = max(1, len(tiles))
    gap = 12
    tw = (CW - gap * (n - 1)) / n
    for i, (val, label, note) in enumerate(tiles):
        big = 34 if h >= 88 else 26
        big = min(big, fit(str(val), tw - 12, big * 1.25, big, 16, bold=True)[0])
        ps = [para(run(val, big, True, NAVY), "ctr", size=big), para(run(label, 13, True, TEXT), "ctr", size=13)]
        if note:
            ps.append(para(run(note, 11, color=GREY), "ctr", size=11))
        s.box(M + i * (tw + gap), y, tw, h, ps, fill=PALE, geom="roundRect", adj=6000, anchor="ctr", inset=(6, 4, 6, 4))


def meter(s: Slide, x: float, y: float, w: float, h: float, parts: list[tuple[str, int, str]]) -> None:
    """A bar split into coloured parts, with a legend under it."""
    total = sum(v for _, v, _ in parts) or 1
    cx = x
    for label, v, color in parts:
        if not v:
            continue
        pw = w * v / total
        s.box(cx, y, pw, h, para(run(v, 11, True, "FFFFFF"), "ctr") if pw > 26 else "", fill=color, anchor="ctr")
        cx += pw
    runs = []
    for label, v, color in parts:
        runs += [run("■ ", 11, color=color), run(f"{label} {v}   ", 11, color=TEXT)]
    s.box(x, y + h + 4, w, 18, para(runs))


def ppt_cover(deck: Deck, v: dict) -> None:
    s = deck.new(bg=NAVY)
    size, title = fit(v["title"], 832, 120, 40, 26, bold=True)
    s.box(64, 140, 832, 124, para(run(title, size, True, "FFFFFF"), size=size), anchor="b")
    s.box(64, 278, 110, 4, fill=LIGHT)
    s.box(64, 292, 832, 26, para(run(v["meta"], 16, color=SKY)))
    size, summary = fit(v["summary"], 832, 120, 18, 12)
    s.box(64, 326, 832, 124, para(run(summary, size, color="FFFFFF"), size=size))


def ppt_overview(deck: Deck, v: dict) -> None:
    s = deck.new(SECTIONS["overview"])
    tile_row(s, v["tiles"], 80, 96)
    s.box(M, 190, CW, 22, para(run("Steps", 14, True, NAVY)))
    n = len(v["steps"])
    cw = (CW - 4 * (n - 1)) / n
    for i, (label, word, color) in enumerate(v["steps"]):
        s.box(M + i * (cw + 4), 214, cw, 54, [para(run(label, 13, True, "FFFFFF"), "ctr", size=13), para(run(word, 11, color="FFFFFF"), "ctr", size=11)],
              fill=color, geom="homePlate" if i == 0 else "chevron", adj=32000, anchor="ctr", inset=(22 if i else 8, 2, 18, 2))
    y = 284
    if v["results"]:
        r = v["results"]
        total = sum(r.values())
        s.box(M, y, CW, 22, para([run("Production code tests  ", 14, True, NAVY), run(f"{r['passed']} of {total} passed", 14, True, GREEN)]))
        meter(s, M, y + 26, CW, 22, [(label, r[k], color) for k, label, color in RESULTS])
        y += 76
    if v["board"]:
        s.box(M, y, CW, 22, para(run(f"On {v['board_name'] or 'the board'}", 14, True, NAVY)))
        tile_row(s, v["board"], y + 26, 78)
    elif v["attention"]:
        s.box(M, y, CW, 22, para(run("Needs attention", 14, True, AMBER)))
        n = len(v["attention"])
        aw = (CW - 12 * (n - 1)) / n
        ah = min(96, SH - 40 - y - 28)
        for i, (num, what, why) in enumerate(v["attention"]):
            x = M + i * (aw + 12)
            s.box(x, y + 28, aw, ah, fill="FFFFFF", line=LINE)
            s.box(x, y + 28, 5, ah, fill=AMBER)
            s.box(x + 16, y + 28, aw - 24, ah, [para([run(num, 26, True, NAVY), run(f"  {what}", 13, True, TEXT)], size=13), para(run(why, 11, color=GREY), size=11)],
                  anchor="ctr")


def ppt_epicmap(deck: Deck, v: dict) -> None:
    """One page: the objective, the epics in boxes on the next layer, and each epic's user journey in points under its box."""
    epics = v["epics"]
    for start in range(0, len(epics), 6):
        page = epics[start:start + 6]
        s = deck.new(SECTIONS["epics"] + (" (continued)" if start else ""))
        size, objective = fit(v["objective"], CW - 150, 52, 15, 11)
        s.box(M, 76, CW, 62, fill=NAVY)
        s.box(M + 14, 76, 110, 62, para(run("Objective", 15, True, LIGHT), size=15), anchor="ctr")
        s.box(M + 136, 76, CW - 150, 62, para(run(objective, size, color="FFFFFF"), size=size), anchor="ctr")
        n, gap = len(page), 12
        bw = (CW - gap * (n - 1)) / n
        top, bh = 172, 58
        mids = [M + i * (bw + gap) + bw / 2 for i in range(n)]
        s.line(SW / 2, 138, SW / 2, 154, color=NAVY)
        if n > 1:
            s.line(mids[0], 154, mids[-1], 154, color=NAVY)
        room = SH - 40 - (top + bh + 8)
        fs = min(fit_list([t for _, t in e["stories"]], bw - 30, room - 30, 13, 8.5, space=4)[0] for e in page)
        need = max(sum(wrap_lines(t, bw - 30, fs) * fs * 1.2 + 4 for _, t in e["stories"]) for e in page)
        lh = min(room, need + 44)
        for i, e in enumerate(page):
            x = M + i * (bw + gap)
            s.line(mids[i], 154, mids[i], top, color=NAVY, arrow=True)
            ns, name = fit(e["name"], bw - 12, 34, 13, 9.5, bold=True)
            s.box(x, top, bw, bh, [para(run(e["id"], 10, color=SKY), "ctr", size=10), para(run(name, ns, True, "FFFFFF"), "ctr", size=ns)],
                  fill=BLUE, anchor="ctr", inset=(6, 3, 6, 3))
            s.box(x, top + bh + 8, bw, lh, fill=PALE)
            s.box(x + 8, top + bh + 12, bw - 16, 16, para(run("User journey", 10, True, GREY), size=10))
            lines = [title for _, title in e["stories"]]
            _, shown = fit_list(lines, bw - 30, lh - 30, fs, fs, space=4)
            ps = [para(run(t, fs), bullet=True, before=4, size=fs) for t in lines[:shown]]
            if shown < len(lines):
                ps[-1] = para(run(f"and {len(lines) - shown + 1} more", fs, color=GREY), bullet=True, before=4, size=fs)
            s.box(x + 8, top + bh + 30, bw - 14, lh - 30, ps or para(run("No user stories yet", fs, color=GREY), size=fs))


def epic_band(deck: Deck, v: dict, more: bool) -> Slide:
    """The top of an epic's page: the epic itself."""
    s = deck.new()
    s.box(0, 0, SW, 112, fill=NAVY)
    s.box(M, 16, CW - 200, 18, para(run(v["id"], 12, True, LIGHT), size=12))
    s.box(SW - M - 200, 16, 200, 18, para(run(v["priority"], 12, True, LIGHT), "r", size=12))
    size, name = fit(v["name"] + (" (continued)" if more else ""), CW, 34, 26, 18, bold=True)
    s.box(M, 34, CW, 36, para(run(name, size, True, "FFFFFF"), size=size), anchor="ctr")
    size, summary = fit(v["summary"], CW, 34, 14, 11)
    s.box(M, 72, CW, 36, para(run(summary, size, color=SKY), size=size))
    return s


def ppt_epic(deck: Deck, v: dict) -> None:
    """One page each: the epic on top, then its user journey, then its functional requirements."""
    journey = v["journey"]
    chunks = [journey[i:i + 5] for i in range(0, len(journey), 5)] or [[]]
    foot = [run("Why it matters: ", 11, True, NAVY), run(clip(v["value"], 110) + "   ", 11)] if v["value"] else []
    foot += [run("Tests: ", 11, True, NAVY), run(f"{plural(v['tests'], 'test')} check this epic" + (f", {v['passed']} passed." if v["passed"] is not None else "."), 11)]
    for c, page in enumerate(chunks):
        s = epic_band(deck, v, c > 0)
        s.box(M, 124, CW, 20, para(run("User journey", 14, True, NAVY)))
        n = max(1, len(page))
        gap = 6
        cw = (CW - gap * (n - 1)) / n
        for i, u in enumerate(page):
            x = M + i * (cw + gap)
            head = f"{start_no(journey, u)}. {u['title']}" + (f" ({u['state']})" if u.get("state") else "")
            hs, head = fit(head, cw - 44, 34, 12, 9, bold=True)
            s.box(x, 148, cw, 46, para(run(head, hs, True, "FFFFFF"), size=hs), fill=BLUE, geom="homePlate" if i == 0 else "chevron", adj=28000,
                  anchor="ctr", inset=(14 if i == 0 else 22, 2, 18, 2))
            ws, want = fit(u["want"], cw - 16, 44, 10.5, 8.5)
            s.box(x + 4, 198, cw - 12, 46, [para(run(u["id"], 9, True, BLUE), size=9), para(run(want, ws, color=TEXT), size=ws)])
        if not page:
            s.box(M, 148, CW, 40, para(run("No user stories yet.", 12, color=GREY)), anchor="ctr")
        reqs, seen = [], set()
        for u in page:
            for rid, text in u["functional"]:
                if rid not in seen:
                    seen.add(rid)
                    reqs.append((rid, text))
        ppt_functional(deck, s, v, reqs, 254, foot, c == len(chunks) - 1)


def start_no(journey: list, u: dict) -> int:
    return journey.index(u) + 1


def ppt_functional(deck: Deck, s: Slide, v: dict, reqs: list, y: float, foot: list, last: bool) -> None:
    """The functional requirements under the journey, in one or two columns, carried on to another page if they do not fit."""
    while True:
        s.box(M, y, CW, 20, para([run("Functional requirements", 14, True, NAVY), run(f"   {len(reqs)}" if reqs else "", 12, True, GREY)]))
        bottom = SH - 72
        area = bottom - (y + 26)
        cols = 2 if len(reqs) > 4 else 1
        colw = (CW - 24 * (cols - 1)) / cols
        lines = [f"{rid}  {text}" for rid, text in reqs]
        half = math.ceil(len(lines) / cols)
        parts = [lines[i * half:(i + 1) * half] for i in range(cols)]
        sizes = [fit_list(p, colw - 14, area, 12, 9.5, space=4) for p in parts if p]
        size = min((z for z, _ in sizes), default=12)
        done = 0
        for i, p in enumerate(parts):
            if not p:
                continue
            fs, shown = fit_list(p, colw - 14, area, size, size, space=4)
            shown = max(1, shown)
            ps = [para([run(rid + "  ", fs, True, BLUE), run(text, fs)], bullet=True, before=4, size=fs) for rid, text in reqs[done:done + shown]]
            s.box(M + i * (colw + 24), y + 26, colw, area, ps)
            done += shown
            if shown < len(p):
                break
        if not reqs:
            s.box(M, y + 26, CW, 24, para(run("None linked to these stories.", 12, color=GREY)))
        reqs = reqs[done:]
        if not reqs:
            break
        s = epic_band(deck, v, True)
        y = 124
    if last:
        ps = [para(foot, size=11)]
        if v["others"]:
            ps.append(para(run(f"This epic also has {plural(v['others'], 'quality or constraint requirement')}, shown in the Requirements section.", 10, color=GREY), before=2, size=10))
        s.box(M, SH - 70, CW - 70, 44, ps, anchor="b")


def ppt_reqs(deck: Deck, v: dict) -> None:
    p = v["priority"]
    sub = f"{v['total']} requirements: {p['must']} must, {p['should']} should" + (f", {p['could']} could." if p["could"] else ".")
    s = deck.new("Requirements at a glance", subtitle=sub)
    spec = chart([g[0] for g in v["groups"]], [(label, [g[1][k] for g in v["groups"]], color) for k, (_, label, color) in enumerate(STATUSES)],
                 dir="bar", stacked=True, legend=True, font=11, gap=50)
    s.box(M, 108, 500, 20, para(run("By kind and status", 14, True, NAVY)))
    s.chart(M, 130, 500, 300, spec)
    s.box(M, 440, 500, 60, para(run(GROUP_NOTE, 10.5, color=GREY), size=10.5))
    x, w = 572, CW - 572 + M
    s.box(x, 108, w, 392, fill=PALE, geom="roundRect", adj=3000)
    s.box(x + 14, 118, w - 28, 24, para(run(f"Needs a decision ({len(v['open'])})", 15, True, AMBER)))
    lines = [f"{i}: {t}" for i, t in v["open"]] or ["Nothing is waiting for a decision."]
    size, shown = fit_list([clip(x_, 200) for x_ in lines], w - 40, 260, 12, 9, space=5)
    ps = [para([run(i + "  ", size, True, NAVY), run(clip(t, 190), size)], bullet=True, before=5, size=size) for i, t in v["open"][:shown]] or [para(run(lines[0], 12))]
    s.box(x + 14, 146, w - 28, 270, ps)
    s.box(x + 14, 424, w - 28, 66, [para(run(f"{v['assumptions']} assumptions", 15, True, NAVY), size=15),
                                    para(run("Requirements that no source states. Each one needs a yes before the build relies on it.", 11, color=TEXT), size=11)], anchor="b")


def ppt_tests(deck: Deck, v: dict) -> None:
    s = deck.new(SECTIONS["tests"], subtitle=f"{v['total']} tests, written before the code. Every acceptance criterion has at least one.")
    s.box(M, 108, 400, 20, para(run("Tests by level", 14, True, NAVY)))
    s.chart(M, 130, 400, 360, chart([k for k, _ in v["levels"]], [("Tests", [n for _, n in v["levels"]], BLUE)], dir="bar", font=11, gap=50))
    x, w = 480, SW - M - 480
    y = 108
    if v["results"]:
        r = v["results"]
        s.box(x, y, w, 20, para(run("Production code test report", 14, True, NAVY)))
        s.box(x, y + 22, w, 38, para(run(f"{r['passed']} of {sum(r.values())} passed", 28, True, GREEN), size=28))
        meter(s, x, y + 64, w, 22, [(label, r[k], color) for k, label, color in RESULTS])
        y += 120
    s.box(x, y, w, 20, para(run("Tests by epic", 14, True, NAVY)))
    cats = [c for c, _ in v["by_epic"]]
    if v["results"]:
        series = [(label, [n[k] for _, n in v["by_epic"]], color) for k, (_, label, color) in enumerate(RESULTS)]
        if any(n[3] for _, n in v["by_epic"]):
            series.append(("No result", [n[3] for _, n in v["by_epic"]], LIGHT))
        series = [x_ for x_ in series if any(x_[1])]
        spec = chart(cats, series, stacked=True, legend=True, font=10, gap=50)
    else:
        spec = chart(cats, [("Tests", [sum(n) for _, n in v["by_epic"]], BLUE)], font=10, gap=50)
    s.chart(x, y + 22, w, SH - 40 - y - 22, spec)


def ppt_apis(deck: Deck, v: dict) -> None:
    systems = v["systems"]
    if not systems:
        deck.new(SECTIONS["apis"], subtitle="The app needs no data from other departments.")
        return
    for start in range(0, len(systems), 6):
        page = systems[start:start + 6]
        s = deck.new(SECTIONS["apis"] + (" (continued)" if start else ""),
                     subtitle=f"The app needs data from {plural(len(systems), 'system')} that other departments own. Each needs an agreed API before real data can be used.")
        cols = min(3, len(page))
        rows = math.ceil(len(page) / cols)
        cw = (CW - 16 * (cols - 1)) / cols
        avail = (SH - 40 - 112 - 14 * (rows - 1)) / rows
        need = max(116 + sum(wrap_lines(t, cw - 34, 11) * 11 * 1.2 + 2 for t in a["needs"]) + 12 for a in page)
        ch = min(avail, max(need, 180))
        for i, a in enumerate(page):
            x, y = M + (i % cols) * (cw + 16), 112 + (i // cols) * (ch + 14)
            size, name = fit(a["system"], cw - 20, 34, 14, 10, bold=True)
            s.box(x, y, cw, 52, [para(run(a["id"], 10, True, SKY), size=10), para(run(name, size, True, "FFFFFF"), size=size)], fill=NAVY, anchor="ctr", inset=(10, 4, 10, 4))
            s.box(x, y + 52, cw, ch - 52, fill=PALE)
            s.box(x + 10, y + 58, cw - 20, 34, [para([run("Department: ", 11, True, NAVY), run(a["department"], 11)], size=11),
                                                 para([run("Status: ", 11, True, NAVY), run(a["status"], 11, True, AMBER)], size=11)])
            s.box(x + 10, y + 94, cw - 20, 16, para(run("Data we need", 11, True, NAVY)))
            size, shown = fit_list(a["needs"], cw - 34, ch - 116, 11, 8.5, space=2)
            ps = [para(run(t, size), bullet=True, before=2, size=size) for t in a["needs"][:shown]]
            if shown < len(a["needs"]):
                ps.append(para(run(f"and {len(a['needs']) - shown} more", size, color=GREY), bullet=True, before=2, size=size))
            s.box(x + 10, y + 112, cw - 20, ch - 116, ps)


def sprint_color(state: str) -> str:
    return {"completed": GREEN, "closed": GREEN, "done": GREEN, "active": AMBER, "current": AMBER}.get(str(state).lower(), BLUE)


def ppt_sprints(deck: Deck, v: dict) -> None:
    sp = v["sprints"]
    total = sum(x["points"] or 0 for x in sp)
    sub = (f"{plural(len(sp), 'sprint')} of two weeks, {day(sp[0]['start'])} to {day(sp[-1]['end'])}. {total} points planned."
           + (f" Velocity: {v['velocity']} points a sprint." if v["velocity"] is not None else "")) if sp else "No sprints yet."
    for start in range(0, max(1, len(sp)), 8):
        page = sp[start:start + 8]
        s = deck.new(SECTIONS["sprints"] + (" (continued)" if start else ""), subtitle=sub)
        if not page:
            continue
        n = len(page)
        cw = (CW - 4 * (n - 1)) / n
        for i, x_ in enumerate(page):
            x = M + i * (cw + 4)
            s.box(x, 110, cw, 50, [para(run(f"Sprint {x_['n']}", 13, True, "FFFFFF"), "ctr", size=13), para(run(f"{day(x_['start'])} – {day(x_['end'])}", 10, color="FFFFFF"), "ctr", size=10)],
                  fill=sprint_color(x_["state"]), geom="homePlate" if i == 0 else "chevron", adj=30000, anchor="ctr", inset=(18 if i else 6, 2, 14, 2))
            size, goal = fit(x_["goal"], cw - 14, 104, 11.5, 8.5)
            s.box(x + 4, 166, cw - 8, 108, para(run(goal, size), size=size))
        series = [("Planned points", [x_["points"] for x_ in page], BLUE)]
        if any(x_["done"] is not None for x_ in page):
            series.append(("Done", [x_["done"] if x_["done"] is not None else 0 for x_ in page], GREEN))
        s.box(M, 280, CW, 20, para(run("Points per sprint", 14, True, NAVY)))
        s.chart(M, 302, CW, SH - 36 - 302, chart([f"Sprint {x_['n']}" for x_ in page], series, font=11, gap=80))


def ppt_sprintwork(deck: Deck, v: dict) -> None:
    sp = [x for x in v["sprints"] if x["cards"]]
    for start in range(0, len(sp), 4):
        page = sp[start:start + 4]
        s = deck.new("Sprints: the work in each sprint")
        cw = (CW - 12 * 3) / 4
        for i, x_ in enumerate(page):
            x = M + i * (cw + 12)
            s.box(x, 84, cw, 44, [para(run(f"Sprint {x_['n']}", 14, True, "FFFFFF"), size=14), para(run(f"{day(x_['start'])} – {day(x_['end'])}", 10, color="FFFFFF"), size=10)],
                  fill=BLUE, anchor="ctr", inset=(10, 2, 10, 2))
            cards = x_["cards"]
            avail = SH - 40 - 136
            k = min(len(cards), max(1, int((avail + 6) // 46)))
            ch = min(72, (avail - 6 * (k - 1)) / k)
            for j, (cid, title, pts, state) in enumerate(cards[:k]):
                y = 136 + j * (ch + 6)
                last = j == k - 1 and k < len(cards)
                if last:
                    s.box(x, y, cw, ch, para(run(f"and {len(cards) - k + 1} more", 11, color=GREY)), line=LINE, anchor="ctr", inset=(8, 4, 8, 4))
                    break
                size, t = fit(title, cw - 16, ch - 20, 11.5, 8.5)
                s.box(x, y, cw, ch, [para([run(cid, 10, True, BLUE), run(f"   {plural(pts, 'point')}" + (f" · {state}" if state else ""), 10, color=GREY)], size=10),
                                     para(run(t, size), before=1, size=size)], fill=PALE, anchor="ctr", inset=(8, 4, 8, 4))


def ppt_trace(deck: Deck, v: dict) -> None:
    s = deck.new(SECTIONS["trace"], subtitle=f"How the {v['total']} requirements connect to user stories, tests and the board.")
    s.box(M, 108, 520, 20, para(run(f"Requirements, out of {v['total']}", 14, True, NAVY)))
    s.chart(M, 130, 520, 300, chart([b[0] for b in v["bars"]], [("Requirements", [b[1] for b in v["bars"]], BLUE)], dir="bar", font=12, vmax=v["total"], gap=45))
    x, w = 592, SW - M - 592
    s.box(x, 108, w, 392, fill=PALE, geom="roundRect", adj=3000)
    if v["linked"]:
        head = [para(run(f"On {v['board_name'] or 'the board'}", 15, True, NAVY), size=15), para(run(v["bars"][-1][0] + f": {v['bars'][-1][1]} of {v['total']}", 13), before=4, size=13)]
    else:
        head = [para(run("Not on a board yet", 15, True, AMBER), size=15),
                para(run("Send the project to Azure DevOps, GitLab or Jira from the Board page to see which requirements are done.", 12), before=4, size=12)]
    s.box(x + 14, 118, w - 28, 96, head)
    s.box(x + 14, 222, w - 28, 22, para(run(f"Not linked to a story or a test ({len(v['loose'])})", 13, True, NAVY)))
    lines = [f"{i}: {t}" for i, t in v["loose"]] or ["Every requirement has a story or a test."]
    size, shown = fit_list([clip(l_, 130) for l_ in lines], w - 44, 228, 11, 9, space=3)
    ps = [para([run(i + "  ", size, True, NAVY), run(clip(t, 120), size)], bullet=True, before=3, size=size) for i, t in v["loose"][:shown]] or [para(run(lines[0], 11))]
    if v["loose"] and shown < len(v["loose"]):
        ps.append(para(run(f"and {len(v['loose']) - shown} more", size, color=GREY), bullet=True, before=3, size=size))
    s.box(x + 14, 248, w - 28, 244, ps)


def ppt_questions(deck: Deck, v: dict) -> None:
    qs = v["questions"]
    note = f" There are {plural(v['assumptions'], 'assumption')}" + (", listed in the appendix." if v["detail"] else "; the full detail lists them.") if v["assumptions"] else ""
    sub = (f"{plural(len(qs), 'question')} need a decision. Each has a proposed answer." if qs else "No open questions.") + note
    for start in range(0, max(1, len(qs)), 4):
        page = qs[start:start + 4]
        s = deck.new("Open questions" + (" (continued)" if start else ""), subtitle=sub)
        cw, ch = (CW - 16) / 2, 188
        for i, q in enumerate(page):
            x, y = M + (i % 2) * (cw + 16), 112 + (i // 2) * (ch + 14)
            s.box(x, y, cw, ch, fill="FFFFFF", line=LINE)
            s.box(x, y, 5, ch, fill=AMBER)
            s.box(x + 16, y + 8, cw - 28, 20, para([run(q["id"], 13, True, NAVY), run("   Decision needed", 10.5, True, AMBER)]))
            body_h = ch - 34 - (20 if q["affects"] else 6)
            prop = f"Proposed: {q['proposed']}" if q["proposed"] else ""
            size = 12.0
            while size > 9 and (wrap_lines(q["text"], cw - 32, size) + wrap_lines(prop, cw - 32, size, True)) * size * 1.2 + 4 > body_h:
                size -= 0.5
            prop_h = wrap_lines(prop, cw - 32, size, True) * size * 1.2 if prop else 0
            _, text = fit(q["text"], cw - 32, body_h - prop_h - 4, size, size)
            ps = [para(run(text, size), size=size)]
            if prop:
                ps.append(para([run("Proposed: ", size, True, BLUE), run(q["proposed"], size)], before=4, size=size))
            s.box(x + 16, y + 30, cw - 28, body_h, ps)
            if q["affects"]:
                s.box(x + 16, y + ch - 22, cw - 28, 16, para(run("Affects: " + ", ".join(q["affects"]), 9.5, color=GREY)))


def ppt_divider(deck: Deck, text: str) -> None:
    s = deck.new(bg=NAVY)
    s.box(64, 200, 832, 80, para(run(text, 36, True, "FFFFFF"), size=36), anchor="ctr")


def table_widths(head: list, rows: list[list], total: float, size: float = 11) -> list[float]:
    """Wider columns for longer text, and none narrower than its longest word."""
    avg, least = [], []
    for k in range(len(head)):
        vals = [cell_text(r[k]) for r in rows] or [""]
        avg.append(min(max(sum(map(len, vals)) / len(vals), 6), 70))
        word = max((len(w) for v in vals + [str(head[k])] for w in v.split()), default=4)
        least.append(min(word, 18) * size * 0.56 + 14)
    spare = max(0.0, total - sum(least))
    return [lo + spare * a / sum(avg) for lo, a in zip(least, avg)]


def table_pages(head: list, rows: list[list], widths: list[float], first: float, rest: float, size: float) -> list[list[tuple[list, float]]]:
    """Rows split into slides by their height, with the header on every slide."""
    def rh(row, bold=False):
        return max(wrap_lines(cell_text(v), w - 12, size, bold) for v, w in zip(row, widths)) * size * 1.2 + 8
    head_h = rh(head, True)
    pages, cur, used, cap = [], [], head_h, first
    for r in rows:
        h = rh(r)
        if cur and used + h > cap:
            pages.append(cur)
            cur, used, cap = [], head_h, rest
        cur.append((r, h))
        used += h
    pages.append(cur)
    return pages


def ppt_flow(deck: Deck, title: str, items: list[tuple]) -> None:
    """Headings, text and tables, carried on onto more slides when they do not fit."""
    top, bottom = 84, SH - 36
    s, y = deck.new(title), top
    for it in items:
        if it[0] == "lines":
            for how, text in it[1]:
                bullet, sub = how == "bullet", how == "sub"
                size = 16 if sub else 14
                w = CW - (16 if bullet else 0)
                h = wrap_lines(text, w, size, sub) * size * 1.2 + (10 if sub else 5)
                if y + h + (40 if sub else 0) > bottom and y > top:  # a heading keeps its first line with it
                    s, y = deck.new(title + " (continued)"), top
                s.box(M, y, CW, h, para(run(text, size, sub, NAVY if sub else TEXT), bullet=bullet, before=6 if sub else 0, size=size), anchor="b" if sub else "t")
                y += h
        else:
            head, rows = it[1], it[2]
            size = 11
            widths = table_widths(head, rows, CW)
            pages = table_pages(head, rows, widths, bottom - y, bottom - top, size)
            for i, page in enumerate(pages):
                if i:
                    s, y = deck.new(title + " (continued)"), top
                head_h = max(wrap_lines(h_, w - 12, size, True) for h_, w in zip(head, widths)) * size * 1.2 + 8
                s.table(M, y, widths, head, page, head_h, size)
                y += head_h + sum(h for _, h in page) + 8


THEME = (f'{XML}<a:theme {A} name="Software Factory"><a:themeElements><a:clrScheme name="Software Factory">'
         f'<a:dk1><a:srgbClr val="{TEXT}"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="{NAVY}"/></a:dk2><a:lt2><a:srgbClr val="{PALE}"/></a:lt2>'
         f'<a:accent1><a:srgbClr val="{BLUE}"/></a:accent1><a:accent2><a:srgbClr val="{LIGHT}"/></a:accent2><a:accent3><a:srgbClr val="{GREEN}"/></a:accent3>'
         f'<a:accent4><a:srgbClr val="{AMBER}"/></a:accent4><a:accent5><a:srgbClr val="5B9BD5"/></a:accent5><a:accent6><a:srgbClr val="7F7F7F"/></a:accent6>'
         f'<a:hlink><a:srgbClr val="{BLUE}"/></a:hlink><a:folHlink><a:srgbClr val="7030A0"/></a:folHlink></a:clrScheme>'
         '<a:fontScheme name="Software Factory"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
         '<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
         '<a:fmtScheme name="Software Factory"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
         '<a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
         '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
         '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>'
         '</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')
EMPTY_TREE = ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
              '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld>')
MASTER = (f'{XML}<p:sldMaster {A} {R} {P}>'
          + EMPTY_TREE.replace("<p:cSld>", '<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>')
          + '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
          '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3200"/></a:lvl1pPr></p:titleStyle>'
          '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle><p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>')
LAYOUT = f'{XML}<p:sldLayout {A} {R} {P} type="blank" preserve="1"><p:cSld name="Blank">{EMPTY_TREE[len("<p:cSld>"):]}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'

PPT = {"cover": ppt_cover, "overview": ppt_overview, "epicmap": ppt_epicmap, "epic": ppt_epic, "reqs": ppt_reqs, "tests": ppt_tests,
       "apis": ppt_apis, "sprints": ppt_sprints, "sprintwork": ppt_sprintwork, "trace": ppt_trace, "questions": ppt_questions, "divider": ppt_divider}


def deck_from(content: list[tuple]) -> Deck:
    deck = Deck()
    head, sub, flow = "", "", []

    def flush():
        if flow:
            ppt_flow(deck, f"{head}: {sub}" if sub and head else (sub or head), list(flow))
            flow.clear()

    for b in content:
        if b[0] in PPT:
            flush()
            if b[0] == "divider":
                head, sub = b[1].split(":")[0], ""
            PPT[b[0]](deck, b[1])
        elif b[0] == "h1":
            flush()
            head, sub = b[1], ""
        elif b[0] in ("h2", "h3"):
            flush()
            sub = b[1]
        elif b[0] in ("p", "bullets", "sub"):
            flow.append(("lines", [("bullet", x) for x in b[1]] if b[0] == "bullets" else [(b[0], b[1])]))
        elif b[0] == "table":
            flow.append(("table", b[1], b[2]))
    flush()
    return deck


def pptx(content: list[tuple]) -> bytes:
    deck = deck_from(content)
    n = len(deck.slides)
    overrides = [f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, n + 1)]
    files: dict = {
        "_rels/.rels": _rels([("rId1", "officeDocument", "ppt/presentation.xml")]),
        "ppt/presentation.xml": (f'{XML}<p:presentation {A} {R} {P} saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'
                                 + "".join(f'<p:sldId id="{255 + i}" r:id="rId{i + 2}"/>' for i in range(1, n + 1))
                                 + f'</p:sldIdLst><p:sldSz cx="{E(SW)}" cy="{E(SH)}"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle/></p:presentation>'),
        "ppt/_rels/presentation.xml.rels": _rels([("rId1", "slideMaster", "slideMasters/slideMaster1.xml"), ("rId2", "theme", "theme/theme1.xml"),
                                                  *[(f"rId{i + 2}", "slide", f"slides/slide{i}.xml") for i in range(1, n + 1)]]),
        "ppt/slideMasters/slideMaster1.xml": MASTER,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": LAYOUT,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": _rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]),
        "ppt/theme/theme1.xml": THEME,
    }
    for i, s in enumerate(deck.slides, 1):
        files[f"ppt/slides/slide{i}.xml"] = s.xml(i if i > 1 else None)
        files[f"ppt/slides/_rels/slide{i}.xml.rels"] = _rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")]
                                                            + [(rid, "chart", f"../charts/chart{k}.xml") for rid, k in s.charts])
    _add_charts(files, overrides, "ppt", deck.charts)
    files["[Content_Types].xml"] = (f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                                    '<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>'
                                    '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                                    '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
                                    '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
                                    '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
                                    + "".join(overrides) + "</Types>")
    return _zip(files)


# --------------------------------------------------------------------------- Word

TW = 9638  # text width in twips (A4 less margins)
W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" ' + A + " " + R)


def wr(text, size=None, bold=False, color=None, italic=False) -> str:
    rpr = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{int(size * 2)}"/>' if size else "")
    return f'<w:r>{f"<w:rPr>{rpr}</w:rPr>" if rpr else ""}<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>'


def wp(runs, style=None, align=None, before=None, after=None, keep=False) -> str:
    runs = runs if isinstance(runs, list) else [runs]
    ppr = ((f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep else "")
           + (f'<w:spacing w:before="{before if before is not None else 0}" w:after="{after if after is not None else 0}"/>' if before is not None or after is not None else "")
           + (f'<w:jc w:val="{align}"/>' if align else ""))
    return f'<w:p>{f"<w:pPr>{ppr}</w:pPr>" if ppr else ""}{"".join(runs)}</w:p>'


def wtc(paras, width: int, fill=None, edge="FFFFFF", edge_w=12, valign="top", left=None) -> str:
    paras = paras if isinstance(paras, list) else [paras]
    side = lambda e, c, w: f'<w:{e} w:val="single" w:sz="{w}" w:space="0" w:color="{c}"/>'
    borders = (side("top", edge, edge_w) + side("left", left[0] if left else edge, left[1] if left else edge_w)
               + side("bottom", edge, edge_w) + side("right", edge, edge_w))  # Word needs this order
    shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
    return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:tcBorders>{borders}</w:tcBorders>{shd}'
            f'<w:tcMar><w:top w:w="80" w:type="dxa"/><w:left w:w="120" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar>'
            f'<w:vAlign w:val="{valign}"/></w:tcPr>{"".join(paras) or "<w:p/>"}</w:tc>')


def wtbl(rows: list[list[str]], widths: list[int], header=False) -> str:
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    trs = "".join(f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if header and i == 0 else ""}</w:trPr>{"".join(r)}</w:tr>' for i, r in enumerate(rows))
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
            '<w:tblCellMar><w:left w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr>'
            f'<w:tblGrid>{grid}</w:tblGrid>{trs}</w:tbl>') + wp("", after=60)


class Doc:
    def __init__(self):
        self.body: list[str] = []
        self.charts: list[dict] = []

    def add(self, *xml: str) -> None:
        self.body += list(xml)

    def chart(self, spec: dict, width_in=6.6, height_in=2.6) -> None:
        self.charts.append(spec)
        k = len(self.charts)
        self.add(f'<w:p><w:pPr><w:spacing w:before="60" w:after="60"/><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
                 f'<wp:extent cx="{int(width_in * 914400)}" cy="{int(height_in * 914400)}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="{k}" name="Chart {k}"/>'
                 f'<wp:cNvGraphicFramePr/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart {C_NS} r:id="rIdC{k}"/></a:graphicData></a:graphic>'
                 '</wp:inline></w:drawing></w:r></w:p>')


def label(text) -> str:
    return wp(wr(text, 12, True, NAVY), before=160, after=60, keep=True)


def w_tiles(doc: Doc, tiles: list[tuple]) -> None:
    n = max(1, len(tiles))
    w = TW // n
    doc.add(wtbl([[wtc([wp(wr(val, 24, True, NAVY), align="center"), wp(wr(lab, 10, True, TEXT), align="center")] + ([wp(wr(note, 9, color=GREY), align="center")] if note else []),
                       w, PALE, edge_w=24, valign="center") for val, lab, note in tiles]], [w] * n))


def w_meter(doc: Doc, parts: list[tuple[str, int, str]]) -> None:
    parts = [p for p in parts if p[1]]
    total = sum(v for _, v, _ in parts) or 1
    widths = [max(500, int(TW * v / total)) for _, v, _ in parts]
    widths[0] += TW - sum(widths)
    doc.add(wtbl([[wtc(wp(wr(f"{lab} {v}" if w >= 1500 else v, 9, True, "FFFFFF"), align="center"), w, color, edge=color, edge_w=4, valign="center") for (lab, v, color), w in zip(parts, widths)]], widths))
    doc.add(wp([r for lab, v, color in parts for r in (wr("■ ", 9, color=color), wr(f"{lab} {v}    ", 9))], after=80))


def w_cover(doc: Doc, v: dict) -> None:
    doc.add(wp(wr(v["title"]), "Title"), wp(wr(v["meta"], 12, color=GREY)), wp(wr(v["summary"], 12)))


def w_overview(doc: Doc, v: dict) -> None:
    w_tiles(doc, v["tiles"])
    doc.add(label("Steps"))
    n = len(v["steps"])
    w = TW // n
    doc.add(wtbl([[wtc([wp(wr(lab, 10, True, "FFFFFF"), align="center"), wp(wr(word, 9, color="FFFFFF"), align="center")], w, color, edge_w=24, valign="center")
                   for lab, word, color in v["steps"]]], [w] * n))
    if v["results"]:
        r = v["results"]
        doc.add(wp([wr("Production code tests  ", 12, True, NAVY), wr(f"{r['passed']} of {sum(r.values())} passed", 12, True, GREEN)], before=160, after=60, keep=True))
        w_meter(doc, [(lab, r[k], color) for k, lab, color in RESULTS])
    if v["board"]:
        doc.add(label(f"On {v['board_name'] or 'the board'}"))
        w_tiles(doc, v["board"])
    if v["attention"]:
        doc.add(wp(wr("Needs attention", 12, True, AMBER), before=160, after=60, keep=True))
        n = len(v["attention"])
        w = TW // n
        doc.add(wtbl([[wtc([wp([wr(num, 18, True, NAVY), wr(f"  {what}", 10, True)]), wp(wr(why, 9, color=GREY))], w, PALE, left=(AMBER, 36)) for num, what, why in v["attention"]]], [w] * n))


def w_epicmap(doc: Doc, v: dict) -> None:
    doc.add(wtbl([[wtc([wp(wr("Objective", 11, True, LIGHT)), wp(wr(v["objective"], 11, color="FFFFFF"))], TW, NAVY)]], [TW]))
    doc.add(wp(wr("▼", 12, True, NAVY), align="center", before=0, after=0))
    for start in range(0, len(v["epics"]), 6):
        page = v["epics"][start:start + 6]
        w = TW // len(page)
        heads = [wtc([wp(wr(e["id"], 8, color=SKY), align="center"), wp(wr(e["name"], 10, True, "FFFFFF"), align="center")], w, BLUE, edge_w=24, valign="center") for e in page]
        lists = [wtc([wp(wr("User journey", 8, True, GREY))] + [wp(wr(t, 9), "ListBullet") for _, t in e["stories"]], w, PALE, edge_w=24) for e in page]
        doc.add(wtbl([heads, lists], [w] * len(page)))


def w_epic(doc: Doc, v: dict) -> None:
    head = wp([wr(f"{v['id']}: {v['name']}"), wr(f"   {v['priority']}", 11, True, BLUE)], "Heading2")
    doc.add(head.replace('<w:pStyle w:val="Heading2"/>', '<w:pStyle w:val="Heading2"/><w:pageBreakBefore/>', 1))  # one page each
    doc.add(wtbl([[wtc([wp(wr("Epic", 9, True, LIGHT)), wp(wr(v["summary"], 11, color="FFFFFF"))], TW, NAVY)]], [TW]))
    doc.add(label("User journey"))
    journey = v["journey"]
    for start in range(0, len(journey), 4):
        page = journey[start:start + 4]
        arrow = 360
        w = (TW - arrow * (len(page) - 1)) // len(page)
        cells, widths = [], []
        for i, u in enumerate(page):
            if i:
                cells.append(wtc(wp(wr("→", 14, True, BLUE), align="center"), arrow, valign="center"))
                widths.append(arrow)
            cells.append(wtc([wp(wr(f"{start + i + 1}. {u['title']}" + (f" ({u['state']})" if u.get("state") else ""), 10, True, "FFFFFF")),
                              wp(wr(u["id"], 8, color=SKY))], w, BLUE, valign="center"))
            widths.append(w)
        wants = [wtc(wp(wr(u["want"], 9, color=TEXT)), w, edge_w=24) if c % 2 == 0 else wtc(wp(""), arrow)
                 for c, u in ((c, page[c // 2]) for c in range(len(cells)))]
        doc.add(wtbl([cells, wants], widths))
    if not journey:
        doc.add(wp(wr("No user stories yet.", 10, color=GREY)))
    reqs, seen = [], set()
    for u in journey:
        for rid, text in u["functional"]:
            if rid not in seen:
                seen.add(rid)
                reqs.append((rid, text))
    doc.add(label(f"Functional requirements ({len(reqs)})"))
    if reqs:
        doc.add(wtbl([[wtc(wp(wr(rid, 9, True, BLUE)), 1100, edge=LINE, edge_w=4), wtc(wp(wr(text, 9.5)), TW - 1100, edge=LINE, edge_w=4)] for rid, text in reqs], [1100, TW - 1100]))
    else:
        doc.add(wp(wr("None linked to these stories.", 10, color=GREY)))
    if v["others"]:
        doc.add(wp(wr(f"Also {plural(v['others'], 'quality or constraint requirement')}, in the Requirements section.", 9, color=GREY), before=60))
    if v["value"]:
        doc.add(wp([wr("Why it matters: ", 10, True, NAVY), wr(v["value"], 10)], before=120))
    doc.add(wp([wr("Tests: ", 10, True, NAVY), wr(f"{plural(v['tests'], 'test')} check this epic" + (f", {v['passed']} passed." if v["passed"] is not None else "."), 10)]))


def w_reqs(doc: Doc, v: dict) -> None:
    p = v["priority"]
    doc.add(wp(wr(f"{v['total']} requirements: {p['must']} must, {p['should']} should" + (f", {p['could']} could." if p["could"] else "."), 11)))
    doc.add(label("By kind and status"))
    doc.chart(chart([g[0] for g in v["groups"]], [(lab, [g[1][k] for g in v["groups"]], color) for k, (_, lab, color) in enumerate(STATUSES)], dir="bar", stacked=True, legend=True, font=9, gap=50), 6.4, 2.2)
    doc.add(wp(wr(GROUP_NOTE, 9, color=GREY)))
    items = [wp([wr(i + "  ", 9.5, True, NAVY), wr(t, 9.5)], "ListBullet") for i, t in v["open"]] or [wp(wr("Nothing is waiting for a decision.", 9.5))]
    doc.add(wtbl([[wtc([wp(wr(f"Needs a decision ({len(v['open'])})", 11, True, AMBER), after=60)] + items
                       + [wp([wr(f"{v['assumptions']} assumptions. ", 10, True, NAVY), wr("Requirements that no source states. Each one needs a yes before the build relies on it.", 9.5)], before=100)],
                       TW, PALE, edge_w=4)]], [TW]))


def w_tests(doc: Doc, v: dict) -> None:
    doc.add(wp(wr(f"{v['total']} tests, written before the code. Every acceptance criterion has at least one.", 11)))
    if v["results"]:
        r = v["results"]
        doc.add(wp([wr("Production code test report  ", 12, True, NAVY), wr(f"{r['passed']} of {sum(r.values())} passed", 12, True, GREEN)], before=120, after=60, keep=True))
        w_meter(doc, [(lab, r[k], color) for k, lab, color in RESULTS])
    doc.add(label("Tests by level"))
    doc.chart(chart([k for k, _ in v["levels"]], [("Tests", [n for _, n in v["levels"]], BLUE)], dir="bar", font=9, gap=50), 6.0, 2.0)
    doc.add(label("Tests by epic"))
    cats = [c for c, _ in v["by_epic"]]
    if v["results"]:
        series = [(lab, [n[k] for _, n in v["by_epic"]], color) for k, (_, lab, color) in enumerate(RESULTS)] + [("No result", [n[3] for _, n in v["by_epic"]], LIGHT)]
        spec = chart(cats, [x for x in series if any(x[1])], stacked=True, legend=True, font=9, gap=50)
    else:
        spec = chart(cats, [("Tests", [sum(n) for _, n in v["by_epic"]], BLUE)], font=9, gap=50)
    doc.chart(spec, 6.0, 2.2)


def w_apis(doc: Doc, v: dict) -> None:
    if not v["systems"]:
        doc.add(wp(wr("The app needs no data from other departments.")))
        return
    doc.add(wp(wr(f"The app needs data from {plural(len(v['systems']), 'system')} that other departments own. Each needs an agreed API before real data can be used.", 11)))
    for a in v["systems"]:
        doc.add(wtbl([[wtc([wp(wr(a["id"], 9, True, SKY)), wp(wr(a["system"], 12, True, "FFFFFF"))], TW, NAVY)],
                      [wtc([wp([wr("Department: ", 10, True, NAVY), wr(a["department"], 10), wr("     Status: ", 10, True, NAVY), wr(a["status"], 10, True, AMBER)], after=60),
                            wp(wr("Data we need", 10, True, NAVY))] + [wp(wr(t, 9.5), "ListBullet") for t in a["needs"]], TW, PALE)]], [TW]))


def w_sprints(doc: Doc, v: dict) -> None:
    sp = v["sprints"]
    if not sp:
        doc.add(wp(wr("No sprints yet.")))
        return
    total = sum(x["points"] or 0 for x in sp)
    doc.add(wp(wr(f"{plural(len(sp), 'sprint')} of two weeks, {day(sp[0]['start'])} to {day(sp[-1]['end'])}. {total} points planned."
                  + (f" Velocity: {v['velocity']} points a sprint." if v["velocity"] is not None else ""), 11)))
    for start in range(0, len(sp), 6):
        page = sp[start:start + 6]
        w = TW // len(page)
        doc.add(wtbl([[wtc([wp(wr(f"Sprint {x['n']}", 10.5, True, "FFFFFF"), align="center"), wp(wr(f"{day(x['start'])} – {day(x['end'])}", 8.5, color="FFFFFF"), align="center")],
                           w, sprint_color(x["state"]), edge_w=16, valign="center") for x in page],
                      [wtc(wp(wr(x["goal"], 8.5)), w, PALE, edge_w=16) for x in page]], [w] * len(page)))
    doc.add(label("Points per sprint"))
    series = [("Planned points", [x["points"] for x in sp], BLUE)]
    if any(x["done"] is not None for x in sp):
        series.append(("Done", [x["done"] if x["done"] is not None else 0 for x in sp], GREEN))
    doc.chart(chart([f"Sprint {x['n']}" for x in sp], series, font=9, gap=80), 6.4, 2.2)


def w_sprintwork(doc: Doc, v: dict) -> None:
    doc.add(wp(wr("The work in each sprint"), "Heading2"))
    sp = [x for x in v["sprints"] if x["cards"]]
    for start in range(0, len(sp), 4):
        page = sp[start:start + 4]
        w = TW // len(page)
        doc.add(wtbl([[wtc(wp(wr(f"Sprint {x['n']}", 10.5, True, "FFFFFF")), w, BLUE, edge_w=16) for x in page],
                      [wtc([p for cid, t, pts, st in x["cards"] for p in (wp(wr(f"{cid} · {plural(pts, 'point')}" + (f" · {st}" if st else ""), 8.5, True, BLUE), before=60), wp(wr(t, 9)))],
                           w, PALE, edge_w=16) for x in page]], [w] * len(page)))


def w_trace(doc: Doc, v: dict) -> None:
    doc.add(wp(wr(f"How the {v['total']} requirements connect to user stories, tests and the board.", 11)))
    doc.chart(chart([b[0] for b in v["bars"]], [("Requirements", [b[1] for b in v["bars"]], BLUE)], dir="bar", font=9, vmax=v["total"], gap=45), 6.0, 1.9)
    if v["linked"]:
        doc.add(wp([wr(f"On {v['board_name'] or 'the board'}: ", 11, True, NAVY), wr(f"{v['bars'][-1][1]} of {v['total']} requirements are done.", 11)]))
    else:
        doc.add(wp([wr("Not on a board yet. ", 11, True, AMBER), wr("Send the project to Azure DevOps, GitLab or Jira from the Board page to see which requirements are done.", 11)]))
    doc.add(label(f"Not linked to a story or a test ({len(v['loose'])})"))
    doc.add(*([wp([wr(i + "  ", 9.5, True, NAVY), wr(t, 9.5)], "ListBullet") for i, t in v["loose"]] or [wp(wr("Every requirement has a story or a test.", 10))]))


def w_questions(doc: Doc, v: dict) -> None:
    qs = v["questions"]
    note = f" There are {plural(v['assumptions'], 'assumption')}" + (", listed in the appendix." if v["detail"] else "; the full detail lists them.") if v["assumptions"] else ""
    doc.add(wp(wr((f"{plural(len(qs), 'question')} need a decision. Each has a proposed answer." if qs else "No open questions.") + note, 11)))
    for q in qs:
        ps = [wp([wr(q["id"], 11, True, NAVY), wr("   Decision needed", 9, True, AMBER)]), wp(wr(q["text"], 10))]
        if q["proposed"]:
            ps.append(wp([wr("Proposed: ", 10, True, BLUE), wr(q["proposed"], 10)], before=60))
        if q["affects"]:
            ps.append(wp(wr("Affects: " + ", ".join(q["affects"]), 8.5, color=GREY), before=60))
        doc.add(wtbl([[wtc(ps, TW, PALE, left=(AMBER, 36))]], [TW]))


def w_divider(doc: Doc, text: str) -> None:
    doc.add(wp(wr(text), "Heading1"))


WORD = {"cover": w_cover, "overview": w_overview, "epicmap": w_epicmap, "epic": w_epic, "reqs": w_reqs, "tests": w_tests, "apis": w_apis,
        "sprints": w_sprints, "sprintwork": w_sprintwork, "trace": w_trace, "questions": w_questions, "divider": w_divider}


def docx(content: list[tuple]) -> bytes:
    doc = Doc()
    for b in content:
        if b[0] in WORD:
            WORD[b[0]](doc, b[1])
        elif b[0] == "title":
            doc.add(wp(wr(b[1]), "Title"))
        elif b[0] in ("h1", "h2", "h3", "sub"):
            doc.add(wp(wr(b[1]), "Heading3" if b[0] == "sub" else f"Heading{b[0][1]}"))
        elif b[0] == "p":
            doc.add(wp(wr(b[1])))
        elif b[0] == "bullets":
            doc.add(*[wp(wr(x), "ListBullet") for x in b[1]])
        elif b[0] == "table":
            head, rows = b[1], b[2]
            widths = [int(w * 20) for w in table_widths(head, rows, TW / 20, 9)]
            cell = lambda v, w, bold=False: wtc(wp(wr(cell_text(v), 9, bold, "FFFFFF" if bold else None)), w, NAVY if bold else None, edge="A6A6A6", edge_w=4)
            doc.add(wtbl([[cell(h, w, True) for h, w in zip(head, widths)]] + [[cell(v, w) for v, w in zip(r, widths)] for r in rows], widths, header=True))
    body = (f'{XML}<w:document {W_NS}><w:body>{"".join(doc.body)}'
            '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
    font = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'

    def style(sid, name, size, bold=False, color=None, space=120, pre="", post="", after=80):
        return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/><w:qFormat/>'
                f'<w:pPr>{pre}<w:spacing w:before="{space}" w:after="{after}"/>{post}</w:pPr><w:rPr>{"<w:b/>" if bold else ""}{f"<w:color w:val={chr(34)}{color}{chr(34)}/>" if color else ""}<w:sz w:val="{size}"/></w:rPr></w:style>')

    styles = (f'{XML}<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              f'<w:docDefaults><w:rPrDefault><w:rPr>{font}<w:color w:val="{TEXT}"/><w:sz w:val="21"/><w:lang w:val="en-SG"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
              + style("Title", "Title", 48, True, NAVY, 0) + style("Heading1", "heading 1", 32, True, NAVY, 0, '<w:keepNext/><w:pageBreakBefore/>', '<w:outlineLvl w:val="0"/>')
              + style("Heading2", "heading 2", 26, True, BLUE, 280, '<w:keepNext/>', '<w:outlineLvl w:val="1"/>') + style("Heading3", "heading 3", 22, True, None, 200, '<w:keepNext/>', '<w:outlineLvl w:val="2"/>')
              + style("ListBullet", "List Bullet", 21, space=20, after=20, pre='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>', post='<w:ind w:left="300" w:hanging="300"/>')
              + '</w:styles>')
    numbering = (f'{XML}<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                 f'<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
                 f'<w:pPr><w:ind w:left="300" w:hanging="300"/></w:pPr><w:rPr><w:color w:val="{BLUE}"/></w:rPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
    overrides: list[str] = []
    files: dict = {
        "_rels/.rels": _rels([("rId1", "officeDocument", "word/document.xml")]),
        "word/_rels/document.xml.rels": _rels([("rId1", "styles", "styles.xml"), ("rId2", "numbering", "numbering.xml")]
                                              + [(f"rIdC{k}", "chart", f"charts/chart{k}.xml") for k in range(1, len(doc.charts) + 1)]),
        "word/document.xml": body, "word/styles.xml": styles, "word/numbering.xml": numbering,
    }
    _add_charts(files, overrides, "word", doc.charts)
    files["[Content_Types].xml"] = (f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                                    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                                    '<Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>'
                                    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                                    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                                    '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
                                    + "".join(overrides) + "</Types>")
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
