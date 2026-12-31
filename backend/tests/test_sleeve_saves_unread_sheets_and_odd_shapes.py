"""THE SLEEVE DRAWING WHEN SOMETHING GOES WRONG ON THE WAY: the answer to a save that never came, sheets that were not read, an outline that crosses itself, a floor
without a plan, risers of another set of drawings, and figures that are none. Made-up buildings."""
from __future__ import annotations

import asyncio
import itertools
import math
import random
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_electric_risers_a_person_places as Q  # noqa: E402
import test_sleeve_drawing_routes as R  # noqa: E402
import test_sleeve_holes_where_no_slab_is as N  # noqa: E402
from lib import plan_electric_sheets as ES  # noqa: E402
from lib import plan_sleeve_added as A  # noqa: E402
from lib import plan_sleeve_dxf as DX  # noqa: E402
from lib import plan_sleeve_shafts as SF  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

fresh = R.fresh
URL = f"/2/risers/{Q.ID}"


# ── a save whose answer never came ─────────────────────────────────────────

def first_save(who="admin", **more):
    db = R.db_with(R.held())
    put = dict(Q.BODY, at=[420, 180], shown=Q.shown(db)["shown"], **more)
    assert R.ask(db, who, ("POST", URL, put))[0].status_code == 200
    return db, put


def kept(db):
    return db[S.ANSWERS].docs[0]["added"]


@pytest.mark.parametrize("change", [{"at": [600, 300]}, {"size_in": 2}, {"size_in": None}, {"count": 1}, {"way": "up"}, {"last": "2"}, {"first": "2", "at": [500, 210], "size_in": 3, "count": 4}])
def test_what_is_saved_again_under_the_same_name_is_what_counts(change):
    db, put = first_save()
    again = dict(put, **change)
    b, floor = R.ask(db, "admin", ("POST", URL, again), ("GET", "/2", None))
    assert b.status_code == 200, b.text
    (r,), (k,) = floor.json()["added"], kept(db)
    assert r["no"] == k["no"] == "E-1" and r["at_pt"] == again["at"]
    assert (r["size_in"], r["count"], r["way"], r["floors"][0], r["floors"][-1]) == tuple(again[x] for x in ("size_in", "count", "way", "first", "last"))
    assert len(k["was"]) == 1 and k["was"][0]["places"]["2"]["at"] == [420, 180]      # and what the first save held is on its record


def test_the_same_tap_twice_changes_nothing():
    db, put = first_save(turn=1)
    before = repr(db[S.ANSWERS].docs)
    assert [r.status_code for r in R.ask(db, "admin", ("POST", URL, put), ("POST", URL, dict(put, turn=2)))] == [200, 200]
    assert repr(db[S.ANSWERS].docs) == before


def test_a_first_save_that_arrives_last_does_not_put_the_hole_back():
    db, put = first_save(turn=1)
    b, late = R.ask(db, "admin", ("POST", URL, dict(put, at=[600, 300], turn=2)), ("POST", URL, dict(put, turn=1)))
    assert b.status_code == 200 and late.status_code == 409 and kept(db)[0]["places"]["2"]["at"] == [600, 300]


@pytest.mark.parametrize("who", ["admin", "pm"])               # from the person's other screen, and by somebody else
def test_what_was_changed_since_from_anywhere_else_is_not_written_over(who):
    db, put = first_save(turn=1)
    assert R.ask(db, who, ("PUT", URL, dict(put, at=[500, 200])))[0].status_code == 200
    b = R.ask(db, "admin", ("POST", URL, dict(put, at=[600, 300], turn=2)))[0]
    assert b.status_code == 409 and "E-1" in b.json()["detail"] and "changed since your screen showed it" in b.json()["detail"]
    assert kept(db)[0]["places"]["2"]["at"] == [500, 200] and len(kept(db)) == 1


def test_a_riser_that_was_taken_out_or_is_somebody_elses_is_said_to_be():
    db, put = first_save()
    other = R.ask(db, "pm", ("POST", URL, dict(put, at=[600, 300])))[0]
    assert other.status_code == 409 and kept(db)[0]["places"]["2"]["at"] == [420, 180]
    trade = R.ask(db, "admin", ("POST", URL, dict(put, trade="fire_alarm")))[0]
    assert trade.status_code == 409 and "Your first save came through: E-1" in trade.json()["detail"] and kept(db)[0]["trade"] == "electric"
    gone, again = R.ask(db, "admin", ("DELETE", URL, None), ("POST", URL, dict(put, at=[600, 300])))
    assert gone.status_code == 200 and again.status_code == 409 and "taken out" in again.json()["detail"] and kept(db)[0]["removed"]


