"""THE STRUCTURAL PLAN AND THE LEGEND'S WORDS SETTLE WHAT A WALL IS (coordinator rulings, 2026-12-23).

Real requests through server.app (the harness of tests/test_walls_confirmed_everywhere.py).

  shear wall   drawn concrete + tagged framed, a structural shear wall in the same place: concrete, with the note;
               none there, part of the way only, another floor, an unproven registration: stays a disagreement
  thickness    where the structure draws the wall, its thickness stands
  block        the legend's words (closed list) make block walls: neither concrete nor framing; "MASONRY EQ." is not
  one tag      three legend rows under one tag, and plan tags the legend lacks: one item for the architect; a wall
               that fits no row by thickness and fill is asked
Run alone: python -m pytest tests/test_wall_structure_and_legend.py
"""
from __future__ import annotations

import sys
import random
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_walls_confirmed_everywhere import App, model_wall_lf, number, run, sheet_rows  # noqa: E402
from test_wall_confirm_routes import PROJ  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

PAINT = "the architect's wall shading"
FRAMED = "Framed walls (length)"
BLOCK = "Block walls (CMU), 8 in (length)"
DIS = "W1: the drawing and the legend disagree (length)"


def wall(lf, k, *, wtype=None, thick=4.0, kind="partition", page=15, **extra):
    """One wall proven by the paint: a band 40 x 4 pt at x 90..130, y 90+30k."""
    w = F.wall(page, 90, 90 + 30 * k, status="typed" if wtype else "untyped", lf=lf, thick=thick, wtype=wtype)
    w["_id"] = f"m{page}-{k}"
    w["payload"].update({"wall_kind": kind, "proof_by": PAINT, **extra})
    return w


def w1(k=0, lf=16.0, thick=10.0, page=15):
    return wall(lf, k, thick=thick, kind="concrete", page=page,
                tag_conflict={"tag": "W1", "legend_in": [12.0], "legend_kind": "framed", "measured_in": thick})


def everything(h):
    return str([c for r in h.workbook()["What to order"].values for c in r]) + " " + h.head()


TYPICAL = "PROPOSED 5TH-7TH FLOOR PLAN"


def reg(**over):
    return {"verdict": "usable", "usable": True, "max_in": 1.0, "rms_in": 0.4, "best_peak_anchors": 900, "margin": 5.0,
            "anchor_fraction": 0.9, **over}


def shear(x0, y0, x1, y1, *, level="FLOOR_2", thick=10.0, page=15, registration=None, material="concrete", ident="s1"):
    return {"_id": ident, "track": "filed", "level": level, "element": "shear_wall", "tag": None, "placement": "placed",
            "polygon_a": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "a_sheet": {"page_id": f"pg{page}", "file_id": "F", "page_number": page},
            "s_sheet": {"sheet_number": "S-201.00"}, "registration": registration or reg(),
            "attrs": {"material": material, "thickness_in": thick, "drawn_as": "at_level", "skew_deg": 0.0}}


#: two columns both plans draw: what shows a registration puts the structural plan on THIS floor where it belongs
ARCH_COLUMNS = [[300.0, 100.0, 312.0, 118.0], [500.0, 300.0, 512.0, 318.0]]


def column(box, like, k):
    x0, y0, x1, y1 = box
    return {**like, "_id": f"col-{like['level']}-{like['a_sheet']['page_number']}-{k}", "element": "column",
            "polygon_a": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "attrs": {"material": "concrete", "thickness_in": 16.0, "drawn_as": "at_level", "skew_deg": 0.0}}


def anchored(structure, boxes=ARCH_COLUMNS):
    """The structural rows with the two columns of every level and page they stand on."""
    seen = {}
    for r in structure:
        seen.setdefault((r["level"], r["a_sheet"]["page_number"]), r)
    return list(structure) + [column(b, r, k) for r in seen.values() for k, b in enumerate(boxes)]


