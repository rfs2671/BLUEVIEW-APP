"""A NO SAYS WHAT IT MEANS, AND A YES IS FOR WHAT WAS LOOKED AT (2026-12-31), through the real app.

  a mark of a No is "a wall is missing here" or "this line isn't a wall": the line is taken out of every total, named with its length,
  type and place, and can be put back; every other proven wall counts, and nothing is said to be "at least"
  a line that cannot be told from its neighbours is asked for, never guessed
  a No of which nobody knows the meaning (an old one): the walls count "so far, not settled", on every screen and download, and the wall
  under each of its marks is named as doubtful
  a Yes is for the plans whose pictures were up, each with the picture that was shown
  a Yes sent again after a lost reply is saved
Run alone: python -m pytest tests/test_a_no_says_what_it_means.py
"""
from __future__ import annotations

import html
import re
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from test_a_no_never_hides_a_proven_wall import App, at, core_id, cores, old_no, reply, rows  # noqa: E402
from test_wall_confirm_routes import run  # noqa: E402
from test_walls_confirmed_everywhere import model_wall_lf  # noqa: E402

PAGE = (1400.0, 1100.0)


@contextmanager
def drawings():
    """The drawings are blank pages of one size; everything else of a picture is made as it is live."""
    from PIL import Image

    class Page:
        width, height = PAGE

        def render(self, clip, dpi):
            return Image.new("RGB", (int(round((clip[2] - clip[0]) * dpi / 72)), int(round((clip[3] - clip[1]) * dpi / 72))), (255, 255, 255))

        def close(self):
            pass

    async def pdf(*_a, **_k):
        return "x.pdf"

    async def items(*_a, **_k):
        return [], {}, {}
    server._WALL_CROPS.clear()
    server._WALL_PAGES.clear()
    with patch.object(server, "_spot_pdf", pdf), patch.object(server, "_spot_current_items", items), \
            patch("lib.plan_page.open_page", lambda *_a, **_k: Page()):
        yield


def crop(h, q, plan=0):
    return h.get(f"wall-questions/{q['id']}/crop?plan={plan}").json()


def tap_on(pic, lf, along=0.5):
    """A finger in the middle of the line of `lf` feet on that picture: (the tap, the line)."""
    w = next(w for w in pic["walls"] if abs(w["lf"] - lf) < 0.01)
    x0, y0, x1, y1 = w["at"]
    return {"x": x0 + (x1 - x0) * (along if x1 - x0 > y1 - y0 else 0.5), "y": y0 + (y1 - y0) * (0.5 if x1 - x0 > y1 - y0 else along)}, w


def pictures(h, q):
    """What a Yes sends: every plan with the picture that was up."""
    return [{"plan": p["key"], "picture": crop(h, q, n)["picture"]} for n, p in enumerate(q["plans"])]


def everything(h):
    """All the words of the wall screens and downloads."""
    out = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            out.append(x)
    walk(h.get("wall-takeoff").json())
    walk(h.get("takeoff-summary").json())
    walk(h.questions())
    for ws in h.workbook():
        for row in ws.iter_rows(values_only=True):
            out += [f"{ws.title}: {c}" for c in row if isinstance(c, str)]
    out += [html.unescape(re.sub(r"<[^>]+>", " ", x)) for x in h.pdf().split("<tr>")]
    return out


def third(h):
    return next(f for f in h.screen() if f["sheet"] == "A-22")


