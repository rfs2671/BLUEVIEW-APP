"""THE LAST LOOK AT 4ec74acb (review 2026-12-24): a lettered tag with something joined to its letter, one tag that stands for
several, a second drawing whose title is on no list, a legend's sample without the word DOOR beside it, a schedule that writes its
marks more than one way, floors that no sheet names, a door a person named beside one the app reads later. Made-up drawings only,
read by the real pass and asked about through the real routes (the repo is public)."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from unittest.mock import patch  # noqa: E402

import server  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139d_answers_hold as H  # noqa: E402
import drawn_plan_world as D  # noqa: E402
from drawn_plan_world import DOORL, GLZ, TAGL, WTAG, Sheet, World, schedule  # noqa: E402
from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

LAYERS = {"layers": (DOORL, TAGL, GLZ, WTAG), "no layers": ("", "", "", "")}
ALL = sorted(LAYERS)


def door_schedule(cells, head="MARK"):
    return [{"name": "DOOR SCHEDULE", "columns": [head, "SIZE", "MATERIAL"], "rows": [[c, "3'-0\" x 7'-0\"", "HOLLOW METAL"] for c in cells],
             "tier": "text_layer", "sheet_number": "A-601.00"}]


def doors(layer, marks=("D3",), n=5, kind="hex"):
    d, t, _g, _w = LAYERS[layer]
    s = Sheet()
    for j, m in enumerate(marks):
        for i in range(n):
            s.real(m, 120 + 120 * i, 150 + 130 * j, kind, door=d, tag=t)
    return s


def yes(mark):
    return lambda q: ("yes", mark if q.get("marks") else None)


def lines(w):
    t = w.run(lambda: server._takeoff_for(D.PID))[0]
    return list(t.lines), list(t.refused)


# ── a lettered tag with something joined to it ─────────────────────────────────────────────────
@pytest.mark.parametrize("words", ["B-LH", "BR", "EX-B", "B/90", "B.1", "B-2", "2xB", "(2)-B", "B-A"])
@pytest.mark.parametrize("layer", ALL)
def test_a_lettered_tag_with_something_joined_never_makes_an_exact_total(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer, ("A", "B")).door(d, 614, 540).tag(words, 600, 520, "hex", t, 1.3)
    w = World([s], door_schedule(["A", "B"])).prepare()
    got = w.count("type B")
    assert got is None or got[1] != "exact", f"a tag that reads {words} hangs at a door, and B says exactly {got[0]}"
    if got and got[1] == "at least":
        ln = next(ln for ln in lines(w)[0] if ln.tag.upper().endswith(" B"))
        assert "may be one more" in ln.check or "not" in ln.check, ln.check


def test_words_in_no_tag_outline_put_no_lettered_door_in_doubt():
    s = doors("no layers", ("A", "B")).text("", "B-LH", 700, 520)
    assert World([s], door_schedule(["A", "B"])).prepare().count("type B") == (5, "exact")


# ── one tag for several ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("words", ["D3 (x2)", "(2)-D3", "2 D3", "D3-2", "D3 TYP (2)", "D3,D3"])
@pytest.mark.parametrize("layer", ALL)
def test_a_true_yes_to_a_tag_for_two_doors_leaves_at_least(layer, words):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer).door(d, 614, 420).line(t, [(570, 390), (630, 390), (630, 410), (570, 410)]).text(t, words, 600, 400)
    w = World([s]).prepare()
    assert w.count()[1] == "at least"
    n, how = w.settle(yes("D3")).count() if hasattr(w, "settle") else w.count()
    assert how == "at least", f"{words} is one tag for two doors, and the total says exactly {n}"


def test_a_number_that_is_no_count_leaves_a_total_alone():
    assert not op._more_than_one("#4X-3X D-3", "D-3") and not op._more_than_one("D3 3'-0\"", "D3") and not op._more_than_one("D3/D4", "D3")
    assert op._more_than_one("2 D3", "D3") and op._more_than_one("D3-2", "D3")


# ── a second drawing whose title is on no list ───────────────────────────────────────────────────
def second(layer, title, n=4):
    d, t, _g, _w = LAYERS[layer]
    s = doors(layer, ("D3", "D4"), n=n).text("", "1ST FLOOR PLAN", 300, 420, 9).text("", "SCALE: 1/4\" = 1'-0\"", 300, 432, 6)
    return s.real("D3", 1000, 560, "hex", door=d, tag=t).text("", title, 1000, 640, 9).text("", "SCALE: 1/2\" = 1'-0\"", 1000, 652, 6)


@pytest.mark.parametrize("title", ["TYPICAL BATHROOM", "STREET FACADE", "DOOR TYPES", "KITCHEN LAYOUT"])
@pytest.mark.parametrize("layer", ALL)
def test_a_second_drawing_is_known_by_its_scale_whatever_its_title_says(layer, title):
    w = World([second(layer, title)]).prepare()
    assert w.count("D3") == (5, "at least"), "a door drawn twice, in an exact total"
    assert w.count("D4") == (4, "exact")


@pytest.mark.parametrize("title", ["2ND FLOOR PLAN", "ROOF PLAN", "CELLAR PLAN"])
def test_another_floors_plan_on_the_sheet_is_no_second_drawing(title):
    assert World([second("layers", title)]).prepare().count("D3")[1] == "exact"


def test_the_plan_itself_is_no_second_drawing_whatever_it_is_called():
    """one drawing, and its title says nothing the app knows: every tag of the sheet stands over it"""
    s = doors("layers", ("D3", "D4")).text("", "PROPOSED LAYOUT", 400, 420, 9).text("", "SCALE: 1/4\" = 1'-0\"", 400, 432, 6)
    assert World([s]).prepare().count("D3") == (5, "exact")


@pytest.mark.parametrize("words", ["JOB NO 1234-X1", "PERMIT # 77", "A. NAME ARCHITECT"])
def test_the_scale_cell_of_a_title_block_is_no_second_drawing(words):
    """SCALE beside DATE and DRAWN BY is the sheet's own, whatever is printed over it: nothing is drawn twice"""
    s = doors("layers", ("D3", "D4")).real("D3", 1000, 560, "hex")
    s.text("", words, 1000, 640, 7).text("", "SCALE: AS NOTED", 1000, 652, 6).text("", "DATE: 01/02/2026", 1080, 652, 6).text("", "DRAWN BY", 1080, 664, 6)
    assert World([s]).prepare().count("D3") == (6, "exact")


