"""WHAT THE FOURTH REVIEW OF THE SLEEVE DRAWING FOUND, each as one general rule on made-up readings (no customer drawing): a pipe that a note names and nobody told of, two
pipes drawn as arcs side by side, a riser that steps aside and was asked about twice, a pipe end whose note already says where it goes, and sentences that were not true."""
from __future__ import annotations

import math
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_stack_is_the_pipe_its_tag_points_at as T  # noqa: E402
import test_sleeve_duct_and_riser_holes as U  # noqa: E402
import test_sleeve_shop_drawing_places as F  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402
from lib import plan_sleeve_titles as N  # noqa: E402
from lib import plan_stacks as K  # noqa: E402
from lib import plan_stacks_symbols as Y  # noqa: E402
from test_sleeve_shop_drawing_places import PPI, base, build, columns, ends, riser  # noqa: E402


def open_(d):
    return [n for n in d["not_placed"] if not n["settled"]]


def all_words(d):
    """Every sentence a floor's drawing prints about its holes."""
    out = [n["reason"] for n in d["not_placed"]] + [q["text"] + " " + q["why"] for q in d["questions"]] + [n["reason"] for n in (d.get("duct_info") or {}).get("not_placed") or ()]
    for s in d["sleeves"]:
        out += [s["passes"]["text"], s["service_basis"], *s["doubt"], *s["confirm"]]
    for s in d.get("ducts") or ():
        out += [*s["doubt"], *s["confirm"]]
    return out


def duct_open(d):
    return [n["reason"] for n in d["duct_info"]["not_placed"] if not n["settled"]]


# ── 1: every pipe a note names ──────────────────────────────────────────────

def _riser_page(lines, more=()):
    pg = U.Page()
    pg.ring(300, 200, 4)
    pg.note(420, 260, lines, to=((300, 200), 4))
    for ls, at, to in more:
        pg.note(*at, ls, to=(to, 3))
        pg.ring(*to, 3)
    return pg


@pytest.mark.parametrize("lines, size", [
    (['4" COMBINED FSP/SPKR RISER UP/DN W/ 2" FCV ASSEMBLY,', '2" DRAIN RISER & 2 1/2" ANGLE VALVE, CHAIN & CAP'], 2.0),
    (['4" FSP RISER & 2" DRAIN RISER UP/DN'], 2.0), (['6" FSP RISER UP & DN', '1 1/4" TEST DRAIN RISER'], 1.25)])
def test_every_pipe_a_note_names_is_told_of_on_each_floor(lines, size):
    m, = D.read(_riser_page(lines), False)["marks"]
    assert (size,) in [tuple(a["size"]) for a in m.get("also") or ()] + [tuple(s["size"]) for s in m["says"]] and m.get("also")
    at = dict(m, at=[300 * PPI, 60 * PPI], d=4 * PPI)
    d = U.floors([U.sheet(f, [at], trade="sprinkler") for f in "123"])
    for f in "23":
        assert len(d[f]["ducts"]) == 1
        named = [t for t in duct_open(d[f]) if "one more pipe" in t]
        assert len(named) == 1 and ("DRAIN RISER" in named[0] or d[f]["ducts"][0]["size"]["in"] == [size])


@pytest.mark.parametrize("line", ['4" FSP RISER UP & DN W/ 2 1/2" HOSE VALVE', '4" FSP RISER UP & DN W/ 2" FCV ASSEMBLY', '4" SPKR RISER UP/DN W/ 1" ANGLE VALVE & CAP'])
def test_the_size_of_a_fitting_is_no_pipe(line):
    m, = D.read(_riser_page([line]), False)["marks"]
    assert not m.get("also")


def test_a_duct_note_that_names_two_ducts_tells_of_both():
    p = D.parse(["20X12 SUPPLY & 10X8 RETURN DUCTS UP"])
    said = {tuple(s["size"]) for s in (p or {}).get("says") or ()} | {tuple(a["size"]) for a in D.named_too(p, ["20X12 SUPPLY & 10X8 RETURN DUCTS UP"], [], True)}
    assert {(20, 12), (10, 8)} <= said


