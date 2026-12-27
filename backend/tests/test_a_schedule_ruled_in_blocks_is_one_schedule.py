"""ONE SCHEDULE RULED AS A BLOCK PER FLOOR IS ONE SCHEDULE, WITH ONE HEADING.

A door schedule that numbers every door is long, so offices rule it as a block per floor under one heading. The table finder
returns each block as a table of its own, and each block's FIRST DOOR was taken for its heading: the floor lost that door and
its mark column with it, and most of a building's doors were named nowhere.

The tables here are made up at random: the order of the columns, their widths, the number of floors and of doors, a heading over
every block or over the first only, ruled or not, one column of blocks or several side by side, with the printed total. What is
read is compared with what was drawn. The near misses are drawn too: another schedule under the same columns, a list with no
size, a row whose mark cannot be read, a total that is not the number of rows."""
from __future__ import annotations

import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_openings as O  # noqa: E402
from lib import plan_schedule_any as A  # noqa: E402
from lib import plan_schedule_marks as M  # noqa: E402
from lib import plan_text as T  # noqa: E402
from lib.plan_records import column_role  # noqa: E402

FONT = 8.0
PLACES = ["CELLAR", "1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH THRU 6TH FLOOR", "ROOF", "BULKHEAD"]
SIZES = ["2' - 6\"", "3' - 0\"", "3' - 4\"", "5' - 0\"", "2'-10\"", "6'-0\""]
HEIGHTS = ["7' - 0\"", "6'-8\"", "8' - 0\""]
OTHER = {"AREA": ["CORRIDOR", "BEDROOM #2", "CL", "APT ENTRY"], "TYPE": ["D1", "D1-2", "D5"], "FUNCTION": ["Interior", "Exterior"],
         "FIRE RATING": ["N/A", "1.5 HR FPSC"], "REMARKS": ["", "SEE NOTE"], "MATERIAL": ["HM", "WD"]}


class Sheet:
    """Draws on a real PDF page, so the reading starts at the file as it does in the app."""

    def __init__(self, w=1200, h=1000):
        from reportlab.pdfgen import canvas
        self.path = Path(tempfile.mkdtemp(prefix="blocks-")) / "s.pdf"
        self.w, self.h = w, h
        self.c = canvas.Canvas(str(self.path), pagesize=(w, h))
        self.c.setLineWidth(0.5)

    def text(self, x, y, s, size=FONT):
        self.c.setFont("Helvetica", size)
        self.c.drawString(x, self.h - y, s)

    def rule(self, x0, y0, x1, y1):
        self.c.line(x0, self.h - y0, x1, self.h - y1)

    def grid(self, xs, y0, y1):
        for x in xs:
            self.rule(x, y0, x, y1)
        for a, b in zip(xs, xs[1:]):
            self.rule(a, y0, b, y0)
            self.rule(a, y1, b, y1)

    def read(self):
        self.c.showPage()
        self.c.save()
        return T.fields_from_layout(T.page_layout_at(str(self.path), 1))["schedules"]


ROW = 14.0


def draw_row(s, xs, y, cells, ruled=True):
    if ruled:
        s.grid(xs, y, y + ROW)
    for x, c in zip(xs, cells):
        s.text(x + 4, y + ROW - 4, c)


def draw(s, x0, y0, heads, widths, blocks, *, title="DOOR SCHEDULE", repeat=False, ruled=True, total=None, places=True):
    """`blocks`: [(place, rows)], one ruled block each. Returns where the drawing ends."""
    xs = [x0]
    for w in widths:
        xs.append(xs[-1] + w)
    s.text(x0 + 2, y0, title)
    y = y0 + 6
    for k, (place, rows) in enumerate(blocks):
        if k and repeat or not k:
            draw_row(s, xs, y, heads, ruled)
            y += ROW
        if places:
            s.text(x0 + 2, y + ROW - 3, place)
            y += ROW + 2
        for r in rows:
            draw_row(s, xs, y, r, ruled)
            y += ROW
        y += 3
    if total is not None:
        s.text(x0 + 2, y + ROW, total)
        y += ROW
    return y


