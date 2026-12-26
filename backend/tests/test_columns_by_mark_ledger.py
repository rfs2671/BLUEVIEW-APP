"""The ledger: every sheet that could be a plan, every column-sized outline, every mark and every schedule cell ends counted or
named. Generated sheets only; the truth is the generator's."""
from __future__ import annotations

import math
import random
from collections import Counter

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark as G  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

M = ["C1", "C2", "C3", "C4"]
ALL = {m: {f: (12, 24) for f in range(4)} for m in M}
SPOTS = [(300 + 130 * i, 300 + 140 * j) for j in range(4) for i in range(8)]
SCALE = '3/16" = 1\'-0"'


def column(sh, x, y, mark, rng, fill=None, speckled=False, size=(12, 24)):
    r = G.outline(sh, x, y, size, False)
    sh.rect(*r, fill=fill)
    if speckled:
        G.speckle(sh, *r, rng)
    if mark:
        sh.text(x, y, mark)
    return r


def build(tmp_path, plans, marks=M, cells=ALL, scale=True, extra_schedule=None, name="s"):
    """plans: [(sheet number, title, draw(sheet))]; a sheet number "SCHED" draws on the schedule's own sheet."""
    doc = fitz.open()
    sched = G.Sheet(doc, 0, False)
    G.draw_schedule(sched, marks, cells, (True, False), random.Random(0))
    if extra_schedule:
        extra_schedule(sched)
    pages = [{"page_id": "s", "page_number": 1, "sheet_number": "S-301", "sheet_title": "COLUMN SCHEDULE", "discipline": "S"}]
    for sn, title, draw in plans:
        same = sn == "SCHED"
        sh = sched if same else G.Sheet(doc, 0, False)
        draw(sh)
        sh.slab()
        if scale:
            sh.text(700, 1040, SCALE, size=10)
        if same:
            pages[0] = dict(pages[0], sheet_number="S-101", sheet_title=title)
        else:
            pages.append({"page_id": sn, "page_number": len(doc), "sheet_number": sn, "sheet_title": title, "discipline": "S"})
    path = str(tmp_path / f"{name}.pdf")
    doc.save(path)
    return CM.read_set(pages, lambda p: open_page(path, p["page_number"]))


def sizes(got):
    """The totals of each size, without the row that adds them up."""
    return [t for t in got.totals if t.item != T.ALL_COLUMNS]


def takeoff(res):
    return T.column_lines([{"record_type": "structure_track", "track": "filed", "columns_by_mark": CM.report(res)}])


def whole(got, words):
    """Whether the takeoff shows this floor's number without "at least"."""
    here = [x for x in got.lines if x.level == words]
    return bool(here) and not any("at least" in (x.note or "") for x in here)


def four(rng, **kw):
    def draw(sh):
        for i, m in enumerate(M):
            column(sh, 300 + 200 * i, 300, m, rng, **dict({"speckled": True}, **kw))
    return draw


def open_kinds(res, level="FLOOR_2"):
    return Counter(n["kind"] for n in res["floors"][level]["named"] if n["open"])


@pytest.mark.parametrize("title", ["2ND FLOOR FRAMING PLAN AND DETAILS", "2ND FLOOR FRAMING PLAN - PART A",
                                   "LOWER LEVEL FRAMING PLAN", "FOUNDATION PLAN"])
def test_a_plan_sheet_that_is_not_read_makes_the_total_at_least(tmp_path, title):
    rng = random.Random(1)
    res = build(tmp_path, [("S-101", "1ST FLOOR FRAMING PLAN", four(rng)), ("S-102", title, four(rng))])
    got = takeoff(res)
    assert [t.qty for t in got.totals] == [4.0, 4.0]                       # the size, and every column together
    assert "S-102" in got.totals[0].missing
    assert any("S-102" in r.reason and title in r.reason for r in got.refused)


def test_a_plan_printed_on_the_schedule_sheet_is_still_read(tmp_path):
    rng = random.Random(2)

    def on_schedule(sh):
        for i, m in enumerate(M):
            column(sh, 300 + 200 * i, 850, m, rng, speckled=True)
    res = build(tmp_path, [("SCHED", "1ST FLOOR FRAMING PLAN", on_schedule), ("S-102", "2ND FLOOR FRAMING PLAN", four(rng))])
    assert res["floors"]["FLOOR_1"]["by_mark"] == {m: 1 for m in M}
    assert not open_kinds(res, "FLOOR_1"), "the schedule's own cells are not columns of the plan"


