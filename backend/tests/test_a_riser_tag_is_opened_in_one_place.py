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
       ("P-1A", "P-1-A", "P-1-A", ""), ("W-13.A", "W-13-A", "W-13-A", ""), ("P-1-A", "P-1-A", "P-1-A", ""), ("P-A", "P-A", "P-A", ""), ("P-1.2", "P-1.2", "P-1.2", ""),
       ("P 1,4", "P-1,4", "P-1 P-4", ""), ("P-1/4", "P-1,4", "P-1 P-4", ""), ("P 1 & 4", "P-1,4", "P-1 P-4", ""), ("P-1 AND P-4", "P-1,4", "P-1 P-4", ""), ("P-1/P-4", "P-1,4", "P-1 P-4", ""),
       ("P 4,1", "P-4,1", "P-1 P-4", ""), ("P-1A,1B", "P-1-A,1-B", "P-1-A P-1-B", ""), ("P-1/HW-2", "P-1,HW-2", "HW-2 P-1", ""), ("P-1 TO 4", "P-1 TO 4", "P-1 P-2 P-3 P-4", ""), ("P-1 THRU P-3", "P-1 TO 3", "P-1 P-2 P-3", ""),
       ("P-1-4", "P-1-4", "", "P-1 P-1-4 P-2 P-3 P-4"), ("P-1\u20134", "P-1-4", "", "P-1 P-1-4 P-2 P-3 P-4"), ("V-4-3", "V-4-3", "", "V-3 V-4 V-4-3"), ("", "", "", ""), (None, "", "", "")]
#: tags that can be read in more than one way, with risers each of them may name and risers it does not
PERHAPS = [("P-1A/B", "P-1 P-1A P-1B P-1.B P-B P-1C", "P-2 P-10 S-1"), ("P-13A/B", "P-13A P-13B P-B", "P-1 P-3"), ("P-1.A/B", "P-1A P-1B", "P-2"), ("P-1.1/2", "P-1.1 P-1.2 P-2", "HW-1"), ("P-4-1/6", "P-4 P-1 P-3 P-6", "S-4"),
           ("P-5-2/7", "P-5 P-2 P-4 P-7", ""), ("P-2A-C", "P-2A P-2B P-2C", "P-3"), ("P-4-1", "P-4 P-3 P-1 P-4-1", "P-5"), ("P-1-4A", "P-1 P-3 P-4A P-3A", "S-3"), ("P-1A-4A", "P-1A P-2A P-4A", ""), ("P-1..4", "P-1 P-3 P-4", ""),
           ("P-1-P4", "P-1 P-3 P-4", ""), ("P-1-102", "P-1 P-33 P-102", ""), ("P-1-4-7", "P-1 P-4 P-5 P-7", ""), ("P-1-4/P-7", "P-1 P-2 P-7", ""), ("P 1-3,9", "P-1 P-2 P-9", ""), ("P-A,B", "P-A P-B", ""), ("P-1,4A", "P-1 P-1A P-4A", ""),
           ("CW/HW-1", "CW-1 HW-1", "CW-2 P-1"), ("RISER P-1", "P-1", "P-2"), ("1", "P-1 HW-1", "P-2"), ("1A/B", "P-1B", "P-2"), ("P-1AB", "P-1A P-1B P-1", "P-2"), ("P-1 (4)", "P-1 P-4", ""), ("P-?", "P-1 P-7", "S-1"), ("P-1?", "P-1 P-1A", "P-2")]


@pytest.mark.parametrize("tag, whole, sure, maybe", ONE)
def test_a_tag_names_these_risers_surely_and_these_perhaps(tag, whole, sure, maybe):
    n = RT.of(tag)
    assert (n.whole, sorted(n.sure), sorted(n.maybe)) == (whole, sure.split(), maybe.split()) and RT.number(tag) == whole and not n.open


