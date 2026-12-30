"""A pipe through something drawn on the structural sheet that the app cannot name is one "Check on site" item with its picture.

Everything is drawn here: a structural sheet as a real (made) drawing file, pipes and the architect's plan as rows. The path is
the product's own: the sheet is read, the pass hands over what it could not name, the clash check tests the pipes against it."""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("pypdfium2")
from lib import plan_clash as C, plan_page, plan_structural_concrete as SC  # noqa: E402
from tests.test_clash_concrete_rules import A3, A5, PAGES, REG, SCALES, stack, struct  # noqa: E402

W, H = 1000, 700
S3 = {"page_id": "s3", "sheet_number": "S-202.00"}
PAIR_REG = dict(REG, dx=0.0, dy=0.0)
ONE = "A pipe goes through what looks like a filled shape on S-202. The app does not know this drawing style: look at it on the structural plan, S-202."


def sheet(tmp_path, body: str, layer: str = "", name: str = "sheet"):
    """`layer`: the CAD layer everything in the body is on."""
    body = f"/OC /L0 BDC\n{body}EMC\n" if layer else body
    text = "".join(f"BT /F1 9 Tf 1 0 0 1 {x} {H - 660} Tm ({t}) Tj ET\n" for t, x in (('3/16"', 700), ("=", 728), ("1'-0\"", 740)))
    data = (text + f"q 1 0 0 -1 0 {H} cm\n" + body + "Q\n").encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> {'/Properties << /L0 6 0 R >>' if layer else ''} >> >>".encode(),
            b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    if layer:
        objs[0] = b"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [6 0 R] /D << /Order [6 0 R] /ON [6 0 R] >> >> >>"
        objs.append(f"<< /Type /OCG /Name ({layer}) >>".encode())
    out, at = b"%PDF-1.5\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    n = len(objs) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % n + b"".join(b"%010d 00000 n \n" % a for a in at)
    f = tmp_path / f"{name}.pdf"
    f.write_bytes(out + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (n, x))
    return plan_page.open_page(str(f), 1)


def grey(x, y, w=27.0, h=27.0):
    """A plain shaded square: no texture, no hatching, no tag. No reader has a name for it."""
    return f"0.75 g {x} {y} {w} {h} re f\n"


def black(*p):
    return "0 g " + " ".join(f"{a} {b} {'l' if i else 'm'}" for i, (a, b) in enumerate(p)) + " h f\n"


def check(tmp_path, body, plumbing):
    got = SC.read_concrete(sheet(tmp_path, body))
    assert abs(got["evidence"]["ppi"] - 1.125) < 0.01
    left = SC.ink_left(got, got["elements"]) if hasattr(SC, "ink_left") else []
    pair = {"s": "S-202.00", "a": "A-103", "level": "FLOOR_3", "s_sheet": dict(S3), "a_sheet": dict(A3), "registration": PAIR_REG,
            "reader": "concrete", "elements": 1, "marks_checked": True, "ppi": 1.125, "unread_areas": got["unread_areas"] + got["fill_areas"] + left,
            "ink_looked": got["ink_areas"] is not None}
    # (one column far from everything: the floor has a structure to compare with)
    rows = [dict(struct("column", [[900, 600], [920, 600], [920, 620], [900, 620]]), s_sheet=dict(S3))]
    skips = C.skipped_shapes({"t": {"rows": rows, "summary": {"pairs": [pair]}}})
    return got, C.check_gated(rows, plumbing, PAGES, scales=SCALES, skips=skips)


def shown(res):
    rows = C.pass_rows(res, project_id="p", company_id="c", now=datetime(2026, 12, 23, tzinfo=timezone.utc))
    return [n for n in C.route_payload(rows)["not_checked"] if n.get("crosses")], rows


def floor3(res):
    (row,) = [f for f in res["floors"] if f["floor"] == "3"]
    return row


