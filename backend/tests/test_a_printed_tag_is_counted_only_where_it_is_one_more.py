"""A PRINTED TAG IS COUNTED ONLY WHERE IT IS ONE MORE THING, A QUESTION IN THE CHAT GETS THE TAKE-OFF'S NUMBER, AND WHAT A PERSON SAID IS
NEVER LOST (lib.plan_printed_count, lib.plan_count_questions, server._with_printed_tags; 2026-12-30). Made-up drawings only.

  only the sheets of the trade that counts a thing, of this drawing set as it stands today; a floor they do not show is said
  a tag in a legend, a detail, a key plan, or beside EXISTING or TO BE REMOVED is no more units, and what cannot be told is said
  each mark asked in the chat: the same number, and the same words for exact or at least
  a ring taken off, a No and a place shown are listed with the person's name when no question is about them any more
  a quantity of a schedule's lost row is the one in its own cell, or none
Run alone: python -m pytest tests/test_a_printed_tag_is_counted_only_where_it_is_one_more.py
"""
from __future__ import annotations

import asyncio
import random
import sys
import time
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_every_printed_tag_is_counted_once import FAM, FLOORS, H, HASH, NOTE, NOW, PC, PID, S, Set, THREE, W, X, box, counted, grid, mid, nq, say  # noqa: E402

from lib import plan_chat_counts as CC  # noqa: E402
from lib import plan_text_marks as TM  # noqa: E402

FANS = "EXHAUST FAN SCHEDULE"


def more_sheet(s, pid, number, title, things):
    """a sheet the reading found nothing on"""
    n = int(pid[2:])
    s.pages.append({**s.pages[0], "_id": pid, "page_number": n, "sheet_number": number, "sheet_title": title})
    for tag, x, y in things:
        s.text(n, tag, box(x, y))
    s.text(n, title, [400, 900, 640, 914])
    s.text(n, number, [1500, 1000, 1580, 1030])


def building(tk, tag):
    """(number, "at least"?, what its line says) of a mark in the building"""
    return next(((ln.qty, bool(ln.minimum), ln.check) for ln in tk.lines if ln.tag == tag and ln.scope == X.BUILDING), None)


TWO = [("HP-1", 100, 600), ("HP-1", 400, 600)]


class TheSheetsOfTheTradeThatCountsIt(unittest.TestCase):
    def both(self, qty, number, title, things=TWO):
        s = Set({1: THREE, 2: THREE}, {1: {0, 1, 2, 3}, 2: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
        more_sheet(s, "pg9", number, title, things)
        return s, s.takeoff()

    def test_another_trades_plan_of_a_floor_that_is_counted_adds_nothing(self):
        for number, title in (("A-102.00", "2ND FLOOR PLAN"), ("P-102.00", "2ND FLOOR PLUMBING PLAN"), ("E-102.00", "2ND FLOOR EQUIPMENT PLAN")):
            _s, tk = self.both({"HP-1": 6, "HP-2": 2}, number, title)
            self.assertEqual(building(tk, "HP-1")[:2], (6, False), title)
            self.assertIn("schedule QTY 6 agrees", building(tk, "HP-1")[2])

    def test_a_floor_only_another_trades_plan_shows_makes_it_at_least_with_the_reason(self):
        for qty in ({"HP-1": 6, "HP-2": 2}, {}):
            s, tk = self.both(qty, "A-103.00", "3RD FLOOR PLAN")
            n, least, said = building(tk, "HP-1")
            self.assertEqual((n, least), (6, True))
            self.assertIn("at least this many: sheet A-103.00 prints 2 more HP-1 tags for the 3rd floor, and no sheet that HP-1 is counted on shows that floor", said)
            self.assertNotIn("A-103", "".join(building(tk, "HP-2")[2]), "it prints no HP-2")
            (one,) = CC.at_least(s.recs, "HP-1")
            self.assertIn("at least 6: sheet A-103.00 prints 2 more HP-1 tags for the 3rd floor", one["payload"]["says"][0])
        # (fewer than the schedule's, each printed: "at least" since the rule of 2026-12-30, and no question a tap on these plans cannot settle)
        s, tk = self.both({"HP-1": 9, "HP-2": 2}, "A-103.00", "3RD FLOOR PLAN")
        self.assertEqual([(ln.qty, ln.minimum) for ln in tk.lines if ln.tag == "HP-1"], [(3, True)] * 2)
        self.assertIn("HP-1: 6 counted; the schedule says 9. The app may have missed 3. Look for them on the plans. Sheet A-103.00 prints 2 more HP-1 tags for the 3rd floor", str(tk.refused))
        self.assertEqual(s.model()["units"], [])

    def test_a_person_who_confirms_the_plans_there_are_does_not_make_the_missing_floor_go_away(self):
        s, _tk = self.both({"HP-1": 5, "HP-2": 2}, "A-103.00", "3RD FLOOR PLAN")
        m, a = s.model(), {}
        (u,) = m["units"]
        while nq.state(u, a)[0] != "yes":
            a = say(u, a, "yes")
        (said,) = [r for r in flags(s.takeoff(a, m), "HP-1")]
        self.assertIn("a person counted 6 on the plans, but the schedule says 5. Sheet A-103.00 prints 2 more HP-1 tags for the 3rd floor", said)

    def test_a_demolition_plan_says_nothing_of_a_floor(self):
        _s, tk = self.both({"HP-1": 6, "HP-2": 2}, "A-003.00", "3RD FLOOR DEMOLITION PLAN")
        self.assertEqual(building(tk, "HP-1")[:2], (6, False))

    def test_a_second_plan_of_the_trade_adds_nothing_to_a_floor_that_is_counted_and_is_not_silent(self):
        _s, tk = self.both({"HP-1": 6, "HP-2": 2}, "M-202.00", "2ND FLOOR PIPING PLAN")
        self.assertEqual(building(tk, "HP-1")[:2], (6, False))
        _s, tk = self.both({}, "M-202.00", "2ND FLOOR PIPING PLAN")
        n, least, said = building(tk, "HP-1")
        self.assertEqual((n, least), (6, True))
        self.assertIn("sheet M-202.00 prints 2 more HP-1 tags, not counted (that floor is counted from sheet M-102.00)", said)

    def test_the_duct_plan_and_the_piping_plan_show_the_same_ones(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), titles={1: "1ST FLOOR DUCT PLAN"})
        more_sheet(s, "pg9", "M-201.00", "1ST FLOOR PIPING PLAN", THREE)
        self.assertEqual(building(s.takeoff(), "HP-1")[0], 3)
        # (named where the schedule has no number, since the one list of 2026-12-30, and silent beside the schedule's own number)
        self.assertIn("sheet M-201.00 prints 3 more HP-1 tags, not counted (sheet M-101.00 shows the same ones)", building(s.takeoff(), "HP-1")[2])
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), titles={1: "1ST FLOOR DUCT PLAN"}, qty={"HP-1": 3, "HP-2": 1})
        more_sheet(s, "pg9", "M-201.00", "1ST FLOOR PIPING PLAN", THREE)
        tk = s.takeoff()
        self.assertEqual((building(tk, "HP-1")[:2], tk.refused), ((3, False), []))

    def test_a_plan_of_the_trade_for_a_floor_that_has_none_is_counted(self):
        _s, tk = self.both({"HP-1": 8, "HP-2": 2}, "M-103.00", "3RD FLOOR HVAC PLAN")
        self.assertEqual(building(tk, "HP-1")[:2], (8, False))


