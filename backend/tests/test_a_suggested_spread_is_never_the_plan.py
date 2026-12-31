"""The pipes of a riser that the plan draws nearer to one another than their holes fit can be SHOWN moved apart along their row, when a person asks
(lib.plan_sleeve_spread). It is off by default, the plan's places stay the record, nothing of the engineer's list goes, and every sheet and file says
SUGGESTED, NOT ON THE PLANS. Made-up building."""
import base64
import io
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_sleeve_drawing_routes as W  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_sleeve_dxf as DX  # noqa: E402
from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_spread as SP  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_sleeve_xlsx as X  # noqa: E402

fresh = W.fresh
META = {"project": "Made Up House", "address": "", "date": "December 28, 2026"}
RULE = {"rule": {"add_in": 2.0, "by": "a person", "at": "x"}}


def pipe(no, tag, x, y=0.0, d=6.0, **k):
    return dict({"no": no, "tag": tag, "service": "sanitary", "at_pt": [float(x), float(y)], "tolerance_in": 0.5, "pipe_size": {"inches": 4.0}, "hole": {"d_in": d, "status": "user_rule"}, "shape": "round",
                 "dims": {}}, **k)


def doc(*sleeves, members=(), **k):
    return E.decided(dict({"sleeves": list(sleeves), "frame": {"ppi": 1.0}, "frame_members": list(members), "grids": {"lines": [], "status": "none", "datum": None, "why": "no grid was read"}}, **k))


def block(kind, x0, y0, x1, y1, material="steel"):
    return {"id": f"{kind}{x0}", "kind": kind, "tag": None, "material": material, "sheet": "S-101", "polygon_pt": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "tolerance_in": 0.5}


def at(d, no):
    return next(s for s in d["sleeves"] if s["no"] == no)["at_pt"]


ROW = (pipe(1, "P-1", 100), pipe(2, "P-1", 104, d=4.0), pipe(3, "P-1", 108))


def left(d):
    r, = SP.spread(d)["spread"]["left"]
    return r["why"]


# ── the row ────────────────────────────────────────────────────────────────

def test_the_holes_stand_two_inches_apart_in_their_order_about_the_middle_of_the_row():
    d = doc(*ROW)
    e = SP.spread(d)
    xs = [at(e, n)[0] for n in (1, 2, 3)]
    assert xs == sorted(xs) and [at(e, n)[1] for n in (1, 2, 3)] == [0, 0, 0]
    assert xs[1] - xs[0] - 5 == pytest.approx(2.0, abs=0.02) and xs[2] - xs[1] - 5 == pytest.approx(2.0, abs=0.02) and (xs[0] + xs[2]) / 2 == pytest.approx(104, abs=0.02)
    s = e["sleeves"][0]
    assert s["plan_at_pt"] == [100.0, 0.0] and s["moved"]["side"] == "left" and s["moved"]["in"] == pytest.approx(3.0) and not e["sleeves"][1].get("moved")


def test_a_row_at_a_slant_is_laid_along_its_own_line():
    a = math.radians(30)
    d = doc(*[pipe(n, "P-1", 100 + 4 * n * math.cos(a), 50 + 4 * n * math.sin(a)) for n in (1, 2, 3)])
    e = SP.spread(d)
    p, q = at(e, 1), at(e, 3)
    assert math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) == pytest.approx(30, abs=0.1) and math.dist(p, q) == pytest.approx(16, abs=0.03)


def test_the_plan_is_untouched_and_comes_back():
    d = doc(*ROW)
    was = [list(s["at_pt"]) for s in d["sleeves"]]
    e = SP.spread(d)
    assert [s["at_pt"] for s in d["sleeves"]] == was and SP.as_drawn(e) is d and not SP.done(d) and SP.done(e)


def test_no_line_for_the_engineer_goes_and_the_risers_stay_named():
    d = doc(*ROW, *[pipe(n + 3, "P-2", 500 + 4 * n) for n in (1, 2, 3)])
    e = SP.spread(d)
    assert [(t["no"], t["of"]) for t in e["trouble"]] == [(t["no"], t["of"]) for t in d["trouble"]] and [s["trouble"] for s in e["sleeves"]] == [s["trouble"] for s in d["sleeves"]]
    t, = e["trouble"]
    assert t["text"].startswith(d["trouble"][0]["text"]) and SP.MARK in t["text"] and "the engineer still decides" in t["text"] and "P-1: 1 to 3" in t["text"] and "P-2: 4 to 6" in t["text"]


