"""An apartment's own total, a number in a calculation and a limit are no missing room: they are in the list of what was looked at,
never in the number of what was left out. Anything less plain stays in it."""
import pytest

from lib import plan_takeoff_plain as P
from lib.plan_takeoff_export import Line, Takeoff

ELSE = ["648 SF is the GROSS area printed for an apartment or a floor, not for one room",
        "566 SF is the NET area printed for an apartment or a floor, not for one room",
        '567 SF is a number in a calculation ("567 SF x 10% = 56.7"), not a room\'s own label',
        '80 SF is a limit the drawing sets ("80 SF MIN."), not a room\'s area']
STAYS = ['104 SF stands in a line of text ("104 SF PROVIDED > 96 SF"), not over or under a room\'s name',
         "104 SF is not a room's area, said Pat", "104 SF is printed again on another sheet"]


def entry(what, trade=None, kind="gap"):
    return P.NotChecked("filed", trade or P.TRADE_NAME["Areas"], what, 1, kind)


@pytest.mark.parametrize("why", ELSE)
def test_a_figure_that_says_what_it_is(why):
    assert P.something_else(entry(why)) and P.something_else(entry(f"sheet A-005.00: {why}"))
    assert not P.something_else(entry(why, trade="Walls")) and not P.something_else(entry(why, kind="named"))


@pytest.mark.parametrize("why", STAYS)
def test_a_figure_that_does_not_stays_left_out(why):
    assert not P.something_else(entry(f"sheet A-005.00: {why}"))


def test_they_leave_the_number_and_stay_in_the_list_at_the_end():
    def line(why):
        base = {f: "" for f in Line._fields if f not in Line._field_defaults}
        said = dict(trade="Areas", item="ROOM", level="5", set_label="the filed set", sheets="A-005.00", reason=f"Not counted as a room: {why}.", stated="not_room")
        return Line(**dict(base, **{k: v for k, v in said.items() if k in Line._fields}))
    takeoff = Takeoff([], [line(w) for w in ELSE + STAYS[:1]])
    p = P.plain(takeoff)
    assert P.left_out_count(p.not_checked) == 1 and "line of text" in p.not_checked[0].what
    assert len(p.settled()) == len(ELSE) and all(n.kind == "settled" for n in p.settled())
