"""COUNTED ON THE PLANS: the number stands without "at least" though no second drawing gives it, and only where everything it needs is
proven (lib.plan_counted_on_plans, ruling 2026-12-31). Each condition is taken away once on a drawn plan read by the real pass, and each
time the number falls back to "at least" and says which one it was."""
import re
from unittest.mock import patch

import pytest

from tests.drawn_plan_world import PID, USER, Sheet, World, schedule
import server
from lib import plan_counted_on_plans as P
from lib import plan_drawn_alike as DA
from lib import plan_scale
from lib import plan_sheet_check as sc
from lib import plan_takeoff_export as TX
from lib import plan_takeoff_pick as pick
from lib import plan_takeoff_plain as plain

FIRST, SECOND = "PROPOSED 1ST FLOOR PLAN", "PROPOSED 2ND FLOOR PLAN"
AT = [(x, y) for y in (150, 330, 510) for x in (150, 420, 690)]
SETTLED = {"status": "settled", "sources": {"title_block": "x", "drawing_list": "x"}}


def floor(title=FIRST, at=AT, bare=(), blank=(), layers=True):
    """doors of type D3, each with its tag; `bare`: one drawn with no tag at all; `blank`: one whose tag holds nothing that can be read"""
    s, how = Sheet(title), {} if layers else {"door": "", "tag": ""}
    for x, y in at:
        s.real("D3", x, y, **how)
    for x, y in [*bare, *blank]:
        s.door(how.get("door", "A-DOOR"), x + 14, y + 20)
    for x, y in blank:
        s.outline("hex", how.get("tag", "A-DOOR-IDEN"), x, y)
    return s


def read(*sheets, unread=(), titles=None, more=(), scale=1.5, change=None, listed=("D3",), as_read=None):
    """the takeoff of the plans, with what the pass proves of them; `titles`: {sheet: its title_read}; `more`: other pages of the set;
    `as_read`: {sheet: what the pairing made of it}"""
    w = World(sheets or [floor(), floor(SECOND)], [schedule("DOOR", list(listed))])
    pages = [dict(p, title_read=(titles or {}).get(p["sheet_number"], SETTLED), **(as_read or {}).get(p["sheet_number"], {})) for p in w.pages()]
    from lib.plan_page import open_page
    opened = {p["page_id"]: open_page(w.path, p["page_number"]) for p in pages}
    with patch.object(plan_scale, "proven_ppi", lambda *_a, **_k: scale):
        got = P.facts([(p["sheet_number"], p) for p in pages], list(unread), pages + list(more), lambda p: opened[p["page_id"]], w.rows, w.health)
    for pg in opened.values():
        pg.close()
    P.put(w.health, got, sc.HEALTH)
    w.db.plan_set_health.docs[:] = [dict(h, project_id=PID, record_type="set_health") for h in w.health]
    if change:
        change(w)
    w.takeoff = w.run(lambda: server._takeoff_for(PID))[0]
    return w


def line(w, level="1ST"):
    return next(ln for ln in w.takeoff.lines if ln.trade == TX.DOORS_WINDOWS and ln.tag.endswith("D3") and (level in ln.level if level else ln.scope == "Building"))


def reason(ln):
    assert ln.minimum and "at least" in ln.sentence and P.WORDS not in ln.check, ln
    return ln.check.split("at least this many: ", 1)[1]


def stands(ln):
    return not ln.minimum and P.WORDS in ln.check and "at least" not in ln.check + ln.sentence


# ── it stands ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("layers", [True, False])
def test_every_tag_read_and_every_door_tagged(layers):
    w = read(floor(layers=layers), floor(SECOND, layers=layers))
    assert [line(w, lv).qty for lv in ("1ST", "2ND", "")] == [9, 9, 18]
    assert all(stands(line(w, lv)) for lv in ("1ST", "2ND", ""))


def test_it_never_says_that_two_drawings_agree():
    said = line(read(), "").check
    assert not re.search(r"same number|schedule (?:gives|lists)|every floor is exact", said) and said.count(P.WORDS) == 1