def test_numbers_stay_with_their_holes_through_any_saves():
    rng = random.Random(5)
    held = Q.HELD()
    base = S.floors(held, {"rule": Q.RULE}, electric=Q.NONE)
    doc, no, last = {"rule": Q.RULE}, {}, {}
    for i in range(160):
        rid, trade = f"riser-{rng.randrange(6)}", rng.choice(["electric", "fire_alarm"])
        at = [rng.randrange(100, 700), rng.randrange(100, 400)]
        places, why = A.placed(held, base, "2", at, ["1", "2"])
        try:
            doc = A.with_added(doc, "filed", rid, A.said_by_person(trade, None, 2, 1, "across"), ["1", "2"], places, why, "Pat", "u1", f"2026-12-30T10:{i // 60:02d}:{i % 60:02d}", i)
            last[rid] = at
        except S.TakenError:
            assert A.record(doc, "filed", rid)["trade"] != trade
        r = A.record(doc, "filed", rid)
        assert no.setdefault(rid, r["no"]) == r["no"] and r["places"]["2"]["at"] == last[rid]
    assert len(set(no.values())) == len(no)


def test_a_drawing_that_is_full_still_takes_what_is_stored_already():
    db, put = first_save(turn=1)
    mine = kept(db)[0]
    kept(db).extend(dict(mine, id=f"filler-{i:04d}", no=f"E-{i}", removed=True) for i in range(2, 401))
    b, again, new = R.ask(db, "admin", ("POST", URL, dict(put, at=[600, 300], turn=2)), ("POST", URL, dict(put, at=[600, 300], turn=2)), ("POST", URL + "-new", dict(put, turn=1)))
    assert (b.status_code, again.status_code) == (200, 200), b.text
    assert kept(db)[0]["places"]["2"]["at"] == [600, 300] and len(kept(db)) == 400
    assert new.status_code in (409, 422) and "too many added risers" in new.json()["detail"]


# ── words that a file takes for its own ────────────────────────────────────

ODD = "5TH %%U AVE %%D %%%C %%065 \\U+2300 ^J A\x07B\x00C\x1fD\nE %\u0301%O"


def test_a_name_with_control_marks_still_makes_the_workbook():
    from io import BytesIO

    from openpyxl import Workbook, load_workbook

    from lib import plan_sleeve_xlsx as XL
    d = Q.by_floor(Q.HELD(), None)["2"]
    wb = XL.workbook([d], {"project": ODD, "date": "Dec 30"})
    b = BytesIO()
    wb.save(b)
    said = " ".join(str(c.value) for ws in load_workbook(BytesIO(b.getvalue())) for r in ws.iter_rows() for c in r if c.value)
    assert "5TH %%U AVE" in said and "ABCD" in said
    for n in (*range(0x20), 0x7f, 0xd800, 0xdfff, 0xfffe, 0xffff):
        w = Workbook()
        w.active["A1"] = XL._safe(f"a{chr(n)}b")
        w.save(BytesIO())
    assert XL._safe("\x07=1+1") == "'=1+1"


def test_what_is_typed_is_no_code_of_the_cad_file():
    d = Q.by_floor(Q.HELD(), None)["2"]
    for name in (ODD, "%" * 9 + "U", "%%", "100% OF 50%"):
        body = DX.dxf(d, {"project": name, "address": name, "date": "Dec 30"}).decode("ascii")
        lines = body.split("\r\n")
        said = [v for k, v in zip(lines[::2], lines[1::2]) if k.strip() == "1"]
        assert len(lines) % 2 and all(k.strip().lstrip("-").isdigit() for k in lines[::2] if k)      # a mark in a name broke no line of the file
        assert not [t for t in said if "%%" in t or "^J" in t or "\\U+2300" in t]
    f = DX._plain(ODD)
    assert f == "5TH % %U AVE % %D % % %C % %065 \\ U+2300 ^ J A B C D E % %O"
    assert DX._plain("100% OF 50%") == "100% OF 50%" and DX._plain("\u03a9") == "\\U+03A9"


@pytest.mark.parametrize("riser", [False, True])
def test_what_is_said_of_electric_stands_under_the_title_and_in_the_notes_and_nowhere_else(riser):
    import io

    from pypdf import PdfReader

    held = Q.HELD()
    doc = Q.person(held, ("electric", 4, 1, "across", [420, 180], "1", "3")) if riser else None
    d = Q.by_floor(held, doc)["2"]
    said = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(S.drawn(d, {}, {"project": "House"})["pdf"])).pages)
    said = " ".join(said.split())
    assert said.count("No electrical drawing is in this set.") == 2


# ── is there an electrical drawing ─────────────────────────────────────────

FLOOR = ["", "1ST FLOOR ", "CELLAR ", "TYPICAL FLOOR "]
SHEET = ["PLAN", "PLANS", "RISER DIAGRAM", "RISER DIAGRAMS", "NOTES", "SCHEDULE", "DETAILS", "LAYOUT", "LEGEND"]
ALSO = ["", " AND FIRE ALARM", " & FIRE ALARM", ", FIRE ALARM RISER", " AND DETAILS"]
STRANGE = [" AND ENERGY COMPLIANCE", ", ENERGY NOTES", " / TELEPHONE", " AND METER ROOM", " - ELEVATOR MACHINE ROOM", " (BY OTHERS)", " NOT USED", " FOR DOOR LOCKS", " ZXQV"]
NUMBERS = ["E-101", "E101.00", "E.1.1", "T-101", "G-010", "FA-101", "MEP-1", "A-101", "SE-1", "Z-001", None]
ELECTRIC = ["ELECTRICAL", "ELECTRIC", "ELEC.", "MECHANICAL, ELECTRICAL & PLUMBING"]


