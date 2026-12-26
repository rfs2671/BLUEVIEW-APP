"""THE COUNT NEVER SAYS MORE THAN IT KNOWS (review 2026-12-23 of the door and window questions). Each case is a made-up plan
drawn into a PDF, read by the real pass and asked about through the real routes: while anything is in doubt the total is "at
least", a doubtful place is asked about, and the honest answers end at the number of tags that are drawn."""
import math
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from drawn_plan_world import DOORL, OUTLINES, TAGL, Sheet, World, schedule  # noqa: E402
from lib import plan_drawn_openings as pdo  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

ANNO = "A-ANNO-TAGS"


def row(n=5, door=DOORL, tag=TAGL, y=150, kind="hex"):
    s = Sheet()
    for i in range(n):
        s.real("D3", 120 + 120 * i, y, kind, door=door, tag=tag)
    return s


def swept(n=5):
    """every tag stands on the floor its own door sweeps: none of its door's lines is nearer than a few points"""
    s = Sheet()
    for i in range(n):
        s.inside("D3", 100 + 130 * i, 200)
    return s


def yes(q):
    return "yes", "D3" if q.get("marks") else None


def not_a_tag(q):
    """the button that says so, whatever it is called ("This looks like an entry in a legend. Right?" - Yes)"""
    return ("yes" if q["kind"] == "complete" else next(b for b, v in q["verdicts"].items() if v == psq.V_NOT_TAG)), None


def settled(w, truth, say=yes):
    w.prepare()
    assert w.count() == (truth - 1, "at least"), w.count()
    assert w.open(), "a real door is short and nobody is asked"
    w.settle(say)
    assert w.count() == (truth, "exact") and w.count(scope="Building") == (truth, "exact")


# ── a door drawn on a layer the app does not know, or beside another door ────────────────────────────────────────────────
@pytest.mark.parametrize("layer", ["XR-PLAN$0$A-DOOR", "A-DOOR_NEW", "AE-DOOR", "A-WALL-STOR", "X-14", "A-WALL"])
def test_a_door_is_seen_on_whatever_layer_it_is_drawn(layer):
    settled(World([row().real("D3", 600, 400, "square", door=layer, tag=ANNO)]), 6)


@pytest.mark.parametrize("two", [True, False])
def test_a_tag_on_the_floor_its_own_door_sweeps_is_never_excused(two):
    """the reach is learned to the door's own lines, so two doors on one jamb do not hide each other"""
    s = swept().door(DOORL, 600, 500)
    s.tag("D3", 624, 476, "square", ANNO)
    if two:
        s.door(DOORL, 600, 500, flip=-1).tag("D3", 576, 476)
        w = World([s]).prepare()
        assert w.count() == (6, "at least")
        assert w.settle(yes).count() == (7, "exact")
    else:
        settled(World([s]), 6)


def test_the_layers_an_office_may_use():
    for name in ("A-DOOR", "XR-PLAN$0$A-DOOR", "XR FLOOR PLANS|A-Door", "AE-DOOR", "A-DOOR_NEW", "A-WALL-STOR", "A-GLAZ-CURT", "WINDOWS"):
        assert pdo.layer_says(name) == "opening", name
    for name in ("A-WALL", "XR$0$A-FLOR-PATT", "A-DOOR-IDEN", "A-DOOR-TAG", "S-COLS", "A-ANNO-NOTE"):
        assert pdo.layer_says(name) == "other", name
    for name in ("", "0", "X-14", "WHITE", "PLAN$0$0"):
        assert pdo.layer_says(name) == "", name


# ── words beside a tag, and legends ──────────────────────────────────────────────────────────────────────────────────────
def test_a_note_that_says_tag_on_the_same_line_excuses_nothing():
    s = swept().inside("D3", 600, 500, door="AE-DOOR")
    s.text("A-ANNO-TEXT", "RELOCATE EXISTING TAG", 700, 476)
    w = World([s]).prepare()
    assert w.count() in ((6, "exact"), (5, "at least"))
    assert w.settle(yes).count() == (6, "exact")


def test_a_legend_heading_above_a_plan_excuses_nothing():
    s = swept().text("A-ANNO", "LEGEND", 620, 300).inside("D3", 600, 500, "square", door="AE-DOOR", tag=ANNO)
    settled(World([s]), 6)


@pytest.mark.parametrize("words", ["DOOR TAG", "DOOR TYPE", "DOOR NUMBER"])
def test_a_legend_sample_on_a_drawing_with_no_layers_is_not_a_door(words):
    s = row(door="", tag="").tag("D3", 900, 600, layer="").text("", words, 950, 600).text("", "LEGEND", 890, 575)
    w = World([s]).prepare()
    n, how = w.count()
    assert n == 5, "the sample in the legend was counted as a door"
    if how == "at least":
        assert w.settle(not_a_tag).count() == (5, "exact")