# ── and each thing it needs, taken away once ───────────────────────────────

def test_one_door_without_its_tag():
    w = read(floor(bare=[(960, 330)], layers=False), floor(SECOND, layers=False))
    assert reason(line(w)) == "1 door drawn like this one on sheet A-101.00 has no tag"
    assert stands(line(w, "2ND")) and reason(line(w, "")) == reason(line(w))          # (the building takes the weakest of its floors)


@pytest.mark.parametrize("text,listed,at_a_door,may_be", [
    ("O3", ("D3",), True, True), ("Q3", ("D3",), True, True), ("V12", ("W12", "Y12"), True, True),
    ("D8", ("D3",), True, False),                       # (another number is another type)
    ("A3", ("D3",), True, False),                       # (no letter anybody takes for a D)
    ("O3", ("D3", "O1"), True, False),                  # (the schedule has marks of that letter: a type of its own that it leaves out)
    ("O3", ("D3",), False, False),                      # (an outline with no door at it)
])
def test_an_unlisted_tag_whose_letter_looks_like_a_listed_ones(text, listed, at_a_door, may_be):
    """"O3" at a door, and no O3 in the schedule: it may be a D3 written or read wrong"""
    s, mark = Sheet(FIRST), listed[0]
    for x, y in AT:
        s.real(mark, x, y)
    if at_a_door:
        s.door("A-DOOR", 974, 350)
    s.outline("hex", "A-DOOR-IDEN", 960, 330)
    s.text("A-DOOR-IDEN", text, 960, 330)
    w = read(s, listed=listed)
    got = next(ln for ln in w.takeoff.lines if ln.tag.endswith(mark) and ln.scope == "Building")
    assert got.qty == 9 and got.minimum is may_be, got
    assert not may_be or f"{text} is printed on the plan and is not in the schedule: it may be a {mark}" in got.check, got.check


def test_one_tag_hidden():
    """The tag is printed and the reading did not see it at all: the door that stands there is what tells."""
    def lose(w):
        lost = next(r for r in w.rows if r.get("label") == "D3" and r["sheet_number"] == "A-101.00")
        w.rows.remove(lost)
        for h in w.health:
            if h["kind"] == sc.HEALTH and h["sheet"] == "A-101.00":
                h["reads"].pop()
    real = World.read

    def with_one_lost(self):
        real(self)
        lose(self)
        for r in self.rows:                                 # (what the sheet's own tally of itself says is the reading's too)
            if r["sheet_number"] == "A-101.00" and "mech_count" in (r.get("payload") or {}):
                r["payload"]["mech_count"] -= 1
        self.db.plan_records.docs[:] = [dict(r, project_id=PID, ordinal=i) for i, r in enumerate(self.rows)]
    with patch.object(World, "read", with_one_lost):
        w = read(floor(layers=False), floor(SECOND, layers=False))
    assert line(w).qty == 8 and reason(line(w)) == "1 door drawn like this one on sheet A-101.00 has no tag"


def test_the_only_tag_of_a_floor_hidden():
    """The sheet then says nothing of the type; the building's number must not stand on that."""
    tags = [("D3", x + 10, y) for x, y in ROW]
    other = [("D4", 500, 900)]
    lost = DA.alike([_plan("A", tags, ROW), _plan("B", other, [(300, 300), (490, 900, 40)])])
    assert ("A", "door", "D3") in lost and ("B", "door", "D3") not in lost
    none = DA.alike([_plan("A", tags, ROW), _plan("B", other, [(490, 900, 40)])])
    assert none[("B", "door", "D3")]["left"] == []
    p = P._Plans({"sheets": [{"sheet": s, "levels": [n], "title": True, "part": False, "drawn": {"door D3": []} if s == "A" else {}} for n, s in enumerate("AB", 1)],
                  "unread": [], "levels": []}, [], [], sc.HEALTH, "tag_count_refused", sc.UNLISTED)
    assert p.of_building(["A"], "door", "D3") == "the app could not check sheet B for doors drawn with no tag"
    p.sheets["B"]["drawn"]["door D3"] = []
    assert p.of_building(["A"], "door", "D3") == ""