def kind(number, title, text=""):
    return ES.kind_of({"sheet_number": number, "sheet_title": title, "raw_text": text})


@pytest.mark.parametrize("word", [*ELECTRIC, "POWER", "LIGHTING AND POWER"])
def test_a_title_of_known_words_that_says_electric_or_power_is_an_electrical_drawing(word):
    """Whatever the number says, and in whatever order."""
    also = ALSO if word in ELECTRIC else ("", " AND DETAILS")
    missed = [(n, t) for n, f, s, a in itertools.product(NUMBERS, FLOOR, SHEET, also) for t in (f"{f}{word} {s}{a}", f"{word} {f}{s}{a}", f"{word}{a} {s}") if kind(n, t) != "power"]
    assert not missed, missed[:8]


@pytest.mark.parametrize("word", [*ELECTRIC, "POWER", "LIGHTING AND POWER", "MEP"])
def test_one_word_that_is_not_known_makes_it_not_sure_and_never_none(word):
    for n, f, s, a in itertools.product(NUMBERS, FLOOR, SHEET, STRANGE):
        for t in (f"{f}{word} {s}{a}", f"{word}{a} {s}", f"{a} {f}{word}"):
            assert kind(n, t) == "maybe", (n, t)


@pytest.mark.parametrize("letters", ["E", "EL", "EP", "ED", "ES", "ER", "ET", "EE", "EC", "EM", "EQ"])
@pytest.mark.parametrize("title", ["EXISTING SITE PLAN", "EXISTING AND DEMOLITION PLAN", "EXISTING ROOF PLAN", "ENTRANCE DETAILS", "ELEVATOR PLANS", "ENLARGED PLANS", "ENTRY LEVEL", "1ST FLOOR PLAN", "GENERAL NOTES", "ZXQV", None, ""])
def test_a_number_that_begins_with_e_is_not_enough_to_be_sure(letters, title):
    """The architect letters his existing plans, elevations and enlarged plans E too."""
    for n in (f"{letters}-101", f"{letters}101.00", f"{letters}.1"):
        assert kind(n, title) == "maybe", (n, title)


@pytest.mark.parametrize("text", ["PANEL SCHEDULE", "ELECTRICAL RISER DIAGRAM", "3 IN CONDUIT TO THE FEEDERS"])
def test_the_headings_of_a_sheet_make_the_number_sure_only_where_no_strange_word_stands_in_its_title(text):
    assert kind("E-101", "1ST FLOOR PLAN", text) == kind("E-101", None, text) == "power"
    assert kind("E-101", "EXISTING 1ST FLOOR PLAN", text) == "maybe" and kind("A-101", "1ST FLOOR PLAN", text) is None


def test_the_letters_elec_say_it_themselves():
    assert kind("ELEC-101", "1ST FLOOR PLAN") == "power" and kind("ELEC-101", "EXISTING ROOF PLAN") == "maybe"


THING = ["ELECTRICAL CLOSET", "ELECTRICAL ROOM", "ELECTRIC METER ROOM", "ELECTRICAL SERVICE ROOM", "MEP SHAFT", "POWER WASHER", "ELECTRIC WATER HEATER", "ELECTRIC STRIKE", "ELECTRIC VEHICLE CHARGING", "ELECTRIC HEATING", "ELECTRIC FIREPLACE", "EXISTING ELECTRICAL"]


@pytest.mark.parametrize("what", THING)
def test_a_closet_and_a_thing_that_is_only_called_electric_are_not_sure(what):
    """"ELECTRICAL ROOM PLAN AND RISER DIAGRAM" may hold the riser: neither "it has electrical drawings" nor "it has none" would be true."""
    for n, f, s in itertools.product(("A-601", "P-100", "M-601.00", "S-201", "G-010", None), FLOOR, ("PLAN", "SCHEDULE", "DETAILS", "RISER DIAGRAM", "PLAN AND RISER DIAGRAM", "PLAN AND ELECTRICAL RISER DIAGRAM")):
        assert kind(n, f"{f}{what} {s}") == "maybe", (n, f, what, s)