def test_three_pipes_in_one_shaded_area_are_one_item_in_plain_words_with_its_picture(tmp_path):
    _got, res = check(tmp_path, grey(300, 300), [stack(308 + 6 * i, 312, 2.0, tag=f"SS-{i}") for i in range(3)])
    items, _rows = shown(res)
    assert len(items) == 1
    it = items[0]
    assert it["what"].startswith("Check on site: ") and "A-103" in it["what"]
    assert it["why"].startswith(ONE)
    c = it["crop"]
    assert c["page_id"] == "a3" and len(c["marks"]) == 3 and c["tint"]
    xs, ys = [q[0] for p in c["tint"] for q in p], [q[1] for p in c["tint"] for q in p]
    assert max(abs(min(xs) - 300), abs(max(xs) - 327), abs(min(ys) - 300), abs(max(ys) - 327)) < 1.5
    assert c["box"][0] < 300 < 327 < c["box"][2]


def test_an_empty_outline_on_something_solid_is_called_an_outline(tmp_path):
    _got, res = check(tmp_path, grey(327, 300) + "0.5 w 0.4 G 300 300 27 27 re S\n", [stack(313, 313, 2.0)])
    items, _rows = shown(res)
    assert [i["why"].split(" Crosses")[0] for i in items] == [ONE.replace("a filled shape", "an empty outline")]


def test_one_picture_holds_every_mark_of_a_large_area(tmp_path):
    _got, res = check(tmp_path, grey(100, 300, 700, 40), [stack(110, 320, 2.0), stack(780, 320, 2.0, tag="SS-2")])
    (it,), _rows = shown(res)
    b = it["crop"]["box"]
    assert len(it["crop"]["marks"]) == 2 and all(b[0] < x < b[2] and b[1] < y < b[3] for x, y, _r in it["crop"]["marks"])


def test_a_place_no_pipe_crosses_is_no_item_and_the_floor_line_does_not_name_it(tmp_path):
    _got, res = check(tmp_path, grey(300, 300), [stack(500, 313, 2.0)])
    assert shown(res)[0] == []
    assert not any("cannot name" in g for g in floor3(res)["gaps"])


def test_the_floor_line_says_so_when_such_a_place_exists(tmp_path):
    _got, res = check(tmp_path, grey(300, 300) + grey(400, 300), [stack(313, 313, 2.0), stack(413, 313, 2.0)])
    f = floor3(res)
    assert f["status"] == "partial"
    assert any("2 places to check on site: a pipe or sleeve goes through an area the app cannot name" in g for g in f["gaps"])


@pytest.mark.parametrize("n", [1, 3, 4, 11])
def test_at_most_three_places_are_listed_for_a_sheet_and_the_rest_are_one_line_with_the_true_count(tmp_path, n):
    body, pipes = "", []
    for i in range(n):
        x, y = 80 + 75 * i, 150 + 40 * (i % 3)
        body += grey(x, y)
        pipes += [stack(x + 6 + 7 * k, y + 13, 1.5, tag=f"SS-{i}-{k}") for k in range(3 if i >= n - 3 else 1)]
    _got, res = check(tmp_path, body, pipes)
    items, rows = shown(res)
    one, more = [i for i in items if not i.get("places")], [i for i in items if i.get("places")]
    assert len(one) == min(n, 3) and all(len(i["crop"]["marks"]) == 3 for i in one)      # those with the most pipes
    assert C.route_payload(rows)["summary"]["headline"] == f"Nothing found yet, {n} place{'s' if n > 1 else ''} to check on site"
    assert any(f"{n} place{'s' if n > 1 else ''} to check on site" in g for g in floor3(res)["gaps"])
    assert len(more) == (n > 3) and len({i["id"] for i in items}) == len(items)
    for m in more:
        assert m["places"] == n - 3 and "does not know" in m["why"] and f"through {n} shapes on S-202" in m["why"] and f"{n - 3} more" in m["why"]
        b = m["crop"]["box"]
        assert len(m["crop"]["marks"]) == n - 3 and len(m["crop"]["tint"]) == n - 3
        assert all(b[0] < x < b[2] and b[1] < y < b[3] for x, y, _r in m["crop"]["marks"])


