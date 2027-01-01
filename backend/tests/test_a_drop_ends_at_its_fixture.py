"""A PIPE THAT DROPS TO ITS FIXTURE ENDS THERE and needs no hole; one the drawings show going on keeps its hole and is told to the engineer. A drop has a hole, to
confirm, unless the drawings give the whole list of what shows its end (lib.plan_drops.proofs): every state of the note, of the place, of the riser diagram and of
the floor below is tried with every other here, with the hole and the sentence that belong to it. Made-up drawings only."""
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
from lib import plan_sleeve_drop_sheet as DP  # noqa: E402
from lib import plan_sleeve_ducts as DU  # noqa: E402
from lib import plan_sleeve_sheet as SH  # noqa: E402
from lib import plan_stacks as ST  # noqa: E402
from lib import plan_takeoff_pipes as TP  # noqa: E402

YS = {"3": 100.0, "2": 200.0, "1": 300.0}


def diagram(*risers, sheet="P-501", services=("cold water", "hot water")):
    """A riser diagram as it is read: (tag, service, the floors it passes, [the floors it stops on, how])."""
    return {"sheet": sheet, "why": None, "diagrams": [{"title": "WATER RISER DIAGRAM", "services": list(services), "floors": ["3", "2", "1"], "risers": [
        {"tag": t, "service": s, "at": [0.0, 0.0], "sizes": [], "doubt": [], "passes": list(p), "joints": [], "lines": YS, "why": None, **({"stops": [{"floor": f, "how": h, "pipes": 2 if h == "one" else 1} for f, h in st]} if st else {})} for t, s, p, st in risers]}]}


def row_of(f, tag, x, lines, **k):
    n = len(lines) if "size" not in k else k["size"]
    row = dict(row_size=n, note_lines=list(lines), pipe_systems=[], tag_system=None, note_strokes=None, group_systems=None, system=None)
    return [dict(T.riser(f, tag, None, x + 5 * i, 100, None, tag_at=(x * T.PPI + 60, 150.0)), **row, row_index=i) for i in range(n)]


# ── one pipe of its own ────────────────────────────────────────────────────

LOOKED = T.ends("1", (500, 200, "sanitary", {}))                      # the floor below was searched for pipes without a tag, and nothing on it is unknown
LOW = [T.riser("1", "P-9", "sanitary", 300, 100, '4" S UP'), LOOKED]
SUPPLY = [("cold water", "CW"), ("hot water", "HW"), ("gas", "G")]


def one(note, service="cold water", tag="P-1", low=LOW, sheets=(), **k):
    """The 2nd floor of a set where P-1 has this note there. `sheets`: the riser diagrams that were read, None when the reading kept none."""
    row = T.riser("2", tag, service, 100, 100, note)
    if not isinstance(note, str):
        row = dict(row, note_strokes={"right": list(note)})
    return T.build([*low, row], riser_sheets=None if sheets is None else list(sheets), **k)["2"]


def ended(service, tag="P-1"):
    return diagram((tag, service, ["3"], [("2", "above")]), services=(service,))


def whole(s):
    """What is said of a hole in the list, where it stands whole; at the hole itself a few words of it stand."""
    return [(s.get("whole") or {}).get(c, c) for c in s["doubt"]]


def kept(d, *words, tag="P-1"):
    """The hole is there, to confirm, with these words in the list and a dozen at the hole."""
    s = next((s for s in d["sleeves"] if s["tag"] == tag), None)
    assert s, [n["reason"] for n in d["not_placed"]]
    assert any(all(w in c for w in words) for c in whole(s)), whole(s)
    few = [c for c in s["doubt"] if "may end here" in c]
    assert few and set(few) <= set(s["confirm"]) and all(len(c.split()) <= 13 for c in few), few
    assert any(all(w in t for w in words) for nos, t in SH.doubts(d) if s["no"] in nos)


@pytest.mark.parametrize("service, letters", SUPPLY)
def test_a_drop_that_a_riser_diagram_ends_has_no_hole(service, letters):
    d = one(f"{letters} DROP", service, sheets=[ended(service)])
    assert T.tags(d) == [] and T.why(d, "P-1") == f"{letters} DROP on P-102: ends at the fixture, so no hole; riser diagram P-501 ends it on this floor"
    assert next(n for n in d["not_placed"] if n["tag"] == "P-1")["settled"] and not [q for q in d["questions"] if q["id"].startswith("pass:")]


@pytest.mark.parametrize("service, letters", SUPPLY[:2])
def test_a_plain_drop_without_a_diagram_has_no_hole_and_stands_in_the_list_to_be_checked(service, letters):
    d = one(f"{letters} DROP", service, sheets=[])
    n = next(n for n in d["not_placed"] if n["tag"] == "P-1")
    assert T.tags(d) == [] and not n["settled"] and d["counts"]["not_placed"] >= 1
    assert n["reason"] == f"{letters} DROP on P-102: called a drop on the plan; no riser diagram was found for it, so check"
    kept(one(f"{letters} DROP", service, sheets=[ended(service, "P-2")]), f"riser diagram P-501 shows no {service} at riser P-1")


def test_a_diagram_that_draws_the_pipe_and_not_its_end_is_named():
    kept(one("CW DROP", sheets=[diagram(("P-1", "cold water", ["3"], []))]), "riser diagram P-501 shows this riser, and not where its cold water ends")


def test_a_diagram_that_shows_the_riser_and_could_not_be_read_takes_no_hole_away():
    s = diagram(("P-1", "cold water", ["3"], []))
    s["diagrams"][0]["risers"] = [{"tag": "P-1", "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"}]
    kept(one("CW DROP", sheets=[s]), "called a drop on the plan", "riser diagram P-501 shows this riser, and the app could not read its pipe there")
    other = dict(s, diagrams=[dict(s["diagrams"][0], services=["sanitary"])])                                        # a diagram of other pipes says nothing of it
    assert "no riser diagram was found for it" in T.why(one("CW DROP", sheets=[other]), "P-1")