def made_up(rng, floors, *, letters=False):
    """(headings, widths, [(place, rows)], {mark: (width, height)}) of one random schedule."""
    extra = rng.sample(sorted(OTHER), rng.randint(1, 4))
    heads = ["WIDTH", "HEIGHT", *extra]
    rng.shuffle(heads)
    heads.insert(0 if rng.random() < 0.8 else 1, rng.choice(["DOOR No.", "DOOR NO", "MARK", "TAG"]))
    if "TYPE" in heads and heads[0] == "TYPE":
        heads[0], heads[1] = heads[1], heads[0]
    widths = [rng.choice([70, 84, 96]) for _ in heads]
    at = next(i for i, h in enumerate(heads) if h in ("DOOR No.", "DOOR NO", "MARK", "TAG"))
    truth, blocks = {}, []
    for k, place in enumerate(PLACES[:floors]):
        rows = []
        for n in range(rng.choice([1, 1, 2, 5, 9])):
            mark = f"D{k + 1}{n + 1:02d}" if letters else f"{k + 1}{n + 1:02d}" if k else f"C{n + 1:02d}"
            w, h = rng.choice(SIZES), rng.choice(HEIGHTS)
            truth[mark] = (A.inches(w), A.inches(h))
            row = [w if c == "WIDTH" else h if c == "HEIGHT" else rng.choice(OTHER[c]) if c in OTHER else mark for c in heads]
            assert row[at] == mark
            rows.append(row)
        blocks.append((place, rows))
    return heads, widths, blocks, truth


def stored(schedules):
    """The records as the app hands them to families()."""
    return [dict(s, columns=[{"header": c, "role": column_role(c)} for c in s["columns"]], tier="schedule_cell", sheet_number="A-400") for s in schedules]


def doors(schedules):
    """{mark: (width, height)} of every door the app has from the sheet, and the family."""
    fams = O.families(stored(schedules))
    f = fams.get("DOOR SCHEDULE") or {}
    joined = [s for s in A.expand_schedules(stored(schedules)) if s["name"].upper() == "DOOR SCHEDULE"]
    got = {}
    for s in joined:
        for e in A.read_entries(s["name"], s["columns"], s["rows"])["entries"]:
            got[e["mark"]] = (e["width_in"], e["height_in"])
    named = set(f.get("tags") or []) | set(f.get("numeric") or [])
    return {m: v for m, v in got.items() if m in named}, f


class OneScheduleInBlocks(unittest.TestCase):
    def test_every_door_of_every_block_is_read_with_its_size(self):
        for seed in range(40):
            rng = random.Random(seed)
            heads, widths, blocks, truth = made_up(rng, rng.randint(2, 7))
            s = Sheet()
            total = f"Grand total: {len(truth)}" if rng.random() < 0.6 else None
            draw(s, 60, 60, heads, widths, blocks, repeat=rng.random() < 0.3, total=total)
            got, f = doors(s.read())
            with self.subTest(seed=seed, heads=heads):
                self.assertEqual(got, truth)
                self.assertIsNone(f.get("total_disagrees"))

    def test_blocks_with_no_upright_rules(self):
        read = 0
        for seed in range(100, 125):
            rng = random.Random(seed)
            heads, widths, blocks, truth = made_up(rng, rng.randint(2, 5))
            s = Sheet()
            draw(s, 60, 60, heads, widths, blocks, ruled=False)
            got, _f = doors(s.read())
            with self.subTest(seed=seed, heads=heads):
                self.assertIn(got, (truth, {}))             # all of it, or none: never a part of it as if it were the whole
                read += got == truth
        self.assertGreaterEqual(read, 20)

    def test_one_schedule_in_several_columns_side_by_side(self):
        for seed in range(200, 212):
            rng = random.Random(seed)
            heads, widths, blocks, truth = made_up(rng, 6)
            s = Sheet(2400, 1000)
            x = 60
            for k in range(0, 6, 2):
                draw(s, x, 60, heads, widths, blocks[k:k + 2], total=f"Grand total: {len(truth)}" if k == 4 else None)
                x += sum(widths) + 24
            got, f = doors(s.read())
            with self.subTest(seed=seed):
                self.assertEqual(got, truth)
                self.assertIsNone(f.get("total_disagrees"))

    def test_a_block_of_one_row_is_not_dropped(self):
        s = Sheet()
        heads, widths = ["DOOR NO.", "WIDTH", "HEIGHT", "TYPE"], [70, 80, 80, 60]
        draw(s, 60, 60, heads, widths, [("1ST FLOOR", [["101", "3'-0\"", "7'-0\"", "D1"], ["102", "2'-6\"", "7'-0\"", "D2"]]),
                                        ("ROOF", [["R01", "3'-0\"", "6'-8\"", "D7"]])])
        got, _f = doors(s.read())
        self.assertEqual(got, {"101": (36, 84), "102": (30, 84), "R01": (36, 80)})

    def test_a_revision_triangles_number_over_the_table_is_no_row(self):
        s = Sheet()
        heads, widths = ["DOOR NO.", "WIDTH", "HEIGHT", "TYPE"], [70, 80, 80, 60]
        draw(s, 60, 60, heads, widths, [("1ST FLOOR", [["101", "3'-0\"", "7'-0\"", "D1"]]), ("2ND FLOOR", [["201", "2'-6\"", "7'-0\"", "D2"]])])
        s.text(40, 90, "1")
        s.text(356, 101, "1")
        got, _f = doors(s.read())
        self.assertEqual(got, {"101": (36, 84), "201": (30, 84)})


