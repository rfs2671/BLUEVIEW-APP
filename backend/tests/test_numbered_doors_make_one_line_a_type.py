"""A SCHEDULE THAT NUMBERS EVERY DOOR GIVES ONE TAKEOFF LINE PER TYPE (ruling 2026-12-27): how many, each size with its own count, and
the doors' numbers under it. Nothing is counted twice, a door whose type was not read keeps its own line, and the count by type
printed beside the schedule must be what its rows add up to."""
import io
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _k, _v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"), ("JWT_SECRET", "smoke_test_secret"),
               ("APP_BASE_URL", "https://app.levelog.com")):
    os.environ.setdefault(_k, _v)

from lib import plan_openings as popen                    # noqa: E402
from lib import plan_schedule_any as psa                  # noqa: E402
from lib import plan_search as S                          # noqa: E402
from lib import plan_sheet_check as sc                    # noqa: E402
from lib import plan_takeoff_export as X                  # noqa: E402
from lib import plan_takeoff_plain as PL                  # noqa: E402

DOORS, PID = "DOOR SCHEDULE", "a" * 24
PLANS = {"A-101": ("p1", "FIRST FLOOR PLAN", "1ST FLOOR"), "A-102": ("p2", "SECOND FLOOR PLAN", "2ND FLOOR")}
#: number, width, height, type, sheet
SET = [("101", "3' - 0\"", "7' - 0\"", "D7", "A-101"), ("102", "2' - 6\"", "7' - 0\"", "D8", "A-101"), ("103", "2' - 6\"", "8' - 0\"", "D8", "A-101"),
       ("201", "3'-0\"", "7'-0\"", "D7", "A-102"), ("202", "2' - 6\"", "7' - 0\"", "D8", "A-102"), ("203", "2' - 0\"", "7' - 0\"", "", "A-102")]


def schedule(rows=SET, **more):
    return dict({"name": DOORS, "columns": ["DOOR NO.", "AREA", "WIDTH", "HEIGHT", "TYPE"], "tier": "schedule_cell", "sheet_number": "A-600",
                 "rows": [[m, "ROOM", w, h, t] for m, w, h, t, _s in rows], "row_places": [[r[0], PLANS[r[4]][2]] for r in rows]}, **more)


def takeoff(rows=SET, drawn=None, by_type=True, held=(), **more):
    from lib import plan_schedule_exact as pse
    sched = schedule(rows, **more)
    fams = popen.families([sched])
    fams[DOORS]["tags"] = tags = fams[DOORS]["tags"] + [t for t in fams[DOORS]["numeric"] if t not in fams[DOORS]["tags"]]
    on = drawn if drawn is not None else [(r[0], r[4]) for r in rows]
    glyphs = [{"project_id": PID, "record_type": "glyph", "tier": S._GLYPH_TIER, "page_id": PLANS[s][0], "page_number": 1, "file_id": "f",
               "file_name": "AR.pdf", "sheet_number": s, "sheet_title": PLANS[s][1], "ordinal": i, "label": m, "glyph_status": "resolved", "unit": None,
               "payload": {"kind": "opening", "family": DOORS, "track": "filed", "placement": "refused", "count_confirmed": True,
                           "count_basis": "tag_symbol", "emit_version": 10, "label_at": [20.0 * i, 9.0]}} for i, (m, s) in enumerate(on)]
    pages = [{"sheet_number": s, "sheet_title": t, "title_read": {"status": "settled"}, "page_id": p} for s, (p, t, _w) in PLANS.items()]
    health = [dict(record_type="set_health", kind=sc.HEALTH, sheet=s, subject=s, track="filed", places=[], doubts=[], reads=[],
                   marks={t: DOORS for t in tags}, unlearned=[DOORS]) for s in PLANS]
    if by_type:
        pse.put(health, pse.facts(fams, [sched], [(p["sheet_number"], p) for p in pages], [], pages), sc.HEALTH)
    if held:                                                # what the reader of the drawn doors holds against a tag: (mark, sheet, its reasons)
        at = {(g["label"], g["sheet_number"]): g["payload"]["label_at"] for g in glyphs}
        health += [{"record_type": "set_health", "kind": "tags_counted_from_plans", "track": "filed", "sheet": "", "subject": "(all)", "levels": [], "detail": "x", "ledger": [
            {"track": "filed", "sheet": sh, "page_id": PLANS[sh][0], "levels": [str(list(PLANS).index(sh) + 1)], "read": True, "widths": [], "rows": [
                {"row": ["mark", m], "tags": 1, "proven": 0 if gone else 1, "drop": [at[(m, s)]] if gone else [], "why": list(why)}
                for m, s, why, gone in held if s == sh]} for sh in PLANS]}]
        health += [{"record_type": "set_health", "kind": "tags_counted_from_plans", "track": "filed", "sheet": sh, "subject": m, "levels": [], "class": "number",
                    "detail": f"{m} (1): the door at this tag is a folding door, so it is in no sure number"} for m, sh, _why, gone in held if gone]
    recs = glyphs + health
    ids = [p for p, _t, _w in PLANS.values()]
    for kind, family, marks in (("family", DOORS, tags), ("refusals", None, [])):
        c = S.glyph_census(kind, PID, ids, 0, family=family, tags=marks, scope=S.OPENING, track="filed")
        recs.append(S.glyph_census(kind, PID, ids, sum(S.glyph_in_census(r, c) for r in glyphs), family=family, tags=marks, scope=S.OPENING, track="filed"))
    return X.build(sc.mark_open(recs))