@pytest.mark.parametrize("layers", [True, False])
def test_one_tag_that_cannot_be_read(layers):
    w = read(floor(blank=[(960, 330)], layers=layers), floor(SECOND, layers=layers))
    assert line(w).minimum and line(w, "").minimum and P.WORDS not in line(w).check + line(w, "").check


def test_one_sheet_of_the_floor_was_not_read():
    w = read(unread=[{"sheet_number": "A-109.00", "sheet_title": FIRST}])
    assert reason(line(w)) == "sheet A-109.00 may show this floor too and was not read"
    assert stands(line(w, "2ND")) and line(w, "").minimum


def test_an_unread_plan_of_no_known_floor_may_be_of_any():
    w = read(unread=[{"sheet_number": "A-109.00", "sheet_title": "FLOOR PLAN"}])
    assert all(line(w, lv).minimum for lv in ("1ST", "2ND", ""))


def test_a_plan_read_beside_them_that_names_no_floor_may_show_any():
    w = read(floor(), floor(SECOND), floor("FLOOR PLAN", at=AT[:4]))
    assert [reason(line(w, lv)) for lv in ("1ST", "2ND")] == ["sheet A-103.00 does not name its floor and may show this one too"] * 2


def test_a_plan_refused_for_its_air_drawing_still_had_its_doors_read():
    def refuse(sheet):
        def put(w):
            first = w.db.plan_records.docs[0]
            w.db.plan_records.docs.append(dict(first, _id="x", sheet_number=sheet, sheet_title="FLOOR PLAN", ordinal=999, label=None, bbox=None, unit=f"sheet:{sheet}", glyph_status="unsupported_unit",
                                               payload={"refusal": "no mechanical partner", "role": "opening", "kind": "opening", "track": "filed", "family": None,
                                                        "pass_key": f"refusal|{sheet}", "emit_version": first["payload"]["emit_version"]}))
        return put
    assert stands(line(read(change=refuse("A-102.00"))))
    assert reason(line(read(change=refuse("A-109.00")))) == "sheet A-109.00 may show this floor too and was not read"


def test_a_sheet_that_shows_a_part_of_the_floor():
    w = read(floor("PROPOSED 1ST FLOOR PLAN - PART A"), floor(SECOND))
    assert reason(line(w)) == "sheet A-101.00 shows a part of the floor" and stands(line(w, "2ND"))


def test_an_unread_plan_of_another_floor_holds_the_building_only():
    w = read(unread=[{"sheet_number": "A-103.00", "sheet_title": "PROPOSED 3RD FLOOR PLAN"}])
    assert stands(line(w)) and stands(line(w, "2ND")) and reason(line(w, "")) == "sheet A-103.00 may show more floors and was not read"


def test_a_floor_of_the_set_with_no_plan_holds_the_building_only():
    w = read(more=[{"sheet_number": "P-103.00", "sheet_title": "3RD FLOOR PLUMBING PLAN", "title_read": SETTLED}])
    assert stands(line(w)) and stands(line(w, "2ND")) and reason(line(w, "")) == "no plan of 3rd floor was read for its doors"


@pytest.mark.parametrize("how,why", [
    ({}, ""),                                                                       # (one drawing of both: lib.plan_sheet_roles.one_roof_drawing)
    ({"viewport_bbox": [0, 0, 500, 500]}, "no plan of bulkhead was read for its doors")])  # (two drawings, and only the roof's was read)
def test_a_plan_of_the_roof_and_its_bulkhead_is_the_plan_of_both(how, why):
    w = read(floor(), floor("ROOF/BULKHEAD FLOOR PLAN"), as_read={"A-102.00": dict(how, sheet_reading={"levels": ["bulkhead", "roof"], "level": "roof"})})
    assert stands(line(w, "")) if not why else reason(line(w, "")) == why