class TheLineIsNotAWall(unittest.TestCase):
    """One plan is wrong because one of its blue lines is no wall."""

    def setUp(self):
        cm = drawings()
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.h = App(rows())
        for page in (21, 22, 23):
            old_no(self.h, page, [at(700, 503)] if page == 22 else [])         # (its mark is on the 59 ft: taking that line out answers it)
        self.look()

    def look(self):
        self.q = cores(self.h)[0]
        self.n = next(n for n, p in enumerate(self.q["plans"]) if p["sheet"] == "A-22")
        self.pic = crop(self.h, self.q, self.n)

    def no(self, *taps, q=None):
        q = q or self.q
        return reply(self.h, q, "no", marks=[{"plan": q["plans"][self.n]["key"], "taps": list(taps)}])

    def take_out(self, lf=59.0):
        tap, w = tap_on(self.pic, lf)
        r = self.no({**tap, "says": "not_wall", "wall": w["key"]})
        self.assertEqual(r.status_code, 200, r.text[:300])
        return w

    def mine(self):
        return next(q for q in cores(self.h) if q.get("taken_out"))

    def test_exactly_that_line_leaves_every_total_and_is_named(self):
        self.h = App(rows())
        for page in (21, 22, 23):
            old_no(self.h, page)
        self.look()
        self.take_out()
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["excluded_lf"], f["open_lf"]), (248.0, 59.0, 0))
        self.assertIsNone(f["lf_total"])                             # the old No has no mark: a line taken out does not answer it (2026-12-31)
        self.assertIn("a person said on Dec 21 that walls are missing or wrong", f["why_not"])
        out = [e for e in f["excluded"]]
        self.assertEqual([e["why"] for e in out], ["taken out: a person said this isn't a wall, 59.0 ft, P1A"])
        self.assertEqual(out[0]["at"], [300, 500, 1100, 506])
        self.assertEqual([g["counted_lf"] for g in self.h.screen() if g["sheet"] != "A-22"], [307.0, 307.0])
        said = "\n".join(everything(self.h))
        self.assertIn("a person said this isn't a wall, 59.0 ft, P1A", said)
        self.assertAlmostEqual(model_wall_lf(self.h), 2 * 307.0 + 248.0, delta=0.05)
        wb = self.h.workbook()
        lengths = [list(r) for r in wb["By floor"].iter_rows(values_only=True) if r and str(r[0]).startswith("Wall type P1A")]
        self.assertEqual(len(lengths), 1)
        self.assertNotIn("59", [str(c) for c in lengths[0][2:3]])

    def test_the_other_walls_of_the_plan_are_not_called_at_least(self):
        self.take_out()
        line = next(f["line"] for f in self.h.summary() if f["name"] == "3rd floor")
        self.assertIn("248.0 LF of wall", line)
        self.assertNotIn("at least 248", "".join(line))

    def test_it_can_be_put_back(self):
        w = self.take_out()
        q = self.mine()
        self.assertEqual([(x["lf"], x["type"]) for x in q["taken_out"]], [(59.0, "P1A")])
        self.assertEqual(q["answer"], "no")
        x = q["taken_out"][0]
        r = run(
            self.h.send("pm_full", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]}))
        self.assertEqual(r.status_code, 200, r.text[:300])
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["excluded"], f["lf_total"]), (307.0, [], None))      # (what that line had answered is open again)
        doc = next(d for d in self.h.db[wc.COLLECTION].docs if d.get("not_walls"))
        self.assertEqual([(e["id"], e["key"]) for e in doc["not_walls"]], [(x["key"], w["key"])])      # (the button names the removal, the picture the place)
        self.assertEqual([bool(e.get("undone_at")) for e in doc["not_walls"]], [True])          # kept, with who put it back
        self.assertEqual(doc["not_walls"][0]["said_by_name"], "Admin")
        again = run(
            self.h.send("admin", "POST", f"wall-questions/{x['place']}/put-back", json={"wall": x["key"]}))
        self.assertEqual((again.status_code, again.json()["already"]), (200, True))

    def test_a_later_yes_keeps_it_out(self):
        self.h = App(rows(corridor="unproven"))
        q = cores(self.h)[0]
        self.q, self.n = q, next(n for n, p in enumerate(q["plans"]) if p["sheet"] == "A-22")
        self.pic = crop(self.h, q, self.n)
        self.take_out(74.0)
        q = next(q for q in cores(self.h) if q["answer"] is None)
        r = reply(self.h, q, "yes", plans=pictures(self.h, q))
        self.assertEqual(r.status_code, 200, r.text[:300])
        for a in [q for q in self.h.questions() if q["unit"] == "apartment"]:
            self.h.answer("admin", a, "yes")
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"], f["excluded_lf"]), (233.0, 233.0, 74.0))

    def test_the_same_reading_again_keeps_it_out_and_another_reading_asks(self):
        self.take_out()
        self.h.read(rows())
        self.assertEqual(third(self.h)["counted_lf"], 248.0)
        changed = rows()
        for r in changed:
            if r["page_number"] == 22 and r["payload"].get("lf") == 59.0:
                r["payload"].update(lf=66.0, rect=[250.0, 500.0, 1150.0, 506.0], pieces=[[250.0, 500.0, 1150.0, 506.0]])
        self.h.read(changed)
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"]), (314.0, None))          # it counts, and it is not settled
        self.assertIn("isn't a wall", f["why_not"])
        self.assertIn("counted so far, not settled", wc.floor_line(f))
        self.assertTrue(any(e.get("marked") for e in f["counted"] if e["lf"] == 66.0))

    def test_a_line_that_cannot_be_told_from_its_neighbour_is_asked_for(self):
        tap, w = tap_on(self.pic, 74.0, along=0.001)                  # the corner: two walls under the finger
        near = [x for x in self.pic["walls"] if wc.under(tap["x"], tap["y"], x, self.pic["reach"], self.pic["width"], self.pic["height"])]
        self.assertGreater(len(near), 1)
        r = self.no({**tap, "says": "not_wall"})
        self.assertEqual(r.status_code, 422)
        far = tap_on(self.pic, 59.0)[1]
        self.assertEqual(self.no({**tap, "says": "not_wall", "wall": far["key"]}).status_code, 422)      # not under the finger
        self.assertEqual(self.no({**tap, "says": "not_wall", "wall": w["key"]}).status_code, 200)

    def test_two_marks_on_one_line_are_one_line(self):
        a, w = tap_on(self.pic, 59.0)
        b, _w = tap_on(self.pic, 59.0, along=0.6)
        self.assertEqual(self.no(*({**t, "says": "not_wall", "wall": w["key"]} for t in (a, b))).status_code, 200)
        self.assertEqual(len(self.mine()["taken_out"]), 1)
        self.assertEqual((third(self.h)["counted_lf"], third(self.h)["excluded_lf"]), (248.0, 59.0))

    def test_both_kinds_on_one_plan(self):
        tap, w = tap_on(self.pic, 59.0)
        r = self.no({**tap, "says": "not_wall", "wall": w["key"]}, {"x": 0.5, "y": 0.75, "says": "missing"})
        self.assertEqual(r.status_code, 200, r.text[:300])
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"], f["excluded_lf"]), (248.0, None, 59.0))
        self.assertRegex(wc.floor_line(f), r"at least 248\.0 LF of wall.*that walls are missing")

    def test_a_line_taken_out_does_not_answer_that_a_wall_is_missing(self):
        """A wall is missing at one place; later somebody says of another line that it isn't a wall: the first is still open."""
        self.assertEqual(self.no({"x": 0.5, "y": 0.75, "says": "missing"}).status_code, 200)
        q = next(q for q in cores(self.h) if q["sheet"] == "A-22" and not q.get("plans"))
        tap, w = tap_on(self.pic, 59.0)
        r = reply(self.h, q, "no", missing_taps=[{**tap, "says": "not_wall", "wall": w["key"]}])
        self.assertEqual(r.status_code, 200, r.text[:300])
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"], f["excluded_lf"]), (248.0, None, 59.0))
        self.assertRegex(wc.floor_line(f), r"at least 248\.0 LF of wall.*that walls are missing")
        mine = self.mine()
        self.assertEqual(mine["answer"], "no")
        self.assertIn("walls are missing", mine["callout"])


