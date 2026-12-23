"""SEVENTH independent review of #1136 (four ways to a wrong CONFIRMED count) and the design change that answers it: NO
CREDIT IS SILENT. The census holds every printed place. What looks like a legend key, another kind's mark, a grid label,
another shape or a piece of a word is only SET ASIDE, asked about in one question per look, and left out only by a person's
answer on the exact places shown. Synthetic drawings only (the repo is public). The review's cases failed on b9a32e34."""
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from test_review_1136c_schedule_regions import hexagon, line, word  # noqa: E402
from test_review_1136e_layered_census import FAMS, FAMS_W, _box, layered_tag, page, run  # noqa: E402
from test_review_1136g_proven_credits import WINL, base, circle, missed_d3  # noqa: E402

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
FA = {"DOOR SCHEDULE": {"tags": ["A", "B"], "kind": "door", "shapes": {"A": "hexagon", "B": "hexagon"}, "sheet": "A-601"}}
WHO = dict(user_id="u", name="Maria", role="pm", now=NOW)


def never_wrong(pg, real, mark="D3", fams=FAMS):
    """confirmed exactly, or refused (and so asked)"""
    n, refused, got = run(pg, fams)
    assert mark in refused or n[mark] == real, (n, refused, got.get("census", {}).get(mark))
    return n, refused, got


# ── A: a dashed or pieced line near aligned circles never excuses one ───────────────────────────────────────────────────

def facade(extra=()):
    ws, dr = [], []
    for i, cx in enumerate([200, 400, 600, 800]):
        ws.append(word("W1", cx - 6, 297, cx + 6, 303))
        dr.append(circle(cx, 300, 9, WINL if i != 3 else "XR FLOOR PLANS|A-ANNO"))
        dr.append(_box("XR FLOOR PLANS|A-Glaz", cx - 20, 315, cx + 20, 321))
    return page(ws, dr + list(extra))


def _dashes(layer):
    out, y = [], 100.0
    while y < 520:
        if not (291 < y < 309 or 291 < y + 6 < 309):
            out.append(dict(line(800, y, 800, y + 6), layer=layer))
        y += 10
    out.append(dict(line(800, 309.5, 800, 315.5), layer=layer))
    return out


@pytest.mark.parametrize("extra", [
    [],                                                                                            # A0, the control
    _dashes("XR FLOOR PLANS|A-OVHD"),                                                              # A1
    [dict(line(800, 309 + 30 * k, 800, 339 + 30 * k), layer="XR FLOOR PLANS|A-WALL") for k in range(6)],     # A2
    _dashes("S-GRID"),                                                                             # A3, straight through
], ids=["no-lines", "dashed-overhead", "pieced-wall", "gridline-through"])
def test_no_line_of_any_kind_excuses_a_printed_tag(extra):
    never_wrong(facade(extra), 4, "W1", FAMS_W)


# ── B: another tag layer's outline never excuses a place ────────────────────────────────────────────────────────────────

def _keynote(cx, cy, r, tip):
    bubble = circle(cx, cy, r, "A-ANNO-KEYNOTE-TAG")
    a, b = (tip[0] + 4, tip[1] - 6), (tip[0] + 6, tip[1] - 2)
    items = bubble["items"] + [("l", (cx, cy + r), tip), ("l", tip, a), ("l", a, b), ("l", b, tip)]
    return dict(bubble, items=items, rect=(tip[0], cy - r, cx + r, tip[1]))


def _on_layer(d, layer):
    return dict(d, layer=layer)


def missed_with(outline):
    ws, dr = base()
    w_, d_ = layered_tag(1000, 500, on_tag_layer=False)
    return page(ws + w_, dr + [outline] + d_[1:])


