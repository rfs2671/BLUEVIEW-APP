"""A pipe hung under a ceiling that is drawn over a column: the title says what kind of pipe it is; a depth only just beyond the line-up error of the
two plans stands only when the plumbing plan itself draws the pipe in that column; and where the two plans do not put the COLUMN in one place, the
pipe is told in the column's own place, once, with the engineer's flag kept. Made-up drawings only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_clash_concrete_rules as K                 # noqa: E402
from lib import plan_align as AL, plan_clash as C, plan_clash_concrete as X, plan_clash_two_plans as T      # noqa: E402

PPI = 1.125                                            # the scale of the made-up plan: points to a real inch
LAYS = [{"dx": 0.0, "dy": 0.0}, {"dx": -212.5, "dy": 88.0, "scale": 1.5}, {"dx": 700.0, "dy": -40.0, "scale": 0.75, "rotation": 90}]
COLUMN = K.box(500, 400, 24 * PPI, 12 * PPI)


def pipes(depth_in, system="storm", lay=LAYS[0]):
    """An upright line of pipe on paper that stands `depth_in` inside the right face of the column."""
    x = COLUMN[1][0] - depth_in * PPI
    return {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "arch_page_id": "a3", "a_sheet": dict(K.A3),
            "segments": [[x, 340.0, x, 470.0, system]], "curves": [], "registration": dict(K.REG, **lay)}


class Sheet:
    def __init__(self, drawings):
        self.drawings, self.closed = drawings, False

    def close(self):
        self.closed = True


def path(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return {"rect": (min(xs), min(ys), max(xs), max(ys)), "items": [("l", a, b) for a, b in zip(poly, [*poly[1:], poly[0]])], "layer": "x", "filled": False}


def underlay(lay, off_in=0.0, w=24):
    """The plumbing sheet as it prints the column under its pipes: `off_in` to the left of where the pipe's plan has it."""
    return [path([AL.to_sheet_point(x - off_in * PPI, y, lay) for x, y in K.box(500, 400, w * PPI, 12 * PPI)])]


def compared(depth_in, drawings, lay=LAYS[0], system="storm"):
    from lib import plan_clash_hung as H
    own = H.OwnSheet([{"page_id": "p3"}], lambda p: Sheet(drawings))
    return C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(depth_in, system, lay)], K.PAGES, sleeves=[], scales=K.SCALES, facts={"own_sheet": own}), own


def error():
    return C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(9.0)], K.PAGES, sleeves=[], scales=K.SCALES)["flags"][0]["residual_in"]


def items(res):
    return C.group_same_place([C.item_view(r) for r in [*res["flags"], *res["within_tolerance"]]])


# ---- the kind of pipe

@pytest.mark.parametrize("system,title", [("storm", "A storm pipe hung"), ("sanitary", "A drain pipe hung"), ("vent", "A vent pipe hung"), ("gas", "A gas pipe hung"), ("unknown", "A pipe hung")])
def test_the_title_and_the_line_under_the_picture_name_the_pipe(system, title):
    for depth, word in ((9.0, "across"), (0.4, "right at")):
        it, = items(C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(depth, system)], K.PAGES, sleeves=[], scales=K.SCALES))
        assert it["title"] == f"{title} under the ceiling drawn {word} a concrete column"
        key = X.picture_key(it)
        if system == "unknown":
            assert it["story"][0].startswith("The kind of pipe could not be read. ") and "Blue: a pipe drawn sideways; its kind could not be read" in key
        else:
            assert "could not be read" not in " ".join(it["story"]) and f"Blue: the {title[2:-5]} drawn sideways" in key


# ---- the crossing on the plumbing plan itself

@pytest.mark.parametrize("lay", LAYS)
def test_a_depth_just_beyond_the_line_up_error_stands_only_when_the_plumbing_plan_draws_it(lay):
    err = error()
    res, _own = compared(err + 0.2, underlay(lay), lay)
    assert len(res["flags"]) == 1 and res["flags"][0]["own_sheet_in"] == pytest.approx(err + 0.2, abs=0.11)
    it, = items(res)
    assert it["status"] == "flag" and any("P-103 draws this column itself" in d["value"] for d in it["detail"])
    for off in ([], underlay(lay, off_in=err + 0.1), underlay(lay, w=30)):       # no column there; the pipe beside it; a column of another size
        res, _own = compared(err + 0.2, off, lay)
        assert not res["flags"] and len(res["within_tolerance"]) == 1
        it, = items(res)
        assert it["status"] == "within_tolerance" and "right at a concrete column" in it["title"]
        assert f"by up to {err + 0.2:.1f} in" in it["story"][0] and "not clearly more than" in it["story"][0] and "is within" not in it["story"][0]


