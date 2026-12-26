"""Which floors a title names, which sheets are named instead of dropped, and which totals are "at least" for it: by trade,
by floor and by drawing set. Every title, sheet and number here is invented."""
import asyncio
import itertools
import logging
import random

import pytest

from lib import plan_set_health as H
from lib import plan_sheet_kind as K
from lib import plan_sheet_ledger as L
from lib import plan_sheet_roles as R
from lib import plan_takeoff_plain as PL
from lib import plan_text as T
from lib import plan_title_block as TB

KW = {"A": "PLAN", "S": "FRAMING PLAN", "M": "MECHANICAL PLAN", "P": "PLUMBING PLAN"}
DISC = {"A": "AR", "S": "ST", "M": "ME", "P": "PL"}


def nth(n):
    return f"{n}" + ("TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH"))


def page(n, num, title, file="SET.pdf", **more):
    return {"page_id": f"{file}{n}", "file_id": file, "file_name": file, "page_number": n, "sheet_number": num, "sheet_title": title,
            "index_state": "read", "discipline": DISC.get((num or "?")[0], "other"),
            "title_read": {"status": "single" if title else "missing", "sources": {"title_block": title} if title else {}}, **more}


def building(trades="AS", floors=(1, 2, 3), file="SET.pdf", roof=True, start=1):
    """{(trade, floor): page} of a set with every plan."""
    out = {}
    for t in trades:
        for k, f in enumerate(list(floors) + (["roof"] if roof else [])):
            title = f"{'ROOF' if f == 'roof' else nth(f) + ' FLOOR'} {KW[t]}"
            out[(t, f)] = page(start + len(out), f"{t}-1{k + 1:02d}", title, file)
    return out


def titled(p, title):
    return dict(p, sheet_title=title, title_read={"status": "single", "sources": {"title_block": title}})


def short(items):
    return {t for i in items if i["can_hold"] for t in i["trades"]}


def groups(pages, tracks=None):
    return {e["key"]: e for e in L.ledger(pages, tracks)}


def row(trade, sk="filed", floors=(("1", 5),)):
    return PL.Item(sk, PL.TRADE_NAME[trade], "x", 5, "each", True, "", floors)


# ── the numbers in a title ───────────────────────────────────────────────

@pytest.mark.parametrize("title,want", [
    ("CELLAR & 1ST FLOOR PLAN", ["1", "cellar"]), ("1ST FLOOR AND CELLAR PLANS", ["1", "cellar"]),
    ("BASEMENT AND FIRST FLOOR PLANS", ["1", "cellar"]), ("CELLAR, FIRST & SECOND FLOOR PLANS", ["1", "2", "cellar"]),
    ("FIRST UNDERGROUND FLOOR PLAN", ["cellar"]), ("1ST CELLAR PLAN", ["cellar"]), ("CELLAR PLAN", ["cellar"]),
    ("SUB-CELLAR PLAN", ["subcellar"]), ("SUB-BASEMENT PLAN", ["subcellar"]), ("CELLAR LEVEL 2 PLAN", ["subcellar"]),
    ("SUB-CELLAR & CELLAR PLAN", ["cellar", "subcellar"]),
    ("LOWER ROOF PLAN", []), ("SETBACK ROOF PLAN", []), ("ROOF TERRACE PLAN", []), ("MAIN ROOF PLAN", ["roof"]),
    ("2ND THRU. 5TH FLOOR PLAN", ["2", "3", "4", "5"]), ("40TH-45TH FLOOR PLAN", [str(n) for n in range(40, 46)]),
    ("9TH-10TH FL. PLAN", ["10", "9"]), ("5TH, 6TH & 7TH FLOOR PARTITION PLAN", ["5", "6", "7"]),
    ("2ND THRU 8TH FLOOR PLAN (EVEN FLOORS)", []), ("2ND THRU 8TH FLOOR PLAN (ALTERNATE FLOORS)", []),
    ("2ND THRU 8TH FLOOR PLAN EXCEPT 5TH", []), ("2ND FLOOR PLAN - REFER TO 5TH FLOOR FOR DIMENSIONS", ["2"]),
    ("5TH FLOOR PLAN SIMILAR TO 6TH FLOOR", []), ("FLOOR PLAN SIMILAR TO 5TH FLOOR", []),
    ("FLOOR PLAN - 9TH AV.", []), ("6TH FLOOR PLAN - 9TH AV.", ["6"]), ("3RD FLOOR PLAN - 2ND ISSUE", ["3"]),
    ("FLOOR PLAN - 2ND SUBMISSION", []), ("3RD LEVEL PLAN", ["3"]), ("2ND FL. PLAN", ["2"])])