# ── a legend's sample ───────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("head", ["PLAN LEGEND", "SYMBOLS LIST"])
@pytest.mark.parametrize("words", ["FIRE RATED DOOR", "DOOR REFERENCE NUMBER", "PROPOSED NEW DOOR"])
def test_a_legends_sample_under_any_legend_heading_is_no_door(head, words):
    s = doors("no layers").text("", head, 1000, 400, 9).tag("D3", 960, 430, "hex", "")
    n, how = World([s.text("", words, 985 + len(words) * 1.9, 430, 6)]).prepare().count()
    assert n == 5, (n, how)


# ── a schedule that writes its marks more than one way ──────────────────────────────────────────
@pytest.mark.parametrize("odd", ["D2A", "SD-1", "OH-1", "D100"])
def test_a_mark_written_another_way_is_counted_too(odd):
    d, t, _g, _w = LAYERS["layers"]
    s = doors("layers", ("D1", "D2"), n=4)
    for i in range(3):
        s.door(d, 214 + 160 * i, 560).tag(odd, 200 + 160 * i, 540, "hex", t, 1.5)
    f, = op.families(door_schedule(["D1", "D2", odd])).values()
    assert f["tags"] == ["D1", "D2", odd]
    w = World([s], door_schedule(["D1", "D2", odd])).prepare()
    assert w.count(odd) == (3, "exact")
    assert not [ln for ln in lines(w)[1] if "not in the door or window schedule" in ln.reason]


def test_a_number_beside_lettered_marks_is_left_out_with_a_true_reason():
    """101 beside C01: it could be a room's number, so it is not counted, and never said to be missing from the schedule"""
    d, t, _g, _w = LAYERS["layers"]
    s = doors("layers", ("C01", "C02"), n=4)
    for i in range(3):
        s.door(d, 214 + 160 * i, 560).tag("101", 200 + 160 * i, 540, "hex", t, 1.5)
    w = World([s], door_schedule(["C01", "C02", "101"])).prepare()
    assert w.count("C01") == (4, "exact")
    said = [ln.reason for ln in lines(w)[1] if "101" in ln.tag or ln.reason.startswith("101")]
    assert said and all("in the schedule" in r and "not in" not in r for r in said), said
    assert all("written another way" in PL.short_reason("Doors & windows", r) for r in said)


def test_a_schedule_whose_marks_were_not_read_is_not_said_to_leave_a_door_out():
    """bare numbers under NO.: the app takes them for no marks, so it cannot say the schedule does not list door 2"""
    s = doors("layers", ("1", "2"))
    for i in range(4):
        s.tag("W1", 200 + 200 * i, 620, "rect", WTAG)
    w = World([s], door_schedule(["1", "2"], "NO.") + [schedule("WINDOW", ["W1"])]).prepare()
    said = [ln.reason for ln in lines(w)[1]]
    assert not [r for r in said if "schedule, so it is not counted" in r and "could not read" not in r], said
    told = [PL.short_reason("Doors & windows", r) for r in said if "is drawn on the plans" in r]
    assert told and all("could not read the marks of the door schedule" in r for r in told), said


