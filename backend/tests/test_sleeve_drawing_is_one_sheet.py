"""THE JOINED SLEEVE SHEET, on made-up floors: pipes, outlets of fixtures, ducts and risers stand on one drawing with one list for the engineer. No two that
touch are missing from his list, no word stands on another, no mark hides another, and every count is its own."""
from __future__ import annotations

import io
import math
import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_duct_and_riser_holes as DT  # noqa: E402
import test_sleeve_fixture_outlets as OT  # noqa: E402
from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_outlet_sheet as OS  # noqa: E402
from lib import plan_sleeve_place_text as T  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib.plan_sleeve_dxf import dxf  # noqa: E402
from lib.plan_sleeve_pdf import write  # noqa: E402
from lib.plan_sleeve_xlsx import workbook  # noqa: E402

PPI = OT.PPI
META = {"project": "Made-up building", "date": "December 24, 2026"}


RULE = {"add_in": 2.0, "by": "A Person", "at": "2026-12-24T10:00:00", "suggested_by_app": True}


def floor(seed, rooms=2):
    """A floor with bathrooms, pipes beside them, ducts and a sprinkler riser, some of them in one another's way."""
    r = random.Random(seed)
    plans = {p: OT.Plan() for p in ("P102", "A2")}
    pipes, up, dn = [], [], []
    for k in range(rooms):
        x, y = 40 + 190 * k + r.uniform(0, 20), 40 + r.uniform(0, 30)
        for p in plans.values():
            p.room(x, y).bathroom(tags=True)
        for i in range(r.randint(2, 6)):
            a, b, sv, size = x - 9 + r.uniform(-3, 3), y + 20 + 6 * i, r.choice(["vent", "cold water", "hot water"]), r.choice([1, 2, 3, 4])
            pipes += [OT.M.riser(f, f"T-{k}{i}", sv, a, b, f'{size}" {w}') for f, w in zip("123", ("UP", "UP&DN", "DN"))]
        c = (x - 9 + r.uniform(-4, 4), y + 36 + r.uniform(-20, 20))
        up.append(DT.mark(*c, "12X8 UP", 12, 8))
        dn.append(DT.mark(*c, "12X8 DN", 12, 8))
    spr = [DT.sheet(f, [DT.mark(330, 20, f'4" STANDPIPE RISER {w}', d=4)], trade="sprinkler") for f, w in (("1", "UP"), ("2", "UP/DN"))]
    held = dict(DT.held([DT.sheet("1", up), DT.sheet("2", dn), *spr], plumbing=OT.pipes() + pipes), fixtures=OT.held(plans))
    return next(d for d in S.floors(S.unpack(S.pack(held)), {"rule": RULE, "answers": []}) if d["floor"]["key"] == "2")


FLOORS = [floor(s) for s in range(3)]
SHEETS = [H.sheets(H.in_plain_words(d), {}, META) for d in FLOORS]


def text_of(pages):
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(write(pages, "x", H.DRAFT))
    return " ".join(f[i].get_textpage().get_text_range() for i in range(len(f))).replace("\r\n", " ")


# ── one list for the engineer ───────────────────────────────────────────────

def ring(at, r, n=240):
    return np.array([(at[0] + r * math.cos(i * math.tau / n), at[1] + r * math.sin(i * math.tau / n)) for i in range(n)])


def shape(h):
    return h.poly if h.poly is not None else ring(h.at, h.r * PPI)


def test_the_made_up_floors_have_every_kind():
    for d in FLOORS:
        assert d["sleeves"] and len(d["outlets"]) >= 3 and {r["kind"] for r in d["ducts"]} >= {"duct", "standpipe"} and d["trouble"]
        assert not {str(s["no"]) for s in d["sleeves"]} & {str(o["no"]) for o in d["outlets"]} and len({str(x["no"]) for x in d["sleeves"] + d["outlets"] + d["ducts"]}) == len(d["sleeves"]) + len(d["outlets"]) + len(d["ducts"])
    assert any({"F", "D"} & {str(n)[0] for n in t["of"]} and any(isinstance(n, int) for n in t["of"]) for d in FLOORS for t in d["trouble"]), "no pipe is in the way of another trade: the floors prove nothing"


