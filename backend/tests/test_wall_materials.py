"""CONCRETE IS THE CONCRETE TRADE'S, AND A WALL WITH NO TAG IS ASKED ABOUT (coordinator rulings, 2026-12-23).

Real requests through server.app (the harness of tests/test_walls_confirmed_everywhere.py).

  concrete        a wall filled as concrete on the drawing is never framing, sheetrock or the framed total: its own
                  line by drawn thickness, on every screen and download
  thickness only  the legend draws the type as concrete too, at another thickness: concrete, at the drawn one, said
  disagree        the tag says framed and the drawing says concrete: its own line, in neither total, both "at least"
  no tag          one question per thickness per set; the answer covers the pieces it showed and no others
  furring         a piece the paint or the tag proves is furring counts on both screens
  adds up         framed + type not shown + concrete + disagree + furring = everything counted, on random mixes
Run alone: python -m pytest tests/test_wall_materials.py
"""
from __future__ import annotations

import random
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_walls_confirmed_everywhere import App, identity, model_wall_lf, number, sheet_rows  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

PAINT = "the architect's wall shading"
FRAMED = "Framed walls (length)"
NOT_SHOWN = "Type not shown (length)"


def wall(lf, k, *, wtype=None, thick=4.0, kind="partition", status=None, options=(), page=15, **extra):
    """One wall proven by the paint, k places down the sheet."""
    w = F.wall(page, 90, 90 + 30 * k, status=status or ("typed" if wtype else "untyped"), lf=lf, thick=thick, wtype=wtype)
    w["_id"] = extra.pop("rid", f"m{page}-{k}")
    w["payload"].update({"wall_kind": kind, "proof_by": PAINT, **extra})
    if options:
        w["payload"]["type_options"] = [{"tag": t, "says": f"{t} PARTITION"} for t in options]
    return w


def app(*walls):
    return App([F.oracle(15, [(["2A"], 100, 100)]), *walls])


def order(h):
    return sheet_rows(h.workbook(), "What to order")


def conflict(tag, legend_in, legend_kind, measured):
    return {"tag": tag, "legend_in": [legend_in], "legend_kind": legend_kind, "measured_in": measured}


def framed_and_concrete():
    return [wall(20.0, 0, wtype="P1A"), wall(30.0, 1, thick=12.0, kind="concrete"),
            wall(7.0, 2, thick=8.0, kind="concrete", wtype="W3", legend_fill="concrete"),
            wall(5.0, 3)]