# ── floors ──────────────────────────────────────────────────────────────────────────────────────
def test_a_total_whose_floors_no_sheet_names_is_not_said_to_disagree():
    """a person says a floor has none of a type, and the sheets that do have it name no floor: the number stands"""
    import test_takeoff_plain_list as TP
    t = TP._takeoff()
    none = [ln._replace(qty=0) if (ln.scope == "Floor" and ln.tag == "PTAC-1") else ln for ln in t.lines]
    want = {ln.qty for ln in t.lines if ln.scope == "Building" and ln.tag == "PTAC-1"}
    rows = [r for r in PL.plain(t._replace(lines=none), t.height).rows if r.what.startswith("PTAC-1")]
    assert rows and all(r.qty in want and "disagree" not in r.why for r in rows), rows


# ── a door a person named, and a later reading beside it ────────────────────────────────────────
def strokes(s, x, y):
    """a tag whose letters are drawn as lines: no text to read"""
    s.line("", [(x - 4, y - 3), (x - 4, y + 3), (x - 1, y + 1), (x - 1, y - 1), (x - 4, y - 3)], False)
    return s.line("", [(x + 1, y - 3), (x + 4, y - 2), (x + 2, y), (x + 4, y + 2), (x + 1, y + 3)], False)


def side_by_side(later, gap):
    s = Sheet()
    for i in range(2):
        s.real("D3", 140 + 150 * i, 180, "rect", door="", tag="")
    s.door("", 640, 440, flip=-1).door("", 644 + gap, 440)
    strokes(s, 630, 452)
    return s.text("", "D3", 630 + gap, 452) if later else strokes(s, 630 + gap, 452)


def tap(w, pts):
    f = next(q for q in w.open() if q["kind"] == "complete")
    page = D.open_page(w.path, 1)
    b = Q.floor_box(page)
    page.close()
    taps = [{"x": (x - b[0]) / (b[2] - b[0]), "y": (y - b[1]) / (b[3] - b[1])} for x, y in pts]
    w.run(lambda: server.tap_missing_tags(D.PID, server.SpotMissing(group_id=f["group_id"], seen=f["seen"], taps=taps), current_user=D.USER))


def test_the_door_beside_a_named_one_is_never_lost_in_an_exact_total():
    """two D3 doors 24 pt apart, one tapped and named; a later reading reads the other. Four doors: never exactly three"""
    w = World([side_by_side(False, 24)]).prepare()
    tap(w, [(630, 452)])
    settle(w)
    w.sheets = [side_by_side(True, 24)]
    w.read()
    w.prepare()
    settle(w)
    n, how = w.count()
    assert (n, how) == (4, "exact") or how == "at least", f"four doors, and the total says exactly {n}"


def test_two_tapped_doors_stay_two_when_one_is_read_later():
    w = World([side_by_side(False, 24)]).prepare()
    tap(w, [(630, 452), (654, 452)])
    settle(w)
    assert w.count() == (4, "exact")
    w.sheets = [side_by_side(True, 24)]
    w.read()
    w.prepare()
    settle(w)
    assert w.count() == (4, "exact"), "both were named by a person"


def settle(w, mark="D3"):
    for _ in range(8):
        q = next(iter(w.open()), None)
        if q is None:
            return
        w.answer(q, q["verdicts"]["yes"], mark if q.get("marks") else None)


def test_a_named_door_is_not_lost_when_another_answer_lands_in_the_same_moment():
    """the app moves Maria's answer onto the question while Joe answers it: the move is not written, so hers stays where it was"""
    w = H.World(extra=[H.item()]).prepare()
    x, y = T._live(2, "D36", 9, 10)["unseated"][0]
    w.tap(x + 3, y)
    w.settle()
    assert w.count() == (10, "exact")
    w.ref = {(2, "D36"): (9, 11)}
    real, spots = server._spot_carry_answers, []

    async def race(pid, health):
        coll = server.db[Q.COLLECTION]
        orig = type(coll).update_one

        async def update(self, flt, change, **k):
            if self.docs is coll.docs and not spots:
                g = coll.docs[0]
                spots.append(next(s for s in g["spots"] if s.get("answer") is None and abs(s["x"] - x) > 5))
                g.update(Q.answer_spot(g, spots[0]["id"], "yes", user_id="u-joe", name="Joe Park", role="pm",
                                       now=server.datetime.now(server.timezone.utc) + server.timedelta(seconds=1), verdict="tag"))
            return await orig(self, flt, change, **k)
        with patch.object(type(coll), "update_one", update):
            await real(pid, health)
    with patch.object(server, "_spot_carry_answers", race):
        w.prepare()
    assert spots, "the answer in the same moment was never given"
    assert w.count()[0] == 11, "nine read, one Maria named, one Joe named"
