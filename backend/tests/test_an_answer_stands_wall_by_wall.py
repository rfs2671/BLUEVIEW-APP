"""WHAT A PERSON ANSWERED, WALL BY WALL (2026-12-24; lib.plan_layer_questions.standing, lib.plan_wall_type).

A wall has a type by an answer only while a yes that COVERED THAT WALL stands. A "Not sure" never adds a wall, never
changes one and never renames who answered. The type's trades and materials are looked up by its tag in the set's legend,
whatever decided the type and in whatever order the rows come. An answered question stays on the screen, to be changed,
however many bigger ones there are. An answer about the legend stands only while the entry that was chosen is still one of
the choices. Every sentence that waits for an answer matches a question on the screen.
"""
from __future__ import annotations

import inspect
import itertools
import os
import random
import re
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as tt  # noqa: E402
from lib import plan_wall_legend as L  # noqa: E402
from lib import plan_wall_type as wt  # noqa: E402

SCALE = '1/4" = 1\'-0"'
T0 = datetime(2026, 12, 1)


def wall(n, status="untyped", typ=None, lf=20.0, thick=6.0, page=1, tags=(), **more):
    return {"_id": f"w{page}-{n}", "page_id": f"p{page}", "file_id": "f", "file_hash": "h", "file_name": "a.pdf",
            "page_number": page, "sheet_number": f"A-10{page}", "sheet_title": f"FLOOR {page} PLAN", "record_type": "wall",
            "status": status, "ordinal": n,
            "payload": {"kind": "wall", "track": "filed", "axis": "h", "rect": [100.0, 100.0 + 40 * n, 100 + lf * 18, 109.0 + 40 * n],
                        "pieces": [[100.0, 100.0 + 40 * n, 100 + lf * 18, 109.0 + 40 * n]], "lf": lf, "measured_lf": lf,
                        "opening_lf": 0.0, "thick_in": thick, "scale_text": SCALE, "wall_type": typ, "tags": list(tags), **more}}


def entry(tag, title, text, thick, sheet="A-900", page=50):
    e = L.Entry(tag=tag, sheet=sheet, page=page, title=title, bbox=(10, 10, 200, 60), text=[text], thick_in=thick,
                thick_from="the printed overall dimension")
    return e, {"page_id": f"leg{page}", "file_id": "f", "file_hash": "h", "page_number": page, "sheet_number": sheet}


STUD = entry("2", "INTERIOR PARTITION", '5/8" GYPSUM BOARD EACH SIDE OF 3 5/8" METAL STUD', 6.0)
CONC = entry("7", "CONCRETE WALL", '8" POURED CONCRETE WALL', 8.0)


def rows_of(walls, legend=(STUD, CONC)):
    import copy
    return L.apply(list(legend), copy.deepcopy(list(walls)), track="filed")


def asked(rows, answers=None):
    return lq.asked(rows, answers or {}) if "answers" in inspect.signature(lq.asked).parameters else lq.asked(rows)


def ask(rows, answers=None, kind=lq.THICK):
    return [u for u in asked(rows, answers)["units"] if u["kind"] == kind]


def say(answers, u, ans, who, day, choice=None):
    d = lq.make_answer("p", "c", u, ans, user_id=who, name=who, role="pm", now=T0 + timedelta(days=day), choice=choice,
                       prior=answers.get(u["id"]))
    return {**answers, u["id"]: {**d, "rev": int((answers.get(u["id"]) or {}).get("rev") or 0) + 1}}


def types(rows, answers):
    rd = wt.Read(rows, answers)
    return {r["_id"]: rd.of(r).type for r in rows if (r.get("payload") or {}).get("kind") == "wall" and rd.of(r).status == "typed"
            and not rd.of(r).why}


