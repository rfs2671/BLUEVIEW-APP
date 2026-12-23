"""SIXTH round: the census guard runs on the LAYERED path too (a PDF whose door/window tags are on A-DOOR-IDEN / A-WINDOW-IDEN).

Counted must equal the census (every printed place of the mark on the sheet, nothing left out). Otherwise the mark is refused
and asked, never confirmed short. NO CREDIT IS SILENT (seventh review): a legend key or another shape is only set aside, to be
asked about. Synthetic drawings only. Each test fails on the tree before this change."""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from test_review_1136c_schedule_regions import hexagon, line, schedule, word  # noqa: E402

TAGL, DOORL = "XR FLOOR PLANS|A-DOOR-IDEN", "XR FLOOR PLANS|A-Door"
FAMS = {"DOOR SCHEDULE": {"tags": ["D3", "D4"], "kind": "door", "shapes": {"D3": "hexagon", "D4": "hexagon"}, "sheet": "A-601"}}


def _box(layer, x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {"layer": layer, "items": [("l", pts[i], pts[i + 1]) for i in range(4)], "rect": (x0, y0, x1, y1), "colour": (0, 0, 0)}


def _plain(d):
    d = dict(d)
    d.setdefault("layer", "")
    return d


def layered_tag(cx, cy, mark="D3", on_tag_layer=True):
    ws = [word(mark, cx - 6, cy - 3, cx + 6, cy + 3)]
    dr = [_box(TAGL, cx - 12, cy - 8, cx + 12, cy + 8)] if on_tag_layer else [_plain(hexagon(cx, cy, 24, 16))]
    dr.append(_box(DOORL, cx - 12, cy + 12, cx + 12, cy + 34))
    return ws, dr


def page(words, draws):
    words = list(words)
    return SimpleNamespace(drawings=[_plain(d) for d in draws], directed_word_boxes=words, words=[(w[0], w[1], w[2]) for w in words],
                           _box=(0, 0, 1400, 900), width=1400.0, height=900.0, rotation=0, close=lambda: None)


def run(pg, fams=FAMS):
    fam_of = {t: n for n, f in fams.items() for t in f["tags"]}
    got = op._stated(op.floor_records(pg, fams, None, "t"))
    n = {t: sum(1 for rs in got["records"].values() for r in rs if r.get("tag") == t) for t in fam_of}
    return n, {c["tag"] for c in got.get("count_refused") or []}, got


def test_every_place_on_the_tag_layer_is_counted_and_nothing_is_refused():
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300), (800, 500)]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    n, refused, got = run(page(ws, dr))
    assert n["D3"] == 3 and not refused, (n, refused)
    assert got["census"]["D3"]["census"] == 3 and got["census"]["D3"]["counted"] == 3


def test_a_tag_word_whose_symbol_is_not_on_the_tag_layer_refuses_the_mark_never_confirms_it_short():
    ws, dr = [], []
    for cx, cy, on in [(200, 100, True), (500, 300, True), (800, 500, False)]:
        w_, d_ = layered_tag(cx, cy, on_tag_layer=on)
        ws += w_
        dr += d_
    n, refused, got = run(page(ws, dr))
    assert refused == {"D3"} and n["D3"] == 0, (n, refused)
    assert got["count_numbers"]["D3"] == {"symbols_read": 2, "printed": 3}


@pytest.mark.parametrize("ruled", [False, True])
def test_a_table_of_marks_on_a_layered_sheet_is_asked_never_dropped_or_counted(ruled):
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300)]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    tw, td, _ys = schedule(head="TAG", rows=4, ruled=ruled, title=None if ruled else "DOOR SCHEDULE")
    n, refused, got = run(page(ws + tw, dr + td))
    assert "D3" in refused and n["D3"] == 0, (n, refused)
    assert got["census"]["D3"]["uncounted"] >= 1


