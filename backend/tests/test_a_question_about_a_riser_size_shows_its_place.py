"""The question "is the size in the corner of the riser and its branch the riser's?" comes with the piece of the riser diagram it is about, kept by the reading:
the size and the riser marked, no drawing opened when a person looks, and a set read before pieces were kept asks in words as before. Made-up building."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_diagram_gives_the_pipe_its_size as R  # noqa: E402
import test_every_pipe_mark_has_one_end as E  # noqa: E402
import test_sleeve_drawing_routes as W  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_riser_sizes as RS  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

fresh = W.fresh                                              # the server's kept pictures are emptied before each test
BRANCH = E.lines((300, 400), (380, 400), width=R.PIPE)
FAR = E.lines((900, 700), (960, 700), width=R.PIPE)


def sheet():
    p = R.risers((300, "S", "1", {}, False), more=[BRANCH, FAR], said=[R.word('2"', 304, 393)])
    for d in p.drawings:
        d.setdefault("rect", (min(q[0] for it in d["items"] for q in it[1:3]), min(q[1] for it in d["items"] for q in it[1:3]), max(q[0] for it in d["items"] for q in it[1:3]), max(q[1] for it in d["items"] for q in it[1:3])))
    return p


def reading(keep=True):
    from lib import plan_riser_look as L
    p = sheet()
    r = RS.read(p, "P-501")
    if keep:
        L.keep(p, r)
    return json.loads(json.dumps(r))                         # as it comes back from the store


def asked(d):
    return next(q for q in S.floor_payload(d, {})["questions"] if q["id"] == "riser_corner")


def floor(r):
    return M.build(R.plans("S UP&DN"), rule=R.RULE, riser_sheets=[r])["3"]


def test_the_question_has_the_piece_of_the_sheet_round_its_own_size():
    r = reading()
    k, = r["looks"]
    z = R.of(r, "S-1", "sanitary")["doubt"][0]
    assert k["at"] == z["at"] and k["tag"] == "S-1" and k["size"] == '2"'
    d = floor(r)
    assert asked(d)["picture"] == "riser" and "red box" in asked(d)["why"]
    got, = S.places_of(d, "riser")
    # the riser is marked where the diagram draws it, beside the size
    assert got["sheet"] == "P-501" and got["pipe"][0] == pytest.approx(300 - (z["at"][0] - got["mark"][0]), abs=0.11)
    assert 0 <= got["mark"][0] < got["mark"][2] <= got["wide"] and 0 <= got["mark"][1] < got["mark"][3] <= got["high"]


def test_only_what_stands_round_the_size_is_kept():
    from lib import plan_sleeve_under as U
    k, = reading()["looks"]
    pts, _ends = U.unpack(base64.b64decode(k["lines"]))
    assert len(pts) and pts[:, 0].max() <= k["wide"] + 0.06 and pts[:, 1].max() <= k["high"] + 0.06
    assert '2"' in [w[0] for w in k["words"]] and "SANITARY" not in [w[0] for w in k["words"]]


def test_the_picture_names_the_size_and_the_riser_and_says_draft():
    from lib import plan_riser_look as L
    from lib import plan_sleeve_sheet as H
    k, = S.places_of(floor(reading()), "riser")
    words = b"\n".join(L.page(k, H.DRAFT).ops)
    assert b"DRAFT FOR ENGINEER REVIEW" in words and b"the size we ask about, 2" in words and b"riser S-1 on P-501" in words


def test_a_set_read_before_pieces_were_kept_asks_in_words():
    q = asked(floor(reading(keep=False)))
    assert "picture" not in q and "Look at the riser diagram" in q["why"] and not S.places_of(floor(reading(keep=False)), "riser")


def test_another_place_never_stands_in_for_the_one_asked_about():
    r = reading()
    r["looks"][0]["at"][0] += 5
    assert "picture" not in asked(floor(r))


@pytest.mark.parametrize("keep,code", [(True, 200), (False, 404)])
def test_the_picture_over_http_opens_no_drawing(monkeypatch, keep, code):
    inp = S.unpack(W.held()["data"])
    inp.update(plumbing=R.plans("S UP&DN"), risers=[reading(keep)])
    db = W.db_with(dict(W.held(), data=S.pack(inp)))
    from lib import plan_page
    monkeypatch.setattr(plan_page.PlanPage, "__init__", lambda *a, **k: pytest.fail("a drawing was opened"))
    one, pic = W.ask(db, "admin", ("GET", "/3", None), ("GET", "/3/picture?view=riser", None))
    q = next(q for q in one.json()["questions"] if q["id"] == "riser_corner")
    assert pic.status_code == code and ("picture" in q) == keep
    if keep:
        assert base64.b64decode(pic.json()["image"].split(",")[1])[:4] == b"\x89PNG" and pic.json()["draft"] == "DRAFT FOR ENGINEER REVIEW"
