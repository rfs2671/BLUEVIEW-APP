"""A project's address is corrected: the building number and lot are looked up again with it, shown before they are saved, and what was kept for
the old building is put away and never mixed in. And the quiet line when the drawings print another address. Addresses here are made up; the
city's list is a stand-in."""
from __future__ import annotations

import asyncio
import random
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


class Enough(Exception):
    """Stops a sync at the point the test looks at."""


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

    def test_the_project_is_called_by_its_address(self):
        w = World()
        w.project()["name"] = "Another Job"
        _got, r = self.save(w)
        self.assertEqual((r.json()["name"], w.project()["name"]), ("900 East 299 Street, Bronx",) * 2)
        self.assertEqual(w.project()["address_history"][-1]["name"], "Another Job")
        w = World()                                         # the address is right and only the name is another one
        w.project()["name"], w.found = "Another Job", WEST
        _got, r = self.save(w, "900 West 299 St")
        self.assertEqual((w.project()["name"], w.project()["nyc_bin"], w.kept("dob_logs")), ("900 West 299 Street, New York", "1000001", {w.pid: "co"}))
        w = World()                                         # a save of the whole project with a new address: an old name does not stay beside it
        self.assertEqual(w.ask("PUT", "", json={"address": "900 East 299 St", "name": "Another Job"}).status_code, 200)
        self.assertEqual(w.project()["name"], "900 East 299 Street, Bronx")

    def test_what_was_typed_can_be_kept_when_the_city_answers_with_another_place(self):
        w = World()
        w.found = WEST
        typed = "900 East 299th Street, Bronx"
        self.assertTrue(w.ask("POST", "/address/look-up", json={"address": typed}).json()["differs"])
        r = w.ask("PUT", "/address", json={"address": typed, "seen": {"address": typed, "nyc_bin": None, "bbl": None}, "as_typed": True})
        p = w.project()
        self.assertEqual((r.status_code, p["address"], p["name"], p["nyc_bin"], p["bbl"]), (200, typed, typed, None, None))
        self.assertEqual(w.kept("dob_logs"), {f"former:1:{w.pid}": "former:co"})

    def test_another_building_is_never_taken_without_a_look(self):
        w = World()                                         # a save of the whole project: nobody looked at the answer
        w.found = {**WEST, "normalized_address": "9 WEST 299 STREET, New York, NY, USA", "nyc_bin": "3000003"}
        self.assertEqual(w.ask("PUT", "", json={"address": "900 East 299 St, Bronx"}).status_code, 200)
        self.assertEqual((w.project()["address"], w.project()["nyc_bin"]), ("900 East 299 St, Bronx", None))

    def test_a_new_project_neither(self):
        async def none(*_a, **_k):
            return {"chase_sundays_default": True}
        for found, want in ((EAST, ("900 EAST 299 STREET, Bronx, NY, USA", "900 East 299 Street, Bronx", "2000002", "2000020002")),
                            (WEST, ("900 E 299 St, Bronx, NY, USA", "900 E 299 St, Bronx", None, None))):
            w = World()
            w.found, typed = found, "900 E 299 St, Bronx, NY, USA"

            async def go():
                return await w.client.request("a@t.test", "POST", "/api/projects", json={"name": typed, "address": typed, "location": typed})
            with patch.object(server, "db", w.db), patch.object(server, "fetch_nyc_bin_from_address", w.look_up), patch.object(server, "_whatsapp_company_settings", none):
                r = asyncio.run(go())
            self.assertEqual(r.status_code, 200, r.text)
            p = w.db["projects"].docs[-1]
            self.assertEqual((p["address"], p["name"], p["nyc_bin"], p["bbl"]), want)
            self.assertEqual(p.get("address_unmatched"), None if want[2] else "unseen")

    def test_words_that_fit_two_places_are_no_answer(self):
        first = {**EAST, "normalized_address": "100 OAK STREET, Bronx, NY, USA"}
        other = {"normalized_address": "100 OAK STREET, Staten Island, NY, USA", "bbl": "5000050005"}
        same_lot = {"normalized_address": "100 OAK STREET, Bronx, NY, USA", "bbl": first["bbl"]}
        self.assertEqual(A.also_fit("100 Oak Street", first, [same_lot, other, {"normalized_address": "102 OAK STREET, Bronx", "bbl": "2000020009"}]), [other["normalized_address"]])
        self.assertEqual(A.also_fit("100 Oak Street, Bronx", first, [other]), [])
        w = World()
        w.found = {**first, "also": [other["normalized_address"]]}
        self.assertTrue(w.ask("POST", "/address/look-up", json={"address": "100 Oak Street"}).json()["differs"])
        self.assertEqual(w.ask("PUT", "", json={"address": "100 Oak Street"}).status_code, 200)
        self.assertEqual((w.project()["address"], w.project()["nyc_bin"], w.project()["address_unmatched"]), ("100 Oak Street", None, "unseen"))
        # a person looks, and takes the city's answer: the mark is gone
        self.save(w, "100 Oak Street")
        self.assertEqual((w.project()["nyc_bin"], w.project().get("address_unmatched")), ("2000002", None))

    def test_the_mark_that_somebody_must_look_ends_when_they_did(self):
        w = World()
        w.found, typed = WEST, "900 East 299th Street, Bronx"
        self.assertEqual(w.ask("PUT", "", json={"address": typed}).status_code, 200)
        self.assertEqual((w.project()["address"], w.project()["address_unmatched"]), (typed, "unseen"))
        self.assertEqual(w.ask("GET", "").json()["address_unmatched"], "unseen")
        r = w.ask("PUT", "/address", json={"address": typed, "seen": {"address": typed, "nyc_bin": None, "bbl": None}, "as_typed": True})
        self.assertEqual((r.status_code, w.project()["address_unmatched"], w.project()["nyc_bin"]), (200, "kept", None))

    def sync(self, project, records):
        """The city's records looked up for a project, as the save and the nightly look do it. -> (its building number after, the records it went on with)"""
        w, went_on = World(), []
        w.project().update({"address_unmatched": None, **project})

        async def by_street(_bin, _address="", _answered=None):
            return [dict(r) for r in records]

        async def with_site(_pid, _bin, rows, *_a, **_k):
            went_on.append([r["bin"] for r in rows])
            return []
        with patch.object(server, "db", w.db), patch.object(server, "_query_dob_apis", by_street), patch.object(server, "_with_site_bins", with_site):
            asyncio.run(server.run_dob_sync_for_project(dict(w.project())))
        return went_on[0]

    def healed(self, project, records):
        w = World()
        w.project().update({"address_unmatched": None, **project})

        async def by_street(_bin, _address="", _answered=None):
            return [dict(r) for r in records]

        async def as_is(_pid, _bin, rows, *_a, **_k):
            return rows
        with patch.object(server, "db", w.db), patch.object(server, "_query_dob_apis", by_street), patch.object(server, "_with_site_bins", as_is), \
                patch.object(server, "_bis_owns_complaints", side_effect=Enough):
            try:
                asyncio.run(server.run_dob_sync_for_project(dict(w.project())))
            except Enough:                                  # the building number is settled: what the sync does with the records is not looked at here
                pass
        return w.project()["nyc_bin"]

    def test_a_search_by_street_never_brings_another_boroughs_building(self):
        rec = lambda b: {"_record_type": "complaint", "_id_field": "complaint_number", "complaint_number": b, "bin": b, "status": "ACTIVE"}      # noqa: E731
        there, here = rec("3000777"), rec("2000777")
        bare = {"nyc_bin": None, "bbl": None, "nyc_bbl": None}
        bronx, nowhere = {**bare, "address": "900 East 299th Street, Bronx"}, {**bare, "address": "900 East 299th Street"}
        self.assertEqual(self.sync(bronx, [there, there, here]), ["2000777"])
        self.assertEqual(self.healed(bronx, [there, there, here]), "2000777")
        self.assertIsNone(self.healed(bronx, [there] * 3))
        for mark in ("kept", "unseen"):                     # the person was told: no building number. It stays so until a person gives one
            self.assertIsNone(self.healed({**bronx, "address_unmatched": mark}, [there, there, here]))
            self.assertEqual(self.sync({**bronx, "address_unmatched": mark}, [there, here]), ["2000777"])
            self.assertEqual(self.sync({**nowhere, "address_unmatched": mark}, [there, here]), [])

    def test_a_refused_save_leaves_the_address_and_everything_of_it(self):
        for body in ({"legal_hold": True}, {"job_completion_date": "2020-01-01"}, {"no_completion_reason": "none"}):
            w = World()
            before = dict(w.project())
            r = w.ask("PUT", "", json={"address": "900 East 299 St", **body})
            self.assertEqual(r.status_code, 400, r.text)
            self.assertEqual((w.project(), w.kept("dob_logs"), w.synced), (before, {w.pid: "co"}, []), body)

    def test_a_look_at_the_records_of_the_old_building_saves_nothing_after_the_change(self):
        """The city's records are being read for the old building when its address is corrected: what comes back is not the new building's."""
        w = World()
        old = dict(w.project())
        rows = [{"_record_type": "complaint", "_id_field": "complaint_number", "complaint_number": f"C{i}", "bin": WEST["nyc_bin"], "status": "ACTIVE",
                 "date_entered": "01/02/2026"} for i in range(3)]

        async def slow(_bin, _address="", _answered=None):
            await w.client.request("a@t.test", "PUT", f"/api/projects/{w.pid}", json={"address": "900 East 299 St"})
            return [dict(r) for r in rows]

        async def as_is(_pid, _bin, got, *_a, **_k):
            return got

        async def nothing(_project):
            return None

        async def go():
            real = server.run_dob_sync_for_project
            with patch.object(server, "db", w.db), patch.object(server, "fetch_nyc_bin_from_address", w.look_up), patch.object(server, "_query_dob_apis", slow), \
                    patch.object(server, "_with_site_bins", as_is), patch.object(server, "run_dob_sync_for_project", nothing):
                return await real(old)
        self.assertEqual(asyncio.run(go()), [])
        self.assertEqual(w.project()["nyc_bin"], EAST["nyc_bin"])
        self.assertEqual([d["_id"] for d in w.db["dob_logs"].docs if d["project_id"] == w.pid], [])

    def test_only_a_change_to_another_building_stops_a_look(self):
        was = {"address": "9 OAK STREET"}
        gone = {"address": "7 ELM STREET", "address_history": [{"address": "9 OAK STREET", "same_building": False}]}
        for before, now, left in ((was, gone, True), (was, was, False), (was, None, False), ({}, gone, False), (was, {"address": "7 ELM STREET"}, False),
                                  (was, {"address": "9 OAK STREET, Bronx", "address_history": [{"address": "9 OAK STREET", "same_building": True}]}, False)):
            self.assertEqual(A.left_behind(before, now), left, (before, now))

    def test_everything_that_saves_city_records_asks_first(self):
        """Each function of the server that adds a row to the city's records checks that the project still is at that address."""
        import ast
        tree = ast.parse(Path(server.__file__).read_text(encoding="utf-8"))
        asks, adds = {}, set()
        for f in ast.walk(tree):
            if isinstance(f, ast.AsyncFunctionDef):
                calls = [ast.unparse(c.func) for c in ast.walk(f) if isinstance(c, ast.Call)]
                asks[f.name] = "_left_this_building" in calls
                adds |= {f.name} if any(c in ("db.dob_logs.insert_one", "db.dot_logs.insert_one") for c in calls) else set()
        self.assertEqual(adds, {"_ingest_311_for_project", "run_dob_sync_for_project", "run_bis_complaint_watch_for_project", "_bis_ecb_pass", "_dot_store"})
        self.assertEqual([f for f in adds - {"_dot_store"} | {"_dot_sync_tick"} if not asks[f]], [])      # _dot_store is called by the tick, which asks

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

    def test_which_answers_are_another_place(self):
        f = lambda label, bbl=None: {"normalized_address": label, "bbl": bbl}      # noqa: E731
        for typed, found, other in (
                ("58 Oak Place, Valley", f("5 OAK PLACE, Brooklyn"), True), ("9 East 299th Street", f("9 WEST 299 STREET"), True), ("9 E 299", f("9 EAST 299 STREET"), False),
                ("123-125 Oak St", f("123 OAK STREET"), False), ("37-12 73rd St", f("3712 73 STREET"), False), ("37-12 73rd St", f("37 73 STREET"), True),
                ("12A Oak St", f("12 OAK STREET"), False), ("9 Oak St", f(None), False), ("Oak Street", f("9 OAK STREET"), True),            # no number was typed
                ("9 299th Street", f("9 EAST 299 STREET"), True),                                                  # EAST or WEST was not typed: two buildings
                ("58-10 60 Street, Queens", f("58-10 60 PLACE, Queens, NY, USA"), True), ("60 Oakum", f("60 OAKUM PLACE, Queens"), False),
                ("100 Oak Street, Bronx", f("100 ELM AVENUE, Bronx, NY, USA"), True), ("200 Elm Ave", f("200 SOMEBODY ELSE BOULEVARD"), True),
                ("9 Saint Oakum's Pl", f("9 ST OAKUMS PLACE, Brooklyn"), False), ("9 Fifth Ave", f("9 5 AVENUE, New York, NY, USA"), False),
                # the borough: by its name, a post town, a post code, or the first digit of the lot
                ("100 Oak Street, Brooklyn", f("100 OAK STREET, Staten Island, NY, USA", "5000010001"), True), ("100 Oak Street, Brooklyn", f("100 OAK STREET", "3000010001"), False),
                ("100 Oak Street Brooklyn NY", f("100 OAK STREET, Brooklyn, NY, USA"), False), ("100 Oak Street Brooklyn", f("100 OAK STREET, Bronx, NY, USA"), True),
                ("100 Oak St, Flushing, NY, USA", f("100 OAK STREET, Queens, NY, USA"), False), ("100 Oak St, Flushing, NY 11300", f("100 OAK STREET, Bronx, NY, USA"), True),
                ("100 Oak St, New York, NY 11201", f("100 OAK STREET, Brooklyn, NY, USA"), False), ("100 Oak St, New York, NY", f("100 OAK STREET, Brooklyn, NY, USA"), True),
                ("100 Oak St, NY 10400", f("100 OAK STREET, Bronx, NY, USA"), False), ("100 Oak St", f("100 OAK STREET, Bronx, NY, USA"), False),
                ("857 Oak Pl, Valley Town, NY, USA", f("857 OAK PLACE, Brooklyn, NY, USA"), True), ("857 Oak Pl, NY 11580", f("857 OAK PLACE, Brooklyn, NY, USA"), True)):
            self.assertEqual(A.elsewhere(typed, found), other, (typed, found))

    def test_any_address_only_fits_itself(self):
        """Made-up addresses, each written five ways: every way fits its own entry in the city's list, and none fits an entry with one thing changed."""
        rnd = random.Random(29)
        towns = {"1": "Manhattan", "2": "Bronx", "3": "Brooklyn", "4": "Queens", "5": "Staten Island"}
        kinds = {"STREET": "St", "AVENUE": "Ave", "PLACE": "Pl", "ROAD": "Rd", "COURT": "Ct"}
        names = ["OAKUM", "MARLOW HILL", "299", "71", "TERN"]
        for _ in range(1500):
            n, d, name, kind, b = rnd.randint(1, 4000), rnd.choice(["", "EAST ", "WEST "]), rnd.choice(names), rnd.choice(list(kinds)), rnd.choice(list(towns))
            entry = lambda n=n, d=d, name=name, kind=kind, b=b: {"normalized_address": f"{n} {d}{name} {kind}, {towns[b]}, NY, USA", "bbl": b + "000010001"}      # noqa: E731
            th = name + "th" if name.isdigit() and name != "71" else name + "st" if name == "71" else name.title()
            short = f"{n} {d[:1]}{' ' if d else ''}{th} {kinds[kind]}"
            for typed in (f"{n} {d}{name} {kind}, {towns[b]}, NY, USA", f"{short}, {towns[b]}", f"{short} {towns[b]} NY", f"{short}., {towns[b].upper()}, NY", f"{n}  {d.title()}{name.title()} {kind.title()}, {towns[b]}"):
                self.assertFalse(A.elsewhere(typed, entry()), (typed, entry()))
                for other in (entry(n=n + 1), entry(d="EAST " if d != "EAST " else ""), entry(name=rnd.choice([x for x in names if x != name])),
                              entry(kind=rnd.choice([x for x in kinds if x != kind])), entry(b=rnd.choice([x for x in towns if x != b]))):
                    self.assertTrue(A.elsewhere(typed, other), (typed, other))

    def test_what_a_project_is_called(self):
        for address, name in (("9 EAST 299 STREET, Bronx, NY, USA", "9 East 299 Street, Bronx"), ("9 East 299th Street, The Bronx, NY, USA", "9 East 299th Street, Bronx"), ("9 Oak St", "9 Oak St"),
                              ("37-12 73RD STREET, Queens, NY, USA", "37-12 73rd Street, Queens"), ("9 Oak St, NY 10001", "9 Oak St"), ("", "")):
            self.assertEqual(A.name_of(address), name)

    def test_an_address_on_under_half_of_the_sheets(self):
        job, office, bare = "900 EAST 299TH ST\nBRONX", "12 OAK AVENUE\nBRONX", "GENERAL NOTES"
        for sheets, said in (([job] * 45 + [office] * 4 + [bare] * 51, "900 East 299th St, Bronx"),       # alone, and nothing near it
                             ([job] * 45 + [office] * 20 + [bare] * 35, None),                            # two addresses: which one is the job's is not clear
                             ([job] * 30 + [bare] * 70, None),                                            # too few
                             ([job] * 45 + ["7 ELM PLACE\nBROOKLYN"] + [bare] * 54, None)):               # the project's own is printed too
            self.assertEqual(A.drawings_say("7 ELM PLACE, Brooklyn, NY, USA", *A.printed(sheets)), said)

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
