"""No reason of the 3D reaches a person in the words of the steps that read the drawings.

The reasons are taken out of the code that makes them, with every branch of each: a new one that the closed table (lib.plan_model3d_plain) does not know
fails here."""
import ast
import re
from pathlib import Path

import pytest

from lib import plan_model3d as M, plan_model3d_plain as PLAIN, plan_model3d_systems as LINES, plan_empty as E

LIB = Path(M.__file__).parent
RAW = "registration not confident: margin 1.05 under 1.30 over the second peak"
#: the files that write a reason the 3D shows; the variables and keys that hold one there
FILES = ("plan_model3d", "plan_model3d_systems", "plan_model3d_views", "plan_model3d_heights", "plan_run_lines", "plan_run_plans", "plan_stairs")
HOLDS = {"why", "why_none", "why_not", "own_why", "gwhy", "stopped", "id_conflict"}
#: strings that are kept in such a name and are no reason of the 3D
NOT_A_REASON = {
    "no sheet prints a wall height", "the sheets print different wall heights: 12",             # said of the heights, in a sentence of their own
    "Drawn level: the drawing shows no riser that it falls to.",                                # said of a line that is drawn
}
#: names a module gives the reasons it keeps
KEPT = re.compile(r"(?:^|_)(?:NONE|NO|WHY|FITTING|RIM|STUB|BIT|OUTSIDE|BAD|MARK|WITHIN|READ|READING|RISERS|TOO|ONLY|FOUND|SHEET)(?:_|$)")


def _names(tree):
    """{function or "": {name: [the values it is given]}}"""
    out = {}

    def walk(node, own):
        for c in ast.iter_child_nodes(node):
            if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(c, out.setdefault(id(c), dict(own)))
                continue
            targets = c.targets if isinstance(c, ast.Assign) else [c.target] if isinstance(c, ast.AnnAssign) and c.value else []
            for t in targets:
                pairs = [(t, c.value)]
                if isinstance(t, ast.Tuple) and isinstance(c.value, ast.Tuple) and len(t.elts) == len(c.value.elts):
                    pairs = list(zip(t.elts, c.value.elts))
                for a, v in pairs:
                    if isinstance(a, ast.Name):
                        own[a.id] = own.get(a.id, []) + [v]
            walk(c, own)
    walk(tree, out.setdefault("", {}))
    return out


def _fill(expr):
    """What stands in a gap of a sentence."""
    t = ast.unparse(expr)
    if "_no_electric(" in t:
        return "no electrical drawing was found in this set"
    if re.search(r"refused|reason|status|placement|type\(e\)|\be\b", t) and "sheet" not in t:
        return "ValueError" if "type(" in t else RAW
    if re.search(r"sheet|own\b|used|names|page|maybe|others?\b|drawn_in", t):
        return "A-101.00"
    if re.search(r"level|floor|\blv\b|lvl", t):
        return "2nd floor"
    if re.search(r"plan\b", t):
        return "sprinkler"
    if re.search(r"text|name|IS\[|word", t):
        return "ST-1"
    return "12"


