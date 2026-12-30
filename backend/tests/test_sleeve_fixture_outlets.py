"""OUTLETS OF FIXTURES on the sleeve drawing, from made-up bathrooms (no customer drawing): no toilet, tub or drain is lost or doubled whichever way its room
is turned, an outlet stands only where the drawing shows it, and what has no place is listed with its true reason."""
from __future__ import annotations

import copy
import io
import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_fixture_shapes as F  # noqa: E402
from lib import plan_fixture_tags as T  # noqa: E402
from lib import plan_sleeve_dxf as X  # noqa: E402
from lib import plan_sleeve_outlets as O  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_xlsx as W  # noqa: E402
from lib.plan_sleeve_pdf import write  # noqa: E402

PPI = M.PPI
RULE = {"add_in": 2.0, "by": "A Person", "at": "2026-12-24T10:00:00", "suggested_by_app": True}
META = {"project": "Made Up House", "date": "December 24, 2026"}


class Plan:
    """A made-up plan. Everything is drawn in inches of a room, and the room is turned, mirrored and moved onto the sheet."""

    def __init__(self, ppi=PPI):
        self.ppi, self.drawings, self.words = ppi, [], []
        self.room(0, 0)

    def room(self, x, y, turn=0.0, mirror=False):
        a = math.radians(turn)
        self.m = (x, y, math.cos(a), math.sin(a), -1 if mirror else 1)
        return self

    def at(self, x, y):
        ox, oy, c, s, m = self.m
        x *= m
        return ((ox + x * c - y * s) * self.ppi, (oy + x * s + y * c) * self.ppi)

    def _put(self, items, pts):
        xs, ys = zip(*pts)
        self.drawings.append({"rect": (min(xs), min(ys), max(xs), max(ys)), "layer": None, "filled": False, "colour": (0, 0, 0), "width": 0.5, "items": items})

    def line(self, *pts, close=False):
        q = [self.at(*p) for p in pts]
        q += [q[0]] if close else []
        self._put([("l", a, b) for a, b in zip(q, q[1:])], q)

    def box(self, x0, y0, x1, y1, r=0.0):
        if not r:
            return self.line((x0, y0), (x1, y0), (x1, y1), (x0, y1), close=True)
        pts = []
        for cx, cy, a0 in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)):
            pts += [(cx + r * math.cos(math.radians(a0 + 15 * i)), cy + r * math.sin(math.radians(a0 + 15 * i))) for i in range(7)]
        self.line(*pts, close=True)

    def oval(self, cx, cy, rx, ry):
        k, it, all_ = 0.5523, [], []
        for a, b in (((1, 0), (0, 1)), ((0, 1), (-1, 0)), ((-1, 0), (0, -1)), ((0, -1), (1, 0))):
            q = [a, (a[0] + k * b[0], a[1] + k * b[1]), (b[0] + k * a[0], b[1] + k * a[1]), b]
            q = [self.at(cx + rx * u, cy + ry * v) for u, v in q]
            it.append(("c", *q))
            all_ += q
        self._put(it, all_)

    def word(self, text, x, y, h=6.0):
        cx, cy = self.at(x, y)
        w = 0.6 * h * len(text) * self.ppi
        self.words.append((text, cx - w / 2, cy - h * self.ppi / 2, cx + w / 2, cy + h * self.ppi / 2, "ltr"))

    def toilet(self, x, y, wall=True, tank=True, tag=None):
        """Its back to the wall x = 0 of the room, facing +x. Gives the place of the usual rough-in."""
        if tank:
            self.box(x + 0.6, y - 9, x + 8.4, y + 9)
            self.oval(x + 17.5, y, 8.6, 7.0)
        else:
            self.oval(x + 13.0, y, 9.5, 7.0)
        if tag:
            self.word(tag, x + 17.5, y)
        return self.at(x + 12.0, y)

    def tub(self, x0, y0, drain=True, tag=None):
        """60 x 30, its drain at the end x0."""
        self.box(x0, y0, x0 + 60, y0 + 30)
        self.box(x0 + 3, y0 + 3, x0 + 57, y0 + 27, r=6)
        if drain:
            self.oval(x0 + 9, y0 + 15, 1.0, 1.0)
        if tag:
            self.word(tag, x0 + 32, y0 + 15)
        return self.at(x0 + 9, y0 + 15)

    def lavatory(self, x, y):
        self.box(x, y - 10, x + 18, y + 10)
        self.oval(x + 9, y, 6.0, 8.0)
        self.oval(x + 9, y, 0.8, 0.8)

    def bathroom(self, tub=True, drain=True, tags=False, deep=96):
        """A room 60 in wide: basin and toilet on one wall, the tub across the end. Gives [(kind, where its outlet is)]."""
        self.box(0, 0, 60, deep)
        self.box(-5, -5, 65, deep + 5)
        self.lavatory(0.2, 14)
        out = [("toilet", self.toilet(0, 44, tag="WC" if tags else None))]
        if tub:
            out.append(("tub", self.tub(0, deep - 31, drain, tag="BT" if tags else None)))
        return out

    def page(self):
        return SimpleNamespace(drawings=self.drawings, directed_word_boxes=self.words)