def on_sheet(*print_, qty=None, near=(1200, 300)):
    """a floor with 4 HP-1 that are all counted, one more HP-1 printed at `near`, and `print_` round it"""
    six = [("HP-1", 100, 100), ("HP-1", 400, 100), ("HP-2", 100, 400), ("HP-1", 400, 400), ("HP-2", 700, 300), ("HP-1", 250, 250)]
    return Set({1: six}, {1: set(range(6))}, tags=("HP-1", "HP-2"), qty=qty or {}, extra=[(1, "HP-1", box(*near)), *((1, t, b) for t, b in print_)])


KNOWN = {
    "legend": [("LEGEND", [1200, 280, 1260, 292]), ("HEAT PUMP UNIT", [1240, 300, 1330, 307])],
    "existing": [("EXISTING", [1228, 300, 1268, 307])],
    "removed": [("TO BE REMOVED", [1195, 309, 1255, 316])],
    "others": [("BY OTHERS", [1195, 309, 1245, 316])],
}
UNSURE = {
    "detail": [("TYPICAL HEAT PUMP DETAIL", [1150, 400, 1400, 414]), ("N.T.S.", [1150, 420, 1190, 427])],
    "enlarged": [("ENLARGED MECHANICAL ROOM PLAN", [1150, 500, 1400, 514])],
    "key plan": [("KEY PLAN", [1180, 340, 1260, 352])],
    "typical": [("TYP. OF 3", [1195, 309, 1245, 316])],
}


