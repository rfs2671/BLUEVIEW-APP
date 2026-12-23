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
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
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


def test_r8_an_ordinary_no_yes_no_edit_is_not_a_redecision_so_a_later_read_is_a_dispute():
    g = psq.answer_spot(_group(), "s1", "no", **KW)
    g = psq.answer_spot(g, "s1", "yes", **KW)
    g = psq.answer_spot(g, "s1", "no", **KW)
    assert not g["spots"][0].get("redecided"), g["spots"][0]
    new = dict(_group(), spots=[{"id": "s2", "x": 500, "y": 500}],
               read_symbols=_group()["read_symbols"] + [{"x": 300, "y": 300, "box": [290, 295, 310, 305], "shape": "hexagon"}])
    r = psq.refresh_group(g, new)
    assert [s["id"] for s in psq.disputed_spots(r)] == ["s1"] and not psq.withdrawn_reads(r)
    assert psq.state(r) != "complete"


def test_r8_a_no_answered_again_inside_a_dispute_is_a_redecision():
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


# ── F4 (fifth review): "not sure" on a re-decided no, through the route ──────────────────────────────────────────

def test_F4_not_sure_on_a_redecided_no_is_unsure_through_the_route_not_swallowed():
    import asyncio
    import test_review_1136c_rev_and_dispute as RD
    from lib import plan_spot_questions as Q
    import server
    db, d, first = RD._disputed_group()

    def post(ans):
        cur = RD._stored(db, d["_id"])
        with patch.object(server, "db", db), patch.object(server, "audit_log", RD._noaudit):
            return asyncio.run(server.answer_spot_question(RD.T.PID, d["_id"], first["id"],
                               spot_post.one(server, db, d["_id"], first["id"], ans, Q.answer_stamp(cur, first["id"])), current_user=RD.B))
    post("no")                                                   # shown both readings: no again (re-decided)
    g = RD._stored(db, d["_id"])
    for s_ in g["spots"]:
        if s_.get("answer") not in ("yes", "no"):
            g = Q.answer_spot(g, s_["id"], "yes", user_id="u", name="n", role="pm", now=RD.NOW)
    g = Q.answer_spot(g, Q.COMPLETE, "yes", user_id="u", name="n", role="pm", now=RD.NOW)
    stored = RD._stored(db, d["_id"])
    stored.update(spots=g["spots"], completeness=g["completeness"], rev=g["rev"])
    assert Q.confirmed_count(stored) is not None
    post("not_sure")
    after = RD._stored(db, d["_id"])
    s = next(x for x in after["spots"] if x["id"] == first["id"])
    assert s["answer"] == "not_sure", s["answer"]
    assert Q.confirmed_count(after) is None and Q.state(after) != "complete"


# ── FIFTH review (F1-F3): nothing on a plan sheet is excluded automatically; a table-like place is ASKED ───────────

F2 = {"DOOR SCHEDULE": {"tags": ["D3", "D4"], "shapes": {"D3": "hexagon", "D4": "hexagon"}, "form": "panels_text"},
      "WINDOW SCHEDULE": {"tags": ["W2"], "shapes": {"W2": "hexagon"}, "form": "panels_text"}}


def _runall(page, fams):
    with patch.object(op, "ocr_symbols_of", lambda p_, f_: {"symbols": [], "unread": [], "other": []}):
        res = op._stated(op.layerless_records(page, fams, {t: n for n, f in fams.items() for t in f["tags"]}, None, None))
    counted = {}
    for rs in res["records"].values():
        for r in rs:
            counted[r["tag"]] = counted.get(r["tag"], 0) + 1
    return counted, {x["tag"] for x in res.get("count_refused") or []}


def _toilet(planks, read_symbol=True):
    words, draws = [], []
    for cx, cy in [(300, 100), (600, 250)]:
        w_, d_ = tag(cx, cy, w=18, h=14)
        words += w_
        draws += d_
    x1 = 760 if planks else 660
    for k in range(6):
        draws.append(line(480, 390 + 36 * k, x1, 390 + 36 * k))
        if not planks:
            draws.append(line(480 + 36 * k, 390, 480 + 36 * k, 570))
    if planks:
        draws += [line(480, 380, 480, 580), line(760, 380, 760, 580)]
    words += [word("TOILET", 510, 400, 546, 406), word("ROOM", 556, 400, 582, 406), word("105", 561, 440, 576, 446),
              word("CORRIDOR", 800 if planks else 700, 440, 840 if planks else 740, 446)]
    w_, d_ = tag(570, 480, w=18, h=14)
    words += w_
    if read_symbol:
        draws += d_
    return mkpage(words, draws)


@pytest.mark.parametrize("planks", [False, True])
@pytest.mark.parametrize("read_symbol", [True, False])
def test_F1_a_door_tag_in_a_tiled_or_planked_room_is_counted_or_asked_never_dropped(planks, read_symbol):
    counted, refused = run(_toilet(planks, read_symbol))
    assert counted == 3 or "D3" in refused, (planks, read_symbol, counted, refused)
    assert not (counted and counted != 3)