def test_one_riser_that_ends_is_not_called_open_for_another_of_the_same_words():
    rows = [*LOW, T.riser("2", "P-1", "cold water", 100, 100, "CW DROP"), T.riser("2", "P-2", "cold water", 200, 100, "CW DROP")]
    d = T.build(rows, riser_sheets=[ended("cold water", "P-2")])["2"]
    kept(d, "called a drop")
    assert T.tags(d) == ["P-1"] and "ends at the fixture" in T.why(d, "P-2") and next(n for n in d["not_placed"] if n["tag"] == "P-2")["settled"]


def test_a_gas_drop_keeps_its_hole_until_a_diagram_ends_it():
    kept(one("G DROP", "gas"), "G DROP", "called a drop on the plan", "no riser diagram was found for it")
    kept(one('1-1/4" GAS DROP', "gas", sheets=[ended("gas", "P-2")]), "called a drop on the plan")


@pytest.mark.parametrize("service, letters", SUPPLY)
def test_a_reading_that_kept_no_riser_diagrams_keeps_the_hole(service, letters):
    kept(one(f"{letters} DROP", service, sheets=None), "called a drop on the plan", "riser diagrams were not kept with this reading")


# ── every state with every other ────────────────────────────────────────────

WATER = T.riser("1", "P-7", "cold water", 400, 200, "CW UP & DN")
AT = {"x": 100 * T.PPI, "y": 100 * T.PPI, "at_arch": (100 * T.PPI, 100 * T.PPI)}
BY = {"x": 102 * T.PPI, "y": 100 * T.PPI, "at_arch": (102 * T.PPI, 100 * T.PPI)}              # two inches beside it: a mark of its own
WORD = {"cold water": "CW", "hot water": "HW", "gas": "G"}


def looked(**k):
    return dict(LOOKED, **k)


def bare(service):
    return {"sheet": "P-501", "why": "its risers carry no tags", "diagrams": [{"title": "RISER DIAGRAM", "services": [service], "floors": ["3", "2", "1"], "risers": []}]}


def lowest(service):
    """A diagram whose lowest line is this floor's: the pipe may end there, or go on on another sheet."""
    d = with_(ended(service), lines={"3": 100.0, "2": 200.0})
    d["diagrams"][0]["floors"] = ["3", "2"]
    return d


def nameless(sheet, service):
    """The diagram also takes a pipe of this service through the 2nd floor and prints no number at it."""
    sheet["diagrams"][0]["loose"] = [{"service": service, "passes": ["3", "2"], "at": [9.0, 9.0], "sizes": [], "lines": YS}]
    return sheet


def lost(service, **k):
    d = diagram(("P-2", service, ["3", "2"], []), services=(service,))
    d["diagrams"][0].update(k)
    return d


#: state -> [(how it comes about, what is said of it)]. The first of each goes into the whole table, the others are tried with everything else in order.
NOTES = {
    "plain": [(lambda w: {"right": [f"{w} DROP"]}, None), (lambda w: {"right": [f'3/4" {w} DROP TO LAV', "TYP."]}, None),
              (lambda w: {"right": [f"{w} DROP"], "ocr": w}, None)],
    "more": [(lambda w: {"right": [f"{w} DROP TO CELLAR"]}, 'the note says "{w} DROP TO CELLAR", which is more than a plain drop to a fixture'),
             (lambda w: {"right": [f"{w} DROP"], "ocr": f"{w} DROP & DN"}, 'the note says "{w} DROP", and the word reader reads "{w} DROP & DN" there, which is more than a plain drop to a fixture'),
             *[(lambda w, t=t: {"right": [f"{w} DROP"], "ocr": f"{w} {t}"}, 'the note says "{w} DROP", and the word reader reads "{w} ' + t + '" there, which is more than a plain drop to a fixture') for t in ("UP", "DR0P")],
             *[(lambda w, t=t: {"right": [f"{w} DROP", t]}, 'the note says "{w} DROP / ' + t + '", which is more than a plain drop to a fixture') for t in ("S DN", "S TO BELOW", "W DN")],
             (lambda w: {"right": [f"{w} DROP", f"{w} DN"]}, 'the note says "{w} DROP / {w} DN", which is more than a plain drop to a fixture')],
    "picture": [(lambda w: {"ocr": f"{w} DROP"}, 'the letters of the note could not be read; the word reader reads "{w} DROP" there'),
                (lambda w: {"ocr": f"{w} DROP & DN"}, 'the letters of the note could not be read; the word reader reads "{w} DROP & DN" there')]}
TWICE = "P-102 has P-1 at a second place of this floor, 25'-2 3/4\" away"
PLACES = {
    "alone": [(lambda sv: [], None), (lambda sv: [dict(T.ends("2"), other_round=1, other_at=[dict(AT)], unread=[dict(AT, system=None, why="no name")])], None),       # its own ring, read twice
              (lambda sv: [T.riser("2", "P-6", sv, 130, 100, f"{WORD[sv]} DN")], None),
              (lambda sv: [T.riser("2", None, sv, 124, 100, f"{WORD[sv]} DN")], None)],                                     # a pipe of its service without a number, two feet beside it
    "other": [(lambda sv: [T.riser("2", "P-6", sv, 102, 100, f"{WORD[sv]} DN")], "P-102 draws riser P-6 at the same place"),
              (lambda sv: [dict(T.ends("2"), other_round=1, other_at=[dict(BY)])], "P-102 draws a round mark that could not be told at the same place"),
              (lambda sv: [dict(T.ends("2"), unread=[dict(BY, system=None, why="no name")])], "P-102 draws a mark that could not be read at the same place"),
              (lambda sv: [dict(T.riser("2", "P-1", sv, 300, 100, f"{WORD[sv]} DN", tag_at=(900.0, 90.0)), status="no_leader", at_arch=None, stack_at=None)], 'P-102 has another tag P-1 that says "{w} DN", and its pipe was not found')],
    "twice": [(lambda sv: [T.riser("2", "P-1", sv, 400, 60, f"{WORD[sv]} UP & DN")], TWICE + ', with "{w} UP & DN": what the riser diagram and the plan below say of P-1 may be said of that one'),
              (lambda sv: [T.riser("2", "P-01", sv, 400, 60, None)], TWICE.replace("P-1 at", "P-01 at") + ": what the riser diagram and the plan below say of P-01 may be said of that one")],
    "unplaced": [(None, "the pipe of its tag was not found on the plan")]}
