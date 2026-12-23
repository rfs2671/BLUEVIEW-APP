"""WHAT A PERSON ANSWERS ABOUT THE WALLS IS WHAT EVERY SCREEN AND DOWNLOAD SAYS (independent review of PR #1134).

Real requests through server.app (tests/test_wall_confirm_routes.py harness, tests/async_fake_mongo.py) - the stored
wall rows are in the fake database, so the summary's fingerprint sees a re-read as it does in production. Only the
drawing itself is replaced: the crop route draws nothing and records which walls it was asked to draw blue.

  one result      after the last answer the summary, /wall-takeoff, the workbook and the PDF say the same length
  never stale     every stored answer collection changes the summary's fingerprint
  a No stays      no other picture's answer turns it into a Yes; identical apartments that differ are disputed
  blue = covered  a Yes covers exactly the walls its picture drew blue
  nothing lost    read = counted + open + excluded on every floor; a refused or empty drawing names its floor
  floors 10+      read as themselves
  changed number  length, type, thickness or scale: asked again, with the earlier answer
  random          readings change, several people answer, group questions form and split
Run alone: python -m pytest tests/test_walls_confirmed_everywhere.py
"""
from __future__ import annotations

import copy
import io
import random
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import openpyxl  # noqa: E402

from test_wall_confirm_routes import CO, PROJ, Harness, run  # noqa: E402
import server  # noqa: E402
from lib import plan_column_questions as cq  # noqa: E402
from lib import plan_takeoff_cache  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

_clock = [datetime(2026, 12, 23, tzinfo=timezone.utc)]


def _tiny_png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 255, 255)).save(b, "PNG")
    return b.getvalue(), 4, 4


class App(Harness):
    def __init__(self, rows=None):
        super().__init__()
        plan_takeoff_cache.CACHE.clear()
        server._WALL_CROPS.clear()
        self.read(self.rows if rows is None else rows)

    def read(self, rows):
        """A (re-)reading: the stored wall rows are replaced, as the pass replaces them."""
        _clock[0] += timedelta(seconds=1)
        self.rows = rows
        self.db["plan_walls"].docs[:] = [{**copy.deepcopy(r), "project_id": str(PROJ), "created_at": _clock[0]} for r in rows]

    async def send(self, who, method, path, **kw):
        import httpx
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=CO)
        with patch.object(server, "db", self.db):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{PROJ}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)

    def get(self, path, who="admin"):
        r = run(self.send(who, "GET", path))
        assert r.status_code == 200, (path, r.status_code, r.text[:400])
        return r

    def questions(self, who="admin"):
        return self.get("wall-questions", who).json()["questions"]

    def q(self, name, who="admin"):
        """The question that covers apartment (or 'core') `name`."""
        return next(x for x in self.questions(who) if name in [c["name"] for c in x["covers"]])

    def answer(self, who, question, value):
        return run(self.send(who, "POST", f"wall-questions/{question['id']}/answer",
                             json={"answer": value, "geometry_hash": question["geometry_hash"], "rev": question["rev"],
                                   "evidence_hash": question["evidence_hash"]}))

    def stored(self, name):
        return next((d for d in self.db[wc.COLLECTION].docs if d["name"] == name), None)

    def blue(self, question, who="admin"):
        """The wall ids the question's picture draws blue (the crop route's own render calls)."""
        drawn = []

        def fake_render(page, unit, others, **kw):
            drawn.extend(pc["id"] for pc in unit["pieces"])
            return _tiny_png()

        async def pdf(*a, **k):
            return "x.pdf"

        async def items(*a, **k):
            return [], {}, {}

        class Page:
            def close(self):
                pass
        server._WALL_CROPS.clear()
        with patch.object(wc, "render_crop", fake_render), patch.object(server, "_spot_pdf", pdf), \
                patch.object(server, "_spot_current_items", items), \
                patch("lib.plan_page.open_page", lambda *a, **k: Page()):
            self.get(f"wall-questions/{question['id']}/crop", who)
        return set(drawn)

    # ── the three places a total is read ──
    def screen(self):
        return self.get("wall-takeoff").json()["floors"]

    def summary(self):
        return (self.get("takeoff-summary").json().get("walls") or {}).get("floors") or []

    def workbook(self):
        return openpyxl.load_workbook(io.BytesIO(self.get("takeoff.xlsx").content), data_only=True)

    def pdf(self):
        seen = []

        class HTML:
            def __init__(self, string):
                seen.append(string)

            def write_pdf(self):
                return b"%PDF"
        with patch.dict(sys.modules, {"weasyprint": types.SimpleNamespace(HTML=HTML)}):
            self.get("takeoff.pdf")
        return seen[0]


