"""One printed table that two readers named differently is one schedule: its symbols are counted once, and no other schedule's count is
refused for it. Two tables that only share marks stay two."""
import pytest

from lib import plan_glyph_pass as G
from lib import plan_search as S

COLS = [{"header": "TAG", "role": "identifier"}, {"header": "SERVING"}, {"header": "MANUF"}, {"header": "MODEL", "role": "model"}, {"header": "CFM"}]


def row(mark, model="CUE-140", cfm="400", serves="BATHROOMS"):
    return [mark, serves, "MAKER", model, cfm]


def table(name, tier, rows, sheet="M-200.00"):
    return {"name": name, "tier": tier, "sheet_number": sheet, "columns": COLS, "rows": rows}


GRID = [row("TEF-1"), row("TEF-2", cfm="300"), row("KEF-1", "SQ-90", "600"), row("KEF-2", "SQ-91", "650")]


def marks(out):
    return {n: sorted(f["tags"]) for n, f in out.items() if f["tags"]}


@pytest.mark.parametrize("second", [GRID, GRID[:3]], ids=["same marks", "one row missed"])
def test_two_names_of_one_table_are_one_schedule(second):
    out = G.families([table("EXHAUST SCHEDULE", "ocr_grid_cell", GRID), table("EXHAUST FAN SCHEDULE", "vision_read", second)])
    assert marks(out) == {"EXHAUST SCHEDULE": ["KEF-1", "KEF-2", "TEF-1", "TEF-2"]}
    assert out["EXHAUST SCHEDULE"]["also_named"] == ["EXHAUST FAN SCHEDULE"]


def test_the_reading_with_every_mark_stays():
    out = G.families([table("EXHAUST SCHEDULE", "ocr_grid_cell", GRID[:2]), table("EXHAUST FAN SCHEDULE", "vision_read", GRID)])
    assert marks(out) == {"EXHAUST FAN SCHEDULE": ["KEF-1", "KEF-2", "TEF-1", "TEF-2"]}


def test_a_cell_read_two_ways_or_with_other_spaces_does_not_part_them():
    other = [["TEF-1", "BATH ROOMS", "MAKER", "CUE140", "(readings disagree)"], *GRID[1:]]
    assert len(marks(G.families([table("A SCHEDULE", "ocr_grid_cell", GRID), table("A FAN SCHEDULE", "vision_read", other)]))) == 1


@pytest.mark.parametrize("other", [
    table("SUPPLY FAN SCHEDULE", "vision_read", [row("TEF-1", "ZZ-1", "90", "LOBBY"), row("TEF-2", "ZZ-2", "95", "HALL")]),          # other things, same marks
    table("EXHAUST FAN SCHEDULE", "vision_read", GRID, sheet="M-201.00"),                                                             # another sheet
    table("EXHAUST FAN SCHEDULE", "ocr_grid_cell", GRID),                                                                              # one reader, two tables
    table("EXHAUST FAN SCHEDULE", "vision_read", GRID[:3] + [row("KEF-9", "SQ-99", "10")]),                                            # each has a mark of its own
], ids=["other rows", "other sheet", "same reader", "marks of their own"])
def test_what_is_not_proven_to_be_one_table_stays_two(other):
    out = G.families([table("EXHAUST SCHEDULE", "ocr_grid_cell", GRID), other])
    assert len(marks(out)) == 2 and not any(f.get("also_named") for f in out.values())


def test_a_proven_reading_is_never_filled_from_a_picture():
    out = G.families([table("EXHAUST SCHEDULE", "schedule_cell", GRID[:2]), table("EXHAUST FAN SCHEDULE", "vision_read", GRID)])
    assert len(marks(out)) == 2


# ── a pass from before the join located every symbol under both names ──────

def glyph(label, family, n, count, i):
    return {"project_id": "p", "page_id": "m", "record_type": "glyph", "tier": S._GLYPH_TIER, "label": label, "glyph_status": "resolved", "ordinal": i,
            "sheet_number": "M-111.00", "sheet_title": "ROOF HVAC PLAN", "unit": None, "file_id": "f", "page_number": 1, "bbox": [i, n, i + 1, n + 1],
            "payload": {"family": family, "mech_count": count, "label_at": [i, n], "track": "filed", "placement": "sheet"}}


STORED = ([glyph(m, "EXHAUST SCHEDULE", 0, 4, i) for i, m in enumerate(("TEF-1", "TEF-2", "KEF-1", "KEF-2"))]
          + [glyph(m, "EXHAUST FAN SCHEDULE", 0, 3, 10 + i) for i, m in enumerate(("TEF-1", "TEF-2", "KEF-1"))]
          + [glyph("PTAC-1", "PTAC SCHEDULE", 5, 2, 20 + i) for i in range(2)])