@pytest.mark.parametrize("a", ALSO)
def test_a_lighting_plan_stays_one_beside_fire_alarm(a):
    for n, f, s in itertools.product(NUMBERS, FLOOR, ("PLAN", "PLANS", "LAYOUT")):
        assert kind(n, f"{f}LIGHTING {s}{a}") == "lighting", (n, f, s, a)
    assert kind("A-301", f"LIGHTING PLAN{a}", "ELECTRICAL RISER DIAGRAM") == "maybe" and kind("E-301", f"LIGHTING PLAN{a}", "ELECTRICAL RISER DIAGRAM") == "power"
    assert kind("E-301", f"LIGHTING PLAN{a} ZXQV") == "maybe"


@pytest.mark.parametrize("number,title", [("FA-101", "FIRE ALARM RISER DIAGRAM"), ("G-003", "ENERGY NOTES"), ("EN-101", "ENERGY ANALYSIS, LIGHTING POWER DENSITY"), ("EN-101", "LIGHTING COMPLIANCE"), ("P-301", "GAS ONE LINE DIAGRAM"), ("EN-103", "ELECTRICAL ENERGY COMPLIANCE SHEET"),
                                          ("EX-100", "EXISTING CONDITIONS"), ("ES-1", "EROSION CONTROL PLAN"), ("EL-1", "EXTERIOR ELEVATIONS"), ("EL-2", "EAST ELEVATION"), ("A-601", "WALL PANEL SCHEDULE"), ("MEP-2", "PLUMBING PLAN"), ("A-101", "1ST FLOOR PLAN"), ("Z-001", "LIGHT AND AIR DIAGRAM"), ("SITE-1", "SURVEY")])
def test_the_sheets_of_other_trades_are_none(number, title):
    assert kind(number, title) is None


@pytest.mark.parametrize("title", ["SITE PLAN, ELECTRIC LINE", "SITE PLAN POWER LINE", "PANEL SCHEDULES", "GROUNDING PLAN", "LOW VOLTAGE PLAN", "SERVICE ENTRANCE DIAGRAM"])
def test_words_that_others_use_too_make_nothing_sure(title):
    assert kind(None, title) == "maybe"


def test_a_sheet_without_a_number_is_not_sure_when_its_words_have_a_heading_of_electric():
    assert kind(None, "RISER DIAGRAMS", "ELECTRICAL RISER DIAGRAM") == "maybe" and kind(None, "RISER DIAGRAMS", "GAS RISER") is None and kind("P-300", "RISER DIAGRAMS", "SEE ELECTRICAL RISER DIAGRAM") is None


FILES = [{"_id": "f1", "name": "Owners set.pdf", "page_count": 3}, {"_id": "f2", "name": "AR.pdf", "page_count": 2}]


def row(f, n, number="A-101", title="1ST FLOOR PLAN", **more):
    return {"file_id": f, "page_number": n, "sheet_number": number, "sheet_title": title, "raw_text": "", **more}


@pytest.mark.parametrize("rows,want", [
    ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1), row("f2", 2)], []),
    ([row("f2", 1), row("f2", 2)], ["Owners set.pdf"]), ([row("f1", 1), row("f2", 1), row("f2", 2)], ["2 pages of Owners set.pdf"]),
    ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1), row("f2", 2, None, None)], ["page 2 of AR.pdf"]),
    ([row("f1", n, None, None) for n in (1, 2, 3)], ["AR.pdf", "Owners set.pdf"]),
    ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1), row("f2", 2, None, None, raw_text="STAIR SECTION AND NOTES")], []),        # it has words, and none is of electric
    ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1), row("f2", 2, None, None, raw_text="PANEL A 200 AMP")], ["page 2 of AR.pdf"]),
    ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1), row("f2", 2, None, None, superseded_by="f1")], []), ([row("f1", n) for n in (1, 2, 3)] + [row("f2", 1, None, None, discipline="PL"), row("f2", 2, "P-1", None)], [])])
def test_what_was_not_read_is_named(rows, want):
    assert ES.not_read(FILES, rows) == want


@pytest.mark.parametrize("sheets,must,never", [
    ({"sheets": [], "lighting": [], "not_read": ["Owners set.pdf"]}, "Some sheets were not read (Owners set.pdf), so it is not known whether one of them shows the electric risers.", "No electrical drawing"),
    ({"sheets": [], "lighting": ["E-100"], "not_read": ["page 2 of AR.pdf"]}, "This set has a lighting plan (E-100). Some sheets were not read (page 2 of AR.pdf), so it is not known whether another sheet shows the electric risers.", "but no drawing"),
    ({"sheets": ["E-301"], "lighting": [], "not_read": ["Owners set.pdf"]}, "This set has electrical drawings (E-301) and the app has not read them yet.", "No electrical drawing"),
    ({"sheets": [], "lighting": [], "maybe": ["ES-101"]}, "ES-101 may show electric: the app does not read electrical plans yet.", "This set has electrical drawings"),
    ({"sheets": [], "lighting": [], "maybe": ["ED-101", "ES-101"], "not_read": ["AR.pdf"]}, "ED-101 and ES-101 may show electric: the app does not read electrical plans yet. Some sheets were not read (AR.pdf), so it is not known whether another sheet shows the electric risers.", "No electrical drawing"),
    ({"sheets": [], "lighting": ["E-100"], "maybe": ["ES-101"]}, "This set has a lighting plan (E-100). ES-101 may show electric: the app does not read electrical plans yet.", "but no drawing"),
    ({"sheets": ["E-301"], "lighting": [], "maybe": ["ES-101"]}, "This set has electrical drawings (E-301) and the app has not read them yet. ES-101 may show electric too.", "No electrical drawing"),
    ({"sheets": [], "lighting": [], "looked": False}, "No drawing that shows the electric risers was read.", "is in this set"), (Q.NONE, "No electrical drawing is in this set.", "not known")])
