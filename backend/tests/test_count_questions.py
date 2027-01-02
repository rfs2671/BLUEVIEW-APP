"""A COUNT TWO SOURCES DISAGREE ON IS A PICTURE QUESTION (lib.plan_count_questions, lib.plan_text_marks; 2026-12-28).

Made-up drawings and rows only: a mechanical sheet with a few WH-1 tags, a plumbing plan with sink tags.

  a tag the picture reader missed is taken from the file's own text, once, only where it stands alone and can be seen
  "does every one have a ring?" is asked once for a kind of thing whose number is not the schedule's: one plan, then the others together
  yes = that plan's number, beside the schedule's, which stays listed; no = places put on or taken off, and asked again
  through the real app: who may, what is stale, what is refused, two drawing sets, another project
Run alone: python -m pytest tests/test_count_questions.py
"""
from __future__ import annotations

import asyncio
import copy
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import fitz  # noqa: E402
import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_answers  # noqa: E402
from lib import plan_emit as E  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib.plan_sheet_edge import Area  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
from tests import test_plumbing_is_counted_per_drawing_and_cross_checked as P  # noqa: E402
from tests import test_two_drawing_tracks as T  # noqa: E402

try:                                                     # (missing on the code before this change: every test here fails there)
    from lib import plan_count_questions as nq
    from lib import plan_text_marks as TM
except ImportError:                                      # pragma: no cover - the control
    nq = TM = None

CO, PROJ, OTHER = "co-counts", ObjectId(), ObjectId()
PID = str(PROJ)
NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
FAM = "WALL HEATER SCHEDULE"
TITLES = {"100": "FIRST FLOOR HVAC PLANS", "105": "ROOF HVAC PLANS"}
SPOTS = {"100": [(200, 200), (500, 200), (200, 500)], "105": [(300, 300), (600, 600)]}
HASH = "a" * 32


def rows_of(track, level, spots, *, file_id="f-mh", file_hash=HASH):
    mech = {"project_id": PID, "company_id": CO, "file_id": file_id, "file_hash": file_hash, "file_name": "MECH.pdf",
            "page_id": f"pg-m{level}-{file_id}", "page_number": 1 if level == "100" else 2, "sheet_number": f"M-{level}.00",
            "sheet_title": TITLES[level], "discipline": "mechanical"}
    arch = {"page_id": f"pg-a{level}-{track}", "file_id": f"f-{track}", "page_number": 6, "sheet_number": f"A-{level}.00",
            "drawing_track": track, "drawing_track_label": T.LABEL if track == "post_co" else None}
    recs = [{"tag": "WH-1", "unit": "non-unit:PUBLIC", "glyph_status": "resolved", "placement": "placed-non-unit", "reason": None,
             "label_text": "WH-1", "label_box": (x, y, x + 24, y + 8), "symbol_bbox": (x, y, x + 24, y + 8), "symbol_at": (x + 12, y + 4),
             "at_arch": (9, 9), "label_at": (x + 12, y + 4)} for x, y in spots]
    out = E.glyph_rows({"records": recs, "method": "layers", "registration": {"anchors": 900, "usable": True}}, mech=mech, arch=arch,
                       family=FAM, pass_key=f"A-{level}.00|M-{level}.00|{FAM}",
                       units={"tags": [], "method": "plan_tags", "zero_units": False, "multi_level": {}},
                       widest_door={"inches": 56.0}, mech_count=len(spots))
    for r in out:
        r["payload"]["track"] = track
        r["file_hash"] = file_hash
    return out


def census(kind, pages, count, track, **kw):
    return {**S.glyph_census(kind, PID, pages, count, **kw), "track": track}


def world(qty="7", tracks=("filed",), spots=SPOTS, owner_file=None):
    rows = []
    for t in tracks:
        kw = {"file_id": owner_file, "file_hash": "b" * 32} if t == "post_co" and owner_file else {}
        for level in ("100", "105"):
            rows += rows_of(t, level, spots[level], **kw)
    rows = T._numbered(rows)
    recs, pages = list(rows), sorted({r["page_id"] for r in rows})
    for t in tracks:
        c = census("family", pages, 0, t, family=FAM, tags=["WH-1"])
        recs.append(census("family", pages, sum(S.glyph_in_census(r, c) for r in rows), t, family=FAM, tags=["WH-1"], qty={"WH-1": qty}))
        recs.append(census("refusals", pages, 0, t))
    return recs


def model(recs, plumbing=()):
    return nq.questions(nq.equipment_items(recs, {}) + nq.plumbing_items(plumbing, {}), PID, nq.equipment_kin(recs) + nq.plumbing_kin(plumbing))


def said(m, answers, unit, answer, points=(), name="Dana", **kw):
    """`answers` with one more answer in it, as the route stores it"""
    a = nq.make_answer(PID, CO, unit, answers, answer, points=points, user_id="u1", name=name, role="admin", now=NOW, **kw)
    return {**answers, unit["id"]: {**a, "rev": nq.rev_of(unit, answers) + 1}}


def all_yes(m, answers=None):
    """a Yes to each look of every question: one plan, then the others together"""
    a = dict(answers or {})
    for u in m["units"]:
        for _look in range(2):
            if nq.state(u, a)[0] != "yes":
                a = said(m, a, u, "yes")
        assert nq.state(u, a) == ("yes", False)
    return a


def plans(m):
    return [p for u in m["units"] for p in u["pages"]]


def plain(tk):
    return PL.plain(tk)


# ── the file's own text ────────────────────────────────────────────────────

class ATagTheFilePrints(unittest.TestCase):
    def _page(self, extra=()):
        doc = fitz.open()
        p = doc.new_page(width=1000, height=700)
        for x, y, t, size, colour in [(100, 100, "WH-1", 9, (0, 0, 0)), (400, 100, "WH-1", 9, (0, 0, 0)), *extra]:
            p.insert_text((x, y), t, fontsize=size, color=colour)
        path = os.path.join(tempfile.mkdtemp(), "m.pdf")
        doc.save(path)
        doc.close()
        from lib.plan_page import open_page
        return open_page(path, 1)

    def _got(self, extra=(), reads=()):
        page = self._page(extra)
        try:
            return [(t, round(x), round(y)) for t, x, y, _b in TM.with_text(list(reads), page, 900.0)]
        finally:
            page.close()

    def test_a_tag_the_picture_reader_missed_is_added_and_one_it_read_is_not_added_twice(self):
        seen = [("WH-1", 111.0, 97.0, (100.0, 92.0, 123.0, 101.0))]
        got = self._got(reads=seen)
        self.assertEqual(len(got), 2, got)
        self.assertEqual(got[0], ("WH-1", 111, 97))
        self.assertTrue(405 < got[1][1] < 420, got)

    def test_a_tag_inside_a_note_one_nobody_can_see_and_one_in_the_title_block_are_not_marks_on_the_plan(self):
        got = self._got(extra=[(100, 300, "SEE WH-1 NOTES", 9, (0, 0, 0)), (100, 400, "WH-1", 9, (1, 1, 1)), (940, 400, "WH-1", 9, (0, 0, 0))])
        self.assertEqual(len(got), 2, got)

    def test_a_room_name_in_larger_letters_or_a_note_on_other_lines_beside_a_tag_does_not_hide_it(self):
        got = self._got(extra=[(500, 303, "BEDROOM", 14, (0, 0, 0)), (578, 300, "WH-1", 9, (0, 0, 0)),
                               (500, 500, "WH-1", 9, (0, 0, 0)), (524, 495, "8X8", 9, (0, 0, 0)), (524, 506, "DN", 9, (0, 0, 0))])
        self.assertEqual(len(got), 4, got)

    def test_the_reading_uses_it_and_a_failure_here_loses_no_sheet(self):
        src = (BACKEND / "lib" / "plan_glyph_pass.py").read_text(encoding="utf-8")
        self.assertIn("plan_text_marks.on_sheet(sweep(", src)
        page, reads = self._page(), [("WH-1", 111.0, 97.0, (100.0, 92.0, 123.0, 101.0))]
        try:
            self.assertEqual(len(TM.on_sheet(reads, page, [])), 2)
            with patch.object(TM, "with_text", side_effect=RuntimeError("x")):
                self.assertEqual(TM.on_sheet(reads, page, []), reads)
        finally:
            page.close()


# ── what is asked ──────────────────────────────────────────────────────────

