"""A STRETCH OF WALL IS COUNTED ONCE, whatever number of layers it is drawn with and of questions that touch it (2026-12-26;
lib.plan_wall_once, lib.plan_layer_questions.asked, lib.plan_wall_type).

An outside wall drawn as its framing and a strip of insulation against it was read as two walls, and the two were asked about in
two questions: whoever answered both had the wall in the order twice. Two walls side by side are two only where a tag on one of
them is of a type as thick as that one by itself; otherwise the stretch is counted, and asked about, once.
"""
from __future__ import annotations

import copy
import os
import random
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as tt  # noqa: E402
from lib import plan_wall_legend as L  # noqa: E402

SCALE = '1/4" = 1\'-0"'
IN = 1.5                                      # points for an inch
FT = 18.0
T0 = datetime(2026, 12, 1)


def wall(name, y, thick, spans, status="untyped", typ=None, tags=(), page=1, axis="h", **more):
    """A wall from y down, `thick` inches, solid over `spans` (feet)."""
    ps = [[100 + a * FT, y, 100 + b * FT, y + thick * IN] for a, b in spans]
    rc = [ps[0][0], y, ps[-1][2], y + thick * IN]
    if axis == "v":
        ps, rc = [[q[1], q[0], q[3], q[2]] for q in ps], [rc[1], rc[0], rc[3], rc[2]]
    lf = sum(b - a for a, b in spans)
    return {"_id": name, "page_id": f"p{page}", "file_id": "f", "file_hash": "h", "file_name": "a.pdf", "page_number": page,
            "sheet_number": f"A-10{page}", "sheet_title": f"FLOOR {page} PLAN", "record_type": "wall", "status": status, "ordinal": 1,
            "payload": {"kind": "wall", "track": "filed", "axis": axis, "rect": rc, "pieces": ps, "lf": lf, "measured_lf": lf,
                        "opening_lf": sum(c - b for (_a, b), (c, _d) in zip(spans, spans[1:])), "thick_in": thick,
                        "scale_text": SCALE, "wall_type": typ, "tags": list(tags), "viewport": "PLAN", **more}}


def loose_tag(tag, at, cands):
    """A tag whose leader ends where walls meet: the walls it reaches are offered."""
    for w in cands:
        w["payload"].update(tag_reach=[tag], why=f"tag {tag}'s leader reaches this wall, and it is not settled which wall it names: asked in that tag's question")
    f = cands[0]
    return {**{k: f[k] for k in ("page_id", "file_id", "file_hash", "file_name", "page_number", "sheet_number", "sheet_title", "record_type")},
            "_id": f"t{tag}{at}", "status": "unattached",
            "payload": {"kind": "unattached_tag", "track": "filed", "tag": tag, "at": list(at), "why": "its leader reaches 2 walls",
                        "candidates": [{k: w["payload"][k] for k in ("axis", "thick_in", "lf", "rect", "pieces")} for w in cands]}}


def entry(tag, thick, title="EXTERIOR WALL"):
    e = L.Entry(tag=tag, sheet="A-900", page=50, title=title, bbox=(10, 10, 200, 60), text=['5/8" GYPSUM BOARD ON METAL STUD'],
                thick_in=thick, thick_from="the printed overall dimension" if thick else "")
    return e, {"page_id": "leg", "file_id": "f", "file_hash": "h", "page_number": 50, "sheet_number": "A-900"}


#: 3 is the outside wall, whose thickness the legend does not give; 2 and 1 are partitions
LEGEND = [entry("3", None), entry("2", 6.125, "PARTITION"), entry("1", 3.75, "PARTITION")]


def rows_of(walls, legend=None):
    return L.apply(list(LEGEND if legend is None else legend), copy.deepcopy(list(walls)), track="filed")


def asked(rows, answers=None):
    return lq.asked(rows, answers or {})["units"]


def say(answers, u, ans, day=1, choice=None, who="Ann"):
    d = lq.make_answer("p", "c", u, ans, user_id=who, name=who, role="pm", now=T0 + timedelta(days=day), choice=choice,
                       prior=answers.get(u["id"]))
    return {**answers, u["id"]: {**d, "rev": int((answers.get(u["id"]) or {}).get("rev") or 0) + 1}}