class AnOldNo(unittest.TestCase):
    """Nobody knows whether it said that a wall is missing or that a line is no wall."""

    def setUp(self):
        self.h = App(rows())
        old_no(self.h, 22, [at(700, 503)])

    def test_it_is_never_at_least_anywhere(self):
        words = everything(self.h)
        walls = [w for w in words if re.search(r"wall|A-22|3rd|feet|floor", w, re.I)]
        # (the page's own list of its words says what "at least" means, wherever it is used)
        self.assertEqual([w for w in walls if re.search(r"at least(?!\" that there may be more)", w, re.I)], [])
        line = next(f["line"] for f in self.h.summary() if f["name"] == "3rd floor")
        self.assertEqual(line, "3rd floor: 307.0 LF of wall counted so far, not settled: a person said on Dec 21 that walls are missing or wrong; "
                               "the app has read these walls anew since.")
        self.assertIn("counted so far, not settled", "\n".join(w for w in words if w.startswith("Takeoff:")))
        self.assertIn("not settled", "\n".join(w for w in words if w.startswith("By floor:")))
        self.assertIn("counted so far, not settled", re.sub(r"<[^>]+>", " ", self.h.pdf()))

    def test_the_wall_under_the_mark_is_named_as_doubtful(self):
        f = third(self.h)
        self.assertEqual([(e["lf"], "Dec 21" in e["marked"]) for e in f["counted"] if e.get("marked")], [(59.0, True)])
        self.assertIn("a person marked", wc.check_line(f))
        self.assertIn("59.0 LF", wc.check_line(f))

    def test_the_honest_sentence(self):
        old_no(self.h, 23)
        say = next(p["say"] for p in cores(self.h)[0]["plans"] if p["sheet"] == "A-22")
        self.assertIn("There is a wall in the list within about 1.5 ft of the place marked then. Look whether it is the one that was missing.", say)
        self.assertNotIn("still has no wall", "".join(say))
        self.assertNotIn("is a wall in the list now", "".join(say))
        self.assertNotIn("walls are missing;", "".join(say))
        self.assertIn("missing or wrong", say)

    def test_read_anew_only_when_the_walls_differ(self):
        u = next(u for u in wc.questions(self.h.rows, {})["units"] if u["id"] == core_id(22))
        self.h.db[wc.COLLECTION].docs[-1]["geometry_hash"] = u["geometry_hash"]
        self.assertNotIn("app has read these walls anew", "\n".join(everything(self.h)))
        self.assertIn("a person said on Dec 21 that walls are missing or wrong", third(self.h)["why_not"])

    def test_the_totals_sheet_names_the_open_no(self):
        ws = next(ws for ws in self.h.workbook() if ws.title.startswith("Details") and "Totals" in ws.title)
        said = [r for r in ws.iter_rows(values_only=True) if r[0] == "Walls" and r[4]]
        self.assertTrue(said)
        for r in said:
            self.assertNotEqual(r[7], "nothing withheld", r)
            self.assertIn("a person said on Dec 21 that walls are missing or wrong", r[7])