@pytest.mark.parametrize("pg", [
    missed_d3(),                                                                                   # B0, the control
    missed_with(_on_layer(hexagon(1000, 500, 24, 16), "XR FLOOR PLANS|A-WALL-TAGS")),              # B1
    missed_d3(extra_draws=[_box("XR FLOOR PLANS|A-ROOM-TAG", 975, 485, 1025, 515)]),               # B2
    missed_d3(extra_draws=[_keynote(1041, 470, 6, (991, 515))]),                                   # keynote + leader + head
], ids=["plain", "hexagon-on-wall-tags", "room-tag-box", "keynote-leader"])
def test_no_outline_on_another_layer_excuses_a_printed_tag(pg):
    never_wrong(pg, 3)


# ── C: a single-letter tag that touches a number is still in the census ─────────────────────────────────────────────────

@pytest.mark.parametrize("extra", [[], [("101", 991, 503.5, 1009, 509.5)], [("12", 1003.4, 497, 1013, 503)]],
                         ids=["nothing", "room-101", "dimension-12"])
@pytest.mark.parametrize("layered", [True, False], ids=["layered", "layerless"])
def test_a_letter_tag_touching_a_number_is_never_dropped(extra, layered):
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300), (1000, 500)]:
        if layered:
            _w, d_ = layered_tag(cx, cy, mark="A", on_tag_layer=cx != 1000)
        else:
            d_ = [hexagon(cx, cy, 24, 16)]
        ws.append(word("A", cx - 3, cy - 3, cx + 3, cy + 3))
        dr += d_
    ws += [word(*w) for w in extra]
    never_wrong(page(ws, dr), 3, "A", FA)


# ── D: a note that starts with TAG after a printed tag never excuses it ─────────────────────────────────────────────────

@pytest.mark.parametrize("words", [("TAG", "TO", "MATCH"), ("DOOR", "TAGS", "PER"), ("WALL", "TAG")])
def test_words_after_a_printed_tag_never_excuse_it(words):
    ws, x = [], 1020
    for t in words:
        ws.append(word(t, x, 497, x + 6 * len(t), 503))
        x += 6 * len(t) + 4
    never_wrong(missed_d3(ws), 3)


# ── the property: random real tags and random near-tag clutter ──────────────────────────────────────────────────────────

LAYERS = ["", "XR FLOOR PLANS|A-ANNO", "A-ANNO-KEYNOTE-TAG", "XR FLOOR PLANS|A-WALL-TAGS", "XR FLOOR PLANS|A-ROOM-TAG",
          "S-GRID", "XR FLOOR PLANS|A-OVHD", "XR FLOOR PLANS|A-WALL"]


def _clutter(rnd, cx, cy):
    ws, dr = [], []
    for _ in range(rnd.randint(0, 3)):
        layer = rnd.choice(LAYERS)
        kind = rnd.choice(["word", "number", "leader", "dashes", "bubble", "box", "keynote"])
        side = rnd.choice([-1, 1])
        if kind == "word":
            t = rnd.choice(["TAG", "DOOR", "TAGS", "WALL", "SEE", "PER"])
            ws.append(word(t, cx + 18, cy - 3, cx + 18 + 6 * len(t), cy + 3))
        elif kind == "number":
            t = str(rnd.randint(1, 999))
            x = cx + 6.2 if side > 0 else cx - 6.2 - 5 * len(t)
            ws.append(word(t, x, cy - 3, x + 5 * len(t), cy + 3))
        elif kind == "leader":
            dr.append(dict(line(cx, cy, cx + side * rnd.randint(20, 90), cy + rnd.randint(10, 60)), layer=layer))
        elif kind == "dashes":
            for k in range(8):
                y = cy + side * (9 + 10 * k)
                dr.append(dict(line(cx, y, cx, y + side * 6), layer=layer))
        elif kind == "bubble":
            dr.append(circle(cx, cy, rnd.randint(9, 16), layer))
        elif kind == "box":
            w, h = rnd.randint(14, 30), rnd.randint(10, 20)
            dr.append(_box(layer, cx - w, cy - h, cx + w, cy + h))
        else:
            dr.append(_keynote(cx + side * 40, cy - 30, 6, (cx + side * 8, cy + 10)))
    return ws, dr


