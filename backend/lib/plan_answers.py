"""THE REGISTRY OF PEOPLE'S ANSWERS. Every collection that stores what a person answered about the drawings is listed
here, once. server._takeoff_summary_fingerprint hashes every document of every one of them, so no stored answer can
leave a summary stale. A new plan collection must be named here or in tests/test_plan_answer_registry.py's list of
collections that hold no answer; the test fails otherwise. (plan_set_questions is hashed by the fingerprint on its own:
its answers shape the pages, with or without the people's takeoff answers.)"""
from __future__ import annotations

from typing import Any

from lib.plan_column_questions import COLLECTION as COLUMN_ANSWERS
from lib.plan_count_questions import COLLECTION as COUNT_ANSWERS
from lib.plan_deck_height import COLLECTION as DECK_HEIGHT_ANSWERS
from lib.plan_hatch_meaning import COLLECTION as HATCH_ANSWERS
from lib.plan_layer_questions import COLLECTION as LAYER_ANSWERS
from lib.plan_room_questions import COLLECTION as ROOM_ANSWERS
from lib.plan_sheet_check import COLLECTION as SHEET_CHECKS
from lib.plan_size_questions import COLLECTION as SIZE_ANSWERS
from lib.plan_spot_questions import COLLECTION as SPOT_ANSWERS
from lib.plan_wall_confirm import COLLECTION as WALL_ANSWERS
from lib.plan_width_questions import COLLECTION as WIDTH_ANSWERS

ANSWER_COLLECTIONS = (SPOT_ANSWERS, DECK_HEIGHT_ANSWERS, WALL_ANSWERS, COLUMN_ANSWERS, COUNT_ANSWERS, LAYER_ANSWERS,
                      HATCH_ANSWERS, SHEET_CHECKS, WIDTH_ANSWERS, SIZE_ANSWERS, ROOM_ANSWERS)

#: and every other place a person's word on the drawings is kept. Most of all these are found again by the SHEET'S NAME
#: (a question's id is made of it, or a line is matched by it), so a sheet cannot be given another name under them.
FOUND_BY_SHEET = ANSWER_COLLECTIONS + ("plan_set_questions", "plan_clash_answers", "plan_place_answers", "plan_sleeve_answers")
#: these hold a question before anybody answered it; a row of any other is an answer
_ASKED_FIRST = frozenset({SPOT_ANSWERS, SHEET_CHECKS, "plan_set_questions"})


def answered(collection: str, doc: Any) -> bool:
    """Whether a stored row holds a person's word."""
    if isinstance(doc, dict):
        return collection not in _ASKED_FIRST or any(
            (k == "answer" or str(k).startswith("answered")) and bool(v) or isinstance(v, (dict, list)) and answered(collection, v)
            for k, v in doc.items())
    return isinstance(doc, list) and any(answered(collection, v) for v in doc)
