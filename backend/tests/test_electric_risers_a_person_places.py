"""ELECTRIC ON THE SLEEVE DRAWING. No electrical drawing is read, so every sheet says so and says what is true of the set; a person puts the electric risers where
they go, and no reading, answer or removal ever moves another hole's number or a riser's place in silence. Made-up buildings."""
from __future__ import annotations

import copy
import io
import os
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_drawing_routes as R  # noqa: E402
import test_sleeve_duct_and_riser_holes as D  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_electric_sheets as ES  # noqa: E402
from lib import plan_sleeve_added as A  # noqa: E402
from lib import plan_sleeve_dxf as DX  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_xlsx as X  # noqa: E402

fresh = R.fresh
NONE, LIGHTS, POWER = {"sheets": [], "lighting": [], "maybe": []}, {"sheets": [], "lighting": ["E-100.00"], "maybe": []}, {"sheets": ["E-201"], "lighting": ["E-100.00"], "maybe": []}
RULE = {"add_in": 2.0, "by": "Pat", "at": "2026-12-29T09:00:00", "suggested_by_app": True}
HELD = lambda: D.held([D.sheet("1", [D.mark(200, 200, "12X8 UP", 12, 8)]), D.sheet("2", [D.mark(200, 200, "12X8 UP/DN", 12, 8)]), D.sheet("3", [D.mark(200, 200, "12X8 DN", 12, 8)])])      # noqa: E731


def person(held, *risers, floor="2", who="Pat", base=None):
    """The document of somebody who puts `risers` ((trade, size, count, way, at, first, last)) on `floor`."""
    base = base or S.floors(held, {"rule": RULE}, electric=NONE)
    order, doc = [d["floor"]["key"] for d in base], {"rule": RULE}
    for i, (trade, size, count, way, at, first, last) in enumerate(risers):
        span = A.span_of(order, first, last)
        places, why = A.placed(held, base, floor, at, span)
        doc = A.with_added(doc, "filed", f"riser-{i:04d}", A.said_by_person(trade, "gas vent" if trade == "other" else None, size, count, way), span, places, why, who, "u1", f"2026-12-29T10:{i:02d}:00")
    return doc


def by_floor(held, doc, electric=NONE):
    return {d["floor"]["key"]: d for d in S.floors(held, S.of_set(doc, "filed"), electric=electric)}


def others(d):
    return [(r["no"], r["at_pt"], (r.get("hole") or {}).get("text"), r.get("dims")) for k in ("sleeves", "outlets", "ducts") for r in d[k]]


# ── what the set holds of electric ─────────────────────────────────────────

LIGHT_TEXT = "LIGHTING LEGEND SWITCH FIXTURE: RECESSED LIGHTING FIXTURES COUNT ALL FIXTURES ON A PANEL WITH A CIRCUIT BREAKER LOSS OF POWER FOR 10 HOURS"


@pytest.mark.parametrize("number,title,text,kind", [
    ("E-100.00", "LIGHTING PLAN", LIGHT_TEXT, "lighting"), ("E-100.00", None, LIGHT_TEXT, "lighting"), ("A.3.1", "FIRST FLOOR REFLECTED CEILING PLAN AND LIGHTING PLAN", "", "lighting"),
    ("A.3.1", "FIRST FLOOR REFLECTED CEILING PLAN", "UP 16 L1 L1 LIGHTING PLAN A.3.1 25", "lighting"), ("A.3.0", "FACADE LIGHTING AND APPLIANCES SCHEDULE", "", "lighting"),
    ("E-201", "POWER PLAN 2ND FLOOR", "", "power"), ("E-300", "ELECTRICAL RISER DIAGRAM", "", "power"), ("E-2", "LIGHTING AND POWER PLAN", "", "power"), ("E-1", "LIGHTING PLAN", LIGHT_TEXT + " ELECTRICAL RISER DIAGRAM", "power"),
    ("E-5", None, "", "maybe"), ("E-5", None, "ELECTRICAL RISER DIAGRAM", "power"), ("E-400", "PANEL SCHEDULES", "", "power"), ("EL-1", "2ND FLOOR", "ONE LINE DIAGRAM", "power"),
    ("EN-001", "LIGHTING PLANS (E-100) ENERGY ANALYSIS", "", None), ("EN-001", "COM CHECK", "LIGHTING PLANS (E-100)", None), ("FA-100", "FIRE ALARM RISER", "", None), ("A-101", "1ST FLOOR PLAN", "SEE LIGHTING PLAN E-100 FOR FIXTURES", None),
    ("A-501", "ELECTRIC METER ROOM DETAILS", "", "maybe"), ("P-101", "PLUMBING PLAN", "ELECTRIC WATER HEATER", None), ("T-001", "TITLE SHEET", "E-201 POWER PLAN", None)])
