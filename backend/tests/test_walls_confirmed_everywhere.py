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
  typical floors  counted once per named floor, on the order, by floor, in the details totals and in the 3D
  floor sources   the title's floors and the stamped floors disagree: asked, never picked
  partial         "Not finished. At least N" while any floor is unfinished, naming it and why
  a No stands     a re-read that proves the same walls makes a dispute, never a silent Yes
  identity        all lines of Takeoff = every floor's length x its floors = screen = summary = PDF = 3D
Run alone: python -m pytest tests/test_walls_confirmed_everywhere.py
"""
from __future__ import annotations

import copy
import io
import random
import re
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


def _today():
    """The day an answer given in this run is stamped with, as the product writes it (the answers are given now, not on a fixed day)."""
    return wc._when(datetime.now(timezone.utc))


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
        # (the card about the corridor of several plans: a yes names the picture of every plan that was up, a no the plan it is about, here the first)
        keys = [p["key"] for p in question.get("plans") or [] if question["unit"] == "core"]
        more = {} if not keys or value == "not_sure" else {"plans": [{"plan": p["key"], "picture": p["picture"]} for p in question["plans"]]} if value == "yes" else {"marks": [{"plan": keys[0]}]}
        return run(self.send(who, "POST", f"wall-questions/{question['id']}/answer",
                             json={"answer": value, "geometry_hash": question["geometry_hash"], "rev": question["rev"],
                                   "evidence_hash": question["evidence_hash"], **more}))

    def stored(self, name):
        return next((d for d in self.db[wc.COLLECTION].docs if d["name"] == name), None)

    def blue(self, question, who="admin", plan=0):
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
            self.get(f"wall-questions/{question['id']}/crop?plan={plan}", who)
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


def finished_words(how):
    """The "How we know" of a line whose number is whole: read by the app, checked by a person, or partly."""
    return str(how).startswith(("Read from the drawings", "Checked by "))


def number(v):
    """A cell of the order sheets: 117, "at least 12", "12 so far, not settled", "1,234.50", None / "not finished" / "not counted" (0)."""
    if v is None or v in ("not finished", "not counted"):
        return 0.0
    return float(str(v).replace("at least ", "").replace(" so far, not settled", "").replace(",", ""))


def sheet_rows(wb, name):
    """{item: [cells]} of the walls rows of 'Takeoff' or 'By floor' (the columns, under "#head")."""
    out = {}
    for r in wb[name].iter_rows(values_only=True):
        if r and r[0] == "Item":
            out["#head"] = list(r)
        elif r and str(r[0]).endswith("(length)"):
            out[str(r[0]).replace(" (at least)", "")] = list(r)
    return out


def model_wall_lf(h):
    """Feet of wall standing in the 3D's input rows, every level a row stands on."""
    from lib import plan_model3d
    from lib.plan_walls import wall_lf
    given = []
    with patch.object(server, "db", h.db), patch.object(plan_model3d, "build_all", lambda **kw: given.append(kw) or {}):
        run(server._model3d_build(str(PROJ)))
    total = 0.0
    for r in given[0]["wall_rows"]:
        p = r.get("payload") or {}
        if p.get("kind") == "wall" and r["status"] in ("typed", "untyped") and p.get("wall_type") != "furring":
            total += wall_lf(p) * len(plan_model3d._levels_of(r))
    return total


