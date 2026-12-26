"""A page with more drawn objects than can be parsed is not parsed at all, and the takeoff says which page it is."""
import importlib
import types

import pytest

fitz = pytest.importorskip("fitz")


def _pdf(tmp_path, lines=40):
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    page.insert_text((50, 50), "DOOR 36")
    for k in range(lines):
        page.draw_line((10, 60 + k * 2), (300, 60 + k * 2))
    path = str(tmp_path / "a.pdf")
    doc.save(path)
    return path


def test_a_dense_page_gives_no_ink_no_words_and_says_why(tmp_path, monkeypatch):
    pp = importlib.import_module("lib.plan_page")
    monkeypatch.setattr(pp, "TOO_DENSE_OBJECTS", 10)
    pg = pp.open_page(_pdf(tmp_path), 1)
    assert pg.too_dense and pg.drawings == [] and pg.directed_word_boxes == [] and pg.words == []
    assert pg.frame_refusal == pp.TOO_DENSE
    ppt = importlib.import_module("lib.plan_plan_tags")
    assert [i for i in ppt.page_items(pg, [], set(), []) if i.get("counted")] == []


def test_an_ordinary_page_is_read(tmp_path):
    pp = importlib.import_module("lib.plan_page")
    pg = pp.open_page(_pdf(tmp_path), 1)
    assert not pg.too_dense and pg.drawings and pg.words and pg.frame_refusal is None


def test_the_takeoff_names_the_page():
    pp = importlib.import_module("lib.plan_page")
    ex = importlib.import_module("lib.plan_takeoff_export")
    plain = importlib.import_module("lib.plan_takeoff_plain")
    rec = dict(pp.too_dense_health({"sheet_number": "Z-108.00", "page_number": 9}, "filed"), record_type="set_health")
    ctx = ex._Ctx([], None, {}, [], [])
    ex._unread_page_lines(ctx, [rec], types.SimpleNamespace(labels={}))
    (line,) = ctx.refused
    assert line.qty is None and line.sheets == "Z-108.00" and line.reason == pp.TOO_DENSE + " (sheet Z-108.00)"
    assert plain.short_reason("Doors & windows", line.reason) == pp.TOO_DENSE
    assert not ctx.out