def test_the_legends_own_word_for_a_shape_never_excuses_a_tag_at_a_door():
    """one drawn symbol cannot be both facts: the legend may call the square a ROOM TAG, but here it stands at a door"""
    s = swept().tag("101", 900, 600, "square", "A-ANNO").text("A-ANNO", "ROOM TAG", 945, 600)
    s.door(DOORL, 600, 500).tag("D3", 624, 476, "square", ANNO)
    settled(World([s]), 6)


# ── one tag drawn or written in an unusual way ───────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("layers", [(DOORL, TAGL), ("", "")])
def test_a_tag_printed_twice_to_make_it_bold_is_one_tag(layers):
    s = row(door=layers[0], tag=layers[1]).real("D3", 600, 400, door=layers[0], tag=layers[1])
    s.text(layers[1], "D3", 600.3, 400)
    w = World([s])
    assert w.count() == (6, "exact") and not w.prepare().open()


def test_a_bold_tag_off_the_tag_layer_is_one_question_that_can_be_closed():
    s = row().real("D3", 600, 400, "square", tag=ANNO).text(ANNO, "D3", 600.3, 400)
    w = World([s]).prepare()
    assert len(w.open()) == 1 and not w.open()[0].get("members")
    assert w.settle(yes).count() == (6, "exact")


@pytest.mark.parametrize("words", ["D3/D4", "(2)D3", "D3-R", "D3X2"])
@pytest.mark.parametrize("layers", [(DOORL, TAGL), ("", "")])
def test_a_tag_that_names_two_doors_or_a_hand_keeps_the_count_open(words, layers):
    s = row(door=layers[0], tag=layers[1]).door(layers[0], 614, 420).outline("hex", layers[1], 600, 400, 1.6)
    s.text(layers[1], words, 600, 400)
    w = World([s])
    assert w.count() == (5, "at least"), w.count()
    w.prepare()
    assert w.count()[1] == "at least"


def test_a_letter_more_is_another_type_and_not_a_variant():
    s = row(4).real("D3A", 640, 150)
    w = World([s], [schedule("DOOR", ["D3", "D3A"])])
    assert w.count("D3") == (4, "exact") and w.count("D3A") == (1, "exact")


@pytest.mark.parametrize("kind", ["square", "diamond"])
@pytest.mark.parametrize("layers", [(DOORL, TAGL, "AE-DOOR", ANNO), ("", "", "", "")])
def test_a_tag_in_another_shape_with_its_letters_drawn_as_strokes_is_asked(kind, layers):
    s = row(door=layers[0], tag=layers[1]).door(layers[2], 614, 420).outline(kind, layers[3], 600, 400)
    s.line(layers[3], [(596, 397), (596, 403), (599, 401), (599, 399)]).line(layers[3], [(601, 397), (604, 398), (602, 400), (604, 402), (601, 403)], False)
    settled(World([s]), 6)


@pytest.mark.parametrize("draw", ["empty", "cross", "far"])
def test_a_box_that_holds_no_letters_or_stands_at_no_door_is_not_asked_about(draw):
    s = row()
    x, y = (900, 600) if draw == "far" else (150, 190)              # (150, 190): at the first door, which has its own tag
    s.outline("square", ANNO, x, y)
    if draw == "cross":
        s.line(ANNO, [(x - 9, y - 9), (x + 9, y + 9)], False).line(ANNO, [(x - 9, y + 9), (x + 9, y - 9)], False)
    if draw == "far":
        s.line(ANNO, [(x - 4, y - 3), (x - 4, y + 3), (x - 1, y + 1), (x - 1, y - 1)])
    w = World([s])
    assert w.count() == (5, "exact") and not w.prepare().open()


def test_a_detector_on_the_symbols_layer_with_two_drawn_letters_is_not_asked_about():
    """"CO" in a box beside a door, on a layer named for symbols"""
    s = row().outline("square", "CO_SYMBOLS", 150, 190)
    s.line(ANNO, [(153 - 4, 187), (146, 187), (146, 193), (149, 193)], False).line(ANNO, [(151, 187), (151, 193), (154, 193), (154, 187)])
    w = World([s])
    assert w.count() == (5, "exact") and not w.prepare().open()