class Concrete(unittest.TestCase):
    def test_it_is_never_framing_and_has_its_own_line_by_thickness(self):
        h = app(*framed_and_concrete())
        rows = order(h)
        self.assertEqual(rows[FRAMED][1], 20)
        self.assertEqual(rows[NOT_SHOWN][1], 5)
        self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 30)
        self.assertEqual(rows["Concrete walls, 8 in (length)"][1], 7)
        self.assertNotIn("Wall type W3 (length)", rows)
        self.assertNotIn("All walls (length)", rows)
        f = h.screen()[0]
        self.assertEqual(f["lf_by_type"], {"P1A": 20.0, "type not shown": 5.0})
        self.assertEqual(f["lf_concrete"], {"12": 30.0, "8": 7.0})
        self.assertEqual(f["lf_total"], 62.0)
        line = h.summary()[0]["line"]
        self.assertIn("concrete walls, 12 in 30.0 LF", line)
        page = h.pdf()
        self.assertRegex(page, r"Concrete walls, 12 in \(length\)</td><td class='n'>30<")
        wb = h.workbook()
        for name in wb.sheetnames:
            if name.startswith("Details") and name.endswith(" Walls"):
                got = str([list(r) for r in wb[name].iter_rows(values_only=True)])
                self.assertNotIn("W3", got)
        conc = [list(r) for n in wb.sheetnames if n.startswith("Details") and n.endswith(" Concrete")
                for r in wb[n].iter_rows(values_only=True)]
        self.assertEqual(sorted(r[6] for r in conc if str(r[0]).startswith("Concrete walls") and str(r[2]).startswith("Gross")), [7, 30])
        self.assertAlmostEqual(model_wall_lf(h), 62.0, delta=0.05)
        head = h.get("wall-takeoff").json()["headline"]
        self.assertIn("Framed walls: 20.0 ft", head)
        self.assertIn("Concrete walls: 37.0 ft", head)

    def test_a_concrete_wall_is_never_asked_what_type_it_is(self):
        h = app(wall(30.0, 1, thick=12.0, kind="concrete", options=("W1",)))
        self.assertEqual([q for q in h.questions() if q["unit"] == "wall_type"], [])

    def test_the_same_wall_at_another_thickness_is_that_type_and_says_so(self):
        h = app(wall(40.0, 0, thick=12.0, kind="concrete", tag_conflict=conflict("S1", 10.0, "concrete", 12.0)),
                wall(40.0, 1, thick=2.0, kind="furring", wtype="furring"))
        rows = order(h)
        self.assertEqual(rows["Concrete walls, 12 in (length)"][1], 40)
        self.assertIn("S1: Legend says 10 in, drawn 12 in. Ask the architect", str([c for r in h.workbook()["What to order"].values for c in r]))
        self.assertEqual(rows["Furring on concrete walls (length)"][1], 40)
        f = h.screen()[0]
        self.assertEqual([(c["type"], c["thickness_in"], c["lf"]) for c in f["concrete"]], [("S1", 12, 40.0)])

    def test_tag_says_framed_and_the_drawing_says_concrete(self):
        h = app(wall(20.0, 0, wtype="P1A"), wall(30.0, 1, thick=8.0, kind="concrete"),
                wall(96.0, 2, thick=12.0, kind="concrete", tag_conflict=conflict("W1", 12.0, "framed", 12.0)),
                wall(9.0, 3, thick=8.0, kind="concrete", wtype="P1E", legend_fill="framed"))
        rows = order(h)
        self.assertEqual(rows[FRAMED][1], 20)
        self.assertEqual(rows["Concrete walls, 8 in (length)"][1], 30)
        self.assertEqual(rows["W1: the drawing and the legend disagree (length)"][1], 96)
        self.assertEqual(rows["P1E: the drawing and the legend disagree (length)"][1], 9)
        for k in (FRAMED, "Concrete walls, 8 in (length)", "W1: the drawing and the legend disagree (length)"):
            self.assertTrue(str(rows[k][3]).startswith("No, at least "), (k, rows[k]))
        self.assertEqual(h.screen()[0]["lf_conflict"], {"P1E": 9.0, "W1": 96.0})


