"""NOTHING IS SHORT WITHOUT SAYING SO. A figure below the truth is "at least" on every row of that mark, before and after
every answer and after the sheet is read again; an excused place is never on one fact; a person's answers stay; a set is
asked at most three questions. Synthetic drawings only."""
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
import test_review_1139c_lookalikes as T  # noqa: E402
from test_review_1136c_schedule_regions import word  # noqa: E402
from test_review_1136e_layered_census import TAGL  # noqa: E402

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
PAGE = {"file_id": "f", "file_hash": "h", "page_number": 1, "sheet_title": "FLOOR PLAN", "sheet_number": "A-100"}


def _sig(doc):
    return getattr(sc, "signature", lambda d: None)(doc)


def _broken(cx, cy):
    """a tag outline with one side cut away by another line: not the family's shape any more"""
    pts = [(cx - 12, cy - 8), (cx + 12, cy - 8), (cx + 12, cy + 8), (cx - 12, cy + 8)]
    return {"layer": TAGL, "items": [("l", pts[i], pts[i + 1]) for i in range(3)],
            "rect": (cx - 12, cy - 8, cx + 12, cy + 8), "colour": (0, 0, 0)}


def _beside_words(cx, cy):
    return [word("SEE", cx - 26, cy - 2.5, cx - 8, cy + 2.5), word("TYP.", cx + 8, cy - 2.5, cx + 30, cy + 2.5)]


def _among_figures(cx, cy):
    return [word("3'-0\"", cx + 40, cy - 2.5, cx + 55, cy + 2.5), word("7'-0\"", cx + 90, cy - 2.5, cx + 105, cy + 2.5),
            word("12", cx - 4, cy + 25, cx + 8, cy + 30), word("3'-0\"", cx + 40, cy + 25, cx + 55, cy + 30),
            word("7'-0\"", cx + 90, cy + 25, cx + 105, cy + 30)]


@pytest.mark.parametrize("kind", T.KINDS)
@pytest.mark.parametrize("words", [_beside_words, _among_figures])
@pytest.mark.parametrize("outline", [True, False])
def test_a_real_tag_beside_words_or_among_figures_is_never_excused(kind, words, outline):
    ws, dr, _at = T.real(kind)
    w = [word("D3", T.X - 4, T.Y - 2.5, T.X + 4, T.Y + 2.5)] + words(T.X, T.Y)
    d = ([_broken(T.X, T.Y)] if outline else []) + [T.door(T.X, T.Y)]
    counted, open_, excused, _res = T.run([(ws + w, dr + d)])
    assert not excused["A-100"], excused
    assert counted["A-100"]["D3"] >= 5 or open_["A-100"] == {"D3"}, (counted, open_)


# ── the sheet's check ────────────────────────────────────────────────────────────────────────────────────────────────

def _rows(marks):
    return [{"record_type": "glyph", "label": m, "sheet_number": "A-100", "payload": {"kind": "opening", "track": "filed", "label_at": [x, y]}}
            for m, x, y in marks]


def _applied(rows, item, doc):
    return sc.mark_open(sc.apply(rows + [dict(item, record_type="set_health")], [doc] if doc else [], {("h", 1): PAGE}))


def _short_is_said(out, truth):
    for mark, n in truth.items():
        mine = [r for r in out if r.get("record_type") == "glyph" and r.get("label") == mark]
        if len(mine) < n:
            assert mine and all(r["payload"].get("open") or r["payload"].get("open_any") for r in mine), (mark, len(mine), n)


def _item(places=(), reads=(("D3", 100, 100),), unlearned=("DOOR SCHEDULE",), covered=(), excused=()):
    return sc.health_item("A-100", "filed", "FLOOR PLAN", [dict(x=x, y=y, families=["DOOR SCHEDULE"], words=[], plain=False) for x, y in places],
                          [dict(x=x, y=y, mark=m, noun="door") for m, x, y in reads], {"D3": "DOOR SCHEDULE"}, list(unlearned), {},
                          [], covered=[dict(x=x, y=y, mark=m, family="DOOR SCHEDULE") for m, x, y in covered], excused=list(excused))