class TheTextProvesACount(unittest.TestCase):
    """lib.plan_text_marks.census / prove: a made-up sheet with three WH-1, and one thing at a time that would make its text prove too much"""
    BASE = ((100, 200, "WH-1", 9), (400, 200, "WH-1", 9), (300, 500, "WH-1", 9), (600, 400, "UH-2", 9))

    def sheet(self, extra=(), unread=(), reads_as=(), more=(), base=BASE, hidden=(), strokes=(), known=()):
        """(rows, Reads) of a sheet: `unread` numbers of BASE the picture reader missed, `reads_as` {number: the tag it read}"""
        doc = fitz.open()
        p = doc.new_page(width=1000, height=700)
        for n, (x, y, t, size) in enumerate(base):
            p.insert_text((x, y), t, fontsize=size, render_mode=3 if n in hidden else 0)
        for x, y, t, size in extra:
            p.insert_text((x, y), t, fontsize=size)
        for a, b, w in strokes:
            p.draw_line(a, b, width=w)
        path = os.path.join(tempfile.mkdtemp(), "m.pdf")
        doc.save(path)
        doc.close()
        from lib.plan_page import open_page
        from lib.plan_takeoff import located_labels
        page = open_page(path, 1)
        try:
            words = [w for w in page.directed_word_boxes if w[0] in ("WH-1", "UH-2") and w[1] < 900]
            seen = [(dict(reads_as).get(n, w[0]), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2, tuple(w[1:5])) for n, w in enumerate(words) if n not in unread]
            seen += [(t, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b) for t, b in more]
            with patch("lib.plan_sheet_edge.of_page", lambda page, segs=None: Area((0.0, 0.0, 900.0, page.height), "right", True, "test")):
                got = TM.on_sheet(seen, page, [], known)
        finally:
            page.close()
        at = located_labels(got, ["WH-1", "UH-2"], None, True)
        rows = [{"label": t, "page_id": "p", "bbox": next(r[3] for r in got if abs(r[1] - x) < 30 and abs(r[2] - y) < 30), "payload": {"family": FAM}}
                for t, x, y in at]
        return rows, got

    def proven(self, *a, others=None, **kw):
        rows, got = self.sheet(*a, **kw)
        TM.prove(rows, {"p": got, **(others or {})})
        marked = {r["label"] for r in rows if r["payload"].get("tag_printed")}
        self.assertTrue(all(bool(r["payload"].get("tag_printed")) == (r["label"] in marked) for r in rows), "a mark is proven whole or not at all")
        return "WH-1" in marked

    def test_a_tag_printed_at_every_place_proves_the_count_also_where_only_the_text_was_read(self):
        self.assertTrue(self.proven())
        self.assertTrue(self.proven(unread=(1,)))
        self.assertEqual(len([r for r in self.sheet(unread=(1,))[0] if r["label"] == "WH-1"]), 3)

    def test_a_place_only_the_picture_has_or_one_where_the_two_read_different_tags_proves_nothing(self):
        self.assertFalse(self.proven(more=[("WH-1", (700.0, 100.0, 724.0, 109.0))]))
        self.assertFalse(self.proven(more=[("PROVIDE WH-1 HERE", (700.0, 100.0, 790.0, 109.0))]), "a drawn note names it")
        self.assertFalse(self.proven(reads_as={1: "UH-2"}))
        self.assertFalse(self.proven(reads_as={1: "UH-2", 3: "WH-1"}), "two wrong reads that leave the same total")

    def test_a_misread_of_the_printed_tag_is_no_other_tag_and_is_counted(self):
        for read in ("H-1", "#H-1", "WHH-1", "WH-1K", "BEDROOM H-1", "BEDROOM WH-1", "BEDROOM #2WH-1", "W=D 6FD 10X10 UP"):
            rows, got = self.sheet(reads_as={1: read})
            self.assertEqual(sum(r["label"] == "WH-1" for r in rows), 3, read)
            self.assertTrue(self.proven(reads_as={1: read}), read)
        self.assertFalse(self.proven(reads_as={1: "H-1"}, known=("H-1", "WH-1")), "the schedule has an H-1")
        self.assertFalse(self.proven([(700, 600, "H-1", 9)], reads_as={1: "H-1"}), "the sheet prints an H-1")
        at = self.sheet()[1][1][3]
        self.assertTrue(self.proven(more=[("HP3", (at[0] - 2, at[1], at[0] + 9, at[3]))]), "a scrap of it, read beside the whole tag")
        self.assertFalse(self.proven(more=[("UH-2", (at[0] - 2, at[1], at[0] + 9, at[3]))]), "a tag there is, read beside it")
        self.assertFalse(self.proven(reads_as={1: "WH-7"}), "another number")
        self.assertFalse(self.proven(reads_as={1: "ERV-1"}), "other letters")
        self.assertEqual(sum(r["label"] == "WH-1" for r in self.sheet(reads_as={1: "H-1"}, known=("H-1",))[0]), 2, "left as it was read")

    def test_a_tag_in_a_note_a_list_or_the_title_block_or_in_pieces_proves_nothing(self):
        self.assertFalse(self.proven([(500, 600, "PROVIDE WH-1 HERE", 9)]))
        self.assertFalse(self.proven([(930, 600, "WH-1", 9)]), "the title block")
        self.assertFalse(self.proven([(500, 600, "WH-1", 9), (500, 612, "UH-2", 9)]), "a list of tags")
        self.assertFalse(self.proven([(500, 600, "WH-", 9), (500, 611, "1", 9)]), "letters over number")

    def test_a_key_plan_a_legend_a_detail_and_an_enlarged_plan_on_the_sheet_prove_nothing(self):
        for head in ("KEY PLAN", "LEGEND", "WALL HEATER DETAIL", "ENLARGED LOBBY PLAN", "RISER DIAGRAM"):
            self.assertFalse(self.proven([(600, 600, head, 9)]), head)
            self.assertFalse(self.proven([(600, 600, head + " AT FIRST FLOOR EAST SIDE", 14)]), head)
        self.assertTrue(self.proven([(500, 600, "SEE RISER DIAGRAM ON SHEET 9", 9)]), "a note that names one is none")

    def test_two_plans_on_one_sheet_or_tags_in_two_sizes_prove_nothing(self):
        self.assertTrue(self.proven([(200, 650, "FIRST FLOOR PLAN", 16), *[(700, 30 + 12 * i, "SOME WORDS HERE", 9) for i in range(9)]]))
        self.assertFalse(self.proven([(200, 650, "FIRST FLOOR PLAN", 16), (600, 650, "SECOND FLOOR PLAN", 16),
                                      *[(700, 30 + 12 * i, "SOME WORDS HERE", 9) for i in range(9)]]))
        self.assertFalse(self.proven([(600, 600, "WH-1", 6)]), "a key plan with no title")

    def test_a_tag_that_stands_for_several_proves_nothing(self):
        for word in ("TYP.", "(3)", "X2"):
            self.assertFalse(self.proven([(400, 212, word, 9)]), word)

    def test_hidden_text_proves_nothing_also_where_other_lines_leave_ink(self):
        self.assertFalse(self.proven(hidden=(1,), unread=(1,)))
        self.assertFalse(self.proven(hidden=(1,), unread=(1,), strokes=[((380, 197), (460, 197), 1.5)]), "a duct line runs there")
        self.assertFalse(self.proven(hidden=(1,), unread=(1,), strokes=[((380, 197), (460, 197), 14)]), "a solid wall")
        self.assertTrue(self.proven(unread=(1,), strokes=[((380, 197), (460, 197), 0.7)]), "a tag a thin line runs through can be seen")

    def test_every_sheet_that_was_read_has_to_agree(self):
        clean = self.sheet(base=((100, 200, "UH-2", 9),))[1]
        noted = self.sheet([(500, 600, "PROVIDE WH-1 HERE", 9)], base=((100, 200, "UH-2", 9),))[1]
        self.assertTrue(self.proven(others={"q": clean}))
        self.assertFalse(self.proven(others={"q": noted}))
        self.assertFalse(self.proven(others={"q": None}), "a sheet that could not be read")
        self.assertFalse(self.proven(others={"q": [("UH-2", 1.0, 1.0, (0.0, 0.0, 2.0, 2.0))]}), "a sheet with no text")


def printed_world(**kw):
    recs = world(**kw)
    for r in recs:
        if r.get("record_type") == "glyph":
            r["payload"]["tag_printed"] = True
    return recs


