"""A PIPE THAT DROPS TO ITS FIXTURE ENDS THERE and needs no hole; one the drawings show going on keeps its hole and is told to the engineer. The riser diagram
decides. A note that says any more than a plain drop, and a gas drop no diagram ends, keep their hole, marked to confirm. Made-up drawings only."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_diagram_gives_the_pipe_its_size as RD  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_drops as DR  # noqa: E402
from lib import plan_model3d_systems as M  # noqa: E402
from lib import plan_riser_sizes as RS  # noqa: E402
from lib import plan_stacks as ST  # noqa: E402
from lib import plan_takeoff_pipes as TP  # noqa: E402

YS = {"3": 100.0, "2": 200.0, "1": 300.0}


def diagram(*risers, sheet="P-501", services=("cold water", "hot water")):
    """A riser diagram as it is read: (tag, service, the floors it passes, [the floors it stops on, how])."""
    return {"sheet": sheet, "why": None, "diagrams": [{"title": "WATER RISER DIAGRAM", "services": list(services), "floors": ["3", "2", "1"], "risers": [
        {"tag": t, "service": s, "at": [0.0, 0.0], "sizes": [], "doubt": [], "passes": list(p), "joints": [], "lines": YS, "why": None, **({"stops": [{"floor": f, "how": h} for f, h in st]} if st else {})} for t, s, p, st in risers]}]}


def row_of(f, tag, x, lines, **k):
    n = len(lines) if "size" not in k else k["size"]
    row = dict(row_size=n, note_lines=list(lines), pipe_systems=[], tag_system=None, note_strokes=None, group_systems=None, system=None)
    return [dict(T.riser(f, tag, None, x + 5 * i, 100, None, tag_at=(x * T.PPI + 60, 150.0)), **row, row_index=i) for i in range(n)]


# ── one pipe of its own ────────────────────────────────────────────────────

LOW = [T.riser("1", "P-9", "sanitary", 300, 100, '4" S UP')]
SUPPLY = [("cold water", "CW"), ("hot water", "HW"), ("gas", "G")]


def one(note, service="cold water", tag="P-1", low=LOW, sheets=(), **k):
    """The 2nd floor of a set where P-1 has this note there. `sheets`: the riser diagrams that were read, None when the reading kept none."""
    row = T.riser("2", tag, service, 100, 100, note)
    if not isinstance(note, str):
        row = dict(row, note_strokes={"right": list(note)})
    return T.build([*low, row], riser_sheets=None if sheets is None else list(sheets), **k)["2"]


def ended(service, tag="P-1"):
    return diagram((tag, service, ["3"], [("2", "above")]), services=(service,))


def kept(d, *words, tag="P-1"):
    """The hole is there, to confirm, with these words."""
    s = next((s for s in d["sleeves"] if s["tag"] == tag), None)
    assert s, [n["reason"] for n in d["not_placed"]]
    assert any(all(w in c for w in words) for c in s["doubt"]) and any(all(w in c for w in words) for c in s["confirm"]), s["doubt"]


@pytest.mark.parametrize("service, letters", SUPPLY)
def test_a_drop_that_a_riser_diagram_ends_has_no_hole(service, letters):
    d = one(f"{letters} DROP", service, sheets=[ended(service)])
    assert T.tags(d) == [] and T.why(d, "P-1") == f"{letters} DROP on P-102: ends at the fixture, so no hole; riser diagram P-501 ends it on this floor"
    assert next(n for n in d["not_placed"] if n["tag"] == "P-1")["settled"] and not [q for q in d["questions"] if q["id"].startswith("pass:")]


@pytest.mark.parametrize("service, letters", SUPPLY[:2])
def test_a_plain_drop_without_a_diagram_has_no_hole_and_stands_in_the_list_to_be_checked(service, letters):
    for sheets in ([], [ended(service, "P-2")]):
        d = one(f"{letters} DROP", service, sheets=sheets)
        n = next(n for n in d["not_placed"] if n["tag"] == "P-1")
        assert T.tags(d) == [] and not n["settled"] and d["counts"]["not_placed"] >= 1
        assert n["reason"] == f"{letters} DROP on P-102: called a drop on the plan; no riser diagram was found for it, so check"


def test_a_diagram_that_draws_the_pipe_and_not_its_end_is_named():
    d = one("CW DROP", sheets=[diagram(("P-1", "cold water", ["3"], []))])
    assert T.why(d, "P-1") == "CW DROP on P-102: called a drop on the plan; riser diagram P-501 does not show where it ends, so check"


def test_a_diagram_that_shows_the_riser_and_could_not_be_read_takes_no_hole_away():
    s = diagram(("P-1", "cold water", ["3"], []))
    s["diagrams"][0]["risers"] = [{"tag": "P-1", "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"}]
    kept(one("CW DROP", sheets=[s]), "called a drop on the plan", "Riser diagram P-501 shows this riser, and the app could not read its pipe there")
    other = dict(s, diagrams=[dict(s["diagrams"][0], services=["sanitary"])])                                        # a diagram of other pipes says nothing of it
    assert "no riser diagram was found for it" in T.why(one("CW DROP", sheets=[other]), "P-1")


def unread(*tags, service="hot water"):
    s = diagram(("P-1", service, ["3"], []), services=(service,))
    s["diagrams"][0]["risers"] = [{"tag": t, "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"} for t in tags]
    return s


def test_a_drop_whose_diagram_could_not_be_read_is_one_question_to_the_engineer_with_all_its_floors():
    drop = lambda f, tag, x, note="HW DROP": T.riser(f, tag, "hot water", x, 100, note)                                 # noqa: E731
    docs = T.build([*LOW, drop("2", "P-5", 100), drop("3", "P-5", 100), drop("3", "P-10", 200), drop("3", "P-8", 250)], riser_sheets=[unread("P-5", "P-10")])
    of = lambda d: [t for t in d["trouble"] if "could not read where" in t["text"]]                                     # noqa: E731
    (two,), (three,) = of(docs["2"]), of(docs["3"])
    words = ('P-102 and P-103 say "HW DROP" at risers P-5 (the 2nd floor and the 3rd floor) and P-10 (the 3rd floor); riser diagram P-501 shows these risers, '
             "but the app could not read where the hot water ends. Does it go through the floor?")
    assert two["text"].endswith(words) and three["text"].endswith(words)
    tags = lambda d, t: [s["tag"] for s in d["sleeves"] if s["no"] in t["of"]]                                         # noqa: E731
    assert tags(docs["2"], two) == ["P-5"] and sorted(tags(docs["3"], three)) == ["P-10", "P-5"]


def test_the_question_of_one_riser_is_said_of_one_and_none_is_asked_where_the_diagram_answers():
    d = one("HW DROP", "hot water", sheets=[unread("P-1")])
    assert [t["text"].split(": ", 1)[1] for t in d["trouble"]] == ['P-102 says "HW DROP" at riser P-1 (the 2nd floor); riser diagram P-501 shows this riser, but the app could not read where the hot water ends. Does it go through the floor?']
    assert not one("HW DROP", "hot water", sheets=[ended("hot water")])["trouble"] and not one("HW DROP", "hot water", sheets=[])["trouble"]
    assert not one("HW DROP TO CELLAR", "hot water", sheets=[unread("P-1")])["trouble"]                                 # the note itself says where it goes


def test_one_riser_that_ends_is_not_called_open_for_another_of_the_same_words():
    rows = [*LOW, T.riser("2", "P-1", "cold water", 100, 100, "CW DROP"), T.riser("2", "P-2", "cold water", 200, 100, "CW DROP")]
    d = T.build(rows, riser_sheets=[ended("cold water", "P-2")])["2"]
    assert "called a drop" in T.why(d, "P-1") and "ends at the fixture" in T.why(d, "P-2")
    assert {n["tag"]: bool(n["settled"]) for n in d["not_placed"] if n["tag"] in ("P-1", "P-2")} == {"P-1": False, "P-2": True}


def test_a_gas_drop_keeps_its_hole_until_a_diagram_ends_it():
    kept(one("G DROP", "gas"), "G DROP", "called a drop on the plan", "no riser diagram was found for it")
    kept(one('1-1/4" GAS DROP', "gas", sheets=[ended("gas", "P-2")]), "called a drop on the plan")


@pytest.mark.parametrize("service, letters", SUPPLY)
def test_a_reading_that_kept_no_riser_diagrams_keeps_the_hole(service, letters):
    kept(one(f"{letters} DROP", service, sheets=None), "called a drop on the plan", "riser diagrams were not kept with this reading")


# the plan of the floor below, read whole
WATER = T.riser("1", "P-7", "cold water", 400, 200, "CW UP & DN")


def test_a_floor_below_that_was_read_whole_and_draws_nothing_there_shows_the_end():
    looked = T.ends("1", (500, 200, "sanitary", {}))
    d = one("CW DROP", low=[*LOW, WATER, looked])
    assert T.tags(d) == [] and T.why(d, "P-1") == "CW DROP on P-102: ends at the fixture, so no hole; P-101, the floor below, draws no cold water pipe there"
    kept(one("G DROP", "gas", low=[*LOW, WATER, looked]), "called a drop on the plan")


@pytest.mark.parametrize("more", [
    [WATER],                                                                                                                      # not looked at for pipes without a tag
    [T.ends("1", (500, 200, "sanitary", {}))],                                                                                    # no water plan
    [WATER, T.ends("1", (104, 100, "cold water", {}))],                                                                           # a pipe without a note stands there
    [WATER, T.ends("1", (104, 100, None, {}))],                                                                                   # one nobody could name
    [WATER, T.ends("1", (500, 200, "sanitary", {})), T.riser("1", "P-1", "cold water", 250, 100, None)],                          # the same riser, its note not read
    [WATER, T.ends("1", (500, 200, "sanitary", {})), T.riser("1", "P-1", "cold water", 100, 100, "CW DN")],                       # the same riser with a cold water pipe
    [WATER, T.ends("1", (500, 200, "sanitary", {})), dict(T.riser("1", None, None, 100, 100, None), status="no_stack", at_arch=None, stack_at=None, pipe_systems=[])]])  # a tag not read
def test_a_floor_below_that_may_draw_it_shows_nothing(more):
    d = one("CW DROP", low=[*LOW, *more])
    assert T.tags(d) == [] and "called a drop on the plan" in T.why(d, "P-1")


# ── more words than a drop ─────────────────────────────────────────────────

@pytest.mark.parametrize("note", ["CW DROP TO CELLAR", "CW DROP TO BASEMENT", "CW DROP TO 1ST FL", "CW DROP THRU SLAB", "CW DROP THROUGH FLOOR", "CW DROP CONT.", "CW DROP TO WATER HEATER IN CELLAR", "CW DROP & DN",
                                  "CW DROP BELOW SLAB", "CW DROP TO LAV BELOW", ["CW DROP", "& DN"], ["CW DROP", "THRU SLAB"], ["CW DROP", "CONT. IN CELLAR"], ["CW DROP", "SEE CELLAR PLAN"], ["CW DROP", "TO CELLAR"],
                                  ["CW DROP", '3/4" DN'], ["CW DROP", "CW DN"]])
@pytest.mark.parametrize("sheets", [[], [ended("cold water")]])
def test_a_note_that_says_more_than_a_drop_keeps_its_hole(note, sheets):
    kept(one(note, sheets=sheets), *([note] if isinstance(note, str) else note), "more than a plain drop")


@pytest.mark.parametrize("note", ["CW DROP", '3/4" CW DROP', '1-1/2" CW DROP.', "CW DROP DN TO LAV", "CW DROP TO KITCHEN SINK", "CW DROP TO W.C. & LAV", "CW DROP (TYP.)", "CW DROP TYP. OF 4", ['3/4"', "CW DROP"], ["CW DROP", "TYP."],
                                  ["S UP & DN", '2" V UP', "CW DROP"]])
def test_a_plain_drop_is_known_by_its_whole_note(note):
    d = one(note, sheets=[ended("cold water")])
    assert T.tags(d) == [] and "ends at the fixture" in T.why(d, "P-1")


def test_a_reading_that_kept_no_riser_diagrams_is_as_it_was_where_the_note_names_the_fixture():
    d = one("CW DROP TO LAV", sheets=None)
    assert T.tags(d) == [] and "it goes down to a fixture" in T.why(d, "P-1")


STRANGE = ("CELLAR BASEMENT FLOOR FL. SLAB THRU THROUGH CONT. CONTINUES BELOW SEE PLAN RISER HEATER METER BOILER PUMP TANK MAIN SHAFT CORE SLEEVE ROOF 1ST 2ND P-101 ? VIF NEW EXIST. OFFSET ABOVE UNDER").split()


@pytest.mark.parametrize("seed", range(120))
def test_one_word_more_anywhere_in_the_note_keeps_the_hole(seed):
    """Nothing but the words of a plain drop takes a hole away: one word that is not known, on any line and at any place of it, and the hole stays."""
    r = random.Random(seed)
    sv, w = r.choice(SUPPLY)
    note = [x for x in (r.choice(["", '3/4" ', '1-1/4" ', '2" ']) + w + " DROP" + r.choice(["", " TO LAV", " DN TO KITCHEN SINK", " TO W.C. & TUB"]), r.choice(["", "TYP."])) if x]
    assert "ends at the fixture" in T.why(one(note, sv, sheets=[ended(sv)]), "P-1"), note
    word = r.choice(STRANGE) if r.random() < 0.7 else "".join(r.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(r.randint(3, 8)))
    if r.random() < 0.4:                                              # a line of its own
        more = [*note, word] if r.random() < 0.7 else [word, *note]
    else:                                                             # behind the drop, or before the line's end
        k = r.randrange(len(note))
        ws = note[k].split()
        at = r.randint(ws.index("DROP") + 1 if "DROP" in ws else 0, len(ws))
        more = note[:k] + [" ".join(ws[:at] + [word] + ws[at:])] + note[k + 1:]
    assert not DR.plain({"note_strokes": {"right": more}, "row_size": 1}), more
    d = one(more, sv, sheets=[ended(sv)])
    if any(q["id"].startswith("pass:") for q in d["questions"]):      # ABOVE and DROP on one line: no way could be read at all, and a person is asked, with the note
        assert any(word in q["why"] for q in d["questions"])
    else:
        kept(d, word)


def test_the_drop_of_a_drain_goes_down_through_the_slab_as_before():
    assert T.tags(T.build([T.riser("2", "S-1", "sanitary", 100, 100, '4" S DROP')])["2"]) == ["S-1"]


@pytest.mark.parametrize("tag, x", [("P-1", 160), (None, 101)])
def test_a_drop_the_floor_below_sends_up_keeps_its_hole_and_is_told_to_the_engineer(tag, x):
    """By its number, or by its place."""
    d = T.build([T.riser("1", tag, "gas", x, 100, "G UP"), T.riser("2", tag, "gas", 100, 100, "G DROP")])["2"]
    s, = d["sleeves"]
    t = next(t for t in d["trouble"] if t["kind"] == "label")
    assert t["of"] == [s["no"]] and 'P-102 says "G DROP"' in t["text"] and "P-101" in t["text"] and "should say DN" in t["text"]


def test_a_drop_that_a_riser_diagram_takes_through_the_floor_keeps_its_hole():
    d = one("CW DROP", sheets=[diagram(("P-1", "cold water", ["3", "2"], []))])
    assert T.tags(d) == ["P-1"] and any("P-501 draws it through this floor" in t["text"] for t in d["trouble"])


def test_a_diagram_without_numbers_proves_nothing_and_that_is_said():
    bare = {"sheet": "P-506", "why": "its risers carry no tags", "diagrams": [{"title": "GAS RISER DIAGRAM", "services": ["gas"], "floors": ["3", "2", "1"], "risers": []}]}
    d = T.build([T.riser("1", "P-1", "gas", 100, 100, "G UP"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")], riser_sheets=[bare])["2"]
    assert any("P-506 prints no riser numbers, so it could not be matched to this riser" in t["text"] for t in d["trouble"])


# ── a row of pipes ─────────────────────────────────────────────────────────

def test_in_a_row_no_circle_is_drawn_as_certain_and_one_answer_settles_it():
    lines = ["V UP & DN", "S UP & DN", "CW & HW DROP", "ST UP & DN"]
    rows = LOW + row_of("2", "P-4", 100, lines, size=5)
    d = T.build(rows, riser_sheets=[])["2"]
    assert len(d["sleeves"]) == 5 and all(any("2 of these 5 are drops" in c and "no riser diagram was found for it, so check" in c for c in s["doubt"]) for s in d["sleeves"])
    assert any("5 holes to confirm" in n and "3 of these 5 pipes go through" in n and "No riser diagram that the app could read" in n for n in d["notes"])
    assert [q["id"] for q in d["questions"] if q["id"] == "row_order" or q["id"].startswith("pass:")] == ["row_order"]
    d = T.build(rows, answers={"row_order": "yes"}, riser_sheets=[])["2"]
    assert [s["service"] for s in d["sleeves"]] == ["vent", "sanitary", "storm"]
    assert sorted(n["reason"] for n in d["not_placed"] if n["tag"] == "P-4") == [f"{w} DROP on P-102: called a drop on the plan; no riser diagram was found for it, so check" for w in ("CW", "HW")]


def test_a_row_of_a_reading_that_kept_no_riser_diagrams_keeps_every_hole():
    rows = LOW + row_of("2", "P-4", 100, ["V UP & DN", "S UP & DN", "HW DROP"])
    d = T.build(rows)["2"]
    assert len(d["sleeves"]) == 3 and all(any("called a drop on the plan" in c for c in s["doubt"]) for s in d["sleeves"])
    d = T.build(rows, answers={"row_order": "yes"})["2"]
    assert [(s["service"], any("called a drop" in c for c in s["doubt"])) for s in d["sleeves"]] == [("vent", False), ("sanitary", False), ("hot water", True)]


@pytest.mark.parametrize("seed", range(24))
def test_no_pipe_of_a_row_that_goes_down_is_ever_lost(seed):
    r = random.Random(seed)
    lines = [f"{s} {r.choice(['UP & DN', 'DN'])}" for s in r.sample(["V", "S", "ST"], r.randint(1, 3))]
    down = len(lines)
    drops = r.sample(["CW", "HW", "G"], r.randint(1, 3))
    more = r.choice(["", "", " TO CELLAR", " THRU SLAB"])             # a word more on one line: nothing of the note is a plain drop
    lines += [f"{s} DROP" + (more if s == drops[0] else "") for s in drops]
    r.shuffle(lines)
    d = T.build(row_of("2", "P-1", 100, lines), riser_sheets=[])["2"]
    assert len(d["sleeves"]) == len(lines) and all(s["doubt"] for s in d["sleeves"])
    d = T.build(row_of("2", "P-1", 100, lines), answers={"row_order": "yes"}, riser_sheets=[])["2"]
    gone = 0 if more else len([s for s in drops if s != "G"])
    assert len(d["sleeves"]) == down + len(drops) - gone and sum("called a drop on the plan" in n["reason"] for n in d["not_placed"]) == gone
    assert sum(any("DROP" in c for c in s["doubt"]) for s in d["sleeves"]) == len(drops) - gone


# ── the plans against the riser diagram ────────────────────────────────────

def test_a_pipe_two_plans_show_is_kept_where_the_diagram_ends_it_and_the_engineer_gets_one_item():
    rows = [T.riser(f, t, "cold water", x, 100, w) for t, x in (("P-1", 100), ("P-2", 200), ("P-3", 300)) for f, w in (("1", "CW UP"), ("2", "CW UP & DN"))]
    d = T.build(rows, riser_sheets=[diagram(("P-1", "cold water", ["3"], [("2", "above")]), ("P-2", "cold water", ["3"], [("2", "at")]), ("P-3", "cold water", ["3"], []))])["2"]
    assert T.tags(d) == ["P-1", "P-2", "P-3"]
    marked = {s["tag"] for s in d["sleeves"] if any("riser diagram P-501 ends it" in c for c in s["doubt"])}
    t, = [t for t in d["trouble"] if t["kind"] == "diagram"]
    assert marked == {"P-1", "P-2"} and "P-1 and P-2" in t["text"] and "from above" in t["text"] and "P-3" not in t["text"] and not t["certain"]


# ── where a pipe of a diagram ends ─────────────────────────────────────────

def stops(*pipes, more=()):
    """`pipes`: (x, number, the height its line ends at)."""
    drawn, words = list(more), []
    for x, n, foot in pipes:
        d, w = RD.tag(x, 150, "V", n)
        drawn += [d, RD.E.lines((x, 161), (x, 176), width=0.3), RD.pipe(x, 180, foot)]
        words += w + [RD.word('3"', x + 4, 240)]
    got = RS.read(RD.sheet("VENT RISER DIAGRAM", drawn, words), "P-503")
    return {q["tag"]: [(e["floor"], e["how"]) for e in q.get("stops") or ()] for d in got["diagrams"] for q in d["risers"]}


FL = dict(RD.FLOORS)
SECOND = next(y for n, y in RD.FLOORS if n.startswith("SECOND"))
THIRD = next(y for n, y in RD.FLOORS if n.startswith("THIRD"))
STOREY = SECOND - THIRD


def test_a_pipe_ends_on_a_floor_only_when_it_comes_down_to_its_line():
    got = stops((300, "1", SECOND - 0.2 * STOREY), (500, "2", SECOND), (700, "3", SECOND - 0.6 * STOREY), (900, "4", SECOND + 0.5 * STOREY))
    assert got["V-1"] == [("2", "above")] and got["V-2"] == [("2", "at")] and got["V-3"] == [] and ("2", "above") not in got["V-4"]


def test_a_line_that_is_broken_off_and_goes_on_is_no_end():
    x, on = 300, SECOND + 0.1 * STOREY
    assert stops((x, "1", SECOND - 0.15 * STOREY), more=[RD.E.lines((x, on), (x, on + 40), width=RD.PIPE)])["V-1"] == []


# ── what the others make of it ─────────────────────────────────────────────

def stored(r, **k):
    """A row as the pipe step stores it: it has no level. A typical plan's says the floors it is for, any other is of the floor its architect's plan is titled for."""
    return dict(r, floors=None, note_strokes=None, note_lines=r["note_strokes"]["right"], row_size=1, row_index=0, footprint_arch={"type": "circle", "x": r["at_arch"][0], "y": r["at_arch"][1], "r": 3.0}, **k)


def stamped(*rows, risers=()):
    got = DR.stamp([stored(r) for r in rows], lambda: list(risers))
    assert not any(r.get("level") for r in got)
    return {(r["plumbing_sheet"], r["tag_id"]): r.get("drop") for r in got}


def test_only_a_drop_that_is_shown_to_end_is_stamped():
    low = lambda note: T.riser("1", "P-1", "hot water", 100, 100, note)                       # noqa: E731
    drop = T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")
    at = ("P-102", "P-1")
    stop = diagram(("P-1", "hot water", ["3"], [("2", "above")]))
    assert stamped(low("CW UP & DN"), drop)[at]["service"] == "hot water"                      # the floor below has the riser, and no hot water in it
    assert "riser diagram P-501 ends it" in stamped(drop, risers=[stop])[at]["why"]
    for note in ("HW UP", "HW DN", "HW ?", "SEE PLAN"):
        assert stamped(low(note), drop)[at] is None
    assert stamped(drop)[at] is None                                                          # nothing was looked at: nothing is left out for it
    assert stamped(low("CW UP & DN"), drop, risers=[diagram(("P-1", "hot water", ["3", "2"], []))])[at] is None
    assert stamped(T.riser("2", "P-1", "hot water", 100, 100, "HW DROP TO CELLAR"), risers=[stop])[at] is None


def test_a_diagram_that_shows_the_riser_and_was_not_read_leaves_the_drop_unstamped():
    s = diagram(("P-1", "hot water", ["3"], []), services=("hot water",))
    s["diagrams"][0]["risers"] = [{"tag": "P-1", "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"}]
    rows = [T.riser("1", "P-1", "hot water", 100, 100, "CW UP & DN"), T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")]
    assert stamped(*rows)[("P-102", "P-1")] and stamped(*rows, risers=[s])[("P-102", "P-1")] is None


def test_a_gas_drop_is_stamped_by_a_diagram_alone():
    low, drop = T.riser("1", "P-1", "cold water", 100, 100, "CW UP & DN"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")
    assert stamped(low, drop)[("P-102", "P-1")] is None
    assert stamped(low, drop, risers=[ended("gas")])[("P-102", "P-1")]


def test_a_row_of_a_typical_plan_is_stamped_when_every_floor_of_it_is_shown():
    rows = lambda fs: DR.stamp([dict(stored(T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")), floors=fs)], [diagram(("P-1", "hot water", ["3"], [("2", "above")]))])     # noqa: E731
    assert rows(["FLOOR_2"])[0]["drop"] and "drop" not in rows(["FLOOR_2", "FLOOR_3"])[0]


def test_the_riser_sheets_are_not_opened_when_no_drop_is_there():
    def never():
        raise AssertionError("opened")
    rows = [T.riser("2", "P-1", "hot water", 100, 100, "HW UP & DN")]
    assert DR.stamp(rows, never) == rows


def clash(drop, element="beam", drawn_as="at_level", note="HW DROP"):
    """The places the clash check lists where this pipe stands in the concrete: [(status, all its words)]."""
    import test_clash_concrete_rules as CR
    from lib import plan_clash as C
    row = dict(CR.stack(105, 105, systems=("hot water",)), note_lines=[note] if isinstance(note, str) else list(note), row_size=1, row_index=0)
    if drop:
        row["drop"] = {"line": note, "service": "hot water", "why": "x"}
    got = CR.run([CR.struct(element, CR.box(100, 100, 20, 200), drawn_as=drawn_as)], [row])
    items = C.group_same_place([C.item_view(f) for f in got["flags"] + got["within_tolerance"]])
    return [(i["status"], " ".join(i["story"])) for i in items]


@pytest.mark.parametrize("drop", [False, True])
def test_a_drop_at_a_beam_stays_in_the_list_and_is_called_a_drop(drop):
    (_status, words), = clash(drop)
    assert "called a drop on the plan (HW DROP" in words and "was not read" not in words
    assert ("shown to end at its fixture" in words) == drop


def test_one_circle_with_the_note_of_more_pipes_is_not_called_a_drop():
    (_status, words), = clash(False, note=["S UP & DN", "V UP & DN", "HW DROP"])
    assert "called a drop" not in words


@pytest.mark.parametrize("element, drawn_as", [("column", "at_level"), ("column", "below"), ("shear_wall", "below")])
def test_a_drop_loses_no_place_at_a_column_or_a_wall(element, drawn_as):
    (was, words), (now, more) = clash(False, element, drawn_as) + clash(True, element, drawn_as)
    assert was == now and "called a drop on the plan" in more and "called a drop" not in words


def test_a_drop_falls_through_no_floor():
    assert M.goes_down({"drop": {"line": "HW DROP", "service": "hot water", "why": "x"}, "note_lines": ["HW DROP"]}) == {"hot water": False}


def test_the_takeoff_counts_no_pipe_through_the_slab_for_a_drop():
    rows = [T.riser("1", "P-1", "hot water", 100, 100, "HW DN"), T.riser("2", "P-1", "hot water", 100, 100, "HW DROP"), T.riser("2", "P-2", "hot water", 200, 100, "HW DN")]
    held = {"risers": [diagram(("P-1", "hot water", ["1"], []), ("P-2", "hot water", ["2"], []), services=("hot water",))], "scales": {"A1": T.PPI, "A2": T.PPI}, "titles": {}}
    by = {r.tag: r for r in TP.read(held, rows)["risers"]}
    assert "2" not in by["P-1"].crossed and by["P-1"].plan["2"]["drops"] == "called a drop on the plan" and by["P-2"].crossed["2"] == "both"
    held["risers"] = [diagram(("P-1", "hot water", ["3"], [("2", "above")]), services=("hot water",))]
    assert {r.tag: r for r in TP.read(held, rows)["risers"]}["P-1"].plan["2"]["drops"] == "ends at the fixture"
    rows[1] = T.riser("2", "P-1", "hot water", 100, 100, "HW DROP TO CELLAR")
    at = {r.tag: r for r in TP.read(held, rows)["risers"]}["P-1"].plan["2"]
    assert at["drops"] == "called a drop on the plan, to confirm" and at["ways"]


# ── the reading ────────────────────────────────────────────────────────────

def test_a_two_with_a_foot_is_never_a_seven():
    two = [[(0.2, 2.0), (1.0, 0.0), (4.0, 0.0), (5.0, 2.0), (0.0, 9.0), (5.0, 9.0)]]
    seven = [[(0.0, 0.0), (5.0, 0.0), (1.5, 9.0)]]
    crossed = [[(0.0, 0.0), (5.0, 0.0), (1.5, 9.0)], [(1.0, 4.5), (4.5, 4.5)]]
    one = [[(1.0, 2.0), (2.5, 0.0), (2.5, 9.0)], [(0.0, 9.0), (5.0, 9.0)]]
    assert [ST.is_two(c) for c in (two, seven, crossed, one)] == [True, False, False, False]


def test_a_line_that_names_two_pipes_counts_as_two():
    assert DR.pipes_named(["V UP & DN", "CW & HW DROP", "(2) HW DROP", "ST UP & DN"]) == 6
    assert DR.pipes_named(["S UP & DN", "CW UP & DN"]) == 2


def test_a_line_for_two_pipes_takes_the_circle_that_stands_a_slot_apart():
    """Three circles that touch and a fourth a slot further on: three lines that name four pipes."""
    import test_a_layerless_riser_is_followed_by_ink as L
    of = lambda *notes: len(L.ACircleApartFromTheRow()._go(list(notes))["circles"])                   # noqa: E731
    assert of("V UP", "S UP", "CW & HW DROP") == 4 and of("V UP", "S UP", "CW DROP") == 3


def test_what_the_engineer_is_told_is_printed_in_every_file():
    from lib import plan_sleeve_dxf as DXF, plan_sleeve_sheet as H, plan_sleeve_xlsx as X
    d = T.build([T.riser("1", "P-1", "gas", 100, 100, "G UP"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")])["2"]
    assert any("should say DN" in t["text"] for t in d["trouble"])
    assert H.pdf([d], {})[:4] == b"%PDF" and X.workbook([d]) and DXF.dxf(d)


@pytest.mark.parametrize("breaks", [False, True])
def test_a_riser_sheet_is_closed_after_it_is_read(breaks, monkeypatch):
    from lib import plan_riser_sizes as RS
    shut = []

    class Page:
        def close(self):
            shut.append(1)

    def read(pg, *_a):
        if breaks:
            raise ValueError("not readable")
        return {"sheet": "P-300"}
    monkeypatch.setattr(RS, "read", read)
    got = RS.sheets([{"page_id": "r", "sheet_number": "P-300", "sheet_title": "PLUMBING RISER DIAGRAM", "discipline": "PL"}], lambda _p: Page())
    assert shut == [1] and len(got) == (not breaks)