class AnAnswerCoversItsWalls(unittest.TestCase):

    def test_a_second_persons_not_sure_adds_no_wall_and_renames_nobody(self):
        one, two = rows_of([wall(1)]), rows_of([wall(1), wall(2)])
        a = say({}, ask(one)[0], "yes", "Ann", 1, "2")
        b = say(a, ask(two, a)[0], "not_sure", "Bob", 2)
        self.assertEqual(types(two, b), {"w1-1": "2"})
        said = wt.Read(two, b).of(two[0])
        self.assertIn("Ann", said.by_answer)
        self.assertNotIn("Bob", said.by_answer)
        q = lq.person_question(ask(two, b)[0], b, 1, 1)
        self.assertIn("Ann", q.get("callout", "") + q["provenance"])
        self.assertIsNone(q["answer"])                           # the second wall is still open

    def test_not_sure_on_the_same_walls_keeps_the_answer_and_its_name(self):
        rows = rows_of([wall(1), wall(2)])
        b = say(say({}, ask(rows)[0], "yes", "Ann", 1, "2"), ask(rows)[0], "not_sure", "Bob", 2)
        q = lq.person_question(ask(rows, b)[0], b, 1, 1)
        self.assertEqual((q["answer"], q["choice"]), ("yes", "2"))
        self.assertIn("Ann", q["provenance"])
        self.assertNotIn("Bob", q["provenance"])

    def test_any_order_of_answers_and_any_change_of_walls(self):
        rng = random.Random(5)
        for _n in range(250):
            answers, day = {}, 0
            log = []                                              # (who, answer, walls shown)
            for _k in range(rng.randint(1, 5)):
                ns = sorted(rng.sample(range(1, 6), rng.randint(1, 4)))
                rows = rows_of([wall(i) for i in ns])
                u = ask(rows, answers)[0]
                who, an = rng.choice(("Ann", "Bob")), rng.choice(("yes", "no", "not_sure"))
                day += 1
                answers = say(answers, u, an, who, day, "2" if an == "yes" else None)
                log.append((who, an, {f"w1-{i}" for i in ns}))
            rows = rows_of([wall(i) for i in range(1, 6)])
            for w in types(rows, answers):
                on = [(who, an) for who, an, ws in log if w in ws]
                self.assertIn("yes", [an for _w, an in on], (w, log))
                # ... and its last definite word is a yes, or somebody's yes still stands
                last = [an for _w, an in on if an != "not_sure"][-1]
                self.assertEqual(last, "yes", (w, log))


class ATypeKeepsItsTrades(unittest.TestCase):

    def figures(self, rows, answers):
        out = {}
        for l in tt.wall_lines(rows, [], {}, layer_answers=answers).lines:
            if l.item.startswith("Wall type 2") and l.unit == "LF" and l.basis.startswith(("Gross", "Net")):
                out[l.basis] = out.get(l.basis, 0) + l.qty
        return out

    def test_a_yes_keeps_every_trade_in_every_row_order(self):
        walls = [wall(1, "typed", "2", tags=("2",)), wall(2), wall(3), wall(4, "typed", "2", tags=("2",))]
        base = self.figures(rows_of(walls), {})
        self.assertEqual(set(base), {"Gross LF (framing, plus headers)", "Net LF (sheetrock)"})
        for order in itertools.permutations(range(4)):
            ws = [dict(walls[i], ordinal=k) for k, i in enumerate(order)]
            rows = rows_of(ws)
            a = say({}, ask(rows)[0], "yes", "Ann", 1, "2")
            got = self.figures(rows, a)
            self.assertEqual(set(got), set(base), order)
            for b in base:
                self.assertAlmostEqual(got[b], base[b] + 40.0, places=2, msg=(order, b))

    def test_a_type_only_an_answer_gives_has_its_legend_entry(self):
        rows = rows_of([wall(1)])
        a = say({}, ask(rows)[0], "yes", "Ann", 1, "2")
        got = self.figures(rows, a)
        self.assertEqual(set(got), {"Gross LF (framing, plus headers)", "Net LF (sheetrock)"})
        self.assertFalse([l for l in tt.wall_lines(rows, [], {}, layer_answers=a).lines if "no legend entry was read" in l.note])

    def test_a_wall_between_two_tags_and_a_wall_a_loose_tag_names(self):
        rows = rows_of([wall(1, "ambiguous", None, between_types=["2", "7"])])
        u = ask(rows, kind=lq.BETWEEN_Q)[0]
        self.assertEqual(set(self.figures(rows, say({}, u, "yes", "Ann", 1, "2"))),
                         {"Gross LF (framing, plus headers)", "Net LF (sheetrock)"})
        w = wall(1, tag_reach=["2"])
        tag = {**{k: v for k, v in w.items() if k != "payload"}, "_id": "t", "status": "unattached",
               "payload": {"kind": "unattached_tag", "tag": "2", "track": "filed", "at": [90, 90], "box": [80, 80, 98, 98],
                           "why": "its leader ends where walls meet", "candidates": [
                               {"axis": "h", "rect": w["payload"]["rect"], "lf": 20.0, "thick_in": 6.0}]}}
        rows = rows_of([w, tag])
        u = ask(rows, kind=lq.TAG_Q)[0]
        got = self.figures(rows, say({}, u, "yes", "Ann", 1, next(iter(u["options"]))))
        self.assertEqual(set(got), {"Gross LF (framing, plus headers)", "Net LF (sheetrock)"})