class PrintBesideATag(unittest.TestCase):
    """lib.plan_tag_words: what belongs to a tag is harmless only word by known word, and a head only a floor plan's title"""
    proven, sheet, BASE = TheTextProvesACount.proven, TheTextProvesACount.sheet, TheTextProvesACount.BASE
    MANY = ("TWO", "PAIR", "(TWO)", "2 REQ'D", "x 2", "QTY. 2", "2", "2 THUS", "BOTH SIDES", "(EXISTING)", "(E)", "EXISTING", "TO BE REMOVED", "TO BE RELOCATED",
            "BY OTHERS", "FUTURE", "ABOVE", "IN APT ABOVE", "ON FLOOR BELOW", "TYP. EACH APT", "FOR 3 UNITS", "ALTERNATE", "50 CFM x 2", "BEDROOM ABOVE", "7FL",
            "2X", "1X2", "5A,6A")
    PLAIN = ("50 CFM", "50CFM", "1500W", "208V", "12X8", "6X6 DN 8X6 UP", "7FL 12X8 UP", "GD", "BEDROOM #2", "BATHROOM", "KITCHEN/LIVING ROOM", "APT # 2B", "UH-2")

    def test_any_word_that_is_not_known_to_be_harmless_takes_the_proof(self):
        for word in self.MANY:
            self.assertFalse(self.proven([(400, 212, word, 9)]), "under it: " + word)
            self.assertFalse(self.proven([(440, 200, word, 9)]), "beside it: " + word)
        for word in self.PLAIN:
            self.assertTrue(self.proven([(400, 212, word, 9)] if word != "UH-2" else [(440, 200, word, 9)]), word)
        self.assertFalse(self.proven([(400, 212, "1500W", 9), (400, 223, "208V", 9), (400, 234, "TWO", 9)]), "on the third line under it")
        self.assertTrue(self.proven([(400, 300, "TWO", 9)]), "a note that is not beside it")

    def test_one_tag_for_several_apartments_takes_the_proof(self):
        for word in ("APT 2A 3A 4A", "APT 2A 3A", "APT # 2B #3B"):
            self.assertFalse(self.proven([(400, 212, word, 8)]), word)
        self.assertTrue(self.proven([(400, 212, "APT 2A", 8)]))

    def test_a_word_that_says_it_a_little_further_off_takes_the_proof(self):
        for word in ("TYP. OF 3", "(2)", "EXISTING", "BY OTHERS", "TO BE REMOVED"):
            for at in ((400, 235), (455, 200), (445, 172)):
                self.assertFalse(self.proven([(*at, word, 9)]), (word, at))
        for word in ("BEDROOM", "SEE ARCH", "12X8"):
            self.assertTrue(self.proven([(445, 235, word, 9)]), word)

    def test_a_note_on_the_sheet_about_its_equipment_takes_the_proof(self):
        for note in (["ALL HEATERS SHOWN ARE EXISTING TO REMAIN."], ["1. WH UNITS ON THIS PLAN ARE NOT NEW"], ["EACH WH-1 TAG REPRESENTS TWO"],
                     ["ALL WALL HEATERS ON THIS", "FLOOR ARE EXISTING."], ["WH-1 IS TYPICAL FOR ALL ROOMS"], ["EQUIPMENT IS FURNISHED AND INSTALLED BY OTHERS"],
                     ["WH-1 TYP. OF 3"], ["THE FAN IS TO BE RELOCATED"]):
            self.assertFalse(self.proven([(650, 420 + 11 * i, t, 9) for i, t in enumerate(note)]), note)
        for note in (["PATCH EXISTING WALLS AS NEEDED."], ["1. ALL HEATERS ARE NEW.", "2. VERIFY EXISTING WALLS."], ["TYPICAL FOR ALL BATHROOMS"], ["PROVIDE A SWITCH FOR THE HEATER"]):
            self.assertTrue(self.proven([(650, 420 + 11 * i, t, 9) for i, t in enumerate(note)]), note)

    def test_the_same_word_drawn_as_lines_that_only_the_picture_has(self):
        self.assertFalse(self.proven(more=[("TYP", (400.0, 204.0, 420.0, 213.0))]))
        self.assertTrue(self.proven(more=[("BEDROOM", (400.0, 204.0, 440.0, 213.0))]))

    def test_any_head_that_is_no_floor_plans_title_takes_the_proof(self):
        for head in ("TYPICAL APT LAYOUT", "DEMOLITION PLAN", "ALTERNATE LAYOUT", "FIRST FLOOR EXISTING PLAN", "2ND FLOOR HVAC PLAN - EAST", "GENERAL NOTES", "OPTION B"):
            self.assertFalse(self.proven([(600, 600, head, 14)]), head)
        for head in ("DEMOLITION PLAN", "TYPICAL APT LAYOUT", "MATCH LINE - SEE M-103"):
            self.assertFalse(self.proven([(600, 600, head, 9)]), "in small letters: " + head)
        for head in ("2ND FLOOR HVAC PLAN", "5TH, 6TH, 7TH FLOOR", "APT # 2B", "BEDROOM #1", "3", 'SCALE: 1/4" = 1\'-0"'):
            self.assertTrue(self.proven([(600, 600, head, 14)]), head)

    def test_fuzz_a_line_with_one_unknown_word_never_keeps_the_proof(self):
        import random
        import string
        from lib import plan_tag_words as TW
        rnd = random.Random(20261228)
        known = ["50 CFM", "1500W", "12X8", "BEDROOM", "GD", "BATHROOM #2", "208V", "5\u00d8"]
        doubt = ["TWO", "X2", "(2)", "2", "PAIR", "EACH", "TYP.", "TYPICAL", "REQ'D", "EXISTING", "(E)", "EX.", "FUTURE", "OTHERS", "REMOVE", "RELOCATED", "ABOVE", "SIM.",
                 "NIC", "N.I.C.", "ALT.", "QTY", "SPARE", "ABANDON", "DEMO", "BOTH", "TWIN", "OPP.", "3 EA", "*", "?", "SEE", "ON", "4X"]
        for _ in range(4000):
            bad = rnd.choice(doubt) if rnd.random() < 0.5 else "".join(rnd.choice(string.ascii_uppercase + "()'.*") for _i in range(rnd.randint(3, 9))) + "QZ"
            ws = [rnd.choice(known) for _i in range(rnd.randint(0, 3))]
            ws.insert(rnd.randint(0, len(ws)), bad)
            line = " ".join(ws)
            if ws[0] in ("BEDROOM", "GD") and bad == "2" or re.search(r"BEDROOM 2|2 BEDROOM", line):
                continue                                                                      # (a room's own number)
            self.assertFalse(TW.harmless(line, {"WH-1"}, big=rnd.random() < 0.3), line)
        for _ in range(500):
            line = " ".join(rnd.choice(known) for _i in range(rnd.randint(1, 4)))
            self.assertTrue(TW.harmless(line, {"WH-1"}), line)

    def test_fuzz_the_same_on_drawn_sheets_wherever_the_line_stands(self):
        import random
        rnd = random.Random(7)
        for n in range(40):
            at = rnd.choice([(400, 212), (400, 191), (396, 213), (402 + 24 + rnd.randint(12, 24), 200), (407, 214)])
            bad = n % 2 == 0
            word = rnd.choice(self.MANY if bad else [w for w in self.PLAIN if w != "UH-2"])
            self.assertEqual(self.proven([(*at, word, rnd.choice((7, 8, 9)))]), not bad, (word, at))


class AProvenCountIsNotAsked(unittest.TestCase):
    def out(self, recs):
        m = model(recs)
        return m, nq.apply(X.build(copy.deepcopy(recs), [], {}), m, {})

    def test_the_plans_number_stands_floor_by_floor_and_the_schedules_is_for_the_engineer(self):
        m, tk = self.out(printed_world())
        self.assertEqual(m["units"], [])
        got = [ln for ln in tk.lines if ln.tag == "WH-1"]
        self.assertEqual([(ln.scope, ln.qty, ln.check) for ln in got], [("Floor", n, nq.PRINTED + "; at least this many: the schedule says 7") for n in (3.0, 2.0)])
        self.assertTrue(all(ln.minimum for ln in got))
        said_ = [ln for ln in tk.refused if ln.tag == "WH-1"]
        self.assertEqual([(ln.counted, ln.reason) for ln in said_], [(True, "WH-1: 5 counted; the schedule says 7. The app may have missed 2. Look for them on the plans")])
        s = PL.summary(plain(tk))
        self.assertIn("the schedule says 7", str(s["to_check"]))
        self.assertNotIn("WH-1", "".join(map(str, s["left_out"])))
        self.assertNotIn("a person", "".join(str(x) for x in s["to_check"] if "WH-1" in str(x)))

    def test_one_place_that_is_not_proven_and_a_reading_from_before_are_asked_as_now(self):
        recs = printed_world()
        next(r for r in recs if r.get("label") == "WH-1")["payload"].pop("tag_printed")
        for m in (self.out(recs)[0], self.out(world())[0]):
            self.assertEqual((len(m["units"]), len(plans(m))), (1, 2))

    def _with(self, **change):
        recs = printed_world()
        for r in recs:
            if r.get("record_type") == "glyph" and r["page_number"] == 2:
                r.update(change)
        return self.out(recs)

    def test_the_same_floor_on_two_sheets_and_a_sheet_that_is_a_piece_of_a_floor_are_not_proven(self):
        self.assertFalse(any(it["proven"] for it in self._with(sheet_title="ENLARGED ROOF HVAC PLAN")[0]["items"]))
        self.assertFalse(any(it["proven"] for it in self._with(sheet_title="FIRST AND SECOND FLOOR HVAC PLANS")[0]["items"]))
        p = {"levels": ["Floor 1"], "sure": True, "sheet_title": "FIRST FLOOR HVAC PLAN"}
        rows = [{"payload": {"tag_printed": True}}]
        self.assertTrue(nq._proven(rows, [p, {**p, "levels": ["Floor 2"]}], None))
        self.assertFalse(nq._proven(rows, [p, {**p}], None))
        self.assertFalse(nq._proven(rows, [{**p, "sure": False}], None))
        self.assertFalse(nq._proven(rows, [p], {"1": "held"}))

    def test_a_sheet_numbered_another_way_is_a_floor_when_its_title_names_one(self):
        # (its number says no floor: the title does, or nothing is proven)
        for title, sure in (("MECHANICAL 3RD FLOOR", True), ("MECHANICAL PLAN", False)):
            recs = printed_world()
            for r in recs:
                if r.get("record_type") == "glyph" and r["page_number"] == 2:
                    r.update(sheet_number="M-900.00", sheet_title=title)
                    r["payload"]["arch"] = None
            page = next(p for it in nq.equipment_items(recs, {}) for p in it["pages"] if p["page_number"] == 2)
            self.assertEqual(page["sure"], sure, title)

    def test_a_typical_plan_counts_on_each_floor_its_title_names(self):
        it = {"source": nq.EQUIPMENT, "track": "filed", "set_label": "S", "trade": "Equipment", "item": FAM, "mark": "WH-1", "noun": "WH-1", "found": 6,
              "says": 7, "base": "b", "against": "the schedule says 7", "scope": "building", "proven": True,
              "pages": [{"boxes": [[0, 0, 9, 9], [50, 50, 60, 60]], "levels": ["Floor 5", "Floor 6", "Floor 7"], "typical": ["5", "6", "7"], "sheet_number": "M-5"}]}
        old = X.Line("Equipment", FAM, "WH-1", "Building", "", None, "ea", "S", "", "", "", "", "they disagree")
        base = X.build([], [], {})
        tk = nq.apply(base._replace(lines=[], refused=[old]), {"units": [], "items": [it]}, {})
        self.assertEqual([(ln.level, ln.qty) for ln in tk.lines], [("Floor 5", 2.0), ("Floor 6", 2.0), ("Floor 7", 2.0)])
        self.assertTrue(all(ln.check.startswith(nq.PRINTED + "; ") for ln in tk.lines))

    def test_a_drawing_that_is_not_the_newest_gives_no_number(self):
        items = nq.equipment_items(printed_world(), {})
        nq.drop_gone(items, [])
        m = nq.questions(items, PID)
        self.assertEqual((m["units"], bool(m["items"][0].get("why_not"))), ([], True))
        self.assertEqual([ln for ln in nq.apply(X.build(world(), [], {}), m, {}).lines if ln.tag == "WH-1" and "printed" in ln.check], [])


