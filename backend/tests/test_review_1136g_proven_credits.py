"""SIXTH independent review of #1136/#1139 (5 P1, 1 P2): every CREDIT and every SPLIT must be PROVEN by geometry tied to the
place. Anything else stays in the census and is asked (over-asking is accepted). Synthetic drawings only (the repo is public).
Each test failed on db29a0ac."""
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
from test_review_1136c_schedule_regions import line, word  # noqa: E402
from test_review_1136e_layered_census import FAMS, FAMS_W, _box, layered_tag, page, run  # noqa: E402

WINL = "XR FLOOR PLANS|A-WINDOW-IDEN"
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def base(k=2):
    ws, dr = [], []
    for cx, cy in [(200, 100), (500, 300), (800, 120)][:k]:
        w_, d_ = layered_tag(cx, cy)
        ws += w_
        dr += d_
    return ws, dr


def missed_d3(extra_words=(), extra_draws=()):
    """three D3s, one of them with no outline on the tag layer (the census's own failure model)"""
    ws, dr = base()
    w_, d_ = layered_tag(1000, 500, on_tag_layer=False)
    return page(ws + w_ + list(extra_words), dr + d_ + list(extra_draws))


def verdict(pg, mark="D3", fams=FAMS):
    n, refused, got = run(pg, fams)
    return n[mark], mark in refused, got


# ── P1-1: a legend key is credited only when the word TAG follows it DIRECTLY, in a detected legend row ─────────────────

def test_a_note_ending_in_tag_on_the_same_line_does_not_credit_the_place():
    ws = [word("SEE", 1020, 497, 1036, 503), word("NOTE", 1040, 497, 1060, 503), word("3:", 1064, 497, 1072, 503),
          word("NEW", 1076, 497, 1094, 503), word("TAG.", 1098, 497, 1118, 503)]
    n, refused, _g = verdict(missed_d3(ws))
    assert refused, "a place followed by a sentence that ends in TAG was credited and the short count confirmed"


def test_a_legend_line_further_right_does_not_credit_a_place_that_is_not_in_it():
    ws = [word("W1", 1060, 497, 1072, 503), word("WALL", 1090, 497, 1112, 503), word("TAG", 1116, 497, 1132, 503)]
    n, refused, _g = verdict(missed_d3(ws))
    assert refused


@pytest.mark.parametrize("words", [("WALL", "TAG"), ("DOOR", "TAG"), ("WINDOW", "TAGS"), ("TAG",)])
def test_a_place_directly_followed_by_a_family_word_and_tag_is_a_legend_key(words):
    ws, x = [], 1020
    for t in words:
        ws.append(word(t, x, 497, x + 6 * len(t), 503))
        x += 6 * len(t) + 4
    n, refused, g = verdict(missed_d3(ws))
    assert not refused and n == 2 and g["census"]["D3"]["credited"] == 1


def test_a_word_between_the_place_and_tag_breaks_the_legend_row():
    ws = [word("NEW", 1020, 497, 1038, 503), word("WALL", 1042, 497, 1064, 503), word("TAG", 1068, 497, 1084, 503)]
    n, refused, _g = verdict(missed_d3(ws))
    assert refused


# ── P1-2: a gridline bubble needs a GRIDLINE running out of it ──────────────────────────────────────────────────────────

def circle(cx, cy, r, layer):
    k = 0.5523 * r
    P = [(cx + r, cy), (cx, cy + r), (cx - r, cy), (cx, cy - r)]
    C = [((cx + r, cy + k), (cx + k, cy + r)), ((cx - k, cy + r), (cx - r, cy + k)), ((cx - r, cy - k), (cx - k, cy - r)),
         ((cx + k, cy - r), (cx + r, cy - k))]
    items = [("c", P[i], C[i][0], C[i][1], P[(i + 1) % 4]) for i in range(4)]
    return {"layer": layer, "rect": (cx - r, cy - r, cx + r, cy + r), "items": items, "colour": (0, 0, 0), "width": 0.5}


def facade(gridlines, layer="XR FLOOR PLANS|A-GRID"):
    ws, dr = [], []
    for i, cx in enumerate([200, 400, 600, 800]):
        ws.append(word("W1", cx - 6, 297, cx + 6, 303))
        dr.append(circle(cx, 300, 9, WINL if i != 3 else "XR FLOOR PLANS|A-ANNO"))
        dr.append(_box("XR FLOOR PLANS|A-Glaz", cx - 20, 315, cx + 20, 321))
        if gridlines:
            dr.append(dict(line(cx, 309, cx, 309 + 300), layer=layer))
    return page(ws, dr)