def raised(rows):
    """Every question an app that did not know this rule would have asked, so could have a stored answer of."""
    return (lq.layer_units(rows) + lq.legend_units(rows) + lq.thickness_units(rows) + lq.tag_units(rows) + lq.between_units(rows))


def feet(rows, answers=None, gross=False):
    """{type: feet of solid wall the takeoff counts as it} (`gross`: with the openings in its runs)."""
    out = {}
    for l in tt.wall_lines(rows, [], {}, layer_answers=answers or {}).lines:
        if l.item.startswith("Wall type ") and l.unit == "LF" and l.basis.startswith("Gross LF"):
            t = l.item[len("Wall type "):].split(",")[0]
            out[t] = max(out.get(t, 0), round(l.qty - (0 if gross else l.openings_lf or 0), 2))
    return out


def held(rows, answers=None):
    return [l for l in tt.wall_lines(rows, [], {}, layer_answers=answers or {}).refused if getattr(l, "held_lf", None)]


class TheLayersOfAWall(unittest.TestCase):

    def test_the_wall_behind_a_strip_that_is_counted_is_not_asked(self):
        rows = rows_of([wall("strip", 107.0 + 3.5, 2.5, [(0, 9), (15, 30)], "typed", "3", ("3",)),
                        wall("studs", 100, 7.0, [(0, 9), (15, 30)]),
                        wall("other", 400, 7.0, [(0, 12)], "typed", "3", ("3",))])          # (a 7" wall tagged 3: type 3 is offered at 7")
        self.assertEqual([u for u in raised(rows) if u["kind"] == lq.THICK][0]["options"].keys(), {"3"})
        self.assertEqual(asked(rows), [])
        self.assertEqual(feet(rows), {"3": 36.0})
        self.assertEqual([(l.held_lf, "drawn against a wall that is counted" in l.held_why) for l in held(rows)], [(24.0, True)])
        self.assertTrue(all(len(l.held_why) < 75 for l in held(rows)))         # (the sheet of what is not counted has short reasons)
        # an answer stored before this rule adds nothing, and is not lost without a word
        old = say({}, next(u for u in raised(rows) if u["kind"] == lq.THICK), "yes", choice="3", who="Ann")
        self.assertEqual(feet(rows, old), {"3": 36.0})
        self.assertIn("Ann said it is type 3", " ".join(l.reason for l in held(rows, old)))
        u = [u for u in asked(rows, old) if u["kind"] == lq.THICK]
        self.assertEqual(len(u), 1)                                              # it can still be changed
        q = lq.person_question(u[0], old, 1, 1)
        self.assertIn("counted once", q["callout"])
        self.assertEqual(q["answer"], "yes")

    def north(self):
        strip, studs = wall("strip", 100, 2.5, [(0, 75)]), wall("studs", 103.75, 7.0, [(0.5, 74.75)], "typed", "2", ("2",))
        return rows_of([strip, studs, loose_tag("3", (110, 120), [strip])])

    def test_two_questions_about_one_wall_are_one(self):
        rows = self.north()
        self.assertEqual({u["kind"] for u in raised(rows)}, {lq.TAG_Q, lq.MISMATCH_Q})
        us = asked(rows)
        self.assertEqual([u["kind"] for u in us], [lq.TAG_Q])                    # the one with the most feet
        self.assertEqual(us[0]["id"], next(u["id"] for u in raised(rows) if u["kind"] == lq.TAG_Q))
        q = lq.person_question(us[0], {}, 1, 1)
        self.assertIn('7" thick, is drawn against the wall in red', q["help"])
        a = say({}, us[0], "yes", choice=q["choices"][0]["value"])
        self.assertEqual(feet(rows, a), {"3": 75.0})
        self.assertEqual([u["kind"] for u in asked(rows, a)], [lq.TAG_Q])
        # a No gives the stretch back: now the wall behind is asked
        a = say({}, us[0], "no")
        us = asked(rows, a)
        self.assertEqual({u["kind"] for u in us}, {lq.TAG_Q, lq.MISMATCH_Q})
        a = say(a, next(u for u in us if u["kind"] == lq.MISMATCH_Q), "yes", day=2)
        self.assertEqual(feet(rows, a), {"2": 74.25})

    def test_two_stored_answers_that_name_two_types_count_neither(self):
        rows = self.north()
        a = {}
        for u in raised(rows):
            a = say(a, u, "yes", choice=u["choice_covers"] and next(iter(u["choice_covers"])) if u["kind"] == lq.TAG_Q else None)
        self.assertEqual(feet(rows, a), {})
        said = " ".join(l.reason for l in held(rows, a))
        self.assertIn("Ann said type 3", said)
        self.assertIn("Ann said type 2", said)
        self.assertEqual(len(asked(rows, a)), 2)                                 # both can be changed
        u = next(u for u in raised(rows) if u["kind"] == lq.MISMATCH_Q)
        self.assertEqual(feet(rows, say(a, u, "no", day=2)), {"3": 75.0})

    def test_a_type_as_thick_as_the_tagged_wall_says_they_are_two(self):
        rows = rows_of([wall("a", 100, 6.0, [(0, 20)], "typed", "2", ("2",)), wall("b", 109, 4.0, [(0, 20)])])
        us = asked(rows)
        self.assertEqual([u["lf"] for u in us], [20.0])
        self.assertEqual(feet(rows, say({}, us[0], "yes", choice="1")), {"2": 20.0, "1": 20.0})

    def test_a_type_as_thick_as_the_two_together_says_they_are_one(self):
        rows = rows_of([wall("a", 100, 6.0, [(0, 20)], "typed", "4", ("4",)), wall("b", 109, 4.0, [(0, 20)])], LEGEND + [entry("4", 10.0)])
        self.assertNotIn(lq.THICK, {u["kind"] for u in asked(rows)})
        a = say({}, next(u for u in asked(rows) if u["kind"] == lq.MISMATCH_Q), "yes")
        self.assertEqual(feet(rows, a), {"4": 20.0})
        self.assertIn("a layer of the wall beside it", " ".join(l.reason for l in held(rows, a)))

    def test_only_the_stretch_they_share_is_taken(self):
        rows = rows_of([wall("a", 100, 2.5, [(0, 10)], "typed", "3", ("3",)), wall("b", 103.75, 4.0, [(0, 40)])])
        us = asked(rows)
        self.assertEqual([u["lf"] for u in us], [30.0])
        a = say({}, us[0], "yes", choice="1")
        self.assertEqual(feet(rows, a), {"3": 10.0, "1": 30.0})
        self.assertEqual([l.held_lf for l in held(rows, a)], [10.0])             # named with its feet

    def test_walls_apart_or_end_to_end_are_as_they_were(self):
        rows = rows_of([wall("a", 100, 6.0, [(0, 20)]), wall("b", 100 + 10 * IN, 6.0, [(0, 20)]), wall("c", 100, 6.0, [(24, 40)])])
        self.assertEqual([u["lf"] for u in asked(rows)], [56.0])
        self.assertEqual(feet(rows, say({}, asked(rows)[0], "yes", choice="2")), {"2": 56.0})