def test_the_older_readers_rows_stay_only_on_floors_this_count_never_looked_at():
    def row(level, sheet):
        return {"record_type": "structure", "track": "filed", "level": level, "element": "column", "tag": None,
                "attrs": {"system": "concrete_column", "size_in": "12x24", "drawn_as": "at_level"}, "evidence": {},
                "s_sheet": {"sheet_number": sheet}, "placement": "placed", "label": "col"}
    track = {"record_type": "structure_track", "track": "filed", "columns_by_mark": {"schedule_sheets": ["S-301"], "floors": {
        "FLOOR_1": {"count": 1, "by_size": {"12X24": 1}, "named": [], "sheet": "S-101"},
        "FLOOR_2": {"count": None, "by_size": {}, "named": [], "sheet": "S-102"}}}}
    for level, sheet, kept in (("FLOOR_1", "S-101", False), ("FLOOR_2", "S-102", False), ("FLOOR_3", "S-103", True),
                               ("ROOF", "S-102", False)):
        got = T.structure_lines([row(level, sheet), track], {})
        assert any(x.item == T.OUTLINE_ITEM for x in got.lines + got.refused) is kept, level


def test_a_round_column_with_a_beam_into_its_face_is_counted(tmp_path):
    rng = random.Random(3)

    def draw(sh):
        four(rng)(sh)
        r = 12 * G.PPI
        for x in (300, 500, 700, 900):
            sh.circle(x, 600, r)
            G.speckle(sh, x - r, 600 - r, x + r, 600 + r, rng)
            sh.text(x, 600, "C5")
            sh.line((x + r, 600), (x + r + 80, 600), width=0.6)
        sh.circle(300, 800, r)                                          # a plain circle with a long line: may be a bubble
        sh.line((300 + r, 800), (300 + r + 120, 800), width=0.6)
        sh.text(300, 800, "C5")

    def rounds(s):
        for k in range(4):
            s.text(150 + 62 * 4 + 31, 130 + 58 * k + 23, '24" DIA', size=8)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], marks=M + ["C5"], cells=dict(ALL, C5={}),
                extra_schedule=rounds)
    assert res["floors"]["FLOOR_2"]["by_mark"]["C5"] == 4
    assert open_kinds(res) == {"bubble_or_column": 1}


@pytest.mark.parametrize("note", ["4 #5T AT TOP", "SEE NOTE 3 TYP", "#3@8 TIES"])
def test_a_mark_that_touches_a_note_does_not_drop_its_column(tmp_path, note):
    rng = random.Random(4)

    def draw(sh):
        four(rng, speckled=False)(sh)
        column(sh, 300, 700, "C1", rng)
        sh.text(304 + fitz.get_text_length(note, fontsize=9) / 2 + 3, 700, note, size=9)
        column(sh, 700, 700, "C2", rng)
        sh.text(712 + fitz.get_text_length(note, fontsize=9) / 2 + 6, 700, note, size=9)
        column(sh, 900, 700, "C3", rng)                                       # a second one in that bay
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    floor = res["floors"]["FLOOR_2"]
    assert floor["count"] + sum(open_kinds(res).values()) >= 7
    # what note 3 says is not known here: it may put the column on another floor, so the one it stands at is asked
    assert floor["by_mark"]["C2"] == (1 if "NOTE" in note else 2) and ("noted_elsewhere" in open_kinds(res)) == ("NOTE" in note)


@pytest.mark.parametrize("closed", [True, False])
def test_a_column_alone_in_the_one_other_bay_is_named_apart_and_never_lost(closed, tmp_path):
    """nothing tells that bay from the open corner of a plan that a lot line closes: the column is named with its place, and the floor is at least"""
    rng = random.Random(4)

    def draw(sh):
        four(rng, speckled=False)(sh)
        column(sh, 700, 700, "C2", rng)
        sh.lane_short = 0.0 if closed else 40.0
    floor = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])["floors"]["FLOOR_2"]
    if not closed:                                                     # the beams between them part no bay from the other
        assert floor["count"] == 5
        return
    assert floor["count"] == 4 and not CM.CERT.floor_exact(floor)
    assert [(n["mark"], n["kind"]) for n in floor["named"] if n["open"]] == [("C2", "apart")]


