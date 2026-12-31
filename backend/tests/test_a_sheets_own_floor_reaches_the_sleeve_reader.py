"""A sleeve drawing whose title in the file list is only "SLEEVES" is placed by the floor it prints, when the file list holds the same floor. The pass
has to hand that floor over: without it the drawing was set aside, and the list said the two "do not agree"."""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

import server  # noqa: E402
import tests.test_the_glyph_pass_says_where_it_is as G  # noqa: E402
from lib import plan_clash as C, plan_sleeves as SL  # noqa: E402


class TheFloorOfThePage(G._Route):

    def test_the_pass_hands_every_reader_the_floor_the_file_list_holds(self):
        seen = {}

        def read(by_track, open_page, **_k):
            seen.update({str(p["page_id"]): p.get("floor") for _t, ps in by_track for p in ps})
            return {"sleeves": [], "sheets": [], "redraw": [], "scales": {}}
        held = [("filed", [dict(p, floor="5th") for p in G.FILED]), ("post_co", [dict(p) for p in G.OWNER])]

        async def pages(pid):
            return held, {f: {"r2_key": f"k/{f}"} for f in ("mech", "ar", "own", "plumb")}

        async def go():
            await server.run_plan_glyph_pass(G.PID, current_user=G.ADMIN)
            for _ in range(1000):
                if G.PID not in server._GLYPH_PASS_RUNNING:
                    break
                await asyncio.sleep(0.01)
        with ExitStack() as st:
            self._server_pass(st)
            st.enter_context(patch.object(server, "_glyph_pages", pages))
            st.enter_context(patch.object(SL, "read_sleeve_sheets", read))
            st.enter_context(patch.object(C, "structure_pass", lambda *a, **k: {"rows": [], "by_track": {}, "clash_input": []}))
            asyncio.run(go())
        mine = {str(p["_id"]) for p in G.FILED} - {str(p["_id"]) for p in G.OWNER}      # (one page is in both sets)
        self.assertTrue(mine and {seen.get(i) for i in mine} == {"5th"}, seen)

    def test_the_pass_hands_over_the_notes_a_sheet_prints(self):
        """The engineer's size limit for openings left off the structural plan stands in the sheet's stored notes: without them every opening over the
        limit went from the engineer's part of the list to "check on site", and the list said that no limit was found."""
        seen = {}
        note = "1. SEE PLANS.\n5. OPENINGS 1'-4\" AND LESS ARE GENERALLY NOT SHOWN ON THE STRUCTURAL DRAWINGS."

        def facts(by_track, open_page):
            seen["notes"] = {str(p["page_id"]): p.get("notes") for _t, ps in by_track for p in ps}
            return {"by_track": {}}
        held = [("filed", [dict(p, notes=note) for p in G.FILED]), ("post_co", [dict(p) for p in G.OWNER])]

        async def pages(pid):
            return held, {f: {"r2_key": f"k/{f}"} for f in ("mech", "ar", "own", "plumb")}

        async def go():
            await server.run_plan_glyph_pass(G.PID, current_user=G.ADMIN)
            for _ in range(1000):
                if G.PID not in server._GLYPH_PASS_RUNNING:
                    break
                await asyncio.sleep(0.01)
        with ExitStack() as st:
            self._server_pass(st)
            st.enter_context(patch.object(server, "_glyph_pages", pages))
            st.enter_context(patch.object(C, "opening_facts", facts))
            st.enter_context(patch.object(SL, "read_sleeve_sheets", lambda *a, **k: {"sleeves": [], "sheets": [], "redraw": [], "scales": {}}))
            st.enter_context(patch.object(C, "structure_pass", lambda *a, **k: {"rows": [], "by_track": {}, "clash_input": [{"element": "column"}]}))
            asyncio.run(go())
        mine = {str(p["_id"]) for p in G.FILED} - {str(p["_id"]) for p in G.OWNER}
        self.assertTrue(mine and {(seen.get("notes") or {}).get(i) for i in mine} == {note}, seen)

    def test_the_pass_knows_a_page_as_well_as_the_file_list_does(self):
        """Which sheets were not read is asked of each page's own words, kind and number (lib.plan_unread_sheets). The pass hands its readers a page
        without them: the title sheet of a set then "may show more floors", and a mechanical number nobody is sure of counted as proof."""
        from lib import plan_unread_sheets as U
        letter = {"sheet_number": None, "sheet_title": "RE: 12 MAIN STREET", "sheet_type": "notes", "raw_text": "Dear Sir, we write to you about the building. " * 4}
        unsure = {"sheet_number": "M-103", "sheet_title": None, "title_read": None, "sheet_number_sure": False, "raw_text": "x"}
        rows = [dict(p, **(letter if i == 0 else unsure if i == 1 else {})) for i, p in enumerate(G.FILED)]
        seen = {}

        def read(by_track, open_page, **_k):
            seen.update({str(p["page_id"]): p for t, ps in by_track if t == "filed" for p in ps})
            return {"sleeves": [], "sheets": [], "redraw": [], "scales": {}}

        async def pages(pid):
            return [("filed", rows)], {f: {"r2_key": f"k/{f}"} for f in ("mech", "ar", "own", "plumb")}

        async def go():
            await server.run_plan_glyph_pass(G.PID, current_user=G.ADMIN)
            for _ in range(1000):
                if G.PID not in server._GLYPH_PASS_RUNNING:
                    break
                await asyncio.sleep(0.01)
        with ExitStack() as st:
            self._server_pass(st)
            st.enter_context(patch.object(server, "_glyph_pages", pages))
            st.enter_context(patch.object(SL, "read_sleeve_sheets", read))
            st.enter_context(patch.object(C, "structure_pass", lambda *a, **k: {"rows": [], "by_track": {}, "clash_input": []}))
            asyncio.run(go())
        got = [U.something_else(seen[str(p["_id"])]) for p in rows[:2]]
        self.assertEqual(got, [True, False])
        self.assertEqual(got, [U.something_else(p) for p in rows[:2]])

    def test_the_file_list_is_asked_for_the_floor(self):
        asked = {}

        class Find:
            async def to_list(self, *_a):
                return []

        class Coll:
            def __init__(self, name):
                self.name = name

            def find(self, _flt, fields=None, *_a, **_k):
                asked[self.name] = fields or {}
                return Find()

        class Db:
            document_page_index, project_files = Coll("pages"), Coll("files")

        async def nothing(*_a, **_k):
            return []
        with patch.object(server, "db", Db()), patch.object(server, "_finish_switches", nothing), patch.object(server, "_live_plan_file_ids", nothing):
            asyncio.run(server._glyph_inputs(G.PID))
        self.assertEqual(asked["pages"].get("floor"), 1)