def of(t, scope):
    return {(ln.tag, ln.level): ln for ln in t.lines if ln.scope == scope and ln.item == DOORS}


def test_one_line_a_type_with_its_numbers():
    whole = of(takeoff(), "Building")
    assert {k[0]: ln.qty for k, ln in whole.items()} == {"D7": 2, "D8": 3, "203": 1}
    assert whole[("D7", "")].numbers == "101, 201" and whole[("D7", "")].size == "3'-0\" x 7'-0\""
    assert whole[("D8", "")].numbers == "102, 103, 202"


def test_each_size_is_said_with_its_own_count():
    d8 = of(takeoff(), "Building")[("D8", "")]
    assert d8.size == "2'-6\" x 7'-0\" / 8'-0\""
    assert d8.sizes == "2 are 2'-6\" x 7'-0\"; 1 is 2'-6\" x 8'-0\""


def test_per_floor_as_other_lines():
    floors = of(takeoff(), "Floor")
    assert {k: ln.qty for k, ln in floors.items()} == {
        ("D7", "FIRST FLOOR PLAN"): 1, ("D8", "FIRST FLOOR PLAN"): 2, ("D7", "SECOND FLOOR PLAN"): 1, ("D8", "SECOND FLOOR PLAN"): 1, ("203", "SECOND FLOOR PLAN"): 1}
    assert floors[("D8", "FIRST FLOOR PLAN")].numbers == "102, 103"


def test_a_door_whose_type_was_not_read_keeps_its_own_line():
    ln = of(takeoff(), "Building")[("203", "")]
    assert ln.qty == 1 and not ln.numbers


def test_with_no_type_column_every_number_keeps_its_line():
    rows = [(*r[:3], "", r[4]) for r in SET]
    assert {k[0] for k in of(takeoff(rows), "Building")} == {r[0] for r in SET}


def test_the_line_is_exact_and_says_why_and_a_missing_door_makes_only_its_own_floor_at_least():
    whole = of(takeoff(), "Building")[("D8", "")]
    assert not whole.minimum and "the door schedule lists the same 3 doors of this type, each read once on its floor's plan" in whole.check
    short = takeoff(drawn=[(r[0], r[4]) for r in SET if r[0] != "103"])
    b, f = of(short, "Building")[("D8", "")], of(short, "Floor")
    assert (b.qty, b.minimum) == (2, True) and "the same" not in b.check
    assert f[("D8", "FIRST FLOOR PLAN")].minimum and not f[("D8", "SECOND FLOOR PLAN")].minimum
    assert "103" in " ".join(f"{ln.tag} {ln.reason}" for ln in short.refused)            # and it is named, on its type's line too
    assert "1 more of this type is in the door schedule and was not found on the plans: 103" in b.check
    row = next(r for r in PL.plain(short).rows if r.what.startswith("D8"))
    assert row.minimum and "103" in row.minimum_why
    other = next(r for r in PL.plain(short).rows if r.what.startswith("D7"))
    assert other.checked_text.endswith("At least this many - the app could not check for tags it missed on the plans")


def test_a_type_with_a_door_missing_from_a_floor_that_has_no_other_of_it_is_never_exact():
    rows = [("101", "3'-0\"", "7'-0\"", "D7", "A-101"), ("102", "3'-0\"", "7'-0\"", "D7", "A-101"), ("103", "3'-0\"", "7'-0\"", "D8", "A-101"),
            ("201", "3'-0\"", "7'-0\"", "D7", "A-102"), ("202", "3'-0\"", "7'-0\"", "D8", "A-102")]
    t = takeoff(rows, drawn=[(r[0], r[4]) for r in rows if r[0] != "201"])
    d7 = of(t, "Building")[("D7", "")]
    assert d7.qty == 2 and d7.minimum and "the same" not in d7.check and "201" in d7.check