@pytest.mark.parametrize("d", FLOORS)
def test_no_two_holes_that_touch_are_missing_from_the_list(d):
    hs = E.holes(d)
    said = [set(map(str, t["of"])) for t in d["trouble"] if "apart" in t["text"]]
    for i, a in enumerate(hs):
        for b in hs[:i]:
            pa, pb = shape(a), shape(b)
            touch = np.hypot(*(pa[:, None] - pb[None]).transpose(2, 0, 1)).min() < 0.9 * PPI or E.H._inside(pa, pb).any() or E.H._inside(pb, pa).any()
            if touch:
                assert any({str(a.no), str(b.no)} <= s for s in said), (a.no, b.no)


@pytest.mark.parametrize("d", FLOORS)
def test_the_list_runs_from_one_and_each_row_names_its_own_lines(d):
    assert [t["no"] for t in d["trouble"]] == list(range(1, len(d["trouble"]) + 1))
    for r in d["sleeves"] + d["outlets"] + d["ducts"]:
        assert r["trouble"] == [t["no"] for t in d["trouble"] if r["no"] in t["of"]]
    assert all(t["sleeve_nos"] == [n for n in t["of"] if isinstance(n, int)] for t in d["trouble"])


def test_what_the_same_hole_stands_in_is_said_once():
    d = dict(FLOORS[0], frame_members=[{"id": str(i), "kind": k, "tag": t, "polygon_pt": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "sheet": "S-1", "material": None} for i, (k, t, x0, y0, x1, y1) in enumerate(
        [("wall", None, 0, 0, 60, 10), ("wall", None, 0, 0, 60, 11), ("shear_wall", "SW 9", 0, 0, 59, 10), ("post", None, 0, 0, 12, 12)])], sleeves=[dict(FLOORS[0]["sleeves"][0], no=1, at_pt=[6.0, 5.0], trouble=[])], outlets=[], ducts=[])
    t, = E.decided(d)["trouble"]
    assert t["text"].startswith("Sleeve 1 is in ") and "SW 9" in t["text"] and "2 walls" in t["text"] and "a post" in t["text"]


@pytest.mark.parametrize("nos, says", [([1, 2, 3, 7], "Sleeves 1 to 3 and 7"), (["D-1", 4, "F-2"], "Sleeve 4, outlet F-2 and hole D-1"), (["F-1", "F-2"], "Outlets F-1 and F-2"), ([10, 2], "Sleeves 2 and 10")])
def test_the_holes_are_named_shortly(nos, says):
    assert E.names(nos) == says


# ── one sheet ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("k", range(len(FLOORS)))
def test_no_word_stands_on_another_and_no_word_on_a_mark(k):
    n, plan = SHEETS[k]["notes"], SHEETS[k]["plan"]
    words = [(("dim", i), d["box"]) for i, d in enumerate(n["dims"])]
    words += [(("tag", s["no"]), (x, foot - 0.76 * H.S_TAG, x + w + 14 * len(s["trouble"]), foot + 0.2 * H.S_TAG)) for s, x, foot, w, _p, _e in n["tags"]]
    words += [(("tag", o["no"]), (x, foot - 0.76 * H.S_TAG, x + w + 14 * len(o["trouble"]), foot + 0.2 * H.S_TAG)) for o, _t, x, foot, w, _s, _e in n["outlets"]]
    marks = [(("mark", s["no"]), (*[c - 2 for c in plan.at(s["at_pt"])], *[c + 2 for c in plan.at(s["at_pt"])])) for s in H._all(plan.doc) + plan.doc["outlets"]]
    assert {w[0][1] for w in words if w[0][0] == "tag"} == {m[0][1] for m in marks}, "a hole has no tag"
    for i, (a, p) in enumerate(words):
        for b, q in words[:i] + marks:
            assert not (p[0] < q[2] - 0.3 and p[2] > q[0] + 0.3 and p[1] < q[3] - 0.3 and p[3] > q[1] + 0.3), (a, b)


def test_a_large_mark_does_not_hide_a_small_one_and_the_words_come_last():
    seen = []

    class Watch(H.Page):
        def text(self, *a, **k):
            seen.append("word")
            return super().text(*a, **k)

        def rect(self, *a, **k):
            seen.append("paper")

        def polygon(self, pts, *a, **k):
            xs = [p[0] for p in pts]
            seen.append(("shape", max(xs) - min(xs)))
            return super().polygon(pts, *a, **k)

        def circle(self, x, y, r, *a, **k):
            seen.append(("shape", 2 * r))
            return super().circle(x, y, r, *a, **k)
    s = SHEETS[0]
    H._draw_notes(Watch(2592, 1728), s["plan"], dict(s["notes"], tags=[(dict(t[0], trouble=[]), *t[1:]) for t in s["notes"]["tags"]], outlets=[(dict(t[0], trouble=[]), *t[1:]) for t in s["notes"]["outlets"]]))
    first = seen.index("word")
    assert not [x for x in seen[first:] if x != "word"], "something is drawn over a word"
    size = [x[1] for x in seen if x != "word" and x != "paper"]
    assert size and all(a >= b - 1.5 for a, b in zip(size, size[1:])), size


