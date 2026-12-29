"""A project's address is corrected: the building number and lot are looked up again with it, shown before they are saved, and what was kept for
the old building is put away and never mixed in. And the quiet line when the drawings print another address. Addresses here are made up; the
city's list is a stand-in."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

import plan_run_harness as H
from plan_run_harness import server
from lib import project_address as A

WEST = {"nyc_bin": "1000001", "bbl": "1000010001", "track_dob_status": True, "normalized_address": "900 WEST 299 STREET, New York, NY, USA"}
EAST = {"nyc_bin": "2000002", "bbl": "2000020002", "track_dob_status": True, "normalized_address": "900 EAST 299 STREET, Bronx, NY, USA"}
NONE = {"nyc_bin": None, "bbl": None, "track_dob_status": False, "normalized_address": None}


class World:
    def __init__(self):
        self.db, self.found, self.asked, self.synced = H.YieldingDB(), EAST, [], []
        self.client = H.Client()
        H.add_user(self.db, "a@t.test", "co")
        H.add_user(self.db, "s@t.test", "co", role="site_manager")
        self.pid = H.add_project(self.db, "co")
        self.project().update(address=WEST["normalized_address"], location=WEST["normalized_address"], nyc_bin=WEST["nyc_bin"], bbl=WEST["bbl"], track_dob_status=True,
                              additional_bins=["1000009"], dob_job_snapshot={"job": "old"}, last_dob_sync_at="x")
        for coll in A.OF_THE_BUILDING:
            self.db[coll].docs.append({"_id": f"{coll}-1", "project_id": self.pid, "company_id": "co", "raw_dob_id": "old", "raw_id": "old", "nyc_bin": WEST["nyc_bin"]})
        self.db[server.SOURCE_SYNC_STATE].docs.append({"_id": self.pid, "watch": {"bis_complaints": {"lot_bins": ["1000009"]}}})
        self.db["system_config"].docs += [{"_id": 1, "key": f"initial_scan_done:dob:{self.pid}"}, {"_id": 2, "key": f"initial_scan_done:dob:{self.pid}:1000001"},
                                          {"_id": 3, "key": "initial_scan_done:dob:other"}]

    def project(self):
        return next(p for p in self.db["projects"].docs if str(p["_id"]) == self.pid)

    async def look_up(self, address):
        self.asked.append(address)
        return dict(self.found)

    async def sync(self, project):
        self.synced.append(project.get("nyc_bin"))

    def ask(self, method, path, who="a@t.test", **kw):
        async def go():
            r = await self.client.request(who, method, f"/api/projects/{self.pid}{path}", **kw)
            await asyncio.sleep(0)
            return r
        with patch.object(server, "db", self.db), patch.object(server, "fetch_nyc_bin_from_address", self.look_up), \
                patch.object(server, "run_dob_sync_for_project", self.sync):
            return asyncio.run(go())

    def kept(self, coll):
        return {d["project_id"]: d["company_id"] for d in self.db[coll].docs}


class TheAddress(unittest.TestCase):
    def save(self, w, typed="900 East 299 St", **seen):
        got = w.ask("POST", "/address/look-up", json={"address": typed}).json()
        return got, w.ask("PUT", "/address", json={"address": typed, "seen": {**{k: got[k] for k in ("address", "nyc_bin", "bbl")}, **seen}})

    def test_the_look_up_shows_what_it_found_and_saves_nothing(self):
        w = World()
        before = dict(w.project())
        got = w.ask("POST", "/address/look-up", json={"address": "900 East 299 St"}).json()
        self.assertEqual((got["address"], got["nyc_bin"], got["bbl"], got["known"], got["differs"], got["same_building"]),
                         (EAST["normalized_address"], "2000002", "2000020002", True, False, False))
        self.assertEqual(got["now"]["nyc_bin"], "1000001")
        self.assertEqual(w.project(), before)

    def test_a_new_address_has_its_own_building_number_and_the_old_records_are_put_away(self):
        w = World()
        _got, r = self.save(w)
        self.assertEqual(r.status_code, 200, r.text)
        p = w.project()
        self.assertEqual((p["address"], p["location"], p["nyc_bin"], p["bbl"], p["bbl_source"]),
                         (EAST["normalized_address"],) * 2 + ("2000002", "2000020002", "address_lookup_at_change"))
        for k in ("additional_bins", "dob_job_snapshot", "last_dob_sync_at"):
            self.assertNotIn(k, p)
        self.assertEqual((p["address_history"][0]["address"], p["address_history"][0]["nyc_bin"]), (WEST["normalized_address"], "1000001"))
        for coll in A.OF_THE_BUILDING:                      # kept, and nobody who asks for this project or company gets them
            self.assertEqual(w.kept(coll), {f"former:1:{w.pid}": "former:co"}, coll)
        self.assertEqual(w.db[server.SOURCE_SYNC_STATE].docs, [])
        self.assertEqual([d["_id"] for d in w.db["system_config"].docs], [3])
        self.assertEqual(w.synced, ["2000002"])

    def test_back_to_the_old_address_brings_its_records_back(self):
        w = World()
        self.save(w)
        w.db["dob_logs"].docs.append({"_id": "new", "project_id": w.pid, "company_id": "co", "raw_dob_id": "new"})
        w.found = WEST
        self.save(w, "900 West 299 St")
        rows = {d["_id"]: (d["project_id"], d["company_id"]) for d in w.db["dob_logs"].docs}
        self.assertEqual(rows, {"dob_logs-1": (w.pid, "co"), "new": (f"former:2:{w.pid}", "former:co")})

    def test_an_address_the_city_does_not_know_empties_the_old_number(self):
        w = World()
        w.found = NONE
        got, r = self.save(w, "77 Nowhere Lane")
        self.assertEqual((got["known"], r.status_code), (False, 200))
        p = w.project()
        self.assertEqual((p["address"], p["nyc_bin"], p["bbl"], p["bbl_source"]), ("77 Nowhere Lane", None, None, None))

    def test_the_same_building_written_another_way_keeps_its_records(self):
        w = World()
        w.found = dict(WEST, normalized_address="900 WEST 299 STREET, Manhattan, New York, NY, USA")
        self.save(w, "900 W 299 St")
        self.assertEqual(w.kept("dob_logs"), {w.pid: "co"})
        self.assertEqual((w.project()["nyc_bin"], w.project()["additional_bins"], w.synced), ("1000001", ["1000009"], []))

    def test_another_answer_than_the_one_shown_is_not_saved(self):
        w = World()
        _got, r = self.save(w, nyc_bin="2000003")
        self.assertEqual((r.status_code, w.project()["nyc_bin"]), (409, "1000001"))
        self.assertEqual(w.ask("PUT", "/address", json={"address": "900 East 299 St"}).status_code, 400)

    def test_the_general_save_cannot_leave_the_old_number_either(self):
        w = World()
        r = w.ask("PUT", "", json={"address": "900 East 299 St"})
        self.assertEqual((r.status_code, w.project()["address"], w.project()["nyc_bin"]), (200, EAST["normalized_address"], "2000002"))
        self.assertEqual(w.kept("dob_logs"), {f"former:1:{w.pid}": "former:co"})

    def test_a_save_that_sends_the_same_address_along_touches_nothing(self):
        for found in (EAST, NONE, {**NONE, "reached": False}):
            w = World()
            w.found = found
            w.project().pop("last_dob_sync_at")
            before = {k: w.project().get(k) for k in ("address", "location", "nyc_bin", "bbl", "additional_bins", "address_history")}
            self.assertEqual(w.ask("PUT", "", json={"address": " " + WEST["normalized_address"].lower()}).status_code, 200)
            self.assertEqual({k: w.project().get(k) for k in before}, before)
            self.assertEqual((w.asked, w.kept("dob_logs")), ([], {w.pid: "co"}))

    def test_a_list_that_cannot_be_reached_changes_nothing_and_says_so(self):
        w = World()
        w.found = {**NONE, "reached": False}
        seen = {"address": "900 East 299 St", "nyc_bin": None, "bbl": None}
        for how in (("POST", "/address/look-up", {"address": "900 East 299 St"}), ("PUT", "/address", {"address": "900 East 299 St", "seen": seen}),
                    ("PUT", "", {"address": "900 East 299 St"})):
            r = w.ask(how[0], how[1], json=how[2])
            self.assertEqual(r.status_code, 503)
            self.assertIn("Nothing was changed", r.json()["detail"])
        self.assertEqual((w.project()["address"], w.project()["nyc_bin"], w.kept("dob_logs")), (WEST["normalized_address"], "1000001", {w.pid: "co"}))

    def test_the_same_lot_without_a_number_keeps_the_number_and_the_records(self):
        w = World()
        w.found = {**WEST, "nyc_bin": None, "normalized_address": "900 W 299 STREET, New York, NY, USA"}
        got, r = self.save(w, "900 W 299 St")
        self.assertEqual((r.status_code, got["same_building"], got["nyc_bin"]), (200, True, "1000001"))
        self.assertEqual((w.project()["nyc_bin"], w.kept("dob_logs")), ("1000001", {w.pid: "co"}))

    def test_who_may(self):
        w = World()
        for method, path in (("POST", "/address/look-up"), ("PUT", "/address")):
            self.assertEqual(w.ask(method, path, who="s@t.test", json={"address": "900 East 299 St", "seen": {}}).status_code, 403)
        self.assertEqual(w.asked, [])

    def test_the_citys_list_answering_with_another_place_is_said(self):
        for typed, found, want in (("900 East 299 St", "900 WEST 299 STREET, New York, NY, USA", True), ("900 E 299th Street", "900 EAST 299 STREET, Bronx, NY, USA", False),
                                   ("902 East 299 St", "900 EAST 299 STREET", True), ("60 Oakum Street", "60 OAKUM PLACE, Queens", True), ("60 Oakum", "60 OAKUM PLACE, Queens", False)):
            self.assertEqual(A.differs(typed, found), want, typed)


class WhatTheDrawingsSay(unittest.TestCase):
    TITLE = "PROPOSED BUILDING\n{a}\nBRONX, NY 10400\nDRAWN BY"
    FIRM = "\n12 Drafting Ave\nQueens, NY 11000\nT 555-555-0100"

    def say(self, mine, texts):
        return A.drawings_say(mine, *A.printed(texts))

    def test_the_other_side_of_the_street(self):
        texts = [self.TITLE.format(a="900 EAST 299TH STREET") + self.FIRM] * 30 + ["NOTES 100 FEET OF WIDE STREET" + self.FIRM] * 30
        self.assertEqual(self.say("900 WEST 299 STREET, New York, NY, USA", texts), "900 East 299th Street, Bronx")
        self.assertEqual(self.say("902 East 299 St", texts), "900 East 299th Street, Bronx")
        for same in ("900 E 299 St", "900 EAST 299 STREET, Bronx, NY, USA", "", "The corner job"):
            self.assertIsNone(self.say(same, texts), same)

    def test_nothing_is_said_when_it_is_not_clear(self):
        few = [self.TITLE.format(a="900 EAST 299TH STREET")] * 9 + ["NOTES"] * 9
        self.assertIsNone(self.say("900 West 299 St", few))
        two = [self.TITLE.format(a="900 EAST 299TH STREET")] * 20 + [self.TITLE.format(a="910 WEST 299TH STREET")] * 18
        self.assertIsNone(self.say("900 West 299 St", two))
        self.assertIsNone(self.say("5 Elm Lane", ["PLAN" + self.FIRM] * 40))                          # a firm's own address is not the job's
        both = [self.TITLE.format(a="900 EAST 299TH STREET")] * 30 + [self.TITLE.format(a="900 WEST 299TH STREET")] * 10
        self.assertIsNone(self.say("900 West 299 St", both))                                          # some sheets agree with the project

    def test_the_line_changes_nothing(self):
        w = World()
        w.db["document_page_index"].docs += [{"_id": f"p{i}", "project_id": w.pid, "superseded_by": None, "raw_text": self.TITLE.format(a="900 EAST 299TH STREET")} for i in range(20)]
        before = dict(w.project())
        got = w.ask("GET", "/plan-address").json()
        self.assertEqual(got, {"drawings": "900 East 299th Street, Bronx", "project": "900 WEST 299 STREET, New York", "may_edit": True})
        self.assertEqual(w.project(), before)


if __name__ == "__main__":
    unittest.main()