class ALineTakenOutUnderAnOldNo(unittest.TestCase):
    """An old No with two marks, one of them on the corridor's 59 ft; then a person says that this line isn't a wall."""

    def setUp(self):
        cm = drawings()
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.h = App(rows())

    def take_out(self):
        q = next(q for q in cores(self.h) if q["sheet"] == "A-22")
        tap, w = tap_on(crop(self.h, q), 59.0)
        r = reply(self.h, q, "no", missing_taps=[{**tap, "says": "not_wall", "wall": w["key"]}])
        self.assertEqual(r.status_code, 200, r.text[:300])

    def test_the_place_that_is_not_explained_stays_open(self):
        old_no(self.h, 22, [at(700, 503), at(103, 500)])
        self.take_out()
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"]), (248.0, None))
        self.assertIn("a person said on Dec 21 that walls are missing or wrong", f["why_not"])
        self.assertIn("counted so far, not settled", wc.floor_line(f))
        q = self.mine()
        self.assertIsNone(q["answer"])                               # somebody is asked to look at the other place
        self.assertIn("the place marked then", q["callout"])           # (one place is left of the two)
        self.assertEqual(run(self.h.send("admin", "POST", f"wall-questions/{q['id']}/put-back", json={"wall": q["taken_out"][0]["key"]})).status_code, 200)
        self.assertIn("of the 2 places marked then", next(q for q in cores(self.h) if q["sheet"] == "A-22")["callout"])

    def mine(self):
        return next(q for q in cores(self.h) if q.get("taken_out"))

    def test_the_place_that_is_explained_settles_it_and_putting_it_back_opens_it_again(self):
        old_no(self.h, 22, [at(700, 503)])
        self.take_out()
        self.assertEqual((third(self.h)["counted_lf"], third(self.h)["lf_total"]), (248.0, 248.0))
        q = self.mine()
        self.assertEqual(run(self.h.send("admin", "POST", f"wall-questions/{q['id']}/put-back", json={"wall": q["taken_out"][0]["key"]})).status_code, 200)
        f = third(self.h)
        self.assertEqual((f["counted_lf"], f["lf_total"]), (307.0, None))
        self.assertIn("missing or wrong", f["why_not"])


