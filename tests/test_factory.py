"""Checks for the DevOps link, edits, documents and deployment. No Claude, DevOps or cloud calls:  python -m unittest discover tests"""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import board  # noqa: E402
import boards  # noqa: E402
import deploy  # noqa: E402
import devops  # noqa: E402
import office  # noqa: E402
import package  # noqa: E402
import mirror  # noqa: E402
import screens  # noqa: E402
from requirements import check_requirements, edit, kind  # noqa: E402

REQS = {
    "feature": {"id": "001", "title": "Room booking", "summary": "Book rooms."},
    "actors": [],
    "epics": [{"id": "EPIC-1", "name": "Booking", "summary": "Book.", "business_value": "Saves time.", "priority": "P1"}],
    "requirements": [
        {"id": "FR-001", "type": "functional", "statement": "The system shall book a room.", "priority": "must", "status": "decided", "source": "description", "acceptance": ["a"]},
        {"id": "NFR-001", "type": "non-functional", "statement": "Pages load in 2 s.", "priority": "should", "status": "decided", "source": "description", "acceptance": ["b"]},
        {"id": "NFR-002", "type": "constraint", "statement": "Runs on the SIT network.", "priority": "must", "status": "decided", "source": "description", "acceptance": ["c"]},
    ],
    "user_stories": [
        {"id": "US-1", "epic": "EPIC-1", "title": "Book", "as_a": "student", "i_want": "to book", "so_that": "I have a room", "priority": "P1", "acceptance_criteria": ["x", "y"], "requirements": ["FR-001"]},
        {"id": "US-2", "epic": "EPIC-1", "title": "Cancel", "as_a": "student", "i_want": "to cancel", "so_that": "others can book", "priority": "P2", "acceptance_criteria": ["z"], "requirements": ["FR-001"]},
    ],
    "technical_stories": [{"id": "TS-1", "title": "Booking API", "user_stories": ["US-1", "US-2"], "requirements": ["FR-001", "NFR-001"], "depends_on": [], "estimate": "M"}],
    "test_plan": [{"id": "TEST-001", "title": "Books", "story": "US-1", "criterion": 1, "requirements": ["FR-001"], "expected": "booked"},
                  {"id": "TEST-002", "title": "Books twice", "story": "US-1", "criterion": 2, "requirements": [], "expected": "refused"},
                  {"id": "TEST-003", "title": "Cancels", "story": "US-2", "criterion": 1, "requirements": [], "expected": "cancelled"}],
    "assumptions": [], "open_questions": [],
}


