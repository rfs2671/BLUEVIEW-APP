"""THE HOLES OF DUCTS, SPRINKLER AND STANDPIPE RISERS, on made-up plans of many shapes (no customer drawing): what a mechanical or sprinkler plan draws going
up or down, which slab it goes through, its size, and what is not placed and why. They stand beside the pipes' sleeves and are never counted with them."""
from __future__ import annotations

import copy
import io
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_shop_drawing_places as F  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402
from lib import plan_sleeve_duct_sheet as DS  # noqa: E402
from lib import plan_sleeve_ducts as DU  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

PPI = F.PPI


# ── a made-up page ──────────────────────────────────────────────────────────

class Page:
    """A plan drawn by hand: boxes, rings, notes with their leaders."""
    width, height, rotation = 1200.0, 900.0, 0

    def __init__(self):
        self.drawings, self.directed_word_boxes = [], []

    @property
    def words(self):
        return [(w[0], (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in self.directed_word_boxes]

    directed_words = words

    def close(self):
        pass

    def path(self, items, filled=False, layer="M-DUCT", colour=(0, 0, 0)):
        ps = [p for it in items for p in it[1:]]
        xs, ys = [p[0] for p in ps], [p[1] for p in ps]
        self.drawings.append({"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": layer, "filled": filled, "colour": colour, "width": 0.5})

    def line(self, *pts, **k):
        self.path([("l", a, b) for a, b in zip(pts, pts[1:])], **k)

    def box(self, x, y, w, h, turn=0.0, cross=1, **k):
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        q = [(x + a * c - b * s, y + a * s + b * c) for a, b in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
        self.line(*q, q[0], **k)
        if cross:
            self.line(q[0], q[2], **k)
        if cross > 1:
            self.line(q[1], q[3], **k)

    def ring(self, x, y, r, slash=False, **k):
        p = [(x + r * math.cos(i * math.tau / 24), y + r * math.sin(i * math.tau / 24)) for i in range(25)]
        self.line(*p, **k)
        if slash:
            self.line((x - 0.707 * r, y - 0.707 * r), (x + 0.707 * r, y + 0.707 * r), **k)

    def note(self, x, y, lines, to=None, high=6.0):
        """Lines of words from (x, y); a leader from their left middle to the outline at `to` (its middle and how far from it the arrow stops)."""
        for i, t in enumerate(lines):
            px = x
            for w in t.split(" "):
                wide = 0.6 * high * len(w)
                self.directed_word_boxes.append((w, px, y + i * 1.3 * high, px + wide, y + i * 1.3 * high + high, "ltr"))
                px += wide + 0.4 * high
        if to:
            (tx, ty), off = to
            a = (x - 2.0, y + high / 2)
            d = math.dist(a, (tx, ty))
            u = ((tx - a[0]) / d, (ty - a[1]) / d)
            tip = (tx - u[0] * off, ty - u[1] * off)
            back = (tip[0] - 6 * u[0], tip[1] - 6 * u[1])
            self.line(a, back)
            self.path([("l", tip, (back[0] - 1.2 * u[1], back[1] + 1.2 * u[0])), ("l", (back[0] - 1.2 * u[1], back[1] + 1.2 * u[0]), (back[0] + 1.2 * u[1], back[1] - 1.2 * u[0])),
                       ("l", (back[0] + 1.2 * u[1], back[1] - 1.2 * u[0]), tip)], filled=True)


# ── what a note says ────────────────────────────────────────────────────────

@pytest.mark.parametrize("lines, says", [
    (['12"X8" UP'], [("up", (12, 8))]), (["12X8 DN"], [("down", (12, 8))]), (['10"X8"UP', '8"X8"DN'], [("up", (10, 8)), ("down", (8, 8))]), (["UP & DN 14 X 6"], [("up", (14, 6)), ("down", (14, 6))]),
    (["6Ø UP/DN"], [("up", (6,)), ("down", (6,))]), (['8" DIA. DN'], [("down", (8,))]), (['4" STANDPIPE RISER', 'UP/DN W/ 2 1/2" HOSE VALVE'], [("up", (4,)), ("down", (4,))]), (['2 1/2" SPR RISER DN'], [("down", (2.5,))])])
def test_a_note_says_its_size_for_the_direction_it_is_written_with(lines, says):
    assert [(s["way"], tuple(s["size"])) for s in D.parse(lines)["says"]] == says


@pytest.mark.parametrize("lines", [["12X8"], ["350 CFM"], ["UP"], ["UP 16R @ 7 1/2\""], ["EF-1", "110 CFM"], ["DN"]])
def test_words_without_a_size_and_a_direction_are_no_riser(lines):
    assert D.parse(lines) is None


def test_a_note_with_more_than_the_vocabulary_is_not_guessed_at():
    assert D.parse(["12X8 UP SEE ALTERNATE"])["odd"]


def test_a_note_of_a_typical_plan_is_read_floor_by_floor():
    says = D.parse(["5FL 8X6 DN 8X8 UP", "6,7FL 10X8 DN"])["says"]
    assert [(s["floors"], s["way"], s["size"]) for s in says] == [((5,), "down", (8, 6)), ((5,), "up", (8, 8)), ((6, 7), "down", (10, 8))]


# ── the outline a note is written for ───────────────────────────────────────

def _drawn(seed):
    """A plan with ducts of random size, place and turn, each with a note; registers, dimensions and another trade's boxes between them."""
    r, pg, want, held = random.Random(seed), Page(), [], []

    def free(x, y):
        ok = all(math.dist((x, y), q) > 95 for q in held)
        held.extend([(x, y)] if ok else [])
        return ok
    while len(want) < 6:
        x, y = r.uniform(80, 1100), r.uniform(80, 820)
        if not free(x, y):
            continue
        round_, way = r.random() < 0.3, r.choice(["UP", "DN", "UP/DN", "UP & DN"])
        if round_:
            d = r.choice([4, 6, 8, 10, 12])
            pg.ring(x, y, d * PPI / 2, slash=True)
            text, size, reach = f"{d}{r.choice(['Ø', chr(34) + ' DIA'])} {way}", (d,), d * PPI / 2
        else:
            w, h = r.choice([6, 8, 10, 12, 16]), r.choice([6, 8, 10])
            pg.box(x, y, w * PPI, h * PPI, turn=r.choice([0, 0, 90, 7, -23]), cross=r.choice([1, 2]))
            text, size, reach = f"{w}{r.choice(['X', ' X ', chr(34) + 'X'])}{h} {way}", (w, h), min(w, h) * PPI / 2
        dx = r.choice([26, 32])
        pg.note(x + dx, y - r.uniform(14, 30), [text], to=((x, y), reach + 0.5))
        want.append(((x, y), size, way))
    for _ in range(8):                                             # registers and fans: no size with a direction
        x, y = r.uniform(80, 1100), r.uniform(80, 820)
        if free(x, y):
            pg.box(x, y, 18, 18, cross=2)
            pg.note(x + 16, y - 20, ["EF-1", f"{r.randint(5, 40) * 10} CFM"], to=((x, y), 9))
    for _ in range(4):                                             # the background another trade drew
        x, y = r.uniform(80, 1100), r.uniform(80, 820)
        if free(x, y):
            pg.box(x, y, 12, 12, colour=(200, 200, 200))
    return pg, want


@pytest.mark.parametrize("seed", range(40))
def test_every_duct_with_a_note_is_found_at_its_own_outline_and_nothing_else(seed):
    pg, want = _drawn(seed)
    got = D.read(pg, True)
    assert len(got["marks"]) + len(got["lost"]) == len(want)                       # none dropped in silence, none made of a register
    for m in got["marks"]:
        at, size, way = min(want, key=lambda w: math.dist(w[0], m["at"]))
        assert math.dist(at, m["at"]) < 0.6 and tuple(m["says"][0]["size"]) == size
        assert {s["way"] for s in m["says"]} == {"UP": {"up"}, "DN": {"down"}}.get(way, {"up", "down"})
    assert len(got["marks"]) >= len(want) - 1


def test_a_leader_that_ends_at_nothing_or_between_two_ducts_gives_no_place():
    pg = Page()
    pg.note(300, 300, ["12X8 DN"], to=((250, 340), 0))
    pg.box(600, 340, 18, 12)
    pg.box(600, 352, 18, 12)
    pg.note(650, 320, ["12X8 UP"], to=((610, 346), 0))
    got = D.read(pg, True)
    assert not got["marks"] and len(got["lost"]) == 2 and all(x["why"] for x in got["lost"])


def test_plain_rings_in_a_row_with_one_note_are_handed_on_as_more_of_the_same():
    pg = Page()
    for k in range(5):
        pg.ring(400, 300 + 9 * k, 3)
    pg.note(430, 280, ["4Ø UP"], to=((400, 300), 3))
    m, = D.read(pg, True)["marks"]
    assert len(m["alike"]) == 4


def test_a_sprinkler_riser_is_a_ring_and_a_duct_note_on_its_plan_is_not():
    pg = Page()
    pg.ring(400, 300, 3.0)
    pg.note(430, 270, ['4" STANDPIPE RISER', "UP/DN"], to=((400, 300), 3))
    pg.box(700, 300, 18, 12)
    pg.note(740, 270, ["12X8 UP"], to=((700, 300), 6))
    m, = D.read(pg, False)["marks"]
    assert (m["service"], m["shape"]) == ("standpipe", "round") and math.dist(m["at"], (400, 300)) < 0.6


# ── lettering drawn as strokes: a small x, the diameter sign, a figure that cannot be read ──

def _stroked(pg, text, x, y, h=6.0):
    """One line of stroke lettering, the small x and the diameter sign as CAD fonts cut them; `~` is a scrawl nobody can read."""
    from lib import plan_stroke_text as T
    for ch in text:
        k, polys = h / 21.0, []
        if ch == '"':
            polys = [[(0, -1.0), (0.4, 0.4)], [(1.4, -1.0), (1.8, 0.4)]]
        elif ch == "-":
            polys = [[(0.05 * h, 0.57 * h), (0.55 * h, 0.57 * h)]]
        elif ch == "x":
            polys = [[(0, 0.35 * h), (0.5 * h, h)], [(0.5 * h, 0.35 * h), (0, h)]]
        elif ch == "Ø":
            ring = [(0.25 * h + 0.24 * h * math.cos(i * math.tau / 16), 0.62 * h + 0.36 * h * math.sin(i * math.tau / 16)) for i in range(17)]
            polys = [ring, [(0.05 * h, h), (0.45 * h, 0.22 * h)]]
        elif ch == "~":
            polys = [[(0, 0), (0.5 * h, 0.2 * h), (0.1 * h, 0.35 * h), (0.5 * h, 0.7 * h), (0, 0.8 * h), (0.5 * h, h)]]
        elif ch != " ":
            polys = [[((float(a) - 3) * k, (21 - float(b)) * k) for a, b in (p.split(",") for p in st.split())] for st in T._FONT[ch].split("|")]
        for pl in polys:
            pg.line(*[(x + a, y + b) for a, b in pl])
        x += (0.35 if ch == '"' else 0.45 if ch == " " else 0.95 if ch.isalpha() and ch != "x" else 0.82) * h


@pytest.mark.parametrize("text, says", [('12"X8"DN', [("down", (12, 8))]), ('16"x8"UP', [("up", (16, 8))]), ('10"x6"UP', [("up", (10, 6))]), ('8"ØDN', [("down", (8,))]), ('6ØUP', [("up", (6,))])])
def test_a_note_in_stroke_lettering_is_read_with_its_small_x_and_its_diameter_sign(text, says):
    pg = Page()
    pg.box(300, 340, 24, 15, cross=2) if len(says[0][1]) == 2 else pg.ring(300, 340, 6, slash=True)
    _stroked(pg, text, 340, 300)
    pg.note(340, 300, [], to=((300, 340), 7.6 if len(says[0][1]) == 2 else 6.2))
    m, = D.read(pg, True)["marks"]
    assert [(x["way"], tuple(x["size"])) for x in m["says"]] == says and math.dist(m["at"], (300, 340)) < 0.6


def test_a_duct_whose_size_cannot_be_read_is_kept_with_its_size_to_confirm():
    pg = Page()
    pg.box(300, 340, 24, 15, cross=2)
    _stroked(pg, '1~"X8"DN', 340, 300)
    pg.note(340, 300, [], to=((300, 340), 7.6))
    m, = D.read(pg, True)["marks"]
    assert [(x["way"], x["size"], x["kind"]) for x in m["says"]] == [("down", None, D.SMUDGED)]
    r, = floors([sheet("2", [mark(300, 60, "1?X8 DN", 12, 8)])])["2"]["ducts"]
    assert r["size"]["status"] == "to_confirm" and r["size"]["text"] is None and r["hole"]["text"] is None and "could not be read in full" in r["confirm"][0]


def test_a_size_printed_wrong_is_not_filled_in_from_the_other_direction():
    p = D.parse(['14"X8"UP', "12'X8\"DN"])
    assert [(s["way"], s["size"]) for s in p["says"]] == [("up", (14, 8)), ("down", None)]
    low = sheet("1", [mark(300, 60, "12X8 UP", 12, 8)])
    r, = floors([low, sheet("2", [mark(300, 60, "14X8 UP / 12'X8\" DN", 14, 8)])])["2"]["ducts"]
    assert r["size"]["text"] == "12 x 8 in" and any("could not be read in full" in c for c in r["confirm"])       # the plan below prints it, and the sheet says to check


def test_the_name_in_a_tag_is_read_whole_and_without_the_background():
    pg = Page()
    pg.box(300, 340, 24, 15, cross=2)
    pg.ring(380, 303, 12)
    pg.line((368, 303), (392, 303))
    _stroked(pg, "TE", 376, 294, h=6)
    _stroked(pg, "10-125", 368.2, 305.6, h=5)                       # its first figure stands on the ring
    pg.note(371, 297, ["S"])                                        # a room's letter under it
    _stroked(pg, '12"X8"DN', 396, 300)
    pg.line((368, 303), (344, 303))
    pg.note(346, 300, [], to=((300, 340), 10))
    m, = D.read(pg, True)["marks"]
    assert m["tag"] == "TE 10-125" and m["says"][0]["size"] == (12, 8)


def test_a_tagged_duct_without_a_note_that_can_be_read_is_named():
    pg = Page()
    pg.box(300, 340, 24, 15, cross=2)
    pg.ring(360, 300, 12)
    pg.line((348, 300), (340, 300))
    pg.note(342, 297, [], to=((300, 340), 9))
    got = D.read(pg, True)
    assert not got["marks"]
    x, = got["lost"]
    assert math.dist(x["at"], (300, 340)) < 0.6
    d = floors([sheet("2", lost=[dict(x, at=[450, 90])])])["2"]
    assert not d["ducts"] and any("no size with UP or DN could be read beside its tag" in t for t in reasons(d))


# ── which slab ──────────────────────────────────────────────────────────────

def mark(x, y, note, w=None, h=None, d=None, **k):
    """A mark at (x, y) real inches, drawn w x h or d inches."""
    p = D.parse(note.split(" / "))
    return dict({"lines": note.split(" / "), "note_box": [0, 0, 1, 1], "says": p["says"], "service": p["service"], "chute": False, "more": "", "tag": None, "at": [x * PPI, y * PPI], "shape": "round" if d else "rect",
                 "w": w and w * PPI, "h": h and h * PPI, "d": d and d * PPI, "turn": 0.0, "together": 1, "alike": []}, **k)


def sheet(f, marks=(), trade="mechanical", ok=True, boxes=(), rings=(), lost=(), why_not=None, **reg):
    fs = [f] if isinstance(f, str) else list(f)
    name = ("M-10" if trade == "mechanical" else "SP-10") + fs[0]
    view = dict({"usable": ok, "scale": 1.0, "dx": 0.0, "dy": 0.0, "rms_in": 0.002}, **({} if ok else {"refused": "registration not confident: margin 1.0 under 1.30 over the second peak"}), **reg)
    return {"page_id": name, "sheet": name, "title": "PLAN", "trade": trade, "floors": fs, "regs": {f"A{x}": view for x in fs}, "marks": list(marks), "lost": list(lost), "why_not": why_not,
            "boxes": [{"at": [x * PPI, y * PPI], "w": w * PPI, "h": h * PPI, "turn": 0.0} for x, y, w, h in boxes], "rings": [[x * PPI, y * PPI, r * PPI] for x, y, r in rings], "file_name": "m.pdf", "page_number": 1}


PIPES = [F.riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in "123"]


def held(sheets, plumbing=PIPES, floors="123", structure=None):
    st = [m for f in floors for m in F.columns(f)] if structure is None else structure
    return {"plumbing": plumbing, "structure": st, "scales": {f"A{f}": PPI for f in floors}, "titles": {}, "grids": {f"S{f}": F.GRID for f in floors}, "rules": [], "page_sizes": {}, "proofs": {}, "shifts": [],
            "trades": {"sheets": sheets}}


def floors(sheets, answers=None, rule=None, **k):
    person = {"rule": rule, "answers": [{"id": i, "value": v} for i, v in (answers or {}).items()]}
    return {d["floor"]["key"]: d for d in S.floors(S.unpack(S.pack(held(sheets, **k))), person)}


def reasons(d, settled=False):
    return [n["reason"] for n in d["duct_info"]["not_placed"] if n["settled"] == settled]


def test_a_duct_crosses_the_slab_it_comes_up_through_and_not_the_one_it_starts_on():
    d = floors([sheet("1", [mark(300, 60, "12X8 UP", 12, 8)]), sheet("2", [mark(300.5, 60, "10X8 UP / 12X8 DN", 12, 8)]), sheet("3", [mark(300, 60, "10X8 DN", 10, 8)])])
    assert not d["1"]["ducts"] and "goes only up from here" in reasons(d["1"], True)[0]
    two, = d["2"]["ducts"]
    three, = d["3"]["ducts"]
    assert (two["no"], two["size"]["text"], two["basis"]) == ("D-1", "12 x 8 in", "both_floors") and three["size"]["text"] == "10 x 8 in"
    assert two["dims"]["x"]["distance_in"] and any("fire damper" in c for c in two["confirm"])


def test_the_pipes_and_their_count_are_what_they_were():
    ducts = [sheet(f, [mark(300, 60, "12X8 UP/DN", 12, 8)]) for f in "123"]
    with_, without = floors(ducts), {d["floor"]["key"]: d for d in S.floors({k: v for k, v in held([]).items() if k != "trades"})}
    for f in "123":
        assert with_[f]["sleeves"] == without[f]["sleeves"] and with_[f]["counts"] == without[f]["counts"] and with_[f]["not_placed"] == without[f]["not_placed"]
        assert without[f]["ducts"] == [] and any(t.startswith("PLUMBING ONLY.") for t in without[f]["not_read"]) and not any(t.startswith("PLUMBING ONLY.") for t in with_[f]["not_read"])


def test_a_mark_without_a_note_over_a_duct_that_goes_up_is_that_duct_and_nothing_there_is_asked():
    low = sheet("1", [mark(300, 60, "12X8 UP", 12, 8), mark(500, 60, "8X8 UP", 8, 8)])
    d = floors([low, sheet("2", boxes=[(300, 61, 12, 8)])])["2"]
    assert [r["size"]["text"] for r in d["ducts"]] == ["12 x 8 in"]
    q, = [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert q["at_pt"] and "8 x 8 in" in q["text"] and any("draws nothing there" in t for t in reasons(d))
    assert len(floors([low, sheet("2", boxes=[(300, 61, 12, 8)])], {q["id"]: "yes"})["2"]["ducts"]) == 2
    no = floors([low, sheet("2", boxes=[(300, 61, 12, 8)])], {q["id"]: "no"})["2"]
    assert len(no["ducts"]) == 1 and any("a person said" in t for t in reasons(no, True)) and not reasons(no)


def test_a_small_box_is_not_the_mark_of_a_large_duct():
    d = floors([sheet("1", [mark(300, 60, "24X12 UP", 24, 12)]), sheet("2", boxes=[(300, 60, 6, 6)])])["2"]
    assert not d["ducts"] and any(q["id"].startswith("duct:") for q in d["questions"])


def test_two_plans_that_print_two_sizes_leave_the_size_to_confirm():
    r, = floors([sheet("1", [mark(300, 60, "10X6 UP", 10, 6)]), sheet("2", [mark(300, 60, "8X8 DN", 8, 8)])])["2"]["ducts"]
    assert r["size"]["status"] == "to_confirm" and not r["size"]["text"] and not r["hole"]["text"] and "10 x 6 in" in r["confirm"][0] and "8 x 8 in" in r["confirm"][0]


def test_the_hole_of_a_duct_waits_for_a_rule_that_speaks_of_ducts():
    sh = [sheet("1", [mark(300, 60, "12X8 UP", 12, 8)]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8)])]
    bare = floors(sh)["2"]
    assert bare["ducts"][0]["hole"]["text"] is None and sum(q["id"] == "duct_rule" for q in bare["questions"]) == 1
    yes = floors(sh, {"duct_rule": "yes"})["2"]
    assert yes["ducts"][0]["hole"]["text"] == "14 x 10 in" and not any(q["id"] == "duct_rule" for q in yes["questions"])
    pipes = {"source": "project_note", "add_in": 0.5, "quote": "OPENINGS 1/2 INCH GREATER THAN THE PIPE"}
    assert DU._duct_add(pipes, {}) is None and DU._duct_add(dict(pipes, quote="OPENINGS 1 INCH GREATER THAN THE DUCT", add_in=1.0), {}) == 1.0


def test_a_sheet_that_cannot_be_used_is_named_and_its_ducts_are_listed_not_drawn():
    lost = dict(mark(700, 60, "8X6 DN", 8, 6), why="no leader could be followed from its note")
    d = floors([sheet("1", [mark(300, 60, "12X8 UP", 12, 8)]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8)], ok=False), sheet("3", lost=[lost])])
    two = d["2"]
    assert any("M-102" in t and "NOT USED" in t for t in two["not_read"]) and not any("registration" in t for t in two["not_read"] + reasons(two))
    why, = reasons(two)                                                            # no tag, and nothing beside it: that the two are one duct is likely, and not proven
    assert "12X8 DN" in why and "M-102 was not used" in why and "same size is drawn, D-1," in why and not reasons(two, True)
    r, = two["ducts"]                                                              # the plan below still shows it going up: drawn, and said to be known from there only
    assert r["basis"] == "up_note" and r["doubt"]
    assert not d["3"]["ducts"] and any("no leader could be followed" in t for t in reasons(d["3"]))