def test_the_floors_a_title_names(title, want):
    assert sorted(R.title_levels(title)) == sorted(want)


@pytest.mark.parametrize("joint", ["-", " - ", "\u2013", "\u2014", " \u2014 ", "\u2212", " TO ", " THRU ", " THRU. ", " THROUGH "])
@pytest.mark.parametrize("word", ["FLOOR", "FL.", "FLR", "FLRS"])
def test_property_a_range_is_every_floor_of_it_however_it_is_written(joint, word):
    for a, b in [(2, 3), (2, 8), (12, 15), (38, 43), (61, 70)]:
        title = f"{nth(a)}{joint}{nth(b)} {word} PLAN"
        want = [str(n) for n in range(a, b + 1)]
        assert sorted(R.title_levels(title), key=int) == want, title
        assert PL.floor_keys(title) == want, title


@pytest.mark.parametrize("noun", ["AV.", "WAY", "PLAZA", "HIGHWAY", "ISSUE", "REVISION", "SUBMISSION", "ADDENDUM"])
def test_property_a_number_before_any_other_word_is_no_floor(noun):
    for n in (2, 3, 9, 21):
        assert R.title_levels(f"FLOOR PLAN - {nth(n)} {noun}") == []
        assert R.title_levels(f"6TH FLOOR PLAN - {nth(n)} {noun}") == ["6"]


def test_a_second_number_nothing_explains_is_asked():
    assert R.title_levels("FLOOR PLAN - 9TH ZEBRA") == [] and R.title_levels("6TH FLOOR PLAN - 9TH ZEBRA") == []


def test_property_every_reader_gives_the_same_numbers():
    words = ["CELLAR", "1ST", "2ND", "5TH", "FLOOR", "PLAN", "&", "-", "THRU", "EXCEPT", "SEE", "ROOF", "9TH", "AVENUE", ","]
    rng = random.Random(7)
    for _ in range(3000):
        title = " ".join(rng.choice(words) for _ in range(rng.randint(2, 7)))
        nums = sorted(int(x) for x in R.title_levels(title) if x.isdigit())
        keys = [int(x) for x in PL.floor_keys(title) if x.isdigit()]
        assert not nums or nums == keys, title


def test_one_drawing_is_never_counted_on_a_floor_its_title_leaves_out():
    class View:
        note = "1/8"

        def __init__(self, title):
            self.title = title
    for title in ("2ND THRU 8TH FLOOR PLAN (EVEN FLOORS)", "2ND-8TH FLOOR PLAN EXCEPT 5TH", "5TH FLOOR PLAN - REFER TO 6TH FLOOR"):
        assert R.typical_floors({"levels": R.title_levels(title)}, [View(title)])[0] is None, title
    title = "2ND \u2014 5TH FLOOR PLAN"
    assert R.typical_floors({"levels": R.title_levels(title)}, [View(title)])[0] == ["2", "3", "4", "5"]


# ── a sheet that says it is a floor, by a name no number can be put to ─────

UNNUMBERED = ["GROUND FLOOR PLAN", "LOBBY LEVEL PLAN", "LOWER LEVEL PLAN", "UPPER LEVEL FLOOR PLAN", "LEVEL 1 PLAN", "L1 PLAN", "LOW ROOF PLAN",
              "FLOOR PLANS", "LEVELS 1 THRU 2 PLAN", "2ND THRU 8TH FLOOR PLAN (ODD FLOORS)"]


