"""Every current page ends in exactly one of three groups - used, set aside with a true reason, or named - whatever is
wrong with its title; and the title rules behind them."""
import asyncio
import json
import os
import random

import pytest

from lib import plan_derive as D
from lib import plan_set_health as H
from lib import plan_sheet_kind as K
from lib import plan_sheet_roles as R
from lib import plan_structural as S
from lib import plan_title_block as TB
from lib import plan_title_floors as TF
from lib.plan_takeoff_plain import floor_keys

HERE = os.path.dirname(__file__)


def page(n, num, title, status="single", state="read", sources=None):
    return {"page_id": f"p{n}", "file_id": "f", "file_name": "AR.pdf", "page_number": n, "sheet_number": num,
            "sheet_title": title, "index_state": state, "discipline": "AR",
            "title_read": {"status": status, "sources": sources if sources is not None
                           else ({"title_block": title} if title else {})}}


FIRST = page(1, "A-101", "1ST FLOOR PLAN")


def entry(*pages):
    from lib import plan_sheet_ledger as L
    return {e["key"]: e for e in L.ledger(list(pages))}


def item(second):
    got = [i for i in H.title_items([FIRST, second]) if not i["subject"].startswith("gap")]
    assert len(got) == 1, got
    return got[0]


# ── the three losses, each named with what stands in the way ──────────────

def test_a_title_the_block_and_the_drawing_list_disagree_on_is_named():
    got = item(page(3, "A-103", None, "conflict",
                    sources={"title_block": "3RD FLOOR PLAN", "drawing_list": "4TH FLOOR PLAN"}))
    assert got["detail"] == ("A-103: the title block says 3RD FLOOR PLAN, the drawing list says 4TH FLOOR PLAN. "
                             "Not used.")
    assert got["floors"] == ["3", "4"]


def test_a_cut_title_is_named():
    got = item(page(2, "A-102", f"2ND FLOOR PLAN {TB.TITLE_CUT}", TB.PARTIAL))
    assert "part of its title could not be read" in got["detail"] and got["floors"] == []   # what is cut is not known


def test_a_failed_page_with_no_title_is_named():
    got = item(page(3, None, None, "missing", "failed"))
    assert got["detail"] == "AR.pdf p3: the page could not be read. Not used."


def test_a_leftover_sheet_makes_totals_at_least():
    from lib import plan_takeoff_plain as PL
    items = H.title_items([FIRST, page(3, "A-103", None, "conflict",
                                       sources={"title_block": "3RD FLOOR PLAN", "drawing_list": "4TH FLOOR PLAN"})])
    row = PL.Item(**{f: None for f in PL.Item._fields})._replace(
        set_key="filed", trade=PL.TRADE_NAME["Walls"], qty=5, floors=(("1", 5),), checked=True, minimum=False,
        caveat="", minimum_why="")
    rows, left = PL._with_unread([row], H.unread_list(items))
    assert rows[0].minimum and not rows[0].checked
    assert rows[0].minimum_why == "At least this many - Its title is read two ways (sheet A-103)"
    assert "the drawing list says 4TH FLOOR PLAN" in str(left[0])


@pytest.mark.parametrize("num,disc", [("P-104", "PL"), ("S-104", "ST")])
def test_a_plan_read_from_its_caption_alone_still_says_so(num, disc):
    p = page(2, num, "ROOF PLAN", sources={"caption": ["ROOF PLAN"]})
    p["discipline"] = disc
    items = H.title_items([page(1, "A-104", "ROOF PLAN"), p])
    assert any("Floor name read from the drawing's caption" in i["detail"] for i in items if i["sheet"] == num), items


@pytest.mark.parametrize("num,title", [("A-600", "DOOR SCHEDULE"), ("A-500", "WALL SECTIONS"), ("A-700", "DETAILS"),
                                       ("A-001", "GENERAL NOTES"), ("A-105", "2ND FLOOR DEMOLITION PLAN"),
                                       ("A-201", "REFLECTED CEILING PLAN"), ("E-101", "1ST FLOOR LIGHTING PLAN")])
def test_a_sheet_that_is_no_floor_plan_is_set_aside_not_named(num, title):
    e = entry(FIRST, page(2, num, title))["p2"]
    assert e["group"] == "aside" and e["what"] and H.title_items([FIRST, page(2, num, title)]) == []


