"""WHAT IS DRAWN IS NEVER QUIETLY LEFT OUT (review 2026-12-24): a door the app cannot see, a tag drawn larger or in letters nobody
can read, two marks in one tag, a legend's sample, a sum on the sheet, a mark the schedule does not list. Made-up drawings read
by the real pass and asked about through the real routes."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import server  # noqa: E402
from drawn_plan_world import DOORL, PID, TAGL, Sheet, World, held_open  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

ANNO = "A-ANNO-TAGS"
LAYERS = {"layers": (DOORL, TAGL, "AE-DOOR", ANNO), "no layers": ("", "", "", "")}
ALL = sorted(LAYERS)


def row(n=5, kind="hex", door=DOORL, tag=TAGL, mark="D3", x=120, y=150):
    s = Sheet()
    for i in range(n):
        s.real(mark, x + 120 * i, y, kind, door=door, tag=tag)
    return s


def lines(s, layer, *pts):
    return s.line(layer, list(pts), False)


def drawn_d3(s, layer, x, y, k=1.0):
    """D3 in strokes, as a plotter font leaves it"""
    s.line(layer, [(x + a * k, y + b * k) for a, b in ((-4, -3), (-4, 3), (-1, 1), (-1, -1))])
    return lines(s, layer, *[(x + a * k, y + b * k) for a, b in ((1, -3), (4, -2), (2, 0), (4, 2), (1, 3))])


def never_short(w, truth, mark="D3"):
    """the number is not above the truth, and never said as exact while short"""
    got = w.count(mark) or w.count(mark, scope="Building")
    if got[0] == "refused":                             # no number at all, and it says why
        return got
    assert got[0] <= truth and (got[0] == truth or got[1] == "at least"), got
    return got


def yes(q):
    return "yes", "D3" if q.get("marks") else None


# ── an opening the app cannot see ────────────────────────────────────────────────────────────────────────────────────────
def _sliding(s, lay):
    lines(s, lay, (614, 400), (614, 440))
    lines(s, lay, (617, 425), (617, 465))


def _leaf(s, lay):
    lines(s, lay, (614, 400), (614, 440))


def _frame(s, lay):
    s.line(lay, [(614, 400), (620, 400), (620, 440), (614, 440)])


@pytest.mark.parametrize("layer", ["A-WALL", "0", "X-14"])
@pytest.mark.parametrize("opening", [_sliding, _leaf, _frame])
def test_a_tag_in_an_odd_shape_is_asked_whatever_its_door_looks_like(opening, layer):
    s = row()
    opening(s, layer)
    w = World([s.tag("D3", 600, 400, "square", ANNO)]).prepare()
    assert w.count() == (5, "at least") and w.open()
    assert w.settle(yes).count() == (6, "exact")


@pytest.mark.parametrize("off", [20, 40, 60])
def test_a_tag_far_from_its_door_is_asked(off):
    s = row().door("AE-DOOR", 609 + off, 420).tag("D3", 600, 400, "square", ANNO)
    w = World([s]).prepare()
    assert w.count() == (5, "at least") and w.settle(yes).count() == (6, "exact")


def test_a_tag_whose_leader_runs_to_its_door_is_asked():
    s = row().door("AE-DOOR", 700, 520)
    lines(s, ANNO, (609, 400), (690, 480))
    w = World([s.tag("D3", 600, 400, "square", ANNO)]).prepare()
    assert w.count() == (5, "at least") and w.settle(yes).count() == (6, "exact")


@pytest.mark.parametrize("words", ["D3 EXISTING TO REMAIN", "D3 - SEE NOTE 4", "D3 FIRE RATED DOOR"])
def test_a_tag_with_a_remark_is_no_note(words):
    s = row().door("AE-DOOR", 700, 520).text(ANNO, words, 600, 400)
    assert World([s]).prepare().count() == (5, "at least")


@pytest.mark.parametrize("leader", [True, False])
def test_a_mark_inside_a_note_is_one_only_while_no_leader_takes_it_to_a_door(leader):
    s = row().door("AE-DOOR", 700, 600).text(ANNO, "PROVIDE DOOR D3 WITH CLOSER", 600, 400)
    if leader:
        lines(s, ANNO, (640, 404), (690, 548))
    assert World([s]).count() == (5, "at least" if leader else "exact")


# ── a tag drawn larger, or in letters nobody can read ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("kind", ["hex", "rect", "diamond"])
@pytest.mark.parametrize("k", [1.3, 1.5, 1.8])
def test_a_larger_tag_with_its_letters_drawn_is_asked(name, kind, k):
    door, tag, other, anno = LAYERS[name]
    s = row(5, kind, door, tag).door(other, 614, 420).outline(kind, anno, 600, 400, k)
    w = World([drawn_d3(s, anno, 600, 400, max(1.0, k - 0.5))]).prepare()
    assert w.count() == (5, "at least") and w.open()


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("kind,k", [("square", 1.0), ("hex", 1.6), ("hex", 1.0)])
def test_letters_that_come_out_as_signs_are_not_read_as_nothing(name, kind, k):
    door, tag, other, anno = LAYERS[name]
    s = row(5, "hex", door, tag).door(other, 614, 420).outline(kind, anno, 600, 400, k).text(anno, "&%", 600, 400)
    never_short(World([s]).prepare(), 6)


@pytest.mark.parametrize("name", ALL)
def test_an_empty_outline_of_the_tags_own_odd_shape_is_asked_at_any_size(name):
    door, tag, other, _anno = LAYERS[name]
    never_short(World([row(5, "hex", door, tag).door(other, 614, 420).outline("hex", tag, 600, 400, 1.6)]).prepare(), 6)


def test_an_empty_box_on_a_tag_layer_is_asked_only_at_a_door_with_no_tag_of_its_own():
    assert World([row().door("AE-DOOR", 614, 420).outline("square", ANNO, 600, 400)]).prepare().count() == (5, "at least")
    assert World([row().outline("square", ANNO, 150, 190)]).prepare().count() == (5, "exact")
    assert World([row().outline("square", ANNO, 900, 600)]).prepare().count() == (5, "exact")


def test_a_mark_set_in_two_pieces_too_far_apart_to_join_is_asked():
    s = row().door("AE-DOOR", 614, 420).outline("rect", ANNO, 600, 400, 1.9).text(ANNO, "D", 591, 400, 5).text(ANNO, "3", 609, 400, 5)
    never_short(World([s]).prepare(), 6)


# ── one text that names a mark in another way ────────────────────────────────────────────────────────────────────────────
SAID = {"D3-D4": ["D3", "D4"], "D3;D4": ["D3", "D4"], "D3|D4": ["D3", "D4"], "D3D4": ["D3", "D4"], "2D3": ["D3"], "3/D3": ["D3"],
        "D3PR": ["D3"], "D3-FR": ["D3"], "D3.1": ["D3"], "D-3": ["D3"], "D03": ["D3"]}


@pytest.mark.parametrize("words", sorted(SAID))
@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("kind,k", [("hex", 1.0), ("hex", 1.6), ("square", 1.0)])
def test_a_text_that_holds_a_mark_never_leaves_its_count_short_and_exact(words, name, kind, k):
    door, tag, other, anno = LAYERS[name]
    s = row(5, "hex", door, tag).door(other, 614, 420).outline(kind, tag if kind == "hex" else anno, 600, 400, k)
    w = World([s.real("D4", 900, 150, door=door, tag=tag).text(tag, words, 600, 400, 4.5)])
    for m in SAID[words]:
        assert w.count(m) == ({"D3": 5, "D4": 1}[m], "at least"), (m, w.count(m))


@pytest.mark.parametrize("words", ["D3-D4", "D-3", "D3;D4"])
def test_a_person_says_yes_and_each_mark_it_names_is_counted(words):
    s = row().door(DOORL, 614, 420).outline("hex", TAGL, 600, 400, 1.6).text(TAGL, words, 600, 400).real("D4", 900, 150)
    w = World([s]).prepare().settle(yes)
    assert w.count() == (6, "exact") and w.count("D4") == (1 + ("D4" in words), "exact")


def test_what_names_no_mark_of_the_schedule_opens_nothing():
    family = {"D3": "DOOR", "D4": "DOOR", "W1": "WINDOW", "A": "INTERIOR DOOR", "101": "ROOM DOOR"}
    for t in ("D31", "D13", "AD3", "WD3", "A-101", "A101", "101", "1010", "D3A", "D9", "D3E", "DETAIL", "3'-0\"", "R-13", "W10X12", "2X4", "D3'-0\"", "D4\""):
        assert op.compound_marks(t, family) == [], t


@pytest.mark.parametrize("name", ALL)
def test_wall_types_spelled_with_a_dash_are_a_series_of_their_own_and_open_nothing(name):
    """windows W1, W2 in one shape; wall types W-1 .. W-3 in another, on every floor of a real set"""
    _door, tag, _other, anno = LAYERS[name]
    s = row(5, "hex", *LAYERS[name][:2])
    for i in range(4):
        s.outline("square", anno, 150 + 150 * i, 400).text(anno, "D-3", 150 + 150 * i, 400, 4.5)
    assert World([s.outline("square", anno, 900, 400).text(anno, "D-8", 900, 400, 4.5)]).prepare().count() == (5, "exact")


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("n", [1, 4])
def test_our_own_tags_spelled_with_a_dash_are_asked_however_many_there_are(name, n):
    door, tag, other, _anno = LAYERS[name]
    s = row(5, "hex", door, tag)
    for i in range(n):
        s.door(other, 164 + 150 * i, 420).outline("hex", tag, 150 + 150 * i, 400).text(tag, "D-3", 150 + 150 * i, 400, 4.5)
    assert World([s]).prepare().count() == (5, "at least")


@pytest.mark.parametrize("name", ALL)
def test_another_spelling_inside_a_sentence_is_no_tag_but_one_that_starts_a_line_is_asked(name):
    """a real sheet's code notes: "GROUP F-1 OR S-1 HIGH-PILED STORAGE" beside doors F1"""
    door, tag, _other, anno = LAYERS[name]
    assert World([row(5, "hex", door, tag).text(anno, "GROUP D-3 OR S-1 STORAGE", 700, 600)]).prepare().count() == (5, "exact")
    assert World([row(5, "hex", door, tag).text(anno, "D-3 EXISTING TO REMAIN", 700, 600)]).prepare().count() == (5, "at least")


