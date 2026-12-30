"""The sleeve drawing is made in a process of its own when there is memory for it. Handing it the files is no use of their pages; the pages it
opens there are. A reading is thrown away when a page it used is replaced or deleted, and only then (server._pages_used)."""
from __future__ import annotations

import asyncio
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_page, plan_set_health as H, plan_sleeve_store as SV  # noqa: E402

PAGES = [{"page_id": f"pg{i}", "file_id": f"f{i}", "file_name": f"{n}.pdf", "page_number": 1} for i, n in ((1, "PL"), (2, "permit"), (3, "lost"))]
JOB = {"tracks": [{"track": "filed", "plumbing": [], "structure": [], "holes": []}], "pages": PAGES}


class Page:
    def __init__(self, path, number, cache_dir=None):
        self.path = path

    def close(self):
        pass


def fetch(seen):
    def f(page):
        seen.append(page["page_id"])
        if page["file_name"] == "lost.pdf":
            raise OSError("not there")
        return Page(f"/x/{page['file_name']}", 1)
    return f


def read(wanted):
    def r(job, open_page, progress=None, lines=None):
        for p in job["pages"]:
            if p["page_id"] in wanted:
                try:
                    open_page(p).close()
                except Exception:
                    pass
        return ["a document"]
    return r


def made(monkeypatch, tmp_path, wanted, memory=64 << 30):
    counted, looked = [], []
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: memory)
    monkeypatch.setattr(H, "_stop_pool", lambda pool, _fine: pool.shutdown())
    monkeypatch.setattr(plan_page, "PlanPage", Page)
    monkeypatch.setattr(SV, "read", read(wanted))
    out = asyncio.run(SV.make(JOB, fetch(counted), str(tmp_path), make_pool=ThreadPoolExecutor, look=fetch(looked)))
    assert out.pop("docs") == ["a document"]
    assert out.pop("lines") == []                            # none was read: the stand-in reads no sheet
    return counted, looked, out


@pytest.mark.parametrize("wanted, files", [((), []), (("pg1",), []), (("pg1", "pg3"), ["f3"]), (("pg1", "pg2", "pg3"), ["f3"])])
def test_in_a_process_the_pages_it_opened_are_told_and_no_other(wanted, files, monkeypatch, tmp_path):
    counted, looked, told = made(monkeypatch, tmp_path, wanted)
    assert counted == []                                     # nothing was counted by handing the files over
    assert looked == ["pg1", "pg2", "pg3"]
    assert told == {"opened": list(wanted), "unfetched": files}


def test_in_a_thread_the_pages_count_themselves(monkeypatch, tmp_path):
    counted, looked, told = made(monkeypatch, tmp_path, ("pg1",), memory=0)
    assert (counted, looked, told) == (["pg1"], [], {})


def test_the_log_says_whose_file_was_not_fetched(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        made(monkeypatch, tmp_path, ("pg1",))
    said = [r.getMessage() for r in caplog.records if "not fetched" in r.getMessage()]
    assert len(said) == 1 and said[0].startswith("sleeve drawing: lost.pdf not fetched")


@pytest.mark.parametrize("memory", [64 << 30, 0])
def test_a_page_the_drawing_opens_moves_the_bar_and_counts_as_used(memory, monkeypatch, tmp_path):
    counted, heard = [], []
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: memory)
    monkeypatch.setattr(H, "_stop_pool", lambda pool, _fine: pool.shutdown())
    monkeypatch.setattr(plan_page, "PlanPage", Page)
    monkeypatch.setattr(SV, "read", read(("pg1", "pg2")))
    out = asyncio.run(SV.make(JOB, fetch(counted), str(tmp_path), make_pool=ThreadPoolExecutor, look=fetch([]), saw=lambda p: heard.append(p["page_id"])))
    assert heard == ["pg1", "pg2"]                           # pg3 was handed over and never opened: the bar does not move for it
    assert (out.get("opened") or counted) == ["pg1", "pg2"]
