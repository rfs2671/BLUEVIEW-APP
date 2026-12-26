"""A PIPE HAS A HOLE WHEN IT HAS ITS OWN. One hole serves one pipe of its own kind; a tag that carries four kinds is matched when each
kind has a hole; and the line-up of two drawings is proven by where the pipes stand, never by "some hole within a foot".

Generated rows only, with a known truth. Before this, any hole of ANY kind of the tag matched every circle of the group."""
from __future__ import annotations

import math
import random
import re
from datetime import datetime, timezone

import pytest

from lib import plan_clash as C
from lib import plan_clash_concrete as X
from lib import plan_clash_floors as F

PPI = 1.125                                   # 3/16 in = 1 ft
REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100, "corners_arch": 1000,
       "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5, "wall_share_best": 0.5, "wall_share_second": 0.1,
       "wall_check": True, "independently_confirmed": True}
A3 = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"}
A4 = {"page_id": "a4", "sheet_number": "A-104", "sheet_title": "FOURTH FLOOR PLAN"}
PAGES = [dict(A3), dict(A4), {"page_id": "s3", "sheet_number": "S-202", "sheet_title": "3RD FLOOR FRAMING PLAN"},
         {"page_id": "s4", "sheet_number": "S-203", "sheet_title": "4TH FLOOR FRAMING PLAN"},
         {"page_id": "p3", "sheet_number": "P-103", "sheet_title": "THIRD FLOOR PLUMBING PLAN"},
         {"page_id": "p4", "sheet_number": "P-104", "sheet_title": "FOURTH FLOOR PLUMBING PLAN"},
         {"page_id": "sl3", "sheet_number": None, "sheet_title": "3RD FLOOR SLEEVES"}, {"page_id": "sl4", "sheet_number": None, "sheet_title": "4TH FLOOR SLEEVES"}]
FOUR = ("cold water", "sanitary", "vent", "hot water")
HOLE = {"cold water": "dcw", "sanitary": "sanitary", "vent": "vent", "hot water": "dhw", "storm": "storm", "gas": "gas"}
LABELS = {"labels": {p: [{"text": "BATHROOM", "x": 20 * 12 * PPI, "y": 20 * 12 * PPI}] for p in ("a3", "a4")}}


def pt(inches):
    return inches * PPI


def pipe(x, y, kinds=FOUR, tag="P-1", fl="3"):
    """One circle of a tag, at x, y inches."""
    a, p = (A3, ("p3", "P-103")) if fl == "3" else (A4, ("p4", "P-104"))
    return {"record_type": "stack", "track": "t", "tag_id": tag, "tag_at": [x, y], "plumbing_page_id": p[0], "plumbing_sheet": p[1], "a_sheet": dict(a),
            "footprint_arch": {"type": "circle", "x": pt(x), "y": pt(y), "r": 2.25}, "pipe_systems": [], "group_systems": list(kinds),
            "system": kinds[0] if len(kinds) == 1 else None, "registration": dict(REG)}


def hole(x, y, kind, d=4, fl="3"):
    return {"record_type": "sleeve", "track": "t", "floor": fl, "kind": "round", "system": HOLE.get(kind, kind), "printed_text": str(d),
            "printed_size_in": d, "a_sheet": dict(A3 if fl == "3" else A4), "sheet": {"page_id": "sl" + fl, "sheet_number": None, "sheet_title": f"{fl} FLOOR SLEEVES"},
            "registration": dict(REG), "revision_dates": ["1/2/2025"], "footprint_arch": {"type": "circle", "x": pt(x), "y": pt(y), "r": pt(d) / 2, "size_confirmed": True}}


def member(element, x, y, w, h, fl="3", **attrs):
    return {"record_type": "structure", "track": "t", "element": element, "tag": None,
            "polygon_a": [[pt(x), pt(y)], [pt(x + w), pt(y)], [pt(x + w), pt(y + h)], [pt(x), pt(y + h)]],
            "attrs": dict({"material": "concrete", "drawn_as": "at_level"}, **attrs), "a_sheet": dict(A3 if fl == "3" else A4),
            "s_sheet": {"page_id": "s" + fl, "sheet_number": "S-202" if fl == "3" else "S-203"}, "registration": dict(REG)}


FAR = [member("column", 2000, 2000, 20, 20), member("column", 2000, 2000, 20, 20, fl="4")]


def check(pipes, holes, structure=(), segs=()):
    return C.check_gated(list(structure) + FAR, list(pipes) + list(segs), PAGES, sleeves=list(holes), scales={"a3": PPI, "a4": PPI}, facts=LABELS)


