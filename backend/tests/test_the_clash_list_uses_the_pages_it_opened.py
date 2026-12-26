"""A reading is judged only by the pages it used. The comparison of the clash list can run in a process of its own: the pages opened there
count like any other, and the files handed over to it are no use of a page. A page opened only to see whether it is a sleeve sheet counts
when it is one."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_clash_run as run  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from tests.test_clash_does_not_hold_up_the_server import _job  # noqa: E402

pymupdf = pytest.importorskip("pymupdf")


@pytest.mark.parametrize("missing", [False, True])
def test_the_process_says_which_pages_it_opened(missing, tmp_path, monkeypatch):
    from lib.plan_page import PlanPage
    pdf = tmp_path / "x.pdf"
    doc = pymupdf.open()
    doc.new_page(width=800, height=600)
    doc.save(str(pdf))
    _run, job = _job()
    #: a permit of the same job, which no check looks at
    job["pages"] = [*job["pages"], {"page_id": "permit", "file_id": "other", "page_number": 1, "file_name": "permit.pdf", "sheet_number": None,
                                    "sheet_title": "BUILDING PERMIT"}]
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 64 << 30)
    looked = []

    def look(page):
        looked.append(page["page_id"])
        if missing and page["file_id"] == "x":
            raise FileNotFoundError("gone")
        return PlanPage(str(pdf), 1, cache_dir=str(tmp_path))
    out = asyncio.run(run.run(job, lambda p: pytest.fail("handing the files over is no use of a page"), str(tmp_path), look=look))
    assert out["result"]["flags"] and "permit" in looked
    assert out["opened"] and "permit" not in out["opened"] and set(out["opened"]) <= {p["page_id"] for p in job["pages"]}
    assert out["unfetched"] == (["x"] if missing else [])


@pytest.mark.parametrize("missing", [False, True])
def test_the_sleeve_drawings_process_says_it_too(missing, tmp_path, monkeypatch):
    import test_sleeve_shop_drawing_places as M
    from lib import plan_sleeve_store as S
    from lib.plan_page import PlanPage
    pdf = tmp_path / "x.pdf"
    doc = pymupdf.open()
    doc.new_page(width=800, height=600)
    doc.save(str(pdf))
    pages = [{"page_id": p + f, "file_id": "x", "page_number": 1, "file_name": "x.pdf"} for p, fs in (("A", "123"), ("P-10", "123"), ("S", "2")) for f in fs]
    pages.append({"page_id": "permit", "file_id": "other", "page_number": 1, "file_name": "permit.pdf", "sheet_number": None, "sheet_title": "BUILDING PERMIT"})
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 64 << 30)
    looked = []

    def look(page):
        looked.append(page["page_id"])
        if missing and page["file_id"] == "x":
            raise FileNotFoundError("gone")
        return PlanPage(str(pdf), 1, cache_dir=str(tmp_path))
    job = S.job_of([("filed", pages)], M.building(), M.columns("2"), None)
    out = asyncio.run(S.make(job, lambda p: pytest.fail("handing the files over is no use of a page"), str(tmp_path), look=look))
    assert "permit" in looked and out["docs"] and out["docs"][0]["record_type"] == S.R_INPUT
    assert out["opened"] and set(out["opened"]) <= {p["page_id"] for p in pages if p["file_id"] == "x"}
    assert out["unfetched"] == (["x"] if missing else [])
    # no room for a second reader: its pages are opened, and counted, by the reading's own
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 0)
    used = []
    asyncio.run(S.make(job, lambda p: used.append(p["page_id"]) or look(p), str(tmp_path), look=lambda p: pytest.fail("nothing is handed over")))
    assert set(used) == set(out["opened"])


class _Page:
    drawings, words = (), [("PERMIT", 10.0, 10.0)]
    directed_word_boxes = [("PERMIT", 10.0, 10.0, 60.0, 20.0, "ltr")]

    def close(self):
        pass


@pytest.mark.parametrize("sleeves", [False, True])
def test_a_page_with_no_title_counts_only_when_it_is_a_sleeve_sheet(sleeves, monkeypatch):
    page = {"page_id": "p", "file_id": "f", "page_number": 1, "sheet_number": None, "sheet_title": None}
    monkeypatch.setattr(SL, "is_sleeve_sheet", lambda *a: (sleeves, "" if sleeves else "the title does not name sleeves"))
    used, looked = [], []
    out = SL.read_sleeve_sheets([("t", [page])], lambda p: used.append(p["page_id"]) or _Page(), look=lambda p: looked.append(p["page_id"]) or _Page())
    assert looked == ["p"] and used == (["p"] if sleeves else [])
    assert len(out["sheets"]) == (1 if sleeves else 0)              # a sleeve sheet that names no floor is refused by name


def test_a_sheet_titled_for_sleeves_counts_when_it_is_opened():
    page = {"page_id": "p", "file_id": "f", "page_number": 1, "sheet_number": "SL-1", "sheet_title": "4TH FLOOR SLEEVES"}
    used = []
    SL.read_sleeve_sheets([("t", [page])], lambda p: used.append(p["page_id"]) or _Page(), look=lambda p: pytest.fail("not only looked at"))
    assert used == ["p"]


def test_an_untitled_page_whose_pdf_is_gone_is_named():
    def look(_p):
        raise FileNotFoundError("no copy")
    page = {"page_id": "p", "file_id": "f", "page_number": 1, "sheet_number": None, "sheet_title": None}
    (row,) = SL.read_sleeve_sheets([("t", [page])], lambda p: pytest.fail("opened"), look=look)["sheets"]
    assert row["status"] == "refused" and "could not be opened" in row["reason"]


def test_the_reading_takes_over_what_the_comparison_opened():
    """The comparison says which pages it opened and which files it could not get: the reading must add both to its own, or a page changed
    meanwhile is never noticed."""
    import re
    src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
    src = src[src.index("async def _plan_glyph_pass"):]
    call = re.search(r"clash_run = await _clash_run\.run\(([^\n]*)\)\n(.*?)for what, err in clash_run\[\"trouble\"\]", src, re.S)
    assert call and "look=look_at" in call.group(1)
    code = "\n".join(line.split("#")[0] for line in call.group(2).splitlines())
    assert re.search(r"\bopened\.update\(clash_run\.get\(\"opened\"\)", code) and re.search(r"\bunfetched\.update\(clash_run\.get\(\"unfetched\"\)", code)
