"""NO PRINTED TAG IS LEFT OUT WITHOUT A WORD (lib.plan_printed_count, lib.plan_text_marks.aside, lib.plan_tag_words; 2026-12-30).
Made-up drawings only.

  a sheet of the trade that is no whole floor's plan by its title, or has none, is named with the tags it prints, and proves nothing
  ordinary print beside a tag ("CONNECT TO EXISTING DUCT") makes it no less a unit: named, never silent
  another trade's own item with the same letters is no unit of this one
  a floor whose own tag was left out says so on its own line, in the assistant's words as in the take-off's, and no other floor does
  a question brings all the located symbols and all the schedules in one trip each
Every printed tag of the trade is counted, or named, or known to be none for one of the reasons of plan_printed_count.KNOWN, which is silent
only beside the schedule's own number (test_every_skipped_tag_is_in_one_list.py).
Run alone: python -m pytest tests/test_no_printed_tag_is_left_out_without_a_word.py
"""
from __future__ import annotations

import random
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a_printed_tag_is_counted_only_where_it_is_one_more import HPS, TWO, Job, building, flags, more_sheet, on_sheet, what_is_said  # noqa: E402
from test_every_printed_tag_is_counted_once import FAM, FLOORS, S, Set, THREE, X, box, counted, grid, nq, say  # noqa: E402

from lib import plan_chat_counts as CC  # noqa: E402
from lib import plan_printed_count as PC  # noqa: E402

#: what a count never says: each is false where the app has missed a tag
PROVEN = re.compile(r"the plans show \d|which one is right|printed at each place")
IS_NO_FLOOR = ("1ST FLOOR HVAC PLAN - PART B", "1ST FLOOR HVAC PLAN - AREA B", "1ST FLOOR PARTIAL HVAC PLAN", "1ST FLOOR HVAC PLAN - EAST WING", "MECHANICAL ROOM PLAN",
               "ENLARGED MECHANICAL PLANS", "MECHANICAL SECTIONS", "BOILER ROOM", "MECHANICAL DETAILS AND ENLARGED PLANS", "RISER DIAGRAM AND PUMP ROOM",
               "DEMOLITION AND NEW WORK", "")
NO_PLAN = ("MECHANICAL SCHEDULES", "HVAC RISER DIAGRAM", "MECHANICAL DETAILS", "MECHANICAL LEGEND AND NOTES", "HVAC GENERAL NOTES", "LIST OF DRAWINGS",
           "MECHANICAL SCHEDULES AND DETAILS", "HVAC RISER DIAGRAM NO.2", "VRF PIPING DIAGRAM", "TITLE SHEET")
#: print that is about something else than the unit whose tag it stands beside
ORDINARY = ("CONNECT TO EXISTING DUCT", "CONNECT TO (E) GAS", "REPLACE EXISTING UNIT", "ON EXISTING ROOF CURB", "POWER BY OTHERS", "PANEL TO BE REMOVED", "FUTURE TENANT",
            "RELOCATE SPRINKLER HEAD", "EXISTING BEAM", "NEW UNIT IN EXISTING CLOSET", "CONTROL WIRING BY OTHERS", "EXISTING DUCT TO REMAIN", "TYP.")
OF_THE_UNIT = ("EXISTING", "EXIST.", "(E)", "EXISTING TO REMAIN", "(EXISTING TO REMAIN)", "TO BE REMOVED", "REMOVED", "BY OTHERS", "EXISTING HP-1", "HP-1 TO BE REMOVED")


def under(words, x=1200, y=300):
    return (words, [x, y + 9, x + 4.2 * len(words), y + 16])


def named(tk, tag):
    """everything the take-off says of a mark"""
    return " | ".join([ln.check for ln in tk.lines if ln.tag == tag] + [ln.reason for ln in tk.refused if ln.tag == tag])


def floor_lines(tk, tag):
    return {ln.level: (ln.qty, bool(ln.minimum), ln.check) for ln in tk.lines if ln.tag == tag and ln.scope == X.FLOOR}


