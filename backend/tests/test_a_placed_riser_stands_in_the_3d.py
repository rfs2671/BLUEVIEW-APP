"""A RISER THAT A PERSON PLACED IN THE SLEEVE DRAWING stands in the 3D building where he put it, says who placed it, and is made to do so before anybody
opens the building again. Nothing else of electric is claimed. Made-up buildings, the in-memory database."""
from __future__ import annotations

import asyncio
import os
import sys
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import test_electric_risers_a_person_places as E  # noqa: E402
import test_sleeve_drawing_routes as R  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_model3d_systems as L  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from test_model3d_shows_the_trades_and_the_structure import build, of  # noqa: E402

server, fresh = R.server, R.fresh


def one(floor, page, no="E-1", trade="electric", service="electric riser", at=((500, 500),), **k):
    return {"floor": floor, "page_id": page, "sheet": f"A-{floor}", "ducts": [], "pipes": [],
            "placed": [dict({"id": f"id-{no}", "no": no, "trade": trade, "service": service, "each": [list(p) for p in at], "in": 4.0, "size": '4"', "count": len(at), "by": "A. Person"}, **k)]}


def rows(*floors):
    return [{"record_type": M.RECORD_RISERS, "track": "filed", "floors": list(floors)}]


def electric_line(m):
    return next(n for n in m["not_drawn"] if n["kind"] == "electric run")


def test_it_stands_where_he_put_it_and_says_who_placed_it():
    m = build(riser_rows=rows(one("3", "p3", at=((500, 500), (520, 500)))))
    e, = of(m, "electric riser")
    assert (e["level"], e["system"], e["tag"], e["placed_by"], e["size_said"], e["z_top_ft"]) == ("FLOOR_2", "electric", "E-1", "A. Person", False, 125.0)
    assert e["height_said"].startswith("Placed by A. Person, not taken from a drawing. Size 4\", as given by that person.") and "only its top" in e["height_said"]
    line = electric_line(m)
    assert "other electric pipes" in line["what"] and "Only the one electric riser that a person placed is drawn" in line["why"] and "no electrical drawing was read" in line["why"]
    assert "person" not in electric_line(build())["why"] and "other" not in electric_line(build())["what"]


def test_it_goes_through_a_storey_whose_both_slabs_it_passes():
    m = build(riser_rows=rows(one("2", "p2", at=((518, 491),)), one("3", "p3")))
    assert next(e for e in of(m, "electric riser") if e["level"] == "FLOOR_2")["z_bottom_ft"] == 112.5
    two = build(riser_rows=rows(one("2", "p2", at=((518, 491),)), one("3", "p3", no="E-2")))         # another riser is another riser, also at the same place
    assert next(e for e in of(two, "electric riser") if e["level"] == "FLOOR_2")["z_bottom_ft"] > 112.5 + 7
    assert "2 electric risers that people placed" in electric_line(two)["why"]


def test_the_other_trades_stand_under_their_own_name():
    def kind(trade, service):
        m = build(riser_rows=rows(one("3", "p3", no="N-1", trade=trade, service=service, size=None, **{"in": None})))
        e, = [x for x in m["elements"] if x.get("placed_by")]
        assert "Its size was not given." in e["height_said"] and "electric riser" not in electric_line(m)["why"]
        return e["kind"], e["system"]
    assert kind("fire_alarm", "fire alarm riser") == ("electric riser", "fire alarm")
    assert kind("low_voltage", "low voltage riser") == ("electric riser", "low voltage")
    assert kind("refrigerant", "refrigerant or condensate riser") == ("plumbing stack", "refrigerant or condensate")
    assert kind("other", "gas vent") == ("other riser", "gas vent")