def many(n):
    """n + 1 thickness questions: 20 ft of walls 6 inches thick, and n bigger ones of other thicknesses"""
    leg = [STUD] + [entry(str(20 + i), "INTERIOR PARTITION", '5/8" GYPSUM BOARD EACH SIDE OF 3 5/8" METAL STUD', 8.0 + 2 * i)
                    for i in range(n)]
    return leg, [wall(100 + i, thick=8.0 + 2 * i, lf=100.0 + i) for i in range(n)]


class AnAnsweredQuestionStaysOnTheScreen(unittest.TestCase):

    def test_bigger_questions_never_push_out_an_answered_one(self):
        rows = rows_of([wall(1)])
        u = ask(rows)[0]
        a = say({}, u, "yes", "Ann", 1, "2")
        leg, more = many(9)
        rows = rows_of([wall(1)] + more, leg)
        self.assertEqual(types(rows, a), {"w1-1": "2"})
        got = asked(rows, a)
        self.assertIn(u["id"], [x["id"] for x in got["units"]])
        self.assertNotIn(u["id"], [x["id"] for x in got["not_asked"]])
        un = [x for x in got["units"] if not lq.person_question(x, a, 1, 1)["answer"]]
        self.assertLessEqual(len(un), lq.MAX_PER_SET)
        # ... and with no answer it is one of those not asked
        self.assertIn(u["id"], [x["id"] for x in asked(rows)["not_asked"]])

    def test_a_not_sure_holds_no_place(self):
        leg, more = many(9)
        rows = rows_of([wall(1)] + more, leg)
        u = [x for x in lq.thickness_units(rows) if x["thickness_in"] == 6.0][0]
        a = say({}, u, "not_sure", "Ann", 1)
        self.assertNotIn(u["id"], [x["id"] for x in asked(rows, a)["units"]])


class AnAnswerAboutTheLegend(unittest.TestCase):

    def two(self, second_title="CONCRETE WALL", second_thick=8.0, swap=False):
        a = entry("2", "INTERIOR PARTITION", '5/8" GYPSUM BOARD EACH SIDE OF 3 5/8" METAL STUD', 6.0, "A-900", 50)
        b = entry("2", second_title, '8" POURED CONCRETE WALL', second_thick, "A-901", 51)
        return rows_of([wall(1, "typed", "2", tags=("2",)), wall(2, "typed", "2", tags=("2",))], [b, a] if swap else [a, b])

    def pick(self, rows):
        return ask(rows, kind="legend_conflict")[0]

    def test_it_stands_while_the_chosen_entry_is_one_of_the_choices(self):
        rows = self.two()
        a = say({}, self.pick(rows), "yes", "Ann", 1)
        self.assertEqual(len(types(rows, a)), 2)
        # the chosen entry is now the other of the two: still that entry
        rows2 = self.two(swap=True)
        rd = wt.Read(rows2, a)
        self.assertEqual(rd.of(rows2[0]).legend["sheet"], "A-900")
        self.assertEqual(len(types(rows2, a)), 2)

    def test_a_changed_legend_is_asked_again_and_says_why(self):
        rows = self.two()
        a = say({}, self.pick(rows), "no", "Ann", 1)             # the concrete one on A-901
        changed = self.two("SHAFT WALL PARTITION", 9.0)
        self.assertEqual(types(changed, a), {})
        q = lq.person_question(self.pick(changed), a, 1, 1)
        self.assertIsNone(q["answer"])
        self.assertIn("Ann", q["callout"])
        self.assertRegex(q["callout"], "legend|changed")

    def test_two_people_who_disagree_settle_nothing(self):
        rows = self.two()
        a = say(say({}, self.pick(rows), "yes", "Ann", 1), self.pick(rows), "no", "Bob", 2)
        self.assertEqual(types(rows, a), {})
        q = lq.person_question(self.pick(rows), a, 1, 1)
        self.assertTrue(q["disputed"])
        self.assertIsNone(q["answer"])
        b = say(a, self.pick(rows), "no", "Bob", 3)              # answered on the screen that shows both
        self.assertEqual(len(types(rows, b)), 2)

    def test_a_layer_two_people_disagree_about_is_open(self):
        r = {**{k: v for k, v in wall(1).items() if k != "payload"}, "_id": "l", "status": "open",
             "payload": {"kind": "unlisted_layer", "layer": "X-THING", "paired_lf": 50.0, "track": "filed",
                         "rect": [0, 0, 100, 100], "pieces": [], "n_pieces": 3}}
        u = lq.layer_units([r])[0]
        a = say({}, u, "yes", "Ann", 1)
        self.assertEqual(lq.by_track(a), {"filed": {"X-THING": "yes"}})
        a = say(a, u, "no", "Bob", 2)
        self.assertEqual(lq.by_track(a), {})
        self.assertNotIn(("filed", "X-THING"), {k: v for k, v in lq.lookup(a).items() if v in ("yes", "no")})
        self.assertTrue(lq.person_question(u, a, 1, 1)["disputed"])


