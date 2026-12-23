"""EVERY SCREEN AND DOWNLOAD SAYS THE SAME FEET, THE SAME SQUARE FEET AND THE SAME "at least" (review of PR #1134).

Real requests through server.app (the harness of tests/test_walls_confirmed_everywhere.py). One random fixture: typical
plans, a title and a sheet reading that disagree about the floors (with and without a floor in common), floors with no
ceiling height, type answers that disagree, and every material. Read from: What to order, By floor, Walls by floor,
Details, the headline, the wall takeoff, the summary and the PDF.

  square feet   Details = What to order = By floor = PDF, each named floor with its own height
  floors        only the floors the title and the reading both name are counted; none in common counts nothing
  type answers  cover what was shown, on every plan; a changed wall is asked again; disagreeing answers count nothing
Run alone: python -m pytest tests/test_wall_screens_agree.py
"""
from __future__ import annotations

import copy
import random
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_deck_height as U  # noqa: E402
import server  # noqa: E402
from lib import plan_deck_height as dh  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from test_wall_confirm_routes import PROJ, run  # noqa: E402
from test_walls_confirmed_everywhere import App, model_wall_lf, number, sheet_rows  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

TITLES = {15: "PROPOSED 2ND FLOOR PLAN", 18: "PROPOSED 5TH-7TH FLOOR PLAN"}
PAINT = "the architect's wall shading"


def piece(page, k, lf, *, typ=None, thick=4.0, kind="partition", status=None, options=(("P1", 4.0), ("P2", 4.0)), **extra):
    w = F.wall(page, 90, 90 + 30 * k, status=status or ("typed" if typ else "untyped"), lf=lf, thick=thick, wtype=typ, w=lf)
    w["_id"] = f"s{page}-{k}"
    w["payload"].update({"wall_kind": kind, "proof_by": PAINT, **extra})
    if options and kind == "partition" and not typ:
        w["payload"]["type_choices"] = [{"tag": t, "says": f"{t} PARTITION", "thickness_in": th} for t, th in options]
        w["payload"]["type_options"] = [{"tag": t, "says": f"{t} PARTITION"} for t, _th in options]
    return w


def reading(pieces, stamped=None):
    """pieces: {page: [wall rows]}. `stamped`: the floors the reading of A-18 says (None: nothing stamped)."""
    out = []
    for page, ws in sorted(pieces.items()):
        out.append(F.oracle(page, [([{15: "2A", 18: "5A"}[page]], 100, 100)]))
        out += ws
    out = copy.deepcopy(out)
    for r in out:
        r["sheet_title"] = TITLES[r["page_number"]]
        if stamped and r["page_number"] == 18:
            r["payload"]["typical_levels"] = list(stamped)
    return out


class Deck(App):
    """An App whose drawings have a slab-to-deck wall type (P1A), with the ceiling-height questions of
    tests/test_deck_height.py; `heights` answers the ones for those floors."""

    def __init__(self, rows):
        types = dh.full_height_types(U.LEGEND)
        built = dh.build_questions(str(PROJ), U.LEVELS, dh.slab_facts(U.SLABS), types, texts=dh.slab_texts(U.SLABS))
        built["levels"], built["facts"] = U.LEVELS, dh.slab_facts(U.SLABS)

        async def deck_build(pid):
            return copy.deepcopy(built), types, []
        self.patcher = patch.object(server, "_deck_build", deck_build)
        self.patcher.start()
        server._DECK_BUILT.clear()
        super().__init__(rows)
        self.db["plan_records"].docs.append({"_id": "rec", "project_id": str(PROJ), "quote": "x", "created_at": "2026-12-01"})
        col = self.db[dh.COLLECTION]
        plain = col.update_one

        async def upsert_too(flt, update, upsert=False, **kw):
            r = await plain(flt, update, **kw)
            if r.matched_count == 0 and upsert:
                col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
            return r
        col.update_one = upsert_too

    def heights(self, *floors):
        for x in self.get("deck-height-questions").json()["questions"]:
            if x["floor"] in floors and x.get("options"):
                server._DECK_BUILT.clear()
                r = run(self.send("admin", "POST", f"deck-height-questions/{x['id']}/answer",
                                  json={"choice": x["options"][0]["id"], "evidence": x["evidence"],
                                        "floor_revs": x["floor_revs"]}))
                assert r.status_code == 200, r.text
                server._DECK_BUILT.clear()

    def tq(self):
        return [q for q in self.questions() if q["unit"] == "wall_type"]

    def pick(self, who, q, choice):
        body = {"answer": "yes" if choice else "no", "choice": choice, "geometry_hash": q["geometry_hash"],
                "rev": q["rev"], "evidence_hash": q["evidence_hash"]}
        r = run(self.send(who, "POST", f"wall-questions/{q['id']}/answer", json=body))
        assert r.status_code == 200, (r.status_code, r.text)

    def close(self):
        self.patcher.stop()