@pytest.mark.parametrize("trade, note, what", [("mechanical", "12X8 UP", "mechanical"), ("sprinkler", '2" SPR RISER UP', "sprinkler")])
@pytest.mark.parametrize("off", [0, 30, 57, 62, 240, 900])
def test_a_hole_only_the_floor_below_shows_is_not_drawn_where_this_floor_does_not_reach(trade, note, what, off):
    """A bulkhead over a part of the roof, or a floor that steps back: the riser goes up beside it."""
    def small(f, x0, y0):
        return [F.member(f, "column", x0 + x, y0 + y, x0 + x + 12, y0 + y + 12, tag=f"B{i}") for i, (x, y) in enumerate([(0, 0), (150, 5), (3, 140), (160, 150), (80, 2), (77, 148)])]
    x = 0 if off == 0 else -off
    at = 60 if off == 0 else x
    up = mark(700 + at, 270, note, **({"w": 12, "h": 8} if trade == "mechanical" else {"d": 2}))
    d = floors([sheet("1", [up], trade=trade)], structure=small("1", 700, 200) + small("2", 700, 200))["2"]
    said = " ".join(d["not_read"])
    if off <= 60:
        r, = d["ducts"]
        assert r["basis"] == "up_note" and any("outside the columns and walls" in c for c in r["doubt"]) == (off > 0)
        assert f"No {what} plan of this floor was found. The 1 hole" in said and "any other must be added" in said and "are NOT in this drawing: no " + what not in said
    else:
        assert not d["ducts"] and any("outside the columns and walls of this floor" in t and "may not reach" in t for t in reasons(d))
        assert f"are NOT in this drawing: no {what} plan" in said