def test_a_legend_key_is_set_aside_and_asked_never_credited():
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300)]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    ws += [word("D3", 994, 697, 1006, 703), word("DOOR", 1030, 697, 1054, 703), word("TAG", 1058, 697, 1078, 703)]
    dr.append(_box(TAGL, 988, 692, 1012, 708))
    n, refused, got = run(page(ws, dr))
    assert refused == {"D3"} and n["D3"] == 0, (n, refused)
    assert [a[2]["reason"] for a in got["census"]["D3"]["aside"]] == ["legend"], got["census"]


def test_a_clean_outline_of_another_shape_is_set_aside_and_asked():
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300)]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    p = [(700, 480), (712, 500), (700, 520), (688, 500)]                         # a diamond round a D3 word (a wall type's)
    dr.append(_plain({"rect": (688, 480, 712, 520), "items": [("l", p[i], p[(i + 1) % 4]) for i in range(4)],
                      "colour": (0, 0, 0), "width": 0.5}))
    ws.append(word("D3", 694, 497, 706, 503))
    n, refused, got = run(page(ws, dr))
    assert refused == {"D3"} and n["D3"] == 0, (n, refused)
    assert [a[2]["reason"] for a in got["census"]["D3"]["aside"]] == ["other_shape"], got["census"]


@pytest.mark.parametrize("seed", range(60))
def test_a_layered_sheet_is_exact_or_asked_never_short(seed):
    rnd = random.Random(seed)
    ws, dr = [], []
    real = 0
    cells = [(x, y) for x in range(150, 1000, 170) for y in range(80, 380, 100)]
    rnd.shuffle(cells)
    for cx, cy in cells[:rnd.randint(2, 8)]:
        on = rnd.random() < 0.85
        w_, d_ = layered_tag(cx, cy, on_tag_layer=on)
        ws += w_
        dr += d_
        real += 1
    kind = rnd.choice(["none", "titled", "ruled"])
    if kind != "none":
        tw, td, _ = schedule(head=rnd.choice(["TAG", "MARK", "NO."]), rows=rnd.randint(2, 5), x=1000, y=700,
                             title=None if kind == "ruled" else "DOOR SCHEDULE", ruled=(kind == "ruled"))
        ws += tw
        dr += td
    n, refused, _got = run(page(ws, dr))
    assert "D3" in refused or n["D3"] == real, (seed, n, real, refused)
    assert n["D3"] in (0, real), (seed, n, real)


def test_the_question_flow_reads_a_layered_page_the_passs_way_so_the_refusal_is_asked_not_unmatched():
    """The numbers in the refusal (read / printed) and the places the flow asks about come from the same read: the group is
    READY, one spot per uncounted place, and a place in a table is asked as 'a tag on the plan, or a row in a table?'."""
    from datetime import datetime, timezone
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300)]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    tw, td, _ys = schedule(head="TAG", rows=3, ruled=False, title="DOOR SCHEDULE")
    pg = page(ws + tw, dr + td)
    assert op.is_layered(pg)
    got = op._stated(op.floor_records(pg, FAMS, None, "t"))
    row = op.layered_places(pg, FAMS)["D3"]
    n = got["count_numbers"]["D3"]
    assert len(row["read_at"]) == n["symbols_read"] and len(row["read_at"]) + len(row["uncounted_at"]) == n["printed"]
    item = {"track": "filed", "sheet": "A-100.00", "subject": "D3", "kind": "tag_count_refused",
            "detail": f"D3 on A-100.00: not counted - ({n['symbols_read']} tag symbol(s) read, {n['printed']} printed outside tables;"}
    live = {"read": row["read_at"], "unseated": row["uncounted_at"], "other": [], "looks": [], "covers": [],
            "tables": row["uncounted_at"][:1]}
    g = psq.build_group("p", item, {"file_id": "f", "file_hash": "h", "file_name": "AR.pdf", "page_number": 1,
                                    "sheet_title": "FIRST FLOOR PLAN", "sheet_number": "A-100.00"},
                        "DOOR SCHEDULE", live, now=datetime(2026, 12, 22, tzinfo=timezone.utc), company_id="c")
    assert g["status"] == psq.READY, g.get("unmatched_reason")
    assert len(g["spots"]) == len(row["uncounted_at"]) and sum(1 for s_ in g["spots"] if s_.get("table_like")) == 1