def details(wb, suffix):
    out = []
    for n in wb.sheetnames:
        if n.startswith("Details") and n.endswith(suffix):
            out += [list(r) for r in wb[n].iter_rows(values_only=True)]
    return out


def cell(v):
    s = str(v or "")
    return (number(v), s.startswith("at least") or s == "not finished")


def agree(t, h, where):
    """FEET, SQUARE FEET AND "at least" on every screen and download. Returns {row: (number, at least)}."""
    server._DECK_BUILT.clear()
    wb = h.workbook()
    order, by_floor = {}, {}
    for r in wb["What to order"].iter_rows(values_only=True):
        if r and r[2] in ("feet", "sq ft") and r[1] is not None:
            order[str(r[0]).replace(" (at least)", "")] = (number(r[1]), str(r[3]).startswith("No, at least "), r[2])
    head = None
    for r in wb["By floor"].iter_rows(values_only=True):
        if r and r[0] == "Item":
            head = [x for x in r if x]
        elif r and head and r[0] and not str(r[0]).startswith("Check this"):
            by_floor[str(r[0]).replace(" (at least)", "").replace(" (sq ft)", "")] = list(r[1:len(head)])
    page = h.pdf()
    screen = h.screen()
    wt = h.get("wall-takeoff").json()
    summ = h.get("takeoff-summary").json()
    for name, (qty, least, unit) in order.items():
        # By floor adds up to the order page, and says "at least" when it does
        cells = by_floor[name]
        t.assertAlmostEqual(sum(number(v) for v in cells[:-1]), qty, delta=0.11, msg=(where, name, cells))
        t.assertAlmostEqual(number(cells[-1]), qty, delta=0.05, msg=(where, name))
        t.assertEqual(str(cells[-1]).startswith("at least"), least, (where, name, cells))
        m = re.search(rf"<td[^>]*>{re.escape(name)}(?: \(at least\))?</td><td class='n'>([\d,.]+)</td><td>[^<]*</td>"
                      r"<td><span class='(\w+)'>", page)
        t.assertTrue(m, (where, name, "pdf"))
        t.assertAlmostEqual(number(m.group(1)), qty, delta=0.05, msg=(where, name, "pdf"))
        t.assertEqual(m.group(2) == "no", least, (where, name, "pdf"))
    # square feet: the Details sheets, floor by floor, and their totals
    for name, (qty, _least, unit) in order.items():
        if unit != "sq ft":
            continue
        typ = name.split()[2]
        board = name.endswith("sheetrock board")
        lines = [r for r in details(wb, " Walls") if r and r[0] == f"Wall type {typ}" and r[7] == "SF" and r[6] is not None
                 and str(r[2]).startswith("Sheetrock") == board]
        t.assertAlmostEqual(sum(float(r[6]) for r in lines), qty, delta=0.11, msg=(where, name, "details"))
        tot = [r for r in details(wb, "Totals by drawing set") if r and r[1] == f"Wall type {typ}" and r[5] == "SF"
               and str(r[2]).startswith("Sheetrock") == board]
        t.assertAlmostEqual(sum(float(r[4]) for r in tot), qty, delta=0.11, msg=(where, name, "details total"))
    said = str([c for r in wb["What to order"].values for c in r])
    t.assertNotIn("give no square feet", said, where)
    # feet: the wall result (screen, headline, summary) against the order page
    building = wt["building"].get("filed") or {"lf": 0.0, "by_type": {}, "concrete": {}, "conflict": {}, "block": {},
                                               "finished": True, "not_shown": 0.0, "framed": 0.0}
    open_ = not building["finished"] or bool(wt["types_open"])
    for name, qty, least in (("Framed walls (length)", building["framed"], open_ or bool(building["conflict"])),
                             ("Type not shown (length)", building["not_shown"], open_ or bool(building["conflict"]))):
        if name not in order:
            t.assertEqual(qty, 0.0, (where, name))
            continue
        t.assertAlmostEqual(order[name][0], qty, delta=0.05, msg=(where, name, "screen"))
        t.assertEqual(order[name][1], least, (where, name, "at least"))
    for key, label in (("concrete", "Concrete walls"), ("block", "Block walls (CMU)")):
        for thick, feet in building[key].items():
            name = f"{label}, {thick} in (length)"
            t.assertAlmostEqual(order[name][0], feet, delta=0.05, msg=(where, name))
    for name, feet in (("Framed walls", building["framed"]), ("Type not shown", building["not_shown"]),
                       ("Concrete walls", sum(building["concrete"].values())),
                       ("Block walls (CMU)", sum(building["block"].values()))):
        m = re.search(rf"{re.escape(name)}: (at least )?([\d,.]+) ft", wt["headline"])
        if not m:
            t.assertEqual(feet, 0.0, (where, name, wt["headline"]))
            continue
        t.assertAlmostEqual(number(m.group(2)), feet, delta=0.05, msg=(where, name, "headline"))
        rows = [v for k, v in order.items() if k.startswith(name) and v[2] == "feet"]
        if rows:
            t.assertEqual(bool(m.group(1)), any(v[1] for v in rows), (where, name, "headline at least", wt["headline"]))
    t.assertAlmostEqual(((summ.get("walls") or {}).get("building") or {}).get("filed", {}).get("lf", 0.0), building["lf"],
                        delta=0.05, msg=(where, "summary"))
    lf = sum(f["now_lf"] * wc.floor_count(f) for f in screen)
    t.assertAlmostEqual(building["lf"], lf, delta=0.05, msg=(where, "floors"))
    t.assertAlmostEqual(model_wall_lf(h), sum(sum(e["lf"] for e in f["counted"] if e.get("type") != "furring")
                                              * wc.floor_count(f) for f in screen), delta=0.05, msg=(where, "3d"))
    # Walls by floor: every row adds up
    for r in wb["Walls by floor"].iter_rows(values_only=True):
        if r and isinstance(r[2], (int, float)) and isinstance(r[3], (int, float)) and len(r) > 7:
            t.assertAlmostEqual(r[2] + (r[7] or 0), r[3], delta=0.05, msg=(where, "walls by floor", r[0]))
    # nothing says nothing was counted beside walls that are
    for line in summ["by_trade"]:
        if "nothing could be counted" in line["text"]:
            t.assertFalse([k for k in order if k.startswith({"Concrete": "Concrete walls", "Masonry": "Block walls",
                                                              "Walls": ("Wall type", "Framed", "Type not")}
                                                             .get(line["trade"], "~"))], (where, line["text"]))
    # "not given" names its types, none of them one with a figure
    for r in wb["What to order"].iter_rows(values_only=True):
        if r and r[0] == "Wall square feet":
            m = re.search(r"\(([^()]*)\)\s*$", str(r[3]))
            t.assertTrue(m, (where, r[3]))
            for typ in m.group(1).split(", "):
                t.assertNotIn(f"Wall type {typ} framing wall area", order, (where, r[3]))
    return order


