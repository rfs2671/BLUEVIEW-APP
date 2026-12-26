"""A step that raises on one sheet refuses that sheet and the rest is written
(lib.plan_isolation). A failure is injected into each per-sheet step."""
import asyncio
import logging
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

import server  # noqa: E402
from lib import plan_derive as D  # noqa: E402
from lib import plan_glyph_pass as G  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_structural as T  # noqa: E402
from lib.plan_isolation import PlanFileUnavailable  # noqa: E402

FAMILY = "PTAC"
SCHED = [{"name": "PTAC SCHEDULE", "tier": "ocr_grid_cell", "sheet_number": "M-200.00",
          "columns": [{"header": "UNIT NO.", "role": "identifier"}], "rows": [["PTAC-1"]]}]


def page(num, sheet, title):
    return {"page_id": sheet, "sheet_number": sheet, "sheet_title": title,
            "file_name": "set.pdf", "page_number": num}


PAGES = [page(1, "A-101.00", "1ST FLOOR PLAN"), page(2, "A-102.00", "2ND FLOOR PLAN"),
         page(3, "A-103.00", "3RD FLOOR PLAN"), page(4, "M-101.00", "1ST FLOOR HVAC PLAN"),
         page(5, "M-102.00", "2ND FLOOR HVAC PLAN"), page(6, "M-103.00", "3RD FLOOR HVAC PLAN")]


class Page:
    directed_words = []

    def __init__(self, p):
        self.p = p

    def close(self):
        pass


def run(broken=None, step="open"):
    """run_pass over three floors with `broken` sheet failing at `step`."""
    def boom(s, at):
        if step == at and s == broken:
            raise ValueError("injected")

    def open_page(p):
        boom(p["sheet_number"], "open")
        return Page(p)

    def load(pg):
        boom(pg.p["sheet_number"], "load")
        return {"words": [], "corners": [], "segs": [], "sheet": pg.p["sheet_number"]}

    def space(pg, tags, door, data):
        boom(pg.p["sheet_number"], "space")
        if step == "legend" and pg.p["sheet_number"] == broken:
            raise ValueError("no wall types found in the sheet's legend")
        return {"units": {}, "lo": 0, "cell_pt": 1, "refused": {}, "tags": {t: (0.0, 0.0) for t in tags}}

    def takeoff(arch, mech, tags, *a, **k):
        if mech is not None:
            boom(mech.p["sheet_number"], "takeoff")
        return {"records": [{"tag": "PTAC-1", "unit": None, "glyph_status": "resolved",
                             "placement": "refused", "reason": "r", "how": "h", "label_text": "PTAC-1"}],
                "method": None, "registration": {"usable": False}}

    def walls(pg, **k):
        boom(pg.p["sheet_number"], "walls")
        return {}

    logging.disable(logging.CRITICAL)
    try:
        with mock.patch("lib.plan_walls.floor_walls", walls), \
                mock.patch.object(D, "unit_tags", lambda w, c: {"tags": ["1A"], "why": None, "method": "t"}), \
                mock.patch.object(D, "multi_level_units", lambda *a: {}), \
                mock.patch.object(D, "unit_stairs", lambda *a: {}), \
                mock.patch("lib.plan_space.build_space", space), \
                mock.patch("lib.plan_sheet.load_sheet", load), \
                mock.patch("lib.plan_takeoff.sweep", lambda *a, **k: []), \
                mock.patch("lib.plan_takeoff.run_takeoff", takeoff):
            return G.run_pass([dict(p) for p in PAGES], open_page, SCHED, [])
    finally:
        logging.disable(logging.NOTSET)


def counted(out):
    return {r["sheet_number"] for r in out["rows"] if r.get("label")}


def refused(out):
    return {r["sheet_number"] for r in out["rows"] if r.get("payload", {}).get("refusal")}


class TheGlyphPass(unittest.TestCase):

    def test_nothing_injected_every_floor_is_counted(self):
        out = run()
        self.assertEqual(counted(out), {"M-101.00", "M-102.00", "M-103.00"}, out["summary"])
        self.assertEqual(out["summary"]["sheet_failures"], [])

    def check(self, broken, step, still, named=True):
        out = run(broken, step)
        self.assertLessEqual(set(still), counted(out), (step, broken, out["summary"]))
        if named:
            self.assertTrue([f for f in out["summary"]["sheet_failures"]
                             if f["why"].startswith(broken + ":")], (step, out["summary"]["sheet_failures"]))
            items = H.sheets_not_read({"filed": out["summary"]})
            self.assertTrue([i for i in items if i["sheet"] == broken and i["detail"]])
        return out

    ALL = ("M-101.00", "M-102.00", "M-103.00")
    OTHERS = ("M-101.00", "M-103.00")

    def test_an_architectural_plan_that_will_not_open(self):
        self.check("A-102.00", "open", self.ALL)

    def test_an_architectural_plan_that_will_not_load(self):
        self.check("A-102.00", "load", self.ALL)

    def test_a_room_map_that_cannot_be_built(self):
        self.check("A-102.00", "space", self.ALL)

    def test_a_mechanical_sheet_that_will_not_open(self):
        out = self.check("M-102.00", "open", self.OTHERS)
        self.assertIn("M-102.00", refused(out))

    def test_a_mechanical_sheet_that_will_not_load(self):
        out = self.check("M-102.00", "load", self.OTHERS)
        self.assertIn("M-102.00", refused(out))

    def test_walls_that_raise_refuse_that_plan(self):
        out = self.check("A-102.00", "walls", self.ALL)
        self.assertEqual([r["sheet_number"] for r in out["walls"]
                          if r["payload"]["kind"] == "refused_sheet"], ["A-102.00"])

    def test_a_plan_with_no_wall_legend_is_not_a_failure(self):
        out = self.check("A-102.00", "legend", self.ALL, named=False)
        self.assertEqual(out["summary"]["sheet_failures"], [])

    def test_a_file_that_cannot_be_fetched_stops_the_pass(self):
        def open_page(p):
            raise PlanFileUnavailable("gone")
        with self.assertRaises(PlanFileUnavailable):
            G.run_pass([dict(p) for p in PAGES], open_page, SCHED, [])

    def floors(self):
        return [{"a_sheet": "A-101.00", "arch_p": PAGES[0], "stairs": {"1A": ["UP"]},
                 "space": {"x": 1}, "units": {"tags": ["1A"]}, "data": {}}]

    def test_stair_seeding_and_voids_one_floor_at_a_time(self):
        logging.disable(logging.CRITICAL)
        try:
            stairs, voids = [], []
            with mock.patch.object(D, "stair_target", side_effect=ValueError("injected")):
                G.seed_from_stairs(self.floors(), None, None, stairs)
            with mock.patch("lib.plan_voids.marked_voids", side_effect=ValueError("injected")):
                G.assign_voids(self.floors(), voids)
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual([[x["sheet"] for x in f] for f in (stairs, voids)], [["A-101.00"]] * 2)

    def test_a_void_with_no_floor_below_is_still_a_note(self):
        with mock.patch("lib.plan_voids.marked_voids",
                        return_value=([{"box": (1, 2, 3, 4)}], ["read"])):
            notes = G.assign_voids(self.floors(), [])
        self.assertEqual(len(notes), 2, notes)
        self.assertIn("no floor below", notes[1])


