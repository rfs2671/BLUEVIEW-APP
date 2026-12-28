"""Every fixture is on more than one riser diagram, and a building count needs every floor.

One riser sheet draws the water risers over the sanitary ones: its tags added up are twice the building, and "plans show
17, riser shows 48" was said of a building of 24 whose 4th floor sheet had not been read. Generated sheets, no drawing.
"""
import os
import random
import sys

import pytest

BACKEND = os.environ.get("AREAS_BACKEND") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from lib import plan_plumbing_fixtures as F  # noqa: E402

NAMES = {0: "CELLAR", 1: "FIRST FLOOR", 2: "SECOND FLOOR", 3: "THIRD FLOOR", 4: "FOURTH FLOOR", 5: "FIFTH FLOOR", 9: "ROOF"}
ORD = {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH"}


def W(text, x, y, h=8.0):
    out = []
    for w in text.split():
        wd = 0.6 * h * len(w)
        out.append((w, x, y, x + wd, y + h, "ltr"))
        x += wd + 0.4 * h
    return out


class Page:
    width, height = 2592.0, 1728.0
    drawings = ()

    def __init__(self, words):
        # the sheet's notes, so that a title is larger than its usual print, and the title block's edge
        notes = [w for i in range(14) for w in W("ALL WORK TO CODE", 2050, 1200 + 12 * i)]
        self.directed_word_boxes = list(words) + notes + W("DRAWN BY", 2330, 1500)


def diagram(title, x, y, per_floor, title_h=14.0, labels=True, floors=(9, 4, 3, 2, 1, 0)):
    """One riser diagram: a floor label down the left side per floor, that floor's tags to its right, its title under it.
    `per_floor`: {floor: [tags]}."""
    out, dy = [], 90
    for i, f in enumerate(floors):
        yy = y + dy * i
        if labels:
            out += W(NAMES[f], x, yy)
        for k, t in enumerate(per_floor.get(f, ())):
            out += W(t, x + 120 + 40 * k, yy - 30)
    return out + W(title, x + 300, y + dy * len(floors), title_h)


def plan_sheet(floors, per_floor, y0=300):
    """A plumbing plan sheet: each floor's tags over its own title."""
    out = []
    for i, f in enumerate(floors):
        for k, t in enumerate(per_floor.get(f, ())):
            out += W(t, 300 + 60 * k, y0 + 600 * i)
        out += W(f"PLUMBING - {ORD[f]} FLOOR PLAN", 280, y0 + 200 + 600 * i, 18.0)
    return Page(out)


def row(num, title, n, **k):
    return dict({"page_id": num, "sheet_number": num, "sheet_title": title, "file_id": "f", "file_name": "PL.pdf", "page_number": n,
                 "discipline": "PL"}, **k)


def run(pages, sheets):
    return F.run_plumbing([("filed", pages)], lambda p: sheets[p["sheet_number"]])["rows"]


def counts(rows, m):
    return {r["level"]: r["count"] for r in rows if r["mark"] == m and r["status"] == "counted"}


def why(rows, m):
    return " ".join(r["refused"] for r in rows if r["mark"] == m and r["status"] == "refused")


def world(tags, water=None, sanitary=None, side=False, **k):
    """(pages, sheets) of a building of floors 1 to 4 on two plan sheets, and ONE sheet of a water and a sanitary diagram."""
    water, sanitary = water or tags, sanitary or tags
    riser = diagram("DOMESTIC WATER RISER DIAGRAM", 70, 100, water, **k) + \
        diagram("SANITARY RISER DIAGRAM", 1250 if side else 70, 100 if side else 900, sanitary, **k)
    pages = [row("P-301.00", "PLUMBING - 1ST AND 2ND FLOOR PLAN", 1), row("P-302.00", "PLUMBING - 3RD AND 4TH FLOOR PLAN", 2),
             row("P-501.00", "PLUMBING - RISER DIAGRAMS", 3)]
    return pages, {"P-301.00": plan_sheet((1, 2), tags), "P-302.00": plan_sheet((3, 4), tags), "P-501.00": Page(riser)}


@pytest.mark.parametrize("seed", range(20))
def test_two_diagrams_on_one_sheet_each_confirm_the_plans(seed):
    r = random.Random(seed)
    tags = {f: ["WC"] * r.randint(1, 6) + ["KS"] * r.randint(1, 3) for f in (1, 2, 3, 4)}
    rows = run(*world(tags, side=bool(seed % 2)))
    assert counts(rows, "WC") == {str(f): t.count("WC") for f, t in tags.items()}
    assert counts(rows, "KS") == {str(f): t.count("KS") for f, t in tags.items()}
    assert not why(rows, "WC")


@pytest.mark.parametrize("which", ["water", "sanitary"])
def test_one_diagram_that_disagrees_leaves_no_count_and_is_named(which):
    tags = {f: ["WC", "WC", "LAV"] for f in (1, 2, 3, 4)}
    more = dict(tags)
    more[2] = tags[2] + ["WC"]
    rows = run(*world(tags, **{which: more}))
    assert counts(rows, "WC") == {} and counts(rows, "LAV") == {str(f): 1 for f in (1, 2, 3, 4)}
    said = why(rows, "WC")
    assert "8 WC tags" in said and "prints 8" in said and "prints 9" in said and "sanitary riser diagram" in said


def test_a_sheet_of_diagrams_that_cannot_be_told_apart_is_not_used():
    tags = {f: ["WC", "WC"] for f in (1, 2, 3, 4)}
    rows = run(*world(tags, labels=False))
    assert counts(rows, "WC") == {}
    assert "P-501.00 prints WC on several riser diagrams that cannot be told apart" in why(rows, "WC") and "16" not in why(rows, "WC")


def test_a_floor_whose_sheet_is_missing_is_named_and_nothing_is_compared():
    tags = {f: ["WC"] * 7 for f in (1, 2, 3, 4)}
    pages, sheets = world(tags)
    unread = row("P-302.00", None, 2, title_read={"status": "conflict", "sources": {
        "title_block": "PLUMBING - 3RD AND 4TH FLOOR PLAN", "drawing_list": "PLUMBING - 4TH FLOOR PLAN"}})
    rows = run([pages[0], unread, pages[2]], sheets)
    assert counts(rows, "WC") == {}
    said = why(rows, "WC")
    assert "floors 3 and 4" in said and "P-302.00" in said and "disagree" not in said and "not compared" in said
    # the sheet gone from the set altogether: the architect's plans say which floors there are
    arch = [dict(row(f"A-10{f}.00", f"{ORD[f]} FLOOR PLAN", 10 + f), discipline="AR") for f in (1, 2, 3, 4)]
    sheets.update({a["sheet_number"]: Page([]) for a in arch})
    said = why(run([pages[0], pages[2]] + arch, sheets), "WC")
    assert "floors 3 and 4" in said and "disagree" not in said


def test_a_sheet_whose_titles_differ_only_in_words_is_read():
    tags = {f: ["WC"] * 5 for f in (1, 2, 3, 4)}
    pages, sheets = world(tags)
    pages[1] = row("P-302.00", None, 2, title_read={"status": "conflict", "sources": {
        "title_block": "PLUMBING - 3RD FLOOR AND 4TH FLOOR PLAN", "drawing_list": "PLUMBING 3RD & 4TH PLANS",
        "caption": ["PLUMBING - 4TH FLOOR PLAN", "PLUMBING - 3RD FLOOR PLAN"]}})
    assert counts(run(pages, sheets), "WC") == {str(f): 5 for f in (1, 2, 3, 4)}


@pytest.mark.parametrize("sources", [
    {"title_block": "PLUMBING - 3RD FLOOR PLAN", "caption": ["PLUMBING - 4TH FLOOR PLAN"]},                       # another floor
    {"title_block": "PLUMBING - 4TH FLOOR PLAN", "drawing_list": "PLUMBING - RISER DIAGRAM"},                     # another drawing
    {"title_block": "PLUMBING - 4TH FLOOR PLAN"},                                                                 # one place alone
    {"title_block": "PLUMBING - 4TH FLOOR PLAN", "caption": ["4TH FLOOR PLAN"], "drawing_list": "PLUMBING 5TH & ROOF PLANS"},
    {}])
def test_titles_that_do_not_agree_on_the_floors_settle_nothing(sources):
    assert F.agreed_title({"sheet_number": "P-302.00", "title_read": {"status": "conflict", "sources": sources}}) == ""
    assert F.sheet_kind(row("P-302.00", None, 2, title_read={"status": "conflict", "sources": sources})) is None


def test_every_other_plumbing_tag_is_counted_or_named():
    tags = {1: ["WC", "FD", "SK", "W/D", "V.T.R.", "SCUPPER"], 2: ["WC", "FD"], 3: ["WC"], 4: ["WC"]}
    risers = {1: ["WC", "FD", "SK"], 2: ["WC", "FD", "FD"], 3: ["WC"], 4: ["WC"]}
    rows = run(*world(tags, water={**tags, 1: ["WC", "SK"], 2: ["WC"]}, sanitary=risers))
    assert counts(rows, "SK") == {"1": 1}
    assert "2 FD tags" in why(rows, "FD") and "prints 3" in why(rows, "FD")
    for m in ("WD", "VTR", "SCUPPER"):
        assert counts(rows, m) == {} and "1 " in why(rows, m) and f"no riser diagram prints {m}" in why(rows, m), m
        assert "typical" not in why(rows, m), "each floor here has its own plan"


def _heaters(lines, pump=()):
    out = W("WATER HEATER SCHEDULE", 900, 900, 9) + W("NO.", 700, 930) + W("REQ'D", 900, 940)
    y = 960
    for t, q in lines:
        out += W(t, 700, y) + W("ELECTRIC", 760, y) + W(str(q), 905, y)
        y += 30
    if pump:
        out += W("PUMP SCHEDULE", 900, y + 20, 9)
        y += 60
        for t, q in pump:
            out += W(t, 700, y) + W("PUMP", 760, y) + W(str(q), 905, y)
            y += 30
    return Page(out)


def test_a_mark_the_schedule_prints_twice_or_not_at_all_is_said():
    tags = {1: ["WC", "EWH-1", "EWH-2", "EWH-2", "EWH-3"], 2: ["WC"], 3: ["WC"], 4: ["WC"]}
    pages, sheets = world(tags, water={f: ["WC"] for f in (1, 2, 3, 4)}, sanitary={f: ["WC"] for f in (1, 2, 3, 4)})
    pages.append(row("P-401.00", "PLUMBING - DETAILS", 4))
    sheets["P-401.00"] = _heaters([("EWH-1", 1), ("EWH-2", 3), ("EWH-2", 2)], pump=[("BP-1", 2)])
    rows = run(pages, sheets)
    assert counts(rows, "EWH-1") == {"1": 1}
    assert "2 lines marked EWH-2 (3 and 2)" in why(rows, "EWH-2") and counts(rows, "EWH-2") == {}
    assert "no row for it" in why(rows, "EWH-3")
    pump = next(r for r in rows if r["mark"] == "BP-1")
    assert pump["item"] == "Pump" and "pump schedule says 2" in pump["refused"]


def test_floors_the_room_labels_confirm_stand_and_the_building_has_no_total_while_one_is_missing():
    from lib import plan_takeoff_export as X
    from lib import plan_takeoff_plain as P
    tags = {f: ["WC"] * 3 for f in (1, 2, 3, 4)}
    pages, sheets = world(tags)
    arch = [dict(row(f"A-10{f}.00", f"{ORD[f]} FLOOR PLAN", 10 + f, file_id="a", file_name="AR.pdf"), discipline="AR") for f in (1, 2, 3, 4)]
    for f, a in zip((1, 2, 3, 4), arch):
        sheets[a["sheet_number"]] = Page([w for k in range(3) for w in W("BATHROOM", 300 + 90 * k, 300)] + W(f"{ORD[f]} FLOOR PLAN", 280, 500, 18.0))
    rows = run([pages[0], pages[2]] + arch, sheets)
    assert counts(rows, "WC") == {"1": 3, "2": 3}
    item = next(r for r in P.plain(X.build([], plumbing_rows=rows)).rows if r.trade == "Plumbing")
    assert item.qty is None and not item.checked and set(item.not_counted) == {"3", "4"}


def test_the_list_of_sheets_says_the_fixtures_of_such_a_sheet_are_counted():
    from lib import plan_sheet_ledger as L
    src = {"title_block": "PLUMBING - 3RD FLOOR AND 4TH FLOOR PLAN", "caption": ["PLUMBING - 4TH FLOOR PLAN", "PLUMBING - 3RD FLOOR PLAN"]}
    pages = [row("P-301.00", "PLUMBING - 1ST AND 2ND FLOOR PLAN", 1),
             row("P-302.00", None, 2, title_read={"status": "conflict", "sources": src})]
    e = next(e for e in L.ledger(pages) if e["name"] == "P-302.00")
    assert e["group"] == L.USED and e["only"] == "stacks" and "fixtures counted" in e["what"]
    pages[1] = row("P-302.00", None, 2, title_read={"status": "conflict", "sources": dict(src, title_block="PLUMBING - 2ND FLOOR PLAN")})
    assert next(e for e in L.ledger(pages) if e["name"] == "P-302.00")["group"] == L.NAMED


def test_a_sanitary_plan_with_only_drains_is_no_second_drawing_of_the_floors_fixtures():
    tags = {f: ["WC"] * 4 for f in (1, 2, 3, 4)}
    pages, sheets = world(tags)
    pages += [row("P-401.00", "PLUMBING - 1ST AND 2ND FLOOR SANITARY PLAN", 4)]
    sheets["P-401.00"] = plan_sheet((1, 2), {1: ["FD", "FD"], 2: ["FD"]})
    rows = run(pages, sheets)
    assert counts(rows, "WC") == {str(f): 4 for f in (1, 2, 3, 4)}
    assert "3 FD tags" in why(rows, "FD") and "more than once" not in why(rows, "FD")


def test_the_reading_pass_hands_the_step_what_each_title_was_read_from():
    """The pass rebuilds its page rows from the index rows and left `title_read` behind, so such a sheet was never read."""
    tags = {f: ["WC"] * 5 for f in (1, 2, 3, 4)}
    pages, sheets = world(tags)
    index = [dict(p, _id=p["page_id"]) for p in pages]
    index[1].update(sheet_title=None, title_read={"status": "conflict", "sources": {
        "title_block": "PLUMBING - 3RD FLOOR AND 4TH FLOOR PLAN", "drawing_list": "PLUMBING 3RD & 4TH FLOOR PLANS"}})
    bare = [("filed", [{k: v for k, v in p.items() if k not in ("_id", "title_read")} for p in index])]
    opens = lambda p: sheets[p["sheet_number"]]  # noqa: E731
    assert counts(F.run_plumbing(bare, opens)["rows"], "WC") == {}
    full = F.with_title_sources(bare, [("filed", index)])
    assert counts(F.run_plumbing(full, opens)["rows"], "WC") == {str(f): 5 for f in (1, 2, 3, 4)}
    server = open(os.path.join(BACKEND, "server.py"), encoding="utf-8").read()
    assert "_plumbing.run_plumbing, _plumbing.with_title_sources(by_track, tracks)" in server
