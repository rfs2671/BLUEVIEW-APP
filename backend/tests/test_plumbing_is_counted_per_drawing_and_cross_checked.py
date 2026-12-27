"""PLUMBING: fixtures per floor, water heaters, roof drains - counted from the plumbing plans' printed
tags, per DRAWING, each checked against a second, independent source (lib.plan_plumbing_fixtures).

  * a drawing's tags are the floors its printed title names; one drawing titled for several floors
    (a typical plan) is counted once per floor, labelled typical; two drawings of one floor under one
    title are counted once when they print the same, and state NEITHER when they differ;
  * a count is a figure only when a second source agrees: the architectural plans' BATHROOM labels
    floor by floor, the riser diagrams' tags in total, the water heater schedule's quantity, the drawn
    drain symbol; a riser sheet that disagrees states neither, and a count nothing backs is refused
    with both numbers;
  * W/D is never a fixture, and a numbered RD-1 is another lane's roof drain: never counted here;
  * a set that prints no fixture tag in its text is refused, never "zero fixtures";
  * the takeoff lists a counted row as a "Plumbing" floor line (per-floor columns on the plain page,
    the cross-check in its words) and a refused row under "What was left out" with the mark named.

Unit worlds are synthetic pages; the last class reads 588's drawings (skipped without them).
"""
from __future__ import annotations

import importlib
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.fixture_pdfs import require as require_pdf  # noqa: E402


def _pf():
    try:
        return importlib.import_module("lib.plan_plumbing_fixtures")
    except ImportError as e:  # pragma: no cover - the control
        raise AssertionError(f"lib.plan_plumbing_fixtures is missing: {e}")


# ── a synthetic page ───────────────────────────────────────────────────────

class Page:
    def __init__(self, words, drawings=(), width=2592.0, height=1728.0):
        self.directed_word_boxes = list(words)
        self.drawings = list(drawings)
        self.width, self.height = width, height


def W(text, x, y, w=None, h=8.0):
    """A word box: text, x0, top, x1, bottom, direction."""
    w = w if w is not None else 6.0 * len(text)
    return (text, x, y, x + w, y + h, "ltr")


def title(text, x, y):
    """A drawing's title: big print, one word at a time, along one row."""
    out, cx = [], x
    for t in text.split():
        out.append(W(t, cx, y, w=14.0 * len(t), h=16.0))
        cx += 14.0 * len(t) + 8
    return out


FILLER = [W("NOTE", 50 + 40 * i, 30, h=8.0) for i in range(30)]   # the sheet's small print: sets the median height


