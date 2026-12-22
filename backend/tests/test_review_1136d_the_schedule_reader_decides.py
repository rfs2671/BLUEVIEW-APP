"""FOURTH independent review of #1136: a place is a schedule row only when the SCHEDULE READER's own reading of a column
says so, and the census guard is exact either way.

  A  proven_schedule_regions: geometry (a head over rules / under a title) only STARTS a proof; the column must then read
     as a schedule's mark column (distinct short labels for an unruled list, a label with another word beside it on every
     ruled row) and the region ENDS at its last such row - it never runs on into the plan around it
  B  the census guard is two-sided: a symbol counted for a mark must stand on a place the census holds
  D/E a different-shape credit needs a CLEAN outline (a box or a broken outline pays for nothing)
  F  a tag split in runs at any point is one printed place
  G  a "no" is re-decided only inside a dispute; "not sure" on a dispute settles nothing; a dispute is answerable
Synthetic drawings only (the repo is public). Written to FAIL on 56baa741."""
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
from test_review_1136c_schedule_regions import (FAMS, hexagon, line, mkpage, run, schedule, tag, word)  # noqa: E402

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def _plan(n=2, around=True):
    words, draws = [], []
    for cx, cy in [(300, 100), (600, 300), (200, 650), (900, 200)][:n]:
        w_, d_ = tag(cx, cy, around=around)
        words += w_
        draws += d_
    return words, draws


# ── r1: any head that starts a real schedule ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("head", ["DOOR", "WINDOW", "SYM.", "KEY", "OPENING", "TAG", "MARK", "NO."])
@pytest.mark.parametrize("ruled", [True, False])
def test_r1_the_rows_of_a_schedule_under_any_common_head_are_never_counted_as_tags(head, ruled):
    words, draws = _plan(2)
    ws, dr, ys = schedule(head=head, rows=3, pitch=24, title="DOOR SCHEDULE", ruled=ruled, x=900, y=500)
    for ry in ys:
        dr.append(hexagon(900 + 8, ry + 3, 20, 14))
    counted, refused = run(mkpage(words + ws, draws + dr))
    assert (counted == 2 and not refused) or "D3" in refused, (head, ruled, counted, refused)
    assert counted == 2 or counted == 0


# ── r2: a column of identical tags is a plan's, whatever words stand near it ───────────────────────────────────

def test_r2_a_note_naming_a_schedule_does_not_turn_four_stacked_tags_into_a_table():
    words, draws = [], []
    for i in range(4):
        w_, d_ = tag(600, 300 + 30 * i, "D3", w=20, h=12)
        words += w_
        draws += d_
    words += [word("UNIT", 560, 272, 588, 278), word("TYPE", 592, 272, 608, 278), word("B", 610, 272, 614, 278)]
    words += [word(t, 400 + 50 * k, 160, 440 + 50 * k, 166) for k, t in enumerate(["REFER", "TO", "DOOR", "SCHEDULE", "ON", "A-601"])]
    counted, refused = run(mkpage(words, draws))
    assert counted == 4 and not refused, (counted, refused)


# ── r6: a room name over wall and dimension lines is not a ruled grid ─────────────────────────────────────────

def test_r6_a_room_name_between_wall_and_dimension_lines_is_not_a_schedule():
    words, draws = [], []
    for cx, cy in [(300, 100), (600, 500), (882, 810)]:
        w_, d_ = tag(cx, cy, around=False)
        words += w_
        draws += d_
    words += [word("BIKE", 856, 702, 875, 712), word("ROOM", 878, 702, 906, 712), word("113", 857, 713, 873, 723),
              word("SQ.", 876, 713, 890, 723), word("FT.", 893, 713, 905, 723), word("14'-2\"", 877, 761, 903, 772)]
    for y, a, b in [(698, 851, 912), (736, 851, 912), (771.8, 759, 1023), (789.8, 763, 1018), (798.8, 763, 1018), (826.8, 759, 1128)]:
        draws.append(line(a, y, b, y))
    for x in (851, 912):
        draws.append(line(x, 690, x, 736))
    counted, refused = run(mkpage(words, draws))
    assert counted == 3 and not refused, (counted, refused)


# ── r7: the region ends at the schedule's last row ────────────────────────────────────────────────────────────