def _strokes(s, what, x, y):
    """what stands in small boxes on every plan and is not writing"""
    seg = lambda *pts: s.line(ANNO, [(x + a, y + b) for a, b in pts], False)
    if what == "grille":
        for k in range(-4, 5):
            seg((-5, k), (5, k))
    elif what == "burner":
        for a, b in ((-5, 0), (5, 0), (0, -5), (0, 5)):
            seg((a, b), (a * 0.5, b * 0.5))
        seg(*[(2 * math.cos(math.radians(t)), 2 * math.sin(math.radians(t))) for t in range(0, 361, 45)])
    elif what == "faucet":
        seg((-1, -6), (-1, 2), (1, 2), (1, -6), (-1, -6))
        seg((-2, 4), (0, 6), (2, 4), (0, 3), (-2, 4))
    elif what == "hatching":
        for a, b in ((-6, -5), (-2, 3), (3, -1), (5, 5), (-5, 1), (1, -6)):
            seg((a, b), (a + 1, b + 0.6), (a + 0.3, b + 1.1))
    elif what == "one letter":
        seg((-3, 4), (0, -4), (3, 4))


@pytest.mark.parametrize("layers", [(DOORL, TAGL), ("", "")])
@pytest.mark.parametrize("what", ["grille", "burner", "faucet", "hatching", "one letter"])
def test_what_stands_in_a_box_beside_a_door_and_is_no_mark_is_not_asked_about(what, layers):
    s = row(door=layers[0], tag=layers[1]).outline("square", ANNO, 150, 190)
    _strokes(s, what, 150, 190)
    w = World([s])
    assert w.count() == (5, "exact") and not w.prepare().open()


# ── a drawing with no layers: an odd shape ───────────────────────────────────────────────────────────────────────────────
def test_one_read_mark_in_a_diamond_among_five_printed_in_triangles_the_app_cannot_read_is_the_odd_one():
    """the triangles are drawn stroke by stroke and none is read as a tag; the wall mark in a diamond is. It is no door."""
    s = Sheet()
    for i in range(5):
        x, y = 150 + 200 * i, 150
        s.door("", x + 14, y + 20).text("", "D3", x, y)
        a, b, c = [(x + p, y + q) for p, q in OUTLINES["tri"]]
        for p, q in ((a, b), (b, c), (c, a)):
            s.line("", [p, q], False)
    s.tag("D3", 600, 500, "diamond", layer="")
    said, why = World([s]).count()
    assert said == "refused" and "0 tag symbol(s) read" in why, (said, why)       # no number at all, never "at least 1"


@pytest.mark.parametrize("n", [2, 3, 5])
@pytest.mark.parametrize("shape,other", [("diamond", "tri"), ("tri", "diamond"), ("rect", "square"), ("hex", "tri")])
def test_a_mark_in_another_shape_is_open_before_anybody_opens_the_questions(n, shape, other):
    """n doors, and one D3 in another symbol. The total is n and "at least" from the first moment, never n + 1"""
    for real in (False, True):
        s = row(n, "", "", kind=shape).tag("D3", 300, 450, other, "")
        if real:
            s.door("", 314, 470)
        w = World([s])
        if w.count() is None:           # too few to say which of the two shapes is the tag's: no number at all, and it says so
            assert shape == "hex" and [h for h in w.health if h["kind"] == "schedule_tag_not_proven" and h["subject"] == "D3"]
            continue
        assert w.count() == (n, "at least"), (real, w.count())
        w.prepare()
        assert w.count() == (n, "at least") and w.open()
        w.settle(yes if real else not_a_tag)
        assert w.count() == (n + int(real), "exact")


# ── a mark the app reads is not asked again, and its punctuation is its own ──────────────────────────────────────────────
@pytest.mark.parametrize("mark", ["D3:", "D3.", "D3"])
def test_a_colon_after_a_mark_is_not_other_text_over_it(mark):
    s = Sheet()
    for i in range(5):
        s.real("D3", 120 + 120 * i, 150, door="", tag="")
    s.door("", 614, 420).outline("hex", "", 600, 400, 1.3).text("", mark, 600, 400)
    w = World([s]).prepare()
    if w.count() != (6, "exact"):
        qs = w.open()
        assert w.count() == (5, "at least") and len(qs) == 1 and "other" not in (qs[0].get("callout") or "") + qs[0]["help"]
        assert w.settle(yes).count() == (6, "exact")


def test_no_place_the_app_already_reads_is_asked_about():
    """a tag with its size written in the same outline is read; the outline round it is not a second place"""
    s = row()
    s.door(DOORL, 614, 420).outline("hex", TAGL, 600, 400).text(TAGL, "D3", 600, 398, 5).text(TAGL, "36", 600, 404, 4)
    w = World([s]).prepare()
    qs = w.open()
    if w.count()[0] == 6:
        assert not [q for q in qs if q["kind"] != "complete"], [q["question"] for q in qs]