@pytest.mark.parametrize("what,why", [
    (dict(members=[block("column", 112.5, -5, 125, 5)]), "column"), (dict(members=[block("shear_wall", 112.5, -5, 125, 5)]), "wall"), (dict(members=[block("beam", 112.5, -5, 125, 5)]), "beam"),
    (dict(openings=[{"polygon_pt": [[112.5, -20], [140, -20], [140, 20], [112.5, 20]]}]), "opening"), (dict(crossed=[("S-101", [(112.5, -20, 140, 20)])]), "crosses out")])
def test_a_hole_never_goes_into_what_stands_there(what, why):
    d = doc(*ROW, **what)
    e = SP.spread(d)
    assert why in left(d) and not SP.done(e) and [s["at_pt"] for s in e["sleeves"]] == [s["at_pt"] for s in d["sleeves"]]
    assert "Left as the plan draws them, P-1: 1 to 3" in e["trouble"][0]["text"]


def test_a_hole_never_goes_into_another_hole():
    assert "no room beside sleeve 4" in left(doc(*ROW, pipe(4, "P-9", 116)))


def test_a_hole_does_not_come_within_three_feet_of_a_concrete_column_it_stood_clear_of():
    col = block("column", 149, -5, 160, 5, "concrete")      # 38 in clear of sleeve 3 as drawn, 35 when it is moved
    assert "within 3 ft of a concrete column" in left(doc(*ROW, members=[col]))


def concrete(x0, y0, x1, y1):
    return block("column", x0, y0, x1, y1, "concrete")


def clear(d, no, k=0):
    """Clear inches between a sleeve and the k-th member."""
    return E._to_poly(next(h for h in E.holes(d) if h.no == no), np.array(d["frame_members"][k]["polygon_pt"], float), 1.0)[0]


def test_a_row_by_a_concrete_column_is_laid_out_away_from_it():
    d = doc(*ROW, members=[concrete(121, -5, 133, 5)])       # 10 in clear of sleeve 3
    e = SP.spread(d)
    assert at(e, 3) == at(d, 3) and [at(e, n)[0] for n in (2, 1)] == pytest.approx([101, 94], abs=0.02) and e["spread"]["moved"] == [1, 2]
    said = " ".join(SP.words(e))
    assert "P-1: 1 to 3" in said and "laid out away from it" in said and "nearer to it by the suggested spread" not in said


def test_a_hole_in_the_middle_of_the_row_stays_when_the_column_is_beside_it():
    d = doc(*[pipe(n, "P-1", 96 + 4 * n) for n in (1, 2, 3, 4)], members=[concrete(102, 10, 106, 20)])
    e = SP.spread(d)
    assert at(e, 2) == at(d, 2) and [at(e, n)[0] for n in (1, 3, 4)] == pytest.approx([96, 112, 120], abs=0.02) and all(clear(e, n) >= clear(d, n) for n in (1, 2, 3, 4))


def test_two_pipes_by_a_column_move_one_and_the_note_says_one():
    e = SP.spread(doc(pipe(1, "P-1", 100), pipe(2, "P-1", 104), members=[concrete(115, -5, 127, 5)]))
    assert e["spread"]["moved"] == [1] and "1 sleeve stands where no plan draws them" in SP.words(e)[0] and "the pipes of 1 riser are spread" in SP.words(e)[0]


def test_a_row_by_a_column_is_never_drawn_together():
    d = doc(pipe(1, "P-1", 100), pipe(2, "P-1", 104), pipe(3, "P-1", 124), members=[concrete(79, -5, 91, 5)])
    e = SP.spread(doc(pipe(1, "P-1", 100), pipe(2, "P-1", 104), pipe(3, "P-1", 111), members=[concrete(79, -5, 91, 5)]))
    assert [at(e, n)[0] for n in (1, 2, 3)] == pytest.approx([100, 108, 116], abs=0.02)
    assert SP.done(SP.spread(d)) and clear(SP.spread(d), 3) >= clear(d, 3)


def test_between_two_columns_the_row_stays_as_drawn_and_says_why():
    d = doc(*ROW, members=[concrete(75, -5, 87, 5), concrete(121, -5, 133, 5)])       # 10 in clear on both sides
    e = SP.spread(d)
    assert not SP.done(e) and "would come nearer to a concrete column" in left(d) and "within 3 ft" in left(d) and "Left as the plan draws them, P-1: 1 to 3" in e["trouble"][0]["text"]


