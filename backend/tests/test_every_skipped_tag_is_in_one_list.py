"""EVERY PRINTED TAG THAT IS NOT COUNTED IS IN ONE LIST, AND IS NAMED WHENEVER THE COUNT IS NOT THE SCHEDULE'S (lib.plan_printed_count, `left`;
2026-12-30). Made-up drawings only.

  the count is not the schedule's number, or it has none: every tag of the list is named, whatever the reason; nothing says that each is
  counted, and nothing sends a person to the engineer
  the count is the schedule's number: a tag with a proven reason is silent, any other is named, and the number stays
  a riser diagram, a diagram, a detail sheet and an elevation draw the units of the plans again: they are named without a number, after
  the plans, and once for a schedule where it would stand on five marks or more
  a tag is found in every ordinary spelling, and is not read out of other print
  a note is a line of the notes column itself; a sheet of what is taken out is passed over only when its title has nothing else
For any set at all: the tags that are printed = those that are counted + those that are named + those of a riser diagram that is named.
Run alone: python -m pytest tests/test_every_skipped_tag_is_in_one_list.py
"""
from __future__ import annotations

import os
import random
import re
import sys
import unittest
from collections import Counter
from pathlib import Path
from typing import Dict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a_printed_tag_is_counted_only_where_it_is_one_more import TWO, Job, building, flags, more_sheet, on_sheet  # noqa: E402
from test_every_printed_tag_is_counted_once import FAM, FLOORS, H, Set, THREE, box, counted, grid, say  # noqa: E402
from test_no_printed_tag_is_left_out_without_a_word import IS_NO_FLOOR, NO_PLAN, ORDINARY, OF_THE_UNIT, PROVEN, floor_lines, named, under  # noqa: E402

from lib import plan_chat_counts as CC  # noqa: E402
from lib import plan_printed_count as PC  # noqa: E402
from lib import plan_tag_words as TW  # noqa: E402

ENGINEER = "heck with the engineer"
#: one HP-1 each, in the words of ordinary drawings
SPELLED = ("HP 1", "HP\u20131", "HP\u20141", "HP\u20111", "HP- 1", "HP -1", "HP - 1", "HP#1", "HP #1", "HP1", "HP.1", "HP_1", "HP NO. 1", "HP-01", "2-HP-1", "(2) HP-1", "(1) HP-1", "2 HP-1",
           "2x HP-1", "HP-1 (2)", "HP-1 x2", "HP-1 (TYP. OF 2)", "1. HP-1", "2) HP-1", "SEE NOTE 3 HP-1", "KEY NOTE 3 HP-1", "NOTE HP-1", "NOTE: HP-1", "HP-1 EXISTING", "HP-1 ON ROOF CURB",
           "NEW HP-1", "UNIT HP-1", "{HP-1}", "HP-1-A", "CU-HP-1", "APT 2 HP 1", "HP 1 IN CLOSET", "HP 1 W/ CURB", "HP 1 V.I.F.", "HP 1 FT ABOVE", "PROVIDE HP 1 ON THE ROOF", "HP-1 & CONDENSER", "HP-1, SEE DETAIL")
#: more than one mark in a line
SEVERAL = {"HP-1 & 2": ("HP-1", "HP-2"), "HP-1/HP-2": ("HP-1", "HP-2"), "HP-1, 2 AND 3": ("HP-1", "HP-2", "HP-3"), "HP-1 THRU HP-3": ("HP-1", "HP-2", "HP-3"), "HP-1 HP-1": ("HP-1", "HP-1"),
           "HP 1 HP 2": ("HP-1", "HP-2"), "HP-1 TO 3": ("HP-1", "HP-2", "HP-3")}
#: no tag at all
OTHER_PRINT = ("1 HP", "1 HP MOTOR", "3 HP 1 PH", "1/2 HP 1 PH 115V", "HP 1ST FLOOR", "HP 2ND FLOOR", "5 HP 3 PHASE", "MOTOR HP 1/2", "HP 1.5", "2 HP - 208V", "HP 3PH", "CHP 1", "HP-12-100", "10 HP 2 SPEED",
               "14X8", "HP 1 TON")
WITH_WORK = ("1ST FLOOR DEMOLITION AND HVAC PLAN", "2ND FLOOR DEMOLITION AND DUCTWORK PLAN", "2ND FLOOR HVAC PLAN (DEMO)", "ROOF REMOVAL AND EQUIPMENT PLAN", "MECHANICAL DEMOLITION PLAN",
             "DEMOLITION & MECHANICAL PLAN")
TAKEN_OUT = ("DEMOLITION PLAN", "2ND FLOOR DEMOLITION PLAN", "REMOVAL PLAN")
LISTS = ("MECHANICAL SCHEDULES", "LIST OF DRAWINGS", "MECHANICAL LEGEND", "SCHEDULES AND LEGEND")
FIVE = {"HP-1": 5, "HP-2": 2}
NOTES = ("1. PROVIDE VIBRATION ISOLATORS FOR ALL", "UNITS ON THE ROOF AND SEAL ALL OPENINGS", "2. ALL DUCTS TO BE INSULATED AS NOTED", "3. COORDINATE WITH OTHER TRADES")


def flat(t, x, y):
    return [x, y, x + 4.2 * len(t), y + H]


def turned(t, x, y):
    return [x, y, x + H, y + 4.2 * len(t)]


def column(lines, x=1000, y=300, step=10):
    return [(t, flat(t, x, y + step * i)) for i, t in enumerate(lines)]


def with_print(*print_, qty=None):
    """a floor with 4 HP-1 and 2 HP-2 that are all counted, and `print_`"""
    six = [("HP-1", 100, 100), ("HP-1", 400, 100), ("HP-2", 100, 400), ("HP-1", 400, 400), ("HP-2", 700, 300), ("HP-1", 250, 250)]
    return Set({1: six}, {1: set(range(6))}, tags=("HP-1", "HP-2", "HP-3"), qty=qty or {}, extra=[(1, t, b) for t, b in print_])


_ONE = r"heet (\S+) prints (\d+) (?:more )?{} tags?\b"
_ALL = r"(\d+) (?:more )?{} tags are printed and not counted: "


def how_many(said, mark):
    """the uncounted tags of a mark that a text names: the longest of its sentences"""
    return max([int(m.group(2)) for m in re.finditer(_ONE.format(mark), said)] + [int(m.group(1)) for m in re.finditer(_ALL.format(mark), said)], default=0)