def payload(res):
    return C.route_payload(C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc)))


def summary(res, fl="3"):
    (s,) = [r for r in res["inconsistencies"] if r.get("difference") == "summary" and r["floor"] == fl]
    return s


def group(x, y, kinds=FOUR, tag="P-1", fl="3", step=6):
    return [pipe(x + step * k, y, kinds, tag, fl) for k in range(len(kinds))]


# ── one hole, one pipe, of its own kind ───────────────────────────────────────────────────────────────────────────────

def test_one_drain_hole_does_not_give_four_pipes_a_hole():
    res = check(group(240, 240), [hole(245, 240, "sanitary"), hole(900, 240, "cold water"), hole(900, 300, "hot water"), hole(900, 360, "vent")])
    n = summary(res)["counts"]
    assert (n["risers"], n["matched"], n["groups_matched"]) == (4, 1, 0)
    assert n["none_within_30"] == 3
    pay = payload(res)
    (item,) = pay["items"]
    assert "cold water" in item["title"] and "vent" in item["title"] and "drain" not in item["title"]
    text = pay["inconsistencies"][0]["note"]
    assert "4 drawn pipes" in text and "1 have a hole of their own" in text


def test_a_group_is_matched_when_every_kind_has_its_own_hole():
    res = check(group(240, 240), [hole(240 + 6 * k, 244, kd) for k, kd in enumerate(FOUR)])
    n = summary(res)["counts"]
    assert n["matched"] == 4 and n["groups_matched"] == 1
    assert payload(res)["items"] == []


def test_two_groups_cannot_share_one_hole():
    res = check([pipe(240, 240, ("vent",), "P-1"), pipe(250, 240, ("vent",), "P-2")], [hole(245, 240, "vent")])
    n = summary(res)["counts"]
    assert n["matched"] == 1 and n["taken"] == 1
    assert "serves other pipes" in repr(payload(res)["items"])


def test_a_hole_is_shared_out_so_that_as_many_pipes_as_can_have_one():
    """The first pipe is nearest to the only hole the second can use: it takes the other one."""
    res = check([pipe(240, 240, ("vent",), "P-1"), pipe(252, 240, ("vent",), "P-2")], [hole(244, 240, "vent"), hole(230, 240, "vent")])
    assert summary(res)["counts"]["matched"] == 2


def test_a_tag_that_does_not_say_its_kinds_is_never_called_matched():
    res = check([pipe(240, 240, (), "P-1")], [hole(241, 240, "vent")])
    n = summary(res)["counts"]
    assert n["matched"] == 0 and n["kind_not_told"] == 1
    assert "do" in payload(res)["inconsistencies"][0]["note"] and payload(res)["items"] == []


def test_hot_water_is_compared_with_water_holes_only_when_the_set_draws_no_hot_water_hole():
    two = [pipe(240, 240, ("cold water",), "P-1"), pipe(248, 240, ("hot water",), "P-2")]
    both = summary(check(two, [hole(240, 243, "cold water"), hole(248, 243, "cold water")]))
    assert both["counts"]["matched"] == 2 and both["hot_water_on_water_holes"]
    one = summary(check(two, [hole(240, 243, "cold water")]))
    assert one["counts"]["matched"] == 1                                              # still a hole each
    drawn = summary(check(two, [hole(240, 243, "cold water"), hole(248, 243, "cold water"), hole(1500, 240, "hot water")]))
    assert drawn["counts"]["matched"] == 1 and not drawn["hot_water_on_water_holes"]


def test_a_pipe_in_a_drawn_floor_opening_needs_no_hole_of_its_own():
    res = check(group(240, 240), [hole(900, 240, "vent")], [member("slab_opening", 230, 230, 60, 30)])
    n = summary(res)["counts"]
    assert n["in_opening"] == 4 and n["none_within_30"] == 0
    assert payload(res)["items"] == []


# ── the place, the tag, the picture ───────────────────────────────────────────────────────────────────────────────────

def test_a_group_with_no_hole_is_one_place_over_its_floors_with_tag_and_picture():
    holes = [hole(1000 + 40 * k, 1000, "vent", fl=fl) for k in range(3) for fl in ("3", "4")]
    pay = payload(check(group(240, 240) + group(243, 241, fl="4"), holes))
    (item,) = pay["items"]
    assert item["floors"] == ["3", "4"] and "P-1" in item["place"] and "Bathroom" in item["place"]
    assert {"P-103", "P-104", "A-103", "A-104"} <= set(item["sheets"])
    assert item["crop"]["page_id"] == "a3" and len(item["crop"]["marks"]) == 4
    assert item["status"] == "within_tolerance"                                       # the drawings are not proven to line up here
    assert "check on site" in " ".join(item["story"]).lower()


