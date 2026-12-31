"""A SHEET THAT DRAWS SEVERAL PLANS, AS THE PLANS IT DRAWS: each with the title printed under it, its floors and its part of the sheet.

Which bodies of ink stand on the sheet is lib.plan_scale's answer (read_sheet: the one splitter of the app), what a title names is lib.plan_sleeve_titles', and
a page that shows one plan alone is lib.plan_sheet_roles.MaskedPage. What is added here is which title belongs to which plan where that is not in the text of
the file (a title lettered in strokes) or where two plans run into each other in one body of ink.

THE PROOF. Every plan-sized body of the sheet has one title of its own, all of them under their plans or all of them over them, never both ways at once. A
title is a line that names floors and has its scale printed under it, or stands clear of every drawing and is a plan's title and nothing else. A title read
from strokes counts when the sheet's own title names its floors too. A sheet that does not pass has no pieces, and says why."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

log = logging.getLogger(__name__)

Box = Tuple[float, float, float, float]

#: a drawing at least this much of the largest one's width and height is a plan, not a detail, a table or a key plan (plan_sheet_roles._PLAN_SIZE)
PLAN_SIZE = 0.5
#: how far from its plan a title may stand, as a share of the plan's height, and how far left of it one may begin, as a share of its width
AWAY, ASIDE = 0.6, 0.15
#: how far a line of a title or a scale reaches into the body it is drawn against (points)
INTO_PT = 12.0
#: titles of plans that run into each other stand at least this far apart up the sheet (points)
APART_PT = 100.0
_SCALE = re.compile(r"\bSCALE\b")
NOT_TOLD = "it draws several plans on one sheet, and the titles on it do not tell which is which floor's"
_ONE = re.compile(r"\b[IL](?=ST\b)")


class Title(NamedTuple):
    text: str
    floors: Tuple[str, ...]
    box: Box
    scaled: bool                 # its scale is printed under it


class Piece(NamedTuple):
    title: str
    floors: Tuple[str, ...]
    box: Box                     # the plan's part of the sheet
    others: Tuple[Box, ...]      # the other drawings'


def _floors(text: str) -> Tuple[str, ...]:
    from lib import plan_sleeve_ducts as DU
    if not DU._titled_plan(str(text).upper()):
        return ()
    return tuple(DU._floors_said(text))


def _read_floors(text: str) -> Tuple[str, Tuple[str, ...]]:
    """A lettered line as a title, with the floors it names: a sheet's bubble (its number, its letter) may stand before it on the line."""
    words = _ONE.sub("1", text).split()
    for i in range(min(len(words), 4)):
        if all(len(w) <= 2 for w in words[:i]):
            fs = _floors(" ".join(words[i:]))
            if fs:
                return " ".join(words[i:]), fs
    return text, ()


def _printed(page) -> List[Title]:
    """The titles in the text of the file: every line over a scale, whatever it names, and every other line that is a plan's title."""
    from lib import plan_scale as SC, plan_sleeve_ducts as DU
    out = [Title(n.title, _floors(n.title), tuple(n.title_bbox), True) for n in SC.find_scale_notes(list(page.directed_word_boxes)) if n.title and n.title_bbox]
    for ln in SC.text_lines(page.directed_word_boxes):
        t, b = str(ln["text"]).strip(), tuple(ln["bbox"])
        if len(t) <= 90 and re.search(r"\bPLANS?\b", t.upper()) and _floors(t) and not any(_meet(b, o.box) for o in out):
            out.append(Title(t, _floors(t), b, False))
    return out


def _heaps(boxes: Sequence[Box]) -> List[List[int]]:
    """Letters that stand together: within a wide letter's width across, and under one another as the lines of a title do."""
    from scipy import ndimage
    if not boxes:
        return []
    x0, y0 = min(b[0] for b in boxes) - 12.0, min(b[1] for b in boxes) - 12.0
    grid = np.zeros((int((max(b[3] for b in boxes) - y0) / 3) + 5, int((max(b[2] for b in boxes) - x0) / 3) + 5), bool)
    at = [(int((b[1] - y0) / 3), int((b[3] - y0) / 3) + 1, int((b[0] - x0) / 3), int((b[2] - x0) / 3) + 1) for b in boxes]
    for r0, r1, c0, c1 in at:
        grid[r0:r1, c0:c1] = True
    lab, _n = ndimage.label(ndimage.binary_dilation(grid, np.ones((3, 7), bool)), np.ones((3, 3), bool))
    by: Dict[int, List[int]] = {}
    for i, (r0, _r1, c0, _c1) in enumerate(at):
        by.setdefault(int(lab[r0, c0]), []).append(i)
    return list(by.values())