def on_the_page(tk, mark):
    """what the take-off's own page says of a mark, each line of it"""
    from lib import plan_takeoff_plain as PL
    p = PL.plain(tk)
    return " | ".join([f"{r.why} {r.minimum_why}" for r in p.rows if r.what.startswith(mark)] + [str(x.what) for x in [*p.not_checked, *p.to_check] if mark in str(x.what)])


def in_the_chat(s, mark):
    """what the assistant says of it (server._takeoff_says)"""
    low = CC.at_least(s.recs, mark)
    got = [*CC.settled(s.recs, s.model(), {}, mark), *low]
    got += CC.also_printed(s.recs, mark, {r["mark"] for r in got})
    return " | ".join(x for r in got if r["mark"] == mark for x in r["payload"]["says"])


class TheCountIsNotTheSchedules(unittest.TestCase):
    def test_every_spelling_is_named(self):
        for t in SPELLED:
            for place in (flat, turned):
                for qty in (FIVE, {}):
                    tk = with_print((t, place(t, 1200, 300)), qty=qty).takeoff()
                    said = named(tk, "HP-1")
                    self.assertEqual((counted(tk, "HP-1") or 4, how_many(said, "HP-1")), (4, 1), (t, place.__name__, qty, said))
                    self.assertNotRegex(said, f"{PROVEN.pattern}|{ENGINEER}", t)

    def test_what_may_mean_two_units_says_so(self):
        for t in ("HP-1 (2)", "(10) HP-1 (5)"):                       # (a unit's own number, as often as not)
            said = named(with_print((t, flat(t, 1200, 300)), qty=FIVE).takeoff(), "HP-1")
            self.assertIn(f'1 more HP-1 tag, not counted (it is written "{t}")', said)
        for t in ("2-HP-1", "(2) HP-1", "2x HP-1", "HP-1 x2", "HP-1 (x2)"):
            self.assertIn(f'1 more HP-1 tag, not counted (it is written "{t.upper()}", which may mean 2 units)', named(with_print((t, flat(t, 1200, 300)), qty=FIVE).takeoff(), "HP-1"))

    def test_several_marks_in_a_line_are_each_named(self):
        for t, marks in SEVERAL.items():
            tk = with_print((t, flat(t, 1200, 300))).takeoff()
            self.assertEqual({m: how_many(named(tk, m), m) for m in set(marks)}, dict(Counter(marks)), t)

    def test_a_tag_in_two_pieces(self):
        for a, b, at, to in (("HP-", "1", [1200, 300, 1213, 307], [1214, 300, 1218, 307]), ("HP", "1", [1200, 300, 1210, 307], [1203, 309, 1207, 316]), ("HP", "-1", [1200, 300, 1210, 307], [1211, 300, 1219, 307]),
                             ("HP", "1", [1200, 300, 1210, 307], [1203, 313, 1207, 320]), ("HP", "1", [1200, 300, 1210, 307], [1203, 322, 1207, 329])):
            self.assertEqual(how_many(named(with_print((a, at), (b, to)).takeoff(), "HP-1"), "HP-1"), 1, (a, b))

    def test_other_print_is_no_tag(self):
        for t in OTHER_PRINT:
            tk = with_print((t, flat(t, 1200, 300)), qty={"HP-1": 5, "HP-2": 3, "HP-3": 1}).takeoff()
            for m in ("HP-1", "HP-2", "HP-3"):
                self.assertNotIn("not counted", "".join(named(tk, m)), t)

    def test_a_proven_reason_is_named_too_and_nobody_is_sent_to_the_engineer(self):
        for words in (w for w in OF_THE_UNIT if "HP" not in w):
            for qty in (FIVE, {}, {"HP-1": 3, "HP-2": 2}):
                said = named(on_sheet(under(words), qty=qty).takeoff(), "HP-1")
                self.assertIn("heet M-101.00 prints 1 more HP-1 tag, not counted (print beside it says: " + words.rstrip(".")[:20], said, words)
                self.assertNotRegex(said, PROVEN)
                self.assertNotIn(ENGINEER, said)

    def test_a_sheet_that_is_no_plan(self):
        for title, kind in (("HVAC GENERAL NOTES", "a sheet of notes"), ("2ND FLOOR DEMOLITION PLAN", "a demolition plan"), ("TITLE SHEET", "the cover sheet")):
            for qty in ({"HP-1": 6, "HP-2": 1}, {}):
                s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg9", "M-109.00", title, TWO)
                tk = s.takeoff()
                said = named(tk, "HP-1")
                self.assertIn(f"heet M-109.00 prints 2 more HP-1 tags, not counted ({kind})", said, title)
                self.assertNotRegex(said, f"{PROVEN.pattern}|{ENGINEER}")
                self.assertEqual(counted(tk, "HP-1"), 3)
                self.assertEqual(s.model()["units"], [], "and nothing is asked about it")

    def test_the_sentence_leaves_the_choice_to_the_person(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 6, "HP-2": 1})
        more_sheet(s, "pg9", "M-501.00", "HVAC RISER DIAGRAM", TWO)
        more_sheet(s, "pg8", "M-502.00", "HVAC RISER DIAGRAM NO.2", TWO)
        more_sheet(s, "pg7", "M-503.00", "MECHANICAL DETAILS", TWO[:1])
        tk = s.takeoff()
        self.assertEqual(flags(tk, "HP-1"), ["HP-1: 3 counted; the schedule says 6. The app may have missed 3. Look for them on the plans. Riser diagrams M-501.00 and M-502.00 and detail sheet M-503.00 print HP-1 5 times, "
                                             "2 more than the app counted on the plans. Check them"])
        self.assertEqual({v[1:] for v in floor_lines(tk, "HP-1").values()}, {(True, "each one counted has its tag printed; at least this many: the schedule says 6")})
        self.assertEqual(flags(tk, "HP-2"), [])
        (one,) = CC.settled(s.recs, s.model(), {}, "how many HP-1")
        self.assertEqual(one["payload"]["says"][0], flags(tk, "HP-1")[0] + ".")

    def test_a_sheet_that_is_only_a_list_is_none(self):
        for title in LISTS:
            s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 6, "HP-2": 1})
            more_sheet(s, "pg9", "M-109.00", title, TWO)
            tk = s.takeoff()
            self.assertEqual(flags(tk, "HP-1"), ["HP-1: 3 counted; the schedule says 6. The app may have missed 3. Look for them on the plans"], title)

    def test_a_row_of_the_schedule_itself_on_a_plan_is_none_and_one_of_any_other_table_is_named(self):
        for name, n in ((FAM, 0), ("TABLE", 1), ("NOTES", 1)):
            s = with_print(("HP-1", box(1100, 300)), ("ROOF", flat("ROOF", 1127, 300)), qty=FIVE)
            table = {"page_id": "pg1", "sheet_number": "M-101.00", "tier": "schedule_cell", "payload": {"name": name, "columns": ["TAG", "PLACE"], "rows": [["HP-1", "ROOF"], ["HP-2", "ROOF"]], "bbox": [1090, 270, 1250, 330]}}
            _rows, cs, _left = PC.complete(s.rows, s.census, s.texts, s.pages, schedules=[table])
            self.assertEqual(how_many(str(((cs[0].get("short") or {}).get("HP-1") or {}).get("all")), "HP-1"), n, name)

    def test_a_unit_in_the_title_strip(self):
        self.assertIn("1 more HP-1 tag, not counted (it stands in the title block)", named(with_print(("HP-1", box(1520, 300)), qty=FIVE).takeoff(), "HP-1"))

    def test_a_sheet_is_said_once_in_a_line(self):
        tk = with_print(("(2) HP-1", flat("(2) HP-1", 1200, 300)), ("HP-1", box(1200, 500)), ("EXISTING", flat("EXISTING", 1200, 509)), qty={"HP-1": 9}).takeoff()
        for said in [ln.check for ln in tk.lines] + [ln.reason for ln in tk.refused]:
            self.assertLessEqual(said.count("M-101.00"), 1, said)
            self.assertNotIn("line of print", "".join(said))
        self.assertEqual(how_many(named(tk, "HP-1"), "HP-1"), 2)