def test_an_unlearned_shape_keeps_the_marks_open_until_a_person_says_every_one_has_a_circle():
    item = _item()
    doc = sc.build("p", item, PAGE, None, now=NOW)
    rows = _rows([("D3", 100, 100)])
    for answer, open_ in ((None, True), (psq.NO, True), (psq.NOT_SURE, True), (psq.YES, False)):
        d = dict(doc, completeness=answer and {"answer": answer, "tags": _sig(doc)})
        out = _applied(rows, item, d)
        assert bool(out[0]["payload"].get("open")) is open_, answer
    # read before any check was built: open too
    assert _applied(rows, item, None)[0]["payload"].get("open")


def test_a_check_made_from_another_reading_hides_nothing():
    doc = sc.build("p", _item(unlearned=()), PAGE, None, now=NOW)
    new = _item(places=[(500, 500)], unlearned=())
    out = _applied(_rows([("D3", 100, 100)]), new, doc)
    assert out[0]["payload"].get("open")
    assert sc.stale(doc, new) and not sc.stale(sc.build("p", new, PAGE, doc, now=NOW), new)


def test_a_persons_no_and_a_floor_yes_after_the_sheet_is_read_again():
    item = _item(covered=[("D3", 300, 100)], reads=[("D3", 100, 100), ("D3", 300, 100)])
    doc = sc.build("p", item, PAGE, None, now=NOW)
    place = next(p for p in doc["places"] if p["x"] == 300)
    place.update(answer=psq.NO, answered_at="t")
    doc["completeness"] = {"answer": psq.YES, "answered_at": "t", "tags": _sig(doc)}
    assert sc.floor_answer(doc) == psq.YES
    again = _item(reads=[("D3", 900, 900)])                       # read again: one tag fewer, the other not covered
    d2 = sc.build("p", again, PAGE, doc, now=NOW)
    assert [p["answer"] for p in d2["places"] if p["x"] == 300] == [psq.NO]
    assert sc.floor_answer(d2) is None and sc.floor_questions([d2], [])[0]["answer"] is None
    assert _applied(_rows([("D3", 900, 900)]), again, d2)[0]["payload"].get("open")
    # the same reading again keeps the yes
    same = sc.build("p", item, PAGE, doc, now=NOW)
    assert sc.floor_answer(same) == psq.YES


def test_a_place_a_person_named_and_the_app_then_reads_is_counted_once():
    item = _item(places=[(500, 500)], unlearned=())
    doc = sc.build("p", item, PAGE, None, now=NOW)
    doc["places"][0].update(answer=psq.YES, mark="D3", answered_at="t")
    again = _item(reads=[("D3", 100, 100), ("D3", 500, 500)], unlearned=())
    d2 = sc.build("p", again, PAGE, doc, now=NOW)
    out = _applied(_rows([("D3", 100, 100), ("D3", 500, 500)]), again, d2)
    assert len([r for r in out if r.get("record_type") == "glyph"]) == 2