STRANGER = "through this floor, and no plan of the floor has that number: one of the numbers may be wrong"
NAMELESS = "riser diagram P-501 takes a {sv} pipe without a number through this floor"
DIAGRAMS = {
    "absent": [(lambda sv: [], "no riser diagram was found for it"), (lambda sv: [diagram(("P-1", "storm", ["3"], []), services=("storm",))], "no riser diagram was found for it"),
               (lambda sv: [{"sheet": "P-501", "title": "STORM RISER DIAGRAM", "diagrams": [], "why": "it could not be read"}], "no riser diagram was found for it")],
    "not_kept": [(lambda sv: None, "the riser diagrams were not kept with this reading")],
    "unread": [(lambda sv: [{"sheet": "P-501", "title": None, "diagrams": [], "why": "no floor lines with their names could be read on it"}], "riser diagram P-501: no floor lines with their names could be read on it"),
               (lambda sv: [bare(sv)], "riser diagram P-501 prints no riser numbers"),
               (lambda sv: [lost(sv, unread_tags=[{"read": "P-?", "services": [sv], "at": [1, 1]}])], 'riser diagram P-501 has a riser number that could not be read ("P-?"); riser diagram P-501 takes the {sv} of P-2 ' + STRANGER.split(":")[0]),
               (lambda sv: [dict(lost(sv), diagrams=[{"title": None, "services": [], "floors": ["3", "2", "1"], "risers": [{"tag": "S-4", "service": "sanitary", "sizes": [], "doubt": [], "passes": ["2"], "joints": [], "lines": YS}]}])], "riser diagram P-501 has a title that does not say which pipes it draws"),
               (lambda sv: [diagram(("P-1A", sv, ["3", "2"], []), services=(sv,))], "riser diagram P-501 shows P-1A and not P-1; riser diagram P-501 takes the {sv} of P-1A " + STRANGER.split(":")[0]),
               (lambda sv: [lost(sv, together=[{"letters": "P", "numbers": ["1", "3"]}])], "riser diagram P-501 draws this riser together with others; riser diagram P-501 takes the {sv} of P-2 " + STRANGER.split(":")[0]),
               (lambda sv: [{"sheet": "P-502", "title": "WATER & GAS RISER DIAGRAM", "diagrams": [], "why": "it could not be opened"}], "riser diagram P-502: it could not be opened"),
               (lambda sv: [lowest(sv), {"sheet": "P-502", "title": None, "diagrams": [], "why": "it could not be opened"}],
                "riser diagram P-501 ends it on the lowest line it draws, and it may go on on another: riser diagram P-502: it could not be opened")],
    "partly": [(lambda sv: [diagram(("P-1", sv, ["3"], []), services=(sv,))], "riser diagram P-501 shows this riser, and not where its {sv} ends"),
               (lambda sv: [diagram(("P-1", "hot water return", ["3", "2"], []), services=("hot water return", sv))], "riser diagram P-501 shows this riser, and which of its pipes is the {sv} could not be told"),
               (lambda sv: [unread("P-1", service=sv)], "riser diagram P-501 shows this riser, and the app could not read its pipe there"),
               (lambda sv: [with_(ended(sv), lines={"3": 100.0}, stops=[])], "riser diagram P-501 has no line of the 2nd floor that could be read"),
               (lambda sv: [with_(ended(sv), stops=[{"floor": "2", "how": "above", "pipes": 2}])], "riser diagram P-501 draws 2 pipes of this riser side by side there, and which is the {sv} could not be told"),
               (lambda sv: [with_(ended(sv), stops=[{"floor": "2", "how": "above"}])], "riser diagram P-501 was read before the app counted the pipes it draws side by side at this riser"),
               (lambda sv: [with_(ended(sv), goes_on=["P-3"])], "riser diagram P-501 takes this pipe on under P-3"),
               (lambda sv: [with_(ended(sv), lines={"3": 100.0, "1": 300.0}, passes=["3", "1"], stops=[])], "riser diagram P-501 has no line of the 2nd floor that could be read, and draws this pipe on the 1st floor"),
               (lambda sv: [ended(sv), dict(unread("P-1", service=sv), sheet="P-502")], "riser diagram P-502 shows this riser, and the app could not read its pipe there"),
               (lambda sv: [dict(unread("P-1", service=sv), diagrams=[dict(unread("P-1", service=sv)["diagrams"][0], services=[])])], "riser diagram P-501 shows this riser, and its title does not say which pipes it draws"),
               (lambda sv: [nameless(diagram(("P-1", sv, ["3"], []), services=(sv,)), sv)], "riser diagram P-501 shows this riser, and not where its {sv} ends; " + NAMELESS)],
    "one": [(lambda sv: [diagram(("P-1", sv, ["3"], [("2", "one")]), services=(sv,))], "riser diagram P-501 draws two pipes side by side at this riser: one ends on the 2nd floor and the other goes on, and which of them is the {sv} could not be told"),
            (lambda sv: [diagram(("P-1", sv, ["3", "2"], [("2", "one")]), services=(sv,))], "riser diagram P-501 draws two pipes side by side at this riser: one ends on the 2nd floor and the other goes on, and which of them is the {sv} could not be told")],
    "ends": [(lambda sv: [ended(sv)], "riser diagram P-501 ends it on this floor"), (lambda sv: [ended(sv), dict(bare(sv), sheet="P-502")], "riser diagram P-501 ends it on this floor"),
             (lambda sv: [ended(sv, "P-01")], "riser diagram P-501 ends it on this floor"), (lambda sv: [ended(sv, "P 1")], "riser diagram P-501 ends it on this floor"),
             (lambda sv: [lowest(sv)], "riser diagram P-501 ends it on this floor"),
             (lambda sv: [ended(sv), with_(dict(ended(sv), sheet="P-502"), lines={"5": 1.0, "4": 2.0}, stops=[], passes=["5"])], "riser diagram P-501 ends it on this floor")],
    "stranger": [(lambda sv: [diagram(("P-1", sv, ["3"], [("2", "above")]), ("P-22", sv, ["3", "2"], []), services=(sv,))], "riser diagram P-501 ends it on this floor, but riser diagram P-501 takes the {sv} of P-22 " + STRANGER),
                 (lambda sv: [diagram(("P-22", sv, ["3", "2"], []), services=(sv,))], "riser diagram P-501 shows no {sv} at riser P-1, and riser diagram P-501 takes the {sv} of P-22 " + STRANGER),
                 (lambda sv: [ended(sv), diagram(("P-1", sv, ["3"], [("2", "above")]), ("CW-1", sv, ["3", "2"], []), ("1", sv, ["3", "2"], []), services=(sv,), sheet="P-502")],
                  "riser diagram P-501 and P-502 ends it on this floor, but riser diagram P-502 takes the {sv} of 1 and CW-1 " + STRANGER.replace("that number", "those numbers"))],
    "goes_on": [(lambda sv: [diagram(("P-1", sv, ["3", "2"], []), services=(sv,))], "riser diagram P-501 takes a pipe of this number through this floor"),
                (lambda sv: [ended(sv), diagram(("P-1", sv, ["3", "2"], []), services=(sv,), sheet="P-502")], "riser diagram P-502 takes a pipe of this number through this floor"),
                (lambda sv: [diagram(("P-01", sv, ["3", "2"], []), services=(sv,))], "riser diagram P-501 takes a pipe of this number through this floor")],
    "not_on_it": [(lambda sv: [ended(sv, "P-2")], "riser diagram P-501 shows no {sv} at riser P-1"),
                  (lambda sv: [nameless(ended(sv, "P-2"), sv)], "riser diagram P-501 shows no {sv} at riser P-1; " + NAMELESS)]}
