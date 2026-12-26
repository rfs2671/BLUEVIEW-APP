"""A STRETCH OF WALL IS COUNTED ONCE, on a drawing with no layers too (2026-12-26; lib.plan_wall_confirm.flush_strips). Its walls are read from what is
painted, and an outside wall with a strip painted flat against it was read as two: a person who said yes to the walls of the floor, and gave the strip a
type, had the same stretch in the order twice. Every wall here is made up."""
from __future__ import annotations

import os
import random
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_wall_confirm as wc  # noqa: E402

PPI = 1.5                                      # points for an inch at 1/4" = 1'-0"
FT = 18.0
HEAD = {"page_id": "p1", "file_id": "f", "file_hash": "h", "file_name": "a.pdf", "page_number": 1, "sheet_number": "A-109", "sheet_title": "ROOF PLAN"}
TYPES = [{"tag": "K2", "says": "PARTITION"}, {"tag": "K3", "says": "PARTITION"}]


def wall(name, at, thick, a, b, *, axis="h", status="unproven", typ=None, kind="partition"):
    """A painted wall whose face stands `at` points down (or across), from `a` to `b` feet."""
    r = [100 + a * FT, at, 100 + b * FT, at + thick * PPI]
    if axis == "v":
        r = [r[1], r[0], r[3], r[2]]
    return {**HEAD, "_id": name, "record_type": "wall", "status": status, "ordinal": 1,
            "payload": {"kind": "wall", "source": "unlayered", "track": "filed", "viewport": "ROOF", "axis": axis, "rect": r, "pieces": [r], "lf": b - a,
                        "measured_lf": b - a, "opening_lf": 0.0, "thick_in": thick, "scale_text": "1/4\" = 1'-0\"", "wall_type": typ, "tags": [], "wall_kind": kind,
                        "type_options": TYPES, "type_choices": TYPES}}


ORACLE = {**HEAD, "_id": "o", "record_type": "wall", "status": "proof", "ordinal": 0,
          "payload": {"kind": "oracle_proof", "track": "filed", "viewport": "ROOF", "pt_per_in": PPI, "apartments": [], "room_marks": []}}


def answered(rows, answers, wanted):
    """Every question of `wanted` kinds answered: a yes, and the first type offered."""
    got = wc.questions(rows, answers)
    out = dict(answers)
    for q in got["units"] + got["type_questions"]:
        typed = q["kind"] == wc.WALL_TYPE
        if (typed and "type" in wanted) or (not typed and "walls" in wanted and q["needs_answer"]):
            out[q["id"]] = {"answer": "yes", "geometry_hash": q["geometry_hash"], "answered_by": "u", "answered_by_name": "A", "answered_by_role": "pm", "unit": q["kind"],
                            "answered_at": datetime(2026, 12, 26), "name": q["name"], "floors": q["floors"],
                            **({"choice": "K2", "pieces": q["covered"], "basis": q["basis"]} if typed else {})}
    return out


def floor(rows, answers):
    (f,) = wc.takeoff(rows, answers)["floors"]
    return f


def feet(entries):
    return round(sum(e["lf"] for e in entries), 2)


def everything_answered(rows):
    a = answered(rows, {}, ("walls",))
    return answered(rows, a, ("walls", "type"))