# (LEVEL 1 FRAMING PLAN is left out: the structure step reads framing plans by LEVEL numbers)
@pytest.mark.parametrize("title,trade", [(t, "A") for t in UNNUMBERED] + [(t, "S") for t in UNNUMBERED if t != "LEVEL 1 PLAN"])
def test_a_floor_with_no_number_makes_its_trade_at_least(title, trade):
    b = building()
    for t in "AS":
        b.pop((t, 1))
    items = H.title_items(list(b.values()) + [page(40, f"{trade}-140", title.replace("PLAN", KW[trade]) if trade == "S" else title)])
    # a title that names a floor the other trade has no plan of proves that floor for it too; these name none, or one it has
    names_none = title in ("UPPER LEVEL FLOOR PLAN", "FLOOR PLANS", "2ND THRU 8TH FLOOR PLAN (ODD FLOORS)")
    assert short(items) == ({trade} if names_none else {"A", "S"}), items


def test_a_bare_floor_plan_beside_a_full_set_shortens_nothing():
    assert short(H.title_items(list(building().values()) + [page(40, "A-140", "FLOOR PLAN")])) == set()


# ── a plan of part of a floor ────────────────────────────────────────────

PARTS = ["NORTH WING", "WING A", "WEST HALF", "AREA 1", "ZONE B", "SECTOR 2", "QUADRANT 3", "EAST PORTION", "BLOCK A", "PHASE 2", "SEGMENT B", "NORTH SIDE"]


@pytest.mark.parametrize("part", PARTS)
@pytest.mark.parametrize("trade", "ASP")
def test_a_plan_of_part_of_a_floor_is_not_the_floor(part, trade):
    b = building("ASP")
    p = b[(trade, 2)] = titled(b[(trade, 2)], f"2ND FLOOR {KW[trade]} - {part}")
    pages = list(b.values())
    assert K.coverage_of(p["sheet_title"]) == "partial"
    # no framing is taken off a plan of part of a floor
    assert groups(pages)[p["page_id"]]["group"] == "named" and short(H.title_items(pages)) == ({"A", "S"} if trade == "A" else {trade})


@pytest.mark.parametrize("title", ["2ND FL. PLAN", "2ND FLOOR DIMENSION PLAN", "2ND FLOOR PARTITION PLAN", "2ND FLOOR PLAN - BLOCK 1234, LOT 5",
                                   "2ND FLOOR PLAN & AREA SCHEDULE"])
def test_a_whole_plan_worded_another_way_is_not_called_part(title):
    assert K.coverage_of(title) != "partial"


# ── a floor plan that shares its sheet ───────────────────────────────────

SHARED = ["FLOOR PLANS & ELEVATIONS", "FIRST FLOOR & SITE PLAN", "SITE & FIRST FLOOR PLAN", "SITE PLAN AND FIRST FLOOR PLAN",
          "FIRST FLOOR PLAN / REFLECTED CEILING PLAN", "1ST FLOOR PLAN, SECTIONS AND DETAILS", "1ST FLOOR PLAN SEE 2ND FLOOR FOR NOTES"]


@pytest.mark.parametrize("title", SHARED)
def test_a_floor_plan_that_shares_its_sheet_is_named_and_shortens(title):
    b = building()
    b[("A", 1)] = titled(b[("A", 1)], title)
    e = groups(list(b.values()))[b[("A", 1)]["page_id"]]
    assert e["group"] in ("named", "used"), e["what"]
    if e["group"] == "named":
        got = short(H.title_items(list(b.values())))
        assert {"A"} <= got <= {"A", "S"} and "not a floor's plan" not in e["what"]
        assert ("S" in got) == (groups(list(b.values()))[b[("S", 1)]["page_id"]]["group"] == "named")


@pytest.mark.parametrize("title", ["1ST & 2ND FLOOR REFLECTED CEILING PLAN", "CELLAR & FIRST FLOOR EGRESS PLAN", "FIRST FLOOR POWER & LIGHTING PLAN",
                                   "FIRST FLOOR PLAN - LIFE SAFETY", "FIRST FLOOR DEMOLITION PLAN", "FIRST FLOOR FINISH PLAN",
                                   "FIRST FLOOR & SITE PLAN", "FIRST FLOOR PLAN / REFLECTED CEILING PLAN"])
def test_beside_the_floors_own_plan_it_is_set_aside_with_nothing_said(title):
    pages = list(building().values()) + [page(40, "A-140", title)]
    assert groups(pages)["SET.pdf40"]["group"] == "aside" and H.title_items(pages) == []