def identity(t, h, where=None):
    """ALL THE LINES OF WHAT TO ORDER = THE SUM OVER NAMED FLOORS OF THE FLOOR LENGTHS = SCREEN = SUMMARY = PDF = 3D.
    Returns that number."""
    screen = h.screen()
    want = 0.0
    for f in screen:
        by = {}
        for e in f["counted"]:
            by[e["type"]] = by.get(e["type"], 0.0) + e["lf"]
        length = sum(round(v, 2) for k, v in by.items() if k != "furring")
        if f["lf_total"] is not None:
            t.assertAlmostEqual(f["lf_total"], length, delta=0.005, msg=where)
        want += length * (len(f["floors"]) or 1)
    finished = all(f["status"] != "not_finished" for f in screen)
    wb = h.workbook()
    order = sheet_rows(wb, "Takeoff")
    order.pop("#head", None)
    types = sum(number(r[1]) for k, r in order.items() if k.startswith(("Wall type ", "Type not shown")))
    # the framed walls, and the walls with no type on their own line: together, everything read (no concrete here)
    total = sum(number(order[k][1]) for k in ("Framed walls (length)", "Type not shown (length)") if k in order)
    by_floor = sheet_rows(wb, "By floor")
    head = by_floor.pop("#head")
    # no framed wall found yet: no line of feet, and the order page says "none counted yet" instead
    none_yet = [r for r in wb["Takeoff"].values if r and r[0] == "Framed walls: none counted yet" and r[1] is None]
    n = len([x for x in head if x])
    row = list(by_floor.get("Framed walls (length)") or ["Framed walls (length)"] + [0] * (n - 1))
    if "Type not shown (length)" in by_floor:
        other = by_floor["Type not shown (length)"]
        for col in range(1, len(row)):
            if isinstance(row[col], (int, float, str)) and col < len([x for x in head if x]):
                row[col] = number(row[col]) + number(other[col])
    n = len([x for x in head if x])
    floors = sum(number(v) for v in row[1:n - 1])
    for col in range(1, n):        # type by type, floor by floor, typed + not shown = framed + not shown
        t.assertAlmostEqual(sum(number(r[col]) for k, r in by_floor.items() if k.startswith(("Wall type ", "Type not shown"))),
                            number(row[col]), delta=0.05, msg=(where, head[col]))
    got = {"types": types, "total": total, "by floor": floors, "by floor, building": number(row[n - 1])}
    summ = h.get("takeoff-summary").json()["walls"]["building"]
    got["summary"] = sum(b["lf"] for b in summ.values())
    got["screen"] = sum(b["lf"] for b in h.get("wall-takeoff").json()["building"].values())
    page = h.pdf()
    cell = re.search(r"<td[^>]*>Framed walls \(length\)(?: \(at least\))?</td><td class='n'>([\d,.]+)", page)
    other = re.search(r"<td[^>]*>Type not shown \(length\)(?: \(at least\))?</td><td class='n'>([\d,.]+)", page)
    got["pdf"] = (number(cell.group(1)) if cell else 0.0) + (number(other.group(1)) if other else 0.0)
    got["3d"] = model_wall_lf(h)
    for k, v in got.items():
        t.assertAlmostEqual(v, want, delta=0.05, msg=(where, k, got, want))
    # "Count sure?" says yes exactly when every floor is finished
    if "Framed walls (length)" not in order:
        t.assertFalse(finished and none_yet, where)
        t.assertTrue(finished or none_yet, (where, "no framed line and no 'none counted yet'"))
    sure = str(order["Framed walls (length)"][3]) if "Framed walls (length)" in order else \
        "Not finished. At least " + str(none_yet[-1][3] if none_yet else "") if not finished else "Read from the drawings"
    t.assertEqual(finished_words(sure), finished, (where, sure))
    t.assertEqual(all(b["finished"] for b in summ.values()), finished, where)
    if not finished:
        doubt = any(b.get("doubt") for b in h.get("wall-takeoff").json()["building"].values())      # (a No whose meaning nobody knows)
        t.assertRegex(sure, r"^Not finished\. " + (r"[\d,.]+ feet counted so far, not settled: " if doubt and not none_yet else "At least "), (where, sure))
        for f in screen:
            if f["status"] == "not_finished":
                t.assertIn(f["name"], sure, where)
    # a number of the Details sheets that is not this one is explained, in feet
    # (a plan titled for several floors has a line there for EACH floor it names, so the lines are simply added)
    detail = 0.0
    for name in wb.sheetnames:
        if name.startswith("Details") and name.endswith(" Walls"):
            for r in wb[name].iter_rows(values_only=True):
                item, basis, qty = str(r[0]), str(r[2]), r[6]
                if basis.startswith("Gross LF") and "furring" not in item.lower() and "too thin" not in item:
                    detail += float(qty or 0)
    if abs(detail - want) > 0.05:
        t.assertRegex(str(wb["Takeoff"].values and [c for r in wb["Takeoff"].values for c in r]),
                      r"Details wall sheets add up to [\d,.]+ feet", where)
    return want