@pytest.mark.parametrize("seed", range(60))
def test_any_sheet_below_the_truth_says_at_least_before_and_after_every_answer_and_a_re_read(seed):
    """the truth is known: tags read, tags the reader missed (each a doubtful place while its outline is seen, else only the
    unlearned shape speaks for it) and look-alikes that are not tags"""
    rnd = random.Random(seed)
    read = [("D3", 100 + 60 * i, 100) for i in range(rnd.randint(1, 4))]
    missed = [(100 + 60 * i, 300) for i in range(rnd.randint(0, 3))]
    unlearned = bool(rnd.randint(0, 1))
    seen = [m for m in missed if not unlearned or rnd.randint(0, 1)]
    fakes = [(100 + 60 * i, 500) for i in range(rnd.randint(0, 2))]
    truth = {"D3": len(read) + len(seen if not unlearned else missed)}
    item = _item(places=seen + fakes, reads=read, unlearned=("DOOR SCHEDULE",) if unlearned else ())
    rows = _rows(read)
    _short_is_said(_applied(rows, item, None), truth)
    doc = sc.build("p", item, PAGE, None, now=NOW)
    for p in rnd.sample(doc["places"], len(doc["places"])):
        p.update(answered_at="t", **rnd.choice([{"answer": psq.YES, "mark": "D3"}, {"answer": psq.NOT_SURE}]
                                               if (p["x"], p["y"]) in seen else [{"answer": psq.NO}, {"answer": psq.NOT_SURE}]))
        _short_is_said(_applied(rows, item, doc), truth)
    # the floor look, answered truthfully (a yes only when every tag is circled) or left
    every = len(read) + sum(1 for p in doc["places"] if p.get("answer") == psq.YES) >= truth["D3"]
    doc["completeness"] = {"answer": rnd.choice([psq.YES, psq.NOT_SURE] if every else [psq.NO, psq.NOT_SURE]), "tags": _sig(doc)}
    _short_is_said(_applied(rows, item, doc), truth)
    # read again: one tag fewer than before, and a new doubtful place where it was
    if len(read) > 1:
        gone = read[-1]
        again = _item(places=seen + fakes + [(gone[1], gone[2])], reads=read[:-1], unlearned=item["unlearned"])
        rows2 = _rows(read[:-1])
        _short_is_said(_applied(rows2, again, doc), truth)                      # before the check is built again
        _short_is_said(_applied(rows2, again, sc.build("p", again, PAGE, doc, now=NOW)), truth)


def test_what_is_excused_is_listed_even_before_any_check_is_built():
    item = _item(unlearned=(), excused=[dict(x=72, y=144, mark="D3", family="DOOR SCHEDULE", why="it is a legend entry", kind="legend")])
    (r,) = sc.left_out([], [item])
    assert (r["sheet"], r["mark"], r["why"], r["place"]) == ("A-100", "D3", "it is a legend entry", "1.0 in from the left, 2.0 in from the top")
    doc = sc.build("p", item, PAGE, None, now=NOW)
    assert len(sc.left_out([doc], [item])) == 1


# ── at most three questions a set ────────────────────────────────────────────────────────────────────────────────────

def _docs(n_sheets, places):
    out = []
    for i in range(n_sheets):
        sheet = f"A-10{i}"
        item = dict(_item(places=[(100 + 40 * k, 100) for k in range(places)], unlearned=("DOOR SCHEDULE",)), sheet=sheet)
        out.append(sc.build("p", item, dict(PAGE, sheet_number=sheet, sheet_title=f"{i + 2}ND FLOOR PLAN"), None, now=NOW))
    return out


@pytest.mark.parametrize("seed", range(20))
def test_a_set_is_asked_at_most_three_questions_ever(seed):
    rnd = random.Random(seed)
    docs = _docs(rnd.randint(1, 5), rnd.randint(0, 3))
    chosen: dict = {}
    asked = set()
    for _turn in range(40):
        qs = sc.one_floor_question(sc.questions(docs) + sc.floor_questions(docs, []), lambda g: "filed")
        assert sum(q["kind"] in ("complete", "complete_group") and q.get("answer") not in (psq.YES, psq.NO) for q in qs) <= 1
        shown, chosen, left = sc.within_cap(qs, chosen, lambda g: "filed")
        assert sum(q.get("answer") not in (psq.YES, psq.NO) for q in shown) <= 3 and len(chosen.get("filed", [])) <= 3
        assert len(shown) + len(left) == len(qs)
        if not shown:
            break
        q = shown[0]
        asked.add(q["group_id"])
        for m in q.get("members") or [q]:
            d = next(d for d in docs if d["_id"] == m["group_id"])
            if m["spot_id"] == psq.COMPLETE:
                d["completeness"] = {"answer": psq.YES, "tags": _sig(d)}
            else:
                next(p for p in d["places"] if p["id"] == m["spot_id"]).update(answer=psq.NO, answered_at="t")
    assert len(asked) <= 3                            # the number itself: three