def base_pieces(p1a=(12.0, 100.0)):
    return {15: [piece(15, 0, p1a[0], typ="P1A"), piece(15, 2, 50.0, typ="W1")],
            18: [piece(18, 0, p1a[1], typ="P1A")]}


class SquareFeet(unittest.TestCase):
    def test_every_named_floor_at_its_own_height_on_the_details_as_on_the_order(self):
        h = Deck(reading(base_pieces()))
        self.addCleanup(h.close)
        h.heights("the 2nd floor")
        x = agree(self, h, "one floor")
        self.assertTrue(x["Wall type P1A framing wall area"][1])
        h.heights("the 1st floor", "the 2nd floor", "the 7th floor")
        x = agree(self, h, "all")
        sf = [r for r in details(h.workbook(), " Walls") if r[0] == "Wall type P1A" and r[7] == "SF" and r[6]]
        self.assertNotIn(3003.5, [r[6] for r in details(h.workbook(), "Totals by drawing set") if len(r) > 6])
        self.assertEqual(sorted({str(r[3]) for r in sf}), ["2ND FLOOR PLAN", "7TH FLOOR PLAN"])


def unproven(page, k, lf):
    """A piece whose apartment has not been confirmed: not counted until it is."""
    w = piece(page, k, lf)
    w["status"] = "unproven"
    for key in ("proof_by",):
        w["payload"].pop(key, None)
    w["payload"]["why"] = "nothing printed proves it"
    return w