def test_a_letter_beside_a_size_names_no_mark():
    family = {"D36": "DOOR", "D3": "DOOR"}
    assert op.unlisted_in("D2'-4\"", family) == [] and op.unlisted_in("(2)D9", family) == ["D9"]


# ── a legend's sample ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("words,dx", [("INDICATES DOOR TYPE", 70), ("= DOOR TYPE", 50), ("- DOOR TAG", 50), ("TYPICAL DOOR TAG", 60),
                                      ("DOOR TAG:", -45), ("REFER TO DOOR SCHEDULE", 75), ("DOOR SYMBOL", 50)])
@pytest.mark.parametrize("name", ALL)
def test_a_legend_sample_is_no_door_however_its_line_says_it(words, dx, name):
    door, tag, _other, anno = LAYERS[name]
    s = row(5, "hex", door, tag).tag("D3", 900, 600, "hex", tag).text(anno, words, 900 + dx, 600).text(anno, "SYMBOL LEGEND", 900, 570)
    w = World([s]).prepare()
    assert w.count()[0] == 5, "the sample was counted as a door"
    if w.count()[1] == "at least" and w.open():
        w.settle(lambda q: (next(b for b, v in q["verdicts"].items() if v == psq.V_NOT_TAG), None) if q["kind"] != "complete" else ("yes", None))
        assert w.count() == (5, "exact")


