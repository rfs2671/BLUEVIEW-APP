"""A LOOK-ALIKE IS EXCUSED WITHOUT A QUESTION ONLY WHEN TWO FACTS PROVE IT (ruling 2026-12-23), is named with its reason,
and a person can say it IS a door or window. One fact alone asks. A read tag is counted whatever else is printed, and while
a place is open every figure is "at least". Synthetic drawings only."""
import random
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
import test_review_1139b_sheet_checks as SHEETS  # noqa: E402
import test_review_1139b_tag_outlines as O  # noqa: E402
from test_review_1136c_schedule_regions import word  # noqa: E402
from test_review_1136e_layered_census import DOORL, TAGL, _box, page  # noqa: E402

FAMS = {"DOOR SCHEDULE": {"tags": ["D3", "D4"], "kind": "door", "shapes": {}, "sheet": "A-601"}}
KINDS = ("pill", "hex", "rect", "circle")
OTHER = {"pill": "hex", "hex": "pill", "rect": "pill", "circle": "rect"}


def door(cx, cy):
    return _box(DOORL, cx - 12, cy + 9, cx + 12, cy + 30)


def tag(mark, cx, cy, kind):
    return [O.mark_word(mark, cx, cy)], [O.outline(kind, cx, cy, layer=TAGL)]


def real(kind, n=4, mark="D3", y=100):
    """n tags of the architect's shape, each beside its door"""
    ws, dr, at = [], [], []
    for i in range(n):
        cx = 100 + 60 * i
        w, d = tag(mark, cx, y, kind)
        ws += w
        dr += d + [door(cx, y)]
        at.append((cx, y))
    return ws, dr, at


# ── the four look-alikes, each with both of its facts, and with one taken away ──────────────────────────────────────────
X, Y = 700.0, 500.0


def legend(kind, *, proof=True):
    ws, dr = tag("D3", X, Y, kind)
    ws += [word("DOOR", X + 20, Y - 2.5, X + 40, Y + 2.5), word("TAG", X + 44, Y - 2.5, X + 58, Y + 2.5)]
    return ws, dr if proof else dr + [door(X, Y)]                      # one fact gone: a door is drawn there


def other_symbol(kind, *, proof=True):
    ws, dr = tag("D3", X, Y, OTHER[kind])
    return ws, dr if proof else dr + [door(X, Y)]                      # one fact gone: it stands at a door


def table(kind, *, proof=True):
    ws = []
    for r, mark in enumerate(("TAG", "D3", "C1")):
        cy = Y + 14 * (r - 1)
        ws += [word(mark, X - 6, cy - 2.5, X + 6, cy + 2.5), word("157", X + 40, cy - 2.5, X + 55, cy + 2.5),
               word("16", X + 90, cy - 2.5, X + 100, cy + 2.5)]
    dr = [] if proof else [O.outline(kind, X, Y, layer=TAGL)]          # one fact gone: the family's outline is round it
    return ws, dr


def note(kind, *, proof=True):
    ws = [word("SEE", X - 26, Y - 2.5, X - 8, Y + 2.5), word("D3", X - 4, Y - 2.5, X + 4, Y + 2.5),
          word("NOTE", X + 8, Y - 2.5, X + 30, Y + 2.5)]
    dr = [] if proof else [O.outline(kind, X, Y, layer=TAGL)]
    return ws, dr


LOOKALIKES = {"legend": legend, "other_symbol": other_symbol, "table": table, "note": note}


