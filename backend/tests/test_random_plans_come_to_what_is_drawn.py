"""THE PROMISE, on random plans whose doors are known: what the "Takeoff" page and the export confirm is what is
drawn, nothing drawn is left out without a word, and nothing is said twice. In all three layer situations.
Synthetic drawings only.
Run alone: python -m pytest tests/test_random_plans_come_to_what_is_drawn.py"""
import random
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("fitz")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402

TYPES = {"D1": "3'-0\"", "D2": "2'-8\"", "D3": "2'-6\""}
SAID = {"D1": 36, "D2": 32, "D3": 30}
WIDTHS = (24, 28, 30, 32, 36)


class Truth:
    """`counted`: {line of the page: doors}; `named`: doors that must be said not to be in the count; `tagged`: {mark:
    its tags}; `no_door` and `unread`: the tags that must be said to stand at no door, or at one that is not read."""

    def __init__(self):
        self.counted, self.tagged, self.no_door, self.unread = Counter(), Counter(), Counter(), Counter()
        self.apart = Counter()                              # of `tagged`, those with nothing drawn near them at all
        self.named = 0
        self.left_out = []                                  # (leaves, one leaf's inches) of the named doors of one width


def _width_tag(s, t, w):
    """A width in a door tag is a tag where tags have a layer, else the width printed at the door."""
    t.counted[f'Door tags by width {w}" doors' if s.mode == "ncs" else f'Doors with no tag, by width {w}" doors'] += 1


def _open(t, n=1, size=None):
    t.named += n
    t.left_out += [size] if size else []


def _may_be_short(t, line):
    """A door left out may be as wide as the line's: its number is then "at least"."""
    m = re.search(r'by width (pair of )?(\d+)" doors', line)
    return bool(m) and any(n == (2 if m.group(1) else 1) and -1.5 <= int(m.group(2)) - w <= 3 for n, w in t.left_out)


def _single(s, t, r):
    w, how = r.choice(WIDTHS), r.choice(("text", "text", "mark", "mark", "mark", "width tag", "nothing"))
    hand = r.choice((1, -1))
    if how == "text":
        s.door(w, f'{w}"', hand=hand)
        t.counted[f'Doors with no tag, by width {w}" doors'] += 1
    elif how == "mark":
        mark = r.choice(sorted(TYPES))
        s.door(SAID[mark], tag=mark, hand=hand)
        t.tagged[mark] += 1
    elif how == "width tag":
        s.door(w, tag=f'{w}"', hand=hand)
        _width_tag(s, t, w)
    else:
        s.door(w, hand=hand)
        _open(t, size=(1, w))


def _two_in_a_wall(s, t, r):
    """Two doors side by side in one wall, any hands, a post or a stretch of wall between them."""
    w, post = r.choice((28, 30, 32, 36)), r.choice((4, 6, 12, 36))
    s.wall(-20, 0)
    s.wall(w, w + post)
    s.wall(2 * w + post, 2 * w + post + 20)
    for x in (0, w + post):
        s.door(w, f'{w}"', hand=r.choice((1, -1)), x=x, walls=False)
    t.counted[f'Doors with no tag, by width {w}" doors'] += 2


def _pair(s, t, r):
    w = r.choice((18, 24))
    s.pair(w, f'(2){w}"')
    t.counted[f'Doors with no tag, by width pair of {w}" doors'] += 1


def _odd_pair(s, t, r):
    s.pair(32, other=r.choice((None, 18)), egress=True) if r.random() < 0.5 else s.pair(36, other=18)
    _open(t)


def _folding(s, t, r):
    s.folding(r.choice((36, 48)))
    _open(t)


def _sliding(s, t, r):
    w = r.choice((30, 32, 36))
    if s.mode == "ncs" and r.random() < 0.5:
        s.sliding(w, r.choice((1.0, 4.0)), tags=(f'{w}"', f'{w}"'))
        t.counted[f'Sliding door, two {w}" panels'] += 1
        return
    s.sliding(w, r.choice((1.0, 4.0)), text=f'{w}"' if r.random() < 0.5 else None)
    _open(t)


def _threshold(s, t, r):
    s.door(36, '36"')
    s.leaf((0, r.choice((-4.0, -3.5, -2.5))), 0, 36, 1)
    t.counted['Doors with no tag, by width 36" doors'] += 1


def _line_door(s, t, r):
    """A leaf drawn as one line, with its swing: a door the reader cannot measure."""
    if r.random() < 0.5:
        mark = r.choice(sorted(TYPES))
        s.line_door(SAID[mark], tag=mark)
        t.tagged[mark] += 1
        t.unread[mark] += 1
    else:
        w = r.choice(WIDTHS)
        s.line_door(w)
        _open(t, size=(1, w))


def _gate(s, t, r):
    s.line((0, 0), (0, 36), "none")
    s.arc((0, 0), 36, 0, 90, "none")
    _open(t)


