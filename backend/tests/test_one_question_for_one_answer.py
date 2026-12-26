"""THE SAME THING IS ASKED ONCE, AND WHAT WAS READ IS SHOWN (2026-12-26).

  two tags of one type that reach the same walls     one question, both tags in the picture
  floors whose slab plans say the same words         one question, every plan in the picture
  a concrete wall drawn off its legend's thickness   no question: Yes and No would count the same feet
  a floor with outlines nobody could measure         the columns that were read, "at least"
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_tag_at_a_junction_is_asked as J  # noqa: E402
import test_column_proof as C  # noqa: E402
import test_deck_slab_grouping as S  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_walls as W  # noqa: E402


# ── two tags, the same walls ────────────────────────────────────────────────

def loose(tag, at, cands, page="p1"):
    """a tag that names no wall, as the reading stores it"""
    return {"record_type": "wall", "status": "unattached", "page_id": page, "file_id": "f", "file_hash": "h" * 32, "page_number": 5, "sheet_number": "A-101",
            "payload": {"kind": "unattached_tag", "track": "filed", "tag": tag, "at": list(at), "box": [at[0] - 10, at[1] - 10, at[0] + 10, at[1] + 10],
                        "candidates": [{"axis": "h", "thick_in": t, "lf": lf, "rect": list(rc), "pieces": [list(rc)]} for t, lf, rc in cands]}}


WALL, OTHER = (6.0, 75.0, (400, 300, 1700, 306)), (6.0, 20.0, (400, 500, 800, 506))


@pytest.mark.parametrize("n", [2, 3, 4])
@pytest.mark.parametrize("cands", [(WALL,), (WALL, OTHER)])
def test_tags_of_one_type_on_the_same_walls_are_one_question(n, cands):
    rows = [loose("3", (500 + 300 * k, 250), cands) for k in range(n)]
    for order in itertools.islice(itertools.permutations(rows), 6):
        us = lq.tag_units(list(order))
        assert len(us) == 1
        q = lq.person_question(us[0], {}, 1, 1)
        assert q["question"].startswith(f"Which wall do the {n} tags 3 name?") and f"the {n} tags boxed" in q["help"]
        assert all(len(t["boxes"]) == n and t["rect"][0] <= 490 and t["rect"][2] >= 510 + 300 * (n - 1) for t in lq.crop_targets(us[0]))
        assert us[0]["id"] == lq.tag_units(rows)[0]["id"]                  # whatever the order the rows come in
        pick = us[0]["candidates"][0]["sig"]
        a = J.answer(us[0], "yes", choice=pick)
        assert lq.is_answered(us[0], {us[0]["id"]: a})
        assert lq.tag_says({us[0]["id"]: a}) == {("filed", pick): ("3", "Ann")}


def test_another_type_or_another_wall_is_another_question():
    assert len(lq.tag_units([loose("3", (500, 250), [WALL]), loose("4", (800, 250), [WALL])])) == 2
    assert len(lq.tag_units([loose("3", (500, 250), [WALL]), loose("3", (800, 250), [OTHER])])) == 2
    assert len(lq.tag_units([loose("3", (500, 250), [WALL]), loose("3", (800, 250), [WALL, OTHER])])) == 2


def test_one_tag_reads_as_before():
    q = lq.person_question(lq.tag_units([loose("3", (500, 250), [WALL])])[0], {}, 1, 1)
    assert q["question"] == "Which wall does tag 3 name? Its leader ends where walls meet on A-101." and "the tag boxed" in q["help"]


@pytest.mark.parametrize("said,stands", [("yes", True), ("no", False)])
def test_what_was_said_of_one_tag_before(said, stands):
    """a Yes named the wall, and the wall is what both tags are asked about; a No said nothing of the other tag"""
    old = lq.tag_units([loose("3", (500, 250), [WALL])])[0]
    a = {old["id"]: J.answer(old, said, choice=old["candidates"][0]["sig"] if said == "yes" else None)}
    now = lq.tag_units([loose("3", (500, 250), [WALL]), loose("3", (800, 250), [WALL])])[0]
    assert now["id"] != old["id"] and lq.is_answered(now, a) is stands


def test_a_picture_with_two_tags_boxes_both():
    class Page:
        width, height = 2000.0, 1500.0

        def render(self, clip, dpi):
            from PIL import Image
            return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), "white")
    u = lq.tag_units([loose("3", (500, 250), [WALL]), loose("3", (800, 250), [WALL])])[0]
    from io import BytesIO
    from PIL import Image
    png, w, h = lq.render_crop([(Page(), t) for t in lq.crop_targets(u)])
    im = Image.open(BytesIO(png)).convert("RGB")
    clip = lq.crop_box(lq.crop_targets(u)[0]["rect"], 2000, 1500)
    k = w / (clip[2] - clip[0])
    for x in (500, 800):
        col = [im.getpixel((int((x - clip[0]) * k), y)) for y in range(int((250 - clip[1]) * k))]
        assert any(p[0] > 150 and p[1] < 100 for p in col), x


# ── floors whose slab plans say the same ────────────────────────────────────

def slab_job(words, inches=(8, 8, 8), architect=12):
    """floors 1 to 3, each with its own framing plan: a thickness that is read, and `words` that are not"""
    recs = []
    for n, (w, t) in enumerate(zip(words, inches), 2):
        s = f"S-10{n}"
        recs += [S.rec(s, S.plan(n), f'SLAB SHALL BE {t}" THICK U.O.N.', s), S.rec(s, S.plan(n), w, s)]
    recs.append(S.arch(architect))
    return S.job(recs, [S.iv(n, n + 1) for n in range(1, 4)])


def test_floors_whose_plans_say_the_same_words_are_one_question():
    j = slab_job([f"TOP OF SLAB ELEVATION {36.39 + 10 * n:.2f}' U.O.N., SLAB THICKNESS SEE PLAN" for n in range(3)])
    assert S.groups(j) == [["1", "2", "3"]]
    q = S.dh.person_question(j.plan()["asks"][0], j.a)
    assert q["question"] == "Floors 1 to 3: how thick is the slab over each?" and q["split"]
    assert {p["sheet"] for p in q["pictures"]} >= {"S-102", "S-103", "S-104"}                 # every plan is shown


def test_other_words_on_one_plan_keep_its_floor_apart():
    same = "SLAB THICKNESS SEE PLAN, TOP OF SLAB ELEVATION {}' U.O.N."
    j = slab_job([same.format("36.39"), same.format("46.39") + " SLAB THICKNESS VARIES AT RAMP", same.format("56.39")])
    assert ["2"] in S.groups(j)


def test_another_thickness_keeps_its_floor_apart():
    assert ["3"] in S.groups(slab_job(["SLAB THICKNESS SEE PLAN"] * 3, inches=(8, 8, 10)))


# ── a concrete wall drawn off its legend ────────────────────────────────────

@pytest.mark.parametrize("wall,legend,asked", [("concrete", "concrete", False), ("concrete", "partition", False), ("partition", "concrete", False),
                                               ("partition", "partition", True)])
def test_a_question_that_moves_no_number_is_not_asked(wall, legend, asked):
    got = W.tag_mismatch({"wall_kind": wall, "legend_kind": legend, "legend_in": [10.0], "measured_in": 12.0, "tag": "S1"},
                         {"sheet_number": "A-101", "page_number": 3})
    assert bool(got) is asked


# ── the columns that were read ──────────────────────────────────────────────

SKIP = [{"what": "concrete outline", "why": "not rectilinear in any one rotation", "at": [700.0, 300.0]}]


@pytest.mark.parametrize("n", [1, 2, 5])
def test_a_floor_with_an_outline_nobody_could_measure_has_an_at_least_number(n):
    walls = [C.col_row(400 + 150 * k, 500, cid=k) for k in range(n)]
    s = [C.s_col(400 + 150 * k, 500) for k in range(n)]
    r = C.build(wall_rows=walls, structure_rows=s + C.track_rows(s, SKIP))
    got = C.count_lines(r)
    assert [l.qty for l in got] == [float(n)] and got[0].note.startswith("at least: 1 outline the app could not measure is not in it (1 question to answer)")
    whole = [l for l in r.lines if l.trade == "Structure" and l.item == "Columns"]
    assert [l.qty for l in whole] == [float(n)] and whole[0].note.startswith("at least")
    assert all("not in it" in t.missing for t in r.totals if t.item.startswith("Columns"))     # never a finished total
    assert "Column" not in " ".join(t.item for t in r.totals if not t.missing)


def test_a_floor_that_misses_columns_for_another_reason_still_has_no_number():
    walls = [C.col_row(500, 500)] + [C.col_row(900 + 200 * k, 900, cid=9 + k) for k in range(2)]    # two the structural plan does not show
    s = [C.s_col(500, 500)]
    assert C.count_lines(C.build(wall_rows=walls, structure_rows=s + C.track_rows(s, SKIP))) == []


def test_no_column_read_is_no_number():
    s = [C.s_col(5000, 5000)]                                                                       # (outside the drawing)
    r = C.build(wall_rows=[C.col_row(500, 500)], structure_rows=s + C.track_rows(s, SKIP))
    assert C.count_lines(r) == [] and not [l for l in r.lines if l.item == "Columns"]