def test_no_hole_at_all_on_drawings_that_line_up_is_for_the_engineer():
    fine = [(300 + 97 * k, 700 + 61 * (k % 5)) for k in range(12)]
    pipes = [pipe(x, y, ("vent",), f"V-{k}") for k, (x, y) in enumerate(fine)] + group(240, 240)
    res = check(pipes, [hole(x, y, "vent") for x, y in fine] + [hole(1500, 1500, k) for k in FOUR])
    assert summary(res)["line_up"]["proven"]
    (item,) = payload(res)["items"]
    assert item["status"] == "flag" and "engineer" in item["story"][1]


def test_a_group_in_concrete_says_what_the_holes_are_for_it_and_is_not_listed_twice():
    res = check(group(240, 240), [hole(243, 251, "vent"), hole(900, 900, "sanitary"), hole(900, 960, "cold water")], [member("shear_wall", 230, 236, 60, 8)])
    (item,) = payload(res)["items"]
    assert "inside a concrete wall" in item["title"]
    said = [d["value"] for d in item["detail"] if d["label"] == "Holes for this pipe group"]
    assert said and "vent" in said[0].split("But no")[0] and "cold water" in said[0].split("But no")[1]
    assert "also in or against the concrete" not in repr(item)                         # a thing nobody measured


# ── the line-up ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _floor_of_holes(rng, n=60, size=1200):
    pts = []
    while len(pts) < n:
        p = (rng.uniform(60, size), rng.uniform(60, size))
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 7 for q in pts):
            pts.append(p)
    return pts


def _proven(res, fl="3"):
    return F._lands_in_sleeves(res["inconsistencies"], "t", fl)


def test_a_dense_floor_of_holes_does_not_prove_a_drawing_laid_in_the_wrong_place():
    """Pipes drawn 20 inches from their holes: with this many holes most have one within a foot, and nothing is proven by it."""
    wrong = right = 0
    for seed in range(12):
        rng = random.Random(seed)
        spots = _floor_of_holes(rng, 220, 330)
        kinds = [rng.choice(("vent", "sanitary")) for _ in spots]
        holes = [hole(x, y, k) for (x, y), k in zip(spots, kinds)]
        pick = rng.sample(range(len(spots)), 30)
        a = rng.uniform(0, 2 * math.pi)
        for off in (0.0, 20.0):
            pipes = [pipe(spots[i][0] + off * math.cos(a) + rng.uniform(-1, 1), spots[i][1] + off * math.sin(a) + rng.uniform(-1, 1), ("vent", "sanitary"), f"V-{i}") for i in pick]
            res = check(pipes, holes)
            if off:
                near = sum(any(math.dist((q["footprint_arch"]["x"], q["footprint_arch"]["y"]), (pt(x), pt(y))) <= pt(12) for x, y in spots) for q in pipes)
                assert near * 2 >= 30                                                 # more than half: what used to count as the proof
                wrong += _proven(res)
            else:
                right += _proven(res)
    assert (right, wrong) == (12, 0)


# ── both directions, at random ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seed", range(40))
def test_random_floors_nothing_missing_is_missed_and_nothing_present_is_listed(seed):
    rng = random.Random(seed)
    cells = [(150 + 200 * i, 150 + 200 * j) for i in range(5) for j in range(5)]
    rng.shuffle(cells)
    pipes, holes, truth = [], [], {}
    for n, (x, y) in enumerate(cells[:rng.randint(3, 16)]):
        kinds = tuple(rng.sample(FOUR + ("storm", "gas"), rng.randint(1, 5)))
        tag = f"P-{n + 1}"
        pipes += group(x, y, kinds, tag)
        gone = {k for k in kinds if rng.random() < 0.3}
        for i, k in enumerate(kinds):
            if k not in gone:
                a, r = rng.uniform(0, 2 * math.pi), rng.uniform(0, 5.5)
                holes.append(hole(x + 6 * i + r * math.cos(a), y + r * math.sin(a), k))
        truth[tag] = gone
    holes += [hole(1900, 100 + 50 * i, k) for i, k in enumerate(HOLE)]                # every kind is drawn somewhere
    rng.shuffle(pipes), rng.shuffle(holes)
    res = check(pipes, holes)
    n = summary(res)["counts"]
    want = sum(len(v) for v in truth.values())
    assert n["matched"] == len(pipes) - want
    assert n["matched"] + n["taken"] + n["set_away_12_to_30"] + n["none_within_30"] == len(pipes)
    items = payload(res)["items"]
    # groups standing together where the sleeve drawing has nothing at all are one place, which names each of them
    areas = [i for i in items if i["kind"] == "no_holes_in_area"]
    named = [t for i in areas for d in i["detail"] if d["label"] == "Which pipe groups" for t in re.findall(r"P-\d+", d["value"])]
    got = {i["tag"]: i for i in items if i not in areas}
    assert len(named) == len(set(named)) and not set(named) & set(got)
    assert set(got) | set(named) == {t for t, g in truth.items() if g}
    kinds_of = {t: {k for p in pipes if p["tag_id"] == t for k in p["group_systems"]} for t in named}
    assert all(truth[t] == kinds_of[t] for t in named)                                # every one of them lacks every hole
    for t, i in got.items():
        text = repr(i["detail"])
        after = text.split("o hole within 12 in for:")[1]
        for k in truth[t]:
            assert X.plan_clash_match.kind_word(k) + " (" in after
        assert after.count("(") == len(truth[t])