@pytest.mark.parametrize("title,floors", [("PLUMBING - UNDERGROUND PLAN", []), ("CELLAR FLOOR SANITARY PLAN - UNDERGROUND", ["cellar"]), ("BULKHEAD FRAMING PLAN", []),
                                          ("BULKHEAD PLUMBING PLAN", ["bulkhead"]), ("CELLAR FRAMING PLAN", ["cellar"]), ("ROOF FRAMING PLAN", ["roof"]),
                                          ("2ND FLOOR ELEVATION", [])])
def test_which_titles_name_a_floor_with_doors(title, floors):
    from lib.plan_schedule_exact import levels_in
    assert P.floors_named(title, levels_in) == floors


@pytest.mark.parametrize("title", [None, {}, {"status": "conflict", "sources": {}}, {"status": "missing", "sources": {}},
                                   {"status": "single", "sources": {"model": FIRST}}, {"status": "single", "sources": {"caption": [FIRST]}}])
def test_a_title_that_is_not_proven(title):
    w = read(titles={"A-101.00": title})
    assert reason(line(w)) == "the title of sheet A-101.00 is not proven, so its floor is not certain" and stands(line(w, "2ND")) and line(w, "").minimum


def test_a_title_one_source_gives_and_a_plan_of_another_trade_repeats_is_proven():
    single = {"status": "single", "sources": {"model": FIRST}}
    w = read(titles={"A-101.00": single}, more=[{"sheet_number": "M-101.00", "sheet_title": "1ST FLOOR MECHANICAL PLAN", "title_read": SETTLED}])
    assert stands(line(w)) and stands(line(w, ""))


def test_where_the_app_cannot_look_for_doors_with_no_tag_it_says_so():
    w = read(floor(layers=False), floor(SECOND, layers=False), scale=None)
    assert reason(line(w)) == "the app could not check sheet A-101.00 for doors drawn with no tag"


def test_an_outline_that_was_not_learned():
    def unlearned(w):
        for h in w.db.plan_set_health.docs:
            if h["kind"] == sc.HEALTH and h["sheet"] == "A-101.00":
                h["reconciled_families"] = []
    assert reason(line(read(change=unlearned))) == "the app could not check every tag on sheet A-101.00"


def test_without_what_the_pass_proves_nothing_stands():
    def older(w):
        for h in w.db.plan_set_health.docs:
            h.pop(P.FACTS, None)
    assert reason(line(read(change=older))) == TX.ONE_DRAWING_CHECK.split(": ")[1]


@pytest.mark.parametrize("flags", [{"differs": True, "second": "the plan calls 1 door D3, the elevation A-200 D5: 1 door, type not certain, ask the architect"},
                                   {"second": "the app could not match every one of them with the elevations"},
                                   {"second": "the elevations do not show the same number on each floor of this sheet"},
                                   {"alone": False, "waiting": True}, {"alone": False, "doubt": [": a tag may be one more"]}, {"count_basis": "tag_symbol_ocr"}])
def test_a_contradiction_or_any_other_reason_keeps_it_at_least(flags):
    w = read()
    recs = sc._opened([dict(r, record_type="glyph") for r in w.rows] + [dict(h, record_type="set_health") for h in w.health])
    how = dict(check=sc.HEALTH, refused="tag_count_refused", unlisted=sc.UNLISTED)
    on = lambda rs: [r["payload"] for r in rs if r.get("label") == "D3" and r["sheet_number"] == "A-101.00"]      # noqa: E731
    assert all(p.get(P.PLANS) and not p["open"] for p in on(P.settle(recs, **how)))
    recs = [dict(r, payload=dict(r["payload"], **flags)) if r.get("label") == "D3" and r["sheet_number"] == "A-101.00" else r for r in recs]
    after = P.settle(recs, **how)
    assert all(p["open"] and not p.get(P.PLANS) and not p.get(P.PLANS_ANY) for p in on(after))
    assert not any(r["payload"].get(P.PLANS_ANY) for r in after if r.get("label") == "D3")


