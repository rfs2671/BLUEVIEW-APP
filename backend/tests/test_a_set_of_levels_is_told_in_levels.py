"""A set whose sheets print LEVEL 2 and never 2ND FLOOR: the sheets of one level are compared like any other floor's, and every word and stored
floor of the result says level 2. Nothing in such a set shows which floor LEVEL 2 is (lib.plan_floors_by_the_set). Made-up plans."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_run as RUN  # noqa: E402
from lib import plan_levels_said as LS  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from tests import test_clash_steel_buildings as T  # noqa: E402

N = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4}
A_FLOOR = re.compile(r"\bfloors? \d|\d(?:st|nd|rd|th) floor|FLOORS?_\d", re.I)


def _job():
    st, pl = T.base()
    for f in "123":
        st += [T.member("beam", f, (100, 100, 300, 108)), T.member("shear_wall", f, (500, 100, 506, 200), "SW 1"),
               T.member("column", f, (700, 100, 724, 124), "C1", material="concrete"), T.member("shear_wall", f, (900, 100, 910, 300), "SW 9", material="concrete")]
        pl += [T.pipe(f, 200, 104, "S-3"), T.pipe(f, 503, 150, "S-4"), T.pipe(f, 712, 112, "S-5"), T.pipe(f, 905, 200, "S-6"), T.line_run(f, ((880, 250), (940, 250)))]
    pages = [dict(r(f), file_id="x", page_number=1, file_name="x.pdf") for f in "1234" for r in (T.a_ref, T.p_ref, T.s_ref)]
    tracks = {p["page_id"]: "filed" for p in pages}
    skips = [{"track": "filed", "a_sheet": T.a_ref("2"), "s_sheet": T.s_ref("2"), "levels": ["FLOOR_2"], "registration": T.reg(1.0), "elements": 4,
              "areas": [{"box": [800, 800, 830, 830], "cells": [[800, 800, 830, 830]], "style": "dots"}]}]
    return {"structure": st, "plumbing": pl, "pages": pages, "sleeves": [], "redraw": [], "sleeve_sheets": [], "scales": {p["page_id"]: 1.5 for p in pages},
            "skips": skips, "facts": {"labels": {}, "dates": {}, "notes": []}, "walls": [], "areas": [], "doors": [], "structure_results": {},
            "by_track": [("filed", pages)], "page_tracks": tracks, "floor_tracks": tracks, "pair_refusals": []}


def _in_levels(job):
    """The same set, printed in levels: titles and what every reader stored of them."""
    def word(k, v):
        if k == "sheet_title":
            return re.sub(r"(\w+) FLOOR", lambda m: f"LEVEL {N[m.group(1)]}", v)
        return re.sub(r"^FLOOR_(\d)$", r"LEVEL_\1", v)
    return K._words_changed(copy.deepcopy(job), word)


def _no_page(_p):
    raise OSError("no drawing in this test")


@pytest.fixture(scope="module")
def both():
    got = {}
    for name, job in (("floors", _job()), ("levels", _in_levels(_job()))):
        res = RUN.compare(job, _no_page)["result"]
        rows = [dict(r, _id=f"r{i}") for i, r in enumerate(C.pass_rows(res, project_id="p", company_id=None, now=T.datetime.now(T.timezone.utc)))]
        got[name] = {"result": res, "rows": rows, "payload": C.route_payload(rows), "again": RUN.gated(dict(job), job["skips"])}
    return got


def test_the_sheets_of_one_level_are_compared_like_those_of_one_floor(both):
    fl, lv = both["floors"], both["levels"]
    assert len(fl["result"]["flags"]) > 6
    for key in ("flags", "not_checked", "coverage", "floors"):
        assert len(fl["result"].get(key) or []) == len(lv["result"].get(key) or []), key
    assert sorted(f["kind"] for f in fl["result"]["flags"]) == sorted(f["kind"] for f in lv["result"]["flags"])
    assert len(fl["payload"]["items"]) == len(lv["payload"]["items"]) > 0


def test_no_word_and_no_stored_floor_calls_a_level_a_floor(both):
    for part in ("result", "rows", "payload", "again"):
        texts = []

        def walk(o, k=None):
            if isinstance(o, dict):
                for a, b in o.items():
                    walk(a, k), walk(b, a if isinstance(a, str) and not a.isdigit() else k)
            elif isinstance(o, (list, tuple, set)):
                [walk(v, k) for v in o]
            elif isinstance(o, str):
                texts.append((k, o))
        walk(both["levels"][part])
        assert not [t for t in texts if A_FLOOR.search(t[1])], part
        assert not [t for t in texts if t[1].isdigit() and re.search(r"floors?$", str(t[0]))], part
        assert any("level 2" in t.lower() or t == "LEVEL_2" for _k, t in texts), part
    said = json.dumps(both["levels"]["payload"], default=str)
    assert re.search(r"[Ll]evels? [123]", said) and "\\u2060" not in said


def test_a_set_of_floors_is_told_as_before(both):
    said = json.dumps(both["floors"]["payload"], default=str)
    assert re.search(r"[Ff]loors? [123]", said) and not re.search(r"\blevels? \d|LEVEL_", said)


def test_the_words_that_are_no_floor_of_the_set_stay():
    for t in ("3 floor drains", "on this floor 3 pipes are drawn", "on 2 floors", "the note says \"SEE 2ND FLOOR\"", "floor plan", "a floor sleeve 4 in wide", "SEE 2ND FLOOR PLAN",
              "sheet S-1 ('2ND FLOOR NOTES') is not a plan"):
        assert LS.text("why", t) == t
    for t, want in {"on floors 2 to 7 and the roof": "on levels 2 to 7 and the roof", "Floor 2: 3 pipes": "Level 2: 3 pipes", "the 2nd floor slab": "level 2 slab", "P-2 prints floor(s) 2, 3": "P-2 prints level(s) 2, 3",
                    "Sheets S-1 and S-2 both say 2ND FLOOR": "Sheets S-1 and S-2 both say LEVEL 2", "FLOOR_2": "LEVEL_2"}.items():
        assert LS.text("why", t) == want
    assert LS.text("floors", "2") == "level_2" and LS.text("tag", "2") == "2"


def test_every_other_reader_keeps_a_level_a_level():
    from lib import plan_clash_concrete as X, plan_deck_height as DH, plan_floor_order as FO, plan_model3d as M, plan_stacks as S
    assert DH.floor_token_of("LEVEL 2 FLOOR PLAN") is None and DH.floor_token_of("2ND FLOOR PLAN") == "FLOOR_2"       # no slab pick of floor 2 for it
    assert S.typical_floors_of("LEVELS 5-7 PLAN") == ["level 5", "level 6", "level 7"] and S.typical_floors_of("5TH-7TH FLOOR PLAN") == ["5", "6", "7"]
    assert "levels 5, 6, 7" in S.title_level("LEVELS 5-7 PLAN")[1]
    assert X._level_plain("LEVEL_2") == "level 2" and X._level_plain("FLOOR_2") == "floor 2"
    assert M.level_words("LEVEL_2") == "Level 2" and M.level_words("FLOOR_2") == "2nd Floor"
    assert FO.listed(["level_5", "level_6"]) == "level 5 and level 6" and FO.listed(["5", "6", "7"]) == "floors 5, 6, 7"
    assert FO.words(["level_2", "level_3", "roof"]) == "level 2, level 3 and the roof"
