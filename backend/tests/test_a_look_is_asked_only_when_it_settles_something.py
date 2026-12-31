"""\"Are all the door and window tags on this floor circled?\" is asked only where the app does not know the answer and a yes finishes
something the report says; and the tags the app can look for itself it looks for. Made-up drawings and rows only."""
import copy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
import test_review_1139b_sheet_checks as C  # noqa: E402
import test_review_1139b_tag_outlines as O  # noqa: E402
from lib import plan_openings as op  # noqa: E402


def _looks(w):
    return [q for q in w.questions() if q["kind"] in ("complete", "complete_group")]


def _world(**more):
    w = C.World(C._item(places=(), unlearned=(T.FAMILY,), reads=((100.0, 100.0, "D36"),)))
    for name in ("plan_records",):
        for r in w.db[name].docs:
            p = r.get("payload") or {}
            if p.get("kind") == "opening":
                p.update(more)
    return w


def test_a_look_that_finishes_the_floor_is_asked():
    w = _world()
    assert len(_looks(w)) == 1
    w.answer(_looks(w)[0], "all_marked")
    assert not any(ln.minimum for ln in w.lines())


def _checked_since(w):
    """the next reading learned the shape of the tags: the app checks the floor itself"""
    from lib import plan_sheet_check as sc
    item = C._item(places=(), reads=((100.0, 100.0, "D36"),))
    docs = w.db["plan_set_health"].docs
    docs[:] = [dict(h, **item) if h.get("kind") == sc.HEALTH else h for h in docs]
    w.db[sc.COLLECTION].docs[0] = sc.build(T.PID, item, w.page, w.doc(), now=T.NOW, company_id=T.CID)


def test_an_answer_stays_when_the_app_has_since_checked_the_floor_itself():
    w = _world()
    before = {ln.tag: ln.qty for ln in w.lines()}
    w.answer(_looks(w)[0], "all_marked")
    who = w.doc()["completeness"]["answered_by_name"]
    _checked_since(w)
    assert w.doc()["unlearned"] == [] and w.doc()["completeness"]["answered_by_name"] == who
    assert [q["answer"] for q in _looks(w)] == ["yes"]
    assert {ln.tag: ln.qty for ln in w.lines()} == before and not any(ln.minimum for ln in w.lines())
    # and one nobody answered is no question any more: nothing waits, and its counts are the plan's alone (exact needs a second drawing or a look)
    w = _world()
    _checked_since(w)
    from lib.plan_takeoff_export import ONE_DRAWING_CHECK
    assert _looks(w) == [] and w.lines() and all(ln.minimum and ONE_DRAWING_CHECK in ln.check for ln in w.lines())


def test_a_person_who_said_a_tag_is_missing_is_not_overruled():
    w = _world()
    w.answer(_looks(w)[0], "tag_missing")
    _checked_since(w)
    assert [q["answer"] for q in _looks(w)] == ["no"] and all(ln.minimum for ln in w.lines())


def test_tags_read_from_a_picture_are_known_to_be_only_some():
    w = _world(count_basis="tag_symbol_ocr")
    assert _looks(w) == []
    said = {ln.check for ln in w.lines()}
    assert said and all("the plan is a picture" in s and "waiting for an answer" not in s for s in said), said


def test_a_tag_that_no_schedule_lists_stands_there_without_a_circle():
    from lib import plan_sheet_check as sc
    unlisted = {"record_type": "set_health", "kind": sc.UNLISTED, "track": "filed", "sheet": "Q1", "label": "D99"}
    assert sc.known_short([unlisted]) == {("filed", "Q1")}
    for more in ({"proven": True}, {"unlisted_why": "4 on the plans, no tag outline read"}, {"kind": "a tag of another kind"}):
        assert sc.known_short([dict(unlisted, **more)]) == set(), more


def _row(sheet, mark, **px):
    px = dict({"open": bool(px.get("unlooked") or px.get("doubt")), "open_any": bool(px.get("unlooked_any") or px.get("doubt_any"))}, **px)
    return {"record_type": "glyph", "sheet_number": sheet, "label": mark, "payload": dict({"kind": "opening", "track": "filed"}, **px)}


