"""Doors with no printed width are asked once per width per set, and only an answer of yes changes a count."""
import importlib


def wq():
    return importlib.import_module("lib.plan_width_questions")


def _item(sheet, w, k, n=1, x=0, counted=False):
    base = {"class": "untagged", "kind_of": "door", "sheet": sheet, "track": "filed", "count": k,
            "places": [[x + i * 50.0, 10.0, x + i * 50.0 + 40, 30.0] for i in range(k)], "detail": "d"}
    if counted:
        return dict(base, subject=f'{w}" doors', counted=True, width_in=w)
    return dict(base, subject=f'about {w}" doors, from the drawing', counted=False, confirm_width_in=w, leaves=n)


ITEMS = [_item("A-101", 36, 3), _item("A-102", 36, 2, x=500), _item("A-101", 30, 1), _item("A-101", 36, 4, counted=True),
         _item("A-102", 18, 2, n=2)]


def _answer(q, answer="yes"):
    return {q["group_id"]: {"answer": answer, "shown": q["shown"], "answered_by_name": "R", "answered_at": "2026-12-23"}}


def test_one_question_a_width_and_leaf_count_over_all_sheets():
    qs = wq().questions("p", ITEMS)
    assert sorted((q["count"], q["floor"]) for q in qs) == [(1, "A-101"), (2, "A-102"), (5, "A-101, A-102")]
    assert all(q["kind"] == "spot" and q["spot_id"] == q["group_id"] for q in qs)
    assert all(q["verdicts"] and q["places"] and q["buttons"]["yes"] for q in qs)


def test_yes_counts_them_into_their_width_and_nothing_else_does():
    q = next(q for q in wq().questions("p", ITEMS) if q["count"] == 5)
    for answer in ("no", "not_sure"):
        assert wq().apply("p", ITEMS, _answer(q, answer)) == ITEMS
    got = wq().apply("p", ITEMS, _answer(q))
    counted = {(i["sheet"], i["subject"]): i["count"] for i in got if i["counted"]}
    assert counted == {("A-101", '36" doors'): 7, ("A-102", '36" doors'): 2}
    assert sum(i["count"] for i in got) == sum(i["count"] for i in ITEMS)
    assert not [x for x in wq().questions("p", ITEMS, _answer(q)) if x["group_id"] == q["group_id"]]


def test_an_answer_does_not_cover_a_door_it_was_not_shown():
    q = next(q for q in wq().questions("p", ITEMS) if q["count"] == 5)
    more = ITEMS + [_item("A-103", 36, 1, x=900)]
    assert wq().apply("p", more, _answer(q)) == more
    assert [x for x in wq().questions("p", more, _answer(q)) if x["group_id"] == q["group_id"]]


def test_two_leaves_in_one_opening_are_said_as_a_pair():
    says = lambda k, n: wq()._adds([_item("A-101", 18, k, n=n)], k)          # noqa: E731
    assert says(33, 2) == "A Yes adds 33 pairs of doors to the takeoff." and says(1, 2) == "A Yes adds 1 pair of doors to the takeoff."
    assert says(33, 1) == "A Yes adds 33 doors to the takeoff." and says(1, 1) == "A Yes adds 1 door to the takeoff."


def test_nothing_waiting_asks_nothing():
    assert wq().questions("p", [_item("A-101", 36, 4, counted=True)]) == []


def test_at_most_three_questions_a_set_and_an_answer_brings_up_no_other():
    items = [_item("A-101", w, k, x=100 * w) for w, k in ((36, 5), (30, 4), (24, 3), (18, 2), (28, 1))]
    qs = wq().questions("p", items)
    assert [(q["tag"], q["count"]) for q in qs] == [('36"', 5), ('30"', 4), ('24"', 3)]
    left = wq().questions("p", items, _answer(qs[0]))
    assert [q["tag"] for q in left] == ['30"', '24"']
    got = wq().apply("p", items, _answer(qs[0]))
    assert [i["subject"] for i in got if not i["counted"]][-2:] == ['about 18" doors, from the drawing',
                                                                    'about 28" doors, from the drawing']


def _asks(w, n=1, sets=None):
    return wq().every("p", [_item("A-101", w, 2, n=n)], None, sets)[0]["question"]


def test_a_width_is_said_with_the_right_word_before_it():
    an = [w for w in range(6, 121) if _asks(w).startswith("Is this an ")]
    assert an == [8, 11, 18, *range(80, 90)]
    assert _asks(18) == 'Is this an 18" door?' and _asks(30) == 'Is this a 30" door?' and _asks(18, 2) == 'Is this a pair of 18" doors?'
    assert _asks(8, 1, {"filed": "filed", "late": "late"}).startswith('Is this an 8" door (')
    from lib.plan_spot_questions import article
    assert [article(t) for t in ("18", '18"', "8", "80", "11", "110", "181", "118", "F1", "D36")] == ["an", "an", "an", "an", "an", "a", "a", "a", "an", "a"]


def _taken_off(items):
    """how many doors with no tag the takeoff counts"""
    from lib import plan_takeoff_export as export
    out = export.build([dict(i, kind="tags_counted_from_plans", record_type="set_health") for i in items])
    return sum(int(ln.qty or 0) for ln in out.lines if ln.item == "Doors with no tag, by width")


def test_the_question_says_what_a_yes_adds_and_the_takeoff_adds_just_that():
    on = {"A-101": ["3"], "A-102": ["4", "5", "6"], "A-103": ["cellar", "1"]}
    items = [dict(_item(s, 18, k, x=i * 900), levels=on[s], floor=f"plan {s}") for i, (s, k) in enumerate((("A-101", 5), ("A-102", 4), ("A-103", 2)))]
    q, = wq().every("p", items)
    assert q["count"] == 11 and q["finishes"] == ("A Yes adds 19 doors to the takeoff: 11 are drawn, and a plan that stands for several floors "
                                                  "counts on each of them.")
    assert _taken_off(items) == 0 and _taken_off(wq().apply("p", items, _answer(q))) == 19
    assert wq().every("p", items[:1])[0]["finishes"] == "A Yes adds 5 doors to the takeoff."
    assert wq().every("p", [dict(_item("A-101", 18, 1), levels=["3"])])[0]["finishes"] == "A Yes adds 1 door to the takeoff."


def test_doors_on_a_sheet_whose_floor_is_not_read_are_not_asked_about():
    """a Yes would change no number of the takeoff: they stay named, and nobody is asked"""
    lost, known = dict(_item("A-109", 18, 3), levels=[], floor=""), dict(_item("A-101", 18, 2), levels=["3"])
    assert wq().every("p", [lost]) == []
    q, = wq().every("p", [lost, known])
    assert q["count"] == 2 and q["floor"] == "A-101" and q["finishes"] == "A Yes adds 2 doors to the takeoff."
    assert _taken_off([dict(lost, counted=True, subject='18" doors', width_in=18)]) == 0          # (this is why)
    from lib import plan_plan_tags as ppt
    said = dict(lost, detail='3 doors have no tag and are not in this count: no width is printed; drawn about 18" from the drawing (one answer settles all 3)')
    assert "one answer" not in ppt._on_each(said, [])["detail"] and "is not asked" in ppt._on_each(said, [])["detail"]
    assert "one answer settles all 3" in ppt._on_each(said, ["3"])["detail"]