@pytest.mark.parametrize("number", ["A-10{}", "A-10{}.00"])
def test_a_number_no_plan_prints_is_named_however_the_sheets_are_numbered(number, monkeypatch):
    plans = {number.format(i + 1): v for i, v in enumerate(PLANS.values())}
    rows = [(*r[:4], number.format(r[4][-1])) for r in SET]
    monkeypatch.setitem(globals(), "PLANS", plans)
    t = takeoff(rows, drawn=[(r[0], r[4]) for r in rows if r[0] != "203"])
    assert [ln.reason for ln in t.refused if ln.tag == "203"] == ["203 is in the door schedule, but no 203 door tag was found on floors 1, 2."]


def test_the_page_and_the_workbook_show_them():
    t = takeoff()
    row = next(r for r in PL.plain(t).rows if r.what.startswith("D8"))
    assert row.what == "D8 door, 2'-6\" x 7'-0\" / 8'-0\"" and row.qty == 3 and row.checked
    page = PL.html(PL.plain(t), project_name="x", generated="d")
    assert "Doors 102, 103, 202." in page and "the door schedule lists the same 3 doors of this type" in page
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(X.write(t, project_name="x", generated="d")))
    cells = [[c.value for c in r] for r in wb["Takeoff"].iter_rows()]
    head = next(r for r in cells if "Door numbers" in r)
    got = next(r for r in cells if str(r[0]).startswith("D8 door"))
    assert got[head.index("Door numbers")] == "102, 103, 202" and got[1] == 3


def test_nothing_is_counted_twice_or_lost_whatever_the_table():
    rng = random.Random(27)
    for _ in range(25):
        rows, n = [], {"A-101": 100, "A-102": 200}
        for _i in range(rng.randint(3, 14)):
            s = rng.choice(list(PLANS))
            n[s] += rng.randint(1, 3)
            rows.append((str(n[s]), rng.choice(["2'-6\"", "3'-0\""]), rng.choice(["7'-0\"", "8'-0\""]), rng.choice(["D7", "D8", "D8", "D9", ""]), s))
        rng.shuffle(rows)
        t = takeoff(rows)
        whole = of(t, "Building")
        assert sum(ln.qty for ln in whole.values()) == len(rows) == sum(ln.qty for ln in of(t, "Floor").values())
        said = [m for ln in whole.values() for m in (ln.numbers.split(", ") if ln.numbers else [ln.tag])]
        assert sorted(said) == sorted(r[0] for r in rows)
        for (tag, _lv), ln in whole.items():
            if ln.sizes:
                assert sum(int(p.split(" ")[0]) for p in ln.sizes.split("; ")) == ln.qty


# ── the count by type printed beside it ───────────────────────────────────

@pytest.mark.parametrize("said,bad", [([["D7", 2], ["D8", 3]], []), ([["D7", 2], ["D8", 4]], [("D8", 4, 3)]), ([["D7", 2]], [("D8", 0, 3)]),
                                      ([["D7", 2], ["D8", 3], ["D9", 1]], [("D9", 1, 0)])])
def test_the_count_by_type_is_a_second_witness(said, bad):
    s = schedule(type_counts=said)
    assert psa.types_disagree([s]) == bad
    told = [h["detail"] for h in popen.unit_health(popen.families([s])) if "count by type" in h["detail"]]
    assert len(told) == len(bad)
    for (t, printed, listed), words in zip(bad, told):
        assert f"prints {printed} for type {t}" in words and f"lists {listed}" in words


def test_a_count_of_the_schedules_own_marks_is_no_count_of_its_types():
    types = schedule([("D7", "3'-0\"", "7'-0\"", "FLUSH", "A-101"), ("D8", "3'-0\"", "7'-0\"", "FLUSH", "A-101"), ("D9", "3'-0\"", "7'-0\"", "GLASS", "A-101")],
                     type_counts=[["D7", 4], ["D8", 2], ["D9", 1]])
    assert psa.types_disagree([types]) == []


def test_a_count_by_type_that_differs_holds_the_count_open():
    assert all(not ln.minimum for ln in of(takeoff(type_counts=[["D7", 2], ["D8", 3]]), "Building").values())
    assert all(ln.minimum for ln in of(takeoff(type_counts=[["D7", 2], ["D8", 4]]), "Building").values())