# ── the floors a building has ────────────────────────────────────────────

def test_no_floor_13_is_not_a_missing_floor_unless_something_names_it():
    fl = [f for f in range(1, 16) if f != 13]
    assert H.title_items(list(building(floors=fl).values())) == []
    fl12 = [f for f in fl if f != 12]
    assert any("floor 12:" in i["detail"] for i in H.title_items(list(building(floors=fl12).values())))
    assert any("floor 13:" in i["detail"] for i in H.title_items(list(building(floors=fl).values()), None, ["13TH FLOOR"]))


def test_a_sub_cellar_does_not_stand_in_for_the_cellar():
    b = building()
    pages = list(b.values()) + [page(40, "A-140", "SUB-CELLAR PLAN"), page(41, "S-140", "CELLAR FRAMING PLAN")]
    said = [i["detail"] for i in H.title_items(pages)]
    assert "No architectural plan is used for the cellar: what is there is not counted" in said
    assert "No structural plan is used for the sub-cellar: what is there is not counted" in said


# ── two drawing sets ─────────────────────────────────────────────────────

def two_sets():
    a, b = building("A", file="FILED.pdf"), building("A", file="OWNER.pdf")
    return a, b


def test_a_floor_missing_from_one_set_is_not_hidden_by_the_other():
    a, b = two_sets()
    a.pop(("A", 2))
    tracks = [("filed", list(a.values())), ("owner", list(b.values()))]
    unread = H.unread_list(H.title_items([p for _t, ps in tracks for p in ps], tracks))
    rows, left = PL._with_unread([row("Walls", "filed"), row("Walls", "latest")], unread)
    assert rows[0].minimum and "floor 2" in rows[0].minimum_why and not rows[1].minimum
    assert [n.sets_said() for n in left] == ["City-filed drawings"]


def test_the_same_gap_in_both_sets_is_one_line():
    a, b = two_sets()
    a.pop(("A", 2)), b.pop(("A", 2))
    tracks = [("filed", list(a.values())), ("owner", list(b.values()))]
    unread = H.unread_list(H.title_items([p for _t, ps in tracks for p in ps], tracks))
    rows, left = PL._with_unread([row("Walls", "filed"), row("Walls", "latest")], unread)
    assert rows[0].minimum and rows[1].minimum and len(left) == 1


@pytest.mark.parametrize("text,shows", [("STAIR A DN 16", True), ("16R DN", True), ("DN 16R", True), ("18 RISERS DN", True), ("SLOPE DN 12", False),
                                        ("DN 1/4\" PER FT", False), ("4\" DN", False), ("DN 12\"", False), ("ROOF DRAIN", False), ("DN 10'-0\"", False)])
def test_stairs_going_down_from_a_roof_plan_show_the_bulkhead(text, shows):
    assert L.shows_bulkhead(page(1, "A-105", "ROOF PLAN", raw_text=f"ROOF PLAN\n{text}\nPARAPET")) is shows


def test_a_bulkhead_a_roof_plan_may_show_is_not_called_uncounted():
    pages = list(building("AM").values()) + [page(40, "A-140", "BULKHEAD PLAN")]
    said = [i for i in H.title_items(pages) if i["own"] == ["M"]]
    assert [i["detail"] for i in said] == ["No mechanical plan is titled for the bulkhead: check that the roof plan shows it"]
    assert not said[0]["can_hold"]


# ── a question already answered, a paper, a caption ──────────────────────

def test_a_second_set_the_office_answered_is_not_asked_about_again():
    b = building("A")
    second = [page(50 + k, f"A.1.{k}", f"{nth(k)} FLOOR PLAN") for k in (1, 2, 3)]
    pages = list(b.values()) + second
    assert any(i["subject"].startswith("second") for i in H.title_items(pages, [("filed", pages)]))
    used = [("filed", list(b.values()))]
    assert H.title_items(pages, used) == []
    keys = {p["page_id"] for p in second}
    e = {x["key"]: x for x in L.read(pages, used, (), keys)[0]}
    assert {e[k]["what"] for k in keys} == {"left out by the office's answer"}