def test_a_shape_under_two_plans_of_the_architect_is_one_place(tmp_path):
    left = SC.read_concrete(sheet(tmp_path, grey(300, 300)))["ink_areas"]
    pairs = [{"s": "S-202.00", "a": a["sheet_number"], "levels": lv, "level": lv[0], "s_sheet": dict(S3), "a_sheet": dict(a), "registration": PAIR_REG,
              "reader": "concrete", "elements": 1, "marks_checked": True, "ppi": 1.125, "unread_areas": left, "ink_looked": True}
             for a, lv in ((A3, ["FLOOR_3"]), (A5, ["FLOOR_5", "FLOOR_6", "FLOOR_7"]))]
    rows = [dict(struct("column", [[900, 600], [920, 600], [920, 620], [900, 620]]), s_sheet=dict(S3))]
    skips = C.skipped_shapes({"t": {"rows": rows, "summary": {"pairs": pairs}}})
    pipes = [stack(313, 313, 2.0), stack(313, 313, 2.0, a=A5, p=("p5", "P-105"))]
    alone = [shown(C.check_gated(rows, [p], PAGES, scales=SCALES, skips=skips))[0] for p in pipes]
    assert [len(v) for v in alone] == [1, 1]
    (it,), served = shown(C.check_gated(rows, pipes, PAGES, scales=SCALES, skips=skips))
    assert "3" in it["what"] and "7" in it["what"]                 # every floor it is on
    assert C.route_payload(served)["summary"]["headline"].endswith("1 place to check on site")


def test_a_solid_black_letter_or_pointer_is_no_filled_area_and_a_solid_black_column_is(tmp_path):
    dot = [(400 + 5 * math.cos(math.pi * k / 12), 300 + 5 * math.sin(math.pi * k / 12)) for k in range(24)]
    notes = "1.4 w 0 G 330 300 m 470 300 l S 0.3 w 400 240 m 400 360 l S\n" + black(*dot) \
        + black((400, 240), (396, 252), (400, 250), (404, 252)) + black((400, 360), (396, 348), (400, 350), (404, 348))
    got = SC.read_concrete(sheet(tmp_path, notes + black((600, 300), (627, 300), (627, 327), (600, 327))))
    assert [a["style"] for a in got["fill_areas"]] == ["solid black fill"]
    assert abs(got["fill_areas"][0]["box"][0] - 600) < 1
    pipes = [stack(400, 300, 2.0), stack(613, 313, 2.0)]
    _got, res = check(tmp_path, notes + black((600, 300), (627, 300), (627, 327), (600, 327)), pipes)
    items, _rows = shown(res)
    assert len(items) == 1 and abs(items[0]["crop"]["marks"][0][0] - 613) < 1


def test_the_place_of_a_member_that_was_dropped_is_looked_at_again():
    sq = lambda x: [[x, 0.0], [x + 20, 0.0], [x + 20, 20.0], [x, 20.0]]
    got = {"ink_areas": [], "ink_named": [sq(0), sq(100)], "evidence": {"ppi": 1.0}}
    left = SC.ink_left(got, [{"polygon": sq(0)}])
    assert [a["box"] for a in left] == [[100.0, 0.0, 120.0, 20.0]] and left[0]["polys"] and left[0]["ink"]
    assert SC.ink_left({"ink_areas": None, "ink_named": [sq(0)]}, []) == []


def test_a_page_with_no_drawing_file_behind_it_is_said_not_to_be_looked_at():
    from tests.test_a_concrete_frame_is_read_from_its_own_geometry import FakePage, column_at
    assert SC.read_concrete(FakePage(column_at(100, 100)))["ink_areas"] is None


@pytest.mark.parametrize("layer", ["", "S-FOOTING"])
def test_a_sheet_with_layer_names_is_looked_at_like_one_without(tmp_path, monkeypatch, layer):
    """Through the pass itself: the sheets are paired by title, read, and handed to the clash check."""
    from lib import plan_structural as S
    pages = [{"page_id": "a3", "sheet_number": "A-103", "sheet_title": "3RD FLOOR PLAN"}, {"page_id": "s3", "sheet_number": "S-202.00", "sheet_title": "3RD FLOOR FRAMING PLAN"}]
    monkeypatch.setattr(S, "register_pair", lambda *a, **k: dict(PAIR_REG))
    got = S.run_track(pages, lambda p: sheet(tmp_path, grey(300, 300) if p["page_id"] == "s3" else grey(10, 10), layer, str(p["page_id"])), track="t")
    (pair,) = got["summary"]["pairs"]
    assert pair["ink_looked"] is True and len([a for a in pair["unread_areas"] if a.get("ink")]) == 1
    pair["registration"] = dict(PAIR_REG)
    rows = [dict(struct("column", [[900, 600], [920, 600], [920, 620], [900, 620]]), s_sheet=dict(S3), track="t")]
    skips = C.skipped_shapes({"t": {"rows": rows, "summary": got["summary"]}})
    res = C.check_gated(rows, [dict(stack(313, 313, 2.0), track="t")], PAGES, scales=SCALES, skips=skips)
    (it,), served = shown(res)
    assert it["why"].startswith(ONE)
    assert any(n.get("style_note") == "kinds" and "S-202" in n["why"] for n in C.route_payload(served)["not_checked"])