def test_the_count_by_type_is_found_only_where_it_is_one():
    from lib import plan_schedule_blocks as B
    good = {"name": "TOTAL DOOR COUNT", "columns": ["Type", "Count"], "rows": [["D7", "2"], ["D8", "3"], ["TOTAL", "5"]]}
    assert B.type_counts([good]) == {"door": [["D7", 2], ["D8", 3]]}
    for near in (dict(good, name="DOOR SCHEDULE"), dict(good, name="TOTAL FIXTURE COUNT"), dict(good, columns=["Type", "Width"]),
                 dict(good, rows=[["D7", "2"], ["D8", "?"]]), dict(good, rows=[["D7", "2"], ["D7", "3"]])):
        assert B.type_counts([near]) == {}


def test_the_numbers_are_the_marks_and_never_the_types():
    f = popen.families([schedule()])[DOORS]
    assert set(f["tags"]) | set(f["numeric"]) == {r[0] for r in SET}
    types = schedule([("D7", "3'-0\"", "7'-0\"", "FLUSH", "A-101"), ("D8", "3'-0\"", "7'-0\"", "FLUSH", "A-101"), ("D9", "3'-0\"", "7'-0\"", "GLASS", "A-101")])
    types["columns"][0] = "MARK"
    assert popen.families([types])[DOORS]["tags"] == ["D7", "D8", "D9"]


def test_a_door_seen_but_not_counted_is_not_said_to_be_missing_from_the_plans():
    key, row = ("", DOORS, "D8", "Building", "", "each"), ["102", [], None, "D8", "2'-6\"", "7'-0\"", ""]
    ln = next(x for x in takeoff().lines if x.scope == "Building" and x.item == DOORS and x.tag == "D8")
    from lib import plan_schedule_exact as pse
    said = pse._one_line(key, [(ln, row)], ["103", "104"], {"104"}).check
    assert "1 more of this type is in the door schedule and was not found on the plans: 103" in said
    assert "1 more of this type is in the door schedule and was not counted: 104" in said


# ── a number whose door the app cannot make out ──
NO_DOOR, BESIDE = "1 more tag stands where no door could be read", "1 more door is drawn beside these tags with no tag"


@pytest.mark.parametrize("why, gone", [((NO_DOOR,), True), ((NO_DOOR, BESIDE), True), (("1 more is at a door drawn another way",), True), ((BESIDE,), False),
                                       (("1 of them is at a door that could not be read",), False)])
def test_a_number_both_drawings_give_counts_where_its_door_cannot_be_made_out(why, gone):
    t = takeoff(held=[("102", "A-101", why, gone)])
    ln = of(t, "Building")[("D8", "")]
    assert (ln.qty, ln.minimum, ln.numbers) == (3, False, "102, 103, 202")
    assert not any("102" in str(x.reason) for x in t.refused), [x.reason for x in t.refused]


@pytest.mark.parametrize("why", ["1 more tag stands where nothing is drawn like a door", "1 more stands in one doorway with another tag",
                                 "1 more is in a plan that draws a part of the floor again", "1 more is in an outline that may not be a door's"])
def test_any_other_reason_holds_it_as_before_and_it_is_said_to_be_seen(why):
    t = takeoff(held=[("102", "A-101", (NO_DOOR, why), True)])
    ln = of(t, "Building")[("D8", "")]
    assert (ln.qty, ln.minimum, ln.numbers) == (2, True, "103, 202") and "was not counted: 102" in ln.check and "not found on the plans" not in ln.check


def test_a_floor_whose_numbers_do_not_agree_frees_nothing_and_no_seen_tag_is_said_to_be_missing():
    t = takeoff(drawn=[(r[0], r[4]) for r in SET if r[0] != "101"], held=[("102", "A-101", (NO_DOOR,), True), ("202", "A-102", (NO_DOOR,), True)])
    ln = of(t, "Building")[("D8", "")]
    assert (ln.qty, ln.minimum, ln.numbers) == (2, True, "103, 202")
    why = [str(x.reason) for x in t.refused if x.tag == "102" and x.scope == "Building"]
    assert any("102 is printed on A-101, and no door could be read at it, so it is not counted" in w for w in why) and not any("was found" in w for w in why), why


def test_only_numbers_are_freed_never_a_type_mark():
    from lib import plan_schedule_exact as pse
    row = {"row": ["mark", "D1"], "tags": 2, "proven": 1, "drop": [[1, 1]], "why": [NO_DOOR]}
    recs = [{"record_type": "set_health", "kind": "tags_counted_from_plans", "track": "filed", "ledger": [{"track": "filed", "sheet": "A-101", "rows": [row]}]}]
    assert pse._kept(recs, {("filed", "A-101", "102")}) == recs and pse._kept(recs, {("filed", "A-101", "D1")}) == recs
    assert pse._kept(recs, {("post_co", "A-101", "D1")}) == recs