LETTER = dict(sheet_type="notes", spaces=[], notes=["Dear Sir"], summary="a letter to the owner", is_spec_page=False)


def _live(pages):
    """The ledger's items through the live server's own query, on a database that returns only what is asked for."""
    import server
    from tests.async_fake_mongo import AsyncFakeDB
    db = AsyncFakeDB()

    async def run():
        for f in {p["file_id"] for p in pages}:
            await db.project_files.insert_one({"_id": f, "project_id": "p", "name": f, "is_deleted": False})
        for p in pages:
            await db.document_page_index.insert_one(dict(p, _id=p["page_id"], project_id="p", file_hash=p["file_id"]))
        return await server._glyph_inputs("p")
    old, server.db = server.db, db
    try:
        return asyncio.run(run())[0]
    finally:
        server.db = old


def test_the_live_query_asks_for_what_tells_a_letter_from_a_drawing(monkeypatch):
    import server

    async def live(_pid):
        return ["SET.pdf"]
    monkeypatch.setattr(server, "_live_plan_file_ids", live)
    got = _live([page(1, None, "LETTER", **LETTER)])
    assert {k: got[0].get(k) for k in ("sheet_type", "spaces", "notes", "summary")} == {k: LETTER[k] for k in ("sheet_type", "spaces", "notes", "summary")}


def test_the_fake_database_returns_only_what_is_asked_for():
    from tests.async_fake_mongo import AsyncFakeDB

    async def run():
        db = AsyncFakeDB()
        await db.c.insert_one({"_id": 1, "a": 1, "b": {"x": 1, "y": 2}, "l": [{"x": 1, "y": 2}]})
        return [await db.c.find_one({}, p) for p in ({"a": 1}, {"_id": 0, "b.x": 1}, {"l.x": 1}, {"b": 0}, None)]
    assert asyncio.run(run()) == [{"_id": 1, "a": 1}, {"b": {"x": 1}}, {"_id": 1, "l": [{"x": 1}]}, {"_id": 1, "a": 1, "l": [{"x": 1, "y": 2}]},
                                  {"_id": 1, "a": 1, "b": {"x": 1, "y": 2}, "l": [{"x": 1, "y": 2}]}]


def paper(n, sheet="PERMIT"):
    return {"kind": H.SHEET_NOT_READ, "sheet": sheet, "track": None, "subject": f"paper F.pdf p{n}", "file": "F.pdf", "reason": "x",
            "trades": [], "own": [], "can_hold": False, "detail": f"F.pdf p{n}: papers, not drawings"}


def test_papers_are_one_line_of_no_trade_whatever_the_sets():
    rows = [row(t, sk) for sk in ("filed", "latest") for t in ("Equipment", "Roof drains", "Walls")]
    got, left = PL._with_unread(rows, H.unread_list([paper(n) for n in range(1, 6)]))
    assert [(n.trade, n.what, n.count) for n in left] == [(PL.NO_TRADE, "Papers, not drawings (5 pages)", 5)]
    p = PL.Plain(got, left, None)
    assert not any("Papers" in t["text"] for t in PL.tallies(p)) and PL.html(p).count("Papers, not drawings") == 1


def test_a_paper_is_of_no_trade():
    e = L.ledger([page(1, "P-101", "1ST FLOOR PLUMBING PLAN"), page(2, None, None, discipline="PL", raw_text="Dear Sir, " * 400, is_spec_page=True, **{
        k: v for k, v in LETTER.items() if k != "is_spec_page"})])
    got = [x for x in e if x["step"] == "paper"]
    assert got and all(x["own"] == frozenset() for x in got)


def test_a_line_that_shortens_several_trades_is_one_entry():
    unread = H.unread_list(H.title_items([p for k, p in building("A").items() if k != ("A", 2)]))
    rows, left = PL._with_unread([row(t, sk) for sk in ("filed", "latest") for t in ("Doors & windows", "Walls")], unread)
    assert all(r.minimum for r in rows) and len(left) == 1 and left[0].count == 1
    p = PL.Plain(rows, left, None)
    for k, t in itertools.product(("filed", "latest"), ("Doors & windows", "Walls")):      # and each trade still says it
        assert PL.not_in_totals(p, k, PL.TRADE_NAME[t])[0] == 1