def feet_asked(question):
    """(feet now, feet more) of "4 in walls with no tag: 300 ft now, 240 ft more when ..."."""
    said = question.split(": ", 1)[1]
    now = re.match(r"([\d,]+) ft now, ([\d,]+) ft more when ", said)
    if now:
        return number(now.group(1)), number(now.group(2))
    later = re.match(r"([\d,]+) ft when ", said)
    if later:
        return 0.0, number(later.group(1))
    return number(re.match(r"([\d,]+) ft on ", said).group(1)), 0.0


class FeetAsked(unittest.TestCase):
    """FEET ASKED = FEET MOVED NOW + FEET NAMED AS WAITING, on drawings drawn at random."""

    def typed(self, h):
        return (h.get("wall-takeoff").json()["building"].get("filed") or {}).get("by_type", {}).get("P1", 0.0)

    def test_the_feet_asked_are_the_feet_that_move(self):
        rng = random.Random(1223)
        seen = {"waiting": 0, "no floor in common": 0, "several floors": 0, "plain": 0}
        for case in range(16):
            pieces = {}
            for page in (15, 18):
                ws = [rng.choice((piece, piece, unproven))(page, k, float(rng.choice([10, 30, 80, 100])))
                      for k in range(rng.randint(1, 3))]
                pieces[page] = ws
            stamped = (None, ("5", "6"), ("5",), ("2", "3"))[case % 4]
            h = Deck(reading(pieces, stamped=stamped))
            self.addCleanup(h.close)
            asked = h.tq()
            if not asked:
                continue
            q = asked[0]
            now, more = feet_asked(q["question"])
            h.pick("admin", q, "P1")
            self.assertAlmostEqual(self.typed(h), now, delta=0.5, msg=(case, stamped, q["question"]))
            if stamped == ("2", "3"):
                seen["no floor in common"] += 1
                self.assertIn("waits for its floors", q.get("callout", ""), (case, q["question"]))
                self.assertRegex(q["question"], r"ft[^.]* on 1 floor plan; [SA]-[\w.]+ waits for its floors\. ",
                                 (case, q["question"]))
            for x in h.questions():
                if x["unit"] not in ("wall_type", "floors"):
                    h.answer("admin", x, "yes")
            self.assertAlmostEqual(self.typed(h), now + more, delta=0.5, msg=(case, stamped, q["question"]))
            seen["waiting" if more else "plain"] += 1
            seen["several floors"] += any(w["page_number"] == 18 for w in reading(pieces))
        self.assertTrue(all(seen.values()), seen)


class NothingCounted(unittest.TestCase):
    def sheet(self, h, name):
        return [[c for c in r if c not in (None, "")] for r in h.workbook()[name].iter_rows(values_only=True)]

    def test_by_floor_keeps_its_floors_and_no_line_says_counted_3_times(self):
        h = Deck(reading({18: [unproven(18, 0, 40.0)]}))
        self.addCleanup(h.close)
        order = str(self.sheet(h, "What to order"))
        self.assertIn("Framed walls: none counted yet", order)
        self.assertNotIn("counted 3 times", order)
        rows = self.sheet(h, "By floor")
        head = next(r for r in rows if r and r[0] == "Item")
        self.assertEqual([x.split(" -")[0] for x in head[1:-1]], ["Floor 5", "Floor 6", "Floor 7"])
        row = next(r for r in rows if r and str(r[0]).startswith("Framed walls"))
        self.assertEqual(row, ["Framed walls: none counted yet", "not finished", "not finished", "not finished",
                               "none counted yet"])
        self.assertNotIn("counted 3 times", str(rows))

    def test_no_floor_at_all_by_floor_says_why_and_the_order_page_does_not_point_to_it(self):
        h = Deck(reading({18: [piece(18, 0, 40.0)]}, stamped=("2", "3")))
        self.addCleanup(h.close)
        rows = self.sheet(h, "By floor")
        self.assertIn("No floor is shown yet", str(rows))
        self.assertIn("which floors", str(rows))
        self.assertNotIn("By floor page shows", str(self.sheet(h, "What to order")) + h.pdf())