def _unit_note(note):
    words, draws = [], []
    for (cx, cy, m) in [(300, 100, "D3"), (900, 150, "D4"), (1000, 600, "W2")]:
        w_, d_ = tag(cx, cy, m, w=18, h=14)
        words += w_
        draws += d_
    if note:
        words += [word("DOOR", 520, 300, 544, 306), word("SCHEDULE:", 548, 300, 596, 306), word("SEE", 600, 300, 616, 306),
                  word("A-601", 620, 300, 646, 306)]
    words += [word("UNIT", 556, 390, 580, 397), word("2A", 584, 390, 596, 397)]
    for i, m in enumerate(["D3", "W2", "D4"]):
        w_, d_ = tag(568, 425 + 30 * i, m, w=18, h=14)
        words += w_
        draws += d_
    return mkpage(words, draws)


@pytest.mark.parametrize("note", [False, True])
def test_F2_three_distinct_tags_under_a_unit_label_are_counted_exactly_or_asked(note):
    counted, refused = _runall(_unit_note(note), F2)
    real = {"D3": 2, "D4": 2, "W2": 2}
    for m, n in real.items():
        assert counted.get(m, 0) == n or m in refused, (note, m, counted, refused)
        assert counted.get(m, 0) in (0, n)


def _hex_schedule(centred, ruled, heading, title=True, rows=("D3", "D10", "D11")):
    words, draws = [], []
    for cx, cy, m in [(300, 100, "D3"), (600, 300, "D10"), (400, 700, "D11")]:
        ww = 4.5 * len(m)
        words += [word(m, cx - ww / 2, cy - 3, cx + ww / 2, cy + 3), word("BEDROOM", cx + 40, cy - 3, cx + 70, cy + 3)]
        draws.append(hexagon(cx, cy, 18, 14))
    X, Y = 900, 500
    if title:
        words += [word("DOOR", X, Y - 40, X + 24, Y - 30), word("SCHEDULE", X + 28, Y - 40, X + 80, Y - 30)]
    words += [word("MARK", X + 8, Y, X + 36, Y + 6), word("SIZE", X + 80, Y, X + 100, Y + 6), word("TYPE", X + 160, Y, X + 180, Y + 6)]
    cx, pitch = X + 22, 24
    marks = (["EXTERIOR"] if heading else []) + list(rows)
    for i, m in enumerate(marks):
        ry = Y + pitch * (i + 1)
        if m == "EXTERIOR":
            words.append(word("EXTERIOR", X + 2, ry, X + 42, ry + 6))
            continue
        ww = 4.5 * len(m)
        x0 = cx - ww / 2 if centred else X + 12
        words += [word(m, x0, ry, x0 + ww, ry + 6), word("3'-0\"X7'-0\"", X + 80, ry, X + 120, ry + 6), word("A", X + 160, ry, X + 166, ry + 6)]
        draws.append(hexagon(x0 + ww / 2, ry + 3, 18, 14))
    if ruled:
        top = Y - 6
        ys = [top] + [Y + pitch * (i + 1) - 9 for i in range(len(marks) + 1)]
        for by in ys:
            draws.append(line(X - 10, by, X + 300, by))
        for vx in (X - 10, X + 60, X + 140, X + 300):
            draws.append(line(vx, top, vx, ys[-1]))
    return mkpage(words, draws)


@pytest.mark.parametrize("centred", [False, True])
@pytest.mark.parametrize("ruled", [False, True])
@pytest.mark.parametrize("heading", [False, True])
@pytest.mark.parametrize("title", [False, True])
def test_F3_a_door_schedule_whose_marks_are_drawn_in_the_tag_hexagon_is_never_counted_as_tags(centred, ruled, heading, title):
    fams = {"DOOR SCHEDULE": {"tags": ["D3", "D10", "D11"], "shapes": {m: "hexagon" for m in ("D3", "D10", "D11")}, "form": "panels_text"}}
    counted, refused = _runall(_hex_schedule(centred, ruled, heading, title), fams)
    for m in ("D3", "D10", "D11"):
        assert counted.get(m, 0) == 1 or m in refused, (m, counted, refused)
        assert counted.get(m, 0) in (0, 1), "a schedule row was counted as a door"


# ── the property: tables of EVERY kind on a plan sheet, exact or asked ──────────────────────────────────────────────

