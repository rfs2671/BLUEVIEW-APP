"""Which plan is a floor's: the printed title decides, what is made for another purpose never replaces it in silence, a sheet number refuses
only where it contradicts a title, and a riser drawn at two places keeps its flags. Invented sheets only."""
import itertools
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_clash as C  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_stacks as SK  # noqa: E402
from lib import plan_structural as ST  # noqa: E402


def pg(n, t):
    return {"sheet_number": n, "sheet_title": t, "page_id": n, "file_name": n[0], "file_id": n[0], "page_number": 1}


def nth(n):
    return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


def pairs_of(arch, letter):
    """({sheet: [plan, ...]}, {sheet: why}) of the trade's own pairing."""
    if letter == "P":
        got = SK.pair_by_title_level([p for p in arch if p["sheet_number"][0] == "P"], [p for p in arch if p["sheet_number"][0] == "A"])
        paired, why = {}, {p["sheet_number"]: w for p, w in got["refused"]}
        for p, a, _o in got["pairs"]:
            paired.setdefault(p["sheet_number"], []).append(a["sheet_number"])
        return paired, why
    got = ST.pair_by_level(arch, series=ST.plan_series(arch, "S"), arch_series=ST.plan_series(arch, "A"))
    paired = {}
    for p in got["pairs"]:
        paired.setdefault(p["s"]["sheet_number"], []).append(p["a"]["sheet_number"])
    return paired, {r["page"]["sheet_number"]: r["reason"] for r in got["refused"]}


def trades(n=7):
    return [pg(f"P-{200 + i}.00", f"{nth(i)} FLOOR SANITARY PLAN") for i in range(1, n + 1)] + [
        pg(f"S-{200 + i}.00", f"{nth(i)} FLOOR FRAMING PLAN") for i in range(1, n + 1)]


BASE = [pg("A-101.00", "1ST FLOOR PLAN"), pg("A-102.00", "2ND FLOOR PLAN"), pg("A-103.00", "3RD FLOOR PLAN"), pg("A-107.00", "7TH FLOOR PLAN")]


# ── plain typical titles are read ──────────────────────────────────────────

F456 = ["FLOOR_4", "FLOOR_5", "FLOOR_6"]


@pytest.mark.parametrize("title,want", [
    ("TYPICAL FLOOR PLAN (4TH-6TH)", F456), ("TYPICAL FLOOR PLAN - 4TH, 5TH & 6TH FLOORS", F456), ("4TH-6TH FL. PLAN", F456),
    ("FLOORS 4-6 PLAN", F456), ("4TH FLOOR PLAN (5TH & 6TH SIMILAR)", F456), ("4TH-6TH FLOOR CONSTRUCTION PLAN", F456),
    ("LEVELS 4-6 PLAN", ["LEVEL_4", "LEVEL_5", "LEVEL_6"])])
def test_a_plain_typical_title_is_read_and_its_plan_is_used(title, want):
    assert list(K.floors_of(title)) == want
    pages = BASE + [pg("A-104.00", title)]
    word = "LEVEL {}" if want[0].startswith("LEVEL") else None
    pages += [pg(f"P-20{n}.00", f"{word.format(n) if word else nth(n) + ' FLOOR'} SANITARY PLAN") for n in (4, 5, 6)]
    got, why = pairs_of(pages, "P")
    assert got == {f"P-20{n}.00": ["A-104.00"] for n in (4, 5, 6)}, (got, why)


def test_a_plus_and_a_tower_are_read_by_the_one_title_reader():
    """The set's one title reader (plan_title_floors) knows both words; this branch's own list did not, and refused them. One reader since the join."""
    for title, floors in (("4TH + 5TH FLOOR PLAN", (4, 5)), ("TOWER 4TH-6TH FLOOR PLAN", (4, 5, 6))):
        got, why = pairs_of(BASE + [pg("A-104.00", title)] + trades(), "P")
        assert {s for s, a in got.items() if "A-104.00" in a} == {f"P-20{n}.00" for n in floors}, (title, got, why)


