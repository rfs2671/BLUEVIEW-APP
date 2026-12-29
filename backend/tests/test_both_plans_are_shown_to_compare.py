"""A place where two drawings disagree is shown on both of them, each as it is drawn. One plan with the other's outline laid over it cannot be
compared by eye; and a sheet shown at the wrong spot is worse than none, so a sheet is shown only when its own outlines land where it draws them."""
import pytest

from lib import plan_clash_concrete as X, plan_clash_two_plans as T
from lib.plan_align import to_arch_point as to_arch


def on(**k):
    return dict({"dx": 40.0, "dy": 15.0, "rotation": 0, "usable": True}, **k)


SIZES = [on(ratio=4 / 3), on(scale=4 / 3), on(), on(ratio=0.5, rotation=90)]
WALL_S = [[300.0, 200.0], [312.0, 200.0], [312.0, 320.0], [300.0, 320.0]]


def member(reg, sheet="S-101.00", page="s1", arch="a1", wall=WALL_S):
    return {"a_sheet": {"page_id": arch}, "s_sheet": {"page_id": page, "sheet_number": sheet}, "registration": reg,
            "polygon_s": wall, "polygon_a": [list(to_arch(x, y, reg)) for x, y in wall]}


def crop(reg, **k):
    a = member(reg)["polygon_a"]
    xs, ys = [q[0] for q in a], [q[1] for q in a]
    return dict({"page_id": "a1", "sheet": "A-002", "box": [min(xs) - 90, min(ys) - 60, max(xs) + 90, max(ys) + 60], "members": [a],
                 "tint": [], "tint_of": "architect", "hits": [], "plans": ["S-101, the structural plan", "A-002, the architect's plan"]}, **k)


@pytest.mark.parametrize("reg", SIZES, ids=["ratio", "scale", "one size", "turned"])
def test_the_structural_plan_is_cut_where_it_draws_the_wall(reg):
    lay = X.engineers_sheet(crop(reg), [member(reg)])
    assert lay["page_id"] == "s1" and lay["sheet"] == "S-101"
    first = X.drawn_on(crop(reg, drawn_on=lay))
    (wall,) = first["members"]
    assert all(q == pytest.approx(p, abs=0.01) for q, p in zip(wall, WALL_S))
    x0, y0, x1, y1 = first["box"]
    assert x0 < 300 and y0 < 200 and x1 > 312 and y1 > 320


@pytest.mark.parametrize("rows", [
    [member(on(ratio=4 / 3, usable=False))],                                               # its place is not proven
    [dict(member(on(ratio=4 / 3)), registration=on())],                                    # its size is not told: it would land elsewhere
    [member(on(ratio=4 / 3), sheet="S-102.00")],                                           # not the sheet the picture names
    [member(on(ratio=4 / 3), arch="a2")],                                                  # laid on another plan
    [member(on(ratio=4 / 3)), member(on(ratio=4 / 3), page="s2")],                         # two sheets of that number
    []], ids=["not usable", "lands elsewhere", "other sheet", "other plan", "two", "none"])
def test_a_sheet_that_is_not_proven_is_not_shown(rows):
    assert X.engineers_sheet(crop(on(ratio=4 / 3)), rows) is None


def test_a_place_with_nothing_of_the_structural_plan_shows_one_plan():
    c = {k: v for k, v in crop(on()).items() if k not in ("members", "plans")}
    assert X.engineers_sheet(c, [member(on())]) is None
    assert X.engineers_sheet(crop(on(), tint_of="unread"), [member(on())]) is None


def pipe(at, reg, sheet="P-202.00", page="p1"):
    return {"arch_page_id": "a1", "plumbing_page_id": page, "plumbing_sheet": sheet, "registration": reg, "stack_at": at, "at_arch": list(to_arch(*at, reg))}


def test_the_plumbing_plan_is_the_one_whose_own_pipes_stand_at_the_rings():
    reg = on(ratio=0.5)
    a, b = pipe([310.0, 210.0], reg), pipe([330.0, 260.0], reg)
    ring = lambda *ps: crop(on(), marks=[[*p["at_arch"], 3.0] for p in ps])                 # noqa: E731
    other = pipe([500.0, 500.0], reg, "P-101.00", "p2")
    assert T.pipes_sheet(ring(a, b), [a, b, other])["sheet"] == "P-202"
    assert T.pipes_sheet(ring(a, other), [a, b, other]) is None                              # no one sheet draws both
    assert T.pipes_sheet(ring(a), [a, dict(a, plumbing_page_id="p3")]) is None               # two sheets draw it
    assert T.pipes_sheet(ring(a), [dict(a, registration=dict(reg, usable=False))]) is None
    assert T.pipes_sheet(crop(on()), [a]) is None                                            # nothing ringed