def test_four_aligned_equal_circles_are_not_grid_bubbles_without_a_gridline():
    n, refused, g = verdict(facade(False), "W1", FAMS_W)
    assert refused, "four real window tags in a row were credited as gridline bubbles"
    syms = pts.tag_symbols(facade(False))["symbols"]
    assert syms and not any(s.get("gridline") for s in syms)


def test_circles_with_a_grid_layer_line_running_out_of_them_are_grid_bubbles():
    syms = pts.tag_symbols(facade(True))["symbols"]
    assert syms and all(s.get("gridline") for s in syms)


def test_a_long_line_on_another_layer_does_not_make_a_grid():
    syms = pts.tag_symbols(facade(True, layer="XR FLOOR PLANS|A-WALL"))["symbols"]
    assert syms and not any(s.get("gridline") for s in syms)


def test_a_dashed_gridline_drawn_as_separate_dashes_counts():
    pg = facade(False)
    for cx in (200, 400, 600, 800):
        y = 309
        while y < 600:
            pg.drawings.append(dict(line(cx, y, cx, y + 14), layer="XR FLOOR PLANS|A-ANNO"))
            y += 20
    syms = pts.tag_symbols(pg)["symbols"]
    assert syms and all(s.get("gridline") for s in syms)


def test_the_layered_and_the_layerless_paths_agree_on_what_a_grid_bubble_is():
    for grid in (False, True):
        pg = facade(grid)
        flagged = {round(s["x"]) for s in pts.tag_symbols(pg)["symbols"] if s.get("gridline")}
        n, refused, got = run(pg, FAMS_W)
        credited = got["census"]["W1"]["credited"]
        # the layered path credits a place only where the layerless path would call the symbol a grid bubble
        assert (credited > 0) == bool(flagged), (grid, credited, flagged)


# ── P1-3: another tag layer credits only a CLOSED outline round the place; a leader's bounding box never does ───────────

def test_a_diagonal_keynote_leader_over_a_missed_tag_does_not_credit_it():
    lead = dict(line(998, 455, 1045, 502), layer="A-ANNO-KEYNOTE-TAG")
    n, refused, _g = verdict(missed_d3(extra_draws=[lead]))
    assert refused


def test_a_closed_outline_on_another_tag_layer_round_the_place_is_credited():
    box = _box("A-ANNO-KEYNOTE-TAG", 988, 490, 1012, 510)
    n, refused, g = verdict(missed_d3(extra_draws=[box]))
    assert not refused and g["census"]["D3"]["credited"] == 1


def test_an_open_outline_on_another_tag_layer_does_not_credit():
    d = _box("A-ANNO-KEYNOTE-TAG", 988, 490, 1012, 510)
    d["items"] = d["items"][:3]
    n, refused, _g = verdict(missed_d3(extra_draws=[d]))
    assert refused


def test_a_closed_outline_that_does_not_contain_the_place_does_not_credit():
    box = _box("A-ANNO-KEYNOTE-TAG", 1004, 490, 1030, 512)         # the D3's word centre is at 1000
    n, refused, _g = verdict(missed_d3(extra_draws=[box]))
    assert refused


# ── P1-4 / P1-5: the split is closed: DISTINCT marks of ONE family, and never a text that reads as one mark ───────────────

def stacked(text_marks, cx=300, cy=200, layer=WINL):
    """each mark printed as its own word on top of the others in one outline"""
    ws = []
    for i, m in enumerate(text_marks):
        w = 6.0 * len(m)
        ws.append(word(m, cx - w / 2 + 3 * i, cy - 3, cx + w / 2 + 3 * i, cy + 3))
    return ws, [_box(layer, cx - 22, cy - 9, cx + 22, cy + 9), _box("XR FLOOR PLANS|A-Glaz", cx - 14, cy + 12, cx + 14, cy + 30)]


def test_one_mark_printed_twice_in_one_outline_is_not_two_tags():
    ws, dr = base()
    w_, d_ = layered_tag(1000, 500)
    w_ = w_ + [word("D3", 994, 497, 1006, 503)]
    n, refused, _g = verdict(page(ws + w_, dr + d_))
    assert n <= 3 and (refused or n == 3), (n, refused)


