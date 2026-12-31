"""EVERY NUMBER CELL OF THE WORKBOOK AND OF THE PDF PAGE says how sure it is: "at least" on every one that is a minimum, the line of a
count that stands on the plans, and neither on one two drawings agree on. All cells are walked, so a table added later is held to it too."""
import io
import re
from html.parser import HTMLParser

import pytest
from openpyxl import load_workbook

from lib import plan_counted_on_plans as P
from lib import plan_takeoff_export as X
from lib import plan_takeoff_pick as pick
from lib import plan_takeoff_plain as PL

EXACT, PLANS, LEAST, NONE = "exact", "on the plans", "at least", "no number"
SAYS = {EXACT: "The door schedule gives the same quantity: 1", PLANS: P.WORDS, LEAST: "at least this many: 1 door drawn like this one on sheet A-102.00 has no tag"}
#: {mark: ({floor: (number, state)}, the building's state)}; the numbers of a mark are its own, so a cell tells whose it is
DOORS = {
    "T1": ({"1": (11, EXACT), "2": (12, PLANS), "3": (13, LEAST)}, LEAST),
    "T2": ({"1": (21, LEAST), "2": (22, LEAST)}, LEAST),
    "T3": ({"1": (31, PLANS), "2": (32, PLANS)}, PLANS),
    "T4": ({"1": (41, EXACT), "2": (42, EXACT)}, EXACT),
    "T5": ({"1": (51, LEAST), "2": (52, PLANS), "3": (None, NONE)}, NONE),     # (a floor was refused: the building has no number)
    "T6": ({"1": (61, LEAST), "2": (62, LEAST), "3": (None, NONE)}, NONE),
    "T7": ({"1": (71, PLANS)}, LEAST),                                       # (what holds the building open is on no floor of it)
}
ORDINAL = {"1": "1ST", "2": "2ND", "3": "3RD"}


def _takeoff():
    ok, refused = [], []
    for mark, (floors, whole) in DOORS.items():
        def line(scope, level, qty, state, reason=""):
            return X.Line("Doors & windows", "DOOR SCHEDULE", mark, scope, level, qty, "ea", "the filed set", "A-102.00", "A-102.00: AR.pdf p15",
                          SAYS.get(state, ""), "" if qty is None else f"{'at least ' if state == LEAST else ''}{qty} {mark}", reason, minimum=state == LEAST)
        for f, (n, state) in floors.items():
            level = f"PROPOSED {ORDINAL[f]} FLOOR PLAN"
            (ok if n else refused).append(line("Floor", level, n, state, "" if n else f"{mark} on A-10{f}.00 (filed set): not counted - the text layer prints it more often"))
        total = sum(n or 0 for n, _s in floors.values())
        (refused if whole == NONE else ok).append(line("Building", "", None if whole == NONE else total, whole, "sheets that could carry these symbols could not be read" if whole == NONE else ""))
    return X.Takeoff(ok, refused, None, None)


def _tables_of_book(blob):
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in load_workbook(io.BytesIO(blob))}


class _Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.rows, self.at, self.table = {}, None, 0
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table += 1
        elif tag == "tr":
            self.rows.setdefault(f"table {self.table}", []).append([])
        elif tag in ("td", "th"):
            self.rows[f"table {self.table}"][-1].append("")
            self.at = self.rows[f"table {self.table}"][-1]

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.at = None

    def handle_data(self, data):
        if self.at is not None:
            self.at[-1] += data


_NUMBER = re.compile(r"(at least )?(\d+)(?: each)?", re.I)


def _cells(tables):
    """(table, heading of its column, whole row, "at least" in the cell itself, the number) of every cell that holds a number"""
    for name, rows in tables.items():
        head = []
        for row in [half for r in rows for half in ([r[:3], r[3:]] if len(r) == 6 and (r[0] == r[3] == "Item" or " each" in r[1]) else [r])]:      # (a long list goes two side by side)
            if row and str(row[0]) in ("Item", "Drawings", "Project"):
                head = row
            for i, v in enumerate(row):
                m = _NUMBER.fullmatch(str(v).strip()) if v is not None else None
                if m:
                    yield name, str(head[i]) if i < len(head) else "", row, bool(m.group(1)), int(m.group(2))


