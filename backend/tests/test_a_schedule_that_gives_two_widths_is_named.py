"""A door schedule laid across says each type's width twice: in its SIZE row and in the dimension over the type's
elevation. Where the two differ the schedule contradicts itself, and it is named, never chosen between."""
import pytest

from lib import plan_openings as popen
from lib import plan_schedule_any as psa
from lib import plan_takeoff_export as export
from lib import plan_takeoff_plain as plain


def _w(text, x, y, d="ltr"):
    return (text, x - 9, y - 5, x + 9, y + 5, d)


def _sheet(over=("3'-4\"", "3'-4\"", None), size=("3'-0''", "3'-0''", "2'-10''"), height="8'-0\""):
    words = [_w("DESIGNATION", 100, 500), _w("SIZE", 100, 640)]
    for i, (dim, wide) in enumerate(zip(over, size)):
        x = 300 + 200 * i
        words += [_w(str(i + 1), x, 500), _w(wide, x - 30, 640), _w("X", x, 640), _w("8'-0''", x + 30, 640),
                  _w(height, x + 40, 400, "btt")]
        if dim:
            words.append(_w(dim, x, 300))
    return words


def test_each_type_whose_two_widths_differ_is_found():
    assert psa.two_widths(_sheet()) == [("1", 36.0, 40.0), ("2", 36.0, 40.0)]


@pytest.mark.parametrize("words", [
    _sheet(over=("3'-0\"", "3'-0\"", None)),                    # they agree
    _sheet(height="7'-0\""),                                    # the drawing over it is not this door's elevation
    [w for w in _sheet() if w[0] != "DESIGNATION"],             # not a schedule laid across
    [w for w in _sheet() if w[0] != "SIZE"],
    _sheet() + [_w("3'-0\"", 330, 300), _w("3'-0\"", 530, 300)],    # a chain of pane widths, not one width
    _sheet(over=(None, None, None)) + [_w("3'-4\"", 300, 100)],     # a figure far above: the block before's
    _sheet(over=(None, None, None)) + [_w("309", 300, 300)],        # a bare number is no dimension
])
def test_nothing_is_said_where_it_is_not_shown(words):
    assert psa.two_widths(words) == []


class _Page:
    def __init__(self, words):
        self.directed_word_boxes, self._box = words, (0, 0, 2000, 1000)
        self.width, self.height, self.rotation = 2000, 1000, 0


def test_the_line_of_that_width_and_of_that_type_names_it():
    fams = {"DOOR SCHEDULE": {"kind": "door", "tags": [], "numeric": ["1", "2", "3"]}}
    pages = [{"sheet_title": "DOOR SCHEDULE", "sheet_number": "A-400.00"},
             {"sheet_title": "FLOOR PLAN", "sheet_number": "A-101.00"}]
    items = popen.two_width_health(pages, lambda p: _Page(_sheet()), fams)
    says = ("The schedule gives two widths for type 1: 3'-0\" in its size row and 3'-4\" over its elevation. "
            "Check it against the drawing.")
    assert [(h["subject"], h["family"], h["sheet"]) for h in items] == [
        ("1", "DOOR SCHEDULE", "A-400.00"), ("2", "DOOR SCHEDULE", "A-400.00")]
    assert items[0]["detail"] == says
    lines = [export.Line("Doors & windows", item, tag, "Floor", "2ND FLOOR PLAN", 2, "ea", "", "A-1", "A-1", "", "")
             for item, tag in (("Door tags by width", '36" doors'), ("DOOR SCHEDULE", export.S._type_name("1")),
                               ("Door tags by width", '30" doors'))]
    ctx = export._Ctx([], None, {}, lines, [])
    export._size_notes(ctx, [dict(h, record_type="set_health") for h in items])
    assert says in ctx.out[0].check and says in ctx.out[1].check and not ctx.out[2].check
    rows = plain.plain(export.build([])._replace(lines=ctx.out[:1], refused=[])).rows
    assert says in rows[0].caveat
