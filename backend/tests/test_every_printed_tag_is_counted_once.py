"""EVERY TAG THE PLANS PRINT IS COUNTED ONCE, AND A PERSON SHOWS THE APP A MISS ONCE (lib.plan_printed_count, lib.plan_count_questions;
2026-12-30). Made-up drawings only: heat pumps HP-1, HP-2, HP-3 on a few floors, as a reading stores them.

  a printed tag the reading left out is put in when the counts are read, and one it has is not counted twice
  a schedule's lost row is a row again, a mark no schedule lists has its own line
  a kind of thing is one question: one plan, then the other plans together, every size ringed with its name
  a tap is what stands there; the reason for the miss is used on every other plan; old answers are read the same way
  random layouts: the count of each size is the printed tags, no thing is counted twice, no tap reaches another size
Run alone: python -m pytest tests/test_every_printed_tag_is_counted_once.py
"""
from __future__ import annotations

import math
import os
import random
import sys
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_count_questions as nq  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402

try:                                                     # (missing on the code before this change: there the reading's own rows are counted)
    from lib import plan_printed_count as PC
except ImportError:                                      # pragma: no cover - the control
    PC = None

PID, FAM, HASH, FILE = "p1", "HEAT PUMP SCHEDULE", "a" * 32, "f1"
NOW = datetime(2026, 12, 30, tzinfo=timezone.utc)
FLOORS = {n: f"{n}{ {1: 'ST', 2: 'ND', 3: 'RD'}.get(n, 'TH') } FLOOR HVAC PLAN" for n in range(1, 8)}
W, H = 24.0, 7.0


def box(x, y):
    return [x, y, x + W, y + H]