def run(sheets_):
    """the whole pass over synthetic plans: (counted {sheet: {mark: n}}, open {sheet: marks}, excused {sheet: items}, result)"""
    pages = {f"A-10{i}": page(ws, dr) for i, (ws, dr) in enumerate(sheets_)}
    floors = [{"arch_p": {"project_id": "p", "company_id": "c", "file_id": "f", "file_hash": "h", "file_name": "x.pdf",
                          "page_id": s, "page_number": i + 1, "sheet_number": s, "sheet_title": "FLOOR PLAN",
                          "discipline": "architectural", "drawing_track": "filed", "drawing_track_label": None},
               "a_sheet": s, "units": {"tags": None, "why": "test"}, "space": None} for i, s in enumerate(pages)]
    res = op.run_openings(floors, lambda p: pages[p["page_id"]], FAMS, track="filed")
    counted = {s: {} for s in pages}
    for r in res["rows"]:
        if r.get("record_type") == "glyph" and r.get("label"):
            counted[r["sheet_number"]][r["label"]] = counted[r["sheet_number"]].get(r["label"], 0) + 1
    open_ = {s: {h["subject"] for h in res["health"] if h["kind"] == "tag_count_refused" and h["sheet"] == s} for s in pages}
    excused = {s: [e for h in res["health"] if h["kind"] == "tag_sheet_check" and h["sheet"] == s for e in h["excused"]]
               for s in pages}
    return counted, open_, excused, res


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", sorted(LOOKALIKES))
def test_two_facts_excuse_it_by_name_and_the_count_is_confirmed(kind, case):
    ws, dr, _at = real(kind)
    w, d = LOOKALIKES[case](kind)
    counted, open_, excused, res = run([(ws + w, dr + d)])
    assert counted["A-100"] == {"D3": 4} and not open_["A-100"], (counted, open_, excused)
    (e,) = excused["A-100"]
    assert e["proof"] == case and e["mark_read"] == "D3" and abs(e["x"] - X) < 2
    # said to a builder: whole sentences, none of the app's own words
    assert e["excused"][0].isupper() and e["excused"].endswith(".")
    assert not re.search(r"(?i)\b(cell|entry|outline|symbol|census|layer|printed)\b", e["excused"]), e["excused"]
    assert all(r["payload"].get("count_confirmed", True) for r in res["rows"])


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("case", sorted(LOOKALIKES))
def test_one_fact_alone_asks_and_the_read_tags_are_still_counted(kind, case):
    ws, dr, _at = real(kind)
    w, d = LOOKALIKES[case](kind, proof=False)
    counted, open_, excused, _res = run([(ws + w, dr + d)])
    # the look-alike is either read as a tag (its outline is the family's, at a door) or asked: never excused
    assert not excused["A-100"], excused
    assert open_["A-100"] == {"D3"} or counted["A-100"]["D3"] == 5, (counted, open_)
    assert counted["A-100"]["D3"] >= 4


@pytest.mark.parametrize("case", ["other_symbol", "table", "note"])
def test_a_family_whose_shape_is_not_learned_is_asked(case):
    ws, dr, _at = real("pill", n=2)
    w, d = LOOKALIKES[case]("pill")
    counted, open_, excused, _res = run([(ws + w, dr + d)])
    assert not excused["A-100"] and open_["A-100"] == {"D3"} and counted["A-100"] == {"D3": 2}


@pytest.mark.parametrize("kind", KINDS)
def test_an_exterior_door_whose_tag_looks_different_is_counted_or_asked_never_excused(kind):
    ws, dr, _at = real(kind)
    w, d = tag("D3", X, Y, OTHER[kind])
    counted, open_, excused, _res = run([(ws + w, dr + d + [door(X, Y)])])
    assert not excused["A-100"] and (counted["A-100"]["D3"] == 5 or open_["A-100"] == {"D3"})