class WhatIsAsked(unittest.TestCase):
    def test_a_mark_whose_number_is_not_the_schedules_is_one_question_and_an_agreeing_one_is_none(self):
        m = model(world("7"))
        self.assertEqual(([u["marks"] for u in m["units"]], [(p["sheet_number"], len(p["places"])) for p in plans(m)]), ([["WH-1"]], [("M-100.00", 3), ("M-105.00", 2)]))
        q = nq.person_question(m["units"][0], {}, 1, 2)
        self.assertEqual(q["question"], "Does every WH-1 on this plan have a ring?")
        self.assertEqual(list(q["buttons"]), ["yes", "no", "not_sure"])
        self.assertIn("the schedule says 7", q["finishes"])
        self.assertEqual(model(world("5"))["units"], [])

    def test_the_same_page_in_two_sets_is_one_look_and_another_file_is_another(self):
        shared = model(world("7", ("filed", "post_co")))
        self.assertEqual([sorted(p["tracks"]) for p in plans(shared)], [["filed", "post_co"]] * 2)
        apart = model(world("7", ("filed", "post_co"), owner_file="f-new"))
        self.assertEqual(len(apart["units"]), 1)
        self.assertEqual(sorted((p["tracks"][0], p["sheet_number"]) for p in plans(apart)),
                         [("filed", "M-100.00"), ("filed", "M-105.00"), ("post_co", "M-100.00"), ("post_co", "M-105.00")])

    def _items(self, sizes):
        return [{"source": "equipment", "track": "filed", "set_label": "the filed set", "trade": "Equipment", "item": "F", "mark": mark,
                 "noun": mark, "found": sum(ns), "says": 99, "base": "b", "against": "the schedule says 99", "scope": "building",
                 "pages": [{"file_id": "f", "file_hash": "h", "page_number": i + 1, "sheet_number": f"M-{i}", "levels": [f"Floor {i + 1}"],
                            "boxes": [[10 * k, 5, 10 * k + 4, 9] for k in range(n)]} for i, n in enumerate(ns)]} for mark, ns in sizes.items()]

    def test_at_most_six_kinds_the_largest_first_and_two_sizes_are_one_kind(self):
        m = nq.questions(self._items({"A-1": [9, 9, 9, 9], "A-2": [1], "B-1": [5, 5, 5], "C-1": [4, 4], "D-1": [7], "E-1": [6], "F-1": [5], "G-1": [1], "H-1": [2]}), PID)
        self.assertEqual([u["kind"] for u in m["units"]], ["A", "B", "C", "D", "E", "F"])
        why = {i["mark"]: i.get("why_not") for i in m["items"]}
        self.assertIn("6 kinds of things at most", why["G-1"])
        self.assertIn("6 kinds of things at most", why["H-1"])
        self.assertEqual((why["A-1"], why["A-2"]), (None, None))
        self.assertTrue(nq.is_own(why["G-1"]))

    def test_a_kind_on_very_many_plans_is_asked_on_its_fullest_ones(self):
        m = nq.questions(self._items({"A-1": list(range(1, 16))}), PID)
        self.assertEqual(sorted(len(p["places"]) for p in plans(m)), list(range(4, 16)))
        self.assertIn("12 plans of one kind at most", m["items"][0]["why_not"])

    def test_marks_whose_own_tags_are_in_doubt_come_first_then_the_schedules_then_the_unconfirmed(self):
        page = lambda i: {"file_id": "f", "file_hash": "h", "page_number": i, "sheet_number": str(i), "boxes": [[0, 0, 1, 1]], "levels": [f"Floor {i}"]}  # noqa: E731
        one = lambda mark, src, against, found, at: {"source": src, "track": "filed", "mark": mark, "item": mark, "noun": mark, "found": found,  # noqa: E731
                                                     "says": None, "against": against, "pages": [page(i) for i in at]}
        got = nq.questions([one("BIG", nq.PLUMBING, "", 90, [1]), one("EQ", nq.EQUIPMENT, "the schedule says 9", 80, [2]),
                            one("KS", nq.PLUMBING, "18 kitchens", 5, range(3, 7)), one("AD", nq.PLUMBING, "", 2, [9])], PID)
        self.assertEqual([(u["kind"], len(u["pages"])) for u in got["units"]], [("KS", 4), ("EQ", 1), ("BIG", 1), ("AD", 1)])

    def test_a_page_that_is_not_a_current_drawing_is_not_asked_about(self):
        items = nq.equipment_items(world("7"), {})
        nq.drop_gone(items, [("f-mh", 1, HASH)])
        m = nq.questions(items, PID)
        self.assertEqual(m["units"], [])
        self.assertIn("Read the drawings again", m["items"][0]["why_not"])