def walls_sheet(wb):
    """({sheet number: wall length or None}, [piece rows]) of the workbook's 'Walls by floor'."""
    if "Walls by floor" not in wb.sheetnames:
        return {}, []
    rows = [[c for c in r] for r in wb["Walls by floor"].iter_rows(values_only=True)]
    totals, pieces, mode = {}, [], None
    for r in rows:
        if r[0] == "Floor":
            mode = "pieces" if r[2] == "What" else "floors"
            continue
        if mode == "floors" and r[0]:
            totals[r[1]] = r[2]
        elif mode == "pieces" and r[0]:
            pieces.append(r)
    return totals, pieces


def detail_wall_lf(wb):
    """{sheet: feet} of the detailed wall sheet's gross lines, furring left out."""
    out = {}
    name = next((n for n in wb.sheetnames if n.startswith("Details") and n.endswith(" Walls")), None)
    if name is None:
        return out
    for r in wb[name].iter_rows(values_only=True):
        item, _det, basis, _lvl, sheet, _track, qty = list(r[:7])
        if str(basis).startswith("Gross LF") and "furring" not in str(item).lower() and "too thin" not in str(item):
            out[sheet] = round(out.get(sheet, 0.0) + float(qty or 0), 2)
    return out


class OneResult(unittest.TestCase):
    def test_after_the_last_answer_screen_summary_workbook_and_pdf_say_the_new_length(self):
        h = App()
        before = {f["name"]: f["status"] for f in h.summary()}
        self.assertEqual(set(before.values()), {"not_finished"})
        while True:
            left = [q for q in h.questions() if q["answer"] != "yes"]
            if not left:
                break
            self.assertEqual(h.answer("admin", left[0], "yes").status_code, 200)
        screen = {f["sheet"]: f["lf_total"] for f in h.screen()}
        self.assertEqual(screen, {"A-15": 117.0, "A-18": 100.0})
        summary = {f["name"]: (f["status"], f["lf_total"]) for f in h.summary()}
        self.assertEqual(summary, {"2nd floor": ("confirmed", 117.0),
                                   "floors 5, 6 and 7 (typical plan)": ("confirmed", 100.0)})
        line = next(f["line"] for f in h.summary() if f["name"] == "2nd floor")
        self.assertIn("117.0 LF", line)
        self.assertIn("Confirmed by Admin", line)
        wb = h.workbook()
        self.assertEqual(walls_sheet(wb)[0], screen)
        # (the 5 ft wall with no type at all is in the floor's length; the per-type lines say it apart, as they always did)
        self.assertEqual(detail_wall_lf(wb), {"A-15": 112.0, "A-18": 100.0})
        first = "\n".join(str(c) for r in wb["What to order"].iter_rows(values_only=True) for c in r if c)
        self.assertIn("117", first + str([list(r) for r in wb["By floor"].iter_rows(values_only=True)]) + str(screen))
        self.assertIn("117.0 LF", h.pdf())


class TheModelReadsTheSameResult(unittest.TestCase):
    def test_a_confirmed_wall_reaches_the_3d_rows(self):
        from lib import plan_model3d
        from lib.plan_walls import wall_lf
        h = App()
        for q in h.questions():
            h.answer("admin", q, "yes")
        given = []

        def build(**kw):
            given.append(kw)
            return {}
        with patch.object(server, "db", h.db), patch.object(plan_model3d, "build_all", build):
            run(server._model3d_build(str(PROJ)))
        walls = [r for r in given[0]["wall_rows"] if (r.get("payload") or {}).get("kind") == "wall"]
        solid = [r for r in walls if r["status"] in ("typed", "untyped")]
        self.assertAlmostEqual(sum(wall_lf(r["payload"]) for r in solid), sum(f["counted_lf"] for f in h.screen()), delta=0.05)
        self.assertEqual([r for r in walls if r["status"] == "unproven"], [])
        self.assertIn("Admin", " ".join(str(r["payload"].get("confirmed_by")) for r in solid))