@pytest.mark.parametrize("title", ["TYPICAL FLOOR PLAN", "4TH-6TH FLOOR PLAN - OPPOSITE HAND", "4TH-6TH FLOOR PLAN EXCEPT 5TH", "TYPICAL FLOOR PLAN (4TH-6TH) UNIT B",
                                   "4TH-6TH FLOOR PLAN (MIRRORED)", "REVERSE PLAN - 4TH-6TH FLOOR"])
def test_a_typical_title_off_the_list_is_not_guessed(title):
    pages = BASE + [pg("A-104.00", title)] + trades()
    for letter in "PS":
        got, _why = pairs_of(pages, letter)
        assert not [s for s, a in got.items() if "A-104.00" in a], (letter, got)


# ── a plan made for another purpose never replaces the floor's ─────────────

OTHER = ["ALTERNATE", "ALT.", "OPTION A", "SCHEME B", "PARTIAL", "ENLARGED", "DEMOLITION", "POWER", "LIGHTING"]


def titled(word, floor):
    return f"{floor} FLOOR {word} PLAN" if word in ("POWER", "LIGHTING", "DEMOLITION") else f"{word} {floor} FLOOR PLAN"


@pytest.mark.parametrize("word", OTHER)
@pytest.mark.parametrize("beside", ["typical", "alone", "the typical itself"])
def test_a_plan_made_for_another_purpose_never_stands_for_the_floor(word, beside):
    if beside == "typical":
        pages = BASE + [pg("A-104.00", "4TH-6TH FLOOR PLAN"), pg("A-105.00", titled(word, "5TH"))]
        bad, floors = "A-105.00", {5: ["A-104.00"]}
    elif beside == "alone":
        pages = BASE + [pg("A-104.00", "4TH FLOOR PLAN"), pg("A-105.00", titled(word, "5TH")), pg("A-106.00", "6TH FLOOR PLAN")]
        bad, floors = "A-105.00", {4: ["A-104.00"], 5: None, 6: ["A-106.00"]}
    else:
        pages = BASE + [pg("A-104.00", titled(word, "4TH-6TH")), pg("A-105.00", "5TH FLOOR PLAN")]
        bad, floors = "A-104.00", {4: None, 5: ["A-105.00"], 6: None}
    for letter in "PS":
        got, why = pairs_of(pages + trades(), letter)
        assert not [s for s, a in got.items() if bad in a], (letter, got)
        for n, want in floors.items():
            assert got.get(f"{letter}-20{n}.00") == want, (letter, n, got, why)
        assert got[f"{letter}-201.00"] == ["A-101.00"] and got[f"{letter}-207.00"] == ["A-107.00"], why
    if beside == "typical":
        said = K.set_aside(pages)
        assert [s["sheet"] for s in said] == [bad] and "A-104.00" in said[0]["why"], said


def test_existing_steps_back_only_for_a_proposed_plan_of_that_floor():
    pages = BASE + [pg("A-104.00", "PROPOSED 4TH-6TH FLOOR PLAN"), pg("A-105.00", "EXISTING 5TH FLOOR PLAN")]
    for letter in "PS":
        assert pairs_of(pages + trades(), letter)[0][f"{letter}-205.00"] == ["A-104.00"]
    assert [s["sheet"] for s in K.set_aside(pages)] == ["A-105.00"]
    old = [pg(f"A-10{n}.00", f"EXISTING {nth(n)} FLOOR PLAN") for n in (1, 2, 3)]
    for letter in "PS":
        assert pairs_of(old + trades(3), letter)[0] == {f"{letter}-20{n}.00": [f"A-10{n}.00"] for n in (1, 2, 3)}
    assert K.set_aside(old) == []


def test_the_existing_sheet_of_a_trade_steps_back_for_its_new_one():
    pages = [pg(f"A-10{n}.00", f"{nth(n)} FLOOR PLAN") for n in range(1, 5)] + [
        pg("S-201.00", "1ST FLOOR FRAMING PLAN"), pg("S-202.00", "2ND FLOOR FRAMING PLAN"), pg("S-203.00", "3RD FLOOR FRAMING PLAN"),
        pg("S-204.00", "EXISTING 2ND FLOOR FRAMING PLAN")]
    got, why = pairs_of(pages, "S")
    assert got["S-202.00"] == ["A-102.00"] and "S-204.00" not in got and "existing floor" in why["S-204.00"], (got, why)