def _lettered(ink, windows: Sequence[Box]) -> List[Title]:
    """The titles drawn as strokes inside the `windows`: a line that names floors with a line that says SCALE under it."""
    from lib import plan_duct_marks as D, plan_stroke_text as T
    out: List[Title] = []
    for polys in ink.letters.values():
        boxed = [(b, p) for p in polys for b in [T.box([p])] if max(b[2] - b[0], b[3] - b[1]) <= 40.0 and any(w[0] <= b[0] and b[2] <= w[2] and w[1] <= b[1] and b[3] <= w[3] for w in windows)]
        for heap in _heaps([b for b, _p in boxed]):
            if not 12 <= len(heap) <= 250:                               # (a title and its scale: more is a column of notes)
                continue
            lines = D._read_heap([boxed[i][1] for i in heap], "ltr", True)
            for q in lines:
                (text, fs), b = _read_floors(q["text"]), q["box"]
                h = b[3] - b[1]
                if fs and any(_SCALE.search(r["text"]) and 0 <= r["box"][1] - b[3] + 0.5 * h <= 3.0 * h and min(r["box"][2], b[2]) > max(r["box"][0], b[0]) for r in lines):
                    out.append(Title(text, fs, tuple(b), True))
    return out


def _meet(a: Box, b: Box) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _large(boxes: Sequence[Box]) -> List[Box]:
    if not boxes:
        return []
    w, h = max(((b[2] - b[0], b[3] - b[1]) for b in boxes), key=lambda s: s[0] * s[1])
    return [b for b in boxes if b[2] - b[0] >= PLAN_SIZE * w and b[3] - b[1] >= PLAN_SIZE * h]


def _cut(b: Box, titles: Sequence[Title], under: bool) -> Optional[List[Box]]:
    """One body of ink cut at the titles with a scale that stand inside it, across the sheet; None when they stand beside each other."""
    inside = sorted((t for t in titles if t.scaled and b[0] - ASIDE * (b[2] - b[0]) <= t.box[0] <= b[2] and b[1] + INTO_PT < t.box[1] and t.box[3] < b[3] + INTO_PT), key=lambda t: t.box[1])
    if any(q.box[1] - p.box[1] < APART_PT for p, q in zip(inside, inside[1:])):
        return None
    ys = [b[1]] + [t.box[3] if under else t.box[1] for t in inside] + [b[3]]
    return [(b[0], y0, b[2], y1) for y0, y1 in zip(ys, ys[1:]) if y1 - y0 > INTO_PT]


def _matched(bodies: Sequence[Box], titles: Sequence[Title], under: bool) -> Tuple[Optional[List[Tuple[Box, Title]]], Sequence[Box]]:
    """Each plan-sized body with the one title that stands under it (or over it), or None when one has none."""
    cut: List[Box] = []
    for b in bodies:
        got = _cut(b, titles, under)
        if got is None:
            return None, ()
        cut += got
    large = _large(cut)
    of: Dict[int, List[Tuple[float, Title]]] = {i: [] for i in range(len(large))}
    for t in titles:
        q, near = t.box, []
        for i, b in enumerate(large):
            gap = q[1] - b[3] if under else b[1] - q[3]
            side = max(b[0] - q[0], q[0] - b[2], 0.0)                    # a title may begin left of its plan
            if q[0] < b[2] and side <= ASIDE * (b[2] - b[0]) and -(q[3] - q[1]) - INTO_PT <= gap <= AWAY * (b[3] - b[1]):
                near.append((abs(gap) + side, i))
        if near:
            off, i = min(near)
            of[i].append((off, t))
    out: List[Tuple[Box, Title]] = []
    for i, b in enumerate(large):
        mine = [x for x in of[i] if x[1].scaled] or of[i]
        if not mine or len({t.floors for _o, t in mine if t.floors}) > 1:
            return None, large
        out.append((b, min(mine, key=lambda x: x[0])[1]))
    return out, large


def pieces(page, ink=None, sheet_floors: Sequence[str] = ()) -> Tuple[List[Piece], Optional[str]]:
    """([each plan of the sheet], None), or ([], why) for a sheet with two or more plans whose titles do not tell them apart. ([], None): it draws one plan.
    `ink`: the sheet's strokes (lib.plan_duct_marks._Page) or what reads them, for titles that are lettered; `sheet_floors`: what the sheet's own title names."""
    from lib import plan_scale as SC, plan_sheet_roles as R
    bodies = [tuple(map(float, v.drawing_bbox)) for v in SC.read_sheet(page).viewports if not str(v.refusal or "").startswith("no drawing found")]
    titles = _printed(page)
    got = _told(bodies, titles)
    if got is None:
        if len(_large(bodies)) < 2:
            two = any(len({t.floors for t in titles if t.scaled and t.floors and _meet(t.box, b)}) > 1 for b in bodies)
            return [], NOT_TOLD if two else None
        if ink is not None and sheet_floors:
            ink, top = ink() if callable(ink) else ink, _large(bodies)
            read = [t for t in _lettered(ink, [(b[0] - ASIDE * (b[2] - b[0]), b[1] - 0.4 * (b[3] - b[1]), b[2], b[3] + 0.4 * (b[3] - b[1])) for b in top]) if set(t.floors) <= set(sheet_floors)]
            got = _told(bodies, titles + read) if read else None
    if got is None:
        return [], NOT_TOLD
    found, large = got
    if len(large) < 2:
        return [], None
    out = [Piece(t.text, t.floors, b, tuple(o for o in large if o is not b)) for b, t in found if t.floors]
    if any(R.several_plans(p.title) for p in out):
        return [], "one title on it stands for several plans"
    return (out, None) if out else ([], "no plan on it has a title that names a floor")