@pytest.mark.parametrize("off, drawn", [(-60, True), (30, True), (240, False)])
def test_four_walls_are_too_few_to_say_where_a_slab_ends_and_enough_to_ask(off, drawn):
    """A bulkhead of four walls whose roof plan could not be laid under it: a duct far beside them is no hole until a person says so."""
    walls = [F.member(f, "shear_wall", *q) for f in "12" for q in ((700, 200, 900, 208), (700, 342, 900, 350), (700, 200, 708, 350), (892, 200, 903, 350))] + [F.member("2", "beam", 700, 200, 900, 206, tag="B-1")]
    up = [sheet("1", [mark(700 - off, 270, "12X8 UP", 12, 8)])]
    d = floors(up, structure=walls)["2"]
    asked = [q for q in d["questions"] if q["id"].startswith("duct:2:")]
    assert len(d["ducts"]) == drawn and len(asked) == (not drawn)
    if not drawn:
        assert "end 20'-" in asked[0]["why"] and "may not reach there" in asked[0]["why"] and any("may not reach there" in t for t in reasons(d))
        assert len(floors(up, structure=walls, answers={asked[0]["id"]: "yes"})["2"]["ducts"]) == 1
        no = floors(up, structure=walls, answers={asked[0]["id"]: "no"})["2"]
        assert not no["ducts"] and not [q for q in no["questions"] if q["id"] == asked[0]["id"]]


