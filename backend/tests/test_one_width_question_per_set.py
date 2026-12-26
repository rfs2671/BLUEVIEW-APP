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