def test_a_document_that_can_hold_no_floor_is_named_and_shortens_nothing():
    got = H.title_items([FIRST, page(2, None, "ACCESS AGREEMENT")])
    assert len(got) == 1 and "ACCESS AGREEMENT" in got[0]["detail"]
    assert H.unread_list(got)[0]["quantity"] is False


@pytest.mark.parametrize("p", [page(2, "A-102", "ZEBRA PLAN"), page(2, "A-102", None, "missing")])
def test_a_sheet_that_could_be_a_floor_plan_shortens_the_total(p):
    second_floor = page(3, "P-102", "2ND FLOOR PLUMBING PLAN")
    assert H.unread_list(H.title_items([FIRST, second_floor, p]))[0]["quantity"] is True
    assert H.unread_list(H.title_items([FIRST, p]))[0]["quantity"] is False      # floor 1 has its plan: an extra sheet


# ── the invariant ─────────────────────────────────────────────────────────

_TITLES = ["1ST FLOOR PLAN", "2ND FLOOR PLAN", "ROOF PLAN", "CELLAR PLAN", "DOOR SCHEDULE", "WALL TYPES",
           "2ND FLOOR FRAMING PLAN", "1ST FLOOR PLUMBING PLAN", "2ND FLOOR HVAC PLAN", "PARTIAL PLAN",
           "ZEBRA QUARTZ", "2ND FLOOR ZEBRA PLAN", "HUNDRED FIRST FLOOR PLAN", "NOTES", "SECTIONS"]
_NUMBERS = ["A-101", "A-102", "A-600", "M-101", "M-102", "S-101", "P-101", "E-101", "G-001", "X9", "", None]


def _random_set(rng):
    pages = []
    for n in range(1, rng.randint(2, 12) + 1):
        p = page(n, rng.choice(_NUMBERS), rng.choice(_TITLES))
        damage = rng.choice([None, None, "conflict", "cut", "failed", "missing", "unread row"])
        if damage == "conflict":
            p.update(sheet_title=None, title_read={"status": "conflict", "sources": {
                "title_block": rng.choice(_TITLES), "drawing_list": rng.choice(_TITLES)}})
        elif damage == "cut":
            p["sheet_title"] = f"{p['sheet_title']} {TB.TITLE_CUT}"
        elif damage in ("failed", "missing"):
            p.update(sheet_title=None, title_read={"status": "missing", "sources": {}},
                     index_state="failed" if damage == "failed" else "read")
        elif damage == "unread row":
            p.pop("title_read")
            p["sheet_title"] = None
        p["damage"] = damage
        pages.append(p)
    return pages


def test_property_every_page_is_in_exactly_one_group():
    from lib import plan_sheet_ledger as L
    rng = random.Random(7)
    for _ in range(600):
        pages = _random_set(rng)
        got = L.ledger(pages)
        assert sorted(e["key"] for e in got) == sorted(p["page_id"] for p in pages)
        groups = {g: sum(e["group"] == g for e in got) for g in ("used", "aside", "named")}
        assert sum(groups.values()) == len(pages), groups
        named = {f"{e['page']['file_name']} p{e['page']['page_number']}" for e in got if e["group"] == "named"}
        items = {i["subject"].split(" ", 1)[1] for i in H.title_items(pages)}
        assert named <= items, (named - items, pages)
        for e in got:
            if e["group"] == "used" and e["page"]["damage"] in ("cut", "conflict", "failed", "missing"):
                # only the number pairing reads a damaged sheet, and it says which plan it took it for; and the fixture step
                # reads a plumbing plan whose titles differ in words and name the same floors
                if e.get("only") == "stacks":
                    from lib.plan_plumbing_fixtures import agreed_title
                    assert e["page"]["damage"] == "conflict" and agreed_title(e["page"]) and "fixtures counted" in e["what"], e
                    continue
                assert e["what"] in ("the floor plan", "the mechanical plan"), (e["what"], e["page"])
            if e["group"] == "aside" and e["page"]["damage"]:
                # a title read two ways is no question when each of the two, alone, sets the sheet aside and holds no floor
                both = e["page"]["title_read"]["sources"].values() if e["page"]["damage"] == "conflict" else ()
                assert e["page"]["sheet_title"] or (both and all(
                    entry(dict(e["page"], sheet_title=t, title_read={"status": "single", "sources": {"title_block": t}}))[e["key"]]["group"]
                    == "aside" for t in both)), e


