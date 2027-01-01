"""lib.plan_riser_tags says which risers a printed tag names. Nobody else opens a tag, or holds two of them side by side."""
import ast
import os
import random
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

from lib import plan_riser_tags as RT  # noqa: E402

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
#: the modules that read, draw, count or compare the risers of the plumbing plans
ABOUT = ("plan_drop", "plan_riser", "plan_sleeve", "plan_takeoff_pipes", "plan_takeoff_trades", "plan_stacks", "plan_clash", "plan_model3d", "plan_pipe", "plan_open_rings", "plan_drain", "plan_sheet_split")
#: where "tag" is always a riser's (elsewhere it is a wall's or a duct's too)
ONLY_RISERS = ("plan_drops.py", "plan_riser_sizes.py", "plan_riser_look.py", "plan_sleeve_size_asks.py", "plan_pipe_lists.py")
KEYS, FIELDS = {"tag_id", "list_tag", "read_tag"}, {"tags", "read_tag", "list_tag"}


def _is_tag(n, keys):
    """An expression that is a riser's tag as it was printed, or several: r["tag_id"], m.tags, set(m.tags), str(r.get("tag_id") or "")."""
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant):
        return n.slice.value in keys
    if isinstance(n, ast.Call):
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr == "get" and n.args and isinstance(n.args[0], ast.Constant):
            return n.args[0].value in keys
        return isinstance(f, ast.Name) and f.id in ("str", "set", "list", "tuple", "sorted") and bool(n.args) and _is_tag(n.args[0], keys)
    if isinstance(n, ast.Attribute):
        return n.attr in FIELDS and not (isinstance(n.value, ast.Name) and n.value.id in ("self", "S", "RT", "O", "DP"))
    if isinstance(n, ast.BoolOp):
        return any(_is_tag(v, keys) for v in n.values)
    if isinstance(n, ast.Subscript):
        return _is_tag(n.value, keys)
    return False


def raw(source, keys=KEYS):
    """[(line, the code)] of every place of a module that compares a printed tag, looks something up by it, or takes it apart by itself."""
    out = []
    tag = lambda n: _is_tag(n, keys)                                                                          # noqa: E731
    nothing = lambda n: isinstance(n, ast.Constant) and not n.value                                          # noqa: E731
    for n in ast.walk(ast.parse(source)):
        bad = False
        if isinstance(n, ast.Compare):
            bad = any((tag(a) or tag(b)) and not nothing(a) and not nothing(b) and not isinstance(op, (ast.Is, ast.IsNot))
                      for a, op, b in zip([n.left, *n.comparators], n.ops, n.comparators))
        elif isinstance(n, ast.BinOp) and isinstance(n.op, (ast.BitAnd, ast.BitOr, ast.Sub)):
            bad = tag(n.left) or tag(n.right)
        elif isinstance(n, ast.Subscript) and not isinstance(n.slice, (ast.Constant, ast.Slice)):
            bad = any(tag(e) for e in (n.slice.elts if isinstance(n.slice, ast.Tuple) else [n.slice]))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            of, name = n.func.value, n.func.attr
            bad = tag(of) and name in ("split", "partition", "startswith", "isdisjoint", "intersection") or isinstance(of, ast.Name) and of.id == "re" and any(tag(a) for a in n.args) \
                or name in ("get", "setdefault", "add") and not tag(n) and bool(n.args) and any(tag(e) for e in (n.args[0].elts if isinstance(n.args[0], ast.Tuple) else [n.args[0]]))
        if bad:
            out.append((n.lineno, ast.get_source_segment(source, n).replace("\n", " ")[:200]))
    return sorted(set(out))


def found():
    for name in sorted(os.listdir(LIB)):
        if name.endswith(".py") and name.startswith(ABOUT) and name != "plan_riser_tags.py":
            with open(os.path.join(LIB, name), encoding="utf8") as f:
                yield name, raw(f.read(), KEYS | {"tag"} if name in ONLY_RISERS else KEYS)