def test_what_was_set_aside_is_named_with_the_limits_of_the_list():
    pages = BASE + [pg("A-104.00", "4TH-6TH FLOOR PLAN"), pg("A-105.00", "ALTERNATE 5TH FLOOR PLAN")]
    for p in pages:
        p["track"] = "filed"
    lim = [l for l in C.check_gated([], [], pages)["limits"] if l["what"] == "plans set aside"]
    assert len(lim) == 1 and lim[0]["sheets"] == ["A-105.00"] and "A-105.00" in lim[0]["why"], lim


# ── the number refuses only where it contradicts ───────────────────────────

def invented_set(rng):
    """A right set of any shape: typical plans with and without gaps, a mezzanine, a cellar, a roof, skipped numbers, an alternate between; and
    the plan each trade sheet is over, by its title."""
    top = rng.randint(3, 14)
    floors = list(range(1, top + 1))
    groups, i = [], 0
    if rng.random() < 0.25 and top >= 6:
        groups = [[1], [f for f in floors[1:] if f % 2 == 0], [f for f in floors[1:] if f % 2]]
    else:
        while i < top:
            n = 1 if i == 0 else rng.choice((1, 1, 1, 2, 3, 5))
            groups.append(floors[i:i + n])
            i += n
    titles = [("CELLAR PLAN", ["C"])] if rng.random() < 0.5 else []
    for g in groups:
        run = g == list(range(g[0], g[-1] + 1))
        name = f"{nth(g[0])} FLOOR PLAN" if len(g) == 1 else (f"{nth(g[0])}-{nth(g[-1])} FLOOR PLAN" if run and len(g) > 2 else
                                                              ", ".join(map(nth, g[:-1])) + f" & {nth(g[-1])} FLOOR PLAN")
        titles.append((name, g))
        if g == [1] and rng.random() < 0.3:
            titles.append(("MEZZANINE PLAN", ["M"]))
        if rng.random() < 0.15:
            titles.append((f"ALTERNATE {nth(rng.choice(g))} FLOOR PLAN", []))
    titles.append(("ROOF PLAN", ["R"]))
    arch, at, num = [], {}, 100
    for t, g in titles:
        num += rng.choice((1, 1, 1, 1, 2, 3))
        arch.append(pg(f"A-{num}.00", t))
        for f in g:
            at[f] = f"A-{num}.00"
    words = {"C": "CELLAR", "M": "MEZZANINE", "R": "ROOF"}
    out, want = [], {}
    for letter in "PS":
        num = 200
        for f in sorted(at, key=lambda f: {"C": 0, "M": 1.5, "R": 99}.get(f, f)):
            num += rng.choice((1, 1, 1, 2))
            out.append(pg(f"{letter}-{num}.00", f"{words.get(f) or nth(f) + ' FLOOR'} {'SANITARY' if letter == 'P' else 'FRAMING'} PLAN"))
            want[f"{letter}-{num}.00"] = at[f]
    return arch, out, want


def test_a_right_set_of_any_shape_is_paired_whole():
    rng = random.Random(20261225)
    for k in range(250):
        arch, others, want = invented_set(rng)
        for letter in "PS":
            got, why = pairs_of(arch + others, letter)
            mine = {s: [a] for s, a in want.items() if s[0] == letter}
            assert got == mine, (k, letter, [(a["sheet_number"], a["sheet_title"]) for a in arch], {s: why.get(s) for s in mine if got.get(s) != mine[s]})