class NeverStale(unittest.TestCase):
    def test_every_stored_answer_collection_changes_the_fingerprint(self):
        from lib import plan_deck_height, plan_spot_questions
        colls = (plan_spot_questions.COLLECTION, plan_deck_height.COLLECTION, wc.COLLECTION, cq.COLLECTION)
        h = App()
        with patch.object(server, "db", h.db):
            for coll in colls:
                a = run(server._takeoff_summary_fingerprint(str(PROJ)))
                h.db[coll].docs.append({"_id": f"x-{coll}", "project_id": str(PROJ), "question_id": "q", "answer": "yes"})
                b = run(server._takeoff_summary_fingerprint(str(PROJ)))
                self.assertNotEqual(a, b, coll)
                h.db[coll].docs[-1]["answer"] = "no"
                self.assertNotEqual(b, run(server._takeoff_summary_fingerprint(str(PROJ))), coll)

    def test_the_summary_is_rebuilt_after_an_answer(self):
        h = App()
        a = h.summary()
        h.answer("admin", h.q("2A"), "no")
        self.assertNotEqual(a, h.summary())


def grouped_rows(a_lf=10.0, b_lf=10.0, extra=()):
    """2A and 2B print the same room and, at equal lengths, the same walls."""
    o = F.oracle(15, [(["2A"], 100, 100), (["2B"], 700, 100)])
    o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 110, "y": 130, "value": 100.0},
                                  {"name": "BEDROOM", "x": 710, "y": 130, "value": 100.0}]
    a = F.wall(15, 90, 90, lf=a_lf, measured="P1", w=40.0 if a_lf == b_lf else 25.0)
    b = F.wall(15, 690, 90, lf=b_lf, measured="P1")
    a["_id"], b["_id"] = "wa", "wb"
    return [o, a, b, *extra]


class ANoStays(unittest.TestCase):
    def reread_to_identical(self):
        h = App(grouped_rows(a_lf=20.0))
        self.assertEqual(h.answer("pm_full", h.q("2B"), "no").status_code, 200)
        h.read(grouped_rows())
        return h

    def test_a_yes_on_another_apartments_picture_never_overwrites_a_no(self):
        h = self.reread_to_identical()
        q = h.q("2A")
        self.assertNotIn("2B", [c["name"] for c in q["covers"]])
        self.assertIn("said No", q.get("callout", ""))
        self.assertEqual(h.answer("admin", q, "yes").status_code, 200)
        self.assertEqual(h.stored("2B")["answer"], "no")
        self.assertEqual(h.stored("2B")["answered_by_name"], "Pm_Full")

    def test_identical_apartments_that_differ_are_a_dispute_and_neither_counts(self):
        h = self.reread_to_identical()
        h.answer("admin", h.q("2A"), "yes")
        q = h.q("2A")
        self.assertEqual(sorted(c["name"] for c in q["covers"]), ["2A", "2B"])
        self.assertEqual({c["state"] for c in q["covers"]}, {"disputed"})
        for words in ("Admin", "Pm_Full", "said Yes", "said No"):
            self.assertIn(words, q.get("callout", ""))
        self.assertEqual(h.blue(q), {"wa#0", "wb#0"})                       # both pictures
        f = h.screen()[0]
        self.assertEqual((f["status"], f["lf_total"], f["counted_lf"]), ("not_finished", None, 0.0))
        # somebody settles it, on the screen that shows both
        self.assertEqual(h.answer("pm_assigned", q, "yes").status_code, 200)
        self.assertEqual(h.screen()[0]["lf_total"], 20.0)
        history = [(e["answered_by_name"], e["answer"]) for e in h.stored("2B")["history"]]
        self.assertIn(("Pm_Full", "no"), history)

    def test_a_direct_yes_after_a_no_needs_a_screen_that_shows_the_no_and_keeps_both(self):
        h = App(grouped_rows())
        stale = h.q("2A", "admin")
        h.answer("pm_full", h.q("2A"), "no")
        self.assertEqual(h.answer("admin", stale, "yes").status_code, 409)
        fresh = h.q("2A")
        self.assertIn("Pm_Full (Project Manager) said No", fresh.get("callout", ""))
        self.assertEqual(h.answer("admin", fresh, "yes").status_code, 200)
        d = h.stored("2A")
        self.assertEqual((d["answer"], [(e["answered_by_name"], e["answer"]) for e in d["history"]]),
                         ("yes", [("Pm_Full", "no")]))