class AMarkOnTheWallThatStoodThere(unittest.TestCase):
    """A No of today without a pick (an older app), tapped on a wall of the picture; then the walls are read again and proven."""

    def test_it_is_never_answered_and_never_still_no_wall(self):
        with drawings():
            h = App(rows(corridor="unproven"))
            q = cores(h)[0]
            n = 1
            pic = crop(h, q, n)
            tap, _w = tap_on(pic, 59.0)
            self.assertEqual(reply(h, q, "no", marks=[{"plan": q["plans"][n]["key"], "taps": [tap]}]).status_code, 200)
            h.read(rows())
            f = next(f for f in h.screen() if f["sheet"] == q["plans"][n]["sheet"])
            self.assertEqual(f["counted_lf"], 307.0)
            self.assertTrue([e for e in f["counted"] if e["lf"] == 59.0 and e.get("marked")])
            said = "\n".join(everything(h))
            self.assertNotIn("still has no wall", said)
            self.assertNotIn("still no wall", said)
            self.assertNotIn("is a wall in the list now", said)
            self.assertIn("was in the list then", said)


class AYesIsForWhatWasLookedAt(unittest.TestCase):
    def setUp(self):
        cm = drawings()
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.h = App(rows(corridor="unproven"))
        self.q = cores(self.h)[0]

    def stored(self):
        return [d["answer"] for d in self.h.db[wc.COLLECTION].docs]

    def test_a_plan_that_was_not_up_or_whose_picture_is_another_is_refused(self):
        up = pictures(self.h, self.q)
        self.assertEqual(len({p["picture"] for p in up}), 3)
        for plans in (up[:2], [p["plan"] for p in up], [*up[:2], {**up[2], "picture": up[0]["picture"]}]):
            r = reply(self.h, self.q, "yes", plans=plans)
            self.assertEqual((r.status_code, self.stored()), (409, []), plans)
        self.assertIn("2 of its 3 plans", reply(self.h, self.q, "yes", plans=up[:2]).json()["detail"]["message"])
        self.assertEqual(reply(self.h, self.q, "yes", plans=up).status_code, 200)
        self.assertEqual(self.stored(), ["yes"] * 3)

    def test_a_yes_sent_again_is_saved_also_when_another_plan_was_confirmed_before(self):
        first = self.q["plans"][0]["key"]
        reply(self.h, self.q, "no", marks=[{"plan": first, "taps": []}])
        one = next(q for q in cores(self.h) if not q.get("plans"))
        self.assertEqual(reply(self.h, one, "yes").status_code, 200)
        two = next(q for q in cores(self.h) if q.get("plans") and q["answer"] is None)
        up = pictures(self.h, two)
        got = [reply(self.h, two, "yes", plans=up) for _ in range(2)]
        self.assertEqual([r.status_code for r in got], [200, 200], got[1].text[:300])
        self.assertEqual(sorted(d["rev"] for d in self.h.db[wc.COLLECTION].docs), [1, 1, 2])          # nothing was written twice


if __name__ == "__main__":
    unittest.main()