def held(plans):
    return {pid: O.look(p.page(), p.ppi, strokes=pid.startswith("P")) for pid, p in plans.items()}


def pipes(floors="123"):
    return [M.riser(f, "S-9", "sanitary", 640, 300, '4" UP&DN') for f in floors]


def build(plans, rows=(), **k):
    """`plans`: {page id: Plan}; the plumbing sheet of floor 2 is P-102, the architect's plan A2."""
    k.setdefault("rule", RULE)
    return M.build(pipes() + list(rows), fixtures=held(plans), **k)


def near(p, q, inches=0.75):
    return math.dist(p, q) <= inches * PPI


def one_to_one(want, got):
    left = list(got)
    for kind, p in want:
        hit = [o for o in left if o["kind"] == kind and near(o["at_pt"], p)]
        assert len(hit) == 1, (kind, p, [(o["kind"], o["at_pt"]) for o in left])
        left.remove(hit[0])
    assert not left, [(o["kind"], o["at_pt"]) for o in left]


# ── none lost, none doubled ────────────────────────────────────────────────

@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("mirror", [False, True])
def test_a_bathroom_turned_or_mirrored_keeps_its_two_outlets(turn, mirror):
    p = Plan()
    want = p.room(300, 200, turn, mirror).bathroom()
    d = build({"A2": p})["2"]
    one_to_one(want, d["outlets"])
    assert [o["basis"] for o in sorted(d["outlets"], key=lambda o: o["kind"])] == ["rough_in", "drain_mark"] and not d["outlets_not_placed"]


@pytest.mark.parametrize("seed", range(6))
def test_many_rooms_on_both_plans_give_each_outlet_once(seed):
    """Rooms in pairs back to back, side by side, turned; drawn again on the plumbing sheet, there with tags."""
    r = random.Random(seed)
    a, p, want = Plan(), Plan(), []
    for i in range(3):
        for j in range(2):
            x, y, turn, pair = 160 + 210 * i, 60 + 240 * j, r.choice((0, 180)), r.random() < 0.6
            deep = r.choice((90, 96, 120))
            for mirror in ((False, True) if pair else (False,)):
                y0 = y + (deep if turn else 0)
                for plan, tags in ((a, False), (p, True)):
                    got = plan.room(x + (5 if mirror == bool(turn) else -5) * pair, y0, turn, mirror).bathroom(tags=tags, deep=deep)
                want += got
    d = build({"A2": a, "P-102": p}, structure=[])["2"]
    one_to_one(want, d["outlets"])
    assert not d["outlets_not_placed"] and d["outlet_counts"]["placed"] == len(want)
    assert [o["no"] for o in d["outlets"]] == [f"F-{i + 1}" for i in range(len(want))]
    assert {o["tag"] for o in d["outlets"]} == {"WC", "BT"} and not any(o["doubt"] for o in d["outlets"])