def test_a_clear_depth_is_not_asked_again_and_without_a_drawing_nothing_is_taken_back():
    err = error()
    res, own = compared(err + 3.0, [])
    assert len(res["flags"]) == 1 and not own.known
    res = C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(err + 0.2)], K.PAGES, sleeves=[], scales=K.SCALES)
    assert len(res["flags"]) == 1


def test_a_comparison_made_again_with_no_drawing_open_says_the_same():
    from lib import plan_clash_run as R
    err = error()
    for sheet in (underlay(LAYS[0]), []):
        res, own = compared(err + 0.2, sheet)
        again = C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(err + 0.2)], K.PAGES, sleeves=[], scales=K.SCALES, facts={"own_sheet": R.looked(own.known)})
        assert [f["flag_id"] for f in again["flags"]] == [f["flag_id"] for f in res["flags"]] and len(again["within_tolerance"]) == len(res["within_tolerance"])


# ---- the column's own place

def hung(ident="h", floors=("3",), status="flag", run=((524.0, 340.0), (524.0, 470.0)), title="A vent pipe hung under the ceiling drawn across a concrete column", residual=2.0, **k):
    return dict({"id": ident, "ids": [ident], "kind": X.KIND_H, "status": status, "track": "t", "floors": list(floors), "floors_text": C.floors_words(list(floors)), "title": title,
                 "place": "Column 5. Floor 3.", "where": "Column 5. Floor 3.", "rank": 1, "residual_in": residual, "runs_are": "the vent pipe drawn sideways",
                 "story": ["Ask the engineer. Up to 3.0 in into the column; the two drawings line up within 2.0 in.", "Needs the engineer's written approval (S-1 note 6)."], "detail": [], "note": "",
                 "crop": {"page_id": "a3", "sheet": "A-103", "box": [400, 300, 700, 520], "member": COLUMN, "runs": [[list(p) for p in run]], "marks": []}}, **k)


def moved(floors=("3", "4"), tint=(), **k):
    return dict({"id": "d", "kind": "structure_vs_architect", "status": "plan_difference", "element": "column", "track": "t", "floors": list(floors), "rank": 1, "title": "Column 5 drawn in another place than the architect shows",
                 "place": "Column.", "where": "Column.", "story": ["A 12x24 column that stands about 8 inches from where the architect draws it.", "The two plans differ: ask the engineer and the architect."],
                 "detail": [{"label": "In the picture", "value": "The structural plan S-202 draws the red outline; the architect's plan A-103 draws the concrete tinted orange."}], "note": "n",
                 "crop": {"page_id": "a3", "sheet": "A-103", "box": [400, 300, 700, 520], "members": [COLUMN], "tint": [list(map(list, t)) for t in tint], "tint_of": "architect", "marks": [], "runs": [],
                          "plans": ["S-202, the structural plan", "A-103, the architect's plan"]}}, **k)


def ledger(state="in another place", floors=("3", "4"), **k):
    e = lambda f: dict({"element": "column", "level": f"FLOOR_{f}", "a_page_id": "a3", "size_in": [12.0, 24.0], "polygon_a": COLUMN, "state": state, "off_in": 8.0, "reason": "r"}, **k)      # noqa: E731
    return [{"status": "plan_ledger", "track": "t", "entries": [e(f) for f in floors]}]


def states():
    from lib import plan_member_ledger as ML
    return ML


def fold(items_, rows):
    from lib import plan_clash_disputed as D
    return D.fold(items_, rows)


ASIDE = K.box(500 - 8 * PPI, 400, 24 * PPI, 12 * PPI)          # the architect has the column 8 in to the left: the pipe is clear of it


