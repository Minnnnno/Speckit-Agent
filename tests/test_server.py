"""Checks that need no Claude calls:  python -m unittest discover tests"""
import http.client
import json
import sys
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import agents  # noqa: E402
import app  # noqa: E402
import board  # noqa: E402
import contracts  # noqa: E402
import screens  # noqa: E402
from auth import Accounts  # noqa: E402
from requirements import check_epics, check_tests  # noqa: E402

REQS = {
    "feature": {"id": "001", "title": "Room booking", "summary": "Book rooms."},
    "epics": [{"id": "EPIC-1", "name": "Booking", "summary": "Book.", "business_value": "Saves time.", "priority": "P1"}],
    "requirements": [{"id": "FR-001", "type": "functional", "priority": "must"}, {"id": "NFR-001", "type": "non-functional", "priority": "must"}],
    "user_stories": [{"id": "US-1", "epic": "EPIC-1", "title": "Book", "priority": "P1", "acceptance_criteria": ["a", "b"], "requirements": ["FR-001"]}],
    "technical_stories": [{"id": "TS-1", "title": "Data", "estimate": "S", "user_stories": ["US-1"], "depends_on": []},
                          {"id": "TS-2", "title": "Screen", "estimate": "L", "user_stories": ["US-1"], "depends_on": ["TS-1"], "requirements": ["NFR-001"]}],
    "test_plan": [{"id": "TEST-001", "story": "US-1", "criterion": 1, "requirements": ["FR-001"]}, {"id": "TEST-002", "story": "US-1", "criterion": 2, "requirements": []}],
    "open_questions": [],
}
PROJECT = {"duration_weeks": 5, "sprint_weeks": 2, "start_date": "2027-01-04"}
PLAN = {"sprints": [{"number": 1, "goal": "Data is ready", "items": ["TS-1"]}, {"number": 2, "goal": "People can book", "items": ["TS-2"]}]}


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.items = board.work_items(REQS, None)
        self.board = board.make_board(PLAN, self.items, PROJECT)

    def test_calendar_has_a_short_last_sprint(self):
        days = [(s["start"], s["end"]) for s in board.calendar(PROJECT)]
        self.assertEqual(days, [("2027-01-04", "2027-01-17"), ("2027-01-18", "2027-01-31"), ("2027-02-01", "2027-02-07")])

    def test_project_settings(self):
        self.assertEqual(board.clean_project({"duration_weeks": "6", "sprint_weeks": 3, "start_date": "2027-01-04"})["duration_weeks"], 6)
        for bad in ({"duration_weeks": 1, "sprint_weeks": 2}, {"duration_weeks": "x"}, {"start_date": "soon"}):
            with self.assertRaises(ValueError):
                board.clean_project(bad)

    def test_plan_problems(self):
        self.assertEqual(board.check_plan(PLAN, self.items, 3), [])
        backwards = {"sprints": [{"number": 1, "items": ["TS-2"]}, {"number": 2, "items": ["TS-1"]}]}
        self.assertIn("depends on TS-1", board.check_plan(backwards, self.items, 3)[0])
        self.assertIn("TS-2 is not in any sprint", board.check_plan({"sprints": [{"number": 1, "items": ["TS-1"]}]}, self.items, 3)[0])
        self.assertEqual(len(board.check_plan({"sprints": [{"number": 9, "items": []}]}, {}, 3)), 1)

    def test_a_sprint_from_start_to_finish(self):
        b = self.board
        with self.assertRaises(ValueError):
            board.start_sprint(b, 2, "ann")
        board.start_sprint(b, 1, "ann", date(2027, 1, 4))
        board.update_card(b, "TS-2", {"sprint": 1}, "ann", set())
        board.update_card(b, "TS-1", {"status": "Done"}, "ann", set(), date(2027, 1, 6))
        left = [d["left"] for d in board.burndown(b, 1, date(2027, 1, 7))]
        self.assertEqual(left, [7, 7, 7, 5, 5] + [None] * 6)
        board.close_sprint(b, 1, "ann", date(2027, 1, 15))
        self.assertEqual((b["sprints"][0]["committed"], b["sprints"][0]["completed"], b["sprints"][0]["carried_over"]), (2, 2, ["TS-2"]))
        self.assertEqual(b["cards"][1]["sprint"], 2)
        m = board.metrics(b)
        self.assertEqual((m["velocity"], m["points_left"], m["sprints_needed"], m["on_track"]), (2.0, 5, 3, False))
        self.assertIn("TS-2: Screen", board.report_markdown(b, 1, "Rooms"))
        with self.assertRaises(ValueError):
            board.update_card(b, "TS-1", {"status": "To do"}, "ann", set())

    def test_a_new_plan_keeps_started_work(self):
        board.start_sprint(self.board, 1, "ann", date(2027, 1, 4))
        again = board.make_board({"sprints": [{"number": 2, "items": ["TS-1"]}, {"number": 3, "items": ["TS-2"]}]}, self.items, PROJECT, self.board)
        self.assertEqual([c["sprint"] for c in again["cards"]], [1, 3])
        self.assertEqual(again["sprints"][0]["state"], "active")

    def test_bad_card_changes(self):
        for change in ({"status": "Gone"}, {"points": 99}, {"points": True}, {"assignee": "bob"}, {"sprint": 9}):
            with self.assertRaises(ValueError, msg=change):
                board.update_card(self.board, "TS-1", change, "ann", {"ann"})