def test_a_name_is_cut_only_from_a_line_that_starts_with_sheet():
    ns = [PL.NotChecked("filed", "Equipment", "sheet M-101 could not be read", 1, noun=("sheet", "sheets")),
          PL.NotChecked("filed", "Equipment", "No mechanical plan is used for floor 2", 1, noun=("sheet", "sheets"))]
    for order in (ns, ns[::-1]):
        got = PL._left_words(order, True)
        assert "M-101" in got and "hanical plan" not in got.replace("mechanical plan", "")


def test_two_pages_with_one_number_are_both_named():
    a = page(1, "A-110", "ZEBRA PLAN", "ONE.pdf")
    b = page(1, "A-110", "PARTIAL 3RD FLOOR PLAN", "TWO.pdf")
    c = page(2, "A-110", "QUARTZ PLAN", "TWO.pdf")
    items = [i for i in H.title_items(list(building().values()) + [a, b, c]) if i["sheet"] == "A-110"]
    assert len(items) == 3 and len(H.unread_list(items)) == 3


def test_a_used_plan_is_not_said_to_be_unused():
    pages = [dict(page(n, f"P-10{n}", f"{nth(n)} FLOOR PLAN"), title_read={"status": "single", "sources": {"caption": [f"{nth(n)} FLOOR PLAN"]}})
             for n in (1, 2)]
    got = [g for g in H.grouped(H.unread_list(H.title_items(pages))) if g["step"] == "caption"]
    assert len(got) == 1 and len(got[0]["sheets"]) == 2 and "Not used" not in got[0]["why"]


def test_a_reason_with_brackets_in_it_is_cut_whole():
    assert L._say_why("A-101: two plans of one floor [candidates ['A-101', 'A-102']]") == "A-101: two plans of one floor"


# ── a step that failed on one sheet ──────────────────────────────────────

@pytest.mark.parametrize("sheet,step,hit", [
    ("M-102", "symbols", {"Equipment"}), ("P-102", "symbols", {"Plumbing", "Plumbing stacks", "Roof drains"}),
    ("A-102", "plan", {"Doors & windows", "Walls", "Equipment", "Plumbing", "Plumbing stacks", "Roof drains"}),
    (None, "plan", {"Doors & windows", "Walls", "Equipment", "Plumbing", "Plumbing stacks", "Roof drains"}),
    ("S-102", "framing", {"Structure"})])
def test_a_failed_step_shortens_only_what_its_sheet_holds(sheet, step, hit):
    trades = ["Doors & windows", "Walls", "Equipment", "Plumbing", "Plumbing stacks", "Roof drains", "Structure"]
    items = H.sheets_not_read({"filed": {"sheet_failures": [{"sheet": sheet, "step": step, "file_name": "F.pdf", "page_number": 1, "why": "x"}]}})
    rows, _left = PL._with_unread([row(t) for t in trades], H.unread_list(items))
    assert {t for t, r in zip(trades, rows) if r.minimum} == hit


def test_a_sheet_of_two_floors_that_cannot_be_told_apart_makes_its_totals_at_least():
    from lib import plan_glyph_pass as G

    class Blank:
        width, height, rotation, path, page_number = 100.0, 100.0, 0, "x.pdf", 1
        directed_words, directed_word_boxes, drawings = [], [], []

        def close(self):
            pass
    sheet = page(1, "A-101", "CELLAR & 1ST FLOOR PLAN")
    summary = G.run_pass([sheet, page(2, "A-102", "2ND FLOOR PLAN")], lambda _p: Blank(), [], track="filed")["summary"]
    failed = [f for f in summary["sheet_failures"] if f["step"] == "floors"]
    assert [f["sheet"] for f in failed] == ["A-101"], summary
    rows, left = PL._with_unread([row("Walls"), row("Structure")], H.unread_list(H.sheets_not_read({"filed": {"sheet_failures": failed}})))
    assert rows[0].minimum and not rows[1].minimum and "could not be told apart" in left[0].what