class EachFloorOnce(unittest.TestCase):
    """a mark's number is a sum over floors: a floor on two sheets is never added twice"""
    DUCT, PIPE = "FIRST FLOOR HVAC DUCT PLAN", "FIRST FLOOR HVAC PIPING PLAN"

    def go(self, titles, spots, qty="3", say=("yes", "yes")):
        with patch.dict(TITLES, {"100": titles[0], "105": titles[1]}):
            recs = world(qty, spots={"100": spots[0], "105": spots[1]})
        m = model(recs)
        a = all_yes(m) if say else {}
        return m, nq.apply(X.build(copy.deepcopy(recs), [], {}), m, a), a

    def lines(self, tk):
        return [(ln.level, ln.qty) for ln in tk.lines if ln.tag == "WH-1"]

    def test_a_duct_plan_and_a_piping_plan_of_one_floor_are_one_question_and_one_number(self):
        three = SPOTS["100"]
        for other in (three, [(x + 90, y + 30) for x, y in three]):                              # the plan stands elsewhere on its sheet
            m, tk, _a = self.go((self.DUCT, self.PIPE), (three, other), qty="4")
            self.assertEqual([p["sheet_number"] for p in plans(m)], ["M-100.00"])
            self.assertIn("The same floor is also on sheet M-105.00: it is counted once, from this sheet.", nq.person_question(m["units"][0], {})["help"])
            self.assertEqual([q for _l, q in self.lines(tk)], [3.0])
            self.assertEqual([ln.reason for ln in tk.refused if ln.tag == "WH-1"],
                             ["WH-1: a person counted 3 on the plans, but the schedule says 4. Check with the engineer"])
        _m, tk, _a = self.go((self.DUCT, self.PIPE), (three, three), qty="4", say=())
        (why,) = [ln.reason for ln in tk.refused if ln.tag == "WH-1"]
        self.assertIn("M-105.00 shows the same ones as M-100.00", why)

    def test_a_plan_whose_every_ring_was_taken_off_counts_none_and_keeps_no_older_number(self):
        two = {"100": SPOTS["100"], "105": SPOTS["105"]}
        for qty in ("9", str(len(two["105"]))):
            recs = world(qty, spots=two)
            m, a = model(recs), {}
            (u,) = m["units"]
            first, second = u["pages"]
            a = said(m, a, u, "no", points=[nq._centre(x["box"]) for x in first["places"]])
            self.assertEqual(nq.ring_count(u, a), 0)
            a = all_yes(m, a)
            tk = X.build(copy.deepcopy(recs), [], {})
            head = next(ln for ln in tk.refused if ln.tag == "WH-1" and ln.scope == "Building")
            old = X.Line(head.trade, head.item, "WH-1", X.FLOOR, first["levels"][0], 3.0, "ea", head.set_label, "M-100.00", "", "", "")
            tk = nq.apply(tk._replace(lines=[*[ln for ln in tk.lines if ln.tag != "WH-1"], old]), m, a)
            self.assertEqual([(ln.level, ln.qty) for ln in tk.lines if ln.tag == "WH-1"], [(second["levels"][0], float(len(two["105"])))], qty)
            self.assertEqual(any(f"a person counted {len(two['105'])} on the plans" in ln.reason for ln in tk.refused), qty == "9")

    def test_the_schedules_number_confirms_only_a_sum_with_each_floor_once(self):
        three = SPOTS["100"]
        bld = lambda tk: [(ln.scope, ln.qty) for ln in tk.lines if ln.tag == "WH-1"]  # noqa: E731
        m, tk, _a = self.go((self.DUCT, self.PIPE), (three, three), qty="3")
        self.assertEqual((m["units"], bld(tk)), ([], [("Floor", 3.0), ("Building", 3.0)]), "one of the two sheets is counted, and the schedule agrees")
        m, tk, _a = self.go((self.DUCT, self.PIPE), (three, three), qty="6", say=())
        self.assertEqual((len(m["units"]), [q for s, q in bld(tk) if s == "Building"]), (1, []), "3 and 3 are not the schedule's 6")
        row = next(r for r in plain(tk).rows if "WH-1" in r.what)
        self.assertEqual((row.qty, row.checked), (None, False))
        for piece, some, qty in (("ENLARGED FIRST FLOOR HVAC PLAN", three[:1], "4"), (self.PIPE, three[:2], "5"), ("FIRST FLOOR HVAC PLAN - EAST", three, "6")):
            m, tk, _a = self.go((self.DUCT, piece), (three, some), qty=qty)
            self.assertEqual((m["units"], bld(tk)), ([], []), piece)
            (left,) = [x["what"] for x in PL.summary(plain(tk))["left_out"] if "WH-1" in x["what"]]
            self.assertIn("the app has floor 1 on sheets M-100.00 and M-105.00", left)
            self.assertIn(f"the schedule says {qty}", left)
        m, tk, _a = self.go((self.DUCT, "SECOND FLOOR HVAC PIPING PLAN"), (three, three), qty="6")
        self.assertIn(("Building", 6.0), bld(tk), "two floors are two floors")

    def test_two_wings_laid_out_alike_are_never_taken_for_one(self):
        """Equal places are no proof that two sheets show the same things: only a duct plan and a piping plan of one floor are"""
        three = SPOTS["100"]
        for a, b in (("SECOND FLOOR HVAC PLAN",) * 2, (self.DUCT,) * 2, ("SECOND FLOOR HVAC PLAN", "SECOND FLOOR MECHANICAL PLAN"),
                     ("SECOND FLOOR HVAC PLAN", "SECOND FLOOR HVAC DUCT PLAN"), ("SECOND FLOOR DUCT AND PIPING PLAN", "SECOND FLOOR PIPING PLAN"),
                     ("SECOND FLOOR DUCT PLAN - EAST", "SECOND FLOOR PIPING PLAN - WEST")):
            for other in (three, [(x + 90, y + 30) for x, y in three]):
                for qty in ("3", "6", "7", ""):
                    m, tk, _a = self.go((a, b), (three, other), qty=qty)
                    self.assertEqual((m["units"], [(ln.scope, ln.qty) for ln in tk.lines if ln.tag == "WH-1"]), ([], []), (a, b, qty))
                    self.assertTrue(any("M-100.00 and M-105.00" in ln.reason and "their numbers are not added" in ln.reason for ln in tk.refused), (a, b, qty))
                    if qty:
                        self.assertTrue(any(f"schedule says {qty}" in ln.reason for ln in tk.refused), (a, b, qty))

    def test_a_typical_plan_and_a_floors_own_plan_are_not_added(self):
        for qty in ("3", "6", "12", "15", ""):
            m, tk, _a = self.go(("2ND TO 5TH FLOOR HVAC PLAN", "3RD FLOOR HVAC PLAN"), (SPOTS["100"],) * 2, qty=qty)
            self.assertEqual((m["units"], [ln for ln in tk.lines if ln.tag == "WH-1"]), ([], []), qty)

    def test_no_schedule_number_and_the_answers_in_the_chat_give_no_doubled_number_either(self):
        three = SPOTS["100"]
        for qty in ("", "4"):
            with patch.dict(TITLES, {"100": self.DUCT, "105": "ENLARGED FIRST FLOOR HVAC PLAN"}):
                recs = world(qty, spots={"100": three, "105": three[:1]})
            self.assertEqual([ln for ln in X.build(copy.deepcopy(recs), [], {}).lines if ln.tag == "WH-1"], [])
            self.assertFalse(S.answer_is_grounded("There are 4 WH-1 wall heaters in the building.", recs, intent="count", sources=[])[0], qty)

    def test_a_sheet_that_names_no_floor_is_no_other_floor_beside_a_sheet_with_no_plan_of_its_own(self):
        from lib import plan_floor_once as F
        def row(page, title, arch):
            return {"page_id": f"p{page}", "file_id": "f", "page_number": page, "sheet_number": f"M-{page}", "sheet_title": title,
                    "bbox": [9, 9, 19, 19], "payload": {"arch": {"sheet_number": arch} if arch else {}}}
        ground, pipes = row(100, "HVAC DUCT PLAN", "A-100"), row(105, "1ST FLOOR PIPING PLAN", "")
        self.assertIn("cannot tell which floor sheet M-100 shows", F.not_once([ground, pipes])[0])
        self.assertEqual(F.not_once([ground, row(105, "2ND FLOOR HVAC PLAN", "A-101")])[0], "", "each goes with a plan of its own")

    def test_doors_of_a_floor_on_two_plans_are_not_added(self):
        def door(n, page, title, x, **more):
            return {"glyph_status": "resolved", "label": "A", "page_id": f"p{page}", "file_id": "f", "page_number": page, "sheet_number": f"A-{page}",
                    "sheet_title": title, "bbox": [x, 100, x + 9, 109], "ordinal": n, "payload": {"kind": S.OPENING, "family": "DOOR SCHEDULE", **more}}
        def fam(rows, qty):
            rows, again = S._each_floor_once(rows)
            f = S.GlyphFamily("DOOR SCHEDULE", ["A"], rows, None, {"A": qty}, None, again)
            return S._qty_check(f, ["A"], S._resolved_n(f, ["A"]))[0], S._resolved_n(f, ["A"]), S._not_once(f, ["A"])[0]
        one = [door(i, 101, "FIRST FLOOR PLAN", x) for i, x in enumerate((100, 300, 600))]
        self.assertEqual(fam(one + [door(9, 201, "FIRST FLOOR PLAN", 800)], "4")[0], "twice")
        for qty in ("3", "6"):
            self.assertEqual(fam(one + [door(9 + i, 201, "FIRST FLOOR PLAN", x) for i, x in enumerate((100, 300, 600))], qty)[0], "twice", "two alike wings, or one floor twice")
        self.assertEqual(fam(one + [door(9, 201, "SECOND FLOOR PLAN", 800)], "4"), ("agrees", 4, ""))
        two = [dict(r, sheet_title="FIRST AND SECOND FLOOR PLANS", sheet_number=f"A-101 [level {n}]") for n in (1, 2) for r in one]
        self.assertEqual(fam(two, "6"), ("agrees", 6, ""), "two drawings of one sheet, a floor each")

    def refused(self, titles, spots, said_in):
        m, tk, _a = self.go(titles, spots, qty="9")
        self.assertEqual([p["sheet_number"] for p in plans(m) if "FIRST" in str(p["sheet_title"])], [])
        self.assertEqual([ln for ln in tk.lines if ln.tag == "WH-1" and "a person" in ln.check], [])
        (why,) = [ln.reason for ln in tk.refused if ln.tag == "WH-1"]
        self.assertIn(said_in, why)
        self.assertTrue(nq.is_own(why))

    def test_two_sheets_of_a_floor_that_differ_are_not_asked_and_not_added(self):
        three = SPOTS["100"]
        why = "the app has floor 1 on sheets M-100.00 and M-105.00, and it cannot tell that they show the same ones"
        self.refused((self.DUCT, self.PIPE), (three, three[:2]), why)
        self.refused((self.DUCT, self.PIPE), (three, [(700, 600), (100, 640), (640, 90)]), why)       # as many, at other places

    def test_an_enlarged_plan_or_a_part_beside_the_whole_plan_is_not_asked_and_not_added(self):
        three = SPOTS["100"]
        for piece in ("ENLARGED FIRST FLOOR HVAC PLAN", "FIRST FLOOR HVAC PART PLAN", "FIRST FLOOR HVAC PLAN - EAST"):
            self.refused((self.DUCT, piece), (three, three[:1]), "their numbers are not added")
            self.refused((self.DUCT, piece), (three, three), "their numbers are not added")           # (two halves may have as many each)

    def test_a_sheet_whose_floor_is_not_known_adds_up_with_nothing(self):
        p = lambda n, levels, **kw: {"file_id": "f", "file_hash": "h", "file_name": "M.pdf", "page_number": n, "page_id": f"p{n}", "sheet_number": f"M-{n}",  # noqa: E731
                                     "sheet_title": "1ST FLOOR HVAC PLAN", "boxes": [[10, 10, 20, 20]], "levels": levels, "sure": True, **kw}
        it = {"source": nq.EQUIPMENT, "track": "filed", "set_label": "S", "trade": "Equipment", "item": FAM, "mark": "WH-1", "noun": "WH-1", "found": 2, "says": 2,
              "base": "b", "against": "the schedule says 2", "scope": "building", "pages": [p(1, ["Floor 1"]), p(2, ["MECHANICAL PLAN"], sure=False)]}
        m = nq.questions([it], PID)
        self.assertEqual([p["sheet_number"] for p in plans(m)], ["M-1"])
        old = X.Line("Equipment", FAM, "WH-1", "Building", "", None, "ea", "S", "", "", "", "", "they disagree")
        tk = nq.apply(X.build([], [], {})._replace(lines=[], refused=[old]), m, said(m, {}, m["units"][0], "yes"))
        self.assertEqual([(ln.level, ln.qty) for ln in tk.lines], [("Floor 1", 1.0)])
        self.assertTrue(any("cannot tell which floor sheet M-2 shows" in ln.reason and not ln.counted for ln in tk.refused), tk.refused)
        typical = nq.questions([{**it, "pages": [p(1, ["Floor 5", "Floor 6"], sheet_title="5TH, 6TH FLOOR DUCT PLAN"), p(2, ["Floor 6", "Floor 7"], sheet_title="6TH, 7TH FLOOR PIPING PLAN")]}], PID)
        self.assertEqual([p["levels"] for p in plans(typical)], [["Floor 5", "Floor 6"], ["Floor 7"]], "the floor both stand for is counted once")

    def test_an_answer_given_before_a_second_sheet_of_the_floor_came_is_not_added_to_it(self):
        three = SPOTS["100"]
        with patch.dict(TITLES, {"100": self.DUCT, "105": "SECOND FLOOR HVAC PLAN"}):
            before = model(world("9", spots={"100": three, "105": three}))
        a = all_yes(before)
        self.assertEqual(len(next(iter(a.values()))["pages"]), 2)
        for spots, want in ((three, [3.0]), (three[:2], [])):                                       # the second sheet is read again as the first floor's piping
            with patch.dict(TITLES, {"100": self.DUCT, "105": self.PIPE}):
                recs = world("9", spots={"100": three, "105": spots})
            tk = nq.apply(X.build(copy.deepcopy(recs), [], {}), model(recs), a)
            self.assertEqual([ln.qty for ln in tk.lines if ln.tag == "WH-1" and "a person" in ln.check], want)

    def test_an_answer_for_one_floor_is_asked_again_when_the_plan_is_read_as_more_floors(self):
        def of(levels):
            return nq.questions([{"source": nq.PLUMBING, "track": "filed", "set_label": "S", "trade": "Plumbing", "item": "kitchen sink (KS)", "mark": "KS",
                                  "noun": "kitchen sink", "found": 2 * len(levels), "says": None, "base": "", "against": "", "scope": "building", "whys": [],
                                  "pages": [{"file_id": "f", "file_hash": "h", "file_name": "P.pdf", "page_number": 1, "page_id": "p", "sheet_number": "P-102",
                                             "sheet_title": "t", "boxes": [[10, 10, 20, 20], [50, 50, 60, 60]], "levels": levels}]}], PID)
        one, more = of(["2nd floor"]), of(["2nd floor", "3rd floor", "4th floor"])
        a = said(one, {}, one["units"][0], "yes")
        self.assertEqual(nq.state(of(["Floor 2"])["units"][0], a), ("yes", False), "the same floor in other words")
        self.assertEqual(nq.state(more["units"][0], a), (None, True))