class DevopsTest(unittest.TestCase):
    def setUp(self):
        self.items = board.work_items(REQS, {"system_apis": [{"id": "SAPI-1", "system": "Rooms"}]})

    def test_quality_work_for_an_nfr_that_no_issue_covers(self):
        self.assertEqual(kind(REQS["requirements"][2]), "NFR")
        self.assertIn("QW-NFR-002", self.items)
        self.assertNotIn("QW-NFR-001", self.items)  # TS-1 carries it
        self.assertEqual(self.items["QW-NFR-002"]["kind"], "nfr")

    def test_what_goes_to_devops(self):
        want = {w["key"]: w for w in devops.wanted_items(REQS, None, "Rooms", self.items)}
        self.assertEqual(want["PRODUCT"]["type"], "Epic")
        self.assertEqual((want["EPIC-1"]["type"], want["EPIC-1"]["parent"]), ("Feature", "PRODUCT"))
        self.assertEqual((want["US-1"]["type"], want["US-1"]["parent"]), ("User Story", "EPIC-1"))
        self.assertEqual(want["NFR-002"]["fields"][devops.REQ_FIELD], "Non-functional")
        self.assertEqual(want["FR-001"]["related"], ["US-1", "US-2"])
        self.assertEqual((want["TS-1"]["type"], want["TS-1"]["parent"], want["TS-1"]["related"][:1]), ("Task", "US-1", ["US-2"]))
        self.assertEqual(want["TEST-001"]["tests"], ["US-1", "FR-001"])
        self.assertIn("<steps", want["TEST-001"]["fields"]["Microsoft.VSTS.TCM.Steps"])
        self.assertIn("software-factory", want["US-1"]["fields"]["System.Tags"])

    def test_traceability_and_graph(self):
        live = {"TS-1": {"state": "Closed"}, "QW-NFR-002": {"state": "Active"}}
        rows = {r["id"]: r for r in devops.trace(REQS, self.items, live, {"TEST-001": "passed", "TEST-002": "failed"})["requirements"]}
        self.assertEqual(rows["FR-001"]["status"], "in progress")  # a test failed
        self.assertEqual(rows["NFR-001"]["status"], "done")
        self.assertEqual(rows["NFR-002"]["status"], "in progress")
        ok = devops.trace(REQS, self.items, live, {"TEST-001": "passed"})["requirements"]
        self.assertEqual(ok[0]["status"], "done")
        graph = devops.mermaid(REQS, {"requirements": ok}, "EPIC-1")
        self.assertTrue(graph.startswith("flowchart LR"))
        self.assertIn("FR_001 --> US_1", graph)

    def test_velocity_from_closed_work(self):
        b = {"sprints": [{"number": 1, "start": "2027-01-04", "end": "2027-01-15", "goal": ""}, {"number": 2, "start": "2027-01-18", "end": "2027-01-29", "goal": ""}]}
        live = {"TS-1": {"type": "Task", "state": "Closed", "iteration": "P\\Sprint 1", "points": 5, "closed": "2027-01-08"},
                "TS-2": {"type": "Task", "state": "Active", "iteration": "P\\Sprint 2", "points": 3, "closed": None}}
        m = devops.metrics(live, b, date(2027, 1, 20))
        self.assertEqual([s["state"] for s in m["sprints"]], ["closed", "active"])
        self.assertEqual((m["velocity"], m["points_left"], m["sprints_needed"]), (5.0, 3, 1))

    def test_organisation_names(self):
        self.assertEqual(devops.org_name("https://dev.azure.com/SIT-Software-Factory/x"), "SIT-Software-Factory")
        with self.assertRaises(devops.DevOpsError):
            devops.org_name("not an org!")

    def test_sign_ins_are_kept_per_organisation(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = devops.Credentials(Path(tmp), local_only=False)
            c.file.write_text(json.dumps({"ann": {"token": devops._seal("t" * 52), "org": "OrgA", "name": "Ann", "id": "1", "at": "x"}}))
            self.assertEqual(list(c._mine("ann")), ["OrgA"])  # the first version's file still works
            self.assertTrue(c.can("ann", "OrgA"))
            self.assertFalse(c.can("ann", "OrgB"))
            self.assertFalse(c.can("bob", "OrgA"))  # one person's sign-in is never used for another
            with self.assertRaises(devops.DevOpsError):
                c.header("ann", "OrgB")
            c.disconnect("ann", "OrgA")
            self.assertEqual(c._mine("ann"), {})

    def test_saved_tokens_are_encrypted(self):
        sealed = devops._seal("secret-token-value")
        self.assertNotIn("secret-token-value", sealed)
        self.assertEqual(devops._open(sealed), "secret-token-value")


class EditTest(unittest.TestCase):
    def test_change_a_story(self):
        u = {**REQS["user_stories"][0], "title": "Book a room"}
        d, what = edit(REQS, {"kind": "story", "item": u}, "ann", "2027-01-01")
        self.assertEqual(d["user_stories"][0]["title"], "Book a room")
        self.assertIn("US-1", what)
        self.assertEqual(REQS["user_stories"][0]["title"], "Book")  # the original is not touched

    def test_new_ids_and_sources(self):
        item = {"type": "non-functional", "statement": "It works offline.", "priority": "could", "status": "assumption", "acceptance": "Turn off Wi-Fi\nIt still opens", "stories": ["US-2"]}
        d, _ = edit(REQS, {"kind": "requirement", "item": item}, "ann", "2027-01-01")
        new = d["requirements"][-1]
        self.assertEqual((new["id"], new["acceptance"]), ("NFR-003", ["Turn off Wi-Fi", "It still opens"]))
        self.assertIn("NFR-003", d["user_stories"][1]["requirements"])
        self.assertTrue(check_requirements(d, set(), [])["ok"], check_requirements(d, set(), [])["problems"])
        d2, _ = edit(d, {"kind": "requirement", "item": {"id": "NFR-003"}, "remove": True}, "ann", "2027-01-01")
        d3, _ = edit(d2, {"kind": "requirement", "item": item}, "ann", "2027-01-01")
        self.assertEqual(d3["requirements"][-1]["id"], "NFR-004")  # a removed ID is never used again

    def test_removing_a_story_removes_its_tests(self):
        d, _ = edit(REQS, {"kind": "story", "item": {"id": "US-2"}, "remove": True}, "ann", "2027-01-01")
        self.assertEqual([t["id"] for t in d["test_plan"]], ["TEST-001", "TEST-002"])
        self.assertEqual(d["technical_stories"][0]["user_stories"], ["US-1"])

    def test_bad_edits(self):
        for body in ({"kind": "story", "item": {**REQS["user_stories"][0], "priority": "P9"}},
                     {"kind": "story", "item": dict(REQS["user_stories"][0])},
                     {"kind": "requirement", "item": {"type": "x"}}, {"kind": "epic"}):
            with self.assertRaises(ValueError):
                edit(REQS, body, "ann", "2027-01-01")


class OfficeTest(unittest.TestCase):
    DATA = {"title": "Room booking", "version": 1, "approvals": {}, "agents": {}, "api_index": None, "api_status": {}, "board": None, "outputs": {"parsed": REQS}}

    def test_word_and_powerpoint(self):
        for fmt, main in (("docx", "word/document.xml"), ("pptx", "ppt/presentation.xml")):
            body, name = office.make(self.DATA, list(office.SECTIONS), fmt == "docx", fmt, None)
            self.assertTrue(name.endswith(fmt))
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                self.assertIn(main, z.namelist())
                self.assertIn("Book", z.read(main if fmt == "docx" else "ppt/slides/slide1.xml").decode() + "".join(z.read(n).decode() for n in z.namelist() if "slides/slide" in n))
        with self.assertRaises(ValueError):
            office.make(self.DATA, [], False, "docx", None)

    def test_long_tables_carry_on_by_height(self):
        rows = [[i, "word " * (60 if i % 2 else 3)] for i in range(20)]
        widths = office.table_widths(["ID", "Text"], rows, 864)
        pages = office.table_pages(["ID", "Text"], rows, widths, 300, 420, 11)
        self.assertEqual(sum(len(p) for p in pages), 20)
        self.assertGreater(len(pages), 2)
        self.assertTrue(all(sum(h for _, h in p) <= 420 for p in pages))

    def test_charts_and_pictures(self):
        body, _ = office.make(self.DATA, list(office.SECTIONS), False, "pptx", None)
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            names = z.namelist()
            self.assertTrue(any(n.startswith("ppt/charts/chart") for n in names))
            self.assertTrue(any(n.startswith("ppt/embeddings/") for n in names))
            for n in names:  # every part is well-formed XML
                if n.endswith((".xml", ".rels")):
                    ElementTree.fromstring(z.read(n))

    def test_text_is_fitted(self):
        size, text = office.fit("word " * 200, 200, 40, 14, 9)
        self.assertEqual(size, 9)
        self.assertTrue(text.endswith("…"))
        self.assertEqual(office.short("The system shall not score students."), "Never score students")
        self.assertEqual(office.short("The system shall, when asked, show X."), "When asked, show X")

    def test_epic_pages_follow_the_journey(self):
        content = office.blocks(self.DATA, ["epics"], False, None)
        epicmap = next(v for k, v in content if k == "epicmap")
        self.assertTrue(epicmap["objective"])
        self.assertEqual(epicmap["epics"][0]["stories"][0][0], "US-1")
        epic = next(v for k, v in content if k == "epic")
        self.assertEqual([u["id"] for u in epic["journey"]], ["US-1", "US-2"])
        for u in epic["journey"]:  # only functional requirements are listed under the journey
            self.assertTrue(all(rid.startswith("FR-") for rid, _ in u["functional"]))


class DeployTest(unittest.TestCase):
    def test_credentials(self):
        with self.assertRaises(deploy.DeployError):
            deploy.clean_credentials("aws", {"access_key_id": "x"})
        with self.assertRaises(deploy.DeployError):
            deploy.clean_credentials("gcp", {})
        self.assertEqual(deploy.clean_credentials("docker", {"anything": "x"}), {})

    def test_secrets_never_shown(self):
        r = deploy.Runner(lambda t: None, ["very-secret-value"])
        self.assertEqual(r.scrub("failed for very-secret-value"), "failed for ***")

    def test_files_the_agent_must_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            self.assertEqual(len(deploy.check_files(p)), 3)
            (p / "deploy").mkdir()
            for f in ("Dockerfile", "README.md"):
                (p / "deploy" / f).write_text("x")
            (p / "deploy" / "deploy.json").write_text(json.dumps({"port": 3000, "env": {"bad name": "1"}, "secrets": []}))
            self.assertEqual(len(deploy.check_files(p)), 2)
            env, args, _ = deploy.values({"port": 8080, "env": {"STORE": "memory"}, "secrets": ["TOKEN"], "build_args": {"VITE_TOKEN": "${TOKEN}"}})
            self.assertEqual(args["VITE_TOKEN"], env["TOKEN"])
            self.assertEqual(deploy.name_for("20261221-125319-c0c0c0"), "sf-125319c0c0c0")


class MirrorTest(unittest.TestCase):
    def test_files_are_saved_and_brought_back(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            home, share = Path(a), Path(b)
            (home / "data").mkdir()
            (home / "data" / "users.json").write_text("{}")
            (home / "p" / "node_modules" / "x").mkdir(parents=True)
            (home / "p" / "node_modules" / "x" / "big.js").write_text("x")
            self.assertEqual(mirror.copy_changed(home, share, delete=True), 1)  # packages are left out
            self.assertEqual(mirror.copy_changed(home, share, delete=True), 0)  # nothing changed
            (home / "data" / "users.json").unlink()
            mirror.copy_changed(home, share, delete=True)
            self.assertFalse((share / "data" / "users.json").exists())  # removed here, removed there


class ScreensTest(unittest.TestCase):
    def test_only_the_chosen_screens(self):
        text = "# Plan\n\n## SCR-US-1\n\none\n\n## SCR-US-2\n\ntwo\n\n---\n\n## Tests\n"
        out = screens.only(text, {"SCR-US-2"})
        self.assertEqual(list(screens.sections(out)), ["SCR-US-2"])
        self.assertTrue(out.startswith("# Plan") and out.rstrip().endswith("## Tests"))


class FakeBoard:
    """Stands in for GitLab or Jira: keeps items in memory and records what the app asked for."""
    NAME = "Fake"
    NO_SPRINTS = "no board"

    def __init__(self):
        self.items, self.links, self.closed, self.n = {}, set(), set(), 0

    def existing(self, project, ids):
        return {i for i in ids if i in self.items}

    def save(self, project, w, item, parent, first):
        if first:
            self.n += 1
            item = self.n
        self.items[item] = {**w, "parent_id": parent}
        return item

    def link(self, project, pairs):
        new = {p for p in pairs if p not in self.links and p[::-1] not in self.links}
        self.links |= new
        return len(new)

    def close(self, project, item, removed=False):
        self.closed.add(item)

    def reopen(self, project, item):
        self.closed.discard(item)

    def sprints(self, project, sprints):
        return {str(s["number"]): 100 + s["number"] for s in sprints}

    def place(self, project, item, sprint, points):
        self.items[item]["sprint"], self.items[item]["points"] = sprint, points


class BoardsTest(unittest.TestCase):
    def setUp(self):
        self.items = board.work_items(REQS, None)

    def test_what_goes_to_gitlab_or_jira(self):
        want = {w["key"]: w for w in boards.wanted(REQS, self.items)}
        self.assertNotIn("PRODUCT", want)  # the board project itself is the product
        self.assertEqual((want["US-1"]["kind"], want["US-1"]["parent"]), ("story", "EPIC-1"))
        self.assertEqual(want["NFR-002"]["labels"], ["NFR"])
        self.assertEqual(want["FR-001"]["related"], ["US-1", "US-2"])
        self.assertEqual((want["TS-1"]["kind"], want["TS-1"]["parent"]), ("task", "US-1"))
        self.assertIn("Check: x", want["TEST-001"]["text"])  # the story's first acceptance criterion

    def test_send_only_what_changed_and_close_what_was_removed(self):
        fake = FakeBoard()
        state = boards.push(fake, "p", REQS, "Rooms", self.items, {})
        first = len(fake.items)
        self.assertEqual(first, len(boards.wanted(REQS, self.items)))
        us1, epic = state["ids"]["US-1"], state["ids"]["EPIC-1"]
        self.assertEqual(fake.items[us1]["parent_id"], epic)
        self.assertIn((us1, epic), fake.links)
        again = boards.push(fake, "p", REQS, "Rooms", self.items, state)
        self.assertEqual((len(fake.items), again["ids"]), (first, state["ids"]))
        fewer = {**REQS, "test_plan": REQS["test_plan"][:2]}
        state = boards.push(fake, "p", fewer, "Rooms", self.items, again)
        self.assertEqual(fake.closed, {state["ids"]["TEST-003"]})
        self.assertEqual(state["removed"], ["TEST-003"])
        state = boards.push(fake, "p", REQS, "Rooms", self.items, state)
        self.assertEqual((fake.closed, state["removed"]), (set(), []))

    def test_sprints(self):
        fake = FakeBoard()
        state = boards.push(fake, "p", REQS, "Rooms", self.items, {})
        plan = {"sprints": [{"number": 1, "start": "2027-01-04", "end": "2027-01-17", "goal": "g"}],
                "cards": [{"id": "TS-1", "sprint": 1, "points": 5}]}
        self.assertEqual(boards.push_sprints(fake, "p", plan, state["ids"])["sprints"], {"1": 101})
        self.assertEqual((fake.items[state["ids"]["TS-1"]]["sprint"], fake.items[state["ids"]["TS-1"]]["points"]), (101, 5))

    def test_sites_must_be_public_https(self):
        for bad in ("http://gitlab.com", "https://localhost", "https://127.0.0.1", "https://user:pw@gitlab.com", "https://169.254.169.254"):
            with self.assertRaises(devops.DevOpsError, msg=bad):
                boards.site_url("gitlab", bad)
        with self.assertRaises(devops.DevOpsError):
            boards.site_url("jira", "https://gitlab.com")

    def test_gitlab_reads_back_like_devops(self):
        g = boards.GitLab("https://gitlab.example", "t" * 20)
        g._pid["p"] = 7
        g.call = lambda method, url, body=None, ok404=False: [
            {"iid": 3, "title": "TS-1: x", "state": "opened", "labels": ["Task", "Doing", "Points::5"], "assignees": [{"name": "Ann", "username": "ann"}],
             "milestone": {"title": "Sprint 1"}, "closed_at": None, "updated_at": "2027-01-05T10:00:00Z", "web_url": "https://gitlab.example/p/-/issues/3"}]
        live = g.read("p", {"TS-1": 3}, {"TS-1": "task"})["TS-1"]
        self.assertEqual((live["type"], live["state"], live["points"], live["iteration"], live["assignee_email"]), ("Task", "Active", 5, "p\\Sprint 1", "ann"))
        self.assertEqual(devops.metrics({"TS-1": live}, {"sprints": [{"number": 1, "start": "2027-01-04", "end": "2027-01-17", "goal": ""}]}, date(2027, 1, 6))["points_left"], 5)


class PackageTest(unittest.TestCase):
    def test_the_stand_in_answers_from_the_contract(self):
        with tempfile.TemporaryDirectory() as d:
            project = Path(d)
            (project / "api").mkdir()
            doc = {"openapi": "3.0.3", "servers": [{"url": "/api/v1"}], "paths": {
                "/rooms/{id}": {"get": {"responses": {"200": {"content": {"application/json": {"example": {"id": "R1"}}}}}}},
                "/rooms": {"post": {"responses": {"201": {"content": {"application/json": {"example": {"ok": True}}}}}}}}}
            (project / "api" / "experience.openapi.json").write_text(json.dumps(doc), encoding="utf-8")
            js = package.stand_in_script(project)
            self.assertIn('"base": "/api/v1"', js)
            self.assertIn('"p": ["rooms", "{id}"]', js)
            self.assertIn('"s": 201', js)
            self.assertIn("window.fetch", js)

    def test_the_zip_says_what_it_cannot_do(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "index.html").write_text("x", encoding="utf-8")
            z = zipfile.ZipFile(io.BytesIO(package.zip_bytes(Path(d), "App-html")))
            self.assertEqual(sorted(z.namelist()), ["App-html/READ ME.txt", "App-html/index.html"])
            self.assertIn("no database", z.read("App-html/READ ME.txt").decode())


if __name__ == "__main__":
    unittest.main()