@pytest.mark.parametrize("layered", [True, False], ids=["layered", "layerless"])
@pytest.mark.parametrize("letters", [False, True], ids=["D3", "A"])
def test_the_count_is_exact_or_something_is_asked(layered, letters):
    mark, fams = ("A", FA) if letters else ("D3", FAMS)
    confirmed = 0
    for seed in range(150):
        rnd = random.Random(seed)
        ws, dr = [], []
        cells = [(x, y) for x in range(150, 1100, 190) for y in range(90, 800, 140)]
        rnd.shuffle(cells)
        real = rnd.randint(2, 7)
        for cx, cy in cells[:real]:
            on = rnd.random() < 0.85
            if layered:
                w_, d_ = layered_tag(cx, cy, mark=mark, on_tag_layer=on)
                if letters:
                    w_ = [word("A", cx - 3, cy - 3, cx + 3, cy + 3)]
            else:
                half = 3 if letters else 6
                w_, d_ = [word(mark, cx - half, cy - 3, cx + half, cy + 3)], [hexagon(cx, cy, 24, 16)]
            ws += w_
            dr += d_
            if rnd.random() < 0.7:
                w_, d_ = _clutter(rnd, cx, cy)
                ws += w_
                dr += d_
        n, refused, _got = run(page(ws, dr), fams)
        assert mark in refused or n[mark] == real, (seed, real, n, refused)
        confirmed += mark not in refused
    assert confirmed, "every sheet was refused: the property was not exercised"


# ── the questions: one per look, a person excuses exactly the places shown ──────────────────────────────────────────────

def group_of(mark, sheet, title, places, aside, read=(), prior=None):
    item = {"track": "filed", "sheet": sheet, "subject": mark, "kind": "tag_count_refused",
            "detail": f"{mark} on {sheet}: not counted - ({len(read)} tag symbol(s) read, {len(read) + len(places)} printed outside tables;"}
    live = {"read": [{"x": x, "y": y, "box": [x - 8, y - 5, x + 8, y + 5], "text": mark, "shape": "hexagon"} for x, y in read],
            "unseated": list(places), "other": [], "covers": [], "tables": [],
            "looks": [(x, y, psq.look_of([], x, y)) for x, y in places],
            "aside": [(x, y, why) for x, y, why in aside]}
    return psq.build_group("p", item, {"file_id": "f" + sheet, "file_hash": "h" + sheet, "file_name": "AR.pdf", "page_number": 3,
                                       "sheet_title": title, "sheet_number": sheet}, "WINDOW SCHEDULE", live, now=NOW, company_id="c")


WALL = {"reason": "other_shape", "shape": "diamond", "layer": "A-WALL-TAGS"}
PIECE = {"reason": "word_piece", "shape": "none", "layer": ""}


def two_floors(second=WALL):
    return [group_of("W1", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0), (500.0, 200.0)],
                     [(300.0, 200.0, WALL), (500.0, 200.0, WALL)], read=[(100.0, 100.0)]),
            group_of("W2", "A-102.00", "SECOND FLOOR PLAN", [(300.0, 200.0)], [(300.0, 200.0, second)])]


def questions(groups):
    ranked = psq.rank(groups, {}, batch=psq.BATCH_ASK_ONCE)["ordered"]
    return psq.questions_for(ranked)


def answer_all(groups, q, button):
    """press one button of a group question: what is stored is the verdict that button carries"""
    verdict = q["verdicts"][button]
    answer = psq.PLACE_ANSWER[verdict]
    for m in q["members"]:
        i = next(i for i, g in enumerate(groups) if g["_id"] == m["group_id"])
        groups[i] = psq.answer_spot(groups[i], m["spot_id"], answer, via="group", group_size=len(q["members"]), verdict=verdict,
                                    **WHO)
    return groups


