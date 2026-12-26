"""THE ONE GATE every door number passes last (lib.plan_door_ledger), on random office floors in all five layer situations:
no confirmed number differs from what is drawn, no "at least" is above it, no door is on two lines, none is silent, and the
page does not say two things of one mark. Synthetic drawings only.
Run alone: python -m pytest tests/test_random_office_floors_pass_the_door_gate.py"""
import math
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import Read  # noqa: E402
from office_plan import MODES, plan  # noqa: E402

#: the seeds a run draws; more are drawn by hand (see the docstring of `wrongs`)
SEEDS = (*range(12), 23, 84)


def _line_of(d):
    """The line a drawn door may be counted on: its mark's, or its width's."""
    if d["mark"]:
        return "mark", d["mark"]
    return ("width", 2 if d["kind"] == "pair" else 1, d["w"]) if d["kind"] in ("single", "pair") else None


def _row_of(what):
    m = re.search(r'by width (pair of )?(\d+)" doors', what)
    if m:
        return "width", 2 if m.group(1) else 1, int(m.group(2))
    m = re.match(r"(?:Type )?(\S+) door\b", what)
    return ("mark", m.group(1)) if m else None


def wrongs(s, got):
    """[what is wrong with the page], [] when it keeps the promise."""
    out, drawn = [], len(s.truth)
    want = Counter(k for d in s.truth if (k := _line_of(d)))
    also = Counter(("width", 1, d["w"]) for d in s.truth if d["mark"] and s.says_as == "mark over width")
    rows = {}
    for r in got.page.rows:
        if "indow" in r.what or "liding" in r.what or not (k := _row_of(r.what)):
            continue
        rows[k] = r.qty
        if r.minimum or not r.checked:
            if r.qty > want[k] + also[k]:
                out.append(("at least is above what is drawn", k, r.qty, want[k]))
        elif r.qty != want[k] and r.qty != also[k]:
            out.append(("confirmed and wrong", k, r.qty, want[k]))
    for line in dict.fromkeys(got.left):
        m = re.match(r"(\S+): at least (\d+)\.", line)
        if m:
            k = ("mark", m.group(1))
            rows.setdefault(k, int(m.group(2)))
            if int(m.group(2)) > want[k]:
                out.append(("at least is above what is drawn", k, int(m.group(2)), want[k]))
        # one mark, one story
        m = re.match(r"(.+?)(?: (?:is|are) in the door schedule, but no|: drawn on the plans but not in the door schedule)", line)
        if m and any(rows.get(("mark", w)) for w in re.split(r"[, ]+", m.group(1))):
            out.append(("counted and said not to be there", line))
    named = sum(int(m.group(1)) for x in got.left
                if (m := re.match(r"(\d+) (?:doors?|drawings? on the door layer) (?:has|have) no tag and", x)))
    if sum(rows.values()) + named > drawn:
        out.append(("said twice", sum(rows.values()), named, drawn))
    # every drawn door has its place on some line, or its line's number is whole
    places = [b for i in got.items for b in i.get("places") or []] + [
        b for r in got.rows if (b := (r.get("payload") or {}).get("symbol_bbox"))]
    by_hand = {m.group(1) for x in got.left if (m := re.match(r"(\S+) on .*: the plan shows \d+ tags? (?:but|that)", x))}
    by_hand |= {h["subject"] for h in got.health if h["kind"] == "schedule_tag_not_proven" and "no plan prints it" not in h["detail"]}
    whole_sheet = any("were not counted here" in x for x in got.left)
    slid = sum(i["count"] for i in got.items if i.get("class") == "sliding" and i["counted"])
    whole_slid = slid == sum(d["kind"] == "sliding" for d in s.truth)
    for d in s.truth:
        k = _line_of(d)
        if d["kind"] == "sliding" and whole_slid:
            continue
        if whole_sheet or d["kind"] == "pocket" or k and (rows.get(k, 0) >= want[k] or k[1] in by_hand):
            continue
        reach = (0.75 * d["w"] + 14) * s.ppi
        if not any(math.hypot(max(b[0] - d["at"][0], 0, d["at"][0] - b[-2]), max(b[1] - d["at"][1], 0, d["at"][1] - b[-1])) <= reach
                   for b in places):
            out.append(("nothing said of a door", d))
    from lib import plan_width_questions as pwq
    if len(pwq.questions("p", got.items)) > 3:
        out.append(("more than three questions",))
    return out


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("seed", SEEDS)
def test_no_confirmed_door_number_differs_from_what_is_drawn(mode, seed, tmp_path):
    s, lists = plan(mode, seed)
    got = Read(s.read(tmp_path), lists)
    assert not (bad := wrongs(s, got)), (mode, seed, s.says_as, bad, got.order, got.at_least_widths, got.left)