class ATagThatIsNoMoreUnits(unittest.TestCase):
    def test_it_is_never_counted_and_never_makes_the_schedule_agree(self):
        for name, near in {**KNOWN, **UNSURE}.items():
            s = on_sheet(*near, qty={"HP-1": 5, "HP-2": 2})
            tk = s.takeoff()
            self.assertIsNone(building(tk, "HP-1"), name)
            self.assertIn("we found 4 on the plans but the schedule says 5", str(tk.refused), name)
            self.assertEqual(len([x for x in s.left if x["mark"] == "HP-1"]), 1, name)
            self.assertEqual(building(on_sheet(*near, qty={"HP-1": 4, "HP-2": 2}).takeoff(), "HP-1")[:2], (4, False), name)

    def test_one_that_is_known_to_be_none_is_silent_beside_the_schedules_number_only(self):
        """(where the schedule gives no number every one is named but a legend's: the one list, 2026-12-30; they were silent before)"""
        for name, near in {**KNOWN, **UNSURE}.items():
            n, least, said = building(on_sheet(*near).takeoff(), "HP-1")
            self.assertEqual((n, least), (4, True), name)
            self.assertEqual("sheet M-101.00 prints 1 more HP-1 tag, not counted" in said, name != "legend", (name, said))
            tk = on_sheet(*near, qty={"HP-1": 4, "HP-2": 2}).takeoff()
            self.assertEqual("1 more HP-1 tag" in str(tk.refused), name in UNSURE, name)

    def test_a_word_beside_another_tag_and_a_detail_far_off_say_nothing_of_this_one(self):
        s = on_sheet(("EXISTING", [1228, 330, 1268, 337]), ("HP-2", box(1200, 330)))
        self.assertEqual(building(s.takeoff(), "HP-1")[0], 5)
        self.assertEqual(building(on_sheet(("TYPICAL HEAT PUMP DETAIL", [1200, 60, 1400, 74]), near=(560, 760)).takeoff(), "HP-1")[0], 5)

    def test_a_long_note_over_a_tag_is_about_what_it_names(self):
        note = ("RUN THE DRAIN PIPE TO", "THE NEAREST SINK WITH", "A TRAP AND A SLOPE AS", "SHOWN. TYPICAL FOR ALL")
        lines = lambda n, last: [(t, [1180, 296 - 9 * (n - i), 1290, 303 - 9 * (n - i)]) for i, t in enumerate([*note[4 - n:3], last])]  # noqa: E731
        self.assertEqual(building(on_sheet(*lines(4, note[3])).takeoff(), "HP-1")[0], 5)
        n, _least, said = building(on_sheet(*lines(1, note[3])).takeoff(), "HP-1")
        self.assertEqual((n, "TYPICAL FOR ALL" in said), (4, True), "one line of it stands by itself")
        n, _least, said = building(on_sheet(*lines(4, "ON THE EXISTING WALL")).takeoff(), "HP-1")
        self.assertEqual((n, "not counted (print beside it says: ON THE EXISTING WALL)" in said), (4, True), "its word may be about the wall: said")

    def test_a_fresh_reading_does_not_take_it_from_the_file_either(self):
        class Page:
            pass
        for name, near in {**KNOWN, **UNSURE}.items():
            s = on_sheet(*near)
            page, there = Page(), box(1200, 300)
            page.directed_word_boxes = [(w, b[0] + (b[2] - b[0]) * i / len(t.split()), b[1], b[0] + (b[2] - b[0]) * (i + 0.9) / len(t.split()), b[3], "ltr")
                                        for t, b in ((x["quote"], x["bbox"]) for x in s.texts) for i, w in enumerate(t.split())]
            import unittest.mock as mock
            with mock.patch.object(TM, "_seen", lambda *_a: True):
                got = TM.with_text([], page, 1450.0, ["HP-1", "HP-2"])
            self.assertEqual(Counter(r[0] for r in got), {"HP-1": 4, "HP-2": 2}, name)
            self.assertFalse(any(abs(r[3][0] - there[0]) < 1 for r in got), name)


class TheQuantityOfALostRow(unittest.TestCase):
    COLS = [(50, 80), (120, 150), (200, 240)]

    def got(self, third, extra=()):
        rows = [["HP-1", "2", "100 CFM"], ["HP-2", "3", "200 CFM"], ["HP-3", *third]]
        texts = [{"page_id": "s", "quote": c, "bbox": [x0, 100 + 12 * i, x1, 107 + 12 * i]} for i, r in enumerate(rows) for c, (x0, x1) in zip(r, self.COLS) if c]
        texts += [{"page_id": "s", "quote": q, "bbox": b} for q, b in extra]
        p = {"name": FAM, "columns": ["TAG", "QTY", "CFM"], "rows": rows[:2], "bbox": [40, 90, 260, 123]}
        full = PC.whole_schedules([{"page_id": "s", "tier": "schedule_cell", "payload": p}], texts)[0]["payload"]
        return len(full["rows"]), S.schedule_quantities(full, ["HP-3", "HP-11"])

    def test_it_is_the_number_in_its_own_cell_or_none(self):
        self.assertEqual(self.got(["4", "300 CFM"]), (3, {"HP-3": "4"}))
        self.assertEqual(self.got([None, "300 CFM"], [("7", [140, 124, 165, 131])]), (3, {"HP-3": ""}), "a number beside an empty cell")
        self.assertEqual(self.got([None, None], [("4 300 CFM", [120, 124, 240, 131])]), (3, {"HP-3": ""}), "two cells read as one")
        self.assertEqual(self.got([None, "300 CFM"], [("SEE NOTE 4", [100, 124, 155, 131])]), (3, {"HP-3": ""}), "a remark that reaches in")
        self.assertEqual(self.got([None, "300 CFM"], [("36", [100, 124, 155, 131])]), (3, {"HP-3": ""}), "a model's number")

    def test_a_table_below_with_no_heading_gives_none(self):
        rows = [("HP-1", 0), ("2", 1), ("100 CFM", 2)], [("HP-2", 0), ("3", 1), ("200 CFM", 2)], [("HP-11", 0), ("208", 1), ("60 HZ", 2)]
        texts = [{"page_id": "s", "quote": c, "bbox": [self.COLS[j][0], y, self.COLS[j][1], y + 7]} for r, y in zip(rows, (100, 112, 127)) for c, j in r]
        p = {"name": FAM, "columns": ["TAG", "QTY", "CFM"], "rows": [[c for c, _j in r] for r in rows[:2]], "bbox": [40, 90, 260, 123]}
        full = PC.whole_schedules([{"page_id": "s", "tier": "schedule_cell", "payload": p}], texts)[0]["payload"]
        self.assertNotIn("208", S.schedule_quantities(full, ["HP-11"]).values())