class RequirementsTest(unittest.TestCase):
    def test_every_story_has_an_epic_and_every_criterion_a_test(self):
        self.assertEqual(check_epics(REQS) + check_tests(REQS, {"FR-001"}), [])
        one, more = REQS["user_stories"][0], {"id": "EPIC-2", "name": "Returns"}
        lonely = {**REQS, "epics": [*REQS["epics"], more], "user_stories": [one, {**one, "id": "US-2"}, {**one, "id": "US-3", "epic": "EPIC-2"}]}
        self.assertEqual([p[:6] for p in check_epics(lonely)], ["EPIC-2"])
        broken = {**REQS, "user_stories": [{**REQS["user_stories"][0], "epic": "EPIC-9", "acceptance_criteria": ["a", "b", "c"]}]}
        self.assertEqual(check_epics(broken), ["US-1 is not in an epic", "EPIC-1 has no user stories"])
        self.assertEqual(check_tests(broken, {"FR-001"}), ["US-1 criterion 3 has no test"])


def contract(ops, **extra):
    return {"openapi": "3.0.3", "info": {"title": "x"}, "paths": ops, **extra}


GET_ROOM = {"operationId": "getRoom", "x-requirements": ["FR-001"], "x-calls": ["SAPI-1.readRoom"],
            "responses": {"200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/Room"}}}}, "404": {}}}
SHAPES = {"components": {"schemas": {"Room": {"type": "object", "properties": {"id": {"type": "integer"}, "name": {"type": "string", "example": "Lab 1"}}}}}}
INDEX = {"system_apis": [{"id": "SAPI-1", "system": "Rooms", "department": "Estates", "purpose": "p", "file": "systems/rooms.openapi.json", "data_needed": ["names"]}]}


class ContractsTest(unittest.TestCase):
    def check(self, eapi, index=INDEX):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "systems").mkdir()
            system = contract({"/rooms": {"get": {"operationId": "readRoom", "responses": {"200": {}, "500": {}, "404": {}}}}})
            for name, doc in (("apis.json", index), (contracts.EXPERIENCE, eapi), ("systems/rooms.openapi.json", system)):
                (Path(d) / name).write_text(json.dumps(doc), encoding="utf-8")
            return contracts.check(Path(d), REQS)

    def test_check(self):
        self.assertEqual(self.check(contract({"/rooms/{id}": {"get": GET_ROOM}}, **SHAPES)), [])
        self.assertIn("points to nothing", self.check(contract({"/rooms/{id}": {"get": GET_ROOM}}))[0])
        wrong = {**GET_ROOM, "x-calls": ["SAPI-1.nope"], "x-requirements": ["FR-9"]}
        self.assertEqual(len(self.check(contract({"/r": {"get": wrong}}, **SHAPES))), 4)
        escape = {"system_apis": [{**INDEX["system_apis"][0], "file": "../../state.json"}]}
        self.assertIn("must use a file such as", self.check(contract({}), escape)[0])

    def test_stand_in(self):
        doc = contract({"/rooms/{id}": {"get": GET_ROOM, "delete": {"responses": {"204": {}}}}, "/rooms/mine": {"get": {"responses": {"200": {"content": {"application/json": {"example": [1]}}}}}}}, **SHAPES)
        self.assertEqual(contracts.stand_in(doc, "GET", "/rooms/7"), (200, {"id": 1, "name": "Lab 1"}))
        self.assertEqual(contracts.stand_in(doc, "GET", "/rooms/mine"), (200, [1]))
        self.assertEqual(contracts.stand_in(doc, "DELETE", "/rooms/7"), (204, None))
        self.assertEqual(contracts.stand_in(doc, "POST", "/rooms/7")[0], 405)
        self.assertEqual(contracts.stand_in(doc, "GET", "/people")[0], 404)