class DetailsWords(unittest.TestCase):
    def test_square_feet_say_the_openings_are_in_and_nothing_beside_them_says_not_given(self):
        h = Deck(reading(base_pieces()))
        self.addCleanup(h.close)
        h.heights("the 2nd floor", "the 5th floor", "the 6th floor")
        rows = details(h.workbook(), " Walls")
        p1a = [[str(c or "") for c in r] for r in rows if r and r[0] == "Wall type P1A"]
        sf = [r for r in p1a if "SF" in r and "area" in r[2].lower() + r[1].lower() or ("SF" in r and "Sheetrock" in r[2])]
        self.assertTrue(sf)
        for r in sf:
            self.assertIn("openings not taken out", " ".join(r), r[:4])
        for r in p1a:
            said = " ".join(r)
            self.assertNotIn("which is not read yet", said, r[:4])
            self.assertNotIn("square feet not given: the wall height comes from", said.lower(), r[:4])
            if "Net LF (sheetrock)" in r:
                self.assertIn("the square feet beside it are made from the whole length", said, r[:4])
        refused = [" ".join(str(c or "") for c in r) for r in details(h.workbook(), "Not checked")
                   if r and "Wall type P1A" in [str(c) for c in r]]
        self.assertTrue(refused)                                                # the 7th floor has no height
        for said in refused:
            self.assertIn("no wall height for this floor yet", said)


class FloorsInCommon(unittest.TestCase):
    def test_only_the_floors_both_name_are_counted_everywhere(self):
        for stamped, floors in ((("5", "6"), 2), (("2", "3"), 0), (("7", "8"), 1)):
            h = Deck(reading(base_pieces(), stamped))
            self.addCleanup(h.close)
            h.heights("the 2nd floor", "the 7th floor")
            x = agree(self, h, stamped)
            self.assertAlmostEqual(x["Framed walls (length)"][0], 62.0 + 100.0 * floors, msg=stamped)
            self.assertTrue(x["Framed walls (length)"][1], stamped)
            if not floors:
                self.assertIn("A-18", str([c for r in h.workbook()["What to order"].values for c in r]))
                self.assertIn("nothing on this plan is counted", h.pdf())


def untyped_pieces(thick18=4.0, options=(("P1", 4.0), ("P2", 4.0))):
    return {15: [piece(15, 0, 10.0, options=options), piece(15, 1, 40.0, thick=8.0, kind="concrete")],
            18: [piece(18, 0, 100.0, thick=thick18, options=options), piece(18, 2, 80.0, options=options)]}