def _table_sheet(seed):
    rnd = random.Random(seed)
    words, draws = [], []
    real = 0
    spots = [(300, 100), (620, 260), (210, 640), (900, 180)]
    rnd.shuffle(spots)
    for cx, cy in spots[:rnd.randint(2, 4)]:
        w_, d_ = tag(cx, cy, around=rnd.random() < 0.5)
        words += w_
        draws += d_
        real += 1
    kind = rnd.choice(["none", "ruled", "unruled", "untitled", "centred", "heading", "tiny", "tile", "planks", "note-list", "keynotes"])
    X, Y = rnd.choice([850, 1000]), rnd.choice([420, 520])
    if kind in ("ruled", "unruled", "untitled", "centred", "heading", "tiny"):
        rows = 1 if kind == "tiny" and rnd.random() < 0.5 else 2 if kind == "tiny" else rnd.randint(3, 6)
        ws, dr, ys = schedule(head=rnd.choice(HEADS), rows=rows, pitch=rnd.choice([14, 20, 30]),
                              title=None if kind in ("untitled", "ruled") else "DOOR SCHEDULE", ruled=(kind == "ruled"), x=X, y=Y)
        if kind == "centred":
            ws = [(t, x0 + 6, y0, x1 + 6, y1, d) if t not in ("SIZE", "TYPE", "FINISH", "DOOR", "SCHEDULE") and x0 < X + 20 else (t, x0, y0, x1, y1, d)
                  for t, x0, y0, x1, y1, d in ws]
        if rnd.random() < 0.6:
            for ry in ys:
                dr.append(hexagon(X + 8, ry + 3, 20, 14))
        if kind == "heading":
            ws.append(word("EXTERIOR", X + 2, Y + 10, X + 42, Y + 16))
        words += ws
        draws += dr
    elif kind in ("tile", "planks"):
        for k in range(6):
            draws.append(line(480, 390 + 36 * k, 760, 390 + 36 * k))
            if kind == "tile":
                draws.append(line(480 + 36 * k, 390, 480 + 36 * k, 570))
        words += [word("TOILET", 510, 400, 546, 406), word("105", 561, 440, 576, 446)]
        w_, d_ = tag(570, 480, around=False)
        words += w_
        if rnd.random() < 0.7:
            draws += d_
        real += 1
    elif kind == "note-list":
        words += [word(t, 400 + 50 * k, 160, 440 + 50 * k, 166) for k, t in enumerate(["DOOR", "SCHEDULE:", "SEE", "A-601"])]
        words += [word("UNIT", 556, 390, 580, 397), word("2A", 584, 390, 596, 397)]
        for i in range(3):
            w_, d_ = tag(568, 425 + 30 * i, "D3", w=18, h=14)
            words += w_
            draws += d_
            real += 1
    elif kind == "keynotes":
        for i in range(4):
            words += [word("NO." if i == 0 else str(i), 40, 700 + 14 * i, 56, 706 + 14 * i), word("PROVIDE", 70, 700 + 14 * i, 110, 706 + 14 * i)]
    return mkpage(words, draws), real, kind


@pytest.mark.parametrize("seed", range(160))
def test_any_table_on_a_plan_sheet_gives_an_exact_count_or_a_question_never_a_wrong_confirmed_count(seed):
    page, real, kind = _table_sheet(seed)
    counted, refused = run(page)
    assert counted == real or "D3" in refused, (seed, kind, counted, real, refused)
    assert counted in (0, real), (seed, kind, counted, real)


# ── a table-like place is ASKED as "a tag on the plan, or a row in a table?" ───────────────────────────────────────

def test_a_table_like_place_is_asked_as_a_tag_or_a_table_row():
    import test_a_person_confirms_what_the_drawing_read_cannot_settle as T
    from lib import plan_spot_questions as Q
    lv, tag, read, printed = T.REFUSED[0]
    live = T._live(lv, tag, read, printed)
    live["tables"] = [live["unseated"][0]]
    item = T._health(lv, tag, read, printed)
    g = Q.build_group(T.PID, item, T._page(lv), T.FAMILY, live, now=T.NOW, company_id=T.CID)
    flagged = [s for s in g["spots"] if s.get("table_like")]
    assert len(flagged) == 1 and flagged[0]["x"] == live["unseated"][0][0]
    text = Q.question_text(g, flagged[0])
    assert "or a row in a table" in text["question"] and "row in a table" in text["no"]
    plain = [s for s in g["spots"] if not s.get("table_like")]
    assert all("table" not in Q.question_text(g, s)["question"] for s in plain)


def test_a_one_row_schedule_with_a_head_reads_table_like_and_a_tag_with_a_room_name_beside_it_does_not():
    X, Y = 380, 200
    ws = [word("TAG", X, Y, X + 24, Y + 6), word("SIZE", X + 40, Y, X + 60, Y + 6),
          word("D3", X, Y + 20, X + 14, Y + 26), word('36"', X + 40, Y + 20, X + 52, Y + 26), word("x", X + 54, Y + 20, X + 58, Y + 26),
          word('84"', X + 60, Y + 20, X + 72, Y + 26)]
    got = pts.schedule_like_places(mkpage(ws, []), ["D3"])
    assert len(got.get("D3", [])) == 1
    w_, d_ = tag(300, 100)                                  # the plan: a room name, then a dimension, and a TYPE note above
    note = [word("TYPE", 294, 84, 310, 90)]
    assert pts.schedule_like_places(mkpage(w_ + note, d_), ["D3"]) == {}