def test_one_whose_place_is_asked_again_is_not_drawn_and_that_is_said():
    f = {"floor": "3", "page_id": "p3", "sheet": "A-3", "ducts": [], "pipes": [], "placed_open": [{"id": "x", "no": "E-1", "trade": "electric", "service": "electric riser", "why": "grid line 3 is not where it was"}]}
    m = build(riser_rows=rows(f))
    assert not of(m, "electric riser") and "person" not in electric_line(m)["why"]
    n, = [n for n in m["not_drawn"] if n["kind"] == "electric riser"]
    assert n["what"].startswith("Electric riser E-1 that a person placed on the 3rd") and n["why"] == "grid line 3 is not where it was. Show its place again in the sleeve drawing"
    lost = build(riser_rows=rows(dict(one("3", "p3"), page_id="nowhere")))                            # a floor whose plan is laid on no other
    assert not of(lost, "electric riser") and [n for n in lost["not_drawn"] if n["kind"] == "electric riser"]
    low = build(riser_rows=rows(one("1", "p1", at=((500, 500),))))                                    # nothing is known of what is under the lowest floor
    n, = [n for n in low["not_drawn"] if n["kind"] == "electric riser"]
    assert not of(low, "electric riser") and n["what"].startswith("The part of electric riser E-1 that comes up through the slab on the 1st floor") and "under it was not read" in n["why"]


def test_what_the_sleeve_drawing_proves_is_the_same_with_and_without_it():
    held = E.HELD()
    doc = E.person(held, ("electric", 4, 2, "across", (420, 180), "1", "3"), ("other", None, 1, "across", (300, 300), "2", "2"))
    plain, with_ = L.risers_of(S.floors(held)), L.risers_of(S.floors(held, {"added": doc["added"]}))
    assert [{k: v for k, v in f.items() if k != "placed"} for f in with_] == plain
    assert [[(x["no"], len(x["each"]), x["size"], x["by"]) for x in f["placed"]] for f in with_ if f["page_id"]] == [[("E-1", 2, '2 x 4"', "Pat")], [("E-1", 2, '2 x 4"', "Pat"), ("X-1", 1, None, "Pat")], [("E-1", 2, '2 x 4"', "Pat")]]
    moved = L.risers_of(S.floors(E.moved_plan(held, (30.0, 0.0)), {"added": doc["added"]}))
    assert not any(f.get("placed") for f in moved if f["floor"] == "2") and any(f.get("placed_open") for f in moved)


def test_the_building_is_made_again_when_one_is_placed_moved_or_taken_out_and_for_no_other_answer():
    db, pid, asked = R.db_with(R.held()), str(R.PROJ), []

    def made():
        async def go():
            with patch.object(server, "db", db):
                a = await server._model3d_fingerprint(pid)
                await server._model3d_make_risers(pid)
                hold, why = await server._model3d_risers(pid)
                assert "filed" not in why and not await server._model3d_make_risers(pid)               # it holds, and is not made twice
                return a, [(f["floor"], [(x["no"], x["each"], x["by"]) for x in f["placed"]]) for f in hold[0]["floors"] if f.get("placed")]
        return asyncio.run(go())
    with patch.object(server, "_model3d_soon", lambda p: asked.append(str(p))):
        mark, none = made()
        assert none == []
        body = {"trade": "electric", "size_in": 4, "count": 1, "way": "across", "first": "1", "last": "3", "at": [420, 180], "shown": E.shown(db)["shown"]}
        assert R.ask(db, "pm", ("POST", "/2/risers/r-made-up-1", body))[0].status_code == 200
        assert asked == [pid]
        put, got = made()
        assert put != mark and [f for f, _x in got] == ["1", "2", "3"] and got[1][1] == [("E-1", [[420.0, 180.0]], "pm person")]
        assert R.ask(db, "pm", ("PUT", "/rule", {"add_in": 2}))[0].status_code == 200
        assert asked == [pid]
        same, _ = made()
        assert R.ask(db, "admin", ("PUT", "/2/risers/r-made-up-1", dict(body, at=[500, 200])))[0].status_code == 200
        moved, got = made()
        assert moved != same and got[1][1][0][1] == [[500.0, 200.0]]
        assert R.ask(db, "admin", ("DELETE", "/2/risers/r-made-up-1", None))[0].status_code == 200
        assert made()[1] == [] and asked == [pid] * 3