@pytest.mark.parametrize("seed", range(40))
def test_toilets_and_tubs_of_any_usual_make_are_read_once(seed):
    """Sizes over the whole usual range, any turn in steps of 15 degrees, tiled floors, a seat inside the bowl, a bowl that runs into its tank."""
    r = random.Random(seed)
    p = Plan(r.choice((0.75, 1.125, 1.5, 3.0)))
    p.room(200, 200, r.choice((0, 90, 180, 270, r.randrange(0, 360, 15))), r.random() < 0.5)
    p.line((0, -60), (0, 100))
    p.line((-r.choice((4.5, 6, 8)), -60), (-6, 100))
    gap, deep, wide, length, width = r.uniform(0, 1.5), r.uniform(6, 9), r.uniform(15, 22), r.uniform(15, 19), r.uniform(13, 15)
    p.box(gap, -wide / 2, gap + deep, wide / 2, r=r.choice((0, 1.5)))
    make = r.choice(("oval", "seat", "round", "runs in"))
    front = gap + deep + length
    if make == "runs in":
        p.line((gap + deep, -width / 2), *[(front - length / 2 + length / 2 * math.cos(t), width / 2 * math.sin(t)) for t in [math.pi / 2 * (i / 9 - 1) for i in range(19)]], (gap + deep, width / 2))
    else:
        p.oval(front - length / 2, 0, length / 2, width / 2)
        if make == "seat":
            p.oval(front - length / 2 + 0.8, 0, length / 2 - 2, width / 2 - 1.6)
    if r.random() < 0.5:
        for i in range(-4, 9):
            p.line((0, 12 * i), (70, 12 * i))
            p.line((12 * i, -48), (12 * i, 96)) if i > 0 else None
    long_, across, off, d = r.uniform(54, 66), r.uniform(28, 32), r.uniform(5, 12), r.uniform(1.5, 3.5)
    p.box(4, 60, 4 + long_, 60 + across)
    p.box(7, 63, 1 + long_, 57 + across, r=r.uniform(2, 8))
    p.oval(7 + off, 60 + across / 2, d / 2, d / 2)
    got = F.read(p.drawings, p.ppi)
    assert (len(got["toilets"]), len(got["tubs"])) == (1, 1), make
    t = got["toilets"][0]
    where = [t["at"][i] + t["back"][i] * (t["wall_in"] - O.ROUGH_IN) * p.ppi for i in (0, 1)]
    assert t["tank"] and math.dist(where, p.at(12, 0)) <= 0.75 * p.ppi and math.dist(got["tubs"][0]["drain"], p.at(7 + off, 60 + across / 2)) <= 0.3 * p.ppi


def test_an_accessible_bathroom_and_a_row_of_toilets():
    p = Plan()
    p.room(120, 100).box(0, 0, 84, 90)
    want = [("toilet", p.toilet(0, 18))]
    p.lavatory(0.2, 60)
    p.room(320, 60).box(0, 0, 70, 180)                              # four stalls 36 in apart
    want += [("toilet", p.toilet(0, 22 + 36 * i)) for i in range(4)]
    for i in range(3):
        p.line((0, 40 + 36 * i), (56, 40 + 36 * i))
    one_to_one(want, build({"A2": p})["2"]["outlets"])


def test_the_scale_and_the_pen_of_a_sheet_do_not_matter():
    for ppi in (0.75, 1.125, 3.0):
        p = Plan(ppi)
        want = p.room(100, 100, 90).bathroom()
        got = F.read(p.drawings, ppi)
        assert len(got["toilets"]) == 1 and len(got["tubs"]) == 1 and math.dist(got["tubs"][0]["drain"], want[1][1]) <= 0.3 * ppi