def test_doors_that_have_no_tag_never_stand_on_the_plans():
    w = read()
    item = {"kind": "tags_counted_from_plans", "class": "elevator", "kind_of": "elevator door", "subject": "Elevator doors", "sheet": "A-101.00", "track": "filed", "count": 2,
            "counted": True, "record_type": "set_health", "open": True, "open_any": True, "alone": True, "alone_any": True}
    recs = [dict(r, record_type="glyph") for r in w.rows] + [dict(h, record_type="set_health") for h in w.health] + [item]
    after = P.settle(recs, check=sc.HEALTH, refused="tag_count_refused", unlisted=sc.UNLISTED)[-1]
    assert after["open"] and after[P.WHY] == after[P.WHY_ANY] == P.NO_TAGS and P.REASON.search("at least this many: " + P.NO_TAGS).group(1) == P.NO_TAGS
    # (a tag that prints a width is a tag: it is not said to have none)
    after = P.settle([*recs[:-1], dict(item, **{"class": "width"}, subject='30"')], check=sc.HEALTH, refused="tag_count_refused", unlisted=sc.UNLISTED)[-1]
    assert after["open"] and after[P.WHY] == "the app could not check every tag on sheet A-101.00"


# ── what is shown ──────────────────────────────────────────────────────────

def _unlisted(**kw):
    """every D3 listed, tagged and read, and three D9 of the same outline on each floor, which the schedule does not list"""
    sheets = [floor(), floor(SECOND)]
    for s in sheets:
        for x in (150, 420, 690):
            s.real("D9", x, 700)
    return read(*sheets, **kw)


def test_a_mark_no_schedule_lists_never_stands_by_itself():
    w = _unlisted()
    assert stands(line(w))
    mine = [ln for ln in w.takeoff.lines if ln.trade == TX.DOORS_WINDOWS and ln.tag.startswith("D9")]
    assert [ln.qty for ln in mine] == [3, 3, 6] and all(reason(ln).startswith(P.NOT_LISTED) for ln in mine), mine
    row = next(r for r in plain.plain(w.takeoff).rows if "D9" in r.what)
    assert not row.checked and not row.on_plans and P.NOT_LISTED in row.checked_text, row
    # (a schedule that lists it is what was missing)
    assert stands(next(ln for ln in _unlisted(listed=("D3", "D9")).takeoff.lines if ln.trade == TX.DOORS_WINDOWS and ln.tag.startswith("D9")))


@pytest.mark.parametrize("kind", ["door", "window"])
def test_a_mark_whose_schedule_was_not_read_never_stands_by_itself(kind):
    w = read()
    item = {"kind": "tags_counted_from_plans", "class": "mark", "kind_of": kind, "subject": "D7", "sheet": "A-101.00", "track": "filed", "count": 3,
            "counted": True, "record_type": "set_health", "open": True, "open_any": True, "alone": True, "alone_any": True}
    recs = [dict(r, record_type="glyph") for r in w.rows] + [dict(h, record_type="set_health") for h in w.health] + [item]
    after = P.settle(recs, check=sc.HEALTH, refused="tag_count_refused", unlisted=sc.UNLISTED)[-1]
    why = f"no {kind} schedule was read"
    assert after["open"] and after["open_any"] and after[P.WHY] == after[P.WHY_ANY] == why
    assert P.REASON.search("at least this many: " + why + "; more").group(1) == why


def test_a_persons_yes_to_a_mark_no_schedule_lists_counts_as_before():
    how = dict(check=sc.HEALTH, refused="tag_count_refused", unlisted=sc.UNLISTED)
    w = _unlisted()
    recs = [dict(h, record_type="set_health") for h in w.health]
    recs += [{"record_type": "set_health", "kind": sc.UNLISTED, "subject": "D9", "sheet": "A-101.00", "track": "filed", "family": "DOOR SCHEDULE", "proven": {"count": 3},
              "open": False, "open_any": False, "exact": "a person looked"}]
    assert P.settle(recs, **how)[-1] == recs[-1]