def test_plain_outlines_and_unknown_marks_are_named(tmp_path):
    rng = random.Random(5)

    def draw(sh):
        four(rng, speckled=False)(sh)
        column(sh, 300, 700, None, rng)
        column(sh, 500, 700, "C9", rng)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    assert res["floors"]["FLOOR_2"]["count"] == 4
    # this set draws its columns as plain outlines: one more of a scheduled size with no mark may be a column
    assert open_kinds(res) == {"mark_not_in_schedule": 1, "plain_outline": 1}
    assert any("1 plain outline of a column's size, 12x24 in" in r.reason for r in takeoff(res).refused)
    assert "at least" in takeoff(res).totals[0].missing


def test_a_schedule_in_two_bands_on_one_sheet_is_read_whole(tmp_path):
    rng = random.Random(6)

    def second_band(s):
        for i in range(4):
            x = 150 + 62 * i + 31
            s.text(x, 486, f"C{5 + i}")
            for f in range(4):
                s.text(x, 500 + 58 * (3 - f) + 23, "12X24", size=8)
        for i in range(5):
            s.line((150 + 62 * i, 474), (150 + 62 * i, 732), width=0.4)
        for k in range(5):
            s.line((40, 500 + 58 * k), (398, 500 + 58 * k), width=0.4)
        for f, name in enumerate(G.FLOORS):
            s.text(95, 500 + 58 * (3 - f) + 29, name, size=8)

    def draw(sh):
        for i in range(8):
            column(sh, 300 + 110 * i, 850, f"C{i + 1}", rng)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], extra_schedule=second_band)
    assert res["schedule"]["marks"] == [f"C{i}" for i in range(1, 9)]
    assert res["floors"]["FLOOR_2"]["by_mark"] == {f"C{i}": 1 for i in range(1, 9)}


def test_with_no_scale_a_bare_number_confirms_nothing(tmp_path):
    rng = random.Random(7)

    def draw(sh):
        for i, m in enumerate(M):
            column(sh, 300 + 200 * i, 300, m[1:], rng, speckled=True)
        for i in range(3):
            sh.rect(300 + 90 * i, 700, 318 + 90 * i, 718)
            sh.text(309 + 90 * i, 709, str(i + 1))
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], scale=False)
    floor = res["floors"]["FLOOR_2"]
    assert floor["count"] == 0
    assert (open_kinds(res)["no_scale"], open_kinds(res)["plain_marked"]) == (4, 3)
    assert all("scale could not be read" in n["why"] for n in floor["named"] if n["kind"] == "no_scale")


def test_a_cell_that_repeats_the_one_above_reads_its_size(tmp_path):
    rng = random.Random(8)
    top_only = {m: {3: (12, 24)} for m in M}

    def ditto(s):
        for i, word in enumerate(("DO", "DITTO", '"', "DO")):
            for f in (0, 1, 2):
                s.text(150 + 62 * i + 31, 130 + 58 * (3 - f) + 29, word, size=8)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", four(rng))], cells=top_only, extra_schedule=ditto)
    assert res["schedule"]["cells"] == {m: {f"FLOOR_{n}": ("rect", 12.0, 24.0) for n in (1, 2, 3, 4)} for m in M}
    assert res["floors"]["FLOOR_2"]["by_size"] == {"12X24": 4}


@pytest.mark.parametrize("word", ["SAME", "CONT.", "DO"])
def test_a_cell_in_words_that_are_not_read_is_asked(tmp_path, word):
    rng = random.Random(9)
    bottom_only = {m: {0: (12, 24)} for m in M}

    def words(s):
        for i in range(4):
            for f in (1, 2, 3):
                s.text(150 + 62 * i + 31, 130 + 58 * (3 - f) + 29, word, size=8)
    res = build(tmp_path, [("S-102", "3RD FLOOR FRAMING PLAN", four(rng))], cells=bottom_only, extra_schedule=words)
    assert {(g["mark"], g["level"]) for g in res["schedule"]["gaps"]} == {(m, f"FLOOR_{n}") for m in M for n in (2, 3, 4)}
    assert res["floors"]["FLOOR_3"]["by_size"] == {CM.SIZE_OPEN: 4}


