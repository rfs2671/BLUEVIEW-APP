"""NO PLAN OF THIS FLOOR WAS FOUND is said only where no sheet of that trade may be it. A sheet that is there and was not used is named, with the reason that is
true of it. Made-up sheets, no customer drawing."""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_duct_and_riser_holes as T  # noqa: E402
import test_sleeve_shop_drawing_places as F  # noqa: E402
from lib import plan_model3d_plain as PL  # noqa: E402
from lib import plan_model3d_systems as SY  # noqa: E402
from lib import plan_sleeve_ducts as DU  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_titles as N  # noqa: E402

TRADE = {"mechanical": ("M-9", "Ducts"), "sprinkler": ("SP-9", "Sprinkler and standpipe risers")}


def one(title, trade="mechanical", no=None, plans=(), floors=None):
    """A sheet as the reading leaves it: the floors of its title, or none and why."""
    fs = N.floors_said(title) if floors is None else floors
    return dict(T.sheet("1", trade=trade), page_id=no or TRADE[trade][0], sheet=no or TRADE[trade][0], title=title, floors=fs, regs={}, plans=[{"title": t, "floors": f, "at": [0, 0]} for t, f in plans],
                why_not=None if fs else DU.why_no_floor(title))


def docs(sheets, floors="123", aside=(), names=None):
    names = names or list(floors)
    pipes = [F.riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in names]
    h = T.held(sheets, plumbing=pipes, floors=names)
    if aside:
        h["trades"]["aside"] = list(aside)
    return {d["floor"]["key"]: d for d in S.floors(S.unpack(S.pack(h)))}


def said(d, trade="mechanical"):
    """What a floor's sheet says of the plan of a trade that it has not."""
    return next((t for t in d["not_read"] if t.startswith(TRADE[trade][1] + " are NOT in this drawing")), None)


def both(d, trade="mechanical"):
    """The sentence of the sheet, and that of the screen's list, which must agree on whether a plan was found."""
    a, b = said(d, trade), [n for n in d["duct_info"]["notes"] if trade in n]
    assert (f"no {trade} plan of this floor was found" in a) == any(n.startswith(f"No {trade} plan of") for n in b), (a, b)
    return a


@pytest.mark.parametrize("trade", list(TRADE))
def test_a_title_that_names_the_floor_in_words_the_app_cannot_list_is_named_on_its_own_floors(trade):
    word = trade.upper()
    d = docs([one(f"{word} CELLAR AND 1ST FLOOR", trade)], names=["cellar", "1", "2", "3"])
    for f in ("cellar", "1"):
        assert both(d[f], trade) == (f"{TRADE[trade][1]} are NOT in this drawing. {TRADE[trade][0]} (\"{word} CELLAR AND 1ST FLOOR\") may be the {trade} plan of this floor, and was not used: the app could not tell for certain "
                                     f"which floor its title names. The holes for {TRADE[trade][1].lower()} must be added.")
    for f in "23":
        assert f"no {trade} plan of this floor was found" in both(d[f], trade)


@pytest.mark.parametrize("trade", list(TRADE))
def test_a_sheet_without_a_title_says_so_and_may_be_any_floors_plan(trade):
    d = docs([one(None, trade), one(f"1ST FLOOR {trade.upper()} PLAN", trade, "X-1")])
    assert f"{TRADE[trade][0]} may be the {trade} plan of this floor, and was not used: no title was read for this sheet." in both(d["2"], trade)
    for f in "123":
        assert f"{TRADE[trade][0]} was not used on any floor: no title was read for this sheet." in d[f]["not_read"] and "names no floor" not in " ".join(d[f]["not_read"])
    assert said(d["1"], trade) is None                        # it has its own plan, that was not used: said as before
    assert any("X-1" in t and "WAS NOT USED" in t for t in d["1"]["not_read"])


def test_a_reading_kept_from_before_says_the_true_reason_too():
    old = dict(one(None), why_not=DU.NO_FLOOR)
    assert "M-9 was not used on any floor: no title was read for this sheet." in docs([old])["1"]["not_read"]


def test_the_sheet_that_names_the_floor_is_said_and_not_every_sheet_without_a_title():
    d = docs([one(None, no="M-8"), one("MECHANICAL CELLAR AND 1ST FLOOR")], names=["cellar", "1", "2"])
    assert "M-9" in both(d["1"]) and "M-8" not in both(d["1"]) and "M-8" in both(d["2"]) and "M-9" not in both(d["2"])


