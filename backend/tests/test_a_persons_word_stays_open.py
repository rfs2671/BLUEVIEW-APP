"""A PERSON'S WORD STAYS OPEN AND NAMED UNTIL IT IS ANSWERED (2026-12-31): by a Yes to the whole question from somebody who saw it, by an answer
about that same line or place, or by "Put it back". No other answer, no new reading and no moved sheet closes it, and a floor is final only when
no word is open (lib.plan_wall_confirm.open_words).

Run alone: python -m pytest tests/test_a_persons_word_stays_open.py
"""
from __future__ import annotations

import copy
import itertools
import random
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from test_a_no_never_hides_a_proven_wall import FLOORS, App, at, cores, old_no, reply, rows, yes_to_all  # noqa: E402
from test_a_no_says_what_it_means import crop, drawings, everything, tap_on, third  # noqa: E402
from test_wall_confirm_routes import PROJ, run  # noqa: E402

NOT_FOUND = r"59 ft P1A taken out on \w+ \d+ is not found in this reading"


def moved(dx=0.0, dy=0.0, *, page=22, only=None, **row):
    """The rows read again with the plan of `page` moved, its printed words too, or only its wall of `only` feet; `row`: what else is new of them."""
    out = rows()
    for r in out:
        p = r["payload"]
        if r["page_number"] != page or only is not None and p.get("lf") != only:
            continue
        if p.get("rect"):
            p["rect"] = [p["rect"][0] + dx, p["rect"][1] + dy, p["rect"][2] + dx, p["rect"][3] + dy]
            p["pieces"] = [list(p["rect"])]
        for m in p.get("room_marks") or []:
            m["x"], m["y"] = m["x"] + dx, m["y"] + dy
        for a in p.get("apartments") or []:
            if "x" in a:
                a["x"], a["y"] = a["x"] + dx, a["y"] + dy
        for m in ([] if only is not None else [m for looks in p.get("looks") or [] for m in looks]):
            m[1], m[2] = m[1] + dx, m[2] + dy
        r.update(copy.deepcopy(row))
    return out


def without(lf, page=22):
    return [r for r in rows() if not (r["page_number"] == page and r["payload"].get("lf") == lf)]


def longer(page=22):
    out = rows()
    for r in out:
        if r["page_number"] == page and r["payload"].get("lf") == 59.0:
            r["payload"].update(lf=66.0, rect=[250.0, 500.0, 1150.0, 506.0], pieces=[[250.0, 500.0, 1150.0, 506.0]])
    return out


class Words(unittest.TestCase):
    def setUp(self):
        cm = drawings()
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.h = App(rows())

    def on_third(self):
        """(the question that shows the third floor, which of its plans that is or None)"""
        for q in cores(self.h):
            for n, p in enumerate(q.get("plans") or []):
                if p["sheet"] == "A-22":
                    return q, n
            if q["sheet"] == "A-22":
                return q, None
        return None, None

    def say(self, value, taps=(), who="admin"):
        q, n = self.on_third()
        if value == "no" and n is not None:
            return reply(self.h, q, "no", who=who, marks=[{"plan": q["plans"][n]["key"], "taps": list(taps)}])
        if value == "yes" and n is not None:
            return yes_to_all(self.h, q)
        return reply(self.h, q, value, who=who, **({"missing_taps": list(taps)} if taps else {}))

    def take_out(self, lf=59.0, who="admin"):
        q, n = self.on_third()
        tap, w = tap_on(crop(self.h, q, n or 0), lf)
        r = self.say("no", [{**tap, "says": "not_wall", "wall": w["key"]}], who=who)
        self.assertEqual(r.status_code, 200, r.text[:300])
        return w

    def start(self):
        """Every wall is proven, and an old No marked the corridor's 59 ft: taking that line out answers it."""
        self.h = App(rows())
        old_no(self.h, 22, [at(700, 503)])

    def named(self, text, *, counted, asked=None):
        """The word is said on the floor, on every screen and download, and in the question; the floor is not settled."""
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"], f["status"]), (counted, None, "not_finished"))
        self.assertRegex(f["why_not"], text)
        self.assertRegex(next(x["line"] for x in self.h.summary() if x["name"] == "3rd floor"), "counted so far, not settled.*" + text)
        q, n = self.on_third()
        self.assertIsNotNone(q, "nobody is asked to look")
        self.assertRegex(q["plans"][n]["say"] if n is not None else q["callout"], asked or text)
        said = everything(self.h)
        for place in ("Takeoff:", "By floor:"):
            self.assertRegex("\n".join(w for w in said if w.startswith(place)), "not settled")