UNKNOWN = "the 1st floor plan on P-101 draws a round mark that could not be told, and where it stands is not known"
FLOORS_BELOW = {
    "absent": [(lambda sv: ([], {"floors": "23"}), "the set has no plan of the floor below"),
               (lambda sv: ([], {"floors": "23", "unused": [{"sheet": "P-100", "title": "UNDERGROUND PLAN", "why": DU.BELOW_ONLY}]}), "the set has no plan of the floor below")],
    "unread": [(lambda sv: [], "no plumbing plan of the 1st floor was read"),
               (lambda sv: ([], {"unnamed": [{"sheet": "P-101", "title": "PLUMBING PLAN"}]}), 'no plumbing plan of the 1st floor was read: P-101 ("PLUMBING PLAN") was not used, and may be it'),
               (lambda sv: ([], {"floors": "23", "unnamed": [{"sheet": "P-101", "title": "PLUMBING PLAN"}, {"sheet": "P-109", "title": ""}]}), 'no plan of the floor below was read: P-101 ("PLUMBING PLAN") and P-109 were not used, and may be it'),
               (lambda sv: ([*LOW, WATER], {"unused": [{"sheet": "P-101A", "title": "FIRST FLOOR WATER PIPING PLAN", "why": "x"}]}), 'P-101A ("FIRST FLOOR WATER PIPING PLAN") was not used, and may draw the pipes of the 1st floor'),
               (lambda sv: (LOW, {"unused": [{"sheet": "P-111", "title": "WATER PIPING PLAN", "why": "x"}]}), 'P-111 ("WATER PIPING PLAN") was not used, and may draw the pipes of the 1st floor'),
               (lambda sv: ([*LOW, WATER, dict(T.riser("1", "P-8", "sanitary", 40, 40, "S UP"), placement_refused="no walls")], {}), "the 1st floor plan on P-101 could not be laid under this plan"),
               (lambda sv: [LOW[0], WATER], "the 1st floor plan on P-101 was not searched for pipes without a tag"),
               (lambda sv: [*LOW, WATER, dict(T.riser("1", "P-8", "sanitary", 40, 40, "S UP"), placement_refused="no walls")], "the 1st floor plan on P-101 could not be laid under this plan")],
    "unknown": [(lambda sv: [LOW[0], WATER, looked(other_round=1)], UNKNOWN),
                (lambda sv: [LOW[0], looked(other_round=1)], UNKNOWN),
                (lambda sv: [LOW[0], WATER, looked(other_round=1, other_at=[dict(AT)])], "the 1st floor plan on P-101 draws a round mark there that could not be told"),
                (lambda sv: [LOW[0], WATER, looked(unread=[dict(AT, system=None, why="no name")])], "the 1st floor plan on P-101 draws a mark that could not be read there"),
                (lambda sv: [LOW[0], WATER, looked(unread=[dict(AT, at_arch=None, system=None, why="no name")])], "the 1st floor plan on P-101 draws a mark that could not be read, and where it stands is not known"),
                (lambda sv: [*LOW, WATER, T.ends("1", (104, 100, None, {}))], "the 1st floor plan on P-101 draws a pipe there that could not be named"),
                (lambda sv: [*LOW, WATER, dict(T.riser("1", None, None, 100, 100, None), status="no_stack", at_arch=None, stack_at=None, pipe_systems=[])], "the 1st floor plan on P-101 draws a mark that could not be read, and where it stands is not known")],
    "there": [(lambda sv: [*LOW, WATER, T.riser("1", "P-1", sv, 100, 100, f"{WORD[sv]} DN")], "the 1st floor plan on P-101 draws a pipe there that may be this one (P-1), and does not say that it goes up"),
              (lambda sv: [*LOW, WATER, T.riser("1", "P-1", sv, 250, 100, None)], "the 1st floor plan on P-101 draws a pipe there that may be this one (P-1), and does not say that it goes up"),
              (lambda sv: [*LOW, WATER, T.ends("1", (104, 100, sv, {}))], "the 1st floor plan on P-101 draws a pipe there that may be this one ({sv}), and does not say that it goes up"),
              (lambda sv: [*LOW, WATER, T.riser("1", "P-8", sv, 101, 100, f"{WORD[sv]} DN")], "the 1st floor plan on P-101 draws a pipe there that may be this one (P-8), and does not say that it goes up")],
    "riser": [(lambda sv: [*LOW, WATER, T.riser("1", "P-8", sv, 101, 100, f"{WORD[sv]} UP")], 'the 1st floor plan on P-101 sends riser P-8 up at this place ("{w} UP"), and this one is P-1'),
              (lambda sv: [*LOW, WATER, T.riser("1", "P-8", sv, 109, 100, f"{WORD[sv]} UP")], 'the 1st floor plan on P-101 sends riser P-8 up 0\'-9" from this place, with nothing on this floor over it ("{w} UP"), and this one is P-1')],
    "silent": [(lambda sv: LOW, "the 1st floor plan on P-101 draws no water pipes")],
    "clean": [(lambda sv: [*LOW, WATER], "the 1st floor plan on P-101 was read whole and draws no riser mark for it there"),
              (lambda sv: [LOW[0], WATER, looked(other_round=1, other_at=[dict(AT, at_arch=(300 * T.PPI, 40 * T.PPI))])], "the 1st floor plan on P-101 was read whole and draws no riser mark for it there"),
              (lambda sv: [*LOW, WATER, T.riser("1", "P-1", "sanitary", 100, 100, "S UP")], "the 1st floor plan on P-101 was read whole and draws no riser mark for it there"),
              (lambda sv: [*LOW, WATER, T.riser("1", "P-8", sv, 190, 100, f"{WORD[sv]} UP")], "the 1st floor plan on P-101 was read whole and draws no riser mark for it there"),       # far off: it is another pipe's matter
              (lambda sv: ([*LOW, WATER], {"unused": [{"sheet": "P-109", "title": "ROOF PLAN", "why": "x"}]}), "the 1st floor plan on P-101 was read whole and draws no riser mark for it there")],
    "up": [(lambda sv: [*LOW, WATER, T.riser("1", "P-1", sv, 100, 100, f"{WORD[sv]} UP")], None), (lambda sv: [*LOW, WATER, T.riser("1", None, sv, 101, 100, f"{WORD[sv]} UP")], None)]}


