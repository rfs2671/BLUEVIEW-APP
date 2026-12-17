"""Level marks printed as a SCHEDULE ROW or as SEPARATE PIECES of a section's text.

A level schedule is read by the table finder one row at a time, the columns in
any order, and a section prints each level's label and its elevation as
separate pieces of text. Before this change only the one-string form
("SECOND FLOOR 43.37' +10'-0"") was a level mark, so a project whose
drawings print the levels the other two ways (a seven-storey set, in fact)
had no `levels` row and its 3D model was refused with "no level marks are
printed in the project's drawings" - which was false.

Every string below is SYNTHETIC, shaped like the stored records (the repo is
public); the elevations are invented.
"""
import asyncio
import os
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_floor_to_floor as L  # noqa: E402
from lib import plan_model3d as M3  # noqa: E402

# a four-level building: 100.000 ground, 10'-0" apart, a roof
NAMES = [("1ST FLOOR", "100.000", "0' - 0\""), ("2ND FLOOR", "110.000", "10' - 0\""),
         ("3RD FLOOR", "120.000", "20' - 0\""), ("ROOF", "130.000", "30' - 0\"")]


def row(q, ordinal=0, page="pgA", sheet="A-201.00", title="BUILDING ELEVATION", source="table_finder",
        rtype="schedule"):
    return {"project_id": "p", "page_id": page, "sheet_number": sheet, "sheet_title": title,
            "quote": q, "ordinal": ordinal, "source": source, "record_type": rtype}


def table_rows(**kw):
    return [row(f"TABLE {n} | +{e} | '(+{r})", i, **kw) for i, (n, e, r) in enumerate(NAMES)]


def scrambled_rows(**kw):
    """the column order and the split cells a section's legend comes out as"""
    out = []
    for i, (n, e, r) in enumerate(NAMES):
        a, b = r.split(" - ")
        sign = "+"
        out.append(row(f"TABLE | | {n} | ({sign} | {a.strip()} - {b}) | +{e}'", i, **kw))
    return out


def split_pieces(**kw):
    labels = [row(f"{n} (+{r})", i, source="text_layer", rtype="text", **kw) for i, (n, e, r) in enumerate(NAMES)]
    elevs = [row(f"+{e}'", 20 + i, source="text_layer", rtype="text", **kw) for i, (n, e, r) in enumerate(NAMES)]
    return labels + elevs


class TableRows(unittest.TestCase):
    def test_a_schedule_row_is_a_mark(self):
        m = L.table_marks("TABLE 2ND FLOOR | +110.000 | '(+10' - 0\")")
        self.assertEqual(len(m), 1)
        self.assertEqual((m[0]["name"], m[0]["token"], m[0]["elevation_ft"], m[0]["height_in"]),
                         ("2ND FLOOR", "FLOOR_2", Fraction(110), Fraction(120)))

    def test_columns_in_any_order_and_split_cells(self):
        m = L.table_marks("TABLE | | 2ND FLOOR | (+ | 10' - 0\") | | +110.000'")
        self.assertEqual([(x["name"], x["height_in"]) for x in m], [("2ND FLOOR", Fraction(120))])

    def test_a_row_with_two_marks_is_not_read(self):
        # which elevation goes with which name is not printed
        q = "TABLE ROOF +130.000'(+30' - 0\") 7TH FLOOR +120.000'(+20' - 0\")"
        self.assertEqual(L.table_marks(q), [])

    def test_a_row_that_is_not_a_level_is_not_a_mark(self):
        self.assertEqual(L.table_marks("TABLE FLOOR AREA | +110.000 | (+10' - 0\")"), [])
        self.assertEqual(L.table_marks("2ND FLOOR | +110.000 | (+10' - 0\")"), [])  # not a table row

    def test_a_page_of_rows_derives_every_interval_from_printed_marks(self):
        d = L.derive(L.page_marks(table_rows()))
        self.assertIsNone(d["why"])
        self.assertEqual([i["text"] for i in d["intervals"]], ["10'-0\"", "10'-0\"", "10'-0\""])
        self.assertEqual([m["name"] for m in d["levels"]], ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "ROOF"])
        sc = L.derive(L.page_marks(scrambled_rows()))
        self.assertIsNone(sc["why"])
        self.assertEqual([m["name"] for m in sc["levels"]], [m["name"] for m in d["levels"]])

    def test_the_two_columns_must_still_agree(self):
        rows = table_rows()
        rows[2] = row("TABLE 3RD FLOOR | +121.000 | '(+20' - 0\")", 2)   # 21 ft by elevation, 20 ft by height
        d = L.derive(L.page_marks(rows))
        self.assertIsNotNone(d["why"])
        self.assertEqual(d["intervals"], [])
        self.assertIn("3RD FLOOR", d["why"])

    def test_a_name_printed_twice_with_two_elevations_is_refused_by_name(self):
        rows = table_rows() + [row("TABLE 2ND FLOOR | +111.000 | '(+10' - 0\")", 9)]
        d = L.derive(L.page_marks(rows))
        self.assertIn("2ND FLOOR is marked twice", d["why"])