def _told(bodies, titles):
    """The one way round in which every plan has its title: under the plans, or over them. None when neither holds, or both."""
    ways = [(m, large) for under in (True, False) for m, large in [_matched(bodies, titles, under)] if m]
    return ways[0] if len(ways) == 1 else None


# ── a sheet that is laid whole on one floor ────────────────────────────────
#
# A step that lays a sheet WHOLE on one floor puts what the sheet's second plan draws on that floor too. Such a step asks here first.

#: what is said of a sheet, after its number
UNSURE = "may draw the plans of more than one floor, and the app could not tell for certain"
_COUNT = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def drawn_apart(n: int, what: str = "their holes") -> str:
    return f"draws the plans of {_COUNT.get(n, n)} floors, and the app can't yet tell {what} apart"


_NTH = re.compile(r"\b(\d{1,2})(?:ST|ND|RD|TH)\b")


def named(title: Any) -> Tuple[str, ...]:
    """Every floor a sheet's title may name: those of the title read whole, name by name, and by its bare numbers (FIRST AND SECOND FLOOR PLANS, 4TH FLOOR & ROOF
    PLAN). It is a reason to look for a second plan, and says of none which floor it is."""
    from lib import plan_sleeve_titles as N
    t = N._plain(title)
    for word, n in N._ONE.items():
        t = re.sub(rf"\b{word}\b", N._nth(n), t)
    return tuple(sorted({*N.floors_said(title), *(N.floors_in(title) or ()), *(m.group(1).lstrip("0") for m in _NTH.finditer(t))}))


def look(open_page, title: Any, trade: bool, what: str) -> Optional[Dict[str, Any]]:
    """`of_several_floors` of a sheet still to be opened. A sheet that could not be looked at for it is laid on no floor either."""
    from lib import plan_duct_marks as D
    try:
        pg = open_page()
        return of_several_floors(pg, title, lambda: D._Page(pg), trade, what)
    except Exception:
        log.exception("whether a sheet draws the plans of several floors could not be told")
        return {"why": UNSURE, "pieces": [], "floors": []}


#: lines of one drawing that run on past the title of another: a plan that stands beside it. A lot line or a section line may run through two plans under each other
RUN_ON, RUN_ON_LINES = 60.0, 12


def _small_beside(page, bodies: Sequence[Box], titles: Sequence[Title]) -> bool:
    """Whether the sheet draws one large plan with smaller ones beside it, all in one body of ink (a roof, and its bulkheads in the corner of the sheet): the
    large plan's lines run on past the titles of the others. Plans that stand under each other have only paper at the height of a title."""
    if len(_large(bodies)) != 1:
        return False
    b = _large(bodies)[0]
    inside = [t.box for t in titles if t.scaled and t.floors and b[0] - ASIDE * (b[2] - b[0]) <= t.box[0] <= b[2] and b[1] + INTO_PT < t.box[1] and t.box[3] < b[3] + INTO_PT]
    lines = [(p, q) for d in page.drawings for it in d.get("items") or () if it[0] == "l" for p, q in [(it[1], it[2])] if abs(p[1] - q[1]) > 2 * RUN_ON and abs(p[1] - q[1]) < 0.9 * page.height]
    past = lambda t: sum(min(p[1], q[1]) < t[1] - RUN_ON and max(p[1], q[1]) > t[3] + RUN_ON and b[0] <= min(p[0], q[0]) and max(p[0], q[0]) <= b[2] for p, q in lines)
    return any(past(t) >= RUN_ON_LINES for t in inside)


