"""Pressing "Not sure" on a group question stores "not sure" on every place; the list read again must show that group as
NOT SURE (like a single place), so the screen moves on to the other unanswered questions instead of offering the same
group again (Codex review of #1136). Synthetic fixtures only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_questions_ask_once as T  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402


def _unsure(gs, i):
    g = gs[i]
    for sp in g["spots"]:
        gs[i] = g = Q.answer_spot(g, sp["id"], "not_sure", user_id="u", name="Maria", role="pm", now=T.NOW)
    return gs


def test_a_group_answered_not_sure_comes_back_as_not_sure():
    gs = _unsure(_unsure([T._group(3), T._group(4), T._group(5)], 0), 1)
    gs = _unsure(gs, 2)
    ordered, batch = T._ordered(gs)
    groups = [q for q in Q.questions_for(ordered, in_batch=batch) if q["kind"] == "spot_group"]
    assert groups and all(q["answer"] == "not_sure" for q in groups), [q["answer"] for q in groups]


def test_a_group_with_a_place_still_open_is_not_marked_not_sure():
    gs = [T._group(3), T._group(4), T._group(5)]
    for i in (0, 1):
        _unsure(gs, i)
    ordered, batch = T._ordered(gs)
    groups = [q for q in Q.questions_for(ordered, in_batch=batch) if q["kind"] == "spot_group"]
    assert groups and all(q["answer"] is None for q in groups), [q["answer"] for q in groups]