class ALineTakenOutIsNotFoundAgain(Words):
    def setUp(self):
        super().setUp()
        self.start()

    def test_the_wall_moved_alone(self):
        self.take_out()
        self.h.read(moved(0, 7, only=59.0))
        self.named(NOT_FOUND, counted=307.0)

    def test_nothing_is_read_there_any_more(self):
        self.take_out()
        self.h.read(without(59.0))
        self.named(NOT_FOUND, counted=248.0)
        self.h.read(rows())                               # read again as it was: it is out, and nothing is open
        self.assertEqual((third(self.h)["excluded_lf"], third(self.h)["lf_total"]), (59.0, 248.0))

    def test_the_whole_plan_moved(self):
        for dx, dy in ((0, 7), (0, 8), (40, 40), (-15, 3)):
            for new in ({}, {"file_hash": "H2"}, {"file_hash": "H2", "page_id": "pgNEW", "page_number": 32}):
                with self.subTest(dx=dx, dy=dy, new=new):
                    self.start()
                    self.take_out()
                    self.h.read(moved(dx, dy, **new))
                    self.named("59 ft P1A taken out on .*the plan moved", counted=307.0)
                    f = third(self.h)
                    self.assertEqual([e["lf"] for e in f["counted"] if e.get("marked")], [59.0])      # that very line, by the proven move

    def test_a_move_that_is_not_proven_is_not_found(self):
        self.take_out()
        out = moved(0, 9)
        for n, r in enumerate(r for r in out if r["page_number"] == 22 and r["payload"].get("rect")):
            p = r["payload"]
            p["rect"] = [p["rect"][0], p["rect"][1] + 11 * n, p["rect"][2], p["rect"][3] + 11 * n]
            p["pieces"] = [list(p["rect"])]
        self.h.read(out)
        self.assertRegex(third(self.h)["why_not"], "isn't a wall|" + NOT_FOUND)
        self.assertIsNone(third(self.h)["lf_total"])

    def test_what_closes_it(self):
        for how in ("yes", "put back"):
            with self.subTest(how=how):
                self.start()
                self.take_out()
                self.h.read(without(59.0))
                q, n = self.on_third()
                if how == "yes":
                    self.assertEqual(self.say("yes").status_code, 200)
                else:
                    x = next(x for x in (q["plans"][n] if n is not None else q)["taken_out"])
                    self.assertRegex(x["text"], "not found in this reading")
                    r = run(self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]}))
                    self.assertEqual(r.status_code, 200, r.text[:300])
                    self.assertNotIn("not found in this reading", "\n".join(everything(self.h)))
                    self.assertEqual(self.say("yes").status_code, 200)       # (the old No, which that line had answered, is open again)
                self.assertEqual(third(self.h)["lf_total"], 248.0)

    def test_not_sure_and_another_line_do_not_close_it(self):
        self.take_out()
        self.h.read(moved(0, 7, only=59.0))
        self.assertEqual(self.say("not_sure").status_code, 200)
        self.named(NOT_FOUND, counted=307.0)
        self.take_out(50.0)
        self.named(NOT_FOUND, counted=257.0)

    def test_a_yes_from_before_the_reading_does_not_answer_it(self):
        self.h = App(rows(corridor="unproven"))
        self.take_out(74.0)
        for q in self.h.questions():
            if q["answer"] != "no":
                self.assertEqual((yes_to_all(self.h, q) if q.get("plans") else self.h.answer("admin", q, "yes")).status_code, 200)
        self.say("yes")
        self.assertEqual(third(self.h)["lf_total"], 233.0)
        self.h.read([r for r in rows(corridor="unproven") if not (r["page_number"] == 22 and r["payload"].get("rect", [0, 0])[1] == 200.0)])
        f = third(self.h)
        if f["excluded_lf"] == 0:                         # (the line that was taken out is the one that is gone)
            self.assertIsNone(f["lf_total"])
            self.assertIn("74 ft W1 taken out on", f["why_not"])
            self.assertEqual(f["open_lf"], 0)             # what the Yes put into the total stays there

    def test_a_floor_that_is_in_no_drawing_any_more_is_named(self):
        self.take_out()
        old_no(self.h, 23)
        self.h.read([r for r in rows() if r["page_number"] == 21])
        said = {f["name"]: f for f in self.h.screen()}
        self.assertRegex(said["3rd floor"]["why_not"], NOT_FOUND)
        self.assertIn("a person said on Dec 21 that walls are missing or wrong", said["4th floor"]["why_not"])
        self.assertEqual([said[n]["lf_total"] for n in ("2nd floor", "3rd floor", "4th floor")], [307.0, None, None])