def _hold(tables, only=None):
    """every number cell against the state of what it counts; returns {(mark, floor or "")} seen in a table by floor and in the other ones"""
    by_floor, lists = set(), set()
    for table, head, row, least, n in _cells(tables):
        mark = next((m for m in DOORS if any(re.search(rf"\b{m}\b", str(c)) for c in row)), None)
        if mark is None:
            assert head == "How many" and "Not counted" in str(row) or "could not" in str(row), (table, row)      # (how many are left out)
            continue
        floors, whole = DOORS[mark]
        words = " ".join(str(c) for c in row if c is not None)
        if head.startswith("Floor ") or head == "Whole building":
            f = head[6:] if head.startswith("Floor ") else ""
            here = [floors[g] for g in floors if not only or g in only]
            want = (sum(q for q, _s in here), whole if not only else max((s for _q, s in here), key=[EXACT, PLANS, LEAST].index)) if not f else floors[f]
            assert (n, least) == (want[0], want[1] == LEAST), (table, head, row)
            by_floor.add((mark, f))
            continue
        state = next(s for q, s in floors.values() if q == n) if "Floor" in row else whole
        if only:
            state = max((floors[g][1] for g in only if g in floors), key=[EXACT, PLANS, LEAST].index)
        assert ("at least" in words.lower()) is (state == LEAST), (table, row)
        assert (P.WORDS in words) is (state == PLANS), (table, row)
        assert "(at least)" not in words or state == LEAST, (table, row)
        lists.add((mark, n))
    return by_floor, lists


FLOORS = {(m, f) for m, (fl, _w) in DOORS.items() for f, (n, _s) in fl.items() if n} | {(m, "") for m, (_f, w) in DOORS.items() if w != NONE}


def test_every_number_of_the_workbook():
    by_floor, lists = _hold(_tables_of_book(X.write(_takeoff(), project_name="-", generated="2026-12-31")))
    assert by_floor == FLOORS
    assert lists >= {(m, n) for m, (fl, _w) in DOORS.items() for n, _s in fl.values() if n}       # (the details list every floor's line)


def test_every_number_of_the_pdf_page():
    by_floor, lists = _hold(_Page(PL.html(PL.plain(_takeoff(), None), project_name="-", generated="2026-12-31")).rows)
    assert by_floor == FLOORS and {m for m, _n in lists} == {m for m, (_f, w) in DOORS.items() if w != NONE}


@pytest.mark.parametrize("floors", [("1",), ("2",), ("1", "2")])
def test_every_number_of_a_list_of_some_floors(floors):
    """the order list of one trade: the same numbers and words, for the floors that were picked"""
    t = _takeoff()
    got = pick.pick(pick.source(t), ["doors"], floors)
    for tables in (_tables_of_book(X.write(t, project_name="-", generated="2026-12-31", picked=got)),
                   _Page(PL.html(got.plain, project_name="-", generated="2026-12-31", picked=got)).rows):
        by_floor, lists = _hold(tables, floors)
        assert {(m, f) for m, f in by_floor if f} == {(m, f) for m, f in FLOORS if f in floors} and lists
    for r in pick.view(got)["rows"]:
        mark = r["what"].split()[0]
        state = max((DOORS[mark][0][f][1] for f in floors if f in DOORS[mark][0]), key=[EXACT, PLANS, LEAST].index)
        assert (r["at_least"], bool(r["on_plans"])) == (state == LEAST, state == PLANS), r
        assert r["what"].endswith(PL.AT_LEAST_NAME) is (state == LEAST), r          # (the name is what goes into an order)


def test_a_floor_that_nothing_vouches_for_takes_the_at_least_of_its_building():
    """a row of another trade, whose building is open for a reason on no floor: the lines of its floors do not say how sure they are (a door's do)"""
    fans = [ln._replace(trade="Equipment", item="FAN SCHEDULE", check=SAYS[LEAST] if ln.scope == "Building" else "", minimum=ln.scope == "Building")
            for ln in _takeoff().lines if ln.tag == "T3"]
    row, = PL.plain(X.Takeoff(fans, [], None, None), None).rows
    assert PL.floor_cells(row, ["1", "2"]) == ["at least 31", "at least 32", "at least 63"]


def test_a_line_that_says_where_to_look_has_one_stop():
    """ "... gives the number, see the yellow line below", never "number., see" """
    note = "count confirmed from tag symbols; placement not proven"
    t = X.Takeoff([ln._replace(check=f"{note}; {ln.check}") for ln in _takeoff().lines if ln.tag in ("T3", "T4")], [], None, None)
    book = " ".join(str(c) for rows in _tables_of_book(X.write(t)).values() for r in rows for c in r)
    page = PL.html(PL.plain(t, None))
    assert f"{P.WORDS}, see the yellow line below" in book and f"{P.WORDS}, see note below" in page
    assert not re.search(r"\.,|\.\.(?!\.)", book + page)