def test_a_yes_that_finishes_nothing_is_not_asked():
    from lib import plan_sheet_check as sc
    q = {"group_id": sc.PREFIX + "1", "kind": "complete", "answer": None}
    docs = {q["group_id"]: {"track": "filed", "sheet_number": "Q1"}}
    ask = lambda q, rows, blocked=(): [x["group_id"] for x in sc.looks_worth_asking([q], docs, rows, blocked)]
    # the floor's count is open for this look alone, or its building total is
    assert ask(q, [_row("Q1", "D3", unlooked=True)]) and ask(q, [_row("Q1", "D3", unlooked=True, unlooked_any=True, doubt_any=1)])
    # something else on the floor holds it open too, and the total with it; or nothing on the floor is open
    assert not ask(q, [_row("Q1", "D3", unlooked=True, doubt=1, unlooked_any=True, doubt_any=1)]) and not ask(q, [_row("Q2", "D3", unlooked=True)])
    # the building total waits for other questions a person can answer too (a tag to look at on another floor): still worth it
    item = {"record_type": "set_health", "kind": sc.HEALTH, "track": "filed", "sheet": "Q1", "unlooked": True,
            "unlearned": ["DOOR SCHEDULE"], "marks": {"D3": "DOOR SCHEDULE"}}
    assert ask(q, [item, _row("Q2", "D3", open_any=True)])
    # not where some of its tags were read from a picture: its total is "at least" whatever anybody answers
    assert not ask(q, [item, _row("Q2", "D3", open_any=True), _row("Q3", "D3", open_any=True, count_basis=sc.OCR_BASIS)])
    # one that was answered stays, to be seen and changed; and a question of another kind is not touched
    assert ask(dict(q, answer="yes"), []) and ask(dict(q, kind="spot"), [])


def test_of_floors_asked_together_only_those_worth_it_are_left():
    from lib import plan_sheet_check as sc
    ones = [{"group_id": f"{sc.PREFIX}{i}", "kind": "complete", "answer": None} for i in (1, 2, 3)]
    docs = {q["group_id"]: {"track": "filed", "sheet_number": f"Q{i}"} for i, q in enumerate(ones, 1)}
    both = {"group_id": ones[0]["group_id"], "kind": "complete_group", "answer": None, "singles": ones}
    rows = [_row(f"Q{i}", "D3", unlooked=True) for i in (1, 2, 3)]
    assert sc.looks_worth_asking([both], docs, rows) == [both]
    assert sc.looks_worth_asking([both], docs, rows[1:]) == ones[1:]


# ── the tags the app looks for itself ──
def _sheet(kind, mark, n, scale, extra=(), x0=100):
    ws, dr, reads = [], [], []
    for i in range(n):
        cx = x0 + 80 * i
        ws.append(O.mark_word(mark, cx, 100))
        dr.append(O.outline(kind, cx, 100, scale=scale))
        reads.append({"x": cx, "y": 100})
    return ws, dr + list(extra), {mark: {"read_at": reads}}