def test_places_of_one_look_are_one_question_across_marks_and_floors():
    gs = two_floors()
    assert all(g["status"] == psq.READY for g in gs), [g.get("unmatched_reason") for g in gs]
    qs = questions(gs)
    assert [q["kind"] for q in qs] == ["spot_group"], [q.get("question") for q in qs]
    q = qs[0]
    assert len(q["members"]) == 3 and q["set_aside"] == "other_shape"
    assert q["question"] == "Are these 3 window tags?"
    assert q["not_sure_opens_singles"] is True and len(q["singles"]) == 3


def test_a_different_look_is_its_own_question():
    qs = questions(two_floors(second={"reason": "other_kind", "shape": "rect", "layer": "A-ROOM-TAG"}))
    assert sorted(len(q["members"]) for q in qs if q["kind"] == "spot_group") == [1, 2]


def test_nothing_is_confirmed_until_a_person_says_so_and_their_yes_excuses_exactly_those_places():
    gs = [dict(g, outlines_reconciled=True) for g in two_floors()]       # nothing tag-shaped on the sheet is unaccounted
    assert [psq.confirmed_count(g) for g in gs] == [None, None]
    q = questions(gs)[0]
    gs = answer_all(gs, q, psq.YES)              # "yes, right": none of them is a tag
    assert [s["answer"] for g in gs for s in g["spots"]] == [psq.NO] * 3, "a yes to a set-aside question was stored as a tag"
    assert [psq.confirmed_count(g) for g in gs] == [1, 0]
    assert questions(gs) == [], "an excused look was asked again (or a floor question was added for it)"


def test_one_place_a_person_calls_a_tag_brings_the_floor_question_back():
    gs = two_floors()
    q = questions(gs)[0]
    m = q["members"][0]
    gs = answer_all(gs, dict(q, members=q["members"][1:]), psq.YES)
    gs[:] = [psq.answer_spot(g, m["spot_id"], psq.YES, **WHO) if g["_id"] == m["group_id"] else g for g in gs]   # alone: a tag
    g = next(g for g in gs if g["_id"] == m["group_id"])
    assert psq.confirmed_count(g) is None and psq.needs_completeness(g)
    g = psq.answer_spot(g, psq.COMPLETE, "yes", **WHO)
    assert psq.confirmed_count(g) == len(g["read_symbols"]) + 1


def test_a_second_reading_that_adds_a_place_asks_only_that_place():
    gs = two_floors()
    q = questions(gs)[0]
    gs = answer_all(gs, q, psq.YES)
    old = gs[0]
    new = group_of("W1", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0), (500.0, 200.0), (700.0, 200.0)],
                   [(300.0, 200.0, WALL), (500.0, 200.0, WALL), (700.0, 200.0, WALL)], read=[(100.0, 100.0)])
    gs[0] = psq.refresh_group(old, new)
    qs = [q_ for q_ in questions(gs) if q_.get("answer") is None]
    asked = [m for q_ in qs for m in q_.get("members", [])]
    assert len(qs) == 1 and len(asked) == 1, [q_.get("question") for q_ in qs]
    assert sum(1 for s in gs[0]["spots"] if s.get("answer") == psq.NO) == 2


def test_letters_that_are_pieces_of_words_are_one_question():
    gs = [group_of("D", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0)], [(300.0, 200.0, PIECE)]),
          group_of("E", "A-102.00", "SECOND FLOOR PLAN", [(600.0, 200.0), (640.0, 200.0)],
                   [(600.0, 200.0, PIECE), (640.0, 200.0, PIECE)])]
    qs = questions(gs)
    assert len(qs) == 1 and len(qs[0]["members"]) == 3 and "parts of words" in qs[0]["question"]


def test_a_place_that_was_not_set_aside_is_asked_on_its_own():
    g = group_of("W1", "A-101.00", "FIRST FLOOR PLAN", [(300.0, 200.0), (900.0, 600.0)], [(300.0, 200.0, WALL)])
    qs = questions([g])
    group = [q for q in qs if q.get("set_aside")]
    assert len(group) == 1 and len(group[0]["members"]) == 1
    assert any(q["kind"] == "spot" for q in qs)