class TypeAnswers(unittest.TestCase):
    def app(self, **kw):
        h = Deck(reading(untyped_pieces(**kw)))
        self.addCleanup(h.close)
        return h

    def test_the_question_says_how_many_feet_on_how_many_plans_and_draws_them_all(self):
        h = self.app()
        q = h.tq()[0]
        # 10 ft on the 2nd floor, 180 ft on the plan for floors 5, 6 and 7: the feet the answer is for in the building
        self.assertEqual(q["question"], "4 in walls with no tag: 550 ft on 2 floor plans. What type are they?")
        self.assertIn("190 ft on the drawings", q["finishes"])
        self.assertEqual([c["text"].split(":")[0] for c in q["choices"]], ["All of them are P1", "All of them are P2"])
        self.assertEqual(len(q["plans"]), 2)
        blue = set()
        for p in q["plans"]:
            blue |= h.blue({**q, "id": f"{q['id']}"}, plan=p["n"])
        self.assertEqual(len(blue), 3)
        h.pick("admin", q, "P2")
        agree(self, h, "picked")
        self.assertIn("Type picked by Admin (Admin) for all 4 in walls with no tag, on 2 floor plans",
                      str([c for r in h.workbook()["What to order"].values for c in r]))

    def test_an_answer_is_for_that_thickness_and_those_types(self):
        for change in ({"thick18": 6.0, "options": (("P1", 4.0), ("P2", 4.0), ("P6", 6.0))},
                       {"options": (("P1", 4.0), ("P7", 4.0))}):
            h = self.app()
            h.pick("admin", h.tq()[0], "P1")
            h.read(reading(untyped_pieces(**change)))
            x = agree(self, h, change)
            typed = x.get("Wall type P1 (length)", (0.0,))[0]
            if "thick18" in change:
                self.assertAlmostEqual(typed, 10.0 + 80.0 * 3)        # the two that read as before
            else:
                self.assertAlmostEqual(typed, 0.0)
            asked = [q for q in h.tq() if q["state"] != "confirmed"]
            self.assertTrue(asked, change)
            self.assertIn("picked type P1", " ".join(q.get("callout", "") for q in asked))
            self.assertIn("is not counted", " ".join(q.get("callout", "") for q in asked))

    def test_different_types_against_a_type_is_a_dispute_until_somebody_who_saw_it_settles_it(self):
        for first, second in ((None, "P2"), ("P2", None), ("P1", "P2")):
            h = self.app()
            h.pick("pm_full", h.tq()[0], first)
            h.pick("admin", h.tq()[0], second)
            x = agree(self, h, (first, second))
            self.assertNotIn("Wall type P2 (length)", x)
            self.assertNotIn("Wall type P1 (length)", x)
            self.assertTrue(x["Type not shown (length)"][1])
            q = h.tq()[0]
            self.assertTrue(q["disputed"])
            self.assertIsNone(q["answer"])
            said = q["callout"] + str([c for r in h.workbook()["What to order"].values for c in r])
            for name in ("Pm_Full", "Admin"):
                self.assertIn(name, said)
            h.pick("admin", q, "P2")
            x = agree(self, h, (first, second, "settled"))
            self.assertAlmostEqual(x["Wall type P2 (length)"][0], 10.0 + 180.0 * 3)
            line = " ".join(h.get("wall-takeoff").json()["lines"])
            for name in ("Pm_Full", "Admin"):
                self.assertIn(name, line)


class Words(unittest.TestCase):
    def test_concrete_counted_is_never_nothing_counted(self):
        h = Deck(reading({15: [piece(15, 0, 40.0, thick=8.0, kind="concrete")], 18: []}))
        self.addCleanup(h.close)
        agree(self, h, "concrete only")
        h2 = Deck(reading({15: [piece(15, 0, 100.0, typ="P1"), piece(15, 1, 40.0, thick=8.0, kind="concrete")], 18: []}))
        self.addCleanup(h2.close)
        agree(self, h2, "concrete beside framed")
        self.assertNotIn("Concrete: nothing", " ".join(t["text"] for t in h2.get("takeoff-summary").json()["by_trade"]))

    def test_a_line_with_nothing_found_is_left_out(self):
        h = Deck(reading({15: [piece(15, 0, 40.0, thick=8.0, kind="concrete")]}))
        self.addCleanup(h.close)
        agree(self, h, "concrete only, finished")
        said = str([c for r in h.workbook()["What to order"].values for c in r]) + h.pdf() + str(h.get("wall-takeoff").json()["headline"]) \
            + str(h.get("takeoff-summary").json())
        self.assertNotIn("Framed walls", said)
        self.assertIn("Concrete walls, 8 in", said)

    def test_nothing_found_on_a_drawing_not_finished_is_none_counted_yet_with_the_reason(self):
        h = Deck(reading({15: [piece(15, 0, 40.0, thick=8.0, kind="concrete")], 18: []}))
        self.addCleanup(h.close)
        agree(self, h, "concrete only, unfinished")
        rows = [r for r in h.workbook()["What to order"].values if r and str(r[0]).startswith("Framed walls")]
        rows = [r for r in rows if not str(r[0]).endswith(".")]      # (the trade's summary line is above the item)
        self.assertEqual([(r[0], r[1]) for r in rows], [("Framed walls: none counted yet", None)])
        self.assertIn("not finished", str(rows[0][3]))
        headline = h.get("wall-takeoff").json()["headline"]
        self.assertIn("Framed walls: none counted yet (a drawing is not finished).", headline)
        summary = " ".join(x["text"] for x in h.get("takeoff-summary").json()["by_trade"])
        self.assertIn("Framed walls: none counted yet", summary)
        for said in (headline, summary, h.pdf(), str([c for r in h.workbook()["What to order"].values for c in r])):
            self.assertNotIn("at least 0", said)
        self.assertIn("Framed walls: none counted yet", h.pdf())

    def test_not_given_names_the_types_without_a_figure(self):
        h = Deck(reading(base_pieces()))
        self.addCleanup(h.close)
        h.heights("the 1st floor", "the 2nd floor", "the 7th floor")
        row = next(r for r in h.workbook()["What to order"].values if r and r[0] == "Wall square feet")
        self.assertTrue(str(row[3]).endswith("(W1)"), row)

    def test_an_untyped_framed_wall_is_listed_in_the_details(self):
        h = Deck(reading({15: [piece(15, 0, 100.0, typ="P1"), piece(15, 1, 5.0, status="ambiguous", options=())], 18: []}))
        self.addCleanup(h.close)
        got = [r[6] for r in details(h.workbook(), " Walls") if r and "type not shown" in str(r[0]) and r[7] == "LF"]
        self.assertEqual(got, [5])