@pytest.mark.parametrize("what", ["apart", "only one plan draws it"])
def test_a_pipe_in_a_column_whose_place_is_in_dispute_is_told_once_in_the_columns_place(what):
    ML = states()
    rows = ledger(ML.OFF) if what == "apart" else ledger(ML.NONE, off_in=None)
    pipe, col, other = hung(detail=[{"label": "Floors", "value": "Floor 3."}, {"label": "This part of the sheet", "value": "Not proven here."}]), moved(tint=[ASIDE] if what == "apart" else []), hung("z", crop=dict(hung()["crop"], member=K.box(900, 900, 27, 13)))
    out = fold([pipe, other, col], rows)
    assert [i["id"] for i in out] == ["z", "d"]
    it = out[1]
    assert it["status"] == "flag" and it["label"] == C.FLAG_LABEL                                 # the engineer's flag of the pipe is kept
    assert "If the column stands where S-202 draws it, a vent pipe hung under the ceiling crosses it (up to 3.0 in, floor 3)." in it["story"][1]
    assert len(it["story"]) == 2 and it["story"][1].endswith("ask the engineer and the architect.")
    assert it["holds"] == [{"id": "h", "ids": ["h"], "title": pipe["title"], "status": "flag", "kind": X.KIND_H, "floors": ["3"]}]
    assert "written approval" in next(d["value"] for d in it["detail"] if d["label"] == "The pipe at this column")
    assert {"label": "This part of the sheet", "value": "Not proven here."} in it["detail"] and sum(d["label"] == "Floors" for d in it["detail"]) == 0
    assert it["crop"]["runs"] == pipe["crop"]["runs"] and "Blue: the vent pipe drawn sideways" in X.picture_key(it)
    assert col["status"] == "plan_difference" and not col["crop"]["runs"]                          # the stored rows are not touched
    assert T.lay_out(it, [], []).get("pipes_on") is None


def test_a_place_to_check_on_site_makes_no_flag():
    it, = fold([hung(status="within_tolerance", title="A vent pipe hung under the ceiling drawn right at a concrete column"), moved(tint=[ASIDE])], ledger(states().OFF))
    assert it["status"] == "plan_difference" and "a vent pipe hung under the ceiling is drawn right at it" in it["story"][1]


def test_what_stays_a_place_of_its_own():
    ML = states()
    pipe, col = hung(), moved(tint=[ASIDE])
    same = lambda items_, rows: [i["id"] for i in fold(items_, rows)] == [i["id"] for i in items_] and fold(items_, rows)[0] is items_[0]         # noqa: E731
    assert same([pipe, col], ledger(ML.SIZE))                                                       # only its size is in dispute
    assert same([pipe, col], ledger(ML.OFF, reason="one face of it stands apart"))
    assert same([pipe, col], ledger(ML.OFF, element="wall"))
    assert same([pipe, col], [])                                                                    # nothing is in dispute
    assert same([hung(floors=("3", "5")), col], ledger(ML.OFF))                                     # and on floor 5 it is not
    assert same([pipe, moved(floors=("4",), tint=[ASIDE])], ledger(ML.OFF))                         # the column's place does not hold this floor
    assert same([pipe], ledger(ML.OFF))                                                             # the column is no place of the list
    assert same([pipe, moved(tint=[ASIDE], track="u")], ledger(ML.OFF))                             # another set of drawings
    near = K.box(500 - 1 * PPI, 400, 34 * PPI, 12 * PPI)
    assert same([pipe, moved(tint=[near])], ledger(ML.OFF))                                         # the pipe crosses it where the architect has it too
    assert same([hung(title="1 pipe hole (sleeve) drawn inside a concrete column"), col], ledger(ML.OFF))


def test_the_list_a_person_sees_folds_it_and_an_old_answer_does_not_stand():
    from lib import plan_clash_answers as AN
    ML = states()
    res = C.check_gated([K.struct("column", COLUMN, tag="5")], [pipes(9.0, "vent")], K.PAGES, sleeves=[], scales=K.SCALES)
    rows = [{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": "2026-01-01T00:00:00Z", "summary": {}},
            *[dict(r) for r in res["flags"]], dict(moved(tint=[K.box(300, 400, 27, 13)]), record_type="clash_plan_difference"), dict(ledger(ML.OFF)[0], record_type="clash_plan_difference")]
    out = C.route_payload(rows)
    assert [i["title"] for i in out["items"]] == ["Column 5 drawn in another place than the architect shows"] and out["summary"]["flags"] == 1
    assert "a vent pipe hung under the ceiling crosses it" in " ".join(out["items"][0]["story"])
    without = C.route_payload([r for r in rows if r.get("record_type") != "clash_flag"])
    AN.mark(out), AN.mark(without)
    assert out["items"][0]["engineer"] and out["items"][0]["shown"] != without["items"][0]["shown"]