class Set(App):
    def __init__(self, walls, structure=(), page=15, anchors=True, title=None, stamped=None, columns=ARCH_COLUMNS):
        oracle = F.oracle(page, [(["2A"], 100, 100)])
        oracle["payload"]["columns"] = columns
        rows = [oracle, *walls]
        for r in rows:
            r["sheet_title"] = title or r["sheet_title"]
            if stamped:
                r["payload"]["typical_levels"] = list(stamped)
        super().__init__(rows)
        self.db["plan_structural"].docs[:] = [{**r, "project_id": str(PROJ)}
                                              for r in (anchored(structure) if anchors else structure)]

    def order(self):
        return sheet_rows(self.workbook(), "What to order")

    def head(self):
        return self.get("wall-takeoff").json()["headline"]


class ShearWall(unittest.TestCase):
    NOTE = "Tagged W1 (framed) here. The structural plan shows a shear wall. Ask the architect"

    def test_the_wall_is_concrete_with_the_note_and_at_least_drops(self):
        h = Set([wall(20.0, 0, wtype="P1A"), w1(1)], [shear(89, 119, 131, 125)])
        rows = h.order()
        self.assertEqual(rows["Concrete walls, 10 in (length)"][1], 16)
        self.assertNotIn(DIS, rows)
        self.assertNotIn("at least", str(rows[FRAMED][3]) + str(rows["Concrete walls, 10 in (length)"][3]))
        self.assertIn(self.NOTE, str([c for r in h.workbook()["What to order"].values for c in r]))
        self.assertIn(self.NOTE, h.pdf().replace("&#x27;", "'"))
        self.assertIn(self.NOTE, h.summary()[0]["line"])
        self.assertNotIn("at least", h.head())
        self.assertAlmostEqual(model_wall_lf(h), 36.0, delta=0.05)

    def test_two_shear_walls_end_to_end_cover_it(self):
        h = Set([w1()], [shear(89, 89, 110, 95), shear(110, 89, 131, 95, ident="s2")])
        self.assertEqual(h.order()["Concrete walls, 10 in (length)"][1], 16)

    def test_anything_less_stays_a_disagreement(self):
        cases = {
            "none": [],
            "part of the way": [shear(89, 89, 120, 95)],
            "beside it": [shear(89, 99, 131, 105)],
            "another floor": [shear(89, 89, 131, 95, level="FLOOR_3")],
            "another page": [shear(89, 89, 131, 95, page=16)],
            "not concrete": [shear(89, 89, 131, 95, material="cfs")],
            "unproven registration": [shear(89, 89, 131, 95, registration=reg(verdict="refused: wall check"))],
        }
        for name, st in cases.items():
            rows = Set([w1()], st).order()
            self.assertEqual(rows.get(DIS, [0, None])[1], 16, name)

    def settled(self, st, **kw):
        rows = Set([w1()], st, **kw).order()
        return rows.get("Concrete walls, 10 in (length)", [0, 0])[1], rows.get(DIS, [0, 0])[1], rows

    def test_every_floor_needs_its_own_evidence(self):
        on5 = shear(89, 89, 131, 95, level="FLOOR_5", page=18)
        h = Set([w1(page=18)], [on5], page=18, title=TYPICAL)
        rows = h.order()
        self.assertEqual(rows["Concrete walls, 10 in (length)"][1], 16)          # floor 5
        self.assertEqual(rows[DIS][1], 32)                                       # floors 6 and 7
        floors = {tuple(f["floors"]): (f["now_concrete"], f["now_conflict"]) for f in h.screen()}
        self.assertEqual(floors, {(5,): ({"10": 16.0}, {}), (6, 7): ({}, {"W1": 16.0})})
        b = h.get("wall-takeoff").json()["building"]["filed"]
        self.assertEqual((b["concrete"], b["conflict"], b["lf"]), ({"10": 16.0}, {"W1": 32.0}, 48.0))
        self.assertAlmostEqual(model_wall_lf(h), 48.0, delta=0.05)
        by_floor = sheet_rows(h.workbook(), "By floor")
        head = by_floor["#head"]
        at = lambda row, fl: number(by_floor[row][head.index(next(x for x in head if x and str(x).startswith(f"Floor {fl}")))] or 0)   # noqa: E731
        self.assertEqual([at("Concrete walls, 10 in (length)", f) for f in "567"], [16, 0, 0])
        self.assertEqual([at(DIS, f) for f in "567"], [0, 16, 16])
        details = [r for n in h.workbook().sheetnames if n.startswith("Details") and n.endswith("Concrete")
                   for r in h.workbook()[n].iter_rows(values_only=True)]
        self.assertTrue(details)

    def test_a_structural_sheet_titled_for_the_three_floors_covers_all_three(self):
        one = shear(89, 89, 131, 95, level="FLOOR_5", page=18)
        one["s_sheet"] = {"sheet_number": "S-204.00", "sheet_title": "5TH-7TH FLOOR FRAMING PLAN"}
        rows = Set([w1(page=18)], [one], page=18, title=TYPICAL).order()
        self.assertEqual(rows["Concrete walls, 10 in (length)"][1], 48)
        self.assertNotIn(DIS, rows)

    def test_the_wall_must_lie_on_the_structural_wall(self):
        for name, st in {"touching a face": shear(89, 94, 131, 104),       # the tagged wall runs y 90..94
                         "a point clear": shear(89, 95, 131, 105),
                         "the centre just outside": shear(89, 92.6, 131, 102.6)}.items():
            self.assertEqual(self.settled([st])[:2], (0, 16), name)
        self.assertEqual(self.settled([shear(89, 87, 131, 97)])[:2], (16, 0))

    def test_a_thinner_wall_inside_a_thick_one_is_not_that_wall(self):
        thin = w1(thick=4.0)
        rows = Set([thin], [shear(89, 86, 131, 98, thick=12.0)]).order()
        self.assertEqual(rows[DIS][1], 16)
        self.assertNotIn("Concrete walls, 12 in (length)", rows)

    def test_the_registration_error_is_capped_at_half_the_thinner_wall(self):
        got = self.settled([shear(89, 89, 131, 95, registration=reg(max_in=4.9))])
        self.assertEqual(got[:2], (16, 0))
        h = Set([w1()], [shear(89, 89, 131, 95, registration=reg(max_in=6.0))])
        self.assertEqual(h.order()[DIS][1], 16)
        self.assertIn("alignment is off by up to 6 in", everything(h))

    def test_two_other_members_must_stand_where_the_architect_draws_them(self):
        st = [shear(89, 89, 131, 95)]
        for name, kw in {"no other member": {"anchors": False},
                         "the architect draws no column there": {"columns": []},
                         "only one matches": {"columns": ARCH_COLUMNS[:1]},
                         "they stand a wall's spacing away": {"columns": [[x0, y0 + 40, x1, y1 + 40]
                                                                         for x0, y0, x1, y1 in ARCH_COLUMNS]}}.items():
            h = Set([w1()], st, **kw)
            self.assertEqual(h.order()[DIS][1], 16, name)
            self.assertIn("could not be checked against two other members", everything(h), name)

    def test_one_floor_in_the_stored_rows_is_a_list_of_one(self):
        h = Set([w1(page=18)], [], page=18, title=TYPICAL, stamped=("5",))
        rows = h.order()
        self.assertEqual(rows[DIS][1], 16)                                       # floor 5 only, not three times
        asked = [q for q in h.questions() if q["unit"] == "floors"]
        self.assertEqual(len(asked), 1)
        self.assertIn("the plan on A-18", str(rows[DIS]))
        self.assertTrue(str(rows[DIS][3]).startswith("No, at least "))

    def test_the_structural_thickness_stands(self):
        s1 = wall(40.0, 0, thick=12.0, kind="concrete",
                  tag_conflict={"tag": "S1", "legend_in": [10.0], "legend_kind": "concrete", "measured_in": 12.0})
        h = Set([s1], [shear(89, 89, 131, 95, thick=12.0)])
        rows = h.order()
        self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 40)
        self.assertIn("S1: Legend says 10 in, drawn 12 in. The structural plan draws it 12 in. Ask the architect",
                      str([c for r in h.workbook()["What to order"].values for c in r]))
        # a structural wall of another thickness is not this wall: it decides nothing
        rows = Set([s1], [shear(89, 89, 131, 95, thick=10.0)]).order()
        self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 40)
        self.assertNotIn("Concrete walls, 10 in (length)", rows)