def test_a_sheet_of_several_plans_read_for_one_floor_says_for_which():
    plans = [("4TH FLOOR - FIRE SPRINKLER PLAN", ["4"]), ("ROOF - FIRE SPRINKLER PLAN", ["roof"])]
    d = docs([one("SPRINKLER 4TH FLOOR, ROOF FLOOR AND BULKHEAD PLAN", "sprinkler", plans=plans, floors=["roof"])], names=["3", "4", "roof", "bulkhead"])
    assert 'SP-9 has a plan of this floor ("4TH FLOOR - FIRE SPRINKLER PLAN"), and was not used for it: the app read that sheet for the roof only.' in both(d["4"], "sprinkler")
    # the sheet's title names the bulkhead, and no plan of it was found there
    assert "may be the sprinkler plan of this floor, and was not used: the app read that sheet for the roof only." in both(d["bulkhead"], "sprinkler")
    assert "no sprinkler plan of this floor was found" in both(d["3"], "sprinkler")


def test_a_floor_under_another_name():
    d = docs([one("PENTHOUSE HVAC PLAN")], names=["1", "2", "3", "roof", "bulkhead"])
    for f in ("3", "roof", "bulkhead"):
        assert 'M-9 ("PENTHOUSE HVAC PLAN") may be the mechanical plan of this floor, and was not used: its title names a floor that the sleeve drawing does not have.' in both(d[f])
    for f in "12":
        assert "no mechanical plan of this floor was found" in both(d[f])
    # a sheet that names both tells them apart; and a number is no other number
    d = docs([one("PENTHOUSE HVAC PLAN"), one("3RD FLOOR AND PENTHOUSE HVAC PLAN", no="M-8", floors=["3", "penthouse"])], names=["2", "3"])
    assert said(d["3"]) is None and "no mechanical plan" in both(d["2"])
    assert "no mechanical plan of this floor was found" in both(docs([one("5TH FLOOR HVAC PLAN")])["3"])


def test_sheets_that_are_not_read_at_all_are_named_when_they_may_be_the_plan():
    pages = [{"page_id": "a", "sheet_number": "M-1", "sheet_title": "HVAC PLANS AND DETAILS"}, {"page_id": "b", "sheet_number": "M-2", "sheet_title": "HVAC DETAILS"}, {"page_id": "c", "sheet_number": "M-3", "sheet_title": "HVAC PLOT PLAN AND NOTES"},
             {"page_id": "d", "sheet_number": "S-1", "sheet_title": "2ND FLOOR HVAC PLAN"}]
    aside = [{**{k: s[k] for k in ("page_id", "sheet", "title", "trade", "floors")}, "why_not": w or DU.why_no_floor(s["title"])} for s, w in DU.set_aside(pages) if DU._may_be_a_plan(s, w)]
    assert [s["sheet"] for s in aside] == ["M-1", "S-1"]
    d = docs([one("1ST FLOOR HVAC PLAN")], aside=aside)
    assert 'M-1 ("HVAC PLANS AND DETAILS") may be the mechanical plan of this floor, and was not used: its title names no floor that could be read.' in both(d["3"])
    assert "S-1" in both(d["2"]) and "numbered with the sheets of another trade" in both(d["2"])


def test_the_reading_keeps_the_sheets_it_sets_aside():
    page = {"page_id": "a", "sheet_number": "M-1", "sheet_title": "HVAC PLANS AND DETAILS"}
    other = {"page_id": "b", "sheet_number": "M-2", "sheet_title": None, "discipline": "ME"}

    def shut(_ref):
        raise OSError("not there")
    got = DU.read_sheets(T.held([]), [page, other], shut)
    assert [s["sheet"] for s in got["aside"]] == ["M-1"] and got["aside"][0]["why_not"] == DU.NO_FLOOR
    assert "aside" not in DU.read_sheets(T.held([]), [other], shut)


@pytest.mark.parametrize("title, floors", [("MECHANICAL CELLAR AND 1ST FLOOR", {"cellar", "1"}), ("2ND, 3RD & ROOF HVAC PLANS", {"2", "3", "roof"}), ("4TH FLOOR, ROOF FLOOR AND BULKHEAD PLAN", {"4", "roof", "bulkhead"}),
                                           ("CELLAR TO 3RD FLOOR", None), ("TYPICAL FLOOR PLAN AND ROOF", None), ("1ST FLOOR-3RD FLOOR", {"1", "2", "3"}), ("HVAC DETAILS", None), (None, None), ("CELLAR AND FLOOR THIRTEEN", None)])