def test_a_lighting_plan_is_told_from_a_sheet_that_shows_risers(number, title, text, kind):
    assert ES.kind_of({"sheet_number": number, "sheet_title": title, "raw_text": text}) == kind


def test_the_lighting_plans_of_a_real_set_are_named_as_lighting_plans():
    folder = Path(os.environ.get("PLAN_FIXTURE_PDFS") or "none")
    files = sorted(folder.glob("*SET_UPDATED.pdf"))
    if not files:
        pytest.skip("needs the drawings")
    import pypdfium2
    pages = []
    for p in pypdfium2.PdfDocument(str(files[0])):
        t = p.get_textpage().get_text_range()
        got = re.findall(r"\bA\.\d\.\d\b", t)
        pages.append({"sheet_number": got[-1] if got else None, "sheet_title": None, "raw_text": t})
    got = ES.of_pages(pages)
    assert got["sheets"] == [] and {"A.3.1", "A.3.2", "A.3.3", "A.3.4"} <= set(got["lighting"])


@pytest.mark.parametrize("electric,says,never", [(NONE, "No electrical drawing is in this set.", "has"), (LIGHTS, "This set has a lighting plan (E-100.00) but no drawing that shows the electric risers.", "No electrical drawing"),
                                                 (POWER, "This set has electrical drawings (E-201) and the app has not read them yet.", "No electrical drawing"), (None, "No drawing that shows the electric risers was read.", "in this set")])
def test_every_floor_says_what_is_true_of_the_set_where_nobody_can_miss_it(electric, says, never):
    docs = S.floors(HELD(), {"rule": RULE}, electric=electric)
    from pypdf import PdfReader
    for d in docs:
        assert d["electric"]["text"] == f"{says} The electrician must give the place and size of each." and never not in d["electric"]["text"]
        assert S.floor_payload(d, {})["electric"]["text"] == d["electric"]["text"]
        if S.nothing_to_draw(d):
            continue
        text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(S.drawn(d, {}, {"project": "House"})["pdf"])).pages).split())
        assert text.count("ELECTRIC RISERS: NOT IN THIS DRAWING") == text.count(says) == 2, text          # under the plan's title and in the notes
    from openpyxl import load_workbook
    buf = io.BytesIO()
    X.workbook(docs, {"project": "House"}).save(buf)
    ws = load_workbook(buf)["Electric"]
    assert sum("ELECTRIC RISERS: NOT IN THIS DRAWING" == c.value for row in ws for c in row) == len(docs)


def box(word, x, y, h=6.0):
    return (word, x, y, x + 4.0 * len(word), y + h, "ltr")


@pytest.mark.parametrize("words,name", [([box("ELECTRIC", 10, 10), box("CLOSET", 46, 10)], "ELECTRIC CLOSET"), ([box("ELECTRIC", 10, 10), box("METERS", 10, 19), box("RM", 38, 19)], "ELECTRIC METERS RM"), ([box("ELEC.", 10, 10), box("RM.", 34, 10)], "ELEC RM"),
                                        ([box("ELEC.", 10, 10), box("W/D", 34, 10)], None), ([box("ELECTRIC", 10, 10), box("CHARGING", 46, 10)], None), ([box("98", 1, 10), box("STACKED", 13, 10), box("ELECTRIC", 45, 10), box("METERS", 81, 10)], None),
                                        ([box("ELECTRIC", 10, 10)], None), ([box("ELECTRIC", 10, 10), box("PANEL", 46, 10)], None), ([box("SEE", 10, 10), box("ELECTRIC", 26, 10), box("ROOM", 62, 10)], None)])
def test_only_a_room_the_plan_names_for_electric_is_one(words, name):
    assert [r["text"] for r in ES.rooms_of(words)] == ([name] if name else [])


