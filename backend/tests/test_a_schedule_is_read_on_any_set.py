"""A door or window schedule drawn another office's way is read, or refused with the true reason.

Every table here is made up. The layouts are the variety offices draw: which heading names the marks, where the
column stands, a note after the code, decoy columns, a door table and a window table under one heading, marks
across a row, panels captioned with their size, and plans that tag doors by width instead of by mark.
"""
import importlib
import io
import random

import pytest

from lib import plan_openings as popen
from lib import plan_schedule_marks as psm
from lib import plan_takeoff_export as export
from lib.plan_records import column_role

class _Late:
    """A module imported at first use, so that on a tree without it each test fails by itself."""

    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        return getattr(importlib.import_module(self._name), attr)


ppt, psa = _Late("lib.plan_plan_tags"), _Late("lib.plan_schedule_any")

MARK_HEADS = ["DOOR #", "DOOR NO.", "MARK", "TAG", "NO.", "SYMBOL", "ID", "KEY", "TYPE", "DESIG.", "DOOR MARK"]
DECOYS = {"QTY": lambda r, i: str(r.randint(1, 9)), "MODEL": lambda r, i: f"ZX{r.randint(100, 999)}-{i}",
          "REMARKS": lambda r, i: r.choice(["", "SEE NOTE", "PAINTED"]),
          "HEAD": lambda r, i: f"H{i + 1}", "JAMB DETAIL": lambda r, i: f"J{i + 1}",
          "HARDWARE SET": lambda r, i: f"HW{i + 1}", "U-FACTOR": lambda r, i: "0.27"}
NOTES = ["", "", "", " entr.", " ENTRY", " typ.", " (FPSC)", " *"]


def cols(*headers):
    return [{"header": h, "role": column_role(h)} for h in headers]


def ft(inches):
    return f"{inches // 12}'-{inches % 12}\""


def table(rng, kind="door"):
    """(name, columns, rows, truth): truth is {mark: (width, height, rating)}."""
    head = rng.choice(MARK_HEADS).replace("DOOR", kind.upper())
    letter = "D" if kind == "door" else "W"
    style = rng.choice(["{l}{n}", "{l}-{n}", "{l}{n:02d}"])
    n = rng.randint(2, 12)
    marks = [style.format(l=letter, n=i + 1) for i in range(n)]
    truth, rows = {}, []
    widths = [rng.randint(24, 72) for _ in marks]
    heights = [rng.randint(80, 108) for _ in marks]
    for m, w, h in zip(marks, widths, heights):
        rating = rng.choice(["90 MIN", "45 MIN", "-", "N/A", ""])
        missing = rng.random() < 0.15
        truth[m] = (None if missing else w, h, None if rating in ("-", "N/A", "") else rating)
    decoys = rng.sample(sorted(DECOYS), rng.randint(0, 3))
    order = ["mark"] + rng.sample(["size", "rating"] + decoys, 2 + len(decoys))
    if rng.random() < 0.3:                                  # the marks are not always the first column
        order.remove("mark")
        order.insert(rng.randint(0, len(order)), "mark")
    heads = [{"mark": head, "size": "SIZE (W x H)", "rating": "FIRE RATING"}.get(k, k) for k in order]
    for i, (m, w, h) in enumerate(zip(marks, widths, heights)):
        width = ft(w) if truth[m][0] is not None else "VARIES"
        cell = {"mark": m + rng.choice(NOTES), "size": f"{width} x {ft(h)}",
                "rating": truth[m][2] or rng.choice(["-", "N/A", ""])}
        rows.append([cell[k] if k in cell else DECOYS[k](rng, i) for k in order])
    return f"{kind.upper()} SCHEDULE", cols(*heads), rows, truth


@pytest.mark.parametrize("seed", range(400))
def test_a_generated_schedule_is_read_exactly_or_refused_never_wrong(seed):
    rng = random.Random(seed)
    kind = rng.choice(["door", "window"])
    name, columns, rows, truth = table(rng, kind)
    fam = popen.families([{"name": name, "columns": columns, "rows": rows, "tier": "schedule_cell"}])[name]
    read = list(fam["tags"]) + list(fam["numeric"])
    assert not set(read) - set(truth), (read, truth)          # never a mark the table does not list
    mark_at = next(i for i, c in enumerate(columns) if any(c["header"] == h.replace("DOOR", kind.upper())
                                                           for h in MARK_HEADS))
    head = columns[mark_at]["header"]
    # a bare NO. over labels is a mark column; weak headings (TYPE/ID/KEY) take codes with a digit
    assert set(read) == set(truth), (head, fam["why_not"], columns, rows)
    got = psa.read_entries(name, columns, rows)
    assert got["why_not"] is None, got
    for e in got["entries"]:
        w, h, rating = truth[e["mark"]]
        assert (e["width_in"], e["height_in"], e["rating"], e["kind"]) == (w, h, rating, kind), e