def with_(sheet, **k):
    sheet["diagrams"][0]["risers"][0].update(k)
    return sheet


def unread(*tags, service="hot water"):
    s = diagram(("P-1", service, ["3"], []), services=(service,))
    s["diagrams"][0]["risers"] = [{"tag": t, "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"} for t in tags]
    return s


def belongs(sv, note, place, dia, low):
    """What each case is to be, written apart from the code: ("hole", what is missing) | ("hole", None: it goes on) | ("ends" | "called", what shows it)."""
    if low == "up" or dia == "goes_on" and place != "twice":
        return "hole", None
    why = [x for x, bad in (("note", note != "plain"), ("place", place != "alone"), ("below", low == "riser")) if bad]
    if dia == "ends":
        return ("hole", why) if why else ("ends", ["diagram"])
    if dia in ("not_kept", "unread", "partly", "one", "stranger", "goes_on"):
        return "hole", why + ["diagram"]
    if sv == "gas":
        return "hole", why + ["gas"]
    if low == "clean":
        return ("hole", why) if why else ("ends", ["below"])
    if dia == "absent" and low in ("absent", "silent"):
        return ("hole", why) if why else ("called", ["diagram"])
    return "hole", why + ["diagram"] + ["below"] * (low != "riser")


#: what speaks against the end of a drop: the ways of a state, by their place in the tables above. All other ways of the states of ASKED leave only something unread
ASKED = {"note": ("plain",), "place": ("alone",), "diagram": ("absent", "not_kept", "unread", "partly", "not_on_it"), "below": ("absent", "unread", "unknown", "there", "silent", "clean")}
AGAINST = {("note", "plain"): (2,),                         # the word reader does not read the same there
           ("place", "alone"): (3,),                       # a pipe of its service without a number stands beside it
           ("diagram", "unread"): (2, 4, 5),               # another riser of its service passes this floor under a number that no plan of the floor has
           ("diagram", "partly"): (0, 4, 6, 7, 10),        # its line of this floor was read and no end is drawn there; two pipes end; it goes on under another number; it is drawn on the floor below; a riser without a number passes
           ("diagram", "not_on_it"): (1,),                 # a riser without a number passes
           ("below", "unknown"): (2, 3, 5), ("below", "there"): (0, 1, 2, 3)}          # something stands right under it on the floor below
#: a sign that the sentence of its own sheet does not name yet, or that is named though another sheet decides
SIGNS = {("diagram", "partly", 1, "hot water"): "riser diagram P-501 takes a pipe of this number through this floor",
         **{("diagram", "stranger", 2, sv): f"riser diagram P-502 takes 1, which may be this riser, through this floor; riser diagram P-502 takes the {sv} of CW-1 through this floor, and no plan of the floor has that number" for sv in WORD},            # a number without its letter
         **{("below", s, i, sv): f"the 1st floor plan on P-101 draws {t}" for sv in WORD for s, i, t in (
             ("there", 0, f'this riser ("{WORD[sv]} DN")'), ("there", 1, "this riser"), ("there", 2, "a pipe without a number at this place"), ("there", 3, f'riser P-8 at this place ("{WORD[sv]} DN")'),
             ("unknown", 2, "a round mark there that could not be told"), ("unknown", 3, "a mark that could not be read there"), ("unknown", 5, "a pipe without a number at this place"))}}


def in_common(sv, states, k):
    """Whether everybody is asked about it at once, with the others: only when no sheet speaks against its end. Written apart from the code."""
    if belongs(sv, *states)[0] == "ends":
        return False
    if states[2] == "partly" and k[2] == 1 and sv == "hot water":        # the pipe of its riser that passes may be this very one: hot water, and not cold
        return False
    return all(s in ASKED[w] and i not in AGAINST.get((w, s), ()) for w, s, i in zip(ASKED, states, k))


