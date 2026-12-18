"""THE DRAWINGS THAT CONTRADICT THEMSELVES ARE FLAGGED, FROM WHAT THEY PRINT (lib.plan_disagree).

Operator 2026-12-18: flag places where the drawings contradict themselves. Each check compares one
printed figure with another printed figure; a figure that cannot be tied to its subject by proof is
not compared. Synthetic words only: no drawing content.
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_disagree as D  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import review_queue as RQ  # noqa: E402

H = 8.0


def w(text, x, y, wd=None):
    wd = wd if wd is not None else 5.0 * len(text)
    return (text, x, y, x + wd, y + H, "ltr")


def label(w_, h_, x, y):
    """`36" x 100"` as three words, as a plan prints it."""
    return [w(f'{w_}"', x, y, 14), w("x", x + 18, y, 5), w(f'{h_}"', x + 27, y, 18)]


def sheet_with(tag, w_, h_, x=100.0, y=100.0):
    """One tag with its size label 9 points under it."""
    return label(w_, h_, x - 10, y + 9) + [w(tag, x, y, 10)]


def read(label_, boxes):
    return {"page": {"label": label_, "file_id": "f1", "file_hash": "h", "page_number": 1}, "pairs": D.pair_sizes(
        D.size_labels(boxes), D.tag_words(boxes, ["G2", "W1"]))[0]}


class SizeLabels(unittest.TestCase):
    def test_a_size_is_read_whole_and_nothing_else_is(self):
        got = D.size_labels(label(36, 100, 10, 10) + [w("3'-0\"", 200, 10), w("NOTE", 300, 10)])
        self.assertEqual([(g["w"], g["h"]) for g in got], [(36, 100)])
        one = D.size_labels([w('36"x84"', 10, 10)])
        self.assertEqual([(g["w"], g["h"]) for g in one], [(36, 84)])
        self.assertEqual(D.size_labels([w("9'-6\"", 1, 1), w("x", 40, 1), w("12'-0\"", 50, 1)]), [])

    def test_ambiguous_pairings_are_skipped_never_guessed(self):
        # two tags in reach of one label
        two_tags = [w('36"x100"', 105, 109, 40), w("G2", 100, 100, 10), w("W1", 140, 100, 10)]
        pairs, loose = D.pair_sizes(D.size_labels(two_tags), D.tag_words(two_tags, ["G2", "W1"]))
        self.assertEqual((pairs, loose), ([], 1))
        # two labels in reach of one tag
        two_labels = [w("G2", 100, 100, 10), w('36"x100"', 60, 100, 36), w('36"x88"', 114, 100, 30)]
        pairs, loose = D.pair_sizes(D.size_labels(two_labels), D.tag_words(two_labels, ["G2"]))
        self.assertEqual((pairs, loose), ([], 2))

    def test_a_label_beside_an_unlisted_tag_is_not_given_to_the_listed_tag_next_to_it(self):
        # S18 sits 2 points from its label; the listed G2 sits 17 points away: the label is S18's
        b = [w("S18", 100, 100, 14), w('36"x84"', 100, 109, 40), w("G2", 100, 126, 10)]
        pairs, _ = D.pair_sizes(D.size_labels(b), D.tag_words(b, ["G2"]))
        self.assertEqual(pairs, [])

    def test_a_label_printed_turned_is_read_as_it_reads(self):
        # a door drawn along a wall prints its tag and size turned 90 degrees (bottom to top)
        b = [("G2", 190.0, 100.0, 197.0, 110.0, "btt"), ('36"x88"', 182.0, 100.0, 189.0, 140.0, "btt")]
        pairs, _ = D.pair_sizes(D.size_labels(b), D.tag_words(b, ["G2"]))
        self.assertEqual([(p["tag"], p["h"]) for p in pairs], [("G2", 88)])
        self.assertEqual(pairs[0]["box"], [182.0, 100.0, 189.0, 140.0])      # the place is the sheet's own frame

    def test_a_tag_no_schedule_lists_is_no_pair(self):
        b = sheet_with("S18", 18, 84)
        pairs, loose = D.pair_sizes(D.size_labels(b), D.tag_words(b, ["G2"]))
        self.assertEqual((pairs, loose), ([], 1))

    def test_a_label_far_from_every_tag_is_not_paired(self):
        b = label(36, 100, 100, 160) + [w("G2", 100, 100, 10)]
        self.assertEqual(D.pair_sizes(D.size_labels(b), D.tag_words(b, ["G2"]))[0], [])


class SizeFindings(unittest.TestCase):
    def setUp(self):
        self.reads = [read("A-101", sheet_with("G2", 36, 88)), read("A-103", sheet_with("G2", 36, 100)),
                      read("A-104", sheet_with("G2", 36, 100)), read("A-105", sheet_with("G2", 36, 100)),
                      read("A-402", sheet_with("G2", 36, 100))]

    def test_the_door_the_plan_mislabels_is_flagged_in_plain_words(self):
        got = D.size_findings(self.reads, {"G2": "door"}, {"A-402"}, "filed")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["kind"], D.KIND_SIZE)
        self.assertEqual(got[0]["sentence"],
                         "A-101: door G2 is labelled 36 in x 88 in, but the door schedule (A-402) and A-103 to A-105 "
                         "say 36 in x 100 in. Check with the architect.")
        roles = [(p["sheet"], p["role"]) for p in got[0]["places"]]
        self.assertEqual(roles[0], ("A-101", "flagged"))
        self.assertIn(("A-402", "reference"), roles)

    def test_agreeing_sheets_say_nothing(self):
        same = [read(s, sheet_with("G2", 36, 100)) for s in ("A-101", "A-103", "A-402")]
        self.assertEqual(D.size_findings(same, {"G2": "door"}, {"A-402"}, "filed"), [])

    def test_with_no_schedule_the_size_most_sheets_print_is_the_reference(self):
        got = D.size_findings(self.reads, {"G2": "door"}, set(), "filed")
        self.assertEqual(len(got), 1)
        self.assertIn("A-103 to A-105", got[0]["sentence"])

    def test_a_tie_is_said_neutrally(self):
        two = [read("A-101", sheet_with("G2", 36, 88)), read("A-103", sheet_with("G2", 36, 100))]
        got = D.size_findings(two, {"G2": "door"}, set(), "filed")
        self.assertEqual(len(got), 1)
        self.assertIn("the drawings do not say which is right", got[0]["sentence"])

    def test_sheets_are_named_as_ranges(self):
        self.assertEqual(D.sheets_phrase(["A-105", "A-103", "A-104"]), "A-103 to A-105")
        self.assertEqual(D.sheets_phrase(["A-101", "A-102"]), "A-101 and A-102")
        self.assertEqual(D.sheets_phrase(["A-101", "A-103", "A-105"]), "A-101, A-103 and A-105")


# ── Light & Air ────────────────────────────────────────────────────────────

COLS = [("Room", 60), ("Area", 190), ("Required", 255), ("10%", 300), ("Provided", 340), (">10%", 390),
        ("Required", 430), ("5%", 475), ("Provided", 510), (">5%", 560)]


def table(rows, y0=100.0):
    """A Light & Air table: title, header, then ("APT 5K,6K,7K" heading | (name, figures))."""
    out = [w("LIGHT", 60, y0 - 30, 30), w("&", 95, y0 - 30, 8), w("AIR", 110, y0 - 30, 20),
           w("CALCULATIONS", 135, y0 - 30, 80)]
    for text, x in COLS:
        out.append(w(text, x, y0, 5.0 * len(text)))
    y = y0 + 14
    for r in rows:
        if isinstance(r, str):
            out += [w("APT", 12, y, 18), w(r, 40, y, 5.0 * len(r))]
        else:
            name, figs = r
            x = 12
            for t in name.split():
                out.append(w(t, x, y, 5.0 * len(t)))
                x += 5.0 * len(t) + 4
            for k, v in enumerate(figs):
                cx = [206, 280, 360, 450, 530][k]
                out += [w(f"{v:.2f}" if k else f"{v:g}", cx - 24, y, 30), w("SF", cx + 8, y, 10)]
        y += 14
    return out


def la_page(label_, rows):
    figs, unread = D.light_air_figures(table(rows))
    return {"page": {"label": label_, "file_id": "f1", "file_hash": "h", "page_number": 1}, "rows": figs}, unread


class LightAir(unittest.TestCase):
    def test_a_row_is_read_by_the_columns_it_prints_under(self):
        p, unread = la_page("A-104", ["5K,6K,7K", ("BEDROOM #2", [214, 21.45, 15.0, 10.72, 12.52])])
        self.assertEqual(unread, 0)
        self.assertEqual(p["rows"][0]["fig"], [214.0, 21.45, 15.0, 10.72, 12.52])
        self.assertEqual(p["rows"][0]["units"], ["5K", "6K", "7K"])

    def test_the_same_room_with_two_figures_on_two_sheets_is_flagged(self):
        a, _ = la_page("A-104", ["5K,6K,7K", ("BEDROOM #2", [214, 21.45, 15.0, 10.72, 12.52])])
        b, _ = la_page("A-105", ["5K,6K,7K", ("BEDROOM #2", [214, 21.45, 40.0, 10.72, 12.52])])
        got = D.light_air_findings([a, b], {}, "filed")
        self.assertEqual([g["kind"] for g in got], [D.KIND_LA_ROOM])
        self.assertIn("APT 5K, 6K, 7K BEDROOM #2 shows light provided 15.00 SF on A-104 but 40.00 SF on A-105",
                      got[0]["sentence"])
        # the A-104 shortfall rides in the same sentence: no second item for it
        self.assertIn("On A-104 the table itself shows 15.00 SF of light provided against 21.45 SF required",
                      got[0]["sentence"])
        self.assertEqual(len(got), 1)
        self.assertEqual(len(got[0]["places"]), 2)

    def test_agreeing_sheets_and_a_met_requirement_say_nothing(self):
        a, _ = la_page("A-104", ["2B", ("BEDROOM #1", [126, 12.57, 25.0, 6.3, 12.5])])
        b, _ = la_page("A-105", ["2B", ("BEDROOM #1", [126, 12.57, 25.0, 6.3, 12.5])])
        self.assertEqual(D.light_air_findings([a, b], {}, "filed"), [])

    def test_small_shortfalls_are_one_grouped_line_and_big_ones_are_their_own(self):
        a, _ = la_page("A-102", ["2A", ("BEDROOM #1", [117, 11.70, 11.68, 5.85, 12.5]),
                                 ("BEDROOM #2", [95, 9.47, 9.30, 4.7, 12.5]),
                                 ("LIVING ROOM", [171, 17.09, 8.00, 8.5, 12.5])])
        got = D.light_air_findings([a], {}, "filed")
        kinds = sorted(g["kind"] for g in got)
        self.assertEqual(kinds, [D.KIND_LA_MARGINAL, D.KIND_LA_SHORT])
        marg = next(g for g in got if g["kind"] == D.KIND_LA_MARGINAL)
        self.assertEqual(len(marg["places"]), 2)
        self.assertIn("the table itself shows less light or air than it requires in 2 rooms", marg["sentence"])
        self.assertIn("0.02 to 0.17 SF", marg["sentence"])

    def test_a_row_whose_figures_do_not_map_onto_the_columns_is_not_read(self):
        rows = table(["2A", ("BEDROOM #1", [117, 11.70, 11.68, 5.85])])      # four figures: no column rule fits
        figs, unread = D.light_air_figures(rows)
        self.assertEqual((figs, unread), ([], 1))

    def test_an_apartment_the_unit_list_has_and_the_table_lacks_is_missing_not_conflicting(self):
        tbl = []
        for u in ("5A,6A,7A", "5B,6B,7B", "5C,6C,7C"):
            p, _ = la_page("A-105", [u, ("BEDROOM #1", [100, 10.0, 25.0, 5.0, 12.5])])
            tbl.append(p)
        pg = {"label": "Z-108", "file_id": "f2", "file_hash": "z", "page_number": 9}
        units = {f"{f}{a}": (pg, [1, 2, 3, 4]) for f in "567" for a in "ABCD"}
        units.update({"1A": (pg, [1, 2, 3, 4]), "1B": (pg, [1, 2, 3, 4])})
        got = D.light_air_findings(tbl, units, "filed")
        miss = [g for g in got if g["kind"] == D.KIND_LA_MISSING]
        self.assertEqual(len(miss), 1)
        self.assertEqual(miss[0]["apts"], ["5D", "6D", "7D"])        # floor 1 has no table: never asked about
        self.assertIn("missing from the Light & Air table on A-105", miss[0]["sentence"])
        self.assertNotIn("rows", miss[0]["sentence"])

    def test_a_floor_whose_table_covers_less_than_half_of_it_is_not_that_floors_table(self):
        p, _ = la_page("A-105", ["5A,6A,7A", ("BEDROOM #1", [100, 10.0, 25.0, 5.0, 12.5])])
        pg = {"label": "Z-108", "file_id": "f2", "file_hash": "z", "page_number": 9}
        units = {f"5{a}": (pg, [1, 2, 3, 4]) for a in "ABCDEFGH"}
        self.assertEqual(D.light_air_findings([p], units, "filed"), [])


class TheStage(unittest.TestCase):
    class _Page:
        def __init__(self, boxes):
            self.directed_word_boxes = boxes

        def close(self):
            pass

    def test_a_set_with_no_tag_label_and_no_light_air_table_compares_nothing_and_writes_nothing(self):
        pages = [{"sheet_number": "A-400.00", "raw_text": '36"x48" window head', "file_id": "f", "page_number": 1}]
        sched = [{"name": "DOOR SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "form": "panels_text",
                  "marks": ["G2"], "qty": {}, "read_from": ["A-402.00"], "sheet_number": "A-402.00"}]
        boxes = label(36, 48, 100, 100) + [w("NOTE", 300, 300)]
        got = D.check([("filed", pages)], lambda p: self._Page(boxes), [], sched)
        self.assertEqual(got, [])

    def test_the_stage_says_what_it_compared_and_names_the_disagreement(self):
        sched = [{"name": "DOOR SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "form": "panels_text",
                  "marks": ["G2"], "qty": {}, "read_from": ["A-402.00"], "sheet_number": "A-402.00"}]
        by_sheet = {"A-101.00": sheet_with("G2", 36, 88), "A-103.00": sheet_with("G2", 36, 100),
                    "A-402.00": sheet_with("G2", 36, 100)}
        pages = [{"sheet_number": s, "raw_text": '36" x 100"', "file_id": "f", "page_number": i}
                 for i, s in enumerate(by_sheet, 1)]
        got = D.check([("filed", pages)], lambda p: self._Page(by_sheet[p["sheet_number"]]), [], sched)
        self.assertEqual([g["kind"] for g in got], [D.KIND_SIZE, D.KIND_CHECKED])
        self.assertEqual(got[1]["compared"]["size_labels_paired"], 3)
        self.assertIn("1 disagreement found", got[1]["detail"])

    def test_a_page_that_cannot_be_opened_compares_nothing(self):
        def boom(p):
            raise OSError("gone")
        sched = [{"name": "DOOR SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "form": "panels_text",
                  "marks": ["G2"], "qty": {}, "read_from": ["A-402.00"], "sheet_number": "A-402.00"}]
        pages = [{"sheet_number": "A-101.00", "raw_text": '36" x 100"', "file_id": "f", "page_number": 1}]
        self.assertEqual(D.check([("filed", pages)], boom, [], sched), [])


class WhereItIsWired(unittest.TestCase):
    def test_the_agents_prompt_does_not_carry_the_findings_and_the_queue_files_them_as_information(self):
        recs = [{"record_type": "set_health", "kind": D.KIND_SIZE, "detail": "SIZE SENTENCE", "subject": "G2"},
                {"record_type": "set_health", "kind": D.KIND_CHECKED, "detail": "CHECKED SENTENCE", "subject": None},
                {"record_type": "set_health", "kind": "missing_referenced_sheet", "detail": "A refers to B", "subject": "B"}]
        text = S.render_set_health(recs)
        self.assertIn("A refers to B", text)
        self.assertNotIn("SIZE SENTENCE", text)
        self.assertNotIn("CHECKED SENTENCE", text)
        for k in D.FINDING_KINDS:
            self.assertIn(k, RQ.SET_HEALTH_INFO)
        self.assertIn(D.KIND_CHECKED, RQ.HEALTHY)

    def test_the_stage_runs_after_the_clean_decision_so_no_written_item_moves(self):
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf8")
        at = src.index("_disagree.check, tracks, open_page, opening_schedules")
        self.assertLess(src.rindex("health = [_health.clean(", 0, at), at)
        self.assertIn("_disagree.unread(e)", src[at:at + 600])


if __name__ == "__main__":
    unittest.main()