def _loose_mark(s, t, r):
    mark = r.choice(sorted(TYPES))
    s.oval(0, 0, mark)
    t.tagged[mark] += 1
    t.no_door[mark] += 1
    t.apart[mark] += 1


def _loose_width(s, t, r):
    if s.mode == "ncs":
        s.oval(0, 0, '34"')
        t.no_door['34"'] += 1


def _across_a_wall(s, t, r):
    """A door that prints its width, and the mark of the next room, nearer than its own door is."""
    s.door(36, '36"')
    s.wall(-20, 60, 38, 43)
    s.oval(20, 58, "D2")
    t.counted['Doors with no tag, by width 36" doors'] += 1
    t.tagged["D2"] += 1
    t.no_door["D2"] += 1


KINDS = (_single, _single, _single, _single, _two_in_a_wall, _pair, _odd_pair, _folding, _sliding, _threshold,
         _line_door, _gate, _loose_mark, _loose_width, _across_a_wall)


def _plan(mode, seed):
    r = random.Random(seed)
    s, t = Sheet(mode), Truth()
    cells = [(230 + 330 * i, 190 + 310 * j) for i in range(6) for j in range(5)]
    r.shuffle(cells)
    for _ in range(3):                                     # some of its doors are always of the ordinary kind
        s.cell(*cells.pop(), r.choice((0, 90, 180, 270))).door(36, '36"')
        t.counted['Doors with no tag, by width 36" doors'] += 1
    for mark in TYPES:
        s.cell(*cells.pop(), r.choice((0, 90, 180, 270))).door(SAID[mark], tag=mark)
        t.tagged[mark] += 1
    for _ in range(r.randint(4, 14)):
        r.choice(KINDS)(s.cell(*cells.pop(), r.choice((0, 90, 180, 270))), t, r)
    return s, t


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("seed", range(40))
def test_the_page_and_the_export_say_what_is_drawn(mode, seed, tmp_path):
    s, t = _plan(mode, seed)
    got = Read(s.read(tmp_path), [schedule(TYPES)])
    about = (mode, seed, got.order, got.left)

    # the marks: confirmed, or "At least" when a tag of their schedule stands apart from every door (a door with no tag is
    # named on a line of its own, and takes no mark's number away)
    least = {m.group(1): int(m.group(2)) for ln in got.takeoff.refused if ln.scope == "Floor"
             and (m := re.match(r"(\S+): at least (\d+)\. ", ln.reason))}
    want, lowered = dict(t.counted), {}
    if mode == "ncs" and t.apart:
        # the mark whose own place is not settled has the line that says so: "at least", with its number, and never a refusal too
        own = {f"{m} door": n for m, n in (t.tagged - t.no_door).items() if m not in least}
        assert set(own) <= {f"{m} door" for m in t.no_door}, about
        least.update({k.split()[0]: got.at_least_widths[k] for k in own if k in got.at_least_widths})
        assert least == dict(t.tagged - t.no_door), about      # (a tag that stands at no door proves none)
        want.update(own)
        lowered = own
    else:
        assert not least, about
        want.update({f"{m} door": n for m, n in t.tagged.items()})
        # a row with a tag that stands at no door is "at least" the doors its other tags have (lib.plan_door_ledger)
        lowered = {f"{m} door": t.tagged[m] - n for m, n in t.no_door.items() if m in t.tagged}
    short = {**{k: n for k, n in want.items() if _may_be_short(t, k)}, **lowered}
    assert got.at_least_widths == short, about
    assert got.order == {k: n for k, n in want.items() if k not in short}, about

    # nothing silent, nothing twice: the doors said not to be counted are the doors left
    assert got.named == t.named, (t.named, about)
    swing = [x for x in got.left if re.match(r"\d+ (?:doors?|drawings?) .*(?:no tag and|at no wall opening)", x)]
    assert all("sheet A-101.00" in x and "of the sheet" in x for x in swing), about

    # the tags with no door, and those whose door is not read, each said for what it is
    def tags(words):
        n = Counter()                                       # a mark may have a line for each of two reasons
        for x in got.left + got.check:
            if (m := re.match(r"(\S+) \((\d+)\): (.*)", x)) and re.match(words, m.group(3)):
                n[m.group(1)] += int(m.group(2))
        return n
    assert tags(r"no doors? could be read") == t.no_door, about
    assert tags(r"the doors? drawn at th\S+ marks? could not be read") == t.unread, about

    # the export's lines are the page's
    export = Counter()
    for ln in got.takeoff.lines:
        if ln.scope == "Floor":
            export[ln.item] += ln.qty
    assert sum(export.values()) == got.confirmed + sum(short.values()), about

    # at most three questions a set
    from lib import plan_width_questions as pwq
    assert len(pwq.questions("p", got.items)) <= 3, about