class AnotherThickness(unittest.TestCase):
    """A structural wall of another thickness in the same place decides no quantity, and is not silent."""
    SAID = "draws a 10 in wall here. Ask the architect"

    def build(self, walls, st=None, **kw):
        h = Set(walls, st if st is not None else [shear(89, 89, 131, 95, thick=10.0)], **kw)
        found = [f for f in h.get("drawing-disagreements").json()["findings"] if f["kind"] == "drawings_disagree_wall"]
        return h, [f["sentence"] for f in found]

    def s1(self, k=0):
        return wall(40.0, k, thick=12.0, kind="concrete",
                    tag_conflict={"tag": "S1", "legend_in": [10.0], "legend_kind": "concrete", "measured_in": 12.0})

    def test_the_feet_stay_and_the_note_and_the_list_say_it(self):
        for name, w in (("tagged", self.s1()), ("no tag", wall(40.0, 0, thick=12.0, kind="concrete"))):
            h, found = self.build([w])
            rows = h.order()
            self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 40, name)
            self.assertNotIn("Concrete walls, 10 in (length)", rows, name)
            self.assertRegex(everything(h), r"The structural plan \(S-[\w.]+\) " + self.SAID, name)
            self.assertEqual(len(found), 1, name)
            for part in ("12 in", "10 in", "40 ft", "Ask the architect"):
                self.assertIn(part, found[0], name)

    def test_counted_is_said_only_of_a_wall_that_is_counted(self):
        _h, found = self.build([wall(40.0, 0, thick=12.0, kind="concrete")])
        self.assertIn("They are counted at 12 in.", found[0])
        w = wall(40.0, 0, thick=12.0, kind="concrete")
        w["status"] = "unproven"
        w["payload"].pop("proof_by", None)
        h, found = self.build([w])
        self.assertNotIn("Concrete walls, 12 in (length)", h.order())            # (open: in no figure)
        self.assertEqual(len(found), 1, found)
        self.assertNotIn("are counted at", found[0])
        self.assertIn("Not counted yet, it waits for your answer.", found[0])
        self.assertIn("40 ft", found[0])
        second = wall(20.0, 1, thick=12.0, kind="concrete")
        second["status"] = "unproven"
        second["payload"].pop("proof_by", None)
        _h, found = self.build([wall(10.0, 0, thick=12.0, kind="concrete"), second],
                               [shear(89, 89, 131, 95, thick=10.0), shear(89, 119, 131, 125, thick=10.0)])
        for part in ("30 ft", "10 ft are counted at 12 in", "20 ft not counted yet"):
            self.assertIn(part, found[0])

    def test_a_wall_check_that_fails_is_said_and_drops_nothing_else(self):
        from unittest.mock import patch
        import server
        h = Set([self.s1(), wall(5.0, 1, thick=6.0, kind="concrete", wtype="P1E", legend_missing=True)],
                [shear(89, 89, 131, 95, thick=10.0)])
        whole = h.get("drawing-disagreements").json()
        self.assertEqual(whole["slab_unread"], "")
        others = [f for f in whole["findings"] if f["kind"] != "drawings_disagree_wall"]
        self.assertTrue(others)

        def boom(*a, **kw):
            raise KeyError("a row the takeoff cannot take")
        for name, target in (("takeoff", (wc, "takeoff")), ("structure", (server, "_wall_structure"))):
            with patch.object(*target, boom), self.assertLogs(server.logger, "ERROR") as logs:
                r = h.get("drawing-disagreements")
            self.assertEqual(r.status_code, 200, (name, r.text[:200]))
            got = r.json()
            self.assertEqual(got["findings"], others, name)
            self.assertEqual(got["slab_unread"], server.WALL_DIFF_UNREAD, name)
            self.assertIn("KeyError", " ".join(logs.output), name)
        with patch.object(wc, "takeoff", boom):
            got = h.get("drawing-disagreements").json()
        self.assertNotEqual(got["state"], "none", got)

    def test_once_per_type_and_pair_with_the_feet(self):
        second = wall(20.0, 1, thick=12.0, kind="concrete")
        h, found = self.build([wall(10.0, 0, thick=12.0, kind="concrete"), second],
                              [shear(89, 89, 131, 95, thick=10.0), shear(89, 119, 131, 125, thick=10.0)])
        self.assertEqual(len(found), 1, found)
        self.assertIn("30 ft", found[0])

    def test_an_alignment_that_is_not_proven_says_nothing_of_thickness(self):
        w = wall(40.0, 0, thick=12.0, kind="concrete")
        for name, st, kw in (("registration", [shear(89, 89, 131, 95, registration=reg(max_in=6.0))], {}),
                             ("no members", [shear(89, 89, 131, 95)], {"anchors": False})):
            h, found = self.build([w], st, **kw)
            self.assertEqual(found, [], name)
            self.assertNotIn("draws a 10 in wall", everything(h), name)

    def test_the_same_thickness_says_nothing(self):
        h, found = self.build([wall(40.0, 0, thick=10.0, kind="concrete")])
        self.assertEqual(found, [])
        self.assertNotIn("draws a 10 in wall", everything(h))