def old_answer(s, floor, mark="HP-1", answer="yes", name="Lee", added=(), removed=(), base=None, tracks=("filed",)):
    """as the question for one size on one plan stored it"""
    at = sorted(([float(v) for v in r["bbox"]] for r in s.rows if r["page_number"] == floor and r["label"] == mark), key=lambda b: (b[1], b[0]))
    qid = f"cnt_{mark}{floor}{name}"
    return {qid: {"question_id": qid, "answer": answer, "mark": mark, "showed": False, "added": [list(p) for p in added], "removed": list(removed), "file_hash": HASH,
                  "base_hash": base or nq._sha([HASH, floor, mark, [[round(v) for v in b] for b in at], [str(floor)]]), "page_number": floor, "tracks": list(tracks),
                  "answered_by": name, "answered_by_name": name, "answered_by_role": "admin", "answered_at": NOW, "rev": 2}}


def flags(tk, mark):
    return [ln.reason for ln in tk.refused if ln.tag == mark and ln.counted]


class APersonsWordIsNeverLost(unittest.TestCase):
    def proven(self, **kw):
        return Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 2, "HP-2": 1}, **kw)

    def test_a_ring_taken_off_that_the_print_proves_is_listed_once_with_the_name(self):
        s = self.proven()
        for a in (old_answer(s, 1, removed=[0]), old_answer(s, 1, removed=[0], base="other")):
            tk = s.takeoff(a)
            self.assertEqual([ln.qty for ln in tk.lines if ln.tag == "HP-1"], [3.0], "the printed count stands")
            self.assertEqual(len([r for r in flags(tk, "HP-1") if "Lee" in r]), 1)
            self.assertIn("Lee, Admin, Dec 29, 2026 took 1 off on 1ST FLOOR HVAC PLAN", str(flags(tk, "HP-1")))

    def test_a_plain_no_is_listed_once_with_the_name(self):
        s = self.proven()
        self.assertEqual([r for r in flags(s.takeoff(old_answer(s, 1, answer="no")), "HP-1") if "Lee" in r],
                         ["HP-1: Lee, Admin, Dec 29, 2026 said that not every one is counted on 1ST FLOOR HVAC PLAN, and did not show which. The app counts 3 there now. Look at it on the drawing"])

    def test_the_same_of_an_answer_about_the_whole_kind(self):
        asked = self.proven(notes=[(1, NOTE, 700, 600)])
        (u,) = asked.model()["units"]
        s = self.proven()
        a = say(u, say(u, {}, "no", [mid(box(100, 100))]), "yes")
        tk = s.takeoff(a)
        self.assertEqual([ln.qty for ln in tk.lines if ln.tag == "HP-1"], [3.0])
        self.assertEqual(len([r for r in flags(tk, "HP-1") if "Dana" in r and "took 1 off" in r]), 1)
        self.assertEqual(len([r for r in flags(s.takeoff(say(u, {}, "no")), "HP") if "said that not every one is counted" in r]), 1)

    def test_places_that_are_all_counted_now_leave_nothing(self):
        s = Set({1: THREE}, {1: {0, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 9, "HP-2": 1})
        a = old_answer(s, 1, added=[(400 + 30, 112)])
        tk = s.takeoff(a)
        self.assertEqual([ln.qty for ln in tk.lines if ln.tag == "HP-1"], [3.0])
        self.assertNotIn("Lee, Admin", "".join([str(tk.lines), str(tk.refused)]))
        self.assertEqual(s.model()["units"], [])

    def test_a_place_is_shown_under_the_name_of_who_showed_it(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 99, "HP-2": 1}, notes=[(1, NOTE, 700, 600)])
        m = s.model()
        tk = s.takeoff({**old_answer(s, 1, added=[(900, 300)]), **old_answer(s, 1, mark="HP-2", name="Max")}, m)
        (ln,) = [ln for ln in tk.lines if ln.tag == "HP, size not read"]
        self.assertIn("Lee, Admin", ln.check)
        self.assertNotIn("Max, Admin", "".join(ln.check))
        (u,) = m["units"]
        a = say(u, say(u, {}, "no", [(900, 300)], name="Lee"), "yes", name="Max")
        (ln,) = [ln for ln in s.takeoff(a, m).lines if ln.tag == "HP, size not read"]
        self.assertIn("Lee, Admin", ln.check)

    def test_a_number_that_becomes_the_schedules_is_no_contradiction(self):
        s = Set({1: THREE + [("HP-2", 700, 300)]}, {1: {0, 1, 2, 3, 4}}, tags=("HP-1", "HP-2"), qty={"HP-1": 99, "HP-2": 2}, notes=[(1, NOTE, 700, 600), (1, "PROVIDE HP-2 HERE", 700, 700)])
        m = s.model()
        (u,) = m["units"]
        a = say(u, {}, "no", [mid(box(700, 300)), (700 + 36, 703)])                       # one HP-2 is none, and one more is in the note
        a = say(u, a, "yes")
        tk = s.takeoff(a, m)
        n, said = building(tk, "HP-2")[0], flags(tk, "HP-2")
        self.assertEqual((n, len(said)), (2, 1), said)                               # (the schedule agrees: only the tag in the line is named)
        self.assertIn("1 more HP-2 tag, not counted (it is part of a longer note: \"PROVIDE HP-2 HERE\")", said[0])
        s2 = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 99, "HP-2": 1}, notes=[(1, NOTE, 700, 600), (1, "PROVIDE HP-2 HERE", 700, 700)])
        m = s2.model()
        for k in m["kin"]:
            if k["mark"] == "HP-2":
                k["says"] = "2"
        a = say(m["units"][0], say(m["units"][0], {}, "no", [(700 + 36, 703)]), "yes")
        tk = s2.takeoff(a, m)
        self.assertEqual(building(tk, "HP-2")[0], 2, "the schedule has 2, and with the one shown there are 2")
        self.assertFalse([x for x in flags(tk, "HP-2") if "the schedule" in x])
        self.assertIn("schedule QTY 2 agrees", building(tk, "HP-2")[2])

    def test_what_is_said_of_a_plan_two_sets_share_counts_in_both(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 9, "HP-2": 1}, notes=[(1, NOTE, 700, 600)])
        two_sets(s)
        m = s.model()
        (u,) = m["units"]
        a = say(u, say(u, {}, "no", [(900, 300)], reads={0: ("HP-2", 900.0, 300.0)}), "yes")
        got = {ln.set_label: ln.qty for ln in s.takeoff(a, m).lines if ln.tag == "HP-2" and ln.scope == X.BUILDING}
        self.assertEqual((len(got), set(got.values())), (2, {2}))

    def test_an_answer_to_other_rings_changes_no_other_sizes_number(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 9, "HP-2": 1}, notes=[(1, NOTE, 700, 600), (1, "PROVIDE HP-2 HERE", 700, 700)])
        m = s.model()
        tap = [(700 + 36, 703)]
        stale = s.takeoff(old_answer(s, 1, added=tap, base="other"), m)
        self.assertEqual(building(stale, "HP-2")[0], 1)
        self.assertEqual(building(s.takeoff(old_answer(s, 1, added=tap), m), "HP-2")[0], 2, "one to these rings holds")