def _texts(node, names, seen=()):
    """Every sentence an expression can be."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.IfExp):
        return _texts(node.body, names, seen) + _texts(node.orelse, names, seen)
    if isinstance(node, ast.BoolOp):
        return [t for v in node.values for t in _texts(v, names, seen)]
    if isinstance(node, ast.JoinedStr):
        got = [""]
        for v in node.values:
            if isinstance(v, ast.Constant):
                more = [str(v.value)]
            else:
                inner = v.value
                more = _texts(inner, names, seen) if isinstance(inner, (ast.IfExp, ast.Name, ast.Call)) else []
                more = (more or [_fill(inner)]) if not isinstance(inner, ast.IfExp) or len(more) > 1 else more + [""]
            got = [g + m for g in got for m in more][:40]
        return got
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _texts(node.left, names, seen) or [_fill(node.left)], _texts(node.right, names, seen) or [_fill(node.right)]
        return [x + y for x in a for y in b][:40]
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name) and f.id == "str" and node.args:
            return _texts(node.args[0], names, seen)
        if isinstance(f, ast.Attribute) and f.attr == "format":
            return _texts(f.value, names, seen)
        if isinstance(f, ast.Name) and f.id not in seen:
            return [t for v in names.get(f.id, ()) if isinstance(v, ast.Lambda) for t in _texts(v.body, names, seen + (f.id,))]
        return []
    if isinstance(node, ast.Name) and node.id not in seen:
        return [t for v in names.get(node.id, ()) for t in _texts(v, names, seen + (node.id,))]
    return []


def reasons(files=FILES, HOLDS=HOLDS, KEPT=KEPT):
    """[(file, line, sentence)]"""
    out = []
    for f in files:
        tree = ast.parse((LIB / f"{f}.py").read_text(encoding="utf-8"))
        scope = _names(tree)

        def walk(node, names):
            for c in ast.iter_child_nodes(node):
                own = scope.get(id(c), names) if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) else names
                hold = []
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "add" and ast.unparse(c.func.value) == "refused" and len(c.args) > 4:
                    hold.append(c.args[4])
                if isinstance(c, ast.Call):
                    hold += [k.value for k in c.keywords if k.arg in HOLDS]
                if isinstance(c, ast.Dict):
                    hold += [v for k, v in zip(c.keys, c.values) if isinstance(k, ast.Constant) and k.value in HOLDS]
                if isinstance(c, ast.Assign):
                    for t in c.targets:
                        name = t.id if isinstance(t, ast.Name) else t.slice.value if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) else \
                            t.value.id if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) else None
                        if name in HOLDS:
                            hold.append(c.value)
                for h in hold:
                    out.extend((f, c.lineno, t.strip()) for t in _texts(h, own))
                walk(c, own)
        walk(tree, scope[""])
        # the reasons a module keeps by name
        for name, values in scope[""].items():
            if name.isupper() and not name.startswith("_") and KEPT.search(name):
                out.extend((f, v.lineno, t.strip()) for v in values for t in (_texts(v, scope[""]) if not isinstance(v, ast.Dict) else [t for x in v.values for t in _texts(x, scope[""])]))
    gap = lambda m: {"sheet": "A-101.00", "other": "A-101.00", "lv": "2nd floor", "plan": "sprinkler"}.get(m[1], "12")          # noqa: E731
    out = [(f, n, re.sub(r"\{(\w*)[^{}]*\}", gap, t)) for f, n, t in out]
    both = lambda t: "its place" in t and "these sheets" in t or "their place" in t and "this sheet" in t        # two halves of one choice  # noqa: E731
    return sorted({(f, n, t) for f, n, t in out if len(t.split()) > 2 and t not in NOT_A_REASON and not both(t)})


def test_the_reasons_are_found_in_the_code():
    said = " | ".join(t for _f, _n, t in reasons())
    for part in ("the sheet's title names no level", "this sheet has no stored registration to the base plan", "the sheet does not register to the base plan", "not convex",
                 "this is a lighting plan", "could be read on A-101.00", "is the plan of this floor", "has no drawn flight", "mailboxes", "drawn over an earlier plan"):
        assert part in said, part
    assert len(reasons()) > 90


#: what the sleeve drawing's reading says of a sheet that gives the 3D no lines
OF_A_SHEET = reasons(("plan_sleeve_ducts",), {"why_not"}, re.compile("(?!)")) + reasons(("plan_sleeve_store",), set(), re.compile("TOO_DENSE|NO_TIME"))


@pytest.mark.parametrize("where,line,why", reasons() + OF_A_SHEET + [
    ("plan_model3d", 0, "a level between could not be read"), ("plan_floor_to_floor", 0, "a level between them (T.O. SLAB, +10.500') could not be read"),
    ("server", 0, "the app could not read all of the drawings just now. Open this page again")])
def test_every_reason_of_the_3d_has_its_plain_words(where, line, why):
    got = PLAIN.known(why)
    assert got, f"{where}.py:{line}: the table of lib/plan_model3d_plain.py does not know: {why!r}"
    assert not PLAIN.TECHNICAL.search(got), got


def _notes():
    """The notes a row of lines carries: whole sentences, made where lib.plan_run_lines fills row["notes"]."""
    tree = ast.parse((LIB / "plan_run_lines.py").read_text(encoding="utf-8"))
    is_notes = lambda x: isinstance(x, ast.Subscript) and isinstance(x.slice, ast.Constant) and x.slice.value == "notes"                    # noqa: E731
    made = [n.value for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(is_notes(t) for t in n.targets)]
    made += [a for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend") and is_notes(n.func.value) for a in n.args]
    whole = lambda t: "outside" not in t or len({" lines " in t, " stand " in t, " are not " in t}) == 1            # one and many are not mixed  # noqa: E731
    return sorted({t for m in made for s in ast.walk(m) if isinstance(s, ast.JoinedStr) for t in _texts(s, {}) if len(t.split()) > 6 and whole(t)})


@pytest.mark.parametrize("note", _notes())
def test_every_note_of_the_line_reading_reaches_the_list_in_plain_words(note):
    assert PLAIN.known(note), note
    row = {"record_type": "model3d_lines", "trade": "mechanical", "level": "FLOOR_1", "levels": ["FLOOR_1"], "sheet": "M-1", "notes": [note], "beyond": 12 if "outside" in note else 0}
    (said,) = LINES._left_beside(LINES.DUCT, [row], M._on_floors)
    assert PLAIN.plain(said["why"]) == said["why"], said


def test_the_notes_are_found_in_the_code():
    assert len(_notes()) >= 4 and any("does not name" in n for n in _notes()) and any("outside this plan" in n for n in _notes())


def test_the_table_is_plain_and_what_it_does_not_know_is_never_shown():
    for _rx, said in PLAIN.TOLD + PLAIN.WHOLE:
        assert not PLAIN.TECHNICAL.search(said.replace(r"\1", "")), said
    for why in ("two peaks tie", RAW, "KeyError: 'dx'", "layer A-WALL-FULL holds 3 polygons", "", None, "A-101.00: residual 0.4 in at 3 anchors",
                f"the same line is drawn on {RAW}", "these lines could not be told apart from others: 3 on the glyph pass"):
        assert PLAIN.plain(why) == PLAIN.PLACE, why
        assert not PLAIN.TECHNICAL.search(PLAIN.whole(why))


def test_the_words_of_the_line_up_are_one_sentence():
    for why in (RAW, "which way round the sheet is drawn is not proven: 96 anchors as drawn, 75 when it is mirrored; and by the drawings' evidence, x: y",
                "the sheet does not register to the base plan: " + RAW, "not placed on the architectural plan: S-2 against A-3: two kinds of evidence do not agree",
                "this sheet has no stored registration to the base plan", "the offset (-75.0, -45.5) holds 101 anchors and is 9.4pt from the best peak"):
        assert PLAIN.known(why) == PLAIN.PLACE, why


def test_a_reason_of_several_parts_keeps_each_of_them():
    light = "this is a lighting plan: it shows lights and switches, not where the electric runs"
    why = f"E-1 and E-2: {light}; E-3 may show electric: the app does not read electrical plans yet. Only the 2 electric risers that people placed are drawn"
    assert PLAIN.plain(why) == why
    got = PLAIN.plain("M-1.00, the mechanical plan of the floor over it, could not be used: " + RAW)
    assert got == "M-1.00, the mechanical plan of the floor over it, could not be used"
    assert PLAIN.plain(RAW + ". Show its place again in the sleeve drawing") == PLAIN.PLACE + ". Show its place again in the sleeve drawing"


def _model(**more):
    return dict({"status": "ready", "label": "Filed set", "reason": None, "counts": {"wall": 1}, "heights_basis": "", "glb": b"x", "elements": [], "refused": []}, **more)


def test_the_summary_says_plain_words_and_the_model_keeps_its_own(monkeypatch):
    monkeypatch.setattr(M, "floor_plans", lambda *_: [])
    m = _model(refused=[{"what": "9 beam on S-6", "why": "not placed on the architectural plan: margins over the next 2.75"},
                        {"what": "4 beam on S-6", "why": "not placed on the architectural plan: margins over the next 2.778"},
                        {"what": "2 beam on S-7", "why": "a line, not an outline"}, {"what": "1 wall on S-7", "why": "no model of this kind of element exists"}],
               level_coverage={"shown": [], "note": None, "missing": [{"level": "ROOF", "label": "Roof", "why": "the sheet does not register to the base plan: " + RAW}]},
               not_drawn=[{"kind": "duct run", "what": "Ducts on the roof", "why": RAW, "levels": ["ROOF"]}],
               typical=["A-2 is set over A-1 by its own linework only: nothing else on the two sheets proves that position."])
    out = M.summary({"filed": m}, "p")
    t, = out["tracks"]
    assert [(r["what"], r["why"], r["plain"]) for r in t["refused"]] == [
        ("13 beam on S-6", PLAIN.PLACE, True), ("2 beam on S-7", "the drawing shows only a line for it, not its shape", True), ("1 wall on S-7", PLAIN.ENGINEERS, True)]
    assert t["levels"]["missing"] == [{"level": "ROOF", "label": "Roof", "why": PLAIN.PLACE, "plain": True}]
    assert t["not_drawn"] == [{"kind": "duct run", "what": "Ducts on the roof", "why": PLAIN.PLACE, "levels": ["ROOF"], "plain": True}]
    assert not PLAIN.TECHNICAL.search(str([t["refused"], t["levels"], t["not_drawn"], t["typical"]]).translate(str.maketrans("", "", "[]{}")).replace("not_drawn", "").replace("None", ""))
    assert m["refused"][0]["why"].startswith("not placed") and m["not_drawn"][0]["why"] == RAW          # other steps match on these


@pytest.mark.parametrize("why,part", [
    ("no plan rows are stored for this track: the glyph pass has not read it", PLAIN.NOT_READ),
    ("no level marks with elevations could be read in the project's drawings (it takes a section that prints the elevation of two named floors; heights between floors alone "
     "are not enough)", "no level marks with elevations"),
    ("the elevations printed at the floors on A-300 could not be proven, so they are not used: FLOOR_2 is read twice; no residual", "on A-300 could not be proven, so they are not used"),
    ("the printed level marks do not agree: S-301 prints +10.00, the section +11.00", "level marks do not agree"),
    ("the confirmed floor-to-floor height is 120 in, but the printed level marks (sections) give FLOOR_2 132 in: which is right is not decided here", "does not match the level marks"),
    ("no level-to-level registration is stored for this track: the model step of the glyph pass has not run (it registers each level's plan to the base plan)", "not lined up with each other"),
    ("the base plan A-101 has no single scale proven against the drawing: no wall is read on it", "no length can be stated"),
    ("no element could be placed: 3 walls on A-101: the sheet's title names no level", "nothing that was read could be placed"),
    ("KeyError: 'x'", PLAIN.NO_BUILDING)])
def test_why_no_building_was_made_is_plain_too(why, part):
    said = M.summary({"filed": {"status": "not_ready", "label": "Filed set", "reason": why}}, "p")
    assert said["status"] == "not_ready" and said["reason"].startswith("Filed set: ") and part in said["reason"]
    assert not PLAIN.TECHNICAL.search(said["reason"])


def test_every_reason_the_build_gives_for_no_building_is_known():
    given = {t for _f, _n, t in reasons(("plan_model3d",), {"reason"}, re.compile("(?!)"))}
    assert len(given) >= 8, given
    for why in given:
        assert PLAIN.whole(why) != PLAIN.NO_BUILDING, why


def test_a_set_nothing_was_read_of_is_still_known_as_that():
    out = M.summary({"filed": {"status": "not_ready", "label": "Filed set", "reason": "no plan rows are stored for this track: the glyph pass has not read it"}}, "p")
    assert E.model_has_no_rows(out) and E.model_has_no_rows(M.summary({}, "p"))
    said = E.model_answer(out, [], (), True)["reason"]
    assert said.startswith("Nothing could be built. Walls: ") and not PLAIN.TECHNICAL.search(said) and "(" not in said[-30:]


def test_the_set_kept_out_for_another_version_is_named():
    from lib import plan_parts as P
    for _rx, words in P._WHOSE:
        said = f"S-2: the structure of the 2nd floor is not used, because {words}"
        assert PLAIN.whole(said) == said
        assert "another version of this floor" in PLAIN.plain("not placed on the architectural plan: " + words)


@pytest.mark.parametrize("levels, said", [
    (["BULKHEAD_TOP"], " on the top of the bulkhead"), (["ELEVATOR_BULKHEAD"], " on the elevator bulkhead"), (["LEVEL_2"], " on level 2"),
    (["CELLAR", "ROOF"], " in the cellar and on the roof"), (["BASEMENT"], " in the basement"), (["CELLAR", "BELOW_SLAB"], " in the cellar and under the lowest slab"),
    (["CELLAR", "FLOOR_1"], " on the 1st floor and the cellar"), (["BELOW_SLAB"], " under the lowest slab"), ([], "")])
def test_a_floor_is_said_by_its_name_and_never_by_its_token(levels, said):
    assert M._on_floors(levels) == said


def test_a_sheet_of_several_plans_is_counted_once():
    assert LINES._on_sheets([(3, "M-301.00"), (1, "M-300.00"), (3, "M-301.00")]) == ["6 on M-301.00", "1 on M-300.00"]


def test_two_sheets_name_and_one_names():
    end = " some, and where they pass the slab over this floor could not be proven"
    assert PLAIN.plain("SP-3 and SP-2 names" + end) == "SP-3 and SP-2 name" + end
    assert PLAIN.plain("SP-3 names" + end) == "SP-3 names" + end