class AnotherWallStandsWhereItWas(Words):
    """The same page of the same file, read at another position: an equally long wall can stand just where the one taken out was."""
    SPOT = [300.0, 500.0, 1100.0, 506.0]

    def read_with_a_twin(self, dy):
        out = moved(0, dy)
        twin = copy.deepcopy(next(r for r in rows() if r["page_number"] == 22 and r["payload"].get("lf") == 59.0))
        self.assertEqual(twin["payload"]["rect"], self.SPOT)
        twin["_id"] += "twin"
        self.h.read(out + [twin])

    def test_the_removal_does_not_go_over_to_it(self):
        for dy in (150, 40, -60):
            with self.subTest(dy=dy):
                self.start()
                self.take_out()
                self.read_with_a_twin(dy)
                self.named("59 ft P1A taken out on .*the plan moved", counted=366.0)
                f = third(self.h)
                self.assertEqual(f["excluded_lf"], 0)
                self.assertEqual([e["at"][1] for e in f["counted"] if e.get("marked")], [500 + dy])      # that very line, where it stands now

    def test_taking_the_wall_there_out_too_leaves_two_words(self):
        """Somebody says that the wall which stands there now is none either: the first line is still to be looked at."""
        self.start()
        first = self.take_out()
        self.read_with_a_twin(150)
        q, n = self.on_third()
        pic = crop(self.h, q, n or 0)
        high = min((w for w in pic["walls"] if w["lf"] == 59.0), key=lambda w: w["at"][1])
        tap = {"x": (high["at"][0] + high["at"][2]) / 2, "y": (high["at"][1] + high["at"][3]) / 2}
        self.assertEqual(self.say("no", [{**tap, "says": "not_wall", "wall": high["key"]}]).status_code, 200)
        self.assertEqual(high["key"], first["key"])                          # the same place of the same page
        self.named("59 ft P1A taken out on .*the plan moved", counted=307.0)
        f = third(self.h)
        self.assertEqual((f["excluded_lf"], [e["at"][1] for e in f["counted"] if e.get("marked")]), (59.0, [650]))
        q, n = self.on_third()
        two = (q["plans"][n] if n is not None else q)["taken_out"]
        self.assertEqual(len({x["key"] for x in two}), 2)
        x = next(x for x in two if not x.get("open"))                        # put back, it is that one alone that is back
        # a line that is not in the list any more: a sentence and "the list changed", for pressing again can never help
        gone = run(self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": "no such line"}))
        self.assertEqual((gone.status_code, gone.json()["detail"]["reason"]), (409, "list_changed"), gone.text[:300])
        self.assertIn("Nothing was put back", gone.json()["detail"]["message"])
        self.assertEqual(run(self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]})).status_code, 200)
        self.named("59 ft P1A taken out on .*the plan moved", counted=366.0)

    def test_nor_when_it_cannot_be_told_how_far_the_plan_moved(self):
        self.start()
        self.take_out()
        out = [r for r in moved(0, 150) if r["page_number"] != 22 or not r["payload"].get("rect")]
        kept = [r for r in moved(0, 150) if r["page_number"] == 22 and r["payload"].get("rect")]
        twin = copy.deepcopy(next(r for r in rows() if r["page_number"] == 22 and r["payload"].get("lf") == 59.0))
        self.h.read(out + kept[:2] + [twin])
        f = third(self.h)
        self.assertEqual((f["excluded_lf"], f["lf_total"]), (0, None))
        self.assertRegex(f["why_not"], NOT_FOUND)

    def test_a_page_that_stands_still_keeps_it_out(self):
        self.start()
        self.take_out()
        for dy in (0, 1, 2):
            self.h.read(moved(0, dy))
            self.assertEqual((third(self.h)["excluded_lf"], third(self.h)["counted_lf"]), (59.0, 248.0))


