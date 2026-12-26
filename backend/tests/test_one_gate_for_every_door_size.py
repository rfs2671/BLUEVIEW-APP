"""ONE GATE FOR EVERY DOOR SIZE (lib.plan_size_gate). A printed figure is a door's confirmed width only when its line holds nothing but
a size and words a door's own width can have, and when it is that door's alone; or when the leaf that is drawn there measures it.
Whatever fails: the door is counted, the schedule's size stays, and its line says "size to confirm" with the figure, the place and
why. No test here lists the words that are bad: most of them are made up. Every drawing is generated.
Run alone: python -m pytest tests/test_one_gate_for_every_door_size.py"""
import math
import random
import re
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

fitz = pytest.importorskip("fitz")

import test_every_printed_width_is_accounted_for as acc  # noqa: E402
from lib import plan_size_questions as sq  # noqa: E402
from lib.plan_page import PlanPage  # noqa: E402

PT = 1.5                                            # points to an inch at 1/4" = 1'-0"
VIF = "WIDTH V.I.F."
_FONT = fitz.Font("helv")


class Drawing:
    """A plan made of plain lines: a wall is two lines with gaps, a door a thin box and a curve, a mark a word in a shape."""

    def __init__(self, layer="DOORS", eighth=False):
        self.p = PT / 2 if eighth else PT
        self.doc = fitz.open()
        self.page = self.doc.new_page(width=1600, height=1100)
        self.oc = self.doc.add_ocg(layer) if layer else 0
        self.text((1400, 1060), f"SCALE: 1/{8 if eighth else 4}\" = 1'-0\"", 9)

    def line(self, a, b, w=0.5, door=False):
        self.page.draw_line(a, b, color=(0, 0, 0), width=w, oc=self.oc if door else 0)

    def text(self, at, t, size=7.0):
        self.page.insert_text((at[0] - _FONT.text_length(t, size) / 2, at[1] + size * 0.36), t, fontsize=size, fontname="helv")

    def tag(self, at, mark, shape="hex", size=8.0):
        if shape == "hex":
            pts = [(at[0] + 14.3 * math.cos(math.radians(60 * i)), at[1] + 11 * math.sin(math.radians(60 * i))) for i in range(6)]
        else:
            pts = [(at[0] + x * 15, at[1] + y * 8) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        if shape == "circle":
            self.page.draw_circle(at, 12, color=(0, 0, 0), width=0.5)
        else:
            self.page.draw_polyline(pts, color=(0, 0, 0), width=0.5, closePath=True)
        self.text(at, mark, size)

    def door(self, hinge, wide, close=0, stands=-90):
        """The leaf shuts toward `close` degrees and stands open toward `stands`."""
        long, thick = wide * self.p, 1.75 * self.p
        at = lambda deg: (hinge[0] + long * math.cos(math.radians(deg)), hinge[1] + long * math.sin(math.radians(deg)))  # noqa: E731
        off = (math.cos(math.radians(close)) * thick, math.sin(math.radians(close)) * thick)
        tip = at(stands)
        box = [hinge, tip, (tip[0] + off[0], tip[1] + off[1]), (hinge[0] + off[0], hinge[1] + off[1])]
        for a, b in zip(box, box[1:] + box[:1]):
            self.line(a, b, 0.5, True)
        turn = (close - stands + 180) % 360 - 180
        arc = [at(stands + turn * i / 18) for i in range(19)]
        for a, b in zip(arc, arc[1:]):
            self.line(a, b, 0.3, True)

    def wall(self, x0, x1, y, gaps=()):
        half = 2.5 * self.p
        xs = [x0] + [v for g in sorted(gaps) for v in g] + [x1]
        for a, b in zip(xs[::2], xs[1::2]):
            for q in (-half, half):
                self.line((a, y + q), (b, y + q), 1.2)
            for e in (a, b):
                self.line((e, y - half), (e, y + half), 1.2)

    def read(self):
        path = str(Path(tempfile.mkdtemp()) / "plan.pdf")
        self.doc.save(path)
        return PlanPage(path, 1)


def _set(tmp_path, drawing, rows):
    return acc._job(tmp_path, [(acc.ONE, "A-900", acc.COLS, rows)], {acc.FIRST: drawing.read()})


def _of(items, mark):
    """(the widths the order gives its doors, whether it is asked, what its order lines say)."""
    held = [i for i in items if i.get("kind") in (sq.BY_DOOR, sq.DOUBT) and i["subject"] == mark]
    return [(round(w["width_in"], 1), w.get("leaves") or 1, w["count"]) for i in held for w in i.get("by_width") or []], \
        any(i.get("kind") == sq.DOUBT for i in held), acc._words(items, mark)


def _d3(tmp_path, build, note=VIF, cell="2'-10\" x 6'-8\"", eighth=False):
    """One plan with what `build` draws of type D-3, and one plain D-1 far from it."""
    d = Drawing(eighth=eighth)
    d.wall(1000, 1400, 800, [(1100, 1100 + 36 * d.p)])
    d.door((1100, 800), 36)
    d.tag((1100 + 18 * d.p, 825), "D-1")
    d.text((1100 + 18 * d.p, 843), '36"')
    build(d)
    return _of(_set(tmp_path, d, [["D-1", "3'-0\" x 6'-8\"", "HM", ""], ["D-3", cell, "WD", note]]), "D-3")


def _one(d, text, drawn=34, x=500, over=False, second=None):
    """A door in a wall, its mark on the side away from its swing and `text` right under the mark."""
    w = drawn * d.p
    d.wall(x - 100, x + 160, 500, [(x, x + w)])
    d.door((x, 500), drawn)
    d.tag((x + w / 2, 528), "D-3")
    d.text((x + w / 2, 546), text)
    if second:
        d.text((x + w / 2, 557), second)


# ── a figure is clean, or it is not proven ─────────────────────────────────

_rnd = random.Random(20261224)
MADE_UP = ["".join(_rnd.choice("BCDFGKLMNPRSTVZ") + _rnd.choice("AEIOU") for _ in range(_rnd.randint(2, 4))) for _ in range(8)]
NUMBERS = ["APT. 3-2", "APT 2-6", "UNIT 2-6", "ROOM 3-0", "STAIR 2-6", "SUITE 2-8", "BLDG 2-6"]
THINGS = ['42" PARAPET', 'T.O. PARAPET 42"', 'RAIL 42"', 'GUARDRAIL 42"', '36" RAMP', '24" TRENCH', '30" W.H.', '32" HDR', '4\'-0" HALL', '2\'-6" TO WALL', '30" ISLAND']


@pytest.mark.parametrize("text", NUMBERS + THINGS + [f'30" {w}' for w in MADE_UP[:4]] + [f"{w} 2'-6\"" for w in MADE_UP[4:]])
def test_a_figure_with_any_word_a_door_does_not_have_is_not_the_doors_width(tmp_path, text):
    by, asked, said = _d3(tmp_path, lambda d: _one(d, text))
    assert not by and not asked, (by, said)
    assert "2'-10\" doors 1 (size to confirm)" in said and "to confirm at 1 door" in said and "sheet A-101" in said, said
    assert re.search(r"\d['\"-]", said.split("Look at", 1)[1]) and "something else" in said, said


@pytest.mark.parametrize("text", ['30"', "2'-6\"", "2'-6\" x 6'-8\"", '30" WD', '30" WIDE', 'DOOR 30"', '30" V.I.F.', '30" TYP.', '30"W x 80"H'])
def test_a_clean_figure_of_one_door_is_its_width_whatever_the_leaf_is_drawn_at(tmp_path, text):
    by, asked, said = _d3(tmp_path, lambda d: _one(d, text))
    assert by == [(30, 1, 1)] and not asked and "to confirm" not in said, said


@pytest.mark.parametrize("name", ["W/D", "CORRIDOR", "SHELF", "CO", MADE_UP[0]])
def test_a_room_name_under_the_figure_does_not_spoil_it_where_the_leaf_is_that_wide(tmp_path, name):
    by, _asked, said = _d3(tmp_path, lambda d: _one(d, '30"', drawn=30, second=name))
    assert by == [(30, 1, 1)] and "to confirm" not in said, said
    by, _asked, said = _d3(tmp_path, lambda d: _one(d, '30"', drawn=34, second=name))
    assert not by and '30"' in said and "size to confirm" in said, said


@pytest.mark.parametrize("text", ['R.O. 30"', '30" M.O.', '30" FRAME'])
def test_a_rough_or_frame_size_is_no_door_size_even_where_the_leaf_is_that_wide(tmp_path, text):
    by, _asked, said = _d3(tmp_path, lambda d: _one(d, text, drawn=30))
    assert not by and '30"' in said, said


def test_many_doors_with_one_doubt_are_told_in_one_line(tmp_path):
    def eight(d):
        for i in range(8):
            _one(d, '42" PARAPET', x=140 + 260 * (i % 4)) if i < 4 else None
    by, _asked, said = _d3(tmp_path, eight)
    assert not by and "2'-10\" doors 4 (size to confirm)" in said and "to confirm at 4 doors" in said and said.count("PARAPET") <= 6, said


@pytest.mark.parametrize("ends", ["dot", "tick", "arrow", "none"])
@pytest.mark.parametrize("open_for_the_text", [True, False])
@pytest.mark.parametrize("inches, at", [(24, "room"), (42, "room"), (30, "mark"), (20, "mark")])
def test_the_length_of_a_line_that_is_drawn_at_a_door_is_not_the_doors_width(tmp_path, ends, open_for_the_text, inches, at):
    """However the line ends, and however short it is."""
    def build(d):
        w, long, text = 34 * d.p, inches * d.p, f"{inches // 12}'-{inches % 12}\""
        d.wall(300, 800, 500, [(500, 500 + w)])
        d.door((500, 500), 34)
        d.tag((500 + w / 2, 528), "D-3")
        x, y = 500 + w / 2, 435 if at == "room" else 550
        d.text((x, y), text)
        half, line = _FONT.text_length(text, 7) / 2 + 1.5, y if open_for_the_text else y + 5
        for a, b in [(x - long / 2, x - half), (x + half, x + long / 2)] if open_for_the_text else [(x - long / 2, x + long / 2)]:
            d.line((a, line), (b, line), 0.3)
        for e, s in ((x - long / 2, 1), (x + long / 2, -1)):
            if ends == "tick":
                d.line((e - 3, line + 3), (e + 3, line - 3), 0.7)
            elif ends == "arrow":
                d.line((e, line), (e + 4 * s, line - 1.4), 0.3)
                d.line((e, line), (e + 4 * s, line + 1.4), 0.3)
            elif ends == "dot":
                d.page.draw_circle((e, line), 1.1, color=(0, 0, 0), fill=(0, 0, 0), width=0.1)
    by, _asked, said = _d3(tmp_path, build)
    assert not by, said


# ── a mark beside its own leaf, or led to it ───────────────────────────────

@pytest.mark.parametrize("eighth", [False, True])
@pytest.mark.parametrize("out, up, led", [(26, 38, False), (32, 38, False), (28, 40, True), (26, 30, False)])
def test_a_mark_beside_its_own_open_leaf_names_that_door(tmp_path, eighth, out, up, led):
    def build(d):
        w = 36 * d.p
        d.wall(300, 800, 500, [(500, 500 + w)])
        d.door((500, 500), 36)
        d.text((500 + w / 2 + 3, 500 - w * 0.4), '36"', 6)
        at = (500 - out * d.p - (2 if eighth else 0), 500 - up * d.p)
        d.tag(at, "D-3")
        if led:
            d.line((at[0] + 13, at[1] + 3), (499, 500 - 30 * d.p), 0.3)
    by, _asked, said = _d3(tmp_path, build, eighth=eighth)
    assert by == [(36, 1, 1)], said


# ── a figure two doors could own ───────────────────────────────────────────

def _hall(drawn3, drawn4, at):
    """Two single doors in the two walls of a hall, one figure in the hall between their marks."""
    def build(d):
        w3, w4 = drawn3 * d.p, drawn4 * d.p
        d.wall(300, 900, 450, [(500, 500 + w3)])
        d.wall(300, 900, 540, [(500, 500 + w4)])
        d.door((500, 450), drawn3, 0, -90)
        d.door((500, 540), drawn4, 0, 90)
        d.tag((500 + w3 / 2, 430 + 38), "D-3")
        d.tag((500 + w4 / 2, 522), "D-4")
        d.text((500 + at[0], at[1]), '30"')
    return build


def _two(tmp_path, build, note=VIF):
    d = Drawing()
    build(d)
    items = _set(tmp_path, d, [["D-3", "2'-10\" x 6'-8\"", "WD", note], ["D-4", "3'-0\" x 6'-8\"", "WD", note]])
    return _of(items, "D-3"), _of(items, "D-4")


def test_a_figure_between_two_doors_is_confirmed_for_neither(tmp_path):
    (by3, _a, said3), (by4, _b, said4) = _two(tmp_path, _hall(34, 36, (53, 495)))
    assert not by3 and not by4 and "to confirm" in said3 + said4 and '30"' in said3 + said4, (said3, said4)
    assert "next door" in said3 + said4


def test_the_leaf_that_is_drawn_that_wide_settles_whose_it_is(tmp_path):
    (by3, _a, _s3), (by4, _b, _s4) = _two(tmp_path, _hall(30, 36, (53, 495)))
    assert by4 == [] and by3 in ([(30, 1, 1)], []), (by3, by4)


# ── two single doors are no pair, and a pair that is not proven is not settled ──

@pytest.mark.parametrize("note", [VIF, ""])
def test_two_doors_with_a_pier_between_them_are_two_doors(tmp_path, note):
    def build(d):
        w = 32 * d.p
        d.wall(250, 950, 500, [(500, 500 + w), (512 + w, 512 + 2 * w)])
        d.door((500, 500), 32, 0, -90)
        d.door((512 + 2 * w, 500), 32, 180, -90)
        for x in (500, 512 + w):
            d.tag((x + w / 2, 528), "D-3")
            d.text((x + w / 2, 546), '32"')
    by, asked, said = _d3(tmp_path, build, note)
    assert all(leaves == 1 for _w, leaves, _n in by) and by == [(32, 1, 2)], (by, asked, said)


def _corridor_of(tmp_path, doors, marks, figures, sizes):
    """Two walls with a corridor between them, y 500 and y 590. doors: (hinge x, wall, inches, shuts to the right, opens up)."""
    d = Drawing()
    for y in (500, 590):
        d.wall(300, 760, y, sorted(sorted((x, x + (1 if right else -1) * w * d.p)) for x, wall, w, right, _up in doors if wall == y))
    for x, y, w, right, up in doors:
        d.door((x, y), w, 0 if right else 180, -90 if up else 90)
    for m, at in marks.items():
        d.tag(at, m, "box")
    for t, at in figures:
        d.text(at, t, 6.0)
    items = _set(tmp_path, d, [[m, f"{v} x 6'-8\"", "WD", VIF] for m, v in sizes.items()])
    return {m: _of(items, m) for m in sizes}


def test_doors_hung_back_to_back_and_over_a_short_pier_each_keep_the_figure_in_their_own_swing(tmp_path):
    """The leaf of the first is as wide as the figure of the second: that makes it no figure of the first."""
    got = _corridor_of(tmp_path, [(504, 590, 30, False, True), (510, 590, 34, True, True), (618, 590, 34, False, True), (504, 500, 24, True, True)],
                       {"D-3": (482, 614), "D-5": (536, 614), "D-7": (594, 614), "D-6": (521, 524)},
                       [('28"', (479, 571)), ("2'-6\"", (539, 571)), ("3'-0\"", (590, 571))],
                       {"D-3": "2'-10\"", "D-5": "2'-8\"", "D-7": "2'-8\"", "D-6": "2'-6\""})
    assert [got[m][0] for m in ("D-3", "D-5", "D-7")] == [[(28, 1, 1)], [(30, 1, 1)], [(36, 1, 1)]], got
    assert not got["D-6"][0] and "to confirm" not in got["D-6"][2], got["D-6"]


def test_marks_that_all_stand_one_door_off_go_each_to_its_own_door(tmp_path):
    """The mark of the last one is left at no door, and no door is told the size of the next one."""
    got = _corridor_of(tmp_path, [(472, 500, 28, True, False), (534, 500, 30, True, True), (461, 590, 32, True, False), (554, 590, 34, True, True)],
                       {"D-4": (492, 476), "D-6": (556, 524), "D-3": (484, 566), "D-5": (578, 614)},
                       [('32"', (487, 611)), ('34"', (581, 571))],
                       {"D-4": "2'-4\"", "D-6": "2'-6\"", "D-3": "3'-0\"", "D-5": "2'-6\""})
    assert got["D-5"][0] == [(34, 1, 1)] and not got["D-4"][0] and not got["D-6"][0], got
    assert "34\"" not in got["D-4"][2] + got["D-6"][2] and (got["D-3"][0] == [(32, 1, 1)] or '32"' in got["D-3"][2]), got


# ── a width beside the mark of a door whose leaf cannot be read ────────────

@pytest.mark.parametrize("shape", ["hex", "box", "circle"])
@pytest.mark.parametrize("text, dx, dy", [('30"', 27, 0), ('30"', 31, 0), ("4'-6\"", 0, 18), ("5'-0\"", 0, 18), ('30"', 0, 18)])
def test_a_width_at_the_mark_of_a_door_that_is_not_read_is_named(tmp_path, shape, text, dx, dy):
    def build(d):
        w = 30 * d.p
        d.wall(300, 800, 500, [(500, 500 + w)])
        d.tag((500 + w / 2, 528), "D-3", shape)
        d.text((500 + w / 2 + dx, 528 + dy), text)
    _by, _asked, said = _d3(tmp_path, build)
    assert text in said or f'{sq._inch(30)}' in said, said


@pytest.mark.parametrize("text", ["2-8", "2'-8\"", '32"'])
def test_a_width_between_two_marks_is_named_and_not_lost(tmp_path, text):
    """It stands beside the one mark and over the other one, and in no door's swing."""
    got = _corridor_of(tmp_path, [(408, 500, 32, True, True), (444, 590, 24, True, False)], {"D-4": (432, 531), "D-3": (460, 552)}, [(text, (460, 533))],
                       {"D-4": "3'-0\"", "D-3": "2'-0\""})
    assert not got["D-3"][0] and (got["D-4"][0] == [(32, 1, 1)] or text in got["D-4"][2] and "to confirm" in got["D-4"][2]), got


# ── a question a person has touched stays on the screen ────────────────────

def _q(tag, count, **more):
    return dict({"track": "filed", "tag": tag, "count": count, "group_id": f"g-{tag}", "picked": None, "answer": None, "waiting": False}, **more)


@pytest.mark.parametrize("touched", [{"answer": "architect", "waiting": True, "picked": "architect"}, {"answer": "plan:1x36", "picked": "plan:1x36"}])
def test_an_answered_question_never_drops_off_the_screen(touched):
    many = [_q("D-1", 80), _q("D-2", 60), _q("D-4", 40), _q("D-5", 30), _q("D-9", 1, **touched)]
    shown = [q["tag"] for q in sq.limit(many)]
    assert "D-9" in shown and "D-1" in shown, shown
    assert len([t for t in shown if t != "D-9"]) <= 3


def test_no_more_than_three_new_questions_are_shown():
    assert len(sq.limit([_q(f"D-{i}", 50 - i) for i in range(1, 9)])) == 3


# ── any corridor at all ────────────────────────────────────────────────────

def _spelled(r, w):
    feet = f"{w // 12}'-{w % 12}\""
    return r.choice([f'{w}"', feet, feet, f"{w // 12}-{w % 12}", feet.replace("-", ""), f"{feet}x6'-8\"", f'{w}"x80"', f'{w}" WD'])


def _corridor(seed):
    """Doors at random on the two sides of a hall, each with its mark, most with a width, every text nearer to its own door than to
    another one and out of the others' swing. (the plan, the rows, {mark: (the width printed at it, the schedule's, as printed)}) or None."""
    r = random.Random(seed)
    hall, d, style = r.choice((42, 48, 60)) * PT, Drawing(r.choice(("DOORS", ""))), r.choice(("under", "over", "beside", "leaf", "mixed"))
    vif, walls, xs, gaps = r.random() < 0.6, (500, 500 + hall), {0: 330.0, 1: 350.0}, {0: [], 1: []}
    rows, truth, held, own, doors = [], {}, [], [], []
    hit = lambda a, b: a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]       # noqa: E731
    for i in range(1, r.randint(4, 7) + 1):
        w, side = r.choice((24, 28, 30, 32, 34, 36)), i % 2
        drawn, x = r.choice((w, w, w, w, 34, 30)), xs[side] + r.choice((6, 20, 45))
        long, y, out = drawn * PT, walls[side], -1 if side == 0 else 1
        way = -out if r.random() < 0.3 else out
        flip, mid, xs[side] = r.random() < 0.5, x + long / 2, x + long
        gaps[side].append((x, x + long))
        doors.append(((x + long, y) if flip else (x, y), drawn, 180 if flip else 0, 90 * way))
        text = _spelled(r, w) if r.random() < 0.75 else None
        how = style if style != "mixed" else r.choice(("under", "over", "beside", "leaf"))
        for back in (24, 22, 27):
            at = (mid, y - way * back)
            half = _FONT.text_length(text or "", 7) / 2
            c = {"under": (at[0], at[1] + 17), "over": (at[0], at[1] - 17), "beside": (at[0] + half + 18, at[1]), "leaf": (mid, y + way * 20)}[how]
            mine = [(at[0] - 15, at[1] - 12, at[0] + 15, at[1] + 12)] + ([(c[0] - half - 1, c[1] - 4, c[0] + half + 1, c[1] + 4)] if text else [])
            if not any(hit(a, b) for a in mine for b in held):
                break
        else:
            return None
        held += mine
        own.append((mine, (mid, y)))
        d.tag(at, f"D-{i}")
        if text:
            d.text(c, text)
        said = r.choice((w, w, 30, 32, 34, 36)) if vif else r.choice((w, w, w, 30, 36))
        rows.append([f"D-{i}", f"{said // 12}'-{said % 12}\" x 6'-8\"", "WD", VIF if vif else ""])
        truth[f"D-{i}"] = (w if text else None, said, text)
    for i, (mine, home) in enumerate(own):
        for b in mine:
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            for j, (h, w, close, stands) in enumerate(doors):
                if j != i:
                    ax, ay = sorted((h[0], h[0] + (1 if close == 0 else -1) * w * PT)), sorted((h[1], h[1] + stands / 90 * w * PT))
                    if math.dist(c, home) > 0.7 * math.dist(c, own[j][1]) or hit(b, (ax[0] - 2, ay[0], ax[1] + 2, ay[1])):
                        return None
    for h, w, close, stands in doors:
        d.door(h, w, close, stands)
    for side in (0, 1):
        d.wall(280, max(xs.values()) + 60, walls[side], gaps[side])
    return d, rows, truth


@pytest.mark.parametrize("block", range(6))
def test_no_door_of_any_corridor_is_given_a_width_that_is_not_its_own(tmp_path, block):
    """What is stated is right; what is not stated is said."""
    seen = right = 0
    for seed in range(7000 + 60 * block, 7060 + 60 * block):
        made = _corridor(seed)
        if not made:
            continue
        d, rows, truth = made
        items = _set(tmp_path, d, rows)
        for mark, (printed, said, text) in truth.items():
            by, asked, words = _of(items, mark)
            seen += 1
            for w, leaves, _n in by:
                assert (abs(w - (printed or said)) < 0.6 and leaves == 1), (seed, mark, text, by, words)
            if printed and printed != said and not by:
                assert "to confirm" in words or "not used" in words, (seed, mark, text, words)
            right += bool(by)
    assert seen >= 20 and right >= 5