class NoTag(unittest.TestCase):
    def rows(self, extra=()):
        return [F.oracle(15, [(["2A"], 100, 100)]), wall(20.0, 0, options=("P2", "P3")), wall(1.5, 1, options=("P2", "P3")),
                wall(11.0, 2, thick=6.0, options=("P1A",)), wall(3.0, 3, thick=7.0), *extra]

    def types(self, h):
        return [q for q in h.questions() if q["unit"] == "wall_type"]

    def pick(self, h, q, value, choice=None, who="admin"):
        from test_walls_confirmed_everywhere import run
        body = {"answer": value, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"]}
        if choice:
            body["choice"] = choice
        return run(h.send(who, "POST", f"wall-questions/{q['id']}/answer", json=body))

    def test_one_question_per_thickness_with_the_legend_types_of_it(self):
        h = App(self.rows())
        qs = {q["thickness_in"]: q for q in self.types(h)}
        self.assertEqual(sorted(qs), [4, 6])                         # 7 in: the legend has no type to offer
        self.assertEqual(qs[4]["question"], "4 in walls with no tag: 22 ft on 1 floor plan. What type are they?")
        self.assertEqual([c["value"] for c in qs[4]["choices"]], ["P2", "P3"])
        self.assertIsNone(qs[4]["prefill"])
        self.assertEqual(qs[6]["prefill"], "P1A")
        self.assertIsNone(qs[6]["answer"])                           # pre-filled is not answered
        self.assertEqual(order(h)[NOT_SHOWN][1], 35.5)
        # no framed wall is found yet: no "at least 0 feet" line, one that says none is counted yet
        self.assertNotIn(FRAMED, order(h))
        self.assertIn("Framed walls: none counted yet", [r[0] for r in h.workbook()["What to order"].values if r])
        self.assertEqual(len(h.blue(qs[4])), 2)

    def test_the_answer_types_the_pieces_it_showed_everywhere(self):
        h = App(self.rows())
        q = next(x for x in self.types(h) if x["thickness_in"] == 4)
        self.assertEqual(self.pick(h, q, "yes", "P1A").status_code, 422)      # not one of this thickness
        self.assertEqual(self.pick(h, q, "yes", "P2").status_code, 200)
        rows = order(h)
        self.assertEqual(rows["Wall type P2 (length)"][1], 21.5)
        self.assertEqual(rows[NOT_SHOWN][1], 14)
        self.assertEqual(rows[FRAMED][1], 21.5)
        self.assertAlmostEqual(model_wall_lf(h), 35.5, delta=0.05)
        stored = h.db[wc.COLLECTION].docs[0]
        self.assertEqual((stored["choice"], len(stored["pieces"])), ("P2", 2))
        self.assertEqual(next(x for x in self.types(h) if x["thickness_in"] == 4)["answer"], "yes")

    def test_reading_again_asks_only_for_the_added_piece(self):
        h = App(self.rows())
        q = next(x for x in self.types(h) if x["thickness_in"] == 4)
        self.assertEqual(self.pick(h, q, "yes", "P3").status_code, 200)
        h.read(self.rows(extra=[wall(8.0, 7, options=("P2", "P3"))]))
        q = next(x for x in self.types(h) if x["thickness_in"] == 4)
        self.assertIsNone(q["answer"])
        self.assertEqual(q["lf"], 8.0)
        self.assertEqual(len(h.blue(q)), 1)
        self.assertEqual(order(h)["Wall type P3 (length)"][1], 21.5)
        self.assertEqual(self.pick(h, q, "yes", "P2").status_code, 200)
        rows = order(h)
        self.assertEqual((rows["Wall type P2 (length)"][1], rows["Wall type P3 (length)"][1]), (8, 21.5))

    def test_different_types_and_not_sure_leave_them_not_shown(self):
        h = App(self.rows())
        for value, asked in (("not_sure", "not_sure"), ("no", "no")):
            q = next(x for x in self.types(h) if x["thickness_in"] == 4)
            self.assertEqual(self.pick(h, q, value).status_code, 200)
            self.assertEqual(order(h)[NOT_SHOWN][1], 35.5)
            self.assertEqual(next(x for x in self.types(h) if x["thickness_in"] == 4)["answer"], asked)

    def test_the_group_is_the_legends_thickness_and_no_concrete_type_is_offered(self):
        four = wall(10.0, 0, thick=4.6, options=("P2",))
        four["payload"]["type_options"][0]["thickness_in"] = 4.0
        ten = wall(10.0, 1, thick=10.0, options=("P1D", "S1"))
        for o, fill in zip(ten["payload"]["type_options"], ("framed", "concrete")):
            o.update({"thickness_in": 10.0, "fill": fill})
        got = {q["thickness_in"]: [c["value"] for c in q["choices"]] for q in app(four, ten).questions()
               if q["unit"] == "wall_type"}
        self.assertEqual(got, {4: ["P2"], 10: ["P1D"]})

    def test_at_most_eight_thickness_questions_a_set(self):
        h = app(*[wall(10.0 + t, t, thick=float(t), options=("Q",)) for t in range(3, 14)])
        got = [q["thickness_in"] for q in h.questions() if q["unit"] == "wall_type"]
        self.assertEqual(sorted(got), list(range(6, 14)))


class Furring(unittest.TestCase):
    def test_thin_paint_that_is_furring_counts_on_both_screens(self):
        h = app(wall(20.0, 0, wtype="P1A"), wall(10.0, 1, thick=2.0, kind="furring", wtype="furring"))
        self.assertEqual(order(h)["Furring on concrete walls (length)"][1], 10)
        wb = h.workbook()
        got = [r[6] for n in wb.sheetnames if n.startswith("Details") and n.endswith(" Walls")
               for r in wb[n].iter_rows(values_only=True) if "furring" in str(r[0]).lower() and str(r[2]).startswith("Gross")]
        self.assertEqual(got, [10])


def mixes(rng):
    """A random legend and a random floor of walls read against it."""
    legend = {}
    for i in range(rng.choice([0, 1, 3, 5])):
        legend[f"T{i}"] = (rng.choice([4, 4, 6, 8, None]), rng.choice(["framed", "framed", "concrete"]))
    walls = []
    for k in range(rng.randint(1, 9)):
        thick = float(rng.choice([4, 4, 6, 8, 12]))
        kind = rng.choice(["partition", "partition", "concrete", "furring"])
        lf = rng.choice([1.25, 3.0, 10.0, 17.5])
        opts = tuple(t for t, (th, _f) in legend.items() if th == thick)
        extra = {}
        wtype = None
        if kind == "furring":
            wtype, thick = "furring", rng.choice([2.0, 3.0])
        elif legend and rng.random() < 0.5:
            tag, (th, fill) = rng.choice(sorted(legend.items()))
            if kind == "concrete" and rng.random() < 0.5:
                extra["tag_conflict"] = conflict(tag, float(th or 6), fill, thick)
            else:
                wtype = tag
                extra["legend_fill"] = fill
        if wtype and wtype != "furring" and rng.random() < 0.2:
            extra["legend_block"] = True
        walls.append(wall(lf, k, thick=thick, kind=kind, wtype=wtype, options=() if wtype else opts, **extra))
    return walls


class AddsUp(unittest.TestCase):
    def check(self, h, where):
        rows = order(h)
        screen = h.screen()
        counted = sum(f["counted_lf"] for f in screen)
        furring = sum((f["lf_furring"] or 0) for f in screen)
        parts = [k for k in rows if k in (FRAMED, NOT_SHOWN) or k.startswith(("Concrete walls, ", "Block walls (CMU), "))
                 or "legend disagree" in k]
        got = sum(number(rows[k][1]) for k in parts)
        self.assertAlmostEqual(got, counted - furring, delta=0.06, msg=(where, rows))
        typed = sum(number(r[1]) for k, r in rows.items() if k.startswith("Wall type ") and k.endswith("(length)"))
        self.assertAlmostEqual(typed, number(rows[FRAMED][1]) if FRAMED in rows else 0.0, delta=0.06, msg=where)
        self.assertAlmostEqual(sum(b["lf"] for b in h.get("wall-takeoff").json()["building"].values()), got, delta=0.06, msg=where)
        self.assertAlmostEqual(model_wall_lf(h), got, delta=0.06, msg=where)
        # no concrete wall is in a framing or sheetrock line
        wb = h.workbook()
        framing = sum(float(r[6] or 0) for n in wb.sheetnames if n.startswith("Details") and n.endswith(" Walls")
                      for r in wb[n].iter_rows(values_only=True)
                      if str(r[2]).startswith("Gross LF") and "furring" not in str(r[0]).lower())
        concrete = sum(number(rows[k][1]) for k in rows if k.startswith("Concrete walls, "))
        self.assertLessEqual(framing + concrete, got + 0.06, where)

    def test_random_legends(self):
        for seed in range(12):
            rng = random.Random(seed)
            h = app(*mixes(rng))
            self.check(h, seed)
            for q in [q for q in h.questions() if q["unit"] == "wall_type"]:
                value = rng.choice(["yes", "yes", "no", "not_sure"])
                choice = rng.choice(q["choices"])["value"] if value == "yes" else None
                r = NoTag.pick(None, h, next(x for x in h.questions() if x["id"] == q["id"]), value, choice)
                self.assertEqual(r.status_code, 200, (seed, r.text))
                self.check(h, (seed, q["id"], value))


if __name__ == "__main__":
    unittest.main()
