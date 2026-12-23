"""The words of the plan tools, in one place: the beta line, and how a number says where it came from.

frontend/src/utils/planWords.js holds the same words (a test keeps the two equal). Pure: no I/O."""
from __future__ import annotations

from typing import Sequence

#: on every screen and export of the plan tools while they are in beta. EMPTY IT TO REMOVE IT (and in planWords.js).
BETA_LINE = "Beta. Check these numbers against the drawings before you order or build."

LABELS = {
    "read": "Read from the drawings",
    "checkedBy": "Checked by {name}",
    "partlyChecked": "Read from the drawings, partly checked by {name}",
    "notFinished": "Not finished",
    "howWeKnow": "How we know",
    "takeoffTitle": "Takeoff: what the drawings show",
}


def names(who: Sequence[str]) -> str:
    who = list(who)
    return who[0] if len(who) == 1 else f"{', '.join(who[:-1])} and {who[-1]}"


def read_words(checked_by: Sequence[str] = (), part_checked_by: Sequence[str] = ()) -> str:
    """What a finished line says of itself: read by the app, or checked by a person (all of it, or part)."""
    if checked_by:
        return LABELS["checkedBy"].format(name=names(checked_by))
    if part_checked_by:
        return LABELS["partlyChecked"].format(name=names(part_checked_by))
    return LABELS["read"]


def not_finished(why: str) -> str:
    w = str(why or "").strip()
    for lead in ("No - ", "Not checked \u2013 ", "Not checked - ", "Not given \u2013 ", "Not given - "):
        if w.startswith(lead):
            w = w[len(lead):]
    return f"{LABELS['notFinished']}. {w[:1].upper()}{w[1:]}" if w else LABELS["notFinished"]