def test_r7_a_ruled_legend_does_not_run_on_into_the_plan_lines_below_it():
    words, draws = [], []
    for cx, cy in [(300, 100), (600, 600), (120, 470)]:
        w_, d_ = tag(cx, cy, around=False)
        words += w_
        draws += d_
    X, Y = 100, 330
    words += [word("TYPE", X + 5, Y + 4, X + 25, Y + 10), word("DESCRIPTION", X + 60, Y + 4, X + 120, Y + 10)]
    ys = [Y, Y + 14] + [Y + 14 + 16 * i for i in range(1, 4)]
    for i, t in enumerate(["P1", "P2", "P3"]):
        words += [word(t, X + 8, ys[i + 1] + 4, X + 18, ys[i + 1] + 10), word("5/8\" GWB EA. SIDE", X + 60, ys[i + 1] + 4, X + 140, ys[i + 1] + 10)]
    for y in ys:
        draws.append(line(X - 10, y, X + 200, y))
    for x in (X - 10, X + 50, X + 200):
        draws.append(line(x, Y, x, ys[-1]))
    for y in [ys[-1] + 40, ys[-1] + 80, ys[-1] + 120, ys[-1] + 160]:
        draws.append(line(40, y, 700, y))
    page = mkpage(words, draws)
    regs = pts.proven_schedule_regions(page)
    assert all(r["y1"] <= ys[-1] + 2 for r in regs), regs
    counted, refused = run(page)
    assert counted == 3 and not refused, (counted, refused)


# ── r11: a tag printed in two runs, at any point ──────────────────────────────────────────────────────────────

def test_r11_a_tag_printed_as_two_runs_is_one_printed_place_so_a_short_count_is_refused():
    F = {"DOOR SCHEDULE": {"tags": ["D3A"], "shapes": {"D3A": "hexagon"}, "form": "panels_text"}}
    words, draws = [], []
    w_, d_ = tag(300, 100, "D3A", around=False)
    words += w_
    draws += d_
    words += [word("D3", 592, 297, 602, 303), word("A", 603, 297, 607, 303)]       # its hexagon is not read
    counted, refused = run(mkpage(words, draws), "D3A", F)
    assert counted == 0 and "D3A" in refused, (counted, refused)


# ── r12: a box or a broken outline pays for no census word ────────────────────────────────────────────────────

def test_r12_a_window_tag_with_a_broken_outline_inside_a_box_is_not_credited_as_another_kind_of_symbol():
    F = {"WINDOW SCHEDULE": {"tags": ["W1"], "shapes": {"W1": "hexagon"}, "form": "panels_text"}}

    def box(x0, y0, x1, y1):
        p = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        return {"rect": (x0, y0, x1, y1), "items": [("l", p[i], p[i + 1]) for i in range(4)], "colour": (0, 0, 0), "width": 0.5}
    words, draws = [], []
    w_, d_ = tag(300, 100, "W1", around=False)
    words += w_
    draws += d_
    w_, d_ = tag(600, 300, "W1", around=False)
    words += w_
    draws += [dict(d_[0], items=d_[0]["items"][:4]), box(585, 291, 619, 311)]
    counted, refused = run(mkpage(words, draws), "W1", F)
    assert counted == 2 or "W1" in refused, (counted, refused)
    assert counted != 1 or "W1" in refused


# ── B: the guard is two-sided ─────────────────────────────────────────────────────────────────────────────────

def test_B_a_counted_symbol_that_stands_on_no_census_place_refuses_the_mark():
    words, draws = _plan(2)
    page = mkpage(words, draws)
    real = pts.printed_places(page, ["D3"])["D3"]
    with patch.object(pts, "printed_places", lambda pg, marks, **k: {"D3": real[:1]}):       # the census lost one place
        counted, refused = run(page)
    assert counted == 0 and "D3" in refused, (counted, refused)


# ── G: disputes ───────────────────────────────────────────────────────────────────────────────────────────────

def _group(**kw):
    g = {"_id": "g1", "status": psq.READY, "tag": "D3", "track": "filed", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN",
         "reader_version": psq.READER_VERSION, "read_symbols": [{"x": 100, "y": 100, "box": [90, 95, 110, 105], "shape": "hexagon"}],
         "spots": [{"id": "s1", "x": 300, "y": 300}, {"id": "s2", "x": 500, "y": 500}], "printed_n": 3}
    g.update(kw)
    return g


KW = dict(user_id="u1", name="Maria", role="project_manager", now=NOW)