def case(sv, note, place, dia, low, k=(0, 0, 0, 0)):
    (n, n_say), (p, p_say), (d, d_say), (b, b_say) = NOTES[note][k[0]], PLACES[place][k[1]], DIAGRAMS[dia][k[2]], FLOORS_BELOW[low][k[3]]
    printed = n(WORD[sv])
    row = dict(T.riser("2", "P-1", sv, 100, 100, None), note_strokes={"right": printed["right"]} if "right" in printed else None, note_ocr={"right": printed["ocr"]} if "ocr" in printed else {})
    if place == "unplaced":
        row = dict(row, status="no_leader", at_arch=None, stack_at=None)
    under, more = got if isinstance(got := b(sv), tuple) else (got, {})
    doc = T.build([*under, row, *(p(sv) if p else [])], riser_sheets=d(sv), **more)["2"]
    want, words = belongs(sv, note, place, dia, low)
    say = {k: v and v.format(w=WORD[sv], sv=sv) for k, v in {"note": n_say, "place": p_say, "diagram": d_say, "below": b_say, "gas": f"{d_say}, and only a riser diagram shows where a gas pipe ends"}.items()}
    line = printed["right"][0] if "right" in printed and note != "picture" else printed["ocr"]
    said = [c for s in doc["sleeves"] if s["tag"] == "P-1" for c in whole(s) if "called a drop" in c]
    left = [x for x in doc["not_placed"] if x["tag"] == "P-1" and x["sheet"] == "P-102" and not (k[1] == 3 and place == "other" and "DROP" not in x["reason"])]
    here = (sv, note, place, dia, low, k)
    assert ("drops" in [q["id"].split(":")[0] for q in doc["questions"]]) == in_common(sv, (note, place, dia, low), k), (here, "asked in common")
    if want == "hole" and place == "unplaced":                          # no hole can be drawn where no pipe was found: it stands in the list, and nothing calls it settled
        assert not [s for s in doc["sleeves"] if s["tag"] == "P-1" and s["source"]["sheet"] == "P-102" and "P-101" not in s["passes"]["text"]] and all(not x["settled"] and "ends at the fixture" not in x["reason"] for x in left), here
        assert low == "up" or left or [q for q in doc["questions"] if q["id"].startswith("pass:")], here
    elif want == "hole":
        assert [s for s in doc["sleeves"] if s["tag"] == "P-1" or place == "other"] and not any("fixture" in x["reason"] for x in left), (here, left)
        signs = [SIGNS[x] for x in (("diagram", dia, k[2], sv), ("below", low, k[3], sv)) if x in SIGNS and not (x[0] == "below" and (words and "below" in words or dia == "ends"))]
        text = words and f"{line} on P-102: called a drop on the plan, and whether it ends on this floor or goes on through the slab is not certain: " + "; ".join([*(say[x] for x in words), *signs])
        assert said == ([text] if text else []), (here, said, text)
        assert not any("P-102 says DN" in c or "P-102 says DN" in s["passes"]["text"] for s in doc["sleeves"] for c in s["doubt"] if s["tag"] == "P-1") or note == "more" or place == "twice", here
        few = [c for s in doc["sleeves"] if s["tag"] == "P-1" for c in s["doubt"] if "may end here" in c]
        assert len(few) == len(said) and all(len(c.split()) <= 13 and c.startswith(("CW", "HW", "GAS")) for c in few), (here, few)
        assert not any("through the slab" in c or "goes through" in c for s in doc["sleeves"] if s["tag"] == "P-1" for c in whole(s) if c not in said) or note == "more" or not text or place == "twice", here
    else:
        x, = left
        assert T.tags(doc) == (["P-6"] if k[1] == 2 else []) and x["settled"] == (want == "ends"), (here, T.tags(doc))
        ring, = DP.rows_of(doc)                                         # and it is on the sheet: a broken ring with the sheets that show it
        assert (ring["tag"], ring["state"], ring["line"]) == ("P-1", want, line) and ring["at_pt"] and "P-102" in ring["sheets"], here
        assert x["reason"] == (f"{line} on P-102: ends at the fixture, so no hole; {say[words[0]]}" if want == "ends" else f"{line} on P-102: called a drop on the plan; {say[words[0]]}, so check"), here


@pytest.mark.parametrize("dia", DR.DIAGRAM)
@pytest.mark.parametrize("service", ["cold water", "gas"])
def test_every_state_of_every_drawing_with_every_other_has_its_hole_and_its_sentence(service, dia):
    for note in DR.NOTE:
        for place in DR.PLACE:
            for low in DR.BELOW:
                case(service, note, place, dia, low)


def test_the_table_has_every_state_there_is():
    assert (set(NOTES), set(PLACES), set(DIAGRAMS), set(FLOORS_BELOW)) == tuple(map(set, (DR.NOTE, DR.PLACE, DR.DIAGRAM, DR.BELOW)))


@pytest.mark.parametrize("what", range(4))
def test_every_way_a_state_comes_about_has_its_hole_and_its_sentence(what):
    """Each way a state can come about, with the floor below clean and with none, and with no diagram and with one that ends the pipe."""
    of = (NOTES, PLACES, DIAGRAMS, FLOORS_BELOW)[what]
    for sv in ("cold water", "hot water", "gas"):
        for dia in DR.DIAGRAM if what == 2 else ("absent", "ends", "not_on_it"):
            for low in DR.BELOW if what == 3 else ("absent", "clean"):
                at = [("plain", None)[0], "alone", dia, low]
                for state in of if what < 2 else (at[what],):
                    at[what] = state
                    for i in range(len(of[state])):
                        case(sv, *at, k=tuple(i if n == what else 0 for n in range(4)))


def test_no_state_the_rule_does_not_know_takes_a_hole():
    good = {"note": "plain", "place": "alone", "diagram": "ends", "below": "clean"}
    of = lambda **k: DR.proofs("cold water", *({"state": {**good, **k}[w], "sheets": ["X"], "why": w} for w in good))      # noqa: E731
    assert of()["state"] == "ends" and [p["sheets"] for p in of()["proofs"]] == [["X"], ["X"]]
    for w in ("note", "place", "diagram"):
        got = of(**{w: "something new"})
        assert (got["state"], got["proofs"], got["missing"]) == ("open", [], [w])
    assert of(diagram="absent", below="something new")["missing"] == ["diagram", "below"]


def test_a_water_main_that_runs_through_the_place_below_is_no_riser_and_nobody_says_that_no_pipe_is_drawn():
    main = [60 * T.PPI, 100 * T.PPI, 300 * T.PPI, 100 * T.PPI, "cold water"]
    seg = dict({k: v for k, v in LOOKED.items() if k != "symbols"}, record_type="pipe_segments", segments=[main], segments_p=[main], systems={"cold water": 1})
    d = one("CW DROP", low=[*LOW, WATER, seg])
    assert T.tags(d) == [] and "draws no riser mark for it there" in T.why(d, "P-1") and "pipe there" not in T.why(d, "P-1")


