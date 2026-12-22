"""FOURTH independent review of #1139: the text-layer word rule must not count a schedule, and one mark is one shape.

  r3   a door schedule printed plainly on a plan sheet (head DOOR / TAG, rows S36 / E36 / B36, a size beside each) was counted
       by the word rule as a door; its rows are the schedule reader's (a proven region) or, with no title and no grid, a column
       of distinct marks that reads like a schedule - never a tag by its word
  r10  two places of one mark drawn in two shapes (a pill and a diamond): not one kind of tag, so refused
Synthetic drawings only (the repo is public). Written to FAIL on b929d007."""
import sys
from pathlib import Path
from unittest import mock

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_tag_symbols as pts  # noqa: E402
import test_covered_tags_proof as T  # noqa: E402
import test_unlisted_tag_from_the_text_layer as UT  # noqa: E402


def _sheet(head, title):
    ws = [("S", 97, 101, 103, 106, "btt"), ("36", 97, 92, 103, 100, "btt")]
    d = T.pill(100, 100)
    X, Y = 380, 200
    if title:
        ws += [("DOOR", X, Y - 30, X + 24, Y - 24, "ltr"), ("SCHEDULE", X + 28, Y - 30, X + 70, Y - 24, "ltr")]
    ws += [(head, X, Y, X + 24, Y + 6, "ltr"), ("SIZE", X + 40, Y, X + 60, Y + 6, "ltr"), ("FINISH", X + 100, Y, X + 130, Y + 6, "ltr")]
    for i, mk in enumerate(["E36", "S36", "B36"]):
        ry = Y + 20 * (i + 1)
        ws += [(mk, X, ry, X + 14, ry + 6, "ltr"), ('36"', X + 40, ry, X + 52, ry + 6, "ltr"), ("x", X + 54, ry, X + 58, ry + 6, "ltr"),
               ('84"', X + 60, ry, X + 72, ry + 6, "ltr"), ("PT", X + 100, ry, X + 110, ry + 6, "ltr")]
    return T.FakePage(d, ws)


@pytest.mark.parametrize("head,title", [("DOOR", True), ("DOOR", False), ("TAG", True), ("TAG", False), ("KEY", False)])
def test_r3_a_door_schedule_printed_on_the_plan_sheet_is_not_counted_as_a_door(head, title):
    got = T._run(_sheet(head, title))
    counted = len(got["records"]["DOOR SCHEDULE"])
    refused = {c["tag"] for c in got["count_refused"]}
    assert counted == 1 or "S36" in refused, (counted, refused)
    assert counted != 2, "the schedule's own S36 row was counted as a second door"


def test_r10_two_places_of_one_mark_in_two_shapes_are_refused():
    P1, P2 = UT.T.PLACE, (UT.T.PLACE[0] + 200, UT.T.PLACE[1])

    def ws_at(p):
        ws = UT.T.words(*p, size=(18, 84))
        return [("18" if w[0] == "36" else w[0],) + tuple(w[1:]) for w in ws]
    syms = [UT._sym(), dict(UT._sym(), x=P2[0], y=P2[1], box=(P2[0] - 8, P2[1] - 8, P2[0] + 8, P2[1] + 8), shape="diamond")]
    with mock.patch.object(pts, "printed_places", return_value={"S18": [P1, P2]}), \
            mock.patch.object(UT.U.pcov, "page_ppi", return_value=UT.T.PPI):
        page, _ = UT.T.scene(visible=True, door=False)
        r = UT.U.prove_page(page, syms, ["S18"], {"S36": (36.0, 84.0)}, boxes=ws_at(P1) + ws_at(P2), cover_of=None)["S18"]
    assert r["why"] and "shape" in r["why"], r