# ── the set's own tag legend is the second fact (a wall tag that carries a window's mark) ──────────────────────────────

def _legend_row(kind_word, shape):
    x, y = 700.0, 800.0
    ws, dr = T.tag("D3", x, y, shape)
    ws += [word(kind_word, x + 24, y - 2.5, x + 48, y + 2.5), word("TAG", x + 52, y - 2.5, x + 66, y + 2.5)]
    return ws, dr


@pytest.mark.parametrize("kind", T.KINDS)
@pytest.mark.parametrize("says,excused_", [("WALL", True), ("DOOR", False), (None, False)])
def test_a_shape_the_legend_names_as_another_tag_needs_no_question(kind, says, excused_):
    ws, dr, _at = T.real(kind)
    w, d = T.tag("D3", T.X, T.Y, T.OTHER[kind])
    d = [dict(d[0], layer="XR FLOOR PLANS|A-WALL-PATT"), T.door(T.X, T.Y)]     # not on the tag layer, at a door: only the legend can prove it
    if says:
        lw, ld = _legend_row(says, T.OTHER[kind])
        w, d = w + lw, d + ld
    counted, open_, excused, _res = T.run([(ws + w, dr + d)])
    assert counted["A-100"]["D3"] >= 4
    here = [e for e in excused["A-100"] if abs(e["y"] - T.Y) < 2]
    assert bool(here) is excused_, (excused, open_)
    if excused_:
        assert "legend shows this shape as a wall tag" in here[0]["excused"] and not open_["A-100"]
    else:
        assert open_["A-100"] == {"D3"} or counted["A-100"]["D3"] == 5


def test_a_legend_sample_drawn_smaller_with_a_leader_is_still_read():
    from lib import plan_lookalikes as la
    x, y, r = 100.0, 100.0, 7.5
    pts = [(x, y - r), (x - r, y), (x, y + r), (x + r, y)]
    lines = [(pts[0], pts[1]), (pts[1], pts[2]), (pts[2], pts[3]), (pts[3], pts[0]), (pts[3], (x + r + 7, y))]
    sample = {"layer": "A-Text", "items": [("l", a, b) for a, b in lines], "rect": (x - r, y - r, x + r + 7, y + r), "colour": (0, 0, 0)}
    words = [word("D3", x - 5, y - 4, x + 5, y + 4), word("WALL", x + 24, y - 2.5, x + 48, y + 2.5), word("TAG", x + 52, y - 2.5, x + 66, y + 2.5)]
    (t,) = la.legend_tags(T.page(words, [sample]))
    big = [(200.0, 186.0), (186.0, 200.0), (200.0, 214.0), (214.0, 200.0)]                # the plan's diamonds, a size up
    plan = op._outline_of({"layer": "x", "items": [("l", big[i], big[(i + 1) % 4]) for i in range(4)], "rect": (186, 186, 214, 214)})
    assert t["kind"] == "WALL" and la.another_kind(plan, [t]) is None            # twice the size is another thing
    mid = [(200.0, 190.0), (190.0, 200.0), (200.0, 210.0), (210.0, 200.0)]
    plan = op._outline_of({"layer": "x", "items": [("l", mid[i], mid[(i + 1) % 4]) for i in range(4)], "rect": (190, 190, 210, 210)})
    assert la.another_kind(plan, [t]) == "WALL"


@pytest.mark.parametrize("kind", T.KINDS)
def test_a_printed_mark_alone_with_nothing_round_it_is_asked(kind):
    """no words on its line, no table, no outline, no door: nothing proves it is not a tag"""
    ws, dr, _at = T.real(kind)
    counted, open_, excused, _res = T.run([(ws + [word("D3", T.X - 4, T.Y - 2.5, T.X + 4, T.Y + 2.5)], dr)])
    assert not excused["A-100"] and open_["A-100"] == {"D3"} and counted["A-100"]["D3"] == 4
