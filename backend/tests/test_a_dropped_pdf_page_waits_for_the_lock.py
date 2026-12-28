"""A PDF page nobody closed is never closed while another thread is inside pdfium (lib.pdfium_lock).

pypdfium2 closes a page when Python lets go of it, on that thread and at that moment. With another thread inside pdfium the
process dies and the log says nothing. These fail on a plain lock: the page is closed at once, whoever is inside."""
import gc
import io
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pdfium = pytest.importorskip("pypdfium2")

from lib.pdfium_lock import PDFIUM_LOCK  # noqa: E402
from lib.plan_page import PlanPage  # noqa: E402


@pytest.fixture
def pdf(tmp_path):
    with PDFIUM_LOCK:
        d = pdfium.PdfDocument.new()
        d.new_page(300, 200).close()
        b = io.BytesIO()
        d.save(b)
        d.close()
    p = tmp_path / "a.pdf"
    p.write_bytes(b.getvalue())
    return str(p)


@pytest.fixture
def closed(monkeypatch):
    """What pdfium was told to close, a page then its document, and whether another thread was inside it."""
    got = []

    def told(kind, name):
        real = kind._close_impl

        def close(raw, *a, **k):
            got.append((name, inside.is_set()))
            return real(raw, *a, **k)
        monkeypatch.setattr(kind, "_close_impl", staticmethod(close))
    told(pdfium.PdfPage, "page")
    told(pdfium.PdfDocument, "document")
    inside.clear()
    return got


inside = threading.Event()
BOTH = [("page", False), ("document", False)]


def _collect():
    for _ in range(3):                  # a document is in a ring of its own and goes one round after its page
        gc.collect()


def _somebody_inside(leave):
    def hold():
        with PDFIUM_LOCK:
            inside.set()
            leave.wait(20)
            inside.clear()
    t = threading.Thread(target=hold)
    t.start()
    assert inside.wait(20)
    return t


def _let_go(path):
    page = PlanPage(path, 1)
    page.me = page                      # held by itself only: the collector finds it, on whatever thread it runs
    return page


def test_a_dropped_page_waits_for_the_thread_that_is_inside(pdf, closed):
    page = _let_go(pdf)
    leave = threading.Event()
    t = _somebody_inside(leave)
    try:
        del page
        _collect()                      # and it does not wait for the lock: this returns
        assert closed == []
    finally:
        leave.set()
        t.join(20)
    _collect()
    assert closed == BOTH               # once that thread was out of pdfium


def test_a_dropped_page_is_closed_at_once_when_nobody_is_inside(pdf, closed):
    page = _let_go(pdf)
    del page
    _collect()
    assert closed == BOTH


def test_a_page_closed_by_hand_is_closed_when_close_returns(pdf, closed):
    page = PlanPage(pdf, 1)
    page.close()
    assert closed == BOTH
    del page
    _collect()
    assert closed == BOTH               # and only once


def test_a_document_closed_by_hand_outside_the_lock_waits_its_turn(pdf, closed):
    with PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf)
    leave = threading.Event()
    t = _somebody_inside(leave)
    other = threading.Thread(target=doc.close)
    other.start()
    other.join(0.3)
    assert other.is_alive() and closed == []
    leave.set()
    t.join(20)
    other.join(20)
    assert closed == [("document", False)]


def test_the_lock_nests_and_is_free_afterwards():
    with PDFIUM_LOCK:
        with PDFIUM_LOCK:
            pass
        got = []
        t = threading.Thread(target=lambda: got.append(PDFIUM_LOCK.acquire(blocking=False)))
        t.start()
        t.join(20)
        assert got == [False]
    t = threading.Thread(target=lambda: (got.append(PDFIUM_LOCK.acquire(blocking=False)), PDFIUM_LOCK.release()))
    t.start()
    t.join(20)
    assert got == [False, True]


def test_every_use_of_the_library_in_the_server_takes_the_lock():
    """A file that opens a PDF through pypdfium2 names the lock."""
    here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
    bare = []
    for n in sorted(os.listdir(here)):
        if n.endswith(".py"):
            with open(os.path.join(here, n), encoding="utf-8") as fh:
                s = fh.read()
            if ".PdfDocument(" in s and "with PDFIUM_LOCK" not in s:
                bare.append(n)
    assert bare == []
