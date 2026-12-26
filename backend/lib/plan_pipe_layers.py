"""THE PIPES OF A PLUMBING SHEET, WHATEVER THE OFFICE CALLS THEIR LAYERS.

lib.plan_stacks knows a pipe by the name of its layer, in the two usual ways ("P-PIPE-SSWR", the national standard's "P-SANR-PIPE"), and takes every layer
of a bound reference file ("X-FLOOR|A-WALL") for background. Two habits fall through: the pipe work itself is kept in a file that is bound into the sheet
("PB-FLOOR|P-SANR-PIPE"), and an office writes short names ("P-SAN", "P-CW").

Such a layer is given its usual name only when the page shows that it is this sheet's own pipe work:
  - the sheet draws no pipe on any layer the reader knows already (else a bound one is a note, a legend or another plan under it);
  - ONE bound file holds the pipes, and it holds no building and no structure: a background brings those;
  - they are not drawn pale, the way a background is;
  - they are a plan's pipes: drawn all over the sheet, circles of a pipe's size among them. A few samples in a note do neither.
What looks like pipe layers and is not proven so is named (`unread`), so that nobody is told the sheet has no pipes. Pure: drawings in, names out."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a layer of a bound file: "FILE|LAYER", or "FILE$0$LAYER" when it was bound for good
_BOUND = re.compile(r"^(?P<file>.+?)(?:\||\$\d+\$)(?P<layer>[^|$]+)$")
#: a short office name -> the usual one. The whole name, nothing more: "P-SAN-TEXT" is lettering
_SHORT = tuple((re.compile(rf"^P-(?:{a})(?:-PIPE)?$", re.I), b) for a, b in (
    ("SAN|SANITARY|WASTE|SOIL|SW", "P-SANR-PIPE"), ("VENT|VTR", "P-SANR-VENT"), ("CW|DCW|COLD", "P-DOMW-CPIP"), ("HW|DHW|HOT", "P-DOMW-HPIP"),
    ("HWR|DHWR|HWC", "P-DOMW-RPIP"), ("ST|STORM|STM|RWL", "P-STRM-PIPE"), ("GAS|NG", "P-NGAS-PIPE")))
#: the disciplines a background brings
_BUILDING = re.compile(r"^(?:A|S|I|C|L)-", re.I)
_NOTES = re.compile(r"NOTE|LEGEND|DETAIL|SCHEDULE|TITLE|RISER", re.I)
#: lighter than this (0 black to 255 white) and without colour is how a background is drawn
PALE = 110.0
#: a plan's pipes are spread over this share of the sheet both ways, and at least this many of them are circles
OVER_SHARE, CIRCLES_LEAST = 0.15, 2


def usual_name(layer: str) -> Optional[str]:
    """The usual name of a pipe layer (a bound file's name already taken off), None when it is no pipe layer."""
    from lib.plan_stacks import PIPE_LAYER
    if PIPE_LAYER.search(layer):
        return layer
    return next((b for rx, b in _SHORT if rx.search(layer)), None)


def _pale(ds: Sequence[dict]) -> bool:
    """Whether most of these strokes are drawn in a light grey."""
    n = sum(1 for d in ds if d.get("colour") and max(d["colour"]) - min(d["colour"]) < 30 and sum(d["colour"][:3]) / 3.0 >= PALE)
    return n > 0.5 * len(ds)


def _a_plan(ds: Sequence[dict], width: float, height: float, habit: bool) -> bool:
    from lib import plan_stacks as SK
    n = len(SK.pipe_rounds([dict(a, layer="") for d in ds for a in SK.arcs_of(d)]))
    if habit:                                                        # the office's way of naming is proven on another plan of the set
        return n > 0
    xs, ys = [v for d in ds for v in (d["rect"][0], d["rect"][2])], [v for d in ds for v in (d["rect"][1], d["rect"][3])]
    if not xs or max(xs) - min(xs) < OVER_SHARE * width or max(ys) - min(ys) < OVER_SHARE * height:
        return False
    return n >= CIRCLES_LEAST


def names(page, habits: Sequence[str] = ()) -> Tuple[Dict[str, str], List[str]]:
    """({the layer as drawn: the name to read it by}, [the pipe layers that are not proven to be this sheet's own]). `habits`: the ways of naming
    ("bound", "short") that other plumbing plans of the set prove; a roof with three pipes in a corner then needs no more than that."""
    from lib import plan_stacks as SK
    by: Dict[str, List[dict]] = defaultdict(list)
    for d in page.drawings:
        by[str(d.get("layer") or "")].append(d)
    if any(SK.is_own_layer(l) and "$" not in l and SK.PIPE_LAYER.search(l) for l in by):
        return {}, []
    files: Dict[str, Dict[str, str]] = defaultdict(dict)             # file ("" the sheet itself) -> its pipe layers and their usual names
    for l in by:
        m = _BOUND.match(l)
        if not m and not SK.is_own_layer(l):
            continue
        got = usual_name(m["layer"] if m else l)
        if got:
            files[m["file"] if m else ""][l] = got
    if not files:
        return {}, []
    seen = sorted(l for f in files.values() for l in f)
    file = "" if "" in files else next(iter(files))
    mine = files[file]
    ds = [d for l in mine for d in by[l]]
    layers_of = [(_BOUND.match(l)["layer"], l) for l in by if _BOUND.match(l) and _BOUND.match(l)["file"] == file] if file else []
    if file and (len(files) > 1 or _NOTES.search(file) or any(_BUILDING.match(t) for t, _l in layers_of)) or _pale(ds) \
            or not _a_plan(ds, page.width, page.height, ("bound" if file else "short") in habits):
        return {}, seen
    # the tags and the arrows of a bound plumbing plan are in the same file: it is read as if it were the sheet
    return {**{l: t for t, l in layers_of}, **mine}, [l for l in seen if l not in mine]


class Named:
    """A plumbing page with its pipe layers called by their usual names; everything else is the page's own."""

    def __init__(self, page, told: Dict[str, str], unread: Sequence[str]):
        self._pg, self.told, self.unread_pipe_layers, self._d = page, told, list(unread), None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._pg, name)

    @property
    def drawings(self) -> List[dict]:
        if self._d is None:
            self._d = [dict(d, layer=self.told[d["layer"]]) if d.get("layer") in self.told else d for d in self._pg.drawings]
        return self._d


def named(page, habits: Sequence[str] = ()):
    """The page itself, or the same page read by the usual names of its pipe layers when it needs that."""
    if page is None or isinstance(page, Named) and page.told:
        return page
    page = page._pg if isinstance(page, Named) else page
    told, unread = names(page, habits)
    return Named(page, told, unread) if told or unread else page


def habits_of(pages: Sequence[Any]) -> List[str]:
    """The ways of naming that at least one of these (named) pages proves by itself."""
    return sorted({"bound" if any(_BOUND.match(l) for l in p.told) else "short" for p in pages if isinstance(p, Named) and p.told})


__all__ = ["named", "names", "habits_of", "usual_name"]
