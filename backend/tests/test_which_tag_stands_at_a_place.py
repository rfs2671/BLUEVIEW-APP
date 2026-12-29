""""HP-1" may be "PTHP-1" with its first letters lost. Only evidence at the place itself says which, and a place is counted once."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from lib import plan_search as S

FAN, WALL = (35.0, 10.0), (46.0, 20.0)          # the two types' drawn symbols


def glyph(label, i, page="m", at=(0.0, 0.0), size=None, said=None, quote=None, sym=None, w=None, **more):
    x, y = at
    size = size or (WALL if label.startswith("PT") else FAN)
    said = said if said is not None else ("(0.75-TON)" if label.startswith("PT") else "(1.0-TON)")
    w = w or 6.0 * len(label)
    return {"project_id": "p", "page_id": page, "record_type": "glyph", "tier": S._GLYPH_TIER, "label": label, "glyph_status": "resolved", "ordinal": i,
            "sheet_number": {"m": "M-104.00", "c": "M-100.00"}[page], "sheet_title": {"m": "FOURTH FLOOR HVAC PLAN", "c": "CELLAR HVAC PLAN"}[page],
            "unit": None, "file_id": "f", "page_number": {"m": 4, "c": 1}[page], "bbox": [x, y, x + w, y + 10], "quote": quote or f"{said} {label}".strip(),
            "payload": {"family": "PTAC SCHEDULE" if label.startswith("PT") else "FAN COIL SCHEDULE", "label_at": [x + w / 2, y + 5], "track": "filed",
                        "placement": "sheet", "symbol_bbox": sym or [x, y - 30, x + size[0], y - 30 + size[1]], **more}}


CELLAR = [glyph("HP-1", 100 + i, "c", (200.0 * i, 50.0)) for i in range(3)]
FLOOR = [glyph("PTHP-1", i, at=(200.0 * i, 400.0)) for i in range(4)]


def book(rows):
    fams = {"PTAC SCHEDULE": ["PTHP-1"], "FAN COIL SCHEDULE": ["HP-1"]}
    cs = []
    for n, tags in fams.items():
        c = S.glyph_census("family", "p", ["m", "c"], 0, family=n, tags=tags, track="filed")
        cs.append(dict(c, count=sum(S.glyph_in_census(r, c) for r in rows)))
    return S.glyph_books(rows + cs + [S.glyph_census("refusals", "p", ["m", "c"], 0, track="filed")]).totals


def counts(rows):
    b = book(rows)
    return {t: S._building_count(b, b.families[n], [t]) for n, t in (("PTAC SCHEDULE", "PTHP-1"), ("FAN COIL SCHEDULE", "HP-1"))}


def test_a_second_look_at_a_longer_tag_is_counted_once_as_the_longer_tag():
    """the end of the tag, read again at the edge of the next picture: the same print and the same symbol"""
    whole = glyph("PTHP-1", 9, at=(900.0, 400.0), said="", w=31.0)
    end = glyph("HP-1", 10, at=(912.0, 399.6), said="", w=22.0, sym=whole["payload"]["symbol_bbox"])
    assert counts(CELLAR + FLOOR + [whole, end]) == {"PTHP-1": 5, "HP-1": 3}


def test_a_longer_tag_that_nothing_else_located_is_one_of_the_longer_tags():
    cut = glyph("HP-1", 10, at=(900.0, 400.0), size=WALL, said="(0.75-TON)")
    assert counts(CELLAR + FLOOR + [cut]) == {"PTHP-1": 5, "HP-1": 3}
    twice = dict(cut, ordinal=11, payload=dict(cut["payload"], family="COIL SCHEDULE"))            # the short tag read under two schedules' names
    b = book(CELLAR + FLOOR + [cut, twice])
    assert len(b.families["PTAC SCHEDULE"].rows) == 5


def test_a_short_tag_with_its_own_rating_and_symbol_is_whole():
    assert counts(CELLAR + FLOOR + [glyph("HP-1", 10, at=(900.0, 400.0))]) == {"PTHP-1": 4, "HP-1": 4}


@pytest.mark.parametrize("doubt", [
    glyph("HP-1", 10, at=(900.0, 400.0), said=""),                                       # nothing printed beside it
    glyph("HP-1", 10, at=(900.0, 400.0), size=WALL),                                     # the one's symbol, the other's rating
    glyph("HP-1", 10, at=(900.0, 400.0), said="(0.75-TON)"),                             # and the other way round
    glyph("HP-1", 10, at=(900.0, 400.0), size=(60.0, 60.0), said="(0.75-TON)"),          # a symbol neither has
    glyph("HP-1", 10, at=(610.0, 404.0), size=WALL, said="(0.75-TON)"),                  # a longer tag stands there too, but it is not one print
], ids=["no rating", "their symbol", "their rating", "another symbol", "beside one"])
def test_less_than_that_settles_nothing(doubt):
    got = book(CELLAR + FLOOR + [doubt])
    assert counts(CELLAR + FLOOR + [doubt]) == {"PTHP-1": 4, "HP-1": None}
    assert "PTHP-1 with its first letters not read" in S._not_once(got.families["FAN COIL SCHEDULE"], ["HP-1"])[0]


def test_two_types_that_look_alike_are_not_told_apart_by_their_looks():
    cellar = [glyph("HP-1", 100 + i, "c", (200.0 * i, 50.0), size=WALL, said="(0.75-TON)") for i in range(3)]
    assert counts(cellar + FLOOR + [glyph("HP-1", 10, at=(900.0, 400.0), size=WALL, said="(0.75-TON)")])["HP-1"] is None


@pytest.mark.parametrize("ink, want", [("whole", {"PTHP-1": 4, "HP-1": 4}), ("PTHP-1", {"PTHP-1": 5, "HP-1": 3})])
def test_what_the_reading_saw_of_the_print_settles_it(ink, want):
    assert counts(CELLAR + FLOOR + [glyph("HP-1", 10, at=(900.0, 400.0), said="", tag_end=ink)]) == want


def test_a_tag_in_doubt_has_no_number_in_an_apartment_either():
    r = glyph("HP-1", 10, at=(900.0, 400.0), said="", units={"tags": ["4A"], "multi_level": {}})
    b = book(CELLAR + FLOOR + [dict(r, unit="4A")])
    b = b._replace(units={"104.00": ["4A"]}, multi={"104.00": {}})
    k = S._row_floor(r)
    b = b._replace(units={k: ["4A"]}, multi={k: {}})
    assert S._apartment_count(b, b.families["FAN COIL SCHEDULE"], ["HP-1"], "4A") is None


# ── the print, while the drawings are read ─────────────────────────────────

class Page:
    """a made-up sheet: print at 10 points, 400 dots an inch"""
    width, height = 400.0, 100.0

    def __init__(self, text, x=150.0, grey=0, line=None):
        k = 400 / 72
        self.img = Image.new("RGB", (int(self.width * k), int(self.height * k)), "white")
        d = ImageDraw.Draw(self.img)
        font = ImageFont.load_default(size=int(13 * k))
        end = d.textlength(text, font=font)
        d.text((x * k, 40 * k), text, fill=(grey,) * 3, font=font)
        if line:
            d.line([v * k for v in line], fill=(170,) * 3, width=6)
        tail = d.textlength(text[-4:], font=font)
        box = d.textbbox((x * k, 40 * k), text, font=font)
        self.tag = ((x * k + end - tail) / k, box[1] / k, box[2] / k, box[3] / k)

    def render(self, clip, dpi):
        k = 400 / 72
        return self.img.crop(tuple(int(round(v * k)) for v in clip))


def look(page, reads=()):
    from lib import plan_tag_ends
    return plan_tag_ends.look(page, page.tag, "HP-1", ["PTHP-1"], lambda png: reads)


@pytest.mark.parametrize("grey", [0, 120, 180])
def test_blank_paper_before_the_first_letter_proves_the_short_tag(grey):
    assert look(Page("HP-1", grey=grey)) == "whole"
    assert look(Page("PTHP-1", grey=grey)) is None               # (nothing read there: in doubt, never whole)


@pytest.mark.parametrize("longer", ["IHP-1", "KHP-1", "PT-HP-1"])
def test_one_lost_letter_is_enough_to_leave_it_in_doubt(longer):
    assert look(Page(longer)) is None


def test_a_line_before_the_tag_leaves_it_in_doubt():
    p = Page("HP-1")
    assert look(Page("HP-1", line=(p.tag[0] - 3, 30, p.tag[0] - 3, 70))) is None


def test_the_longer_tag_read_at_the_place_proves_it_cut():
    p = Page("PTHP-1")
    k, h = 400 / 72, p.tag[3] - p.tag[1]
    left, top = p.tag[0] - 5 * h, p.tag[1] - 2 * h
    line = lambda down: ((150 - left) * k, (p.tag[1] - top + down) * k, (p.tag[2] - left) * k, (p.tag[3] - top + down) * k)  # noqa: E731
    q = [(0, 0, "PTHP-1", line(0))]
    assert look(p, q) == "PTHP-1"
    assert look(p, [(0, 0, "PTHP-1", line(1.5 * h))]) is None                                  # another line's says nothing of this one
    assert look(p, [(0, 0, "PTHP-1", (0, *line(0)[1:2], 40, line(0)[3]))]) is None             # nor one further left


def test_every_place_of_a_reading_is_looked_at_and_a_failure_costs_only_its_own():
    from lib import plan_tag_ends
    rows = [dict(glyph("HP-1", 1), page_id="a"), dict(glyph("HP-1", 2), page_id="b"), dict(glyph("PTHP-1", 3), page_id="a")]
    page = Page("HP-1")
    for r in rows:
        r["payload"]["label_at"] = [(page.tag[0] + page.tag[2]) / 2, (page.tag[1] + page.tag[3]) / 2]
    reads = [("HP-1", *rows[0]["payload"]["label_at"], page.tag)]

    def opened(p):
        if p["page_id"] == "b":
            raise ValueError("no such page")
        return page
    n = plan_tag_ends.at_reading(rows, {"a": reads, "b": reads}, [{"page_id": "a"}, {"page_id": "b"}], ["HP-1", "PTHP-1"], opened, lambda png: [])
    assert n == 1 and [r["payload"].get("tag_end") for r in rows] == ["whole", None, None]