@pytest.mark.parametrize("black", [True, False])
def test_a_solid_column_under_a_dashed_outline_of_its_size_counts(tmp_path, black):
    rng = random.Random(10)

    def draw(sh):
        for i, m in enumerate(M):
            r = column(sh, 300 + 200 * i, 600, m, rng, fill=(0, 0, 0) if black else None, speckled=not black)
            sh.rect(*r, dashes="[3 2] 0")
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    assert res["floors"]["FLOOR_2"]["by_mark"] == {m: 1 for m in M}


def test_a_column_drawn_solid_where_the_schedule_has_ended_it_is_a_named_disagreement(tmp_path):
    rng = random.Random(11)
    cells = dict(ALL, C3={0: (12, 24)}, C4={0: (12, 24)})
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", four(rng))], cells=cells)
    assert res["floors"]["FLOOR_2"]["by_mark"] == {"C1": 1, "C2": 1}
    assert open_kinds(res) == {"ends_here": 2}


@pytest.mark.parametrize("seed", range(40))
def test_every_planted_thing_is_counted_or_named(tmp_path, seed):
    """Random sheets of columns, solid and plain, with and without marks, unknown marks, broken ones and notes beside them:
    at every place something was drawn, the ledger has an entry that is counted, named, or set aside with its reason."""
    rng = random.Random(seed)
    spots = list(SPOTS)
    rng.shuffle(spots)
    planted = []                                                    # (x, y, what)
    scale = rng.random() < 0.8
    bare = rng.random() < 0.3

    def draw(sh):
        for _ in range(rng.randint(4, 12)):
            x, y = spots.pop()
            what = rng.choice(["column", "column", "unmarked", "unknown", "dashed", "note", "wrong_size", "mark_only"])
            mark = rng.choice(M)
            shown = mark[1:] if bare else mark
            fill = rng.choice([None, None, (0, 0, 0), (0.6, 0.6, 0.6)])
            speck = rng.random() < 0.5
            if what == "column":
                column(sh, x, y, shown, rng, fill=fill, speckled=speck)
            elif what == "unmarked":
                column(sh, x, y, None, rng, fill=fill, speckled=speck)
            elif what == "unknown":
                column(sh, x, y, "9" if bare else "C9", rng, fill=fill, speckled=speck)
            elif what == "dashed":
                r = G.outline(sh, x, y, (12, 24), False)
                sh.rect(*r, dashes="[3 2] 0")
                sh.text(x, y, shown)
            elif what == "note":
                column(sh, x, y, shown, rng, speckled=speck)
                sh.text(x + 40, y, "4 #5T AT TOP")
            elif what == "wrong_size":
                column(sh, x, y, shown, rng, fill=fill, speckled=speck, size=(18, 30))
            else:
                sh.text(x, y, shown)
            planted.append((x, y, what))

    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], scale=scale)
    floor = res["floors"]["FLOOR_2"]
    counted = [c["at"] for c in floor["columns"]]
    named = [n["at"] for n in floor["named"] if n["at"]]
    (plan,) = res["sheets"].values()
    ledger = plan["ledger"]
    assert all(e["state"] in ("counted", "named", "set_aside") and (e["state"] == "counted" or e["why"]) for e in ledger)
    near = lambda pts, x, y: any(math.hypot(p[0] - x, p[1] - y) <= 45 for p in pts)          # noqa: E731
    for x, y, what in planted:
        assert near([e["at"] for e in ledger], x, y), (what, x, y)
        # a column of any kind is in the count or has its name; the only silent ends are a lone number in a run of text
        # and a column drawn broken with no schedule mark
        if what in ("column", "note", "unmarked", "unknown", "wrong_size"):
            assert near(counted, x, y) or near(named, x, y), (what, x, y, scale, bare,
                                                               [e for e in ledger if near([e["at"]], x, y)])
        # with no scale there is no size to hold a column to
        assert not (what in ("unmarked", "unknown", "dashed", "mark_only") and near(counted, x, y)), (what, x, y)
    for x, y in counted:
        assert any(math.hypot(x - a, y - b) <= 45 and w in ("column", "note", "wrong_size")
                   for a, b, w in planted)
    assert floor["count"] == len(counted)


# ══ a schedule printed on a plan sheet, stray size callouts, sizes no schedule gives, turned sheets ══