@pytest.mark.parametrize("seed", range(120))
def test_random_architects_never_give_a_wrong_confirmed_total_and_never_lose_a_tag(seed):
    """Random tag shape, plans, tag numbers, look-alikes of all four kinds (with both facts or one), exterior doors with a
    different tag. Per plan: every tag beside a door is counted or the plan is open; a confirmed count is exactly the
    doors'; nothing at a door is ever excused."""
    rng = random.Random(seed)
    kind = rng.choice(KINDS)
    sheets_, truth = [], []                                       # per plan: (tags that certainly are, places at a door)
    for _s in range(rng.randint(1, 3)):
        n = rng.randint(3, 6)
        ws, dr, at = real(kind, n=n)
        spots = [(200 + 220 * i, 300 + 200 * j) for i in range(4) for j in range(2)]
        rng.shuffle(spots)
        tags, at_door = n, list(at)
        for _k in range(rng.randint(0, 4)):
            cx, cy = spots.pop()
            case = rng.choice(sorted(LOOKALIKES) + ["exterior"])
            with pytest.MonkeyPatch.context() as mp:
                mp.setitem(globals(), "X", float(cx))
                mp.setitem(globals(), "Y", float(cy))
                proof = rng.random() < 0.7
                if case == "exterior":
                    w, d = tag("D3", cx, cy, OTHER[kind])
                    d, proof = d + [door(cx, cy)], False
                else:
                    w, d = LOOKALIKES[case](kind, proof=proof)
            if not proof:                                          # it IS a tag: at a door, or the family's own outline
                tags += 1
                if any(x["layer"] == DOORL for x in d):
                    at_door.append((cx, cy))
            ws, dr = ws + w, dr + d
        sheets_.append((ws, dr))
        truth.append((n, tags, at_door))
    counted, open_, excused, _res = run(sheets_)
    for i, (n, tags, at_door) in enumerate(truth):
        s = f"A-10{i}"
        got = counted[s].get("D3", 0)
        for e in excused[s]:
            assert not any(abs(e["x"] - x) < 3 and abs(e["y"] - y) < 3 for x, y in at_door), (seed, s, e)
        assert n <= got <= tags, (seed, s, got, n, tags)                  # no read tag lost, no look-alike counted
        if "D3" not in open_[s]:
            assert got == tags, (seed, s, got, tags, excused[s])          # a confirmed count is exact


# ── named, not silent: and a person can say it IS a door ────────────────────────────────────────────────────────────────

def _excused_item():
    item = SHEETS._item(places=(), reads=((100.0, 100.0, "D36"),))
    item["excused"] = [{"x": 500.0, "y": 300.0, "families": [SHEETS.T.FAMILY], "words": "D36", "plain": False,
                        "excused": "It's a line in a table on the sheet, not a real door. No door or window is drawn there.", "proof": "table",
                        "mark_read": "D36"}]
    return item


def test_an_excused_place_asks_nothing_is_listed_and_one_answer_counts_it():
    w = SHEETS.World(_excused_item())
    before = {ln.tag: ln.qty for ln in w.lines()}
    assert not any(ln.minimum for ln in w.lines()) and not [q for q in w.questions() if q["group_id"] == w.doc()["_id"]]
    got = w.run(lambda: SHEETS.server.list_spot_questions(SHEETS.T.PID, current_user=SHEETS.T.MARIA))
    (row,) = got["not_counted"]
    assert row["mark"] == "D36" and "table" in row["why"] and row["counted"] is False and row["noun"] == "door"
    q = {"group_id": row["group_id"], "spot_id": row["spot_id"], "seen": row["seen"],
         "shown": SHEETS.psq.shown_hash("outline", [(row["group_id"], row["spot_id"])])}
    w.answer(q, "tag")                                   # "Count it: this is a real door": the mark is the printed one
    after = {ln.tag: ln.qty for ln in w.lines()}
    name = next(k for k in before if k.replace("Type ", "") == "D36")
    assert after[name] == before[name] + 1
    assert sc.not_counted([w.doc()])[0]["counted"] is True