def test_the_list_the_files_and_an_older_phone_say_it_calmly():
    w = read()
    src = pick.source(w.takeoff)
    row = next(r for r in src.plain.rows if "D3" in r.what)
    assert row.checked and not row.minimum and "at least" not in row.what and row.how_exact == P.WORDS + "."
    shown = next(r for r in pick.view(pick.pick(src, ["doors"] if "doors" in dict(pick.JOBS) else [], []))["rows"] if "D3" in r["what"])
    assert shown["at_least"] is False and shown["checked"] and shown["on_plans"] == P.WORDS + "."
    # a version that does not know `on_plans` cuts `why` at its first full stop with a space behind it, and says once, under "Why many of
    # these are not finished", what three rows give: this one is whole, and each row's own
    assert ". " not in shown["why"] and "found no second drawing" in shown["why"] and "D3" in shown["why"]


def test_the_tally_does_not_call_it_exact():
    said = " ".join(str(x) for x in plain.tallies(pick.source(read().takeoff).plain))
    assert "1 of 1 type counted, on the plans only" in said and "exact" not in said, said


def test_the_files_show_the_number_and_the_line():
    import io
    from openpyxl import load_workbook
    w = read()
    wb = load_workbook(io.BytesIO(w.run(lambda: server.get_project_takeoff_xlsx(PID, None, current_user=USER)).body))
    rows = [[str(c) for c in r if c is not None] for ws in wb for r in ws.iter_rows(values_only=True)]
    mine = [r for r in rows if any("D3" in c for c in r)]
    assert mine and any("18" in r and any(P.WORDS in c for c in r) for r in mine), mine
    assert not any("at least" in c.lower() for r in mine for c in r), mine


def test_a_floor_that_stands_is_shown_so_though_the_building_does_not():
    w = read(floor(bare=[(960, 330)], layers=False), floor(SECOND, layers=False))
    src = pick.source(w.takeoff)
    row = next(r for r in src.plain.rows if "D3" in r.what)
    assert row.minimum and row.minimum_why.endswith("has no tag")
    on = {f: pick._on_floors(row, [f]) for f in ("1", "2")}
    assert on["1"].minimum and not on["2"].minimum and on["2"].checked and on["2"].on_plans


def test_the_chat_says_it_too_and_an_answer_with_the_line_passes():
    from lib import plan_search as S
    w = read()
    recs = w.run(lambda: server._glyph_evidence(PID, "", everything=True))
    book = S.opening_books(recs).tracks["filed"]
    items = dict(S._opening_items(book, next(iter(book.families.values()))))
    assert items["building"] == f"Whole building: type D3 18. {P.WORDS}".replace("type D3", S._type_name("D3"))
    assert all(P.WORDS in t and "at least" not in t for t in items.values())
    ok, bad = S.answer_is_grounded(f"There are 18 D3 doors in the building. {P.WORDS}.", recs, intent="count")
    assert ok, bad


def _states(rows, state):
    """the same rows as mark_open leaves them in one of the three states"""
    for r in rows:
        if r.get("label"):
            r["payload"].update({"open": True, "open_any": True} if state == "at least" else {P.PLANS: True, P.PLANS_ANY: True} if state == "on the plans" else {})
    return rows


@pytest.mark.parametrize("state", ["exact", "on the plans", "at least"])
def test_every_number_of_an_apartment_says_what_its_floor_says(state):
    from tests import test_a_door_is_counted_by_its_tag as W
    from lib import plan_search as S
    book = S.opening_books(W._world(_states(W._second_floor("filed"), state), tracks=("filed",))).tracks["filed"]
    items = [text for fam in book.families.values() for key, text in S._opening_items(book, fam)]
    assert len(items) == 12                                                                  # (doors and windows: four apartments, the floor, the building)
    for text in items:
        figures = re.sub(r"\[[^\]]*\]|^[^:]*: |type \w|\bW\d", "", text)
        assert len(re.findall(r"at least \d+", figures)) == (len(re.findall(r"\d+", figures)) if state == "at least" else 0), text
        assert text.count(P.WORDS) == (1 if state == "on the plans" else 0), text