@pytest.mark.parametrize("k", range(len(FLOORS)))
def test_three_schedules_one_legend_one_list_and_each_count_its_own(k):
    d, t = FLOORS[k], text_of(SHEETS[k]["pages"])
    c = d["duct_info"]["counts"]
    for title in ("PLUMBING: SLEEVE SCHEDULE", "PLUMBING: OUTLET SCHEDULE", "MECHANICAL: DUCT SCHEDULE", "SPRINKLER AND STANDPIPE: RISER SCHEDULE", "ELECTRIC RISERS: NOT IN THIS DRAWING"):
        assert title in t
    assert all(t.count(x) == 1 for x in ("LEGEND", "ENGINEER MUST DECIDE", "Numbers: 1, 2"))
    assert t.count("TO CONFIRM ") - t.count("TO CONFIRM (continued)") >= 1 and "OUTLETS TO CONFIRM" not in t
    assert f"{len(d['sleeves'])} sleeves through the 2nd floor slab" in t and f"{len(d['outlets'])} outlets of fixtures" in t and f"{c['ducts']} ducts" in t and "1 sprinkler or standpipe riser" in t


def test_the_files_and_the_screen_carry_the_same_list():
    d = FLOORS[0]
    b = io.BytesIO()
    wb = workbook([d])
    wb.save(b)
    rows = {str(c.value) for w in wb for r in w.iter_rows() for c in r if c.value}
    cad = dxf(d).decode("ascii")
    one = S.floor_payload(d, None)
    assert [x["no"] for x in one["decide"]] == [t["no"] for t in d["trouble"]] and all(x["sleeves"] == t["of"] for x, t in zip(one["decide"], d["trouble"]))
    for t in d["trouble"]:
        assert t["text"] in rows
    for r in d["outlets"] + d["ducts"]:
        assert r["no"] in rows and r["no"] in cad


# ── the ledger ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("d", FLOORS)
def test_every_mark_of_the_plumbing_plans_still_has_one_end(d):
    n = d["ledger"]
    assert n["marks"] == n["holes"] + n["outlets"] + n["asked"] + n["named"] == len(n["rows"])


# ── the places ──────────────────────────────────────────────────────────────

def test_places_looked_at_together_cost_what_each_costs_alone():
    r = random.Random(5)
    box = lambda: (lambda x, y: (x, y, x + r.uniform(5, 60), y + r.uniform(4, 12)))(r.uniform(0, 300), r.uniform(0, 300))
    seg = lambda: (r.uniform(0, 340), r.uniform(0, 340), r.uniform(0, 340), r.uniform(0, 340))
    for _ in range(25):
        t = T.Taken((10, 10, 320, 320))
        t.solid = [box() for _ in range(3)]
        for i in range(12):
            t.add(i, [box()], [seg()], open=i % 4 == 0)
        places = [([box() for _ in range(r.randint(0, 3))], [seg() for _ in range(r.randint(0, 3))]) for _ in range(9)]
        own = [t.boxes[1][1]]
        one = [t.cost(*p, own) for p in places]
        assert t.costs(places, own) == one
        t.lift(3)
        t.add("new", [box()], [seg()])                    # what is known of the others is kept, and right
        fresh = T.Taken(t.inside)
        fresh.solid, fresh.boxes, fresh.segs, fresh.open = t.solid, t.boxes, t.segs, t.open
        assert t.costs(places, own) == fresh.costs(places, own)


def test_leaders_that_need_not_cross_do_not():
    assert OS._cross(((0, 0), (10, 10)), ((0, 10), (10, 0))) and not OS._cross(((0, 0), (10, 0)), ((0, 5), (10, 5)))


def test_the_pieces_of_a_drawing_are_the_ones_scipy_finds():
    from scipy.ndimage import label
    r = np.random.default_rng(5)
    for shape in ((1, 1), (1, 9), (9, 1), (6, 7), (40, 31)):
        for share in (0.0, 0.1, 0.3, 0.5, 0.8, 1.0):
            for _ in range(12):
                on = r.random(shape) < share
                assert (H._pieces(on) == label(on, structure=np.ones((3, 3)))[0]).all()