def test_basins_letters_and_counters_are_no_toilets_and_no_tubs():
    p = Plan()
    p.room(100, 100).box(0, 0, 200, 90)
    p.lavatory(0.2, 20)
    p.box(120, 0.5, 190, 25)                                        # a counter with a square sink in it
    p.box(140, 4, 162, 20)
    p.line((-30, 150), (60, 150))
    p.oval(20, 170, 5.5, 8.0)                                       # LOT in letters 16 in high, over a line
    p.line((5, 162), (5, 178), (13, 178))
    p.line((30, 162), (42, 162))
    p.line((36, 162), (36, 178))
    got = F.read(p.drawings, PPI)
    assert got["toilets"] == [] and got["tubs"] == []


@pytest.mark.parametrize("turn", [0, 90, 210])
def test_the_windows_of_a_parked_car_are_no_tubs(turn):
    """A garage beside a bathroom: a windshield is as big as a tub's basin, with a wider side toward the hood."""
    p = Plan()
    p.room(300, 300, turn).box(-36, -110, 36, 100)
    p.line((-30, -45), (-15, -50), (0, -52), (15, -50), (30, -45), (22, -20), (0, -18), (-22, -20), close=True)
    p.line((-28, 60), (-14, 64), (0, 65), (14, 64), (28, 60), (20, 36), (-20, 36), close=True)
    p.line((-27, -75), (-25, -88), (-14, -94), (0, -96), (14, -94), (25, -88), (27, -75), (23, -69), (0, -68), (-23, -69), close=True)
    assert F.read(p.drawings, PPI)["tubs"] == []


# ── only where it is drawn ─────────────────────────────────────────────────

def test_a_pipe_end_at_the_toilet_comes_first_and_leaves_the_question_about_ends():
    p = Plan()
    (_t, (x, y)), _tub = p.room(200, 80).bathroom()
    ex, ey = x / PPI + 2.5, y / PPI
    ends = M.ends("2", (ex, ey, "sanitary", {}), (400, 100, "sanitary", {}))
    before = M.build(pipes() + [ends], rule=RULE)["2"]
    d = build({"A2": p}, [ends])["2"]
    t = next(o for o in d["outlets"] if o["kind"] == "toilet")
    assert t["basis"] == "pipe_end" and near(t["at_pt"], (ex * PPI, ey * PPI), 0.1) and "2 1/2" in t["doubt"][0] and O.CONFIRM_ROUGH not in t["confirm"]
    n = [len(next(q for q in doc["questions"] if q["id"] == "ends:2")["choices"]) for doc in (before, d)]
    assert n == [2, 1]
    assert [s["at_pt"] for s in d["sleeves"]] == [s["at_pt"] for s in before["sleeves"]]


def test_a_toilet_placed_by_the_rough_in_always_says_so():
    p = Plan()
    p.room(200, 80).bathroom()
    d = build({"A2": p})["2"]
    t, tub = sorted(d["outlets"], key=lambda o: o["kind"])
    assert "place by the usual 12 in rough-in, confirm with the fixture's sheet" in t["confirm"] and t["place_basis"].startswith("on the bowl's middle line, 12 in")
    assert O.CONFIRM_ROUGH not in tub["confirm"] and "drain mark drawn in the tub" in tub["place_basis"]


def test_no_wall_no_drain_mark_no_place():
    p = Plan()
    p.room(200, 200).toilet(0, 0)                                   # nothing behind it
    p.room(400, 100).bathroom(drain=False)
    d = build({"A2": p})["2"]
    assert [o["kind"] for o in d["outlets"]] == ["toilet"]
    why = {n["kind"]: n["reason"] for n in d["outlets_not_placed"]}
    assert "no wall is drawn behind the toilet" in why["toilet"] and "drains at the end where its faucet is, and the app does not read which end that is" in why["tub"]
    assert d["outlet_counts"]["not_placed"] == 2 and d["status"] != "ready"


def test_two_circles_in_a_tub_are_not_guessed_between():
    p = Plan()
    p.room(200, 100).bathroom()
    p.oval(51, 80, 1.0, 1.0)
    d = build({"A2": p})["2"]
    assert "more than one circle" in next(n["reason"] for n in d["outlets_not_placed"] if n["kind"] == "tub")