def test_a_layered_sheet_that_prints_no_scale_is_said_not_to_be_looked_at(tmp_path, monkeypatch):
    from lib import plan_structural as S
    page = sheet(tmp_path, grey(300, 300), "S-FOOTING")
    assert S.read_structure(page)["ink_areas"]
    monkeypatch.setattr(SC, "printed_scales", lambda page: set())
    assert S.read_structure(page)["ink_areas"] is None


def dashed_band(x, y, w=50, h=14):
    """Hatching between dashed edges: the older reader has a name for this one."""
    out = f"[9 3] 0 d 0.5 w 0 G {x} {y} {w} {h} re S [] 0 d 0.12 w\n"
    for k in range(x - h + 6, x + w, 6):
        a, b = max(k, x), min(k + h, x + w)
        out += f"{a} {y + h - (a - k)} m {b} {y + h - (b - k)} l S\n" if b - a > 1 else ""
    return out


@pytest.mark.parametrize("draw, words", [(dashed_band, "a hatched shape"), (lambda x, y: black((x, y), (x + 18, y), (x + 18, y + 27), (x, y + 27)), "a filled shape")])
def test_hatched_and_black_areas_share_the_three_places_and_their_words(tmp_path, draw, words):
    at = [(80 + 110 * i, 150 + 60 * (i % 3)) for i in range(5)]
    got, res = check(tmp_path, "".join(draw(x, y) for x, y in at) + grey(300, 450) + grey(500, 450),
                     [stack(x + 9, y + 7, 1.5, tag=f"SS-{i}") for i, (x, y) in enumerate(at)] + [stack(313, 463, 1.5, tag="G1"), stack(513, 463, 1.5, tag="G2")])
    assert len(got["fill_areas"]) == 5
    items, rows = shown(res)
    one, more = [i for i in items if not i.get("places")], [i for i in items if i.get("places")]
    # (the hatched ones share a line and the solid ones another: a question about that hatching stands for the first, lib.plan_hatch_meaning)
    assert len(one) == 3 and sorted(m["places"] for m in more) == ([1, 3] if draw is dashed_band else [4]) and all("through 7 shapes on S-202" in m["why"] for m in more)
    assert all("The app does not know this drawing style: look at it on the structural plan, S-202." in i["why"] for i in one)
    assert C.route_payload(rows)["summary"]["headline"] == "Nothing found yet, 7 places to check on site"
    assert any("7 places to check on site" in g for g in floor3(res)["gaps"])
    alone, _rows = shown(check(tmp_path, draw(80, 150), [stack(89, 157, 1.5)])[1])
    assert len(alone) == 1 and alone[0]["what"].startswith("Check on site: ") and f"what looks like {words} on S-202" in alone[0]["why"]


@pytest.mark.parametrize("t, bars", [(10, 2), (12, 3), (8, 3), (5, 0)])
def test_a_long_thin_wall_with_bars_along_it_is_no_floor_opening(tmp_path, t, bars):
    """The diagonal of a long thin outline runs almost along its sides: they, and the bars in it, are not the cross of an opening."""
    w, h = 130 * 1.125, t * 1.125
    body = f"0.7 w 0 G 300 300 {w} {h} re S 0.4 w\n" + "".join(f"301 {300 + h * (k + 1) / (bars + 1)} m {299 + w} {300 + h * (k + 1) / (bars + 1)} l S\n" for k in range(bars))
    got, _res = check(tmp_path, body + grey(300 - 27, 300), [])
    assert not [e for e in got["elements"] if e["element"] == "slab_opening"]
    cross = f"300 300 m {300 + w} {300 + h} l S 300 {300 + h} m {300 + w} 300 l S\n"
    got, _res = check(tmp_path, body + cross, [])
    assert [e["element"] for e in got["elements"]] == ["slab_opening"]