def test_an_unread_area_keeps_a_sheet_told_by_scale():
    assert {"scale", "ratio"} <= set(X.LAY)


# ── both in the room of one picture ────────────────────────────────────────

def tile(colour, w=600, h=440):
    from PIL import Image
    return Image.new("RGB", (w, h), colour)


RED, BLUE = (200, 0, 0), (0, 0, 200)


@pytest.mark.parametrize("about, beside", [([0.5, 0.1, 0.55, 0.9], True), ([0.1, 0.5, 0.9, 0.55], False)], ids=["upright wall", "wall across"])
def test_the_pair_takes_the_room_of_one_picture(about, beside):
    out = X.pair_picture([(tile(RED), "S-101, structural"), (tile(BLUE), "A-002, architect")], [about] * 2)
    assert out.width / out.height > 1.1                                                      # (one picture is 600 x 440: the answers stay on the screen)
    one, two = ((150, 300), (450, 300)) if beside else ((300, 120), (300, out.height - 60))
    assert out.getpixel(one) == RED and out.getpixel(two) == BLUE


def test_the_place_is_in_both_halves_even_at_the_edge():
    a, b = tile(RED), tile(BLUE)
    for t in (a, b):
        t.paste((0, 255, 0), (580, 200, 596, 260))
    out = X.pair_picture([(a, "S"), (b, "A")], [[580 / 600, 200 / 440, 596 / 600, 260 / 440]] * 2)
    green = [x for x in range(out.width) if any(out.getpixel((x, y)) == (0, 255, 0) for y in range(200, 300))]
    assert len([x for x in green if x < out.width // 2]) == 16 == len([x for x in green if x > out.width // 2])


@pytest.mark.parametrize("about, second", [([0.1, 0.1, 0.9, 0.9], tile(BLUE)), ([0.5, 0.1, 0.55, 0.9], tile(BLUE, 440, 600)), (None, tile(BLUE))],
                         ids=["too big for a half", "turned", "nothing marked"])
def test_what_does_not_fit_in_halves_is_not_cut(about, second):
    assert X.pair_picture([(tile(RED), "S"), (second, "A")], [about] * 2) is None


def test_what_a_picture_is_about_is_its_outline_not_the_concrete_round_it():
    c = {"box": [0, 0, 100, 200], "members": [[[40, 50], [60, 50], [60, 150], [40, 150]]], "tint": [[[0, 0], [100, 0], [100, 200]]], "marks": []}
    assert X.what_it_is_about(c) == [0.4, 0.25, 0.6, 0.75]
    assert X.what_it_is_about({"box": [0, 0, 100, 200], "tint": [[[10, 20], [30, 20], [30, 40]]]}) == [0.1, 0.1, 0.3, 0.2]
    assert X.what_it_is_about({"box": [0, 0, 100, 200]}) is None


def test_a_sheet_drawn_the_other_way_up_is_cut_at_its_own_end():
    """Turned by half, a sheet's cut has the shape of the architect's and the place at the other end of it."""
    reg = on(ratio=1.0, rotation=180)
    c = crop(reg)
    c["box"] = [c["box"][0] + 80, c["box"][1], c["box"][2] + 300, c["box"][3]]                # the wall is near the left edge
    first = X.drawn_on(dict(c, drawn_on=X.engineers_sheet(c, [member(reg)])))
    here, there = X.what_it_is_about(c), X.what_it_is_about(first)
    assert here[2] < 0.2 and there[0] > 0.8
    a, b = tile(RED), tile(BLUE)
    for t, q in ((a, there), (b, here)):
        t.paste((0, 255, 0), (int(q[0] * 600), 200, int(q[2] * 600), 240))
    out = X.pair_picture([(a, "S"), (b, "A")], [there, here])
    green = [x for x in range(out.width) if any(out.getpixel((x, y)) == (0, 255, 0) for y in range(200, 280))]
    assert any(x < out.width // 2 for x in green) and any(x > out.width // 2 for x in green)


# ── the plumbing plan of a pipe drawn sideways, and of drains two plans do not agree on ─────────────────────────

def lines(pieces, reg, sheet="P-202.00", page="p1"):
    """A stored row of straight pipe pieces as lib.plan_stacks keeps it: each in the architect's frame and in the sheet's own."""
    return {"record_type": "pipe_segments", "arch_page_id": "a1", "plumbing_page_id": page, "plumbing_sheet": sheet, "registration": reg,
            "segments_p": [[*a, *b, "storm"] for a, b in pieces], "segments": [[*to_arch(*a, reg), *to_arch(*b, reg), "storm"] for a, b in pieces], "curves": [], "curves_p": []}


def hung(reg, a=(250.0, 260.0), b=(380.0, 260.0)):
    return crop(on(), marks=[], runs=[[list(to_arch(*a, reg)), list(to_arch(*b, reg))]])


PIPE = [((200.0, 260.0), (500.0, 260.0))]


@pytest.mark.parametrize("reg", SIZES, ids=["ratio", "scale", "one size", "turned"])
def test_a_pipe_hung_under_the_ceiling_is_shown_on_the_plumbing_plan_that_draws_it(reg):
    item = {"crop": hung(reg), "sheets": ["S-101.00", "A-002.00", "P-202.00"]}
    got = T.lay_out(item, [member(on())], [lines(PIPE, reg)])
    assert got["pipes_on"]["sheet"] == "P-202"
    first, second = T.plans(got)
    assert (first[0]["sheet"], first[1], second[0]["sheet"], second[1]) == ("S-101", "structural", "P-202", "plumbing")
    (run,) = second[0]["runs"]
    assert run == [pytest.approx([250.0, 260.0], abs=0.01), pytest.approx([380.0, 260.0], abs=0.01)]


def test_a_plumbing_plan_that_does_not_draw_the_whole_pipe_is_not_shown():
    reg = on(ratio=0.5)
    half, off = [((200.0, 260.0), (320.0, 260.0))], [((200.0, 266.0), (500.0, 266.0))]
    for rows in ([lines(half, reg)], [lines(off, reg)], [lines(PIPE, dict(reg, usable=False))], [dict(lines(PIPE, reg), registration=on())], [dict(lines(PIPE, reg), arch_page_id="a2")], []):
        assert T.pipes_sheet(hung(reg), rows) is None
        assert [q[1] for q in T.plans(T.lay_out({"crop": hung(reg)}, [member(on())], rows))] == ["structural", "architect"]


def test_of_two_plumbing_plans_that_draw_it_the_one_the_place_names_is_shown():
    reg = on(ratio=0.5)
    rows = [lines(PIPE, reg), lines(PIPE, reg, "P-102.00", "p2")]
    assert T.pipes_sheet(hung(reg), rows, ["S-101.00", "P-102.00"])["sheet"] == "P-102"
    assert T.pipes_sheet(hung(reg), rows, ["P-202", "P-102"]) is None and T.pipes_sheet(hung(reg), rows) is None


def drains(pts, reg, sheet="P-212.00", page="p9"):
    return {"record_type": "pipe_symbols", "arch_page_id": "a1", "plumbing_page_id": page, "plumbing_sheet": sheet, "registration": reg,
            "symbols": [{"x": x, "y": y, "at_arch": list(to_arch(x, y, reg))} for x, y in pts]}


def test_a_pipe_no_round_tag_points_at_is_found_among_the_sheets_symbols():
    reg = on(ratio=0.5)
    row = drains([(310.0, 210.0)], reg, "P-101.00")
    assert T.pipes_sheet(crop(on(), marks=[[*row["symbols"][0]["at_arch"], 3.0]]), [row])["sheet"] == "P-101"


def test_drains_two_plans_do_not_agree_on_are_shown_on_both():
    reg = on(ratio=0.5)
    row = drains([(310.0, 210.0), (700.0, 600.0)], reg)
    c = {"page_id": "a1", "sheet": "A-009", "box": [0, 0, 900, 700], "member": [], "members": [], "tint": [], "hits": [], "runs": [],
         "marks": [[*s["at_arch"], 9.0] for s in row["symbols"]]}
    item = {"crop": c, "sheets": ["P-212.00", "A-009.00"], "story": ["P-212 draws 2 roof drains here and A-009 prints 1."]}
    first, second = T.plans(T.lay_out(item, [], [row]))
    assert (first[0]["sheet"], first[2], second[0]["sheet"], second[2]) == ("P-212", "the plumbing plan", "A-009", "the architect's plan")
    assert [m[:2] for m in first[0]["marks"]] == [pytest.approx([310.0, 210.0], abs=0.01), pytest.approx([700.0, 600.0], abs=0.01)]
    # a place that compares something else (the sleeve drawing), or drains the sheet does not draw there, keeps its one plan
    assert len(T.plans(T.lay_out(dict(item, story=["P-212 draws 2 roof drains and no sleeve is drawn there."]), [], [row]))) == 1
    assert len(T.plans(T.lay_out(item, [], [drains([(310.0, 210.0)], reg)]))) == 1


def test_a_sheet_that_left_the_set_is_not_shown():
    reg = on(ratio=0.5)
    got = T.lay_out({"crop": hung(reg)}, [member(on())], [lines(PIPE, reg)])
    assert [q[1] for q in T.plans(got, lambda c: c["page_id"] != "p1")] == ["structural", "architect"]
    assert [q[1] for q in T.plans(got, lambda c: c["page_id"] != "s1")] == ["architect"]
