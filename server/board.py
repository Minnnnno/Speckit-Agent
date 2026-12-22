"""Sprint planning and tracking: the calendar, the board, burndown, velocity and the sprint documents.

The sprint agent proposes which work goes in which sprint. Everything that can be calculated is calculated here,
from what people did on the board, never by Claude.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from requirements import kind

STATUSES = ["To do", "In progress", "In review", "Done"]
POINTS = {"S": 2, "M": 3, "L": 5}


def clean_project(p: dict) -> dict:
    """The project length, sprint length and start date the person chose."""
    today = date.today()
    monday = today + timedelta(days=(7 - today.weekday()) % 7)
    try:
        weeks, sprint = int(p.get("duration_weeks", 12)), int(p.get("sprint_weeks", 2))
        start = date.fromisoformat(p.get("start_date") or monday.isoformat())
    except (TypeError, ValueError):
        raise ValueError("Enter the project length and sprint length as whole weeks, and a valid start date.") from None
    if not 1 <= weeks <= 104:
        raise ValueError("The project length must be between 1 and 104 weeks.")
    if not 1 <= sprint <= 6 or sprint > weeks:
        raise ValueError("A sprint must be between 1 and 6 weeks, and no longer than the project.")
    velocity = p.get("velocity")
    if velocity in ("", None):
        velocity = None
    else:
        try:
            velocity = int(velocity)
        except (TypeError, ValueError):
            raise ValueError("Enter the team's velocity as a whole number of points, or leave it empty.") from None
        if not 1 <= velocity <= 500:
            raise ValueError("The team's velocity must be between 1 and 500 points a sprint.")
    return {"duration_weeks": weeks, "sprint_weeks": sprint, "start_date": start.isoformat(), "velocity": velocity}


def calendar(project: dict) -> list[dict]:
    start = date.fromisoformat(project["start_date"])
    end = start + timedelta(weeks=project["duration_weeks"])
    out = []
    for i in range(math.ceil(project["duration_weeks"] / project["sprint_weeks"])):
        a = start + timedelta(weeks=project["sprint_weeks"] * i)
        b = min(a + timedelta(weeks=project["sprint_weeks"]), end) - timedelta(days=1)
        out.append({"number": i + 1, "goal": "", "start": a.isoformat(), "end": b.isoformat(), "state": "planned"})
    return out


def work_items(reqs: dict, apis: dict | None) -> dict[str, dict]:
    """Everything that can go on the board: each issue, each non-functional requirement that no issue covers,
    and each API to request from another department."""
    story_epic = {u["id"]: u.get("epic") for u in reqs.get("user_stories", [])}
    nfr = {r["id"]: r for r in reqs.get("requirements", []) if kind(r) == "NFR"}
    items = {}
    for t in reqs.get("technical_stories", []):
        stories = t.get("user_stories", [])
        items[t["id"]] = {"id": t["id"], "kind": "issue", "title": t["title"], "area": t.get("area", ""), "stories": stories,
                          "epics": sorted({story_epic[s] for s in stories if story_epic.get(s)}), "description": t.get("description", ""),
                          "requirements": t.get("requirements", []), "nfr": [r for r in t.get("requirements", []) if r in nfr],
                          "depends_on": t.get("depends_on", []), "points": POINTS.get(str(t.get("estimate", "M"))[:1], 3)}
    covered = {r for i in items.values() for r in i["requirements"]}
    for r in nfr.values():
        if r["id"] not in covered:  # quality work needs time in a sprint too
            items[f"QW-{r['id']}"] = {"id": f"QW-{r['id']}", "kind": "nfr", "title": f"Meet {r['id']}: {r.get('statement', '')[:90]}", "area": r.get("category") or "Quality",
                                     "stories": [], "epics": [], "description": r.get("statement", ""), "requirements": [r["id"]], "nfr": [r["id"]],
                                     "depends_on": [], "points": 2}
    for a in (apis or {}).get("system_apis", []):
        items[a["id"]] = {"id": a["id"], "kind": "api-request", "title": f"Agree the API for: {a['system']}", "description": a.get("purpose", ""),
                          "area": "API request", "stories": [], "epics": [], "requirements": [], "nfr": [], "depends_on": [], "points": 0}
    return items


def locked_items(board: dict | None) -> set[str]:
    """Work that a new plan may not move: it has started, or its sprint has."""
    if not board:
        return set()
    started = {s["number"] for s in board["sprints"] if s["state"] != "planned"}
    return {c["id"] for c in board["cards"] if c["sprint"] in started or c["status"] != "To do"}


def check_plan(plan: dict, items: dict[str, dict], sprint_count: int, locked: set[str] = frozenset()) -> list[str]:
    problems, where = [], {}
    for s in plan.get("sprints", []):
        n = s.get("number")
        if type(n) is not int or not 1 <= n <= sprint_count:
            problems.append(f"Sprint {n} does not exist. The project has {sprint_count} sprints.")
            continue
        for i in s.get("items", []):
            if i not in items:
                problems.append(f"Sprint {n} has {i}, which does not exist")
            elif i in where:
                problems.append(f"{i} is in sprint {where[i]} and sprint {n}")
            else:
                where[i] = n
    left = {x.get("id") for x in plan.get("not_planned", [])}
    problems += [f"{i} is not in any sprint, or in not_planned with a reason" for i in items if i not in where and i not in left and i not in locked]
    for i, n in where.items():
        for d in items[i]["depends_on"]:
            if d in items and d not in locked and i not in locked and where.get(d, sprint_count + 1) > n:
                problems.append(f"{i} is in sprint {n} but depends on {d}, which comes later or is not planned")
    for i, p in (plan.get("points") or {}).items():
        if type(p) is not int or not 0 <= p <= 21:
            problems.append(f"The points for {i} must be a whole number from 0 to 21")
    return problems


def make_board(plan: dict, items: dict[str, dict], project: dict, old: dict | None = None) -> dict:
    """A board from the plan. A new plan never moves work that has started, or changes a sprint that has started."""
    under_way = bool(old) and any(s["state"] != "planned" for s in old["sprints"])
    sprints = old["sprints"] if under_way else calendar(project)
    goals = {s.get("number"): s.get("goal", "") for s in plan.get("sprints", [])}
    for s in sprints:
        if s["state"] == "planned":
            s["goal"] = goals.get(s["number"], "")
    started = {s["number"] for s in sprints if s["state"] != "planned"}
    where = {i: s["number"] for s in plan.get("sprints", []) for i in s.get("items", [])}
    before, locked = {c["id"]: c for c in (old or {}).get("cards", [])}, locked_items(old)
    cards = []
    for i, item in items.items():
        points_ = (plan.get("points") or {}).get(i, item["points"]) if item["kind"] != "api-request" else 0
        card = {**item, "points": points_, "sprint": where.get(i), "status": "To do", "assignee": "", "done_at": None}
        if i in before:
            keep = ("status", "assignee", "done_at") + (("sprint", "points") if i in locked else ())
            card.update({k: before[i][k] for k in keep})
        if i not in locked and card["sprint"] in started:
            card["sprint"] = None
        cards.append(card)
    # Work that has started stays on the record even if its issue was removed from the requirements.
    cards += [{**c, "removed": True} for i, c in before.items() if i not in items and i in locked]
    return {"cards": cards, "sprints": sprints, "events": (old or {}).get("events", [])}


def _sprint(board: dict, number) -> dict:
    s = next((s for s in board["sprints"] if s["number"] == number), None)
    if not s:
        raise ValueError("That sprint does not exist.")
    return s


def _log(board: dict, by: str, text: str):
    board["events"].append({"at": datetime.now().isoformat(timespec="seconds"), "by": by, "text": text})


def update_card(board: dict, card_id: str, change: dict, by: str, people: set[str], today: date | None = None):
    card = next((c for c in board["cards"] if c["id"] == card_id), None)
    if not card:
        raise ValueError("That card does not exist.")
    if card["sprint"] is not None and _sprint(board, card["sprint"])["state"] == "closed":
        raise ValueError("That sprint is finished, so its cards cannot change.")
    new = dict(card)
    if "status" in change:
        if change["status"] not in STATUSES:
            raise ValueError("That is not a column on the board.")
        new["status"] = change["status"]
        if new["status"] != card["status"]:
            new["done_at"] = (today or date.today()).isoformat() if new["status"] == "Done" else None
    if "sprint" in change:
        if change["sprint"] is not None and _sprint(board, change["sprint"])["state"] == "closed":
            raise ValueError("That sprint is finished. Choose another one.")
        new["sprint"] = change["sprint"]
    if "points" in change:
        if type(change["points"]) is not int or not 0 <= change["points"] <= 21:
            raise ValueError("Points must be a whole number from 0 to 21.")
        new["points"] = change["points"]
    if "assignee" in change:
        if change["assignee"] and change["assignee"] not in people:
            raise ValueError("Share the project with that person first.")
        new["assignee"] = change["assignee"] or ""
    for k in ("status", "sprint", "points", "assignee"):
        if new[k] != card[k]:
            old_text, new_text = ("none" if v in (None, "") else v for v in (card[k], new[k]))
            _log(board, by, f"{card_id}: {k} changed from {old_text} to {new_text}")
    card.update(new)


def cards_in(board: dict, number) -> list[dict]:
    return [c for c in board["cards"] if c["sprint"] == number]


def points(cards: list[dict]) -> int:
    return sum(c["points"] for c in cards)


def start_sprint(board: dict, number: int, by: str, today: date | None = None):
    s = _sprint(board, number)
    if s["state"] != "planned":
        raise ValueError("That sprint has already started.")
    if any(x["state"] == "active" for x in board["sprints"]):
        raise ValueError("Finish the current sprint before you start another.")
    if any(x["state"] == "planned" and x["number"] < number for x in board["sprints"]):
        raise ValueError("Start the earlier sprint first.")
    if not cards_in(board, number):
        raise ValueError("Add at least one card to this sprint first.")
    s.update(state="active", started=(today or date.today()).isoformat(), committed=points(cards_in(board, number)))
    _log(board, by, f"Sprint {number} started with {s['committed']} points")


def close_sprint(board: dict, number: int, by: str, today: date | None = None):
    s, today = _sprint(board, number), today or date.today()
    if s["state"] != "active":
        raise ValueError("Only the current sprint can be finished.")
    cards = cards_in(board, number)
    done, rest = [c for c in cards if c["status"] == "Done"], [c for c in cards if c["status"] != "Done"]
    s.update(burndown=burndown(board, number, today), completed=points(done), finished_items=[c["id"] for c in done],
             carried_over=[c["id"] for c in rest], state="closed", closed=today.isoformat())
    later = next((x["number"] for x in board["sprints"] if x["state"] == "planned"), None)
    for c in rest:
        c["sprint"] = later
    _log(board, by, f"Sprint {number} finished: {s['completed']} points done of {s['committed']} committed, {len(rest)} card(s) carried over")


def burndown(board: dict, number: int, today: date | None = None) -> list[dict]:
    """Points left at the end of each working day, next to the straight line to zero."""
    s, today = _sprint(board, number), today or date.today()
    if s.get("burndown"):
        return s["burndown"]
    cards = cards_in(board, number)
    total, begun = points(cards), s["state"] != "planned"
    first = min(date.fromisoformat(s["start"]), date.fromisoformat(s.get("started") or s["start"]))
    last = max(first, date.fromisoformat(s["end"]))
    days = [d for d in (first + timedelta(days=i) for i in range((last - first).days + 1)) if d.weekday() < 5] or [last]
    out = [{"day": "Start", "ideal": total, "left": total if begun else None}]
    for i, d in enumerate(days, 1):
        # A card finished at the weekend counts from the next working day.
        left = total - points([c for c in cards if c["done_at"] and c["done_at"] <= d.isoformat()])
        out.append({"day": f"{d.day} {d:%b}", "ideal": round(total * (1 - i / len(days)), 1), "left": left if begun and d <= today else None})
    return out


def metrics(board: dict) -> dict:
    closed = [s for s in board["sprints"] if s["state"] == "closed"]
    recent = [s["completed"] for s in closed[-3:]]
    velocity = round(sum(recent) / len(recent), 1) if recent else None
    left = points([c for c in board["cards"] if c["status"] != "Done" and not c.get("removed")])
    sprints_left = sum(s["state"] != "closed" for s in board["sprints"])
    needed = math.ceil(left / velocity) if velocity else None
    return {"velocity": velocity, "points_left": left, "points_total": points([c for c in board["cards"] if not c.get("removed")]),
            "sprints_left": sprints_left, "sprints_needed": needed, "on_track": None if needed is None else needed <= sprints_left}


def plan_markdown(board: dict, title: str) -> str:
    out = [f"# Sprint plan: {title}", ""]
    for s in board["sprints"]:
        cards = cards_in(board, s["number"])
        out += [f"## Sprint {s['number']} ({s['start']} to {s['end']}, {s['state']})", f"- Goal: {s['goal'] or 'not set'}",
                f"- Points: {points(cards)}", "", "| ID | Work | Epics | User stories | Points | Status |", "|---|---|---|---|---|---|"]
        out += [f"| {c['id']} | {c['title']} | {', '.join(c['epics'])} | {', '.join(c['stories'])} | {c['points']} | {c['status']} |" for c in cards]
        out.append("")
    rest = cards_in(board, None)
    if rest:
        out += ["## Backlog: not in a sprint", "", *[f"- {c['id']}: {c['title']} ({c['points']} points)" for c in rest], ""]
    return "\n".join(out)


def report_markdown(board: dict, number: int, title: str, today: date | None = None) -> str:
    s = _sprint(board, number)
    cards, closed = {c["id"]: c for c in board["cards"]}, s["state"] == "closed"
    done = s["finished_items"] if closed else [c["id"] for c in cards_in(board, number) if c["status"] == "Done"]
    rest = s["carried_over"] if closed else [c["id"] for c in cards_in(board, number) if c["status"] != "Done"]
    retro = s.get("retro") or {}

    def lines(ids: list[str], empty: str) -> list[str]:
        return [f"- {i}: {cards[i]['title']}" if i in cards else f"- {i}" for i in ids] or [f"- {empty}"]

    return "\n".join([
        f"# Sprint {number} report: {title}", "", f"- Dates: {s['start']} to {s['end']}", f"- Goal: {s['goal'] or 'not set'}",
        f"- State: {s['state']}", f"- Points committed: {s.get('committed', 'sprint not started')}",
        f"- Points completed: {s['completed'] if closed else points([cards[i] for i in done])}", "",
        "## Finished", "", *lines(done, "Nothing yet"), "",
        "## Carried over" if closed else "## Not finished yet", "", *lines(rest, "Nothing"), "",
        "## Burndown", "", "| Day | Points left | Ideal |", "|---|---|---|",
        *[f"| {b['day']} | {'' if b['left'] is None else b['left']} | {b['ideal']} |" for b in burndown(board, number, today)], "",
        "## Retrospective", "", f"- What went well: {retro.get('well') or 'not filled in'}",
        f"- What to improve: {retro.get('improve') or 'not filled in'}", f"- Actions: {retro.get('actions') or 'not filled in'}", ""])


def velocity_markdown(board: dict, title: str) -> str:
    m = metrics(board)

    def known(v, otherwise: str):
        return otherwise if v is None else v

    return "\n".join([f"# Velocity: {title}", "", "| Sprint | Committed | Completed |", "|---|---|---|",
                      *[f"| {s['number']} | {s['committed']} | {s['completed']} |" for s in board["sprints"] if s["state"] == "closed"], "",
                      f"- Average of the last 3 finished sprints: {known(m['velocity'], 'no sprint finished yet')}",
                      f"- Points left: {m['points_left']} of {m['points_total']}",
                      f"- Sprints needed at this speed: {known(m['sprints_needed'], 'not known yet')}",
                      f"- Sprints left in the project: {m['sprints_left']}", ""])
