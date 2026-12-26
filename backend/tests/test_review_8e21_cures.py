"""THE LAST LOOK AT 8e2154a2 (review 2026-12-25): a second drawing whose scale is printed without the word, an unlisted tag that was
printed another way (a letter in front, no outline, another outline), a schedule that lists the tag with others in one row, a note
beside a tag that says it stands for several, a floor look about the wrong kind of tag or with circles that count nothing, a floor
nobody looks at, one page in two sets of which one does not know the mark. Made-up drawings only, through the real pass and the real
routes (the repo is public)."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import server  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139d_answers_hold as H  # noqa: E402
import test_review_1139e_answers as E  # noqa: E402
import drawn_plan_world as D  # noqa: E402
from drawn_plan_world import DOORL, GLZ, TAGL, WTAG, Sheet, World, schedule  # noqa: E402
from lib import plan_lookalikes as la  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

LAYERS = {"layers": (DOORL, TAGL, GLZ, WTAG), "no layers": ("", "", "", "")}
ALL = sorted(LAYERS)


def plan(layer, marks=("D05", "D06"), odd=(), n=4, kind="rect", title=None):
    """`n` of each mark, and one of each `odd` tag, each at its own door"""
    d, t = LAYERS[layer][:2]
    s = Sheet(title) if title else Sheet()
    for j, m in enumerate(marks):
        for i in range(n):
            s.real(m, 120 + 120 * i, 150 + 130 * j, kind, door=d, tag=t)
    for i, m in enumerate(odd):
        s.real(m, 640 + 120 * i, 540, kind, door=d, tag=t)
    return s


def world(s, *more):
    return World([s], [schedule("DOOR", ["D05", "D06"]), *more]).prepare()


def takeoff(w):
    return w.run(lambda: server._takeoff_for(D.PID))[0]


def total(w, mark):
    return w.count(mark, scope="Building")


def why(w, mark):
    return next((ln.check for ln in takeoff(w).lines if ln.tag.replace("Type ", "") == mark and ln.scope == "Building"), "")


def plainly(w, mark):
    t = takeoff(w)
    p = PL.plain(t, t.height)
    return " ".join(str(r) for r in p.rows if mark in str(r)).replace("\\", "")


# ── a second drawing of one room, whatever way its scale is printed ────────────────────────────
@pytest.mark.parametrize("title,scale", [
    ("ENLARGED BATHROOM", "1/2\" = 1'-0\""), ("KITCHEN", "N.T.S."), ("BATHROOM", "NTS"), ("BATHROOM", "SC. 1/2\" = 1'-0\""),
    ("BATHROOM", "1 1/2\" = 1'-0\""), ("2/A-501", "SCALE: 1/2\" = 1'-0\""), ("ENLARGED BATH PLAN", None), ("FRONT ELEVATION", None), ("ENLARGED BATHROOM", None)])
@pytest.mark.parametrize("layer", ALL)
def test_a_second_drawing_is_known_by_its_title_and_any_scale(layer, title, scale):
    d, t = LAYERS[layer][:2]
    s = plan(layer)
    s.text("", "1ST FLOOR PLAN", 300, 440, 9).text("", "SCALE: 1/4\" = 1'-0\"", 300, 452, 6)
    s.real("D05", 1000, 560, "rect", door=d, tag=t).text("", title, 1000, 640, 9)
    if scale:
        s.text("", scale, 1000, 652, 6)
    w = world(s)
    assert w.count("D05") == (5, "at least"), "the same door drawn twice is counted twice, as exact"
    assert "unless some are drawn twice" in why(w, "D05") and w.count("D06") == (4, "exact")


@pytest.mark.parametrize("line,is_scale", [
    ("1/2\" = 1'-0\"", True), ("1/4\"=1'-0\"", True), ("SC. 1\" = 20'", True), ("N.T.S.", True), ("SCALE N.T.S.", True), ("3/4\" = 1 FT", True),
    ("3'-0\" x 7'-0\"", False), ("R = 5'-0\"", False), ("X = 12\"", False), ("1/2\" GYP. BD.", False), ("NTSB 4", False)])
def test_which_lines_are_nothing_but_a_scale(line, is_scale):
    assert bool(la._SCALE_LINE.fullmatch(line)) == is_scale


@pytest.mark.parametrize("title,own", [("1ST FLOOR", True), ("5TH, 6TH, 7TH FLOOR", True), ("ROOF", True), ("PROPOSED 2ND FLOOR PLAN", True),
                                       ("1ST FLOOR BATH", False), ("ENLARGED BATHROOM", False), ("ELEVATOR BULKHEAD", False)])
def test_a_title_that_only_says_a_floor_is_the_sheet_s_own_plan(title, own):
    assert la._own_plan(title) == own


@pytest.mark.parametrize("layer", ALL)
def test_a_plan_titled_by_its_floor_alone_over_a_bare_scale_stays_exact(layer):
    s = plan(layer).text("", "1ST FLOOR", 1200, 700, 9).text("", "1/4\" = 1'-0\"", 1200, 712, 6)
    s.real("W9", 1150, 560, "rect", door=LAYERS[layer][0], tag=LAYERS[layer][1])
    w = World([s], [schedule("DOOR", ["D05", "D06", "W9"])]).prepare()
    assert [w.count(m)[1] for m in ("D05", "D06")] == ["exact"] * 2 and "drawn twice" not in why(w, "W9")


# ── an unlisted tag that may be a listed mark ──────────────────────────────────────────────────
@pytest.mark.parametrize("big", [1.3, 1.6])
@pytest.mark.parametrize("text", ["ED05", "XD05", "ND05", "ED5", "DO5"])
@pytest.mark.parametrize("layer", ALL)
def test_a_letter_in_front_or_an_o_for_a_nought_leaves_the_mark_at_least(layer, text, big):
    d, t = LAYERS[layer][:2]
    s = plan(layer).door(d, 654, 560).outline("rect", t, 640, 540, big)
    s.text(t, text, 640, 540)
    w = world(s)
    assert w.count("D05") == (4, "at least"), f"{text} may be a D05, and nothing says so"
    assert f"{text} is printed on the plan and is not in the schedule: it may be a D05" in why(w, "D05")


@pytest.mark.parametrize("text,listed,want", [
    ("ED05", "D05", ["D05"]), ("ED5", "D05", ["D05"]), ("ED-2", "D2 D3", ["D2"]), ("EXD05", "D05", ["D05"]), ("EW1", "W1", ["W1"]), ("DO5", "D05", ["D05"]),
    ("D1O", "D10", ["D10"]), ("D05", "ED05", ["ED05"]), ("SD05", "D05", []), ("FD2", "D2", []), ("RD1", "D1", []), ("ED2", "D2 ED1", []), ("E5", "5", []),
    ("DO", "D0", [])])
def test_which_letters_in_front_mean_the_same_mark(text, listed, want):
    assert op.relatives_of(text, {m: "S" for m in listed.split()}) == want


def test_an_existing_door_in_a_tag_of_the_usual_size_still_ends_exact():
    w = world(plan("layers", odd=("ED05",)))
    w.settle(lambda q: ("yes", "D05") if q["kind"] != "complete" else ("yes", None))
    assert w.count("D05") == (5, "exact")


@pytest.mark.parametrize("shape", [None, "hex", "diamond"])
@pytest.mark.parametrize("layer", ALL)
def test_an_unlisted_tag_with_no_outline_or_another_one_is_not_passed_over(layer, shape):
    d, t = LAYERS[layer][:2]
    s = plan(layer).door(d, 654, 560)
    if shape:
        s.outline(shape, t, 640, 540, 1.6)
    s.text(t, "D05E", 640, 540)
    w = world(s)
    assert w.count("D05") == (4, "at least") and "D05E is printed on the plan" in why(w, "D05")


def test_a_layered_sheet_that_prints_only_the_tag_says_so_too():
    s2 = plan("layers", ("D06",), title="PROPOSED 2ND FLOOR PLAN").text(TAGL, "D05E", 640, 540)
    w = World([plan("layers"), s2], [schedule("DOOR", ["D05", "D06"])]).prepare()
    assert total(w, "D05") == (4, "at least")


@pytest.mark.parametrize("layer", ALL)
def test_a_note_or_another_kind_of_tag_is_no_such_door(layer):
    s = plan(layer).text("", "12. DOOR D05E IS EXISTING TO REMAIN.", 700, 540)
    for i, m in enumerate(("D21", "D22", "D05A")):            # a series of its own, in an outline of its own
        s.outline("hex", "", 600 + 60 * i, 700, 1.3).text("", m, 600 + 60 * i, 700)
    assert world(s).count("D05") == (4, "exact")


# ── a schedule that does list the tag ──────────────────────────────────────────────────────────
def _second(cells, columns=("MARK", "SIZE", "MATERIAL")):
    return {"name": "EXISTING DOOR SCHEDULE", "columns": list(columns), "rows": [[c, "3'-0\" x 7'-0\"", "HM"] for c in cells], "tier": "text_layer",
            "sheet_number": "A-602.00"}


@pytest.mark.parametrize("cell", ["D08/D05E", "D05A-D05F", "D05A THRU D05F", "D08, D05E & D09"])
@pytest.mark.parametrize("layer", ALL)
def test_a_tag_listed_with_others_in_one_row_is_in_the_schedule(layer, cell):
    w = world(plan(layer, odd=("D05E",)), _second([cell, "D07"]))
    assert w.count("D05") == (4, "exact"), "D05E is in a schedule: it is no D05"
    t = takeoff(w)
    said = " ".join(str(ln) for ln in list(t.lines) + list(t.refused) if ln.tag.startswith("D05E"))
    assert "not in the" not in said.lower() and f'only together with others ("{cell}")' in said, said
    assert "not in the" not in plainly(w, "D05E").lower()


@pytest.mark.parametrize("layer", ALL)
def test_a_schedule_that_could_not_be_read_is_not_said_to_lack_the_tag(layer):
    w = world(plan(layer, odd=("D05E",)), _second(["D05E LOBBY", "D07E HALL"], ("LOCATION", "SIZE", "MATERIAL")))
    assert w.count("D05") == (4, "at least")
    want = "D05E is printed on the plan, and the app could not read the marks of the EXISTING DOOR SCHEDULE: it may be a D05"
    assert want in why(w, "D05") and "D05E is printed on the plan, and the app could not read" in plainly(w, "D05")
    t = takeoff(w)
    assert "not in the" not in " ".join(str(ln) for ln in list(t.lines) + list(t.refused)).lower()


def test_a_window_schedule_that_could_not_be_read_says_nothing_of_a_door_tag():
    w = world(plan("layers", odd=("D05E",)), dict(_second(["LOBBY", "HALL"], ("LOCATION", "SIZE", "MATERIAL")), name="WINDOW SCHEDULE"))
    assert "D05E is printed on the plan and is not in the schedule: it may be a D05" in why(w, "D05")


@pytest.mark.parametrize("cell,marks", [
    ("D08/D05E", ["D08", "D05E"]), ("D1, D2 & D3", ["D1", "D2", "D3"]), ("D05A-D05C", ["D05A", "D05B", "D05C"]), ("D05A-C", ["D05A", "D05B", "D05C"]),
    ("D1 THRU D4", ["D1", "D2", "D3", "D4"]), ("D01-D03", ["D01", "D02", "D03"]), ("LOBBY", []), ("3'-0\" x 7'-0\"", []), ("D5-D1", []), ("", [])])
def test_the_marks_one_cell_names(cell, marks):
    assert op.marks_written(cell) == marks


# ── a note beside a tag ────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("note", ["(2)", "x2", "TYP. OF 2", "(PAIR)", "QTY: 2", "2 REQ'D"])
@pytest.mark.parametrize("beside", [False, True])
@pytest.mark.parametrize("layer", ALL)
def test_a_note_beside_a_tag_that_says_two_is_not_passed_over(layer, beside, note):
    s = plan(layer, odd=("D05",)).text(LAYERS[layer][1], note, 640 + (16 + 1.4 * len(note) if beside else 0), 540 if beside else 554, 5)
    w = world(s)
    assert w.count("D05") == (5, "at least") and w.count("D06") == (4, "exact")
    assert f'"{note.upper()}"' in why(w, "D05") and note.upper() in plainly(w, "D05")


@pytest.mark.parametrize("layer", ALL)
def test_the_note_is_seen_under_a_tag_whose_outline_is_drawn_in_pieces(layer):
    d, t = LAYERS[layer][:2]
    s = plan(layer).door(d, 660, 560)
    for pts in ([(620, 530), (660, 530)], [(620, 550), (660, 550)], [(620, 530), (620, 550)], [(660, 530), (660, 550)]):
        s.line(t, pts, close=False)
    w = world(s.text(t, "D05", 640, 540).text(t, "(2)", 640, 556, 5))
    assert w.count("D05")[1] != "exact" and '"(2)"' in why(w, "D05")


@pytest.mark.parametrize("note", ["TYP.", "(E)", "A-501", "2ND FL.", "20 MIN"])
def test_another_note_beside_a_tag_changes_nothing(note):
    s = plan("layers", odd=("D05",)).text(TAGL, note, 640, 554, 5)
    assert world(s).count("D05") == (5, "exact")


@pytest.mark.parametrize("note", ["3RD FL. ONLY", "(2ND FLR)"])
@pytest.mark.parametrize("layer", ALL)
def test_a_tag_for_one_floor_of_a_typical_sheet_is_not_an_exact_two(layer, note):
    s = plan(layer, odd=("D05",), title="PROPOSED 2ND & 3RD FLOOR PLAN").text(LAYERS[layer][1], note, 640, 554, 5)
    w = world(s)
    assert total(w, "D05") == (5, "at least") and "not on every floor" in why(w, "D05"), (total(w, "D05"), why(w, "D05"))
    assert total(w, "D06") == (4, "exact")


# ── the look at a floor asks about what is counted, and circles only what is counted ───────────
def _table(kind, cells):
    return {"name": f"{kind} SCHEDULE", "columns": ["MARK", "SIZE", "MATERIAL"], "rows": [[c, "3'-0\" x 5'-0\"", "WOOD"] for c in cells],
            "tier": "text_layer", "sheet_number": "A-601.00"}


@pytest.mark.parametrize("kind", ["DOOR", "WINDOW"])
@pytest.mark.parametrize("layer", ALL)
def test_a_door_schedule_that_lists_a_window_asks_about_both(layer, kind):
    d, t, g, wt = LAYERS[layer]
    s = Sheet()
    for i in range(2):
        s.real("D1", 150 + 130 * i, 150, "rect", door=d, tag=t)
    s.real("W1", 150, 320, "hex", door=g, tag=wt)
    w = World([s], [_table(kind, ["D1", "W1"])]).prepare()
    for _ in range(4):
        q = w.open()[0]
        if q["kind"] == "complete":
            break
        w.answer(q, q["verdicts"]["yes"])
    assert q["question"] == "Are all the door and window tags on this floor circled?" and "does not count" not in q["help"]


@pytest.mark.parametrize("fam,marks,uncounted,kind", [
    ("DOOR SCHEDULE", ["D-1", "D2"], [], "door"), ("DOOR SCHEDULE", ["D1", "W1"], [], None), ("DOOR SCHEDULE", ["D1", "W1"], ["window"], None),
    ("WINDOW SCHEDULE", ["A", "B"], ["door"], "window"), ("WINDOW SCHEDULE", ["A", "B"], [], None), ("WINDOW SCHEDULE", ["A", "D1"], ["door"], None),
    ("OPENINGS", ["D1"], [], None)])
def test_when_a_floor_look_is_about_one_kind(fam, marks, uncounted, kind):
    check = {"track": "filed", "sheet_number": "A-101", "marks": {m: fam for m in marks}}
    item = {"kind": sc.HEALTH, "track": "filed", "sheet": "A-101", "kinds_not_counted": uncounted}
    assert sc.one_kind_counted([check], [item]) == kind


def test_a_circle_is_drawn_only_where_a_tag_is_counted():
    """the question about D36 is over (the next reading reads it alone) and one of the tags it showed is not read any more"""
    w = H.World({(2, "D36"): (9, 10)}, extra=[H.item()]).prepare()
    old = [((r["box"][0] + r["box"][2]) / 2, (r["box"][1] + r["box"][3]) / 2) for g in w.groups() for r in g["read_symbols"]]
    assert len(old) == 9
    w.ref, w.extra = {}, [H.item(more=[{"x": x, "y": y, "mark": "D36", "noun": "door"} for x, y in old[:8]])]
    w.rows(8)
    w.prepare()
    check = next(c for c in w.db[sc.COLLECTION].docs)
    counted, _ = Q.floor_marks(*w.run(lambda: server._floor_parts(T.PID, check)))
    assert not [c for c in counted if abs(c[0] - old[8][0]) < 6 and abs(c[1] - old[8][1]) < 6], "a tag nobody counts has a circle"
    assert len(counted) == len(check["reads"])


@pytest.mark.parametrize("layer", ALL)
def test_a_floor_where_no_window_was_read_is_looked_at_when_window_tags_are_not_known(layer):
    """W1's tag is known from one read alone: nothing says the 1st floor's is not there, unread"""
    d, t, g, wt = LAYERS[layer]
    first, second = Sheet(), Sheet("PROPOSED 2ND FLOOR PLAN")
    for s in (first, second):
        for i in range(4):
            s.real("D1", 200 + 130 * i, 560, "rect", door=d, tag=t)
    second.real("W1", 150, 150, "hex", door=g, tag=wt)
    w = World([first, second], [_table("DOOR", ["D1"]), _table("WINDOW", ["W1"])]).prepare()
    looks = [q for q in w.open() if q["kind"].startswith("complete")]
    assert len(looks) == 1 and len(looks[0].get("members") or [1]) == 2, "one look, both floors"
    w.settle(lambda q: ("yes", None))
    assert total(w, "W1") == (1, "exact") and total(w, "D1") == (8, "exact")
    assert not w.open()


# ── one page in two sets, and a mark only one of them knows ────────────────────────────────────
def _two(first, later):
    w = E.TwoSets(True, {}, [H.item([H.SPOT])])
    w.extra = []
    marks = {t: T.FAMILY for t in T.TAGS}
    reads = [{"x": x, "y": y, "mark": "F1", "noun": "door"} for x, y in ((100.0, 100.0), (2000.0, 1400.0))]
    for track, un in (("filed", first), ("post_co", later)):
        w.extra.append(sc.health_item(T.FLOORS[2][0], track, T.FLOORS[2][1], [dict(H.SPOT)], reads, marks, (T.FAMILY,), {}, (),
                                      unlisted={u: T.FAMILY for u in un}))
    return w.prepare()


def _checks(w):
    ev = w.run(lambda: server._glyph_evidence(T.PID, "", everything=True))
    return {str(r["track"]): (r.get("open"), r.get("unlooked")) for r in ev if r.get("kind") == sc.HEALTH}


@pytest.mark.parametrize("first,later", [(["D9"], []), ([], ["D9"]), (["D9"], ["D9"])])
def test_a_mark_only_one_set_knows_settles_the_place_in_both(first, later):
    w = _two(first, later)
    for _ in range(8):
        qs = w.open()
        if not qs:
            break
        q = next((q for q in qs if "D9" in (q.get("marks") or [])), qs[0])
        if q["kind"].startswith("complete"):
            w.say(q, "yes")
        elif "D9" in q["marks"]:
            w.say(q, "yes", mark="D9")
        else:
            w.say(q, "not_sure")
    assert not w.open()
    assert _checks(w) == {"filed": (0, False), "post_co": (0, False)}, "a set waits for an answer nobody can give"
    ev = w.run(lambda: server._glyph_evidence(T.PID, "", everything=True))
    assert sorted((r["track"], r["proven"]["count"]) for r in ev if r.get("kind") == sc.UNLISTED and r["subject"] == "D9") == [("filed", 1), ("post_co", 1)]


def test_a_place_named_a_mark_no_list_has_any_more_can_be_answered():
    w = _two(["D9"], ["D9"])
    w.say(next(q for q in w.open() if "D9" in (q.get("marks") or [])), "yes", mark="D9")
    for h in w.extra:
        h["marks"] = {m: f for m, f in h["marks"].items() if m != "D9"}
        h["unlisted"] = []
    w.prepare()
    qs = [q for q in w.open() if q["kind"] == "spot"]
    assert qs and all(q["answer"] is None for q in qs), "it is waiting, and shown as answered"
    for _ in range(3):
        for q in [q for q in w.open() if q["kind"] == "spot"][:1]:
            w.say(q, "yes", mark="F1")
    assert not [q for q in w.open() if q["kind"] == "spot"]