#: what the walk finds and is no comparison of two printed tags
ALLOWED = {
    ("plan_clash.py", 'd["inside"][(str(s.get("plumbing_sheet")), str(s.get("tag_id") or "an unread tag"), el)]'): "counts the pipes of one sheet, each under the name it has there",
    ("plan_drops.py", 'out[s].add(str(q["tag"]))'): "a list of names to say", ("plan_drops.py", 'through[str(q["tag"])]'): "a list of names to say", ("plan_drops.py", 'past[str(q["tag"])]'): "a list of names to say",
    ("plan_drops.py", 'got.get((str(r.get("plumbing_page_id")), where(r.get("tag_at")), r["tag_id"], line))'): "one row of one sheet, found again",
    ("plan_riser_look.py", 'seen.add((q["tag"], at))'): "one place of one sheet, looked at once",
    ("plan_riser_sizes.py", 'first[k].add(g["tag"])'): "one diagram, whose tags were joined by their number", ("plan_riser_sizes.py", 'owned[k].add(g["tag"])'): "the same",
    ("plan_riser_sizes.py", 'q["tag"] == g["tag"]'): "the same", ("plan_riser_sizes.py", 't != g["tag"]'): "the same",
    ("plan_sleeve_places.py", 'told.add((tuple(x.tags), p["text"]))'): "one sheet, each note said once"}


def test_no_module_compares_or_opens_a_riser_tag_by_itself():
    every = {(name, code) for name, xs in found() for _line, code in xs}
    assert every == set(ALLOWED), sorted(every ^ set(ALLOWED))


@pytest.mark.parametrize("code", ['set(a.tags) & set(b.tags)', 'r["tag_id"] in m.tags', 'r["tag_id"] == q["tag_id"]', 'by[r["tag_id"]].append(r)', 'by[(r["track"], str(r.get("tag_id") or ""))]', 'by.get((r["tag_id"], sv))',
                                  're.fullmatch(r"([A-Z]+)-(\\d+)", str(r["tag_id"]))', 'm.list_tag.split(",")', 'set(s["tag_id"]) - known', 'm.read_tag in q.tags'])
def test_the_walk_sees_each_way_of_doing_it(code):
    assert raw(code) and not raw('RT.same(a.tags, b.tags)') and not raw('by[RT.number(r["tag_id"])].append(r)') and not raw('r["tag_id"] is None') and not raw('r.get("tag_id") or "unread"')


def test_no_module_keeps_an_opener_of_its_own():
    """A tag is taken apart by a pattern of letters, a dash and two numbers: that stands in one module."""
    spans = [name for name in sorted(os.listdir(LIB)) if name.startswith(ABOUT) and name.endswith(".py") and name != "plan_riser_tags.py"
             for line in open(os.path.join(LIB, name), encoding="utf8") if re.search(r"\\d(?:\+|\{1,[23]\})\)\(\?:(?:\\s\*)?(?:\[-/\]|-)(?:\\s\*)?\(\\d", line)]
    assert not spans, spans
    from lib import plan_pipe_lists as PL, plan_drops as DR, plan_sleeve_places as P
    assert PL.members is RT.members and not any(hasattr(m, n) for m, n in ((DR, "_nums"), (DR, "number"), (DR, "_listed"), (P, "_names")))


# ── the one function ───────────────────────────────────────────────────────