def test_the_floors_a_title_names_one_by_one(title, floors):
    got = N.floors_in(title)
    assert (None if got is None else set(got)) == floors


TITLES = [None, "", "HVAC PLAN", "HVAC NOTES", "MECHANICAL CELLAR AND 1ST FLOOR", "1ST FLOOR HVAC PLAN", "2ND AND 3RD FLOOR HVAC PLAN", "ROOF HVAC PLAN", "ROOF AND CELLAR HVAC PLAN", "TYPICAL FLOOR HVAC PLAN", "PENTHOUSE HVAC PLAN", "CELLAR THRU ROOF HVAC PLAN",
          "MECHANICAL BULKHEAD ROOF", "FIRST FLOOR HVAC PLAN FROM GRID A TO F", "4TH FLOOR HVAC PLAN"]


def test_fuzz_no_plan_was_found_is_never_said_beside_a_sheet_that_may_be_it():
    """Every pair of titles, on every floor: a sheet without a title, or whose title has a word for the floor, is named; and the 3D knows each sentence."""
    names = ["cellar", "1", "2", "3", "roof"]
    word = {"cellar": "CELLAR", "1": ("1ST", "FIRST"), "2": "2ND", "3": "3RD", "roof": "ROOF"}
    n = 0
    for a, b in itertools.combinations(TITLES, 2):
        d = docs([one(a, no="M-7"), one(b, no="M-8")], names=names)
        for f in names:
            t = said(d[f])
            for no, title in (("M-7", a), ("M-8", b)):
                has = any(w in (title or "") for w in (word[f] if isinstance(word[f], tuple) else (word[f],)))
                if t and has:
                    assert no in t, (f, a, b, t)
            if t and not (a and b):
                assert "was found" not in t, (f, a, b, t)
            if t and "was found" in t:
                assert "M-7" not in t and "M-8" not in t
            n += bool(t)
            doc = dict(d[f], frame=dict(d[f]["frame"], a_page_id="A"), duct_info=dict(d[f]["duct_info"], not_placed=[]))
            for why in SY.none_passes(doc).values():
                assert PL.known(why), why
                assert not (t and "was found" not in t) or "mechanical" not in why or "was found" not in why, (why, t)
    assert n > 200


# ── the plumbing plans ─────────────────────────────────────────────────────

def _page(no, title, **k):
    return dict({"page_id": no, "sheet_number": no, "sheet_title": title, "discipline": "P"}, **k)


PLUMBING = [_page("P-1", "PLUMBING - CELLAR AND 1ST FLOOR PLAN"), _page("P-2", "2ND FLOOR PLUMBING PLAN"), _page("P-3", None, title_read={"status": "conflict"}), _page("P-4", "PLUMBING RISER DIAGRAM"),
            _page("P-5", None, is_spec_page=True), _page("P-6", "UNDERGROUND & 1ST FLOOR PLUMBING PLAN"), _page("P-7", "UNDERGROUND PLUMBING PLAN"), _page("P-8", None), _page("M-1", None, discipline="M")]


def _refusals(pages, names, with_plan="2", old=False):
    """{floor: why it has no drawing} of a set whose only plumbing plan that could be read is of one floor."""
    from lib import plan_sleeve_places as P
    h = T.held([], plumbing=[F.riser(with_plan, "S-1", "sanitary", 100, 100, '4" UP&DN')], floors=names)
    h.update(unnamed=P.unnamed_sheets(pages), named=names, **({} if old else {"unused": P.unused_sheets(pages)}))
    return {d["floor"]["key"]: d["reason"] for d in S.floors(S.unpack(S.pack(h))) if d.get("no_plan")}, h


def test_a_floor_without_a_plumbing_plan_names_every_sheet_that_may_be_it_with_its_own_reason():
    got, _h = _refusals(PLUMBING, ["cellar", "1", "2", "4", "roof"])
    unsure, two, none = "the app could not tell for certain which floor its title names", "the drawings give this sheet two different titles, and the app used neither", "no title was read for this sheet"
    head = lambda f: f"No plumbing plan of {f} was read, so no sleeve drawing of it could be made."      # noqa: E731
    p1 = f'P-1 ("PLUMBING - CELLAR AND 1ST FLOOR PLAN") may be the plumbing plan of this floor, and was not used: {unsure}.'
    assert got["cellar"] == f"{head('the cellar')} {p1}"
    assert got["1"] == f"{head('the 1st floor')} {p1} P-6 (\"UNDERGROUND & 1ST FLOOR PLUMBING PLAN\") may be the plumbing plan of this floor, and was not used: the app read that sheet for what runs under the lowest slab only."
    for f, name in (("4", "the 4th floor"), ("roof", "the roof")):           # no title has a word for these: the sheets without one are named, and never the title that names two others
        assert got[f] == f"{head(name)} P-3 may be the plumbing plan of this floor, and was not used: {two}. P-8 may be the plumbing plan of this floor, and was not used: {none}."