def test_an_electric_closet_is_a_question_and_never_a_hole():
    held = HELD()
    page = {d["floor"]["key"]: d["frame"]["a_page_id"] for d in S.floors(held)}
    held["electric_rooms"] = {page[f]: [{"text": "ELECTRIC CLOSET", "at_pt": [150.0, 120.0]}] for f in "23"}
    docs = by_floor(held, {})
    ask = [q for q in docs["2"]["questions"] if q["id"].startswith("electric_room:")]
    assert len(ask) == 1 and ask[0]["at_pt"] and "2nd floor and the 3rd floor" in ask[0]["text"] and len(ask[0]["same"]) == 2 and not docs["1"]["electric"]["rooms"]
    said = S.with_answer_of_set({}, "filed", ask[0], ask[0]["id"], "yes", "Pat", "t", "2")
    docs = by_floor(held, said)
    assert all(d["added"] == [] for d in docs.values()) and "ELECTRIC CLOSET" in docs["3"]["electric"]["text"] and "still must be placed" in docs["3"]["electric"]["text"]
    assert not [q for f in "23" for q in docs[f]["questions"] if q["id"].startswith("electric_room:")]


# ── a person's risers ──────────────────────────────────────────────────────

def test_a_riser_has_one_number_on_all_its_floors_and_stands_in_every_file():
    held = HELD()
    docs = by_floor(held, person(held, ("electric", 4, 3, "across", (420, 180), "1", "3"), ("electric", None, 1, "across", (450, 240), "2", "2"), ("fire_alarm", 1, 1, "up", (480, 300), "2", "3")))
    assert [[r["no"] for r in docs[f]["added"]] for f in "123"] == [["E-1"], ["E-1", "E-2", "FA-1"], ["E-1", "FA-1"]]
    e1, e2 = docs["2"]["added"][:2]
    assert e1["place_basis"] == "placed by a person in the app, to confirm by the electrical engineer" and len(e1["each_pt"]) == 3 and e1["hole"]["d_in"] == 6.0 and e1["dims"]["x"]["grid"] and e1["floors"] == ["1", "2", "3"]
    assert e2["hole"]["d_in"] is None and "size" in " ".join(e2["confirm"]) and docs["2"]["electric"]["placed"] == 2
    from pypdf import PdfReader
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(S.drawn(docs["2"], {}, {"project": "House"})["pdf"])).pages).split())
    for w in ("ELECTRIC: RISER SCHEDULE", "FIRE ALARM: RISER SCHEDULE", "MECHANICAL: DUCT SCHEDULE", "PLUMBING: SLEEVE SCHEDULE", "ELECTRIC: 2 risers placed by a person", "MECHANICAL: 1 duct", "the 1st floor to the 3rd floor", "3 holes, 6\" round"):
        assert w in text, w
    cad = DX.dxf(docs["2"], {}).decode("cp1252", "replace")
    for layer in ("ELECTRIC-RISER-HOLE", "ELECTRIC-RISER-HOLE-SIZE-TO-CONFIRM", "FIRE-ALARM-RISER-HOLE", "MECHANICAL-DUCT-HOLE", "ELECTRIC-TAGS", "PLUMBING-TAGS", "PLUMBING-SLEEVE-SANITARY"):
        assert layer in cad, layer
    buf = io.BytesIO()
    X.workbook(list(docs.values()), {}).save(buf)
    from openpyxl import load_workbook
    rows = [[c.value for c in r] for r in load_workbook(buf)["Electric"]]
    assert sum(r[1] == "E-1" for r in rows) == 3 and sum(r[1] == "E-2" for r in rows) == 1