# ── plan endings, construction plans, see-references ──────────────────────

def _floor_two(*titles):
    """Which of the A sheets are read as a floor plan, beside a 1st floor plan and two mechanical plans."""
    pages = [page(1, "A-101", "1ST FLOOR PLAN"), page(8, "M-101", "1ST FLOOR HVAC PLAN"),
             page(9, "M-102", "2ND FLOOR HVAC PLAN")]
    pages += [page(2 + i, f"A-{102 + 10 * i}", t) for i, t in enumerate(titles)]
    got = D.pair_plan_sheets(pages)
    used = {a["page_id"] for a, _m in got["pairs"]} | {a["page_id"] for k in ("arch_only", "multi_level")
                                                       for a in got.get(k) or []}
    return [f"p{2 + i}" in used for i in range(len(titles))]


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN & NOTES", "2ND FLOOR PLAN AND DETAILS", "2ND FLOOR PLAN AND SCHEDULE",
                                   "2ND FLOOR CONSTRUCTION PLAN", "2ND FLOOR PLAN (SEE 3RD FLOOR FOR TYP.)",
                                   "2ND FLOOR PARTITION PLAN", "2ND FL. PLAN"])
def test_the_only_plan_of_a_floor_is_read(title):
    assert _floor_two(title) == [True]


@pytest.mark.parametrize("title", ["NOTES", "DETAILS"])
def test_a_sheet_titled_only_notes_or_details_stays_what_it_is(title):
    assert not R.classify_sheet(page(2, "A-102", title))["plan"]


@pytest.mark.parametrize("kind", ["DEMOLITION", "REFLECTED CEILING", "FURNITURE", "FINISH", "POWER"])
def test_these_are_never_the_floor_plan(kind):
    assert _floor_two(f"2ND FLOOR {kind} PLAN") == [False]


def test_a_construction_plan_beside_the_floor_plan_is_not_chosen_silently():
    assert _floor_two("2ND FLOOR PLAN", "2ND FLOOR CONSTRUCTION PLAN") == [False, False]
    named = {e["name"]: e for e in entry(FIRST, page(2, "A-102", "2ND FLOOR PLAN"),
                                         page(3, "A-103", "2ND FLOOR CONSTRUCTION PLAN")).values()
             if e["group"] == "named"}
    assert set(named) == {"A-102", "A-103"}
    assert "A-103" in named["A-102"]["what"] and "A-102" in named["A-103"]["what"]


def test_a_sheet_worded_another_way_gives_way_to_the_plain_floor_plan():
    assert _floor_two("2ND FLOOR PLAN", "2ND FLOOR PARTITION PLAN") == [True, False]
    assert _floor_two("2ND FLOOR WALL PLAN", "2ND FLOOR PARTITION PLAN") == [False, False]


def test_a_see_reference_names_no_floor():
    t = "2ND FLOOR PLAN (SEE 3RD FLOOR FOR TYP.)"
    assert R.title_levels(t) == ["2"] and floor_keys(t) == ["2"] and TF.parse(t)["tokens"] == ["FLOOR_2"]


# ── written ordinals, 1 to 99 ─────────────────────────────────────────────

_U = "FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH".split()
_TEEN = ("TENTH ELEVENTH TWELFTH THIRTEENTH FOURTEENTH FIFTEENTH SIXTEENTH SEVENTEENTH EIGHTEENTH "
         "NINETEENTH").split()
_TENS = "TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split()