def test_a_floor_with_no_plumbing_sheet_takes_its_rooms_from_the_duct_or_sprinkler_plan():
    from lib import plan_sleeve_under as U
    d = floors([sheet("1", [mark(300, 60, "12X8 UP", 12, 8)]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8)], scale=2.0)])["2"]
    lines = U.pack([[(10.0, 10.0), (200.0, 10.0), (200.0, 150.0)]] * 3)
    assert "M-102" in S.under_ids(d) and [s["page_id"] for s in S.backgrounds(d)] == ["M-102"]
    none = dict(d, sheets_used=[s for s in d["sheets_used"] if s["role"] != "plumbing"])
    plan = H._Plan(none, {"M-102": lines})
    assert plan.background["rooms"] == "M-102" and plan.rooms and max(p[0] for r in plan.rooms for p in r) == pytest.approx(400.0, abs=0.2)
    own = next(s for s in d["sheets_used"] if s["role"] == "plumbing")
    assert H._Plan(d, {"M-102": lines, str(own["page_id"]): lines}).background["rooms"] == own["sheet_number"]


def test_a_sheet_with_two_plans_is_refused_with_its_reason():
    d = floors([sheet(["1", "2"], [mark(300, 60, "12X8 UP/DN", 12, 8)], why_not="it draws 2 plans on one sheet")])
    assert not d["2"]["ducts"] and any("2 plans on one sheet" in t for t in d["2"]["not_read"]) and reasons(d["2"])