def test_a_pipe_drawing_of_two_kinds_of_floor_is_never_counted_twice():
    from collections import Counter

    from lib import plan_plumbing_fixtures as F
    word = lambda t, x, y, h=6.0: (t, x, y, x + 5.0 * len(t), y + h, "ltr")  # noqa: E731

    class Sheet:
        width, height = 1000.0, 800.0

        def __init__(self, title):
            x, ws = 100.0, []
            for w in title.split():
                ws.append(word(w, x, 500.0, 14.0))
                x += 5.0 * len(w) + 6
            self.directed_word_boxes = ws + [word("WC", 150.0, 200.0), word("LAV", 200.0, 200.0), word("DRAWN", 900.0, 700.0)] + [
                word("NOTE", 100.0 + 40 * k, 50.0) for k in range(9)]
    one = F.read_plan(Sheet("1ST FLOOR PLUMBING PLAN"))
    assert [d["levels"] for d in one["drawings"]] == [["1"]] and not one["orphans"]
    two = F.read_plan(Sheet("CELLAR & 1ST FLOOR PLUMBING PLAN"))
    assert two["drawings"] == [] and two["orphans"] == Counter({"WC": 1, "LAV": 1})


def test_a_sheet_unit_is_not_a_fixture_type():
    rows = [row("Plumbing")]
    left = [PL.NotChecked("filed", PL.TRADE_NAME["Plumbing"], "KS (kitchen sink): not found", 1),
            PL.NotChecked("filed", PL.TRADE_NAME["Plumbing"], "No plumbing plan is used for floor 2", 1, noun=("sheet", "sheets"))]
    text = PL.tallies(PL.Plain(rows, left, None))[0]["text"]
    assert "1 of 2 types" in text and "the plumbing fixtures" not in text and "Left out: 1 sheet" in text


# ── walls read before a typical plan was counted once per floor ──────────

def _walls(level, qty=10.0):
    from lib import plan_takeoff_export as X
    from lib import plan_takeoff_trades as TT
    f = {k: "" for k in TT.TLine._fields}
    f.update(trade="Walls", item="P1", basis="Gross LF (framing)", level=level, sheet="A-105", qty=qty, unit="LF", status="Verified", track="per the filed set")
    return PL.plain(X.Takeoff([], [], TT.Result([TT.TLine(**f)], [], [], []), None, ()), None).rows[0]


def test_old_wall_rows_on_a_typical_plan_are_at_least():
    got = _walls("5TH, 6TH, 7TH FLOOR PLAN")
    assert got.qty == 10 and got.minimum and not got.checked
    assert "sheet A-105 is for floors 5, 6, 7 and its walls are counted once: read the drawings again" in got.minimum_why
    assert _walls("5TH FLOOR PLAN").checked


# ── the 3D model ─────────────────────────────────────────────────────────

TYPICAL = [("5TH, 6TH, 7TH FLOOR PLAN", ["5", "6", "7"]), ("3RD-5TH FLOOR PLAN", ["3", "4", "5"]), ("2ND THRU 6TH FLOOR PLAN", ["2", "3", "4", "5", "6"])]


@pytest.mark.parametrize("title,floors", TYPICAL)
@pytest.mark.parametrize("kind", ["wall", "door", "stack", "stair"])
def test_a_typical_plan_stands_on_every_floor_in_the_model(title, floors, kind):
    from lib import plan_model3d as M
    assert R.title_levels(title) == floors
    r = {"wall": {"record_type": "wall", "sheet_title": title, "payload": {"floor": None, "typical_levels": floors}},
         "door": {"record_type": M.RECORD_DOORS, "level": None, "sheet_title": title, "typical_levels": floors},
         "stack": {"record_type": "stack", "level": None, "a_sheet": {"sheet_title": title}, "typical_floors": floors},
         "stair": {"record_type": "stair", "sheet_title": title, "payload": {"floor": f"FLOOR_{floors[0]}", "typical_levels": floors}}}[kind]
    every = [f"FLOOR_{f}" for f in floors]
    assert M._level_of(r) == every[0] and M._levels_of(r) == every
    if kind == "stair":
        return
    lv = {"levels": {f"FLOOR_{n}": {"bottom": 10.0 * n} for n in range(1, 9)}}
    els = [{"kind": kind, "row": r, "level": every[0], "z0": 0.0, "z1": 9.0, "rid": "r", "sheet": "A-105"}]
    M._spread_typical(els, lv)
    assert [e["level"] for e in els] == every and [e["z0"] for e in els] == [10.0 * k for k in range(len(floors))]
    assert M.typical_sentences(els) == [f"Floors {', '.join(floors[:-1])} and {floors[-1]} share one drawing, A-105. It is shown on each of them."]