class TwoOtherMembers(unittest.TestCase):
    """The alignment is shown by two members that are not one member read twice, nor the wall being settled."""
    W = [100, 100, 700, 106]                              # the wall being settled
    COLS = [[100, 300, 112, 312], [500, 300, 512, 312], [900, 300, 912, 312]]
    ON_LINE = [[800, 100, 900, 106], [1000, 100, 1100, 106]]

    def row(self, box, element="shear_wall", thick=8.0):
        return {**shear(*box, thick=thick), "element": element}

    def col(self, box):
        return self.row(box, "column", 12.0)

    def says(self, rows, walls_drawn=(), columns=None):
        from lib import plan_wall_evidence as ev
        d = {"track": "filed", "floors": [2], "page_id": "pg15", "columns": self.COLS if columns is None else columns}
        return ev.shear_wall_at(ev.concrete_walls(rows), d, 2, self.W, 8.0, list(walls_drawn))

    def assert_not_checked(self, got, name):
        self.assertIn("two other members", got.get("why", ""), (name, got))

    def test_two_columns_apart_settle(self):
        got = self.says([self.row(self.W), self.col(self.COLS[0]), self.col(self.COLS[1])])
        self.assertEqual(got.get("thick_in"), 8.0, got)

    def test_one_column_read_twice_is_one(self):
        for dx in (0.0, 0.3, 1.0):
            again = [self.COLS[0][0] + dx, 300, self.COLS[0][2] + dx, 312]
            self.assert_not_checked(self.says([self.row(self.W), self.col(self.COLS[0]), self.col(again)]), dx)

    def test_one_wall_as_two_rows_or_two_segments_is_one(self):
        other = [100, 400, 400, 406]
        for name, rows in (("overlapping", [other, [100, 400, 399, 406]]),
                           ("split", [[100, 400, 250, 406], [250, 400, 400, 406]]),
                           ("in line", [[100, 400, 250, 406], [280, 400, 400, 406]])):
            got = self.says([self.row(self.W), *[self.row(b) for b in rows]], walls_drawn=[other])
            self.assert_not_checked(got, name)

    def test_the_wall_being_settled_is_not_another_member_of_itself(self):
        for name, extra in (("twice", [[100.4, 100, 700.4, 106]]), ("segments", [[700, 100, 800, 106]]),
                            ("further along", [[800, 100, 900, 106]])):
            got = self.says([self.row(self.W), *[self.row(b) for b in extra], self.col(self.COLS[0])], walls_drawn=extra)
            self.assert_not_checked(got, name)

    def test_one_of_the_two_stands_away_from_the_walls_line(self):
        on_line = [[800, 97, 812, 109], [1000, 97, 1012, 109]]
        got = self.says([self.row(self.W), *[self.col(b) for b in on_line]], columns=on_line)
        self.assert_not_checked(got, "both on the line")
        got = self.says([self.row(self.W), self.col(on_line[0]), self.col(self.COLS[1])], columns=on_line + self.COLS)
        self.assertEqual(got.get("thick_in"), 8.0, got)

    def test_splitting_and_jitter_never_add_a_member(self):
        from lib import plan_wall_evidence as ev
        rng = random.Random(1134)
        for case in range(200):
            rows = []
            for slot in rng.sample(range(16), rng.randint(1, 6)):         # each in its own place, far from the rest
                x = 100 + (slot % 4) * 300 + (slot // 4) * 40                  # (no two on one line)
                y = 100 + (slot // 4) * 300 + (slot % 4) * 40
                kind = rng.choice(("column", "across", "up"))
                box = {"column": [x, y, x + 12, y + 12], "across": [x, y, x + 120, y + 6], "up": [x, y, x + 6, y + 120]}[kind]
                rows.append(self.col(box) if kind == "column" else self.row(box))
            want = len(ev.independent(ev.concrete_walls(rows)))
            self.assertEqual(want, len(rows), case)
            read = []
            for r in rows:
                (x0, y0), _b, (x1, y1), _d = r["polygon_a"]
                boxes = [[x0, y0, x1, y1]]
                if rng.random() < 0.6:                                     # split along the long side
                    cut = rng.uniform(0.3, 0.7)
                    if x1 - x0 >= y1 - y0:
                        m = x0 + (x1 - x0) * cut
                        boxes = [[x0, y0, m, y1], [m, y0, x1, y1]]
                    else:
                        m = y0 + (y1 - y0) * cut
                        boxes = [[x0, y0, x1, m], [x0, m, x1, y1]]
                for b in boxes + ([rng.choice(boxes)] if rng.random() < 0.5 else []):   # and read again, a little off
                    jx, jy = rng.uniform(-1, 1), rng.uniform(-1, 1)
                    read.append(self.row([b[0] + jx, b[1] + jy, b[2] + jx, b[3] + jy], r["element"],
                                         r["attrs"]["thickness_in"]))
            self.assertEqual(len(ev.independent(ev.concrete_walls(read))), want, case)


def box(word, x, y):
    return (word, x, y - 3, x + 5.0 * len(word), y + 3, "ltr")


def line(y, text, x=60.0):
    out = []
    for word in text.split():
        out.append(box(word, x, y))
        x += 5.0 * len(word) + 4
    return out


class Words(unittest.TestCase):
    def words(self, *boxes):
        from lib import plan_wall_evidence as ev
        rows = [{"tag": "W2", "x": 24.0, "y": 100.0}, {"tag": "P1B", "x": 24.0, "y": 180.0}]
        return ev.legend_words([box("W-2", 17, 100), box("W-3", 17, 118), box("P1B", 17, 180), *boxes], rows)

    def test_the_word_after_a_tags_name_is_that_tags_alone(self):
        got = self.words(*line(92, '10" 3HRS FIRE RATED -'), *line(104, "CONCRETE W/ STUCCO"), *line(116, "EXT. WALL (W-3 CMU)"),
                         *line(180, '6" FIRE RATED MASONRY EQ. INTERIOR WALL'))
        self.assertEqual(got["block"], ["W3"])
        self.assertEqual(got["tags"], ["P1B", "W2", "W3"])

    def test_the_closed_list(self):
        for said in ("CMU WALL", "CONCRETE BLOCK WALL", "MASONRY UNIT WALL", "BLOCK WALL"):
            self.assertEqual(self.words(*line(180, said))["block"], ["P1B"], said)
        for said in ("MASONRY EQ. INTERIOR WALL", "BRICK MASONRY", "WOOD BLOCKING", "CONCRETE WALL", "CMU EQ. RATING"):
            self.assertEqual(self.words(*line(180, said))["block"], [], said)


class Block(unittest.TestCase):
    def test_a_block_wall_is_neither_concrete_nor_framing(self):
        h = Set([wall(20.0, 0, wtype="P1A"), wall(30.0, 1, thick=10.0, kind="concrete"),
                 wall(5.0, 2, thick=8.0, kind="concrete", wtype="W3", legend_block=True),
                 wall(7.0, 3, thick=6.0, wtype="P1B")])
        rows = h.order()
        self.assertEqual(rows[BLOCK][1], 5)
        self.assertEqual(rows[FRAMED][1], 27)
        self.assertEqual(rows["Concrete walls, 10 in (length)"][1], 30)
        self.assertNotIn("Concrete walls, 8 in (length)", rows)
        self.assertNotIn("Wall type W3 (length)", rows)
        self.assertEqual(rows[BLOCK][0] if False else h.screen()[0]["lf_block"], {"8": 5.0})
        self.assertIn("Block walls (CMU): 5.0 ft", h.head())
        self.assertIn("block walls (CMU), 8 in 5.0 LF", h.summary()[0]["line"])
        self.assertRegex(h.pdf(), r"Block walls \(CMU\), 8 in \(length\)</td><td class='n'>5<")
        self.assertEqual(h.screen()[0]["lf_total"], 62.0)
        self.assertEqual(h.get("wall-takeoff").json()["building"]["filed"]["lf"], 62.0)
        self.assertAlmostEqual(model_wall_lf(h), 62.0, delta=0.05)
        wb = h.workbook()
        masonry = [r[6] for n in wb.sheetnames if n.startswith("Details") and n.endswith(" Masonry")
                   for r in wb[n].iter_rows(values_only=True) if str(r[2]).startswith("Gross LF")]
        self.assertEqual(masonry, [5])
        self.assertEqual([q for q in h.questions() if q["unit"] == "wall_type"], [])


P1D = [{"thickness_in": 10.0, "fill": "framed", "says": "10\" MOLD RESIST. CHASE INTERIOR WALL"},
       {"thickness_in": 8.0, "fill": "concrete", "says": "8\" CONCRETE WALL WITH FURRING"},
       {"thickness_in": 6.0, "fill": "concrete", "says": "6\" CONCRETE WALL"}]


def p1d(lf, k, thick, kind="partition", **extra):
    return wall(lf, k, wtype="P1D", thick=thick, kind=kind, legend_rows=P1D, **extra)


class OneTagForThreeWalls(unittest.TestCase):
    def test_one_item_for_the_architect(self):
        h = Set([p1d(10.0, 0, 10.0),
                 wall(5.0, 1, thick=6.0, kind="concrete", wtype="P1E", legend_missing=True),
                 wall(5.0, 2, thick=8.0, kind="concrete", wtype="P1F", legend_missing=True),
                 wall(5.0, 3, thick=8.0, kind="concrete", wtype="P1G", legend_missing=True)])
        got = h.get("drawing-disagreements").json()
        mine = [f for f in got["findings"] if f["kind"] == "drawings_disagree_legend"]
        self.assertEqual(got["state"], "found")
        self.assertEqual([f["sentence"] for f in mine],
                         ["The legend uses P1D for three different walls (10 in chase wall, 8 in concrete wall with furring, "
                          "6 in concrete wall), and the plan uses P1E, P1F and P1G, which the legend does not have. "
                          "Ask the architect which wall each one is."])

    def test_a_wall_that_fits_one_row_is_not_asked(self):
        h = Set([p1d(10.0, 0, 10.0), p1d(5.0, 1, 6.0, kind="concrete")])
        self.assertEqual([q for q in h.questions() if q["unit"] == "wall_type"], [])
        rows = h.order()
        self.assertEqual(rows["Wall type P1D (length)"][1], 10)
        self.assertEqual(rows["Concrete walls, 6 in (length)"][1], 5)

    def test_a_wall_that_fits_no_row_is_asked_and_the_pick_decides_the_material(self):
        h = Set([p1d(10.0, 0, 10.0), p1d(12.0, 1, 11.2)])
        qs = [q for q in h.questions() if q["unit"] == "wall_type"]
        self.assertEqual(len(qs), 1)
        q = qs[0]
        self.assertEqual(q["question"], "11 in walls tagged P1D: 12 ft on 1 floor plan. The legend uses P1D for three walls. Which are they?")
        self.assertEqual([c["text"] for c in q["choices"]],
                         ["P1D: 10 in chase wall", "P1D: 8 in concrete wall with furring", "P1D: 6 in concrete wall"])
        self.assertEqual(q["lf"], 12.0)
        self.assertIn("at least", str(h.order()[FRAMED][3]))
        body = {"answer": "yes", "choice": q["choices"][1]["value"], "geometry_hash": q["geometry_hash"], "rev": q["rev"],
                "evidence_hash": q["evidence_hash"]}
        r = run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json=body))
        self.assertEqual(r.status_code, 200, r.text)
        rows = h.order()
        self.assertEqual(rows["Wall type P1D (length)"][1], 10)
        self.assertEqual(rows["Concrete walls, 11 in (length)"][1], 12)
        self.assertNotIn("at least", str(rows[FRAMED][3]))


if __name__ == "__main__":
    unittest.main()