class NoAnswerMakesMoreWallThanIsDrawn(unittest.TestCase):
    """Random plans of walls drawn with one to four layers, some tagged, cut by openings; every kind of question answered at
    random, in the order the app asks and as answers stored before this rule: the feet of all types are never more than the
    feet of wall drawn."""

    def plan(self, rng):
        walls, drawn, over, y = [], 0.0, 0.0, 100.0
        legend = [entry("3", None), entry("2", 6.125, "PARTITION"), entry("1", 3.75, "PARTITION")]
        for n in range(rng.randint(1, 4)):
            ax, y = rng.choice("hv"), y + 200
            length, layers = rng.randint(8, 60), [rng.choice((2.0, 2.5, 3.75, 4.0, 6.0, 7.0, 10.0)) for _ in range(rng.randint(1, 4))]
            spans, at = [], 0.0
            while at < length:                                # the openings are the wall's: every layer stops at them
                b = min(length, at + rng.randint(4, 30))
                spans.append((at, b))
                at = b + rng.choice((3.0, 6.0))
            drawn += sum(b - a for a, b in spans)
            over += spans[-1][1]
            if len(layers) > 1 and rng.random() < 0.3:        # a type as thick as the whole
                legend.append(entry(str(10 + n), sum(layers)))
            tagged = rng.randrange(len(layers)) if rng.random() < 0.6 else None
            s, mine = y, []
            for i, t in enumerate(layers):
                e = rng.choice((0.0, 0.0, 0.3))               # a layer stops a little short of the corner
                sp = [(a + (e if k == 0 else 0), b) for k, (a, b) in enumerate(spans)]
                typ = rng.choice([str(x.tag) for x, _p in legend]) if i == tagged else None
                if typ and next(x.thick_in for x, _p in legend if x.tag == typ) is not None and len(layers) > 1 and \
                        abs(next(x.thick_in for x, _p in legend if x.tag == typ) - t) <= 0.5:
                    typ = "3"                                 # (a type as thick as one layer by itself would say: two walls)
                mine.append(wall(f"w{n}-{i}", s, t, sp, *(("typed", typ, (typ,)) if typ else ()), axis=ax))
                s += (t + rng.choice((0.0, 0.0, 0.5, 1.0))) * IN
            walls += mine
            free = [w for w in mine if w["status"] == "untyped"]
            if free and rng.random() < 0.5:
                got = rng.sample(free, rng.randint(1, min(2, len(free))))
                walls.append(loose_tag(rng.choice(("1", "2", "3")), (100 + n, y - 10), got))
        # (and a 7" wall tagged 3 far away, so that a type is offered at 7")
        walls.append(wall("far", 3000, 7.0, [(0, 5)], "typed", "3", ("3",)))
        return rows_of(walls, legend), drawn + 5.0, over + 5.0

    @staticmethod
    def reply(rng, u):
        opts = [c for c in (u.get("options") or {})]
        ans = rng.choice(("yes", "yes", "yes", "no", "not_sure"))
        return ans, (rng.choice(opts) if opts and ans == "yes" else None)

    def test_random_layered_walls(self):
        rng = random.Random(1226)
        answered = 0
        for n in range(220):
            rows, drawn, over = self.plan(rng)
            answers = {}
            if n % 2:                                          # answers stored before this rule, to anything it raised
                for d, u in enumerate(raised(rows)):
                    if rng.random() < 0.7:
                        ans, pick = self.reply(rng, u)
                        answers = say(answers, u, ans, d, pick)
            else:                                              # the app's own questions, one after the other
                for d in range(12):
                    todo = [u for u in asked(rows, answers) if u["id"] not in answers]
                    if not todo:
                        break
                    ans, pick = self.reply(rng, todo[0])
                    answers = say(answers, todo[0], ans, d, pick)
                    got = feet(rows, answers)
                    self.assertLessEqual(sum(got.values()), drawn + 0.05, (n, got, drawn))
            answered += len(answers)
            got = feet(rows, answers)
            self.assertLessEqual(sum(got.values()), drawn + 0.05, (n, got, drawn))
            got = feet(rows, answers, gross=True)
            self.assertLessEqual(sum(got.values()), over + 0.05, (n, got, over))
        self.assertGreater(answered, 300)

    def test_every_foot_is_counted_or_named(self):
        """No silent loss: the feet counted, of no type, and held add up to every foot the reader measured."""
        rng = random.Random(77)
        for n in range(80):
            rows, *_ = self.plan(rng)
            answers = {}
            for d, u in enumerate(asked(rows)):
                ans, pick = self.reply(rng, u)
                answers = say(answers, u, ans, d, pick)
            res = tt.wall_lines(rows, [], {}, layer_answers=answers)
            solid = sum(r["payload"]["lf"] for r in rows if r["payload"].get("kind") == "wall")
            shown = sum(l.qty for l in res.lines if l.unit == "LF" and l.basis.startswith("Gross LF (type not shown"))
            kept = sum(getattr(l, "held_lf", None) or 0 for l in res.refused)
            self.assertAlmostEqual(shown + sum(feet(rows, answers).values()) + kept, solid, delta=0.3, msg=str(n))


if __name__ == "__main__":
    unittest.main()