class AppTest(unittest.TestCase):
    """The web server, with two people and a finished project."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for target, value in (("SESSIONS", root / "sessions"), ("accounts", Accounts(root / "data", code_needed=True))):
            p = mock.patch.object(app, target, value)
            p.start()
            self.addCleanup(p.stop)
        app.Session.all.clear()
        self.server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.assertEqual(self.call("POST", "/api/first-account", {"username": "ann", "name": "Ann", "password": "a long password"})[0], 400)
        status, _, self.ann = self.call("POST", "/api/first-account", {"username": "ann", "name": "Ann", "password": "a long password", "code": app.accounts.code})
        self.assertEqual(status, 200)
        self.call("POST", "/api/people", {"username": "bob", "name": "Bob", "password": "another password"}, self.ann)
        self.bob = self.call("POST", "/api/sign-in", {"username": "bob", "password": "another password"})[2]

    def call(self, method, path, body=None, cookie=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        c.request(method, path, json.dumps(body) if body is not None else None, {**({"Cookie": cookie} if cookie else {}), **(headers or {})})
        r = c.getresponse()
        data = r.read()
        c.close()
        is_json = (r.getheader("Content-Type") or "").startswith("application/json")
        return r.status, json.loads(data) if is_json and data else data, (r.getheader("Set-Cookie") or "").split(";")[0]

    def finished_project(self):
        sid = self.call("POST", "/api/sessions", {}, self.ann)[1]["id"]
        s = app.Session.get(sid)
        s.project.mkdir()
        (s.project / "requirements.json").write_text(json.dumps(REQS), encoding="utf-8")
        s.data.update(status="done", version=1, project=PROJECT, outputs={"parsed": REQS, "check": {"ok": True, "problems": []}})
        s.save()
        return sid, s

    def test_nothing_without_signing_in(self):
        sid, _ = self.finished_project()
        for method, path in (("GET", "/api/sessions"), ("GET", f"/api/sessions/{sid}"), ("GET", "/api/people"), ("POST", "/api/sessions"), ("POST", "/api/transcribe"), ("POST", f"/api/sessions/{sid}/approve")):
            self.assertEqual(self.call(method, path, {} if method == "POST" else None)[0], 401, path)

    def test_people_see_only_their_projects_until_shared(self):
        sid, _ = self.finished_project()
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}", cookie=self.bob)[0], 404)
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}/project/requirements.json", cookie=self.bob)[0], 404)
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/approve", {"what": "requirements"}, self.bob)[0], 404)
        self.assertEqual(self.call("GET", "/api/sessions", cookie=self.bob)[1]["sessions"], [])
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/share", {"username": "bob"}, self.ann)[0], 200)
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}", cookie=self.bob)[0], 200)
        self.assertEqual(self.call("POST", "/api/people", {"username": "eve", "name": "Eve", "password": "a third password"}, self.bob)[0], 403)

    def test_other_sites_and_paths_are_refused(self):
        sid, s = self.finished_project()
        self.assertEqual(self.call("POST", "/api/sessions", {}, self.ann, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.call("POST", "/api/sessions", {}, self.ann, {"Origin": "null"})[0], 403)
        for path in ("../../state.json", "..%2F..%2Fstate.json", "..%5C..%5Cstate.json", "C:%5CWindows%5Cwin.ini"):
            self.assertEqual(self.call("GET", f"/api/sessions/{sid}/project/{path}", cookie=self.ann)[0], 404, path)
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}/project/requirements.json", cookie=self.ann)[0], 200)
        self.assertEqual(self.call("GET", f"/preview/{sid}/{'x' * 32}/index.html")[0], 404)

    def test_archive_restore_and_delete(self):
        sid, _ = self.finished_project()
        other = self.call("POST", "/api/sessions", {"title": "Second"}, self.ann)[1]["id"]
        self.call("POST", f"/api/sessions/{sid}/share", {"username": "bob"}, self.ann)
        views = lambda who: {v: [x["id"] for x in self.call("GET", f"/api/sessions?view={v}", cookie=who)[1]["sessions"]] for v in ("recent", "all", "archived")}
        self.assertEqual(sorted(views(self.ann)["all"]), sorted([sid, other]))
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/archive", {"archived": True}, self.bob)[0], 400)  # only the person who made it
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/archive", {"archived": True}, self.ann)[0], 200)
        self.assertEqual(views(self.ann), {"recent": [other], "all": [other], "archived": [sid]})
        self.assertEqual(views(self.bob)["archived"], [sid])  # for everyone it is shared with
        counts = self.call("GET", "/api/sessions?view=all", cookie=self.ann)[1]["counts"]
        self.assertEqual(counts, {"recent": 1, "all": 1, "archived": 1})
        self.call("POST", f"/api/sessions/{sid}/archive", {"archived": False}, self.ann)
        self.assertEqual(views(self.ann)["archived"], [])
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/delete", {}, self.bob)[0], 400)
        s = app.Session.get(sid)
        s.data["agents"]["deploy"] = {"status": "done", "deployment": {"target": "docker", "url": "http://localhost:8081", "name": "x"}}
        self.assertIn("sandbox", self.call("POST", f"/api/sessions/{sid}/delete", {}, self.ann)[1]["error"])
        s.data["agents"]["deploy"]["deployment"] = None
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/delete", {}, self.ann)[1], {"deleted": sid})
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}", cookie=self.ann)[0], 404)
        self.assertFalse((app.SESSIONS / sid).exists())
        self.assertEqual(views(self.ann)["all"], [other])

    def test_html_package_needs_its_key(self):
        sid, s = self.finished_project()
        (s.dir / "package").mkdir()
        (s.dir / "package" / "index.html").write_text("<p>hi</p>", encoding="utf-8")
        (s.dir / "state.json").exists()
        self.assertEqual(self.call("GET", f"/package/{sid}/{'x' * 32}/")[0], 404)
        s.data["agents"]["deploy"] = {"status": "done", "package": {"token": "k" * 32, "source": "production", "notes": [], "made": "2026-12-22T10:00:00"}}
        s.save()
        status, body, _ = self.call("GET", f"/package/{sid}/{'k' * 32}/")
        self.assertEqual((status, body), (200, b"<p>hi</p>"))
        for bad in ("..%2Fstate.json", "../state.json", "%2E%2E/state.json"):
            self.assertEqual(self.call("GET", f"/package/{sid}/{'k' * 32}/{bad}")[0], 404, bad)
        status, body, _ = self.call("GET", f"/api/sessions/{sid}/package.zip", cookie=self.ann)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}/package.zip", cookie=self.bob)[0], 404)

    def test_wrong_passwords_are_limited(self):
        for _ in range(5):
            self.assertIn("not right", self.call("POST", "/api/sign-in", {"username": "bob", "password": "wrong"})[1]["error"])
        self.assertIn("Too many", self.call("POST", "/api/sign-in", {"username": "bob", "password": "another password"})[1]["error"])

    def test_signing_out_ends_the_sign_in(self):
        self.call("POST", "/api/sign-out", {}, self.bob)
        self.assertIsNone(self.call("GET", "/api/me", cookie=self.bob)[1]["user"])

    def test_steps_wait_for_approval_and_go_out_of_date(self):
        sid, s = self.finished_project()
        self.assertEqual(self.call("POST", f"/api/sessions/{sid}/agents/sprint/run", {}, self.ann)[1]["error"], "Approve the requirements first.")
        self.call("POST", f"/api/sessions/{sid}/approve", {"what": "requirements"}, self.ann)

        def plan(prompt, cwd, *args, **kwargs):
            (cwd / "sprints" / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
            return {"text": "", "session": "x", "cost": 0.5}

        with mock.patch.object(agents.claude, "run", plan):
            self.assertEqual(self.call("POST", f"/api/sessions/{sid}/agents/sprint/run", {}, self.ann)[0], 200)
            state = self.wait(sid, "sprint")
        self.assertEqual(state["agents"]["sprint"]["status"], "done", state["agents"]["sprint"].get("error"))
        self.assertEqual(len(state["board"]["cards"]), 2)
        self.assertEqual(state["cost_usd"], 0.5)
        status, state, _ = self.call("POST", f"/api/sessions/{sid}/board", {"action": "start", "sprint": 1}, self.ann)
        self.assertEqual((status, state["board"]["sprints"][0]["state"]), (200, "active"))
        self.assertTrue((s.project / "sprints" / "sprint-1-report.md").exists())
        self.assertIn("cannot change", self.call("POST", f"/api/sessions/{sid}/project", PROJECT, self.ann)[1]["error"])
        self.assertIn("Approve the API", self.call("POST", f"/api/sessions/{sid}/agents/build/run", {}, self.ann)[1]["error"])
        s.data["version"] += 1  # the requirements changed
        state = self.call("GET", f"/api/sessions/{sid}", cookie=self.ann)[1]
        self.assertEqual((state["approved"], state["agents"]["sprint"]["out_of_date"]), (False, ["requirements"]))

    def wait(self, sid, name):
        for _ in range(100):
            state = self.call("GET", f"/api/sessions/{sid}", cookie=self.ann)[1]
            if state["agents"][name]["status"] != "running":
                return state
            threading.Event().wait(0.05)
        self.fail("The agent did not finish")


CANVAS = """# Room booking