@pytest.mark.parametrize("tag, may, never", PERHAPS)
def test_a_tag_that_can_be_read_in_more_than_one_way_names_nothing_surely(tag, may, never):
    assert not RT.of(tag).sure
    for r in may.split():
        assert RT.relation(tag, r) == RT.relation(r, tag) == (RT.SAME if RT.number(r) == RT.number(tag) else RT.MAYBE), r
        assert RT.same(tag, r) == RT.surely(tag, r) == (RT.number(r) == RT.number(tag))
    for r in never.split():
        assert RT.relation(tag, r) is None, r


@pytest.mark.parametrize("a, b, how", [
    ("P-1", "P-01", "same"), ("P-1", "P 1,4", "listed"), ("P-2", "P 1,4", None), ("P-1", "P-1-4", "maybe"), ("P-3", "P-1-4", "maybe"), ("P-5", "P-1-4", None), ("P-1-4", "P-3-6", "maybe"), ("P-1-4", "P 1-4", "same"),
    ("P-1", "P-1A", "tail"), ("P-1A", "P-1B", None), ("P-1A", "P-1-4", "tail"), ("P-1", "P-10", None), ("P-1", "S-1", None), ("P-1", None, None), (["P-9", "P-1"], ["P-01"], "same"), ("P 1,4", "P 4,7", "listed"),
    ("P-1 TO 4", "P-1-4", "maybe"), ("P-1 TO 4", "P-3", "listed"), ("P-1A/B", "P-1A/C", "maybe"), ("P-1A/B", "P-2A/B", "maybe"), ("P-1A/B", "P-2A/2C", None), ("P-1A/B", "P 1a/b", "same")])
def test_two_tags_go_together_like_this(a, b, how):
    assert RT.relation(a, b) == RT.relation(b, a) == how and RT.same(a, b) == (how == "same") and RT.may_be(a, b) == (how is not None) and RT.surely(a, b) == (how in ("same", "listed"))


def test_a_letter_more_is_another_riser_where_both_stand_on_one_drawing():
    assert not RT.may_be("P-1", "P-1A", RT.sure(["P-1", "P-1A"])) and RT.may_be("P-1", "P-1A", RT.sure(["P-1"])) and RT.may_be("P-1", "P-1-4", RT.sure(["P-1", "P-1-4"]))


# ── a second reader, that shares nothing with the first ────────────────────

def ways(tag):
    """Every way a person could read a tag: {the risers it names}, one set for each way. None when a part of it makes no sense at all. It allows what it can; what the first reader calls
    sure must be the only way here."""
    t = " ".join(tag.upper().replace("AND", "&").split())
    for c in "-,&/":
        t = t.replace(f" {c}", c).replace(f"{c} ", c)
    parts, lets, got = [p.strip() for p in t.replace("&", ",").replace("/", ",").split(",")], None, [((), None)]         # (the names so far, (number, what stands after it) of the last)
    for p in parts:
        i = 0
        while i < len(p) and p[i].isalpha():
            i += 1
        own, body = p[:i], p[i:]
        if own and not body:                                 # letters alone: the letter after the last number, or a name of its own
            if lets is None or len(own) > 1:
                return None
            got = [x for names, last in got for x in [((*names, (lets, own)), (own, "")), *([((*names, (lets, f"{last[0]}-{own}")), (last[0], own))] if last else [])]]
            continue
        if own:
            if body[:2] == ". ":
                body = body[2:]
            elif body[0] in "-. ":
                body = body[1:]
            lets = own
        elif lets is None:
            return None
        m = re.fullmatch(rf"([0-9]+ ?(?:THRU|TO) ?){lets}(?:[-. ]|\\. )?([0-9]+)", body)           # P-1 THRU P-4
        body, new = m.group(1) + m.group(2) if m else body, []
        for names, last in got:
            for more, end in number(body, None if own else last):
                new.append(((*names, *((lets, m) for m in more)), end))
        got = new
        if not got:
            return None
    return {frozenset(f"{a}-{k}" for a, k in names) for names, _last in got}