# ── stacked tags: two of the set's own marks in one outline are READ, anything else joined is asked ────────────────

FAMS_W = {"WINDOW SCHEDULE": {"tags": ["W1", "W2"], "kind": "window", "shapes": {}, "sheet": "A-601"}}


def stacked_outline(cx, cy, marks=("W", "1", "W", "2"), layer="XR FLOOR PLANS|A-WINDOW-IDEN"):
    ws = []
    x = cx - 14.0
    for i, t in enumerate(marks):
        off = 0.0 if i < 2 else 5.8                      # the second label sits a few points to the right of the first
        j = i % 2
        ws.append(word(t, x + off + 7.0 * j, cy - 3, x + off + 7.0 * j + 6.0, cy + 3))
    return ws, [_box(layer, cx - 18, cy - 9, cx + 18, cy + 9), _box("XR FLOOR PLANS|A-Glaz", cx - 14, cy + 12, cx + 14, cy + 30)]


def test_two_scheduled_marks_overlapped_in_one_outline_each_count_one_place():
    ws, dr = stacked_outline(300, 200)
    n, refused, got = run(page(ws, dr), FAMS_W)
    assert n == {"W1": 1, "W2": 1} and not refused, (n, refused)
    assert got["census"]["W1"]["census"] == 1 and got["census"]["W2"]["census"] == 1


def test_a_stacked_outline_next_to_a_plain_one_counts_both_exactly():
    ws, dr = stacked_outline(300, 200)
    w_, d_ = layered_tag(700, 400, "W1")
    n, refused, _g = run(page(ws + w_, dr + d_), FAMS_W)
    assert n == {"W1": 2, "W2": 1} and not refused, (n, refused)


@pytest.mark.parametrize("marks", [("W", "1", "W", "9"), ("W", "1", "X"), ("W", "1", "W", "2", "W", "3")])
def test_any_other_joined_text_is_not_read_it_is_asked(marks):
    ws, dr = stacked_outline(300, 200, marks)
    n, refused, _g = run(page(ws, dr), FAMS_W)
    assert n["W1"] == 0 and n["W2"] == 0 and ("W1" in refused or "W2" in refused), (marks, n, refused)


# ── a table on a layered sheet is ONE question, not one per mark ───────────────────────────────────────────────────

def test_the_rows_of_one_table_are_one_question_not_one_per_mark():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    groups = []
    for i, mark in enumerate(["A2", "B1", "D1"]):
        item = {"track": "filed", "sheet": "A-102.00", "subject": mark, "kind": "tag_count_refused",
                "detail": f"{mark} on A-102.00: not counted - (0 tag symbol(s) read, 1 printed outside tables;"}
        live = {"read": [], "unseated": [(1100.0, 1300.0 + 20 * i)], "other": [], "looks": [(1100.0, 1300.0 + 20 * i, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] * 2)],
                "covers": [], "tables": [(1100.0, 1300.0 + 20 * i, [1090.0, 1290.0, 1130.0, 1380.0])]}
        groups.append(psq.build_group("p", item, {"file_id": "f", "file_hash": "h", "file_name": "AR.pdf", "page_number": 12,
                                                  "sheet_title": "SECOND FLOOR PLAN", "sheet_number": "A-102.00"},
                                      "WINDOW SCHEDULE", live, now=now, company_id="c"))
    assert all(g["status"] == psq.READY for g in groups)
    ranked = psq.rank(groups, {}, batch=psq.BATCH_ASK_ONCE)["ordered"]
    qs = [q for q in psq.questions_for(ranked) if q["kind"] == "spot_group"]
    assert len(qs) == 1, [q["question"] for q in qs]
    q = qs[0]
    assert q["kind"] == "spot_group" and q.get("table_rows") and len(q["members"]) == 3
    assert "table" in q["question"] and "3" in q["question"]