@pytest.mark.parametrize("floor_open", [False, True])
def test_an_answer_about_an_apartment_is_held_to_its_own_floor(floor_open):
    """the building's number is "at least" for a door of another floor: the apartment's own number stands, and may be said without it"""
    from tests import test_a_door_is_counted_by_its_tag as W
    from lib import plan_search as S
    rows = W._second_floor("filed") + W._first_floor("filed")
    for r in rows:
        r["payload"].update({"open_any": True, "open": floor_open == (r["sheet_number"] == "A-101.00")})
    recs = W._world(rows, tracks=("filed",))
    ok = lambda text: S.answer_is_grounded(text, recs, intent="count")[0]
    assert ok("2C has 3 type F doors.") is ok("The second floor has 10 type F doors.") is not floor_open
    assert ok("2C has at least 3 type F doors.") and ok("There are at least 10 type F doors in the building.")
    assert not ok("There are 10 type F doors in the building.")


@pytest.mark.parametrize("state", ["exact", "on the plans", "at least"])
def test_the_numbers_of_a_set_that_is_not_decided_say_it_too(state):
    """each reading's number, and the one every reading gives"""
    from tests import test_the_system_never_picks_a_set as W
    from lib import plan_search as S
    text = S.render_opening_evidence(W._world(_states(W._filed() + W._a1x(), state)))
    said = [ln for ln in text.split("\n") if "Whole building" in ln]
    least = "at least " if state == "at least" else ""
    assert len(said) == 2 and f"type C {least}1 (the same in every reading)" in said[0] + said[1]
    assert f"type F: {least}10 without the A.1.x plans; {least}20 including the A.1.x plans" in said[0] + said[1]
    assert all((P.WORDS in ln) is (state == "on the plans") for ln in said)


def test_a_question_about_the_set_gives_its_numbers_as_the_takeoff_does():
    """the WhatsApp text of it, and the findings that count the doors of a mark themselves"""
    from lib import plan_schedule_conflicts as conflicts
    from lib import plan_set_questions as asks
    for floors, least, on in (((), False, True), ([(960, 330)], True, False)):
        w = read(floor(blank=floors), floor(SECOND))
        rows = [dict(r, payload=dict(r["payload"], **({asks.ROW_KEY: "q"} if r["sheet_number"] == "A-102.00" else {}))) for r in w.rows]
        one, = [f for f in asks.figures(rows, "q", "filed", w.health) if f["tag"] == "D3"]
        assert (one["without"], one["with"], bool(one.get("least")), bool(one.get("on_plans"))) == (9, 18, least, on)
        said, = asks.change_lines({"figures": [one], "pages": [{}, {}]})
        assert said == ("type D3 doors: ".replace("type D3", asks.type_name("D3")) + ("at least 9 without them, at least 18 with them" if least else "9 without them, 18 with them (counted on the plans)"))
        assert ("D3" in conflicts.counts_of(w.rows, w.health).least) is least


# ── the drawing of a type, learned from its tags ───────────────────────────

def _leaf(x, y, long_=54, thick=3):
    return {"layer": "", "width": .5, "colour": (0, 0, 0), "filled": False, "items": [("re", (x, y, x + thick, y + long_))]}


def _plan(sheet, tags, leaves):
    return {"sheet": sheet, "ppi": 1.5, "drawings": [_leaf(*lf) for lf in leaves], "tags": [{"mark": m, "kind": "door", "x": x, "y": y} for m, x, y in tags]}


ROW = [(100 + 200 * i, 300) for i in range(6)]


def test_a_leaf_with_no_tag_near_it_is_named_only_when_two_pieces_of_the_type_say_so():
    tags = [("D3", x + 10, y) for x, y in ROW]
    one = DA.alike([_plan("A", tags, ROW + [(100, 700)])])
    assert ("A", "door", "D3") not in one                    # (one line of that length may be anything: not clean, and nothing is said)
    two = DA.alike([dict(_plan("A", tags, ROW + [(100, 700)]), drawings=[_leaf(*p) for p in ROW + [(100, 700)]] + [
        dict(_leaf(x, y, 60, 5), colour=(1, 0, 0)) for x, y in ROW + [(100, 700)]])])
    assert len(two[("A", "door", "D3")]["left"]) == 1