# ── a door with no tag ───────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_door_drawn_with_no_tag_leaves_the_others_counted_and_open():
    w = World([row().door(DOORL, 700, 600)])
    assert w.count() == (5, "at least") and w.count(scope="Building") == (5, "at least")
    t = [ln for ln in w.run(lambda: __import__("server")._takeoff_for("p1"))[0].lines if ln.tag.endswith("D3")]
    assert all("1 is drawn" in ln.check and "with no tag the app can read" in ln.check for ln in t), [ln.check for ln in t]


def test_two_floors_and_the_untagged_door_is_on_one():
    w = World([row(), Sheet("PROPOSED 2ND FLOOR PLAN").real("D3", 200, 200).real("D3", 400, 200).real("D3", 600, 200).door(DOORL, 700, 600)])
    assert w.count(level="1ST") == (5, "exact") and w.count(level="2ND") == (3, "at least") and w.count(scope="Building") == (8, "at least")


# ── the floor picture ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_floor_picture_shows_everything_that_is_drawn():
    """a person who says "every tag has a circle" answers for the sheet, so no drawn thing is outside the picture"""
    from lib.plan_page import open_page
    rng = random.Random(4)
    for _ in range(6):
        s = row(3, "", "")
        far = [(rng.uniform(40, 1180), rng.uniform(40, 750)) for _i in range(4)]
        for x, y in far:
            s.outline("hex", "", x, y).text("", "ZZ", x, y)
        w = World([s])
        pg = open_page(w.path, 1)
        x0, y0, x1, y1 = psq.floor_box(pg)
        pg.close()
        assert all(x0 <= x - 11 and x + 11 <= x1 and y0 <= y - 8 and y + 8 <= y1 for x, y in far)


# ── anything at all, on any drawing ──────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("seed", range(24))
def test_honest_answers_end_at_the_truth_and_nothing_is_ever_said_too_high(seed):
    """a random plan, layered or not: real doors in odd shapes, on odd layers, and look-alikes far from any door. The number
    is never above the truth; it is never "exact" and short; and truthful answers never make a wrong final number."""
    rng = random.Random(seed)
    layered = seed % 2 == 0
    lay = (lambda n: n) if layered else (lambda n: "")
    s, truth = Sheet(), []
    shape = rng.choice(["hex", "rect", "diamond"])
    n = rng.randint(4, 7)
    for i in range(n):
        s.real("D3", 100 + 140 * i, 150, shape, door=lay(DOORL), tag=lay(TAGL))
        truth.append((100 + 140 * i, 150))
    spots = [(x, y) for x in range(150, 1100, 190) for y in (330, 480, 630)]
    rng.shuffle(spots)
    for x, y in spots[:rng.randint(0, 3)]:                          # (a look-alike below is in a shape no real tag has)
        s.real("D3", x, y, rng.choice(["tri", shape]), door=lay(rng.choice(["AE-DOOR", "X-9", DOORL])), tag=lay(rng.choice([ANNO, TAGL])))
        truth.append((x, y))
    for x, y in spots[4:4 + rng.randint(0, 2)]:
        what = rng.choice(["symbol", "note"])
        s.tag("D3", x, y, "square", lay("A-FURN")) if what == "symbol" else s.text(lay("A-ANNO-NOTE"), "SEE D3 NOTE", x, y)
    w = World([s])

    def honest(got, when):
        if got is None:                 # which shape is the tag's could not be told: no number, never a wrong one
            assert not layered
            return
        assert got[0] <= len(truth), (when, got, len(truth))
        assert got[1] == "at least" or got[0] == len(truth), (when, got, len(truth))
    honest(w.count(), "read")
    honest(w.prepare().count(), "prepared")

    def say(q):
        if q["kind"] == "complete":
            return ("yes" if (w.count() or (0,))[0] == len(truth) else "not_sure"), None
        if q.get("members"):
            return "not_sure", None
        for d in list(w.db["plan_spot_questions"].docs) + list(w.db["plan_sheet_checks"].docs):
            for p in d.get("places") or d.get("spots") or []:
                if (d["_id"], p["id"]) == (q["group_id"], q["spot_id"]):
                    real = any(abs(p["x"] - x) < 12 and abs(p["y"] - y) < 12 for x, y in truth)
                    return ("yes" if real else "no"), ("D3" if real and q.get("marks") else None)
        raise AssertionError("a question about no place")
    for _ in range(8):
        qs = [q for q in w.open() if q.get("answer") is None]
        flat = [s_ for q in qs for s_ in (q.get("singles") or [q])]
        if not flat:
            break
        button, mark = say(flat[0])
        w.answer(flat[0], flat[0]["verdicts"][button], mark)
        honest(w.count(), f"after {flat[0]['question']} {button}")
