"""THE SAME THREE ANSWERS for "Drawings that disagree" and "An engineer must decide", over HTTP through the real app with only the database replaced: kept with who and
when, undone, asked again when the line changed, and no line of either list ever lost by it, on the screen or in the workbook. Made-up building.
Run alone: python -m pytest tests/test_what_disagrees_and_what_the_engineer_decides_can_be_answered.py"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_sleeve_drawing_routes as R  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from lib import plan_disagree as pd  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402

UP = "/.."                                      # R.ask speaks to .../sleeve-drawings
SAY, LIST = "/drawing-disagreements/answers", "/drawing-disagreements"
WHO = [("admin", True), ("pm", True), ("pm_here", True), ("pm_elsewhere", False), ("other_company", False), ("super", False), ("cp", False), (None, False)]


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for c in (server._SLEEVE_FLOORS, server._SLEEVE_SHEETS, server._SLEEVE_PICTURES):
        c.clear()
    monkeypatch.setattr(R, "BASE", f"/api/projects/{R.PROJ}")


def finding(key="aaaa", text='The window list on A-500 says 3\'-0" and the plan A-103 says 2\'-6".', printed=("3'-0\"", "2'-6\""), kind=pd.KIND_SIZE):
    return {"_id": ObjectId(), "project_id": str(R.PROJ), "kind": kind, "key": key, "track": "filed", "sheet": "A-103", "subject": "W1", "sentence": text, "detail": text,
            "places": [{"sheet": s, "printed": p, "box": [1, 2, 3, 4], "page_number": 1, "file_id": "f"} for s, p in zip(("A-500", "A-103"), printed)]}


def db_with(*found, sleeves=True):
    db = R.db_with(*([R.held()] if sleeves else []))
    from lib import plan_set_health as health
    db[health.COLLECTION].docs.extend(found)
    return db


def press(line, answer, **more):
    return {"items": [{"id": line.get("id") or line["key"], "shown": line["shown"], "rev": (line.get("said") or {}).get("rev", 0)}], "answer": answer, **more}


@pytest.fixture
def two_in_the_way(monkeypatch):
    """The made-up floor has two things in the way of its holes."""
    real = S.floors

    def floors(*a, **k):
        docs = real(*a, **k)
        return [dict(d, trouble=[{"no": 1, "text": "Sleeve 1 is in a steel beam", "of": [1], "kind": "beam", "certain": True}, {"no": 2, "text": "Sleeves 2, 3 overlap", "of": [2, 3], "kind": "sleeve", "certain": True}]) for d in docs]
    monkeypatch.setattr(S, "floors", floors)


@pytest.mark.parametrize("who,ok", WHO)
def test_who_may_answer(who, ok):
    db = db_with(finding())
    line = R.ask(db, "admin", ("GET", LIST, None))[0].json()["findings"][0]
    got = R.ask(db, who, ("POST", SAY, press(line, "real_problem")))[0]
    assert (got.status_code == 200) == ok and bool(db.plan_place_answers.docs) == ok, got.text


def test_a_place_that_disagrees_is_answered_undone_and_never_leaves_the_list():
    db = db_with(finding(), finding("bbbb", "The door list says 4 and the plans say 5."))
    before = R.ask(db, "admin", ("GET", LIST, None))[0].json()
    line = next(f for f in before["findings"] if f["key"] == "aaaa")
    assert R.ask(db, "admin", ("POST", SAY, press(line, "not_a_problem", note="old sheet")))[0].status_code == 200
    seen = R.ask(db, "pm", ("GET", LIST, None))[0].json()
    assert seen["count"] == before["count"] == 2 and [f["key"] for f in seen["findings"]] == [f["key"] for f in before["findings"]]
    a = seen["answers"]["aaaa"]
    assert (a["answer"], a["note"], a["by"], a["mine"]) == ("not_a_problem", "old sheet", "admin person", False) and "bbbb" not in seen["answers"]
    undo = {"items": [{"id": "aaaa", "shown": line["shown"], "rev": 1}], "answer": None, "undo": True}
    assert R.ask(db, "admin", ("POST", SAY, undo))[0].status_code == 200
    assert R.ask(db, "admin", ("GET", LIST, None))[0].json()["answers"]["aaaa"]["answer"] is None


def test_an_old_answer_about_a_place_that_changed_is_asked_again():
    db = db_with(finding())
    line = R.ask(db, "admin", ("GET", LIST, None))[0].json()["findings"][0]
    R.ask(db, "admin", ("POST", SAY, press(line, "not_a_problem")))
    from lib import plan_set_health as health
    db[health.COLLECTION].docs[:] = [finding(text='The window list on A-500 says 3\'-0" and the plan A-103 says 2\'-0".', printed=("3'-0\"", "2'-0\""))]
    now = R.ask(db, "admin", ("GET", LIST, None))[0].json()
    a = now["answers"]["aaaa"]
    assert a["answer"] is None and a["before"]["said"].startswith("You answered this before this changed: Not a problem")
    late = R.ask(db, "admin", ("POST", SAY, press(line, "real_problem")))[0]        # from the screen of before
    assert late.status_code == 409 and "changed" in late.json()["detail"]["message"]


def test_the_second_of_two_people_is_told():
    db = db_with(finding())
    line = R.ask(db, "admin", ("GET", LIST, None))[0].json()["findings"][0]
    R.ask(db, "admin", ("POST", SAY, press(line, "real_problem")))
    got = R.ask(db, "pm", ("POST", SAY, press(line, "not_a_problem")))[0]
    assert got.status_code == 409 and "admin person" in got.json()["detail"]["message"]
    assert R.ask(db, "pm", ("GET", LIST, None))[0].json()["answers"]["aaaa"]["answer"] == "real_problem"


def test_what_the_engineer_decides_keeps_every_line_and_every_flag_whatever_is_said(two_in_the_way):
    from openpyxl import load_workbook
    db = db_with()
    plain, sheet, pdf = R.ask(db, "admin", ("GET", "/sleeve-drawings/2", None), ("GET", "/sleeve-drawings/2/schedule.xlsx", None), ("GET", "/sleeve-drawings/2/sheet.pdf", None))
    decide = plain.json()["decide"]
    assert [t["no"] for t in decide] == [1, 2] and all(t["said"] is None and t["shown"] for t in decide)
    for t in decide:
        r = R.ask(db, "admin", ("POST", "/sleeve-drawings/2/decide-answers", press(t, "not_a_problem", note="moved it")))[0]
        assert r.status_code == 200 and r.json()["answers"][t["id"]]["engineer"] == "The engineer still decides this"
    one, book, again = R.ask(db, "admin", ("GET", "/sleeve-drawings/2", None), ("GET", "/sleeve-drawings/2/schedule.xlsx", None), ("GET", "/sleeve-drawings/2/sheet.pdf", None))
    now = one.json()["decide"]
    assert [(t["no"], t["text"], t["sleeves"]) for t in now] == [(t["no"], t["text"], t["sleeves"]) for t in decide]
    assert [t["said"]["answer"] for t in now] == ["not_a_problem"] * 2
    lst = R.ask(db, "admin", ("GET", "/sleeve-drawings", None))[0].json()
    assert next(f for f in lst["floors"] if f["key"] == "2")["decide"] == 2
    rows = lambda r: [[c.value for c in x] for x in load_workbook(io.BytesIO(r.content))["Engineer must decide"].iter_rows()]      # noqa: E731
    was, are = [x for x in rows(sheet) if x[1] in (1, 2)], [x for x in rows(book) if x[1] in (1, 2)]
    assert len(was) == 2 and [x[:4] for x in are] == [x[:4] for x in was]
    assert all(x[4] == "Not a problem. The engineer still decides this" and x[5] == "moved it" and "admin person" in x[6] for x in are)
    assert len(again.content) == len(pdf.content), "the sheet for the engineer is the same with and without the answers"


def test_an_answer_is_about_its_own_floor(two_in_the_way):
    db = db_with()
    t = R.ask(db, "admin", ("GET", "/sleeve-drawings/2", None))[0].json()["decide"][0]
    R.ask(db, "admin", ("POST", "/sleeve-drawings/2/decide-answers", press(t, "real_problem")))
    other = R.ask(db, "admin", ("GET", "/sleeve-drawings/1", None))[0].json()
    assert all(x["said"] is None for x in other["decide"]) and t["id"] not in {x["id"] for x in other["decide"]}


def test_a_line_is_known_again_by_its_holes_and_open_again_when_its_words_change():
    from lib import plan_place_answers as P
    doc = {"floor": {"key": "2", "label": "2nd floor"}, "trouble": [{"no": 1, "kind": "beam", "of": [4], "text": "Sleeve 4 is 2 in from a beam"}]}
    a, = P.decide_lines(doc, "filed")
    b, = P.decide_lines(dict(doc, trouble=[dict(doc["trouble"][0], no=7)]), "filed")
    c, = P.decide_lines(dict(doc, trouble=[dict(doc["trouble"][0], text="Sleeve 4 is 1 in from a beam")]), "filed")
    assert (a["id"], a["shown"]) == (b["id"], b["shown"]) and c["id"] == a["id"] and c["shown"] != a["shown"]
    assert H.DRAFT and a["engineer"] is True


def test_each_thing_to_decide_has_a_picture_of_its_place_cut_from_the_sheet_itself(two_in_the_way):
    import base64
    from PIL import Image
    db = db_with()
    one, two = R.ask(db, "admin", ("GET", "/sleeve-drawings/2", None))[0].json()["decide"]
    whole, a, b, none = R.ask(db, "admin", ("GET", "/sleeve-drawings/2/picture", None), *[("GET", f"/sleeve-drawings/2/picture?view=decide&line={k}", None) for k in (one["id"], two["id"], "nothing")])
    assert (whole.status_code, a.status_code, b.status_code, none.status_code) == (200, 200, 200, 404)
    sizes = [Image.open(io.BytesIO(base64.b64decode(r.json()["image"].split(",")[1]))).size for r in (a, b)]
    if os.environ.get("KEEP_PICTURES"):
        for n, r in enumerate((a, b)):
            Path(os.environ["KEEP_PICTURES"], f"decide{n}.png").write_bytes(base64.b64decode(r.json()["image"].split(",")[1]))
    assert all(abs(w - 1000) < 3 and h > 250 for w, h in sizes), sizes
    assert a.json()["image"] != b.json()["image"]