def places_read(schedules):
    return {m: p for s in schedules for m, p in s.get("row_places") or []}


class WhatTheTableSaysBesideItsRows(unittest.TestCase):
    """The floor each row stands under and the count by type printed beside it are kept: a count is held to them (ruling 2026-12-27)."""

    def test_every_row_keeps_the_heading_it_stands_under(self):
        for seed in range(300, 325):
            rng = random.Random(seed)
            heads, widths, blocks, truth = made_up(rng, rng.randint(2, 6))
            want = {r[next(i for i, h in enumerate(heads) if h in ("DOOR No.", "DOOR NO", "MARK", "TAG"))]: place for place, rows in blocks for r in rows}
            s = Sheet(2400, 1000)
            x, per = 60, rng.choice([2, len(blocks)])
            for k in range(0, len(blocks), per):
                draw(s, x, 60, heads, widths, blocks[k:k + per])
                x += sum(widths) + 24
            with self.subTest(seed=seed, heads=heads):
                self.assertEqual(places_read(s.read()), want)

    def test_a_floors_rows_that_run_on_in_the_next_column_are_still_its(self):
        s = Sheet(2400, 1000)
        H, W = ["DOOR NO.", "WIDTH", "HEIGHT", "TYPE"], [70, 80, 80, 60]
        row = lambda m: [m, "3'-0\"", "7'-0\"", "D1"]          # noqa: E731
        draw(s, 60, 60, H, W, [("1ST FLOOR", [row("101"), row("102")]), ("2ND FLOOR", [row("201")])])
        y = 66
        draw_row(s, [400, 470, 550, 630, 690], y, H)
        s.text(402, 60, "DOOR SCHEDULE")
        for k, m in enumerate(("202", "203")):
            draw_row(s, [400, 470, 550, 630, 690], y + ROW * (k + 1), row(m))
        s.text(402, y + ROW * 4 - 3, "3RD FLOOR")
        draw_row(s, [400, 470, 550, 630, 690], y + ROW * 4 + 2, row("301"))
        self.assertEqual(places_read(s.read()), {"101": "1ST FLOOR", "102": "1ST FLOOR", "201": "2ND FLOOR", "202": "2ND FLOOR", "203": "2ND FLOOR", "301": "3RD FLOOR"})

    def test_the_count_by_type_beside_it_is_held_against_its_rows(self):
        H, W = ["DOOR NO.", "WIDTH", "HEIGHT", "TYPE"], [70, 80, 80, 60]
        for said, bad in (({"D1": 2, "D2": 1}, []), ({"D1": 2, "D2": 2}, [("D2", 2, 1)])):
            s = Sheet()
            y = draw(s, 60, 60, H, W, [("1ST FLOOR", [["101", "3'-0\"", "7'-0\"", "D1"], ["102", "2'-6\"", "7'-0\"", "D2"]]),
                                       ("2ND FLOOR", [["201", "3'-0\"", "7'-0\"", "D1"]])])
            s.text(62, y + 30, "TOTAL DOOR COUNT")
            for k, r in enumerate((["Type", "Count"], *[[t, str(n)] for t, n in said.items()])):
                draw_row(s, [60, 130, 210], y + 36 + k * ROW, r)
            f = O.families(stored(s.read()))["DOOR SCHEDULE"]
            self.assertEqual(f.get("types_disagree") or [], bad)


