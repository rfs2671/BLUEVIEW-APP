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


def reg(**over):
    return {"verdict": "usable", "usable": True, "max_in": 1.0, "rms_in": 0.4, "best_peak_anchors": 900, "margin": 5.0,
            "anchor_fraction": 0.9, **over}


def shear(x0, y0, x1, y1, *, level="FLOOR_2", thick=10.0, page=15, registration=None, material="concrete", ident="s1"):
    return {"_id": ident, "track": "filed", "level": level, "element": "shear_wall", "tag": None, "placement": "placed",
            "polygon_a": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            "a_sheet": {"page_id": f"pg{page}", "file_id": "F", "page_number": page},
            "s_sheet": {"sheet_number": "S-201.00"}, "registration": registration or reg(),
            "attrs": {"material": material, "thickness_in": thick, "drawn_as": "at_level", "skew_deg": 0.0}}


class Set(App):
    def __init__(self, walls, structure=(), page=15):
        super().__init__([F.oracle(page, [(["2A"], 100, 100)]), *walls])
        self.db["plan_structural"].docs[:] = [{**r, "project_id": str(PROJ)} for r in structure]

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

    def test_the_structural_thickness_stands(self):
        s1 = wall(40.0, 0, thick=12.0, kind="concrete",
                  tag_conflict={"tag": "S1", "legend_in": [10.0], "legend_kind": "concrete", "measured_in": 12.0})
        h = Set([s1], [shear(89, 89, 131, 95, thick=12.0)])
        rows = h.order()
        self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 40)
        self.assertIn("S1: Legend says 10 in, drawn 12 in. The structural plan draws it 12 in. Ask the architect",
                      str([c for r in h.workbook()["What to order"].values for c in r]))
        rows = Set([s1], [shear(89, 89, 131, 95, thick=10.0)]).order()
        self.assertEqual(rows["Concrete walls, 10 in (length)"][1], 40)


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
        self.assertEqual(q["question"], "These 11 in walls are tagged P1D: 1 wall on 1 floor plan. The legend uses P1D for three walls. Which are they?")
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