def test_two_distinct_marks_of_one_family_are_still_read():
    ws, dr = stacked(["W1", "W2"])
    n, refused, g = run(page(ws, dr), FAMS_W)
    assert n["W1"] == 1 and n["W2"] == 1 and not refused


FAM_WA = {"WINDOW SCHEDULE": {"tags": ["W1", "W2"], "kind": "window", "shapes": {}},
          "DOOR SCHEDULE": {"tags": ["A", "B"], "kind": "door", "shapes": {}}}


def test_marks_of_two_families_in_one_outline_are_not_split():
    ws = [word("W1", 294, 194, 306, 200), word("A", 297, 202, 303, 208)]
    dr = [_box(WINL, 286, 190, 314, 212), _box("XR FLOOR PLANS|A-Glaz", 280, 220, 320, 226), _box("XR FLOOR PLANS|A-Door", 330, 190, 360, 220)]
    n, refused, _g = run(page(ws, dr), FAM_WA)
    assert n["A"] == 0 and n["W1"] == 0, "a W1A window was split into a window W1 and a door A"
    assert refused, "nothing refused: the W1A went unseen"


def test_a_joined_text_that_reads_as_one_mark_of_the_family_is_never_split():
    ws, dr = stacked(["W1", "A"], 300, 200)
    fam = {"WINDOW SCHEDULE": {"tags": ["W1", "A"], "kind": "window", "shapes": {}}}
    # "W1A" reads as ONE mark of the family's own pattern (a letter prefix of the set, digits, a letter): asked, not split
    n, refused, _g = run(page(ws, dr), fam)
    assert n["W1"] == 0 and n["A"] == 0 and refused


def _tags(text, box, x=0.0, y=0.0):
    return {"text": text, "box": box, "x": x, "y": y, "legend": False}


def test_the_split_property_over_random_mark_sets():
    """never more places than the outline prints; only distinct marks of one family; never a text that is one pattern mark"""
    rng = random.Random(7)
    letters = ["W", "D", "A", "PTAC", "S", "FE"]
    for _ in range(300):
        marks = {}
        fams = {}
        for fam in ("WINDOW SCHEDULE", "DOOR SCHEDULE"):
            fams[fam] = []
            for _k in range(rng.randint(1, 4)):
                m = rng.choice(letters) + (str(rng.randint(1, 9)) if rng.random() < 0.8 else "")
                if m not in marks:
                    marks[m] = fam
                    fams[fam].append(m)
        parts = [rng.choice(sorted(marks)) for _k in range(rng.randint(2, 4))]
        text = "".join(rng.sample(parts, len(parts)))
        ws = [word(m, 300 + 3 * i, 197, 306 + 3 * i, 203) for i, m in enumerate(parts)]
        pg = page(ws, [_box(WINL, 270, 190, 340, 210)])
        out = op.split_stacked_tags(pg, [{"text": text, "box": (270, 190, 340, 210), "x": 300.0, "y": 200.0, "legend": False}], marks)
        texts = [t["text"] for t in out]
        if len(out) > 1:
            assert len(set(texts)) == len(texts), (parts, text, texts)
            assert len({marks[t] for t in texts}) == 1, (parts, text, texts)
            assert all(t in marks for t in texts)
            assert not op.reads_as_one_mark(text, marks), (parts, text)
            assert len(out) <= len(parts)
        else:
            assert out[0]["text"] == text


# ── P2: a table is a PLACE on a sheet: the key is the region's full box, never an x alone ──────────────────────────────────

def make_group(sheet, title, mark, x, y, box):
    item = {"track": "filed", "sheet": sheet, "subject": mark, "kind": "tag_count_refused",
            "detail": f"{mark} on {sheet}: not counted - (0 tag symbol(s) read, 1 printed outside tables;"}
    live = {"read": [], "unseated": [(x, y)], "other": [], "looks": [(x, y, list(range(20)))], "covers": [],
            "tables": [(x, y, list(box))] if box else []}
    return psq.build_group("p", item, {"file_id": "f" + sheet, "file_hash": "h" + sheet, "file_name": "AR.pdf", "page_number": 12,
                                       "sheet_title": title, "sheet_number": sheet}, "DOOR SCHEDULE", live, now=NOW, company_id="c")