class EachRemovalHasItsOwnName(Words):
    """Three walls, A, B and C, stood at one spot of a page one after the other, and each was taken out there. "Put it back" means the wall it stood
    beside when it was pressed, however often and in whatever order, and wherever the answer with A is kept by then."""
    GONE = {"question_id": "pg22:filed:3RD FLOOR:apartment:9Z", "unit": "apartment", "name": "9Z"}

    def reading(self, k):
        """The plan stands k * 150 points lower, and one more wall of that length at the spot."""
        out = moved(0, 150 * k)
        for j in range(1, k + 1):
            t = copy.deepcopy(next(r for r in rows() if r["page_number"] == 22 and r["payload"].get("lf") == 59.0))
            y = 500.0 + 150 * (k - j)
            t["_id"] += f"t{j}"
            t["payload"].update(rect=[300.0, y, 1100.0, y + 6], pieces=[[300.0, y, 1100.0, y + 6]])
            out.append(t)
        return out

    def take_at_the_spot(self):
        q, n = self.on_third()
        pic = crop(self.h, q, n or 0)
        w = min((w for w in pic["walls"] if w["lf"] == 59.0), key=lambda w: w["at"][1])
        tap = {"x": (w["at"][0] + w["at"][2]) / 2, "y": (w["at"][1] + w["at"][3]) / 2}
        self.assertEqual(self.say("no", [{**tap, "says": "not_wall", "wall": w["key"]}]).status_code, 200)

    def docs(self):
        return [d for d in self.h.db[wc.COLLECTION].docs if d.get("not_walls")]

    def listed(self):
        q, n = self.on_third()
        return list((q["plans"][n] if n is not None else q)["taken_out"]) if q else []

    def press(self, x):
        r = run(self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]}))
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()

    def back(self):
        """Which of the three are put back, by where the plan stood when each was taken out (0, 1, 2)."""
        return {round((e["on_page"]["rects"][0][1] - 200) / 150) for d in self.docs() for e in d["not_walls"] if e.get("undone_at")}

    def scene(self, *, a_elsewhere, old=False):
        self.start()
        self.take_at_the_spot()
        if a_elsewhere:
            self.docs()[0].update(copy.deepcopy(self.GONE), _id="gone")
        for k in (1, 2):
            self.h.read(self.reading(k))
            self.take_at_the_spot()
        if old:                                            # as stored before a removal had a name of its own
            for d in self.docs():
                for e in d["not_walls"]:
                    e.pop("id")
        which = {wc.removal_id(e): round((e["on_page"]["rects"][0][1] - 200) / 150) for d in self.docs() for e in d["not_walls"]}
        got = {which[x["key"]]: x for x in self.listed()}
        self.assertEqual(sorted(got), [0, 1, 2])
        return got

    def test_every_pair_of_presses(self):
        for a_elsewhere, old in ((True, False), (False, False), (True, True)):
            for first, second in itertools.product(range(3), repeat=2):
                with self.subTest(a_elsewhere=a_elsewhere, old=old, pressed=(first, second)):
                    lines = self.scene(a_elsewhere=a_elsewhere, old=old)
                    self.assertEqual(third(self.h)["excluded_lf"], 59.0)           # (C; A and B are asked about, where they stand now)
                    self.assertNotIn("already", self.press(lines[first]))
                    self.assertEqual(self.back(), {first})
                    kept = copy.deepcopy(self.docs())
                    self.assertEqual(self.press(lines[second]).get("already"), True if first == second else None)
                    self.assertEqual(self.back(), {first, second})
                    if first == second:
                        self.assertEqual(self.docs(), kept)
                    self.assertEqual(third(self.h)["excluded_lf"], 0 if 2 in (first, second) else 59.0)
                    self.assertEqual({x["key"] for x in self.listed()}, {lines[n]["key"] for n in range(3) if n not in (first, second)})

    def test_two_answers_that_hold_the_same_place(self):
        """A in an apartment's answer, B in the corridor's; then the apartment is gone, and later it is back. Each keeps its name."""
        self.scene(a_elsewhere=True)
        one, two = self.docs()
        two["not_walls"] = [e for e in two["not_walls"] if e["on_page"]["rects"][0][1] == 350.0]          # B alone, as the corridor's answer held it
        self.assertEqual({e["key"] for e in one["not_walls"]}, {e["key"] for e in two["not_walls"]})
        a, b = one["not_walls"][0]["id"], two["not_walls"][0]["id"]
        self.assertEqual([x["key"] for x in self.listed()], [a, b])
        self.press(next(x for x in self.listed() if x["key"] == a))
        self.assertEqual([x["key"] for x in self.listed()], [b])
        units = [{"id": i, "track": "filed", "kind": k, "name": n, "floors": [3]} for i, k, n in
                 ((one["question_id"], "apartment", "9Z"), (two["question_id"], "core", "core"))]
        got = wc._carried_answers(units, {d["question_id"]: d for d in self.docs()})                     # the apartment is read again
        self.assertEqual([(e["id"], bool(e.get("undone_at"))) for e in got[one["question_id"]]["not_walls"]], [(a, True)])
        self.assertEqual([(e["id"], bool(e.get("undone_at"))) for e in got[two["question_id"]]["not_walls"]], [(a, True), (b, False)])

    def test_a_name_is_never_given_again(self):
        self.start()
        names = []
        for _n in range(3):
            self.take_at_the_spot()
            x = self.listed()[0]
            self.press(x)
            names.append(x)
        self.assertEqual(len({x["key"] for x in names}), 3)
        self.take_at_the_spot()
        for x in names:                                    # the buttons of old screens
            self.assertTrue(self.press(x)["already"])
        self.assertEqual(third(self.h)["excluded_lf"], 59.0)