# ── one thing, one place; an opening is not a pipe hole; how deep ─────────────────────────────────────────────────────

def opening(x, y, w, h, fl="3"):
    r = hole(x, y, "duct openings", fl=fl)
    p = [[pt(x), pt(y)], [pt(x + w), pt(y)], [pt(x + w), pt(y + h)], [pt(x), pt(y + h)]]
    r.update(kind="opening", printed_text=f"{w}x{h}", printed_size_in=[min(w, h), max(w, h)],
             footprint_arch={"type": "polygon", "polygon": p, "x": pt(x + w / 2), "y": pt(y + h / 2), "size_confirmed": True})
    return r


def test_a_duct_opening_beside_pipe_holes_is_a_place_of_its_own():
    wall = member("shear_wall", 200, 200, 200, 12)
    res = check([], [hole(230, 206, "vent"), hole(260, 206, "vent"), opening(300, 203, 20, 8)], [wall])
    titles = sorted(i["title"] for i in payload(res)["items"])
    assert titles == ["1 duct opening drawn inside a concrete wall", "2 pipe holes (sleeves) drawn inside a concrete wall"]
    ids = [f["flag_id"] for f in res["flags"]]
    assert len(set(ids)) == len(ids) == 2


def test_a_hole_in_a_wall_and_a_beam_is_one_place_and_says_both():
    res = check([], [hole(230, 206, "vent", 6)], [member("shear_wall", 200, 200, 200, 12), member("beam", 226, 100, 8, 200)])
    (item,) = payload(res)["items"]
    (also,) = [d["value"] for d in item["detail"] if d["label"] == "Also"]
    assert "same hole" in also and ("beam" in also) != ("beam" in item["title"])


def test_a_hole_drawn_a_little_into_a_beam_says_how_far_and_stays_a_site_check():
    res = check([], [hole(230, 200 - 1.2, "vent", 6)], [member("beam", 100, 200, 300, 14)])      # reaches 1.8 in into it; the line-up error is 2.7
    (item,) = payload(res)["items"]
    assert item["status"] == "within_tolerance"
    assert item["title"] == "1 pipe hole (sleeve) drawn up to 1.8 in into a concrete beam"
    assert "up to 1.8 in into the beam" in item["per_floor"][0]["text"]


# ── sideways pipes ────────────────────────────────────────────────────────────────────────────────────────────────────

def segments(lines):
    return {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "a_sheet": dict(A3),
            "segments": [list(l) + ["sanitary"] for l in lines], "curves": [], "registration": dict(REG)}


def test_sideways_pipes_are_said_to_be_checked_only_when_there_were_some():
    col = [member("column", 700, 700, 20, 20)]
    none = check([pipe(240, 240)], [], col, [segments([])])
    (cov,) = [c for c in none["coverage"] if c["floor"] == "3"]
    assert not any("horizontal pipe" in c for c in cov["checked"])
    assert any("no sideways pipe could be read on P-103" in c for c in cov["not_checked"])
    some = check([pipe(240, 240)], [], col, [segments([(pt(100), pt(100), pt(400), pt(100))])])
    (cov,) = [c for c in some["coverage"] if c["floor"] == "3"]
    assert any("horizontal pipe" in c for c in cov["checked"])


# ── a hole off to the side is not a missing hole ──────────────────────────────────────────────────────────────────────

def test_a_hole_drawn_off_to_the_side_is_never_called_missing():
    res = check(group(240, 240), [hole(240, 244, "cold water"), hole(246, 244, "sanitary"), hole(252, 244, "vent"), hole(278, 240, "hot water")])
    n = summary(res)["counts"]
    assert (n["matched"], n["set_away_12_to_30"], n["none_within_30"]) == (3, 1, 0)
    (item,) = payload(res)["items"]
    assert item["title"] == "Hole for hot water drawn 20 in from the pipes"
    assert "o hole near" not in repr(item["title"]) and "missing" not in " ".join(item["story"])