def test_a_leaf_beside_another_types_tag_is_no_claim_and_no_all_clear():
    tags = [("D3", x + 10, y) for x, y in ROW] + [("D4", 140, 700)]
    assert ("A", "door", "D3") not in DA.alike([_plan("A", tags, ROW + [(100, 700), (135, 700, 40)])])
    assert DA.alike([_plan("A", tags, ROW + [(135, 700, 40)])])[("A", "door", "D3")]["left"] == []


def test_an_opening_two_tags_stand_at_is_not_proven_for_either():
    tags = [("D3", x + 10, y) for x, y in ROW] + [("D4", x + 20, y) for x, y in ROW]
    assert not DA.alike([_plan("A", tags, ROW)])


def test_a_folding_door_has_two_leaves_a_tag():
    leaves = [q for x, y in ROW for q in ((x, y), (x + 30, y))]
    assert DA.alike([_plan("A", [("D3", x + 10, y) for x, y in ROW], leaves)])[("A", "door", "D3")]["left"] == []


def test_the_legend_every_sheet_repeats_beside_the_plan_is_no_door():
    """it is one by its printed title, not by being on every sheet: a door left without its tag on every floor is, too"""
    far = (100, 1400)
    tags = [("D3", x + 10, y) for x, y in ROW]
    legend = [(80.0, 1350.0, 400.0, 1750.0)]
    both = DA.alike([dict(_plan(s, tags, ROW + [far]), legends=legend) for s in "AB"])
    assert both[("A", "door", "D3")]["left"] == []
    assert ("A", "door", "D3") not in DA.alike([_plan(s, tags, ROW + [far]) for s in "AB"])
    assert ("A", "door", "D3") not in DA.alike([dict(_plan(s, tags, ROW + [far]), legends=legend if s == "B" else []) for s in "AB"])
    assert ("A", "door", "D3") not in DA.alike([_plan("A", tags, ROW + [far]), _plan("B", tags, ROW)])


@pytest.mark.parametrize("text, one", [("DOOR LEGEND", True), ("LEGEND:", True), ("SYMBOLS & LEGENDS", True), ("SEE LEGEND", False), ("AS PER WALL LEGEND ON SHEET A-102", False), ("NOTES", False)])
def test_which_words_are_a_legends_title(text, one):
    class Page:
        directed_word_boxes = [(t, 100.0 + 60 * i, 1300.0, 150.0 + 60 * i, 1310.0, "ltr") for i, t in enumerate(text.split())]
    assert bool(DA.legends_of(Page)) is one and all(x0 <= 100 <= x1 and y0 <= 1400 <= y1 for x0, y0, x1, y1 in DA.legends_of(Page))


@pytest.mark.parametrize("layers", [True, False])
@pytest.mark.parametrize("at", [(1000, 330), (850, 330)])
def test_the_same_door_without_its_tag_on_every_floor_is_no_legend(layers, at):
    w = read(floor(bare=[at], layers=layers), floor(SECOND, bare=[at], layers=layers))
    assert all(line(w, lv).minimum and P.WORDS not in line(w, lv).check for lv in ("1ST", "2ND", ""))


def test_two_sets_with_one_number_are_not_said_to_differ():
    """The filed set's number may be "at least" where the owner's stands on its plans: the figures agree, only how sure they are does not."""
    from tests import test_a_door_is_counted_by_its_tag as W
    from lib import plan_search as S
    filed, own = W._second_floor("filed"), W._second_floor("post_co")
    for r in filed:
        r["payload"].update(open=True, open_any=True)
    for r in own:
        r["payload"].update({P.PLANS: True, P.PLANS_ANY: True})
    text = S.render_opening_evidence(W._world(filed, own))
    said = text.split("SECOND FLOOR PLAN", 1)[1]
    assert "type A at least 2" in said and "type A 2," in said and P.WORDS in said
    assert "THE SETS DIFFER" not in said and "same figures" in said
    other = S.render_opening_evidence(W._world(filed, own[1:]))              # (one number less in the owner's set: they do differ)
    assert "THE SETS DIFFER" in other.split("SECOND FLOOR PLAN", 1)[1]