@pytest.mark.parametrize("second", [True, False])
def test_two_plans_on_one_sheet_each_give_their_marks_to_their_own_floor_only(second):
    """Two plans over each other, each lined up with its own floor: a mark of the one is never carried onto the other's floor."""
    sh = sheet(["1", "2"], [dict(mark(300, 60, "12X8 UP", 12, 8)), dict(mark(300, 60 + 600, "12X8 DN", 12, 8)), dict(mark(520, 200 + 600, "8X8 DN", 8, 8))])
    view = lambda dy, y0: {"usable": True, "scale": 1.0, "dx": 0.0, "dy": dy * PPI, "rms_in": 0.002, "area": [0, y0 * PPI, 600 * PPI, (y0 + 280) * PPI]}
    sh["regs"] = {"A1": view(0, 0), "A2": view(600, 600) if second else {"usable": False, "refused": "registration not confident: margin 1.0 under 1.30 over the second peak"}}
    d = floors([sh])
    assert not d["1"]["ducts"]
    assert [r["size"]["text"] for r in d["2"]["ducts"]] == (["12 x 8 in", "8 x 8 in"] if second else ["12 x 8 in"])
    assert all(0 <= r["at_pt"][1] <= 280 * PPI for x in d.values() for r in x["ducts"])
    assert not reasons(d["1"]) and (second or (len(reasons(d["2"])) == 2 and any("12X8 DN" in t and "same size is drawn, D-1," in t for t in reasons(d["2"]))))


def test_a_mark_beside_the_plan_is_listed_and_not_drawn():
    sh = sheet("2", [mark(300, 60, "12X8 DN", 12, 8), mark(300, 700, "10X8 DN", 10, 8)])
    sh["regs"]["A2"]["area"] = [0, 0, 600 * PPI, 280 * PPI]
    d = floors([sh])["2"]
    assert [r["size"]["text"] for r in d["ducts"]] == ["12 x 8 in"] and any("10X8 DN" in t and "beside the part of the sheet" in t for t in reasons(d))


def test_the_part_of_a_sheet_a_line_up_speaks_of():
    r = random.Random(4)
    import numpy as np
    A = _corners(r, 24)
    two = np.vstack([A + (0, 1400), _corners(random.Random(9), 24)])
    x0, y0, x1, y1 = DU._area({"corners": A}, {"corners": two}, {"dx": 0.0, "dy": 1400.0})
    assert y0 > 1500 and y1 < 2600 and x0 < 500 and x1 > 1100