def test_one_hole_off_to_the_side_serves_one_pipe():
    res = check([pipe(240, 240, ("vent",), "P-1"), pipe(240, 300, ("vent",), "P-2")], [hole(260, 270, "vent", 4), hole(1500, 1500, "vent")])
    n = summary(res)["counts"]
    assert n["none_within_30"] == 2                                                   # 36 in from both
    res = check([pipe(240, 240, ("vent",), "P-1"), pipe(240, 280, ("vent",), "P-2")], [hole(250, 260, "vent"), hole(1500, 1500, "vent")])
    n = summary(res)["counts"]
    assert (n["set_away_12_to_30"], n["taken"]) == (1, 1)


@pytest.mark.parametrize("seed", range(30))
def test_random_distances_the_title_says_what_is_drawn(seed):
    rng = random.Random(1000 + seed)
    pipes, holes, truth = [], [], {}
    for n in range(rng.randint(2, 9)):
        x, y, kind, tag = 200 + 170 * (n % 3), 200 + 170 * (n // 3), rng.choice(FOUR + ("storm",)), f"P-{n + 1}"
        r, a = rng.choice((rng.uniform(0, 11), rng.uniform(13, 29), rng.uniform(31.5, 45))), rng.uniform(0, 2 * math.pi)
        pipes.append(pipe(x, y, (kind,), tag))
        holes.append(hole(x + r * math.cos(a), y + r * math.sin(a), kind))
        truth[tag] = r
    holes += [hole(1900, 100 + 50 * i, k) for i, k in enumerate(HOLE)]
    got = {i["tag"]: i["title"] for i in payload(check(pipes, holes))["items"]}
    assert set(got) == {t for t, r in truth.items() if r > 12}
    for t, title in got.items():
        assert any(f"drawn {d} in from" in title for d in (int(truth[t]), int(truth[t]) + 1)) == (truth[t] <= 30), (truth[t], title)
        assert ("no hole near" in title) == (truth[t] > 30)


def test_a_label_printed_twice_side_by_side_is_said_once():
    assert X._said_once("Bathroom Bathroom") == "Bathroom" and X._said_once("Living Room") == "Living Room" and X._said_once("Hall") == "Hall"


# ── a toilet's hole is not the riser's hole ───────────────────────────────────────────────────────────────────────────

def _baths(rng, off=0.0, n=20, stand=0.8):
    """Baths with a riser of a drain each, its 6 in hole at the pipe (or 40 in off), and an 8 in toilet hole 9 to 11 in from the pipe."""
    pipes, holes, missing = [], [], set()
    for i in range(n):
        x, y, tag = 200 + 160 * (i % 5), 200 + 160 * (i // 5), f"P-{i + 1}"
        pipes.append(pipe(x + off, y, ("sanitary",), tag))
        if rng.random() < stand:
            holes.append(hole(x + rng.uniform(-1.5, 1.5), y, "sanitary", 6))
        else:
            missing.add(tag)
            holes.append(hole(x + 40, y, "sanitary", 6))
        holes.append(hole(x, y + rng.uniform(9, 11), "sanitary", 8))
    return pipes, holes, missing


@pytest.mark.parametrize("seed", range(10))
def test_a_hole_size_no_pipe_stands_on_is_not_counted_for_a_pipe(seed):
    pipes, holes, missing = _baths(random.Random(seed))
    res = check(pipes, holes)
    assert summary(res)["other_sizes"] == {"sanitary": [8.0]}
    assert summary(res)["counts"]["matched"] == len(pipes) - len(missing)
    pay = payload(res)
    assert {i["tag"] for i in pay["items"]} == missing
    for i in pay["items"]:
        assert any(d["label"] == "Holes not counted" and "8 in" in d["value"] for d in i["detail"])
    assert "Not counted: drain holes of 8 in" in pay["inconsistencies"][0]["note"]


def test_few_holes_of_a_size_or_drawings_that_do_not_line_up_leave_every_hole_counted():
    pipes, holes, _m = _baths(random.Random(1), n=3, stand=0.4)                       # too few to rule out chance
    assert summary(check(pipes, holes))["other_sizes"] == {}
    pipes, holes, _m = _baths(random.Random(1), off=14.0)                             # no pipe stands on any hole
    assert summary(check(pipes, holes))["other_sizes"] == {}