class ASheetThatIsNoWholeFloorsPlan(unittest.TestCase):
    def one(self, title, qty=None, number="M-109.00", things=TWO, first=None):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty=qty, titles={1: first} if first else None)
        more_sheet(s, "pg9", number, title, things)
        return s, s.takeoff()

    def test_its_tags_are_named_and_the_count_is_at_least(self):
        for title in IS_NO_FLOOR:
            for qty in ({}, {"HP-1": 5, "HP-2": 1}):
                s, tk = self.one(title, qty)
                said = named(tk, "HP-1")
                self.assertIn("heet M-109.00 prints 2 more HP-1 tags, not counted", said, title)
                self.assertNotRegex(said, PROVEN, title)
                self.assertNotIn("the engineer", "".join(said), "no contradiction with the schedule is claimed: " + title)
                got = building(tk, "HP-1")
                self.assertTrue(got is None or got[:2] == (3, True), (title, got))
                self.assertEqual(counted(tk, "HP-1"), 3, "they are not counted into the number")
                self.assertNotIn("M-109", "".join(named(tk, "HP-2")), "it prints none of these")
                if not qty:
                    self.assertIn("M-109.00 prints 2 more HP-1", str(CC.at_least(s.recs, "HP-1")), title)

    def test_a_sheet_with_no_title_says_so(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"))
        more_sheet(s, "pg9", "M-109.00", "", TWO)
        s.pages[-1].update(sheet_title=None, title_read={"sources": {"a": "3RD FLOOR AND ROOF", "b": "3RD AND ROOF PLAN"}})
        self.assertIn("the app could not read the title of this sheet", named(s.takeoff(), "HP-1"))
        s.pages[-1]["title_read"] = {"sources": {"a": "MECHANICAL SCHEDULE", "b": "MECHANICAL SCHEDULES"}}
        self.assertNotIn("M-109", "".join(named(s.takeoff(), "HP-1")), "both readings say that it is no plan")

    def test_part_a_and_part_b(self):
        _s, tk = self.one("1ST FLOOR HVAC PLAN - PART B", first="1ST FLOOR HVAC PLAN - PART A")
        self.assertEqual(building(tk, "HP-1")[:2], (3, True))
        self.assertIn("sheet M-109.00 prints 2 more HP-1 tags, not counted", building(tk, "HP-1")[2])

    def test_what_is_proven_to_be_no_plan_stays_out(self):
        for title in NO_PLAN:
            _s, tk = self.one(title, {"HP-1": 3, "HP-2": 1})
            self.assertNotIn("M-109", "".join(named(tk, "HP-1")), title)
            self.assertEqual(building(tk, "HP-1")[:2], (3, False), title)

    def test_it_says_so_where_the_schedule_agrees_in_one_short_line(self):
        _s, tk = self.one("1ST FLOOR HVAC PLAN - PART B", {"HP-1": 3, "HP-2": 1})
        n, least, said = building(tk, "HP-1")
        self.assertEqual((n, least, "schedule QTY 3 agrees" in said), (3, False, True))
        self.assertEqual(flags(tk, "HP-1"), ["HP-1: sheet M-109.00 prints 2 more HP-1 tags, not counted (1ST FLOOR HVAC PLAN - PART B is not the title of a whole floor's plan)"])
        self.assertEqual(flags(tk, "HP-2"), [])

    def test_a_person_who_settles_the_plans_shown_does_not_settle_it(self):
        s, _tk = self.one("1ST FLOOR HVAC PLAN - PART B", {"HP-1": 2, "HP-2": 1})
        m, a = s.model(), {}
        (u,) = m["units"]
        while nq.state(u, a)[0] != "yes":
            a = say(u, a, "yes")
        self.assertIn("a person counted 3", named(s.takeoff(a, m), "HP-1"))
        self.assertIn("Sheet M-109.00 prints 2 more HP-1 tags, not counted", named(s.takeoff(a, m), "HP-1"))

    def test_a_mark_that_is_counted_nowhere_is_named_too(self):
        _s, tk = self.one("1ST FLOOR HVAC PLAN - PART B", {"HP-1": 3, "HP-2": 1}, things=[("HP-7", 100, 600)])
        self.assertIn("sheet M-109.00 prints 1 HP-7 tag, not counted", named(tk, "HP-7"))
        self.assertIn("No schedule lists it", named(tk, "HP-7"))

    def test_the_page_a_person_reads_gives_the_reason_and_the_floor(self):
        from lib import plan_takeoff_plain as PL
        why = "sheet M-109.00 prints 2 more HP-1 tags, not counted (2ND FLOOR HVAC PLAN - PART B is not the title of a whole floor's plan)"
        s = Set({1: THREE, 2: THREE}, {1: {0, 1, 2, 3}, 2: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"))
        more_sheet(s, "pg9", "M-109.00", "2ND FLOOR HVAC PLAN - PART B", TWO)
        row = next(r for r in PL.plain(s.takeoff()).rows if r.what.startswith("HP-1"))
        self.assertEqual((row.qty, row.minimum_why, row.least_floors), (6, "At least this many - " + why, ("2",)))
        self.assertEqual(PL.floor_cells(row, ["1", "2"]), [3, "at least 3", "at least 6"])
        _s, tk = self.one("1ST FLOOR HVAC PLAN - PART B", {"HP-1": 3, "HP-2": 1}, things=[*TWO, ("HP-7", 700, 600)])
        p = PL.plain(tk)
        self.assertIn("HP-1: sheet M-109.00 prints 2 more", str(p.to_check), "its others are in the numbers")
        (one,) = [x for x in p.not_checked if "HP-7" in x.what]
        self.assertEqual(one.what, "HP-7: sheet M-109.00 prints 1 HP-7 tag, not counted (1ST FLOOR HVAC PLAN - PART B is not the title of a whole floor's plan). No schedule lists it")

    def test_no_sheet_is_dropped_from_a_long_list(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"))
        for i in range(20, 28):
            more_sheet(s, f"pg{i}", f"M-1{i}.00", f"1ST FLOOR HVAC PLAN - PART {i}", TWO)
        said = building(s.takeoff(), "HP-1")[2]
        self.assertEqual([i for i in range(20, 28) if f"M-1{i}.00" not in said], [])


class OrdinaryPrintBesideATag(unittest.TestCase):
    def test_a_unit_with_print_about_something_else_is_never_silent(self):
        for words in ORDINARY:
            for qty in ({}, {"HP-1": 5, "HP-2": 2}):
                tk = on_sheet(under(words), qty=qty).takeoff()
                self.assertIn("heet M-101.00 prints 1 more HP-1 tag, not counted (print beside it says: " + words.rstrip(".")[:20], named(tk, "HP-1"), words)
                self.assertNotRegex(named(tk, "HP-1"), PROVEN, words)

    def test_what_is_said_of_the_unit_itself_is_silent(self):
        for words in OF_THE_UNIT:
            s = on_sheet(under(words), qty={"HP-1": 4, "HP-2": 2})
            tk = s.takeoff()
            self.assertEqual(building(tk, "HP-1")[:2], (4, False), words)
            self.assertEqual(flags(tk, "HP-1"), [], words)
            self.assertTrue([x for x in s.left if x["mark"] == "HP-1" and not x.get("open")], words)

    def test_two_units_whose_tags_stand_under_each_other(self):
        for step in (12, 20, 30):
            tk = on_sheet(("HP-2", box(1200, 300 + step)), qty={"HP-1": 5, "HP-2": 3}).takeoff()
            for t in HPS:
                self.assertIn(f"1 more {t} tag, not counted (it stands straight over or under another tag)", named(tk, t), step)

    def test_a_unit_just_under_a_legends_rows(self):
        rows = [("LEGEND", [1200, 280, 1240, 288])]
        for i, t in enumerate(("HP-1", "HP-2", "HP-1")):
            rows += [(t, [1208, 296 + 15 * i, 1232, 303 + 15 * i]), ("HEAT PUMP UNIT", [1250, 296 + 15 * i, 1320, 303 + 15 * i])]
        s = on_sheet(*rows, ("14X8 SUPPLY DUCT", [1250, 351, 1330, 358]), near=(1198, 351))
        tk = s.takeoff()
        self.assertIn("1 more HP-1 tag, not counted", building(tk, "HP-1")[2])
        self.assertNotIn("HP-2 tag", "".join(named(tk, "HP-2")), "a row of the legend is none")

    def test_a_tag_in_the_notes_is_no_label_and_one_in_a_leaders_text_may_be(self):
        lines = ("PROVIDE HP-1 ON THE ROOF", "ON A CURB WITH SPRING", "ISOLATORS AND A DRAIN", "TO THE NEAREST LEADER")
        block = lambda ls: [(t, [1100, 500 + 9 * i, 1100 + 4.2 * len(t), 507 + 9 * i]) for i, t in enumerate(ls)]  # noqa: E731
        # (a note is a line of the notes column itself since 2026-12-30: a head over it, or items numbered one after the other; one number alone is no proof)
        for ls, silent in ((lines, False), (("1. " + lines[0], *lines[1:]), False), (("GENERAL NOTES", *lines), True), (("NOTE:", *lines), True),
                           (("2. RUN THE PIPE TO", *lines, "3. SEAL ALL OPENINGS"), True), (("1. " + lines[0], *lines[1:], "2. SEAL ALL OPENINGS"), True)):
            s = on_sheet(*block(ls), qty={"HP-1": 5, "HP-2": 2})                  # (the fifth is a unit that stands alone, and is counted)
            self.assertEqual("not counted" not in named(s.takeoff(), "HP-1"), silent, ls)
        s = on_sheet(*block((*lines, "SEAL ALL OPENINGS")), ("3.", [1085, 500, 1093, 507]), ("4.", [1085, 536, 1093, 543]), qty={"HP-1": 5, "HP-2": 2})
        self.assertNotIn("not counted", "".join(named(s.takeoff(), "HP-1")), "its number stands in a column of its own")

    def test_the_closed_list_of_words(self):
        from lib.plan_tag_words import not_a_new_one
        for words in OF_THE_UNIT:
            self.assertTrue(not_a_new_one(words, "HP-1"), words)
        for words in (*ORDINARY, "EXISTING HP-2", "EXISTING UNIT ABOVE", "REMOVED PANEL", ""):
            self.assertFalse(not_a_new_one(words, "HP-1"), words)


class AnotherTradesItemWithTheSameLetters(unittest.TestCase):
    GRILLES = "GRILLE, REGISTER AND DIFFUSER SCHEDULE"

    def count(self, title, number, theirs=None, family=None, mark="RD-1"):
        s = Set({1: [(mark, 100, 100), (mark, 400, 100)]}, {1: {0, 1}}, tags=(mark,), qty={mark: 2})
        fam = family or self.GRILLES
        s.rows = [{**r, "payload": {**r["payload"], "family": fam}} for r in s.rows]
        s.census[0]["family"] = fam
        more_sheet(s, "pg9", number, title, [(mark, 100, 600)])
        s.pages.append({**s.pages[0], "_id": "pg95", "page_number": 95, "sheet_number": number[0] + "-600.00", "sheet_title": "SCHEDULES"})
        sch = [{"page_id": "pg95", "sheet_number": number[0] + "-600.00", "payload": {"name": theirs[0], "columns": ["TAG", "QTY", "REMARKS"], "rows": theirs[1]}}] if theirs else []
        rows, cs, _left = PC.complete(s.rows, s.census, s.texts, s.pages, schedules=sch)
        return (cs[0].get("short") or {}).get(mark)

    def test_a_plumbers_sheet_shows_no_grilles(self):
        self.assertIsNone(self.count("ROOF PLUMBING PLAN", "P-109.00"))

    def test_that_trades_own_schedule_has_the_mark_for_another_thing(self):
        exhaust = dict(family="EXHAUST FAN SCHEDULE", mark="EF-1")
        self.assertIsNotNone(self.count("ROOF ELECTRICAL PLAN", "E-109.00", **exhaust), "not proven either way: it stays")
        self.assertIsNone(self.count("ROOF ELECTRICAL PLAN", "E-109.00", ("LIGHTING FIXTURE SCHEDULE", [["EF-1", "1", "EXIT SIGN"]]), **exhaust))
        self.assertIsNone(self.count("ROOF PLUMBING PLAN", "P-109.00", ("FIXTURE SCHEDULE", [["EF-1", "1", "FLOOR DRAIN"]]), **exhaust))

    def test_a_schedule_that_lists_the_same_unit_for_its_wiring_is_no_proof(self):
        pumps = dict(family="HEAT PUMP SCHEDULE", mark="HP-1")
        for theirs in (("EQUIPMENT CONNECTION SCHEDULE", [["HP-1", "1", "HEAT PUMP"]]), ("CONNECTION SCHEDULE", [["HP-1", "1", "208V 1PH"]]),
                       ("ELECTRICAL EQUIPMENT SCHEDULE", [["HP-1", "1", "DUPLEX RECEPTACLE"]]), ("MISCELLANEOUS SCHEDULE", [["HP-1", "1", "ROOF UNIT", "RECEPTACLE"]]), None):
            self.assertIn("E-109.00 prints 1 more HP-1 tag for the roof", str(self.count("ROOF ELECTRICAL PLAN", "E-109.00", theirs, **pumps)), theirs)


class EachFloorSaysItsOwn(unittest.TestCase):
    def job(self):
        five = THREE + [("HP-1", 1200, 300)]
        job = Job([("M-101.00", FLOORS[1], five, {0, 1, 2, 3}, "f1"), ("M-102.00", FLOORS[2], THREE, {0, 1, 2, 3}, "f1")], {FAM: HPS}, {})
        page = next(str(d["_id"]) for d in job.db["document_page_index"].docs if d["sheet_number"] == "M-101.00")
        words, b = under("CONNECT TO EXISTING DUCT")
        some = next(d for d in job.db["plan_records"].docs if d["record_type"] == "text")
        job.db["plan_records"].docs.append({**some, "_id": "t9", "page_id": page, "quote": words, "bbox": b})
        return job

    def test_the_take_off(self):
        s = Set({1: THREE + [("HP-1", 1200, 300)], 2: THREE}, {1: {0, 1, 2, 3}, 2: {0, 1, 2, 3}}, tags=HPS, extra=[(1, *under("CONNECT TO EXISTING DUCT"))])
        got = floor_lines(s.takeoff(), "HP-1")
        self.assertEqual({k: v[:2] for k, v in got.items()}, {FLOORS[1]: (3, True), FLOORS[2]: (3, False)})
        self.assertIn("1 more HP-1 tag, not counted (print beside it says: CONNECT TO EXISTING DUCT)", got[FLOORS[1]][2])

    def test_the_assistant_says_the_same_floor_by_floor(self):
        job = self.job()
        full, asked = job.evidence(["HP-1"])
        self.assertEqual(what_is_said(asked["HP-1"], "HP-1"), what_is_said(full, "HP-1"))
        lines = [x for x in S.render_glyph_evidence(asked["HP-1"]).splitlines() if x.startswith("- ")]
        self.assertIn("HP-1 at least 3", next(x for x in lines if "1ST FLOOR" in x))
        # (no number of the schedule says that none was missed on the second floor either: 2026-12-30)
        self.assertIn("HP-1 at least 3,", next(x for x in lines if "2ND FLOOR" in x))
        self.assertIn("HP-1 at least 6", next(x for x in lines if "Whole building" in x))
        (rec,) = CC.at_least(asked["HP-1"], "HP-1")
        self.assertIn("Floor 1 at least 3; Floor 2 at least 3.", rec["payload"]["instead"])

    def test_a_sheet_of_no_known_floor_is_missing_on_any(self):
        s = Set({1: THREE, 2: THREE}, {1: {0, 1, 2, 3}, 2: {0, 1, 2, 3}}, tags=HPS)
        more_sheet(s, "pg9", "M-109.00", "MECHANICAL ROOM PLAN", TWO)
        self.assertEqual({v[1] for v in floor_lines(s.takeoff(), "HP-1").values()}, {True})
        s = Set({1: THREE, 2: THREE}, {1: {0, 1, 2, 3}, 2: {0, 1, 2, 3}}, tags=HPS)
        more_sheet(s, "pg9", "M-109.00", "2ND FLOOR HVAC PLAN - PART B", TWO)
        self.assertEqual({k: v[1] for k, v in floor_lines(s.takeoff(), "HP-1").items()}, {FLOORS[1]: False, FLOORS[2]: True})

    def test_the_schedules_number_and_the_uncounted_tag_are_said_together(self):
        s = on_sheet(under("CONNECT TO EXISTING DUCT"), qty={"HP-1": 4, "HP-2": 2})
        s.takeoff()
        (rec,) = CC.also_printed(s.recs, "how many HP-1 are there")
        self.assertEqual(CC.also_printed(s.recs, "how many HP-1 are there", {"HP-1"}), [], "it has a sentence already")
        self.assertEqual(rec["payload"]["says"], ["HP-1: 4, as the schedule says. Sheet M-101.00 prints 1 more HP-1 tag, not counted (print beside it says: CONNECT TO EXISTING DUCT)."])


class OneTripForAll(unittest.TestCase):
    def reads(self, schedules, tracks=("filed",)):
        fams = {f"{chr(65 + i)}{chr(65 + i)} UNIT SCHEDULE": (f"{chr(65 + i)}{chr(65 + i)}-1",) for i in range(schedules)}
        things = [(t[0], 100 + 160 * (i % 8), 100 + 100 * (i // 8)) for i, t in enumerate(fams.values())]
        job, asked = Job([("M-101.00", FLOORS[1], things, set(range(len(things))), "f1")], fams, {t[0]: 1 for t in fams.values()}), Counter()
        if len(tracks) > 1:
            docs = job.db["plan_records"].docs
            docs += [{**d, "_id": f"x{i}", "payload": {**d["payload"], "track": "post_co"}} for i, d in enumerate([d for d in docs if d["record_type"] == "glyph"])]
        store = type(job.db["plan_records"])
        find, count = store.find, store.count_documents
        from unittest.mock import patch
        with patch.object(store, "find", lambda c, *a, **k: (asked.update(["find"]), find(c, *a, **k))[1]), \
                patch.object(store, "count_documents", lambda c, *a, **k: (asked.update(["count"]), count(c, *a, **k))[1]):
            _full, one = job.evidence(["AA-1"])
        self.assertEqual(what_is_said(one["AA-1"], "AA-1")[0][1], 1)
        return asked

    def test_more_schedules_and_more_drawing_sets_are_no_more_trips(self):
        self.assertEqual(self.reads(2), self.reads(14))
        self.assertLessEqual(self.reads(14, ("filed", "post_co"))["count"], self.reads(2)["count"])

    def test_a_symbol_the_fetch_did_not_bring_binds_no_count(self):
        job = Job([("M-101.00", FLOORS[1], THREE, {0, 1, 2, 3}, "f1")], {FAM: HPS}, {"HP-1": 3, "HP-2": 1})
        from unittest.mock import patch
        store = type(job.db["plan_records"])
        count = store.count_documents

        async def one_more(c, *a, **k):
            return await count(c, *a, **k) + 1
        self.assertEqual(what_is_said(job.evidence([])[0], "HP-1")[0][1], 3)
        with patch.object(store, "count_documents", one_more):
            full, _asked = job.evidence([])
        self.assertNotIn(3, [x[1] for x in what_is_said(full, "HP-1")])


class EveryPrintedTagHasAWord(unittest.TestCase):
    """counted, or named with its sheet, or known to be none for one listed reason, or on a sheet whose title proves that it is no plan"""

    def check(self, s, tk, true, n):
        rows = [r for r in s.recs if r.get("record_type") == "glyph"]
        title = {p["_id"]: p.get("sheet_title") or "" for p in s.pages}
        sheet = {p["_id"]: p["sheet_number"] for p in s.pages}
        open_ = Counter()
        for t in s.texts:
            for m in re.finditer(r"HP-\d+", t["quote"]):
                at, mark = t["bbox"], m.group(0)
                here = lambda b: abs(b[0] - at[0]) < 1.5 and abs(b[1] - at[1]) < 1.5  # noqa: B023,E731
                if any(r["page_id"] == t["page_id"] and r["label"] == mark and here(r["bbox"]) for r in rows) or title[t["page_id"]] in NO_PLAN:
                    continue
                left = [x for x in s.left if x["page_id"] == t["page_id"] and x["mark"] == mark and here(x["box"])]
                self.assertTrue(left, (n, "without a word", t["quote"], title[t["page_id"]]))
                for x in left[:1]:
                    if x.get("open"):
                        open_[(mark, sheet[t["page_id"]])] += 1
                    else:
                        self.assertTrue(x["why"].startswith(PC.NEVER if x.get("never") else PC.KNOWN), (n, x["why"]))
                        self.assertIn((t["page_id"], round(at[0]), round(at[1])), self.none, (n, "a unit, and it is silent", x))
        for (mark, number), k in open_.items():
            said = named(tk, mark)
            most = max((int(x or y) for x, y in re.findall(rf"heet {re.escape(number)} prints (\d+) (?:more )?{mark} tags?\b|\b(\d+) on {re.escape(number)}", said)), default=0)
            known = sum(x["mark"] == mark and sheet[x["page_id"]] == number and not x.get("open") and not x.get("never") for x in s.left)
            self.assertIn(most, (k, k + known), (n, mark, number, k, said))        # (those with a proven reason stand in the same line since the one list)
            self.assertNotRegex(said, PROVEN, n)
            got = building(tk, mark)
            self.assertTrue(got is None or got[1] or "agrees" in got[2], (n, mark, got))
        for t, k in true.items():
            self.assertLessEqual(counted(tk, t), k, (n, t))

    def test_any_set(self):
        rnd, seen = random.Random(3030), Counter()
        for n in range(200):
            tags = ["HP-1", "HP-2", "HP-3"]
            floors = {f: [t for t in grid(rnd, rnd.randint(5, 14), tags) if t[1] < 1000] or THREE for f in range(1, rnd.randint(2, 4))}
            extra, self.none = [], set()
            true = Counter(t for ts in floors.values() for t, _x, _y in ts)
            for f in floors:
                kind = rnd.choice(("ordinary", "of the unit", "stacked", "line", "nothing"))
                seen[kind] += 1
                if kind in ("ordinary", "of the unit"):
                    words = rnd.choice(ORDINARY if kind == "ordinary" else [w for w in OF_THE_UNIT if "HP" not in w])
                    extra += [(f, "HP-1", box(1200, 300)), (f, *under(words))]
                    if kind == "ordinary":
                        true["HP-1"] += 1
                    else:
                        self.none.add((f"pg{f}", 1200, 300))
                elif kind == "stacked":
                    extra += [(f, "HP-1", box(1200, 300)), (f, "HP-2", box(1200, 300 + rnd.randint(9, 34)))]
                    true.update(("HP-1", "HP-2"))
                elif kind == "line":
                    extra.append((f, rnd.choice(("HP-1 (NEW)", "PROVIDE HP-1 HERE", "HP-1 HP-2")), [1190, 300, 1290, 307]))
                    true.update(("HP-1", "HP-2"))
            all_ = {f: set(range(len(ts))) for f, ts in floors.items()}
            s = Set(floors, all_ if rnd.random() < 0.6 else {f: {i for i in v if rnd.random() < 0.8} or {0} for f, v in all_.items()}, tags=tags, extra=extra,
                    qty={t: rnd.choice((true[t], true[t] + 1, "")) for t in tags})
            for i in range(rnd.randint(0, 3)):
                no = rnd.random() < 0.4
                what = [t for t in grid(rnd, rnd.randint(1, 4), [*tags, "HP-9"]) if t[1] < 1000]
                more_sheet(s, f"pg{40 + i}", f"M-14{i}.00", rnd.choice(NO_PLAN if no else IS_NO_FLOOR), what)
                seen["no plan" if no else "no whole floor"] += 1
                if not no:
                    true.update(t for t, _x, _y in what)
            self.check(s, s.takeoff(), true, n)
        self.assertEqual(len(seen), 7)


if __name__ == "__main__":
    unittest.main()