def test_it_is_said_that_there_is_none_only_when_every_sheet_is_known(sheets, must, never):
    held = Q.HELD()
    d = Q.by_floor(held, None, electric=sheets)["2"]
    say = [d["electric"]["text"], S.floor_payload(d, {})["electric"]["text"], " ".join(d["not_read"])]
    assert all(must in t and never not in t for t in say), say
    held["scales"] = {k: v for k, v in held["scales"].items() if k != "A3"}
    ds = Q.by_floor(held, None, electric=sheets)
    from pypdf import PdfReader
    import io
    cover = " ".join(PdfReader(io.BytesIO(S.cover([ds["3"]], {}))).pages[0].extract_text().split())
    assert must in cover and never not in cover


def test_a_file_or_page_that_was_not_read_is_said_over_http():
    db = R.db_with(R.held())
    db.project_files.docs.append({"_id": "f1", "project_id": str(R.PROJ), "name": "ELECTRICAL SET.pdf", "is_deleted": False, "page_count": 2})
    say = lambda: R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]      # noqa: E731
    assert "(ELECTRICAL SET.pdf), so it is not known" in say() and "No electrical drawing" not in say()
    page = {"project_id": str(R.PROJ), "file_id": "f1", "superseded_by": None}
    db.document_page_index.docs.append(dict(page, _id="e1", page_number=1, sheet_number="A-101", sheet_title="1ST FLOOR PLAN", raw_text="KITCHEN"))
    db.document_page_index.docs.append(dict(page, _id="e2", page_number=2, sheet_number=None, sheet_title=None, raw_text="", text_source="none"))
    assert "(page 2 of ELECTRICAL SET.pdf), so it is not known" in say()
    db.document_page_index.docs[-1].update(sheet_number="A-102", sheet_title="2ND FLOOR PLAN")


@pytest.mark.parametrize("number,title", [("E-301", "ELECTRICAL & FIRE ALARM RISER DIAGRAM"), ("T-102", "MECHANICAL, ELECTRICAL & PLUMBING PLAN"), ("T-101", "ELECTRICAL RISER DIAGRAM"), ("G-9", "ELEC RISER")])
def test_the_sheets_of_today_are_all_found(number, title):
    db = R.db_with(R.held())
    db.project_files.docs.append({"_id": "f1", "project_id": str(R.PROJ), "name": "E.pdf", "is_deleted": False, "page_count": 1})
    db.document_page_index.docs.append({"_id": "e1", "project_id": str(R.PROJ), "file_id": "f1", "sheet_number": number, "sheet_title": title, "raw_text": "", "superseded_by": None, "page_number": 1})
    assert f"This set has electrical drawings ({number})" in R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]


@pytest.mark.parametrize("number,title,text", [("ES-101", "EXISTING SITE PLAN", ""), ("MEP-101", "MEP PLAN", ""), ("A-601", "ELECTRICAL ROOM PLAN AND RISER DIAGRAM", ""), (None, "ELECTRICAL CAR CHARGING PLAN", ""), (None, "RISER DIAGRAMS", "ELECTRICAL RISER DIAGRAM"), (None, "GROUNDING PLAN", ""),
                                               ("G-7", "LOW VOLTAGE PLAN", ""), ("G-8", "SERVICE ENTRANCE DIAGRAM", ""), ("G-9", "PANEL SCHEDULES", "")])
def test_a_sheet_that_is_not_sure_is_found_and_said_as_such(number, title, text):
    db = R.db_with(R.held())
    db.project_files.docs.append({"_id": "f1", "project_id": str(R.PROJ), "name": "E.pdf", "is_deleted": False, "page_count": 1})
    db.document_page_index.docs.append({"_id": "e1", "project_id": str(R.PROJ), "file_id": "f1", "sheet_number": number, "sheet_title": title, "raw_text": text, "superseded_by": None, "page_number": 1})
    said = R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]
    assert f"{number or title} may show electric: the app does not read electrical plans yet." in said and "No electrical drawing" not in said and "This set has electrical" not in said