class TheStructureStep(unittest.TestCase):

    def test_one_framing_plan_and_one_schedule_sheet_fail(self):
        pages = [page(1, "A-101.00", "1ST FLOOR PLAN"), page(2, "A-102.00", "2ND FLOOR PLAN"),
                 page(3, "S-101.00", "1ST FLOOR FRAMING PLAN"), page(4, "S-102.00", "2ND FLOOR FRAMING PLAN"),
                 page(5, "S-300.00", "SHEAR WALL SCHEDULE")]

        def open_page(p):
            raise ValueError("injected")
        logging.disable(logging.CRITICAL)
        try:
            out = T.run_track(pages, open_page, track="filed")
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual({f["sheet"] for f in out["summary"]["sheet_failures"]},
                         {"S-101.00", "S-102.00", "S-300.00"})
        self.assertEqual({r["sheet"] for r in out["summary"]["refused"]},
                         {"S-101.00", "S-102.00", "S-300.00"})


class LevelRegistration(unittest.TestCase):

    def rows(self):
        return [{"record_type": "area", "track": "filed", "payload": {"track": "filed", "floor": f"FLOOR_{n}"},
                 "page_id": f"p{n}", "file_id": "f", "file_name": "set.pdf", "page_number": n,
                 "sheet_number": f"A-10{n}.00", "sheet_title": f"{n} FLOOR PLAN"} for n in (1, 2, 3)]

    def run_with(self, bad):
        def open_page(p):
            if p["sheet_number"] == bad:
                raise ValueError("injected")
            return Page(p)
        logging.disable(logging.CRITICAL)
        try:
            with mock.patch.object(M, "_levels_of", lambda r: [r["payload"]["floor"]]), \
                    mock.patch("lib.plan_sheet.load_sheet", lambda pg: {}), \
                    mock.patch("lib.plan_sheet.register_offset",
                               lambda a, b: {"usable": True, "dx": 1.0, "dy": 0.0}):
                return M.registration_rows(self.rows(), open_page, project_id="p", company_id="c")
        finally:
            logging.disable(logging.NOTSET)

    def test_one_plan_that_will_not_load_refuses_itself(self):
        out = self.run_with("A-102.00")
        self.assertEqual(len(out), 3)
        self.assertEqual(sum("could not be lined up" in str(r) for r in out), 1, out)

    def test_a_base_plan_that_will_not_load_refuses_the_track_with_the_reason(self):
        out = self.run_with("A-101.00")
        self.assertEqual(len(out), 3)
        self.assertTrue(all("A-101.00" in str(r) for r in out), out)


class TheIndexer(unittest.TestCase):

    def test_one_page_that_fails_is_marked_and_the_rest_go_on(self):
        writes, done = [], []

        class _Coll:
            async def update_one(self, q, u, **kw):
                writes.append((q, u["$set"]))

            async def find_one(self, q, *a):
                return None                # the page was never read

        class _Db:
            document_page_index = _Coll()

        async def process(n):
            if n == 2:
                raise ValueError("injected")
            done.append(n)

        async def go():
            await asyncio.gather(*[server._index_page_or_mark(
                process, n, {"number": "A-102.00", "number_how": "cell",
                             "title_block": "2ND FLOOR PLAN"} if n == 2 else None,
                {"file_id": "f", "file_name": "set.pdf", "page_number": n}) for n in (1, 2, 3)])

        logging.disable(logging.CRITICAL)
        try:
            with mock.patch.object(server, "db", _Db()):
                asyncio.run(go())
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(sorted(done), [1, 3])
        self.assertEqual(len(writes), 1)
        row = writes[0][1]
        self.assertEqual((row["sheet_number"], row["sheet_title"], row["page_complete"], row["index_error"]),
                         ("A-102.00", "2ND FLOOR PLAN", False, "ValueError"))


if __name__ == "__main__":
    unittest.main()