def _strokes(shape):
    """the same outline drawn stroke by stroke, each a path of its own"""
    out = []
    for _l, a, b in shape["items"]:
        out.append({"layer": shape["layer"], "colour": shape["colour"], "items": [("l", a, b)],
                    "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))})
    return out


def _checks(*sheets):
    return op.sheet_checks([(f"Q{i}", "1", O.page(ws, dr), {"census": census, "legend": []}) for i, (ws, dr, census) in enumerate(sheets)], C.FAMS, "filed")[0]


def _large(kind="pill", extra=1):
    ws, dr, census = _sheet(kind, "D3", 4, 1.4)
    return ws, [s for o in dr + [O.outline(kind, 400 + 80 * i, 300, scale=1.4) for i in range(extra)] for s in _strokes(o)], census


def test_tags_drawn_larger_stroke_by_stroke_are_looked_for():
    items = _checks(_large(), _large(extra=0))
    assert [i["unlearned"] for i in items] == [[], []]
    assert [i["alone"] for i in items] == [["DOOR SCHEDULE"]] * 2           # (that every one holds a tag is only the plans' own word)
    assert [i["alone"] for i in _checks(_sheet("pill", "D3", 4, 1.0))] == [[]]
    assert [[(round(p["x"]), round(p["y"])) for p in i["places"]] for i in items] == [[(400, 300)], []]


def test_a_schedule_of_one_tag_in_the_shape_of_another_schedules_tags():
    windows, one = _sheet("hex", "W1", 4, 1.0), _sheet("hex", "D3", 1, 1.0, extra=[O.outline("hex", 400, 300)])
    items = _checks(windows, one)
    assert [i["unlearned"] for i in items] == [[], []] and [len(i["places"]) for i in items] == [0, 1]
    assert [i["alone"] for i in items] == [["DOOR SCHEDULE"]] * 2
    for other in ("rect", "pill", "circle"):                        # in a shape of its own: not known, and the look stays
        assert _checks(windows, _sheet(other, "D3", 1, 1.0))[1]["unlearned"] == ["DOOR SCHEDULE"], other


def _printed(word, kind="pill", x=400, y=300, tag=None):
    ws, dr, census = _sheet(kind, "D3", 4, 1.0, extra=[tag or O.outline(kind, x, y)])
    words = [word] if isinstance(word, str) else word
    said = {}
    pg = O.page(ws + [O.mark_word(w, x + 4 * i, y) for i, w in enumerate(words)], dr)
    items, _ = op.sheet_checks([("Q1", "1", pg, {"census": census, "legend": []})], C.FAMS, "filed", None, None, said)
    return [(p["words"]) for p in items[0]["places"]], {m: t["proven"] for m, t in said.get("Q1", {}).items()}, items[0]


def test_a_tag_that_prints_a_mark_no_schedule_lists_is_named_and_not_asked_about_place_by_place():
    asked, named, item = _printed("C01")
    assert (asked, named) == ([], {"C01": 0}) and item["unlearned"] == [] and "no readable tag" not in item["detail"]
    assert item["named_at"] == [[400.0, 300.0]] and _printed("DOE")[2]["named_at"] == []


def test_what_a_person_has_to_look_at_is_still_asked():
    for word, kind in (("DOE", "pill"), (["C01", "EXIST"], "pill"), ("XD3", "pill"), ("C01", "rect"), ("C01", "circle")):
        asked, named, _item = _printed(word, kind)
        assert len(asked) == 1 and named == {}, (word, kind)


def _unlisted(**more):
    from lib import plan_openings as op
    return dict({"record_type": "set_health", "kind": "plan_tag_not_in_schedule", "sheet": "A-101.00", "subject": "C01", "track": "filed",
                 op.FOUND_BY_SHAPE: True, "detail": "x", "family": "DOOR SCHEDULE", "is_it_a_door": True, "unlisted_why": None, "held": {"count": 2, "size": None, "basis": "b", "places": [
                     {"x": 10.0, "y": 10.0, "box": [1, 1, 20, 20]}, {"x": 90.0, "y": 10.0, "box": [80, 1, 100, 20]}]}}, **more)


def test_it_has_its_own_row_and_a_row_that_was_not_read_is_never_called_missing():
    from lib import plan_openings as op
    w = _world()
    pages = [{"sheet_number": "A-900"}]
    fams = {"DOOR SCHEDULE": {"kind": "door", "sheet": "A-900", "tags": ["D1"]}}
    for printed, unread in ((["D1", "D2"], False), (["D1", "C01"], True)):
        h = [_unlisted()]
        op.on_its_schedule(h, fams, pages, lambda p: O.page([O.mark_word(t, 50 + 60 * i, 50) for i, t in enumerate(printed)], []))
        docs = w.db["plan_set_health"].docs
        docs[:] = [d for d in docs if d.get("subject") != "C01"] + [dict(x, project_id=T.PID) for x in h]
        mine = [ln for ln in w.lines() if str(ln.tag).startswith("C01")]
        # (counted by nobody but a person: test_a_mark_in_a_door_tags_outline_is_a_door_only_when_proven)
        assert mine == [] and bool(h[0].get("row_not_read")) == unread and bool(h[0].get("is_it_a_door")) != unread
        assert ("that was not read may list it" in h[0]["detail"]) == unread and ("no door schedule lists it" in h[0]["detail"]) != unread
    h = [_unlisted()]
    op.on_its_schedule(h, fams, pages, lambda p: 1 / 0)
    assert "held" not in h[0] and "is_it_a_door" not in h[0] and "may list it" in h[0]["detail"]


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