class AYesFromBeforeThisVersion(Words):
    """It was stored without the places whose answers stood there when it was given (`also`), so it answers what was said of its own place only."""
    def setUp(self):
        super().setUp()
        self.yes = dict(answer="yes", _id="old yes", answered_at=datetime(2026, 12, 22, 17, tzinfo=timezone.utc))

    def test_it_does_not_answer_a_no_that_came_over_from_an_apartment_that_is_gone(self):
        old_no(self.h, 22, _id="old gone", question_id="pg22:filed:3RD FLOOR:apartment:9Z", unit="apartment", name="9Z")
        old_no(self.h, 22, **self.yes)
        self.named("a person said on Dec 21 that walls are missing or wrong", counted=307.0,
                   asked="said No on Dec 21, 2026 about apartment 9Z: walls are missing or wrong")
        self.assertEqual(self.say("yes").status_code, 200)              # somebody who sees it now answers it
        self.assertEqual(third(self.h)["lf_total"], 307.0)

    def test_it_answers_the_no_of_its_own_place(self):
        old_no(self.h, 22, **self.yes, history=[{"answer": "no", "answered_at": datetime(2026, 12, 21, 17, tzinfo=timezone.utc), "answered_by_name": "Dana"}])
        self.assertEqual(third(self.h)["lf_total"], 307.0)


class ANoWithoutAMark(Words):
    DANA = r"Dana \(Admin\) said No on Dec 21, 2026: walls are missing or wrong"

    def test_taking_a_line_out_does_not_answer_it(self):
        old_no(self.h, 22)
        self.take_out(who="pm_full")
        self.named("a person said on Dec 21 that walls are missing or wrong", counted=248.0, asked=self.DANA)
        self.assertEqual(self.say("yes").status_code, 200)
        self.assertEqual(third(self.h)["lf_total"], 248.0)

    def test_two_people_are_both_named(self):
        old_no(self.h, 22)
        self.assertEqual(self.say("no", [{"x": 0.5, "y": 0.75, "says": "missing"}]).status_code, 200)
        self.named("a person said on Dec 21 that walls are missing or wrong", counted=307.0, asked=self.DANA)
        self.named(r"a person said on \w+ \d+ that walls are missing(;|\.|$)", counted=307.0, asked=r"Admin \(Admin\) said No on [^:]*: walls are missing\.")


class ReadDifferently(Words):
    TEXT = "a line here isn't a wall, and it is read differently now"

    def setUp(self):
        super().setUp()
        self.start()
        self.take_out()
        self.h.read(longer())

    def test_a_missing_wall_elsewhere_does_not_close_it(self):
        self.assertEqual(self.say("no", [{"x": 0.5, "y": 0.75, "says": "missing"}]).status_code, 200)
        self.named(self.TEXT, counted=314.0)

    def test_another_line_does_not_close_it(self):
        self.take_out(50.0)
        self.named(self.TEXT, counted=264.0)

    def test_an_answer_about_that_line_does(self):
        self.take_out(66.0)
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"], f["excluded_lf"]), (248.0, 248.0, 66.0))

    def test_half_of_it_is_not_all_of_it(self):
        out = rows()
        i = next(i for i, r in enumerate(out) if r["page_number"] == 22 and r["payload"].get("lf") == 59.0)
        a, b = out[i], copy.deepcopy(out[i])
        b["_id"] += "b"
        for r, x0, x1, lf in ((a, 300.0, 690.0, 28.7), (b, 710.0, 1100.0, 28.8)):
            r["payload"].update(rect=[x0, 500.0, x1, 506.0], pieces=[[x0, 500.0, x1, 506.0]], lf=lf)
        out.insert(i + 1, b)
        self.h.read(out)
        self.take_out(28.7)
        self.named(self.TEXT, counted=276.8)
        self.take_out(28.8)
        self.assertEqual((third(self.h)["counted_lf"], third(self.h)["lf_total"]), (248.0, 248.0))

    def test_a_yes_does(self):
        self.assertEqual(self.say("yes").status_code, 200)
        self.assertEqual((third(self.h)["counted_lf"], third(self.h)["lf_total"]), (314.0, 314.0))