def of_several_floors(page, title: Any, ink=None, trade: bool = True, what: str = "their holes") -> Optional[Dict[str, Any]]:
    """{"why", "pieces", "floors"} of a sheet that draws, or may draw, the plans of several floors, and None for one that draws one plan: that of a floor, or one plan for
    all the floors its title names, whatever stands beside it (a detail, a riser diagram, a key plan). `pieces`: the plans, each with its title, its floors
    and its part of the sheet; [] when they cannot be told apart. `trade`: a sheet of pipes or ducts, on which a small plan of another floor counts too; an
    architect's sheet is laid by its largest plan."""
    from lib import plan_scale as SC
    from lib.plan_stacks import below_slab_title
    own = named(title)
    printed = _printed(page)
    bodies = lambda: [tuple(map(float, v.drawing_bbox)) for v in SC.read_sheet(page).viewports if not str(v.refusal or "").startswith("no drawing found")]
    if below_slab_title(title) or any(t.scaled and below_slab_title(t.text) for t in printed):
        # what runs under the slab and the floor on it are two plans, though one floor is named for both
        found = [t for t in printed if t.scaled and (t.floors or below_slab_title(t.text))]
        if len({bool(below_slab_title(t.text)) for t in found}) > 1 or len(_large(bodies())) > 1 and len(found) != 1:
            return {"why": UNSURE, "pieces": [], "floors": sorted(set(own).union(*(t.floors for t in found)))}
    titles = [t for t in printed if t.floors]
    sets = {frozenset(t.floors) for t in titles}
    unsure = {"why": UNSURE, "pieces": [], "floors": sorted(set(own).union(*sets))}
    if len(set(own).union(*sets)) < 2:
        return None                                  # (nothing on it speaks of a second floor)
    got, why = pieces(page, ink, own)
    of = {frozenset(q.floors) for q in got}
    if not trade and len(own) == 1 and sum(t.scaled and t.floors == own for t in titles) == 1 and _small_beside(page, bodies(), titles):
        return None                                  # the sheet is named for its large plan, and what is laid on it lies on that one
    if len(of) > 1:
        return {"why": drawn_apart(len(frozenset().union(*of)) if all(len(f) == 1 for f in of) else len(of), what if trade else "them"), "floors": sorted(frozenset().union(*of)),
                "pieces": [{"title": q.title, "floors": list(q.floors), "box": [round(float(v), 1) for v in q.box]} for q in got]}
    if len(got) > 1 and frozenset().union(*of) != frozenset(own):
        return unsure                                # two plans under one floor's title, on a sheet named for other floors too
    if why and not (own and sets == {frozenset(own)}):
        return unsure
    if trade and not got and len({frozenset(t.floors) for t in titles if t.scaled}) > 1:
        return unsure
    return None


def of_sheet(sheet: Any, why: Any) -> str:
    return f"{f'sheet {sheet}' if sheet else 'this sheet'} {why or UNSURE}"


# A reading that lacks one of these words still says the truth: that the sheet may draw several plans is why the row, or the sheet, is marked at all.

def given(several: Any) -> Dict[str, Any]:
    """`of_several_floors` of a sheet as a reading holds it, whichever of its fields are there: {"why", "pieces", "floors"}."""
    d = several if isinstance(several, dict) else {}
    return {"why": str(d.get("why") or UNSURE), "floors": [str(f) for f in d.get("floors") or () if f],
            "pieces": [q for q in d.get("pieces") or () if q.get("floors") and len(q.get("box") or ()) == 4]}


def apart_of(row: dict) -> Optional[Dict[str, Any]]:
    """What a stored row of pipes says of its sheet when that sheet, or the architect's plan it lies on, draws several plans: {"sheet", "why" (after the name of the
    row's OWN sheet), "floors", "said" (the whole reason)}. None of a row that is laid as every other one."""
    d, own = row.get("drawn_apart"), str(row.get("plumbing_sheet") or "")
    if d is None or d is False:
        return None                                  # (the mark counts, with or without a word in it)
    got, sheet = given(d), str((d.get("sheet") if isinstance(d, dict) else None) or own)
    own = own or sheet
    return {"sheet": sheet, "floors": got["floors"], "why": got["why"] if sheet == own else f"lies on sheet {sheet}, which {got['why']}",
            "said": str(row.get("placement_refused") or of_sheet(sheet, got["why"]))}


_OF_A_SHEET = re.compile(r"\bsheet (\S+) ((?:draws the plans of|may draw the plans of) .*)$", re.S)


def told(why: Any) -> Optional[str]:
    """What a refusal says of a sheet that draws, or may draw, several plans, with the sheet's number as it is spoken; None of any other refusal."""
    m = _OF_A_SHEET.search(str(why or ""))
    return f"sheet {re.sub(r'[.]00$', '', m.group(1))} {m.group(2)}" if m else None


def after_its_name(sheet: Any, why: Any) -> str:
    """The same reason behind the name of its own sheet: "P-200.00 was not used: it draws the plans of two floors"."""
    lead = f"sheet {sheet} "
    return "it " + str(why)[len(lead):] if str(why).startswith(lead) else str(why or "it could not be used")


__all__ = ["Piece", "pieces", "of_several_floors", "look", "named", "of_sheet", "given", "apart_of", "told", "after_its_name"]