@pytest.mark.parametrize("seed", range(12))
def test_no_riser_moves_a_number_or_a_place_of_what_the_drawings_show(seed):
    rnd, held = random.Random(seed), HELD()
    before = {d["floor"]["key"]: d for d in S.floors(held, {"rule": RULE}, electric=NONE)}
    risers = [(rnd.choice(list(A.TRADES)), rnd.choice([None, 0.5, 1.25, 2, 4, 6]), rnd.randint(1, 5), rnd.choice(["across", "up"]), (rnd.uniform(20, 900), rnd.uniform(20, 500)), *sorted((rnd.choice("12"), rnd.choice("23")))) for _ in range(6)]
    risers = [r for r in risers if r[5] <= "2" <= r[6]]
    doc = person(held, *risers)
    after = by_floor(held, doc)
    assert all(others(before[f]) == others(after[f]) for f in before)
    nos = {r["id"]: r["no"] for r in doc["added"]}
    for f in after:                                     # one number on every floor, each once
        assert all(nos[r["id"]] == r["no"] for r in after[f]["added"]) and len({r["no"] for r in after[f]["added"]}) == len(after[f]["added"])
        for r in after[f]["added"] + after[f]["added_open"]:
            assert f in r["floors"]


def test_a_number_is_never_given_twice_and_a_moved_riser_keeps_its_own():
    held, base = HELD(), S.floors(HELD(), {"rule": RULE}, electric=NONE)
    doc = person(held, *[("electric", 2, 1, "across", (100 + 60 * i, 300), "2", "2") for i in range(3)])
    doc = A.with_removed(doc, "filed", "riser-0002", "Pat", "u1", "t9")
    places, why = A.placed(held, base, "2", (600, 200), ["2", "3"], A.record(doc, "filed", "riser-0000"))
    doc = A.with_change(doc, "filed", "riser-0000", A.said_by_person("electric", None, 3, 2, "up"), ["2", "3"], places, why, "Sam", "u2", "t10")
    places, why = A.placed(held, base, "2", (640, 100), ["2"])
    doc = A.with_added(doc, "filed", "riser-0009", A.said_by_person("electric", None, 2, 1, "up"), ["2"], places, why, "Pat", "u1", "t11")
    got = by_floor(held, doc)["2"]["added"]
    assert [(r["no"], r["at_pt"], r["size"]["in"], r["by"]) for r in got] == [("E-1", [600.0, 200.0], 3.0, "Sam"), ("E-2", [160.0, 300.0], 2.0, "Pat"), ("E-4", [640.0, 100.0], 2.0, "Pat")]
    assert A.record(doc, "filed", "riser-0000")["was"][0]["by"] == "Pat" and [h["value"] for h in doc["history"]][-3:] == ["took out E-3", "changed E-1", "added E-4"]


def test_a_riser_is_held_against_columns_walls_and_the_other_holes():
    held, col = HELD(), M.columns("2")[4]["polygon_a"]
    base = by_floor(held, {})["2"]
    mid = (sum(p[0] for p in col) / 4, sum(p[1] for p in col) / 4)
    pipe = base["sleeves"][0]["at_pt"]
    risers = [("electric", 2, 1, "across", (pipe[0] + 1, pipe[1]), "2", "2"), ("electric", None, 1, "across", mid, "2", "2")]
    d = by_floor(held, person(held, *risers))["2"]
    said = {no: " ".join(t["text"] for t in d["trouble"] if no in map(str, t["of"])) for no in ("E-1", "E-2")}
    assert all(r["trouble"] for r in d["added"]) and "overlap" in said["E-1"] and "column" in said["E-2"]
    assert any(set(map(str, t["of"])) >= {"E-1", str(base["sleeves"][0]["no"])} for t in d["trouble"])


def moved_plan(held, by=(0.0, 0.0), page="A2", name=None):
    """The same set read again: the zero of floor 2's lines stands elsewhere, or its plan is another page or carries other names."""
    h = copy.deepcopy(held)
    g = h["grids"]["S2"]
    h["grids"]["S2"] = dict(g, lines=[dict(ln, name=(name or {}).get(ln["name"], ln["name"]), p1_pt=[ln["p1_pt"][0] + by[0], ln["p1_pt"][1] + by[1]], p2_pt=[ln["p2_pt"][0] + by[0], ln["p2_pt"][1] + by[1]]) for ln in g["lines"]])
    return h