# ── what an answer does ────────────────────────────────────────────────────

class WhatAnAnswerDoes(unittest.TestCase):
    def setUp(self):
        self.recs = world("7")
        self.m = model(self.recs)
        (self.u,) = self.m["units"]
        self.one, self.roof = self.u["pages"]

    def tk(self, answers, recs=None, m=None):
        return nq.apply(X.build(recs or self.recs), m or self.m, answers)

    def test_with_no_answer_no_number_is_given_and_it_says_questions_are_open(self):
        tk = self.tk({})
        self.assertEqual([l for l in tk.lines if l.tag == "WH-1" and l.scope == X.BUILDING], [])
        what = [n.what for n in plain(tk).not_checked if "WH-1" in n.what]
        self.assertEqual(what, ["WH-1: we found 5 on the plans but the schedule says 7, so no number is given. A question about it is open (2 plans)"])

    def test_a_yes_on_every_plan_is_the_number_and_the_schedule_stays_listed(self):
        q = nq.person_question(self.u, {})
        self.assertEqual((q["question"], [p["sheet"] for p in q["plans"]]), ("Does every WH-1 on this plan have a ring?", ["M-100.00"]))
        a = said(self.m, {}, self.u, "yes")
        self.assertEqual([p["sheet"] for p in nq.person_question(self.u, a)["plans"]], ["M-105.00"], "then the plans nobody has looked at")
        part = self.tk(a)
        self.assertTrue(any("A person counted 3 on" in l.reason and "A question about it is open" in l.reason for l in part.refused), part.refused)
        tk = self.tk(said(self.m, a, self.u, "yes"))
        p = plain(tk)
        row = next(r for r in p.rows if "WH-1" in r.what)
        self.assertEqual(row.qty, 5)
        self.assertIn("confirmed by a person", " ".join(l.check for l in tk.lines if l.tag == "WH-1"))
        self.assertFalse(any("WH-1" in n.what and n.kind == "gap" for n in p.not_checked), p.not_checked)
        flags = [l for l in tk.refused if l.tag == "WH-1"]
        self.assertEqual([(l.counted, l.reason) for l in flags],
                         [(True, "WH-1: a person counted 5 on the plans, but the schedule says 7. Check with the engineer")])
        self.assertTrue(any("the schedule says 7" in x["what"] for x in PL.summary(p)["to_check"]), PL.summary(p)["to_check"])

    def test_a_no_with_places_moves_the_rings_and_only_a_yes_on_the_new_picture_counts(self):
        before = nq.geometry_hash(self.u, {})
        a = said(self.m, {}, self.u, "no", [(700, 400), (212, 204)])                    # one missing, one ring that is not one
        self.assertEqual(nq.state(self.u, a), (None, False))
        self.assertNotEqual(nq.geometry_hash(self.u, a), before)
        self.assertEqual(sorted(r["by"] for r in nq.rings(self.u, a)), ["app", "app", "off", "person"])
        self.assertEqual(nq.ring_count(self.u, a), 3)
        self.assertEqual([l for l in self.tk(a).lines if l.tag == "WH-1" and "a person" in l.check], [])
        a = said(self.m, a, self.u, "no", [(212, 204)])                                   # tapped again: it goes back on
        self.assertEqual(nq.ring_count(self.u, a), 4)
        a = all_yes(self.m, a)
        self.assertEqual(sum(l.qty for l in self.tk(a).lines if l.tag == "WH-1" and l.scope == X.FLOOR), 6)

    def test_a_number_that_becomes_the_schedules_is_no_disagreement_any_more(self):
        a = all_yes(self.m, said(self.m, {}, self.u, "no", [(700, 400), (700, 600)]))
        tk = self.tk(a)
        self.assertEqual([l for l in tk.refused if l.tag == "WH-1"], [])
        self.assertEqual(next(r for r in plain(tk).rows if "WH-1" in r.what).qty, 7)

    def test_a_no_with_no_place_and_a_not_sure_give_no_number(self):
        a = said(self.m, {}, self.u, "no")
        self.assertEqual(nq.state(self.u, a)[0], "no")
        self.assertEqual(nq.state(self.u, said(self.m, {}, self.u, "not_sure"))[0], "not_sure")
        tk = self.tk(a)
        (l,) = [l for l in tk.refused if l.tag == "WH-1"]
        self.assertIn("A person said that not every one is counted on 1 plan", l.reason)
        self.assertIn("A question about it is open", l.reason)
        self.assertEqual([x for x in tk.lines if x.tag == "WH-1" and x.scope == X.BUILDING], [])

    def test_an_answer_about_places_that_changed_is_asked_again_and_not_used(self):
        a = all_yes(self.m)
        moved = world("7", spots={"100": SPOTS["100"][:2] + [(260, 520)], "105": SPOTS["105"]})
        m = model(moved)
        self.assertEqual([u["id"] for u in m["units"]], [u["id"] for u in self.m["units"]])
        (u,) = m["units"]
        self.assertEqual((nq.state(u, a), [p["sheet_number"] for p in nq.shown(u, a)]), ((None, True), ["M-100.00"]), "only the plan that changed")
        self.assertIn("The drawings changed since this was answered", nq.person_question(u, a)["help"])
        self.assertTrue(any("A question about it is open" in l.reason for l in self.tk(a, moved, m).refused))

    def test_a_yes_for_one_file_says_nothing_about_the_other_sets_file(self):
        recs = world("7", ("filed", "post_co"), owner_file="f-new")
        only = model([r for r in recs if (r.get("payload") or {}).get("track", r.get("track")) == "filed"])
        a, m = all_yes(only), model(recs)
        self.assertEqual({t for p in nq.shown(m["units"][0], a) for t in p["tracks"]}, {"post_co"})
        tk = self.tk(a, recs, m)
        self.assertEqual({l.set_label for l in tk.lines if "a person" in l.check}, {"the filed set"})
        self.assertTrue(any(l.set_label == T.LABEL and not l.counted and "open" in l.reason for l in tk.refused))

    def test_the_answers_are_in_the_registry_the_stored_takeoff_is_kept_against(self):
        self.assertIn(nq.COLLECTION, plan_answers.ANSWER_COLLECTIONS)

    def test_the_picture_numbers_every_ring_and_shows_the_whole_plan(self):
        page = open_made(1)
        try:
            a = said(self.m, {}, self.u, "no", [(700, 400), (212, 204)])
            png, w, h, clip = nq.render(page, self.u, a, width_px=1200)
        finally:
            page.close()
        self.assertTrue(png.startswith(b"\x89PNG") and w >= 1100)
        for x, y in SPOTS["100"]:
            self.assertTrue(clip[0] <= x <= clip[2] and clip[1] <= y <= clip[3])