ONE = [("P-1", "P-1", "P-1", ""), ("P-01", "P-1", "P-1", ""), ("P 1", "P-1", "P-1", ""), ("p1", "P-1", "P-1", ""), ("P-1 (TYP)", "P-1", "P-1", ""), ("CW-12", "CW-12", "CW-12", ""),
       ("P-1A", "P-1-A", "P-1-A", ""), ("W-13.A", "W-13-A", "W-13-A", ""), ("P-1-A", "P-1-A", "P-1-A", ""), ("P-A", "P-A", "P-A", ""),
       ("P 1,4", "P-1,4", "P-1 P-4", ""), ("P-1/4", "P-1,4", "P-1 P-4", ""), ("P 1 & 4", "P-1,4", "P-1 P-4", ""), ("P-1 AND P-4", "P-1,4", "P-1 P-4", ""), ("P-1/P-4", "P-1,4", "P-1 P-4", ""),
       ("P 1-3,9", "P-1-3,9", "P-1 P-2 P-3 P-9", ""), ("P 4,1", "P-4,1", "P-1 P-4", ""), ("P-A,B", "P-A,B", "P-A P-B", ""), ("P-1A,1B", "P-1-A,1-B", "P-1-A P-1-B", ""),
       ("P-1-4", "P-1-4", "P-1-4", "P-1 P-2 P-3 P-4"), ("P-1\u20134", "P-1-4", "P-1-4", "P-1 P-2 P-3 P-4"), ("P-1 TO 4", "P-1-4", "P-1-4", "P-1 P-2 P-3 P-4"), ("V-4-3", "V-4-3", "V-4-3", "V-3 V-4"),
       ("P-1-102", "P-1-102", "P-1-102", "P-1 P-102"), ("P-1-4-7", "P-1-4-7", "P-1-4-7", "P-1 P-4 P-7"), ("P-1-4/P-7", "P-1-4,7", "P-7", "P-1 P-1-4 P-2 P-3 P-4"),
       ("CW/HW-1", "CW/HW-1", "HW-1", "CW-1"), ("RISER P-1", "RISER-P-1", "RISER-P-1", "P-1 RISER-1"), ("", "", "", ""), (None, "", "", "")]


@pytest.mark.parametrize("tag, whole, sure, maybe", ONE)
def test_a_tag_names_these_risers_surely_and_these_perhaps(tag, whole, sure, maybe):
    n = RT.of(tag)
    assert (n.whole, sorted(n.sure), sorted(n.maybe)) == (whole, sure.split(), maybe.split()) and RT.number(tag) == whole


@pytest.mark.parametrize("a, b, how", [
    ("P-1", "P-01", "same"), ("P-1", "P 1,4", "listed"), ("P-2", "P 1,4", None), ("P-1", "P-1-4", "maybe"), ("P-3", "P-1-4", "maybe"), ("P-5", "P-1-4", None), ("P-1-4", "P-3-6", "maybe"), ("P-1-4", "P 1-4", "same"),
    ("P-1", "P-1A", "tail"), ("P-1A", "P-1B", None), ("P-1A", "P-1-4", "tail"), ("P-1", "P-10", None), ("P-1", "S-1", None), ("P-1", None, None), (["P-9", "P-1"], ["P-01"], "same"), ("P 1,4", "P 4,7", "listed")])
def test_two_tags_go_together_like_this(a, b, how):
    assert RT.relation(a, b) == RT.relation(b, a) == how and RT.same(a, b) == (how == "same") and RT.may_be(a, b) == (how is not None)


def test_a_letter_more_is_another_riser_where_both_stand_on_one_drawing():
    assert not RT.may_be("P-1", "P-1A", RT.sure(["P-1", "P-1A"])) and RT.may_be("P-1", "P-1A", RT.sure(["P-1"])) and RT.may_be("P-1", "P-1-4", RT.sure(["P-1", "P-1-4"]))