def test_the_electric_sheets_are_chosen_among_todays_pages_and_their_words_come_in_one_trip(monkeypatch):
    db, pid = R.db_with(R.held()), str(R.PROJ)
    db.project_files.docs += [{"_id": f, "project_id": pid, "name": f"{f}.pdf", "is_deleted": False, "page_count": 7 if f == "f1" else 1} for f in ("f1", "f2")]
    rows = [("e-301", "RISER", None, "f1", None, "PANEL SCHEDULE"), ("EN-100", "NOTES", None, "f1", None, "ELECTRICAL RISER"), ("E-302", "RISER DIAGRAMS", None, "f1", "f2", ""), ("E-303", "RISER DIAGRAMS", None, "f1", "gone", "PANEL SCHEDULE"),
            ("E-304", "RISER DIAGRAMS", None, "gone", None, ""), ("A-101", "1ST FLOOR PLAN", None, "f1", None, "ELECTRICAL RISER"), ("", "RISER DIAGRAMS", None, "f1", None, "ELECTRICAL RISER"), (None, None, None, "f1", None, "PANEL A"), ("A-9", "low voltage plan", None, "f2", None, "")]
    for i, (number, title, trade, f, by, text) in enumerate(rows):
        db.document_page_index.docs.append({"_id": f"p{i}", "project_id": pid, "file_id": f, "page_number": i + 1, "sheet_number": number, "sheet_title": title, "discipline": trade, "raw_text": text, "superseded_by": by})
    trips, real = [], type(db.document_page_index).find
    monkeypatch.setattr(type(db.document_page_index), "find", lambda self, *a, **k: (trips.append(a[0]) if self is db.document_page_index else None, real(self, *a, **k))[1])
    monkeypatch.setattr(R.server, "db", db)
    got = asyncio.run(R.server._sleeve_electric(pid))
    assert got == {"sheets": ["E-303", "e-301"], "lighting": [], "maybe": ["A-9", "RISER DIAGRAMS"], "not_read": ["page 8 of f1.pdf"]}
    assert len(trips) == 2 and not any({"sheet_title", "discipline", "$or"} & set(t) for t in trips)


def test_a_sheet_that_an_older_reading_took_for_electric_is_not_said_to_be_one_today():
    row_ = R.held()
    row_["data"] = S.pack(dict(S.unpack(row_["data"]), electric_sheets={"sheets": ["A-601"], "lighting": []}))
    db = R.db_with(row_)
    db.project_files.docs.append({"_id": "f1", "project_id": str(R.PROJ), "name": "AR.pdf", "is_deleted": False, "page_count": 1})
    db.document_page_index.docs.append({"_id": "e1", "project_id": str(R.PROJ), "file_id": "f1", "sheet_number": "A-601", "sheet_title": "WINDOW SCHEDULE", "raw_text": "", "superseded_by": None, "page_number": 1})
    assert "No electrical drawing is in this set." in R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]


def test_when_the_sheets_cannot_be_looked_up_nobody_says_that_there_is_none(monkeypatch):
    async def broken(*_a, **_k):
        raise RuntimeError("no answer")
    monkeypatch.setattr(R.server, "_live_plan_file_ids", broken)
    text = R.ask(R.db_with(R.held()), "admin", ("GET", "/2", None))[0].json()["electric"]["text"]
    assert "No drawing that shows the electric risers was read." in text and "is in this set" not in text


@pytest.mark.parametrize("word", ["CONDUIT ", "CONDUIT FEEDER ", "FEEDER ", "LIGHTING PLAN ", "PANEL BOARD ", "POWER "])
def test_a_page_with_one_word_thousands_of_times_is_told_at_once(word):
    page = {"sheet_number": "E-1", "sheet_title": "LIGHTING PLAN", "raw_text": word * 40000}
    t = time.perf_counter()
    said = ES.kind_of(page)
    assert time.perf_counter() - t < 2.0 and said == ("power" if word == "CONDUIT FEEDER " else "lighting")
    assert ES.kind_of(dict(page, raw_text="FEEDER THEN CONDUIT")) == "lighting" and ES.kind_of(dict(page, raw_text="CONDUIT AND WIRE TO FEEDERS")) == "power"


def test_the_words_of_the_sheets_are_not_looked_through_between_other_peoples_requests(monkeypatch):
    seen, real = [], ES.of_pages
    monkeypatch.setattr(ES, "of_pages", lambda pages: seen.append(threading.current_thread() is threading.main_thread()) or real(pages))
    assert R.ask(R.db_with(R.held()), "admin", ("GET", "/2", None))[0].status_code == 200
    assert seen and not any(seen)


# ── an outline that crosses itself ─────────────────────────────────────────

BOWS = {"two triangles": [[100, 100], [200, 160], [200, 100], [100, 160]], "a bow": [[100, 100], [150, 130], [200, 100], [200, 160], [150, 130], [100, 160]],
        "two squares on one line": [[100, 100], [140, 100], [140, 140], [180, 140], [180, 180], [140, 180], [140, 140], [100, 140]]}
NOTHING = [[[100, 100], [160, 160]], [[0, 0], [10, 0], [20, 0]], [[5, 5]], [], [[100, 100], [math.nan, 100], [160, 160]]]


