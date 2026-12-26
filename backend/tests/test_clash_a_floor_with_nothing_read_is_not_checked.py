"""A floor is "compared" only by a finished comparison: something read AND placed on both sides. An empty reading is no reading."""
import random
import re

import pytest

from lib import plan_clash as C
from lib import plan_clash_floors as F
from lib import plan_clash_pages as P

A = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "3RD FLOOR PLAN"}
MEMBERS = {"columns": 11, "shear_walls": 4, "beams": 0}


def runs(sheet="P-103.00", n=0, placed=True):
    return {"record_type": "pipe_segments", "track": "t", "plumbing_sheet": sheet, "plumbing_page_id": sheet, "a_sheet": A, "arch_page_id": "a3",
            "segments": [[0, 0, 9, 9]] * n if placed else None, "curves": [] if placed else None, "placement_refused": None if placed else "not usable"}


def stack(sheet="P-103.00"):
    return {"record_type": "stack", "track": "t", "plumbing_sheet": sheet, "plumbing_page_id": sheet, "a_sheet": A, "footprint_arch": {"type": "circle", "x": 1, "y": 1, "r": 2}}


def steel(element="column", tag=None):
    return {"element": element, "track": "t", "polygon_a": [[0, 0], [9, 0], [9, 9]], "level": "FLOOR_3", "a_sheet": A, "attrs": {}, "tag": tag}


def cover(**n):
    return {"track": "t", "level": "FLOOR_3", "floor": "3", "counts": dict({"risers": 0, "sleeves": 0, "openings": 0}, **dict(MEMBERS, **n)), "checked": [], "not_checked": [], "page_ids": []}


def row(plumbing, structure=(), coverage=(), sleeves=(), sheets=()):
    (r,) = F.floor_statuses(structure=list(structure), plumbing=list(plumbing), sleeves=list(sleeves), sleeve_sheets=list(sheets), pages=[], coverage=list(coverage),
                            not_checked=[], reads=[], pair_refusals=[], inconsistencies=[])
    return r


def test_no_pipe_read_beside_concrete_is_not_checked_with_the_sheet_named():
    r = row([runs()], coverage=[cover()])
    assert r["status"] == F.NOT_CHECKED and r["reasons"] == ["no pipe could be read on P-103"]
    assert r["text"] == "Floor 3: pipes NOT CHECKED against columns and walls. No pipe could be read on P-103." and "nothing drawn" not in r["text"].lower()
    said = F.summarise([r], "ducts")
    assert said["line"] == "Pipes not compared with columns and walls: floor 3. Not part of this check: ducts."


def test_no_pipe_read_beside_steel_is_not_checked():
    assert row([runs()], structure=[steel()])["status"] == F.NOT_CHECKED
    assert row([runs(n=2)], structure=[steel()])["status"] != F.NOT_CHECKED
    assert row([stack()], structure=[steel()])["status"] != F.NOT_CHECKED


def test_a_floor_opening_alone_is_no_piece_of_the_structure():
    r = row([stack()], structure=[steel("slab_opening")])
    assert r["status"] == F.NOT_CHECKED and "structur" in r["text"]


def test_a_second_sheet_with_nothing_read_is_named_beside_the_one_that_was():
    r = row([stack("P-103"), runs("P-203")], coverage=[cover(risers=1)])
    assert r["status"] == F.PARTIAL and r["text"].startswith("Floor 3: pipes compared with columns and walls.") and "No pipe could be read on P-203." in r["text"]


def test_sleeves_alone_say_sleeves_and_name_the_empty_plumbing_plan():
    s = {"track": "t", "floor": "3", "kind": "round", "footprint_arch": {"x": 1, "y": 1}}
    r = row([runs()], coverage=[cover(sleeves=1)], sleeves=[s])
    assert r["text"].startswith("Floor 3: sleeves compared with columns and walls.") and "No pipe could be read on P-103." in r["text"]


def test_loose_pipes_that_were_compared_make_the_floor_compared():
    r = row([runs()], coverage=[cover()])
    F.symbols_done([r], [{"record_type": "clash_line", "state": "compared", "track": "t", "read_on": {"3": ["P-103"]}}])
    assert r["status"] == F.PARTIAL and r["text"].startswith("Floor 3: pipes and drains without a round tag compared with columns and walls.")
    assert "No pipe could be read" not in r["text"] and F.summarise([r], "ducts")["line"].startswith("Pipes compared")
    q = row([runs()], coverage=[cover(columns=0, shear_walls=0)])                  # no concrete either: still nothing compared
    F.symbols_done([q], [{"record_type": "clash_line", "state": "compared", "track": "t", "read_on": {"3": ["P-103"]}}])
    assert q["status"] == F.NOT_CHECKED and "NOT CHECKED" in q["text"]


def test_no_list_names_a_sheet_as_unread_and_its_floor_as_compared_for_the_same_trade():
    rnd = random.Random(7)
    for _ in range(3000):
        sheets = rnd.sample(["P-103", "P-203", "P-303"], rnd.randint(1, 3))
        plumbing, got = [], set()
        for s in sheets:
            for _k in range(rnd.randint(1, 2)):
                k = rnd.choice(["none", "empty", "runs", "stack"])
                plumbing.append({"none": runs(s, placed=False), "empty": runs(s), "runs": runs(s, 2), "stack": stack(s)}[k])
                got |= {s} if k in ("runs", "stack") else set()
        concrete = rnd.random() < .6
        solid = rnd.random() < .7
        n = sum(p["record_type"] == "stack" for p in plumbing)
        side = any(p.get("segments") for p in plumbing)
        cov = [dict(cover(risers=n, **({} if solid else dict(columns=0, shear_walls=0))), checked=["horizontal pipe runs of x"] if side else [])] if concrete else []
        st = [steel(rnd.choice(["column", "beam", "shear_wall"]))] if solid and not concrete else [steel("slab_opening")] if rnd.random() < .3 else []
        r = row(plumbing, structure=st, coverage=cov)
        if r["status"] != F.NOT_CHECKED:
            assert got and solid, (plumbing, r["text"])
            assert re.search(r"(checked against|compared with) ", r["text"])
        else:
            assert r["reasons"] and (not got or not solid), (plumbing, r["text"])
        for s in sheets:
            placed = [p for p in plumbing if p["plumbing_sheet"] == s and (p.get("segments") is not None or p.get("footprint_arch"))]
            if placed and s not in got and (r["status"] != F.NOT_CHECKED or solid):
                assert f"no pipe could be read on {s.lower()}" in r["text"].lower(), r["text"]