def mid(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


class Set:
    """a stored drawing set: `floors` {floor: [(tag, x, y)]} printed; `read` {floor: numbers of those the reading has}"""

    def __init__(self, floors, read, tags=("HP-1", "HP-2", "HP-3"), qty=None, notes=(), extra=(), titles=None):
        self.floors, self.tags, self.texts, rows = floors, list(tags), [], []
        title = {**FLOORS, **(titles or {})}
        n = 0
        for f, things in floors.items():
            page = {"project_id": PID, "company_id": "c1", "file_id": FILE, "file_hash": HASH, "file_name": "MECH.pdf", "page_id": f"pg{f}", "page_number": f,
                    "sheet_number": f"M-10{f}.00", "sheet_title": title[f], "discipline": "mechanical"}
            has = [i for i in range(len(things)) if i in read[f]]
            count = Counter(FAM for i in has if things[i][0] in tags)[FAM]
            for i, (tag, x, y) in enumerate(things):
                self.text(f, tag, box(x, y))
                if i in has:
                    n += 1
                    rows.append({**page, "record_type": "glyph", "label": tag, "bbox": box(x, y), "ordinal": n, "tier": S._GLYPH_TIER, "unit": None, "glyph_status": "resolved",
                                 "payload": {"family": FAM, "mech_count": count, "arch": {"sheet_number": f"A-10{f}.00"}, "placement": "refused",
                                             "label_at": list(mid(box(x, y))), "pass_key": f"{f}", "generic_numbering": True}})
            self.text(f, title[f], [400, 900, 640, 914])
            self.text(f, f"M-10{f}.00", [1500, 1000, 1580, 1030])
        for f, line, x, y in notes:
            self.text(f, line, [x, y, x + 4.2 * len(line), y + H])
        for f, line, b in extra:
            self.text(f, line, b)
        self.rows, pages = rows, sorted({r["page_id"] for r in rows})
        q = {t: str((qty or {}).get(t, "")) for t in tags}
        self.census = [{**S.glyph_census("family", PID, pages, len(rows), family=FAM, tags=list(tags), qty=q)}, {**S.glyph_census("refusals", PID, pages, 0)}]
        self.pages = [{"_id": f"pg{f}", "file_id": FILE, "file_hash": HASH, "file_name": "MECH.pdf", "page_number": f, "sheet_number": f"M-10{f}.00", "sheet_title": title[f]} for f in floors]

    def text(self, f, quote, b):
        self.texts.append({"record_type": "text", "page_id": f"pg{f}", "quote": quote, "bbox": [float(v) for v in b], "read_by": None})

    def records(self):
        if PC is None:                                   # pragma: no cover - the control
            self.left = []
            return self.rows + self.census
        rows, cs, left = PC.complete(self.rows, self.census, self.texts, self.pages)
        if left:
            cs[0]["left"] = left
        self.left = left
        return rows + cs

    def model(self):
        self.recs = self.records()
        if PC is None:                                   # pragma: no cover - the control
            return nq.questions(nq.equipment_items(self.recs, {}), PID)
        return nq.questions(nq.equipment_items(self.recs, {}), PID, nq.equipment_kin(self.recs))

    def takeoff(self, answers=None, m=None):
        m = m or self.model()
        return nq.apply(X.build(self.recs, [], {}), m, answers or {})


def counted(tk, tag):
    """the building's number of a mark: its own line, or its floors"""
    mine = [ln for ln in tk.lines if ln.tag == tag]
    whole = [ln.qty for ln in mine if ln.scope == X.BUILDING]
    return whole[0] if whole else sum(ln.qty for ln in mine if ln.scope == X.FLOOR)


def say(u, answers, answer, points=(), **kw):
    a = nq.make_answer(PID, "c1", u, answers, answer, points=points, user_id="u1", name=kw.pop("name", "Dana"), role="admin", now=NOW, **kw)
    return {**answers, u["id"]: {**a, "rev": nq.rev_of(u, answers) + 1}}


def grid(rnd, n, tags):
    """n tags far enough apart that each stands alone"""
    spots = [(120 + 160 * i, 80 + 110 * j) for i in range(8) for j in range(7)]
    return [(rnd.choice(tags), x + rnd.randint(-15, 15), y + rnd.randint(-15, 15)) for x, y in rnd.sample(spots, n)]


THREE = [("HP-1", 100, 100), ("HP-1", 400, 100), ("HP-2", 100, 400), ("HP-1", 400, 400)]


class APrintedTagIsCounted(unittest.TestCase):
    def test_a_tag_the_reading_left_out_is_counted_once_and_the_schedule_agrees(self):
        s = Set({1: THREE, 2: THREE}, {1: {0, 2, 3}, 2: {0, 1, 2}}, qty={"HP-1": 6, "HP-2": 2})
        tk = s.takeoff()
        self.assertEqual((counted(tk, "HP-1"), counted(tk, "HP-2")), (6, 2))
        self.assertEqual(s.model()["units"], [])
        self.assertEqual(len([r for r in s.recs if r.get("record_type") == "glyph"]), 8)

    def test_print_settles_each_floor_and_the_schedules_other_number_is_said_once(self):
        s = Set({1: THREE, 2: THREE}, {1: {0, 2, 3}, 2: {0, 1, 2}}, qty={"HP-1": 5, "HP-2": 2})
        tk = s.takeoff()
        self.assertEqual(s.model()["units"], [])
        self.assertEqual([(ln.level, ln.qty, ln.check) for ln in tk.lines if ln.tag == "HP-1"], [(FLOORS[1], 3.0, nq.PRINTED), (FLOORS[2], 3.0, nq.PRINTED)])
        self.assertEqual([(ln.counted, ln.reason) for ln in tk.refused if ln.tag == "HP-1"],
                         [(True, "HP-1: 6 counted, each with its tag printed; the schedule says 5. Check with the engineer")])

    def test_a_plan_for_several_floors_counts_on_each(self):
        s = Set({1: THREE, 5: THREE}, {1: {0, 1, 2, 3}, 5: {0, 2, 3}}, qty={"HP-1": 12, "HP-2": 4}, titles={5: "5TH, 6TH, 7TH FLOOR HVAC PLAN"})
        for r in s.rows:
            if r["page_number"] == 5:
                r["payload"]["typical_levels"] = ["5", "6", "7"]
        tk = s.takeoff()
        self.assertEqual((counted(tk, "HP-1"), counted(tk, "HP-2")), (12, 4))

    def test_what_is_no_place_of_its_own_is_not_counted_and_is_named(self):
        for more, why in (((1, "HP-1 HP-1 HP-1", 600, 600), None), ((1, "PROVIDE HP-1 AT EACH ROOM", 600, 600), "it is part of a longer note")):
            s = Set({1: THREE}, {1: {0, 1, 2, 3}}, qty={"HP-1": 3, "HP-2": 1}, notes=[more])
            self.assertEqual(counted(s.takeoff(), "HP-1"), 3)
            if why:
                self.assertEqual([x["why"] for x in s.left], [why])
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, qty={}, extra=[(1, "HP-1", box(1560, 300))])
        self.assertEqual(counted(s.takeoff(), "HP-1"), 3, "the title block")
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, qty={}, extra=[(1, "HP-1", box(700, 600)), (1, "HP-2", box(700, 609)), (1, "HP-3", box(700, 618))])
        self.assertEqual(counted(s.takeoff(), "HP-1"), 3, "a list")

    def test_print_the_picture_mostly_does_not_show_is_not_believed(self):
        s = Set({1: THREE + [("HP-1", 700, 100), ("HP-1", 700, 400), ("HP-1", 900, 400)]}, {1: {0}})
        s.records()
        self.assertEqual({x["why"] for x in s.left}, {"the picture shows few of the tags the file prints"})

    def test_a_place_the_picture_reads_as_another_tag_is_not_changed(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}})
        s.rows[1]["label"] = "HP-2"
        rows = [r for r in s.records() if r.get("record_type") == "glyph"]
        self.assertEqual(Counter(r["label"] for r in rows), {"HP-1": 2, "HP-2": 2})
        self.assertIn("the picture reads HP-2 there", s.left[0]["why"])

    def test_a_reading_that_looked_at_the_file_itself_is_not_overruled(self):
        s = Set({1: THREE}, {1: {0, 1, 2, 3}}, qty={"HP-1": 9})
        self.assertTrue(all(r["payload"].get("tag_printed") for r in s.records() if r.get("label") == "HP-1"))
        for r in s.rows:
            r["payload"]["text_checked"] = True
        self.assertFalse(any(r["payload"].get("tag_printed") for r in s.records() if r.get("label") == "HP-1"))

    def test_a_mark_no_schedule_lists_has_its_own_line_that_says_so(self):
        s = Set({1: THREE + [("HP-7", 700, 100)]}, {1: {0, 1, 2, 3}}, qty={"HP-1": 3, "HP-2": 1})
        tk = s.takeoff()
        (ln,) = [ln for ln in tk.lines if ln.tag == "HP-7" and ln.scope == X.BUILDING]
        self.assertEqual((ln.qty, ln.check.split("; ")[0]), (1, X.NOT_LISTED))
        self.assertEqual([ln.reason for ln in tk.refused if ln.tag == "HP-7"], ["HP-7: 1 counted, but no schedule lists it. Ask the engineer what it is"])
        health = [{"kind": "plan_tag_not_in_schedule", "sheet": "M-101.00", "subject": t, "detail": f"{t} is printed 1 time(s) on M-101.00 but no schedule lists it"} for t in ("HP-7", "HP-1", "ZZ-1")]
        got = PC.health_now(health, {FAM: {"tags": ["HP-1"]}}, s.recs)
        self.assertEqual([(h["subject"], bool(h.get("counted"))) for h in got], [("HP-7", True), ("ZZ-1", False)])

    def test_one_half_of_a_joined_schedule_cell_is_counted_under_its_own_name(self):
        s = Set({1: [("HP-1", 100, 100), ("HP-1", 400, 100), ("HP-1", 700, 100), ("EF-1", 400, 400)]}, {1: {0, 1, 2}}, tags=("HP-1", "EF-1/RG-1"))
        (ln,) = [ln for ln in s.takeoff().lines if ln.tag == "EF-1" and ln.scope == X.BUILDING]
        self.assertEqual((ln.qty, ln.check.split("; ")[0]), (1, "the schedule has it only as EF-1/RG-1"))

    def test_the_drawings_number_before_its_title_and_a_rating_under_a_tag_are_no_doubt(self):
        s = Set({1: THREE}, {1: {0, 2, 3}}, qty={"HP-1": 5}, extra=[(1, "HP-3 50 CFM", [700, 600, 725, 616])])
        next(t for t in s.texts if t["quote"] == FLOORS[1])["quote"] = "1 " + FLOORS[1]
        tk = s.takeoff()
        self.assertEqual((counted(tk, "HP-1"), counted(tk, "HP-3")), (3, 1))
        self.assertEqual([ln.check for ln in tk.lines if ln.tag == "HP-1"], [nq.PRINTED + "; at least this many: the schedule says 5"])