class Moved:
    """A sheet drawn on at an offset, so that a schedule can stand anywhere."""
    def __init__(self, sh, dx, dy):
        self.sh, self.dx, self.dy = sh, dx, dy

    def text(self, x, y, s, **kw):
        self.sh.text(x + self.dx, y + self.dy, s, **kw)

    def line(self, a, b, **kw):
        self.sh.line((a[0] + self.dx, a[1] + self.dy), (b[0] + self.dx, b[1] + self.dy), **kw)


def mixed_sheet(tmp_path, seed, **force):
    """One plan sheet that also carries the schedule. Returns (read, truth): truth is [(kind, (x, y))]."""
    rng = random.Random(seed)
    rotation = force.get("rotation", rng.choice([0, 90, 270]))
    dx, dy = rng.randint(0, 6) * 80, rng.randint(0, 4) * 20
    doc = fitz.open()
    sh = G.Sheet(doc, rotation, False)
    G.draw_schedule(Moved(sh, dx, dy), M, ALL, (True, False), random.Random(0))
    spots = [(170 + 110 * i + rng.randint(-8, 8), 640 + 100 * j) for j in range(4) for i in range(9)]
    rng.shuffle(spots)
    truth = []
    good = M + [rng.choice(M) for _ in range(force.get("more", rng.randint(2, 8)))]
    for m in good:
        x, y = spots.pop()
        column(sh, x, y, m, rng, speckled=True)
        truth.append(("column", (x, y)))
    for _ in range(force.get("odd", rng.randint(0, 3))):
        x, y = spots.pop()
        size = rng.choice([(12, 36), (8, 24), (8, 8), (30, 30)])
        fill = (0.2, 0.2, 0.2) if rng.random() < 0.4 else None
        column(sh, x, y, None, rng, fill=fill, speckled=fill is None, size=size)
        truth.append(("odd", (x, y)))
    # marked columns drawn as columns, of a size the schedule does not give them: there, size in question
    for _ in range(force.get("wrong", rng.randint(0, 3))):
        x, y = spots.pop()
        # filled where the others are speckled: another kind of column (above, below, to stay), so it is named and not added
        fill = (0.2, 0.2, 0.2) if rng.random() < force.get("filled", 0.3) else None
        column(sh, x, y, rng.choice(M), rng, fill=fill, speckled=fill is None, size=rng.choice([(12, 30), (14, 28), (18, 36)]))
        truth.append(("wrong" if fill is None else "other_fill", (x, y)))
    # plain outlines, not filled and not speckled, of a size no schedule row gives and with no mark
    for _ in range(force.get("plain", rng.randint(0, 2))):
        x, y = spots.pop()
        column(sh, x, y, None, rng, size=rng.choice([(12, 36), (8, 24), (16, 16)]))
        truth.append(("plain", (x, y)))
    # without a scale: a tag in a small plain box, and a marked column drawn in another proportion than scheduled
    scale = force.get("scale", rng.random() < 0.6)
    if not scale:
        for _ in range(force.get("keynotes", rng.randint(0, 3))):
            x, y = spots.pop()
            sh.rect(x - 9, y - 6, x + 9, y + 6)
            sh.text(x, y, rng.choice(M), size=7)
            truth.append(("keynote", (x, y)))
        for _ in range(force.get("misshapen", rng.randint(0, 1))):
            x, y = spots.pop()
            column(sh, x, y, rng.choice(M), rng, speckled=True, size=(12, 12))
            truth.append(("misshapen", (x, y)))
    for _ in range(force.get("unmarked", rng.randint(0, 2))):
        x, y = spots.pop()
        column(sh, x, y, None, rng, speckled=True)
        truth.append(("unmarked", (x, y)))
    # a column drawn inside the schedule's own table
    if force.get("in_table", rng.random() < 0.3):
        x, y = dx + 150 - 30, dy + 130 + 58 * 4 - 8
        sh.line((x - 3, y), (x - 3, y), width=0.1)
        column(sh, x, y, None, rng, speckled=True)
        truth.append(("in_table", (x, y)))
    # the size printed again beside a column, low on the sheet and under the table's width
    for _ in range(force.get("callouts", rng.randint(1, 5))):
        x = dx + 150 + 62 * rng.randint(0, 3) + rng.randint(5, 55)
        sh.text(x, rng.choice([590, 690, 990]), "12X24", size=8)
    sh.slab()
    if scale:
        sh.text(700, 1040, SCALE, size=10)
    path = str(tmp_path / f"mixed{seed}.pdf")
    doc.save(path)
    pages = [{"page_id": "s", "page_number": 1, "sheet_number": "S-101", "sheet_title": "1ST FLOOR FRAMING PLAN",
              "discipline": "S"}]
    return CM.read_set(pages, lambda p: open_page(path, p["page_number"])), truth


