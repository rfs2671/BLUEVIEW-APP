"""EVERY PRINTED TAG THAT IS NOT COUNTED IS IN ONE LIST, AND IS NAMED WHENEVER THE COUNT IS NOT THE SCHEDULE'S (lib.plan_printed_count, `left`;
2026-12-30). Made-up drawings only.

  the count is not the schedule's number, or it has none: every tag of the list is named, whatever the reason; nothing says that each is
  counted, and nothing sends a person to the engineer
  the count is the schedule's number: a tag with a proven reason is silent, any other is named, and the number stays
  a tag is found in every ordinary spelling, and is not read out of other print
  a note is a line of the notes column itself; a sheet of what is taken out is passed over only when its title has nothing else
For any set at all: the tags that are printed = those that are counted + those that are named.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a_printed_tag_is_counted_only_where_it_is_one_more import TWO, Job, building, flags, more_sheet, on_sheet  # noqa: E402
from test_every_printed_tag_is_counted_once import FAM, FLOORS, H, Set, THREE, box, counted, grid  # noqa: E402
from test_no_printed_tag_is_left_out_without_a_word import IS_NO_FLOOR, NO_PLAN, ORDINARY, OF_THE_UNIT, PROVEN, floor_lines, named, under  # noqa: E402

from lib import plan_chat_counts as CC  # noqa: E402
from lib import plan_printed_count as PC  # noqa: E402
from lib import plan_tag_words as TW  # noqa: E402

ENGINEER = "Ask the engineer which one is right"
#: one HP-1 each, in the words of ordinary drawings
SPELLED = ("HP 1", "HP\u20131", "HP\u20141", "HP\u20111", "HP- 1", "HP -1", "HP - 1", "HP#1", "HP #1", "HP1", "HP.1", "HP_1", "HP NO. 1", "HP-01", "2-HP-1", "(2) HP-1", "(1) HP-1", "2 HP-1",
           "2x HP-1", "HP-1 (2)", "HP-1 x2", "HP-1 (TYP. OF 2)", "1. HP-1", "2) HP-1", "SEE NOTE 3 HP-1", "KEY NOTE 3 HP-1", "NOTE HP-1", "NOTE: HP-1", "HP-1 EXISTING", "HP-1 ON ROOF CURB",
           "NEW HP-1", "UNIT HP-1", "{HP-1}", "HP-1-A", "CU-HP-1", "PROVIDE HP 1 ON THE ROOF", "HP-1 & CONDENSER", "HP-1, SEE DETAIL")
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
                    self.assertNotIn(PROVEN, said, t)
                    self.assertNotIn(ENGINEER, said, t)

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
        for a, b, at, to in (("HP-", "1", [1200, 300, 1213, 307], [1214, 300, 1218, 307]), ("HP", "1", [1200, 300, 1210, 307], [1203, 309, 1207, 316]), ("HP", "-1", [1200, 300, 1210, 307], [1211, 300, 1219, 307])):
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
                self.assertNotIn(PROVEN, said)
                self.assertNotIn(ENGINEER, said)

    def test_a_sheet_that_is_no_plan(self):
        for title, kind in (("HVAC RISER DIAGRAM", "a riser diagram"), ("MECHANICAL DETAILS", "a sheet of details"), ("HVAC GENERAL NOTES", "a sheet of notes"), ("2ND FLOOR DEMOLITION PLAN", "a demolition plan"),
                            ("VRF PIPING DIAGRAM", "a diagram"), ("TITLE SHEET", "the cover sheet")):
            for qty in ({"HP-1": 6, "HP-2": 1}, {}):
                s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty)
                more_sheet(s, "pg9", "M-109.00", title, TWO)
                tk = s.takeoff()
                said = named(tk, "HP-1")
                self.assertIn(f"heet M-109.00 prints 2 more HP-1 tags, not counted ({kind})", said, title)
                self.assertNotIn(PROVEN, said)
                self.assertNotIn(ENGINEER, said)
                self.assertEqual(counted(tk, "HP-1"), 3)
                self.assertEqual(s.model()["units"], [], "and nothing is asked about it")

    def test_the_sentence_leaves_the_choice_to_the_person(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 6, "HP-2": 1})
        more_sheet(s, "pg9", "M-501.00", "HVAC RISER DIAGRAM", TWO)
        more_sheet(s, "pg8", "M-502.00", "HVAC RISER DIAGRAM NO.2", TWO)
        more_sheet(s, "pg7", "M-503.00", "MECHANICAL DETAILS", TWO[:1])
        tk = s.takeoff()
        self.assertEqual(flags(tk, "HP-1"), ["HP-1: the plans show 3, and the schedule says 6. 5 more HP-1 tags are printed and not counted: 2 on M-501.00 and 2 on M-502.00 (each a riser diagram) and "
                                             "1 on M-503.00 (a sheet of details)"])
        self.assertEqual({v[2] for v in floor_lines(tk, "HP-1").values()}, {"counted from the tags on this plan"})
        self.assertEqual(flags(tk, "HP-2"), [])
        (one,) = CC.settled(s.recs, s.model(), {}, "how many HP-1")
        self.assertEqual(one["payload"]["says"][0], flags(tk, "HP-1")[0] + ".")

    def test_a_sheet_that_is_only_a_list_is_none(self):
        for title in LISTS:
            s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 6, "HP-2": 1})
            more_sheet(s, "pg9", "M-109.00", title, TWO)
            tk = s.takeoff()
            self.assertEqual(flags(tk, "HP-1"), [f"HP-1: the plans show 3, but the schedule says 6. {ENGINEER}"], title)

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
        for i in range(rnd.randint(0, 3)):
            title = rnd.choice([*IS_NO_FLOOR, *WITH_WORK, *TAKEN_OUT, *LISTS, *(t for t in NO_PLAN if t not in LISTS)])
            what = [t for t in grid(rnd, rnd.randint(1, 5), tags) if t[1] < 1000]
            more_sheet(s, f"pg{40 + i}", f"M-14{i}.00", title, what)
            if not TW.lists_only(title):
                printed.update(t for t, _x, _y in what)
                if rnd.random() < 0.4:
                    t = rnd.choice(SPELLED)
                    s.text(40 + i, t, flat(t, 1130, 300))
                    printed["HP-1"] += 1
        return s, printed

    def part(self, k):
        self.kinds, unlike, same = Counter(), 0, 0
        for n in range(SETS):
            rnd = random.Random(f"{k}/{n}")
            s, printed = self.one(rnd)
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
                    if printed[t] > here:
                        self.assertNotIn(PROVEN, said, at)
                        self.assertNotIn(ENGINEER, said, at)
                else:
                    same += 1
                    open_ = sum(bool(x.get("open")) for x in s.left if x["mark"] == t)
                    self.assertEqual(how_many(said, t), open_, at)
                    self.assertEqual(here + sum(not x.get("never") for x in s.left if x["mark"] == t), printed[t], at)
        self.assertGreater(min(unlike, same), SETS // 3)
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