WAITS = re.compile(r"until (?:a person|somebody|the tag's question|it) [a-z ]*(?:answer|is)|question open|answer \"Are these walls", re.I)


class ASentenceThatWaitsMatchesAQuestion(unittest.TestCase):

    def waiting(self, rows, answers=None):
        res = tt.wall_lines(rows, [], {}, layer_answers=answers or {})
        said = [x for l in res.lines + res.refused for x in (l.note, l.reason, l.held_why, l.item, l.detail, l.evidence) if x and WAITS.search(x)]
        return said + [str(t) for t in res.totals if WAITS.search(str(t))]

    def test_a_tag_whose_question_is_not_asked_is_not_waited_for(self):
        leg, more = many(9)
        w = wall(1, tag_reach=["2"], lf=5.0)
        tag = {**{k: v for k, v in w.items() if k != "payload"}, "_id": "t", "status": "unattached",
               "payload": {"kind": "unattached_tag", "tag": "2", "track": "filed", "at": [90, 90], "box": [80, 80, 98, 98],
                           "why": "its leader ends where walls meet",
                           "candidates": [{"axis": "h", "rect": w["payload"]["rect"], "lf": 5.0, "thick_in": 6.0}]}}
        self.assertTrue(self.waiting(rows_of([w, tag])))         # asked: it says so
        rows = rows_of([w, tag] + more, leg)
        self.assertNotIn(lq.TAG_Q, [u["kind"] for u in asked(rows)["units"]])
        self.assertEqual(self.waiting(rows), [])
        res = tt.wall_lines(rows, [], {}, layer_answers={})
        self.assertFalse([l for l in res.lines if l.item == "Walls, type asked"])

    def test_a_wall_between_two_tags_not_asked(self):
        leg, more = many(9)
        rows = rows_of([wall(1, "ambiguous", None, lf=5.0, between_types=["2", "7"])] + more, leg + [CONC])
        self.assertEqual(self.waiting(rows), [])
        rows = rows_of([wall(1, "ambiguous", None, lf=5.0, between_types=["2", "7"])], [STUD, CONC])
        self.assertTrue(self.waiting(rows))

    def test_a_layer_not_asked(self):
        leg, more = many(9)
        lay = {**{k: v for k, v in wall(1).items() if k != "payload"}, "_id": "l", "status": "open",
               "payload": {"kind": "unlisted_layer", "layer": "X-THING", "paired_lf": 3.0, "track": "filed",
                           "rect": [0, 0, 100, 100], "pieces": [], "n_pieces": 3}}
        self.assertTrue(self.waiting(rows_of([wall(1), lay])))
        self.assertEqual(self.waiting(rows_of([wall(1), lay] + more, leg)), [])


if __name__ == "__main__":
    unittest.main()