def test_a_row_away_from_a_column_still_hits_nothing():
    assert "no room beside sleeve 4" in left(doc(*ROW, pipe(4, "P-9", 88), members=[concrete(121, -5, 133, 5)]))


def test_a_row_with_no_hole_within_three_feet_stays_about_its_middle():
    e = SP.spread(doc(*ROW, members=[concrete(170, -5, 182, 5)]))
    assert (at(e, 1)[0] + at(e, 3)[0]) / 2 == pytest.approx(104, abs=0.02) and "laid out away" not in " ".join(SP.words(e))


def test_no_hole_near_a_concrete_column_ever_comes_nearer():
    import random
    rnd, moved, by, kept = random.Random(11), 0, 0, 0
    for _ in range(400):
        a, n, x, y, ps = rnd.uniform(0, math.pi), rnd.randint(2, 6), 100.0, 100.0, []
        for k in range(n):
            ps.append(pipe(k + 1, "P-1", x, y, d=rnd.choice((2.0, 4.0, 6.0, 8.0))))
            step = rnd.uniform(1.0, 9.0)
            x, y = x + step * math.cos(a), y + step * math.sin(a)
        ps += [pipe(n + 1 + k, "P-1", x + rnd.uniform(3, 12) * math.cos(a), y + rnd.uniform(3, 12) * math.sin(a)) for k in range(rnd.randint(0, 1))]
        cols = []
        for _k in range(rnd.randint(1, 3)):
            bx, by_ = rnd.uniform(20, 170), rnd.uniform(20, 170)
            cols.append(concrete(bx, by_, bx + rnd.uniform(10, 30), by_ + rnd.uniform(10, 30)))
        d = doc(*ps, members=cols)
        e = SP.spread(d)
        kept += bool(e is not d and not SP.done(e))
        for s in e["sleeves"]:
            if s.get("moved"):
                moved += 1
                for k in range(len(cols)):
                    was, now = clear(d, s["no"], k), clear(e, s["no"], k)
                    by += now <= 36
                    assert now > 36 or now >= was - 0.03
    assert moved > 200 and by > 100 and kept > 20


# ── what would let a row move ───────────────────────────────────────────────

BLIND = dict(pipe_size={"inches": None, "status": "to_confirm"}, hole={"d_in": None, "status": "to_confirm"})


def asked(*qs, at="2nd floor"):
    return dict(doc(ROW[0], pipe(2, "P-1", 104, **BLIND), ROW[2], pipe(4, "P-2", 500), pipe(5, "P-2", 504, **BLIND), pipe(6, "P-2", 508)),
                floor={"key": "2", "label": at}, questions=[{"id": i, "sleeve_nos": n} for i, n in qs])


def test_the_screen_is_told_which_answers_can_give_the_sizes_that_are_missing():
    p = SP.payload([asked(("row_pattern", [5]), ("riser_corner", [2, 5]), ("duct:2:x", [2]))], None)
    assert p["sleeves"] == 0 and p["helps"] == [{"id": "riser_corner", "floor": "2nd floor"}, {"id": "row_pattern", "floor": "2nd floor"}]


def test_a_pipe_beside_the_row_that_the_spread_would_reach_counts_too():
    """The engineer's line names the pipes that are too close; the one with no size that stands on in the row holds them back as much."""
    d = dict(doc(pipe(1, "P-1", 100), pipe(2, "P-1", 104), pipe(3, "P-1", 109.5, **BLIND)), floor={"key": "2", "label": "2nd floor"}, questions=[{"id": "riser_corner", "sleeve_nos": [3]}])
    assert d["trouble"][0]["of"] == [1, 2] and left(d) == "the hole of sleeve 3 has no size yet"
    assert [h["id"] for h in SP.payload([d], None)["helps"]] == ["riser_corner"]


def test_a_question_that_cannot_help_or_was_put_aside_is_not_named():
    assert SP.payload([asked(("riser_corner", [99]))], None)["helps"] == []
    assert SP.payload([asked(("riser_corner", [2, 5]))], None, skip={"riser_corner"})["helps"] == []
    d = asked(("riser_corner", [2]))                       # two holes of the row are not known and the question is about one: a yes does not free the row
    d["sleeves"] = [dict(s, **BLIND) if s["no"] in (1, 5) else s for s in d["sleeves"]]
    assert SP.payload([d], None)["helps"] == []