def with_opening(pts, floors=("1", "2", "3")):
    held = Q.HELD()
    base = S.floors(held, {"rule": Q.RULE}, electric=Q.NONE)
    return [dict(d, openings=[*d["openings"], {"polygon_pt": pts, "sheet": "S9", "tolerance_in": 1.0}]) if d["floor"]["key"] in floors else d for d in base], held


@pytest.mark.parametrize("name", BOWS)
def test_every_piece_of_an_outline_that_crosses_itself_is_kept(name):
    pts = BOWS[name]
    docs, held = with_opening(pts)
    d = SF.add(docs, held)[1]
    got = [a for a in d["shafts"]["areas"] if a["sheets"] == ["S9"]]
    assert len(got) == 2 and "unread" not in d["shafts"]
    left, right = sorted(got, key=lambda a: a["polygon_pt"][0])
    assert min(x for x, _y in left["polygon_pt"]) == 100 and max(x for x, _y in right["polygon_pt"]) in (180, 200)
    assert [len(m["areas"]) for m in (SF.map_of(d),)][0] >= 2


def test_a_ring_that_goes_round_twice_is_one_area_and_a_hole_in_it_stays_a_hole():
    sq = [[0, 0], [10, 0], [10, 10], [0, 10]]
    assert SF._poly(sq + [sq[0]] + sq).area == pytest.approx(100)
    keyhole = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0], [4, 4], [4, 6], [6, 6], [6, 4], [4, 4]]
    assert SF._poly(keyhole).area == pytest.approx(96)


@pytest.mark.parametrize("pts", NOTHING)
def test_an_outline_without_an_area_is_said_and_takes_nothing_with_it(pts):
    docs, held = with_opening(pts, floors=("2",))
    got = SF.add(docs, held)
    assert [d["floor"]["key"] for d in got] == [d["floor"]["key"] for d in docs]
    say = " ".join(got[1]["checked"]["not_held"])
    assert "an opening that S9 draws in the slab: its outline could not be read" in say and "S9" not in " ".join(got[0]["checked"]["not_held"])
    assert Q.others(got[1]) == Q.others(docs[1]) and any("S9" in t for t in SF.map_of(got[1])["not_checked"])


@pytest.mark.parametrize("where,floors", [("of_floor", 1), ("_around", 1), ("holds", 3), ("edge_of", 0), ("_space", 0)])
def test_whatever_fails_on_one_floor_is_said_there_and_every_floor_is_drawn(where, floors, monkeypatch):
    held, walls = N.held_with(), None if where == "_around" else N.WALLS
    want = [Q.others(d) for d in S.floors(held, {"rule": Q.RULE}, electric=Q.NONE, walls=walls)]
    real, calls = getattr(SF, where), []

    def breaks(*a, **k):
        if where == "holds" and not (a[1].get("shafts") or {}).get("areas") or where in ("of_floor", "_around") and calls:
            return real(*a, **k)
        calls.append(1)
        raise ArithmeticError("made up")
    monkeypatch.setattr(SF, where, breaks)
    docs = S.floors(held, {"rule": Q.RULE}, electric=Q.NONE, walls=walls)
    assert calls and [Q.others(d) for d in docs] == want
    bad = [d for d in docs if "they could not be worked out on this floor" in " ".join(d["checked"]["not_held"])]
    assert len(bad) == floors
    for d in bad:
        assert "NOT CHECKED against elevator shafts, stairs, openings in the slab and the edge of the slab" in " ".join(H.not_held(d)) and not d["checked"].get("shafts")
        S.floor_payload(d, {})
        assert any("could not be worked out" in t for t in SF.map_of(d)["not_checked"])


def test_a_wall_that_cannot_be_used_takes_no_drawing_with_it(monkeypatch):
    from lib import plan_sleeve_walls as W

    def broken(*_a):
        raise ValueError("made up")
    monkeypatch.setattr(W, "of_pages", broken)
    assert R.ask(R.db_with(R.held()), "admin", ("GET", "/2", None))[0].status_code == 200


# ── a floor without a plan, and another set ────────────────────────────────

def dxf_text(d):
    v = DX.dxf(d).decode("ascii").splitlines()
    return " ".join(v[i + 1] for i, t in enumerate(v) if t.strip() == "1")


def test_the_cad_file_of_a_floor_without_a_plan_says_what_the_sheet_says():
    held = Q.HELD()
    held["scales"] = {k: v for k, v in held["scales"].items() if k != "A3"}
    base = S.floors(held, {"rule": Q.RULE}, electric=Q.NONE)
    d = Q.by_floor(held, Q.person(held, ("electric", 4, 1, "across", (420, 180), "1", "3"), ("refrigerant", 2, 1, "across", (300, 180), "1", "3"), base=base))["3"]
    assert H.plan_alone(d) is None
    text = dxf_text(d)
    from lib import plan_sleeve_added_sheet as AS
    lines = AS.text_lines(d)
    assert len(lines) == 3 and all(ln in text for ln in lines), text
    assert "ELECTRIC RISERS" in text and "E-1, electric riser" in text and "MP-1, " in text