@pytest.mark.parametrize("note, placed, asked", [('4" RISER UP', 0, 1), ('4" RISER DN', 0, 1), ('4" RISER UP/DN', 1, 0), ('3FL 4" RISER DN / 2FL 4" RISER UP', 1, 0)])
def test_one_plan_for_two_floors_does_not_say_on_which_of_them_a_riser_starts(note, placed, asked):
    sh = sheet(["2", "3"], [mark(300, 60, note, d=4)], trade="sprinkler")
    d = floors([sh])["3"]
    qs = [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert (len(d["ducts"]), len(qs)) == (placed, asked)
    if asked:
        assert reasons(d) and "one plan for this floor and the floor below" in qs[0]["why"]
        r, = floors([sh], {qs[0]["id"]: "yes"})["3"]["ducts"]
        assert r["basis"] == "person" and r["size"]["text"] == '4"'
        no = floors([sh], {qs[0]["id"]: "no"})["3"]
        assert not no["ducts"] and not reasons(no) and reasons(no, True)


@pytest.mark.parametrize("tags, open_", [(("KE 1", "KE 1"), 0), (("KE 1", "KE 2"), 1), ((None, None), 1), (("KE 1-150", "KE 1-200"), 0)])
def test_a_duct_below_that_cannot_be_placed_is_the_one_of_its_name_and_size_on_this_floor(tags, open_, monkeypatch):
    monkeypatch.setattr(P._Set, "shift", lambda self, a, b: None)                 # nothing proves how the one plan lies under the other
    d = floors([sheet("1", [mark(300, 60, "12X8 UP", 12, 8, tag=tags[0])]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8, tag=tags[1])])])["2"]
    assert len(d["ducts"]) == 1 and len(reasons(d)) == open_
    assert any(("could not be laid under" if open_ else "D-1") in t for t in reasons(d, not open_))


def test_a_duct_in_an_opening_the_framing_plan_draws_is_no_new_hole():
    op = F.member("2", "slab_opening", 290, 50, 330, 80)
    st = [m for f in "123" for m in F.columns(f)] + [op]
    sh = [sheet("1", [mark(310, 65, "12X8 UP", 12, 8)]), sheet("2", [mark(310, 65, "12X8 DN", 12, 8)])]
    d = floors(sh, structure=st)["2"]
    assert d["openings"] and not d["ducts"] and any("inside the opening the engineer already draws" in t for t in reasons(d, True))


def test_a_duct_is_held_against_columns_and_the_pipe_holes_in_the_one_list_of_the_engineer():
    d = floors([sheet("1", [mark(100, 100, "12X8 UP", 12, 8), mark(196, 16, "8X8 UP", 8, 8)]), sheet("2", [mark(100, 100, "12X8 DN", 12, 8), mark(196, 16, "8X8 DN", 8, 8)])])["2"]
    t = d["trouble"]
    assert any(x["text"].startswith("Sleeve 1 and hole D-") and "overlap" in x["text"] for x in t) and any("in column C1" in x["text"] for x in t)
    assert [x["no"] for x in t] == list(range(1, len(t) + 1))
    assert all(r["trouble"] == [x["no"] for x in t if r["no"] in x["of"]] for r in d["ducts"] + d["sleeves"])


def test_sprinkler_and_standpipe_risers_are_pipes_in_their_holes_and_ducts_never_pair_with_them():
    sp = lambda f, note: sheet(f, [mark(300, 60, note, d=4, tag="FSP-1")], trade="sprinkler")
    d = floors([sheet("1", [mark(300, 60, "4Ø UP", d=4)]), sheet("2"), sp("1", '4" STANDPIPE RISER UP'), sp("2", '4" STANDPIPE RISER UP/DN')])["2"]
    r, = d["ducts"]
    assert (r["kind"], r["tag"], r["size"]["text"]) == ("standpipe", "FSP-1", '4"') and d["duct_info"]["counts"]["risers"] == 1
    assert any(q["id"].startswith("duct:") for q in d["questions"])                # the round duct under it is not taken for the standpipe


@pytest.mark.parametrize("low, over, at, holes", [
    ('4" FDC DN', '4" FDC DN', 300, 0),                       # one pipe on its way down: it arrives on the lowest floor
    ('4" FDC DN', '3" RISER DN', 300, 1),                     # another size
    ('4" FDC DN', '4" RISER UP', 300, 1),                     # the pipe above goes the other way
    ('4" FDC DN', '4" FDC DN', 200, 1)])                      # another place
def test_a_sprinkler_pipe_that_comes_down_to_the_lowest_floor_makes_no_hole_in_it(low, over, at, holes):
    sp = lambda f, note, x: sheet(f, [mark(x, 60, note, d=4)], trade="sprinkler")
    got = floors([sp("1", low, 300), sp("2", over, at)])
    assert len(got["1"]["ducts"]) == holes
    if not holes:
        assert any("comes down to the 1st floor" in t and '4" DN' in t for t in reasons(got["1"])) and len(got["2"]["ducts"]) == 1


@pytest.mark.parametrize("over, holes", [
    ([(300, "UP/DN"), (303, "DN")], 1),                       # the riser itself stands over it, and the other is another pipe
    ([(303, "UP/DN"), (300, "DN")], 0),
    ([(300.4, "UP/DN"), (300, "DN")], 1),                     # which of the two is its own is not clear: the hole stays
    ([(298, "UP/DN"), (302, "DN")], 1)])
def test_of_two_risers_side_by_side_the_nearest_mark_is_the_pipes_own(over, holes):
    sp = lambda f, *ms: sheet(f, [mark(x, 60, f'4" SPR RISER {w}', d=4) for x, w in ms], trade="sprinkler")                      # noqa: E731
    got = floors([sp("1", (300, "DN")), sp("2", *over)])
    assert len(got["1"]["ducts"]) == holes and got["2"]["ducts"]