def test_a_toilet_without_a_tank_is_asked_about_once_and_the_answer_holds():
    p = Plan()
    p.room(200, 100).box(0, 0, 60, 90)
    at = p.toilet(0, 40, tank=False)
    d = build({"A2": p})["2"]
    q = [q for q in d["questions"] if q["id"] == "hung:2"]
    assert len(q) == 1 and not d["outlets"] and "without a tank" in d["outlets_not_placed"][0]["reason"]
    stands = build({"A2": p}, answers={"hung:2": "no"})["2"]
    one_to_one([("toilet", at)], stands["outlets"])
    hangs = build({"A2": p}, answers={"hung:2": "yes"})["2"]
    assert not hangs["outlets"] and hangs["outlets_not_placed"][0]["settled"] and hangs["outlet_counts"]["not_placed"] == 0


def test_basins_and_sinks_have_no_hole_and_the_notes_say_so():
    p = Plan()
    p.room(200, 100).bathroom()
    p.word("LAV", 9, 14)
    d = build({"P-102": p})["2"]
    assert {o["kind"] for o in d["outlets"]} == {"toilet", "tub"}
    assert any("1 lavatory" in n and "no hole is drawn for them" in n for n in d["outlet_notes"])


def test_fixtures_on_the_lowest_slab_are_no_holes_until_a_person_says_there_is_a_space_below():
    p = Plan()
    want = p.room(200, 80).bathroom()
    d = build({"A1": p})["1"]
    assert not d["outlets"] and not d["outlets_not_placed"] and [q["id"] for q in d["questions"] if q["id"].startswith("under")] == ["under:1"]
    assert any("1 toilet and 1 tub" in n and "on the ground" in n for n in d["outlet_notes"])
    one_to_one(want, build({"A1": p}, answers={"under:1": "yes"})["1"]["outlets"])
    no = build({"A1": p}, answers={"under:1": "no"})["1"]
    assert not no["outlets"] and not any(q["id"].startswith("under") for q in no["questions"])


def test_plans_that_disagree_put_a_doubt_on_the_outlet():
    a, p = Plan(), Plan()
    a.room(200, 80).bathroom()
    p.room(206, 80).bathroom()
    d = build({"A2": a, "P-102": p})["2"]
    assert len(d["outlets"]) == 2 and all("the plans do not agree" in o["doubt"][0] for o in d["outlets"])


def test_a_tag_without_a_fixture_is_listed_and_a_wrong_tag_is_a_doubt():
    p = Plan()
    p.room(200, 80).bathroom()
    p.word("WC-1", 220, 40)
    d = build({"P-102": p})["2"]
    assert len(d["outlets"]) == 2 and [n["tag"] for n in d["outlets_not_placed"]] == ["WC-1"] and "no toilet could be read beside the tag" in d["outlets_not_placed"][0]["reason"]


def test_a_floor_drain_needs_its_tag_or_a_person():
    tagged, bare = Plan(), Plan()
    for q in (tagged, bare):
        q.room(200, 80).bathroom()
        q.room(420, 120).box(-5, -5, 5, 5)
        q.oval(0, 0, 4, 4)
    tagged.word("FD", 12, 0)
    d = build({"P-102": tagged})["2"]
    fd = [o for o in d["outlets"] if o["kind"] == "floor drain"]
    assert len(fd) == 1 and near(fd[0]["at_pt"], (420 * PPI, 120 * PPI)) and not any(q["id"] == "fd_mark" for q in d["questions"])
    d = build({"P-102": bare})["2"]
    assert not any(o["kind"] == "floor drain" for o in d["outlets"]) and sum(q["id"] == "fd_mark" for q in d["questions"]) == 1
    assert sum(o["kind"] == "floor drain" for o in build({"P-102": bare}, answers={"fd_mark": "yes"})["2"]["outlets"]) == 1
    no = build({"P-102": bare}, answers={"fd_mark": "no"})["2"]
    assert no["outlet_counts"]["not_placed"] == 0 and len(no["outlets"]) == 2


