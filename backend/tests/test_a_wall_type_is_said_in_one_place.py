"""A WALL'S TYPE IS SAID IN ONE PLACE (2026-12-24; lib.plan_wall_type, read by lib.plan_takeoff_trades.wall_lines and its
exports, lib.plan_model3d.build_track), and what is held back is said with its feet (lib.plan_takeoff_plain).

  * the takeoff, the plain page and the 3D model say the same type of the same wall, before and after every answer;
  * a Yes about walls drawn off their legend covers exactly the walls pictured: a wall read later is asked again;
  * the trades of a type are its legend entry's own materials: poured concrete is never framing, and a type whose entry
    names no material has a length and no trade;
  * feet tagged with a type and not counted are named beside that type, with why, and the type is "at least".
Invented legends and walls only.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402
import test_a_wall_legend_is_read_across_the_set as LG  # noqa: E402
import test_a_wall_with_no_tag_is_asked_by_thickness as TH  # noqa: E402
import test_plan_model3d as M3  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_model3d as M  # noqa: E402

T0 = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)
ENTRIES = (
    LG.entry("2", "EXTERIOR METAL STUD WALL", 100, 100, ['1 LAYER OF 5/8" TYPE "X" GYPSUM BOARD', '6" STL STUDS'], side_dims=['6"'])
    + LG.entry("5", "EXTERIOR CONCRETE WALL", 100, 400, ['12" POURED CONCRETE WALL', '7/8" HAT CHANNEL', '1 LAYER OF 5/8" GYPSUM BOARD'],
               side_dims=["1'-2\""])
    + LG.entry("1", "FOUNDATION WALL", 100, 700, ['12" POURED CONCRETE WALL'], side_dims=["1'-0\""])
    + LG.entry("7", "FIRE RATED WALL", 100, 1000, ["(2 HOUR RATED)"], side_dims=['8"']))
LEG = ("A-102", 37, ENTRIES)


def floor(walls, page_id="p2", sheet="A-101", title="SECOND FLOOR PLAN"):
    """One floor's rows: `walls` [(tag or None, y, length_in, t_in)]."""
    dr, ws = [], []
    for text, y, n, t in walls:
        if text:
            d, w = G.tagged("A-WALL", y, n, t, text=text)
            dr, ws = dr + d, ws + w
        else:
            dr.append(G.h_wall("A-WALL", y, 100, n, t))
    return G._rows(G.read(dr, ws), sheet=sheet, title=title, page_id=page_id)


def legend(rows):
    from lib import plan_wall_legend as wl
    return wl.apply(LG._found(LEG), rows, track="filed")


def unit(rows, kind):
    us = [u for u in lq.units(rows) if u["kind"] == kind]
    assert len(us) == 1, us
    return us[0]


def say(u, value, who="Ann", prior=None):
    return {u["id"]: {**lq.make_answer("p", "c", u, value, user_id=who, name=who, role="pm", now=T0, prior=prior), "rev": 1}}


def lines(rows, answers=None, basis="Gross LF"):
    return sorted((l.item, l.basis, l.qty) for l in G._takeoff(rows, answers).lines if l.basis.startswith(basis))


def model_types(rows, answers=None):
    """{wall row's place: (the type the 3D model states, its words)}."""
    for i, r in enumerate(rows):
        r.setdefault("_id", f"w{i}")
        if r["payload"].get("kind") == "wall":
            r["payload"]["floor"] = "FLOOR_2"
    m = M.build_track("filed", wall_rows=rows, structure_rows=[], stack_rows=[], area_rows=[], level_record=M3.LEVELS,
                      registrations=[M3.reg("FLOOR_2", base=True)], layer_answers=answers or {})
    assert m["status"] == "ready", m.get("reason")
    return [(e.get("wall_type"), e.get("type_note") or "", e["status"]) for e in m["elements"] if e["kind"] == "wall"]