def test_a_riser_whose_plan_changed_is_asked_about_again_and_not_moved():
    held = HELD()
    doc = person(held, ("electric", 4, 1, "across", (420, 180), "2", "2"))
    assert by_floor(moved_plan(held, (0.4, 0.4)), doc)["2"]["added"][0]["at_pt"] == [420.0, 180.0]                 # the same lines, read a hair apart
    for again in (moved_plan(held, (30.0, 0.0)), moved_plan(held, name={"2": "7"})):
        d = by_floor(again, doc)["2"]
        assert d["added"] == [] and [r["no"] for r in d["added_open"]] == ["E-1"] and "grid line" in d["added_open"][0]["why"] and "E-1" in d["electric"]["text"]
    assert by_floor(moved_plan(held, (30.0, 0.0)), doc)["2"]["added_open"][0]["at_pt"] == [450.0, 180.0]           # its distances, as a proposal
    assert doc["added"][0]["places"]["2"]["at"] == [420.0, 180.0]


def test_a_floor_whose_place_is_not_shown_is_asked_and_can_be_given_by_itself():
    held = HELD()
    held["grids"] = {k: v for k, v in held["grids"].items() if k != "S3"}
    base = S.floors(held, {"rule": RULE}, electric=NONE)
    doc = person(held, ("electric", 4, 1, "across", (420, 180), "1", "3"), base=base)
    rec = doc["added"][0]
    lost = [f for f in "123" if f not in rec["places"]]
    docs = by_floor(held, doc)
    assert all([r["no"] for r in docs[f]["added_open"]] == ["E-1"] and not docs[f]["added"] for f in lost) and all(docs[f]["added"] for f in "123" if f not in lost)
    places, why = A.placed(held, base, "3", (430, 190), rec["floors"], rec, True)
    doc = A.with_change(doc, "filed", rec["id"], A.said_by_person("electric", None, 4, 1, "across"), rec["floors"], places, why, "Pat", "u1", "t9")
    docs = by_floor(held, doc)
    assert docs["3"]["added"][0]["at_pt"] == [430.0, 190.0] and docs["2"]["added"][0]["at_pt"] == [420.0, 180.0] and not docs["3"]["added_open"]


def test_answers_from_before_and_of_another_set_are_what_they_were():
    held = HELD()
    old = {"rule": RULE, "answers": [{"id": "row_order", "value": "yes", "set": "filed", "floor": "2", "at": "t"}]}
    a, b = by_floor(held, old), {d["floor"]["key"]: d for d in S.floors(held, dict(S.of_set(old, "filed"), added=[]), electric=NONE)}
    assert a == b and "added" not in S.of_set(old, "filed")
    doc = person(held, ("electric", 4, 1, "across", (420, 180), "2", "2"))
    doc = dict(doc, added=doc["added"] + [dict(doc["added"][0], set="post_co", id="riser-post")])
    q = {"id": "duct_rule", "text": "?"}
    after = S.with_answer_of_set(doc, "filed", q, "duct_rule", "yes", "Pat", "t", "2")
    assert after["added"] == doc["added"] and [r["set"] for r in S.of_set(after, "post_co")["added"]] == ["post_co"]
    assert S.with_rule(after, 3.0, "Pat", "t2")["added"] == doc["added"]


def test_a_floor_that_is_called_otherwise_now_keeps_its_riser():
    rec = {"id": "x", "from": "1", "to": "2", "floors": ["1", "2"], "places": {"1": 1, "2": 2}, "not_carried": {}, "printed": {"1": ["ground"]}}
    now = A.today(rec, {"printed": {"ground": ["ground"], "1": ["1"], "2": ["2"]}})
    assert now["floors"] == ["ground", "2"] and now["places"] == {"ground": 1, "2": 2} and now["from"] == "ground"


@pytest.mark.parametrize("bad", [dict(size_in=0.2), dict(size_in=30), dict(size_in=1.1), dict(count=0), dict(count=40), dict(trade="gas"), dict(trade="other")])
def test_what_no_pipe_can_be_is_refused_in_words(bad):
    say = dict(trade="electric", what=None, size_in=2, count=1, way="across")
    with pytest.raises(ValueError):
        A.said_by_person(*[bad.get(k, say[k]) for k in say]) if bad.get("count") != 0 else A.said_by_person("electric", None, 2, -1, "across")


# ── over HTTP ──────────────────────────────────────────────────────────────

BODY = {"trade": "electric", "size_in": 4, "count": 2, "way": "across", "first": "1", "last": "3"}
ID = "r-made-up-1"


def shown(db):
    return R.ask(db, "admin", ("GET", "/2/place-map", None))[0].json()