def corridor_rows():
    """2A and 2B are identical; 2A's wall also bounds the corridor; the core has an outer wall of its own."""
    o = F.oracle(15, [(["2A"], 100, 100), (["2B"], 700, 100)])
    o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 110, "y": 120, "value": 100.0},
                                  {"name": "BEDROOM", "x": 710, "y": 120, "value": 100.0},
                                  {"name": "CORRIDOR", "x": 110, "y": 60, "value": 50.0}]
    a, b, c = F.wall(15, 90, 90, lf=30.0, measured="P1"), F.wall(15, 690, 90, lf=30.0, measured="P1"), \
        F.wall(15, 1500, 90, lf=50.0, thick=12.0, measured="W1")
    a["payload"]["looks"] = [[["BEDROOM", 110, 120], ["CORRIDOR", 110, 60]]]
    b["payload"]["looks"] = [[["BEDROOM", 710, 120], []]]
    a["_id"], b["_id"], c["_id"] = "wa", "wb", "wc"
    return [o, a, b, c]


class BlueIsCovered(unittest.TestCase):
    def test_a_yes_covers_exactly_what_its_picture_draws_blue(self):
        for rows in (corridor_rows(), grouped_rows(), F.rows()):
            for q0 in App(copy.deepcopy(rows)).questions():
                h = App(copy.deepcopy(rows))
                q = next(x for x in h.questions() if x["id"] == q0["id"])
                blue = h.blue(q)
                units = {u["id"]: u for u in wc.questions(h.db["plan_walls"].docs, {})["units"]}
                self.assertEqual(h.answer("admin", q, "yes").status_code, 200)
                covered = {pc["id"] for d in h.db[wc.COLLECTION].docs for pc in units[d["question_id"]]["pieces"]}
                self.assertEqual(covered, blue, q["title"])


class NothingVanishes(unittest.TestCase):
    def rows(self):
        o = F.oracle(15, [(["2A"], 100, 100)])
        o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 200, "y": 104, "value": 100.0}]
        o["payload"]["pt_per_in"] = 1.125
        under_label_proven = F.wall(15, 190, 90, status="typed", lf=15.0, wtype="P1")
        under_label_unproven = F.wall(15, 190, 108, status="unproven", lf=4.0, measured="P1")
        window = F.wall(15, 400, 90, status="window", lf=0.7, thick=7.0)
        plain = F.wall(15, 90, 300, status="typed", lf=12.0, wtype="P1")
        refused = {"_id": "r1", "file_id": "F", "file_hash": "H", "page_id": "pg16", "page_number": 16, "sheet_number": "A-16",
                   "sheet_title": "PROPOSED 3RD FLOOR PLAN", "record_type": "wall", "status": "refused", "ordinal": 0,
                   "payload": {"kind": "refused_viewport", "viewport": "PLAN", "why": "scale not verified"}}
        empty = F.oracle(18, [(["5A"], 100, 100)])
        empty["sheet_title"] = "PROPOSED 5TH-7TH FLOOR PLAN"
        return [o, under_label_proven, under_label_unproven, window, plain, refused, empty]

    def test_every_piece_is_listed_and_every_floor_is_named(self):
        h = App(self.rows())
        floors = {f["sheet"]: f for f in h.screen()}
        self.assertEqual(set(floors), {"A-15", "A-16", "A-18"})
        for f in floors.values():
            self.assertAlmostEqual(f["read_lf"], f["counted_lf"] + f["open_lf"] + f["excluded_lf"], delta=0.01)
        f = floors["A-15"]
        self.assertAlmostEqual(f["read_lf"], 15.0 + 4.0 + 0.7 + 12.0, delta=0.01)
        self.assertEqual(f["lf_total"], 27.0)                               # the proven wall under the label counts
        self.assertEqual(sorted((round(e["lf"], 1), e["why"][:10]) for e in f["excluded"]),
                         [(0.7, "a window f"), (4.0, "its band r")])
        self.assertEqual([e for e in f["counted"] if e.get("check")][0]["lf"], 15.0)
        for sheet, floor in (("A-16", "3rd floor"), ("A-18", "floors 5, 6 and 7 (typical plan)")):
            self.assertEqual((floors[sheet]["name"], floors[sheet]["status"]), (floor, "not_finished"))
            self.assertTrue(floors[sheet]["reason"])
        wb = h.workbook()
        totals, pieces = walls_sheet(wb)
        self.assertEqual(totals, {"A-15": 27.0, "A-16": None, "A-18": None})
        self.assertEqual(sorted(p[3] for p in pieces if p[2] == "left out"), [0.7, 4.0])
        self.assertEqual(detail_wall_lf(wb), {"A-15": 27.0})
        page = h.pdf()
        self.assertIn("scale not verified", page)
        self.assertIn("a window frame", page)
        summ = {f["name"]: f for f in h.summary()}
        self.assertEqual(len(summ["2nd floor"]["excluded"]), 2)