class Plumbing(unittest.TestCase):
    def rows(self):
        pages = [{**P.pagedict("P-301.00", "PLUMBING FLOOR PLANS", 1), "file_hash": "p" * 32},
                 {**P.pagedict("P-302.00", "PLUMBING FLOOR PLANS", 3), "file_hash": "p" * 32},
                 P.pagedict("A-101.00", "PROPOSED FLOOR PLANS", 2)]
        rows = P._pf().run_track("filed", pages, lambda p: {
            "P-301.00": P.plan([("PLUMBING 1ST FLOOR PLAN", 1500, {"WC": 2, "KS": 3}, 300)]),
            "P-302.00": P.plan([("PLUMBING 2ND&3RD FLOOR PLANS", 1500, {"WC": 5, "KS": 4}, 300)]),
            "A-101.00": P.plan([("PROPOSED 1ST FLOOR PLAN", 1500, {"BATHROOM": 2, "KITCHEN": 2}, 300),
                                ("PROPOSED 2ND&3RD FLOOR PLANS", 700, {"BATHROOM": 5}, 300)])}[p["sheet_number"]])
        for r in rows:
            r["project_id"] = PID
        return rows

    def test_a_mark_nothing_confirms_is_asked_and_a_yes_counts_each_floor_of_a_typical_plan(self):
        rows = self.rows()
        m = nq.questions(nq.plumbing_items(rows, {}), PID)
        self.assertEqual([(u["kind"], p["sheet_number"], len(p["places"]), p["levels"]) for u in m["units"] for p in u["pages"]],
                         [("KS", "P-302.00", 4, ["2nd floor", "3rd floor"]), ("KS", "P-301.00", 3, ["1st floor"])])
        q = nq.person_question(m["units"][0], {})
        self.assertEqual(q["question"], "Does every kitchen sink on this plan have a ring?")
        self.assertIn("The drawing writes KS beside them", q["help"])
        a = all_yes(m)
        tk = nq.apply(X.build([], plumbing_rows=rows), m, a)
        self.assertEqual({(l.level, l.qty) for l in tk.lines if l.tag == "KS"}, {("1st floor", 3.0), ("2nd floor", 4.0), ("3rd floor", 4.0)})
        row = next(r for r in plain(tk).rows if "KS" in r.what)
        self.assertEqual(row.qty, 11)
        flag = [l.reason for l in tk.refused if l.tag == "KS"]
        self.assertEqual(len(flag), 1)
        self.assertIn("the architect's plans print 2 KITCHEN labels on floor 1", flag[0])

    def test_a_sheet_with_several_plans_is_not_asked_about_and_says_so(self):
        page = {**P.pagedict("P-301.00", "PLUMBING FLOOR PLANS", 1), "file_hash": "p" * 32}
        rows = P._pf().run_track("filed", [page], lambda p: P.plan([("PLUMBING 1ST FLOOR PLAN", 1500, {"KS": 3}, 300),
                                                                    ("PLUMBING 2ND FLOOR PLAN", 700, {"KS": 4}, 300)]))
        for r in rows:
            r["project_id"] = PID
        m = nq.questions(nq.plumbing_items(rows, {}), PID)
        self.assertEqual(m["units"], [])
        tk = nq.apply(X.build([], plumbing_rows=rows), m, {})
        self.assertTrue(all("Not asked: one sheet shows several plans" in l.reason for l in tk.refused if l.tag == "KS"))
        self.assertTrue(any(l.tag == "KS" for l in tk.refused))
        recs = world("7")
        for r in recs:
            if r.get("sheet_number") == "M-100.00":
                r["sheet_title"] = "FIRST FLOOR & SECOND FLOOR HVAC PLANS"
        self.assertEqual(model(recs)["units"], [])

    def test_two_drawings_of_a_floor_with_as_many_tags_at_other_places_are_not_one_drawing(self):
        PF = P._pf()

        def lc(second, title="PLUMBING 1ST FLOOR PLAN"):
            d = lambda xs, t, at: {"levels": ["1"], "title": t, "at": at, "marks": {"KS": len(xs)}, "tags": [{"mark": "KS", "box": [x, 9, x + 9, 18]} for x in xs]}  # noqa: E731
            return PF._level_counts([d((100, 400), "PLUMBING 1ST FLOOR PLAN", (250, 900)), d(second, title, (1250, 900))], ["KS"])["1"]["KS"]
        self.assertEqual((lc((1100, 1400))["n"], lc((1100, 1400))["conflict"]), (2, False), "the floor drawn twice on one sheet")
        self.assertEqual((lc((1200, 1700))["n"], lc((1200, 1700))["conflict"]), (None, True))

    def test_a_heater_on_a_floor_drawn_twice_is_not_what_the_schedule_says_of_one(self):
        PF = P._pf()
        d = lambda x0, at: {"levels": ["1"], "title": "PLUMBING 1ST FLOOR PLAN", "at": at, "page": {"sheet_number": "P-101.00"}, "sheet": "P-101.00",  # noqa: E731
                            "marks": {"DWH1": 2}, "tags": [{"mark": "DWH1", "printed": "DWH-1", "box": [x, 9, x + 9, 18]} for x in (x0, x0 + 300)]}
        sched = {"tags": {"DWH-1": 2}, "rows": {}}
        mark = PF.norm_mark("DWH-1")
        def rows(ds):
            for e in ds:
                e["marks"] = {mark: 2}
                e["tags"] = [dict(t, mark=mark) for t in e["tags"]]
            return [(r["status"], r.get("count")) for r in PF._heater_rows({}, sched, None, ds, [])]
        self.assertEqual(rows([d(100, (250, 900))]), [("counted", 2)])
        self.assertEqual(rows([d(100, (250, 900)), d(1100, (1250, 900))]), [("refused", None)], "two wings of 2, or one floor drawn twice")

    def test_a_reading_from_before_holds_no_places_and_asks_nothing(self):
        rows = self.rows()
        for r in rows:
            (r.get("evidence") or {}).pop("ask", None)
        self.assertEqual(nq.plumbing_items(rows, {}), [])


# ── through the real app ───────────────────────────────────────────────────

def _made_pdf():
    doc = fitz.open()
    for level in ("100", "105"):
        p = doc.new_page(width=1000, height=700)
        p.draw_rect(fitz.Rect(60, 60, 800, 660))
        for x, y in SPOTS[level]:
            p.insert_text((x, y + 7), "WH-1", fontsize=9)
    path = os.path.join(tempfile.mkdtemp(), "mech.pdf")
    doc.save(path)
    doc.close()
    return path


_PDF = _made_pdf()


def open_made(n):
    from lib.plan_page import open_page
    return open_page(_PDF, n)


ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"}, "pm_full": {"role": "pm", "pm_access": "full"},
         "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"},
         "pending_pm": {"role": "pm", "pm_access": "full", "account_status": "pending"},
         "stranger": {"role": "admin", "company_id": "co-other", "assigned_projects": []}}


class Harness:
    read = staticmethod(lambda *_a, **_k: None)              # the closer look at a place: no picture is read here

    def __init__(self, recs=None):
        self.db, self.recs = AsyncFakeDB(), recs or world("7")
        for pid, co in ((PROJ, CO), (OTHER, "co-other")):
            self.db.projects.docs.append({"_id": pid, "company_id": co, "name": "Tower", "status": "active", "is_deleted": False})
        self.users = {}
        for key, extra in ROLES.items():
            u = {"_id": ObjectId(), "email": f"{key}@c.test", "name": key, "full_name": key.title(), "company_id": CO,
                 "assigned_projects": [PID], "account_status": "approved", "is_deleted": False, "password": "x", **extra}
            self.db.users.docs.append(u)
            self.users[key] = u
        self.pages()

    def pages(self):
        seen = {(r["file_id"], r["page_number"], r["file_hash"], r["sheet_number"], r["sheet_title"]) for r in self.recs if r.get("record_type") == "glyph"}
        self.db.document_page_index.docs[:] = [{"_id": ObjectId(), "project_id": PID, "file_id": f, "page_number": n, "file_hash": h, "sheet_number": s,
                                                "sheet_title": t, "superseded_by": None} for f, n, h, s, t in sorted(seen)]

    def send(self, who, method, path, project=PROJ, **kw):
        async def glyphs(pid, subject="", **_k):
            return copy.deepcopy(self.recs) if str(pid) == PID else []

        async def key(pid, with_answers=True):
            return ""                                    # nothing is kept between two requests here

        async def items(pid):
            return [], {}, {}

        async def pdf(files, fid, fhash):
            return _PDF

        async def go():
            u = self.users[who]
            tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=u["company_id"])
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{project}/{path}", headers={"Authorization": f"Bearer {tok}"}, **kw)
        with patch.object(server, "db", self.db), patch.object(server, "_glyph_evidence", glyphs), patch.object(server, "_spot_pdf", pdf), \
                patch.object(server, "_takeoff_summary_fingerprint", key), patch.object(server, "_spot_current_items", items), \
                patch.object(nq, "read_tag", self.read):
            return asyncio.run(go())

    def questions(self, who="admin"):
        r = self.send(who, "GET", "column-questions")
        assert r.status_code == 200, r.text[:300]
        return r.json()["questions"]

    def answer(self, q, answer, who="admin", **more):
        body = {"answer": answer, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"],
                "plans": [p["key"] for p in q["plans"]], **more}
        return self.send(who, "POST", f"column-questions/{q['id']}/answer", json=body)

    @property
    def stored(self):
        return self.db["plan_count_answers"].docs