@pytest.mark.parametrize("seed", range(40))
def test_however_it_is_written_a_tag_names_the_same_risers(seed):
    r = random.Random(seed)
    let, ns = r.choice(["P", "CW", "S", "ST"]), sorted(r.sample(range(1, 60), r.randint(2, 5)))
    one = lambda n: f"{n:02d}" if r.random() < 0.3 else str(n)                                                 # noqa: E731
    sep = r.choice([",", ", ", "/", " & ", " AND ", "+"])
    forms = [f"{let}{r.choice(['-', ' ', '', '. '])}" + sep.join(one(n) for n in ns), sep.join(f"{let}-{one(n)}" for n in ns)]
    for t in forms:
        assert RT.of(t).sure == {f"{let}-{n}" for n in ns} and not RT.of(t).maybe, t
    a, b = ns[0], ns[-1]
    t = f"{let}-{one(a)}-{one(b)}"
    for n in range(1, 61):
        assert RT.relation(f"{let}-{n}", t) == ("maybe" if a <= n <= b else None), (n, t)
    assert RT.family(t) == (let, set(range(a, b + 1)))


# ── each module asks it ────────────────────────────────────────────────────

def test_a_size_is_found_by_a_number_however_each_sheet_writes_it():
    from lib import plan_riser_sizes as RS
    q = {"tag": "P-01", "service": "cold water", "sizes": [{"from": "2", "to": "3", "inches": 2.0, "text": '2"', "y": 250.0, "at": [0, 0]}, {"from": "1", "to": "2", "inches": 2.0, "text": '2"', "y": 350.0, "at": [0, 0]}],
         "doubt": [], "passes": ["3", "2"], "stops": [], "joints": [], "lines": {"3": 200.0, "2": 300.0, "1": 400.0}, "why": None, "at": [[1, 1]]}
    z = RS.Sizes([{"sheet": "P-501", "diagrams": [{"services": ["cold water"], "floors": ["3", "2", "1"], "risers": [q]}]}])
    for tag in ("P-01", "P-1", "P 1"):
        assert (z.through(tag, "cold water", "2") or {}).get("inches") == 2.0, tag
    assert z.through("P-1-4", "cold water", "2") is None


def test_the_takeoff_counts_one_riser_that_two_sheets_write_two_ways():
    import test_a_riser_counts_when_plan_and_diagram_agree as C
    rows = C.every_floor("P-1", '2" CW UP&DN')
    got, items, _left, _look = C.said(rows, [C.diagram("P-501.00", ["cold water"], [C.drawn("P-01", "cold water", "5432")])])
    assert [(r.tag, r.state) for r in got["risers"]] == [("P-01", "both")] and items[C.COLD].qty == 1


def test_a_range_on_the_riser_sheet_covers_the_stacks_between_its_ends():
    from lib import plan_stacks as PS
    got = PS.crosscheck({"P-203": ["V-1", "V-2", "V-3", "V-6", "P-7A"]}, {"P-501": ["V-1-4"], "P-502": ["P-7"]})
    assert got["on_plans_not_riser"] == ["P-7-A", "V-6"] and got["on_riser_not_plans"] == ["P-7", "V-4"]
    assert [PS.expand_id(t) for t in ("V-1-2", "V-1-4", "CWR-3", "P-7A", None)] == [["V-1", "V-2"], ["V-1", "V-4"], ["CWR-3"], ["P-7-A"], []]


def test_the_clash_check_follows_a_riser_whose_number_is_written_two_ways():
    from lib import plan_clash as C
    import test_a_title_names_the_floor_and_a_number_only_contradicts_it as N
    rows = [N.st(f"P-20{n}.00", 30.0 if n == 3 else 0.0, [n], tag="ST-09" if n == 3 else "ST-9") for n in range(1, 7)]
    assert [k[1] for k in C.riser_places(rows)[0]] == ["P-203.00"]


def test_the_numbers_of_a_list_are_looked_for_by_their_number():
    from lib import plan_pipe_lists as PL
    assert PL.alone({"letters": "S", "members": [14, 16]}, ["sanitary"], [("S-014", "sanitary"), ("S-16", "vent")]) == ["S-16"]


def test_two_tags_written_as_one_are_told_from_a_list():
    assert RT.split("P-1/P-4") == ["P-1", "P-4"] and RT.split("P-1/4") == ["P-1/4"] and RT.split(None) == [] and RT.split("P-A/CW-2") == ["P-A", "CW-2"]