class TypicalFloors(unittest.TestCase):
    def finish(self, h):
        while True:
            left = [q for q in h.questions() if q["answer"] != "yes"]
            if not left:
                return
            self.assertEqual(h.answer("admin", left[0], "yes").status_code, 200)

    def test_counted_once_per_named_floor_with_and_without_the_stamp(self):
        for stamped in (True, False):
            h = App(F.rows(stamped=stamped))
            self.finish(h)
            wb = h.workbook()
            order, by_floor = sheet_rows(wb, "Takeoff"), sheet_rows(wb, "By floor")
            self.assertEqual(order["Wall type W1 (length)"][1], 50 + 60 * 3, stamped)
            self.assertEqual(order["Wall type P1A (length)"][1], 42 + 40 * 3, stamped)
            self.assertEqual([x.split(" - ")[0] for x in by_floor["#head"] if x][1:-1],
                             ["Floor 2", "Floor 5", "Floor 6", "Floor 7"], stamped)
            self.assertEqual(identity(self, h, stamped), 117 + 100 * 3)
            totals = [r for n in wb.sheetnames if n.startswith("Details") and n.endswith("Totals")
                      for r in wb[n].values if r and "Wall type W1" in r]
            if totals:
                self.assertIn(230, totals[0])

    def test_the_title_and_the_stamp_disagree_it_is_asked_and_neither_is_picked(self):
        for value, floors in (("yes", [5, 6, 7]), ("no", [5, 6])):
            h = App(F.stamp(F.rows(stamped=False), floors=("5", "6")))
            q = next(x for x in h.questions() if x["unit"] == "floors")
            for words in ("floors 5, 6 and 7", "floors 5 and 6"):
                self.assertIn(words, q["question"])
            self.assertEqual((q["buttons"]["yes"], q["buttons"]["no"]), ("Floors 5, 6 and 7", "Floors 5 and 6"))
            for other in [x for x in h.questions() if x["unit"] != "floors"]:
                h.answer("admin", h.q(other["covers"][0]["name"]), "yes")
            f = h.screen()[1]
            self.assertEqual((f["status"], f["lf_total"], f["floors"]), ("not_finished", None, [5, 6]))
            self.assertIn("which floors: waiting for an answer", f["why_not"])
            identity(self, h, "unsettled")
            self.assertTrue(h.blue(q))
            q = next(x for x in h.questions() if x["unit"] == "floors")
            self.assertEqual(h.answer("admin", q, value).status_code, 200)
            self.assertEqual(h.screen()[1]["floors"], floors)
            self.assertEqual(h.screen()[1]["status"], "confirmed")
            self.assertEqual(identity(self, h, value), 117 + 100 * len(floors))


class PartialNumbers(unittest.TestCase):
    def test_no_at_least_names_the_floor_and_the_true_reason(self):
        h = App()
        wb = h.workbook()
        rows = sheet_rows(wb, "Takeoff")
        for k, r in rows.items():
            if k != "#head":
                self.assertTrue(str(r[3]).startswith("Not finished. At least "), (k, r))
                self.assertIn("2nd floor (waiting for an answer: 2 of 3)", r[3])
        page = h.pdf()
        self.assertIn("Not finished. At least", page)
        said = str([c for r in wb["Takeoff"].values for c in r]) + page
        self.assertNotIn("the wall type is not marked on the drawing", said)