def test_r8_an_ordinary_no_yes_no_edit_is_not_a_re_decision_so_a_later_read_is_a_dispute():
    g = psq.answer_spot(_group(), "s1", "no", **KW)
    g = psq.answer_spot(g, "s1", "yes", **KW)
    g = psq.answer_spot(g, "s1", "no", **KW)
    assert not g["spots"][0].get("redecided"), g["spots"][0]
    new = dict(_group(), spots=[{"id": "s2", "x": 500, "y": 500}],
               read_symbols=_group()["read_symbols"] + [{"x": 300, "y": 300, "box": [290, 295, 310, 305], "shape": "hexagon"}])
    r = psq.refresh_group(g, new)
    assert [s["id"] for s in psq.disputed_spots(r)] == ["s1"] and not psq.withdrawn_reads(r)
    assert psq.state(r) != "complete"


def test_r8_a_no_answered_again_inside_a_dispute_is_a_re_decision():
    g = _group(spots=[{"id": "s1", "x": 100, "y": 100}, {"id": "s2", "x": 500, "y": 500}])
    g = psq.answer_spot(g, "s1", "no", **KW)
    assert [s["id"] for s in psq.disputed_spots(g)] == ["s1"]
    g = psq.answer_spot(g, "s1", "no", **KW)
    assert g["spots"][0]["redecided"]["earlier_answer"] == "no" and not psq.disputed_spots(g)
    assert psq.withdrawn_reads(g)
    # a later ordinary edit clears it
    g2 = dict(g, read_symbols=[])
    g2 = psq.answer_spot(g2, "s1", "yes", **KW)
    assert not g2["spots"][0].get("redecided")


def test_r9_a_dispute_of_an_older_reader_group_can_be_answered_not_refused_forever():
    g = _group(reader_version=psq.READER_VERSION - 1, read_symbols=[],
               spots=[{"id": "s1", "x": 300, "y": 300, "answer": "no", "answered_by": "u1", "answered_by_name": "Maria",
                       "answered_at": NOW, "rev": 4}])
    rows = [{"label": "D3", "record_type": "glyph", "payload": {"symbol_bbox": [290, 295, 310, 305]},
             "symbol_bbox": [290, 295, 310, 305], "label_box": [290, 295, 310, 305]}]
    cl = psq.no_clashes(g, rows)
    q = psq.dispute_question(g, cl[0])
    assert q, "the dispute is listed"
    assert psq.write_conflict(g, "s1", q.get("seen")) == "that question is no longer open"      # an ordinary answer is not allowed
    assert psq.write_conflict(g, "s1", q.get("seen"), dispute=True) is None, "but a dispute is answerable"
    out = psq.answer_spot(g, "s1", "yes", dispute=True, **KW)
    assert out["spots"][0]["answer"] == "yes" and out["spots"][0]["redecided"]["earlier_answer"] == "no"


def test_r14_not_sure_on_a_dispute_keeps_the_no_and_the_dispute():
    g = _group(spots=[{"id": "s1", "x": 300, "y": 300, "answer": "no", "answered_by": "u1", "answered_by_name": "Maria",
                       "answered_at": NOW, "rev": 4}],
               read_symbols=[{"x": 300, "y": 300, "box": [290, 295, 310, 305]}])
    assert [s["id"] for s in psq.disputed_spots(g)] == ["s1"]
    g2 = psq.answer_spot(g, "s1", "not_sure", user_id="u2", name="Sam", role="superintendent", now=NOW)
    assert [s["id"] for s in psq.disputed_spots(g2)] == ["s1"], "the place is still in dispute"
    assert g2["spots"][0]["answer"] == "no" and g2["spots"][0]["answered_by_name"] == "Maria"
    assert psq.state(g2) == "open"


# ── the property: exact or refused, whatever is printed on the sheet ──────────────────────────────────────────────

HEADS = ["TAG", "MARK", "NO.", "DOOR NO.", "NUMBER", "TYPE", "ID", "SYMBOL", "DOOR", "WINDOW", "SYM.", "KEY", "OPENING", "ITEM"]