@pytest.mark.parametrize("name", ALL)
def test_words_like_a_legends_beside_a_real_door_take_nothing_away(name):
    door, tag, _other, anno = LAYERS[name]
    s = row(5, "hex", door, tag).real("D3", 600, 400, door=door, tag=tag).text(anno, "SEE DOOR SCHEDULE", 655, 400)
    assert World([s]).count() == (6, "exact")


# ── a sum on the sheet ───────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("words", ["D3: 60 X 60 = 25 SF", "D3 3'-0\" X 7'-0\" = 21 SF", "D3: 5 X 21.5 = 107.5 SF"])
def test_a_sum_that_starts_with_a_mark_is_no_tag_and_is_listed(name, words):
    door, tag, _other, anno = LAYERS[name]
    w = World([row(5, "hex", door, tag).text(anno, words, 800, 600)]).prepare()
    assert w.count() == (5, "exact") and not w.open()
    assert [r for r in w.sheet() if r[3] == "D3" and "sum" in r[4]], w.sheet()


@pytest.mark.parametrize("name", ALL)
def test_a_tag_with_its_size_is_no_sum(name):
    door, tag, _other, anno = LAYERS[name]
    w = World([row(5, "hex", door, tag).door(door, 814, 620).text(anno, "D3 36 X 84", 800, 600)])
    assert w.count() == (5, "at least")
    w = World([row(5, "hex", door, tag).door(door, 814, 620).outline("hex", tag, 800, 600, 1.0).text(tag, "D3", 800, 600).text(anno, "36 X 84 = 21 SF", 845, 600)])
    assert w.count()[0] == 6 or w.count()[1] == "at least"