# ── more words than a drop ─────────────────────────────────────────────────

@pytest.mark.parametrize("note", ["CW DROP TO CELLAR", "CW DROP TO BASEMENT", "CW DROP TO 1ST FL", "CW DROP THRU SLAB", "CW DROP THROUGH FLOOR", "CW DROP CONT.", "CW DROP TO WATER HEATER IN CELLAR", "CW DROP & DN",
                                  "CW DROP BELOW SLAB", "CW DROP TO LAV BELOW", ["CW DROP", "& DN"], ["CW DROP", "THRU SLAB"], ["CW DROP", "CONT. IN CELLAR"], ["CW DROP", "SEE CELLAR PLAN"], ["CW DROP", "TO CELLAR"],
                                  ["CW DROP", '3/4" DN'], ["CW DROP", "CW DN"]])
@pytest.mark.parametrize("sheets", [[], [ended("cold water")]])
def test_a_note_that_says_more_than_a_drop_keeps_its_hole(note, sheets):
    kept(one(note, sheets=sheets), *([note] if isinstance(note, str) else note), "more than a plain drop")


@pytest.mark.parametrize("note", ["CW DROP", '3/4" CW DROP', '1-1/2" CW DROP.', "CW DROP DN TO LAV", "CW DROP TO KITCHEN SINK", "CW DROP TO W.C. & LAV", "CW DROP (TYP.)", "CW DROP TYP. OF 4", ['3/4"', "CW DROP"], ["CW DROP", "TYP."]])
def test_a_plain_drop_is_known_by_its_whole_note(note):
    d = one(note, sheets=[ended("cold water")])
    assert T.tags(d) == [] and "ends at the fixture" in T.why(d, "P-1")


@pytest.mark.parametrize("lines", [["S UP & DN", '2" V UP', "CW DROP"], ["CW DROP", "HW DN"], ["CW DROP", "CW UP & DN"]])
def test_a_line_of_another_pipe_is_no_part_of_the_drop_only_where_a_circle_is_drawn_for_every_line(lines):
    row = lambda n: {"record_type": "stack", "tag_system": None, "note_lines": lines, "row_size": n}                    # noqa: E731
    assert DR.plain(row(len(lines))) and not DR.plain(row(len(lines) - 1)) and not DR.plain(row(1)) and not DR.plain(row(None))
    kept(one(lines, sheets=[ended("cold water")]), "more than a plain drop to a fixture")


def test_a_reading_that_kept_no_riser_diagrams_keeps_the_hole_where_the_note_names_the_fixture_too():
    kept(one("CW DROP TO LAV", sheets=None), "riser diagrams were not kept with this reading")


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
    """And no plan is said to show what only the diagram shows."""
    for low in ({}, {"low": [], "floors": "23"}):
        d = one("CW DROP", sheets=[diagram(("P-1", "cold water", ["3", "2"], []))], **low)
        t, = [t for t in d["trouble"] if t["kind"] == "label"]
        assert T.tags(d) == ["P-1"] and "riser diagram P-501 draws it through this floor, and no plan that was read shows that" in t["text"] and "Which is right?" in t["text"]
        assert [c for c in d["sleeves"][0]["doubt"] if "through" in c] == ["P-102 says DROP, and only riser diagram P-501 shows it going through the slab"]


def test_a_pipe_with_two_numbers_ends_only_where_a_diagram_shows_both():
    D = DR.Diagrams([ended("cold water")])
    assert D.shows(["P-1"], "cold water", "2")["state"] == "ends" and D.shows(["P-01", "P-1"], "cold water", "2")["state"] == "ends"
    got = D.shows(["P-1", "P-2"], "cold water", "2")
    assert got["state"] == "partly" and got["why"] == "riser diagram P-501 ends it on this floor, and no diagram shows P-2, its other number"


def test_a_plan_that_only_says_drop_is_never_said_to_show_the_pipe_going_through():
    """The question of a diagram that ends a pipe is asked of a plan that shows it going on; DROP says what the diagram says."""
    both = one("CW DROP", low=[*LOW, WATER, T.riser("1", "P-1", "cold water", 100, 100, "CW UP")], sheets=[ended("cold water")])
    t, = [t for t in both["trouble"] if t["kind"] == "diagram"]
    assert "P-101" in t["text"] and "P-102" not in t["text"]
    for d in (one("CW DROP", sheets=[ended("cold water")], low=[*LOW, WATER, T.riser("2", "P-6", "cold water", 102, 100, "CW DN")]), one("CW DROP TO CELLAR", sheets=[ended("cold water")])):
        assert "P-1" in "/".join(T.tags(d)) and not [t for t in d["trouble"] if t["kind"] == "diagram"]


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
    assert len(d["sleeves"]) == 3 and all(any("called a drop on the plan" in c for c in whole(s)) and "HW DROP in this row: may end here" in s["doubt"] for s in d["sleeves"])
    assert not [q for q in d["questions"] if q["id"] == "drops"]           # which pipe of the row it is comes first
    d = T.build(rows, answers={"row_order": "yes"})["2"]
    assert [q["sleeve_nos"] for q in d["questions"] if q["id"] == "drops"] == [[s["no"] for s in d["sleeves"] if s["service"] == "hot water"]]
    assert [(s["service"], any("called a drop" in c for c in whole(s))) for s in d["sleeves"]] == [("vent", False), ("sanitary", False), ("hot water", True)]


def _at_a_mark(x, lines=("V UP & DN", "S UP & DN", "CW DROP")):
    """A row of three pipes 12 in apart, an unknown round mark of the floor below under the one at `x`."""
    row = [dict(r, at_arch=((100 + 12 * i) * T.PPI, 150.0), stack_at=((100 + 12 * i) * T.PPI, 150.0)) for i, r in enumerate(row_of("2", "P-4", 100, list(lines)))]
    return [*LOW[:1], T.ends("1", (500, 200, "sanitary", {}), (x, 100, None, {})), *row]


