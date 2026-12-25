"""The circle of a pipe is a symbol. A pipe whose size is lettered is held against the concrete with its own outside diameter; one whose size is not
read is "check on site" as far out as the largest usual pipe of its kind reaches, never an engineer's place on that ground, and one line a member."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_clash as C                      # noqa: E402
from lib import plan_clash_concrete as X             # noqa: E402

PPI = 1.5
COL = [(0, 0), (24 * PPI, 0), (24 * PPI, 12 * PPI), (0, 12 * PPI)]
RES = {"residual_in": 1.9, "rule": "t"}


def row(d, size=None, system="sanitary", r_in=2.0, tag="S-1", x=12.0):
    """A row of the pipe reading: a tagged circle `r_in` in radius whose middle stands `d` in from the face of the column."""
    out = {"record_type": "stack", "footprint_arch": {"type": "circle", "x": x * PPI, "y": (12 + d) * PPI, "r": r_in * PPI}, "pipe_systems": [system], "tag_id": tag,
           "plumbing_sheet": "P-1", "registration": None}
    return dict(out, radius_kind="printed_size", printed_size=size) if size else out


def entry(*a, **k):
    t, = X._risers([row(*a, **k)], PPI)
    got = X.vertical_entry(t, COL, PPI, RES)
    if got is None:
        return None
    assert not X.out_of_reach(t, X.reach_of(t, PPI), (0, 0, 24 * PPI, 12 * PPI))            # the quick look never throws away what the measuring finds
    return "site" if got["within_tolerance"] else "engineer"


@pytest.mark.parametrize("r_in", [0.5, 1.0, 2.0])
@pytest.mark.parametrize("d", [0.3, 1.0, 2.1, 2.5, 3.0])
def test_a_pipe_of_unread_size_close_to_the_concrete_is_a_site_check_whatever_circle_is_drawn(d, r_in):
    assert entry(d, r_in=r_in) == "site"


@pytest.mark.parametrize("d, size, want", [(1.0, '6"', "engineer"), (2.1, '6"', "site"), (3.0, '6"', "site"), (4.0, '6"', None), (2.1, '2"', None), (1.0, '3/4"', None),
                                           (0.2, '4"', "engineer"), (1.0, '1-1/2"', None)])
def test_a_lettered_size_is_the_pipe_itself(d, size, want):
    assert entry(d, size) == want


def test_far_from_the_concrete_nothing_is_said_and_a_water_pipe_reaches_less_than_a_drain():
    assert entry(6.0) is None and entry(5.0) == "site" and entry(5.0, system="cold water") is None


def test_one_line_a_member_over_the_floors_and_the_sentence_says_what_was_not_read():
    items = []
    for fl in ("2", "3", "4"):
        ents = [dict(X.vertical_entry(t, COL, PPI, RES), what="riser", system="sanitary", tag="S-1") for t in X._risers([row(2.1), row(2.5, tag="S-2", x=5.0)], PPI)]
        geo = {"source": "riser", "element": "column", "whats": ["sanitary"], "c": (12.0, 20.0), "member_c": (18.0, 9.0), "n": 2, "kinds": ["sanitary"], "riser_pts": [(e["x"], e["y"]) for e in ents],
               "run_pts": [], "sides": None, "measures": ents}
        items.append({"id": f"r{fl}", "floor": fl, "status": "within_tolerance", "track": "filed", "a_sheet_no": f"A-10{fl}.00", "evidence": {}, "residual_in": 1.9, "_geo": geo})
    out, = X.merge_places(items, C.floors_words)
    said = " ".join(out["story"])
    assert out["status"] == "within_tolerance" and out["floors"] == ["2", "3", "4"]
    assert re.search(r"2\.1 in from the concrete", said) and "size could not be read" in said and X.SITE_TAIL in said


@pytest.mark.parametrize("off", [2.5, 60.0])
def test_a_pipe_near_the_concrete_still_misses_its_hole(off):
    """The site check at the column does not stand for the hole nobody drew: both are said."""
    from tests import test_clash_concrete_rules as B
    p = B.PPI if hasattr(B, "PPI") else 1.125
    col = B.struct("column", B.box(100, 100, 20, 20))
    near = B.stack(110, 120 + off * p, r=1.0 * p, tag="S-1")
    far = [B.stack(400 + 80 * k, 400, tag=f"S-{k + 2}") for k in range(4)]
    holes = [B.sleeve(400 + 80 * k, 400) for k in range(4)]
    res = B.run([col], [near, *far], holes)
    missing = [i for i in res["inconsistencies"] if i.get("difference") == "no_sleeve" and i.get("listed")]
    assert [i["tag_id"] for i in missing] == ["S-1"]
    assert bool(res["within_tolerance"]) == (off < 10) and not res["flags"]


def test_the_list_says_that_a_ceiling_pipe_is_compared_by_its_line():
    """A ceiling pipe has no size on the drawing: one that passes just beside a column is not listed, and the reader is told."""
    from lib import plan_clash_concrete as X
    limit = [e for e in X.CONCRETE_LIMITS if "ceiling" in e["what"]]
    assert limit and "not listed" in limit[0]["why"]
    said = str(X.plain_not_checked(limit))
    assert "compared by the line drawn for them" in said and "close beside a column or a wall is not listed" in said


@pytest.mark.parametrize("size, word", [(4, "A 4 in"), (6, "A 6 in"), (8, "An 8 in")])
def test_the_article_fits_the_size(size, word):
    from lib import plan_clash_concrete as X
    assert word in X.size_unread_words([{"centre_gap_in": 2.0, "usual_size_in": size}], 2.0)