Each section links to a screen in the same offline prototype.

## SCR-US-1 — Book

[Open screen](site/index.html#SCR-US-1) · Checklist · Student preview

- Stories · US-1
- Requirements · FR-001
- Primary action · Continue → [SCR-US-1](site/index.html#SCR-US-1)

- US-1 criterion 1 · a (TEST-001)

**Content**

- a

---

| FR-002 · Other | must | decided | No direct mapping | None |
"""


class ScreensTest(unittest.TestCase):
    NOTES = {"screens": {"SCR-US-1": {"shows": "Rooms", "actions": "Book a room", "next": "None"}}, "not_shown": {"FR-002": "Not decided"}}
    REQUIREMENTS = [{"id": "FR-001", "type": "functional"}, {"id": "FR-002", "type": "functional"}, {"id": "NFR-001", "type": "non-functional"}]

    def test_the_plan_loses_the_canvas_agents_own_pages(self):
        text = screens.clean(CANVAS)
        for gone in ("site/index.html", "Checklist", "**Content**", "Primary action"):
            self.assertNotIn(gone, text)
        self.assertIn("criterion 1 · a (TEST-001)", text)
        self.assertIn("FR-002 · Other", text)

    def test_a_question_about_a_story_becomes_one_about_its_requirements(self):
        given = {**REQS, "open_questions": [{"id": "Q-1", "question": "?", "blocks": ["NFR-001", "US-1", "gone"]}]}
        self.assertEqual(screens.for_canvas(given)["open_questions"][0]["blocks"], ["NFR-001", "FR-001"])
        self.assertEqual(given["open_questions"][0]["blocks"], ["NFR-001", "US-1", "gone"])

    def test_notes_are_checked_and_merged(self):
        text, code = screens.clean(CANVAS), '<div data-screen="SCR-US-1">'
        self.assertEqual(screens.check(text, self.NOTES, code, self.REQUIREMENTS), [])
        self.assertIn("SCR-US-1 — Book\n\n- Shows · Rooms\n- What people can do · Book a room", screens.merge(text, self.NOTES))
        self.assertIn("## Not shown\n\n- FR-002: Not decided", screens.merge(text, self.NOTES))
        problems = " ".join(screens.check(text, {"screens": {}}, '<div data-screen="SCR-US-10">', self.REQUIREMENTS))
        for expected in ("SCR-US-1 needs shows, actions, next", "SCR-US-1 is not in the prototype", "no screen: FR-002"):
            self.assertIn(expected, problems)
        self.assertIn("missing", screens.check(text, None, code, self.REQUIREMENTS)[0])


if __name__ == "__main__":
    unittest.main()