def _sheet(seed):
    rnd = random.Random(seed)
    words, draws = [], []
    real = rnd.randint(2, 4)
    spots = [(300, 100), (620, 260), (210, 640), (900, 180), (450, 480)]
    rnd.shuffle(spots)
    for cx, cy in spots[:real]:
        w_, d_ = tag(cx, cy, around=rnd.random() < 0.5)
        words += w_
        draws += d_
    kind = rnd.choice(["none", "ruled", "unruled", "titled-note", "untitled", "room", "stacked-note", "legend-adjoining"])
    if kind in ("ruled", "unruled", "untitled"):
        ws, dr, ys = schedule(head=rnd.choice(HEADS), rows=rnd.randint(3, 6), pitch=rnd.choice([14, 20, 30]),
                              title=None if kind != "unruled" else rnd.choice(["DOOR SCHEDULE", "WINDOW SCHEDULE", "OPENING SCHEDULE"]),
                              ruled=(kind == "ruled"), x=rnd.choice([850, 1000]), y=rnd.choice([420, 520]))
        if rnd.random() < 0.5:
            for ry in ys:
                dr.append(hexagon(1000 + 8, ry + 3, 20, 14) if False else hexagon(850 + 8, ry + 3, 20, 14))
        words += ws
        draws += dr
    elif kind == "titled-note":
        words += [word(t, 400 + 50 * k, 160, 440 + 50 * k, 166) for k, t in enumerate(["REFER", "TO", "DOOR", "SCHEDULE", "ON", "A-601"])]
    elif kind == "room":
        words += [word("BIKE", 856, 702, 875, 712), word("ROOM", 878, 702, 906, 712), word("113", 857, 713, 873, 723)]
        for y, a, b in [(698, 851, 912), (736, 851, 912), (771.8, 759, 1023), (789.8, 763, 1018), (826.8, 759, 1128)]:
            draws.append(line(a, y, b, y))
        for x in (851, 912):
            draws.append(line(x, 690, x, 736))
    elif kind == "stacked-note":
        words += [word("UNIT", 1100, 272, 1128, 278), word("TYPE", 1132, 272, 1148, 278)]
        for i in range(rnd.randint(3, 5)):
            w_, d_ = tag(1120, 300 + 30 * i, "D3", w=20, h=12)
            words += w_
            draws += d_
            real += 1
    elif kind == "legend-adjoining":
        X, Y = 60, 380
        words += [word("TYPE", X + 5, Y + 4, X + 25, Y + 10), word("DESCRIPTION", X + 60, Y + 4, X + 120, Y + 10)]
        ys = [Y, Y + 14] + [Y + 14 + 16 * i for i in range(1, 4)]
        for i, t in enumerate(["P1", "P2", "P3"]):
            words += [word(t, X + 8, ys[i + 1] + 4, X + 18, ys[i + 1] + 10), word("GWB", X + 60, ys[i + 1] + 4, X + 100, ys[i + 1] + 10)]
        for y in ys + [ys[-1] + 30, ys[-1] + 60, ys[-1] + 90]:
            draws.append(line(X - 10, y, X + 200, y))
        for x in (X - 10, X + 50, X + 200):
            draws.append(line(x, Y, x, ys[-1]))
        w_, d_ = tag(X + 12, ys[-1] + 45, "D3", around=False)         # a real tag in the legend's column, between plan lines
        words += w_
        draws += d_
        real += 1
    if rnd.random() < 0.3:                                              # one tag whose outline is not read: an unread place
        w_, d_ = tag(rnd.choice([700, 760]), 560, "D3", around=False)
        words += w_
        real += 1
    return mkpage(words, draws), real


@pytest.mark.parametrize("seed", range(120))
def test_any_sheet_is_counted_exactly_or_the_mark_is_refused(seed):
    page, real = _sheet(seed)
    counted, refused = run(page)
    assert counted == real or "D3" in refused, (seed, counted, real, refused)
    if "D3" in refused:
        assert counted == 0


def test_a_column_of_distinct_marks_with_no_title_and_no_grid_refuses_the_mark_it_holds():
    """a schedule printed plainly on the plan sheet (no title, no grid) whose rows draw the same tag shape: it cannot be
    proven a schedule, and its rows cannot be told from tags - the mark is refused, never counted with the rows in it"""
    words, draws = _plan(2)
    ws, dr, ys = schedule(head="TAG", rows=4, pitch=20, title=None, ruled=False, x=900, y=500)
    for ry in ys:
        dr.append(hexagon(900 + 8, ry + 3, 20, 14))
    counted, refused = run(mkpage(words + ws, draws + dr))
    assert counted == 0 and "D3" in refused, (counted, refused)
    # ... and the same column on a sheet where the plan repeats ONE mark (a plan's tags) is not touched
    words2, draws2 = [], []
    for i in range(4):
        w_, d_ = tag(600, 300 + 40 * i, "D3", w=20, h=12)
        words2 += w_
        draws2 += d_
    assert run(mkpage(words2, draws2)) == (4, set())