def test_an_outlet_that_is_a_pipe_of_the_drawing_is_not_drawn_twice():
    p = Plan()
    (_k, (x, y)), _tub = p.room(200, 80).bathroom()
    rows = [M.riser(f, "S-1", "sanitary", x / PPI, y / PPI, '3" UP&DN') for f in "123"]
    d = build({"A2": p}, rows)["2"]
    assert [o["kind"] for o in d["outlets"]] == ["tub"] and any("on this drawing already, as pipe" in n for n in d["outlet_notes"])


# ── sizes ──────────────────────────────────────────────────────────────────

def test_a_size_comes_only_from_a_print_and_the_picked_rule():
    p = Plan()
    p.room(200, 80).bathroom(tags=True)
    assert {o["size"]["text"] for o in build({"P-102": p})["2"]["outlets"]} == {"size to confirm"}
    p.word('PROVIDE 3" SAN DROP TYPICAL FOR WATER CLOSETS', 500, 300, h=4)
    size = {o["kind"]: o["size"] for o in build({"P-102": p})["2"]["outlets"]}
    assert size["toilet"]["d_in"] == 5 and size["toilet"]["pipe_in"] == 3 and "P-102 prints" in size["toilet"]["basis"] and size["tub"]["text"] == "size to confirm"
    none = {o["kind"]: o["size"] for o in build({"P-102": p}, rule=None)["2"]["outlets"]}
    assert none["toilet"]["d_in"] is None and "hole to confirm" in none["toilet"]["text"]
    p.word('4" SAN DROP TYPICAL FOR WATER CLOSETS', 500, 340, h=4)
    size = next(o["size"] for o in build({"P-102": p})["2"]["outlets"] if o["kind"] == "toilet")
    assert size["text"] == "size to confirm" and "more than one drain size" in size["basis"]


@pytest.mark.parametrize("text,kind", [("WC", "toilet"), ("W.C.", "toilet"), ("WC-1A", "toilet"), ("BT-2", "tub"), ("FD", "floor drain"), ("SH-1", "shower"), ("WCS", None), ("BTU", None), ("FDC", None), ("SHAFT", None)])
def test_only_known_tags_are_tags(text, kind):
    got = T.tag_of(text)
    assert (got[0] if got else None) == kind


# ── a list of its own on every paper ───────────────────────────────────────

def drawn():
    p = Plan()
    p.room(120, 60).bathroom(tags=True)
    p.room(330, 60).bathroom(tags=True, drain=False)
    return build({"A2": p, "P-102": p})["2"]


def test_the_sheet_has_a_legend_line_a_schedule_and_the_list_of_what_has_no_place():
    from pypdf import PdfReader
    d = drawn()
    s = H.sheets(H.in_plain_words(d), {}, META)
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(write(s["pages"], "x", H.DRAFT))).pages).split())
    for want in ("F-1", "F-3", "OUTLETS OF FIXTURES", "place and size to confirm by the plumber", "SLEEVE SCHEDULE", "1 sleeve"):
        assert want.lower() in text.lower(), want
    assert "F-4" not in text and "The floor outlets of toilets, tubs, showers and sinks are not in this drawing" not in text


def test_the_cad_file_puts_each_kind_on_a_layer_of_its_own():
    t = X.dxf(drawn(), META).decode("utf-8", "replace")
    for layer in ("OUTLET-TOILET", "OUTLET-TUB", "OUTLET-TAGS", "OUTLET-NOT-PLACED"):
        assert layer in t
    assert "OUTLET" not in X.dxf(M.build(pipes(), rule=RULE)["2"], META).decode("utf-8", "replace")