class FloorsTenAndAbove(unittest.TestCase):
    def test_apartments_and_titles_above_nine_are_not_floor_one(self):
        o = F.oracle(18, [(["10A", "11A", "12A"], 100, 100)])
        w = F.wall(18, 90, 90, lf=40.0, measured="P1")
        w["sheet_title"] = o["sheet_title"] = "10TH-12TH FLOOR PLAN"
        h = App([o, w])
        q = h.questions()[0]
        self.assertEqual((q["floors"], q["typical"]), ([10, 11, 12], True))
        h.answer("admin", q, "yes")
        self.assertEqual(h.screen()[0]["floors"], [10, 11, 12])
        self.assertEqual(h.screen()[0]["name"], "floors 10, 11 and 12 (typical plan)")

    def test_a_single_high_floor_by_name_alone(self):
        o = F.oracle(15, [(["12B"], 100, 100)])
        w = F.wall(15, 90, 90, lf=40.0, measured="P1")
        w["sheet_title"], w["payload"]["floor"] = "FLOOR PLAN", None
        h = App([o, w])
        self.assertEqual(h.questions()[0]["floors"], [12])
        self.assertEqual(wc._floors_of(["101", "1203", "3M", "PH1"]), [1, 12, 3])


class AChangedNumberAsksAgain(unittest.TestCase):
    def test_length_type_thickness_or_scale(self):
        changes = {"carried from a column face": {"lf_on_column_faces": 7.0}, "length": {"lf": 21.0},
                   "type": {"measured_type": "P2"}, "thickness": {"thick_in": 6.0}, "scale": {"scale_text": '1/4" = 1\'-0"'}}
        for what, change in changes.items():
            rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, lf=20.0, measured="P1")]
            h = App(rows)
            h.answer("admin", h.questions()[0], "yes")
            self.assertEqual(h.screen()[0]["lf_total"], 20.0, what)
            again = copy.deepcopy(rows)
            again[1]["payload"].update(change)
            h.read(again)
            q = h.questions()[0]
            self.assertEqual((q["answer"], q["stale"]), (None, True), what)
            self.assertIn("Admin (Admin) said Yes", q.get("callout", ""), what)
            self.assertIn("20.0 ft", q.get("callout", ""), what)
            self.assertEqual(h.screen()[0]["status"], "not_finished", what)