def test_undo_leaves_the_place_as_if_nobody_had_said_anything():
    """Undo is not "it is not a door": a later reading that finds a tag there still counts it"""
    w = SHEETS.World(_excused_item())
    before = {ln.tag: ln.qty for ln in w.lines()}

    def say(verdict):
        (row,) = w.run(lambda: SHEETS.server.list_spot_questions(SHEETS.T.PID, current_user=SHEETS.T.MARIA))["not_counted"]
        w.answer({"group_id": row["group_id"], "spot_id": row["spot_id"], "seen": row["seen"], "shown": row["shown"]}, verdict)
    say("tag")
    say("not_sure")
    (row,) = sc.not_counted([w.doc()])
    assert row["counted"] is False and {ln.tag: ln.qty for ln in w.lines()} == before
    assert not any(ln.minimum for ln in w.lines()) and not [q for q in w.questions() if q["group_id"] == w.doc()["_id"]]
    p = w.doc()["places"][0]
    read = dict(w.doc(), reads=w.doc()["reads"] + [{"x": p["x"], "y": p["y"], "mark": "D36", "noun": "door"}])
    rows = [{"record_type": "glyph", "sheet_number": SHEETS.SHEET, "page_id": "pg", "label": "D36",
             "payload": {"label_at": [p["x"], p["y"]], "family": SHEETS.T.FAMILY, "mech_count": 1, "track": "filed"}}]
    health = dict(_excused_item(), record_type="set_health", reads=read["reads"])
    out = sc.apply(rows + [health], [read], {(w.page["file_hash"], w.page["page_number"]): w.page})
    assert len([r for r in out if r["record_type"] == "glyph"]) == 1, "an undone yes took a real tag out of the count"


def test_a_counted_tag_drawn_over_is_asked_about_and_a_no_takes_it_out():
    reads = [{"x": x, "y": y, "mark": "D3", "noun": "door"} for x, y in ((100.0, 100.0), (200.0, 100.0))]
    covered = [dict(r, family="DOOR SCHEDULE") for r in reads]
    item = sc.health_item("A-101", "filed", "1ST FLOOR PLAN", [], reads, {"D3": "DOOR SCHEDULE"}, (), {}, (), covered=covered)
    doc = sc.build("p", item, {"file_hash": "h", "page_number": 1, "sheet_title": "1ST FLOOR PLAN"}, None, now=None)
    (q,) = sc.questions([doc])
    assert q["kind"] == "spot_group" and q["verdicts"] == {"yes": "tag", "no": "open_one_by_one", "not_sure": "not_sure"}
    assert len(q["singles"]) == 2 and q["singles"][0]["question"] == "Is this a D3 tag?"
    assert q["singles"][0]["verdicts"]["no"] == "not_a_tag" and "marks" not in q["singles"][0]
    rows = [{"record_type": "glyph", "sheet_number": "A-101", "page_id": "pg", "label": "D3",
             "payload": {"label_at": [x, 100.0], "family": "DOOR SCHEDULE", "mech_count": 2, "track": "filed"}}
            for x in (100.0, 200.0)]
    doc["places"][0]["answer"] = "no"
    out = sc.apply(rows + [dict(item, record_type="set_health")], [doc], {("h", 1): {"file_hash": "h", "page_number": 1}})
    left = [r for r in out if r["record_type"] == "glyph"]
    assert len(left) == 1 and left[0]["payload"]["mech_count"] == 1


# ── typical floors: one look covers plans that are one drawing ───────────────────────────────────────────────────────────

def _floor_doc(sheet, title, drawing, reads=((100.0, 100.0),)):
    item = sc.health_item(sheet, "filed", title, [], [{"x": x, "y": y, "mark": "D3", "noun": "door"} for x, y in reads],
                          {"D3": "DOOR SCHEDULE"}, ("DOOR SCHEDULE",), {}, (), drawing=drawing)
    return sc.build("p", item, {"file_hash": "h", "page_number": int(sheet[-1]), "sheet_title": title}, None, now=None)


def test_floors_that_are_one_drawing_are_one_question_and_any_difference_asks_each():
    a, b = _floor_doc("A-102", "2ND FLOOR PLAN", "g1"), _floor_doc("A-103", "3RD FLOOR PLAN", "g1")
    (q,) = sc.floor_questions([a, b], ())
    assert q["kind"] == "complete_group" and len(q["members"]) == 2 == len(q["singles"])
    assert q["verdicts"] == {"yes": "all_marked", "no": "open_one_by_one", "not_sure": "open_one_by_one"}
    for other in (_floor_doc("A-103", "3RD FLOOR PLAN", "g2"), _floor_doc("A-103", "3RD FLOOR PLAN", ""),
                  _floor_doc("A-103", "3RD FLOOR PLAN", "g1", reads=((100.0, 100.0), (300.0, 100.0)))):
        assert [x["kind"] for x in sc.floor_questions([a, other], ())] == ["complete", "complete"]


