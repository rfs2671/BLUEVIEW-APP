"""A DOOR AND WINDOW SCHEDULE THE PASS READ OFF ITS SHEET REACHES THE TAKEOFF.

An elevation-style schedule (one panel and one tag bubble per type) has no
stored schedule record: the glyph pass reads it off the sheet
(lib.plan_openings.page_schedules) and counts the tags against it. The takeoff
and the count gate build their door and window families at question time from
STORED records only, so a project whose schedule is of that form had 206 stored
opening rows and no Doors & windows line at all - neither confirmed nor
refused. The pass now keeps what it read (plan_opening_schedules) and the
question-time families include it.

Synthetic inputs only: no drawing content.
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
from lib import plan_takeoff_cache as TC  # noqa: E402
import tests.test_a_door_is_counted_by_its_tag as D  # noqa: E402

PID = D.PID
DOOR, WINDOW = "DOOR SCHEDULE", "WINDOW SCHEDULE"
COLLECTION = "plan_opening_schedules"

# the shape page_schedules returns: no columns, no rows, the marks read off the sheet
READ = [
    {"name": DOOR, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
     "form": "panels_text", "marks": ["D1", "F2", "G2", "F4"], "qty": {}, "shapes": {},
     "read_from": ["A-402.00"]},
    {"name": WINDOW, "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-402.00",
     "form": "panels_text", "marks": ["W1"], "qty": {}, "shapes": {}, "read_from": ["A-402.00"]},
]


def _world_rows(refused_sheet=True):
    """A-101: D1 1, F2 2, W1 3.  A-102: F2 1, W1 2.  G2 and F4 placed nowhere
    (printed in the schedule; the plans' symbols were not read)."""
    rows = (D._rows("filed", "101", DOOR, [("D1", "non-unit:PUBLIC"), ("F2", "non-unit:PUBLIC"),
                                           ("F2", "non-unit:PUBLIC")])
            + D._rows("filed", "101", WINDOW, [("W1", "non-unit:PUBLIC")] * 3)
            + D._rows("filed", "100", DOOR, [("F2", "non-unit:PUBLIC")])
            + D._rows("filed", "100", WINDOW, [("W1", "non-unit:PUBLIC")] * 2)
            + ([D._refusal("filed", "A-105.00", "doors and windows not read: A-105.00 (PROPOSED 5TH, "
                                               "6TH, 7TH FLOOR PLAN) names 3 levels (5, 6, 7) and its "
                                               "drawings are not separated with proof")] if refused_sheet else []))
    for r in rows:                      # counted from tag symbols on a plan with no door/window layers
        if r["payload"].get("kind") == "opening" and r.get("glyph_status") == "resolved":
            r["payload"].update(count_confirmed=True, count_basis="tag_symbol")
    return D._numbered(rows)


HEALTH = [
    {"kind": "tag_count_refused", "sheet": "A-101.00", "subject": "G2", "track": "filed",
     "detail": "G2 on A-101.00 (filed set): not counted - the text layer prints it 4 more time(s) than a "
               "tag symbol was read for (0 tag symbol(s) read, 4 printed outside tables)"},
    {"kind": "schedule_tag_not_proven", "sheet": "A-402.00", "subject": "F4", "family": DOOR,
     "detail": "F4 (DOOR SCHEDULE): in the schedule, but not counted - the schedule draws it as a rect "
               "but no plan prints it in one"},
]


def _evidence(with_read: bool, health=(), refused_sheet=True):
    db = AsyncFakeDB()
    rows = _world_rows(refused_sheet)
    for h in health:
        db.plan_set_health.docs.append(dict(h, project_id=PID))
    for r in rows:
        db.plan_records.docs.append(dict(r, project_id=PID))
    if with_read:
        for s in READ:
            db[COLLECTION].docs.append(dict(s, project_id=PID))
    pages = sorted({r["page_id"] for r in rows})

    async def page_ids(_pid):
        return pages
    with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
        return asyncio.run(server._glyph_evidence(PID, "", everything=True))


def _dw(lines):
    return [ln for ln in lines if ln.trade == TX.DOORS_WINDOWS]


class TheTakeoffHasTheLinesThePassCounted(unittest.TestCase):

    def test_a_page_read_schedule_gives_doors_and_windows_lines(self):
        t = TX.build(_evidence(True), [], {})
        lines = _dw(t.lines) + _dw(t.refused)
        self.assertTrue(lines, "no Doors & windows line: the schedule the pass read never reached the takeoff")
        said = {(ln.item, ln.tag) for ln in lines}
        self.assertTrue(any(i == DOOR for i, _t in said) and any(i == WINDOW for i, _t in said), said)

    def test_a_mark_with_no_located_symbol_is_refused_by_name(self):
        t = TX.build(_evidence(True), [], {})
        refused = {ln.tag for ln in _dw(t.refused)}
        self.assertTrue({"Type G2", "Type F4"} & refused or {"G2", "F4"} & refused, refused)

    def test_no_read_schedule_no_lines_as_before(self):
        t = TX.build(_evidence(False), [], {})
        self.assertEqual(_dw(t.lines) + _dw(t.refused), [])


class TheRulesTheTakeoffFollows(unittest.TestCase):
    """Operator ruling 2026-12-14: a proven tag count on a layerless set is
    CONFIRMED with "placement not proven"; any tag not proven is refused by
    name with the reason."""

    def setUp(self):
        self.t = TX.build(_evidence(True, HEALTH), [], {})
        self.ok = _dw(self.t.lines)
        self.no = _dw(self.t.refused)

    def test_a_confirmed_floor_count_says_placement_not_proven(self):
        f2 = [ln for ln in self.ok if ln.tag == "F2" and ln.scope == "Floor"]
        self.assertEqual(sorted(ln.qty for ln in f2), [1, 2])
        for ln in f2:
            self.assertIn("placement not proven", ln.check)

    def test_a_tag_refused_on_a_floor_is_refused_there_by_name_with_the_reason(self):
        g2 = [ln for ln in self.no if ln.tag == "G2" and ln.scope == "Floor"]
        self.assertEqual(len(g2), 1)
        self.assertIn("0 tag symbol(s) read, 4 printed", g2[0].reason)
        self.assertEqual(g2[0].sheets, "A-101.00")

    def test_a_mark_no_plan_prints_is_refused_with_the_passs_reason(self):
        f4 = [ln for ln in self.no if ln.tag == "F4" and ln.scope == "Building"]
        self.assertEqual(len(f4), 1)
        self.assertIn("no plan prints it in one", f4[0].reason)

    def test_an_unread_floor_refuses_every_building_total_and_says_which_sheet(self):
        self.assertFalse([ln for ln in self.ok if ln.scope == "Building"])
        b = [ln for ln in self.no if ln.tag == "F2" and ln.scope == "Building"]
        self.assertEqual(len(b), 1)
        self.assertIn("A-105.00", b[0].reason)
        self.assertIn("names 3 levels (5, 6, 7)", b[0].reason)

    def test_the_floors_that_were_read_are_still_confirmed_beside_the_refused_one(self):
        self.assertTrue([ln for ln in self.ok if ln.tag == "F2"])

    def test_a_tag_refused_on_one_floor_is_never_a_confirmed_building_total(self):
        """No sheet is unread here, so only the refused tag stands between the
        floors read and a building figure: G2 has one floor refused, F2 none."""
        t = TX.build(_evidence(True, HEALTH, refused_sheet=False), [], {})
        ok = {ln.tag: ln.qty for ln in _dw(t.lines) if ln.scope == "Building"}
        self.assertEqual(ok.get("F2"), 3)
        self.assertNotIn("G2", ok)
        self.assertTrue([ln for ln in _dw(t.refused) if ln.tag == "G2" and ln.scope == "Floor"])


class ATagTwoSchedulesListIsRefusedNotAbsent(unittest.TestCase):

    def test_it_is_a_refused_line_in_each_family_that_lists_it(self):
        read = [dict(READ[0], marks=["D1", "F2", "G9"]),
                {"name": "INTERIOR DOORS SCHEDULE", "columns": [], "rows": [], "tier": "text_layer",
                 "sheet_number": "A-402.00", "form": "panels_text", "marks": ["G9", "F7"], "qty": {},
                 "shapes": {}, "read_from": ["A-402.00"]}]
        db = AsyncFakeDB()
        rows = _world_rows(False)
        for r in rows:
            db.plan_records.docs.append(dict(r, project_id=PID))
        for sc in read:
            db[COLLECTION].docs.append(dict(sc, project_id=PID))
        db.plan_set_health.docs.append({"project_id": PID, "kind": "tag_in_two_schedules", "subject": "G9",
                                        "sheet": "A-402.00", "detail": "G9 is listed by more than one "
                                        "door/window schedule; it is counted in none"})
        pages = sorted({r["page_id"] for r in rows})

        async def page_ids(_pid):
            return pages
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
            ev = asyncio.run(server._glyph_evidence(PID, "", everything=True))
        g9 = [(ln.item, ln.reason) for ln in _dw(TX.build(ev, [], {}).refused) if ln.tag == "G9"]
        self.assertEqual(sorted(i for i, _r in g9), [DOOR, "INTERIOR DOORS SCHEDULE"])
        self.assertTrue(all("counted in none" in r for _i, r in g9))


class AFailedReadOfThePassSchedulesLosesNothingElse(unittest.TestCase):
    """The new collection is unreadable: the other evidence stands, the failure
    is logged with its repr, and the doors and windows are refused by name."""

    def _broken(self):
        db = AsyncFakeDB()
        rows = _world_rows(False)
        for r in rows:
            db.plan_records.docs.append(dict(r, project_id=PID))
        # the equipment's own evidence, so a lost-everything failure would show
        db.plan_records.docs.append({"project_id": PID, "record_type": "schedule", "page_id": "pg-m",
                                     "sheet_number": "M-101.00", "tier": "schedule_cell",
                                     "payload": {"name": "FAN SCHEDULE",
                                                 "columns": [{"header": "TAG", "role": "identifier"}],
                                                 "rows": [["EF-1"]]}})
        pages = sorted({r["page_id"] for r in rows} | {"pg-m"})
        real = db[COLLECTION]

        class Boom:
            def find(self, *a, **k):
                raise TimeoutError()
        orig = type(db).__getitem__

        def getitem(self, name):
            return Boom() if name == COLLECTION else orig(self, name)

        async def page_ids(_pid):
            return pages
        return db, real, getitem, page_ids

    def test_the_other_evidence_stands_and_the_doors_are_refused_by_name(self):
        db, _real, getitem, page_ids = self._broken()
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids), \
                patch.object(type(db), "__getitem__", getitem), \
                self.assertLogs(server.logger, "WARNING") as logs:
            ev = asyncio.run(server._glyph_evidence(PID, "", everything=True))
        self.assertTrue(any("TimeoutError()" in m for m in logs.output), logs.output)
        self.assertTrue([r for r in ev if r.get("record_type") == S.GLYPH_CENSUS
                         and r.get("family") == "FAN SCHEDULE"], "the equipment evidence was lost")
        t = TX.build(ev, [], {})
        said = [ln for ln in _dw(t.refused) if ln.item == "Door and window schedules"]
        self.assertEqual(len(said), 1)
        self.assertIn("the pass's schedule reading could not be read", said[0].reason)
        self.assertIn("TimeoutError()", said[0].reason)

    def test_the_count_families_read_still_raises(self):
        db, _real, getitem, page_ids = self._broken()
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids), \
                patch.object(type(db), "__getitem__", getitem):
            with self.assertRaises(TimeoutError):
                asyncio.run(server.plan_count_families(PID))