class RandomSequences(unittest.TestCase):
    """Readings change, three people answer, group questions form and split."""

    PEOPLE = ("admin", "pm_full", "pm_assigned")

    def reading(self, rng, state):
        rows = []
        for page, names in ((15, ("2A", "2B", "2C")), (18, ("5A", "5B"))):
            o = F.oracle(page, [([n], 100 + 600 * i, 100) for i, n in enumerate(names)])
            o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 110 + 600 * i, "y": 130, "value": 100.0} for i in range(len(names))]
            o["payload"]["pt_per_in"] = 1.125
            rows.append(o)
            for i, n in enumerate(names):
                for k, (lf, status) in enumerate(state[n]):
                    w = F.wall(page, 90 + 600 * i, 90 + 60 * k, status=status, lf=lf, measured="P1",
                               wtype="P1" if status == "typed" else None, w=80.0)
                    w["_id"] = f"w-{n}-{k}"
                    rows.append(w)
            outer = F.wall(page, 2500, 90, lf=50.0, thick=12.0, measured="W1")
            outer["_id"] = f"outer-{page}"
            rows.append(outer)
        return rows

    def new_state(self, rng):
        return [(rng.choice([10.0, 10.0, 12.0]), "unproven")] + \
            ([(8.0, rng.choice(["typed", "unproven", "window"]))] if rng.random() < 0.4 else [])

    def check(self, h, ever_no, where):
        screen = h.screen()
        for f in screen:
            self.assertAlmostEqual(f["read_lf"], f["counted_lf"] + f["open_lf"] + f["excluded_lf"], delta=0.01, msg=where)
        summ = h.summary()
        self.assertEqual([(f["name"], f["status"], f["lf_total"]) for f in summ],
                         [(f["name"], f["status"], f["lf_total"]) for f in screen], where)
        wb = h.workbook()
        self.assertEqual(walls_sheet(wb)[0], {f["sheet"]: f["lf_total"] for f in screen}, where)
        detail = detail_wall_lf(wb)
        for f in screen:
            self.assertAlmostEqual(detail.get(f["sheet"], 0.0), f["counted_lf"], delta=0.05, msg=(where, f["sheet"]))
        now_no = {(d["question_id"], e["answered_by_name"], str(e["answered_at"]))
                  for d in h.db[wc.COLLECTION].docs for e in [d, *d.get("history", [])] if e.get("answer") == "no"}
        self.assertEqual(ever_no - now_no, set(), where)
        return now_no

    def test_random(self):
        seen = {"grouped": 0, "disputed": 0, "no": 0, "finished": 0}
        for seed in range(10):
            rng = random.Random(seed)
            state = {n: self.new_state(rng) for n in ("2A", "2B", "2C", "5A", "5B")}
            h = App(self.reading(rng, state))
            ever_no: set = set()
            for step in range(14):
                where = (seed, step)
                if rng.random() < 0.25:
                    n = rng.choice(list(state))
                    state[n] = self.new_state(rng) if rng.random() < 0.5 else copy.deepcopy(state[rng.choice(["2A", "5A"])])
                    h.read(self.reading(rng, state))
                else:
                    qs = h.questions()
                    open_ = [q for q in qs if q["answer"] is None] or qs
                    q = rng.choice(open_ if rng.random() < 0.7 else qs)
                    who = rng.choice(self.PEOPLE)
                    value = rng.choice(["yes", "yes", "yes", "no", "not_sure"])
                    seen["grouped"] += len(q["covers"]) > 1
                    seen["disputed"] += bool(q.get("disputed"))
                    blue = h.blue(q, who)
                    units = {u["id"]: u for u in wc.questions(h.db["plan_walls"].docs, {})["units"]}
                    before = {d["question_id"]: copy.deepcopy(d) for d in h.db[wc.COLLECTION].docs}
                    self.assertEqual(h.answer(who, q, value).status_code, 200, where)
                    wrote = [d for d in h.db[wc.COLLECTION].docs if before.get(d["question_id"]) != d]
                    covered = {pc["id"] for d in wrote for pc in units[d["question_id"]]["pieces"]}
                    self.assertEqual(covered, blue, (where, q["title"]))
                    seen["no"] += value == "no"
                    for d in wrote:                 # a No is replaced only from a screen that named who said it
                        old = before.get(d["question_id"])
                        if old and old["answer"] == "no" and value != "no":
                            self.assertIn("said No", q.get("callout", ""), where)
                ever_no = self.check(h, ever_no, where)
                seen["finished"] += sum(f["status"] == "confirmed" for f in h.screen())
        self.assertTrue(all(seen.values()), seen)


if __name__ == "__main__":
    unittest.main()