def plan(titles_and_tags):
    """[(title text, title y, {mark: how many}, x of the drawing)] -> a Page. Tags sit above their title."""
    words = list(FILLER)
    for text, ty, marks, x in titles_and_tags:
        words += title(text, x, ty)
        k = 0
        for mark, n in marks.items():
            for i in range(n):
                words.append(W(mark, x + 30 * (i % 20), ty - 100 - 30 * (k + i // 20)))
            k += 1
    return Page(words)


def pagedict(sheet, ttl, n=1):
    return {"sheet_number": sheet, "sheet_title": ttl, "file_id": "f1", "file_name": "PL.pdf", "page_number": n,
            "page_id": f"{sheet}-{n}"}


def run(pages, open_by_sheet):
    pf = _pf()
    return pf.run_track("filed", pages, lambda p: open_by_sheet[p["sheet_number"]])


def counted(rows, mark):
    return {r["level"]: r["count"] for r in rows if r["status"] == "counted" and r["mark"] == mark}


def refused(rows, mark):
    return [r for r in rows if r["status"] == "refused" and r["mark"] == mark]


class PerDrawing(unittest.TestCase):
    """Floors from each DRAWING's printed title, not from the sheet."""

    def test_one_sheet_two_drawings_each_counted_for_its_own_floors(self):
        # Legion P-301: "1ST FLOOR PLAN" under one drawing, "2ND&3RD FLOOR PLANS" under another, one sheet
        p = plan([("1ST FLOOR PLAN", 1500, {"WC": 4}, 300), ("2ND&3RD FLOOR PLANS", 700, {"WC": 6}, 300)])
        arch = plan([("PROPOSED 1ST FLOOR PLAN", 1500, {"BATHROOM": 4}, 300),
                     ("PROPOSED 2ND&3RD FLOOR PLANS", 700, {"BATHROOM": 6}, 300)])
        rows = run([pagedict("P-301.00", "PLUMBING 1ST - 3RD FLOOR PLANS"),
                    pagedict("A-101.00", "PROPOSED 1ST - 3RD FLOOR PLANS", 2)],
                   {"P-301.00": p, "A-101.00": arch})
        self.assertEqual(counted(rows, "WC"), {"1": 4, "2": 6, "3": 6})
        two = [r for r in rows if r["mark"] == "WC" and r["level"] in ("2", "3")]
        self.assertTrue(all(r["typical"] for r in two), "a typical plan says so")
        self.assertFalse([r for r in rows if r["mark"] == "WC" and r["level"] == "1" and r["typical"]])
        self.assertEqual(sum(r["count"] for r in rows if r["mark"] == "WC" and r["status"] == "counted"), 16,
                         "the 2nd and 3rd floors are each counted: 4 + 6 + 6")

    def test_a_tag_left_of_its_title_is_still_its_drawings(self):
        # a plumbing title sits mid-drawing: the tag to its left belongs to it (light fixtures' column rule dropped it)
        words = list(FILLER) + title("PLUMBING - 2ND FLOOR PLAN", 900, 1500) + [W("WC", 200, 1400), W("WC", 1200, 1400)]
        pf = _pf()
        got = pf.read_plan(Page(words))
        self.assertEqual([d["levels"] for d in got["drawings"]], [["2"]])
        self.assertEqual(got["drawings"][0]["marks"]["WC"], 2)
        self.assertFalse(got["orphans"])

    def test_a_note_that_says_see_a_floor_plan_is_not_a_title(self):
        words = list(FILLER) + [W("SEE", 100, 300), W("2ND", 130, 300), W("FLOOR", 170, 300), W("PLAN", 220, 300),
                                W("WC", 100, 200)]
        got = _pf().read_plan(Page(words))
        self.assertEqual(got["drawings"], [], "small print is no drawing title")
        self.assertEqual(sum(got["orphans"].values()), 1, "the tag has no drawing: it is not a floor's")

    def test_the_title_block_and_a_legend_row_are_not_the_plan(self):
        words = list(FILLER) + title("PLUMBING - 2ND FLOOR PLAN", 900, 1500) + [W("WC", 200, 1400)]
        # a legend row: a long rule above and below the word
        words += [W("LAV", 120, 60, h=10), W("LAVATORY", 145, 60, h=10)]
        got = _pf().read_plan(Page(words))
        self.assertEqual(got["drawings"][0]["marks"].get("LAV", 0), 0, "a legend row is not a fixture")
        self.assertEqual(got["drawings"][0]["marks"]["WC"], 1)


class ATagBetweenWallLines(unittest.TestCase):
    def test_a_tag_between_two_long_lines_with_no_text_beside_it_is_still_counted(self):
        # Baily P-305: 5 tags sat between the two lines of a wall and were taken for table rows
        words = list(FILLER) + title("PLUMBING - 2ND FLOOR PLAN", 900, 1500) + [W("WC", 200, 1400, h=10)]
        rules = [{"items": [("l", (100, 1399.5), (900, 1399.5))], "rect": (100, 1399.5, 900, 1399.5)},
                 {"items": [("l", (100, 1411.5), (900, 1411.5))], "rect": (100, 1411.5, 900, 1411.5)}]
        got = _pf().read_plan(Page(words, rules))
        self.assertEqual(got["drawings"][0]["marks"]["WC"], 1)


class SecondSource(unittest.TestCase):
    """A count is a figure only when a second source agrees."""

    def _world(self, wc_by_floor, bath_by_floor, extra_marks=None):
        pt, at, pages, by = [], [], [], {}
        for i, (fl, n) in enumerate(wc_by_floor.items()):
            marks = {"WC": n, "LAV": n}
            pt.append((f"PLUMBING - {fl} FLOOR PLAN", 1500 - 200 * i, marks, 300))
        for i, (fl, n) in enumerate(bath_by_floor.items()):
            at.append((f"PROPOSED {fl} FLOOR PLAN", 1500 - 200 * i, {"BATHROOM": n}, 300))
        by["P-301.00"], by["A-101.00"] = plan(pt), plan(at)
        pages = [pagedict("P-301.00", "PLUMBING - FLOOR PLANS"), pagedict("A-101.00", "PROPOSED FLOOR PLANS", 2)]
        return run(pages, by)

    def test_bathroom_labels_that_agree_confirm_the_count_floor_by_floor(self):
        rows = self._world({"1ST": 2, "2ND": 21}, {"1ST": 2, "2ND": 21})
        self.assertEqual(counted(rows, "WC"), {"1": 2, "2": 21})
        r = next(r for r in rows if r["mark"] == "WC" and r["level"] == "2")
        self.assertIn("BATHROOM", r["check"])
        self.assertIn("placement not proven", r["check"])
        self.assertIn("legend does not define WC", r["check"], "the basis is stated: WC is not defined in the legend")
        lav = next(r for r in rows if r["mark"] == "LAV")
        self.assertIn("defines LAV", lav["check"])

    def test_labels_that_differ_do_not_confirm_a_floor_and_name_both_numbers(self):
        rows = self._world({"1ST": 2, "2ND": 21}, {"1ST": 2, "2ND": 20})
        self.assertEqual(counted(rows, "WC"), {"1": 2}, "the floor whose labels agree is a figure, the other is not")
        bad = refused(rows, "WC")
        self.assertEqual(len(bad), 1)
        self.assertIn("21", bad[0]["refused"])
        self.assertIn("20", bad[0]["refused"])
        self.assertIsNone(bad[0].get("count"))

    def test_no_second_source_at_all_is_refused_not_counted(self):
        p = plan([("PLUMBING - 2ND FLOOR PLAN", 1500, {"KS": 15}, 300)])
        rows = run([pagedict("P-302.00", "PLUMBING - 2ND FLOOR PLAN")], {"P-302.00": p})
        self.assertEqual(counted(rows, "KS"), {})
        r = refused(rows, "KS")
        self.assertEqual(len(r), 1)
        self.assertIn("KS", r[0]["refused"])
        self.assertIn("15", r[0]["refused"])

    def _risers(self, riser_wc):
        p = plan([("PLUMBING 1ST FLOOR PLAN", 1500, {"WC": 10}, 300), ("PLUMBING 4TH FLOOR PLAN", 800, {"WC": 8}, 300)])
        pages = [pagedict("P-301.00", "PLUMBING 1ST - 4TH FLOOR PLANS")]
        by = {"P-301.00": p}
        for i, n in enumerate(riser_wc):
            s = f"P-50{i + 1}.00"
            pages.append(pagedict(s, "DOMESTIC WATER RISER DIAGRAM", 10 + i))
            by[s] = Page(list(FILLER) + [W("WC", 100 + 30 * k, 500) for k in range(n)])
        return run(pages, by)

    def test_risers_that_print_the_same_total_confirm_it(self):
        rows = self._risers([18, 18])
        self.assertEqual(counted(rows, "WC"), {"1": 10, "4": 8})
        self.assertIn("riser", next(r for r in rows if r["status"] == "counted")["check"])

    def test_a_riser_that_disagrees_states_neither(self):
        rows = self._risers([18, 17])
        self.assertEqual(counted(rows, "WC"), {})
        r = refused(rows, "WC")
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["scope"], "building")
        self.assertTrue("18" in r[0]["refused"] and "17" in r[0]["refused"])


class NotFixtures(unittest.TestCase):
    def test_a_washer_dryer_and_a_numbered_roof_drain_are_never_counted(self):
        p = plan([("PLUMBING - 2ND FLOOR PLAN", 1500, {"WC": 3, "W/D": 5, "RD-1": 2, "RD-2": 2}, 300)])
        arch = plan([("PROPOSED 2ND FLOOR PLAN", 1500, {"BATHROOM": 3}, 300)])
        rows = run([pagedict("P-302.00", "PLUMBING - 2ND FLOOR PLAN"), pagedict("A-102.00", "PROPOSED 2ND FLOOR PLAN", 2)],
                   {"P-302.00": p, "A-102.00": arch})
        marks = {r["mark"] for r in rows if r["status"] == "counted"}
        self.assertEqual(marks, {"WC"}, f"only the water closet is counted, got {marks}")
        self.assertIn("5 WD tags", " ".join(r["refused"] for r in refused(rows, "WD")), "the hook-ups are listed by name, not dropped")


class DrawnTwice(unittest.TestCase):
    """588 draws every floor twice under one title: not summed."""

    def _world(self, a, b):
        p = plan([("FIRST FLOOR PLUMBING PLAN", 1500, {"WC": a}, 300), ("FIRST FLOOR PLUMBING PLAN", 700, {"WC": b}, 300)])
        arch = plan([("PROPOSED 1ST FLOOR PLAN", 1500, {"BATHROOM": a}, 300)])
        return run([pagedict("A.4.1", "PLUMBING PLAN"), pagedict("A-101.00", "PROPOSED 1ST FLOOR PLAN", 2)],
                   {"A.4.1": p, "A-101.00": arch})

    def test_two_copies_that_print_the_same_are_counted_once(self):
        rows = self._world(4, 4)
        self.assertEqual(counted(rows, "WC"), {"1": 4}, "4, not 8")
        self.assertIn("2 times", next(r for r in rows if r["status"] == "counted")["check"])

    def test_two_copies_that_differ_state_neither(self):
        rows = self._world(4, 5)
        self.assertEqual(counted(rows, "WC"), {})
        r = refused(rows, "WC")
        self.assertTrue(r and "4 vs 5" in r[0]["refused"], [x.get("refused") for x in r])


class NothingPrinted(unittest.TestCase):
    def test_a_set_whose_plans_print_no_fixture_tag_is_refused_not_zero(self):
        p = plan([("FIRST FLOOR DOMESTIC WATER PLANS", 1500, {}, 300)])
        rows = run([pagedict("P-100.00", "FIRST FLOOR DOMESTIC WATER & GAS PLANS")], {"P-100.00": p})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "refused")
        self.assertIn("no fixture tag", rows[0]["refused"])
        self.assertIsNone(rows[0].get("count"))

    def test_product_marks_are_not_fixture_names(self):
        p = plan([("FIRST FLOOR PLUMBING PLAN", 1500, {"P1": 4, "P2": 4, "P5": 4, "P6": 4}, 300)])
        rows = run([pagedict("A.4.1", "PLUMBING PLAN")], {"A.4.1": p})
        self.assertEqual([r["status"] for r in rows], ["refused"])
        self.assertIn("P1, P2, P5, P6", rows[0]["refused"])


class WaterHeaters(unittest.TestCase):
    """The schedule is read off the page's words, never from the stored table."""

    def _schedule(self, qtys):
        ws = list(FILLER)
        ws += [W("WATER", 1300, 1300), W("HEATER", 1340, 1300), W("SCHEDULE", 1390, 1300)]
        ws += [W("NO.", 1000, 1340), W("EQUIPMENT", 1050, 1340), W("REQ'D", 1150, 1352), W("MODEL", 1450, 1340)]
        y = 1380
        for tag, q in qtys.items():
            ws += [W(tag, 1000, y), W("INSTANTANEOUS", 1050, y), W(str(q), 1160, y), W("NPE-240S2", 1440, y)]
            y += 30
        ws += [W("NOTE:", 1000, y + 20)]
        return Page(ws)

    def test_the_schedule_is_read_by_geometry(self):
        got = _pf().heater_schedule(self._schedule({"DWH-1": 6, "DST-1": 3}).directed_word_boxes)
        self.assertEqual(got["tags"], {"DWH-1": 6, "DST-1": 3})

    def _world(self, plan_n, sched_q):
        words = list(FILLER) + title("PLUMBING - ROOF PLAN", 300, 1500) + [W("DWH-1", 300 + 30 * i, 1400) for i in range(plan_n)]
        pages = [pagedict("P-306.00", "PLUMBING - ROOF PLAN"), pagedict("P-401.00", "PLUMBING - DETAILS", 2)]
        return run(pages, {"P-306.00": Page(words), "P-401.00": self._schedule({"DWH-1": sched_q})})

    def test_plans_that_equal_the_schedule_are_counted(self):
        rows = self._world(6, 6)
        self.assertEqual(counted(rows, "DWH-1"), {"roof": 6})
        self.assertIn("schedule says 6", next(r for r in rows if r["mark"] == "DWH-1")["check"])

    def test_plans_that_differ_from_the_schedule_are_refused_with_both(self):
        rows = self._world(5, 6)
        r = refused(rows, "DWH-1")
        self.assertEqual(counted(rows, "DWH-1"), {})
        self.assertTrue("5" in r[0]["refused"] and "6" in r[0]["refused"])


class TakeoffAndPlainPage(unittest.TestCase):
    """The rows become a "Plumbing" trade: floor lines, the cross-check in words, refusals named."""

    def _takeoff(self):
        pf = _pf()
        from lib import plan_takeoff_export as X
        rows = pf.run_track("filed", [pagedict("P-301.00", "PLUMBING FLOOR PLANS"), pagedict("A-101.00", "PROPOSED FLOOR PLANS", 2)], lambda p: {
            "P-301.00": plan([("PLUMBING 1ST FLOOR PLAN", 1500, {"WC": 2, "KS": 3}, 300),
                              ("PLUMBING 2ND&3RD FLOOR PLANS", 700, {"WC": 5, "KS": 4}, 300)]),
            "A-101.00": plan([("PROPOSED 1ST FLOOR PLAN", 1500, {"BATHROOM": 2}, 300),
                              ("PROPOSED 2ND&3RD FLOOR PLANS", 700, {"BATHROOM": 5}, 300)])}[p["sheet_number"]])
        for r in rows:
            r["project_id"] = "p1"
        return X.build([], plumbing_rows=rows), rows

    def test_counted_rows_are_plumbing_floor_lines_and_refusals_are_left_out_by_mark(self):
        tk, _rows = self._takeoff()
        lines = [l for l in tk.lines if l.trade == "Plumbing"]
        self.assertEqual({(l.tag, l.level, l.qty, l.scope) for l in lines},
                         {("WC", "1st floor", 2.0, "Floor"), ("WC", "2nd floor", 5.0, "Floor"), ("WC", "3rd floor", 5.0, "Floor")})
        ks = [l for l in tk.refused if l.trade == "Plumbing" and l.tag == "KS"]
        self.assertTrue(ks and all(l.qty is None and "KS" in l.reason for l in ks))

    def test_the_plain_page_has_a_plumbing_row_with_floors_and_a_left_out_entry_naming_the_mark(self):
        from lib import plan_takeoff_plain as P
        tk, _rows = self._takeoff()
        pl = P.plain(tk)
        row = next(r for r in pl.rows if r.trade == "Plumbing" and "WC" in r.what)
        self.assertEqual((row.qty, row.checked, dict(row.floors)), (12, True, {"1": 2, "2": 5, "3": 5}))
        self.assertIn("BATHROOM", row.caveat)
        self.assertIn("placement not proven", row.caveat)
        left = [n for n in pl.not_checked if n.trade == "Plumbing"]
        self.assertTrue(left and all(n.what.startswith("KS") for n in left), [n.what for n in left])


class DrainsAndWording(unittest.TestCase):
    def test_plural_words_never_print_a_bracketed_s(self):
        src = (Path(__file__).resolve().parents[1] / "lib" / "plan_plumbing_fixtures.py").read_text(encoding="utf8")
        self.assertNotIn("(s)", src)
        pf = _pf()
        self.assertEqual(pf._n(1, "drain symbol"), "1 drain symbol")
        self.assertEqual(pf._n(4, "drain symbol"), "4 drain symbols")

    def test_a_building_check_gives_the_building_figure_not_one_floors(self):
        pf = _pf()
        p1, p2 = {"sheet_number": "P-304"}, {"sheet_number": "P-306"}
        d1 = {"page": p1, "levels": ["4"], "marks": {"CFRD": 1, "OD": 1}, "tags": [], "sheet": "P-304"}
        d2 = {"page": p2, "levels": ["roof"], "marks": {"CFRD": 4, "OD": 4}, "tags": [], "sheet": "P-306"}
        orig = pf.drain_symbols
        pf.drain_symbols = lambda pg, d: {"symbols": 1 if d is d1 else 4, "orphan_tags": 0}
        try:
            rows = pf._drain_rows({}, ["CFRD", "OD"], [d1, d2], [(p1, {"_page": 1}), (p2, {"_page": 2})])
        finally:
            pf.drain_symbols = orig
        cf = [r for r in rows if r["mark"] == "CFRD"]
        self.assertEqual({r["level"]: r["count"] for r in cf}, {"4": 1, "roof": 4})
        for r in cf:
            self.assertIn("5 drain symbols drawn in all (1 on floor 4, 4 on the roof)", r["check"])

    def test_a_drain_that_does_not_match_its_tags_says_so_in_one_plain_sentence(self):
        pf = _pf()
        p1 = {"sheet_number": "P-302"}
        d1 = {"page": p1, "levels": ["bulkhead"], "marks": {"RD": 1, "OD": 1}, "tags": [], "sheet": "P-302"}
        orig = pf.drain_symbols
        pf.drain_symbols = lambda pg, d: {"symbols": 2, "orphan_tags": 0}
        try:
            rows = pf._drain_rows({}, ["RD", "OD"], [d1], [(p1, {"_page": 1})])
        finally:
            pf.drain_symbols = orig
        self.assertTrue(all(r["status"] == "refused" for r in rows))
        self.assertEqual(rows[0]["refused"], "Roof drains: the bulkhead plan prints 1 roof drain tag and 1 overflow "
                        "drain tag but draws 2 drains, so we cannot tell which drain each tag belongs to and no count is given")
        self.assertEqual(pf._drain_mismatch_reason("the roof", 4, 4, {"symbols": 3, "orphan_tags": 2}),
                         "Roof drains: the roof plan prints 4 roof drain tags and 4 overflow drain tags but draws 3 drains, "
                         "and 2 tags have no drain drawn beside them, so we cannot tell which drain each tag belongs to and "
                         "no count is given")
        self.assertEqual(rows[0]["refused"], rows[1]["refused"], "RD and OD share one reason: one line")


class PenthouseAndProgress(unittest.TestCase):
    def test_a_penthouse_is_its_own_column_not_other(self):
        from lib import plan_takeoff_plain as P
        self.assertEqual(P.floor_key("penthouse"), "Penthouse")
        self.assertEqual(P.floors_phrase(["Penthouse"]), "the penthouse")

    def test_the_step_is_a_progress_stage_the_estimate_covers(self):
        from lib import plan_eta
        self.assertIn("plumbing", plan_eta.ALL_STAGES)
        self.assertIn("plumbing", plan_eta.STAGE_UNIT)
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf8")
        self.assertIn('progress.server_stage("plumbing")', src)


class PlumbingInTheHeadline(unittest.TestCase):
    def test_the_by_trade_headline_counts_fixture_types_and_names_the_one_not_counted(self):
        from lib import plan_takeoff_plain as P
        tk, _rows = TakeoffAndPlainPage()._takeoff()
        line = next(t for t in P.summary(P.plain(tk))["by_trade"] if t["trade"] == "Plumbing")
        self.assertEqual((line["counted"], line["of"], line["unit"]), (1, 2, "types"))
        self.assertIn("Not counted: KS", line["text"])


class TheCollectionIsReadByItsConstant(unittest.TestCase):
    def test_the_collection_constant_and_the_readers_agree(self):
        pf = _pf()
        self.assertEqual(pf.COLLECTION, "plan_plumbing_counts")
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf8")
        self.assertNotIn("db.plan_plumbing_counts", src)
        self.assertIn("from lib.plan_plumbing_fixtures import COLLECTION", src)
        # the takeoff fingerprint holds it: a stored count that changes must change the summary
        self.assertIn("COLLECTION as PLUMBING", src)

    def test_the_count_basis_is_not_a_counting_basis_of_the_chat_gate(self):
        pf = _pf()
        from lib import plan_search
        self.assertNotIn(pf.COUNT_BASIS, plan_search.COUNTING_BASES)


class Boyland588(unittest.TestCase):
    """588's two plumbing sets: the filed PL set prints no text tags (refused), the owner set draws every floor twice."""

    def test_the_filed_pl_set_is_refused_never_zero(self):
        from lib.plan_page import PlanPage
        path = str(require_pdf("PL - 6.29.26.pdf"))
        pf = _pf()
        pages = [pagedict(f"P-{100 + i}.00", "FIRST FLOOR DOMESTIC WATER & GAS PLANS", i + 2) for i in range(2)]
        got = pf.run_track("filed", pages, lambda p: PlanPage(path, p["page_number"]))
        self.assertEqual([(r["status"], r["mark"]) for r in got], [("refused", "(all)")])
        self.assertIn("no fixture tag", got[0]["refused"])


if __name__ == "__main__":
    unittest.main()