def table_questions(groups):
    ranked = psq.rank(groups, {}, batch=psq.BATCH_ASK_ONCE)["ordered"]
    return [q for q in psq.questions_for(ranked) if q["kind"] == "spot_group"]


R1 = (1130.0, 1270.0, 1300.0, 1500.0)


def test_a_real_tag_in_the_same_column_on_another_sheet_does_not_join_a_tables_question():
    gs = [make_group("A-101.00", "FIRST FLOOR PLAN", "A2", 1100.0, 1300.0, R1),
          make_group("A-101.00", "FIRST FLOOR PLAN", "B1", 1100.0, 1320.0, R1),
          make_group("A-102.00", "SECOND FLOOR PLAN", "D3", 1104.0, 300.0, (1132.0, 280.0, 1298.0, 320.0))]
    qs = table_questions(gs)
    tq = [q for q in qs if q.get("table_rows")]
    assert len(tq) == 1 and {m["sheet"] for m in tq[0]["members"]} == {"A-101.00"} and len(tq[0]["members"]) == 2
    assert not any(m["label"].startswith("D3") for m in tq[0]["members"])


def test_the_same_table_box_drawn_on_two_floors_is_one_question():
    gs = [make_group("A-101.00", "FIRST FLOOR PLAN", "A2", 1100.0, 1300.0, R1),
          make_group("A-102.00", "SECOND FLOOR PLAN", "B1", 1100.0, 1320.0, (1132.0, 1268.0, 1298.0, 1502.0))]
    tq = [q for q in table_questions(gs) if q.get("table_rows")]
    assert len(tq) == 1 and len(tq[0]["members"]) == 2


def test_two_tables_on_one_sheet_are_two_questions():
    R2 = (1130.0, 300.0, 1300.0, 420.0)
    gs = [make_group("A-101.00", "FIRST FLOOR PLAN", "A2", 1100.0, 1300.0, R1),
          make_group("A-101.00", "FIRST FLOOR PLAN", "B1", 1100.0, 1320.0, R1),
          make_group("A-101.00", "FIRST FLOOR PLAN", "C1", 1100.0, 320.0, R2),
          make_group("A-101.00", "FIRST FLOOR PLAN", "D1", 1100.0, 340.0, R2)]
    assert len([q for q in table_questions(gs) if q.get("table_rows")]) == 2


def test_the_table_question_has_a_way_through_when_the_person_is_not_sure():
    gs = [make_group("A-101.00", "FIRST FLOOR PLAN", "A2", 1100.0, 1300.0, R1),
          make_group("A-101.00", "FIRST FLOOR PLAN", "B1", 1100.0, 1320.0, R1)]
    q = [q for q in table_questions(gs) if q.get("table_rows")][0]
    assert q.get("not_sure_opens_singles") is True and "one" in q["buttons"]["not_sure"].lower()
    assert len(q["singles"]) == 2


# ── a pair of letters that is one word ("D" "N" of a rotated "OPEN") is not a tag place ──────────────────────────────────

def test_the_letters_of_one_rotated_word_are_not_a_tag_place():
    pg = page([("D", 1038.7, 754.8, 1046.8, 762.9, "ltr"), ("N", 1041.8, 751.6, 1050.0, 759.8, "ltr"),
               ("D", 300.0, 200.0, 308.0, 208.0, "ltr")], [])
    got = pts.printed_places(pg, ["D"])
    assert [round(p[0]) for p in got.get("D", [])] == [304], got


def test_a_letter_touching_a_digit_word_is_part_of_that_word_not_a_place_of_the_letter():
    pg = page([("D", 100.0, 100.0, 107.0, 109.0, "ltr"), ("1", 107.5, 100.0, 113.0, 109.0, "ltr")], [])
    assert pts.printed_places(pg, ["D"]).get("D", []) == []


def test_a_longer_mark_touching_a_dimension_string_is_still_a_place():
    pg = page([("W1", 222.4, 114.1, 232.8, 121.5, "ltr"), (' 60"'.strip(), 212.8, 106.7, 222.9, 114.0, "ltr")], [])
    assert len(pts.printed_places(pg, ["W1"]).get("W1", [])) == 1


def test_a_single_letter_touching_a_dimension_string_is_still_a_place():
    pg = page([("A", 100.0, 100.0, 107.0, 109.0, "ltr"), ('36"', 107.0, 100.0, 120.0, 109.0, "ltr")], [])
    assert len(pts.printed_places(pg, ["A"]).get("A", [])) == 1