def number(b, last):
    """[([the numbers it names], (the last number, what stands after it))]: every way to read one part of a tag without its letters."""
    d = re.findall(r"[0-9]+|[A-Z]+|[^0-9A-Z]", b)
    kind = "".join("n" if x.isdigit() else "a" if x.isalpha() and len(x) == 1 else "w" if x.isalpha() else x for x in d)
    n = [str(int(x)) for x in d if x.isdigit()]
    if kind == "a":
        return [([d[0]], (d[0], ""))]
    if kind == "n":                                          # a number: with what stood after the last one, too
        out = [([n[0]], (n[0], ""))]
        if last and last[1]:
            out.append(([f"{n[0]}-{last[1]}"], (n[0], last[1])) if last[1].isalpha() else ([f"{last[0]}.{n[0]}"], (last[0], n[0])))
        return out
    if kind in ("na", "n-a", "n.a", "n a"):
        return [([f"{n[0]}-{d[-1]}"], (n[0], d[-1]))] + ([([f"{n[0]}-{d[-1]}", "+"], (n[0], d[-1]))] if last and not last[1] else [])        # (1/4A: 1 and 4A, or 1A and 4A)
    if kind == "n.n":
        return [([f"{n[0]}.{n[1]}"], (n[0], n[1]))] + ([([f"{n[0]}.{n[1]}", "+"], (n[0], n[1]))] if last and not last[1] else [])
    span = [str(x) for x in range(min(map(int, n)), max(map(int, n)) + 1)] if len(n) == 2 and int(n[0]) != int(n[1]) and abs(int(n[0]) - int(n[1])) < 60 else None
    if kind == "n-n":
        return [([f"{n[0]}-{n[1]}"], (n[0], "")), *([(span, (n[1], ""))] if span else [])]
    if re.fullmatch(r"n ?w ?n", kind) and next(x for x in d if len(x) > 1 and x.isalpha()) in ("THRU", "TO"):
        return [(span, (n[1], ""))] if span and int(n[0]) < int(n[1]) else []
    return []


PIECES = ["P", "P", "P", "P", "HW", "S", "A", "B", "C", "1", "1", "1", "2", "3", "4", "4", "13", "01", "-", "-", "-", "/", "/", ".", ",", "&", " ", "THRU", "TO", "P-", "P-1", "P-1", "P-4", "P-1A"]


def drawn(r):
    """A string of what stands in tags, by lot."""
    return ("P-" if r.random() < 0.6 else "") + "".join(r.choice(PIECES) for _k in range(r.randint(1, 6)))


def test_what_a_tag_names_surely_is_what_a_second_reader_finds_as_the_only_way():
    r, n, seen = random.Random(11), 0, set()
    while len(seen) < 60000:
        t = drawn(r)
        if t in seen:
            continue
        seen.add(t)
        got, mine = ways(t), RT.of(t)
        if mine.sure:
            n += 1
            assert got == {mine.sure} and not mine.open and not mine.maybe, (t, mine, got)
        for names in got or ():                              # and every riser of every way is one that it may be
            for x in names:
                assert x.endswith("+") or RT.may_be(t, x), (t, x, mine)
    assert n > 1500


