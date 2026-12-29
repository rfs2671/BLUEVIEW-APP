"""A pipe hung under a ceiling that is drawn over concrete: what kind of pipe it is, and whether the plumbing plan itself draws it there.

THE KIND. The title of such a place names the pipe ("A storm pipe hung under the ceiling ...") when the drawing tells its kind, and says that the kind
could not be read when it does not. A person who is not told takes a drain for a sprinkler pipe.

THE CROSSING. The pipe and the concrete are on two plans that are laid over each other, and that laying has an error. A depth clearly beyond it is a
crossing. A depth that is only just beyond it is looked at once more on ONE sheet: the plumbing plan mostly has the columns printed under its pipes.
Where it draws this column and the pipe runs inside it, there is no laying and no error, and the crossing stands. Where it does not, it is a place to
check on site."""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_align as A, plan_clash as C

#: beyond the line-up error by less than this (real in) is not clearly beyond it: the same half inch that two drawn things may miss each other by
CLEAR_IN = C.TOUCH_IN
#: the corners of the same column on two sheets are the same to this (real in)
CORNER_IN = 0.5
NOT_CLEAR = "not clearly more than the error of lining the two drawings up ({:.1f} in), and the plumbing plan itself does not show it crossing"
NOT_READ = "The kind of pipe could not be read."


# ---- the kind of pipe

def systems(entries: Sequence[dict]) -> List[str]:
    """The kinds the drawing names for these pieces of pipe; "unknown" among them when one piece has none."""
    return sorted({str(e.get("system") or "unknown").lower() for e in entries if e.get("points")})


def told(members: Sequence[dict]) -> List[str]:
    """The kinds of the pipes of a place's members, [] when any of them has none that could be read."""
    ks = sorted({k for m in members for k in (m.get("_geo") or {}).get("systems") or ["unknown"]})
    return [] if "unknown" in ks else ks


def who(members: Sequence[dict]) -> Tuple[str, bool]:
    """("A storm pipe", its kind is told) | ("Drain and vent pipes", True) | ("A pipe", False)"""
    from lib.plan_clash_concrete import pipes_title_words
    ks = told(members)
    words = pipes_title_words(ks) if ks else "Pipes"
    if words == "Pipes" or words.lower().startswith("other") or " other" in words:
        return "A pipe", False
    one = " and " not in words and ", " not in words
    return (f"A {words[0].lower()}{words[1:-1]}" if one else words), True


def under_picture(members: Sequence[dict]) -> str:
    """What the blue lines of the picture are, for the line under it."""
    ks = who(members)
    if not ks[1]:
        return "a pipe drawn sideways; its kind could not be read"
    words = ks[0][2:] if ks[0].startswith("A ") else ks[0][0].lower() + ks[0][1:]
    return f"the {words} drawn sideways"


# ---- the crossing on the plumbing plan itself

def clearly(overlap_in: float, residual: Optional[dict]) -> bool:
    return residual is None or float(overlap_in) - float(residual["residual_in"]) >= CLEAR_IN