class ANoStands(unittest.TestCase):
    def proven(self, rows):
        again = copy.deepcopy(rows)
        again[1]["status"] = "typed"
        again[1]["payload"].update({"wall_type": "P1", "measured_type": "P1"})
        return again

    def test_a_reread_that_proves_the_same_walls_is_a_dispute(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, lf=20.0, measured="P1")]
        for name, change in (("same walls", {}), ("viewport renamed", {"viewport": "PLAN 2"})):
            h = App(copy.deepcopy(rows))
            self.assertEqual(h.answer("pm_full", h.questions()[0], "no").status_code, 200)
            old = h.questions()[0]
            again = self.proven(rows)
            for r in again:
                r["payload"].update(change)
            h.read(again)
            f = h.screen()[0]
            # (a No never hides a wall the drawings prove: 2026-12-31)
            self.assertEqual((f["status"], f["lf_total"], f["counted_lf"]), ("not_finished", None, 20.0), name)
            qs = h.questions()
            self.assertEqual(len(qs), 1, name)
            self.assertIn(f"Pm_Full (Project Manager) said No on {_today()}: walls are missing or wrong", qs[0].get("callout", ""), name)
            self.assertNotIn("app has read these walls anew", "".join(qs[0]["callout"]), name)     # they are the walls of that day
            self.assertEqual(h.answer("admin", old, "yes").status_code, 409, name)     # proof status is evidence
            identity(self, h, name)
            told = str([c for r in h.workbook()["Takeoff"].values for c in r if c])
            self.assertIn("that walls are missing or wrong", told, name)
            self.assertNotIn("not asked", "".join(told), name)     # it IS asked
            self.assertEqual(h.answer("admin", qs[0], "yes").status_code, 200, name)
            f = h.screen()[0]
            self.assertEqual((f["status"], f["lf_total"]), ("confirmed", 20.0), name)
            line = h.summary()[0]["line"]
            self.assertIn(f"Confirmed by Admin (Admin) on {_today()}; Pm_Full (Project Manager) said No on {_today()}", line, name)
            identity(self, h, name)

    def test_the_proof_status_alone_makes_an_old_screen_stale(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, lf=20.0, measured="P1"),
                F.wall(15, 90, 150, lf=10.0, measured="P1")]
        h = App(copy.deepcopy(rows))
        old = h.questions()[0]
        h.read(self.proven(rows))
        self.assertEqual(h.answer("admin", old, "yes").status_code, 409)

    def test_settled_by_a_yes_the_floor_line_still_says_the_no(self):
        h = App(grouped_rows())
        h.answer("pm_full", h.q("2A"), "no")
        h.answer("admin", h.q("2A"), "yes")
        for q in h.questions():
            if q["answer"] != "yes":
                h.answer("admin", q, "yes")
        self.assertIn(f"Pm_Full (Project Manager) said No on {_today()}", h.summary()[0]["line"])
        self.assertIn("Pm_Full (Project Manager) said No", h.pdf())


class FloorLengthOnTheOrder(unittest.TestCase):
    def test_typed_and_not_shown_add_up_to_the_floor_and_to_the_building(self):
        h = App()
        for q in h.questions():
            h.answer("admin", q, "yes")
        wb = h.workbook()
        order, by_floor = sheet_rows(wb, "Takeoff"), sheet_rows(wb, "By floor")
        self.assertEqual(order["Type not shown (length)"][1], 5)
        self.assertEqual(order["Framed walls (length)"][1], 412)
        self.assertEqual([number(v) for v in by_floor["Framed walls (length)"][1:6]], [112, 100, 100, 100, 412])
        said = str([c for r in wb["Takeoff"].values for c in r])
        # the framed wall with no type is listed on Details - Walls too: the sheets leave nothing out
        self.assertNotIn("leave out 5 feet", said)

    def test_please_check_is_on_what_to_order(self):
        for how in ("a room label", "a column body"):
            o = F.oracle(15, [(["2A"], 100, 100)])
            o["payload"]["pt_per_in"] = 1.125
            w = F.wall(15, 190, 90, status="typed", lf=15.0, wtype="P1")
            if how == "a room label":
                o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 200, "y": 92, "value": 100.0}]
            else:
                o["payload"]["columns"] = [[188, 88, 232, 96]]
            h = App([o, w])
            said = str([c for r in h.workbook()["Takeoff"].values for c in r])
            self.assertIn("Please check 15 feet", said, how)
            self.assertIn("Please check 15 feet", h.pdf(), how)