class OneStretchOneCount(unittest.TestCase):
    def test_a_strip_on_a_wall_adds_nothing_and_is_named(self):
        for axis in "hv":
            for side in (-1, 1):
                at = 300 + (10 * PPI if side > 0 else -3.5 * PPI)
                rows = [ORACLE, wall("w", 300, 10, 0, 40, axis=axis, typ="W2"), wall("s", at, 3.5, 2, 38, axis=axis), wall("i", 600, 3.5, 0, 12, axis=axis)]
                f = floor(rows, everything_answered(rows))
                self.assertEqual(feet(f["counted"]), 52.0, (axis, side))
                (gone,) = f["excluded"]
                self.assertEqual(gone["lf"], 36.0)
                self.assertIn("flat against a 10 inch wall, type W2", gone["why"])
                self.assertIn("does not say", gone["why"])
                (q,) = [q for q in wc.questions(rows, answered(rows, {}, ("walls",)))["type_questions"] if q["thickness_in"] == 4]
                self.assertEqual(q["lf"], 12.0)          # only the partition is asked about

    def test_an_answer_stored_before_the_rule_does_not_double_the_wall_and_ids_stay(self):
        """The answers named the strip too: they still stand for the other walls, and the strip's feet are not added."""
        rows = [ORACLE, wall("w", 300, 10, 0, 40, typ="W2"), wall("s", 300 + 10 * PPI, 3.5, 0, 40), wall("i", 600, 3.5, 0, 12)]
        apart = [ORACLE, rows[1], wall("s", 450, 3.5, 0, 40), rows[3]]
        for r in (rows, apart):
            self.assertEqual([u["id"] for u in wc.questions(r, {})["units"]], ["p1:filed:ROOF:core:core"])
        a = everything_answered(rows)
        t = next(x for k, x in a.items() if ":wall_type:" in k)
        strip = wc._sig(wc.pieces_of(rows[2])[0])
        if strip not in t["pieces"]:
            t["pieces"] = sorted([*t["pieces"], strip])
            t["basis"] = {**t["basis"], strip: next(iter(t["basis"].values()))}
        f = floor(rows, a)
        self.assertEqual((feet(f["counted"]), feet(f["excluded"])), (52.0, 40.0))
        self.assertEqual(f["now_by_type"].get("K2"), 12.0)

    def test_what_is_a_wall_of_its_own_is_still_counted(self):
        base = wall("w", 300, 10, 0, 40, typ="W2")
        for other in (wall("s", 300 + 14 * PPI, 3.5, 0, 40),                          # 4 inches off it: a chase between two walls
                      wall("s", 300 + 10 * PPI, 6, 0, 40),                            # as thick as a partition
                      wall("s", 300 + 10 * PPI, 3.5, 20, 60),                         # half of it runs on without the wall
                      wall("s", 300 + 10 * PPI, 3.5, 0, 40, status="typed", typ="K3")):    # proven, with its own tag
            rows = [ORACLE, base, other]
            f = floor(rows, everything_answered(rows))
            self.assertEqual((feet(f["counted"]), f["excluded"]), (80.0, []), other["payload"]["rect"])

    def test_no_set_of_answers_counts_more_than_the_wall_that_is_drawn(self):
        for seed in range(60):
            r = random.Random(seed)
            rows, drawn = [ORACLE], 0.0
            for n in range(r.randint(1, 6)):
                at, a, b, thick = 200 + 120 * n, r.randint(0, 5), r.randint(12, 50), r.choice([6, 8, 10, 12])
                axis = r.choice("hv")
                if axis == "v":
                    at += 1500
                rows.append(wall(f"w{n}", at, thick, a, b, axis=axis, typ=r.choice([None, "W2"])))
                drawn += b - a
                for side in r.sample((-1, 1), r.randint(0, 2)):
                    t = r.choice([3, 3.5, 4])
                    cut = r.randint(a + 2, b - 2)
                    for m, (x, y) in enumerate(r.choice([[(a, b)], [(a, cut), (cut + 1, b)], [(a + 1, b - 1)]])):
                        if y > x:
                            rows.append(wall(f"s{n}{side}{m}", at + (thick * PPI if side > 0 else -t * PPI), t, x, y, axis=axis))
            for wanted in ((), ("walls",), ("type",), ("walls", "type")):
                f = floor(rows, answered(rows, answered(rows, {}, wanted), wanted))
                self.assertLessEqual(feet(f["counted"]), drawn + 0.01, (seed, wanted))
                self.assertAlmostEqual(feet(f["counted"]) + feet(f["open"]) + feet(f["excluded"]), sum(x["payload"].get("lf", 0) for x in rows), 1)
                if "walls" in wanted:
                    self.assertAlmostEqual(feet(f["counted"]), drawn, 1, (seed, wanted))


if __name__ == "__main__":
    unittest.main()
