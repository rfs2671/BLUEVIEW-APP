"""A plan prints "BEDROOM #1" over its figure and, in the closet beside it, the figure over "CLOSET". Read only from above,
half the rooms of a floor were neither counted nor listed. Generated labels, no drawing."""
import os
import random
import sys

import pytest

BACKEND = os.environ.get("AREAS_BACKEND") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

from lib import plan_areas as A  # noqa: E402

ROOMS = ["CLOSET", "BATHROOM", "KITCHENETTE", "LIVINGROOM", "EL. HWH ROOM", "LIVING ROOM", "BEDROOM #2", "STORAGE", "REFUSE ROOM"]


def W(text, cx, y, h=5.0):
    """The words of one line centred on cx, its top at y."""
    ws = text.split()
    wide = [0.6 * h * len(w) for w in ws]
    x = cx - (sum(wide) + 0.3 * h * (len(ws) - 1)) / 2
    out = []
    for w, d in zip(ws, wide):
        out.append((w, x, y, x + d, y + h, "ltr"))
        x += d + 0.3 * h
    return out


def over(name, fig, cx, y, h=5.0):
    """The name over its figure."""
    return W(name, cx, y, 1.2 * h) + W(f"{fig} SF", cx, y + 1.45 * h, h)


def under(name, fig, cx, y, h=5.0):
    """The figure over its name."""
    return W(f"{fig} SF", cx, y, h) + W(name, cx, y + 1.25 * h, 1.2 * h)


class Page:
    def __init__(self, words):
        self.directed_word_boxes = list(words)


def read(words):
    """(the rooms counted, the rows listed with a reason, what became of every figure)."""
    figs = []
    rows = A.stated_only(Page(words), "no room map", figures=figs)
    kind = lambda r: A.stated_kind({"status": r["status"], "payload": dict(r, printed_sf=r["printed"], computed_sf=None)})  # noqa: E731
    rooms = sorted((r["name"], r["printed"]) for r in rows if kind(r) in ("plan", "twice", "table"))
    said = [r for r in rows if kind(r) in ("unread", "not_room", "refused")]
    assert len(figs) == len(A.sf_figures(words)) == len({tuple(f["box"]) for f in figs}), "every figure ends once"
    return rooms, said, figs


def rooms_of(words):
    """The rooms counted, asked in a way the reader before this one answers too."""
    rows = A.stated_only(Page(words), "no room map")
    kind = lambda r: A.stated_kind({"status": r["status"], "payload": dict(r, printed_sf=r["printed"], computed_sf=None)})  # noqa: E731
    return sorted((r["name"], r["printed"]) for r in rows if kind(r) in ("plan", "twice", "table"))