def test_a_hole_nobody_knows_the_size_of_is_never_given_a_place():
    d = doc(ROW[0], pipe(2, "P-1", 104, d=None, pipe_size={"inches": None}, hole={"d_in": None, "status": "to_confirm"}), ROW[2])
    assert left(d) == "the hole of sleeve 2 has no size yet" and not SP.done(SP.spread(d))


@pytest.mark.parametrize("pipes,why", [(((100, 0), (104, 0), (102, 4)), "one row"), (((100, 0), (100, 0)), "one place")])
def test_pipes_that_stand_in_no_row_are_left(pipes, why):
    assert why in left(doc(*[pipe(n + 1, "P-1", x, y) for n, (x, y) in enumerate(pipes)]))


def test_any_row_either_fits_or_stays_as_drawn():
    """Made-up rows of every kind beside made-up columns: no moved hole stands in, or nearer than the gap to, anything, whatever the row looks like."""
    import random
    rnd, moved = random.Random(7), 0
    for _ in range(300):
        a, n = rnd.uniform(0, math.pi), rnd.randint(2, 6)
        x, y, ps = 100.0, 100.0, []
        for k in range(n):
            ps.append(pipe(k + 1, "P-1", x, y, d=rnd.choice((2.0, 4.0, 6.0, 8.0))))
            step = rnd.uniform(1.0, 9.0)
            x, y = x + step * math.cos(a), y + step * math.sin(a)
        ps += [pipe(n + 1 + k, f"V-{k}", rnd.uniform(60, 150), rnd.uniform(60, 150)) for k in range(2)]
        bx, by = rnd.uniform(60, 140), rnd.uniform(60, 140)
        d = doc(*ps, members=[block("column", bx, by, bx + 12, by + 18)])
        e = SP.spread(d)
        hs = {h.no: h for h in E.holes(e)}
        for s in e["sleeves"]:
            if s.get("moved"):
                moved += 1
                gap, inside, _d = E._to_poly(hs[s["no"]], np.array(d["frame_members"][0]["polygon_pt"], float), 1.0)
                assert not inside and gap > 0.5
                assert all(E._apart(hs[s["no"]], h, 1.0) >= min(2.0, E.BETWEEN_IN) - 0.03 for m, h in hs.items() if m != s["no"])
    assert moved > 100


# ── the building, its files, the screen ─────────────────────────────────────

def three(f, w):
    return [M.riser(f, "P-1", sv, 100 + 4 * k, 100, f'4" {w}') for k, sv in enumerate(("sanitary", "vent", "storm"))]


ROWS = [r for f, w in zip("123", ("UP", "UP&DN", "DN")) for r in three(f, w)]


def held():
    h = W.held()
    return dict(h, data=S.pack(dict(S.unpack(h["data"]), plumbing=ROWS)))


def floor(on):
    d = H.in_plain_words(next(d for d in S.floors(S.unpack(held()["data"]), RULE, None, None, project_id="x", track="filed", made_at="x") if d["floor"]["key"] == "2"))
    return SP.spread(d) if on else d


def text_of(data):
    from pypdf import PdfReader
    return [" ".join(p.extract_text().split()) for p in PdfReader(io.BytesIO(data)).pages]


def test_every_sheet_the_schedule_and_the_files_say_that_it_is_a_suggestion():
    e = floor(True)
    assert len(e["spread"]["moved"]) == 2 and all(s["dims"] != s["plan_dims"] for s in e["sleeves"] if s.get("moved"))
    pages = text_of(S.drawn(e, {}, META)["pdf"])
    assert all("SUGGESTED SPREAD, NOT ON THE PLANS" in p and "DRAFT FOR ENGINEER REVIEW" in p for p in pages)
    said = e["sleeves"][0]["moved"]["text"]
    assert any(f"moved {said}" in p for p in pages) and any("Grey broken ring" in p for p in pages)
    wb = X.workbook([e], META)
    assert all(any(SP.MARK in str(c.value) for r in ws.iter_rows(max_row=6) for c in r if c.value) for ws in wb)
    assert "Moved from the plan" in [c.value for r in wb["Plumbing sleeves"].iter_rows() for c in r]
    f = DX.dxf(e, META).decode("cp1252", "replace")
    assert SP.MARK in f and DX.SUGGESTED in f and "PLAN-PLACE-OF-MOVED-SLEEVE" in f


