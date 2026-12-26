"""THE LEDGER OF THE SLEEVE DRAWING, on made-up readings: every round mark, tag and drain mark a plumbing plan draws ends as one hole, one question or one
name in the lists, once, and no sentence of the sheet is untrue for it. And the rules that decide which of the three it is."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_sleeve_store as W  # noqa: E402
from lib import plan_stacks as PS  # noqa: E402
from test_sleeve_shop_drawing_places import PPI, arch, base, build, columns, ends, riser, sleeve_rows, tags  # noqa: E402

RULE = {"add_in": 2.0, "by": "Demo user", "at": "2026-12-24"}
WORD = {"sanitary": "S", "vent": "V", "hot water": "HW", "cold water": "CW", "storm": "ST"}
LETTER = {"sanitary": "S", "vent": "V", "hot water": "W", "cold water": "CW", "storm": "ST"}


def row(f, tag, at, lines, services, gap=9.0, start=0, **k):
    """A tag with one note and one circle for each of its lines, side by side."""
    out = []
    for i, _s in enumerate(services):
        x, y = at[0] + gap * i, at[1]
        out.append(base(f, record_type="stack", tag_id=tag, tag_system=None, pipe_systems=[], status="located", at_arch=(x * PPI, y * PPI), stack_at=(x * PPI, y * PPI), tag_at=(at[0] * PPI + 90, y * PPI),
                        note_strokes={"right": list(lines)}, note_lines=None, note_ocr={}, row_index=i, row_size=len(services), group_systems=list(services), system=None, **k))
    return out


def symbols(f, **k):
    return base(f, record_type="pipe_symbols", **dict({"symbols": [], "unread": [], "unproven": [], "labels_alone": [], "tags_lost": [], "other_round": 0}, **k))


# ── every mark has one end, on invented buildings ──────────────────────────

def building(seed):
    """(rows, {floor: the places of every mark drawn there}) of a made-up building of three floors: risers that pass, start, end, step aside or say nothing; rows
    under one note; ends without a tag; drains; marks nobody could name; a ring read twice; tags that lead nowhere."""
    rng = random.Random(seed)
    rows, drawn = [], {f: set() for f in "123"}
    used = []

    def place():
        for _ in range(400):
            p = (rng.uniform(30, 620), rng.uniform(30, 270))
            if all(math.dist(p, q) > 34 for q in used):
                used.append(p)
                return p
        raise AssertionError("no room")
    put = lambda f, x, y: drawn[f].add((round(x * PPI, 1), round(y * PPI, 1)))
    extra = {f: {"unread": [], "unproven": [], "labels_alone": [], "tags_lost": [], "symbols": []} for f in "123"}
    for i in range(rng.randint(4, 9)):
        s, p = rng.choice(list(WORD)), place()
        a, b = sorted(rng.sample("123", 2)) if rng.random() < 0.8 else (rng.choice("123"),) * 2
        for f in "123":
            if not a <= f <= b or rng.random() < 0.12:
                continue
            way = ("UP" if f < b else "") + ("&" if a < f < b else "") + ("DN" if f > a else "")
            note = rng.choice([f'2" {WORD[s]} {way}'.strip()] * 6 + [None, f'2" {WORD[s]} DN TO WC', f'?" {WORD[s]} {way}'])
            q = (p[0] + rng.uniform(-0.5, 0.5), p[1] + rng.uniform(-0.5, 0.5))
            name = rng.choice([f"{LETTER[s]}-{i + 1}"] * 5 + [None])
            r = riser(f, name, s, *q, note)
            if rng.random() < 0.1:
                r.update(status="not_located", at_arch=None, stack_at=None, reason="the arrow points at no pipe circle")
                put(f, q[0] + 60 / PPI, q[1])
            else:
                put(f, *q)
                if rng.random() < 0.15:                     # the same ring read by its shape too
                    extra[f]["unread"].append({"x": q[0] * PPI, "y": q[1] * PPI, "r": 3.0, "why": "the app could not read a name", "at_arch": (q[0] * PPI, q[1] * PPI)})
            rows.append(r)
    for i in range(rng.randint(0, 3)):
        p, ss = place(), rng.sample(list(WORD), rng.randint(2, 3))
        starts = rng.randrange(len(ss) + 1)
        for f, ways in (("1", ["UP"] * len(ss)), ("2", ["UP" if k == starts else "UP&DN" for k in range(len(ss))])):
            if f == "1" and rng.random() < 0.2:
                continue
            here = [k for k in range(len(ss)) if f == "2" or k != starts]
            got = row(f, f"P-{i + 1}", p, [f'2" {WORD[ss[k]]} {ways[k]}' for k in here], [ss[k] for k in here])
            for r, k in zip(got, here):
                x = p[0] + 9.0 * k
                r.update(at_arch=(x * PPI, p[1] * PPI), stack_at=(x * PPI, p[1] * PPI))
                put(f, x, p[1])
            rows += got
    for f in "123":
        for kind in ("unread", "unproven", "labels_alone", "tags_lost"):
            for _ in range(rng.randint(0, 2)):
                p = place()
                extra[f][kind].append({"x": p[0] * PPI, "y": p[1] * PPI, "r": 3.0, "text": "FD", "why": "its line ends on no pipe", "at_arch": (p[0] * PPI, p[1] * PPI)})
                put(f, *p)
        for _ in range(rng.randint(0, 3)):
            p = place()
            kind = rng.choice(["pipe", "pipe", "floor drain"])
            extra[f]["symbols"].append({"x": p[0] * PPI, "y": p[1] * PPI, "at_arch": (p[0] * PPI, p[1] * PPI), "system": "drain" if kind != "pipe" else rng.choice(list(WORD)), "kind": kind, "through": kind != "pipe" or None})
            put(f, *p)
        rows.append(symbols(f, **extra[f]))
    rng.shuffle(rows)
    return rows, drawn


def true_answers(docs, seed):
    rng, out = random.Random(seed), {}
    for d in docs.values():
        for q in d["questions"]:
            out[q["id"]] = rng.choice(["yes", "no"]) if not q["id"].startswith("ends:") else rng.choice(["all", "none", [c["id"] for c in q["choices"]][:1]])
    return out


def check(docs, drawn):
    for f, d in docs.items():
        g = d["ledger"]
        rows_ = g["rows"]
        assert g["marks"] == g["holes"] + g["asked"] + g["named"] == len(rows_), f
        at = [(r["sheet"], tuple(r["at_sheet_pt"])) for r in rows_ if r["at_sheet_pt"]]
        assert len(at) == len(set(at)), "a mark twice"
        mine = {xy for s, xy in at if s == f"P-10{f}"}
        lost = [p for p in drawn[f] if not any(math.dist(p, q) <= 1.5 for q in mine)]
        for p in list(lost):                               # a tag whose ring was not found is entered at the tag
            assert any(r["what"].startswith("tag") for r in rows_), (f, p)
        assert len(mine) >= len(drawn[f]) - 0, (f, sorted(drawn[f] - mine)[:3])
        assert not [r for r in rows_ if "nothing could be said" in str(r["ref"])]
        ids, asked = {s["id"] for s in d["sleeves"]}, {q["id"] for q in d["questions"]}
        assert {r["ref"] for r in rows_ if r["end"] == "hole"} == ids                      # every hole has its mark, every mark of a hole its hole
        assert {r["ref"] for r in rows_ if r["end"] == "asked"} <= asked
        assert all(str(r["ref"] or "").strip() for r in rows_ if r["end"] == "named")
        for n in d["not_placed"]:                                                          # nothing is a hole and "not placed" at once
            if n["at_pt"] and not n["settled"] and not n.get("asked"):
                assert all(math.dist(n["at_pt"], s["at_pt"]) / PPI > 1.0 for s in d["sleeves"]), (f, n)


@pytest.mark.parametrize("seed", range(40))
def test_every_mark_of_an_invented_building_has_one_end(seed):
    rows, drawn = building(seed)
    docs = build(rows, rule=RULE)
    check(docs, drawn)
    check(build(rows, rule=RULE, answers=true_answers(docs, seed)), drawn)
    for d in docs.values():                                                                # and no sentence is untrue of a mark
        text = " ".join(d["notes"]) + " ".join(n["reason"] for n in d["not_placed"])
        assert "carry no tag" not in text and "carries no tag" not in text


def test_the_sum_of_the_marks_is_on_the_sheet():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), symbols("2", unread=[{"x": 300.0, "y": 90.0, "why": "its name could not be read"}])])["2"]
    assert (d["ledger"]["marks"], d["ledger"]["holes"], d["ledger"]["named"]) == (3, 2, 1)                  # both floors' ring of S-1, and the mark
    assert any(n.startswith("The plumbing plans draw 3 marks") and "2 belong to the 1 sleeve drawn" in n for n in d["notes"])


# ── a row of pipes under one note ──────────────────────────────────────────

LINES, SS = ['4" SAN UP&DN', '2" V UP', '1" CW UP&DN'], ["sanitary", "vent", "cold water"]


def test_after_a_yes_to_the_order_each_circle_takes_its_own_line_and_one_that_starts_here_is_no_hole():
    rows = row("2", "P-1", (100, 100), LINES, SS) + [riser("1", "S-9", "sanitary", 400, 100, '4" UP')]
    before = build(rows)["2"]
    assert not [s for s in before["sleeves"] if s["service"] in SS and not s["doubt"]]
    d = build(rows, answers={"row_order": "yes"})["2"]
    assert sorted((s["service"], s["pipe_size"]["inches"]) for s in d["sleeves"]) == [("cold water", 1.0), ("sanitary", 4.0)]
    assert any("starts on this floor" in n["reason"] and n["service"] == "vent" for n in d["not_placed"])


def test_two_lines_of_one_service_are_two_pipes_after_the_yes_too():
    rows = row("2", "P-1", (100, 100), ['8" ST UP', '4" ST DN'], ["storm", "storm"]) + [riser("1", "S-9", "sanitary", 400, 100, '4" UP')]
    d = build(rows, answers={"row_order": "yes"})["2"]
    assert [(s["service"], s["pipe_size"]["inches"], round(s["at_pt"][0] / PPI)) for s in d["sleeves"]] == [("storm", 4.0, 109)]


def test_the_floor_below_shows_which_circle_starts_here_and_the_order_it_contradicts_is_not_asked():
    low = row("1", "P-1", (100, 100), ['4" SAN UP', '1" CW UP'], ["sanitary", "cold water"])
    low[1].update(at_arch=(109 * PPI, 100 * PPI), stack_at=(109 * PPI, 100 * PPI))                         # the pipes stand under the 1st and the 2nd circle: the 3rd starts here,
    d = build(low + row("2", "P-1", (100, 100), LINES, SS))["2"]                                                  # though the note's 2nd line is the one that only goes up
    assert sorted(round(s["at_pt"][0] / PPI) for s in d["sleeves"]) == [100, 109]
    assert not any(q["id"] == "row_order" for q in d["questions"])
    yes = build(low + row("2", "P-1", (100, 100), LINES, SS), answers={"row_order": "yes"})["2"]
    assert sorted(round(s["at_pt"][0] / PPI) for s in yes["sleeves"]) == [100, 109]


# ── what a note says ───────────────────────────────────────────────────────

@pytest.mark.parametrize("note, sure", [('2" CW DN', True), ('2" CW DN TO CELLAR', True), ('2" CW DN TO WC', False), ('2" CW DN TO LAV.', False), ('2" CW DN IN WALL', False), ('2" CW DN TO KITCHEN SPLURT', False)])
def test_a_pipe_that_goes_down_to_a_fixture_is_no_confirmed_hole(note, sure):
    d = build([riser("1", "S-9", "sanitary", 400, 100, '4" UP'), riser("2", "CW-1", "cold water", 100, 100, note)])["2"]
    clean = [s for s in d["sleeves"] if s["tag"] == "CW-1" and not [t for t in s["doubt"] if "WC" in t or "LAV" in t or "WALL" in t or "SPLURT" in t]]
    assert bool(clean) is sure


@pytest.mark.parametrize("text, says", [
    ("SLEEVES SHALL BE 2 INCHES LARGER THAN THE PIPE PASSING THROUGH THE SLAB.", "rule"),
    ("COPPER PIPE SLEEVES SHALL BE 2 INCHES LARGER THAN THE PIPE.", "some"),
    ("SLEEVES FOR KITCHEN PIPES SHALL BE 2 INCHES LARGER THAN THE PIPE.", "some"),
])
def test_a_rule_that_speaks_of_some_pipes_is_not_a_rule_for_all(text, says):
    got = {r["says"] for r in Z.rules_in(text, "P-001")}
    assert ("rule" in got) is (says == "rule"), got


def test_a_vent_drawn_only_on_the_roof_is_drawn_with_its_doubt():
    roof = dict(riser("2", "V-1", "vent", 100, 100, '3" VTR'), a_sheet=dict(arch("2"), page_id="AR", sheet_number="A-105", sheet_title="ROOF PLAN"), sheet_title="PLUMBING ROOF PLAN", plumbing_sheet="P-105", plumbing_page_id="P-105")
    d = P.build_floors(plumbing=[riser("1", "S-1", "sanitary", 300, 100, '4" UP'), riser("2", "S-1", "sanitary", 300, 100, '4" DN'), roof], structure=[m for f in "12" for m in columns(f)],
                       scales={"A1": PPI, "A2": PPI, "AR": PPI})
    s, = next(x for x in d if x["floor"]["key"] == "roof")["sleeves"]
    assert s["tag"] == "V-1" and s["doubt"]


@pytest.mark.parametrize("words, asks", [("ALL PIPES THROUGH FLOORS SHALL HAVE SLEEVES", True), ("ALL PIPES THROUGH FLOORS AND ROOF SHALL HAVE SLEEVES", False), ("ALL PIPES SHALL HAVE SLEEVES", False)])
def test_a_rule_for_floors_is_asked_about_on_the_roof(words, asks):
    roof = dict(riser("2", "V-1", "vent", 100, 100, '3" VTR'), a_sheet=dict(arch("2"), page_id="AR", sheet_number="A-105", sheet_title="ROOF PLAN"), sheet_title="PLUMBING ROOF PLAN", plumbing_sheet="P-105", plumbing_page_id="P-105")
    d = P.build_floors(plumbing=[riser("1", "S-1", "sanitary", 300, 100, '4" UP'), riser("2", "S-1", "sanitary", 300, 100, '4" DN'), roof], structure=[m for f in "12" for m in columns(f)],
                       scales={"A1": PPI, "A2": PPI, "AR": PPI}, rules=[{"says": "rule", "sheet": "P-001", "note": "4", "quote": words, "add_in": 2.0, "over": "nominal", "minimum": False}])
    asked = {x["floor"]["key"]: any("speaks of floors" in n for n in x["notes"]) for x in d}
    assert asked == {"1": False, "2": False, "roof": asks}


# ── floors by their names ──────────────────────────────────────────────────

@pytest.mark.parametrize("title, keys", [("GROUND FLOOR PLUMBING PLAN", ["ground"]), ("LEVEL 3 THRU LEVEL 5 PLUMBING PLAN", ["level_3", "level_4", "level_5"]), ("LOBBY LEVEL PLAN", ["lobby"]),
                                         ("3RD FLOOR PLUMBING PLAN", ["3"]), ("GROUND FLOOR AND 2ND FLOOR PLAN", []), ("GROUND FLOOR REFLECTED CEILING PLAN", []), ("PLUMBING NOTES", [])])
def test_a_floor_is_known_by_its_own_name(title, keys):
    from lib import plan_sleeve_titles as N
    assert N.floor_keys(title) == keys


def test_a_ground_floor_plan_goes_with_the_ground_floor_plan_and_with_no_other():
    at = lambda n, t: {"sheet_number": n, "sheet_title": t, "page_id": n}
    a = [at("A-101.00", "GROUND FLOOR PLAN"), at("A-102.00", "2ND FLOOR PLAN"), at("A-103.00", "3RD FLOOR PLAN")]
    p = [at("P-101.00", "GROUND FLOOR PLUMBING PLAN"), at("P-102.00", "SECOND FLOOR PLUMBING PLAN"), at("P-103.00", "THIRD FLOOR PLUMBING PLAN")]
    pairs = lambda got: sorted((x["sheet_number"], y["sheet_number"]) for x, y, _o in got["pairs"])             # which sheets go together; their order says nothing
    assert pairs(PS.pair_by_title_level(p, a)) == [("P-101.00", "A-101.00"), ("P-102.00", "A-102.00"), ("P-103.00", "A-103.00")]
    one = PS.pair_by_title_level([at("P-101.00", "FIRST FLOOR PLUMBING PLAN")] + p[1:], a)                   # whether the 1st is the ground floor, nothing says
    assert ("P-101.00", "A-101.00") not in pairs(one) and any("P-101.00" in w for _p, w in one["refused"])


# ── two plans that stand one common step apart ─────────────────────────────

def test_plans_of_two_floors_one_step_apart_still_show_each_riser_once():
    rng = random.Random(4)
    spots = [(60 + 70 * (i % 8) + rng.uniform(-9, 9), 40 + 70 * (i // 8) + rng.uniform(-9, 9)) for i in range(24)]
    rows = [r for i, (x, y) in enumerate(spots) for r in (riser("1", f"S-{i}", "sanitary", x, y, '4" UP'), riser("2", f"S-{i}", "sanitary", x + 3.0, y, '4" DN'))]
    d = build(rows)["2"]
    assert len(d["sleeves"]) == 24 and any("0'-3\" apart" in n for n in d["notes"])
    assert d["tolerance"]["total_in"] >= 3.0                                                          # one of the two sheets is that much off, and the sheet does not hide it


# ── open rings and boxed tags ──────────────────────────────────────────────

INK = (35, 31, 32)


def path(items, width=0.72, colour=INK, filled=False):
    xs, ys = [p[0] for it in items for p in it[1:]], [p[1] for it in items for p in it[1:]]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "width": width, "colour": colour, "filled": filled, "layer": None}


def lines(*pts, **k):
    return path([("l", a, b) for a, b in zip(pts, pts[1:])], **k)


def ring(x, y, r=3.0, turn=(0.0, 360.0), n=24):
    a0, a1 = map(math.radians, turn)
    m = max(3, round(n * (turn[1] - turn[0]) / 360))
    pts = [(x + r * math.cos(a0 + (a1 - a0) * i / m), y + r * math.sin(a0 + (a1 - a0) * i / m)) for i in range(m + 1)]
    if turn == (0.0, 360.0):
        pts[-1] = pts[0]
    return lines(*pts)


def letters(text, x, y, h, width=0.54):
    from lib.plan_stroke_text import _FONT
    out = []
    for ch in text:
        if ch == '"':
            out += [lines((x + 1, y - h), (x + 1, y - 0.7 * h), width=width), lines((x + 2.6, y - h), (x + 2.6, y - 0.7 * h), width=width)]
            x += 0.6 * h
            continue
        if ch != " ":
            for st in _FONT[ch].split("|"):
                out.append(lines(*[(x + h * float(a) / 21, y - h * float(b) / 21) for a, b in (p.split(",") for p in st.split())], width=width))
        x += h * (0.7 if ch == " " else 1.02)
    return out


def boxed(x, y, w=18.0, h=13.5, top="L", bottom="1", leader=(), note=""):
    """Two boxes on each other, lettered; a line from their right side to an arrowhead; a note to their left."""
    box = lambda y0: lines((x + w, y0), (x + w, y0 + h), (x, y0 + h), (x, y0), (x + w, y0))
    out = [box(y), box(y + h)] + letters(top, x + 5, y + 10, 7, 0.72) + letters(bottom, x + 5, y + h + 10, 7, 0.72)
    if leader:
        out.append(lines((x + w, y + h), *leader, width=0.3))
        (ax, ay), (bx, by) = leader[-2], leader[-1]
        d = math.dist((ax, ay), (bx, by))
        u, v = ((bx - ax) / d, (by - ay) / d), (-(by - ay) / d, (bx - ax) / d)
        k = [(bx + 0.8 * v[0], by + 0.8 * v[1]), (bx + 4.4 * u[0], by + 4.4 * u[1]), (bx - 0.8 * v[0], by - 0.8 * v[1])]
        out.append(lines(*k, k[0], width=0.0))
    return out + (letters(note, x - 6 - 7.2 * len(note), y + h + 3.4, 7) if note else [])


def page_of(*groups):
    return SimpleNamespace(width=1200.0, height=800.0, drawings=[d for g in groups for d in (g if isinstance(g, list) else [g])], directed_word_boxes=[], directed_words=[], words=[], rotation=0)


KNOWN = [{"x": 100.0 + 60 * i, "y": 100.0, "r": 3.0, "why": "no name"} for i in range(4)]
PEN = [["~231f20", 0.72]]


def symbols_row(**k):
    return {"record_type": "pipe_symbols", "plumbing_sheet": "P-103", "plumbing_page_id": "P-103", "symbols": [], "unread": KNOWN, "pen": PEN, "tags_lost": [], **k}


def test_a_ring_trimmed_by_the_pipe_that_runs_into_it_is_a_pipe_and_a_letter_is_not():
    from lib import plan_open_rings as O
    rings = [ring(k["x"], k["y"]) for k in KNOWN]
    trimmed = [ring(500, 300, turn=(135, 405)), lines((500, 303), (500, 340))]                    # open at the bottom, and the pipe comes in there
    letter = [ring(560, 300, turn=(135, 405))] + letters("S303", 600, 304, 6, 0.72)
    beside = [ring(700, 300, turn=(135, 405)), lines((708, 280), (708, 340))]                      # a line that passes by is no pipe of it
    got = O.read(page_of(rings, trimmed, letter, beside), symbols_row(), [])
    assert [(round(u["x"]), round(u["y"])) for u in got["unread"]] == [(500, 300)] and not got["stacks"] and not got["tags_lost"]


@pytest.mark.parametrize("seed", range(8))
def test_a_boxed_tag_leads_to_its_pipe_with_its_name_and_its_note(seed):
    from lib import plan_open_rings as O
    rng = random.Random(seed)
    x, y = rng.uniform(250, 400), rng.uniform(300, 500)
    cx, cy = x + rng.uniform(120, 300), y + rng.uniform(-60, 90)
    tip = (cx - 3.4, cy + 0.6)
    back = (tip[0] - 9.0, tip[1] - 5.0)
    elbow = (back[0] - 30.0, y + 13.5)
    num, size, way = str(rng.randint(1, 9)), rng.choice(["3", "4", "6"]), rng.choice(["DN", "UP"])
    u = math.dist(elbow, tip)
    end = (tip[0] - 4.4 * (tip[0] - elbow[0]) / u, tip[1] - 4.4 * (tip[1] - elbow[1]) / u)
    turn = rng.choice([(0.0, 360.0), (45.0, 315.0)])
    draw = [ring(k["x"], k["y"]) for k in KNOWN] + [ring(cx, cy, turn=turn), lines((cx, cy), (cx + 40, cy))]
    got = O.read(page_of(draw, boxed(x, y, bottom=num, leader=(elbow, end), note=f'{size}" ST {way}')), symbols_row(), [], lambda a, b: (a, b))
    s, = got["stacks"]
    assert s["tag_id"] == f"L-{num}" and s["tag_system"] == "storm" and math.dist(s["stack_at"], (cx, cy)) < 0.2 and not got["unread"] and not got["tags_lost"]
    p, = Z.note_lines(s)
    assert (p["inches"], p["service"], p["ways"]) == (float(size), "storm", (Z.UP,) if way == "UP" else (Z.DOWN,))


def test_a_boxed_tag_whose_line_leads_nowhere_is_named_and_a_table_is_no_tag():
    from lib import plan_open_rings as O
    draw = [ring(k["x"], k["y"]) for k in KNOWN]
    got = O.read(page_of(draw, boxed(300, 300, leader=((420, 313.5), (440, 330)))), symbols_row(), [])
    assert not got["stacks"] and [u["text"] for u in got["tags_lost"]] == ["L-1"]
    table = [lines((318, 300 + 13.5 * i), (318, 313.5 + 13.5 * i), (300, 313.5 + 13.5 * i), (300, 300 + 13.5 * i), (318, 300 + 13.5 * i)) for i in range(4)]
    assert not any(O.read(page_of(draw, table, letters("L", 305, 310, 7), letters("1", 305, 323, 7)), symbols_row(), []).values())


def test_what_a_boxed_tag_leads_to_becomes_a_sleeve():
    pipe = lambda f, way: dict(riser(f, "L-1", "storm", 100, 100, f'4" ST {way}'), boxed=True)
    more = {f"P-10{f}": {"stacks": [pipe(f, w)], "unread": [], "tags_lost": []} for f, w in (("1", "UP"), ("2", "DN"))}
    rows = [symbols("1"), symbols("2"), riser("1", "S-1", "sanitary", 300, 100, '4" UP'), riser("2", "S-1", "sanitary", 300, 100, '4" DN')]
    assert tags(build(rows)["2"]) == ["S-1"] and tags(build(rows, more_marks=more)["2"]) == ["L-1", "S-1"]


# ── where there is no floor ────────────────────────────────────────────────

def test_a_pipe_in_or_between_areas_the_framing_plan_crosses_out_is_doubted():
    from lib import plan_sleeve_open as O
    cross = lambda x0, y0, x1, y1: [lines((x0, y0), (x1, y1)), lines((x1, y0), (x0, y1))]
    page = page_of(cross(100, 100, 300, 260), cross(309, 100, 460, 260), cross(500, 100, 512, 112), [lines((600, 100), (760, 260))])
    got = O.crossed(page, PPI)
    assert got == [[100.0, 100.0, 300.0, 260.0], [309.0, 100.0, 460.0, 260.0]]                             # a small cross is a mark, one line is no cross
    rows = [riser("1", "S-9", "sanitary", 20, 20, '4" UP')] + [riser(f, t, "vent", x / PPI, 180 / PPI, f'2" {w}') for f, w in (("1", "UP"), ("2", "DN")) for t, x in (("V-1", 200), ("V-2", 304.5), ("V-3", 700))]
    d = build(rows, crossed={"S1": [], "S2": got})["2"]
    said = {s["tag"]: [t for t in s["doubt"] if "crosses the floor out" in t] for s in d["sleeves"]}
    assert said["V-1"] and "both sides" in said["V-2"][0] and not said["V-3"]
    none = build(rows, crossed={"S1": [], "S2": []})["2"]
    assert any(n.startswith("NO OPENING IN THIS SLAB WAS READ") for n in none["notes"]) and not any(n.startswith("NO OPENING") for n in d["notes"])


# ── two lines of one name ──────────────────────────────────────────────────

def test_a_second_line_1_that_could_not_be_followed_still_takes_the_name_from_the_first():
    from lib import plan_grid_lines as G
    import test_grid_lines_and_stroke_lettering as M
    pg, X, _Y = M.sheet()
    assert G.twice(*[G.read_grids(pg, [M.PPI])[k] for k in ("lines", "left_out")]) == []
    c = (X[-1] + 260.0, 200.0)
    pg.directed_word_boxes.append(M._word("1", *c, 8.0))
    pg.drawings += [M._circle(c, 12.0), {"items": [("l", (c[0], c[1] + 12), (c[0], c[1] + 30)), ("l", (c[0], c[1] + 30), (c[0] - 25, c[1] + 52))], "rect": (c[0] - 25, c[1] + 12, c[0], c[1] + 52), "filled": False,
                                         "layer": "GRID", "width": 0.5}]
    g = G.read_grids(pg, [M.PPI])
    assert g["status"] == "proven" and G.twice(g["lines"], g["left_out"]) == ["1"]


# ── beside the job's own sheet, like is laid beside like ───────────────────

def test_a_riser_is_not_called_moved_to_a_fixture_hole():
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN')], rule=RULE)["2"]
    near, = sleeve_rows(d, move=14.0)
    assert C.compare(d, [near])["moved"]                                                               # the same service and the same size a foot off: moved
    other = C.compare(d, [dict(near, system="cold water")])
    assert not other["moved"] and other["missing"]
    gone = C.compare(dict(d, sleeves=[dict(s, service="one of sanitary, vent") for s in d["sleeves"]]), [near])
    assert not gone["moved"] and gone.get("not_compared")                                               # a pipe whose service is not known can be laid beside nothing


# ── the headline ───────────────────────────────────────────────────────────

def test_the_headline_says_how_many_have_no_size_and_no_service():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, "UP&DN"), riser("1", "V-1", "vent", 300, 100, '2" UP'), riser("2", "V-1", "vent", 300, 100, '2" UP&DN')]
              + row("1", "P-1", (200, 200), ['2" V UP', '1" CW UP'], ["vent", "cold water"]) + row("2", "P-1", (200, 200), ['2" V UP&DN', '1" CW UP&DN'], ["vent", "cold water"]), rule=RULE)["2"]
    n = {"no_size": sum(not s["pipe_size"]["inches"] for s in d["sleeves"]), "no_service": sum(s["service"].startswith("one of ") for s in d["sleeves"])}
    assert len(d["sleeves"]) == 4 and n["no_size"] >= 2 and n["no_service"] == 2
    line = H.count_words(d)
    assert line.startswith("4 sleeves (") and f"{n['no_size']} WITHOUT A PIPE SIZE" in line and "2 WITH THEIR SERVICE NOT KNOWN" in line
    assert W.missing_of(d) == n


def test_a_sheet_without_dimensions_has_no_scale_bar():
    bare = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], grids={}, rule=RULE)["2"]
    full = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], rule=RULE)["2"]
    said = lambda d: " ".join(str(o) for o in H.sheets(d, {}, {"project": "Demo", "date": "x"})["pages"][0].ops) if hasattr(H.Page(10, 10), "ops") else None
    assert H.measured(full) and not H.measured(bare)
    if said(full) is not None:
        assert "not for layout" in said(bare) and "not for layout" not in said(full)