class Identity(unittest.TestCase):
    """Random answers, typical plans (stamped and not), walls with no type, disputes and re-reads."""

    def reading(self, state, stamped):
        rows = []
        for page, names in ((15, ("2A", "2B")), (18, ("5A", "5B"))):
            o = F.oracle(page, [([n], 100 + 600 * i, 100) for i, n in enumerate(names)])
            o["payload"]["room_marks"] = [{"name": "BEDROOM", "x": 110 + 600 * i, "y": 130, "value": 100.0} for i in range(2)]
            o["payload"]["pt_per_in"] = 1.125
            rows.append(o)
            for i, n in enumerate(names):
                for k, (lf, status, kind) in enumerate(state[n]):
                    w = F.wall(page, 90 + 600 * i, 90 + 60 * k, status=status, lf=lf, w=80.0,
                               measured=None if kind is None else "P1", wtype="P1" if status == "typed" else None)
                    w["_id"] = f"w-{n}-{k}"
                    rows.append(w)
            outer = F.wall(page, 2500, 90, lf=50.0, thick=12.0, measured="W1")
            outer["_id"] = f"outer-{page}"
            rows.append(outer)
        return F.stamp(rows) if stamped else rows

    def new_state(self, rng):
        out = [(rng.choice([10.0, 10.0, 12.25]), rng.choice(["unproven", "unproven", "typed"]), "P1")]
        if rng.random() < 0.5:
            out.append((rng.choice([8.0, 3.33]), rng.choice(["untyped", "unproven", "window"]), rng.choice(["P1", None])))
        return out

    def test_random(self):
        seen = {"finished": 0, "partial": 0, "dispute": 0, "not shown": 0}
        for seed in range(6):
            rng = random.Random(seed)
            stamped = seed % 2 == 0
            state = {n: self.new_state(rng) for n in ("2A", "2B", "5A", "5B")}
            h = App(self.reading(state, stamped))
            identity(self, h, (seed, "start"))
            for step in range(9):
                if rng.random() < 0.3:
                    n = rng.choice(list(state))
                    said_no = sorted({d["name"] for d in h.db[wc.COLLECTION].docs if d["answer"] == "no" and d["name"] in state})
                    if said_no and rng.random() < 0.7:      # the drawings are read again and now prove those walls
                        n = rng.choice(said_no)
                        state[n] = [(lf, "typed" if st == "unproven" else st, "P1") for lf, st, k in state[n]]
                    elif rng.random() < 0.5:        # the same walls, now proven (or no longer)
                        state[n] = [(lf, {"unproven": "typed", "typed": "unproven"}.get(st, st), k) for lf, st, k in state[n]]
                    else:
                        state[n] = self.new_state(rng)
                    h.read(self.reading(state, stamped))
                else:
                    qs = h.questions()
                    if qs:
                        open_ = [q for q in qs if q["answer"] != "yes"] or qs
                        h.answer(rng.choice(("admin", "pm_full", "pm_assigned")), rng.choice(open_),
                                 rng.choice(["yes", "yes", "yes", "no", "no", "not_sure"]))
                identity(self, h, (seed, step))
                screen = h.screen()
                done = all(f["status"] != "not_finished" for f in screen)
                seen["finished" if done else "partial"] += 1
                seen["dispute"] += any("that walls are missing or wrong" in f["reason"] and f["counted"]
                                       for f in screen)
                seen["not shown"] += any(e["type"] == "type not shown" for f in screen for e in f["counted"])
        self.assertTrue(all(seen.values()), seen)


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
        # (the 5 ft wall with no type at all is in the floor's length and listed on Details - Walls as type not shown)
        # (A-18 is titled for three floors: Details lists its 100 ft once on each of them)
        self.assertEqual(detail_wall_lf(wb), {"A-15": 117.0, "A-18": 100.0 * 3})
        self.assertIn("117.0 LF", h.pdf())
        self.assertEqual(identity(self, h), 117.0 + 100.0 * 3)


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
        self.assertIn("scale not checked", page)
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
                    card = q["unit"] == "core" and q.get("plans") or [None]
                    blue = set().union(*[h.blue(q, who, plan=n) for n in range(1 if value == "no" else len(card))])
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
                            self.assertRegex(" ".join([q.get("callout", "")] + [p["say"] for p in card if p]), "said (No )?on ", where)
                ever_no = self.check(h, ever_no, where)
                seen["finished"] += sum(f["status"] == "confirmed" for f in h.screen())
        self.assertTrue(all(seen.values()), seen)


if __name__ == "__main__":
    unittest.main()