def near(at, p, tol=6.0):
    return at is not None and math.dist(at, p) <= tol


def check_nothing_vanishes(res, truth):
    floor = res["floors"]["FLOOR_1"]
    plan = next(iter(res["sheets"].values()))
    ledger, scaled = plan["ledger"], plan["ppi"] is not None
    got = takeoff(res)
    said = [r.reason for r in got.refused]
    # with a scale a marked column of the wrong size is a column all the same
    marked = ("column", "wrong") if scaled else ("column",)
    n_cols = sum(k in marked for k, _ in truth)
    for kind, p in truth:
        entries = [e for e in ledger if e["what"] == "outline" and near(e["at"], p)]
        assert entries, (kind, p, "has no ledger entry")
        counted = [c for c in floor["columns"] if near(c["at"], p)]
        named = [n for n in floor["named"] if n["open"] and near(n["at"], p)]
        if kind == "wrong" and scaled:
            assert len(counted) == 1 and counted[0]["size"] is None, (kind, p, counted, entries)
        elif kind == "column":
            assert bool(counted) != bool(named), (kind, p, counted, named, entries)
        elif kind == "wrong":
            assert counted or named, (kind, p, entries)        # no scale: the size cannot be seen, the floor is not verified
        elif kind == "plain":
            assert not counted and any("plain outline" in r or "for two reasons each" in r for r in said), (kind, p, entries, said)
        else:
            assert named and not counted, (kind, p, entries)
    assert floor["count"] <= n_cols + (0 if scaled else sum(k == "wrong" for k, _ in truth))
    # shown is what is drawn, or the total is not verified and a line says why
    if floor["count"] < n_cols or any(k not in marked + ("plain",) for k, _ in truth) or not scaled:
        assert not whole(got, "1st floor") and all("at least" in t.missing for t in got.totals), [t.missing for t in got.totals]
        assert said
    else:
        assert whole(got, "1st floor"), said
        assert sum(t.qty for t in sizes(got)) == n_cols == got.totals[-1].qty, [(t.item, t.qty) for t in got.totals]     # the number is what is drawn
    if scaled and any(k == "wrong" for k, _ in truth):
        assert any("with a size to settle" in r for r in said)
        assert all("not in this figure" in x.note for x in got.lines if "size to settle" not in x.item and x.item != T.ALL_COLUMNS)
    if not scaled and floor["count"]:
        assert any("no scale on this sheet, sizes not checked" in r for r in said)
    # what was left out is said to the person, not only kept in the ledger
    left = floor.get("left_out") or []
    assert not left or any(f"{sum(g['n'] for g in left)} other outline" in r and all(g["size"] in r and g["why"] in r for g in left) for r in said)


@pytest.mark.parametrize("seed", range(60))
def test_every_outline_is_counted_named_or_excluded_where_the_person_sees_it(tmp_path, seed):
    check_nothing_vanishes(*mixed_sheet(tmp_path, seed))


def test_a_size_callout_under_the_table_does_not_stretch_it(tmp_path):
    res, truth = mixed_sheet(tmp_path, 3, rotation=0, odd=0, unmarked=0, in_table=False, callouts=5, more=4, plain=0, scale=True, wrong=0)
    assert res["floors"]["FLOOR_1"]["count"] == 8
    assert not [n for n in res["floors"]["FLOOR_1"]["named"] if n["open"]]
    (total,) = sizes(takeoff(res))
    assert total.qty == 8.0 and whole(takeoff(res), "1st floor")
    assert "2nd floor (no plan of it was counted)" in total.missing, "the schedule has columns on floors no plan was counted for"