def test_a_sheet_titled_for_a_floor_its_number_denies_is_refused_with_its_reason():
    rng = random.Random(7)
    hit = 0
    for k in range(200):
        top = rng.randint(5, 12)
        arch = [pg(f"A-{100 + n}.00", f"{nth(n)} FLOOR PLAN") for n in range(1, top + 1)]
        sheets = [pg(f"P-{200 + n}.00", f"{nth(n)} FLOOR SANITARY PLAN") for n in range(1, top + 1)]
        n, m = rng.sample(range(1, top + 1), 2)
        sheets[n - 1] = pg(f"P-{200 + n}.00", f"{nth(m)} FLOOR SANITARY PLAN")        # its title is another floor's
        got, why = pairs_of(arch + sheets, "P")
        name = f"P-{200 + n}.00"
        assert name not in got, (k, n, m, got[name])
        assert "contradicts" in why[name] or "cross" in why[name], (k, n, m, why[name])
        assert all(got.get(f"P-{200 + q}.00") == [f"A-{100 + q}.00"] for q in range(1, top + 1) if q not in (n, m)), (k, n, m, got, why)
        hit += 1
    assert hit == 200


# ── a riser at two places ──────────────────────────────────────────────────

def st(sheet, x, floors, page=None, tag="ST-9"):
    return {"record_type": "stack", "track": "t", "plumbing_sheet": sheet, "tag_id": tag, "arch_page_id": page or sheet,
            "floors": [f"FLOOR_{n}" for n in floors], "footprint_arch": {"x": x, "y": 0.0, "r": 2.0}}


def test_one_floor_against_the_others_is_a_drafting_error_and_nothing_else_is():
    rng = random.Random(11)
    for _k in range(400):
        top = rng.randint(3, 9)
        second = {n for n in range(1, top + 1) if rng.random() < 0.35}
        rows = [st(f"P-20{n}.00", 30.0 if n in second else 0.0, [n]) for n in range(1, top + 1)]
        out, asked = C.riser_places(rows)
        few, many = sorted((second, set(range(1, top + 1)) - second), key=len)
        alone = bool(few) and len(many) >= 2 and len(few) < len(many) and not any(b - a == 1 for a, b in itertools.combinations(sorted(few), 2))
        want = {f"P-20{n}.00" for n in few} if alone else set()
        assert {k[1] for k in out} == want, (top, second)
        assert {k[1] for k in asked} == (set() if alone or not few else {r["plumbing_sheet"] for r in rows}), (top, second)


def test_floors_are_counted_and_not_sheets():
    rows = [st("P-201.00", 0.0, [1]), st("P-202.00", 0.0, [2])] + [st("P-203.00", 21.0, [n], f"a{n}") for n in range(3, 9)]
    out, asked = C.riser_places(rows)
    assert not out
    assert {i["says"] for i in asked.values()} == {
        "ST-9 is drawn at one place on floors 1 and 2 and 14 in away on floors 3 to 8: ask which is right, or whether it steps."}


# ── two sentences ──────────────────────────────────────────────────────────

def test_the_line_on_the_roof_is_true_beside_a_roof_flag():
    frame = {"track": "t", "element": "shear_wall", "level": "ROOF", "a_sheet": {"page_id": "r"}, "arch_page_id": "r"}
    pipe = {"track": "t", "arch_page_id": "r", "a_sheet": {"page_id": "r"}, "footprint_arch": {"x": 0, "y": 0, "r": 1}, "record_type": "stack"}
    roof = lambda rows, pipes, res: next(l["why"] for l in C.limits_for(rows, roof_met=C.roof_compared(rows, pipes, res)) if l["what"] == "the roof")
    assert "nothing on the roof is checked" in roof([frame], [], {})
    assert "nothing on the roof is checked" not in roof([frame], [pipe], {})
    assert "nothing on the roof is checked" not in roof([], [], {"flags": [{"level": "ROOF"}]})


def test_a_wall_of_a_columns_shape_is_called_a_column():
    inch = C.pts(1.0)
    box = lambda w, h: [(0, 0), (w * inch, 0), (w * inch, h * inch), (0, h * inch)]
    assert [C._shape_of("wall", box(*s)) for s in ((18, 9), (9, 20), (12, 12), (48, 8), (120, 6))] == ["column"] * 3 + ["wall"] * 2