def _corners(d: dict) -> List[Tuple[float, float]]:
    out = []
    for it in d.get("items") or ():
        if it[0] == "re":
            r = it[1]
            out += [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
        else:
            out += [tuple(p[:2]) for p in it[1:] if isinstance(p, (tuple, list)) and len(p) >= 2]
    return out


def outlines(member: Sequence[Sequence[float]], drawings: Sequence[dict], off: float, ppi: float) -> List[List[Tuple[float, float]]]:
    """The outlines a sheet draws of this very box: every corner of it, all moved by the same small distance (at most `off` pt)."""
    tol = CORNER_IN * ppi
    x0, y0, x1, y1 = min(p[0] for p in member), min(p[1] for p in member), max(p[0] for p in member), max(p[1] for p in member)
    out = []
    for d in drawings:
        r = d["rect"]
        dx, dy = (r[0] + r[2] - x0 - x1) / 2, (r[1] + r[3] - y0 - y1) / 2
        if math.hypot(dx, dy) > off or abs(r[2] - r[0] - (x1 - x0)) > tol or abs(r[3] - r[1] - (y1 - y0)) > tol:
            continue
        cs = _corners(d)
        if len(member) == 4 and all(any(math.dist((p[0] + dx, p[1] + dy), c) <= tol for c in cs) for p in member):
            out.append([(p[0] + dx, p[1] + dy) for p in member])
    return out


def depth_on_sheet(member: Sequence[Sequence[float]], runs: Sequence[Sequence[Sequence[float]]], lay: dict, drawings: Sequence[dict],
                   ppi: float, error_in: float) -> Optional[float]:
    """How deep (real in) the pipe is drawn in this column on the pipe's own sheet; None when that sheet does not draw the column."""
    on = ppi / A.scale_of(lay)
    boxes = outlines([A.to_sheet_point(*p[:2], lay) for p in member], drawings, (error_in + CORNER_IN) * on, on)
    if not boxes:
        return None
    mine = [[A.to_sheet_point(*p[:2], lay) for p in r] for r in runs]
    return min(max(C.penetration_depth(r, b) for r in mine) for b in boxes) / on


class OwnSheet:
    """The looks taken at the plumbing plans, kept by place, so that a comparison made again with no drawing open says the same."""

    def __init__(self, pages: Sequence[dict] = (), open_page: Optional[Callable[[dict], Any]] = None, known: Optional[Dict[str, Optional[float]]] = None):
        self.pages, self.open_page = {str(p.get("page_id")): p for p in pages}, open_page
        self.known: Dict[str, Optional[float]] = dict(known or {})
        self._held: Dict[str, List[dict]] = {}

    def depth(self, prow: dict, member: Sequence[Sequence[float]], pieces: Sequence[dict], ppi: float, error_in: float) -> Tuple[bool, Optional[float]]:
        """(the sheet was looked at, how deep the pipe is drawn in the column there)"""
        pid, lay = str(prow.get("plumbing_page_id")), prow.get("registration") or {}
        key = "|".join([pid, *(f"{v:.0f}" for p in member for v in p[:2]), *sorted({str(p.get("system")) for p in pieces})])
        if key not in self.known:
            page = self.pages.get(pid)
            if page is None or self.open_page is None or lay.get("dx") is None or not ppi:
                return False, None
            if pid not in self._held:
                pg = self.open_page(page)
                try:
                    self._held[pid] = list(pg.drawings)
                finally:
                    pg.close()
            self.known[key] = depth_on_sheet(member, [p["points"] for p in pieces], lay, self._held[pid], ppi, error_in)
        return True, self.known[key]


def stands(pieces: Sequence[dict], residual: Optional[dict], prow: dict, member: Sequence[Sequence[float]], ppi: float, own: Optional[OwnSheet]) -> Tuple[bool, Optional[float]]:
    """(the pipe is drawn across the concrete, its depth on its own sheet when that sheet had to say so). `pieces`: those deeper than the line-up error.
    With no sheet to look at, nothing is taken back: it stands as it was."""
    if own is None or clearly(max(p["overlap_in"] for p in pieces), residual):
        return True, None
    looked, d = own.depth(prow, member, pieces, ppi, float(residual["residual_in"]))
    if not looked:
        return True, None
    return (d is not None and d >= CLEAR_IN), d


def own_words(members: Sequence[dict], noun: str) -> Optional[str]:
    """"P-202 draws this column too, and the pipe 1.8 in inside it." of the deepest look among a place's members"""
    got = [m for m in members if m.get("own_sheet_in")]
    if not got:
        return None
    m = max(got, key=lambda v: v["own_sheet_in"])
    return f"{m['own_sheet']} draws this {noun} itself, with the pipe {m['own_sheet_in']:.1f} in inside it."