def test_the_workbook_and_the_screen_keep_outlets_apart_from_the_pipes():
    import openpyxl
    d = drawn()
    f = io.BytesIO()
    W.workbook([H.in_plain_words(d)], META).save(f)
    book = openpyxl.load_workbook(io.BytesIO(f.getvalue()))
    rows = [[c.value for c in r] for r in book["Plumbing fixture outlets"].iter_rows()]
    assert sum(str(v).startswith("F-") for r in rows for v in r) == 3 and "Outlets not placed" in book.sheetnames
    one = S.list_payload([d], {}, sets=[{"track": "t", "label": "Set"}], track="t", made_at="2026-12-24T10:00:00Z", date=META["date"])["floors"][0]
    assert (one["placed"], one["outlets"], one["outlets_not_placed"]) == (1, 3, 1)
    page = S.floor_payload(H.in_plain_words(d), {})
    assert len(page["sleeves"]) == 1 and [o["no"] for o in page["outlets"]] == ["F-1", "F-2", "F-3"] and page["outlets_not_placed_count"] == 1
    assert all(o["hole"] and o["known"] for o in page["outlets"])


def test_a_floor_with_outlets_and_no_pipe_is_drawn():
    p = Plan()
    p.room(120, 60).bathroom()
    d = M.build([M.ends("1", (640, 300, "sanitary", {})), M.ends("2", (640, 300, "sanitary", {}))], floors="12", rule=RULE, fixtures=held({"A2": p}))["2"]
    assert not d["sleeves"] and len(d["outlets"]) == 2 and not S.nothing_to_draw(d)


def test_a_set_read_before_this_says_that_fixtures_were_not_read():
    d = M.build(pipes(), rule=RULE)["2"]
    assert not d["outlets"] and "were not read when the drawings were last read" in d["outlet_notes"][0]
    assert any("floor outlets of toilets" in t for t in d["not_read"])
    p = Plan()
    p.room(120, 60).bathroom()
    broken = build({"A2": p})
    assert not any("floor outlets of toilets" in t for t in broken["2"]["not_read"])


def test_a_page_whose_fixtures_could_not_be_read_is_named():
    p = Plan()
    p.room(120, 60).bathroom()
    fx = held({"A2": p})
    fx["P-102"] = {"ppi": PPI, "error": "ValueError('x')"}
    d = M.build(pipes(), rule=RULE, fixtures=copy.deepcopy(fx))["2"]
    assert len(d["outlets"]) == 2 and any("P-102" in n for n in d["outlet_notes"]) and "ValueError" not in " ".join(d["outlet_notes"])


def test_a_reading_keeps_the_fixtures_and_what_is_stored_gives_the_same_drawing():
    """The whole way: the sheets are opened once, what is kept is packed and unpacked, and the floors are made from it."""
    p, opened = Plan(), []
    want = p.room(200, 80).bathroom(tags=True)

    def open_page(ref):
        opened.append(ref["page_id"])
        return SimpleNamespace(drawings=p.drawings, words=[(w[0], w[1], w[2]) for w in p.words], directed_word_boxes=p.words, directed_words=[(w[0], w[1], w[2], w[5]) for w in p.words], width=1500.0, height=1000.0, rotation=0, close=lambda: None)
    rows = [M.riser(f, "S-9", "sanitary", 640, 300, '4" UP&DN') for f in "12"]
    got = M.P.read_sheets(plumbing=rows, structure=[], scales={"A1": PPI, "A2": PPI}, pages=[], open_page=open_page)
    assert set(got["fixtures"]) == {"A1", "A2", "P-101", "P-102"} and not any(v.get("error") for v in got["fixtures"].values())
    assert opened.count("P-101") == opened.count("P-102") == 1      # read while the sheet is open, not opened again for it
    got["shifts"] = [[a, b, v] for (a, b), v in got["shifts"].items()]
    kept = S.unpack(S.pack({"plumbing": rows, "structure": [], **got}))
    d = next(d for d in S.floors(kept, {"rule": RULE}) if d["floor"]["key"] == "2")
    one_to_one(want, d["outlets"])