class WhatThePictureReadsOnAPrintedTag(unittest.TestCase):
    """a scrap the picture reader made of a printed tag is not another tag; one the set does have is"""

    def reads(self, read, tag="HP-15", known=("HP-15", "HP-1")):
        from lib import plan_text_marks as TM

        class Page:
            directed_word_boxes = [(tag, 100.0, 100.0, 130.0, 108.0, 0)]
        with patch.object(TM, "_seen", lambda *_a: True):
            return [r[0] for r in TM.with_text([(read, 115.0, 104.0, (99.0, 99.0, 131.0, 109.0))], Page(), 9999.0, known)[1:]]

    def test_a_piece_of_it_or_it_run_together_with_what_is_behind_it(self):
        for read, tag, known in (("HP-4", "WSHP-4", ("WSHP-4",)), ("WSHP-1$", "WSHP-15", ("WSHP-15",)), ("HREF49", "EF-9", ("EF-2",)), ("WSHP-S", "WSHP-9", ("WSHP-9",))):
            self.assertEqual(self.reads(read, tag, known), [tag], read)

    def test_a_tag_there_is_or_one_of_other_letters_is_not_overruled(self):
        self.assertEqual(self.reads("HP-1"), [], "a tag of the schedule")
        self.assertEqual(self.reads("HP-4", "WSHP-4", ("WSHP-4", "HP-4")), [])
        self.assertEqual(self.reads("KX-4"), [])
        self.assertEqual(self.reads("HP-15"), [], "read there already")