DRAWN_AGAIN = (("HVAC RISER DIAGRAM", "iser diagram"), ("RISER DIAGRAM AND NOTES", "iser diagram"), ("VRF PIPING DIAGRAM", "iagram"), ("MECHANICAL DETAILS", "etail sheet"), ("EQUIPMENT ELEVATIONS", "levation"))
#: a schedule of eight marks, one unit each
EIGHT = [(f"HP-{i}", 60 + 110 * i, 200) for i in range(1, 9)]


def eight(on, qty=None, on_plan=EIGHT, tags=None):
    """a floor with `on_plan` counted, and riser diagrams `on` {sheet: marks}"""
    s = Set({1: on_plan}, {1: set(range(len(on_plan)))}, tags=tags or [t for t, _x, _y in EIGHT], qty=qty or {})
    for i, (sheet, marks) in enumerate(on.items()):
        more_sheet(s, f"pg{60 + i}", sheet, "HVAC RISER DIAGRAM", [(m, 60 + 110 * k, 300) for k, m in enumerate(marks)])
    return s


class ASheetThatDrawsTheUnitsAgain(unittest.TestCase):
    """no "N more" of a riser diagram: they are no more units to buy"""

    def test_it_is_named_without_a_number_and_after_the_plans(self):
        for title, kind in DRAWN_AGAIN:
            again = f"{kind} M-501.00 prints HP-1 too: it draws the units of the plans again, so these are not added"
            for qty in ({"HP-1": 6, "HP-2": 1}, {}):
                s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg9", "M-501.00", title, TWO)
                tk = s.takeoff()
                for said in (named(tk, "HP-1"), on_the_page(tk, "HP-1"), in_the_chat(s, "HP-1")):
                    self.assertIn(again, said, title)
                    self.assertEqual((how_many(said, "HP-1"), said.count("too:")), (0, 1), said)
                    self.assertNotIn(ENGINEER, said)
                self.assertEqual("so this count cannot be checked. " in named(tk, "HP-1"), not qty, "the reason for \"at least\" is the schedule")
                self.assertNotRegex(named(tk, "HP-1"), PROVEN)
                self.assertEqual((counted(tk, "HP-1"), s.model()["units"]), (3, []))
                more_sheet(s, "pg8", "M-109.00", "2ND FLOOR DEMOLITION PLAN", TWO)
                said = named(s.takeoff(), "HP-1")
                self.assertRegex(said, r"heet M-109\.00 prints 2 more HP-1 tags, not counted \(a demolition plan\)\. [A-Z]" + again.replace(".", r"\."), title)

    def test_a_mark_that_is_on_no_plan(self):
        for title, kind in DRAWN_AGAIN:
            for qty in ({}, {"HP-1": "SEE PLAN"}, {"HP-1": 2}):
                s = Set({1: [("HP-2", 100, 100)]}, {1: {0}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg9", "M-501.00", title, TWO)
                tk = s.takeoff()
                for said in (named(tk, "HP-1"), on_the_page(tk, "HP-1"), in_the_chat(s, "HP-1")):
                    self.assertRegex(said, rf"The app found HP-1 only on [a-z ]*{kind} M-501\.00, so it is not counted" + (r"\. The schedule says 2\. Look for them on the plans" if qty.get("HP-1") == 2 else r"(?!\. The)"), (title, qty))
                self.assertEqual(named(tk, "HP-1").count(". "), 2 if qty.get("HP-1") == 2 else 0, "that is all of it")
                self.assertNotIn("HP-1: HP-1", "".join(on_the_page(tk, "HP-1")))

    def test_it_claims_no_more_than_what_the_app_found(self):
        s = Set({1: [("HP-2", 100, 100)]}, {1: {0}}, tags=("HP-1", "HP-2"))
        more_sheet(s, "pg9", "M-501.00", "HVAC RISER DIAGRAM", TWO)
        more_sheet(s, "pg8", "M-102.00", "2ND FLOOR HVAC PLAN", [])
        s.texts = [t for t in s.texts if t["page_id"] != "pg8"]
        self.assertIn("he app could read no tags on M-102.00. The app found HP-1 only on riser diagram M-501.00, so it is not counted", named(s.takeoff(), "HP-1"))

    def test_the_units_are_drawn_again_only_where_no_more_are_printed_than_counted(self):
        for on_riser in range(1, 7):
            for qty in ({}, {"HP-1": 5, "HP-2": 1}):
                s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg8", "M-500.00", "HVAC RISER DIAGRAM", [("HP-1", 60 + 110 * i, 300) for i in range(on_riser - on_riser // 2)])
                more_sheet(s, "pg9", "M-501.00", "HVAC RISER DIAGRAM NO.2", [("HP-1", 60 + 110 * i, 300) for i in range(on_riser // 2)])
                tk = s.takeoff()
                for said in (named(tk, "HP-1"), on_the_page(tk, "HP-1"), in_the_chat(s, "HP-1")):
                    self.assertEqual("the units of the plans again" in said, on_riser <= 3, said)
                    more = f" HP-1 {on_riser} times, {on_riser - 3} more than the app counted on the plans. Check {'it' if on_riser == 4 else 'them'}"
                    self.assertEqual("iser diagrams M-500.00 and M-501.00 print" + more in said, on_riser > 3, said)
                self.assertEqual(counted(tk, "HP-1"), 3)

    def test_a_mark_with_more_on_the_risers_keeps_its_own_line(self):
        marks = [t for t, _x, _y in EIGHT]
        s = eight({"M-501.00": marks, "M-502.00": ["HP-4"]})
        tk = s.takeoff()
        self.assertEqual([ln.reason for ln in tk.refused if ln.tag == "(all)"], ["Riser diagram M-501.00 prints HP-1 to HP-3 and HP-5 to HP-8 too: it draws the units of the plans again, so these are not added"])
        self.assertEqual([t for t in marks if "Riser diagrams M-501.00 and M-502.00 print HP-4 2 times, 1 more than the app counted on the plans. Check it" in named(tk, t)], ["HP-4"])

    def test_it_stands_once_for_a_schedule_where_five_marks_have_it(self):
        marks = [t for t, _x, _y in EIGHT]
        for k in range(1, 9):
            s = eight({"M-501.00": marks[:k]})
            tk = s.takeoff()
            each = [t for t in marks if "too:" in named(tk, t)]
            whole = [ln.reason for ln in tk.refused if ln.tag == "(all)"]
            self.assertEqual((each, whole), (marks[:k], []) if k < 5 else ([], [
                f"Riser diagram M-501.00 prints HP-1 to HP-{k} too: it draws the units of the plans again, so these are not added"]), k)
            self.assertEqual([counted(tk, t) for t in marks], [1] * 8)
            from lib import plan_takeoff_plain as PL
            page = PL.plain(tk)
            self.assertEqual([(r.qty, r.minimum) for r in page.rows if r.what.startswith("HP-")], [(1, True)] * 8, "each keeps its number")
            self.assertEqual(sum("too:" in str(x) for x in [*page.rows, *page.to_check, *page.not_checked]), k if k < 5 else 1)

    def test_a_mark_the_schedule_agrees_with_is_not_in_it_and_one_it_disagrees_with_is(self):
        marks = [t for t, _x, _y in EIGHT]
        tk = eight({"M-501.00": marks}, qty={"HP-1": 1, "HP-2": 1, "HP-3": 2}).takeoff()
        self.assertEqual([ln.reason[:51] for ln in tk.refused if ln.tag == "(all)"], ["Riser diagram M-501.00 prints HP-3 to HP-8 too: it "])
        self.assertEqual(flags(tk, "HP-3"), ["HP-3: 1 counted; the schedule says 2. The app may have missed 1. Look for it on the plans"])
        self.assertEqual({v[1:] for v in floor_lines(tk, "HP-3").values()}, {(True, "each one counted has its tag printed; at least this many: the schedule says 2")})

    def test_marks_on_no_plan_and_marks_on_one_are_two_sentences(self):
        marks = [t for t, _x, _y in EIGHT]
        s = eight({"M-501.00": marks}, on_plan=EIGHT[:3])
        tk = s.takeoff()
        one = "The app found HP-4 to HP-8 only on riser diagram M-501.00, so they are not counted"
        self.assertEqual([(ln.tag, ln.reason, ln.counted) for ln in tk.refused], [(t, one, False) for t in marks[3:]])
        from lib import plan_takeoff_plain as PL
        page = PL.plain(tk)
        self.assertEqual(([x.what for x in page.not_checked], page.to_check, [r.qty for r in page.rows if r.what.startswith("HP-")]), ([one], (), [1, 1, 1]), "once on the page")
        self.assertEqual([x for r in CC.also_printed(s.recs, "how many heat pumps", marks[:3]) for x in r["payload"]["says"] if "only" in x], [one + "."])
        self.assertEqual([x for r in CC.also_printed(s.recs, "how many HP-5") for x in r["payload"]["says"]], ["The app found HP-5 only on riser diagram M-501.00, so it is not counted."])
        self.assertEqual([t for t in marks if "too:" in named(tk, t)], marks[:3])

    def test_the_assistant_says_it_of_the_marks_asked_about(self):
        marks = [t for t, _x, _y in EIGHT]
        s = eight({"M-501.00": marks})
        s.takeoff()
        self.assertEqual([x for r in CC.also_printed(s.recs, "how many HP-3", {"HP-3"}) for x in r["payload"]["says"]],
                         ["Riser diagram M-501.00 prints HP-3 too: it draws the units of the plans again, so these are not added."])
        self.assertEqual([x for r in CC.also_printed(s.recs, "how many heat pumps", set(marks)) for x in r["payload"]["says"]],
                         ["Riser diagram M-501.00 prints HP-1 to HP-8 too: it draws the units of the plans again, so these are not added."])

    def test_marks_are_said_in_short(self):
        for marks, said in ((["HP-1"], "HP-1"), (["HP-2", "HP-1"], "HP-1 and HP-2"), (["HP-3", "HP-1", "HP-2", "HP-10"], "HP-1 to HP-3 and HP-10"),
                            (["TX-1", "KX-2", "KX-1", "KX-3", "TX-2", "ERV"], "ERV, KX-1 to KX-3, TX-1 and TX-2"), (["HP-1A", "HP-1B", "HP-1"], "HP-1, HP-1A and HP-1B")):
            self.assertEqual(PC.marks_said(marks), said)


class TheTakeoffsOwnPage(unittest.TestCase):
    def test_a_reason_in_plain_words_keeps_the_tags_that_are_named_behind_it(self):
        from lib.plan_takeoff_plain import short_reason
        two = "sheets that could carry these symbols could not be read: M-300.00 (names 2 floors (1, 2) and is not counted for each with proof), M-301.00 (names 2 floors (3, 4) and is not counted for each with proof)"
        for raw in (two, "no located symbols", "nothing located; the schedule prints QTY SEE PLAN", "6 located against the schedule's QTY 9: they disagree, so neither is stated", "the picture shows few of the tags the file prints"):
            for tail in ("Sheet M-501.00 prints 3 HP-1 tags, not counted (a riser diagram)", "5 HP-1 tags are printed and not counted: 3 on M-300.00 (the app could not count this sheet) and 2 on M-301.00 (a riser diagram)"):
                said = short_reason("Equipment", f"{raw}. {tail}")
                self.assertTrue(said.endswith(". " + tail), said)
                self.assertGreater(len(said), len(tail) + 20)
                if tail.startswith("5 "):                             # (both sheets are named in the list: not in the head as well)
                    self.assertNotIn("M-300 and M-301", "".join(said))
        self.assertIn("(M-300 and M-301)", short_reason("Equipment", two))

    def test_the_other_reasons_for_at_least_do_not_push_them_out(self):
        from types import SimpleNamespace as N

        from lib.plan_takeoff_plain import _at_least_why
        tail = "at least this many: sheet M-109.00 prints 2 more HP-1 tags, not counted (a riser diagram)"
        for first in ("at least this many: some tags on this floor could not be read", ""):
            self.assertIn("heet M-109.00 prints 2 more HP-1 tags", _at_least_why([N(minimum=True, scope="Floor", check=first), N(minimum=True, scope="Building", check=tail)]))


class TheCountIsTheSchedules(unittest.TestCase):
    def test_a_proven_reason_is_silent_and_any_other_is_one_line(self):
        for t, silent in (("EXISTING HP-1", True), ("HP-1", False), ("(2) HP-1", False), ("PROVIDE HP-1 AT THE ROOF", False), ("HP 1", False)):
            s = with_print((t, flat(t, 1200, 300)), qty={"HP-1": 5 if t == "HP-1" else 4, "HP-2": 2})
            tk = s.takeoff()
            self.assertEqual(building(tk, "HP-1")[:2], (5 if t == "HP-1" else 4, False), t)
            self.assertEqual([how_many(f, "HP-1") for f in flags(tk, "HP-1")], [] if silent or t == "HP-1" else [1], t)
            self.assertEqual(len(CC.also_printed(s.recs, "HP-1")), 0 if silent or t == "HP-1" else 1)
        for title in NO_PLAN + TAKEN_OUT:
            s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 3, "HP-2": 1})
            more_sheet(s, "pg9", "M-109.00", title, TWO)
            tk = s.takeoff()
            self.assertEqual((building(tk, "HP-1")[:2], flags(tk, "HP-1")), ((3, False), []), title)
            self.assertEqual(CC.also_printed(s.recs, "HP-1"), [])


class WhatIsANote(unittest.TestCase):
    def why(self, *print_):
        s = with_print(*print_, qty=FIVE)
        s.takeoff()
        return [x["why"] for x in s.left if x["mark"] == "HP-1"]

    def test_a_line_of_the_notes_column(self):
        for lines in ((*NOTES[:2], "2. PROVIDE HP-1 WITH DISCONNECT", NOTES[3]), ("1. RUN ALL PIPES TO", "THE HP-1 ON THE ROOF", *NOTES[2:]), ("GENERAL NOTES", "PROVIDE HP-1 WITH A CURB"), ("NOTES:", "ALL PIPES TO BE", "RUN TO HP-1"),
                      ("A. PROVIDE HP-1 WITH CURB", "B. INSULATE ALL DUCTS")):
            self.assertEqual(self.why(*column(lines)), [PC.IN_THE_NOTES], lines)

    def test_a_number_or_a_bracket_before_a_tag_is_no_proof_of_one(self):
        for t in ("(2) HP-1", "1. HP-1", "2) HP-1", "SEE NOTE 3 HP-1", "KEY NOTE 3 HP-1", "NOTE HP-1", "NOTE: HP-1 TO HAVE A DISCONNECT", "1. PROVIDE HP-1 WITH DISCONNECT"):
            (why,) = self.why((t, flat(t, 1200, 300)))
            self.assertNotEqual(why, PC.IN_THE_NOTES, t)

    def test_a_label_beside_or_under_the_notes_is_no_note(self):
        right = 1000 + 4.2 * max(map(len, NOTES))
        label = ("HP-1 ON THE ROOF,", "ON A CURB WITH", "SPRING ISOLATORS AND", "DISCONNECT SWITCH")
        for gap in (14, 24, 40, 60):
            self.assertEqual(self.why(*column(NOTES), *column(label, right + gap, 300, 9)), [PC.LONGER], gap)
        self.assertNotIn(PC.IN_THE_NOTES, self.why(*column(NOTES), *column(("HP-1 ON CURB",), 1000, 355)))
        self.assertEqual(self.why(*column(NOTES), *column(("HP-1 ON CURB",), 1000, 340)), [PC.LONGER], "it may be a label, whatever stands over it")


class ASheetOfWhatIsTakenOut(unittest.TestCase):
    def test_only_when_nothing_else_is_in_the_title(self):
        for t in TAKEN_OUT:
            self.assertTrue(TW.no_plan(t), t)
        for t in WITH_WORK:
            self.assertFalse(TW.no_plan(t), t)
            for qty in ({"HP-1": 5, "HP-2": 1}, {"HP-1": 3, "HP-2": 1}, {}):
                s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg9", "M-109.00", t, TWO)
                self.assertEqual(how_many(named(s.takeoff(), "HP-1"), "HP-1"), 2, (t, qty))


class OnlySheetsInUseTakeRoom(unittest.TestCase):
    def family(self, most, replaced):
        """the schedule's own part of the evidence, where one trip brings `most` symbols and `replaced` more stand on a sheet that was replaced"""
        from unittest.mock import patch

        from lib import plan_search as S
        job = Job([("M-101.00", FLOORS[1], THREE, {0, 1, 2, 3}, "f1")], {FAM: ("HP-1", "HP-2")}, {"HP-1": 3, "HP-2": 1})
        docs = job.db["plan_records"].docs
        one = next(d for d in docs if d["record_type"] == "glyph")
        docs[:0] = [{**one, "_id": f"old{i}", "page_id": "replaced"} for i in range(replaced)]
        cursor = type(job.db["plan_records"].find({}))
        all_ = cursor.to_list

        async def limited(c, n=None):
            return (await all_(c, n))[:n]
        with patch.object(job.HN.server, "GLYPH_EVIDENCE_MAX", most), patch.object(cursor, "to_list", limited):
            full, _asked = job.evidence([])
        return S.glyph_books(full).totals.families[FAM]

    def test_the_symbols_of_replaced_sheets_are_not_fetched(self):
        fam = self.family(4, 50)
        self.assertEqual((len(fam.rows), fam.why), (4, "the drawings changed after these counts were made"), "they are all there")

    def test_what_is_said_when_not_every_symbol_could_be_loaded(self):
        self.assertEqual(self.family(3, 0).why, "the app could not load all the tags it read for this schedule")


def every_word(tk):
    """all that a take-off says: its lines, the page, the printed page and the Excel file"""
    import io

    from openpyxl import load_workbook

    from lib import plan_takeoff_export as X
    from lib import plan_takeoff_plain as PL
    p = PL.plain(tk)
    book = load_workbook(io.BytesIO(X.write(tk)), read_only=True)
    return " | ".join([str(tk.lines), str(tk.refused), str(PL.summary(p)), PL.html(p), *(str(c) for ws in book for row in ws.iter_rows(values_only=True) for c in row if c)])


#: a unit whose tag the app does not see, whatever is done to see more of them
UNSEEN = ("UNITHP-1", "H.P.-1", "H P 1", "HPI", "HP l", "")


class AMissedTagMakesNoSentenceFalse(unittest.TestCase):
    """Each sentence about a count has to hold where one more unit is on the plans than the app knows of"""
    FEWER = "HP-1: 4 counted; the schedule says 5. The app may have missed 1. Look for it on the plans"

    def test_fewer_than_the_schedules_are_the_least_there_are(self):
        for t in UNSEEN:
            s = with_print(*([(t, flat(t, 1200, 300))] if t else []), qty=FIVE)
            tk = s.takeoff()
            self.assertEqual((flags(tk, "HP-1"), s.model()["units"]), ([self.FEWER], []), t)
            self.assertEqual({v[:2] for v in floor_lines(tk, "HP-1").values()}, {(4, True)}, t)
            from lib import plan_takeoff_plain as PL
            page = PL.plain(tk)
            (row,) = [r for r in page.rows if r.what.startswith("HP-1")]
            self.assertEqual((row.qty, row.minimum, row.minimum_why, [x.what for x in page.to_check]), (4, True, "At least this many - the schedule says 5", [self.FEWER]))
            self.assertIn(self.FEWER, in_the_chat(s, "HP-1"))
            self.assertIn("HP-1, Floor 1: at least 4.", in_the_chat(s, "HP-1"))
            self.assertNotRegex(every_word(tk), PROVEN, t)

    def test_a_tag_it_sees_and_cannot_place_is_in_the_same_line_and_the_number_stays(self):
        s = with_print(("HP-1 ON ROOF CURB", flat("HP-1 ON ROOF CURB", 1200, 300)), qty=FIVE)
        (said,) = flags(s.takeoff(), "HP-1")
        self.assertTrue(said.startswith(self.FEWER + ". Sheet M-101.00 prints 1 more HP-1 tag, not counted ("), said)
        (u,) = s.model()["units"]                           # (a tap on that plan settles it: one question, as before)
        a = say(u, say(u, {}, "no", points=[(1210, 303)]), "yes", points=[(1210, 303)])
        self.assertEqual(counted(s.takeoff(a), "HP-1"), 5)

    def test_more_than_the_schedules_is_exact_and_goes_to_the_engineer(self):
        s = with_print(qty={"HP-1": 3, "HP-2": 2})
        tk = s.takeoff()
        self.assertEqual(flags(tk, "HP-1"), ["HP-1: 4 counted, each with its tag printed; the schedule says 3. Check with the engineer"])
        self.assertEqual({v for v in floor_lines(tk, "HP-1").values()}, {(4, False, "each one counted has its tag printed")})

    def blank(self, qty, print_=(), title="2ND FLOOR HVAC PLAN"):
        s = with_print(qty=qty)
        more_sheet(s, "pg9", "M-102.00", title, [])
        s.texts = [t for t in s.texts if t["page_id"] != "pg9"] + [{"record_type": "text", "page_id": "pg9", "quote": t, "bbox": b, "read_by": None} for t, b in print_]
        return s, s.takeoff()

    def test_a_plan_the_app_could_read_no_tags_on_is_named_and_only_the_schedules_number_is_exact(self):
        title = [("M-102.00", [1500, 1000, 1580, 1030]), ("2ND FLOOR HVAC PLAN", [400, 900, 640, 914]), ("SCALE: 1/4\" = 1'-0\"", [400, 920, 500, 927])]
        for print_ in ((), title[:1], title):
            for qty in ({}, {"HP-1": 3, "HP-2": 2}, {"HP-1": 4, "HP-2": 2}, FIVE):
                s, tk = self.blank(qty, print_)
                for said in (named(tk, "HP-1"), on_the_page(tk, "HP-1"), in_the_chat(s, "HP-1"), every_word(tk)):
                    self.assertIn("he app could read no tags on M-102.00", said, qty)
                    self.assertNotRegex(said, ENGINEER, qty)
                self.assertEqual({ln.minimum for ln in tk.lines if ln.tag == "HP-1"} - {qty.get("HP-1") != 4}, set() if qty else {False}, qty)
                self.assertEqual(s.model()["units"], [])

    def test_a_plan_with_print_and_a_sheet_that_is_no_plan_are_not(self):
        for title, print_ in (("2ND FLOOR HVAC PLAN", [("CORRIDOR", [400, 400, 440, 407])]), ("HVAC RISER DIAGRAM", []), ("MECHANICAL SCHEDULES", []), ("RPZ INSTALLATION AT:", []), ("HVAC GENERAL NOTES", [])):
            _s, tk = self.blank({"HP-1": 4, "HP-2": 2}, print_, title)
            self.assertNotRegex(every_word(tk), "could read no tags", title)
            self.assertEqual(building(tk, "HP-1")[:2], (4, False), title)

    def test_it_stands_once_for_a_schedule_of_five_marks_and_each_number_keeps_a_reason(self):
        for k in (4, 5):
            s = eight({}, on_plan=EIGHT[:k], tags=[t for t, _x, _y in EIGHT[:k]], qty={"HP-1": 1})
            more_sheet(s, "pg9", "M-102.00", "2ND FLOOR HVAC PLAN", [])
            s.texts = [t for t in s.texts if t["page_id"] != "pg9"]
            tk = s.takeoff()
            whole = [ln.reason for ln in tk.refused if ln.tag == "(all)"]
            self.assertEqual(whole, [] if k == 4 else ["The app could read no tags on M-102.00"])
            for t in s.tags:
                n, least, said = building(tk, t)
                self.assertEqual((n, least, "could read no tags on M-102.00" in said), (1, t != "HP-1", k == 4 and t != "HP-1"), said)
            self.assertEqual("could read no tags on M-102.00" in "".join(flags(tk, "HP-1")), k == 4, "beside the schedule's number")
            for asked in ("how many heat pumps", "how many HP-2"):
                chat = CC.at_least(s.recs, asked)
                chat += CC.also_printed(s.recs, asked, {r["mark"] for r in chat})
                self.assertEqual(sum("could read no tags on M-102.00" in x for r in chat for x in r["payload"]["says"]), (k if "pumps" in asked else 1) if k == 4 else 1, asked)

    def test_a_stored_plumbing_count_is_said_in_the_same_words(self):
        from lib.plan_plumbing_fixtures import as_said_now
        for old, new in (("FD (floor drain): the plans show 2 FD tags in all, but the riser diagram on P-1 prints 3: they disagree", "FD (floor drain): 2 FD tags counted on the plans in all, but the riser diagram on P-1 prints 3: they disagree"),
                         ("W-2: the schedule has 2 lines marked W-2 (3 and 2), and the plans show 3: which of them", "W-2: the schedule has 2 lines marked W-2 (3 and 2), and 3 are counted on the plans: which of them"),
                         ("FD: no riser diagram prints it", "FD: no riser diagram prints it")):
            self.assertEqual(as_said_now({"refused": old, "mark": "x"}), {"refused": new, "mark": "x"})
        self.assertEqual(as_said_now({"count": 3}), {"count": 3})

    def test_any_set_with_units_the_app_does_not_see(self):
        seen = Counter()
        for n in range(60):
            rnd = random.Random(f"unseen/{n}")
            floors = {f: [t for t in grid(rnd, rnd.randint(4, 9), ["HP-1", "HP-2"]) if t[1] < 1000] or THREE for f in (1, 2)}
            extra = [(rnd.choice((1, 2)), t, flat(t, 1150, 100 + 90 * i)) for i, t in enumerate(rnd.choices([t for t in UNSEEN if t], k=rnd.randint(1, 3)))]
            real = Counter(t for ts in floors.values() for t, _x, _y in ts)
            real["HP-1"] += len(extra)
            s = Set(floors, {f: {i for i in range(len(ts)) if rnd.random() < 0.8} or {0} for f, ts in floors.items()}, tags=("HP-1", "HP-2"), extra=extra,
                    qty={t: rnd.choice((real[t], real[t], real[t] + 1, max(real[t] - 1, 1), max(real[t] - 4, 1), "")) for t in ("HP-1", "HP-2")})
            blank = rnd.random() < 0.3
            if blank:
                more_sheet(s, "pg9", "M-103.00", "3RD FLOOR HVAC PLAN", [])
                s.texts = [t for t in s.texts if t["page_id"] != "pg9"]
            tk = s.takeoff()
            chat = " ".join(in_the_chat(s, t) for t in s.tags)
            for said in (every_word(tk), chat):
                self.assertNotRegex(said, PROVEN, n)
            for t in s.tags:
                have, says = int(counted(tk, t)), s.census[0]["qty"][t]
                least = any(ln.minimum for ln in tk.lines if ln.tag == t)
                said = f"{named(tk, t)} {on_the_page(tk, t)} {in_the_chat(s, t)}"
                at = (n, t, have, says, real[t], said)
                kind = "none" if not have else "no number" if not says else "agrees" if have == int(says) else "fewer" if have < int(says) else "more"
                seen[kind, blank] += 1
                if kind == "none":
                    continue
                self.assertEqual(least, blank and kind == "more" or kind in ("fewer", "no number"), at)
                self.assertEqual(ENGINEER in said, kind == "more" and not blank, at)
                self.assertEqual(f"{have} counted; the schedule says {says}. The app may have missed {int(says or 0) - have}" in said, kind == "fewer", at)
                self.assertEqual("could read no tags on M-103.00" in said, blank, at)
                if have < real[t] and not least:
                    self.assertIn(kind, ("agrees", "more"), at)
        self.assertGreaterEqual(min(seen[k, b] for k in ("no number", "agrees", "fewer", "more") for b in (False, True)), 2, seen)


#: how many made-up sets each part of the test below takes (six parts)
SETS = int(os.environ.get("TAG_SETS", "180"))


class PrintedIsCountedPlusNamed(unittest.TestCase):
    """Any set: units, titles, notes, spellings, turned text and columns at random. Whenever the count is not the schedule's, the tags that
    are printed are those that are counted and those that are named, one by one."""

    def piece(self, rnd, x, y):
        """[(text, box)] that fills one free spot of 200 x 90, and the tags in it"""
        kind = rnd.choice(("spelled", "spelled", "several", "of the unit", "ordinary", "notes", "label", "list", "pieces", "legend", "other print", "title strip"))
        self.kinds[kind] += 1
        place = rnd.choice((flat, flat, turned))
        if kind == "spelled":
            t = rnd.choice(SPELLED)
            return [(t, place(t, x, y))], ["HP-1"]
        if kind == "several":
            t = rnd.choice(sorted(SEVERAL))
            return [(t, place(t, x, y))], list(SEVERAL[t])
        if kind in ("of the unit", "ordinary"):
            w = rnd.choice([w for w in (OF_THE_UNIT if kind == "of the unit" else ORDINARY) if "HP" not in w])
            return [("HP-1", box(x, y)), under(w, x, y)], ["HP-1"]
        if kind == "notes":
            ls = [f"{i}. {t}" for i, t in enumerate(rnd.sample(("INSULATE ALL DUCTS", "PROVIDE HP-1 WITH A CURB", "SEAL ALL OPENINGS", "SEE HP-2 FOR PIPES", "COORDINATE WITH OTHERS"), 4), 1)]
            return column(ls, x, y), [m for t in ls for m in re.findall(r"HP-\d", t)]
        if kind == "label":
            return column(("HP-1 ON THE ROOF", "ON A CURB WITH", "SPRING ISOLATORS"), x, y, 9), ["HP-1"]
        if kind == "list":
            marks = [rnd.choice(("HP-1", "HP-2", "HP-3")) for _ in range(rnd.randint(2, 4))]
            return [q for i, m in enumerate(marks) for q in ((m, box(x, y + 16 * i)), ("ROOF UNIT", flat("ROOF UNIT", x + 30, y + 16 * i)))], marks
        if kind == "pieces":
            return rnd.choice(([("HP-", [x, y, x + 13, y + 7]), ("2", [x + 14, y, x + 18, y + 7])], [("HP", [x, y, x + 10, y + 7]), ("2", [x + 3, y + 9, x + 7, y + 16])])), ["HP-2"]
        if kind == "legend":
            return [("LEGEND", [x, y, x + 60, y + 12])] + [q for i, m in enumerate(("HP-1", "HP-2", "HP-3")) for q in ((m, box(x + 4, y + 20 + 15 * i)), ("HEAT PUMP UNIT", flat("HEAT PUMP UNIT", x + 40, y + 20 + 15 * i)))], []
        if kind == "title strip":
            return [("HP-3", box(1520, y))], ["HP-3"]
        t = rnd.choice(OTHER_PRINT)
        return [(t, place(t, x, y))], []

    def one(self, rnd):
        tags = ["HP-1", "HP-2", "HP-3"]
        floors = {f: [t for t in grid(rnd, rnd.randint(4, 12), tags) if t[1] < 960] or THREE for f in range(1, rnd.randint(2, 4))}
        extra, printed = [], Counter(t for ts in floors.values() for t, _x, _y in ts)
        for f in floors:
            for y in rnd.sample(range(60, 820, 120), rnd.randint(0, 4)):
                put, marks = self.piece(rnd, 1130 + rnd.randint(-10, 10), y)
                extra += [(f, t, b) for t, b in put]
                printed.update(marks)
        every = {f: set(range(len(ts))) for f, ts in floors.items()}
        read = every if rnd.random() < 0.6 else {f: {i for i in v if rnd.random() < 0.8} or {0} for f, v in every.items()}
        alone = Counter(t for ts in floors.values() for t, _x, _y in ts)
        s = Set(floors, read, tags=tags, extra=extra, qty={t: rnd.choice((alone[t], printed[t], printed[t] + 1, max(alone[t] - 1, 1), "")) for t in tags})
        again: Dict[str, Counter] = {}                      # {a sheet that draws the units again: its tags}
        for i in range(rnd.randint(0, 3)):
            title = rnd.choice([*IS_NO_FLOOR, *WITH_WORK, *TAKEN_OUT, *LISTS, *(t for t in NO_PLAN if t not in LISTS)])
            what = [t for t in grid(rnd, rnd.randint(1, 5), tags) if t[1] < 1000]
            more_sheet(s, f"pg{40 + i}", f"M-14{i}.00", title, what)
            if not TW.lists_only(title):
                on = again.setdefault(f"M-14{i}.00", Counter()) if any(w in title for w in ("RISER DIAGRAM", "PIPING DIAGRAM", "DETAILS")) and title not in IS_NO_FLOOR else printed
                on.update(t for t, _x, _y in what)
                if rnd.random() < 0.4:
                    t = rnd.choice(SPELLED)
                    s.text(40 + i, t, flat(t, 1130, 300))
                    on["HP-1"] += 1
        return s, printed, again

    def part(self, k):
        self.kinds, unlike, same, redrawn = Counter(), 0, 0, 0
        for n in range(SETS):
            rnd = random.Random(f"{k}/{n}")
            s, printed, again = self.one(rnd)
            tk = s.takeoff()
            for t in s.tags:
                said, says = named(tk, t), s.census[0]["qty"][t]
                here = sum(PC.letters(r["label"]) == "HP" and r["label"] == t for r in s.recs if r.get("record_type") == "glyph")
                at = (k, n, t, says, said)
                if says != str(here) or not here:
                    unlike += 1
                    self.assertEqual(here + how_many(said, t), printed[t], at)
                    for where in (on_the_page(tk, t), in_the_chat(s, t)):
                        self.assertEqual(here + how_many(where, t), printed[t], (*at, where))
                    for sheet, on in again.items():
                        for where in (said, on_the_page(tk, t), in_the_chat(s, t)):
                            self.assertEqual(bool(re.search(rf"\b{sheet}[^:;(]* prints? {t} too: |\bfound {t} only on [^:;(]*\b{sheet}|\b{sheet}[^:;(]* prints? {t} (?:once|\d+ times), ", where)), bool(on[t]), (*at, sheet, where))
                        redrawn += bool(on[t])
                    self.assertNotRegex(" ".join((said, on_the_page(tk, t), in_the_chat(s, t))), PROVEN, at)
                    if printed[t] > here or says.isdigit() and int(says) > here:
                        self.assertNotIn(ENGINEER, said, at)
                else:
                    same += 1
                    open_ = sum(bool(x.get("open")) for x in s.left if x["mark"] == t)
                    self.assertEqual(how_many(said, t), open_, at)
                    self.assertEqual(here + sum(not x.get("never") for x in s.left if x["mark"] == t), printed[t] + sum(on[t] for on in again.values()), at)
        self.assertGreater(min(unlike, same), SETS // 3)
        self.assertGreater(redrawn, SETS // 10)
        self.assertGreaterEqual(len(self.kinds), min(11, SETS // 8))

    def test_part_1(self):
        self.part(1)

    def test_part_2(self):
        self.part(2)

    def test_part_3(self):
        self.part(3)

    def test_part_4(self):
        self.part(4)

    def test_part_5(self):
        self.part(5)

    def test_part_6(self):
        self.part(6)


if __name__ == "__main__":
    unittest.main()