def two_sets(*sets):
    held = Q.HELD()
    doc = Q.person(held, *[("electric", 4, 1, "across", (420 + 30 * i, 180), "2", "2") for i in range(len(sets))])
    return held, dict(doc, added=[dict(r, set=s) for r, s in zip(doc["added"], sets)])


@pytest.mark.parametrize("sets,see,says", [(["post_co"], "filed", "1 riser was added on the post-CO set and is not shown here."), (["filed"], "post_co", "1 riser was added on the filed set and is not shown here."),
                                           (["filed", "filed"], "post_co", "2 risers were added on the filed set and are not shown here."), (["filed", "post_co"], "post_co", "1 riser was added on the filed set and is not shown here."), (["filed"], "filed", None)])
def test_a_riser_of_another_set_is_said_on_this_one(sets, see, says):
    held, doc = two_sets(*sets)
    for d in S.floors(held, S.of_set(doc, see), electric=Q.NONE):
        for t in (d["electric"]["text"], S.floor_payload(d, {})["electric"]["text"], dxf_text(d)):
            assert says in t if says else "not shown here" not in t, t


def test_one_that_was_taken_out_there_is_not_said_and_no_count_is_stored():
    held, doc = two_sets("filed", "filed")
    doc["added"][0]["removed"] = {"by": "Pat"}
    assert "1 riser was added on the filed set" in S.floors(held, S.of_set(doc, "post_co"), electric=Q.NONE)[0]["electric"]["text"]
    new = S.with_answer_of_set(doc, "post_co", {"id": "riser:x", "text": "Is it one?"}, "riser:x", "yes", "Pat", "2026-12-30T10:00:00")
    assert "added_elsewhere" not in new and new["added"] == doc["added"]


# ── more floors from a place that was itself carried over ──────────────────

def test_how_far_off_a_carried_place_may_be_goes_on_to_the_next_floors():
    held = Q.HELD()
    base = S.floors(held, {"rule": Q.RULE}, electric=Q.NONE)
    doc = Q.person(held, ("electric", 4, 1, "across", (420, 180), "2", "2"), base=base)
    old = A.record(doc, "filed", "riser-0000")
    old["places"]["2"].update(err_in=2.5, how="by the grid lines both plans have")
    places, _why = A.placed(held, base, "2", None, ["1", "2", "3"], old)
    assert places["2"] == old["places"]["2"] and set(places) == {"1", "2", "3"} and all(places[f]["err_in"] >= 2.5 for f in "13"), places
    old["places"]["2"].update(err_in=0.0)                    # put there by hand: nothing to carry on
    sure, _why = A.placed(held, base, "2", None, ["1", "2", "3"], old)
    assert all(sure[f]["err_in"] < 2.5 for f in "13")
    moved, _why = A.placed(held, base, "2", [400, 200], ["1", "2", "3"], dict(old, places={"2": dict(old["places"]["2"], err_in=2.5)}))
    assert moved["2"]["err_in"] == 0.0 and all(moved[f]["err_in"] < 2.5 for f in "13")      # a person showed the place again


# ── figures that are none ──────────────────────────────────────────────────

def test_a_figure_that_is_none_is_refused_and_never_an_error_of_ours():
    import asyncio
    import json
    from unittest.mock import patch
    import httpx
    db = R.db_with(R.held())
    m = Q.shown(db)
    bad = [{k: v} for k in ("count", "size_in", "turn", "trade", "first") for v in (math.nan, math.inf, -math.inf)] + [{"at": [math.nan, 1]}, {"at": [math.nan] * 3}, {"at": [math.inf, 1]}, {"count": 1e300}]

    async def go():
        with patch.object(R.server, "db", db), patch.object(R.server, "_SLEEVE_ONE_AT_A_TIME", asyncio.Lock()):
            R.server.auth_rate_limiter._hits.clear()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=R.server.app, raise_app_exceptions=False), base_url="http://t") as c:
                r = await c.post("/api/auth/login", json={"email": "admin@x.test", "password": "pw-made-up-1"})
                head = {"Authorization": "Bearer " + r.json()["token"], "content-type": "application/json"}
                return [(b, await c.post(R.BASE + URL, content=json.dumps({**Q.BODY, "at": [420, 180], "shown": m["shown"], **b}), headers=head)) for b in bad]
    for b, r in asyncio.run(go()):
        assert r.status_code == 422 and r.json()["detail"], (b, r.status_code, r.text[:200])
    assert not db[S.ANSWERS].docs
    plain = R.ask(db, "admin", ("POST", URL, {**Q.BODY, "at": [420, 180], "shown": m["shown"], "count": 99}))[0]
    assert plain.status_code == 422 and plain.json()["detail"][0]["input"] == 99      # FastAPI's own words where they can be said