class TheQuestionTimeFamiliesIncludeIt(unittest.TestCase):

    def test_the_count_gate_knows_the_family(self):
        db = AsyncFakeDB()
        db[COLLECTION].docs.extend(dict(s, project_id=PID) for s in READ)

        async def page_ids(_pid):
            return ["pg1"]
        with patch.object(server, "db", db), patch.object(server, "_glyph_page_ids", page_ids):
            got = asyncio.run(server.plan_count_families(PID))
        self.assertEqual(got.get(DOOR), ["D1", "F2", "G2", "F4"])


class ThePassKeepsWhatItRead(unittest.TestCase):

    def test_a_write_replaces_the_projects_set_and_keeps_one_of_each(self):
        db = AsyncFakeDB()
        db[COLLECTION].docs.append({"project_id": PID, "name": "OLD"})
        db[COLLECTION].docs.append({"project_id": "other", "name": "KEEP"})
        with patch.object(server, "db", db):
            n = asyncio.run(server._write_opening_schedules(PID, READ + [dict(READ[0])]))
        self.assertEqual(n, 2)
        names = sorted(d["name"] for d in db[COLLECTION].docs)
        self.assertEqual(names, sorted([DOOR, WINDOW, "KEEP"]))

    def test_a_pass_that_read_none_writes_none_and_drops_the_old(self):
        db = AsyncFakeDB()
        db[COLLECTION].docs.append({"project_id": PID, "name": "OLD"})
        with patch.object(server, "db", db):
            self.assertEqual(asyncio.run(server._write_opening_schedules(PID, [])), 0)
        self.assertEqual(db[COLLECTION].docs, [])

    def test_run_pass_returns_what_page_schedules_read(self):
        from lib import plan_glyph_pass as G
        from lib import plan_openings as O
        with patch.object(O, "page_schedules", lambda pages, op: (list(READ), [])):
            out = G.run_pass([], lambda p: None, [], [], track="filed")
        self.assertEqual([s["name"] for s in out["opening_schedules_read"]], [DOOR, WINDOW])


class TheCachedSummaryFollowsIt(unittest.TestCase):

    def test_the_fingerprint_changes_when_the_read_schedules_do(self):
        db = AsyncFakeDB()

        async def go():
            a = await server._takeoff_summary_fingerprint(PID)
            await db[COLLECTION].insert_one(dict(READ[0], project_id=PID, created_at="2026-12-17T10:00:00"))
            return a, await server._takeoff_summary_fingerprint(PID)
        with patch.object(server, "db", db):
            a, b = asyncio.run(go())
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