class AWallDrawnOffItsLegend(unittest.TestCase):
    WALLS = [("2", 100, 120, 10)]

    def test_the_model_never_states_what_the_takeoff_holds_back(self):
        rows = legend(floor(self.WALLS))
        self.assertEqual(lines(rows), [])
        got = model_types(rows)
        self.assertTrue(got)
        for typ, note, _st in got:
            self.assertIsNone(typ)
            self.assertIn("tagged 2, being asked", note)
        yes = say(unit(rows, "legend_mismatch"), "yes")
        self.assertEqual([(i, q) for i, _b, q in lines(rows, yes)], [("Wall type 2", 10.0)])
        self.assertEqual({t for t, _n, _s in model_types(rows, yes)}, {"2"})
        no = say(unit(rows, "legend_mismatch"), "no")
        self.assertEqual({(t, s) for t, _n, s in model_types(rows, no)}, {(None, "untyped")})

    def test_a_yes_covers_the_walls_pictured_and_no_wall_read_later(self):
        one = legend(floor(self.WALLS))
        yes = say(unit(one, "legend_mismatch"), "yes")
        both = legend(floor(self.WALLS) + floor([("2", 100, 240, 10)], "p3", "A-102", "THIRD FLOOR PLAN"))
        self.assertEqual([(i, q) for i, _b, q in lines(both, yes)], [("Wall type 2", 10.0)])
        u = unit(both, "legend_mismatch")
        q = lq.person_question(u, yes, 1, 1)
        self.assertTrue(q["stale"])
        self.assertIsNone(q["answer"])
        self.assertEqual(sorted(t["label"] for t in lq.crop_targets(u) if not t.get("box")), ["A-101", "A-102"])

    def test_two_people_who_disagree_settle_nothing(self):
        rows = legend(floor(self.WALLS))
        u = unit(rows, "legend_mismatch")
        a = say(u, "yes")
        b = say(u, "no", "Bob", prior=a[u["id"]])
        self.assertEqual(lines(rows, b), [])
        self.assertTrue(lq.person_question(u, b, 1, 1)["disputed"])

    def test_after_a_no_the_walls_say_a_person_answered(self):
        rows = legend(floor(self.WALLS))
        res = G._takeoff(rows, say(unit(rows, "legend_mismatch"), "no"))
        ln = [l for l in res.lines if l.item == "Walls, type not shown"]
        self.assertEqual([l.qty for l in ln], [10.0])
        self.assertIn("a person said", ln[0].detail)

    def test_one_type_per_wall_on_every_screen_whatever_was_answered(self):
        rng = random.Random(11)
        for _ in range(25):
            walls = [(rng.choice(["2", "5", "1", None]), 100 + 120 * k, 12 * rng.randint(6, 30), rng.choice([6, 10, 12, 14]))
                     for k in range(4)]
            rows = legend(floor(walls))
            ans = {}
            for u in lq.units(rows):
                v = rng.choice(["yes", "no", ""])
                if v:
                    c = next(iter(u["options"])) if u.get("options") and u["kind"] == "wall_thickness" else None
                    ans[u["id"]] = {**lq.make_answer("p", "c", u, v, user_id="a", name="Ann", role="pm", now=T0, choice=c), "rev": 1}
            stated = sorted({i.split()[-1] for i, _b, _q in lines(rows, ans) if i.startswith("Wall type ")})
            self.assertEqual(sorted({t for t, _n, _s in model_types(rows, ans) if t}), stated, (walls, ans))


class TheTradesAreTheLegendsMaterials(unittest.TestCase):

    def test_each_type_gets_its_own_trades_and_no_other(self):
        rows = legend(floor([("2", 100, 120, 6), ("5", 300, 120, 14), ("1", 500, 120, 12), ("7", 700, 120, 8)]))
        got = {}
        for l in G._takeoff(rows).lines:
            if l.item.startswith("Wall type") and not l.basis.startswith("Openings"):
                got.setdefault(l.item[10:], []).append(l.basis)
        self.assertEqual({k: sorted(v) for k, v in got.items()}, {
            "2": ["Gross LF (framing, plus headers)", "Net LF (sheetrock)"],
            "5": ["Furring LF", "Gross LF (concrete)", "Net LF (sheetrock)"],
            "1": ["Gross LF (concrete)", "Net LF (openings taken out)"],
            "7": ["Gross LF (wall length)", "Net LF (openings taken out)"]})
        said = " ".join(l.note for l in G._takeoff(rows).lines if l.item == "Wall type 7")
        self.assertIn("no material that could be read", said)

    def test_what_is_said_of_another_variant_or_the_next_entry_is_not_this_types(self):
        from lib import plan_wall_legend as wl
        e = wl.entries(LG.entry("14", "INTERIOR CONCRETE WALL", 100, 100, [
            '10" POURED CONCRETE WALL', "16 INTERIOR PARTITION", '6" GAUGE 20 STL STUDS', '2 LAYERS OF 5/8" GYPSUM BOARD']), "A-1", 1)[0]
        self.assertEqual((wl.materials_of(e), wl.boards_of(e)), (["concrete"], []))