class TheSmallerThings(Words):
    def test_a_wall_that_stands_there_is_never_called_no_wall(self):
        old_no(self.h, 22)
        q, n = self.on_third()
        tap, _w = tap_on(crop(self.h, q, n or 0), 59.0)
        self.assertEqual(self.say("no", [{**tap, "says": "missing"}]).status_code, 200)
        old_no(self.h, 21)
        self.h.read(moved(0, 1))
        words = "\n".join(everything(self.h))
        self.assertNotIn("still has no wall", words)
        self.assertIn("is it the wrong one?", words)

    def test_the_card_says_which_floors_a_plan_is_for(self):
        old_no(self.h, 22)
        old_no(self.h, 23)
        self.assertEqual([p["floors"] for p in cores(self.h)[0]["plans"]], [[3], [4]])

    def test_the_refusal_counts_only_the_plans_of_the_question(self):
        self.h = App(rows(corridor="unproven"))
        q = cores(self.h)[0]
        up = [{"plan": p["key"], "picture": p["picture"]} for p in q["plans"]]
        got = reply(self.h, q, "yes", plans=[*up, {"plan": "pg99:filed:X", "picture": "0"}])
        self.assertEqual(got.status_code, 409)
        text = got.json()["detail"]["message"]
        self.assertNotIn("3 of its 3", text)
        self.assertIn("a plan that is not in this question", text)
        self.assertIn("2 of its 3 plans", reply(self.h, q, "yes", plans=[*up[:2], {"plan": "pg99:filed:X", "picture": "0"}]).json()["detail"]["message"])

    def test_the_sleeve_spread_reads_no_wall_that_was_taken_out(self):
        rects = lambda: sorted(tuple(r["payload"]["pieces"][0]) for r in run(server._sleeve_arch_rows(str(PROJ)))[0]  # noqa: E731
                               if r["page_id"] == "pg22" and r["payload"].get("pieces"))
        self.start()
        with patch.object(server, "db", self.h.db):
            before, mark = rects(), run(server._sleeve_arch_read(str(PROJ)))
        self.take_out()
        with patch.object(server, "db", self.h.db):
            after, mark2 = rects(), run(server._sleeve_arch_read(str(PROJ)))
        self.assertEqual(set(before) - set(after), {(300.0, 500.0, 1100.0, 506.0)})
        self.assertEqual(len(before) - len(after), 1)
        self.assertNotEqual(mark, mark2)                                     # a drawing kept in memory is made anew
        q, _n = self.on_third()
        x = q["taken_out"][0]
        run(self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]}))
        with patch.object(server, "db", self.h.db):
            self.assertEqual(rects(), before)


# -- ANY SEQUENCE OF ANSWERS, READINGS AND MOVES --------------------------------