def test_the_drawing_print_is_the_lines_and_not_the_words():
    one, two = O.page([], [O.outline("pill", 400, 300)]), O.page([word("2ND", 1, 1, 9, 9)], [O.outline("pill", 400, 300)])
    assert op.drawing_print(one) == op.drawing_print(two) != ""
    assert op.drawing_print(one) != op.drawing_print(O.page([], [O.outline("pill", 403, 300)]))


def test_one_yes_answers_every_floor_of_the_group():
    item = SHEETS._item(places=(), unlearned=(SHEETS.T.FAMILY,), reads=((100.0, 100.0, "D36"),))
    w = SHEETS.World(item)
    second = dict(w.doc(), _id=w.doc()["_id"] + "b")
    w.db[sc.COLLECTION].docs.append(second)
    places = [(d["_id"], SHEETS.psq.COMPLETE) for d in w.db[sc.COLLECTION].docs]
    body = SHEETS.server.SpotAnswerMany(shown=SHEETS.psq.shown_hash("floorset", places), members=[
        {"group_id": d["_id"], "spot_id": SHEETS.psq.COMPLETE, "seen": sc.stamp(d, SHEETS.psq.COMPLETE),
         "verdict": "all_marked"} for d in w.db[sc.COLLECTION].docs])
    w.run(lambda: SHEETS.server.answer_spot_questions_many(SHEETS.T.PID, body, current_user=SHEETS.T.MARIA))
    assert [d["completeness"]["answer"] for d in w.db[sc.COLLECTION].docs] == ["yes", "yes"]


def test_many_tags_outside_the_shape_do_not_prove_it_for_the_floor():
    """one or two drawn over are asked one by one; more than that and the shape is not proven on the plan"""
    def sheet_(odd):
        ws, dr, _at = real("pill", n=6)
        for i in range(odd):
            w, d = tag("D3", 100 + 80 * i, 300, ("hex", "rect")[i % 2])
            ws, dr = ws + w, dr + d + [door(100 + 80 * i, 300)]
        _c, _o, _e, res = run([(ws, dr)])
        (h,) = [h for h in res["health"] if h["kind"] == "tag_sheet_check"]
        return len(h["covered"]), h["unlearned"]
    assert sheet_(2) == (2, [])
    assert sheet_(4) == (0, ["DOOR SCHEDULE"])


# ── the spreadsheet lists what was left out, from the same list the screen reads ─────────────────────────────────────────

def test_the_spreadsheet_lists_every_excused_place_and_only_of_its_own_set():
    import io
    from openpyxl import load_workbook
    from lib import plan_takeoff_export as tx
    rows = [{"floor": "2nd floor", "sheet": "A-101", "mark": "D1", "why": "it is a cell of a table", "place": "1.0 in from the left, 2.0 in from the top", "counted": False, "track": "filed"},
            {"floor": "3rd floor", "sheet": "A-102", "mark": "W1", "why": "it is a legend entry", "counted": True, "track": "post_co"}]

    def got(only):
        wb = load_workbook(io.BytesIO(tx.write(tx.build([]), only=only, not_counted=rows)))
        if tx.NOT_COUNTED_SHEET not in wb.sheetnames:
            return wb.sheetnames, []
        return wb.sheetnames, [r[:6] for r in wb[tx.NOT_COUNTED_SHEET].iter_rows(min_row=5, values_only=True)]
    names, both = got(None)
    assert [r[3] for r in both] == ["D1", "W1"] and names[-1] == tx.details(tx.REFUSED_SHEET)
    assert both[0] == ("2nd floor", "A-101", "1.0 in from the left, 2.0 in from the top", "D1", "it is a cell of a table", "Not counted")
    assert both[1][5].endswith("counted")
    assert [r[3] for r in got("filed")[1]] == ["D1"] and [r[3] for r in got("latest")[1]] == ["W1"]
    assert tx.NOT_COUNTED_SHEET not in load_workbook(io.BytesIO(tx.write(tx.build([])))).sheetnames