class SplitPieces(unittest.TestCase):
    def test_labels_and_bare_elevations_are_paired_by_arithmetic(self):
        m = L.page_marks(split_pieces())
        self.assertEqual({(x["name"], x["elevation_ft"]) for x in m},
                         {(n, Fraction(e)) for n, e, _ in NAMES})
        self.assertIsNone(L.derive(m)["why"])

    def test_the_name_and_its_height_as_neighbouring_pieces(self):
        pcs = split_pieces()
        pcs[3] = row("ROOF", 3, source="text_layer", rtype="text")
        pcs.append(row("(+30' - 0\")", 4, source="text_layer", rtype="text"))
        self.assertIn("ROOF", {x["name"] for x in L.page_marks(pcs)})

    def test_labels_that_do_not_reconcile_with_the_numbers_read_nothing(self):
        pcs = split_pieces()
        pcs[-1] = row("+131.000'", 23, source="text_layer", rtype="text")   # the roof's number is off by a foot
        self.assertEqual(L.page_marks(pcs), [])

    def test_the_order_of_the_pieces_is_never_what_pairs_them(self):
        pcs = split_pieces()
        elevs = [p for p in pcs if p["quote"].startswith("+")]
        for p, q in zip(elevs, [e["quote"] for e in reversed(elevs)]):   # same numbers, the other order
            p["quote"] = q
        m = {(x["name"], x["elevation_ft"]) for x in L.page_marks(pcs)}
        self.assertEqual(m, {(n, Fraction(e)) for n, e, _ in NAMES})

    def test_one_label_alone_is_not_enough(self):
        self.assertEqual(L.page_marks(split_pieces()[:1] + split_pieces()[4:5]), [])


class LevelsRowAndModel(unittest.TestCase):
    def _evidence(self, records, narrow=None):
        import server
        from tests.async_fake_mongo import AsyncFakeDB
        db = AsyncFakeDB()
        db["plan_records"].docs = [dict(r) for r in records]
        every = sorted({r["page_id"] for r in db["plan_records"].docs})

        async def ids(project_id, **_kw):
            return every
        with patch.object(server, "db", db), patch.object(server, "_current_record_page_ids", ids):
            return asyncio.run(server._level_evidence("p", False))

    def test_a_project_that_prints_its_levels_as_a_table_gets_a_levels_row(self):
        got = self._evidence(table_rows(page="pgA", sheet="A-201.00")
                             + scrambled_rows(page="pgB", sheet="A-302.00", title="SECTION B-B"))
        self.assertEqual(len(got), 1)
        p = got[0]["payload"]
        self.assertIsNone(p["why"])
        self.assertEqual([lv["name"] for lv in p["levels"]], ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "ROOF"])
        self.assertEqual([f["text"] for f in p["floor_to_floor"]], ["10'-0\""] * 3)
        lv = M3.resolve_levels(got[0])
        self.assertTrue(lv["ok"], lv)
        self.assertEqual(sorted(lv["levels"]), ["FLOOR_1", "FLOOR_2", "FLOOR_3"])   # a storey runs to the next mark

    def test_a_section_printed_as_separate_pieces_gets_a_levels_row(self):
        got = self._evidence(split_pieces(page="pgB", sheet="A-302.00", title="SECTION B-B"))
        self.assertEqual(len(got), 1)
        self.assertEqual(len(got[0]["payload"]["levels"]), 4)
        self.assertIsNone(got[0]["payload"]["why"])

    def test_a_level_that_disagrees_between_sheets_is_refused_by_name(self):
        other = [row("TABLE 3RD FLOOR | +121.000 | '(+21' - 0\")", 0, page="pgC", sheet="A-303.00")]
        got = self._evidence(scrambled_rows(page="pgB", sheet="A-302.00", title="SECTION B-B") + other)
        self.assertEqual(len(got), 1)
        why = got[0]["payload"]["why"]
        self.assertIn("3RD FLOOR", why)
        self.assertEqual(got[0]["payload"]["floor_to_floor"], [])
        self.assertFalse(M3.resolve_levels(got[0])["ok"])

    def test_no_marks_anywhere_still_refuses_with_the_true_reason(self):
        self.assertEqual(self._evidence([row("GENERAL NOTES", 0, source="text_layer", rtype="text")]), [])
        self.assertIn("no level marks", M3.resolve_levels(None)["reason"])


class LevelCoverage(unittest.TestCase):
    LV = {"levels": {"FLOOR_1": {"bottom": 100.0, "top": 110.0}, "FLOOR_2": {"bottom": 110.0, "top": 120.0},
                     "FLOOR_3": {"bottom": 120.0, "top": 130.0}, "ROOF": {"bottom": 130.0, "top": 140.0}}}

    def test_a_level_with_a_printed_mark_and_no_element_is_named_with_its_reason(self):
        els = [{"level": "FLOOR_1"}, {"level": "FLOOR_2"}]
        refused = [{"level": "ROOF", "why": "the sheet does not register to the base plan: margin 0.097 < 0.100"}]
        regs = [{"level": "ROOF", "usable": False, "refused": "margin 0.097 < 0.100"}]
        c = M3.level_coverage(self.LV, els, refused, regs)
        self.assertEqual([s["level"] for s in c["shown"]], ["FLOOR_1", "FLOOR_2"])
        self.assertEqual([m["level"] for m in c["missing"]], ["FLOOR_3", "ROOF"])
        self.assertIn("no plan of this level was read", c["missing"][0]["why"])
        self.assertIn("does not register", c["missing"][1]["why"])
        self.assertIn("3rd Floor and Roof", c["note"])

    def test_a_complete_model_has_nothing_missing(self):
        c = M3.level_coverage(self.LV, [{"level": k} for k in self.LV["levels"]], [], [])
        self.assertEqual((c["missing"], c["note"]), ([], None))

    def test_the_summary_carries_it_to_the_app(self):
        m = {"filed": {"status": "ready", "label": "Filed", "counts": {}, "refused": [], "heights_basis": "",
                       "level_coverage": M3.level_coverage(self.LV, [{"level": "FLOOR_1"}], [], [])}}
        t = M3.summary(m, "p")["tracks"][0]
        self.assertEqual(len(t["levels"]["missing"]), 3)


if __name__ == "__main__":
    unittest.main()