class FeetHeldBackAreSaid(unittest.TestCase):

    def plain(self, rows, answers=None):
        from lib import plan_takeoff_export as X, plan_takeoff_plain as PL
        t = X.build([], wall_rows=rows, layer_answers=answers or {}, sources={})
        X.write(t, project_name="T", generated="g")
        return PL.plain(t)

    def test_a_type_with_feet_held_back_is_at_least_and_the_page_says_them(self):
        rows = legend(floor([("2", 100, 240, 6), ("2", 300, 120, 10), ("5", 500, 180, 6)]))
        p = self.plain(rows)
        by = {r.what.replace(" (at least)", ""): r for r in p.rows}
        two = by["Wall type 2 (length)"]
        self.assertEqual((two.qty, two.minimum), (20.0, True))
        self.assertIn("10 ft more is tagged 2 and not counted", two.minimum_why)
        five = by["Wall type 5 (length)"]
        self.assertEqual((five.qty, five.checked), (None, False))
        self.assertIn("tagged 5, 15 ft", five.why)
        said = [n.what for n in p.not_checked]
        self.assertTrue(any(s.startswith("Tagged 5, 15 ft") and "drawn thickness differs from the legend" in s for s in said), said)

    def test_stated_and_held_is_what_was_measured(self):
        rng = random.Random(3)
        for _ in range(20):
            walls = [(rng.choice(["2", "5", "1", None]), 100 + 120 * k, 12 * rng.randint(4, 30), rng.choice([6, 10, 12, 14]))
                     for k in range(5)]
            rows = legend(floor(walls))
            res = G._takeoff(rows)
            stated = sum(l.qty for l in res.lines if l.basis.startswith("Gross LF"))
            held = sum(l.held_lf or 0 for l in res.refused if l.item == "Wall, no type" or l.item.startswith("Wall type"))
            drawn = sum(r["payload"]["lf"] for r in rows if r["payload"]["kind"] == "wall")
            self.assertAlmostEqual(stated + held, drawn, delta=0.1, msg=walls)

    def test_wall_lines_not_measured_are_on_the_page_with_their_feet(self):
        dr, ws = G.tagged("A-WALL", 100, 240, 6, text="2")
        rows = legend(G._rows(G.read(dr + [G._draw("A-WALL", G._seg(100, 600, 460, 600))], ws)))
        p = self.plain(rows)
        self.assertTrue(any("20 ft of wall lines not measured" in n.what for n in p.not_checked), [n.what for n in p.not_checked])
        self.assertTrue(any("wall total not complete" in n.what for n in p.not_checked))


class AThicknessQuestionShowsOneLook(unittest.TestCase):

    def test_walls_that_look_different_are_never_one_question(self):
        rows = legend(floor([(None, 100, 600, 6.0), (None, 300, 600, 6.9)]))
        us = [u for u in lq.units(rows) if u["kind"] == "wall_thickness"]
        self.assertTrue(all(len(u["covers"]) == 1 for u in us), [(u["key"], len(u["covers"])) for u in us])

    def test_a_concrete_filled_wall_is_never_offered_a_framed_type(self):
        rows = floor([(None, 100, 600, 6.0)])
        for r in rows:
            if r["payload"]["kind"] == "wall":
                r["payload"]["fill"] = "concrete"
        for r in legend(rows):
            if r["payload"]["kind"] == "wall":
                self.assertEqual(r["payload"]["thickness_options"], [])

    def test_the_question_says_the_thickness_drawn(self):
        rows = legend(floor([(None, 100, 600, 6.375)]))
        q = lq.person_question(unit(rows, "wall_thickness"), {}, 1, 1)
        self.assertIn('6 3/8"', q["question"] + q["title"] + q["help"])


class AQuestionSaysOnlyWhatWasFound(unittest.TestCase):

    def test_doors_are_named_only_where_there_are_doors(self):
        for doors in (False, True):
            r = {"_id": "w", "record_type": "wall", "status": "ambiguous", "sheet_number": "A-1", "page_id": "p", "file_id": "f",
                 "page_number": 1, "sheet_title": "SECOND FLOOR PLAN", "file_hash": "h",
                 "payload": {"kind": "wall", "track": "filed", "floor": "FLOOR_2", "lf": 10.0, "thick_in": 6.0, "axis": "h",
                             "rect": [100, 100, 280, 109], "pieces": [[100, 100, 280, 109]], "between_types": ["1", "2"],
                             "tags": [], "scale_text": M3.SCALE, **({"between_openings": True} if doors else {})}}
            q = lq.person_question(lq.between_units([r])[0], {}, 1, 1)
            self.assertEqual("door" in q["question"] + q["help"], doors)


if __name__ == "__main__":
    unittest.main()