def test_a_stair_row_stands_on_its_own_floor_first():
    from lib import plan_model3d as M
    assert M._level_of({"record_type": "stair", "sheet_title": "FLOOR PLAN", "payload": {"floor": "FLOOR_4"}}) == "FLOOR_4"


# ── two trades in one number ─────────────────────────────────────────────

def test_a_number_of_two_trades_is_read():
    assert R._NUM.match("SP/SD-002.00") and K.disciplines_of({"sheet_number": "SP/SD-002.00", "sheet_title": "FIRST FLOOR PLAN", "discipline": "AR"}) == ("SP",)
    assert TB._NUMBER.fullmatch("SP/SD-002.00") and T._SHEET_NUMBER_RE.fullmatch("SP/SD-002.00")
    for bubble in ("A/S-101", "3/A-101", "A/SD-101"):
        assert not R._NUM.match(bubble) and not TB._NUMBER.fullmatch(bubble) and not T._SHEET_NUMBER_RE.fullmatch(bubble)


def test_a_number_that_names_a_trade_wins_over_the_bare_words_floor_plan():
    assert T.discipline_for_page("SP/SD-002", "FIRST FLOOR PLAN", set_prefixes=["SP"]) == "SP"
    assert T.discipline_for_page("P-201", "FIRST FLOOR PLAN", set_prefixes=["P"]) == "PL"
    assert T.discipline_for_page("A.4.1", "PLUMBING FLOOR PLAN", set_prefixes=["A"]) == "PL"


def test_sprinkler_sheets_with_no_trade_in_their_title_do_not_block_the_architects_plans():
    a = building("A")
    sp = [dict(page(30 + n, f"SP/SD-00{n}", f"{nth(n)} FLOOR PLAN", "SPRINKLER.pdf"),
               discipline=T.discipline_for_page(f"SP/SD-00{n}", f"{nth(n)} FLOOR PLAN", set_prefixes=["SP"])) for n in (1, 2, 3)]
    e = groups(list(a.values()) + sp)
    assert all(e[p["page_id"]]["group"] == "used" for p in a.values())


# ── a general sheet's number, the revision dates, a page no worker read ──

@pytest.mark.parametrize("num", ["G-104", "T-104"])
def test_a_floor_plan_under_a_general_number_is_not_called_a_general_sheet(num):
    b = building("A")
    b[("A", 2)] = dict(b[("A", 2)], sheet_number=num, discipline="GN")
    e = groups(list(b.values()))[b[("A", 2)]["page_id"]]
    assert e["group"] == "named" and short(H.title_items(list(b.values()))) == {"A"}


def test_a_revision_date_is_read_by_one_reader():
    import ast
    import inspect

    from lib import plan_sleeves as S
    names = [n.name for n in ast.walk(ast.parse(inspect.getsource(S))) if isinstance(n, ast.FunctionDef)]
    assert names.count("_revision_dates") == 1


def test_a_page_a_worker_could_not_read_is_read_again_and_logged(monkeypatch, caplog):
    class Done:
        def result(self, timeout=None):
            return None, None, 0.1

    class Pool:
        _processes = {}

        def submit(self, *_a):
            return Done()

        def shutdown(self, **_k):
            pass

    class Page:
        path, page_number = "x.pdf", 1
    monkeypatch.setattr(H, "_worker_count", lambda n: 2)
    monkeypatch.setattr(H, "_make_pool", lambda n: Pool())
    assert H._bubble_refs_parallel([{}] * 5, lambda _p: Page()) == [H.UNREAD] * 5
    with caplog.at_level(logging.WARNING, logger=H.logger.name):
        assert H._page_bubble_refs("no such file.pdf", 1)[0] is None
    assert caplog.records