class WhatIsNotOneSchedule(unittest.TestCase):
    H, W = ["DOOR NO.", "WIDTH", "HEIGHT", "TYPE"], [70, 80, 80, 60]
    ROWS = [("1ST FLOOR", [["101", "3'-0\"", "7'-0\"", "D1"], ["102", "2'-6\"", "7'-0\"", "D2"]]),
            ("2ND FLOOR", [["201", "3'-0\"", "7'-0\"", "D1"]])]

    def test_another_schedule_under_the_same_columns_is_its_own(self):
        s = Sheet()
        y = draw(s, 60, 60, self.H, self.W, self.ROWS)
        draw(s, 60, y + 40, ["TYPE", "WIDTH", "HEIGHT", "GLAZING"], self.W, [("", [["W1", "3'-0\"", "5'-0\"", "CLEAR"], ["W2", "4'-0\"", "5'-0\"", "CLEAR"]])],
             title="WINDOW SCHEDULE", places=False)
        got = s.read()
        self.assertEqual(set(doors(got)[0]), {"101", "102", "201"})
        self.assertEqual(O.families(stored(got))["WINDOW SCHEDULE"]["tags"], ["W1", "W2"])

    def test_a_list_of_the_types_under_it_adds_no_door(self):
        s = Sheet()
        y = draw(s, 60, 60, self.H, self.W, self.ROWS)
        s.text(62, y + 30, "TOTAL DOOR COUNT")
        for k, r in enumerate((["Type", "Count"], ["D1", "2"], ["D2", "1"])):
            draw_row(s, [60, 130, 210], y + 36 + k * ROW, r)
        self.assertEqual(set(doors(s.read())[0]), {"101", "102", "201"})

    def test_a_row_whose_mark_cannot_be_read_is_named(self):
        s = Sheet()
        rows = [("1ST FLOOR", [["101", "3'-0\"", "7'-0\"", "D1"], ["102", "2'-6\"", "7'-0\"", "D2"]]),
                ("2ND FLOOR", [["(SEE 101)", "3'-4\"", "7'-0\"", "D1"], ["202", "3'-0\"", "7'-0\"", "D1"]])]
        draw(s, 60, 60, self.H, self.W, rows)
        got, f = doors(s.read())
        self.assertEqual(set(got), {"101", "102", "202"})
        self.assertTrue(any("(SEE 101)" in r for r in f["odd_rows"]), f)

    def test_a_total_that_is_not_what_was_read_is_said(self):
        for total, says in ((3, None), (5, (5, 3, "the marks read from it number")), (2, (2, 3, "the marks read from it number"))):
            s = Sheet()
            draw(s, 60, 60, self.H, self.W, self.ROWS, total=f"Grand total: {total}")
            fams = O.families(stored(s.read()))
            self.assertEqual(fams["DOOR SCHEDULE"].get("total_disagrees"), says)
            said = [h["detail"] for h in O.unit_health(fams) if "contradicts" in h["detail"]]
            self.assertEqual(len(said), int(says is not None))
            if says:
                self.assertIn(f"a total of {total}", said[0])

    def test_a_schedule_with_a_count_on_each_row_totals_the_counts(self):
        for total, says in ((7, None), (8, (8, 7, "the quantities of its rows add up to"))):
            s = Sheet()
            draw(s, 60, 60, ["TYPE", "WIDTH", "HEIGHT", "MANUFACTURER", "COUNT"], [80, 80, 80, 90, 50],
                 [("", [["W1", "3'-0\"", "5'-0\"", "ACME", "2"], ["W2-1/W3", "2'-0\"", "5'-0\"", "ACME", "5"]])],
                 title="WINDOW SCHEDULE", places=False, total=f"TOTAL {total}")
            f = O.families(stored(s.read()))["WINDOW SCHEDULE"]
            self.assertEqual(f["tags"], ["W1", "W2-1/W3"])
            self.assertEqual(f["qty"], {"W1": 2, "W2-1/W3": 5})
            self.assertEqual(f.get("total_disagrees"), says)

    def test_a_revision_block_never_takes_the_schedules_name(self):
        rows = [["REV. DATE", "DESCRIPTION"], ["01 01/02/2026", "PAA"], ["DRAWING TITLE:", "WINDOW SCHEDULE"]]
        got = T.schedules_from_tables([{"rows": rows, "bbox": (0, 0, 100, 60)}], 1000, 1000)
        self.assertEqual([s["name"] for s in got], ["TABLE"])

    def test_no_table_of_doors_is_cut_after_the_twelfth(self):
        one = lambda n, k: {"rows": [[n, ""], ["MARK", "SIZE"], [f"D{k}", "3'-0\""]], "bbox": (0, k, 10, k + 1)}  # noqa: E731
        got = T.schedules_from_tables([one("ROOM LIST", k) for k in range(14)] + [one("DOOR SCHEDULE", 20)], 1000, 1000)
        self.assertEqual([s["name"] for s in got][-1], "DOOR SCHEDULE")
        self.assertEqual(len(got), 13)


class OneUnitOfSeveralParts(unittest.TestCase):
    def test_what_is_one(self):
        for m in ("W5-2/W6", "W6-W5-W6", "W1/W2", "D1-1", "W3/W4/W3"):
            self.assertTrue(M.is_composite(m), m)

    def test_what_is_not(self):
        for m in ("W1-W4", "1/2", "3-0", "W1", "D", "A/C", "11/12/2026", "W1/", "D1-D3", "W1/HM", "3'-0\"/7'-0\""):
            self.assertFalse(M.is_composite(m), m)


if __name__ == "__main__":
    unittest.main()