@pytest.mark.parametrize("seed", range(120))
def test_labels_printed_both_ways_on_one_plan_are_all_counted(seed):
    r = random.Random(seed)
    words, want = [], []
    for i in range(r.randint(4, 24)):
        name, fig = r.choice(ROOMS), f"{r.uniform(4, 290):.{r.choice([0, 2])}f}"
        cx, y = 200 + 130 * (i % 6) + r.uniform(-15, 15), 200 + 60 * (i // 6) + r.uniform(-10, 10)
        words += r.choice([over, under])(name, fig, cx, y)
        want.append((name, float(fig)))
    assert rooms_of(words) == sorted(want)
    r.shuffle(words)
    rooms, said, figs = read(words)
    assert rooms == sorted(want) and not said and {f["end"] for f in figs} == {"room"}


@pytest.mark.parametrize("seed", range(120))
def test_labels_stacked_close_never_swap_names(seed):
    """Closets one over another, each printed either way, with less than a name's reach between them."""
    r = random.Random(100 + seed)
    words, want, y = [], [], 200
    for i in range(r.randint(2, 6)):
        name, fig = r.choice(ROOMS), 10 + i + 0.25
        words += r.choice([over, under])(name, fig, 400, y)
        want.append((name, fig))
        y += 2.65 * 5 + r.uniform(3.0, 9.0)
    rooms, said, _figs = read(words)
    assert rooms == sorted(want) and not said


def test_a_name_as_near_to_two_figures_is_neither_ones():
    words = W("20.50 SF", 400, 200) + W("CLOSET", 400, 206.5, 6) + W("35.25 SF", 400, 214)
    rooms, said, _f = read(words)
    assert rooms == [] and sorted(r["printed"] for r in said) == [20.5, 35.25]
    assert all("another figure" in r["why"] for r in said)


def test_a_name_goes_to_the_nearer_figure_and_the_other_is_said():
    words = W("20.50 SF", 400, 200) + W("CLOSET", 400, 205.5, 6) + W("35.25 SF", 400, 215)
    rooms, said, _f = read(words)
    assert rooms == [("CLOSET", 20.5)] and [r["printed"] for r in said] == [35.25]
    words = W("20.50 SF", 400, 200) + W("CLOSET", 400, 209, 6) + W("35.25 SF", 400, 215.5)
    rooms, said, _f = read(words)
    assert rooms == [("CLOSET", 35.25)] and [r["printed"] for r in said] == [20.5]


def test_a_label_with_its_name_over_it_keeps_it_beside_a_name_with_no_figure():
    words = over("BEDROOM #1", "91.25", 400, 200) + W("CLOSET", 400, 214, 6)
    assert read(words)[0] == [("BEDROOM #1", 91.25)]


def test_two_figures_over_one_name_are_both_said():
    rooms, said, _f = read(W("20.50 SF", 385, 200) + W("8.25 SF", 420, 200) + W("LIVING ROOM / DINING", 402, 206.5, 6))
    assert rooms == [] and sorted(r["printed"] for r in said) == [8.25, 20.5]


@pytest.mark.parametrize("beside", ["P1E", "P3", "S3"])
def test_a_partition_tag_beside_the_figure_is_no_sentence(beside):
    words = under("EL. HWH ROOM", "8.75", 400, 200)
    x = min(w[1] for w in words if w[0] == "8.75")
    words.append((beside, x - 14, 197.5, x - 4.3, 204, "ltr"))
    assert rooms_of(words) == [("EL. HWH ROOM", 8.75)]


def test_a_dimension_under_the_name_is_not_its_figure():
    words = under("CLOSET", "6.75", 400, 200) + W("3'-5\"", 400, 214)
    assert rooms_of(words) == [("CLOSET", 6.75)]


def test_a_short_name_with_a_dot_is_read():
    assert rooms_of(over("CL.", "8.24", 400, 200)) == [("CLOSET", 8.24)]


@pytest.mark.parametrize("words, end, why", [
    (W("15 SF", 400, 200), "no name", "a figure of 15 SF with no room name read"),
    (W("15 SF", 400, 200) + W("DOWN", 400, 206.5, 6), "no name", "a figure of 15 SF with no room name read"),
    (W("SEE NOTE FOR 71 SF OF GLASS", 400, 200), "not a room", "line of text"),
    (W("NET: 482 SF", 400, 200), "not a room", "NET area"),
    (W("APT. #C", 400, 193) + W("702 SF", 400, 200), "not a room", "a whole apartment"),
    (W("2-BEDROOM", 400, 193) + W("808 SF", 400, 200), "not a room", "a whole apartment"),
    (W("ROOFING ZONE", 400, 193) + W("893.25 SF", 400, 200), "not a room", "which is no room"),
    (W("3'-0\" X 5'-0\" = 15 SF", 400, 200), "not a room", "calculation"),
    (W("CLOSET 4'-2\"", 400, 206.5, 6) + W("15 SF", 400, 200), "no name", "printed dimension"),
])
def test_a_figure_that_is_no_counted_room_is_listed_with_its_true_reason(words, end, why):
    rooms, said, figs = read(words)
    assert rooms == [] and [f["end"] for f in figs] == [end]
    assert len(said) == 1 and why in said[0]["why"], said[0]["why"]
    text = A.stated_text({"status": said[0]["status"], "payload": dict(said[0], printed_sf=said[0]["printed"], computed_sf=None)})
    assert text["kind"] == ("unread" if end == "no name" else "not_room") and why in text["sentence"] or "could not be read whole" in text["sentence"]


def _light_air(rows, x=1000, y=1000):
    h = 9.0
    out = W("LIGHT & AIR CALCULATIONS", x + 60, y - 40, h)
    for w, dx in (("Room", 0), ("Area", 90), ("Required", 160), ("Provided", 230)):
        out.append((w, x + dx, y, x + dx + 40, y + h, "ltr"))
    y += 16
    out += [("APT", x - 40, y, x - 22, y + h, "ltr"), ("2B", x - 18, y, x - 8, y + h, "ltr")]
    for name, fig in rows:
        y += 16
        cx = x
        for w in name.split():
            out.append((w, cx, y, cx + 5 * len(w), y + h, "ltr"))
            cx += 5 * len(w) + 3
        for v, dx in ((fig, 90), ("30.00", 160), ("15.30", 230)):
            out += [(str(v), x + dx, y, x + dx + 22, y + h, "ltr"), ("SF", x + dx + 25, y, x + dx + 35, y + h, "ltr")]
    return out


def test_a_living_room_of_the_table_finds_its_label_and_the_tables_cells_are_not_listed():
    words = under("LIVINGROOM", "246.94", 400, 200) + over("BEDROOM #1", "86.92", 600, 200) + _light_air([("LIVINGROOM", 247), ("BEDROOM #1", 87)])
    rows = A.stated_only(Page(words), "")
    assert sorted((r["name"], r["printed"], tuple(r["stated_by"])) for r in rows) == [
        ("BEDROOM #1", 86.92, ("Light & Air table", "plan label")), ("LIVINGROOM", 246.94, ("Light & Air table", "plan label"))]
    ends = [f["end"] for f in read(words)[2]]
    assert ends.count("room") == 2 and ends.count("table") == 6 and len(ends) == 8


def test_a_living_area_is_a_room():
    assert rooms_of(over("LIVING AREA", "169", 400, 200)) == [("LIVING AREA", 169.0)]


def test_closets_in_a_column_are_rooms_and_never_a_table():
    words = [w for i in range(5) for w in under("CLOSET", f"{5 + i}.50", 400, 200 + 20 * i)]
    assert len(rooms_of(words)) == 5


# ── the figure in brackets: "BEDROOM" over "(104 SQ.FT.)" ──────────────────

def bracketed(name, fig, cx, y, unit="SQ.FT.", h=8.5):
    return W(name, cx, y, 1.1 * h) + W(f"({fig} {unit})", cx, y + 1.7 * h, h)


@pytest.mark.parametrize("unit", ["SQ.FT.", "SF", "SQ. FT.", "S.F.", "SQFT"])
@pytest.mark.parametrize("name", ["BEDROOM", "KITCHEN/LIVING", "FOYER", "HOME OFFICE", "KITCHENETTE", "LIVING/DINING"])
def test_an_area_in_brackets_under_a_room_name_is_that_rooms(name, unit):
    words = bracketed(name, "104", 400, 200, unit) + bracketed("BEDROOM", "54.9", 700, 200, unit)
    assert rooms_of(words) == sorted([(name, 104.0), ("BEDROOM", 54.9)])
    assert [f["end"] for f in read(words)[2]] == ["room", "room"]


@pytest.mark.parametrize("words", [
    W("PROVIDE GLASS (104 SQ.FT.) AT STAIR", 400, 200),
    W("BEDROOM", 400, 184, 9) + W("104 SF PROVIDED > 96 SF (80 SF MIN)", 400, 200),
    W("BEDROOM", 400, 184, 9) + W("(80 SQ.FT. MIN)", 400, 200),
])
def test_brackets_inside_a_line_of_text_are_no_room(words):
    rooms, said, _f = read(words)
    assert rooms == [] and said


def test_a_wall_tag_beside_the_name_is_not_in_it_and_a_two_bedroom_is_still_an_apartment():
    words = bracketed("KITCHEN/LIVING", "154", 400, 200)
    x = words[0][1]
    assert rooms_of(words + [("9", x - 15, 200, x - 8, 210.2, "ltr")]) == [("KITCHEN/LIVING", 154.0)]
    assert read(W("2 BEDROOM UNIT", 400, 190, 8) + W("707 SF", 400, 200, 8))[0] == []


def test_a_name_of_two_rooms_over_a_one_word_figure_is_counted():
    assert rooms_of(W("KITCHEN/LIVING", 400, 190, 6) + W("151SF", 400, 198.5)) == [("KITCHEN/LIVING", 151.0)]


def test_the_reason_never_calls_a_known_room_name_unknown():
    """Whatever stands between a room name and its figure, the reason said is true."""
    for between in ("X", "(NIC)", "*", "~"):
        for name in ROOMS + ["BEDROOM", "KITCHEN/LIVING", "LIVING/DINING"]:
            words = W(name, 400, 190, 6) + W(f"{between} 104 SQ. FT.", 400, 198.5)
            _rooms, said, _f = read(words)
            assert not any("not a room name the app knows" in r["why"] for r in said), said