def test_a_column_of_no_scheduled_size_is_named_with_its_size(tmp_path):
    rng = random.Random(7)

    def draw(sh):
        four(rng)(sh)
        column(sh, 300, 700, None, rng, speckled=True, size=(12, 36))
        column(sh, 600, 700, None, rng, fill=(0.2, 0.2, 0.2), size=(8, 24))
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    got = takeoff(res)
    assert [t.qty for t in got.totals] == [4.0, 4.0] and "2nd floor" in got.totals[0].missing
    said = " ".join(r.reason for r in got.refused)
    assert "12x36 in, not in the schedule" in said and "8x24 in, not in the schedule" in said


def test_without_a_scale_a_tag_in_a_box_is_asked_and_the_count_is_never_verified(tmp_path):
    rng = random.Random(11)

    def draw(sh):
        four(rng)(sh)
        for i, m in enumerate(M[:3]):
            sh.rect(300 + 90 * i, 700, 318 + 90 * i, 712)
            sh.text(309 + 90 * i, 706, m, size=7)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], scale=False)
    got = takeoff(res)
    assert res["floors"]["FLOOR_2"]["count"] == 4
    assert all(t.missing for t in got.totals)
    assert all("no scale on this sheet, sizes not checked" in x.note for x in got.lines)


def test_without_a_scale_outlines_of_two_shapes_for_one_mark_are_asked(tmp_path):
    rng = random.Random(12)

    def draw(sh):
        four(rng)(sh)
        column(sh, 300, 700, "C1", rng, speckled=True, size=(12, 14))
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)], scale=False)
    assert res["floors"]["FLOOR_2"]["by_mark"] == {m: 1 for m in M[1:]}
    assert open_kinds(res)["no_scale"] == 2


@pytest.mark.parametrize("title", ["COLUMN LAYOUT", ""])
def test_a_sheet_that_holds_columns_under_no_usable_title_is_named(tmp_path, title):
    rng = random.Random(13)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", four(rng)), ("S-103", title, four(rng))])
    got = takeoff(res)
    assert any("Sheet S-103" in r.reason and "holds columns but its floor isn't clear" in r.reason for r in got.refused)
    assert all("S-103" in t.missing for t in got.totals)


@pytest.mark.parametrize("seed", range(12))
def test_a_marked_column_of_the_wrong_size_is_in_the_number_and_in_no_size(tmp_path, seed):
    res, truth = mixed_sheet(tmp_path, seed, scale=True, wrong=1 + seed % 3, odd=0, unmarked=0, plain=0, in_table=False, filled=0)
    floor = res["floors"]["FLOOR_1"]
    assert floor["count"] == len(truth)
    got = takeoff(res)
    assert sum(t.qty for t in sizes(got)) == len(truth) and whole(got, "1st floor")
    assert sum(t.qty for t in got.totals if "size to settle" in t.item) == 1 + seed % 3
    assert sum("which size is right?" in r.reason for r in got.refused) == 1 + seed % 3


def test_a_small_dot_is_a_bar_mark_only_with_its_bar_and_without_one_it_is_named(tmp_path):
    rng = random.Random(14)

    def draw(sh):
        four(rng)(sh)
        for x, arrows, r in ((300, True, 4.5), (450, False, 4.5), (600, True, 4.5), (1000, True, 4.5), (800, True, 9 * G.PPI)):
            sh.sh = sh.page.new_shape()
            sh.sh.draw_circle(sh._p(x, 700), r)
            sh.sh.finish(color=(0.6, 0.6, 0.6), fill=(0.6, 0.6, 0.6), width=0.3)
            sh.sh.commit()
            sh.line((x, 650), (x, 750), width=0.3, colour=(0.6, 0.6, 0.6))
            for tip, base in ((640, 650), (760, 750)) if arrows else ():
                head = sh.page.new_shape()
                head.draw_polyline([sh._p(x, tip), sh._p(x - 2, base), sh._p(x + 2, base), sh._p(x, tip)])
                head.finish(color=None, fill=(0.6, 0.6, 0.6))
                head.commit()
            if arrows and r < 5:
                sh.text(x + 13, 690, "#5@12", size=7)
    res = build(tmp_path, [("S-102", "2ND FLOOR FRAMING PLAN", draw)])
    floor = res["floors"]["FLOOR_2"]
    assert open_kinds(res) == {"outline_other_size": 2}, floor["named"]      # the big one, and the small one no arrow ends
    assert "18 in round" in str(floor["named"])
    assert [(g["n"], g["size"]) for g in floor["left_out"]] == [(3, "8 in round")], floor["left_out"]
