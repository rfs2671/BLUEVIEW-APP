"""Guards the mutant runner found missing (tests/question_mutants.py). The lifecycle property test stopped seeing two of
them when the third review replaced "a no that clashes is a dead end" with "a no that clashes is a dispute": the code paths
those mutants break are now reached only by an old stored group or a place that drops out and comes back, which the random
walk no longer produces. Each is pinned directly here. Synthetic groups only."""
from datetime import datetime, timezone

from lib import plan_spot_questions as Q

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
KW = dict(user_id="u1", name="Maria", role="project_manager", now=NOW)


def _group(**kw):
    g = {"_id": "g1", "status": Q.READY, "tag": "D3", "track": "filed", "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN",
         "reader_version": Q.READER_VERSION, "read_symbols": [], "printed_n": 3,
         "spots": [{"id": "s1", "x": 300, "y": 300}, {"id": "s2", "x": 500, "y": 500}]}
    g.update(kw)
    return g


def test_a_no_for_a_place_that_drops_out_and_comes_back_is_carried_not_asked_fresh():
    g = Q.answer_spot(_group(), "s1", "no", **KW)
    gone = Q.refresh_group(g, _group(spots=[{"id": "s2", "x": 500, "y": 500}]))        # the place is no longer asked
    assert [s["id"] for s in gone["spots"]] == ["s2"] and gone["earlier_spots"][0]["answer"] == "no"
    back = Q.refresh_group(gone, _group())                                             # ... and is asked again later
    s1 = next(s for s in back["spots"] if s["id"] == "s1")
    assert s1["answer"] == "no" and s1["answered_by_name"] == "Maria", "an earlier no was asked fresh"


def test_a_flag_an_old_refusal_left_on_a_group_does_not_survive_a_rebuild():
    old = Q.answer_spot(_group(), "s1", "yes", **KW)
    old = Q.answer_spot(old, "s2", "yes", **KW)
    old = dict(old, status=Q.UNMATCHED, person_no_overruled=[{"x": 300, "y": 300}], unmatched_reason="old")
    new = Q.refresh_group(old, _group())
    assert new["status"] == Q.READY and "person_no_overruled" not in new, "a stale flag survived the rebuild"
    new = Q.answer_spot(new, Q.COMPLETE, "yes", **KW)
    assert Q.provenance(new), "a stale flag blanked a confirmed floor's 'confirmed by' line"


def test_a_symbol_in_another_shape_is_not_counted_by_the_questions_even_when_accounted():
    live = {"read": [], "unseated": [(300.0, 300.0), (500.0, 500.0)], "other": [], "accounted": [{"x": 100.0, "y": 100.0}]}
    item = {"kind": Q.KIND, "sheet": "A-101", "subject": "D3", "track": "filed", "detail": "x"}
    pg = {"file_id": "f", "file_hash": "h", "page_number": 1, "sheet_number": "A-101", "sheet_title": "1ST FLOOR PLAN"}
    g = Q.build_group("p", dict(item, detail="D3 on A-101 (filed set): 1 of 3 read; 2 printed with no symbol read"), pg,
                      "DOOR SCHEDULE", live, now=NOW)
    assert g["read_symbols"] == [], "an accounted (other-shape) symbol was handed to the count as a read tag"