class ThroughTheApp(unittest.TestCase):
    def test_admin_and_pm_see_the_picture_and_answer(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            h = Harness()
            qs = h.questions(who)
            self.assertEqual([(q["kind"], q["number"], q["of"], q["answer"]) for q in qs], [("count_ringed", 1, 1, None)])
            pic = h.send(who, "GET", f"column-questions/{qs[0]['id']}/crop")
            self.assertEqual((pic.status_code, pic.json()["geometry_hash"]), (200, qs[0]["geometry_hash"]))
            r = h.answer(qs[0], "yes", who)
            self.assertEqual(r.status_code, 200, r.text[:300])
            self.assertIn(f"answered by {who.title()}", r.json()["provenance"])
            self.assertTrue(r.json()["again"], "the other plans are next")
            (last,) = h.questions(who)
            self.assertEqual((last["answer"], [p["sheet"] for p in last["plans"]]), (None, ["M-105.00"]))
            r = h.answer(last, "yes", who)
            self.assertEqual((r.status_code, r.json()["again"], [q["answer"] for q in h.questions(who)]), (200, False, ["yes"]))

    def test_a_place_nothing_names_is_read_and_looked_for_on_the_other_plans(self):
        h = Harness()
        (q,) = h.questions()
        seen = []

        def read(page, x, y, marks, near=nq.BESIDE):
            seen.append((round(x), round(y)))
            return "WH-1", x, y
        h.read = read
        with patch.object(nq, "is_counted", lambda *_a: False):
            r = h.answer(q, "no", taps=[{"x": 0.9, "y": 0.9}], plan=q["plans"][0]["key"])
            self.assertEqual((r.status_code, r.json()["again"]), (200, True), r.text[:300])
            (q,) = h.questions()
            r = h.answer(q, "yes")
            self.assertEqual((r.status_code, r.json()["again"]), (200, True), r.text[:300])
        self.assertEqual(len(set(seen)), 1, "the same place on the other plan")
        (q,) = h.questions()
        self.assertEqual([(p["sheet"], p["new"]) for p in q["plans"]], [("M-105.00", 1)])
        self.assertIn("We found the same miss", q["question"] + q["help"])

    def test_a_superintendent_a_cp_a_pending_account_and_another_company_are_refused_everywhere(self):
        h = Harness()
        qid = h.questions()[0]["id"]
        for who in ("superintendent", "cp", "pending_pm", "stranger"):
            for method, path, kw in (("GET", "column-questions", {}), ("GET", f"column-questions/{qid}/crop", {}),
                                     ("POST", f"column-questions/{qid}/answer", {"json": {"answer": "yes", "geometry_hash": "x"}})):
                r = h.send(who, method, path, **kw)
                self.assertIn(r.status_code, (403, 404), (who, method, path, r.status_code))
        self.assertEqual(h.stored, [])
        # another project's own admin, asking there for this project's question
        self.assertEqual(h.send("stranger", "GET", f"column-questions/{qid}/crop", project=OTHER).status_code, 404)
        r = h.send("stranger", "POST", f"column-questions/{qid}/answer", project=OTHER, json={"answer": "yes", "geometry_hash": "x"})
        self.assertEqual((r.status_code, h.stored), (409, []))

    def test_the_list_opens_without_them_while_they_are_put_together_and_the_next_one_has_them(self):
        import time
        h, begun, real = Harness(), [], server._count_model_of

        def slow(*a):
            begun.append(1)
            time.sleep(0.4)
            return real(*a)

        async def key(pid, with_answers=True):
            return "k"

        async def go():
            async def glyphs(pid, subject="", **_k):
                return copy.deepcopy(h.recs)
            u = h.users["admin"]
            tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=u["company_id"])
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t",
                                         headers={"Authorization": f"Bearer {tok}"}) as c:
                url = f"/api/projects/{PROJ}/column-questions"
                with patch.object(server, "db", h.db), patch.object(server, "_glyph_evidence", glyphs), patch.object(server, "_count_model_of", slow), \
                        patch.object(server, "_takeoff_summary_fingerprint", key), patch.object(server, "COUNT_LIST_WAIT_S", 0.05):
                    a, b = (await c.get(url)).json(), (await c.get(url)).json()
                    await server._warm_count_questions(PID)
                    return a, b, (await c.get(url)).json()
        server._COUNT_MODELS.clear()
        self.addCleanup(server._COUNT_MODELS.clear)
        a, b, c = asyncio.run(go())
        self.assertEqual([(x["questions"], x.get("coming")) for x in (a, b)], [([], True)] * 2)
        self.assertEqual((len(c["questions"]), "coming" in c, len(begun)), (1, False, 1), "built once, for everybody who asked")

    def test_when_they_cannot_be_built_the_column_questions_come_and_it_says_so(self):
        h = Harness()
        qid = h.questions()[0]["id"]

        async def columns(pid):
            return {"answers": {}, "units": [{"id": "col_1"}]}

        def broken(*_a):
            raise RuntimeError("x")
        with patch.object(server, "_count_model_of", broken), patch.object(server, "_column_inputs", columns), \
                patch("lib.plan_column_questions.person_question", lambda u, *_a: {"id": u["id"], "answer": None}):
            r = h.send("admin", "GET", "column-questions")
            self.assertEqual((r.status_code, len(r.json()["questions"])), (200, 1), r.text[:300])
            self.assertIn("could not be checked just now", r.json()["unchecked"])
            self.assertEqual(h.send("admin", "GET", f"column-questions/{qid}/crop").status_code, 503)
            self.assertEqual(h.send("admin", "POST", f"column-questions/{qid}/answer", json={"answer": "yes", "geometry_hash": "x"}).status_code, 503)
        self.assertNotIn("unchecked", h.send("admin", "GET", "column-questions").json())

    def test_the_end_of_a_reading_builds_them(self):
        seen = []

        async def one(pid, *a, **k):
            seen.append(pid)
            return {}
        with patch.object(server, "_takeoff_summary_for", one), patch.object(server, "_count_model_now", one):
            asyncio.run(server._warm_takeoff_summary(PID))
        self.assertEqual(seen, [PID, PID])

    def test_the_picture_says_how_wide_its_smallest_ring_is_and_a_finger_beside_a_small_ring_hits_it(self):
        (u,) = nq.questions([{**WhatIsAsked()._items({"A-1": [2]})[0], "pages": [{"file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "M-1", "levels": ["Floor 1"],
                                                                                  "boxes": [[100, 100, 104, 104], [118, 100, 122, 104]]}]}], PID)["units"]
        self.assertEqual(nq.ring_share(u, {}, 1800.0), 0.01)
        self.assertEqual(nq.tapped(u, {}, [(102, 113)]), ([{"x": 102.0, "y": 113.0}], []))
        self.assertEqual(nq.tapped(u, {}, [(102, 113)], reach=nq.REACH * 2400), ([], [[102.0, 102.0]]))
        r = Harness()
        q = r.questions()[0]
        self.assertGreater(r.send("admin", "GET", f"column-questions/{q['id']}/crop").json()["ring"], 0)

    def test_places_tapped_come_back_as_rings_and_an_old_screen_is_refused(self):
        h = Harness()
        q = h.questions()[0]
        r = h.answer(q, "no", taps=[{"x": 0.5, "y": 0.9}])
        self.assertEqual((r.status_code, r.json()["again"]), (200, True), r.text[:300])
        now = h.questions()[0]
        self.assertEqual((now["id"], now["answer"], now["rings"]), (q["id"], None, 4))
        self.assertNotEqual(now["geometry_hash"], q["geometry_hash"])
        self.assertEqual(h.answer(q, "yes", "pm_full").status_code, 409)                  # it saw three rings
        self.assertEqual(h.answer(now, "yes").status_code, 200)
        self.assertEqual((len(h.stored), h.stored[0]["answer"], len(h.stored[0]["pages"][0]["points"])), (1, "yes", 1))

    def test_an_answer_can_be_changed_and_taken_back(self):
        h = Harness()
        h.answer(h.questions()[0], "yes")
        self.assertEqual(h.answer(h.questions()[0], "not_sure").status_code, 200)
        self.assertEqual((h.questions()[0]["answer"], len(h.stored), h.stored[0]["rev"]), ("not_sure", 1, 2))

    def test_the_same_press_sent_twice_is_saved_once_and_two_people_do_not_overwrite_each_other(self):
        h = Harness()
        q = h.questions()[0]
        self.assertEqual([h.answer(q, "yes").status_code, h.answer(q, "yes").status_code], [200, 200])
        self.assertEqual(h.stored[0]["rev"], 1)
        r = h.answer(q, "no", "pm_full")
        self.assertEqual(r.status_code, 409)
        self.assertIn("Admin answered this question since your screen loaded", r.text)

    def test_an_answer_to_drawings_that_changed_is_refused_and_an_old_one_is_asked_again(self):
        h = Harness()
        q = h.questions()[0]
        h.answer(q, "yes")
        h.recs = world("7", spots={"100": SPOTS["100"][:2], "105": SPOTS["105"]})
        h.pages()
        self.assertEqual(h.answer(q, "yes").status_code, 409)
        now = h.questions()[0]
        self.assertEqual((now["answer"], now["stale"]), (None, True))
        self.assertEqual(h.answer(now, "yes").status_code, 200)

    def test_two_sets_with_their_own_files_are_answered_apart(self):
        h = Harness(world("7", ("filed", "post_co"), owner_file="f-new"))
        (q,) = h.questions()
        h.answer(q, "yes")
        (q,) = h.questions()
        self.assertEqual((q["answer"], len(q["plans"])), (None, 3))
        self.assertTrue(any(T.LABEL in p["name"] for p in q["plans"]), "each plan says whose set it is of")
        self.assertEqual(h.answer(q, "yes", plans=[p["key"] for p in q["plans"]][:2]).status_code, 409, "one of the plans was not up")
        old = h.answer(q, "yes", plans=None)
        self.assertEqual(old.status_code, 409, "an old screen")
        self.assertIn("Your answer was not saved. Close the app and open it again", old.json()["detail"]["message"], "words an installed app shows as they are")
        self.assertEqual(h.send("admin", "GET", f"column-questions/{q['id']}/crop", params={"plan": q["plans"][2]["key"]}).status_code, 200)
        self.assertEqual(h.send("admin", "GET", f"column-questions/{q['id']}/crop", params={"plan": "x"}).status_code, 404)
        self.assertEqual(h.answer(q, "yes").status_code, 200)
        self.assertEqual([q["answer"] for q in h.questions()], ["yes"])

    def test_a_bad_answer_is_refused(self):
        h = Harness()
        q = h.questions()[0]
        self.assertEqual(h.answer(q, "maybe").status_code, 422)
        self.assertEqual(h.answer(q, "no", taps=[{"x": 2, "y": 0.5}]).status_code, 422)
        self.assertEqual(h.stored, [])


if __name__ == "__main__":
    unittest.main()