class Walk:
    """One set and what was said of it, with this test's OWN record of every word (nothing of it is asked of the module)."""

    def __init__(self, seed):
        self.rng, self.now, self.answers = random.Random(seed), datetime(2026, 1, 1, 17, tzinfo=timezone.utc), {}
        self.walls = {(r["page_number"], r["_id"]): copy.deepcopy(r) for r in rows(corridor=self.rng.choice(("typed", "typed", "unproven")))}
        self.page = {p: {"dx": 0.0, "dy": 0.0, "file": "H", "id": f"pg{p}"} for p in FLOORS}
        self.words, self.log, self.wrong = [], [], []

    # the reading
    def read(self):
        out = []
        for (p, _i), r in self.walls.items():
            at, r = self.page[p], copy.deepcopy(r)
            r.update(file_hash=at["file"], page_id=at["id"])
            pay = r["payload"]
            if pay.get("rect"):
                x0, y0, x1, y1 = pay["rect"]
                pay["rect"] = [x0 + at["dx"], y0 + at["dy"], x1 + at["dx"], y1 + at["dy"]]
                pay["pieces"] = [list(pay["rect"])]
            for m in pay.get("room_marks") or []:
                m["x"], m["y"] = m["x"] + at["dx"], m["y"] + at["dy"]
            for looks in pay.get("looks") or []:
                for m in looks:
                    m[1], m[2] = m[1] + at["dx"], m[2] + at["dy"]
            for a in pay.get("apartments") or []:
                if "x" in a:
                    a["x"], a["y"] = a["x"] + at["dx"], a["y"] + at["dy"]
            out.append(r)
        return out

    def new_reading(self):
        p, how = self.rng.choice(list(FLOORS)), self.rng.choice(("move", "move", "file", "one", "gone", "long", "twin", "nothing"))
        mine = [k for k, r in self.walls.items() if k[0] == p and r["payload"].get("rect")]
        self.log.append((how, p))
        if how in ("move", "file"):
            self.page[p]["dx"] += self.rng.choice((0, 5, 8, 40, -12))
            self.page[p]["dy"] += self.rng.choice((0, 7, 9, 30, -20))
        if how == "twin":                                         # the page moves, and an equally long wall stands where one was taken out
            lines = [w for w in self.words if w["kind"] == "line" and w["open"] and w["wall"][0] == p and self.out_now(w)]
            if lines:
                w = self.rng.choice(lines)
                new = copy.deepcopy(self.walls[w["wall"]])
                self.page[p]["dy"] += 150.0
                at, r, i = self.page[p], w["at"][2], f"twin{len(self.log)}"
                new["_id"], new["payload"]["rect"] = i, [r[0] - at["dx"], r[1] - at["dy"], r[2] - at["dx"], r[3] - at["dy"]]
                self.walls[(p, i)] = new
        if how == "file":
            self.page[p].update(file=f"N{len(self.log)}", id=self.rng.choice((self.page[p]["id"], f"pn{p}-{len(self.log)}")))
        if how in ("one", "gone", "long") and len(mine) > 2:
            k = self.rng.choice(mine)
            r = self.walls[k]["payload"]["rect"]
            if how == "gone":
                del self.walls[k]
            elif how == "one":
                r[1], r[3] = r[1] + 9, r[3] + 9
            else:
                i = 2 if r[2] - r[0] > r[3] - r[1] else 3
                r[i] += 30.0
                self.walls[k]["payload"]["lf"] = round(self.walls[k]["payload"]["lf"] + 2.2, 2)

    # the people
    def place_of(self, k):
        at, r = self.page[k[0]], self.walls[k]["payload"]["rect"]
        return at["file"], at["id"], [r[0] + at["dx"], r[1] + at["dy"], r[2] + at["dx"], r[3] + at["dy"]]

    def out_now(self, w):
        """The line of word `w` is read now just where it was when it was taken out."""
        if w["wall"] not in self.walls:
            return False
        file, _page, r = self.place_of(w["wall"])
        return file == w["at"][0] and all(abs(a - b) <= 3.0 for a, b in zip(r, w["at"][2]))

    def answer(self):
        rs = self.read()
        every = wc.questions(rs, self.answers)["units"]
        us = [u for u in every if u["pieces"] and u["floors"]]
        if not us:
            return
        u = self.rng.choice(us)
        page = u["floors"][0] + 19
        self.now += timedelta(days=1)
        by = dict(user_id="u", name="D", role="pm", now=self.now)
        day, unit = f"{self.now:%b} {self.now.day}", (page, u["kind"])
        how = self.rng.choice(("yes", "no", "missing", "line", "line", "line", "not_sure", "back"))
        self.log.append((how, unit, day))
        here = list({pc["id"]: pc for x in every if x["drawing"] == u["drawing"] for pc in x["pieces"]}.values())
        # (what was said of an apartment with no wall left is said of the corridor beside it now)
        there = {(page, x["kind"]) for x in every if x["floors"] == u["floors"]}
        more, standing = {}, [w for w in self.words if (w["unit"] == unit or unit == (page, wc.CORE) and w["unit"][0] == page and w["unit"] not in there) and w["open"] is not False]
        if how == "back":                                         # any button a screen ever had, one pressed before included
            lines = [w for w in self.words if w["kind"] == "line" and w["id"] in {e["id"] for e in u["not_walls"]}]
            if not lines:
                return
            w = self.rng.choice(lines)
            for press in range(self.rng.choice((1, 2))):
                e, left = wc.put_back(next(x for x in wc.questions(rs, self.answers)["units"] if x["id"] == u["id"])["not_walls"], w["id"], self.now, "u", "D")
                if (e or {}).get("id") != w["id"] or left is None and w["open"] or left is not None and w["open"] is False:
                    self.wrong.append(("the button means another wall, or works twice", press, w))
                if left is not None:
                    self.answers[u["id"]] = {**(self.answers.get(u["id"]) or u["answer"]), "question_id": u["id"], "not_walls": left}
                w["open"] = False
            return
        if how == "line":
            pc = self.rng.choice(u["pieces"])
            e = wc.not_a_wall(pc, u["sheet"], [.5, .5], plan=here, **by)
            more = dict(missing_taps=[[.5, .5]], missing_says=["not_wall"], lines=[e], missing_at=[[pc["rect"][0], pc["rect"][1]]], reach=5.0, near_then=[[]])
            wall = (page, pc["row"])
            for w in self.words:                                  # an answer about that same line
                if w["kind"] == "line" and w["wall"] == wall and w["open"]:
                    w["open"] = None                              # (or, where nobody can tell that it is the same line, still open)
            self.words.append({"kind": "line", "unit": unit, "day": day, "open": True, "wall": wall, "at": copy.deepcopy(self.place_of(wall)), "id": e["id"]})
        elif how == "missing":
            more = dict(missing_taps=[[.5, .5]], missing_says=["missing"], missing_at=[[2000.0 + 50 * len(self.words), 0.0]], reach=5.0, near_then=[[]],
                        on_page=wc.page_of(here))
            self.words.append({"kind": "no", "unit": unit, "day": day, "open": True})
        elif how == "no":
            self.words.append({"kind": "no", "unit": unit, "day": day, "open": True})
        elif how == "yes":
            for w in standing:                                    # it answers every word that is open; a line that is out stays out
                if w["kind"] == "no" or not self.out_now(w):
                    w["open"] = False
        doc = wc.make_answer("P", "C", u, {"yes": "yes", "not_sure": "not_sure"}.get(how, "no"), previous=self.answers.get(u["id"]), **by, **more)
        self.answers[u["id"]] = {**doc, "rev": 1}

    # the rule
    def faults(self):
        t = wc.takeoff(self.read(), self.answers)
        bad = list(self.wrong)
        for f in t["floors"]:
            if not f["floors"]:
                continue
            page = f["floors"][0] + 19
            said = "; ".join([f["why_not"], *f["no_open"]])
            out = [e for e in f["excluded"] if e.get("taken_out")]
            said_of = {w["wall"][1] for w in self.words if w["kind"] == "line"}
            if any(e["row"] not in said_of for e in out):
                bad.append(("a wall is out that nobody took out", f["name"], [e["row"] for e in out if e["row"] not in said_of]))
            still, maybe = 0, any(w["open"] is None for w in self.words if w["unit"][0] == page)
            for w in self.words:
                if w["unit"][0] != page or not w["open"]:
                    continue
                if w["kind"] == "line" and self.out_now(w):
                    if not any(e["row"] == w["wall"][1] for e in out):
                        bad.append(("a line that was taken out counts", f["name"], w))
                    continue
                still += 1
                if f"on {w['day']}" not in said:
                    bad.append(("an open word is not named", f["name"], w, said))
            if still and f["lf_total"] is not None:
                bad.append(("final over an open word", f["name"]))
            if not still and not maybe and f["no_open"]:
                bad.append(("a word that was answered is still open", f["name"], f["no_open"]))
            ids = [e["id"] for k in ("counted", "open", "excluded") for e in f[k]]
            if sorted(ids) != sorted(f"{i}#0" for p, i in self.walls if p == page and self.walls[(p, i)]["payload"].get("rect")):
                bad.append(("the walls do not add up", f["name"]))
        return bad


class AnySequence(unittest.TestCase):
    def test_no_open_word_vanishes_and_no_floor_is_final_over_one(self):
        for seed in range(120):
            w = Walk(seed)
            for step in range(12):
                w.answer() if w.rng.random() < 0.6 else w.new_reading()
                bad = w.faults()
                self.assertEqual(bad, [], f"seed {seed}, step {step}: {w.log}")


if __name__ == "__main__":
    unittest.main()