def test_a_row_of_plain_marks_is_one_question_and_the_answer_places_them():
    low = sheet("1", [mark(300, 60, "4Ø UP", d=4, alike=[[300 * PPI, (60 + 6 * k) * PPI] for k in (1, 2, 3)])])
    d = floors([low, sheet("2", [mark(300, 60, "4Ø DN", d=4)])])["2"]
    q, = [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert len(d["ducts"]) == 1 and d["duct_info"]["counts"]["not_placed"] == 3
    yes = floors([low, sheet("2", [mark(300, 60, "4Ø DN", d=4)])], {q["id"]: "yes"})["2"]
    assert len(yes["ducts"]) == 4 and yes["duct_info"]["counts"]["not_placed"] == 0


@pytest.mark.parametrize("seed", range(25))
def test_no_duct_is_invented_or_dropped_on_random_buildings(seed):
    """Every mark of every plan ends as a hole, as a line with its reason, or both plans' marks as one hole."""
    r, plans, truth = random.Random(seed), {f: [] for f in "123"}, {f: 0 for f in "123"}
    for k in range(r.randint(2, 7)):
        x, y, w, h = 40 + 88 * k, r.uniform(40, 250), r.choice([8, 12, 16]), r.choice([6, 8])
        low, top = sorted(r.sample("123", 2))
        for f in "123":
            if low <= f <= top:
                way = "UP" if f == low else "DN" if f == top else "UP/DN"
                plans[f].append(mark(x + r.uniform(-1, 1), y + r.uniform(-1, 1), f"{w}X{h} {way}", w, h))
                truth[f] += f != low
    d = floors([sheet(f, ms) for f, ms in plans.items()])
    for f in "123":
        assert len(d[f]["ducts"]) == truth[f] and not reasons(d[f])
        assert [x["no"] for x in d[f]["ducts"]] == [f"D-{i}" for i in range(1, truth[f] + 1)]
        assert len(d[f]["ducts"]) + len(reasons(d[f], True)) == len(plans[f])
        assert len({x["id"] for x in d[f]["ducts"]}) == truth[f]


def test_a_plan_at_another_scale_puts_its_ducts_at_their_real_size_and_place():
    small = sheet("2", [mark(300, 60, "12X8 DN", 12, 8)])
    for m in small["marks"]:
        m.update(at=[v * 0.75 for v in m["at"]], w=m["w"] * 0.75, h=m["h"] * 0.75)
    small["regs"]["A2"]["scale"] = 4 / 3
    r, = floors([small])["2"]["ducts"]
    assert r["at_pt"] == pytest.approx([450.0, 90.0], abs=0.02) and not r["doubt"]


def _corners(r, n):
    """The wall corners of a made-up floor: rooms of random sizes along random lines."""
    import numpy as np
    xs, ys = np.sort(np.array([r.uniform(200, 1500) for _ in range(n)])), np.sort(np.array([r.uniform(200, 1100) for _ in range(n)]))
    return np.array([(x + r.uniform(-9, 9), y + r.uniform(-9, 9)) for x in xs for y in ys if r.random() < 0.6])


@pytest.mark.parametrize("seed", range(8))
def test_the_real_size_of_a_plan_fitted_to_its_paper_is_found_from_the_drawings(seed):
    import numpy as np
    from lib import plan_fit_scale as FS
    r = random.Random(seed)
    A = _corners(r, 24)
    k = r.uniform(0.7, 1.6)
    seen = A[[r.random() < 0.7 for _ in A]]
    own = np.array([(r.uniform(200, 1500), r.uniform(200, 1100)) for _ in range(len(seen) // 2)])        # what only the other trade draws
    B = (np.vstack([seen, own]) - (r.uniform(-90, 90), r.uniform(-90, 90))) / k
    assert FS.fit(A, B) == pytest.approx(k, rel=5e-4)


@pytest.mark.parametrize("seed", range(6))
def test_no_size_is_found_between_two_plans_that_are_not_the_same(seed):
    from lib import plan_fit_scale as FS
    from lib.plan_sheet import register_offset
    A, B = _corners(random.Random(seed), 24), _corners(random.Random(seed + 100), 24)
    k = FS.fit(A, B)
    reg = register_offset({"corners": A}, {"corners": B * k}) if k else {}
    assert not FS.proven(reg)


def test_a_sheet_not_at_its_stated_scale_says_so_on_the_drawing():
    sh = sheet("2", [mark(300, 60, "12X8 DN", 12, 8)], fitted="is printed 9 % smaller than the scale it states: do not measure it with a ruler")
    d = floors([sh])["2"]
    assert d["ducts"] and any("M-102 is printed 9 % smaller" in t for t in d["not_read"])


# ── which sheets, and the reading ───────────────────────────────────────────

def _ref(n, title, disc="ME"):
    return {"page_id": n, "sheet_number": n, "sheet_title": title, "discipline": disc, "file_name": "m.pdf", "page_number": 1}


def test_only_floor_plans_of_the_two_trades_are_opened():
    pages = [_ref("M-101", "FIRST FLOOR HVAC PLAN"), _ref("M-201", "HVAC RISER DIAGRAM"), _ref("M-300", "HVAC SCHEDULES"), _ref("SP-101", "FIRST FLOOR SPRINKLER PLAN", "SP"), _ref("P-101", "FIRST FLOOR PLUMBING PLAN", "PL"),
             _ref("S-201", "FIRST FLOOR SLEEVE PLAN", "S"), _ref("M-901", "FIRST FLOOR DUCT SLEEVE PLAN"), _ref("E-101", "FIRST FLOOR POWER PLAN", "EL"), _ref("A-101", "FIRST FLOOR PLAN", "AR")]
    assert [s["sheet"] for s in DU.trade_sheets(pages)] == ["M-101", "SP-101"]


def test_the_reading_keeps_each_sheets_marks_line_up_and_reason(monkeypatch):
    import lib.plan_sheet as PS
    import lib.plan_stacks as ST
    monkeypatch.setattr(PS, "load_sheet", lambda pg: {"pg": pg, "corners": []})
    monkeypatch.setattr(ST, "register_pair", lambda a, b: ({"usable": True, "dx": 0.0, "dy": 0.0, "rms_in": 0.01, "margin": 3.0}, True, []))
    good = Page()
    good.box(450, 90, 18, 12)
    good.note(490, 70, ["12X8 DN"], to=((450, 90), 6))
    good.note(500, 800, ["SECOND FLOOR HVAC PLAN"])
    two = Page()
    two.note(100, 800, ["FIRST FLOOR HVAC PLAN"])
    two.note(700, 800, ["THIRD FLOOR HVAC PLAN"])
    pages = {"M-102": good, "M-101": two}

    def open_page(ref):
        if ref["page_id"] == "M-103":
            raise OSError("gone")
        return pages.get(ref["page_id"]) or Page()
    h = held([])
    got = {s["sheet"]: s for s in DU.read_sheets(h, [_ref("M-101", None), _ref("M-102", "SECOND FLOOR HVAC PLAN"), _ref("M-103", "THIRD FLOOR HVAC PLAN")], open_page)["sheets"]}
    assert got["M-102"]["why_not"] is None and len(got["M-102"]["marks"]) == 1 and got["M-102"]["regs"]["A2"]["usable"]
    assert "2 plans on one sheet" in got["M-101"]["why_not"] and got["M-103"]["why_not"] == "the sheet could not be opened"
    d = {x["floor"]["key"]: x for x in S.floors(dict(h, trades={"sheets": list(got.values())}))}
    assert len(d["2"]["ducts"]) == 1 and any("M-103" in t for t in d["3"]["not_read"])


def test_another_sets_mechanical_plan_is_not_this_sets():
    job = S.job_of([("filed", [{"page_id": "a"}]), ("post_co", [{"page_id": "b"}])], [dict(PIPES[0], track="filed"), dict(PIPES[1], track="post_co")], [], None)
    assert [t["page_ids"] for t in job["tracks"]] == [["a"], ["b"]]


# ── the sheet, the files, the screen ────────────────────────────────────────

SHEETS = [sheet("1", [mark(300, 60, "12X8 UP", 12, 8), mark(520, 200, "8X8 UP", 8, 8)]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8), mark(196, 16, "6Ø DN", d=6)]),
          sheet("1", [mark(240, 60, '4" STANDPIPE RISER UP', d=4)], trade="sprinkler"), sheet("2", [mark(240, 60, '4" STANDPIPE RISER UP/DN', d=4, tag="FSP-1")], trade="sprinkler")]


def test_the_sheet_draws_them_with_their_own_schedule_legend_and_lists():
    d = floors(SHEETS)["2"]
    s = H.sheets(H.in_plain_words(d), {}, {"project": "Made-up building"})
    from lib.plan_sleeve_pdf import write
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(write(s["pages"], "x", H.DRAFT))
    text = " ".join(f[i].get_textpage().get_text_range() for i in range(len(f)))
    for t in ("MECHANICAL: DUCT SCHEDULE", "SPRINKLER AND STANDPIPE: RISER SCHEDULE", "not counted with the sleeves", "D-1", "D-3", "12 x 8 in", "hole for a duct", "hole for a standpipe", "DUCTS AND RISERS NOT PLACED", "FSP-1", "M-102, mechanical plan"):
        assert t in text, t
    assert "SLEEVE SCHEDULE   1 sleeve" in text.replace("\r\n", " ") or "1 sleeve" in text
    assert {t[0]["no"] for t in s["notes"]["tags"]} == {1, "D-1", "D-2", "D-3"}
    assert "PLUMBING SLEEVE" not in H.title_of(d)


def test_the_cad_file_and_the_workbook_carry_them_apart():
    from lib.plan_sleeve_dxf import dxf
    from lib.plan_sleeve_xlsx import workbook
    d = floors(SHEETS)["2"]
    t = dxf(d).decode("ascii")
    assert "MECHANICAL-DUCT-HOLE-SIZE-TO-CONFIRM" in t and "STANDPIPE-HOLE" in t
    b = io.BytesIO()
    wb = workbook([d])
    wb.save(b)
    ducts, pipes = ([r[1].value for r in wb[k].iter_rows(min_row=4) if str(r[1].value).startswith("D-")] for k in ("Mechanical ducts", "Sprinkler and standpipe"))
    assert wb["Plumbing sleeves"].max_row == 4 and ducts == ["D-1", "D-3"] and pipes == ["D-2"]
    assert any("draws nothing there" in str(wb["Ducts, risers not placed"].cell(r, 6).value) for r in range(4, 8))


def test_the_screen_gets_them_with_their_own_count():
    docs = list(floors(SHEETS).values())
    one = S.floor_payload(docs[1], None)
    assert len(one["sleeves"]) == 1 and [r["no"] for r in one["ducts"]["rows"]] == ["D-1", "D-2", "D-3"] and one["ducts"]["counts"]["placed"] == 3
    row = S.list_payload(docs, None, sets=[], track="filed", made_at=None, date="")["floors"][1]
    assert row["placed"] == 1 and row["ducts"]["placed"] == 3
    assert S.floor_payload(dict(docs[1], ducts=[], duct_info=None), None)["ducts"] is None


def test_a_floor_with_ducts_and_no_pipe_is_drawn():
    d = floors(SHEETS, plumbing=[F.riser("1", "S-1", "sanitary", 100, 100, '4" UP')] + [F.riser("3", "S-1", "sanitary", 100, 100, None)] + [F.riser("2", "S-9", "sanitary", 400, 200, '4" UP')])["2"]
    assert not d["sleeves"] and d["ducts"] and not S.nothing_to_draw(d)
    text, _warn = H.clear_words(d)
    assert "nothing was checked" not in text and "framing plan" in text or "Checked against" in text


def test_numbers_are_said_in_runs():
    assert DS.nos(["D-3", "D-1", "D-2", "D-7", "D-10", "D-11"]) == "D-1 to D-3, D-7, D-10, D-11"
    assert sorted(["D-10", "D-2", 3], key=DS.order) == [3, "D-2", "D-10"]


def test_a_document_of_a_reading_before_this_one_is_kept_as_it_was():
    h = {k: v for k, v in held([]).items() if k != "trades"}
    a = S.floors(h)
    b = [dict(d, ducts=[], duct_info=None) for d in P.build_floors(plumbing=h["plumbing"], structure=h["structure"], scales=h["scales"], titles={}, grids=h["grids"], rules=[], page_sizes={}, proofs={})]
    new = ("added", "added_open", "electric", "not_read", "shafts", "lacks", "lacks_set")     # what is said of electric, the risers of a person, the shafts and what the drawing lacks: none here
    for d, was in zip(a, b):                                            # it did not look for shafts or the edge of the slab: that is said, and no more
        c = d["checked"]
        more = c["not_held"][len(was["checked"]["not_held"]):]
        want = ["elevator shafts, stairs and openings in the slab: this reading did not look", "the edge of the slab"] if d["frame"]["ppi"] else ["elevator shafts, stairs, openings in the slab and the edge of the slab: this floor has no plan whose scale is known"]
        assert len(more) == len(want) and all(t.startswith(w) for t, w in zip(more, want)) and c.pop("shafts") is None
        c["not_held"] = c["not_held"][:-len(want)]
    assert [{k: v for k, v in d.items() if k not in new} for d in copy.deepcopy(a)] == [{k: v for k, v in d.items() if k not in new} for d in b]
    assert not any(d["added"] or d["added_open"] for d in a)