def _written(n):
    if n < 10:
        return [_U[n - 1]]
    if n < 20:
        return [_TEEN[n - 10]]
    tens, unit = _TENS[n // 10 - 2], n % 10
    if not unit:
        return [tens[:-1] + "IETH"]
    return [f"{tens}-{_U[unit - 1]}", f"{tens} {_U[unit - 1]}", f"{tens}{_U[unit - 1]}"]


@pytest.mark.parametrize("n", range(1, 100))
def test_property_a_written_ordinal_is_its_number(n):
    for w in _written(n):
        for lead in ("", "PROPOSED "):
            t = f"{lead}{w} FLOOR PLAN"
            assert R.title_levels(t) == [str(n)], (t, R.title_levels(t))
            assert floor_keys(t) == [str(n)], (t, floor_keys(t))
            assert TF.parse(t)["tokens"] == [f"FLOOR_{n}"], (t, TF.parse(t))
        assert D.title_ordinal(f"{w} FLOOR PLAN") == n
        assert S.title_level(f"{w} FLOOR FRAMING PLAN") == f"FLOOR_{n}"
        assert K.floors_of(f"{w} FLOOR PLUMBING PLAN") == (f"FLOOR_{n}",)


@pytest.mark.parametrize("title", ["HUNDRED FIRST FLOOR PLAN", "TWNETY-FIRST FLOOR PLAN", "TWNETY FIRST FLOOR PLAN",
                                   "TWELVE SECOND FLOOR PLAN", "SEMI-FIRST FLOOR PLAN"])
def test_a_word_not_understood_before_an_ordinal_makes_the_floor_unknown(title):
    assert R.title_levels(title) == [] and floor_keys(title) == ["Other"] and D.title_ordinal(title) is None
    assert TF.parse(title)["tokens"] == []


def test_a_dash_between_spaces_separates():
    assert R.title_levels("ZEBRA WORK - FIRST FLOOR PLAN") == ["1"]


# ── a failed re-read never writes over a row's number and title ────────────

def test_a_failed_reread_keeps_an_older_rows_number_and_title(monkeypatch):
    import server
    from tests.async_fake_mongo import AsyncFakeDB
    db = AsyncFakeDB()
    monkeypatch.setattr(server, "db", db)

    async def boom(_n):
        raise RuntimeError("x")

    async def run():
        await db.document_page_index.insert_one({"file_id": "f", "page_number": 1, "sheet_number": "A-101",
                                                 "sheet_title": "1ST FLOOR PLAN"})
        await server._index_page_or_mark(boom, 1, None, {"file_id": "f", "page_number": 1, "file_name": "AR.pdf"})
        return await db.document_page_index.find_one({"file_id": "f", "page_number": 1})

    row = asyncio.run(run())
    assert (row["sheet_number"], row["sheet_title"], row["index_state"]) == ("A-101", "1ST FLOOR PLAN", "failed")


# ── a pair main reads is refused only where main's reading was wrong ───────

#: every title main's pairing read as a floor plan and this one does not, with why main was wrong
NEWLY_REFUSED = {
    "DEMOLITION PLAN": "it shows what is taken down",
    "REFLECTED CEILING PLAN": "a ceiling plan",
    "FURNITURE PLAN": "a furniture plan",
    "FINISH PLAN": "a finish plan",
    "POWER PLAN": "a power plan",
    "KEY PLAN": "a key to other drawings",
    "EGRESS PLAN": "a code plan of the ways out",
    "LIFE SAFETY PLAN": "a code plan",
    "FIRE SEPARATION PLAN": "a code plan of the rated walls",
    "PARTIAL ": "part of a floor",
    "ENLARGED ": "part of a floor",
    " - EAST": "part of a floor",
    " - UNIT B": "one apartment",
}


def test_every_pair_main_reads_and_this_does_not_is_listed_with_its_reason():
    with open(os.path.join(HERE, "fixtures", "pairs_main_reads.json"), encoding="utf-8") as fh:
        main = json.load(fh)
    series = {"numbered": ("A-101.00", "A-102.00", "M-101.00", "M-102.00"), "other": ("A201", "A202", "M201", "M202")}
    unlisted, used = [], set()
    for name, (a1, a2, m1, m2) in series.items():
        for title in main[name]:
            got = D.pair_plan_sheets([page(1, a1, "1ST FLOOR PLAN"), page(2, a2, title),
                                      page(3, m1, "1ST FLOOR HVAC PLAN"), page(4, m2, "2ND FLOOR HVAC PLAN")])
            read = {a["page_id"] for a, _m in got["pairs"]} | {a["page_id"] for k in ("arch_only", "multi_level")
                                                               for a in got.get(k) or []}
            if "p2" not in read:
                why = [k for k in NEWLY_REFUSED if k in title]
                used.update(why)
                if not why:
                    unlisted.append((name, title))
    assert not unlisted, unlisted
    assert used == set(NEWLY_REFUSED), set(NEWLY_REFUSED) - used


# ── "at least" means something of this kind may really be missing ─────────

_ORDINAL = {"cellar": "CELLAR", "roof": "ROOF", "1": "1ST FLOOR", "2": "2ND FLOOR", "3": "3RD FLOOR"}
_KIND = {"A": ("A", "PLAN", "AR"), "M": ("M", "MECHANICAL PLAN", "ME"), "P": ("P", "PLUMBING PLAN", "PL"),
         "S": ("S", "FRAMING PLAN", "ST")}
_TRADES_OF = {"A": ("Doors & windows", "Walls"), "M": ("Equipment",),
              "P": ("Plumbing", "Plumbing stacks", "Roof drains"), "S": ("Structure",)}


def _floor_name(f):
    return _ORDINAL.get(f) or f"{f}TH FLOOR"


def _complete_set(rng):
    floors = (["cellar"] if rng.random() < .5 else []) + [str(n) for n in range(1, rng.randint(2, 7) + 1)] + ["roof"]
    pages, n = [], 0
    for t, (letter, words, disc) in _KIND.items():
        for k, f in enumerate(floors):
            n += 1
            p = page(n, f"{letter}-1{k:02d}", f"{_floor_name(f)} {words}")
            p["discipline"] = disc
            pages.append(p)
    return floors, pages


def _rows(floors, items):
    from lib import plan_takeoff_plain as PL
    rows = []
    for trades in _TRADES_OF.values():
        for trade in trades:
            rows.append(PL.Item(**{f: None for f in PL.Item._fields})._replace(
                set_key="filed", trade=PL.TRADE_NAME[trade], what=trade, qty=5, checked=True, minimum=False,
                floors=tuple((PL.floor_keys(_floor_name(f))[0], 1) for f in floors), caveat="", minimum_why=""))
    got, left = PL._with_unread(rows, H.unread_list(items))
    return rows, got, left


def test_property_a_removed_plan_makes_its_trade_at_least_and_names_the_floor():
    from lib import plan_takeoff_plain as PL
    rng = random.Random(11)
    for _ in range(300):
        floors, pages = _complete_set(rng)
        assert H.title_items(pages) == [], [p["sheet_title"] for p in pages]
        gone = rng.choice(pages)
        t = gone["sheet_number"][0]
        floor = floors[int(gone["sheet_number"][-2:])]
        items = H.title_items([p for p in pages if p is not gone])
        # a framing plan stands on the architect's plan of its floor: without that plan it is named, and Structure is short too
        both = ["S", "A"] if t == "A" else [t]
        assert [(i["trades"], i["floors"]) for i in items] == [([x], [floor]) for x in both], (gone["sheet_title"], items)
        _before, after, _left = _rows(floors, items)
        short = {r.what for r in after if r.minimum}
        assert short == {x for y in both for x in _TRADES_OF[y]}, (gone["sheet_title"], short)
        said = "cellar" if floor == "cellar" else "roof" if floor == "roof" else f"floor {floor}"
        assert all(said in r.minimum_why for r in after if r.minimum and r.what in _TRADES_OF[t])


def _extra(rng, n, floors):
    f = rng.choice(floors)
    kind = rng.randrange(11)
    if kind == 0:
        return page(n, f"A.1.{n}", "FLOOR PLAN")
    if kind == 1:
        return page(n, f"A.4.{n}", "PLUMBING PLAN")
    if kind == 2:
        return page(n, f"A-9{n:02d}", None, "missing")
    if kind == 3:
        return page(n, f"A-9{n:02d}", None, "conflict",
                    sources={"title_block": f"{_floor_name(f)} PLAN", "drawing_list": f"{_floor_name(f)} PLAN"})
    if kind == 4:
        return page(n, None, "TYPICAL PLAN")
    if kind == 5:
        return page(n, f"A-9{n:02d}", f"{_floor_name(f)} REFLECTED CEILING PLAN")
    if kind == 6:
        return page(n, f"A-9{n:02d}", f"{_floor_name(f)} PLAN {TB.TITLE_CUT}", TB.PARTIAL)
    if kind == 7:
        return dict(page(n, None, None, "missing"), sheet_type="notes", is_document=True,
                    notes="The owner grants the contractor a license to enter the premises for the term stated. " * 3)
    if kind == 8:
        return page(n, f"E-1{n:02d}", f"{_floor_name(f)} ELECTRICAL PLAN")
    if kind == 9:
        return page(n, f"A-9{n:02d}", "DOOR SCHEDULE")
    return page(n, None, None, "missing", "failed")


def test_property_extra_sheets_change_no_total():
    rng = random.Random(12)
    for _ in range(300):
        floors, pages = _complete_set(rng)
        extra = [_extra(rng, 40 + k, floors) for k in range(rng.randint(1, 8))]
        items = H.title_items(pages + extra)
        before, after, _left = _rows(floors, items)
        changed = [(a.what, a.minimum_why) for a, b in zip(after, before) if a != b]
        assert not changed, ([p["sheet_title"] for p in extra], changed[:2])


def test_a_named_sheet_touches_only_its_own_kind():
    floors, pages = _complete_set(random.Random(1))
    one = [p for p in pages if not (p["sheet_number"][0] == "A" and p["sheet_number"].endswith("01"))]
    items = H.title_items(one + [page(90, "A.4.1", "PLUMBING PLAN")])
    assert {tuple(i["trades"]) for i in items} == {(), ("A",), ("S",)}        # the framing plan of the floor left out has no plan to stand on
    assert [i["own"] for i in items if i["sheet"] == "A.4.1"] == [["P"]]


def test_a_second_set_is_asked_about_once():
    floors, pages = _complete_set(random.Random(2))
    extra = [page(90 + k, f"A.1.{k}", "FLOOR PLAN") for k in range(1, 8)]
    lines = H.grouped(H.unread_list(H.title_items(pages + extra)))
    last = [p["sheet_number"] for p in pages if p["sheet_number"][0] == "A"]
    assert [u["why"] for u in lines] == [
        f"A second set of floor plans (A.1.1 to A.1.7) is in the files. The numbers come from {last[0]} to "
        f"{last[-1]}. Is that the right set?"]
    assert not lines[0]["quantity"]


def test_papers_are_one_line():
    floors, pages = _complete_set(random.Random(3))
    letters = [dict(page(90 + k, None, None, "missing"), sheet_type="notes", file_name=f"letter{k}.pdf",
                    notes="We are writing to confirm that the cross connection control report was filed. " * 2)
               for k in range(3)]
    lines = H.grouped(H.unread_list(H.title_items(pages + letters)))
    assert [u["why"] for u in lines] == ["Papers, not drawings (3 pages)"]


@pytest.mark.parametrize("change", [{"sheet_type": "plan"}, {"sheet_number": "A-900"},
                                    {"notes": "SCALE: 1/4\" = 1'-0\" " * 8}, {"notes": "3"}])
def test_an_untitled_page_that_may_be_a_drawing_stays_named_and_touching(change):
    floors, pages = _complete_set(random.Random(3))
    one = [p for p in pages if not (p["sheet_number"][0] == "A" and p["sheet_number"].endswith("01"))]
    p = dict(page(90, None, None, "missing"), sheet_type="notes",
             notes="We are writing to confirm that the cross connection control report was filed. " * 2)
    p.update(change)
    got = [i for i in H.title_items(one + [p]) if i["subject"].startswith("title")]
    assert got and got[0]["trades"] == ["A"], got


@pytest.mark.parametrize("title", [
    "TWENTY-FIRST STREET ELEVATION", "21ST STREET", "PLAN AT 71ST AVENUE", "SEVENTY-FIRST STREET PLAN",
    "PLAN AT 21 ST STREET", "THIRD AVE. ELEVATION", "FLOOR PLAN - 3RD PLACE", "FLOOR PLAN SEE ROOF FOR DRAINS"])
def test_a_street_or_a_floor_after_see_is_no_floor(title):
    assert R.title_levels(title) == [] and floor_keys(title) == ["Other"] and not K.floors_of(title)


@pytest.mark.parametrize("title,floor", [
    ("SEVENTY-FIRST FLOOR PLAN", "71"), ("1ST FLOOR PLAN 21ST STREET", "1"),
    ("FIRST FLOOR PLAN AT TWENTY-FIRST ST.", "1"), ("2ND FLOOR PLAN SEE NOTES", "2"),
    # the live version reads both, and rightly: a street and a pointer to another floor are settled by the grammar
    ("1ST FLOOR PLAN - 21ST STREET", "1"), ("3RD FLOOR FRAMING PLAN - SEE 5TH FLOOR FOR TRANSFER GIRDERS", "3")])
def test_a_floor_beside_a_street_is_still_the_floor(title, floor):
    assert R.title_levels(title) == [floor] and floor_keys(title) == [floor]


def _with_bulkhead(**roof):
    """A set whose architect's and engineer's roof plans are `roof`, and whose plumbing draws a bulkhead plan."""
    pages = [page(1, "A-101", "1ST FLOOR PLAN"), dict(page(2, "A-102", "ROOF PLAN"), **roof),
             page(3, "S-101", "1ST FLOOR FRAMING PLAN"), dict(page(4, "S-102", "ROOF FRAMING PLAN"), **roof),
             page(6, "P-101", "1ST FLOOR PLUMBING PLAN"), page(7, "P-102", "ROOF PLUMBING PLAN"),
             page(8, "P-103", "BULKHEAD PLUMBING PLAN")]
    for p in pages:
        p["discipline"] = {"A": "AR", "S": "ST", "P": "PL"}[p["sheet_number"][0]]
    return pages


@pytest.mark.parametrize("roof", [
    {"raw_text": "1 ROOF PLAN\nSCALE 1/4\n2 BULKHEAD PLAN"},
    {"raw_text": "ELEVATOR MACHINE ROOM"}, {"spaces": [{"name": "STAIR BULKHEAD"}]},
    {"sheet_title": "ROOF AND BULKEAD PLAN"},
    {"title_read": {"status": "single", "sources": {"title_block": "ROOF PLAN", "caption": ["BULKHEAD PLAN"]}}}])
def test_a_roof_sheet_that_shows_the_bulkhead_covers_it(roof):
    assert H.title_items(_with_bulkhead(**roof)) == []


@pytest.mark.parametrize("roof", [{}, {"raw_text": "SEE SHEET A-103 FOR BULKHEAD PLAN"},
                                  {"summary": "a roof plan with a bulkhead"}])
def test_a_roof_sheet_that_shows_no_bulkhead_leaves_the_line(roof):
    got = H.title_items(_with_bulkhead(**roof))
    assert [(i["detail"].split(":")[0], i["trades"]) for i in got] == [
        ("No architectural plan is used for the bulkhead", ["A"]),
        ("No structural plan is used for the bulkhead", ["S"])]


@pytest.mark.parametrize("letter,title,disc", [("P", "PLUMBING PLAN", "PL"), ("M", "MECHANICAL PLAN", "ME")])
def test_a_bulkhead_no_pipe_or_duct_plan_draws_is_a_line_and_no_total(letter, title, disc):
    pages = [page(1, "A-101", "1ST FLOOR PLAN"), page(2, "A-102", "ROOF PLAN"), page(3, "A-103", "BULKHEAD PLAN"),
             dict(page(4, f"{letter}-101", f"1ST FLOOR {title}"), discipline=disc),
             dict(page(5, f"{letter}-102", f"ROOF {title}"), discipline=disc)]
    got = H.title_items(pages)
    assert [(i["trades"], i["floors"], i["can_hold"]) for i in got] == [([], ["bulkhead"], False)]
    assert H.unread_list(got)[0]["quantity"] is False


@pytest.mark.parametrize("title", ["PLUMBING - UNDERGROUND PLAN", "UNDER SLAB PLUMBING PLAN"])
def test_a_plan_under_the_slab_is_used_as_below_slab_work_and_proves_no_cellar(title):
    pages = [page(1, "A-101", "1ST FLOOR PLAN"), dict(page(2, "P-101", "1ST FLOOR PLUMBING PLAN"), discipline="PL"),
             dict(page(3, "P-300", title), discipline="PL")]
    got = entry(*pages)["p3"]
    assert (got["group"], got["what"]) == ("used", "the below-slab plumbing plan")
    assert H.title_items(pages) == []