class Random(unittest.TestCase):
    """Every material, typical plans, floors that disagree, missing heights, disputes."""

    def pieces(self, rng):
        out = {}
        for page in (15, 18):
            ws, k = [piece(page, 0, rng.choice([12.0, 20.0]), typ="P1A")], 1
            for make in (lambda: piece(page, k, rng.choice([8.0, 30.0]), typ="W1"),
                         lambda: piece(page, k, rng.choice([10.0, 25.0])),
                         lambda: piece(page, k, 40.0, thick=rng.choice([8.0, 12.0]), kind="concrete"),
                         lambda: piece(page, k, 15.0, thick=8.0, legend_block=True, kind="concrete"),
                         lambda: piece(page, k, 6.0, typ="furring", thick=1.5, kind="furring", status="typed"),
                         lambda: piece(page, k, 9.0, typ="P2", legend_fill="concrete"),
                         lambda: piece(page, k, 4.0, options=())):
                if rng.random() < 0.55:
                    ws.append(make())
                    k += 1
            out[page] = ws
        return out

    def test_random(self):
        seen = {"sf": 0, "no height": 0, "doubt": 0, "dispute": 0, "concrete": 0, "block": 0}
        for seed in range(12):
            rng = random.Random(seed)
            stamped = rng.choice([None, None, ("5", "6"), ("2", "3")])
            pieces = self.pieces(rng)
            h = Deck(reading(pieces, stamped))
            try:
                agree(self, h, (seed, "start"))
                h.heights(*rng.choice([("the 2nd floor",), ("the 1st floor", "the 2nd floor", "the 7th floor"), ()]))
                for step in range(4):
                    qs = [q for q in h.questions() if q["unit"] != "floors"]
                    if qs:
                        q = rng.choice(qs)
                        if q["unit"] == "wall_type":
                            h.pick(rng.choice(("admin", "pm_full")), q, rng.choice(["P1", "P2", None]))
                        else:
                            h.answer("admin", q, rng.choice(["yes", "yes", "no"]))
                    x = agree(self, h, (seed, step))
                    seen["sf"] += any(v[2] == "sq ft" for v in x.values())
                    seen["no height"] += any(v[2] == "sq ft" and v[1] for v in x.values())
                    seen["doubt"] += stamped is not None
                    seen["dispute"] += any(q.get("disputed") for q in h.tq())
                    seen["concrete"] += any(k.startswith("Concrete") for k in x)
                    seen["block"] += any(k.startswith("Block") for k in x)
            finally:
                h.close()
        self.assertTrue(all(seen.values()), seen)


if __name__ == "__main__":
    unittest.main()