class SlabThenWallsThenSquareFeet(unittest.TestCase):
    """END TO END through the real routes: confirm the slab, confirm the walls, read the wall square feet on What to
    order. P1A runs from slab to underside of deck (2 layers each side, test_deck_height.LEGEND); the 2nd floor's height
    is 10'-4" floor to floor less the 8" slab = 9'-8"."""

    def rows_of(self, h, typed):
        return {k: v for k, v in ((str(r[0]), list(r)) for r in h.workbook()["Takeoff"].iter_rows(values_only=True) if r and r[0])
                if typed in k}

    def test_slab_confirmed_walls_confirmed_square_feet_on_the_order(self):
        import test_deck_height as U
        from lib import plan_deck_height as dh
        types = dh.full_height_types(U.LEGEND)
        built = dh.build_questions(str(PROJ), U.LEVELS, dh.slab_facts(U.SLABS), types, texts=dh.slab_texts(U.SLABS))
        built["levels"], built["facts"] = U.LEVELS, dh.slab_facts(U.SLABS)

        async def deck_build(pid):
            return copy.deepcopy(built), types, []
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, lf=30.0, measured="P1A"),
                F.wall(15, 90, 150, status="typed", lf=12.0, wtype="P1A")]
        h = App(rows)
        h.db["plan_records"].docs.append({"_id": "rec", "project_id": str(PROJ), "quote": "x", "created_at": "2026-12-01"})
        col = h.db[dh.COLLECTION]
        plain = col.update_one

        async def upserting(flt, update, upsert=False, **kw):       # the shared fake ignores upsert=True
            r = await plain(flt, update, **kw)
            if r.matched_count == 0 and upsert:
                col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
            return r
        col.update_one = upserting

        with patch.object(server, "_deck_build", deck_build):
            server._DECK_BUILT.clear()
            qs = h.get("deck-height-questions").json()["questions"]
            q = next(x for x in qs if "2nd floor" in x["floor"] or "2nd floor" in str(x.get("where")))
            r = run(h.send("admin", "POST", f"deck-height-questions/{q['id']}/answer",
                           json={"choice": q["options"][0]["id"], "evidence": q["evidence"], "floor_revs": q["floor_revs"]}))
            self.assertEqual(r.status_code, 200, r.text[:300])
            server._DECK_BUILT.clear()
            # the walls are not confirmed yet: only the drawing-proven 12 ft, and only "at least"
            before = self.rows_of(h, "Wall type P1A framing wall area")
            self.assertEqual(before["Wall type P1A framing wall area"][1], 116)                    # 12 ft x 9'-8"
            self.assertTrue(str(before["Wall type P1A framing wall area"][3]).startswith("Not finished. At least 116 SF"), before)
            # a No whose meaning nobody knows (2026-12-31): the square feet can be too many as well as too few
            for wq in h.questions():
                self.assertEqual(h.answer("admin", wq, "no").status_code, 200)
            server._DECK_BUILT.clear()
            for name, r in self.rows_of(h, "Wall type P1A").items():
                self.assertNotIn("at least", "".join(str(c) for c in r).lower(), name)
            self.assertIn("116 SF counted so far, not settled", str(self.rows_of(h, "Wall type P1A framing wall area")))
            for wq in h.questions():
                self.assertEqual(h.answer("admin", wq, "yes").status_code, 200)
            server._DECK_BUILT.clear()
            after = self.rows_of(h, "Wall type P1A")
            framing = after["Wall type P1A framing wall area"]
            board = after["Wall type P1A sheetrock board"]
            self.assertEqual(framing[1], 406)                                                       # 42 ft x 9'-8"
            self.assertEqual(board[1], 1624)                                                        # x 2 + 2 layers
            self.assertEqual(framing[2], "sq ft")
            self.assertTrue(finished_words(framing[3]), framing)
            said = str([c for r in h.workbook()["Takeoff"].values for c in r])
            self.assertNotIn("Wall square feet: not given", said)
            self.assertIn("406", h.pdf())
            self.assertNotIn("add up to 0 SF", said)                  # no Details figure is not a figure of zero
            self.assertNotIn("ceiling height", str([r for r in h.workbook()["Takeoff"].values if r[0] == "Wall square feet"]))


class TheSlabPickOnTheColumns(unittest.TestCase):
    def test_the_column_takeoff_reads_a_confirmed_slab(self):
        """plan_takeoff_trades._deck_pick read keys the slab answers no longer store (KeyError once a slab was confirmed)."""
        import test_deck_height as U
        from lib import plan_deck_height as dh
        from lib import plan_takeoff_trades as T
        qs = list(U._qs().values())
        q2 = U._qs()["2nd floor"]
        a = dh.make_answer("p", "c", q2, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))
        got = T._deck_pick({"questions": qs, "answers": {a["_id"]: a}}, "2ND FLOOR PLAN")
        self.assertEqual((got["inches"], got["text"]), (116.0, "9'-8\""))