def two_sets(s):
    """the same sheets in the filed set and in the owner's"""
    rows, n = [], 0
    for r in s.rows:
        for t in ("filed", "post_co"):
            n += 1
            p = {**r["payload"], "track": t, "arch": {"sheet_number": "A-101.00", "drawing_track": t, "drawing_track_label": "Owner's set" if t == "post_co" else None}}
            rows.append({**r, "ordinal": n, "payload": p})
    s.rows = rows
    s.census = [dict(c, track=t, count=sum(r["payload"]["track"] == t for r in rows) if c["kind"] == "family" else 0) for t in ("filed", "post_co") for c in s.census]


# ── the app itself: the chat and the take-off, over a stored project ───────

class Job:
    """a stored project: `sheets` [(number, title, [(tag, x, y)], numbers the reading has, file)], `fams` {schedule: its marks}"""

    def __init__(self, sheets, fams, qty, owners=()):
        import plan_run_harness as HN
        from bson import ObjectId
        self.HN, self.db, self.pid = HN, HN.YieldingDB(), str(ObjectId())
        put = lambda c, d: self.db[c].docs.append({"_id": ObjectId(), "project_id": self.pid, "company_id": "c1", **d})  # noqa: E731
        self.db["projects"].docs.append({"_id": ObjectId(self.pid), "company_id": "c1", "name": "P", "address": "X"})
        for f in sorted({x[4] for x in sheets} | {"f1"}):
            put("project_files", {"_id": f, "id": f, "file_id": f, "name": f"{f}.pdf", "file_name": f"{f}.pdf", "file_hash": f * 16, "content_hash": f * 16, "is_deleted": False,
                                  "status": "active", **({"drawing_track": "post_co", "drawing_track_label": "Owner's set"} if f in owners else {})})
        fam_of = {t: n for n, v in fams.items() for t in v}
        n = 0
        page = lambda k, num, title, f: {"file_id": f, "file_hash": f * 16, "file_name": f"{f}.pdf", "page_number": k, "sheet_number": num, "sheet_title": title}  # noqa: E731
        for k, (num, title, things, read, f) in enumerate([*sheets, ("M-600.00", "MECHANICAL SCHEDULES", [], (), "f1")], 1):
            pid, at = ObjectId(), page(k, num, title, f)
            trade = {"M": "mechanical", "A": "architectural", "P": "plumbing"}.get(num[0], "")
            self.db["document_page_index"].docs.append({"_id": pid, "project_id": self.pid, "company_id": "c1", **at, "superseded_by": None, "text_source": "vector",
                                                        "discipline": trade, "status": "indexed", "raw_text": "", "revision_date": None, "indexed_at": NOW})
            text = lambda q, b: put("plan_records", {"record_type": "text", "page_id": str(pid), "quote": q, "bbox": [float(v) for v in b], "read_by": None, "source": "text_layer"})  # noqa: B023,E731
            for i, (tag, x, y) in enumerate(things):
                text(tag, box(x, y))
                if i in read:
                    n += 1
                    fam = fam_of[tag]
                    put("plan_records", {**at, "discipline": trade, "record_type": "glyph", "page_id": str(pid), "label": tag, "bbox": box(x, y), "ordinal": n, "tier": S._GLYPH_TIER, "unit": None,
                                         "glyph_status": "resolved", "payload": {"family": fam, "mech_count": sum(fam_of.get(things[j][0]) == fam for j in read), "track": "filed",
                                                                                 "arch": {"sheet_number": "A" + num[1:]}, "placement": "refused", "label_at": list(mid(box(x, y))),
                                                                                 "pass_key": str(k), "generic_numbering": True}})
            text(title, [400, 900, 640, 914])
            text(num, [1500, 1000, 1580, 1030])
            if num == "M-600.00":
                for name, tags in fams.items():
                    put("plan_records", {"record_type": "schedule", "page_id": str(pid), "file_id": "f1", "sheet_number": num, "tier": "schedule_cell",
                                         "payload": {"name": name, "columns": ["TAG", "QTY", "CFM"], "rows": [[t, str(qty.get(t, "")), "100"] for t in tags], "bbox": [0, 0, 10, 10]}})

    def run(self, make):
        from unittest.mock import patch
        async def go():
            with patch.object(self.HN.server, "db", self.db):
                return await make(self.HN.server)
        return asyncio.run(go())

    def evidence(self, marks):
        """(the take-off's records, {mark: those of a question about it})"""
        async def make(server):
            return await server._glyph_evidence(self.pid, "", everything=True), {m: await server._glyph_evidence(self.pid, f"how many {m} are there") for m in marks}
        return self.run(make)