# ── a mark no schedule lists, counted from the plans ─────────────────────────────────────────────────────────────────────
def unlisted(name, n=4):
    door, tag, _other, _anno = LAYERS[name]
    s = row(5, "hex", door, tag)
    for i in range(n):
        s.real("D9", 120 + 120 * i, 300, door=door, tag=tag)
    return s


def d9(w, scope="Building"):
    """[(number, "exact" | "at least", why)] of every line that is about D9"""
    t = w.run(lambda: server._takeoff_for(PID))[0]
    return [(ln.qty, "at least" if held_open(ln) else "exact", ln.check or ln.reason) for ln in t.lines + t.refused
            if "D9" in ln.tag and (ln.scope == scope or ln.qty is None)]


@pytest.mark.parametrize("name", ALL)
def test_a_mark_the_schedule_does_not_list_is_exact_only_while_nothing_is_in_doubt(name):
    (n, how, _why), = d9(World([unlisted(name)]))
    assert (n, how) == (4, "exact")


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("words", ["D3/D9", "(2)D9", "D9-FR"])
@pytest.mark.parametrize("k", [1.0, 1.6])
def test_a_tag_that_names_it_with_something_else_leaves_its_number_open(name, words, k):
    _door, tag, other, _anno = LAYERS[name]
    w = World([unlisted(name).door(other, 614, 420).outline("hex", tag, 600, 400, k).text(tag, words, 600, 400, 4.5)])
    (n, how, why), = d9(w)                                                       # one line: never a type of its own
    assert (n, how) == (4, "at least") and words in why, (n, how, why)


@pytest.mark.parametrize("name", ALL)
def test_one_empty_outline_does_not_take_the_read_tags_away_and_its_answer_finishes_the_count(name):
    """on a sheet with layers the whole floor was refused for it, also after a person had named it"""
    _door, tag, other, _anno = LAYERS[name]
    w = World([unlisted(name).door(other, 614, 420).outline("hex", tag, 600, 400)]).prepare()
    assert w.count("D3") == (5, "at least") and d9(w)[0][:2] == (4, "at least")
    w.settle(lambda q: ("yes", "D3" if q.get("marks") else None))
    assert w.count("D3") == (6, "exact") and w.count("D3", scope="Building") == (6, "exact") and d9(w)[0][:2] == (4, "exact")


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("what", ["letters", "no tag"])
def test_what_is_open_on_the_sheet_is_open_for_it_too(name, what):
    door, _tag, other, anno = LAYERS[name]
    s = unlisted(name)
    if what == "letters":
        drawn_d3(s.door(other, 614, 420).outline("square", anno, 600, 400), anno, 600, 400)
    else:
        s.door(door, 614, 420)
    (n, how, why), = d9(World([s]))
    if what == "no tag" and name == "no layers":                                 # a drawing with no layers does not say what a door is
        return
    assert (n, how) == (4, "at least"), (n, how, why)


