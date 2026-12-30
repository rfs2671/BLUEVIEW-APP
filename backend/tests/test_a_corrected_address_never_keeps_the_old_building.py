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
from lib import drawings_job  # noqa: E402
from lib import project_address as A, rate_limits

WEST = {"nyc_bin": "1000001", "bbl": "1000010001", "track_dob_status": True, "normalized_address": "900 WEST 299 STREET, New York, NY, USA"}
EAST = {"nyc_bin": "2000002", "bbl": "2000020002", "track_dob_status": True, "normalized_address": "900 EAST 299 STREET, Bronx, NY, USA"}
NONE = {"nyc_bin": None, "bbl": None, "track_dob_status": False, "normalized_address": None}


class Enough(Exception):
    """Stops a sync at the point the test looks at."""


class World:
    def __init__(self):
        self.db, self.found, self.asked, self.synced = H.YieldingDB(), EAST, [], []
        self.client = H.Client()
        rate_limits.reset_counter()                         # (a test signs in for many worlds)
        server.auth_rate_limiter.reset()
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

    def test_a_town_outside_the_city_gets_no_building_of_the_city(self):
        none = dict(EAST, nyc_bin=None, bbl=None, normalized_address=None, reached=True)
        for typed, mark in (("857 Oak Place, Valley Town, NY", "unseen"), ("857 Oak Place, NY 11580", "unseen"), ("857 Oak Place, Brooklyn", None), ("857 Oak Place", None)):
            self.assertEqual(A.taken(typed, none).get("address_unmatched"), mark, typed)
            self.assertIsNone(A.taken(typed, {**none, "reached": False}).get("address_unmatched"), typed)       # the list was not reached: it said nothing
        rec = {"_record_type": "complaint", "_id_field": "complaint_number", "complaint_number": "1", "bin": "3000777", "status": "ACTIVE"}
        self.assertIsNone(self.healed({"nyc_bin": None, "bbl": None, "nyc_bbl": None, "address": "857 Oak Place, Valley Town, NY", "address_unmatched": "unseen"}, [rec] * 3))

    def test_a_neighbour_with_a_letter_is_no_second_place(self):
        """The city's list holds 100A and 98-100 beside 100, on lots of their own: where it answers with the number that was typed, that is the place."""
        first = {**EAST, "normalized_address": "100 OAK STREET, Bronx, NY, USA"}
        near = [{"normalized_address": f"{n} OAK STREET, Bronx, NY, USA", "bbl": f"200002001{i}", "nyc_bin": f"200001{i}"} for i, n in enumerate(("100A", "98-100", "100-102"))]
        for typed in ("100 Oak Street", "100 Oak St, Bronx", "100 OAK STREET, Bronx, NY, USA"):
            self.assertEqual(A.also_fit(typed, first, near), [], typed)
        # one building under two lots is one; two buildings are two
        twice = {"normalized_address": first["normalized_address"], "bbl": "2000020099"}
        self.assertEqual(A.also_fit("100 Oak Street", first, [{**twice, "nyc_bin": first["nyc_bin"]}]), [])
        for other in ("2000003", "", None):
            self.assertEqual(len(A.also_fit("100 Oak Street", first, [{**twice, "nyc_bin": other}])), 1)
        # the number itself on another lot is one; so is the building of the double number when the city has only such
        self.assertEqual(len(A.also_fit("100 Oak Street", first, near + [{"normalized_address": "100 OAK STREET, Queens, NY, USA", "bbl": "4000020010"}])), 1)
        self.assertEqual(len(A.also_fit("100 Oak St", {**EAST, "normalized_address": near[1]["normalized_address"]}, near[2:])), 1)

    def test_one_building_the_city_writes_in_several_ways(self):
        """"100 B'WAY" may stand before "100 BROADWAY": one lot and one building number, so the way that was typed is its name. Another building's never is."""
        of = lambda label, bbl="1000460003", n="1001024": {"normalized_address": label, "bbl": bbl, "nyc_bin": n}      # noqa: E731
        ny = ", New York, NY, USA"
        first, typed = of("100 B'WAY" + ny), "100 Broadway, Manhattan"
        self.assertTrue(A.elsewhere(typed, first))
        self.assertEqual(A.as_typed_of(typed, first, [of("100 BROADWAY" + ny)]), "100 BROADWAY" + ny)
        for other in (of("100 BROADWAY" + ny, bbl="1000460004"), of("100 BROADWAY" + ny, n="1001025"), of("102 BROADWAY" + ny), of("100 EAST BROADWAY" + ny)):
            self.assertEqual(A.as_typed_of(typed, first, [other]), first["normalized_address"], other)
        self.assertEqual(A.as_typed_of(typed, of("100 BROADWAY" + ny), [of("100 BWAY EAST" + ny)]), "100 BROADWAY" + ny)
        self.assertIsNone(A.as_typed_of(typed, of(None), [of("100 BROADWAY" + ny)]))

    def test_the_look_up_reads_the_whole_answer(self):
        """The same through the look-up itself, with the city's answer as it comes."""
        def feature(label, bbl, n):
            return {"properties": {"label": label, "addendum": {"pad": {"bbl": bbl, "bin": n}}}}

        def answer(*features):
            class Http:
                def __init__(self, *_a, **_k): pass
                async def __aenter__(self): return self
                async def __aexit__(self, *_a): return False
                async def get(self, *_a, **_k):
                    return type("R", (), {"status_code": 200, "json": lambda _s: {"features": list(features)}})()
            with patch.object(server, "ServerHttpClient", Http):
                return asyncio.run(server.fetch_nyc_bin_from_address("60 Marlow Centre Street, Manhattan"))
        ny = ", New York, NY, USA"
        got = answer(feature("60 MARLOW CENTER STREET" + ny, "1001600021", "1085748"), feature("60 MARLOW CENTRE STREET" + ny, "1001600021", "1085748"),
                     feature("60A MARLOW CENTRE STREET" + ny, "1001600022", "1085749"))
        self.assertEqual((got["normalized_address"], got["nyc_bin"], got["also"]), ("60 MARLOW CENTRE STREET" + ny, "1085748", []))
        got = answer(feature("60 MARLOW CENTER STREET" + ny, "1001600021", "1085748"), feature("60 MARLOW CENTRE STREET" + ny, "1001600022", "1085749"))
        self.assertTrue(A.taken("60 Marlow Centre Street, Manhattan", got)["address_unmatched"])

    def test_another_way_to_write_the_projects_own_address_never_empties_its_number(self):
        """A save of the whole project sends the address respelled, or without its borough. What the city's list says to that is no reason to put the building away."""
        oak = {**WEST, "normalized_address": "900 WEST 299 STREET, New York, NY, USA"}
        nothing = dict(EAST, nyc_bin=None, bbl=None, normalized_address=None)
        elsewhere = {**EAST, "normalized_address": "900 WEST 299 STREET, Bronx, NY, USA"}
        for typed in ("900 West 299th St", "900 W 299 St, New York, NY", "900 west 299 street, Manhattan"):
            for found in ({**oak, "also": [elsewhere["normalized_address"]]}, elsewhere, {**elsewhere, "also": [oak["normalized_address"]]}, nothing):
                w = World()
                w.project()["last_dob_sync_at"] = None
                w.found = found
                self.assertEqual(w.ask("PUT", "", json={"address": typed}).status_code, 200)
                p = w.project()
                self.assertEqual((p["nyc_bin"], p["bbl"], p.get("address_unmatched"), w.kept("dob_logs")), (WEST["nyc_bin"], WEST["bbl"], None, {w.pid: "co"}), (typed, found))
        w = World()                                         # one end of a double number is another number: a correction, and it is made
        w.project().update(address="123-125 OAK STREET, Bronx, NY, USA", nyc_bin="2000001", bbl="2000020001", last_dob_sync_at=None)
        w.found = {**EAST, "normalized_address": "125 OAK STREET, Bronx, NY, USA", "nyc_bin": "2000005", "bbl": "2000020005"}
        self.assertEqual(w.ask("PUT", "", json={"address": "125 Oak Street, Bronx"}).status_code, 200)
        self.assertEqual((w.project()["address"], w.project()["nyc_bin"]), ("125 OAK STREET, Bronx, NY, USA", "2000005"))
        w = World()                                         # another side of the street or another borough is another address
        w.found = nothing
        for typed in ("900 East 299 St", "900 West 299 St, Brooklyn"):
            self.assertEqual(w.ask("PUT", "", json={"address": typed}).status_code, 200)
            self.assertEqual((w.project()["address"], w.project()["nyc_bin"]), (typed, None))

    def test_the_same_number_and_street_in_another_borough_is_another_building(self):
        nothing = dict(EAST, nyc_bin=None, bbl=None, normalized_address=None)
        for old, new, away in (("9 Oak Street, Bronx", "9 Oak Street, Queens", True), ("9 Oak Street, Bronx", "9 Oak St, Bronx, NY, USA", False),
                               ("9 Oak Street, Queens", "9 Oak Street, Flushing, NY", False), ("9 Oak Street, Upton", "9 Oak Street, Downton", True)):
            w = World()
            w.project().update(address=old, location=old, name=old, nyc_bin=None, bbl=None, last_dob_sync_at=None)
            w.found = nothing
            self.assertEqual(w.ask("PUT", "", json={"address": new}).status_code, 200)
            self.assertEqual((w.project()["address"], w.pid not in w.kept("dob_logs")), (new, away), (old, new))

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

    def late(self, change, bbl=None, records=("2000777",), was=None):
        """A look at the city's records of a project without a building number; `change` happens while it waits. -> (what it returned, the world)"""
        w = World()
        w.project().update(address="9 Oak Street, Bronx", location="9 Oak Street, Bronx", nyc_bin=was, bbl=bbl, nyc_bbl=None, address_unmatched=None)
        old, once = dict(w.project()), []

        async def meanwhile():
            if not once:
                once.append(1)
                await change(w)

        async def by_street(_bin, _address="", answered=None):
            await meanwhile()
            answered is None or answered.update(dob_complaints=True)
            return [{"_record_type": "complaint", "_id_field": "complaint_number", "complaint_number": f"C{i}", "bin": b, "status": "ACTIVE"} for i, b in enumerate(records)]

        async def of_the_lot(_bbl):
            await meanwhile()
            return "2000777"

        async def as_is(_pid, _bin, got, *_a, **_k):
            return got

        async def nothing(_project):
            return None

        async def go():
            real = server.run_dob_sync_for_project
            with patch.object(server, "db", w.db), patch.object(server, "fetch_nyc_bin_from_address", w.look_up), patch.object(server, "_query_dob_apis", by_street), \
                    patch.object(server, "_with_site_bins", as_is), patch.object(server, "_resolve_bin_from_bbl", of_the_lot), \
                    patch.object(server, "run_dob_sync_for_project", nothing), patch.object(server, "_bis_owns_complaints", side_effect=Enough):
                try:
                    return await real(old)
                except Enough:
                    return "went on"
        return asyncio.run(go()), w

    def test_a_building_number_found_for_the_old_address_is_not_the_new_ones(self):
        """Both ways a look gives a building number: from the lot, and from the records it found. The address is corrected while it waits for the city."""
        async def corrected(w):
            r = await w.client.request("a@t.test", "PUT", f"/api/projects/{w.pid}", json={"address": "900 East 299 St"})
            self.assertEqual(r.status_code, 200, r.text)

        async def unknown(w):
            w.found = dict(EAST, nyc_bin=None, bbl=None, normalized_address=None)
            await corrected(w)

        async def by_hand(w):
            w.project()["nyc_bin"] = "2000555"

        async def same(w):
            w.project()["nyc_bin"] = "2000777"

        async def none(_w):
            return None
        for bbl in (None, "2000010001"):
            for was in (None, "2000000", ""):
                got, w = self.late(corrected, bbl, was=was)
                self.assertEqual((got, w.project()["nyc_bin"], w.project()["address"]), ([], EAST["nyc_bin"], EAST["normalized_address"]), (bbl, was))
                got, w = self.late(unknown, bbl, was=was)
                self.assertEqual((got, w.project()["nyc_bin"]), ([], None), (bbl, was))
                got, w = self.late(by_hand, bbl, was=was)
                self.assertEqual((got, w.project()["nyc_bin"]), ([], "2000555"), (bbl, was))        # what a person typed stays
                for undisturbed in (none, same):
                    got, w = self.late(undisturbed, bbl, was=was)
                    self.assertEqual((got, w.project()["nyc_bin"]), ("went on", "2000777"), (bbl, was))

    def test_a_look_that_found_nothing_does_not_mark_the_new_building_as_looked_at(self):
        async def corrected(w):
            await w.client.request("a@t.test", "PUT", f"/api/projects/{w.pid}", json={"address": "900 East 299 St"})
        with patch.object(server, "_mark_sources_synced", side_effect=AssertionError("marked")):
            got, _w = self.late(corrected, records=())
        self.assertEqual(got, [])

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
                ("12A Oak St", f("12 OAK STREET"), True), ("12 Oak St", f("12A OAK STREET"), True), ("9 Oak St", f(None), False), ("Oak Street", f("9 OAK STREET"), True),            # no number was typed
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

    def test_a_corner_building_has_two_addresses(self):
        w = World()
        pages = lambda a, n: [{"_id": f"{a}{i}", "project_id": w.pid, "superseded_by": None, "raw_text": self.TITLE.format(a=a)} for i in range(n)]      # noqa: E731
        w.db["document_page_index"].docs += pages("900 EAST 299TH STREET", 20)
        line = w.ask("GET", "/plan-address").json()
        shown = {k: line[k] for k in ("drawings", "project")}
        before = dict(w.project())
        self.assertEqual(w.ask("PUT", "/plan-address/same", json={**shown, "drawings": "7 Other Street, Bronx"}).status_code, 409)
        self.assertEqual(w.project(), before)
        self.assertEqual(w.ask("PUT", "/plan-address/same", json=shown).status_code, 200)
        self.assertEqual({k: v for k, v in w.project().items() if k != "drawings_address_same"}, before)       # the address and all that hangs on it stay
        self.assertIsNone(w.ask("GET", "/plan-address").json()["drawings"])
        self.assertEqual(w.ask("PUT", "/plan-address/same", json=shown).status_code, 200)                      # a second press is no error
        w.project()["address"] = "902 WEST 299 STREET, New York, NY, USA"                                      # another project address: asked again
        self.assertEqual(w.ask("GET", "/plan-address").json()["drawings"], "900 East 299th Street, Bronx")
        w.project()["address"] = before["address"]
        w.db["document_page_index"].docs[:] = pages("77 OAK STREET", 25)                                       # other drawings: asked again
        self.assertIn("77 Oak Street", w.ask("GET", "/plan-address").json()["drawings"])

    def test_the_look_up_says_what_the_drawings_say(self):
        """The city's list lacks a new building and answers with the one across: the drawings print the address that was typed, and the same screen says so."""
        w = World()
        w.db["document_page_index"].docs += [{"_id": f"p{i}", "project_id": w.pid, "superseded_by": None, "raw_text": self.TITLE.format(a="900 EAST 299TH STREET")} for i in range(20)]
        w.found = {**EAST, "normalized_address": "900 WEST 299 STREET, New York, NY, USA", "nyc_bin": "1000001", "bbl": "1000010001"}
        got = w.ask("POST", "/address/look-up", json={"address": "900 East 299th Street, Bronx"}).json()
        self.assertEqual((got["differs"], got["drawings"], got["as_drawings"]), (True, "900 East 299th Street, Bronx", True))
        got = w.ask("POST", "/address/look-up", json={"address": "900 West 299th Street"}).json()              # the wrong one typed and found: said as well
        self.assertEqual((got["differs"], got["drawings"], got["as_drawings"]), (False, "900 East 299th Street, Bronx", False))
        w.found = dict(EAST)
        self.assertIsNone(w.ask("POST", "/address/look-up", json={"address": "900 East 299 St"}).json()["drawings"])
        w.project()["drawings_address_same"] = {"drawings": "900 East 299th Street, Bronx", "address": "900 WEST 299 STREET, New York, NY, USA"}      # one building, two addresses
        w.found = {**EAST, "normalized_address": "900 WEST 299 STREET, New York, NY, USA", "nyc_bin": "1000001", "bbl": "1000010001"}
        self.assertIsNone(w.ask("POST", "/address/look-up", json={"address": "900 West 299th Street"}).json()["drawings"])

    # the DOB job on the sheets
    JOB = "X09999901"

    def filed(self, w, house="900", street="EAST  299 STREET", b="2000002", lot="2", printed="910 OTHER AVENUE", n=20, rows=None):
        w.db["document_page_index"].docs += [{"_id": f"j{i}", "project_id": w.pid, "superseded_by": None,
                                              "raw_text": self.TITLE.format(a=printed) + f"\nDOB NOW: {self.JOB}-I1"} for i in range(n)]
        w.jobs = []

        async def ask(number):
            w.jobs.append(number)
            return rows if rows is not None else [{"job_filing_number": f"{self.JOB}-{k}", "house_no": house, "street_name": street, "borough": "Bronx", "block": "2", "lot": lot, "bin": b} for k in ("I1", "S1")]
        server._JOB_PLACES.clear()
        old, server._dob_job_filings = server._dob_job_filings, ask
        self.addCleanup(lambda: (setattr(server, "_dob_job_filings", old), server._JOB_PLACES.clear()))

    def test_one_job_one_building_whatever_street_the_drawings_print(self):
        """A corner building: the drawings print its other street, and the city has the job at the project's own building number. Nobody is asked."""
        w = World()
        w.project().update(address=EAST["normalized_address"], nyc_bin=EAST["nyc_bin"])
        self.filed(w)
        self.assertIsNone(w.ask("GET", "/plan-address").json()["drawings"])
        w.ask("GET", "/plan-address")
        self.assertEqual(w.jobs, [self.JOB])                          # the city is asked once
        w.project()["nyc_bin"] = "2000009"                            # the number of the building that stood there before
        self.assertIsNone(w.ask("GET", "/plan-address").json()["drawings"])

    def test_a_job_at_another_building_is_said_and_taken(self):
        w = World()                                                   # the project stands on the WEST side
        self.filed(w)
        got = w.ask("GET", "/plan-address").json()
        self.assertEqual((got["drawings"], got["job"]), ("900 East 299 Street, Bronx", self.JOB))
        w.found = {**EAST, "normalized_address": "900 WEST 299 STREET, New York, NY, USA", "nyc_bin": "1000001", "bbl": "1000010001"}
        look = w.ask("POST", "/address/look-up", json={"address": "900 East 299th Street, Bronx"}).json()      # the address list lacks it, the job does not
        self.assertEqual((look["differs"], look["nyc_bin"], look["bbl"]), (False, "2000002", "2000020002"))
        seen = {k: look[k] for k in ("address", "nyc_bin", "bbl")}
        self.assertEqual(w.ask("PUT", "/address", json={"address": "900 East 299th Street, Bronx", "seen": seen}).status_code, 200)
        self.assertEqual((w.project()["nyc_bin"], w.project()["bbl"]), ("2000002", "2000020002"))
        self.assertIsNone(w.ask("GET", "/plan-address").json()["drawings"])
        wrong = w.ask("POST", "/address/look-up", json={"address": "900 West 299th Street"}).json()
        self.assertEqual((wrong["drawings"], wrong["job"], wrong["as_drawings"]), ("900 East 299 Street, Bronx", self.JOB, False))

    def test_same_building_is_said_of_two_addresses_not_of_a_third(self):
        for with_job in (True, False):
            w = World()
            self.filed(w, printed="900 EAST 299TH STREET", rows=None if with_job else [])
            now = w.ask("GET", "/plan-address").json()
            self.assertEqual(w.ask("PUT", "/plan-address/same", json={"drawings": now["drawings"], "project": now["project"]}).status_code, 200)
            self.assertIsNone(w.ask("GET", "/plan-address").json()["drawings"])
            w.found = {**EAST, "normalized_address": "77 OTHER AVENUE, Bronx, NY, USA", "nyc_bin": "2000077", "bbl": "2000770077"}
            self.assertEqual(w.ask("POST", "/address/look-up", json={"address": "77 Other Avenue, Bronx"}).json()["drawings"], now["drawings"])
            w.found = dict(WEST)
            self.assertIsNone(w.ask("POST", "/address/look-up", json={"address": "900 West 299 St, New York"}).json()["drawings"])

    def test_a_city_that_cannot_be_reached_is_not_asked_at_every_opening(self):
        w, asked = World(), []
        self.filed(w)

        async def down(n):
            asked.append(n)
        server._dob_job_filings = down
        for _ in range(3):
            w.ask("GET", "/plan-address")
        self.assertEqual(len(asked), 1)

    def test_a_job_that_proves_nothing_is_not_used(self):
        for rows in ([], None, [{"job_filing_number": self.JOB + "-I1", "house_no": "900", "street_name": "EAST 299 STREET", "block": "2", "lot": "2", "bin": "2000000"}]):
            w = World()
            self.filed(w, printed="900 EAST 299TH STREET", rows=rows or [])
            if rows is None:
                async def down(_n):
                    return None
                server._dob_job_filings = down
            got = w.ask("GET", "/plan-address").json()
            self.assertEqual((got["drawings"], got.get("job")), ("900 East 299th Street, Bronx", None))             # what is printed, as before

    def test_which_job_and_which_building(self):
        n, p = drawings_job.number_of, drawings_job.place_of
        self.assertEqual(n(["X09999901-I1"] * 5 + ["X09999901-S4 X09999910-S2"]), "X09999901")
        self.assertIsNone(n(["X09999901-I1"] * 2))
        self.assertIsNone(n(["X09999901-I1"] * 5 + ["X09999910-I1"] * 2))
        self.assertIsNone(n(["AX09999901 X099999012 220473217", None] * 5))
        row = {"job_filing_number": "X09999901-I1", "house_no": "900", "street_name": "EAST  299 STREET", "block": "2", "lot": "2", "bin": "2000002"}
        self.assertEqual(p("X09999901", [row])["bbl"], "2000020002")
        self.assertIsNone(p("X09999901", [row, {**row, "bin": "2000003"}]))        # two buildings
        self.assertIsNone(p("X09999901", [{**row, "bin": "3000002"}]))             # another borough's number
        self.assertIsNone(p("X09999901", [{**row, "job_filing_number": "X09999902-I1"}]))


if __name__ == "__main__":
    unittest.main()