def test_a_reading_of_before_says_what_it_knows_and_nothing_false():
    got, _h = _refusals(PLUMBING, ["cellar", "1", "2", "4"], old=True)
    assert "P-1 (" in got["cellar"] and "P-1 (" in got["1"] and "could not tell for certain" in got["1"]
    assert got["4"] == "No plumbing plan of the 4th floor was read, so no sleeve drawing of it could be made."
    assert not any("does not name a floor" in t for t in got.values())


def test_the_list_and_the_cover_say_the_reason_of_each_sheet():
    from lib import plan_sleeve_sheet as H
    from lib.plan_sleeve_pdf import write
    import pypdfium2 as pdfium
    _got, h = _refusals(PLUMBING, ["cellar", "1", "2"])
    left = S.not_used(h)
    sent = S.list_payload([], None, sets=[], track="filed", made_at=None, date="", unnamed=left)
    said_ = sent["sheets_not_used"]
    # a phone that still runs the screen of before loses no line: it says itself that their titles name no floor that could be read
    assert sent["sheets_without_a_floor"] == ["P-1, PLUMBING - CELLAR AND 1ST FLOOR PLAN", "P-3: the drawings give this sheet two different titles, and the app used neither", "P-8: no title was read for this sheet"]
    assert said_ == ["P-1, PLUMBING - CELLAR AND 1ST FLOOR PLAN: the app could not tell for certain which floor its title names", "P-3: the drawings give this sheet two different titles, and the app used neither",
                     "P-8: no title was read for this sheet"]                                           # not P-6: it was used, for what is under the slab
    f = pdfium.PdfDocument(write([H.cover_page([], {"project": "Made up", "date": "December 30, 2026", "unnamed_sheets": left})], "t", H.DRAFT))
    t = " ".join(f[0].get_textpage().get_text_range().split())
    f.close()
    assert "no floor that could be read" not in t and all(x in t for x in ("P-1, PLUMBING", "could not tell for certain", "P-3: the drawings give", "P-8: no title was read"))


def test_a_page_of_text_is_never_said_to_be_the_plan_of_a_floor():
    """A page of notes that has no title of its own: the index knows it is text."""
    assert DU.why_no_floor(None, {"is_spec_page": True}) == DU.TEXT_PAGE and DU.why_no_floor(None, {"title_read": {"status": "conflict"}}) == DU.TWO_TITLES and DU.why_no_floor("", {}) == DU.NO_TITLE
    for trade in TRADE:
        d = docs([dict(one(None, trade, "X-1"), why_not=DU.TEXT_PAGE)])
        assert "X-1" not in both(d["2"], trade) and "was found" in both(d["2"], trade)
        assert any(t.startswith("X-1 was not used on any floor: the app takes it for a page of text") for t in d["2"]["not_read"])


def test_fuzz_the_plumbing_refusal_names_the_sheet_and_never_one_that_names_other_floors():
    names, word = ["cellar", "1", "2", "3", "roof"], {"cellar": ("CELLAR",), "1": ("1ST", "FIRST"), "3": ("3RD",), "roof": ("ROOF",)}
    titles = [None] + [t.replace("HVAC", "PLUMBING").replace("MECHANICAL", "PLUMBING") for t in TITLES if t and "2ND" not in t and "THRU" not in t]
    from lib import plan_sleeve_places as P
    for a, b in itertools.combinations(titles, 2):
        pages = [_page("P-7", a), _page("P-8", b)]
        got, _h = _refusals(pages, names)
        for u in P.unused_sheets(pages):
            fs = N.floors_in(u["title"]) if u["title"] else None
            for f, t in got.items():
                if f in word and u["title"] and any(w in u["title"] for w in word[f]):
                    assert u["sheet"] in t, (f, a, b, t)
                if fs and f not in fs and not any(DU.P._numbered(x) is None and x not in names for x in fs):
                    assert u["sheet"] not in t, (f, a, b, t)
                if not u["title"] and "P-7" not in t:
                    assert u["sheet"] in t or "P-8" in t, (f, a, b, t)