@pytest.mark.parametrize("second", [False, True])
def test_a_person_can_name_an_outline_a_mark_the_schedule_does_not_list(second):
    """also on a floor where the app read none: its count is that floor's, with who said it"""
    s = unlisted("no layers")
    t = Sheet("PROPOSED 2ND FLOOR PLAN").real("D3", 120, 150, door="", tag="").real("D3", 240, 150, door="", tag="").real("D3", 360, 150, door="", tag="")
    drawn_d3((t if second else s).door("", 614, 420).outline("hex", "", 600, 400), "", 600, 400)
    w = World([s, t]).prepare()
    assert d9(w)[0][:2] == (4, "at least")
    q = next(q for q in w.open() if q.get("marks"))
    assert q["marks"][-1] == "D9" or "D9" in q["marks"]
    w.settle(lambda q: ("yes", "D9" if q.get("marks") else None))
    (n, how, why), = d9(w)
    assert (n, how) == (5, "exact") and "named by Pat Doe" in why, (n, how, why)
    assert w.count("D9") is None and w.count("D3", level="1ST") == (5, "exact")
    w.read()
    w.prepare()
    assert d9(w)[0][:2] == (5, "exact") and not w.open()


def test_a_tag_tapped_and_named_what_the_app_counted_already_is_counted_once():
    w = World([unlisted("no layers")]).prepare()
    from lib import plan_sheet_check as sc
    item = next(dict(h, record_type="set_health") for h in w.health if h["kind"] == sc.UNLISTED)
    doc = {"sheet_number": item["sheet"], "track": "filed", "marks": {"D9": "DOOR SCHEDULE"}, "unlisted": ["D9"]}
    said = lambda x, y: {"x": x, "y": y, "answer": "yes", "mark": "D9", "answered_by_name": "Pat Doe", "tapped": True}
    assert sc._more_unlisted([item], doc, "D9", [said(122.0, 301.0)])[0]["proven"]["count"] == 4
    assert sc._more_unlisted([item], doc, "D9", [said(700.0, 500.0)])[0]["proven"]["count"] == 5


# ── a door drawn with no tag: the reason is the true one, and it is on the list ──────────────────────────────────────────
def test_what_is_drawn_with_no_tag_is_named_with_its_sheet_and_listed_under_not_checked():
    from lib import plan_takeoff_plain as plain
    w = World([row(), Sheet("PROPOSED 2ND FLOOR PLAN").real("D3", 200, 200).real("D3", 400, 200).door(DOORL, 700, 600).door(DOORL, 900, 600)])
    p = plain.plain(w.run(lambda: server._takeoff_for(PID))[0])
    r = next(r for r in p.rows if "D3" in r.what)
    assert r.minimum and r.minimum_why == "At least this many - 2 are drawn in this set with no tag the app can read (sheet A-102.00)"
    n, = [n for n in p.not_checked if "no tag" in n.what]
    assert (n.count, n.noun) == (1, ("sheet", "sheets")) and n.what.startswith("2 doors have no tag and are not in this count") \
        and n.what.endswith("(sheet A-102.00)"), n
    assert "there are none on that floor" not in plain.BY_FLOOR_INTRO
    assert not [n for n in plain.plain(World([row(5)]).run(lambda: server._takeoff_for(PID))[0]).not_checked if "no tag the app" in n.what or "have no tag" in n.what or "has no tag" in n.what]