@pytest.mark.parametrize("head", MARK_HEADS)
def test_every_mark_heading_with_a_trailing_note(head):
    columns = cols(head, "SIZE", "TYPE OF DOOR", "MODEL")
    rows = [["D-1 entr.", "6'-0\" x 8'-0\"", "HINGED EXTERIOR", "AB77 HID"],
            ["D-2", "3'-2\" x 8'-0\"", "HINGED INTERIOR", "BY CONTRACTOR"]]
    fam = popen.families([{"name": "OPAQUE & ENTRY DOOR SCHEDULE", "columns": columns, "rows": rows}])
    assert fam["OPAQUE & ENTRY DOOR SCHEDULE"]["tags"] == ["D-1", "D-2"]


@pytest.mark.parametrize("cell", ["D-1 TO D-3", "D-1, D-2", "D-1 NOT USED", "D-1 DELETED", "D-1 & D-2", "SEE PLAN"])
def test_a_cell_that_is_not_one_code_and_a_listed_note_refuses_the_column(cell):
    columns, rows = cols("DOOR #", "SIZE"), [[cell, "3'-0\" x 7'-0\""], ["D-4", "3'-0\" x 7'-0\""]]
    assert not psa.read_entries("DOOR SCHEDULE", columns, rows)["entries"]


def test_two_columns_that_could_be_the_marks_are_both_named_and_neither_taken():
    columns = cols("DOOR #", "ID", "SIZE")
    rows = [["D-1", "A1", "3'-0\" x 7'-0\""], ["D-2", "A2", "3'-0\" x 7'-0\""]]
    read = psm.read_table("DOOR SCHEDULE", columns, rows, numeric_ok=True)
    assert not read["marks"] and read["ask"] == ["DOOR #", "ID"]
    assert "'DOOR #' and 'ID'" in read["why_not"]


def test_a_type_column_of_kinds_does_not_take_the_marks_place():
    columns = cols("DOOR NO.", "TYPE", "SIZE")
    rows = [["D-1", "HM", "3'-0\" x 7'-0\""], ["D-2", "WD", "3'-0\" x 7'-0\""], ["D-3", "HM", "3'-0\" x 7'-0\""]]
    fam = popen.families([{"name": "DOOR SCHEDULE", "columns": columns, "rows": rows}])["DOOR SCHEDULE"]
    assert fam["tags"] == ["D-1", "D-2", "D-3"]


@pytest.mark.parametrize("seed", range(40))
def test_a_door_table_and_a_window_table_under_one_heading(seed):
    rng = random.Random(seed)
    d = [f"D{i + 1}" for i in range(rng.randint(2, 5))]
    w = [f"W{i + 1}" for i in range(rng.randint(2, 5))]
    columns = cols("MARK", "SIZE", "REMARKS")
    rows = [["DOOR SCHEDULE", "", ""]] + [[m, "3'-0\" x 7'-0\"", ""] for m in d] \
        + [["WINDOW SCHEDULE", "", ""], ["MARK", "SIZE", "REMARKS"]] + [[m, "4'-0\" x 5'-0\"", ""] for m in w]
    fams = popen.families([{"name": "DOOR & WINDOW SCHEDULE", "columns": columns, "rows": rows}])
    got = {f["kind"]: sorted(f["tags"]) for f in fams.values()}
    assert got == {"door": d, "window": w}