def test_without_a_persons_choice_no_file_has_a_word_of_it():
    d = floor(False)
    assert not any("SUGGESTED SPREAD" in p or SP.MARK in p for p in text_of(S.drawn(d, {}, META)["pdf"]))
    assert SP.MARK.encode() not in DX.dxf(d, META) and "Moved from the plan" not in [c.value for r in X.workbook([d], META)["Plumbing sleeves"].iter_rows() for c in r]


def test_a_person_turns_it_on_and_off_and_the_numbers_and_the_list_stay():
    db = W.db_with(held())
    _r, l0, f0, on, l1, f1, pdf, off, l2, f2 = W.ask(db, "admin", ("PUT", "/rule", {"add_in": 2}), ("GET", "", None), ("GET", "/2", None), ("PUT", "/spread", {"on": True}), ("GET", "", None),
                                                   ("GET", "/2", None), ("GET", "/2/sheet.pdf", None), ("PUT", "/spread", {"on": False}), ("GET", "", None), ("GET", "/2", None))
    assert on.status_code == off.status_code == 200
    a, b, c = (x.json()["spread"] for x in (l0, l1, l2))
    assert not a["on"] and b["on"] and not c["on"] and a["risers"] == b["risers"] == 2 and a["sleeves"] == b["sleeves"] == 4 and b["by"] == "admin person"
    one, two, last = (x.json() for x in (f0, f1, f2))
    assert one["sleeves"] == last["sleeves"] and [s["no"] for s in one["sleeves"]] == [s["no"] for s in two["sleeves"]] and [s["hole"] for s in one["sleeves"]] == [s["hole"] for s in two["sleeves"]]
    assert [s["x"] for s in one["sleeves"]] != [s["x"] for s in two["sleeves"]] and [t["sleeves"] for t in one["decide"]] == [t["sleeves"] for t in two["decide"]] and l0.json()["floors"] == l1.json()["floors"]
    assert "SUGGESTED_SPREAD" in pdf.headers["content-disposition"] and "DRAFT" in pdf.headers["content-disposition"]


def test_what_is_kept_of_the_places_is_the_plans():
    """The numbers are remembered by place, so the places remembered are the drawn ones, also when the first look at the floors is with the spread."""
    def kept(person):
        W.server._SLEEVE_FLOORS.clear()
        db = W.db_with(held())
        db[S.ANSWERS].docs.append(dict(person, _id=str(W.PROJ), project_id=str(W.PROJ), changed_at="x"))
        lst, = W.ask(db, "admin", ("GET", "", None))
        return lst.json()["spread"], [d["given"] for d in db[S.COLLECTION].docs if d["record_type"] == S.R_NUMBERS]
    (off, plain), (on, moved) = kept(RULE), kept(SP.with_choice(RULE, "filed", "r1", True, "a person", "x"))
    assert not off["on"] and on["on"] and on["sleeves"] == 4 and plain and plain == moved


def test_the_drawings_read_again_show_their_own_places_first():
    db = W.db_with(held())
    W.ask(db, "admin", ("PUT", "/rule", {"add_in": 2}), ("PUT", "/spread", {"on": True}))
    col = db[S.COLLECTION].docs
    col[:] = [dict(held(), run="r2")]
    lst, = W.ask(db, "admin", ("GET", "", None))
    assert not lst.json()["spread"]["on"] and lst.json()["spread"]["risers"] == 2


@pytest.mark.parametrize("who", ["super", "cp", "other_company", "pm_elsewhere", None])
def test_who_may_not_see_the_drawing_may_not_spread_it(who):
    db = W.db_with(held())
    r, = W.ask(db, who, ("PUT", "/spread", {"on": True}))
    assert r.status_code in (401, 403, 404) and not db[S.ANSWERS].docs


def test_the_picture_of_the_floor_is_drawn_again_with_the_spread():
    db = W.db_with(held())
    _r, a, _on, b = W.ask(db, "admin", ("PUT", "/rule", {"add_in": 2}), ("GET", "/2/picture", None), ("PUT", "/spread", {"on": True}), ("GET", "/2/picture", None))
    assert base64.b64decode(b.json()["image"].split(",")[1])[:4] == b"\x89PNG" and a.json()["image"] != b.json()["image"]