@pytest.mark.parametrize("seed", range(12))
def test_a_note_that_goes_floor_by_floor_or_way_by_way_names_one_duct(seed):
    r = random.Random(seed)
    size = lambda: f"{2 * r.randint(3, 8)}X{2 * r.randint(3, 5)}"
    a, b, c = size(), size(), size()
    ls = r.choice([[f"5FL {a} DN {b} UP", f"6FL {b} UP", f"7FL {b} DN"], [f"5FL {a} DN & UP", f"6FL {c} UP", f"7FL {c} DN"], [f"{a} DN", f"{b} UP"], [f"{a} UP & DN"], [f"5FL {a} DN {b} UP 6FL {b} UP 7FL {c} UP"]])
    p = D.parse(ls)
    assert p and D.named_too(p, ls, [], True) == []


# ── 2: two pipes side by side, drawn as arcs ────────────────────────────────

@pytest.mark.parametrize("turn", range(0, 360, 15))
def test_two_short_arcs_are_a_pipe_whichever_way_they_face(turn):
    """Two arcs of a little less than a quarter each, across from one another: a pipe trimmed by the line that runs through it. An arc that faces left runs over
    the half turn, where the angle starts again, and is kept in two parts."""
    def arc(mid, wide=86.0):
        a, b = ((v + math.pi) % math.tau - math.pi for v in (mid - math.radians(wide / 2), mid + math.radians(wide / 2)))
        return {"x": 470.0, "y": 350.0, "r": 2.25, "layer": "P-Pipe-Domc-Sply", "intervals": [(a, b)] if a < b else [(-math.pi, b), (a, math.pi)]}
    t = math.radians(turn)
    got = K.pipe_rounds([arc(t), arc(t + math.pi)])
    assert len(got) == 1 and (got[0]["x"], got[0]["y"]) == (470.0, 350.0)
    assert not K.pipe_rounds([arc(t, 70.0), arc(t + math.pi / 2, 70.0)])                            # two arcs side by side are a corner, not a pipe


@pytest.mark.parametrize("letter, want", [("CW", "cold water"), ("W", "hot water")])
def test_a_tag_whose_arrow_enters_two_pipes_at_once_is_the_one_on_the_layer_of_its_service(letter, want):
    pipes = [{"x": 100.0, "y": 97.8, "r": 2.25, "layer": "a", "system": "hot water", "closed": True}, {"x": 100.0, "y": 102.2, "r": 2.25, "layer": "b", "system": "cold water", "closed": True}]
    lead = {"tip": (98.0, 100.0), "dir": (1.0, 0.0), "arrow_len": 6.0}
    st, why = K.stack_at(lead, pipes)
    tag = {"letter": letter, "id": letter + "-1", "leaders": [{"stack": st, "why": why, "tip": lead["tip"], "reached": lead.get("reached")}]}
    getattr(K, "by_its_service", lambda t: None)(tag)
    got = tag["leaders"][0]["stack"]
    assert got and got["systems"] == [want]


def test_a_riser_of_the_floor_below_is_not_said_to_be_the_pipe_of_another_service_beside_it():
    """CW-14 goes up; the only mark of that name here is drawn as hot water, a foot and a half away: the plan does not say that this is it."""
    low = [riser("1", "CW-14", "cold water", 120, 60, '3/4" UP')]
    up = [riser("2", "CW-14", "cold water", 138, 60, '3/4" DN')]
    up[0]["pipe_systems"] = ["hot water"]
    d = build(low + up)["2"]
    assert not any(n["tag"] == "CW-14" and n["settled"] for n in d["not_placed"])
    assert any(q["id"].startswith("pass:") and "hot water" in q["why"] for q in d["questions"])


@pytest.mark.parametrize("dx, dy", [(0.0, 0.0), (3.0, 1.0)])
def test_the_other_plan_is_looked_up_before_it_is_said_to_draw_nothing(dx, dy):
    low = [riser("1", "S-3", "sanitary", 120, 60, '4" UP'), base("1", record_type="pipe_symbols", symbols=[], unread=[{"x": 9.0, "y": 9.0, "why": "the app could not read a name", "at_arch": (150 * PPI, 60 * PPI)}])]
    d = build(low + [riser("2", "V-9", "vent", 120 + dx, 60 + dy, '2" UP&DN'), riser("2", "V-8", "vent", 151, 60, '2" UP&DN'), riser("2", "V-7", "vent", 300, 60, '2" UP&DN')])["2"]
    got = {s["tag"]: " ".join(s["doubt"]) for s in d["sleeves"]}
    assert "only sanitary S-3" in got["V-9"] and "a pipe that could not be told" in got["V-8"] and "only sanitary" not in got["V-7"]