def test_marks_across_a_row_two_groups_under_drawings():
    columns = cols("DOOR & WINDOW SCHEDULE", "3'-0\" W1", "", "3'-4\" D1")
    rows = [["DESIGNATION", "W1", "", "D1"], ["LOCATION", "FRONT", "", "REAR"],
            ["OVERALL SIZE", "6'-0'' x 6'-0''@ 2'-0''", "", "3'-4'' x 8'-0'"], ["", "", "", ""],
            ["DESIGNATION", "", "1", "2"], ["LOCATION", "", "ENTRANCE DOOR", "CLOSET DOOR"],
            ["SIZE", "", "3'-0'' X 8'-0''", "VARIES, V.I.F. X 8'-0''"]]
    got = {e["mark"]: (e["kind"], e["width_in"], e["height_in"])
           for e in psa.read_entries("DOOR & WINDOW SCHEDULE", columns, rows)["entries"]}
    assert got == {"W1": ("window", 72, 72), "D1": ("door", 40, 96), "1": ("door", 36, 96), "2": ("door", None, 96)}
    fams = popen.families([{"name": "DOOR & WINDOW SCHEDULE", "columns": columns, "rows": rows}])
    door = next(f for f in fams.values() if f["kind"] == "door")
    assert door["tags"] == ["D1"] and door["numeric"] == ["1", "2"]     # a number alone is never counted unproven


def test_a_combined_table_that_does_not_say_which_is_which_refuses_those_marks():
    columns = cols("MARK", "SIZE")
    rows = [["A", "3'-0\" x 7'-0\""], ["B", "4'-0\" x 5'-0\""]]
    fams = popen.families([{"name": "DOOR AND WINDOW SCHEDULE", "columns": columns, "rows": rows}])
    assert all(not f["tags"] for f in fams.values())
    assert any("doors or windows" in (f["why_not"] or "") for f in fams.values())


def test_two_tables_under_one_heading_lose_no_rows():
    a = {"name": "DOOR SCHEDULE", "columns": cols("DOOR #", "SIZE"), "tier": "schedule_cell",
         "rows": [["D-1", "3'-0\" x 7'-0\""], ["D-2", "3'-0\" x 7'-0\""]]}
    b = dict(a, rows=[["D-3", "3'-0\" x 7'-0\""], ["D-4", "3'-0\" x 7'-0\""]])
    fam = popen.families([a, b])["DOOR SCHEDULE"]
    assert fam["tags"] == ["D-1", "D-2", "D-3", "D-4"]
    clash = dict(a, rows=[["D-2", "5'-0\" x 7'-0\""], ["D-5", "3'-0\" x 7'-0\""]])
    fam = popen.families([a, clash])["DOOR SCHEDULE"]
    # a mark with two different rows is named and given no size; the other marks are still read
    assert fam["tags"] == ["D-1", "D-2", "D-5"] and list(fam["two_rows"]) == ["D-2"]
    assert fam["widths"] == {"D-1": 36.0, "D-5": 36.0}


def test_a_table_whose_lettering_is_drawn_as_outlines_says_so():
    read = psm.read_table("DOOR SCHEDULE", cols("", "", ""), [["", "", ""], ["", "", ""]], numeric_ok=True)
    assert not read["marks"] and "outlines" in read["why_not"]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_a_ruled_schedule_on_a_rotated_page_with_ovals(rotation):
    fitz = pytest.importorskip("fitz")
    from lib import plan_text
    heads = ["DOOR #", "SIZE (w x h)", "TYPE"]
    body = [[f"D-{i}", "3'-0\" x 8'-0\"", "HINGED INTERIOR"] for i in range(1, 6)]
    doc = fitz.open()
    W, H = 800, 600
    page = doc.new_page(width=W, height=H) if rotation in (0, 180) else doc.new_page(width=H, height=W)
    page.set_rotation(rotation)
    back = page.derotation_matrix
    xs, ys = [50, 150, 300, 450], [80 + 30 * i for i in range(len(body) + 2)]

    def line(x0, y0, x1, y1):
        page.draw_line(fitz.Point(x0, y0) * back, fitz.Point(x1, y1) * back)

    def put(x, y, text, size=10):
        page.insert_text(fitz.Point(x, y) * back, text, fontsize=size, rotate=rotation)
    put(60, 70, "OPAQUE DOOR SCHEDULE", 14)
    for y in ys:
        line(xs[0], y, xs[-1], y)
    for x in xs:
        line(x, ys[0], x, ys[-1])
    for r, row in enumerate([heads] + body):
        for c, cell in enumerate(row):
            put(xs[c] + 8, ys[r] + 20, cell)
        if r:
            page.draw_oval(fitz.Rect(xs[0] + 3, ys[r] + 6, xs[0] + 45, ys[r] + 26) * back)
    data = doc.tobytes()
    doc.close()
    with plan_text._open_pdf(io.BytesIO(data)) as pdf:
        tables = plan_text.tables_of(pdf.pages[0])
    rows = max((t["rows"] for t in tables), key=len)
    rows = [[c or "" for c in r] for r in rows]
    at = next(i for i, r in enumerate(rows) if "DOOR #" in r)
    read = psm.read_table("DOOR SCHEDULE", cols(*rows[at]), rows[at + 1:], numeric_ok=True)
    assert read["marks"] == ["D-1", "D-2", "D-3", "D-4", "D-5"], (read["why_not"], rows)