class AScheduleRowThatWasLost(unittest.TestCase):
    COLS = [(50, 80), (120, 150), (200, 240)]

    def table(self, tags, stored, **more):
        rows = [[t, str(n + 2), f"{n + 1}00 CFM"] for n, t in enumerate(tags)]
        texts = [{"page_id": "s", "quote": c, "bbox": [x0, 100 + 12 * i, x1, 107 + 12 * i]} for i, r in enumerate(rows) for c, (x0, x1) in zip(r, self.COLS)]
        payload = {"name": FAM, "rows": rows[:stored], "bbox": [40, 90, 260, 100 + 12 * stored - 1]}
        return [{"page_id": "s", "tier": "schedule_cell", "payload": payload, **more}], texts, rows

    def got(self, *a, **kw):
        s, t, _rows = self.table(*a, **kw)
        return PC.whole_schedules(s, t)[0]["payload"]["rows"]

    def test_the_rows_printed_under_the_last_one_are_rows(self):
        tags = ["HP-1", "HP-2", "HP-3", "HP-4"]
        self.assertEqual(self.got(tags, 3), self.table(tags, 3)[2])
        self.assertEqual(self.got(tags, 2), self.table(tags, 2)[2])
        self.assertEqual(self.got(tags, 4), self.table(tags, 4)[2])

    def test_other_print_under_a_table_is_no_row_of_it(self):
        self.assertEqual(len(self.got(["HP-1", "HP-2", "EF-1"], 2)), 2, "other letters")
        self.assertEqual(len(self.got(["HP-1", "HP-2", "HP-1"], 2)), 2, "one it has")
        s, t, _r = self.table(["HP-1", "HP-2", "HP-3"], 2)
        self.assertEqual(len(PC.whole_schedules(s, [x for x in t if x["bbox"][1] < 120 or x["quote"] == "HP-3"])[0]["payload"]["rows"]), 2, "a tag with nothing beside it")
        for x in t:
            if x["bbox"][1] > 120:
                x["bbox"] = [x["bbox"][0], x["bbox"][1] + 30, x["bbox"][2], x["bbox"][3] + 30]
        self.assertEqual(len(PC.whole_schedules(s, t)[0]["payload"]["rows"]), 2, "further down the sheet")
        self.assertEqual(len(self.got(["HP-1", "HP-2", "HP-3"], 2, tier="picture")), 2, "a list read off a picture")


NOTE = "PROVIDE HP-1 HERE"