@pytest.mark.parametrize("seed", range(6))
def test_no_drop_loses_its_hole_while_a_tag_could_name_it(seed):
    """The diagram that takes the tag through the floor, or the plan of a lower floor that has it: the hole stays, with that sign, and nobody is asked. Every other riser the tag may name
    stands on the floor with its own tag."""
    import test_a_drop_is_always_on_the_sheet as A
    import test_a_drop_ends_at_its_fixture as D
    import test_sleeve_shop_drawing_places as T
    r, sv, done = random.Random(100 + seed), "cold water", 0
    low = [x for f in "21" for x in (T.riser(f, "P-9", "sanitary", 900, 100, '4" S UP'), T.ends(f, (700, 300, "sanitary", {})))]
    while done < 45:
        tag, me = drawn(r), r.choice(["P-1", "P-1A", "P-1B", "P-2A", "P-3", "P-4"])
        got, name = ways(tag), RT.number(me)
        letters_, nums = [x for x in re.findall("[A-Z]+", tag) if x not in ("TO", "THRU")], {int(x) for x in re.findall("[0-9]+", tag)}
        could = any(name in w for w in got or ()) or (got is None or len(got) > 1) and letters_[:1] == ["P"] and (not nums or len(nums) > 1 and not re.fullmatch(r"P[-. ]?\d+-\d+", tag) or nums == {int(re.findall("[0-9]+", me)[0])})
        if not could:
            continue
        done += 1
        sisters = sorted({x for w in got or () for x in w if not x.endswith("+")} - {name})[:5]
        base = [A.drop("3", me, 100), *[T.riser("3", x, sv, 300 + 60 * i, 200, "CW UP & DN") for i, x in enumerate(sisters)], *low]
        for where, more, sheets in (("diagram", [], [D.diagram((tag, sv, ["3", "2", "1"], []), services=(sv,))]), ("floor 2", [T.riser("2", tag, sv, 600, 600, "CW UP & DN")], []), ("floor 1", [T.riser("1", tag, sv, 600, 600, "CW UP & DN")], [])):
            docs = A.build(rows=[*base, *more], sheets=sheets)
            d = docs["3"]
            assert not A.asked(docs) and not A.rings(d) and any(RT.same(s["tag"], me) for s in d["sleeves"]), (tag, me, where, sisters, [n["reason"] for n in d["not_placed"]])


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
    assert z.through("P-1-4", "cold water", "2") is None and z.through("P-1A/B", "cold water", "2") is None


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


# ── what is said where a tag only may name the pipe ────────────────────────

def _one_over(tag, low, up=None, sheets=()):
    import test_a_drop_ends_at_its_fixture as D
    T = D.T
    d = T.build([T.riser("1", low, "vent", 100, 100, '4" UP'), T.riser("2", tag, "vent", 100, 100, up)], riser_sheets=list(sheets))["2"]
    s, = d["sleeves"]
    return s, [t["text"] for t in d["trouble"] if t["kind"] == "size"]


def test_one_size_at_a_tag_that_may_be_this_pipes_is_asked_as_one_size():
    s, said = _one_over("V-1", "V-1-2")
    assert s["pipe_size"]["inches"] is None and s["pipe_size"]["why"] == '4" is printed on the floor below (P-101) at V-1-2, and it is not certain that this is the same pipe'
    assert said == ['Sleeve 1: 4" is printed on the floor below (P-101) at V-1-2. Is that this pipe?'], said
    s, said = _one_over("V-1", "V-1-2", '3" DN')                     # two sizes are printed: that stays the question
    assert s["pipe_size"]["inches"] is None and "the sheets print two sizes for one pipe" in said[0] and '3" and 4"' in said[0], said


@pytest.mark.parametrize("drawn, near", [("V-1-4", True), ("V-1 THRU 4", True), ("V-7", False)])
def test_a_diagram_that_draws_the_riser_under_a_wider_tag_is_not_said_to_have_none(drawn, near):
    import test_a_drop_ends_at_its_fixture as D
    s, said = _one_over("V-1", "V-1-2", sheets=[D.diagram((drawn, "vent", ["3", "2"], []), services=("vent",))])
    why = s["pipe_size"]["why"]
    assert (f"no pipe that is surely V-1 alone has a size there (P-501 draws {drawn})" in why) == near and ("do not draw a vent pipe of riser V-1 at this floor" in why) != near, why
    assert said == ['Sleeve 1: 4" is printed on the floor below (P-101) at V-1-2. Is that this pipe?']