# ── panels captioned with their size ───────────────────────────────────────

def _w(text, cx, y, width=None):
    width = width or 6 * len(text)
    return (text, cx - width / 2, y, cx + width / 2, y + 12, "ltr")


def _panels(marks, per_row=4, doubled=()):
    words = [_w("WINDOW", 500, 20), _w("SCHEDULE", 570, 20)]
    for i, m in enumerate(marks):
        x, y = 100 + 300 * (i % per_row), 80 + 400 * (i // per_row)
        if i in doubled:
            words += [_w(m, x - 20, y), _w(f"D-{i}", x + 20, y)]
        else:
            words.append(_w(m, x, y))
        words += [_w(f"D-{i}", x + 30, y + 90), _w("UNIT", x - 15, y + 250, 26), _w("SIZE", x + 15, y + 250, 26),
                  _w("5'-0\"", x - 40, y + 265, 28), _w("X", x - 18, y + 265, 6), _w("5'-0\"", x + 3, y + 265, 28),
                  _w("=", x + 25, y + 265, 6), _w("25.00", x + 46, y + 265, 28)]
    return words


def test_panels_captioned_with_their_size_are_read_one_mark_a_panel():
    marks = [f"W-{i}" for i in range(1, 11)]
    read = psm.read_panels(_panels(marks, doubled=(1, 6)))
    assert read["marks"] == marks and set(read["kinds"].values()) == {"window"}
    assert all((e["width_in"], e["height_in"]) == (60, 60) for e in read["entries"])


def test_a_panel_without_its_mark_refuses_the_whole_sheet():
    words = [w for w in _panels([f"W-{i}" for i in range(1, 7)]) if w[0] != "W-3"]
    read = psm.read_panels(words)
    assert not read["marks"] and "one mark a panel" in read["why_not"]


# ── tags that are sizes, and tags with no schedule ─────────────────────────

class _Page:
    def __init__(self, tags, layer="A-DOOR-IDEN"):
        self.drawings, self.directed_word_boxes = [], []
        for text, x, y in tags:
            self.drawings.append({"rect": (x - 12, y - 7, x + 12, y + 7), "layer": layer, "items": []})
            self.directed_word_boxes.append((text, x - 8, y - 5, x + 8, y + 5, "ltr"))
        self._box, self.width, self.height, self.rotation = (0, 0, 2000, 2000), 2000, 2000, 0


def _doors(*widths):
    return [{"name": "DOOR SCHEDULE", "columns": cols("DOOR #", "SIZE"), "tier": "schedule_cell",
             "rows": [[f"D-{i}", f"{ft(w) if w else 'VARIES'} x 7'-0\""] for i, w in enumerate(widths, 1)]}]


def _census(page, schedules, fams=None):
    floors = [{"arch_p": {"sheet_number": "p1"}}]
    return {i["subject"]: i for i in ppt.census(floors, lambda _p: page, schedules, fams or {})
            if i.get("sheet") != "(set)"}          # the set's own "not looked for" statement is tested apart


def test_doors_tagged_by_width_are_counted_by_width_and_linked_only_when_one_row_has_it():
    page = _Page([('36"', 100, 100), ('36"', 300, 100), ('30"', 500, 100), ('34"', 700, 100)])
    got = _census(page, _doors(36, 30, 30))
    assert (got['36"']["count"], got['36"']["mark"]) == (2, "D-1")
    assert got['30"']["mark"] is None and "D-2, D-3" in got['30"']["detail"]
    assert got['34"']["mark"] is None and "no door schedule row" in got['34"']["detail"]


def test_a_row_of_unstated_width_stops_the_link():
    got = _census(_Page([('36"', 100, 100)]), _doors(36, None))
    assert got['36"']["mark"] is None and "no stated width: D-2" in got['36"']["detail"]


def test_two_width_tags_side_by_side_are_not_called_two_doors():
    got = _census(_Page([('26"', 100, 100), ('26"', 130, 100), ('26"', 600, 100)]), _doors(36))
    assert got['26"']["count"] == 3 and not got['26"']["counted"]


def test_tags_on_a_set_with_no_readable_schedule_are_counted_size_not_shown(monkeypatch):
    monkeypatch.setattr(ppt.pts, "printed_places", lambda page, marks, tables=False: {})
    got = _census(_Page([("D-1", 100, 100), ("D-1", 300, 100), ("D-2", 500, 100)]), [])
    assert (got["D-1"]["count"], got["D-1"]["counted"], got["D-2"]["count"]) == (2, True, 1)
    assert "size not shown" in got["D-1"]["detail"]
    listed = {"DOOR SCHEDULE": {"kind": "door", "tags": [], "numeric": [], "unproven": [("D-9", "x")]}}
    assert set(_census(_Page([("D-1", 100, 100)]), [], listed)) <= {"(all)"}     # no unlisted-mark line


def test_the_takeoff_lists_width_tags_and_says_what_is_not_settled():
    page = _Page([('36"', 100, 100), ('26"', 300, 100), ('26"', 330, 100)])
    plan = {"sheet_number": "A-101", "sheet_title": "SECOND FLOOR PLAN"}
    items = ppt.census([{"arch_p": plan}], lambda _p: page, _doors(36), {})
    out = export.build([dict(i, record_type="set_health") for i in items])
    lines = {ln.tag: ln for ln in list(out.lines) + list(out.refused)}
    assert lines['36" doors'].qty == 1 and "D-1" in lines['36" doors'].check
    assert lines['26" doors'].qty is None and "side by side" in lines['26" doors'].reason


def test_a_typical_plan_counts_once_for_each_floor_it_names_and_an_unnamed_floor_is_not_added():
    page = _Page([('36"', 100, 100)])
    for plan, want in (({"sheet_number": "A-1", "typical_levels": ["3", "4", "5"]}, [1, 1, 1]),
                       ({"sheet_number": "A-2"}, [])):
        items = ppt.census([{"arch_p": plan}], lambda _p: page, _doors(36), {})
        out = export.build([dict(i, record_type="set_health") for i in items])
        assert [ln.qty for ln in out.lines] == want
        assert bool([ln for ln in out.refused if ln.tag != "(all)"]) is not bool(want)
        # this page prints no scale, so the untagged doors are said to be uncounted, never passed over
        assert [ln for ln in out.refused if ln.tag == "(all)" and "were not counted here" in ln.reason]



# ── a panel's unit size and type ───────────────────────────────────────────

def _v(text, cx, y):
    return (text, cx - 6, y - 14, cx + 6, y + 14, "btt")


def _line(text, x, y):
    out = []
    for t in text.split():
        out.append((t, x, y, x + 6 * len(t), y + 12, "ltr"))
        x += 6 * len(t) + 4
    return out


def _sized(caption, wide=("5'-0\"",), high=("5'-0\"",), type_=("CASEMENT vent",), glass="Double pane"):
    """Three panels; the first carries the caption, dimensions and type under test."""
    words = [_w("WINDOW", 500, 20), _w("SCHEDULE", 570, 20)]
    for i in range(3):
        x, y = 150 + 300 * i, 80
        words.append(_w(f"W-{i + 1}", x, y))
        for k, t in enumerate(wide if i == 0 else ("3'-0\"",)):
            words.append(_w(t, x - 30 + 60 * k, y + 180))
        for k, t in enumerate(high if i == 0 else ("4'-0\"",)):
            words.append(_v(t, x - 90, y + 80 + 50 * k))
        words += [_w("UNIT", x - 15, y + 250, 26), _w("SIZE", x + 15, y + 250, 26)]
        for k, t in enumerate(caption if i == 0 else ("3'-0\" X 4'-0\" = 12.00 SF",)):
            words += _line(t, x - 70, y + 265 + 15 * k)
        for k, t in enumerate(type_ if i == 0 else ("CASEMENT",)):
            words += _line(("TYPE: " if k == 0 else "") + t, x - 100, y + 310 + 15 * k)
        below = y + 310 + 15 * len(type_ if i == 0 else ("CASEMENT",))
        words += _line("GLASS:", x - 100, below) + _line(glass, x - 100 + 6 * 6 + 4, below)
    return words


def _first(words):
    return next(e for e in psm.read_panels(words)["entries"] if e["mark"] == "W-1")


def test_a_unit_size_that_the_drawn_dimensions_agree_with_is_read():
    e = _first(_sized(("5'-0\" X 5'-0\" = 25.00 SF",)))
    assert e["unit"] == {"text": "5'-0\" x 5'-0\" (25.00 SF)", "sf": 25.0}


def test_a_unit_made_of_parts_is_one_size_when_every_part_is_drawn():
    e = _first(_sized(("(6'-4\" + 2'-4\") X 2'-0\") + (2'-4\"", "X 7'-0\") = 33.66 SF"),
                      wide=("6'-4\"", "2'-4\""), high=("2'-0\"", "7'-0\"")))
    assert e["unit"] == {"text": "(6'-4\" + 2'-4\") x 2'-0\" + (2'-4\" x 7'-0\") (33.66 SF)", "sf": 33.66}


@pytest.mark.parametrize("caption,wide,high", [
    ("5'-0\" X 5'-0\" = 25.00 SF", ("4'-0\"",), ("5'-0\"",)),      # the drawing says another width
    ("5'-0\" X 5'-0\" = 25.00 SF", ("5'-0\"",), ()),               # no height drawn
    ("5'-0\" X 5'-0\" = 24.00 SF", ("5'-0\"",), ("5'-0\"",)),      # the area is not the product
    ("VARIES X 5'-0\" = 25.00 SF", ("5'-0\"",), ("5'-0\"",)),
    ("5'-0\" X 5'-0\"", ("5'-0\"",), ("5'-0\"",))])                # no area: not the form
def test_a_unit_size_that_does_not_agree_is_not_read(caption, wide, high):
    assert _first(_sized((caption,), wide=wide, high=high))["unit"] is None


@pytest.mark.parametrize("lines,said,cls", [
    (("ARCHITECTURAL", "GRILLE"), "ARCHITECTURAL GRILLE", "grille"),
    (("ALUMINUM LOUVER",), "ALUMINUM LOUVER", "grille"),
    (("EXHAUST VENT",), "EXHAUST VENT", "grille"),
    (("CASEMENT vent",), "CASEMENT vent", "window"),
    (("FIXED",), "FIXED", "window"),
    (("BAY ORIEL",), "BAY ORIEL", "unknown"),
    (("LOUVERED SHUTTER GRILLE DOOR",), "LOUVERED SHUTTER GRILLE DOOR", "unknown")])
def test_the_type_line_of_a_panel_is_read_with_a_closed_vocabulary(lines, said, cls):
    e = _first(_sized(("5'-0\" X 5'-0\" = 25.00 SF",), type_=lines))
    assert e["type"] == said and psa.type_class(e["type"]) == cls


def _panel_families():
    rec = {"name": "WINDOW SCHEDULE", "columns": [], "rows": [], "tier": "text_layer", "sheet_number": "A-1",
           "form": "panels_text", "marks": ["W-1", "W-2", "W-3"], "qty": {}, "shapes": {}, "sizes": {},
           "units": {"W-1": {"text": "5'-0\" x 5'-0\" (25.00 SF)", "sf": 25.0}}, "types": {"W-2": "ARCHITECTURAL GRILLE",
           "W-3": "BAY ORIEL"}, "size_not_read": {"W-2": "3'-2\" X 8\" = 9 SF", "W-3": ""}}
    return popen.families([rec])


def test_the_families_keep_each_panels_size_and_type_and_the_pass_says_them():
    fams = _panel_families()
    got = popen.unit_health(fams)
    by = {(h["kind"], h["subject"]): h["detail"] for h in got}
    assert "5'-0\" x 5'-0\" (25.00 SF)" in by[("schedule_unit_size", "W-1")]
    assert by[("schedule_unit_type", "W-2")].startswith("grille")
    assert "BAY ORIEL" in by[("schedule_unit_type", "W-3")]
    assert sorted(fams["WINDOW SCHEDULE"]["no_size"]) == ["W-2", "W-3"]


def test_a_grille_is_its_own_line_and_every_window_line_says_its_size():
    records = [dict(h, record_type="set_health") for h in popen.unit_health(_panel_families())]
    lines = [export.Line("Doors & windows", "WINDOW SCHEDULE", export.S._type_name(t), "Floor", "2ND FLOOR", 2, "ea",
                         "", "", "", "", "") for t in ("W-1", "W-2", "W-3")]
    ctx = export._Ctx([], None, {}, list(lines), [])
    export._size_notes(ctx, records)
    one, two, three = ctx.out
    assert one.item == "WINDOW SCHEDULE" and "Size as scheduled: 5'-0\" x 5'-0\" (25.00 SF)" in one.check
    assert two.item == export.GRILLES and three.item == "WINDOW SCHEDULE"
    assert "Schedule type: BAY ORIEL" in three.check