def doubted(floors=(1, 2, 3), qty=99, line=NOTE, tags=("HP-1", "HP-2")):
    """floors where one tag stands in a line of print, which the reading does not count"""
    return Set({f: THREE for f in floors}, {f: {0, 1, 2, 3} for f in floors}, tags=tags, qty={"HP-1": qty, "HP-2": len(floors)}, notes=[(f, line, 700, 600) for f in floors])


AT_NOTE = (700 + 4.2 * len(NOTE) / 2, 603.5)


class OneQuestionForAKind(unittest.TestCase):
    def test_it_names_the_kind_and_rings_every_size_with_its_name(self):
        m = doubted().model()
        (u,) = m["units"]
        q = nq.person_question(u, {})
        self.assertEqual((q["question"], len(q["plans"]), q["rings"]), ("Does every HP on this plan have a ring?", 1, 4))
        self.assertIn("All of these sizes are counted already", q["help"])
        self.assertEqual(Counter(nq.ring_words(u, r) for r in nq.rings(u, {})), {"HP-1": 3, "HP-2": 1})

    def test_a_miss_shown_once_is_found_on_every_other_plan_and_asked_in_one_look(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        a = say(u, {}, "no", [(AT_NOTE[0] + 20, AT_NOTE[1] + 15)])
        self.assertEqual([len(nq.shown(u, a)), nq.ring_count(u, a)], [1, 5])
        a = say(u, a, "yes")
        q = nq.person_question(u, a)
        self.assertEqual(q["question"], "We found the same miss on 2nd floor and 3rd floor: 2 more. Does every HP on these plans have a ring?")
        self.assertEqual([(p["name"], p["rings"], p["new"]) for p in q["plans"]], [("2nd floor", 5, 1), ("3rd floor", 5, 1)])
        self.assertEqual({nq.ring_words(u, r) for r in nq.rings(u, a, q["plans"][0]["key"]) if r["by"] == "new"}, {"NEW HP-1"})
        self.assertEqual([ln.qty for ln in sorted(s.takeoff(a, m).lines, key=lambda ln: ln.level) if ln.tag == "HP-1"], [4, 3, 3], "nothing found this way counts before the yes")
        a = say(u, a, "yes")
        self.assertEqual(nq.state(u, a), ("yes", False))
        tk = s.takeoff(a, m)
        self.assertEqual((counted(tk, "HP-1"), counted(tk, "HP-2")), (12, 3))
        self.assertTrue(any("a person counted 12" in ln.reason and "the schedule says 99" in ln.reason and ln.counted for ln in tk.refused), "the flag stays")

    def test_a_tap_on_a_counted_size_adds_nothing_and_says_so(self):
        m = doubted().model()
        (u,) = m["units"]
        near = (100 + W / 2 + 34, 400 + H / 2 + 6)                                                 # beside the HP-2
        a = say(u, {}, "no", [near])
        self.assertEqual(nq.ring_count(u, a), 4)
        self.assertIn("1 of the places you showed is counted already (HP-2)", nq.person_question(u, a)["help"])
        a = say(u, a, "no", [near])
        self.assertEqual([r["mark"] for r in nq.rings(u, a) if r["by"] == "person"], [None], "shown again: there is another one, of a size nobody read")

    def test_a_place_with_no_tag_is_in_no_sizes_number_and_the_sizes_are_at_least(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        a = say(u, {}, "no", [(900, 300)])
        a = say(u, say(u, a, "yes"), "yes")
        tk = s.takeoff(a, m)
        (ln,) = [ln for ln in tk.lines if ln.tag == "HP, size not read"]
        self.assertEqual((ln.qty, ln.level), (1, FLOORS[1]))
        self.assertIn("shown by a person", ln.check)
        self.assertEqual(counted(tk, "HP-1"), 9)
        for tag in ("HP-1", "HP-2"):
            on = [ln for ln in tk.lines if ln.tag == tag and (ln.scope == X.BUILDING or ln.level == FLOORS[1])]
            self.assertTrue(on and all(ln.minimum and "at least this many" in ln.check for ln in on), tag)

    def test_a_closer_look_names_the_size_and_the_same_place_on_the_other_plans(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        self.assertEqual(nq.unread(u, {}, None, [(900, 300), (AT_NOTE[0], AT_NOTE[1])]), [0])
        other = [p["key"] for p in u["pages"][1:]]
        a = say(u, {}, "no", [(900, 300)], reads={0: "HP-2"}, same_place={other[0]: [{"mark": "HP-1", "x": 901, "y": 299}]})
        self.assertEqual([r["mark"] for r in nq.rings(u, a) if r["by"] == "person"], ["HP-2"])
        self.assertEqual([(r["mark"], r["by"]) for r in nq.rings(u, a, other[0]) if r["by"] != "app"], [("HP-1", "new")])
        tk = s.takeoff(say(u, say(u, a, "yes"), "yes"), m)
        self.assertEqual((counted(tk, "HP-1"), counted(tk, "HP-2")), (10, 4))
        self.assertTrue(any(ln.tag == "HP-2" and ln.counted and "1 more on 1ST FLOOR HVAC PLAN than the app, but the schedule says 3" in ln.reason for ln in tk.refused), tk.refused)

    def test_one_tag_shown_from_two_sides_is_one_and_one_that_is_counted_is_not_added(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        a = say(u, {}, "no", [(860, 300), (940, 300), (160, 440)], reads={0: ("HP-2", 900.0, 300.0), 1: ("HP-2", 903.0, 300.0), 2: ("HP-2", *mid(box(100, 400)))})
        self.assertEqual([(r["mark"], r["x"]) for r in nq.rings(u, a) if r["by"] == "person"], [("HP-2", 900.0)])
        self.assertEqual([p for _k, p, _r in nq.read_places(u, a)], [(900.0, 300.0), (903.0, 300.0)], "the other plans are looked at where the tag stands")
        a = say(u, a, "no", [(905, 302)])
        self.assertEqual([r for r in nq.rings(u, a) if r["by"] == "person"], [], "taken off, from both sides")

    def test_a_size_read_after_the_places_were_sent_is_kept_with_the_yes(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        a = say(u, {}, "no", [(900, 300)])
        ((key, at, read),) = nq.read_places(u, a)
        self.assertFalse(read)
        up = nq.geometry_hash(u, a)
        a = say(u, a, "yes", named={(key, at): "HP-2"})
        self.assertEqual(a[u["id"]]["geometry_hash"], up, "the answer is to the picture that was up")
        self.assertEqual((nq.looks(u, a)[key]["state"], [r["mark"] for r in nq.rings(u, a, key) if r["by"] == "person"]), ("yes", ["HP-2"]))

    def test_the_tag_reader_wants_one_known_tag_twice_the_same(self):
        class Page:
            width, height = 500, 500

            def render(self, clip, dpi):
                from PIL import Image
                self.k = (clip, dpi / 72.0)
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), "white")
        page = Page()

        def reads(*per_look):
            looks = iter(per_look)

            def boxes(_png):
                clip, k = page.k
                return [((x - clip[0]) * k, (y - clip[1]) * k, t, 0.9) for t, x, y in next(looks)]
            with patch("lib.plan_ocr.available", lambda: True), patch("lib.plan_ocr._boxes", boxes):
                return nq.read_tag(page, 250, 250, ["HP-1", "HP-2"])
        one = [("HP-2", 260, 250), ("BEDROOM", 251, 250)]
        self.assertEqual(reads(one, one)[0], "HP-2")
        self.assertIsNone(reads(one, [("HP-1", 260, 250)]))
        self.assertIsNone(reads(one, []))
        self.assertEqual(reads([], one, one)[0], "HP-2", "with the dark ink alone: it is drawn over a pale room name")
        self.assertIsNone(reads([], [], one))
        self.assertIsNone(reads(*[[("HP-9", 260, 250)]] * 2), "a tag the set does not have")
        self.assertIsNone(reads(*[[("HP-1", 240, 250), ("HP-2", 262, 250)]] * 2), "two sizes, one as near as the other")

    def test_taking_a_found_one_off_counts_it_nowhere(self):
        s = doubted()
        m = s.model()
        (u,) = m["units"]
        a = say(u, say(u, {}, "no", [AT_NOTE]), "yes")
        two = nq.person_question(u, a)["plans"][0]["key"]
        a = say(u, a, "no", [AT_NOTE], key=two)
        self.assertEqual([r["by"] for r in nq.rings(u, a, two) if r["by"] != "app"], ["off"])
        self.assertEqual(counted(s.takeoff(say(u, a, "yes"), m), "HP-1"), 11)


class AnAnswerFromWhenEachSizeWasAsked(unittest.TestCase):
    def old(self, s, floor, added, mark="HP-1", answer="yes", boxes=None):
        """as the question for one size on one plan stored it"""
        at = boxes if boxes is not None else sorted(([float(v) for v in r["bbox"]] for r in s.rows if r["page_number"] == floor and r["label"] == mark), key=lambda b: (b[1], b[0]))
        base = nq._sha([HASH, floor, mark, [[round(v) for v in b] for b in at], [str(floor)]])
        qid = f"cnt_{mark}{floor}"
        return {qid: {"question_id": qid, "answer": answer, "mark": mark, "showed": False, "base_hash": base, "added": added, "removed": [], "file_hash": HASH, "page_number": floor,
                      "tracks": ["filed"], "answered_by": "u9", "answered_by_name": "Lee", "answered_by_role": "admin", "answered_at": NOW, "rev": 2}}

    def test_places_of_other_sizes_go_to_those_sizes_and_a_wrong_number_is_not_kept(self):
        floors = {1: THREE, 2: THREE + [("HP-2", 700, 100)]}
        s = Set(floors, {1: {0, 2, 3}, 2: {0, 1, 2, 4}}, tags=("HP-1", "HP-2"), qty={"HP-1": 7, "HP-2": 3})
        taps = [[x + 30.0, y + 12.0] for t, x, y in floors[2] if t == "HP-2"] + [[400 + 30.0, 400 + 12.0]]
        a = self.old(s, 2, taps)
        m = s.model()
        self.assertEqual(m["units"], [], "print settles it")
        tk = s.takeoff(a, m)
        self.assertEqual([(ln.level, ln.qty) for ln in tk.lines if ln.tag == "HP-1"], [(FLOORS[1], 3.0), (FLOORS[2], 3.0)])
        self.assertEqual(counted(tk, "HP-2"), 3)
        self.assertNotIn("Lee, Admin", "".join([str(tk.lines), str(tk.refused)]), "nothing of it was settled by a person")

    def test_a_yes_on_the_same_rings_holds_for_its_size_and_its_teaching_reaches_the_other_plans(self):
        s = doubted()
        a = self.old(s, 1, [[AT_NOTE[0], AT_NOTE[1]], [100 + W / 2 + 30, 412]])
        m = s.model()
        (u,) = m["units"]
        self.assertEqual([p["page_number"] for p in nq.shown(u, a)], [2, 3])
        self.assertEqual(nq.person_question(u, a)["question"], "We found the same miss on 2nd floor and 3rd floor: 2 more. Does every HP on these plans have a ring?")
        tk = s.takeoff(say(u, a, "yes"), m)
        by = {ln.level: (ln.qty, "Lee" in ln.check, "Dana" in ln.check) for ln in tk.lines if ln.tag == "HP-1"}
        self.assertEqual(by, {FLOORS[1]: (4.0, True, False), FLOORS[2]: (4.0, False, True), FLOORS[3]: (4.0, False, True)})

    def test_a_yes_on_other_rings_gives_no_number(self):
        s = doubted()
        a = self.old(s, 1, [], boxes=[[1.0, 1.0, 9.0, 9.0]])
        (u,) = s.model()["units"]
        self.assertEqual(nq.state(u, a), (None, True))
        self.assertEqual((s.takeoff(a).lines, s.takeoff(a).refused), (s.takeoff({}).lines, s.takeoff({}).refused), "as if nobody had said it")


class RandomLayouts(unittest.TestCase):
    """the count of each size is the printed tags, no thing is counted twice, and no tap reaches another size"""

    def layout(self, rnd):
        tags = ["HP-1", "HP-2", "HP-3"][:rnd.randint(1, 3)]
        floors = {f: grid(rnd, rnd.randint(4, 14), tags) for f in range(1, rnd.randint(2, 5))}
        read = {f: {i for i in range(len(ts)) if rnd.random() < 0.85} for f, ts in floors.items()}
        for f, ts in floors.items():                                     # (a picture that saw most of them: else its print is not believed)
            while len(read[f]) < 0.6 * len(ts):
                read[f].add(rnd.randrange(len(ts)))
        return tags, floors, read

    def test_the_count_of_each_size_is_the_printed_tags(self):
        rnd = random.Random(20261230)
        for n in range(150):
            tags, floors, read = self.layout(rnd)
            true = Counter(t for ts in floors.values() for t, _x, _y in ts)
            s = Set(floors, read, tags=tags, qty={t: true[t] + rnd.choice((0, 0, 1, -1, 5)) for t in tags})
            rows = [r for r in s.records() if r.get("record_type") == "glyph"]
            self.assertEqual(Counter(r["label"] for r in rows), true, n)
            places = [(r["page_number"], *map(round, mid(r["bbox"]))) for r in rows]
            self.assertEqual(len(places), len(set(places)), n)
            self.assertEqual(len({(r["page_id"], r["ordinal"]) for r in rows}), len(rows), n)
            tk = s.takeoff()
            self.assertEqual({t: counted(tk, t) for t in tags if true[t]}, dict(true), n)
            self.assertEqual(s.model()["units"], [], n)

    def test_taps_reach_what_stands_there_and_nothing_is_counted_twice(self):
        rnd = random.Random(99)
        for n in range(150):
            tags, floors, _read = self.layout(rnd)
            tags = ["HP-1", "HP-2", "HP-3"]
            # some of the printed tags stand in a line of print and are not counted; a person taps those, counted ones and bare places
            hidden = {f: [(rnd.choice(tags), 150 + 260 * i, 845) for i in range(rnd.randint(0, 3))] for f in floors}
            line = lambda t: f"NEW {t} BY GC"  # noqa: E731
            s = Set(floors, {f: set(range(len(ts))) for f, ts in floors.items()}, tags=tags, qty={t: 77 for t in tags},
                    notes=[(f, line(t), x, y) for f, hs in hidden.items() for t, x, y in hs])
            m, a = s.model(), {}
            self.assertLessEqual(len(m["units"]), 1)
            if not m["units"]:
                continue
            (u,) = m["units"]
            first, bare, shown = nq.shown(u, a)[0], 0, Counter()
            f = first["page_number"]
            taps = []
            for t, x, y in rnd.sample(floors[f], min(3, len(floors[f]))):
                taps.append((x + W / 2 + rnd.choice((-40, 40)), y + H / 2 + rnd.randint(-5, 5)))
            for t, x, y in hidden[f]:
                taps.append((x + 4.2 * len(line(t)) / 2 + rnd.randint(-12, 12), y + H / 2 + rnd.randint(-8, 8)))
                shown[t] += 1
            if rnd.random() < 0.5:
                taps.append((1350.0, 780.0))
                bare = 1
            rnd.shuffle(taps)
            a = say(u, a, "no", taps)
            got = Counter(r["mark"] for r in nq.rings(u, a) if r["by"] == "person")
            self.assertEqual(got, shown + Counter({None: bare}), n)
            looks = 0
            while nq.state(u, a)[0] != "yes":
                a, looks = say(u, a, "yes"), looks + 1
            self.assertLessEqual(looks, 2, n)
            learned = set(shown)                                                            # the same line of print, on every floor
            for mark in tags:
                want = {g: sum(t == mark for t, _x, _y in ts) + sum(t == mark for t, _x, _y in hidden[g]) * bool(learned) for g, ts in floors.items()}
                tk = s.takeoff(a, m)
                lines = {ln.level: ln.qty for ln in tk.lines if ln.tag == mark and ln.scope == X.FLOOR}
                self.assertEqual({k: v for k, v in lines.items() if v}, {FLOORS[g]: float(v) for g, v in want.items() if v}, (n, mark))
            for v in nq.looks(u, a).values():
                at = [(r["x"], r["y"]) for r in v["rings"]]
                self.assertTrue(all(math.dist(p, q) > 3 for i, p in enumerate(at) for q in at[:i]), n)
            self.assertEqual(sum(ln.qty for ln in tk.lines if ln.tag == "HP, size not read"), bare, n)


if __name__ == "__main__":
    unittest.main()