@pytest.mark.parametrize("x, free", [(100, True), (112, True), (124, False)])
def test_once_the_order_is_known_each_drop_is_looked_at_where_it_stands(x, free):
    """What stands under the circle beside it is that one's: it keeps no drop out of the question. Under its own circle it does."""
    d = T.build(_at_a_mark(x), answers={"row_order": "yes"}, riser_sheets=[])["2"]
    assert len(d["sleeves"]) == 3 - free and bool([n for n in d["not_placed"] if n["tag"] == "P-4" and "called a drop" in n["reason"]]) == free
    d = T.build(_at_a_mark(x), riser_sheets=[])["2"]
    assert len(d["sleeves"]) == 3                                                                     # nobody said which is which: any of them may be it


def test_what_the_note_says_more_on_another_line_holds_after_the_order_is_known():
    d = T.build(row_of("2", "P-1", 100, ["CW DROP", "HW DROP TO CELLAR", "G DROP", "V UP & DN"]), answers={"row_order": "yes"}, riser_sheets=[], floors="23")["2"]
    assert sorted(s["service"] for s in d["sleeves"]) == ["cold water", "gas", "hot water", "vent"]


@pytest.mark.parametrize("seed", range(24))
def test_no_pipe_of_a_row_that_goes_down_is_ever_lost(seed):
    r = random.Random(seed)
    lines = [f"{s} {r.choice(['UP & DN', 'DN'])}" for s in r.sample(["V", "S", "ST"], r.randint(1, 3))]
    down = len(lines)
    drops = r.sample(["CW", "HW", "G"], r.randint(1, 3))
    more = r.choice(["", "", " TO CELLAR", " THRU SLAB"])             # a word more on one line: nothing of the note is a plain drop
    lines += [f"{s} DROP" + (more if s == drops[0] else "") for s in drops]
    r.shuffle(lines)
    d = T.build(row_of("2", "P-1", 100, lines), riser_sheets=[], floors="23")["2"]
    assert len(d["sleeves"]) == len(lines) and all(s["doubt"] for s in d["sleeves"])
    d = T.build(row_of("2", "P-1", 100, lines), answers={"row_order": "yes"}, riser_sheets=[], floors="23")["2"]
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


SCALES = {f"A{f}": T.PPI for f in "123"}


def stamped(*rows, risers=()):
    got = DR.stamp([stored(r) if r["record_type"] == "stack" else r for r in rows], lambda: list(risers), lambda _ids: SCALES)
    assert not any(r.get("level") for r in got)
    return {(r["plumbing_sheet"], r["tag_id"]): r.get("drop") for r in got if r["record_type"] == "stack"}


#: four risers that stand at the same places on both floors, so that one plan can be laid under the other
SAME = [dict(T.riser(f, f"S-{i}", "sanitary", x, y, "S UP & DN")) for f in "12" for i, (x, y) in enumerate(((40, 40), (300, 60), (500, 200), (210, 260)))]


def test_only_a_drop_that_is_shown_to_end_is_stamped():
    low = lambda note, sv="hot water": T.riser("1", "P-1", sv, 100, 100, note)                       # noqa: E731
    drop = T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")
    at = ("P-102", "P-1")
    stop = diagram(("P-1", "hot water", ["3"], [("2", "above")]))
    cold = [low("CW UP & DN", "cold water"), LOOKED, *SAME]
    assert stamped(*cold, drop)[at]["service"] == "hot water"                                  # the floor below was read whole: it has the riser, and no hot water in it
    assert stamped(*cold[:1], *SAME, drop)[at] is None and stamped(*cold[:2], drop)[at] is None      # not searched; not to be laid under it
    assert stamped(drop, risers=[diagram(("P-1", "hot water", ["3"], [("2", "one")]))])[at] is None and stamped(*cold, drop, risers=[diagram(("P-1", "hot water", ["3"], [("2", "one")]))])[at] is None
    assert "riser diagram P-501 ends it" in stamped(drop, risers=[stop])[at]["why"]
    for note in ("HW UP", "HW DN", "HW ?", "SEE PLAN"):
        assert stamped(low(note), drop)[at] is None
    assert stamped(drop)[at]["state"] == "called" and stamped(drop, risers=[stop])[at]["state"] == "ends"                 # no other sheet of it: as on the sleeve sheet, no hole, to be checked
    assert stamped(*cold, drop, risers=[diagram(("P-1", "hot water", ["3", "2"], []))])[at] is None
    assert stamped(T.riser("2", "P-1", "hot water", 100, 100, "HW DROP TO CELLAR"), risers=[stop])[at] is None


def test_a_diagram_that_shows_the_riser_and_was_not_read_leaves_the_drop_unstamped():
    s = diagram(("P-1", "hot water", ["3"], []), services=("hot water",))
    s["diagrams"][0]["risers"] = [{"tag": "P-1", "service": None, "sizes": [], "doubt": [], "passes": [], "why": "no upright pipe could be tied to the tag"}]
    rows = [T.riser("1", "P-1", "cold water", 100, 100, "CW UP & DN"), LOOKED, *SAME, T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")]
    assert stamped(*rows)[("P-102", "P-1")] and stamped(*rows, risers=[s])[("P-102", "P-1")] is None


def test_a_gas_drop_is_stamped_by_a_diagram_alone():
    low, drop = T.riser("1", "P-1", "cold water", 100, 100, "CW UP & DN"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")
    assert stamped(low, drop)[("P-102", "P-1")] is None
    assert stamped(low, drop, risers=[ended("gas")])[("P-102", "P-1")]


def test_a_row_of_a_typical_plan_is_stamped_when_every_floor_of_it_is_shown():
    rows = lambda fs: DR.stamp([dict(stored(T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")), floors=fs)], [diagram(("P-1", "hot water", ["3"], [("2", "above")]))], SCALES)     # noqa: E731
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
    assert by["P-1"].plan["2"]["drops"] == "called a drop on the plan, to confirm" and by["P-2"].crossed["2"] == "both"      # the diagram does not show its end
    alone = {r.tag: r for r in TP.read(dict(held, risers=[]), rows[1:])["risers"]}["P-1"]
    assert "2" not in alone.crossed and alone.plan["2"]["drops"] == "called a drop on the plan"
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
    assert shut == [1] and [g.get("why") for g in got] == ["it could not be read" if breaks else None]        # a riser sheet that was not read is still a sheet of the set