@pytest.mark.parametrize("there, said", [(None, "draws nothing there"), ("box", "draws there only a crossed outline of 9 x 3 in without a note"), ("mark", 'draws there only a 10 x 8 in duct with the note')])
def test_a_duct_plan_is_looked_up_before_it_is_said_to_draw_nothing(there, said):
    up = U.sheet("2", [U.mark(302, 61, "10X8 UP", 10, 8, tag="TE 1")] if there == "mark" else [], boxes=[(302, 61, 9, 3)] if there == "box" else [])
    d = U.floors([U.sheet("1", [U.mark(300, 60, "24X6 UP", 24, 6, tag="KE 9")]), up])["2"]
    q, = [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert said in q["why"]


@pytest.mark.parametrize("here_too", [True, False])
@pytest.mark.parametrize("turned", [False, True])
def test_the_plan_below_is_not_said_to_draw_a_riser_elsewhere_where_it_draws_it_here_as_another_service(here_too, turned):
    """The floor below draws the tag twice: a vent 4 ft off, and here, with the line of the drain. The hole here is not "4'-0\" from" the one below."""
    riser_ = lambda f, sv, y, note: dict(riser(f, "S-1", sv, 120, y, note), tag_system="sanitary", pipe_systems=[sv])
    low = [riser_("1", "vent", 108, '4" UP')] + ([riser_("1", "sanitary", 60, '4" UP')] if here_too else [])
    d = build([*(low[::-1] if turned else low), riser_("2", "vent", 60, '4" DN'), riser("1", "V-9", "vent", 300, 60, '2" UP'), riser("2", "V-9", "vent", 300, 60, '2" DN')])["2"]
    x, = [s for s in d["sleeves"] if s["tag"] == "S-1"]
    said = " ".join(x["confirm"])
    assert ("do not agree on its place" in said) == (not here_too)
    assert ("draws the line of S-1 as sanitary" in said) == here_too


# ── 3: a riser that steps aside is asked about once ─────────────────────────

@pytest.mark.parametrize("trade, note, k", [("mechanical", '5" UP', {"d": 5}), ("sprinkler", '2" SPKR RISER UP', {"d": 2}), ("mechanical", "12X8 UP", {"w": 12, "h": 8})])
@pytest.mark.parametrize("step", [22, 40])
def test_what_steps_aside_without_a_tag_is_one_hole_and_no_question_at_its_old_place(trade, note, k, step):
    up = note.replace("UP", "UP & DN")
    d = U.floors([U.sheet("1", [U.mark(300, 60, note, **k)], trade=trade), U.sheet("2", [U.mark(300 + step, 60, up, **k)], trade=trade), U.sheet("3", [U.mark(300 + step, 60, up, **k)], trade=trade)])["2"]
    x, = d["ducts"]
    assert x["at_pt"][0] == pytest.approx((300 + step) * PPI, abs=1)
    assert not [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert any("D-1" in n["reason"] for n in d["duct_info"]["not_placed"] if n["settled"])


# ── 4: a printed UP TO ... answers a pipe end ───────────────────────────────

def _end_page(lines, at=(300.0, 200.0), more=()):
    """A pipe drawn end-on with no tag, a note beside it and the note's arrow to it."""
    pg = U.Page()
    pg.drawings.append(dict(T._circle(at[0], at[1], 2.6, "P-Pipe-Strm"), width=0.5, filled=False))
    x0 = at[0] + 40
    pg.note(x0, at[1] + 60, lines, to=(at, 2.6))
    for d in pg.drawings[1:]:
        d["layer"] = "10 TEXT"
    return pg


@pytest.mark.parametrize("lines, ways", [(["UP TO RD/ORD", "(51 GPM)"], "up"), (['4" UP'], "up"), (['4" DN'], "down"), (["SEE DETAIL 4", "TYPICAL"], None)])
@pytest.mark.parametrize("at", [(300.0, 200.0), (511.3, 402.7)])
def test_a_note_with_an_arrow_to_a_pipe_end_is_read_and_answers_it(lines, ways, at):
    got = K.locate(_end_page(lines, at))
    found = Y.name_symbols({"p": got["symbol_candidates"]})["p"]
    s, = [s for k in ("symbols", "unread") for s in found[k]]
    assert (s["x"], s["y"]) == pytest.approx(at, abs=0.1)
    assert (s.get("note") or [None])[0] == (lines[0] if ways else None)
    place = lambda f: base(f, record_type="pipe_symbols", symbols=[dict(s, kind="pipe", system="storm", through=None, at_arch=(120 * PPI, 60 * PPI))])
    d = build([place("2"), riser("1", "S-1", "sanitary", 10, 10, '4" UP'), riser("2", "S-1", "sanitary", 10, 10, '4" UP&DN'), riser("3", "S-1", "sanitary", 10, 10, '4" DN')])
    here, over = d["2"], d["3"]
    asked = [q for q in here["questions"] if q["id"].startswith("ends:")]
    mine = [x for x in here["sleeves"] if x["service"] == "storm"]
    if ways == "up":
        assert not asked and not mine and any(n["settled"] and lines[0] in n["reason"] for n in here["not_placed"])
        assert any(n["service"] == "storm" for n in open_(over))                       # the slab above answers for it
    elif ways == "down":
        x, = mine
        assert not asked and lines[0] in x["passes"]["text"] and x["pipe_size"]["text"] == '4"' and not x["tag_unread"]
    else:
        assert asked and not mine


def test_a_note_that_two_ends_share_answers_both_and_a_ring_no_arrow_enters_stays_a_question():
    pg = _end_page(["UP TO RD/ORD"])
    for x in (286.5, 240.0):
        pg.drawings.append(dict(T._circle(x, 200.0, 2.6, "P-Pipe-Strm"), width=0.5, filled=False))
    n = len(pg.drawings)
    pg.note(340.0, 260.0, [], to=((286.5, 200.0), 2.6))
    for d in pg.drawings[n:]:
        d["layer"] = "10 TEXT"
    found = Y.name_symbols({"p": K.locate(pg)["symbol_candidates"]})["p"]
    got = {round(s["x"], 1): s.get("note") for s in found["symbols"] + found["unread"]}
    assert got[300.0] == got[286.5] == ["UP TO RD/ORD"] and got[240.0] is None


def test_the_note_is_read_out_of_a_plan_full_of_hatching_and_the_hatching_is_not_read(monkeypatch):
    from lib import plan_end_notes as E, plan_stroke_text as TX
    pg = _end_page([])                                          # the arrow alone: its note is drawn as strokes
    n = len(pg.drawings)
    for i, line in enumerate(["UP TO RD", "51 GPM"]):
        U._stroked(pg, line, 342.0, 260.0 + 9.0 * i)
    for d in pg.drawings[n:]:
        d["layer"] = "10 TEXT"
    for i in range(60):
        for j in range(24):
            x, y = 500.0 + 4.0 * i, 225.0 + 3.0 * j
            pg.drawings.append(T._line((x, y), (x + 3.0, y + 2.0), "10 TEXT"))
    lengths, real = [], TX.blocks
    monkeypatch.setattr(TX, "blocks", lambda polys, *a, **k: (lengths.append(len(polys)), real(polys, *a, **k))[1])
    found = Y.name_symbols({"p": K.locate(pg)["symbol_candidates"]})["p"]
    assert any(s.get("note") == ["UP TO RD"] for s in found["symbols"] + found["unread"])
    assert max(lengths) <= E.MOST_STROKES


def test_the_note_of_a_neighbour_above_is_not_the_note_of_this_arrow():
    pg = _end_page([])
    n = len(pg.drawings)
    U._stroked(pg, "HOUSE TRAP", 342.0, 260.0)                  # what the arrow comes from
    U._stroked(pg, '8" UP', 342.0, 224.0)                       # another pipe's, three lines higher
    U._stroked(pg, "487 GPM", 420.0, 236.0)
    for d in pg.drawings[n:]:
        d["layer"] = "10 TEXT"
    found = Y.name_symbols({"p": K.locate(pg)["symbol_candidates"]})["p"]
    assert not any(s.get("note") for s in found["symbols"] + found["unread"])


@pytest.mark.parametrize("note, off, one", [("UP TO AD", 1.0, True), ("UP TO AD", 40.0, False), ('4" UP', 1.0, False)])
def test_a_pipe_that_goes_up_to_a_drain_has_the_drains_own_hole(note, off, one):
    low = base("1", record_type="pipe_symbols", symbols=[{"x": 9.0, "y": 9.0, "kind": "pipe", "system": "storm", "through": None, "note": [note], "at_arch": (120 * PPI, 60 * PPI)}])
    d = build([low, ends("2", (120 + off, 60, "drain", {"kind": "area drain", "through": True})), riser("1", "V-9", "vent", 300, 60, '2" UP'), riser("2", "V-9", "vent", 300, 60, '2" DN')])["2"]
    assert len(d["sleeves"]) == 2
    n, = [n for n in d["not_placed"] if n["service"] == "storm"]
    assert n["settled"] == one and ("hole of that drain" in n["reason"]) == one


def _noted(lines, *more):
    def one(f):
        r = riser(f, "S-1", "sanitary", 120, 60, None)
        r["note_strokes"] = {"right": lines}
        return r
    return build([one("1"), one("2"), *more])["2"]


@pytest.mark.parametrize("lines, named", [
    (['4" SAN UP&DN', '2" VENT UP&DN'], ['2" VENT UP&DN']), (['4" SAN UP&DN', '3/4" DCW'], ['3/4" DCW']), (['4" SAN UP&DN & 2" VENT UP&DN'], ['2" VENT UP&DN']),
    (['4" SAN UP&DN', '2" DRAIN RISER'], ['2" DRAIN RISER']), (['4" SAN UP&DN'], []), (['4" UP&DN W/ 2" CLEANOUT'], []), (['4" UP', '4" DN'], []), (['4" SAN RISER UP & DN'], [])])
def test_every_size_with_a_pipe_word_in_a_pipes_note_is_answered_for(lines, named):
    d = _noted(lines)
    assert len(d["sleeves"]) == 1 and d["sleeves"][0]["pipe_size"]["text"] == '4"'
    more = [n["reason"] for n in d["not_placed"] if "names one more pipe" in n["reason"]]
    assert len(more) == len(named) and all(f'"{t}"' in r for t, r in zip(named, more))


def test_a_pipe_of_the_note_that_the_plan_draws_beside_it_is_not_named_as_missing():
    d = _noted(['4" SAN UP&DN', '2" VENT UP&DN'], *(riser(f, "V-1", "vent", 126, 60, '2" UP&DN') for f in "12"))
    assert len(d["sleeves"]) == 2 and not any("names one more pipe" in n["reason"] for n in d["not_placed"])


# ── 5: through the roof ─────────────────────────────────────────────────────

def _roof(low, up=()):
    st = [m for f in "23" for m in columns(f)] + [dict(m, level="ROOF", a_sheet=F.arch("roof")) for m in columns("roof")]
    ks = {**F.GRID}
    docs = F.P.build_floors(plumbing=list(low) + list(up) + [riser("roof", "V-50", "vent", 420, 200, '3" DN')], structure=st, scales={"A2": PPI, "A3": PPI, "Aroof": PPI}, grids={"S2": ks, "S3": ks, "Sroof": ks},
                            titles={"P-10roof": "ROOF PLUMBING PLAN"})
    return next(d for d in docs if d["floor"]["key"] == "roof")


@pytest.mark.parametrize("tag, service, note, vent", [("W-1", "hot water", '3/4" DHW UP THRU ROOF', False), ("G-2", "gas", '1 1/4" GAS UP THROUGH ROOF', False), ("V-3", "vent", '4" UP THRU ROOF', True), ("V-4", "vent", '4" VTR UP', True)])
@pytest.mark.parametrize("drawn", [False, True])
def test_a_pipe_through_the_roof_is_called_what_the_plan_calls_it_and_held_against_the_roofs_own_plan(tag, service, note, vent, drawn):
    d = _roof([riser("3", tag, service, 120, 60, note)], [riser("roof", tag, service, 120, 60, note.replace("UP", "DN").split(" THR")[0])] if drawn else [])
    x, = [s for s in d["sleeves"] if s["tag"] == tag]
    assert ("vent" in x["passes"]["text"]) == (vent and not drawn or "vent" in x["passes"]["text"] and vent)
    assert "VTR" not in x["passes"]["text"] or "VTR" in note
    assert bool(x["doubt"]) != drawn                                                   # the roof's plan draws nothing there: said beside the hole


# ── 6: one pipe is one sleeve ───────────────────────────────────────────────

@pytest.mark.parametrize("lines", [['2" UP FR. BELOW', '2" DCW UP FR. BELOW'], ['2" UP FR. BELOW', '2" (?) UP FR. BELOW']])
def test_the_same_tag_at_the_same_place_is_one_pipe_when_one_plans_letters_were_not_read(lines):
    """The reader of circles saw one circle and a note whose lines it could not give a service; the plan below names the same tag's pipe at the same place."""
    circle = lambda f, sv, *ls: dict(riser(f, "CW-3", "cold water", 120, 60, None, row_index=0, row_size=1, group_systems=[sv] if sv else None, system=sv, note_lines=list(ls)), pipe_systems=[])
    d = _roof([circle("3", "cold water", '2" DCW UP THRU ROOF')], [circle("roof", None, *lines)])
    x, = [s for s in d["sleeves"] if math.dist(s["at_pt"], (120 * PPI, 60 * PPI)) < 12 * PPI]
    assert x["tag"] == "CW-3" and x["service"] == "cold water" and x["pipe_size"]["text"] == '2"'
    assert not any("draws nothing of its kind" in t for t in x["doubt"]) and not any("row" in t for t in (x["service_basis"], *x["confirm"]))


def test_no_two_sleeves_of_one_pipe_stand_on_one_spot_in_any_made_up_building():
    r = random.Random(4)
    for _ in range(25):
        rows = []
        for i in range(8):
            x, y, sv = 40 + 45 * i, 60 + r.uniform(-20, 120), r.choice(["cold water", "hot water", "sanitary", "vent"])
            for f in "123":
                m = riser(f, f"X-{i}", sv, x + r.uniform(-0.2, 0.2), y, r.choice(['2" UP&DN', '2" UP', '2" DN', None]))
                if r.random() < 0.3:
                    m["pipe_systems"] = m["tag_system"] = None
                rows.append(m)
        for d in build(rows).values():
            at = [(s["at_pt"], s["tag"]) for s in d["sleeves"]]
            assert not [1 for i, a in enumerate(at) for b in at[:i] if a[1] == b[1] and math.dist(a[0], b[0]) < PPI]


# ── 7: words ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("beside", [None, "pipe", "unread"])
def test_the_circle_beside_a_short_row_is_named(beside):
    m = riser("2", "S-1", None, 100, 60, None, row_index=0, row_size=1, group_systems=["sanitary", "storm"], note_lines=['4" S DN', '4" ST DN'])
    m["pipe_systems"] = None
    more = [] if not beside else [ends("2", (107, 60, "storm", {"kind": "pipe"}))] if beside == "pipe" else \
        [base("2", record_type="pipe_symbols", symbols=[], unread=[{"x": 107 * PPI, "y": 60 * PPI, "why": "the app could not read a name", "at_arch": (107 * PPI, 60 * PPI)}])]
    d = build([riser("1", "V-9", "vent", 300, 60, '2" UP'), m, riser("2", "V-9", "vent", 300, 60, '2" DN'), *more])["2"]
    said = [t for t in all_words(d) if "names 2 pipes" in t]
    assert said and any("draws 1 circle:" in t for t in said) == (beside is None)
    assert not beside or any("another circle 0'-7\"" in t for t in said)


@pytest.mark.parametrize("text", ["20X12 S.A. UP & DN", "20X12 R.A. UP & DN", "20X12 E.A. DUCT UP & DN", "20X12 O. A. UP & DN", "20X12 TURN UP & DN", "20X12 S.A. DUCT TURNS UP & DN"])
def test_the_dotted_names_of_air_and_a_duct_that_turns_are_known_words(text):
    p = D.parse([text])
    assert p and {(s["way"], tuple(s["size"])) for s in p["says"]} == {("up", (20, 12)), ("down", (20, 12))} and not p.get("more") and not p["odd"]


def test_a_duct_whose_note_was_not_understood_is_not_said_to_have_none():
    pg = U.Page()
    pg.box(300, 90, 20 * PPI, 12 * PPI, cross=2)
    pg.note(420, 150, ["20X12 QUIBBLE ZORP FLANGE WIDGET UP & DN"], to=((300, 90), 10))
    x, = D.read(pg, True)["lost"]
    d = U.floors([U.sheet(f, lost=[x], boxes=[(200, 60, 20, 12)]) for f in "12"])["2"]
    assert any("QUIBBLE" in t for t in all_words(d)) and not any("without a note" in t for t in all_words(d))


@pytest.mark.parametrize("kind, want", [("area drain", "an area drain"), ("floor drain", "a floor drain"), ("roof drain", "a roof drain")])
def test_a_drain_is_named_with_the_right_article(kind, want):
    d = build([ends("2", (120, 60, "storm", {"kind": kind, "through": True})), riser("1", "V-9", "vent", 300, 60, '2" UP')])["2"]
    assert any(want in t for t in all_words(d)) and not any(re.search(r"\ba [aeiou]", t) for t in all_words(d))


@pytest.mark.parametrize("off, named", [(5.0, True), (30.0, False)])
def test_a_tag_whose_arrow_ends_short_names_the_sleeve_it_probably_belongs_to(off, named):
    lost = base("2", record_type="stack", tag_id="CW-6", tag_system="cold water", status="no_stack", reason="the arrow points at no pipe circle; nearest pipe circle's rim 2.7pt from the tip", tag_at=(200 * PPI, 100 * PPI),
                leader_tip=((120 + off) * PPI, 60 * PPI), note_strokes={"right": ['3/4" DN']})
    a, b = (dict(riser(f, None, "cold water", 120, 60, n), tag_id=None) for f, n in (("1", '3/4" UP'), ("2", '3/4" DN')))
    d = build([a, b, lost, riser("1", "V-9", "vent", 300, 60, '2" UP'), riser("2", "V-9", "vent", 300, 60, '2" DN')])["2"]
    no = next(s["no"] for s in d["sleeves"] if s["service"] == "cold water")
    t, = [n["reason"] for n in d["not_placed"] if n["tag"] == "CW-6"]
    assert (f"probably belongs to sleeve {no}" in t) == named
    assert all(set(n) >= {"reason", "sheet"} and "tip" not in n for n in d["not_placed"])
    from lib import plan_sleeve_sheet as H
    printed, = [n["reason"] for n in H.in_plain_words(d)["not_placed"] if n["tag"] == "CW-6"]        # what the reader of the sheet gets
    assert (f"probably belongs to sleeve {no}" in printed) == named and "rim" not in printed and "tip" not in printed


@pytest.mark.parametrize("title, want", [("LEVELS 3, 4 AND 5 SANITARY PLAN", "345"), ("PLUMBING PLAN - FLOORS 3-6", "3456"), ("3RD TO 6TH FL PLUMBING PLAN", "3456"), ("TYPICAL FLOOR PLUMBING PLAN (3RD-6TH)", "3456"),
                                         ("LEVELS 3, 4, AND 5 WATER PLAN", "345"), ("FLOORS 3 & 5 PLUMBING PLAN", "35")])
def test_a_plumbing_title_of_several_floors_names_each_of_them(title, want):
    assert sorted(re.sub(r"\D", "", str(f)) for f in N.floor_keys(title)) == list(want)


@pytest.mark.parametrize("title", ["FLOORS 6-3 PLUMBING PLAN", "FLOORS 3 TO ROOF PLUMBING PLAN", "3RD TO 6TH FL EAST WING PLUMBING PLAN", 'PLUMBING PLAN SCALE 1/4', "TYPICAL FLOOR PLUMBING PLAN"])
def test_a_title_that_is_not_wholly_understood_names_no_floors(title):
    assert not N.floor_keys(title)


@pytest.mark.parametrize("others, want", [([(None, "storm"), (None, "vent")], ["S-1", "storm", "vent"]), ([("S-2", "sanitary")], ["S-1", "S-2"]), ([(None, "cold water, vent")], ["S-1", "pipe without a tag"]),
                                          ([(None, None)], ["S-1", "pipe without a tag"])])
@pytest.mark.parametrize("settled", [False, True])
def test_a_pipe_without_a_tag_is_named_beside_the_tagged_ones_of_the_same_reason(others, want, settled):
    """\"S-1, 3 of them\" hid a storm pipe and a vent."""
    from lib import plan_sleeve_sheet as H
    rows = [{"tag": t, "service": s, "sheet": "P-1", "reason": "why", "settled": settled, "count": 1} for t, s in [("S-1", "sanitary"), *others]]
    g, = H.not_placed_groups({"not_placed": rows}, settled)
    assert g["names"] == want and g["count"] == len(rows)