def evidence(fams):
    rows, censuses = [], []
    for name, f in fams.items():
        kw = {"also_named": f["also_named"]} if f.get("also_named") else {}
        c = S.glyph_census("family", "p", ["m"], 0, family=name, tags=f["tags"], track="filed", **kw)
        mine = [r for r in STORED if S.glyph_in_census(r, c)]
        rows += mine                    # as the server collects them: one query a schedule
        censuses.append(dict(c, count=len(mine)))
    return rows + censuses + [S.glyph_census("refusals", "p", ["m"], 0, track="filed")]


def test_symbols_stored_under_both_names_are_counted_once_and_refuse_nothing():
    fams = {n: f for n, f in G.families([table("EXHAUST SCHEDULE", "ocr_grid_cell", GRID), table("EXHAUST FAN SCHEDULE", "vision_read", GRID[:3]),
                                         table("PTAC SCHEDULE", "ocr_grid_cell", [row("PTAC-1")])]).items() if f["tags"]}
    book = S.glyph_books(evidence(fams)).totals
    assert not book.invariant, book.invariant
    assert {n: (f.why, len(f.rows)) for n, f in book.families.items()} == {"EXHAUST SCHEDULE": (None, 4), "PTAC SCHEDULE": (None, 2)}


def test_the_database_filter_says_the_same_as_its_python_twin():
    f = S.glyph_family_filter("p", ["m"], "EXHAUST SCHEDULE", ["TEF-1"], track="filed", also_named=["EXHAUST FAN SCHEDULE"])
    assert f["payload.family"] == {"$nin": ["EXHAUST FAN SCHEDULE"]}
    assert "payload.family" not in S.glyph_family_filter("p", ["m"], "EXHAUST SCHEDULE", ["TEF-1"], track="filed")


# ── a tag that may be the end of a longer one ──────────────────────────────

def short(extra=(), on="M-111.00"):
    """HP-1 three times in the cellar and once on a floor that is full of PTHP-1."""
    rows = [glyph("PTHP-1", "PTAC SCHEDULE", 5, 2, 20 + i) for i in range(2)]
    rows += [dict(glyph("HP-1", "FAN COIL SCHEDULE", 9, 4, 40 + i), page_id="c", sheet_number="M-100.00", sheet_title="CELLAR HVAC PLAN") for i in range(3)]
    return rows + [dict(glyph("HP-1", "FAN COIL SCHEDULE", 9, 4, 50), sheet_number=on), *extra]


def test_a_tag_that_is_the_end_of_a_longer_one_on_its_sheet_is_not_proven():
    rows = short()
    cut = S._cut_short(["HP-1"], [r for r in rows if r["label"] == "HP-1"], rows)
    longer, sheets = cut["HP-1"]
    assert longer == ["PTHP-1"] and set(sheets.values()) == {"M-111.00"}                     # the cellar's three are not in doubt
    fam = S.GlyphFamily("FAN COIL SCHEDULE", ["HP-1"], [r for r in rows if r["label"] == "HP-1"], None, cut=cut)
    why, where = S._not_once(fam, ["HP-1"])
    assert "PTHP-1 with its first letters not read" in why and len(where) == 1


@pytest.mark.parametrize("tags, other", [(["PTHP-1"], "HP-1"), (["HP-1"], "HP-11"), (["HP-1"], "HP-2")])
def test_a_whole_tag_is_never_in_doubt(tags, other):
    rows = [glyph(tags[0], "A SCHEDULE", 5, 1, 1), glyph(other, "B SCHEDULE", 9, 1, 2)]
    assert S._cut_short(tags, rows[:1], rows) == {}


@pytest.mark.parametrize("text, proven", [("EF-1\nKEF-1\nEF-1", True), ("EF-1 KEF-1", False), ("KEF-1 KEF-1 XEF-1", False), ("EF-10 EF-12", False), ("", False)])
def test_a_short_tag_the_sheets_own_text_prints_is_proven(text, proven):
    """Two of them located: the text has to print the whole tag twice, not the end of another."""
    rows = [glyph("EF-1", "FAN SCHEDULE", 1, 3, 1), glyph("EF-1", "FAN SCHEDULE", 1, 3, 2), glyph("KEF-1", "FAN SCHEDULE", 1, 3, 3)]
    ends = S.ends_of_others(rows)
    assert [r["label"] for r in ends] == ["EF-1", "EF-1"]
    S.said_in_text(ends, {"m": text})
    assert bool(S._cut_short(["EF-1"], rows[:2], rows)) is not proven


def test_a_sheet_in_two_drawing_sets_is_asked_once_for_each():
    rows = [glyph("EF-1", "FAN SCHEDULE", 1, 2, 1), glyph("KEF-1", "FAN SCHEDULE", 1, 2, 2)]
    rows += [dict(r, payload=dict(r["payload"], track="latest")) for r in rows]
    S.said_in_text(S.ends_of_others(rows), {"m": "EF-1 KEF-1"})
    assert [bool(r["payload"].get("in_text")) for r in rows] == [True, False, True, False]
