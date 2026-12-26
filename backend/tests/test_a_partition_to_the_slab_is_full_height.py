"""A wall-type DETAIL that labels the partition's head "BOTTOM OF SLAB" draws a full-height wall: a printed fact, read from the
text layer by position. A ceiling detail, a concrete wall and a slab-edge detail are not one. Invented data."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_deck_height as dh  # noqa: E402


def row(quote, x, y, title="DETAILS", page="p1"):
    return {"record_type": "text", "quote": quote, "bbox": [x, y, x + 6 * len(quote), y + 8], "page_id": page,
            "sheet_number": "A-300.00", "sheet_title": title, "page_number": 3, "file_id": "f", "source": "text_layer"}


def detail(x, head, title, layers="2 LAYERS OF 5/8\" G.W.B TYPE 'X' EACH SIDE OF 3 5/8\" METAL STUD", sheet="DETAILS"):
    return [row(head, x + 60, 128, sheet), row("TOP OF SLAB", x + 60, 380, sheet), row(title, x, 428, sheet),
            row("PARTITION TO BE AS FOLLOWS:", x + 6, 481, sheet), row(layers, x + 6, 491, sheet)]


def test_a_partition_drawn_to_the_bottom_of_the_slab_is_full_height():
    got = dh.full_height_types(detail(300, "BOTTOM OF SLAB", "2 HR. FIRE RATED INTERIOR NON-BEARING PARTITION"))
    assert [t["title"] for t in got] == ["2 HR. FIRE RATED INTERIOR NON-BEARING PARTITION"]
    assert got[0]["layers_side1"] == 2 and got[0]["layers_side2"] == 2 and got[0]["tags"] == []
    assert "BOTTOM OF SLAB" in got[0]["quote"]


def test_two_details_side_by_side_are_two_types_each_with_its_own_title():
    rows = detail(300, "CAULK & REINFORCED TAPE BOTTOM OF SLAB", "PARTITION FOR PUBLIC STAIRWELL") \
        + detail(900, "BOTTOM OF SLAB", "LOAD-BEARING WALL")
    assert sorted(t["title"] for t in dh.full_height_types(rows)) == ["LOAD-BEARING WALL", "PARTITION FOR PUBLIC STAIRWELL"]


def test_not_a_ceiling_a_concrete_wall_a_slab_edge_or_another_kind_of_sheet():
    for title in ("1 HR FIRE RATED CEILING PARTITION", "CAST-IN-PLACE CONCRETE SHEAR WALL", "SLAB EDGE DETAIL", "ROOF PLAN"):
        assert dh.full_height_types(detail(300, "BOTTOM OF SLAB", title)) == [], title
    assert dh.full_height_types(detail(300, "BOTTOM OF SLAB", "INTERIOR PARTITION", sheet="FIRST FLOOR PLAN")) == []
    assert dh.full_height_types([row("BOTTOM OF SLAB", 360, 128)]) == []
    assert dh.full_height_types([row("UNDERSIDE OF DECK", 360, 128), row("INTERIOR PARTITION", 300, 428)]) == []


def test_the_rows_the_detail_reader_uses_are_retrieved():
    import re
    assert re.search(dh.retrieval_regex(), "BOTTOM OF SLAB", re.I)
    ctx = dh.legend_context_regex()
    for q in ("PARTITION FOR PUBLIC STAIRWELL", "2 LAYERS OF 5/8\" G.W.B EACH SIDE"):
        assert re.search(ctx, q, re.I), q


def test_masonry_equivalent_is_a_rating_not_a_masonry_wall():
    import re
    from lib import plan_deck_height as dh
    assert not re.search(dh._DETAIL_NOT, "1 HR. MASONRY EQUIVALENT INTERIOR PARTITION")
    assert re.search(dh._DETAIL_NOT, "MASONRY PARTITION") and re.search(dh._DETAIL_NOT, "MASONRY INTERIOR PARTITION")