def what_is_said(records, mark):
    """[(schedule, the building's number, in doubt, at least and why, each floor's number)]"""
    book, out = S.glyph_books(records).totals, []
    for name, f in sorted(book.families.items()) if book is not None else ():
        if mark in map(str, f.tags) and (S._resolved(f, [mark]) or f.qty.get(mark)):
            held, low = CC.doubt(book, f)
            floors = {k: S._floor_count(book, f, [mark], k) for k in {S._row_floor(r) for r in S._resolved(f, [mark])} - {None, ""}}
            out.append((name, S._building_count(book, f, [mark]), mark in held, X._mech_minimum_check(f, mark) if mark in low else "", floors))
    return out


HPS, EFS = ("HP-1", "HP-2"), ("EF-1", "EF-2")


class TheChatSaysWhatTheTakeoffSays(unittest.TestCase):
    def same(self, job, marks, n=0):
        full, asked = job.evidence(marks)
        for m in marks:
            self.assertEqual(what_is_said(asked[m], m), what_is_said(full, m), (n, m))
        return full, asked

    def test_whether_a_sheets_print_is_believed_is_decided_with_every_schedule(self):
        things = [("HP-1", 100, 100), ("HP-1", 400, 100)] + [("EF-1", 100 + 150 * i, 400) for i in range(6)]
        job = Job([("M-101.00", FLOORS[1], things, {0}, "f1")], {FAM: HPS, FANS: EFS}, {"HP-1": 2, "EF-1": 6})
        _full, asked = self.same(job, ["HP-1", "EF-1"])
        self.assertEqual(what_is_said(asked["HP-1"], "HP-1")[0][1], None)

    def test_a_mark_no_schedule_lists_is_found(self):
        job = Job([("M-101.00", FLOORS[1], THREE + [("HP-7", 900, 300)], {0, 1, 2, 3}, "f1")], {FAM: HPS, FANS: EFS}, {"HP-1": 3, "HP-2": 1})
        full, asked = self.same(job, ["HP-7"])
        ((name, number, held, least, floors),) = what_is_said(asked["HP-7"], "HP-7")
        self.assertEqual((name, number, held, list(floors.values())), (FAM, 1, False, [1]))
        self.assertIn("at least this many", least)
        self.assertEqual({c["family"] for c in asked["HP-7"] if c.get("record_type") == S.GLYPH_CENSUS and c["kind"] == "family"}, {FAM})
        self.assertEqual([c for c in job.evidence(["HP-8"])[1]["HP-8"] if c.get("kind") == "family"], [], "and one that is nowhere is not")

    def test_the_architects_plan_in_one_file_with_all_trades(self):
        job = Job([("M-101.00", FLOORS[1], THREE, {0, 1, 2, 3}, "f1"), ("M-102.00", FLOORS[2], THREE, {0, 1, 2, 3}, "f1"), ("A-102.00", "2ND FLOOR PLAN", TWO, (), "f1")],
                  {FAM: HPS}, {"HP-1": 6, "HP-2": 2})
        full, _asked = self.same(job, HPS)
        self.assertEqual(what_is_said(full, "HP-1")[0][1:4], (6, False, ""))

    def test_a_sheet_of_the_other_set_and_a_replaced_one_add_nothing(self):
        two = [("M-102.00", FLOORS[2], THREE, {0, 1, 2, 3}, "f2")]
        job = Job([("M-101.00", FLOORS[1], THREE, {0, 1, 2, 3}, "f1"), *two, ("M-103.00", FLOORS[3], TWO, (), "f3")], {FAM: HPS}, {}, owners=("f3",))
        full, _asked = self.same(job, HPS)
        self.assertEqual(what_is_said(full, "HP-1")[0][1], 6, "the owner's third floor is not the filed set's")
        replaced = Job([("M-101.00", FLOORS[1], THREE, {0, 1, 2, 3}, "f1"), *two, ("M-103.00", FLOORS[3], TWO, (), "f1"), ("M-103.00", FLOORS[3], [("HP-2", 100, 600)], (), "f2")], {FAM: HPS}, {})
        now = replaced.db["document_page_index"].docs
        old, new = [d for d in now if d["sheet_number"] == "M-103.00"]
        old["revision_date"], new["revision_date"], old["superseded_by"] = "2026-01-01", "2026-06-01", str(new["_id"])
        full, _asked = self.same(replaced, HPS)
        self.assertEqual((what_is_said(full, "HP-1")[0][1], what_is_said(full, "HP-2")[0][1]), (6, 3))

    def test_any_job(self):
        """other trades' sheets in one file, floors without a plan of the trade, print that is partly read, two schedules, notes of all kinds"""
        rnd = random.Random(30)
        for n in range(25):
            fams = {FAM: HPS, FANS: EFS}
            sheets, true = [], Counter()
            for f in range(1, rnd.randint(2, 5)):
                things = grid(rnd, rnd.randint(4, 14), [*HPS, *EFS] + ["HP-7"] * (rnd.random() < 0.3))
                read = {i for i, t in enumerate(things) if t[0] != "HP-7" and rnd.random() < rnd.choice((0.3, 0.8, 1))}
                if f == 1 or rnd.random() < 0.8:
                    sheets.append((f"M-10{f}.00", FLOORS[f], things, read or {next(i for i, t in enumerate(things) if t[0] != "HP-7")}, "f1"))
                    true.update(t for t, _x, _y in things)
                if rnd.random() < 0.7:
                    sheets.append((f"A-10{f}.00", FLOORS[f].replace(" HVAC", ""), rnd.sample(things, len(things) // 2), (), "f1"))
            job = Job(sheets, fams, {t: true[t] + rnd.choice((0, 0, 1)) for t in [*HPS, *EFS] if rnd.random() < 0.8})
            full, _asked = self.same(job, [*HPS, *EFS, "HP-7"], n)
            for t in [*HPS, *EFS]:
                for _name, number, _held, _least, _floors in what_is_said(full, t):
                    self.assertLessEqual(number or 0, true[t], (n, t, "never more than the trade's own plans print"))


class AnySheet(unittest.TestCase):
    def test_no_tag_that_is_no_unit_is_ever_counted_and_no_floor_is_missing_without_a_word(self):
        rnd = random.Random(1230)
        for n in range(120):
            tags = ["HP-1", "HP-2", "HP-3"]
            floors = {f: [t for t in grid(rnd, rnd.randint(5, 14), tags) if t[1] < 1000] or THREE for f in range(1, rnd.randint(2, 4))}
            extra, odd = [], Counter()
            for f in floors:
                for near in rnd.sample([*KNOWN.values(), *UNSURE.values()], rnd.randint(0, 1)):
                    extra += [(f, "HP-1", box(1200, 300)), *((f, t, b) for t, b in near)]
                    odd[f] += 1
            s = Set(floors, {f: set(range(len(ts))) for f, ts in floors.items()}, tags=tags, extra=extra,
                    qty={t: sum(x[0] == t for ts in floors.values() for x in ts) + rnd.choice((0, 0, 1)) for t in tags})
            for f in floors:                                               # the architect's plans, one of a floor no other sheet shows
                if rnd.random() < 0.5:
                    more_sheet(s, f"pg{f + 20}", f"A-10{f}.00", FLOORS[f].replace(" HVAC", ""), rnd.sample(floors[f], 2))
            lost = rnd.random() < 0.4
            if lost:
                more_sheet(s, "pg30", "A-107.00", "7TH FLOOR PLAN", [("HP-1", 100, 100)])
            true = Counter(t for ts in floors.values() for t, _x, _y in ts)
            tk = s.takeoff()
            self.assertEqual({t: counted(tk, t) for t in tags if true[t]}, dict(true), n)
            if true["HP-1"] and lost:
                got = building(tk, "HP-1")
                self.assertTrue(got[1] if got else True, n)
                self.assertRegex(str([ln for ln in [*tk.lines, *tk.refused] if ln.tag == "HP-1"]), r"A-107\.00 prints 1 more HP-1 tag|1 on A-107\.00 \(the 7th floor, which no sheet", n)

    def test_what_older_answers_say_is_kept_or_listed_and_the_printed_count_stands(self):
        rnd = random.Random(77)
        for n in range(120):
            things = grid(rnd, rnd.randint(4, 10), ["HP-1", "HP-2"]) + [("HP-1", 60, 800)]
            true = Counter(t for t, _x, _y in things)
            asked = rnd.random() < 0.4                                      # (a question about HP-1 is open, or the print proves it)
            s = Set({1: things}, {1: set(range(len(things)))}, tags=("HP-1", "HP-2"), qty={"HP-1": true["HP-1"] + 3, "HP-2": true["HP-2"] or ""}, notes=[(1, NOTE, 1300, 850)] * asked)
            a, took, no = {}, Counter(), Counter()
            for mark, name in (("HP-1", "Lee"), ("HP-2", "Max")):
                if not true[mark] or rnd.random() < 0.3:
                    continue
                kind = rnd.choice(("off", "no", "tap"))
                a.update(old_answer(s, 1, mark, "no" if kind == "no" else "yes", name, removed=[0] if kind == "off" else (), base=rnd.choice((None, "other")),
                                    added=[(things[0][1] + 30, things[0][2] + 6)] if kind == "tap" else ()))
                took[mark], no[mark] = kind == "off", kind == "no"
            m = s.model()
            tk = s.takeoff(a, m)
            for mark, name in (("HP-1", "Lee"), ("HP-2", "Max")):
                if not true[mark] or mark == "HP-1" and asked:
                    continue
                self.assertEqual(sum(ln.qty for ln in tk.lines if ln.tag == mark and ln.scope == X.FLOOR), true[mark], (n, mark))
                if not asked:
                    self.assertEqual(len([r for r in flags(tk, mark) if name in r]), int(bool(took[mark] or no[mark])), (n, mark, flags(tk, mark)))


    def test_what_is_said_of_a_shared_plan_counts_in_every_set_and_only_while_its_rings_stand(self):
        rnd, seen = random.Random(1112), Counter()
        for n in range(150):
            hp2 = rnd.randint(1, 4)
            things = [("HP-1", 100 + 200 * i, 100) for i in range(rnd.randint(1, 5))] + [("HP-2", 100 + 200 * i, 300) for i in range(hp2)]
            shown, off = rnd.randint(0, 2), rnd.random() < 0.4
            notes = [(1, NOTE, 700, 600)] + [(1, "PROVIDE HP-2 HERE", 700, 660 + 60 * i) for i in range(2)]
            s = Set({1: things}, {1: set(range(len(things)))}, tags=("HP-1", "HP-2"), qty={"HP-1": 99, "HP-2": rnd.choice((hp2, hp2 + 1))}, notes=notes)
            holds, both, new = rnd.random() < 0.6, rnd.random() < 0.6, rnd.random() < 0.5
            taps = [(700 + 36, 663 + 60 * i) for i in range(shown)]
            a = old_answer(s, 1, added=taps, base=None if holds else "other")       # the answer to HP-1's own question, with places of HP-2
            if both:
                two_sets(s)
            m = s.model()
            (u,) = m["units"]
            if new:                                                                 # the same said about the whole kind
                reads, spots = {}, [*taps, *([mid(box(100, 300))] if off else [])]
                a = {}
                if spots:
                    a = say(u, a, "no", spots, reads=reads)
                a = say(u, a, "yes")
            tk = s.takeoff(a, m)
            got = [ln.qty for ln in tk.lines if ln.tag == "HP-2" and ln.scope == X.FLOOR]
            proven = all(r["payload"].get("tag_printed") for r in s.recs if r.get("record_type") == "glyph" and r["label"] == "HP-2")
            # (one shown in a note teaches the other note like it, and the look before the yes had both)
            asked = "HP-2" in u["pages"][0]["asked"]                                 # (its own number waits for the yes)
            want = hp2 + ((2 if shown else 0) if new else shown if holds and not asked else 0) - (new and off and not proven)
            self.assertEqual((len(got), set(got) or {0}), (1 + both if want else len(got), {want}), (n, new, holds, both))
            if shown and not new and not holds:
                self.assertTrue([r for r in s.takeoff(a, m).refused if "Lee" in r.reason] or nq.state(u, a)[0] != "yes", n)
            seen[(new, holds, both)] += 1
        self.assertEqual(len(seen), 8)

    def test_what_is_looked_up_by_place_leaves_nothing_near_out(self):
        from lib.plan_tag_words import Near
        rnd = random.Random(5)
        for _n in range(60):
            boxes = [(x, y, x + rnd.uniform(1, 300), y + rnd.uniform(1, 80)) for x, y in ((rnd.uniform(0, 900), rnd.uniform(0, 900)) for _i in range(60))]
            near, b, reach = Near(boxes), boxes[0], rnd.uniform(0, 200)
            want = [i for i, o in enumerate(boxes) if o[0] <= b[2] + reach and o[2] >= b[0] - reach and o[1] <= b[3] + reach and o[3] >= b[1] - reach]
            got = near(b, reach)
            self.assertEqual(got, sorted(got))
            self.assertLessEqual(set(want), set(got))


class ADenseSet(unittest.TestCase):
    def test_twenty_floors_of_a_hundred_and_twenty_tags_and_much_other_print(self):
        rnd = random.Random(1)
        tags = [f"HP-{i}" for i in range(1, 41)]
        fl = {f: [(rnd.choice(tags), 40 + (i % 36) * 38, 40 + (i // 36) * 60) for i in range(120)] for f in range(1, 21)}
        s = Set(fl, {f: {i for i in range(120) if rnd.random() < 0.8} for f in fl}, tags=tags, qty={t: 50 for t in tags}, titles={f: f"{f}TH FLOOR HVAC PLAN" for f in fl})
        for f in fl:
            for _i in range(1500):
                x, y = rnd.uniform(20, 1450), rnd.uniform(20, 860)
                s.text(f, rnd.choice(["12x8", "150 CFM", "BEDROOM", "UP", '10"']), [x, y, x + 20, y + 6])
        t = time.process_time()
        s.records()
        self.assertLess(time.process_time() - t, 15.0, "3 s on a desk, 43 s when each piece of print was held against each other one")


if __name__ == "__main__":
    unittest.main()