def test_a_person_adds_moves_and_takes_out_a_riser():
    db = R.db_with(R.held())
    m = shown(db)
    assert m["image"].startswith("data:image/png") and m["rulers"]["kind"] == "lines" and m["pt_per_dot"] > 0 and m["ppi"] == M.PPI
    put = dict(BODY, at=[420, 180], shown=m["shown"])
    a, twice, two, one, lst = R.ask(db, "pm", ("POST", f"/2/risers/{ID}", put), ("POST", f"/2/risers/{ID}", put), ("GET", "/2", None), ("GET", "/1", None), ("GET", "", None))
    assert a.status_code == twice.status_code == 200, a.text
    r = two.json()["added"][0]
    assert len(two.json()["added"]) == 1 and r["no"] == "E-1" and r["by"] == "pm person" and one.json()["added"][0]["no"] == "E-1" and lst.json()["floors"][1]["electric"] == 1
    where = r["at_pt"]
    sized, moved, after = R.ask(db, "admin", ("PUT", f"/2/risers/{ID}", dict(BODY, size_in=None, count=1, seen=r["at"])), ("PUT", f"/2/risers/{ID}", dict(put, at=[500, 200])), ("GET", "/2", None))
    assert sized.status_code == moved.status_code == 200 and after.json()["added"][0]["at_pt"] == [500, 200] and where == [420, 180]
    late = R.ask(db, "pm", ("PUT", f"/2/risers/{ID}", dict(put, seen=r["at"])))[0]
    assert late.status_code == 409 and "admin person" in late.json()["detail"]
    gone, floor, third, last = R.ask(db, "admin", ("DELETE", f"/2/risers/{ID}", None), ("GET", "/2", None), ("POST", "/2/risers/r-made-up-2", put), ("GET", "/2", None))
    assert gone.status_code == third.status_code == 200 and floor.json()["added"] == []
    assert last.json()["added"][0]["no"] == "E-2"
    assert len(db[S.ANSWERS].docs) == 1 and len(db[S.ANSWERS].docs[0]["added"]) == 2


@pytest.mark.parametrize("change,code", [({"shown": "older"}, 409), ({"at": None}, 422), ({"at": [-5, 10]}, 422), ({"at": [1e9, 10]}, 422), ({"first": "3", "last": "3"}, 422), ({"last": "99"}, 422), ({"size_in": 77}, 422), ({"trade": "gas"}, 422), ({"count": 99}, 422)])
def test_a_riser_that_cannot_be_is_refused_and_nothing_is_kept(change, code):
    db = R.db_with(R.held())
    r = R.ask(db, "admin", ("POST", f"/2/risers/{ID}", {**BODY, "at": [420, 180], "shown": shown(db)["shown"], **change}))[0]
    assert r.status_code == code and not db[S.ANSWERS].docs, r.text


@pytest.mark.parametrize("who", ["pm_elsewhere", "other_company", "super", "cp", None])
def test_nobody_else_adds_a_riser(who):
    db = R.db_with(R.held())
    put = dict(BODY, at=[420, 180], shown=shown(db)["shown"])
    got = R.ask(db, who, ("GET", "/2/place-map", None), ("POST", f"/2/risers/{ID}", put), ("PUT", f"/2/risers/{ID}", put), ("DELETE", f"/2/risers/{ID}", None))
    assert {r.status_code for r in got} <= {401, 403, 404} and not db[S.ANSWERS].docs


def test_the_sheets_of_today_say_what_the_set_holds_of_electric():
    db = R.db_with(R.held())
    assert "No electrical drawing is in this set." in R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]
    db.project_files.docs.append({"_id": "f1", "project_id": str(R.PROJ), "name": "E.pdf", "is_deleted": False})
    db.document_page_index.docs.append({"_id": "e1", "project_id": str(R.PROJ), "file_id": "f1", "sheet_number": "E-100.00", "sheet_title": "LIGHTING PLAN", "raw_text": LIGHT_TEXT, "superseded_by": None, "page_number": 1})
    text = R.ask(db, "admin", ("GET", "/2", None))[0].json()["electric"]["text"]
    assert "lighting plan (E-100.00) but no drawing that shows the electric risers" in text and "No electrical" not in text
