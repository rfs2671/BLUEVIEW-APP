"""WHERE A FLOOR'S SLEEVES GO: one floor's sleeve data (the `sleeve_floor` document), made from what a reading stored.

A sleeve stands where the plumbing plan draws a pipe that goes through THAT floor's slab, moved to the architect's plan by the sheet's own proven
line-up, and nowhere else. Which slab a pipe goes through:
  - the plan of floor N says it goes down (DN): it goes through slab N;
  - the plan of the floor below draws the same pipe at the same place going up, and plan N draws it too: it goes through slab N;
  - a floor or roof drain goes through the slab of the floor it is drawn on; a vent through roof (VTR) goes through the roof.
Everything else the plans draw is listed as NOT PLACED with the reason, or asked. Nothing is moved to clear a column or to fit a grid.

The job's own sleeve sheets are never read here (lib.plan_sleeve_compare compares afterwards): `build_floors` refuses rows that come from one.

Pure: rows in, plain data out, the same answer for the same input."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import defaultdict
from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_holes as H
from lib import plan_drops as DR
from lib import plan_floor_names as FN
from lib import plan_grid_lines as G
from lib import plan_grid_sheets as GS
from lib import plan_note_wraps as NW
from lib import plan_drain_marks as DM
from lib import plan_open_rings as OR
from lib import plan_pipe_lists as PL
from lib import plan_riser_tags as RT
from lib import plan_pipe_names as PN
from lib import plan_riser_look as RL
from lib import plan_riser_sizes as RS
from lib import plan_sheet_kind as K
from lib import plan_sheet_pieces as PC
from lib import plan_sleeve_engineer as E
from lib import plan_sleeve_ledger as L
from lib import plan_sleeve_looks as LK
from lib import plan_sleeve_notes as NT
from lib import plan_sleeve_one_beam as OB
from lib import plan_sleeve_open as OF
from lib import plan_sleeve_numbers as NO
from lib import plan_sleeve_outlets as O
from lib import plan_sleeve_rows as R
from lib import plan_sleeve_rule_words as W
from lib import plan_sleeve_lacks as LA
from lib import plan_sleeve_said as SD
from lib import plan_sleeve_size_asks as SA
from lib import plan_sleeve_sizes as Z
from lib import plan_sleeve_tails as T
from lib import plan_sleeve_titles as N
from lib.plan_lineup import scale_of
from lib.plan_stacks import BELOW_SLAB, to_arch
from lib.plan_text import sheet_letters

logger = logging.getLogger(__name__)

CONTRACT_VERSION = 1
DRAFT = "DRAFT FOR ENGINEER REVIEW"
#: the same pipe on two floors stands within this (real inches; stacks are drawn plumb, sheets a little off)
SAME_PIPE_IN = 6.0
#: pipes drawn on two floors from one background agree this closely; and how far apart two such pipes must stand to prove it
SAME_DRAWING_IN, FAR_APART_IN = 0.25, 120.0
#: two marks of one service nearer than this are one pipe
ONE_PIPE_IN = 1.0
#: of two marks near one pipe of the floor below, one is the pipe's only when it is nearer than the other by this much
NEARER_IN = 1.0
#: two sheets that lie on each other print one scale, to within this share
SCALE_OFF = 0.005
#: a column drawn on two floors' plans at one place is one column, to within this
SAME_MEMBER_IN = 2.0
#: a tag that stands at the same place of two floors' sheets, to within this (points), is one tag
SAME_TAG_PT = 24.0
#: a hole within this of a concrete column is in the zone where it weakens the slab at the column (the slab's thickness is not read)
NEAR_COLUMN_IN = 36.0
#: the smallest hole that is formed: what a sleeve without a size takes up at least (inches)
LEAST_HOLE_IN = Z.FORMED[0]
#: a floor drain farther than this outside the columns and walls of its floor stands in a yard; and how many of them show where the floor ends
YARD_IN, YARD_MEMBERS = 60.0, 6
#: two pipes that one note speaks of together stand this near each other (inches)
BESIDE_IN = 14.0
#: how far from the place the floor below shows a pipe end without a tag may stand and still be the riser whose tag found no pipe
TAG_END_IN = 24.0
#: two rows of the same pipes on the plans of two floors, no farther apart than this, are said to be probably one row
ROW_STEP_IN = 48.0
#: an arrow that ends short of its pipe ends no farther than this from the middle of it (inches)
SHORT_IN = 12.0
#: a step between the pipes of two floors' plans that is larger than this is said on the sheet
STEP_SAID_IN = 1.0
#: what a drawn point can be read to (points)
DRAWN_PT = 0.35
_BLOCKING = {"column": "column", "shear_wall": "wall", "wall": "wall", "bearing_wall": "wall", "beam": "beam", "transfer_beam": "beam", "post": "post", "hold_down": "hold-down",
             "stair": "stair"}
_WORD = {"hot water return": "hot water return", "drain": "floor drain"}


def feet(v: float) -> str:
    """Inches as a drawing writes them, to the nearest 1/4: 12'-3 1/4\"."""
    q = int(round(abs(v) * 4))
    ft, rest = divmod(q, 48)
    whole, part = divmod(rest, 4)
    frac = {0: "", 1: " 1/4", 2: " 1/2", 3: " 3/4"}[part]
    return f"{ft}'-{whole}{frac}\""


def _up_eighth(v: float) -> float:
    return math.ceil(v * 8 - 1e-9) / 8


def floor_rank(f: str) -> float:
    """Where a floor stands among the others. A set may name its floors LEVEL 1, LEVEL 2: they stand as their numbers do."""
    m = re.fullmatch(r"level_(\d{1,3})", str(f))
    own = N.rank(f)
    return float(m.group(1)) if m else own if own is not None else H.floor_rank(f)


def _numbered(f: Any) -> Optional[Tuple[str, int]]:
    """("floor", 3) or ("level", 3); None for a floor without a number."""
    m = re.fullmatch(r"(level_)?(\d{1,3})", str(f or ""))
    return ("level" if m.group(1) else "floor", int(m.group(2))) if m else None


def the_floor(f: str) -> str:
    """How a sentence names a floor: the 3rd floor, level 3, the roof."""
    w = N.said(f)
    return w if re.match(r"level [\dB]", w) else f"the {w}"


#: words of a title for a floor that can only be low in the building
_LOW_WORDS = re.compile(r"\bGROUND\b|\bLOWER\b|\bLOBBY\b|\bMAIN\b|\bCONCOURSE\b|\bCELLAR\b|\bBASEMENT\b|\bPARKING\b|\bGARAGE\b|\bPLAZA\b|\bSTREET\b|\bUNDERGROUND\b|\bBELOW\b")
_A_FLOORS_PLAN = re.compile(r"\bPLANS?\b|\bFLOORS?\b|\bLEVELS?\b|\bFLR\b")
_NO_FLOORS_PLAN = re.compile(r"\bRISERS?\b|\bDIAGRAMS?\b|\bLEGENDS?\b|\bGENERAL\b|\bNOTES?\b|\bDETAILS?\b|\bSCHEDULES?\b|\bSECTIONS?\b|\bELEVATIONS?\b|\bENLARGED\b|\bPARTIAL\b|\bPART PLANS?\b|\bSITE\b|\bPLOT\b|\bZONING\b"
                             r"|\bISOMETRIC|\bKEY PLAN|\bCOVER\b|\bINDEX\b|\bCEILING\b|\bBATHROOMS?\b|\bKITCHENS?\b|\bSLEEVES?\b")


def unnamed_sheets(pages: Sequence[dict]) -> List[Dict[str, Any]]:
    """The plumbing plans of a whole floor whose titles do not name a floor that could be read (PENTHOUSE, TYPICAL FLOOR): no drawing
    can be made from them, and they are named instead of being passed over."""
    from lib.plan_stacks import below_slab_title
    out = []
    for p in pages:
        t = str(p.get("sheet_title") or "").upper()
        if K.is_discipline(p, "P") and _A_FLOORS_PLAN.search(t) and not _NO_FLOORS_PLAN.search(t) and not N.floor_keys(t) and not below_slab_title(t):
            out.append({"sheet": p.get("sheet_number"), "title": p.get("sheet_title"), "page_id": str(p.get("page_id"))})
    return sorted(out, key=lambda x: (str(x["sheet"]), str(x["title"])))


def unused_sheets(pages: Sequence[dict]) -> List[Dict[str, Any]]:
    """The plumbing sheets that may be the plan of a floor and that no floor was read from, each with why: `unnamed_sheets`, those without a title, and those that
    were read for what runs under the slab and name a floor too. A sheet that the index read as a page of text is none."""
    from lib import plan_sleeve_ducts as DU
    from lib.plan_stacks import below_slab_title
    out = [dict(u, why=DU.why_no_floor(u["title"])) for u in unnamed_sheets(pages)]
    for p in pages:
        t = str(p.get("sheet_title") or "").strip()
        why = DU.why_no_floor(t, p) if not t else DU.BELOW_ONLY if below_slab_title(t) and N.plan_of_a_floor(t.upper()) and N.floors_in(t) else DU.TEXT_PAGE
        if K.is_discipline(p, "P") and why != DU.TEXT_PAGE:
            out.append({"sheet": p.get("sheet_number"), "title": p.get("sheet_title"), "page_id": str(p.get("page_id")), "why": why})
    return sorted(out, key=lambda x: (str(x["sheet"]), str(x["title"])))


def plumbing_plans(pages: Sequence[dict]) -> Dict[str, List[Dict[str, Any]]]:
    """{floor: [{"sheet", "title"}]}: the plumbing plans, whole or in part, whose titles name a floor, whether anything was read from them or not."""
    out: Dict[str, List[dict]] = defaultdict(list)
    for p in pages:
        t = str(p.get("sheet_title") or "").upper()
        if K.is_discipline(p, "P") and _A_FLOORS_PLAN.search(t) and not _NO_FLOORS_PLAN.search(re.sub(r"\bPART(?:IAL)?\b", " ", t)):
            for f in N.floor_keys(t) or sorted(N.floors_in(t) or ()):
                out[f].append({"sheet": p.get("sheet_number"), "title": p.get("sheet_title")})
    return dict(out)


def named_floors(pages: Sequence[dict]) -> List[str]:
    """The floors the architect's and the engineer's plans are titled for."""
    return sorted({f for p in pages if (K.is_discipline(p, "A") or K.is_discipline(p, "S")) and K.floor_plan_info(p) for f in N.floor_keys(p.get("sheet_title"))}, key=lambda f: (floor_rank(f), f))


def _page(row: dict) -> Optional[str]:
    a = row.get("a_sheet") or {}
    v = a.get("page_id") or row.get("arch_page_id")
    return str(v) if v else None


def _lineup_in(reg: Optional[dict], ppi: float) -> Tuple[Optional[float], Optional[float]]:
    """(usual, worst) error of a sheet's line-up on the plan, real inches."""
    from lib.plan_sheet import PT_PER_INCH
    out = []
    for k in ("rms_in", "max_in"):
        v = (reg or {}).get(k)
        out.append(None if v is None else float(v) * PT_PER_INCH / ppi)
    return out[0], out[1]


def of_a_sleeve_sheet(row: dict) -> bool:
    """A row read from the job's sleeve sheet: the answer sheet, never an input."""
    return (row.get("record_type") in ("sleeve", "sleeve_sheet") or (row.get("attrs") or {}).get("source") == "sleeve_sheet_redraw"
            or bool(re.search(r"\bSLEEVES?\b", str((row.get("s_sheet") or {}).get("sheet_title") or ""), re.I)))


class _Mark:
    """One pipe or drain as one plan draws it."""
    __slots__ = ("floor", "page", "at", "sheet_at", "service", "group", "group_at", "tags", "ways", "rows", "kind", "sheet", "reg", "through_roof", "through", "size_text", "shared", "some",
                 "aside", "aside_how", "unsure", "row", "named", "ids", "also", "own", "scupper", "left", "read_tag", "shown", "list_tag", "drawn_on")

    def __init__(self, **k):
        for n in self.__slots__:
            setattr(self, n, k.get(n))
        self.ids = list(self.ids or ())


def _with_group(row: dict) -> dict:
    """A row of circles whose note names a pipe on every line that a reader before this one did not know the word of (G DROP): what each line names."""
    row = DR.apart(row)
    ls = row.get("note_lines")
    if row.get("record_type") != "stack" or row.get("row_index") is None or row.get("group_systems") or row.get("system") or not ls or int(row.get("row_size") or 0) < 2:
        return row
    got = [p and p["service"] for p in R.lines(row)]
    return dict(row, group_systems=got) if all(got) else row


def _one_that_changes(row: dict) -> Optional[str]:
    """The service of ONE circle whose note has a line for each way it goes: a pipe that changes its size at this floor (3" DN over 4" UP). The lines name one
    service at most, and no two of them the same way."""
    ls = R.lines(row)
    if int(row.get("row_size") or 0) != 1 or len(ls) < 2 or None in ls:
        return None
    ways = [w for p in ls for w in p["ways"]]
    named = {p["service"] for p in ls} - {None}
    return (named.pop() if named else row.get("tag_system")) if len(ways) == len(set(ways)) and len(named) <= 1 else None


def _service(row: dict) -> Optional[str]:
    if row.get("row_index") is not None:
        ls = R.lines(row)
        plain = int(row.get("row_size") or 0) == 1 and ls and not any(p is None or p["service"] for p in ls)      # one pipe, and a note without its name: the tag names it
        return row.get("system") or _one_that_changes(row) or (row.get("tag_system") if plain else None)
    ps, tag = list(row.get("pipe_systems") or ()), row.get("tag_system")
    return ps[0] if len(ps) == 1 else tag if tag and (not ps or tag in ps) else None


def _on_plan(row: dict, own: Sequence[str]) -> List[str]:
    """Of the floors a plumbing sheet is titled for, those this row's architectural plan stands for: the levels its pair is for
    (lib.plan_stacks.floor_marks), else the floors that plan's title names. [] when neither says."""
    n = lambda f: re.sub(r"\D", "", str(f)) or str(f).lower()                              # noqa: E731 - FLOOR_5, level_5 and 5 are one floor
    said = {n(f) for f in row.get("floors") or N.floor_keys((row.get("a_sheet") or {}).get("sheet_title"))}
    return [f for f in own if n(f) in said]


def _floors_of_sheet(row: dict, titles: Dict[str, str]) -> List[str]:
    """The floors the plumbing sheet is titled for (its own title first: one architect's plan may serve three of them)."""
    if row.get("level") == BELOW_SLAB:
        return [BELOW_SLAB]
    own = N.floor_keys(titles.get(str(row.get("plumbing_page_id"))) or row.get("sheet_title"))
    if own:
        # a typical sheet is laid on the plan of EACH of its floors, a row for each: this row is of the floors its own plan shows
        if len(own) > 1:
            on = _on_plan(row, own)
            return on or own
        return own
    if row.get("typical_floors"):
        return [str(f) for f in row["typical_floors"]]
    if row.get("status") == "floor_not_placed":
        return [re.sub(r"^FLOOR_", "", str(f)).lower() for f in row.get("floors") or ()]
    return N.floor_keys((row.get("a_sheet") or {}).get("sheet_title"))


def _at_anothers_pipe(rows: Sequence[dict]) -> List[dict]:
    """A tag whose arrow ends beside a pipe of another service, which a tag of that service points at too: that pipe is the other tag's. What this one points at
    was not found: its place is not the other pipe's place, and its line is not drawn as that service."""
    by: Dict[Any, List[dict]] = defaultdict(list)
    own = lambda r: r.get("tag_system") in (r.get("pipe_systems") or ())
    for r in rows:
        if r.get("record_type") == "stack" and r.get("status") == "located" and r.get("stack_at") and r.get("pipe_systems") and r.get("tag_system"):
            by[r.get("plumbing_page_id")].append(r)
    out = []
    for r in rows:
        mates = by.get(r.get("plumbing_page_id"), ()) if r.get("record_type") == "stack" else ()
        if any(r is x for x in mates) and not own(r) and not any({r["tag_system"], s} <= _HOT for s in r["pipe_systems"]):
            of = next((x for x in mates if x is not r and own(x) and x.get("tag_at") != r.get("tag_at") and math.dist(x["stack_at"], r["stack_at"]) <= 0.5), None)
            if of is not None:
                r = dict(r, status="no_stack", stack_at=None, at_arch=None, footprint_arch=None, pipe_systems=[], findings=None,
                         reason=f"its arrow ends beside the {_WORD.get(of['tag_system'], of['tag_system'])} pipe that {('the tag ' + str(of['tag_id'])) if of.get('tag_id') else 'another tag'} points at too, and no {_WORD.get(r['tag_system'], r['tag_system'])} pipe was found at the arrow's point")
        out.append(r)
    return out


def _by_their_tag(rows: Sequence[dict]) -> List[dict]:
    """A riser whose note names no service on one plan (3" UP & DN) is the riser of that name on the others, where its note does: its service is theirs, when
    all of them agree."""
    said: Dict[str, set] = defaultdict(set)
    single = lambda r: r.get("record_type") == "stack" and r.get("tag_id") and r.get("tag_read") is not False and int(r.get("row_size") or 1) == 1 and len(r.get("group_systems") or ()) <= 1
    for r in rows:
        if single(r) and _service(r):
            said[RT.number(r["tag_id"])].add(_service(r))
    out = []
    for r in rows:
        if single(r) and (not _service(r) or r.get("row_index") is not None and not r.get("system")) and len(said.get(RT.number(r["tag_id"]), ())) == 1 and not r.get("pipe_systems") and not any(p is None or p["service"] for p in R.lines(r)):
            sv, = said[RT.number(r["tag_id"])]
            r = dict(r, system=sv) if r.get("row_index") is not None else dict(r, tag_system=sv)
        out.append(r)
    return out


class _Set:
    """Everything the floors are made from."""

    def __init__(self, plumbing, structure, scales, titles, shifts=None, proofs=None, named=(), unnamed=(), beams=None, more_marks=None, several=None):
        #: {page id: what is said of a sheet that draws, or may draw, the plans of several floors (lib.plan_sheet_pieces.of_several_floors)}
        self.several = {str(k): str(v.get("text") or PC.of_sheet(None, PC.given(v)["why"])) for k, v in (several or {}).items()}
        self.titles, self.scales = titles, {str(k): float(v) for k, v in (scales or {}).items() if v}
        self.plumbing = _by_their_tag(NT.settle([_with_group(NW.of_row(r)) for r in _at_anothers_pipe(OR.joined(plumbing, more_marks)) if not of_a_sleeve_sheet(r)]))
        self.structure = [r for r in structure if not of_a_sleeve_sheet(r)]
        self.pages: Dict[str, dict] = {}
        self.page_of: Dict[str, str] = {}
        self.marks: Dict[str, List[_Mark]] = defaultdict(list)
        self.loose: Dict[str, List[dict]] = defaultdict(list)
        self.sheets: Dict[str, Dict[str, dict]] = defaultdict(dict)
        self.members: Dict[str, List[dict]] = defaultdict(list)
        self._shift: Dict[Tuple[str, str], Optional[dict]] = {}
        #: the plumbing sheets whose marks without a tag were looked for, and how many round marks on them are no riser by the drawing's own word
        self.looked: Dict[str, set] = defaultdict(set)
        self.round_marks: Dict[str, int] = defaultdict(int)
        self.step_in: Dict[str, float] = {}             # how far a floor's plumbing plan stands off the one below it
        self.others: Dict[str, List[int]] = defaultdict(list)
        self.book = L.Book()
        self._given = dict(shifts or {})
        self.beams, self.unnamed = dict(beams or {}), list(unnamed or ())
        #: a sheet whose second look at its line-up FAILED is not used, whatever the first said
        self.bad = {str(k): next(p["text"] for p in v if p.get("ok") is False) for k, v in (proofs or {}).items() if any(p.get("ok") is False for p in v)}
        self._read_structure()
        self._read_plumbing()
        for f in list(self.loose):
            self.loose[f] = L.once(self.marks.get(f, ()), self.loose[f])
        self._one_name()
        self._and_return()
        self._shared()
        for f, ms in self.marks.items():                # framing and plumbing laid on two architect's plans: the pipes' own, when none stands on the framing's
            if ms and f in self.page_of and not any(m.page == self.page_of[f] for m in ms):
                pages = [m.page for m in ms if m.page]
                self.page_of[f] = max(sorted(set(pages)), key=pages.count) if pages else self.page_of[f]
        order = []
        for r in sorted(self.plumbing, key=lambda r: (str(r.get("plumbing_file")), str(r.get("plumbing_sheet")))):
            fs = _floors_of_sheet(r, titles)
            if fs and fs != [BELOW_SLAB] and (r.get("plumbing_sheet"), fs) not in order:
                order.append((r.get("plumbing_sheet"), fs))
        for no, f in sorted({(str((r.get("s_sheet") or {}).get("sheet_number")), f) for f, rs in self.members.items() for r in rs}, key=lambda x: (x[0], floor_rank(x[1]))):
            if order and order[-1][0] == no:
                order[-1][1].append(f)
            else:
                order.append((no, [f]))
        self.mezz = self._mezz(order, [*named, *self.marks, *self.sheets, *self.members])
        self.floors = sorted({f for f in list(self.marks) + list(self.sheets) + list(self.members) if f != BELOW_SLAB}, key=self._order)
        self.missing = self._missing(named)
        self.storeys = sorted({f for f in self.floors if f in self.sheets} | set(self.missing), key=self._order)
        self._aside()

    @staticmethod
    def _mezz(order, floors: Sequence[str] = ()) -> Optional[float]:
        """Where the mezzanine stands, by the order of the plumbing and of the framing plans. A run of sheets that lacks the top floor of the set (`floors`) does not show what is under it."""
        top = max((n[1] for n in map(_numbered, floors) if n), default=None)
        by: Dict[str, List] = defaultdict(list)                       # one trade's run of sheets: P-100.. and P-200.. are two
        for s, fs in order:
            m = re.match(r"([A-Za-z\-]*\d)", str(s))
            by[m.group(1) if m else ""].append((s, fs))
        got = {H._mezzanine(v, top) for v in by.values()} - {None}
        return got.pop() if len(got) == 1 else None

    def rank(self, f: str) -> float:
        return self.mezz if f == "mezzanine" and self.mezz is not None else floor_rank(f)

    def _order(self, f: str) -> Tuple[float, str]:
        return self.rank(f), str(f)

    def _missing(self, named: Sequence[str]) -> List[str]:
        """The floors the set names or counts past and has no plumbing plan for: they get no drawing, and say so."""
        with_plan = [f for f in self.floors if f in self.sheets]
        if not with_plan:
            return []
        ways = {n[0] for n in map(_numbered, with_plan) if n}           # a set that numbers LEVELS here and FLOORS there does not name two buildings
        out = {f for f in list(named) + list(self.members) if f not in self.sheets and f != BELOW_SLAB and (not _numbered(f) or not ways or _numbered(f)[0] in ways)}
        for family in ("floor", "level"):
            nums = sorted(n[1] for n in map(_numbered, with_plan) if n and n[0] == family)
            if not nums:
                continue
            low = N.first_number(with_plan, [f for f in list(named) + list(self.members)], nums, any(self.rank(f) < nums[0] for f in with_plan if not _numbered(f)))
            out |= {(f"level_{i}" if family == "level" else str(i)) for i in range(low, nums[-1]) if i not in nums}
        out = {f for f in out if self.rank(f) < 2000 and f not in self.sheets}
        up = [m for m in self.marks.get(with_plan[-1], ()) if m.kind == "riser" and Z.UP in (m.ways or ()) + tuple(m.some or ())]
        if up and self.rank(with_plan[-1]) < floor_rank("roof") and not any(self.rank(f) >= floor_rank("roof") for f in list(self.floors) + list(out)):
            out.add("roof")
        return sorted(out, key=self._order)

    def _read_structure(self):
        for r in self.structure:
            lv = str(r.get("level") or "")
            f = lv[6:] if lv.startswith("FLOOR_") else lv.lower()
            if not f:
                continue
            self.members[f].append(r)
            pid = _page(r)
            if pid:
                self.pages.setdefault(pid, r["a_sheet"])
                self.page_of.setdefault(f, pid)

    def _one_name(self):
        """LEVEL 2 of the plumbing plans and the 2nd FLOOR of the framing plans are one floor when both sheets lie on the same architect's plan. By their numbers
        alone they are not: a set may count its levels from another floor than its storeys."""
        for f in [f for f in self.members if f not in self.sheets and _numbered(f)]:
            pages = {_page(r) for r in self.members[f]} - {None}
            same = [g for g in self.sheets if _numbered(g) and _numbered(g)[0] != _numbered(f)[0] and pages & {sh["a_page"] for sh in self.sheets[g].values()}]
            if len(same) > 1:                         # one plan for several floors: the one of them with the same number
                same = [g for g in same if _numbered(g)[1] == _numbered(f)[1]]
            if len(same) == 1:
                self.members[same[0]] += self.members.pop(f)
                self.page_of.setdefault(same[0], self.page_of.pop(f, None))

    def _read_plumbing(self):
        for r in self.plumbing:
            kind = r.get("record_type")
            if kind not in ("stack", "pipe_symbols", "stack_sheet", "pipe_segments"):
                continue
            fs, pid = _floors_of_sheet(r, self.titles), _page(r)
            if not fs:
                continue
            for f in fs:
                if pid:
                    self.pages.setdefault(pid, r["a_sheet"])
                    if f != BELOW_SLAB:
                        self.page_of.setdefault(f, pid)
                sh = self.sheets[f].setdefault(str(r.get("plumbing_page_id")), {"sheet": r.get("plumbing_sheet"), "file": r.get("plumbing_file"), "page": r.get("plumbing_page"),
                                                                              "a_page": pid, "reg": r.get("registration"), "why_not": None, "tags": 0})
                if r.get("plumbing_file"):
                    sh["file"], sh["page"] = r["plumbing_file"], r.get("plumbing_page")
                sh["reg"] = sh["reg"] or r.get("registration")
                apart = self.several.get(str(r.get("plumbing_page_id"))) or self.several.get(str(pid))
                bad = apart or self.bad.get(str(r.get("plumbing_page_id")))
                if apart or bad and not r.get("placement_refused"):
                    r = dict(r, placement_refused=bad, not_laid=apart, at_arch=None, symbols=[dict(s, at_arch=None) for s in r.get("symbols") or ()])
                if r.get("placement_refused"):
                    sh["why_not"] = r["placement_refused"]
                elif r.get("status") == "floor_not_placed":        # the sheet's other floors have their plans, this one has none
                    sh["why_not"] = str(r.get("reason") or "no architect's plan of this floor was found")
                if kind == "stack":
                    sh["tags"] += 1
                    self._stack(f, pid, r)
                elif kind == "pipe_symbols":
                    self._symbols(f, pid, r)

    def _stack(self, f, pid, r):
        if r.get("status") != "located" or not r.get("at_arch"):
            self.loose[f].append({"row": r, "service": r.get("tag_system"), "ids": [self.book.enter(f, r.get("plumbing_page_id"), r.get("plumbing_sheet"), r.get("stack_at") or r.get("tag_at"), "tag", r.get("tag_id"))], "why":
                                  r.get("not_laid") or ("the plan could not be lined up with the architect's plan: " + str(r["placement_refused"])) if r.get("placement_refused") else
                                  r.get("reason") or "the tag's pipe was not found on the plan"})
            return
        sv = _service(r)
        i = self.book.enter(f, r.get("plumbing_page_id"), r.get("plumbing_sheet"), r["stack_at"], "ring", r.get("tag_id"))
        self.book.also_at(i, r.get("tag_at"))
        self.marks[f].append(_Mark(floor=f, page=pid, ids=[i], unsure=Z.unsure(r, sv), at=tuple(r["at_arch"]), sheet_at=tuple(r["stack_at"]), service=sv, group=r.get("group_systems") if sv is None else None,
                                   group_at=(r.get("row_index"), r.get("row_size")), tags=[r["tag_id"]] if r.get("tag_id") else [], ways=Z.ways_of(r, sv), rows=[r], kind="riser",
                                   some=Z.row_ways(r)[1] if sv is None and r.get("group_systems") else (),
                                   sheet=r.get("plumbing_sheet"), reg=r.get("registration"), through_roof=any(p.get("through_roof") for p in Z.note_lines(r))))

    def _symbols(self, f, pid, r):
        if r.get("status") != "failed":
            self.looked[f].add(str(r.get("plumbing_page_id")))
        enter = lambda x, y, what, tag=None: self.book.enter(f, r.get("plumbing_page_id"), r.get("plumbing_sheet"), None if x is None else (x, y), what, tag)
        turned = r.get("turned") or ()                 # a pipe that turns down is drawn open: a ring with a gap, on its line, at a pipe's size
        bent = {(round(s["x"], 1), round(s["y"], 1)) for s in turned}        # they are among `other_at` too: each is one mark, a pipe
        rest = [u for u in r.get("other_at") or () if (round(u["x"], 1), round(u["y"], 1)) not in bent]
        self.round_marks[f] += max(int(r.get("other_round") or 0) - len(rest) - len(turned), 0)
        self.others[f] += [enter(u["x"], u["y"], "round mark") for u in rest]
        lost = r.get("tags_lost")
        for kind, say in (("unread", "a pipe is drawn here and {why}"), ("unproven", "a round mark is drawn here, and {why}"), ("labels_alone", "the plan letters {text} here, and {why}"),
                          ("tags_lost", "a riser tag is drawn here, and {why}")):
            for u in (lost if isinstance(lost, (list, tuple)) else ()) if kind == "tags_lost" else r.get(kind) or ():
                if not isinstance(u, dict) or u.get("x") is None:
                    continue
                self.loose[f].append({"row": dict(r, tag_id=u.get("text") if kind == "labels_alone" else None, stack_at=(u["x"], u["y"])), "service": u.get("system"), "mark": True,
                                      "ids": [enter(u["x"], u["y"], {"tags_lost": "tag", "labels_alone": "lettering"}.get(kind, "ring"))],
                                      "at_arch": None if r.get("placement_refused") else u.get("at_arch"),
                                      "why": say.format(why=u.get("why") or "what it is could not be read", text=u.get("text") or "a drain") + (f"; the note whose arrow points at it says \"{'; '.join(u['note'])}\"" if u.get("note") else "") + ": check it on the plan"})
        for s in list(r.get("symbols") or ()) + [dict(s, kind="pipe", text=None) for s in turned]:
            said = {"plumbing_sheet": r.get("plumbing_sheet"), "plumbing_page_id": r.get("plumbing_page_id"), "a_sheet": r.get("a_sheet"), "arch_page_id": r.get("arch_page_id"),
                    "note_lines": list(s["note"]), "end_note": True} if s.get("note") and s.get("kind") == "pipe" and not s.get("through") else None
            ways = Z.ways_of(said, s.get("system")) if said else None
            if not s.get("at_arch"):
                self.loose[f].append({"row": dict(r, tag_id=None, stack_at=(s.get("x"), s.get("y"))), "service": s.get("system"), "ids": [enter(s.get("x"), s.get("y"), "ring")],
                                      "why": r.get("not_laid") or "the plan could not be lined up with the architect's plan: " + str(r.get("placement_refused") or "no line-up")})
                continue
            self.marks[f].append(_Mark(floor=f, page=pid, ids=[enter(s["x"], s["y"], "drain mark" if "drain" in str(s.get("kind")) else "ring")], at=tuple(s["at_arch"]), sheet_at=(s["x"], s["y"]), drawn_on=str(r.get("plumbing_page_id")), service=s.get("system"), tags=[], ways=ways, rows=[said] if ways else [], kind="riser" if Z.UP in (ways or ()) else s.get("kind") or "pipe",
                                       sheet=r.get("plumbing_sheet"), reg=r.get("registration"), through=s.get("through"), size_text=s.get("size"), scupper=s.get("label") or "SCUPPER" if s.get("kind") == "scupper" else None,
                                       through_roof=bool(ways) and any(p.get("through_roof") for p in Z.note_lines(said))))

    def _and_return(self):
        """A note may speak of two pipes in one line (3/4" DHW&R UP&DN) while the tag's arrow ends at one of them. The other is the one mark of the second
        service without a tag of its own that stands beside the first: it takes the same note."""
        for ms in self.marks.values():
            for m in [m for m in ms if m.kind == "riser" and m.service and m.rows]:
                more = {s for r in m.rows for p in Z.note_lines(r) for s in p.get("also") or () if p["service"] == m.service}
                ppi = self.scales.get(m.page or "")
                for sv in more if ppi else ():
                    if any(x.service == sv and RT.same(x.tags, m.tags) and math.dist(x.at, m.at) / ppi <= BESIDE_IN for x in ms if x.sheet == m.sheet):
                        continue                        # each mark of a riser that steps aside has its own companion
                    near = sorted((math.dist(x.at, m.at) / ppi, k) for k, x in enumerate(ms) if x.service == sv and not x.rows and x.sheet == m.sheet and x.kind == "pipe" and math.dist(x.at, m.at) / ppi <= BESIDE_IN)
                    if near and (len(near) == 1 or near[1][0] > 2 * near[0][0]):
                        x = ms[near[0][1]]
                        x.tags, x.rows, x.kind, x.ways, x.unsure = list(m.tags), [m.rows[0]], "riser", Z.ways_of(m.rows[0], sv), Z.unsure(m.rows[0], sv)

    def _shared(self):
        """One tag with one note and two marks of one service: the riser steps aside on this floor, one mark comes from below and the other goes on up. The
        note's UP & DN is said of the two together, whether the tag's name could be read or not: it is one tag by where it stands."""
        for ms in self.marks.values():
            by = defaultdict(list)
            for m in ms:
                r = m.rows[0] if m.rows else {}
                if m.kind == "riser" and m.service and r.get("tag_at"):
                    m.row = (m.sheet, tuple(m.tags[:1]), tuple(r["tag_at"]), m.service)
                    by[m.row].append(m)
            for g in by.values():
                if len({m.at for m in g}) > 1:
                    for m in g:
                        m.shared = True

    def edge(self, frame: str, ppi: float, inside: Sequence[Tuple[float, float]]) -> Optional[list]:
        """The outer walls of the building on an architect's plan; None when they were not read, or do not go round the pipes that stand `inside`."""
        page = getattr(self, "walls", {}).get(str(frame))
        if page is None or not ppi:
            return None
        from shapely.ops import unary_union
        from lib.plan_sleeve_shafts import edge_of
        got = edge_of(unary_union([page.walls, *(q for _w, q in page.gaps)]), ppi)
        return got if got and inside and all(_off_the_edge(got, p, ppi) <= YARD_IN for p in inside) else None

    def below(self, floor: str) -> Optional[str]:
        """The floor whose plan shows what comes up through this one's slab; None when the plan next below was not read."""
        if floor not in self.sheets:
            return None
        i = self.storeys.index(floor)
        low = self.storeys[i - 1] if i else (BELOW_SLAB if BELOW_SLAB in self.sheets else None)
        return low if low in self.sheets and self._next(low, floor) else None

    def _next(self, low: str, floor: str) -> bool:
        """Whether one floor stands right on the other: by their numbers; where one has none, only when no plan of the set could be a floor between them."""
        a, b = _numbered(low), _numbered(floor)
        if low == BELOW_SLAB:
            return True
        if a and b:
            return a[0] == b[0] and b[1] - a[1] == 1
        for u in self.unnamed:
            if bool(_LOW_WORDS.search(str(u["title"]).upper())) == (self.rank(floor) <= 2) and (self.rank(floor) <= 2 or self.rank(floor) >= floor_rank("attic")):
                return False
        return True

    def _aside(self):
        """Of two marks under one tag, the one that comes through this floor's slab ("comes") and the one that goes on up from here ("goes"). The plan
        below settles it when a pipe goes up under one of them only, floor after floor from the bottom; else the plan above; else the marks themselves, when one
        is drawn open (a pipe that turns down) and the other closed. What none of these settles stays open."""
        order = [f for f in self.floors if f in self.sheets]
        groups = {f: self._groups(f) for f in order}

        def over(m, others, a, b):
            """How far (inches) from the nearest pipe of its kind on the other plan; None when none stands within reach."""
            sh = self.shift(a, b) if a and b and others else None
            ppi = self.scales.get(a) or 0.0
            d = [math.hypot(q.at[0] - sh["dx"] - m.at[0], q.at[1] - sh["dy"] - m.at[1]) / ppi for q in others if q.page == b and _alike(m, q)] if sh and ppi else []
            return min((v for v in d if v <= SAME_PIPE_IN + sh["err_in"]), default=None)

        def hits(g, others, page):
            """The marks of a riser that stand over a pipe of the other plan. Two marks may both be within reach of it: the pipe is the nearer one's, when it
            is nearer by more than the drawings can be off."""
            d = sorted((v, k) for k, m in enumerate(g) for v in [over(m, others, m.page, page)] if v is not None)
            if len(d) > 1 and d[1][0] - d[0][0] > max(NEARER_IN, self.shift(g[0].page, page)["err_in"]) and self._one_under(g, others, page):
                d = d[:1]
            return [g[k] for _v, k in d]

        def settle(g, hits_, how, comes):
            if len(hits_) == 1 and (comes or len(g) == 2):
                for m in g:
                    m.aside, m.aside_how = ("comes" if (m is hits_[0]) == comes else "goes"), how
        for f in order:
            b = self.below(f)
            for g in groups[f] if b else ():
                lows = [q for q in self.marks.get(b, ()) if (Z.UP in (q.ways or ()) or q.ways is None and q.kind != "riser") and q.aside != "comes"]
                for p in {q.page for q in lows}:
                    settle(g, hits(g, lows, p), "the plan below", True)
        for f, up in list(zip(order, order[1:]))[::-1]:
            for g in groups[f] if self.below(up) == f else ():
                if g[0].aside is None:
                    ups = [q for q in self.marks.get(up, ()) if Z.DOWN in (q.ways or ()) and q.aside != "goes"]
                    for p in {q.page for q in ups}:
                        settle(g, hits(g, ups, p), "the plan above", False)
        for gs in groups.values():
            for g in gs:
                opened = [m for m in g if m.rows[0].get("pipe_drawn") == "open"]
                if g[0].aside is None and len(opened) == 1 and all(m.rows[0].get("pipe_drawn") == "closed" for m in g if m is not opened[0]):
                    settle(g, opened, "the open mark", True)

    def _one_under(self, g, others, page) -> bool:
        """Whether one pipe only of the other plan stands within reach of these marks: two pipes there are two holes, each under its own mark."""
        near = set()
        for m in g:
            sh = self.shift(m.page, page)
            for q in others:
                if q.page == page and _alike(m, q) and math.hypot(q.at[0] - sh["dx"] - m.at[0], q.at[1] - sh["dy"] - m.at[1]) <= (SAME_PIPE_IN + sh["err_in"]) * self.scales[m.page]:
                    near.add(q.at)
        return len(near) == 1

    def _groups(self, floor: str) -> List[List["_Mark"]]:
        by = defaultdict(list)
        for m in self.marks.get(floor, ()):
            if m.shared and m.ways and Z.DOWN in m.ways and Z.UP in m.ways:
                by[m.row].append(m)
        out = []
        for g in by.values():
            seen = list({m.at: m for m in g}.values())
            if len(seen) == len(g) > 1:
                out.append(g)
        return out

    # ── one plan over another ───────────────────────────────────────────────
    def shift(self, a: str, b: str) -> Optional[dict]:
        """How far plan `b` is drawn from plan `a` (points of `a`'s scale): a point of `b` less (dx, dy) is the point on `a`. None when nothing proves it."""
        if a == b:
            return {"dx": 0.0, "dy": 0.0, "err_in": 0.0, "how": "the two floors are drawn on one plan"}
        if (a, b) not in self._shift:
            self._shift[(a, b)] = self._shifted(a, b)
        return self._shift[(a, b)]

    def _shifted(self, a, b) -> Optional[dict]:
        pa, pb = self.scales.get(a), self.scales.get(b)
        if not pa or not pb or abs(pa - pb) > 1e-6:
            return None
        cols = {p: [H._member(r["element"], np.array(r["polygon_a"], float) / pa) for r in self.structure
                    if _page(r) == p and r.get("polygon_a") and r.get("placement") == "placed" and r.get("element") in ("column", "shear_wall", "bearing_wall", "post")] for p in (a, b)}
        cols = {p: list(dict.fromkeys(v)) for p, v in cols.items()}
        got = H.shift_between(cols[a], cols[b])
        if got:
            return {"dx": got["dx"] * pa, "dy": got["dy"] * pa, "err_in": got["err"], "how": f"{got['n']} columns and walls stand at the same places on both plans"}
        tag = {p: defaultdict(set) for p in (a, b)}
        for f, ms in self.marks.items():
            for m in ms:
                if m.page in tag and len(m.tags) == 1 and m.service:
                    tag[m.page][(RT.number(m.tags[0]), m.service)].add(m.at)
        d = [(q[0] - p[0], q[1] - p[1]) for k in sorted(set(tag[a]) & set(tag[b])) if len(tag[a][k]) == len(tag[b][k]) == 1 for p in tag[a][k] for q in tag[b][k]]
        given = self._given.get((a, b))
        back = self._given.get((b, a))
        if given is None and back:
            given = dict(back, dx=-back["dx"], dy=-back["dy"])
        if given:
            return dict(given)
        # two or three pipes of the same tags are enough only when every one of them says the same shift to a hair, and they stand well apart: then the
        # floors were drawn on one another
        if 2 <= len(d) < 4:
            P = np.array(d)
            at = [p for k in sorted(set(tag[a]) & set(tag[b])) if len(tag[a][k]) == len(tag[b][k]) == 1 for p in tag[a][k]]
            if np.ptp(P, axis=0).max() <= SAME_DRAWING_IN * pa and max(math.dist(p, q) for p in at for q in at) >= FAR_APART_IN * pa:
                mean = P.mean(0)
                return {"dx": float(mean[0]), "dy": float(mean[1]), "err_in": SAME_DRAWING_IN, "how": f"the {len(d)} pipes with the same tag on both plans stand at exactly the same place"}
        if len(d) < 4:
            return None
        P = np.array(d)
        best = max(range(len(P)), key=lambda i: int((np.hypot(*(P - P[i]).T) <= 2.0 * pa).sum()))
        near = np.hypot(*(P - P[best]).T) <= 2.0 * pa
        if near.sum() < 4 or near.mean() < 0.6:
            return None
        mean = P[near].mean(0)
        return {"dx": float(mean[0]), "dy": float(mean[1]), "err_in": float(np.hypot(*(P[near] - mean).T).max()) / pa,
                "how": f"{int(near.sum())} of the {len(P)} pipes with the same tag stand at the same place on both plans"}


# ── the pipes of one slab ───────────────────────────────────────────────────

def _one_pipe(marks: List[_Mark], ppi: float) -> List[_Mark]:
    """Marks of one service at one point are one pipe (two tags pointing at it, or the water and the drain sheet both drawing it)."""
    out: List[_Mark] = []
    for m in marks:
        same = next((q for q in out if q.page == m.page and math.dist(q.at, m.at) <= ONE_PIPE_IN * ppi and (q.service == m.service and (m.service or q.at == m.at) or _same_name(q, m))), None)
        if same is None:
            out.append(_Mark(**{n: getattr(m, n) for n in _Mark.__slots__}))
            continue
        same.service = same.service or m.service
        same.tags = same.tags + [t for t in m.tags if not RT.same(t, same.tags)]
        same.ids = same.ids + [i for i in m.ids if i not in same.ids]
        same.rows = same.rows + m.rows
        same.ways = tuple(w for w in (Z.UP, Z.DOWN) if w in (same.ways or ()) + (m.ways or ())) or None
        if m.rows and len(same.rows) > len(m.rows):        # two tags at one pipe: one of them may be a riser that goes straight up
            same.shared, same.aside = bool(same.shared and m.shared), same.aside if same.aside == m.aside else None
            same.unsure = same.unsure and m.unsure
        elif m.rows:                                       # the first was drawn without a tag: it says nothing of the riser
            same.shared, same.aside, same.aside_how, same.row, same.unsure = m.shared, m.aside, m.aside_how, m.row, m.unsure
        same.through, same.through_roof = same.through or m.through, same.through_roof or m.through_roof
        if same.kind == "pipe" and m.kind != "pipe":
            same.kind, same.size_text = m.kind, same.size_text or m.size_text
    return out


def _same_name(a: _Mark, b: _Mark) -> bool:
    """Two marks with one tag, one of which carries a service and the other nothing of its own that says another: the letters of its note could not be read."""
    return RT.same(a.tags, b.tags) and not a.group and not b.group and bool(a.service) != bool(b.service)


def _alike(a: _Mark, b: _Mark) -> bool:
    if a.service and b.service:
        return a.service == b.service
    if _same_name(a, b):
        return True
    if a.group and b.group:
        return RT.same(a.tags, b.tags) if a.tags and b.tags else bool(set(a.group) & set(b.group))
    return bool(a.service and a.service in (b.group or ()) or b.service and b.service in (a.group or ()))


def _no_name(q: _Mark) -> bool:
    """A riser whose pipes the plan draws and whose note could not be read: what it is, nothing says."""
    return q.kind == "riser" and not q.service and not q.group and not q.ways and not q.some


def _pairs(up: List[_Mark], lo: List[_Mark], sh: dict, ppi: float) -> Dict[int, int]:
    """{index on this floor's plan: index on the plan below}: the same pipe on both, one to one, nearest first."""
    reach = (SAME_PIPE_IN + sh["err_in"]) * ppi
    if not up or not lo:
        return {}
    c = []
    for i, m in enumerate(up):
        for j, q in enumerate(lo):
            d = math.hypot(q.at[0] - sh["dx"] - m.at[0], q.at[1] - sh["dy"] - m.at[1])
            if d <= reach and _alike(m, q):
                c.append((d - (0.5 * ppi if RT.same(m.tags, q.tags) else 0.0), i, j))
    out, used = {}, set()
    for _d, i, j in sorted(c):
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    # two rows of one riser stand over each other a little to one side, and which pipe is over which is not known: as many of the upper row are paired as
    # the lower row has pipes, and no more
    n_up = {k: sum(1 for m in up if _row_of(m) == k) for k in map(_row_of, up) if k}
    n_lo = {k: sum(1 for q in lo if _row_of(q) == k) for k in map(_row_of, lo) if k}
    for _d, i, j in sorted(c):
        a, b = _row_of(up[i]), _row_of(lo[j])
        if i not in out and a and b and sum(1 for k in out if _row_of(up[k]) == a) < min(n_up[a], n_lo[b]):
            out[i] = j
    return out


def _row_of(m: _Mark) -> Optional[tuple]:
    """The row of pipes side by side a mark stands in, by the tag that names the row; None for a pipe of its own."""
    r = m.rows[0] if m.rows else {}
    return (m.sheet, tuple(r["tag_at"])) if m.group and r.get("tag_at") else None


def _over(here: List[_Mark], lows: List[_Mark], sh: Optional[dict], ppi: float):
    """(the one step by which the pipes of the two plans stand off one another, the lower plan laid with it, the circles that stand right over a pipe)"""
    if not sh:
        return None, sh, {}
    step = R.one_step(here, lows, _alike, sh, ppi, SAME_PIPE_IN + sh["err_in"])
    laid = dict(sh, dx=sh["dx"] + step["dx"], dy=sh["dy"] + step["dy"]) if step else sh
    return step, laid, R.right_over(here, lows, _row_of, lambda m, q: _alike(m, q) or _no_name(q), laid, ppi, SAME_PIPE_IN + sh["err_in"])


def _order_shown(S: "_Set") -> Dict[tuple, bool]:
    """{row of circles: whether its circles stand in the order of its note} for the rows where the floor below shows which circle starts on this floor."""
    out: Dict[tuple, bool] = {}
    for floor in S.storeys:
        frame, below = S.page_of.get(floor), S.below(floor)
        ppi = S.scales.get(frame or "")
        if not below or not ppi or not any(m.group and m.some for m in S.marks.get(floor, ())):
            continue
        here = _one_pipe([m for m in S.marks[floor] if m.page == frame], ppi)
        lows = _one_pipe([m for m in S.marks.get(below, []) if m.aside != "comes"], ppi)
        over = _over(here, lows, S.shift(frame, lows[0].page) if lows else None, ppi)[2]
        out.update(R.order_shown(here, R.settled_by_below(here, lows, over, _row_of, None), _row_of))
    return out


def _moved_rows(here: List[_Mark], lows: List[_Mark], pairs: Sequence[tuple], sh: dict, ppi: float, spot) -> List[tuple]:
    """The circles of a riser's row that steps aside between two floors: one tag, one note's services and one step for every circle, and no other row of
    the tag on either floor. The row is then the same row, and its circles are the same pipes."""
    met = {spot(m)[0] for p in pairs for m in p if spot(m)}
    rows = ({}, {})
    for k, ms in enumerate((here, lows)):
        for m in ms:
            tag = "/".join(m.tags) or m.read_tag
            if tag and spot(m):
                rows[k].setdefault(tag, {}).setdefault(spot(m)[0], {})[m.group_at[0]] = m
    out = []
    for tag, up in rows[0].items():
        lo = rows[1].get(tag) or {}
        if len(up) != 1 or len(lo) != 1:
            continue
        (a, g), (b, w) = next(iter(up.items())), next(iter(lo.items()))
        m, q = next(iter(g.values())), next(iter(w.values()))
        if a in met or b in met or len(g) != m.group_at[1] or set(g) != set(w) or list(m.group) != list(q.group):
            continue
        step = [(g[i].at[0] - w[i].at[0] + sh["dx"], g[i].at[1] - w[i].at[1] + sh["dy"]) for i in sorted(g)]
        if all(math.dist(v, step[0]) <= 0.5 * ppi for v in step):
            out += [(g[i], w[i]) for i in sorted(g)]
    return out


#: so many rows of one plan must show how they stand before the others are asked about
ALIKE_ROWS = 3


def _alike_rows(named: Dict[tuple, Dict[int, int]], of_row: Dict[tuple, _Mark], ends: Dict[tuple, Dict[int, tuple]]) -> Tuple[Dict[tuple, Dict[int, int]], Optional[str]]:
    """({row: {place: line}} for the rows the plans do not settle, as they would be if they stood like the rows the plans do settle, how those stand in words).
    Rows that lie across the sheet and rows that run up it are held apart. ({}, None) when the settled rows do not all stand alike, or are few."""
    lies = lambda r: "across" if abs(ends[r][max(ends[r])][0] - ends[r][min(ends[r])][0]) >= abs(ends[r][max(ends[r])][1] - ends[r][min(ends[r])][1]) else "up"       # noqa: E731
    service = lambda r, k: R.lines(of_row[r].rows[0])[k]["service"]                                      # noqa: E731
    before: Dict[str, set] = {"across": set(), "up": set()}
    count: Dict[str, Dict[Any, set]] = {"across": defaultdict(set), "up": defaultdict(set)}
    for r, v in named.items():
        if len(v) < 2 or len(ends.get(r) or ()) < 2:
            continue
        at = sorted(v)
        before[lies(r)] |= {(service(r, v[i]), service(r, v[j])) for a, i in enumerate(at) for j in at[a + 1:]}
        count[lies(r)][r[0]].add(r)
    ok = {o for o in before if before[o] and not any((b, a) in before[o] for a, b in before[o]) and max(map(len, count[o].values())) >= ALIKE_ROWS}
    out, say = {}, {}
    for r, m in of_row.items():
        n = m.group_at[1]
        v = named.get(r) or {}
        if len(ends.get(r) or ()) != n or len(v) >= n - 1 or lies(r) not in ok or len(set(m.group)) != n:
            continue
        rel = before[lies(r)]
        if not all(((a, b) in rel) != ((b, a) in rel) for i, a in enumerate(m.group) for b in m.group[i + 1:]):
            continue
        place = {k: sum(1 for b in m.group if (b, a) in rel) for k, a in enumerate(m.group)}
        if sorted(place.values()) != list(range(n)) or any(place[k] != i for i, k in v.items()):
            continue
        out[r] = {i: k for k, i in place.items()}
        say[lies(r)] = ", ".join(m.group[k] for k in sorted(place, key=place.get)) + (" from left to right" if lies(r) == "across" else " from top to bottom")
    return out, " and ".join(say[o] for o in sorted(say)) or None


def _shown_by_floors(S: "_Set") -> Tuple[Dict[tuple, Dict[int, int]], Dict[tuple, str], Tuple[Dict[tuple, Dict[int, int]], Optional[str]]]:
    """({row: {place in the row: its line of the note}}, {row: "as" | "back" | "no"}, what `_alike_rows` says of the rest): which circle of a row is which, as far as the plans show it one over
    another. A pipe that starts on a floor names its circle there (settled_by_below); a pipe of one service right over or under a circle names it; and a circle
    right over a named one is the same pipe, on every floor. Nothing is named because the others are."""
    links, known, lined = [], defaultdict(set), {(pid, tuple(q["at"])): q["service"] for pid, v in S.pipe_names.items() for q in v.get("services") or ()}
    # links: ((row, place), (row, place)) of one pipe on two floors; known: {(row, place): {service}}; lined: what a circle's own line comes to
    of_row: Dict[tuple, _Mark] = {}
    ends: Dict[tuple, Dict[int, tuple]] = defaultdict(dict)
    spot = lambda m: (_row_of(m), m.group_at[0]) if m.group and m.group_at and m.group_at[0] is not None and _row_of(m) and R.can_order(m) else None       # noqa: E731
    for ms in S.marks.values():
        for m in ms:
            if spot(m):
                of_row[spot(m)[0]] = m
                ends[spot(m)[0]][m.group_at[0]] = m.sheet_at
                sv = lined.get((str(m.rows[0].get("plumbing_page_id")), tuple(round(v, 2) for v in m.sheet_at)))
                if sv:
                    known[spot(m)].add(sv)
    for floor in S.storeys:
        frame, below = S.page_of.get(floor), S.below(floor)
        ppi = S.scales.get(frame or "")
        if not below or not ppi:
            continue
        here = _one_pipe([m for m in S.marks.get(floor, ()) if m.page == frame], ppi)
        lows = _one_pipe([m for m in S.marks.get(below, []) if m.aside != "comes"], ppi)
        sh = S.shift(frame, lows[0].page) if lows and here else None
        if not sh:
            continue
        for m in here + lows:
            if spot(m):
                of_row[spot(m)[0]] = m
        _step, laid, over = _over(here, lows, sh, ppi)
        for i, got in R.settled_by_below(here, lows, over, _row_of, None).items():
            if got["what"] in ("comes", "starts") and got["line"] is not None and spot(here[i]) and got.get("sure", True):
                known[spot(here[i])].add(R.lines(here[i].rows[0])[got["line"]]["service"])
        turned = dict(laid, dx=-laid["dx"], dy=-laid["dy"])
        pairs = [(here[i], lows[j]) for i, (j, _d) in over.items()]
        pairs += [(here[i], lows[j]) for j, (i, _d) in R.right_over(lows, here, _row_of, _alike, turned, ppi, SAME_PIPE_IN + sh["err_in"]).items()]
        pairs += _moved_rows(here, lows, pairs, laid, ppi, spot)
        for a, b in pairs:
            if spot(a) and spot(b):
                links.append((spot(a), spot(b)))
            elif spot(a) and b.service and not b.group:
                known[spot(a)].add(b.service)
            elif spot(b) and a.service and not a.group:
                known[spot(b)].add(a.service)
    grew = True
    while grew:
        grew = False
        for a, b in links:
            both = known[a] | known[b]
            if both != known[a] or both != known[b]:
                known[a], known[b], grew = set(both), set(both), True
    rows: Dict[tuple, Dict[int, int]] = defaultdict(dict)
    bad = set()
    for (row, i), sv in known.items():
        k = R.line_of(of_row[row], next(iter(sv))) if len(sv) == 1 else None
        if len(sv) > 1 or k is not None and k in rows[row].values():
            bad.add(row)
        elif k is not None:
            rows[row][i] = k
    rows = {r: v for r, v in rows.items() if v and r not in bad}
    # a row whose pipes are those of a row over or under it stands the same way round
    way = {r: R.way_round(v, len(of_row[r].group)) for r, v in rows.items()}
    return rows, {**{r: w for r, w in way.items() if w}, **{r: "no" for r in bad}}, _alike_rows(rows, {r: m for r, m in of_row.items() if r not in bad}, ends)


def _row_note(m: _Mark) -> Tuple[int, int, List[str]]:
    """(the circles the plan draws in this pipe's row, the pipes its note names, the lines of the note)."""
    r = m.rows[0] if m.rows else {}
    ls = [str(x) for x in r.get("note_lines") or ()] or [p["text"] for p in Z.note_lines(r)]
    return int(r.get("row_size") or 0), len(ls), ls


def _same_rows(here: List[_Mark], lows: List[_Mark], pair: Dict[int, int], sh: Optional[dict], ppi: float) -> Tuple[Dict[tuple, Tuple[float, str]], Dict[tuple, Tuple[float, str]]]:
    """The rows of this floor of which no pipe stands over one of the floor below, and the rows down there that go up under none of this floor's, when the one lists
    the same services as the other and they stand near, each the only one for the other: {row: (how far in inches, the other's sheet)}, of this floor and of that."""
    if not sh:
        return {}, {}
    met, rows = (set(pair), set(pair.values())), ({}, {})
    for k, ms in enumerate((here, lows)):
        for i, m in enumerate(ms):
            if m.group and _row_of(m) and (Z.UP if k else Z.DOWN) in (m.ways or ()):
                rows[k].setdefault(_row_of(m), []).append((i, m))
    alone = [{r: g for r, g in rs.items() if not any(i in met[k] for i, _m in g)} for k, rs in enumerate(rows)]
    mid = lambda g: tuple(sum(m.at[a] for _i, m in g) / len(g) for a in (0, 1))
    near = [(math.hypot(mid(q)[0] - sh["dx"] - mid(m)[0], mid(q)[1] - sh["dy"] - mid(m)[1]) / ppi, r, s) for r, m in alone[0].items() for s, q in alone[1].items() if len(m) == len(q) and sorted(m[0][1].group) == sorted(q[0][1].group)]
    near = [t for t in near if t[0] <= ROW_STEP_IN]
    one = [t for t in near if sum(1 for u in near if u[1] == t[1]) == 1 == sum(1 for u in near if u[2] == t[2])]
    return {r: (d, alone[1][s][0][1].sheet) for d, r, s in one}, {s: (d, alone[0][r][0][1].sheet) for d, r, s in one}


def _named_apart(m: _Mark, q: Optional[_Mark], surely: bool = False) -> bool:
    """Both plans name the pipe at this place, and no name of the one can be one of the other. `surely`: or only perhaps, which is not enough to take a size over."""
    if q is None or not m.tags or not q.tags:
        return False
    return not RT.surely(m.tags, q.tags) if surely else RT.relation(m.tags, q.tags) in (None, RT.TAIL)


def _words(ways: Optional[Sequence[str]]) -> str:
    return {(Z.UP, Z.DOWN): "UP & DN", (Z.UP,): "UP", (Z.DOWN,): "DN"}.get(tuple(ways or ()), "no direction")


def _drop_alone(m: _Mark) -> bool:
    """Whether DROP is the only word of the note that takes this pipe down."""
    ls = [p["text"] for r in m.rows or () for p in Z.own_lines(r, m.service) if Z.DOWN in p["ways"]]
    return bool(ls) and m.ways == (Z.DOWN,) and all(re.search(r"\bDROPS?\b", t) and not re.search(r"\b(?:DN|DOWN)\b", t) for t in ls)


def _says(m: _Mark) -> str:
    """What a plan says of a pipe's way. A note that prints a way the app could not give to this pipe does not print none."""
    if m.ways:
        drop = next((d for r in m.rows or () for d in [DR.read_by_picture(r)] if d), None)
        return drop or ("DROP" if _drop_alone(m) else _words(m.ways))
    texts = [t for r in m.rows or () for t in [*(r.get("note_lines") or ()), *(x for ls in (r.get("note_strokes") or {}).values() for x in ls or ()), *(v for v in (r.get("note_ocr") or {}).values() if v)]]
    return "a direction the app could not read for this pipe" if any(re.search(r"\b(?:UP|DN|DOWN)\b", Z._plain(t)) for t in texts) else _words(None)


def _id(floor: str, m: _Mark, at) -> str:
    return hashlib.sha1(f"{floor}|{m.service or '/'.join(m.group or ())}|{'+'.join(sorted(m.tags))}|{round(at[0])}|{round(at[1])}".encode()).hexdigest()[:12]


def _tag_lost(m: _Mark) -> bool:
    """A tag points at the pipe and its name could not be read. A pipe end with a note of its own has no tag."""
    return bool(m.rows) and not m.tags and not all(r.get("end_note") for r in m.rows)


def _tag_of(m: _Mark) -> str:
    return "/".join(m.tags) or ("a riser whose tag could not be read" if _tag_lost(m) else "a pipe without a tag")


def _a(what: str) -> str:
    return ("an " if what[:1].lower() in "aeiou" else "a ") + what


_VTR = re.compile(r"\bV\.?\s?T\.?\s?R\b|\bVENT\b")


#: a pipe that ends at a drain of the floor above: UP TO AD, 4" UP TO RD/ORD
_TO_A_DRAIN = re.compile(r"\bTO\s+(?:THE\s+)?(?:(?:FD|AD|RD|ORD|OD|TD|DD|PD)\b|[A-Z ]*DRAIN)")


def _to_the_roof(m: _Mark) -> Tuple[str, bool]:
    """(the line of a pipe's note that says it goes through the roof, whether the plan says that it is a vent)."""
    ls = [p["text"] for r in m.rows for p in Z.note_lines(r) if p.get("through_roof")]
    return (ls[0] if ls else "THRU ROOF"), m.service == "vent" or any(_VTR.search(t.upper()) for t in ls)


def _says_up(m: _Mark) -> str:
    if m.rows and all(r.get("end_note") for r in m.rows):
        return f"{m.sheet} says \"{'; '.join(m.rows[0]['note_lines'])}\" with an arrow to this pipe end"
    return f"{m.sheet} says UP"


def _name(m: _Mark) -> str:
    sv = _WORD.get(m.service, m.service) or ("one of " + ", ".join(m.group) if m.group else "pipe")
    return f"{sv} {'/'.join(m.tags)}".strip() + (" (its tag could not be read)" if _tag_lost(m) else "")


def _no_way(m: _Mark) -> str:
    """Why no way is known of a mark, in the words of its own note."""
    r = m.rows[0] if m.rows else {}
    return NT.said_between(r) or Z.no_way(r)


def _outside(outline, at, ppi: float) -> float:
    """How far (inches) a point stands outside the floor's columns and walls; 0 inside, or when too few of them were read to say where the floor ends."""
    if outline is None:
        return 0.0
    d, inside = _dist(outline, at)
    return 0.0 if inside else d / ppi


def _off_the_edge(edge, at, ppi: float) -> float:
    """How far (inches) a point stands outside the outer walls (lib.plan_sleeve_shafts.edge_of); 0 inside, or when they were not read."""
    if not edge:
        return 0.0
    from shapely.geometry import Point
    return min(q.distance(Point(*at)) for q in edge) / ppi


def _own_drop(m: _Mark) -> Optional[Dict[str, Any]]:
    """The drop this very pipe is, when its own line is known and says that it ends at its fixture."""
    r = m.rows[0] if m.rows else {}
    ends = [t for t in r.get("drops_end") or () if (Z.parse_line(t) or {}).get("service") in (None, m.service)]
    if m.group:                                                # one of a row: its own line, when the plans show it
        ends = [R.lines(r)[i]["text"] for i in R.drops(r) if m.shown and R.can_order(m) and i == m.shown[0]]
    elif not ends or any(p and p["ways"] for x in m.rows for p in Z.own_lines(x, m.service)):
        return None
    line = ends[0] if ends else None
    return {"line": line, "sheet": r.get("plumbing_sheet"), "said": r["drops_said"][line], "called": line in r["drops_called"], "sheets": list((r.get("drops_by") or {}).get(line) or ()),
            "ask": line in (r.get("drops_ask") or ())} if line else None


def _own_open_drop(m: _Mark) -> Optional[Dict[str, Any]]:
    """The drop this very pipe is, when its own line is known and a person can say whether it ends here. A pipe of a row whose own line is not known is none: the question of the row comes first."""
    if not m.service and m.group and not (m.shown and R.can_order(m)):
        return None
    for r in m.rows or ():
        for line in r.get("drops_open") or ():
            sv = (Z.parse_line(line) or {}).get("service") or r.get("tag_system")
            mine = R.lines(r)[m.shown[0]]["text"] == line if m.group and m.shown and len(R.lines(r)) > m.shown[0] and R.lines(r)[m.shown[0]] else sv == m.service
            if mine and line in (r.get("drops_ask") or ()):
                return {"line": line, "sheet": r.get("plumbing_sheet"), "sheets": [], "ask": True, "service": sv}
    return None


def _drop_on(m: _Mark) -> Optional[Dict[str, str]]:
    """The drop this very pipe is, when its own line is known and the drawings show that it goes on through the slab: {"line", "why"}."""
    for r in m.rows or ():
        for line, why in (r.get("drops_on") or {}).items():
            own = R.lines(r)[m.shown[0]] if m.group and m.shown and len(R.lines(r)) > m.shown[0] else None
            if own["text"] == line if own else m.service and ((Z.parse_line(line) or {}).get("service") or r.get("tag_system")) == m.service:
                return {"line": line, "why": why}
    return None


def _open_drops(m: _Mark) -> List[Tuple[str, str]]:
    """Why the hole of a pipe that is called a drop is to be confirmed (lib.plan_drops): [(in a few words, whole)], of its own line, or of a line that may be its own."""
    out: Dict[str, List[str]] = defaultdict(list)
    for r in m.rows or ():
        for line, why in (r.get("drops_open") or {}).items():
            sv, few = (Z.parse_line(line) or {}).get("service") or r.get("tag_system"), (r.get("drops_short") or {}).get(line) or why
            if sv == m.service or not m.service and sv in (m.left or m.group or (sv,)):
                out[few if m.service else few.partition(":")[0] + " in this row: may end here"].append(why if m.service else f"one of the pipes of this row: {why}")
    return [(few, "; ".join(dict.fromkeys(v))) for few, v in out.items()]


def _one_is_a_drop(m: _Mark) -> Optional[Dict[str, str]]:
    """What is said of a pipe of a row whose other pipes all go down, when some lines of its note are drops and the drawings do not say which circle they are."""
    r = m.rows[0] if m.rows else {}
    ls = R.lines(r)
    ends, down = R.drops(r), [i for i, p in enumerate(ls) if p and Z.DOWN in p["ways"]]
    if not ends or not down or None in ls or len(ends) + len(down) != len(ls) or int(r.get("row_size") or 0) != len(ls) or m.shown:
        return None
    n, k = len(ls), len(ends)
    say = " and ".join(dict.fromkeys(f'"{ls[i]["text"]}"' for i in ends))
    return {"drops": (k, n), "text": f"{m.sheet} draws {n} pipes side by side for {'/'.join(m.tags) or m.read_tag or 'one riser'}: {len(down)} of them go through this slab ({', '.join(ls[i]['text'] for i in down)})",
            "doubt": f"{'one' if k == 1 else str(k)} of these {n} is a drop ({say}) and gets no hole: which one, the drawing does not say" if k == 1 else
                     f"{k} of these {n} are drops ({say}) and get no hole: which ones, the drawing does not say",
            "called": DR.together([r["drops_said"][ls[i]["text"]] for i in ends if ls[i]["text"] in r["drops_called"]])}


def _said_of_drops(S: _Set, floor: str, here: Sequence[_Mark], answers: Dict[str, Any], ppi: float, ask: bool = True) -> Dict[int, Tuple[dict, Optional[dict]]]:
    """{the pipe: (the drop it is, what a person said of it)} of the drops of a floor that a person can settle. Those nobody settled go into the set's one question (S.drop_asks); not
    those of a plan that is only looked at for the floor over it (`ask`)."""
    mine = {i: d for i, m in enumerate(here) for d in [_own_drop(m) or _own_open_drop(m)] if d and d["ask"]}
    if not mine:
        return {}
    spots = {i: DR.spot(floor, here[i].service or d.get("service"), here[i].at, "/".join(here[i].tags) or here[i].read_tag or None, d["line"], d["sheet"], LK.note_of(here[i])) for i, d in mine.items()}
    out = {}
    for (i, d), a in zip(mine.items(), SD.of(answers, DR.QUESTION, list(spots.values()), ppi)):
        w = SD.who(answers, a[1]) if a else {}
        by, day = str(w.get("by") or "a person"), _day_said(w.get("at"))
        told = {"said": a[0], "by": by, "day": day, "who": by + (f", {day}" if day else "")} if a and a[0] in ("ends", "through") else None
        if told is None and ask:
            S.drop_asks.append((a[1] if a else None, spots[i]))
        out[i] = (d, told)
    return out


def _ends_there(S: _Set, floor: str, marks: Sequence[_Mark], answers: Dict[str, Any], ppi: float) -> set:
    """The pipes of a floor that its own sheet draws as a DROP without a hole."""
    said = _said_of_drops(S, floor, marks, answers, ppi, ask=False)
    out = set()
    for j, m in enumerate(marks):
        drop, told = said.get(j) or (_own_drop(m), None)
        if told["said"] == "ends" if told else drop and drop.get("said"):
            out.add(j)
    return out


def _day_said(stamp: Any) -> str:
    from lib import plan_sleeve_sheet as SH
    return SH.day_words(stamp) if stamp and SH.day_of(stamp) else ""


def _ask_of_drops(S: _Set, docs: List[Dict[str, Any]], answers: Dict[str, Any]) -> None:
    """The one question of all the drops nobody settled, on each floor that has one of them."""
    by: Dict[Optional[str], List[dict]] = defaultdict(list)
    for qid, s in S.drop_asks:
        by[qid].append(s)
    for qid, spots in by.items():
        q = DR.question(qid or SD.next_id(answers, DR.QUESTION), spots, S.storeys, "" if qid else SD.again(answers, DR.QUESTION, len(spots)))
        for d in docs:
            here = [s for s in spots if s["floor"] == d["floor"]["key"]]
            if here:
                ppi = d["frame"].get("ppi") or 1.0
                d["questions"].append(dict(q, sleeve_nos=[x["no"] for x in d["sleeves"] if any(math.dist(x["at_pt"], s["at_pt"]) <= ONE_PIPE_IN * ppi for s in here)]))
                d["status"] = "partial" if d["status"] == "ready" else d["status"]


def _outline(members: Sequence[dict], least: int = YARD_MEMBERS):
    if len(members) < least:
        return None
    from scipy.spatial import ConvexHull, QhullError
    P = np.array([p for m in members for p in m["polygon_pt"]], float)
    try:
        return P[ConvexHull(P).vertices]
    except (QhullError, ValueError):
        return None


def _through(S: _Set, floor: str, frame: str, ppi: float, answers: Dict[str, Any], members: Sequence[dict] = ()):
    """(the pipes that go through this slab, what is not placed, the questions, notes, .., the ledger: the end of every mark)"""
    below = S.below(floor)
    here = L.one_place(_one_pipe([m for m in S.marks.get(floor, ()) if m.page == frame], ppi), ONE_PIPE_IN * ppi)
    lows = _one_pipe([m for m in S.marks.get(below, []) if m.aside != "comes"], ppi) if below else []
    sh, notes = None, []
    low_name = "the underground plan" if below == BELOW_SLAB else f"the plan of {the_floor(below)}" if below else None
    if lows:
        sh = S.shift(frame, lows[0].page)
        if sh is None:
            notes.append(f"{low_name[0].upper() + low_name[1:]} could not be laid under this one, so a pipe is judged by this floor's plan alone.")
    elif below is None:
        i = S.storeys.index(floor)
        gone = f"No plumbing plan of {the_floor(S.storeys[i - 1])} was read" if i and S.storeys[i - 1] in S.missing else "No plan of what is below this floor was read"
        notes.append(gone + ", so a pipe is judged by this floor's plan alone" + (": a pipe that only the missing plan shows coming up through this slab is not in this drawing." if i and S.storeys[i - 1] in S.missing else "."))
    step, laid, over = _over(here, lows, sh, ppi)
    S.step_in[floor] = off = math.hypot(step["dx"], step["dy"]) / ppi if step and math.hypot(step["dx"], step["dy"]) / ppi > STEP_SAID_IN else 0.0
    if off:
        notes.append(f"The plumbing plans of this floor and of the floor below stand {feet(off)} apart: {step['n']} pipes of the one stand off those of the other by that same step. The pipes were told "
                     "by it, and one of the two plans may be that much off its place: measure a riser on the floor first.")
    pair = _pairs(here, lows, laid, ppi) if sh else {}
    pair.update({i: j for i, (j, _d) in over.items()})
    for i, j in pair.items():                                  # the letters of its note were not read here, and the same tag stands under it with them
        if not here[i].service and not here[i].group and lows[j].service:
            here[i] = _Mark(**dict({n: getattr(here[i], n) for n in _Mark.__slots__}, service=lows[j].service))
    given, sh = sh, laid                                       # from here on the lower plan is held where its pipes stand under this floor's
    book = L.Ends(S.book, S.book.of[floor] + _from_below(S, below))
    # a mark that was read as a pipe on one sheet and could not be read on the other of the same floor is that pipe
    again = [(x, m) for x in S.loose.get(floor, ()) if x.get("mark") and x.get("at_arch") and _page(x["row"]) == frame for m in here if math.dist(m.at, x["at_arch"]) <= ONE_PIPE_IN * ppi]
    for x, m in again:
        m.ids = m.ids + x["ids"]
    go, no, ask, ends = [], [], [], []
    lowest = floor == S.storeys[0]
    outline = _outline(members)
    # the outer walls of the architect's plan, where no framing says where the floor ends: when every riser of the floor stands within them
    edge = S.edge(frame, ppi, [m.at for m in here if m.kind == "riser"]) if outline is None and any(m.kind == "area drain" for m in here) else None
    unused = [f"{x['sheet']} was not used ({PC.after_its_name(x['sheet'], x['why_not'])})" for x in S.sheets[floor].values() if x["why_not"]]

    def add(m, q, basis, text, at, far=None, doubt=None, drops=None, dropped=None):
        i = _id(floor, m, at)
        there = next((g for g in go if m.floor != g["m"].floor and math.dist(g["at"], at) <= ONE_PIPE_IN * ppi and _alike(g["m"], m)), None)
        if there is not None:                                  # the pipe of the floor below and this floor's own at one spot: one hole
            there["low"] = there["low"] or m
            book.give(m.ids, L.HOLE, there["id"])
            return
        go.append({"m": m, "low": q, "basis": basis, "text": text, "at": at, "id": i, "far": far, "doubt": doubt, **({"drops_in_row": drops} if drops else {}), **({"drop_said": dropped} if dropped else {})})
        book.give(m.ids + (q.ids if q else []), L.HOLE, i)

    def stays(m, reason, at_sheet=None, settled=False, count=1, asked=None, drop=None, said=None):
        """`settled`: the drawings show that no hole of this slab is missing by it (it starts here, or the pipe's own hole is on the plan). `drop`: it is drawn as a drop without a hole."""
        book.give(m.ids, L.ASKED if asked else L.NAMED, asked or reason)
        no.append({"tag": "/".join(m.tags) or (m.read_tag if drop else None) or None, "service": m.service or (", ".join(m.group) if m.group else None), "count": count, "sheet": m.sheet,
                   "at_sheet_pt": [round(v, 2) for v in at_sheet or m.sheet_at], "at_pt": [round(v, 2) for v in m.at] if m.page == frame else None, "reason": reason, "settled": settled, "mark": False, **({"asked": asked} if asked else {}), **({"drop": drop} if drop else {}), **({"said": said} if said else {})})

    def question(m, q, text, at, also=(), doubt=None):
        """`also`: another reading of the same riser (a tag whose arrow was lost) that ends as this mark does. `doubt`: what stays unsure after a yes."""
        qid = FN.ident(answers, floor, lambda f: "pass:" + _id(f, m, at))
        a = str(answers.get(qid) or "").lower()
        if a == "yes":
            add(m, q, "person", "a person said it goes through this floor's slab", at, doubt=doubt)
        elif a == "no":
            stays(m, "a person said it does not go through this floor's slab", settled=True, said="no")
        else:
            ask.append({"id": qid, "text": f"Does the {_name(m)} go through the {_slab(floor)}?", "why": text, "sleeve_nos": [], "choices": None, "at_pt": [round(v, 2) for v in at], "answer": None, "tags": list(m.tags),
                        "service": m.service, "looks": [_mark_shown(S, m, floor, at)]})
            stays(m, text, asked=qid)
        book.give(also, *book.end[m.ids[0]])

    here_words = f"the plan of {the_floor(floor)}"
    def none_there(m, at, low):
        """What the other plan (`low`: the floor below; else this floor's own) draws within reach of a place where no pipe was found for `m`: looked up, never supposed."""
        dx, dy = (sh["dx"], sh["dy"]) if low else (0.0, 0.0)
        reach = (SAME_PIPE_IN + sh["err_in"]) * ppi
        near = [x for x in (lows if low else here) if math.dist((x.at[0] - dx, x.at[1] - dy), at) <= reach]
        unread = [x for x in S.loose.get(below if low else floor, ()) if x.get("at_arch") and _page(x["row"]) == (lows[0].page if low else frame) and math.dist((x["at_arch"][0] - dx, x["at_arch"][1] - dy), at) <= reach]
        kin = [x for x in near if _alike(m, x)]
        said = f"{low_name if low else here_words} draws "
        if kin:
            return said + f"{'one pipe' if len(kin) == 1 else f'{len(kin)} pipes'} of its kind within {SAME_PIPE_IN:.0f} in of the place, and {'it is' if len(kin) == 1 else 'they are'} matched to another pipe there"
        what = list(dict.fromkeys(_name(x) for x in near if x.service or x.group))[:3] + ["a pipe that could not be told"] * bool(unread or any(not x.service and not x.group for x in near))
        return said + f"nothing of its kind within {SAME_PIPE_IN:.0f} in of the place" + (f", only {' and '.join(what)}" if what else "")
    def tag_there(m) -> Optional[str]:
        """The tag of this riser on the floor below whose arrow ends right here, where no pipe of its kind was found on that plan."""
        for x in S.loose.get(below, ()) if sh and lows else ():
            r = x["row"]
            reg = r.get("registration") or {}
            if x.get("mark") or not _same_tag(r, m) or r.get("tag_system") != m.service or not r.get("leader_tip") or not reg.get("usable") or r.get("placement_refused") or _page(r) != lows[0].page:
                continue
            tip, ways = to_arch(*r["leader_tip"], reg), Z.ways_of(r, m.service)
            if Z.UP in (ways or ()) and math.dist((tip[0] - sh["dx"], tip[1] - sh["dy"]), m.at) <= (SAME_PIPE_IN + sh["err_in"]) * ppi:
                return f"{r.get('plumbing_sheet')}, the floor below, has its tag with {_words(ways)} and an arrow that ends here, and no {_WORD.get(m.service, m.service)} pipe was found at the arrow's point there"
        return None
    def apart(m, others):
        """How far the same tag and service stands from here on the other floor's plan (in); None when that plan does not draw it."""
        d = [math.hypot(o.at[0] - sh["dx"] - m.at[0], o.at[1] - sh["dy"] - m.at[1]) / ppi for o in others if RT.same(o.tags, m.tags) and _alike(m, o)] if sh else []
        return min(d) if d else None
    def listed_below(i, m):
        """The mark below of another pipe of this one's riser group, when the note down there lists the whole group without this service."""
        r = m.rows[0] if m.rows and m.rows[0].get("riser_group") else None
        for k, x in enumerate(here if r else ()):
            o = x.rows[0] if x.rows else {}
            if k != i and k in pair and o.get("riser_group") and o.get("tag_at") == r.get("tag_at") and x.sheet == m.sheet:
                low = lows[pair[k]]
                if low.rows and low.rows[0].get("riser_group") and m.service not in (low.rows[0].get("group_systems") or ()):
                    return low
        return None
    def hole_at_other(m):
        """How far away (in) another mark of this riser stands over the pipe that comes up from the floor below, when that floor sends up no second one."""
        if not sh or not m.tags or any(k not in below_met and RT.same(x.tags, m.tags) and _alike(m, x) and Z.UP in (x.ways or (Z.UP,)) for k, x in enumerate(lows)):
            return None
        d = [math.dist(x.at, m.at) / ppi for k, x in enumerate(here) if x is not m and k in pair and not x.group and RT.same(x.tags, m.tags) and _alike(m, x)
             and Z.UP in (lows[pair[k]].ways or ()) and (not x.ways or Z.DOWN in x.ways)]
        return min(d) if d else None
    below_met = set(pair.values())
    under = []
    blind_below = None if sh or lowest else f"no plan of the floor below could be held against it: only {here_words} shows that it goes through"
    # the tags of this floor whose arrow led to no pipe; and those of them a question speaks of
    lost, used = [x for x in S.loose.get(floor, ()) if not x.get("mark") and not x["row"].get("placement_refused")], []
    surplus = _surplus(here, pair, lows)
    beside = {i: {j for j, q in enumerate(lows) if (_alike(m, q) or _no_name(q)) and math.dist(m.at, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])) <= (SAME_PIPE_IN + sh["err_in"]) * ppi} for i, m in enumerate(here) if sh and _row_of(m)}
    row_up, row_low = _same_rows(here, lows, pair, sh, ppi)
    row_by = R.settled_by_below(here, lows, over, _row_of, low_name, beside) if sh else {}
    dropped = _said_of_drops(S, floor, here, answers, ppi)
    for i, m in enumerate(here):
        q = lows[pair[i]] if i in pair else None
        # this mark and the others the plan draws for the same tag
        others = [k for k, x in enumerate(here) if k != i and x.shared and x.row == m.row] if m.shared else []
        two = f"{m.sheet} draws {len(others) + 1} marks for {_name(m)} with one tag and one note, {_says(m)}" if others else ""
        aside = f"{m.sheet} draws {len(others) + 1} marks with one tag and one note, {_says(m)}: the riser steps aside on this floor, and its other mark is the one that stands over the pipe below"
        drop, told = dropped.get(i) or (_own_drop(m), None)
        if told and told["said"] == "through":
            add(m, q, "person", f"{drop['sheet']} says \"{drop['line']}\", and {told['by']} said{' on ' + told['day'] if told['day'] else ''} that it goes on through the {_slab(floor)}", m.at, dropped={"line": drop["line"], "by": told["who"]})
        elif told and told["said"] == "ends":
            stays(m, f"{drop['line']} on {drop['sheet']}: ends at the fixture, so no hole; confirmed by {told['who']}", settled=True, drop={"line": drop["line"], "state": "person", "sheets": [], "by": told["who"]})
        elif drop and drop.get("said"):
            stays(m, drop["said"], settled=not drop["called"], drop={"line": drop["line"], "state": "called" if drop["called"] else "ends", "sheets": drop["sheets"]})
        elif m.kind in ("drain", "floor drain", "area drain", "roof drain") or m.through:
            what = {"drain": "floor drain", "pipe": "pipe"}.get(m.kind, m.kind if "drain" in str(m.kind) else "pipe")
            ground = "drain" in str(m.kind) and m.kind != "roof drain" and floor not in H.ROOFS
            off = (_outside(outline, m.at, ppi) if outline is not None else _off_the_edge(edge, m.at, ppi) if m.kind == "area drain" else 0.0) if ground else 0.0
            ends_at = "columns and walls of this floor" if outline is not None else "outer walls the architect draws"
            if off > YARD_IN and lowest:                       # nothing is under this floor: beside the building there is ground, not a slab
                stays(m, f"{m.sheet} draws {_a(what)} here, {feet(off)} outside the {ends_at}: it stands in the yard, in the ground, and has no hole in the slab", settled=True)
            elif off > YARD_IN:
                question(m, None, f"{m.sheet} draws {_a(what)} here, {feet(off)} outside the {ends_at}: a drain in the yard or in the ground has no hole in the slab", m.at)
            elif m.kind == "area drain" and ground and outline is None and edge is None:
                question(m, None, f"{m.sheet} draws an area drain here, and neither a framing plan nor the architect's walls could be read to show where this floor ends: it may stand in the yard, where there is no slab", m.at)
            else:
                add(m, q, "drain", f"{m.sheet} draws {_a(what)} here: its outlet goes through the slab it stands on", m.at)
        elif m.group and q is None and (m.ways and Z.DOWN in m.ways or Z.DOWN in (m.some or ())) and i in surplus:
            stays(m, surplus[i])
        elif m.group and Z.DOWN in (m.some or ()):
            got = row_by.get(i)
            one = _one_is_a_drop(m) if got is None or got["what"] == "open" else None
            m = _narrowed(m, got) if got and not one else m
            if one:
                low = got["low"] if got and got["low"] is not None and Z.UP in (got["low"].ways or ()) + tuple(got["low"].some or ()) else None
                add(m, low, "both_floors" if low is not None else "up_dn_note", one["text"], m.at, doubt=". ".join([one["doubt"], *one["called"]]), drops=(*one["drops"], bool(one["called"])))
            elif got is None:
                stays(m, f"{m.sheet} draws a row of pipes side by side for {'/'.join(m.tags) or 'one riser'} and says that only some of them go down; which ones, the drawing does not say"
                      + (f" ({low_name} could not be laid under this one)" if lows and not sh else ""))
            elif got["what"] == "comes":
                add(m, got["low"], "both_floors", got["why"], m.at, doubt=None if got["sure"] else f"the note of the pipes that {got['low'].sheet}, the floor below, draws at this place could not be read: they are told by their places alone" if _no_name(got["low"]) else f"{got['low'].sheet}, the floor below, says that only some of the pipes of its row go up, not which ones")
            else:
                stays(m, got["why"], settled=got["what"] == "starts")
        elif m.kind == "pipe" and m.ways == (Z.DOWN,) and q is None:
            ends.append(m)                                     # a fixture's own outlet may carry such a note
        elif (end := _ends_at(m)) and not (q is not None and Z.UP in (q.ways or ())) and not _open_drops(m):
            says = f"the note of {_tag_of(m)} on {m.sheet} says \"{end['line']}\""
            if end["kind"] == "fixture" and sh and q is None:
                stays(m, f"{says}: it goes down to a fixture, and {none_there(m, m.at, True)}", settled=True)
            else:
                question(m, q, says + {"fixture": ": it goes down to a fixture. Whether that is on this floor or under it, the drawing does not say", "wall": ": it goes down in a wall. Whether it goes on through the slab, the drawing does not say",
                                       "unknown": ": what it goes down to could not be understood"}[end["kind"]], m.at)
        elif m.aside == "goes" and others:
            stays(m, aside, settled=True)
        elif q is None and (m.ways is None or m.ways == (Z.UP,) and m.unsure) and (off := hole_at_other(m)) is not None:
            stays(m, f"{m.sheet} draws this riser in two places. The pipe that comes up from the floor below stands under the other one, {feet(off)} away: this floor's hole is there, and no second pipe of its name comes up", settled=True)
        elif q is not None and m.ways == (Z.UP,) and q.ways == (Z.DOWN,):
            question(m, q, f"the two plans disagree: {m.sheet} says UP and {q.sheet}, below, says DN", m.at)
        elif q is not None and m.ways == (Z.UP,) and _named_apart(m, q):
            question(m, q, f"{m.sheet} says that {'/'.join(m.tags)} goes up, and {q.sheet}, the floor below, draws {'/'.join(q.tags)} at the same place with {_says(q)}: "
                           "whether they are one pipe, the drawings do not say", m.at)
        elif q is not None and (m.ways and Z.DOWN in m.ways or q.ways and Z.UP in q.ways):
            open_ = others and m.aside is None and (any(k in pair for k in others) or any(here[k].ways and Z.DOWN in here[k].ways for k in others))
            n, k, ls = _row_note(m)
            row = f"{m.sheet} draws {n} circles in this row and its note names {k} pipe{'s' if k != 1 else ''} ({', '.join(ls[:6])}): which of them are pipes, the drawing does not say" if m.group and n > k > 0 else None
            row = row or _own_line_against(m, q)
            add(m, q, "both_floors", f"{m.sheet} says {_says(m)} and {q.sheet}, the floor below, draws it at the same place and says {_says(q)}", m.at,
                doubt=two + ": if the riser only steps aside on this floor, one of them is no hole" if open_ else row)
        elif others and m.ways and Z.DOWN in m.ways:
            if m.aside == "comes":
                add(m, None, "up_dn_note", f"{two}; {m.aside_how} shows that it comes up here and goes on at the other", m.at,
                    doubt=f"{two}, and only {m.aside_how} shows that this one goes down" + (f"; the pipe that {low_name} draws stands nearer to the other mark" if any(k in pair for k in others) else ""))
            elif any(k in pair for k in others):
                stays(m, aside, settled=True)
            else:
                question(m, None, two + ": it does not say which of them goes down", m.at)
        elif m.ways and Z.DOWN in m.ways and Z.UP in m.ways and (arrow := _lost_arrow(m, lost)):
            used.append(arrow)
            question(m, None, f"{m.sheet} says {_says(m)} at a tag with more than one arrow, and one of the arrows could not be followed to a pipe: this mark may be the one from which the riser goes on up, "
                              "and the hole of this slab may be at the other", m.at, also=arrow["ids"])
        elif m.ways and Z.DOWN in m.ways:
            far = apart(m, lows)
            if sh and any(_one_tag(m, x) and math.dist(m.at, (x.at[0] - sh["dx"], x.at[1] - sh["dy"])) <= (SAME_PIPE_IN + sh["err_in"]) * ppi for x in lows):
                far = None                                     # the floor below draws this very riser here too, with the line of another service: it is not "away"
            tail = "" if not sh else (f"; {low_name} draws the same riser {feet(far)} away" if far is not None else
                                      f"; {tag_there(m) or none_there(m, m.at, True)}")
            add(m, None, "up_dn_note", f"{m.sheet} says {_says(m)}{tail}", m.at, far,
                doubt=(f"{row_up[_row_of(m)][1]}, the floor below, draws a row of the same pipes going up {feet(row_up[_row_of(m)][0])} from this one, and nothing under it: they are probably these pipes, and the two plans do not agree on their place"
                       if _row_of(m) in row_up else None) or tag_there(m) or _drawn_drop(m) or (None if _open_drops(m) else f"{m.sheet} says {_says(m)}, and {none_there(m, m.at, True)}: only this floor's plan shows that it goes through") if sh and far is None else _drawn_drop(m) or (None if _open_drops(m) and _only_drops(m) else blind_below))
        elif m.ways == (Z.UP,) and floor in H.ROOFS and (m.through_roof or m.service == "vent"):
            line, vent = _to_the_roof(m)
            add(m, q, "up_dn_note", (f"{m.sheet} draws a vent that goes up from the roof" if vent else f"{m.sheet} draws {_name(m)} here and says \"{line}\"") + ": it comes through the roof's slab", m.at,
                doubt=f"{none_there(m, m.at, True)}: this may be the far end of a pipe that comes up elsewhere and steps aside on the roof, and then it is no hole" if sh and q is None else blind_below if q is None else None)
        elif m.ways == (Z.UP,):
            twin = [x for x in lows if RT.same(x.tags, m.tags) and _alike(m, x) and Z.UP in (x.ways or ())] if q is None and sh else []
            if m.unsure and q is None:
                question(m, None, f"{_says_up(m)}, and {m.unsure}: it may say that the pipe goes down too", m.at)
            elif twin:
                stays(m, f"{_says_up(m)}: from this mark the riser goes on through the slab above. {twin[0].sheet}, the floor below, draws it going up {feet(apart(m, lows) or 0.0)} away", settled=True)
            elif q is not None and not m.group:
                question(m, q, f"{_says_up(m)}, and {q.sheet}, below, draws it at the same place with {_says(q)}", m.at)
            elif lowest and below is None and m.service in ("sanitary", "storm") and not m.group:
                under.append(m)
                stays(m, f"{_says_up(m)}: it starts on this floor, on the lowest slab. A drain stack runs down to a main: if the main lies under the slab this one needs a hole, and no plan that could be used shows it")
            else:
                low_end = sorted((math.dist(x.at, m.at) / ppi, x.sheet, _says(x)) for x in here if x is not m and RT.same(x.tags, m.tags) and (_alike(m, x) or _one_tag(m, x)) and Z.DOWN in (x.ways or ()))
                tag_down = next((x["row"] for x in lost if RT.same(x["row"].get("tag_id"), m.tags) and x["row"].get("tag_system") == m.service and Z.DOWN in (Z.ways_of(x["row"], m.service) or ())), None)
                if low_end:                                    # the riser steps aside on this floor: its lower end stands elsewhere on this very plan
                    stays(m, f"{_says_up(m)}: from this mark the riser goes on through the slab above. {low_end[0][1]} draws the same riser with {low_end[0][2]} {feet(low_end[0][0])} away: what goes through this slab is told there", settled=True)
                elif tag_down is not None:
                    stays(m, f"{_says_up(m)}: from this mark the riser goes on through the slab above. {tag_down.get('plumbing_sheet')} has its tag with DN too, and the pipe of that tag was not found: it is listed by itself", settled=True)
                else:
                    stays(m, f"{_says_up(m)}: it starts on this floor and goes through the slab above, not this one", settled=True)
        elif m.ways is None and q is None and (base := listed_below(i, m)):
            stays(m, f"{base.sheet}, the floor below, lists the pipes of this riser and no {_WORD.get(m.service, m.service)} is among them: it starts on this floor", settled=True)
        elif m.scupper and q is None:
            stays(m, f"{m.sheet} says \"{m.scupper}\" at it: a scupper goes through the wall, not through the slab", settled=True)
        elif not m.tags and m.kind != "riser":
            ends.append(m)
        elif m.group:
            stays(m, f"{m.sheet} draws it here, and {_no_way(m)}")
        else:
            question(m, q, f"{m.sheet} draws it here, and {_no_way(m)}" + (f"; {q.sheet} below draws it at the same place, and {_no_way(q)}" if q else ""), m.at)
    left = O.claim(S, floor, frame, ppi, ends)
    for m in ends:                                             # a fixture's own: its end is written in when the outlets are placed
        if not any(m is q for q in left):
            book.give(m.ids, L.OUTLET, _id(floor, m, m.at))
    for m in [m for m in left if m.ways]:
        add(m, None, "up_dn_note", f"{m.sheet} says \"{'; '.join(m.rows[0]['note_lines'])}\" with an arrow to this pipe end", m.at,
            doubt=f"no tag stands at it, and {none_there(m, m.at, True)}: only its note shows that it goes through" if sh else blind_below)
    noted, left = [m for m in left if m.ways], [m for m in left if not m.ways]
    # a tag of this floor that says DN and whose arrow led to no pipe, and the riser of its name that the floor below sends up: one question, at the place below.
    # A pipe end without a tag that stands near there, alone of its service, is most likely the riser as this plan draws it: it is asked with it, not a second time
    tag_of: Dict[int, dict] = {}
    end_of: Dict[int, Tuple[_Mark, float]] = {}
    for j, q in enumerate(lows if sh else ()):
        if j in pair.values() or Z.UP not in (q.ways or ()) + tuple(q.some or ()) or q.through_roof and floor in H.ROOFS or any(g["m"].tags and RT.same(g["m"].tags, q.tags) and (_alike(g["m"], q) or _one_tag(g["m"], q)) and any(g["m"] is x for x in here) for g in go):
            continue
        x = next((x for x in lost if not any(x is y for y in used + list(tag_of.values())) and _same_tag(x["row"], q) and Z.DOWN in (Z.ways_of(x["row"], q.service) or ())), None)
        if x is None:
            continue
        tag_of[j] = x
        at = (q.at[0] - sh["dx"], q.at[1] - sh["dy"])
        near = sorted((math.dist(m.at, at) / ppi, k) for k, m in enumerate(left) if m.service == q.service and m.sheet == x["row"].get("plumbing_sheet") and not any(m is e for e, _d in end_of.values()))
        if near and near[0][0] <= TAG_END_IN and (len(near) == 1 or near[1][0] > 2 * near[0][0]):
            end_of[j] = (left[near[0][1]], near[0][0])
    left = [m for m in left if not any(m is e for e, _d in end_of.values())]
    _ends(left, answers, floor, add, stays, ask, "on a roof most often a vent, a gas pipe or a water pipe to equipment" if "roof" in floor or floor == "bulkhead" else "sinks, branches in walls" if len(left) + len(noted) < len(ends) else "toilet outlets, branches in walls", ppi)
    for i, j in pair.items():                                  # the pipe below is the pipe of this floor it stands under: one end for both
        for e in [book.end.get(k) for k in here[i].ids[:1]]:
            book.give(lows[j].ids, *(e or (L.NAMED, L.NO_END)))
    short = {}
    for m in here:
        n, k, ls = _row_note(m)
        if _row_of(m) and 0 < n < k and Z.DOWN in (m.ways or ()) + tuple(m.some or ()) and short.setdefault(_row_of(m), m) is m:
            row = [x for x in here if _row_of(x) == _row_of(m)]
            by = lambda p: min(math.dist(p, x.at) for x in row) / ppi
            free = sorted({(round(x.at[0], 1), round(x.at[1], 1)) for x in here if not x.tags and x.kind in ("pipe", "riser") and x.sheet == m.sheet and x not in row}
                          | {(round(x["at_arch"][0], 1), round(x["at_arch"][1], 1)) for x in S.loose.get(floor, ()) if x.get("mark") and x.get("at_arch") and x["row"].get("plumbing_sheet") == m.sheet and _page(x["row"]) == frame}, key=by)
            free = [p for p in free if ONE_PIPE_IN < by(p) <= BESIDE_IN][:k - n]
            for p in free:
                stays(m, f"{m.sheet} names {k} pipes here ({', '.join(ls[:6])}) and the arrow of the tag ends at {n} of them. It draws another circle {feet(by(p))} beside, which stands in this list or in a question under its own place: that may be the other pipe of this note")
            for _ in range(k - n - len(free)):
                stays(m, f"{m.sheet} names {k} pipes here ({', '.join(ls[:6])}) and draws {n + len(free)} circle{'s' if n + len(free) > 1 else ''}: where the other{'s' if k - n - len(free) > 1 else ''} go{'' if k - n - len(free) > 1 else 'es'} through the slab, the plan does not show")
    told = set()
    for x, plan, low in [(m, S.marks.get(floor, ()), False) for m in here] + [(m, S.marks.get(below, ()), True) for m in (lows if sh else ())]:
        for p in _named_too(x, plan, ppi):
            if (Z.UP if low else Z.DOWN) not in (p["ways"] or (Z.UP, Z.DOWN)) or (tuple(x.tags), p["text"]) in told:
                continue
            at = (x.at[0] - sh["dx"], x.at[1] - sh["dy"]) if low else x.at
            if low and any(p["service"] and k.service == p["service"] and math.dist(k.at, at) / ppi <= BESIDE_IN for k in here):
                continue                                       # this floor's own plan draws it, and answers for it
            told.add((tuple(x.tags), p["text"]))
            no.append({"tag": "/".join(x.tags) or None, "service": p["service"], "count": 1, "sheet": x.sheet, "at_sheet_pt": [round(v, 2) for v in x.sheet_at], "at_pt": [round(v, 2) for v in at], "settled": False, "mark": False,
                       "reason": f"the note of {_tag_of(x)} on {x.sheet}{', the floor below,' if low else ''} names one more pipe, \"{p['text']}\", and its arrow ends at the {_WORD.get(x.service, x.service)} pipe alone: where the "
                                 f"{Z.said(p['inches'])} pipe goes through this slab, the plan does not show"})
    if under:
        tags = sorted({t for m in under for t in m.tags})
        notes.append(f"CHECK THE LOWEST SLAB: {len(under)} drain stack{'s' if len(under) > 1 else ''} marked UP ({', '.join(tags) or 'no tag'}) may run down to a main under the slab. No plan that could be used "
                     "shows where, so no hole is drawn for them.")
    taken = set(pair.values())
    rows_said = set()
    if sh:
        hangs = _ends_there(S, below, lows, answers, ppi) - taken
        for j, q in enumerate(lows):
            if j in hangs:                                            # it hangs from the ceiling under this slab and is told on its own floor
                book.give(q.ids, L.NAMED, "it is a DROP of the floor below and ends at its fixture there: it comes down from that floor's ceiling, and up through no slab")
                continue
            seat = [x for x in here if q.kind == "riser" and x.kind == "riser" and (_no_name(q) or _no_name(x)) and math.dist(x.at, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])) <= (SAME_PIPE_IN + sh["err_in"]) * ppi] if j not in taken else []
            if seat:
                stays(q, f"{q.sheet}, the floor below, draws it here" + ("" if q.ways or q.some else f", and {_no_way(q)}") + f". {seat[0].sheet} draws a pipe at the same place" + ("" if _no_name(q) else f", and {_no_way(seat[0])}")
                      + ": what comes through this slab there is told by this floor's own plan", settled=True)
                continue
            if j in taken or Z.UP not in (q.ways or ()) + tuple(q.some or ()):
                if j not in taken and q.unsure and q.ways and q.kind == "riser":
                    stays(q, f"{q.sheet}, the floor below, says {_says(q)} here, and {q.unsure}: it may come up through this slab")
                elif j not in taken and q.kind == "riser" and not q.ways and not q.some:
                    stays(q, f"{q.sheet}, the floor below, draws it here without an UP or DN that could be read, and {none_there(q, (q.at[0] - sh['dx'], q.at[1] - sh['dy']), False)}: it may come up through this slab")
                continue
            at = (q.at[0] - sh["dx"], q.at[1] - sh["dy"])
            if q.aside is None and q.shared and any(x.shared and x.row == q.row for k, x in enumerate(lows) if k in taken):
                book.give(q.ids, L.NAMED, "the riser steps aside on the floor below: its other mark there is the one that comes up here")
                continue
            same = [x for x in here if RT.same(x.tags, q.tags) and (_alike(x, q) or _one_tag(x, q))]
            tagged = tag_of.get(j)
            off = _outside(outline, at, ppi)
            if q.floor in H.ROOFS and off > YARD_IN and (q.through_roof or q.service == "vent"):
                stays(q, f"{q.sheet}, the floor below, draws a vent through its roof here, {feet(off)} outside the columns and walls the framing plan of this floor draws: it ends in the open air beside this slab", settled=True)
                continue
            if q.through_roof and floor in H.ROOFS:
                line, vent = _to_the_roof(q)
                add(q, None, "up_dn_note", f"{q.sheet}, the floor below, says \"{line}\": " + (f"{_name(q)}, a vent through the roof" if vent else f"{_name(q)} goes up through the roof"), at,
                    doubt=f"{unused[0]}: only {q.sheet}, the floor below, shows this hole" if unused else f"{none_there(q, at, False)}: only {q.sheet}, the floor below, shows this hole")
            elif tagged is not None:
                r = tagged["row"]
                used.append(tagged)
                q.named = r
                end, d = end_of.get(j) or (None, 0.0)
                aside = f"{r.get('plumbing_sheet')} draws {_a(_WORD.get(q.service, q.service))} pipe without a tag {feet(d)} from this place, most likely this riser" if end else None
                question(q, None, f"{q.sheet}, the floor below, draws {_name(q)} here going up, and {r.get('plumbing_sheet')} says at its tag that it goes down, but the arrow of that tag could not be followed to a pipe: "
                                  "this place is the one of the floor below" + (f". {aside}: it is not asked about a second time" if end else ""), at, also=tagged["ids"] + (end.ids if end else []),
                         doubt=f"{aside}: measure where it stands" if end else None)
            elif same:
                far = min(math.dist(x.at, at) for x in same) / ppi
                other = [x for x in same if not _alike(x, q)]
                if len(other) == len(same) and far > SAME_PIPE_IN + sh["err_in"]:
                    question(q, None, f"{q.sheet}, the floor below, draws {_name(q)} here going up. {here_words[0].upper() + here_words[1:]} draws no {_WORD.get(q.service, q.service)} pipe of that name; {feet(far)} away it draws "
                                      f"the line of one as {other[0].service or 'another service'}: whether that is this pipe, the drawings do not say", at)
                elif any(g["m"] in same for g in go):
                    away = "at the same place" if far < 1.0 else feet(far) + " away"
                    stays(q, f"{q.sheet}, the floor below, draws it here going up" + (f", its line as {q.service}" if other else "") + f", but {here_words} draws the same riser {away}"
                          + (f", as {other[0].service}" if other else "") + ": this floor's hole is where this floor's plan draws it", settled=True)
                else:
                    question(q, None, f"{q.sheet}, the floor below, draws it here going up, and {here_words} draws the same riser {feet(far)} away and does not say there that it goes down: where it comes "
                                      "through this slab, the drawings do not say", at)
            elif q.group and Z.UP in (q.some or ()):
                if _row_of(q) in rows_said:
                    book.give(q.ids, L.NAMED, "one of a row on the floor below whose note says that only some of the pipes go up: they are listed together")
                    continue
                rows_said.add(_row_of(q))
                ups = [p["text"] for p in Z.note_lines(q.rows[0]) if Z.UP in p["ways"]]
                mine = [k for k, x in enumerate(lows) if _row_of(x) == _row_of(q)]
                left = len(ups) - sum(1 for k in mine if k in taken)
                if left > 0:
                    stays(q, f"{q.sheet}, the floor below, draws pipes side by side here ({len(mine)}) and its note says that some of them go up ({', '.join(ups[:6])}), not which ones; "
                             + (f"{unused[0]}, so where they come through this slab could not be seen" if unused else none_there(q, at, False).replace("of its kind", "of their kind")), count=left)
                else:
                    book.give(q.ids, L.NAMED, f"{q.sheet}, the floor below, says that only some of the pipes of this row go up, and as many of them as its note names are found on this floor: this one is not of those")
            elif _TO_A_DRAIN.search(" ".join(p["text"] for r in q.rows for p in Z.note_lines(r) if Z.UP in p["ways"]).upper()) and (
                    over_ := next((g["m"] for g in go if "drain" in str(g["m"].kind) and math.dist(g["at"], at) <= (SAME_PIPE_IN + sh["err_in"]) * ppi), None)):
                stays(q, f"{_says_up(q)}, on the floor below, and {over_.sheet} draws {_a(_WORD.get(over_.kind, over_.kind))} at the same place: its hole is the hole of that drain", settled=True)
            elif _row_of(q) in row_low:
                stays(q, f"{q.sheet}, the floor below, says it goes up here, and {row_low[_row_of(q)][1]} draws a row of the same pipes {feet(row_low[_row_of(q)][0])} away with nothing under it: it is probably one of those, whose holes are drawn there. "
                         "The two plans do not agree on the place")
            elif unused:
                stays(q, f"{q.sheet}, the floor below, says it goes up here; {unused[0]}, so whether it comes through this slab could not be seen")
            else:
                stays(q, f"{q.sheet}, the floor below, says it goes up, but {none_there(q, at, False)}: it may turn below this slab")
    elif lows:                                                 # the two plans were not laid over each other: a riser is known again by its tag alone
        for q in lows:
            if Z.UP not in (q.ways or ()) + tuple(q.some or ()) and (q.kind != "riser" or q.ways or q.some):
                continue
            mine = next((x for x in here if RT.same(x.tags, q.tags) and _alike(x, q) and book.has(x.ids[:1])), None)
            if mine:
                book.give(q.ids, *book.end[mine.ids[0]])
            elif not book.has(q.ids):
                stays(q, f"{q.sheet}, the floor below, " + ("says it goes up" if q.ways or q.some else "draws it without an UP or DN that could be read") + " here. The two plans could not be laid over each other" + (f" and {here_words} tags no riser of its name and service" if q.tags else ", and no tag stands at it by which it could be "
                         "known again") + ": it may come up through this slab")
    for m, _d in end_of.values():
        if not book.has(m.ids):
            stays(m, "the plan draws a pipe end here without a tag, and no note the app could tie to it says UP or DN")
    for m in S.marks.get(floor, ()):
        if m.page != frame:
            other, mine = S.pages.get(m.page) or {}, S.pages.get(frame) or {}
            stays(m, f"{m.sheet} is laid on another architect's plan ({other.get('sheet_number') or 'not named'}) than this drawing ({mine.get('sheet_number') or 'not named'}), and the two were not proven to lie over each other")
    for x in S.loose.get(floor, ()):
        if not any(x is y for y in used + [y for y, _m in again]):
            book.give(x["ids"], L.NAMED, x["why"])
    no += _loose_rows(S, floor, used + [x for x, _m in again])
    no += _tags_below(S, floor, below, here, book)
    book.give(S.others[floor], L.NAMED, "a round mark that is no pipe the app knows")
    for i in book.left():
        e = S.book.marks[i]
        no.append({"tag": e["tag"], "service": None, "count": 1, "sheet": e["sheet"], "at_sheet_pt": [round(v, 2) for v in e["at"]] if e["at"] else None, "at_pt": None, "reason": L.NO_END, "settled": False, "mark": False})
        book.give([i], L.NAMED, L.NO_END)
    _twice_on_the_roof(go, floor, ppi)
    for g in go:
        for q in lows if g["low"] is None and sh else ():
            if RT.same(q.tags, g["m"].tags) and not _alike(g["m"], q) and _one_tag(g["m"], q) and Z.UP in (q.ways or ()):
                g["doubt"] = "; ".join(x for x in (g["doubt"], f"{q.sheet}, the floor below, draws the line of {_tag_of(g['m'])} as {q.service}, and {g['m'].sheet} draws it as {g['m'].service}") if x)
                break
    return go, no, ask, notes, given, below, book.closed()


def _from_below(S: "_Set", below: Optional[str]) -> List[int]:
    """The marks of the floor below that this slab has to answer for: the pipes that go up from there, and those whose way is not known."""
    if not below:
        return []
    out = [i for m in S.marks.get(below, ()) if m.aside != "comes" and m.kind == "riser" and (Z.UP in (m.ways or ()) + tuple(m.some or ()) or not m.ways and not m.some) for i in m.ids]
    return out + [i for x in S.loose.get(below, ()) if not x.get("mark") and Z.UP in (Z.ways_of(x["row"], x["service"]) or ()) for i in x["ids"]]


def _tags_below(S: "_Set", floor: str, below: Optional[str], here: Optional[List[_Mark]], book: "L.Ends") -> List[dict]:
    """The tags of the floor below that say UP and whose pipe was not found there: the riser of that name on this floor is theirs; without one, they are named.
    `here` is None where nothing of this floor could be compared."""
    out: List[dict] = []
    used = here is not None and any(not x["why_not"] for x in S.sheets.get(floor, {}).values())
    for x in S.loose.get(below, ()) if below else ():
        r = x["row"]
        if x.get("mark") or Z.UP not in (Z.ways_of(r, x["service"]) or ()) or book.has(x["ids"]):
            continue
        mine = next((m for m in here or () if (RT.same(r["tag_id"], m.tags) if r.get("tag_id") else _same_tag(r, m)) and book.has(m.ids[:1])), None)
        if mine:
            book.give(x["ids"], *book.end[mine.ids[0]])
            continue
        why = (f"{r.get('plumbing_sheet')}, the floor below, has this tag with UP and its pipe was not found there, and the plan of {the_floor(floor)} " + ("could not be asked for it" if not used else "tags no riser with its name" if r.get("tag_id") else "could not be asked for it: the tag's name could not be read")
               + ": it may come up through this slab")
        at = r.get("tag_at")
        out.append({"tag": r.get("tag_id"), "service": x["service"], "count": 1, "sheet": r.get("plumbing_sheet"), "at_sheet_pt": [round(float(v), 2) for v in at] if at else None, "at_pt": None, "reason": why, "settled": False, "mark": False})
        book.give(x["ids"], L.NAMED, why)
    return out


def _named_too(m: _Mark, plan: Sequence[_Mark], ppi: float) -> List[Dict[str, Any]]:
    """The pipes the note of one tag names and no mark of its plan is: of another service than every pipe the tag points at, than every pipe drawn beside it, and not
    a line that a neighbour's note has too. A tag over a row of pipes is told of with its row."""
    r = m.rows[0] if m.rows else {}
    if not m.service or m.group or not r.get("tag_at") or r.get("riser_group"):
        return []
    mine = [x for x in plan if x.sheet == m.sheet and any(q.get("tag_at") == r["tag_at"] for q in x.rows)]
    if any(x.group for x in mine):
        return []
    beside = [x for x in plan if x.page == m.page and any(math.dist(x.at, y.at) / ppi <= BESIDE_IN for y in [m, *mine])]
    known = {sv for x in [m, *mine, *beside] for sv in (x.service, *(q.get("tag_system") for q in x.rows)) if sv} | ({"hot water", "hot water return"} if m.service in _HOT else set())
    own = {p["inches"] for x in [m, *mine] for q in x.rows for p in Z.note_lines(q) if p["inches"]}
    others = {p["text"] for x in plan if x.sheet == m.sheet and x not in mine and x is not m for q in x.rows if q.get("tag_at") != r["tag_at"] for p in Z.pipes_named(q)}
    return [p for p in Z.pipes_named(r) if p["service"] not in known and (p["service"] or p["inches"] not in own) and p["text"] not in others]


def _narrowed(m: _Mark, got: Dict[str, Any]) -> _Mark:
    """A circle of a row with what the floor below says of it: only the services of the lines it can be, and its own line when one is left."""
    out = _Mark(**{n: getattr(m, n) for n in _Mark.__slots__})
    if got["what"] == "open" or not got["among"]:
        return out
    out.group = list(got["among"])
    if len(out.group) == 1:
        out.service, out.group = out.group[0], None
        out.ways = (Z.DOWN,) if got["what"] == "comes" else m.ways
        if got["line"] is not None:
            out.rows = [R.own(m.rows[0], got["line"])]
            out.ways = Z.ways_of(out.rows[0], out.service) or out.ways
    return out


def _ends_at(m: _Mark) -> Optional[Dict[str, str]]:
    """What the note of a pipe says it goes down to, when that is no floor below: None when any line of it says plainly DN."""
    if not m.service or not m.rows or Z.DOWN not in (m.ways or ()):
        return None
    got = [T.ends_here(Z.own_lines(r, m.service), Z.DOWN) for r in m.rows]
    return got[0] if all(got) else None


def _own_line_against(m: _Mark, q: _Mark) -> Optional[str]:
    """A circle whose own line says UP alone, in a note that says of other circles that they go down: the pipe under it speaks against the order of the row."""
    if m.own and m.own["others_go_down"] and Z.DOWN not in (m.ways or ()):
        return f"in the order of the note its line is \"{m.own['line']}\", which starts on this floor, and {q.sheet}, the floor below, draws a pipe going up right under it: the row may not stand in the order of the note"
    return None


def _lost_arrow(m: _Mark, lost: Sequence[dict]) -> Optional[dict]:
    """The other arrow of this pipe's own tag, when it could not be followed: the riser is drawn in two places, and one of them is not known."""
    return next((x for x in lost for r in m.rows if r.get("tag_at") and x["row"].get("tag_at") == r["tag_at"] and x["row"].get("plumbing_sheet") == m.sheet and x["row"].get("tag_system") == r.get("tag_system")), None)


def _surplus(here: List[_Mark], pair: Dict[int, int], lows: List[_Mark]) -> Dict[int, str]:
    """The circles of a row that are more than its note names pipes, and that no pipe below stands under: {index: why}. Which circle is no pipe the drawing
    does not say; the pipes below do, for as many as they are."""
    out: Dict[int, str] = {}
    rows = defaultdict(list)
    for i, m in enumerate(here):
        if _row_of(m):
            rows[_row_of(m)].append(i)
    for g in rows.values():
        n, k, ls = _row_note(here[g[0]])
        if not n > k > 0:
            continue
        m, under = here[g[0]], [i for i in g if i in pair]
        why = f"{m.sheet} draws {n} circles in this row and its note names {k} pipe{'s' if k != 1 else ''} ({', '.join(ls[:6])})"
        for i in g:
            if i not in pair:
                out[i] = why + (f"; {len(under)} of them stand over pipes of {lows[pair[under[0]]].sheet}, the floor below, and this one does not" if under else ": which of the circles are pipes, the drawing does not say")
    return out


def _one_tag(a: _Mark, b: _Mark) -> bool:
    """Two marks of one tag whose lines are drawn as two services, one of them against its own tag: one riser all the same."""
    said_ = lambda m: {r.get("tag_system") for r in m.rows if r.get("tag_system")}
    return bool(RT.same(a.tags, b.tags) and said_(a) & said_(b) and (_against(a) or _against(b)))


def _same_tag(row: dict, q: _Mark) -> bool:
    """Whether a tag whose pipe was not found on this floor names the riser `q` of the floor below: by its name; when neither name could be read, by its letters
    at the same place of the sheet (the floors of a set are drawn over one another)."""
    if not q.rows or (row.get("tag_system") != q.service and not any(r.get("tag_system") == row.get("tag_system") for r in q.rows)):
        return False
    if row.get("tag_id") or q.tags:
        return RT.same(row.get("tag_id"), q.tags)
    at = row.get("tag_at")
    return bool(at) and any(r.get("tag_letter") == row.get("tag_letter") and r.get("tag_at") and math.dist(r["tag_at"], at) <= SAME_TAG_PT for r in q.rows)


def _twice_on_the_roof(go: List[dict], floor: str, ppi: float) -> None:
    """A vent that steps aside at the roof is drawn twice there: where it comes up and where it goes on. Both would be holes; they may be one pipe."""
    if floor not in H.ROOFS:
        return
    def listed(m):
        """A pipe of a row whose note names a pipe for every circle the plan draws: its neighbours in the row are other pipes, not the same one again."""
        n, k, _ls = _row_note(m)
        return _row_of(m) if 0 < n <= k else None
    for i, g in enumerate(go):
        m = g["m"]
        twin = [x for k, x in enumerate(go) if k != i and m.tags and RT.same(x["m"].tags, m.tags) and _alike(x["m"], m) and not (listed(m) and listed(m) == _row_of(x["m"]))]
        if twin and g["basis"] != "both_floors" or any(x["basis"] != "both_floors" for x in twin):
            far = min(math.dist(x["at"], g["at"]) for x in twin) / ppi
            g["doubt"] = "; ".join(x for x in (g["doubt"], f"a second hole of {_tag_of(m)} is drawn {feet(far)} away: they may be one pipe that steps aside at the roof, and then one of the two is no hole") if x)


def _probably(no: Sequence[dict], sleeves: Sequence[dict], ppi: float) -> None:
    """A tag whose arrow ends short of a pipe, and one pipe of its service without a tag right at the arrow's point: the sleeve it probably belongs to is named."""
    for n in no:
        tip = n.pop("tip", None)
        if tip is None or not n["service"]:
            continue
        d = sorted((math.dist(s["at_pt"], tip) / ppi, s["no"]) for s in sleeves)
        bare = {s["no"] for s in sleeves if not s["tag"] and s["service"] == n["service"]}
        mine = [v for v in d if v[1] in bare and v[0] <= SHORT_IN]
        if mine and (len(mine) == 1 or mine[1][0] > 2 * mine[0][0]) and mine[0] == d[0]:
            n["reason"] += f". It probably belongs to sleeve {mine[0][1]} of this drawing, the {_WORD.get(n['service'], n['service'])} pipe without a tag {feet(mine[0][0])} from the arrow's point"


def _loose_rows(S: _Set, floor: str, told: Sequence[dict] = ()) -> List[dict]:
    """The tags and marks of a floor's plans whose pipe has no place. `told`: those a question of this floor speaks of already."""
    out = []
    for x in S.loose.get(floor, ()):
        if any(x is t for t in told):
            continue
        r = x["row"]
        at, there = r.get("stack_at") or r.get("tag_at"), x.get("at_arch")
        out.append({"tag": r.get("tag_id"), "service": x["service"], "count": 1, "sheet": r.get("plumbing_sheet"), "at_sheet_pt": [round(float(v), 2) for v in at] if at else None,
                    "at_pt": [round(float(v), 2) for v in there] if there and _page(r) == S.page_of.get(floor) else None, "reason": x["why"], "settled": False, "mark": bool(x.get("mark"))})
        reg = r.get("registration") or {}
        if not x.get("mark") and r.get("leader_tip") and reg.get("usable") and _page(r) == S.page_of.get(floor):
            out[-1]["tip"] = tuple(to_arch(*r["leader_tip"], reg))
    return out


def _ends(ends: List[_Mark], answers: dict, floor: str, add, stays, ask, what: str = "toilet outlets, branches in walls", ppi: Optional[float] = None) -> None:
    """The pipe ends a plan draws without a tag: a toilet's outlet, a branch that turns up in a wall. The drawing does not say which go through the slab,
    so one question holds them all, each with its place; the answer is "all", "none" or the ids of those that do."""
    if not ends:
        return
    ends = sorted(ends, key=lambda m: (str(m.service), m.at))
    spots = [{"id": _id(floor, m, m.at), "floor": floor, "service": m.service, "at_pt": [round(v, 2) for v in m.at], "sheet": m.sheet} for m in ends]
    said = SD.of(answers, "ends:" + floor, spots, ppi)               # an answer holds for the places it was given for, and for no other
    left = [(s, m) for s, m, a in zip(spots, ends, said) if a is None]
    qid = SD.next_id(answers, "ends:" + floor)
    if left:
        ask.append({"id": qid, "text": f"The plan marks {len(left)} {'more ' if len(left) < len(ends) else ''}pipe end{'s' if len(left) > 1 else ''} without a tag ({what}). Which of them go through the {_slab(floor)}?",
                    "why": "no tag stands at them, and no note that the app could tie to them says UP or DN. Where the plan prints one beside a pipe end, it counts" + SD.again(answers, "ends:" + floor, len(left)),
                    "sleeve_nos": [], "answer": None, "choices": [{k: s[k] for k in ("id", "service", "at_pt", "sheet")} for s, _m in left]})
    for m, a in zip(ends, said):
        if a is None:
            stays(m, "the plan draws a pipe end here without a tag, and no note the app could tie to it says UP or DN", asked=qid)
        elif a[0] == "yes":
            add(m, None, "person", "the plan draws a pipe end here without a tag; a person said it goes through this floor's slab", m.at)
        else:
            stays(m, "a person said it does not go through this floor's slab", settled=True, said="no")


def _slab(floor: str) -> str:
    return f"{N.said(floor)} slab"


# ── one floor ───────────────────────────────────────────────────────────────

def off_columns(z: dict) -> str:
    """The columns that a framing plan does not draw where it prints them, by name and by how much: which of the two is right, the engineer must say."""
    if "corner" not in z:                                           # an older reading did not look at them one by one
        return ""
    off = z.get("off") or ()
    other = z.get("corner") or 0                                    # they stand where they are printed: their X and Y are of another corner
    rest = z["of"] - z["columns"] - len(off) - other
    how = lambda o: " and ".join(f"{feet(abs(v))} {a if v > 0 else b}" for v, a, b in ((o["dx_in"], "to the right", "to the left"), (o["dy_in"], "lower on the sheet", "higher on the sheet")) if abs(v) >= 0.5)
    said_ = [f"the column printed X {'-' * (o['x_in'] < 0)}{feet(abs(o['x_in']))}, Y {'-' * (o['y_in'] < 0)}{feet(abs(o['y_in']))} is drawn {how(o)}" for o in off]
    return (f"; at {other} more the X and Y printed are those of another corner of the column, and fit it" if other else "") + (". NOT WHERE THEY ARE PRINTED: " + "; ".join(said_) + ". Which is right, the engineer must say" if said_ else "") + (f". For {rest} column{'s' if rest > 1 else ''} no X and Y of {'their' if rest > 1 else 'its'} own could be read" if rest > 0 else "")


def _grids(S: _Set, floor: str, frame: str, grids: Dict[str, dict]) -> Dict[str, Any]:
    """The proven grid lines of this floor on the architect's plan: its framing plan's, those of a grid sheet laid on that, or the architect's own."""
    got, a = _framing_grids(S, floor, frame, grids), grids.get(str(frame)) or {}
    if got["status"] == "proven" or not a.get("from"):
        return got
    return dict(got, status="proven", why=None, source_sheet=a["from"]["sheet"], lines=a["lines"], checks=a["checks"], left_out=_left_out(a["lines"], a["left_out"]), datum=None, registration=None,
                **{"from": dict(a["from"], text=GS.source_words(a["from"], ""))})


def _left_out(lines: Sequence[dict], left: Sequence[dict]) -> List[dict]:
    return list(left) + [{"name": n, "why": "two lines of the sheet have this name: both are drawn, and no dimension runs to either"} for n in G.twice(lines, left)]


def _framing_grids(S: _Set, floor: str, frame: str, grids: Dict[str, dict]) -> Dict[str, Any]:
    """The proven grid lines of this floor's framing plan on the architect's plan."""
    none = {"status": "none_printed", "why": None, "source_sheet": None, "lines": [], "checks": [], "left_out": [], "datum": None, "registration": None}
    rows = [r for r in S.members.get(floor, ()) if _page(r) == frame]
    if not rows:
        return dict(none, why="no framing plan of this floor was read")
    s = next((r["s_sheet"] for r in rows if str((r.get("s_sheet") or {}).get("page_id")) in grids), rows[0].get("s_sheet") or {})
    r = next(r for r in rows if (r.get("s_sheet") or {}).get("page_id") == s.get("page_id"))
    reg, sheet = r.get("registration") or {}, s.get("sheet_number")
    g = grids.get(str(s.get("page_id")))
    if g is None:
        return dict(none, status="not_proven", source_sheet=sheet, why=f"the grid of {sheet} was not read")
    if g.get("against"):
        none["against"] = g["against"]
    if g["status"] != "proven" and g.get("datum") and reg.get("usable") and not reg.get("turned"):
        z = g["datum"]
        return dict(none, status="proven", source_sheet=sheet, registration=reg, why=f"{sheet} draws no grid lines; it prints X and Y at its columns, and "
                    f"{z['columns']} of the {z['of']} columns, each by its {z['names']}, give one zero point: places are given in that X and Y" + off_columns(z), datum=dict(z, at_pt=[round(v, 2) for v in to_arch(*z["at_pt"], reg)]))
    if g["status"] != "proven":
        return dict(none, status=g["status"], source_sheet=sheet, why=f"{sheet}: {g['why']}", checks=g.get("checks") or [], left_out=g.get("left_out") or [])
    if not reg.get("usable") or reg.get("turned"):
        return dict(none, status="not_proven", source_sheet=sheet, why=(f"the grid of {g['from']['sheet']} was laid on {sheet}, but {sheet}" if g.get("from") else f"{sheet} prints a grid, but the sheet") + " could not be lined up with the architect's plan"
                    + (f": {reg.get('refused')}" if reg.get("refused") else ""), checks=g.get("checks") or [])
    put = G.moved(g, lambda x, y: to_arch(x, y, reg))
    src = {"from": dict(g["from"], text=GS.source_words(g["from"], sheet))} if g.get("from") else {}
    return dict(none, status="proven", source_sheet=src["from"]["sheet"] if src else sheet, lines=put["lines"], checks=g["checks"], left_out=_left_out(put["lines"], g["left_out"]), registration=reg, **src)


def _dist(poly: np.ndarray, p: Tuple[float, float]) -> Tuple[float, bool]:
    a = np.array([p], float)
    return float(H._edge_dist(poly, a)[0]), bool(H._inside(poly, a)[0])


def _where(m: dict, grid: Optional[dict], ppi: float) -> str:
    """What tells a member without a name from the others: its size, the sheet that draws it and, where the grid is proven, its middle from the grid."""
    if m.get("tag"):
        return ""
    P = [tuple(p) for p in m["polygon_pt"]]
    x0, y0, x1, y1 = min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P)
    said = [f"{feet(round((x1 - x0) / ppi))} x {feet(round((y1 - y0) / ppi))} on the plan"] + ([str(m["sheet"])] if m.get("sheet") else [])
    at = ((x0 + x1) / 2, (y0 + y1) / 2)
    dims = G.to_grid(at, grid, ppi) if grid and grid["status"] == "proven" and not grid.get("datum") else None
    if dims:
        said.append("its middle is " + " and ".join(f"on {d['grid']}" if round(d["distance_in"]) == 0 else f"{feet(round(d['distance_in']))} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}" for d in dims.values()))
    return f" ({'; '.join(said)})"


def _radius(s: dict) -> Optional[float]:
    """The hole's radius; the pipe's own when no hole is sized; None when nothing is."""
    d = s["hole"]["d_in"] or s["pipe_size"]["inches"]
    return None if d is None else d / 2


def _bars(m: dict) -> bool:
    return _BLOCKING.get(m["kind"]) in ("column", "wall", "post")


def _covers(m: dict, poly: np.ndarray, reach: float) -> bool:
    """Whether a member stands over all of an outline, to within `reach`."""
    q = np.array(m["polygon_pt"], float)
    if (poly.min(0) < q.min(0) - reach).any() or (poly.max(0) > q.max(0) + reach).any():
        return False
    return bool((H._inside(q, poly) | (H._edge_dist(q, poly) <= reach)).all())


def _under(S: _Set, floor: str, frame: str, ppi: float, here: Sequence[dict]) -> Tuple[List[dict], Dict[str, Any]]:
    """(the columns, walls and posts of the floor below that hold this slab and have no member of this floor standing over them, {"sheets", "why"}): on a
    slab that carries the columns above to other columns below, the ones below are drawn on the plan of the floor below only."""
    i = S.storeys.index(floor)
    if not i:
        return [], {"sheets": [], "why": None}
    low = S.storeys[i - 1]
    rows = [r for r in S.members.get(low, ()) if S._next(low, floor) and r.get("placement") == "placed" and r.get("polygon_a") and _BLOCKING.get(r["element"]) in ("column", "wall", "post")]
    if not rows:
        return [], {"sheets": [], "why": f"no framing plan of {the_floor(low)} could be used"}
    out, sheets, why = [], set(), None
    for k, r in enumerate(rows):
        sheet = str((r.get("s_sheet") or {}).get("sheet_number"))
        sh = S.shift(frame, _page(r))
        if sh is None:
            why = f"{sheet}, the framing plan of {the_floor(low)}, could not be laid under this one"
            continue
        sheets.add(sheet)
        if (r.get("attrs") or {}).get("drawn_as") == "below":     # it ends under the floor below
            continue
        poly = np.array(r["polygon_a"], float) - (sh["dx"], sh["dy"])
        reach = (SAME_MEMBER_IN + sh["err_in"]) * ppi
        if any(_covers(m, poly, reach) for m in here if _bars(m)):
            continue
        rms, _w = _lineup_in(r.get("registration"), ppi)
        out.append({"id": f"u{k}", "kind": r["element"], "tag": r.get("tag"), "polygon_pt": [[round(float(x), 2), round(float(y), 2)] for x, y in poly], "material": (r.get("attrs") or {}).get("material"),
                    "sheet": sheet, "tolerance_in": round(math.hypot(rms or 0.0, sh["err_in"]), 2), "under": True})
    return out, {"sheets": sorted(sheets), "why": why}


def _beams(S: _Set, floor: str, frame: str, ppi: float, here: Sequence[dict]) -> Tuple[List[dict], List[Tuple[str, str]]]:
    """(the beams a framing plan of this floor names and draws in broken lines that are not among `here`, whose own outlines hold both readings then, [(sheet, mark)] of those it names whose lines were not read)."""
    out, unread, seen = [], [], set()
    for r in S.members.get(floor, ()):
        s, reg = r.get("s_sheet") or {}, r.get("registration") or {}
        pid = str(s.get("page_id"))
        got = S.beams.get(pid)
        if not got or pid in seen:
            continue
        seen.add(pid)
        put = _page(r) == frame and reg.get("usable") and not reg.get("turned")
        unread += [(str(s.get("sheet_number")), n) for n in (got["unread"] if put else sorted({b["mark"] for b in got["beams"]} | set(got["unread"])))]
        for k, b in enumerate(got["beams"] if put else ()):
            poly = [to_arch(x, y, reg) for x, y in b["polygon_s"]]
            out.append({"id": f"b{len(seen)}-{k}", "kind": "beam", "tag": b["mark"], "polygon_pt": [[round(float(x), 2), round(float(y), 2)] for x, y in poly], "material": None,
                        "sheet": s.get("sheet_number"), "tolerance_in": _lineup_in(reg, ppi)[0]})
    return OB.joined([m for m in here if _BLOCKING.get(m["kind"]) == "beam"], out, SAME_MEMBER_IN * ppi, ppi, _covers, feet), unread


def _joists(S: _Set, floor: str) -> Optional[Dict[str, Any]]:
    """A floor carried by joists: {"sheets", "what"}; None for any other."""
    rows = [r for r in S.members.get(floor, ()) if r.get("element") in ("joist_bay", "joist")]
    if not rows:
        return None
    what = sorted({f"{a.get('size')}" + (f" at {a['spacing_in']} in" if a.get("spacing_in") else "") for a in (r.get("attrs") or {} for r in rows) if a.get("size")})
    return {"sheets": sorted({str((r.get("s_sheet") or {}).get("sheet_number")) for r in rows}), "what": ", ".join(what[:3]) or None}


def _members(S: _Set, floor: str, frame: str, ppi: float) -> Tuple[List[dict], List[dict]]:
    out, openings = [], []
    for k, r in enumerate(S.members.get(floor, ())):
        if _page(r) != frame or r.get("placement") != "placed" or not r.get("polygon_a"):
            continue
        rms, _w = _lineup_in(r.get("registration"), ppi)
        at = r.get("attrs") or {}
        m = {"id": f"m{k}", "kind": r["element"], "tag": r.get("tag"), "polygon_pt": [[round(float(x), 2), round(float(y), 2)] for x, y in r["polygon_a"]], "material": at.get("material"),
             "sheet": (r.get("s_sheet") or {}).get("sheet_number"), "tolerance_in": rms, **({"under": True} if at.get("drawn_as") == "below" else {})}
        (openings if r["element"] == "slab_opening" else out).append(m)
    return out, openings


NOT_READ = ["Stud rails (shear studs) at columns are not read: check each hole near a column against them.",
            "PLUMBING ONLY. Ducts, sprinkler and standpipe risers, electrical and fire alarm are not in this drawing: their holes must be added.",
            "The floor outlets of toilets, tubs, showers and sinks are not in this drawing unless the plumbing plan marks the pipe itself.",
            "A floor drain that the plan only letters (FD) and does not draw with a drain mark that could be read is not in this drawing: check each FD on the plan."]

_TRADE = {"M": "mechanical", "H": "mechanical", "HVAC": "mechanical", "AC": "mechanical", "SP": "sprinkler", "FP": "sprinkler", "F": "sprinkler", "STP": "sprinkler", "SD": "sprinkler", "E": "electrical", "EL": "electrical"}
_TRADE_TITLE = (("sprinkler", r"SPRINKLER|STANDPIPE|FIRE PROTECTION"), ("mechanical", r"MECHANICAL|HVAC|\bDUCT|VENTILATION"), ("electrical", r"ELECTRICAL|LIGHTING PLAN|POWER PLAN"))


def other_sheets(pages: Sequence[dict]) -> Dict[str, Any]:
    """{"floors": {floor: [{sheet_number, title, trade}]}, "diagrams": [sheet], "fire_diagrams": [sheet], "diagram_titles": {sheet: title}, "plumbing": `plumbing_plans`}: the plans of the other trades, floor by floor, the
    plumbing riser diagrams, and those of the sprinklers and standpipes. The drawing names them, and says of the riser diagrams which were read."""
    def prefix(p):
        return sheet_letters(p.get("sheet_number"))
    sprinkler = any(prefix(p) == "SD" and (str(p.get("discipline") or "").upper() == "SP" or re.search(_TRADE_TITLE[0][1], str(p.get("sheet_title") or "").upper())) for p in pages)
    floors: Dict[str, List[dict]] = defaultdict(list)
    diagrams: List[str] = []
    fire: List[str] = []
    for p in pages:
        title, pre = str(p.get("sheet_title") or "").upper(), prefix(p)
        if K.is_discipline(p, "P"):
            if re.search(r"\bRISERS?\b", title) and p.get("sheet_number") not in diagrams:
                diagrams.append(str(p.get("sheet_number")))
            continue
        trade = next((t for t, w in _TRADE_TITLE if re.search(w, title)), None) or (_TRADE.get(pre) if pre != "SD" or sprinkler else None)
        if trade == "sprinkler" and re.search(r"\bRISERS?\b", title) and str(p.get("sheet_number")) not in fire:
            fire.append(str(p.get("sheet_number")))
        if not trade or pre in ("A", "S", "EN", "FA", "G", "T") or re.search(r"\bENERGY\b|\bRISER\b|\bDIAGRAM\b|\bSCHEDULE|\bNOTES?\b|\bPLOT\b", title) and not N.plan_of_a_floor(title):
            continue
        for f in N.floors_said(p.get("sheet_title")):
            if all(x["sheet_number"] != p.get("sheet_number") for x in floors[f]):
                floors[f].append({"sheet_number": p.get("sheet_number"), "title": p.get("sheet_title"), "trade": trade})
    return {"floors": {f: sorted(v, key=lambda x: str(x["sheet_number"])) for f, v in floors.items() if v}, "diagrams": sorted(diagrams), "fire_diagrams": sorted(fire),
            "diagram_titles": {str(p.get("sheet_number")): str(p.get("sheet_title") or "") for p in pages if str(p.get("sheet_number")) in diagrams and K.is_discipline(p, "P")},
            "plumbing": plumbing_plans(pages)}


#: the same of a floor of joists, which has no stud rails and no poured slab of its own thickness
JOISTS_NOT_READ = "The joists are not drawn one by one on the framing plan, so no hole was held against a joist: each hole must fall between two joists, or in a hole the maker of the joist allows."


def _listed(v: Sequence[str]) -> str:
    return f"{', '.join(v[:12])}{f' and {len(v) - 12} more' if len(v) > 12 else ''}"


def _diagrams_said(d: List[str], readings: Optional[Sequence[dict]]) -> List[str]:
    """What was read of the riser diagrams, sheet by sheet, and what was not and why. `readings`: None when the reading of the set did not open them."""
    if readings is None:
        return [f"Riser diagrams ({_listed(d)}) are not read: a size they print was not compared with the plan's, and a size the plan does not print is to confirm."] if d else []
    good, why = [], defaultdict(list)
    for r in readings:
        sized = any(z["sizes"] for g in r["diagrams"] for z in g["risers"])
        if sized:
            good.append(r["sheet"])
        else:
            why[r["why"] or next((g["why"] for g in r["diagrams"] if g.get("why")), None) or "no size on it could be tied to a riser"].append(r["sheet"])
    for s in d:
        if all(r["sheet"] != s for r in readings):
            why["it was not opened"].append(s)
    out = []
    if good:
        out.append(f"Riser diagrams read for pipe sizes: {_listed(good)}. A size printed on the plan is taken first and held against the diagram's; a size only the diagram prints is taken where the riser's tag, the "
                   "service and the floor are the same on both. Offsets drawn on a diagram are not compared with the plans.")
    for t, v in sorted(why.items(), key=lambda x: x[1]):
        out.append(f"No pipe size is from riser diagram{'s' if len(v) > 1 else ''} {_listed(v)}: {t}.")
    return out


def _not_in(others: Optional[dict], floor: str, joists: Optional[dict] = None, readings: Optional[Sequence[dict]] = None) -> List[str]:
    """The notes of what is not in the drawing, with the sheets that hold it by name."""
    out = list(NOT_READ)
    if joists:
        out[0] = JOISTS_NOT_READ
    by: Dict[str, List[str]] = defaultdict(list)
    for x in ((others or {}).get("floors") or {}).get(floor, ()):
        by[x["trade"]].append(str(x["sheet_number"]))
    if by:
        n = sum(map(len, by.values()))
        out[1] += f" {n} sheet{'s' if n > 1 else ''} of this floor {'were' if n > 1 else 'was'} not used: " + "; ".join(f"{', '.join(v)} ({t})" for t, v in sorted(by.items())) + "."
    out += _diagrams_said((others or {}).get("diagrams") or [], readings)
    fire = (others or {}).get("fire_diagrams") or []
    if fire:
        out.append(f"The sprinkler and standpipe riser diagram{'s' if len(fire) > 1 else ''} ({_listed(fire)}) {'were' if len(fire) > 1 else 'was'} not read: the size of such a riser is the one its floor plan prints, or to confirm.")
    return out


def build_floors(*, plumbing: Sequence[dict], structure: Sequence[dict] = (), scales: Dict[str, float], titles: Optional[Dict[str, str]] = None, grids: Optional[Dict[str, dict]] = None, shifts: Optional[Dict[Tuple[str, str], dict]] = None,
                 rules: Sequence[dict] = (), rule: Optional[dict] = None, answers: Optional[Dict[str, Any]] = None, page_sizes: Optional[Dict[str, Any]] = None,
                 proofs: Optional[Dict[str, List[dict]]] = None, others: Optional[Dict[str, Any]] = None, named: Sequence[str] = (), unnamed: Sequence[dict] = (), unused: Optional[Sequence[dict]] = None, several: Optional[Dict[str, dict]] = None, beams: Optional[Dict[str, dict]] = None,
                 opening_notes: Optional[Dict[str, List[str]]] = None, scale_notes: Optional[Dict[str, dict]] = None, more_marks: Optional[Dict[str, dict]] = None, crossed: Optional[Dict[str, list]] = None, fixtures: Optional[Dict[str, dict]] = None,
                 riser_sheets: Optional[Sequence[dict]] = None, pipe_names: Optional[Dict[str, dict]] = None, drain_marks: Optional[Dict[str, list]] = None, walls: Optional[Dict[str, Any]] = None, project_id: Any = None, company_id: Any = None, track: str = "filed", made_at: Any = None) -> List[Dict[str, Any]]:
    """One `sleeve_floor` document for each floor the plumbing plans name, lowest first.

    `plumbing`: the stack pass's rows. `structure`: the structural pass's. `scales`: {architect's page id: points per real inch}. `titles`: {plumbing page id:
    its title}. `grids`: {framing page id: lib.plan_grid_lines.read_grids}, and what lib.plan_grid_sheets.add put there. `shifts`: {(plan's page id, other plan's page id):
    {dx, dy, err_in, how}} two architect's plans lined up with each other. `rules`: lib.plan_sleeve_sizes.rules_in of the note sheets. `rule`: the rule a person
    picked. `answers`: {question id: answer}. `proofs`: {plumbing page id: [{by, ok, text}]} a second look at each line-up. `others`: `other_sheets` of the set. `named`: `named_floors` of the set, and `unnamed`: `unnamed_sheets`, `unused`: `unused_sheets`, None of a reading that did not list them. `several`: the sheets with the plans of several floors, as `read_sheets` found them. `beams`, `opening_notes`: {framing page id:
    lib.plan_sleeve_beams.read_beams / opening_notes}. `scale_notes`: {architect's page id: {"ok", "text"}} where the printed scale and the lined-up sheets differ. `more_marks`: {plumbing page id:
    lib.plan_open_rings.read}, the pipes the stored reading has no place for. `crossed`: {framing page id: lib.plan_sleeve_open.crossed}.
    `fixtures`: {page id: lib.plan_sleeve_outlets.look}; None when the reading did not look for them. `riser_sheets`: lib.plan_riser_sizes.read of each riser
    diagram, None when the reading did not open them. `pipe_names`: {plumbing page id: lib.plan_pipe_names.read}.
    `drain_marks`: {plumbing page id: lib.plan_drain_marks.beside}.
    `walls`: {architect's page id: lib.plan_sleeve_walls.Page}, by whose outer walls a drain in the yard is known where no framing plan shows it.
    A floor without a plumbing plan of its own is in the list too, without a drawing, with the reason. A row of a sleeve sheet is dropped."""
    S = _Set(list(plumbing), list(structure), scales, dict(titles or {}), shifts, proofs, named, unnamed, beams, more_marks, several)
    S.unused, S.titled = S.unnamed if unused is None else list(unused), (others or {}).get("plumbing") or {}
    S.walls = dict(walls or {})
    S.opening_notes, S.scale_notes = dict(opening_notes or {}), dict(scale_notes or {})
    S.crossed = None if crossed is None else dict(crossed)
    S.pipe_names = dict(pipe_names or {})
    S.drain_marks = dict(drain_marks or {})
    S.riser_sheets = None if riser_sheets is None else list(riser_sheets)
    S.corner_said = str((answers or {}).get("riser_corner") or "").lower()
    S.risers = RS.Sizes(riser_sheets, corner=S.corner_said == "yes")
    answers = dict(answers or {})
    S.fixtures, S.fixture_floors, S.answers = fixtures, {}, answers
    NO.settle(answers, [*S.floors, *S.storeys])
    S.order_said = str(answers.get("row_order") or "").lower() in ("yes", "no")
    PL.put_on(S, S.pipe_names)                           # a tag of several numbers is shown as it is printed, and matches no riser of another floor
    seen = DR.with_unopened(riser_sheets, (others or {}).get("diagrams") or (), (others or {}).get("diagram_titles"))
    S.drops, S.diagram_ends, S.drop_asks = DR.settle(S, seen, reach_in=SAME_PIPE_IN), DR.Diagrams(seen, S.rank), []
    shown = _order_shown(S)
    named, S.way_round, (S.alike, S.alike_words) = _shown_by_floors(S)
    S.alike_said = str((answers or {}).get("row_pattern") or "").lower()
    against = {k for k, ok in shown.items() if not ok and S.way_round.get(k) != "back"} | {k for k, w in S.way_round.items() if w == "no"}
    S.order_against = sorted(against, key=str)
    # A yes says that the pipes stand in the order of the note, not from which end: with a row the plans show to run from the other end, the end of a row they show nothing of is not known.
    S.order_helps = lambda m: _row_of(m) not in against and (S.way_round.get(_row_of(m)) in ("as", "back") or "back" not in S.way_round.values())
    if str(answers.get("row_order") or "").lower() == "yes":
        for ms in S.marks.values():
            for m in ms:
                k = _row_of(m)
                if not m.group or not R.can_order(m) or not S.order_helps(m):       # what the drawings themselves show of a row stands above an answer for all rows
                    continue
                if S.way_round.get(k) == "back":
                    i, n = m.group_at
                    m.group_at = (n - 1 - i, n)
                    R.in_order(m)
                    m.group_at = (i, n)
                else:
                    R.in_order(m)
    for ms in S.marks.values():
        for m in ms:
            if S.alike_said == "yes" and m.group and m.group_at and _row_of(m) in S.alike:
                m.shown = (S.alike[_row_of(m)][m.group_at[0]], "a person said that this row stands like the others")
                continue
            k = named.get(_row_of(m) or ()) if m.group and m.group_at else None
            if not k or not R.can_order(m):
                continue
            left = [n for n in range(m.group_at[1]) if n not in k.values()]
            if m.group_at[0] in k:
                m.shown = (k[m.group_at[0]], "the plans show which pipe of the row it is")
            elif len(left) == 1:                             # one line for each circle, and the drawings give every other line to another circle
                m.shown = (left[0], "the plans show which circles the other pipes of its row are")
            else:
                m.left = [m.group[n] for n in left]
    S.drops = DR.again(S, seen, S.drops, SAME_PIPE_IN)
    hole = Z.rule_for(rules, rule)
    base = dict(project_id=project_id, company_id=company_id, track=track, made_at=made_at)
    docs = [_made(S, f, hole, grids or {}, answers, page_sizes or {}, proofs or {}, others, base) for f in S.storeys if f in S.sheets or f in S.missing]
    _ask_of_drops(S, docs, answers)
    over: List[dict] = []
    aside = DR.set_aside(S, answers, over)
    for d in docs if aside else ():
        d["drops_aside"] = aside
        for o in over:                                       # the engineer reads it at the hole too, where the drawing has one again
            ids = [s["id"] for s in d["sleeves"] if d["floor"]["key"] == o["floor"] and str(o["service"] or "") in str(s["service"]) and math.dist(s["at_pt"], o["at"]) <= SD.SAME_IN * d["frame"]["ppi"]]
            if ids:
                d["disagree"] = [*(d.get("disagree") or ()), {"ids": ids, "kind": "label", "text": f"{o['by']} said{' on ' + _day_said(o['on']) if _day_said(o['on']) else ''} that {o['what']}"}]
    SA.by_the_floors(S.risers, docs)
    return [E.decided(dict(d, size_asks=asks)) if asks else d for d in docs for asks in [SA.asks(d)]]


def _made(S: _Set, floor: str, rule: dict, grids: dict, answers: dict, page_sizes: dict, proofs: dict, others: Optional[dict], base: dict) -> Dict[str, Any]:
    """The document of one floor. A floor whose drawing the app cannot make says so by name, and the other floors keep theirs."""
    from lib import plan_sleeve_ducts as DU
    try:
        doc = (_floor if floor in S.sheets else _no_plan)(S, floor, rule, grids, answers, page_sizes, proofs, others, base)
    except Exception as e:
        logger.exception("the sleeve drawing of %s could not be made", floor)
        doc = _failed(S, floor, rule, grids, page_sizes, proofs, others, base, e)
    return dict(doc, plumbing_plans=_plans(S, floor), plumbing_maybe=DU.plumbing_maybe(S, floor))


def _plans(S: _Set, floor: str) -> List[Dict[str, Any]]:
    """The plumbing plans of a floor: what each is titled, why it was not used, and how many pipes of each service it draws (lib.plan_sleeve_lacks)."""
    out = []
    for pid, s in S.sheets.get(floor, {}).items():
        on = [m for m in S.marks.get(floor, ()) if m.sheet == s["sheet"]]
        out.append({"sheet": s["sheet"], "title": S.titles.get(pid) or "", "why": s["why_not"], "groups": LA.groups([v for m in on for v in (m.group or (m.service,))]), "unnamed": any(not m.service and not m.group for m in on)})
    return out


def failed_words(what: str, floor: str, e: Exception) -> str:
    """What is said of a step that broke: whose, on which floor, and that its holes are missing."""
    return f"{what} of {the_floor(floor)} could not be worked out: the app failed there ({type(e).__name__}), which is a fault of the app and not of the drawings. What is missing by it is NOT in this drawing and must be added."


def _failed(S: _Set, floor: str, rule: dict, grids: dict, page_sizes: dict, proofs: dict, others: Optional[dict], base: dict, e: Exception) -> Dict[str, Any]:
    """The document of a floor whose pipes the app failed on: no pipe is drawn, each that the plans tag is listed, and what the other trades show can still be drawn."""
    why = failed_words("The pipes", floor, e)
    sheets = sorted({str(s["sheet"]) for s in S.sheets.get(floor, {}).values()})
    no = [{"tag": "/".join(m.tags) or None, "service": m.service, "count": 1, "sheet": m.sheet, "at_sheet_pt": [round(v, 2) for v in m.sheet_at], "at_pt": None, "reason": why, "settled": False, "mark": False} for m in S.marks.get(floor, ())]
    no = no or [{"tag": None, "service": None, "count": 1, "sheet": ", ".join(sheets) or None, "at_sheet_pt": None, "at_pt": None, "reason": why, "settled": False, "mark": False}]
    try:
        view, parts = _without_pipes(S, floor, grids, page_sizes)
    except Exception:                                         # it is the structure or the plan itself that broke: then nothing can stand on this floor
        logger.exception("the plan of %s could not be used", floor)
        S.page_of.pop(floor, None)
        view, parts = _without_pipes(S, floor, {}, {})
    empty = dict(_nothing(S, floor, others), **parts)
    doc = {"contract_version": CONTRACT_VERSION, "record_type": "sleeve_floor", **base, "draft_label": DRAFT,
           "floor": {"key": floor, "label": N.said(floor), "slab": _slab(floor), "on_grade": floor == S.storeys[0], "typical_of": None}, "frame": view, "sheets_used": _sheets_used(S, floor, view["ppi"], proofs),
           "hole_rule": rule, "comparison": None, **dict(empty, not_read=[why, *empty["not_read"]]), "status": "refused", "reason": why, "no_plan": True, "broke": [{"trade": LA.PLUMBING, "text": why}]}
    book = L.Ends(S.book, S.book.of[floor])
    book.give(book.due, L.NAMED, why)
    return _counted(dict(doc, ledger=book.closed()), no)


def _without_pipes(S: _Set, floor: str, grids: dict, page_sizes: dict) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(the frame, the structure and the grid on it) of a floor no pipe is drawn on: on the architect's plan its sheets lie on, where that and its scale are known.
    The holes of the other trades stand on it."""
    frame = S.page_of.get(floor)
    a, ppi = S.pages.get(frame) or {}, None if S.several.get(str(frame)) else S.scales.get(frame or "")
    if not frame or not ppi:
        return {"a_page_id": None, "a_sheet": None, "a_title": None, "file_id": None, "file_name": None, "page_number": None, "ppi": None}, {}
    members, openings = _members(S, floor, frame, ppi)
    named_beams, no_lines = _beams(S, floor, frame, ppi, members)
    members += named_beams
    below, held = _under(S, floor, frame, ppi, members)
    members += below
    notes = [m.pop("two_ends") for m in members if m.get("two_ends")]
    grid = _grids(S, floor, frame, grids)
    grid.pop("registration", None)
    return {"a_page_id": frame, "a_sheet": a.get("sheet_number"), "a_title": a.get("sheet_title"), "file_id": a.get("file_id"), "file_name": a.get("file_name"), "page_number": a.get("page_number"), "ppi": ppi,
            **(page_sizes.get(frame) or {})}, {"grids": grid, "frame_members": members, "openings": openings, "crossed": _crossed(S, floor, frame), "notes": notes, "checked": _checked(S, floor, frame, members, no_lines, held)}


def _no_plan(S: _Set, floor: str, rule: dict, grids: dict, answers: dict, page_sizes: dict, proofs: dict, others: Optional[dict], base: dict) -> Dict[str, Any]:
    """The document of a floor the set has and no plumbing plan could be read for: no pipe, the reason, and the pipes the floor below sends up to it. Where its
    framing plan lies on an architect's plan, that plan is its frame, and what the other trades draw on the floor can stand on it."""
    i = S.storeys.index(floor)
    low = S.storeys[i - 1] if i else None
    no: List[dict] = []
    up_: List[_Mark] = []
    if low in S.sheets and S._next(low, floor):
        up_ = _coming_up(S, low, answers)
        for m in up_:
            what = f"says \"{_to_the_roof(m)[0]}\"" if m.through_roof and floor in H.ROOFS else "says it goes up here" if m.ways else "says that some of the pipes drawn here go up" if m.some else "draws it here without an UP or DN that could be read"
            no.append({"tag": "/".join(m.tags) or None, "service": m.service or (", ".join(m.group) if m.group else None), "count": 1, "sheet": m.sheet, "at_sheet_pt": [round(v, 2) for v in m.sheet_at], "at_pt": None,
                       "reason": f"{m.sheet}, the floor below, {what}, and no plumbing plan of {the_floor(floor)} was read: whether and where it goes through this slab could not be seen", "settled": False, "mark": False})
    from lib import plan_sleeve_ducts as DU
    view, parts = _without_pipes(S, floor, grids, page_sizes)
    why = " ".join([f"No plumbing plan of {the_floor(floor)} was read, so {'no hole of its pipes could be drawn' if view['ppi'] else 'no sleeve drawing of it could be made'}.", *DU.plumbing_maybe(S, floor)])
    empty = dict(_nothing(S, floor, others), **parts)
    if view["ppi"]:
        empty["not_read"] = ["PLUMBING IS NOT IN THIS DRAWING. No plumbing plan of this floor was read: the holes of its pipes must be added.", *empty["not_read"]]
    doc = {"contract_version": CONTRACT_VERSION, "record_type": "sleeve_floor", **base, "draft_label": DRAFT,
           "floor": {"key": floor, "label": N.said(floor), "slab": _slab(floor), "on_grade": not i, "typical_of": None},
           "frame": view, "sheets_used": _sheets_used(S, floor, view["ppi"], proofs), "hole_rule": rule, "comparison": None, **empty, "status": "refused", "reason": why, "no_plan": True}
    ids = S.book.of[floor] + (_from_below(S, low) if up_ else [])
    book = L.Ends(S.book, ids)
    book.give([i for m in up_ for i in m.ids], L.NAMED, why)
    no += _tags_below(S, floor, low if low in S.sheets and S._next(low, floor) else None, None, book)
    book.give(ids, L.NAMED, why)
    doc["ledger"] = book.closed()
    return _counted(doc, no)


def _coming_up(S: _Set, low: str, answers: Dict[str, Any]) -> List[_Mark]:
    """The pipes a floor's plans may send up to the next: those that say UP, and the risers that say nothing that could be read. A drop that ends on
    that floor hangs from its ceiling and goes up through none."""
    marks, ppi = S.marks.get(low, ()), S.scales.get(S.page_of.get(low) or "") or 1.0
    end = _ends_there(S, low, marks, answers, ppi)
    ms = [m for j, m in enumerate(marks) if j not in end and m.aside != "comes" and (Z.UP in (m.ways or ()) + tuple(m.some or ()) or m.kind == "riser" and not m.ways and not m.some)]
    return _one_pipe(ms, ppi)


def _nothing(S: _Set, floor: str, others: Optional[dict]) -> Dict[str, Any]:
    """The parts of a floor's document that has no drawing."""
    joists = _joists(S, floor)
    return {"tolerance": None, "grids": {"status": "not_proven", "why": None, "lines": [], "checks": [], "datum": None}, "sleeves": [], "frame_members": [], "openings": [], "trouble": [],
            "not_placed": [], "not_read": _not_in(others, floor, joists, S.riser_sheets), "other_sheets": ((others or {}).get("floors") or {}).get(floor) or [], "questions": [], "notes": [],
            **O.nothing(), "checked": _checked(S, floor, None, []), "joists": joists, "opening_notes": _said_of_openings(S, floor), "unnamed_sheets": S.unnamed}


def _said_of_openings(S: _Set, floor: str) -> List[Dict[str, str]]:
    """What the framing plans of a floor say of openings and sleeves, as printed: [{"sheet", "text"}]."""
    out: List[Dict[str, str]] = []
    for pid, sheet in sorted({(str((r.get("s_sheet") or {}).get("page_id")), str((r.get("s_sheet") or {}).get("sheet_number"))) for r in S.members.get(floor, ())}, key=lambda x: x[::-1]):
        out += [{"sheet": sheet, "text": t} for t in S.opening_notes.get(pid) or ()]
    return out


def dims_at(at: Sequence[float], grid: dict, ppi: float) -> Tuple[Optional[Dict[str, Dict[str, Any]]], Optional[str]]:
    """(the dimensions of a place from the proven grid lines or the engineer's zero point, why there are none)"""
    if grid["datum"]:
        dims = G.to_datum(at, grid["datum"]["at_pt"], grid["datum"]["y_up"], ppi)
        for k, d in dims.items():
            neg = d["side"] in (("left",) if k == "x" else ("below",) if grid["datum"]["y_up"] else ("above",))
            d["text"] = f"{d['grid']} {'-' if neg else ''}{feet(d['distance_in'])}"
        return dims, None
    if grid["status"] != "proven":
        return None, grid["why"]
    dims = G.to_grid(at, grid, ppi)
    for d in (dims or {}).values():
        d["text"] = f"{feet(d['distance_in'])} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}"
    return dims, None if dims else G.why_none(at, grid)


def no_scale(floor: str, sheet: Any) -> str:
    """Why nothing is laid on a floor whose architect's plan has no scale that could be read: which plan, on which sheet."""
    return f"the scale of the architect's plan of the {N.said(floor)}{f' ({sheet})' if sheet else ''} could not be read"


def _floor(S: _Set, floor: str, rule: dict, grids: dict, answers: dict, page_sizes: dict, proofs: dict, others: Optional[dict], base: dict) -> Dict[str, Any]:
    frame = S.page_of.get(floor)
    a = S.pages.get(frame) or {}
    apart = S.several.get(str(frame))                    # what this floor's part of the architect's sheet is, is not known: nothing is laid on it
    ppi = None if apart else S.scales.get(frame or "")
    lowest = floor == S.storeys[0]
    doc: Dict[str, Any] = {"contract_version": CONTRACT_VERSION, "record_type": "sleeve_floor", **base, "draft_label": DRAFT,
                           "floor": {"key": floor, "label": N.said(floor), "slab": _slab(floor), "on_grade": lowest, "typical_of": N.floor_keys(a.get("sheet_title")) or None},
                           "frame": {"a_page_id": frame, "a_sheet": a.get("sheet_number"), "a_title": a.get("sheet_title"), "file_id": a.get("file_id"), "file_name": a.get("file_name"),
                                     "page_number": a.get("page_number"), "ppi": ppi, **(page_sizes.get(frame) or {})},
                           "sheets_used": _sheets_used(S, floor, ppi, proofs), "hole_rule": rule, "comparison": None}
    empty = _nothing(S, floor, others)
    scaled = S.scale_notes.get(str(frame))
    if not frame or not ppi:
        why = "no architect's plan of this floor could be paired with the plumbing plan" if not frame else apart if apart else scaled["text"] if scaled and not scaled["ok"] else no_scale(floor, a.get("sheet_number"))
        no = [{"tag": m.tags[0] if m.tags else None, "service": m.service, "count": 1, "sheet": m.sheet, "at_sheet_pt": list(m.sheet_at), "at_pt": None, "reason": why, "settled": False, "mark": False} for m in S.marks.get(floor, ())]
        no += [{k: v for k, v in dict(x, at_pt=None).items() if k != "tip"} for x in _loose_rows(S, floor)]
        below = S.below(floor)
        for m in _coming_up(S, below, answers) if below else ():
            no.append({"tag": "/".join(m.tags) or None, "service": m.service or (", ".join(m.group) if m.group else None), "count": 1, "sheet": m.sheet, "at_sheet_pt": [round(v, 2) for v in m.sheet_at], "at_pt": None,
                       "reason": f"{m.sheet}, the floor below, {'says it goes up here' if m.ways or m.some else 'draws it here without an UP or DN that could be read'}, and this floor could not be drawn: {why}", "settled": False, "mark": False})
        book = L.Ends(S.book, S.book.of[floor] + _from_below(S, below))
        book.give([i for m in S.marks.get(below, ()) for i in m.ids] if below else [], L.NAMED, why)
        no += _tags_below(S, floor, below, None, book)
        book.give(book.due, L.NAMED, why)
        return _counted(dict(doc, **empty, status="refused", reason=why[0].upper() + why[1:] + ".", ledger=book.closed()), no)
    members, openings = _members(S, floor, frame, ppi)
    named_beams, no_lines = _beams(S, floor, frame, ppi, members)
    members += named_beams
    below_, held = _under(S, floor, frame, ppi, members)
    go, no, ask, notes, sh, below, ledger = _through(S, floor, frame, ppi, answers, members)
    members += below_
    notes += [m.pop("two_ends") for m in members if m.get("two_ends")]
    void = _crossed(S, floor, frame)
    grid = _grids(S, floor, frame, grids)
    # top to bottom in bands of 5 ft, left to right: a crew walks the sheet in the order of the numbers
    go.sort(key=lambda g: (math.floor(g["at"][1] / (60.0 * ppi)), round(g["at"][0], 1), round(g["at"][1], 1), g["id"]))
    g_rms, _x = _lineup_in(grid["registration"], ppi) if grid["registration"] else (None, None)
    if (grid.get("from") or {}).get("rms_in"):          # the grid came over two line-ups
        g_rms = math.hypot(g_rms or 0.0, grid["from"]["rms_in"])
    sleeves, tols = [], []
    for k, x in enumerate(go, 1):
        m, q = _as_shown(x["m"], x["low"]), x["low"]
        p_rms, _y = _lineup_in(m.reg, ppi)
        moved_err = (sh or {}).get("err_in", 0.0) if m.page != frame or m.floor != floor else 0.0
        parts = [3 * p_rms if p_rms is not None else 3.0, 3 * g_rms if g_rms is not None else 0.0, 3 * DRAWN_PT / ppi, max(moved_err, S.step_in.get(floor, 0.0))]
        tol = _up_eighth(math.sqrt(sum(v * v for v in parts)))
        tols.append((parts, tol))
        size = _by_mark(S, x, floor, _by_riser(S, m, q, floor, _size(m, q, floor), rule))
        dims, why = dims_at(x["at"], grid, ppi)
        drops = _open_drops(m) if m.floor == x["m"].floor and x["basis"] != "person" else []
        doubt = _doubts(m, q, x) + [few for few, _whole in drops] + ([size["unsure"]] if size.get("unsure") else [])
        # a diagram that ends the pipe speaks against the plans only where one of them shows it going on: a note that says DROP and no more says what the diagram says
        only = _only_drops(m)
        shows = [t for t in dict.fromkeys((None if only else m.sheet, q.sheet if q and (not only or Z.UP in (q.ways or ()) + tuple(q.some or ())) else None)) if t] if x["basis"] != "person" else []
        ended = DR.ended(S.diagram_ends, x["m"].tags or ([x["m"].read_tag] if x["m"].read_tag else []) or (q.tags if q else []), m.service, floor) if shows and not drops else None
        if ended:
            ended["plans"] = shows
            doubt.append(DR.ended_words(ended, m.service, shows))
        gone = next((t for sheet, areas in void or () for t in [OF.said(x["at"], areas, sheet, ppi)] if t), None)
        apart = f"the plan of the floor below draws this riser {feet(x['far'])} from here: the two plans do not agree on its place" if x["far"] is not None else None
        doubt += [gone] if gone and not any(_dist(np.array(o["polygon_pt"], float), x["at"])[1] for o in openings) else []
        inside = [o for o in openings if _dist(np.array(o["polygon_pt"], float), x["at"])[1]]
        hole = size.pop("hole", None) or Z.hole_for(size, rule)
        if x["basis"] == "drain" and "drain" in str(m.kind) and size["status"] == "printed":      # the rule is for a pipe; a drain is more than its outlet
            hole = dict(hole, status="to_confirm", d_in=None, at_least_in=None, why=f"the body of a drain sits in the slab and is wider than its {size.get('text') or 'outlet'} pipe, and no hole for it is printed where the app could read it: the plumber confirms its size")
        confirm = [c for c in (size.get("why") if size["status"] != "printed" else None, hole["why"] if size["status"] == "printed" else None,
                               "it stands in an opening the framing plan already draws in the slab: no sleeve of its own may be needed" if inside else None,
                               apart, *doubt, None if m.service else "which of these services it is, the drawing does not say") if c]
        sleeves.append({"no": k, "id": x["id"], "shape": "round", "service": m.service or "one of " + ", ".join(m.left or m.group or ["the services in its note"]),
                        "service_basis": (m.shown[1] if m.shown and m.service else "the drain mark on the plan" if x["basis"] == "drain" else _basis(m) if m.service and m.rows and m.rows[0].get("pipe_systems") else
                                          "what the plan draws the pipe as" if m.service and not m.rows else "the note beside its tag" if m.service else "not known: the note names the row's services, not which pipe is which" if m.group else "not known: the drawing does not say"),
                        "tag": "/".join(m.tags) or m.read_tag or None, "tag_unread": _tag_lost(m) and not m.read_tag and not m.list_tag, **({"tag_list": m.list_tag} if m.list_tag else {}), "at_pt": [round(x["at"][0], 2), round(x["at"][1], 2)], "pipe_size": dict(size, basis=size["riser"] if size.get("riser") and not size.get("on_plan") else ("the note whose arrow points at it" if m.rows and m.rows[0].get("end_note") else "the note beside its tag") if size["status"] == "printed" else None),
                        "hole": hole, "passes": {"status": "asked" if x["basis"] == "person" else "proven", "basis": x["basis"], "text": x["text"],
                                                  "from_above": floor, "from_below": below if q is not None else None},
                        "dims": dims, "dims_why": why, "tolerance_in": tol, "source": {"sheet": m.sheet, "at_sheet_pt": [round(v, 2) for v in m.sheet_at], "below_sheet": q.sheet if q else None},
                        **({"ended": ended} if ended else {}), **({"whole": dict(drops)} if drops else {}), **({"drop_said": x["drop_said"]} if x.get("drop_said") else {"drop_on": on} if (on := _drop_on(m)) else {}), "in_opening": bool(inside), "trouble": [], "confirm": confirm, "doubt": [c for c in ([apart] if apart else []) + doubt]})
    sleeves = NO.keep(sleeves, answers, floor, ppi)
    _probably(no, sleeves, ppi)
    ask = _questions(ask, sleeves, rule, S, floor)
    outlets = O.rows(S, floor, frame, ppi, rule, grid, _up_eighth(math.sqrt((3 * max((_lineup_in(s["reg"], ppi)[0] or 1.0 for s in S.sheets[floor].values() if not s["why_not"]), default=1.0)) ** 2 + (3 * (g_rms or 0.0)) ** 2 + (3 * DRAWN_PT / ppi) ** 2)),
                     sleeves, members, openings)
    ask += outlets.pop("questions")
    ledger = L.with_outlets(ledger, outlets["outlets"], outlets["outlets_not_placed"])
    notes += _unlooked(S, floor)
    if sleeves and void is not None and not openings and not any(areas for _s, areas in void):
        notes.append("NO OPENING IN THIS SLAB WAS READ" + (f" on {', '.join(s for s, _a in void)}" if void else ": no framing plan of this floor could be used") + ". A sleeve may stand where the floor is open: hold the stairs, shafts and open areas "
                     "against this drawing.")
    if S.order_against and any(m.group for m in S.marks.get(floor, ())):
        n = len(S.order_against)
        told = any(m.shown for m in S.marks.get(floor, ()))
        notes.append(("A pipe of a row carries its service where the plans show it, floor over floor or by a name along its line; the others are named as one of several" if told else "Which pipe of a row is which service is not known") +
                     f": at {n} row{'s' if n > 1 else ''} of this set ({', '.join(sorted({str(k[0]) for k in S.order_against}))}) the {'plans' if told else 'pipes of the floor below'} show that the circles do NOT stand in the order of the "
                     "note, so that order is not taken for any row.")
    over = S.storeys[S.storeys.index(floor) + 1:][:1]
    if over and over[0] in S.missing and S.marks.get(floor):
        notes.append(f"No plumbing plan of {the_floor(over[0])}, the floor above, was read: the holes its pipes make are in no drawing of this set.")
    if floor in H.ROOFS and sleeves and W.floors_only(rule.get("quote")):
        notes.append("The note the size of the holes is taken from speaks of floors and not of the roof: ask the engineer whether it holds for the holes of this roof.")
    if scaled:
        notes.append(scaled["text"][0].upper() + scaled["text"][1:] + ".")
    if grid.get("against"):
        notes.append(grid["against"] + ".")
    worst = max(tols, key=lambda v: v[1]) if tols else None
    tol = None if not worst else {"lineup_in": round(math.hypot(worst[0][0], worst[0][1]), 2), "scale_in": round(worst[0][2], 2), "total_in": worst[1],
                                  "how": "three times the usual error of the line-up of the plumbing plan" + (" and of the framing plan" if g_rms is not None else "") + (", and of the sheet the grid is from" if (grid.get("from") or {}).get("rms_in") else "")
                                  + " with the architect's plan, and what the scale of the plan can show" + (", and how far the plumbing plans of two floors stand apart" if S.step_in.get(floor) else "") + ", added as squares",
                                  "text": f"Places are read from the drawings to within {Z.said(worst[1])}."}
    refused = [s for s in S.sheets[floor].values() if s["why_not"]]
    status = "refused" if not sleeves and refused else "ready" if sleeves and not refused and grid["status"] == "proven" and not ask and not outlets["outlet_counts"]["not_placed"] and all(s["hole"]["d_in"] and not s["pipe_size"].get("unsure") for s in sleeves) else "partial"
    why = []
    if refused:
        why.append("; ".join(f"{s['sheet']} was not used: " + PC.after_its_name(s['sheet'], str(s['why_not']).removeprefix(f"{s['sheet']}: ")) for s in refused))
    if grid["status"] != "proven":
        why.append(f"no dimensions: {grid['why']}")
    if not sleeves and not refused:
        why.append("no pipe on this floor's plumbing plans could be shown to go through its slab")
    grid.pop("registration")
    if lowest:
        notes.append("This is the lowest slab the plans draw: pipes through it go into the ground or the space below, and it is taken as the floor these plans call "
                     f"the {N.said(floor)}.")
    disagree = DR.for_the_engineer(S.drops, S.diagram_ends, sleeves, floor)
    if disagree:
        doc["disagree"] = disagree
    rows_ = [x for x in go if x.get("drops_in_row")]
    if rows_:
        n, k = len(rows_), round(sum(x["drops_in_row"][0] / x["drops_in_row"][1] for x in rows_))
        called = " No riser diagram that the app could read shows their end: check." if any(x["drops_in_row"][2] for x in rows_) else ""
        notes.append(f"ROWS WITH A DROP: {n} holes to confirm stand in rows where the note calls one or more pipes a drop to a fixture. {n - k} of these {n} pipes go through this slab, and {k} drop{'s' if k == 1 else ''} to a fixture and get{'s' if k == 1 else ''} no hole. "
                     "Which is which, the drawings do not say." + called)
    return E.decided(_counted(dict(doc, status=status, reason=". ".join(w[0].upper() + w[1:] for w in why) + "." if why else None, tolerance=tol, grids=grid, sleeves=sleeves, frame_members=members, openings=openings, crossed=void,
                         trouble=[], not_read=[t for t in empty["not_read"] if t not in NOT_READ[2:]] if outlets["outlet_counts"]["looked"] else empty["not_read"], other_sheets=empty["other_sheets"], checked=_checked(S, floor, frame, members, no_lines, held), joists=empty["joists"], opening_notes=empty["opening_notes"],
                         unnamed_sheets=S.unnamed, questions=ask, notes=notes + [L.words(ledger, len(sleeves))] * bool(ledger["marks"]), ledger=ledger, **outlets), no))


def _crossed(S: _Set, floor: str, frame: str) -> Optional[List[Tuple[str, List[List[float]]]]]:
    """The areas this floor's framing plans cross out, on the floor's page: [(sheet, [[x0, y0, x1, y1]])]. None when the reading is older than the look for them."""
    if S.crossed is None:
        return None
    out = {}
    for r in S.members.get(floor, ()):
        s, reg = r.get("s_sheet") or {}, r.get("registration") or {}
        pid = str(s.get("page_id"))
        if pid in out or _page(r) != frame or not reg.get("usable") or r.get("refused") or pid not in S.crossed:
            continue
        areas = []
        for x0, y0, x1, y1 in S.crossed[pid]:
            (a, b), (c, d) = to_arch(x0, y0, reg), to_arch(x1, y1, reg)
            areas.append([min(a, c), min(b, d), max(a, c), max(b, d)])
        out[pid] = (str(s.get("sheet_number")), areas)
    return list(out.values())


_HOT = {"hot water", "hot water return"}


def _against(m: _Mark) -> List[Tuple[str, str]]:
    """The tags of a pipe that name another service than the one its line is drawn as: [(tag, the service the tag says)]."""
    out = []
    for r in m.rows:
        t = r.get("tag_system")
        if t and m.service and t != m.service and not {t, m.service} <= _HOT and (str(r.get("tag_id") or ""), t) not in out:
            out.append((str(r.get("tag_id") or ""), t))
    return out


def _basis(m: _Mark) -> str:
    bad = _against(m)
    if all(r.get("end_note") for r in m.rows):
        return "what the plan draws the pipe as"
    return f"the layer its line is drawn on; its tag says {bad[0][1]}" if bad else "the pipe's layer and its tag"


def _doubts(m: _Mark, q: Optional[_Mark], x: dict) -> List[str]:
    """What is not sure of a sleeve that is drawn, beside its size: printed on the sheet, in the list and on the screen."""
    out = [x["doubt"]] if x.get("doubt") else []
    out += [f"a second mark at this place is drawn as {', '.join(m.also)}, and this one as {m.service}"] if m.also else []
    out += [f"its tag says {t}{f' ({tag})' if tag else ''} and its line is drawn as {m.service}" for tag, t in _against(m)]
    if _named_apart(m, q):
        out.append(f"{m.sheet} tags it {'/'.join(m.tags)}, and {q.sheet}, the floor below, tags the pipe at this place {'/'.join(q.tags)}")
    return out


def _drawn_drop(m: _Mark) -> Optional[str]:
    """What is said of a drop that a riser diagram alone takes through the slab: no plan shows that."""
    on = sorted({s for r in m.rows or () for v in (r.get("drops_drawn") or {}).values() for s in v}) if _only_drops(m) else []
    return f"{m.sheet} says DROP, and only riser diagram{'s' if len(on) > 1 else ''} {DR._and(on)} show{'' if len(on) > 1 else 's'} it going through the slab" if on else None


def _only_drops(m: _Mark) -> bool:
    """Whether the note of this pipe says no more of its way through the slab than DROP."""
    ls = [p for r in m.rows or () for p in Z.own_lines(r, m.service) if Z.DOWN in p["ways"]]
    return all(DR._DROP.search(p["text"].upper()) for p in ls) if ls else any(DR.from_picture(r) for r in m.rows or ())


def _checked(S: _Set, floor: str, frame: Optional[str], members: Sequence[dict], no_lines: Sequence[Tuple[str, str]] = (), under: Optional[dict] = None) -> Dict[str, Any]:
    """What the sleeves of a floor were held against: {"framing": whether a framing plan could be used, "sheets", "kinds": {kind: how many}, "text", "not_held":
    what they were NOT held against, each with the reason, though the set has it}."""
    n: Dict[str, int] = defaultdict(int)
    for m in members:
        w = _BLOCKING.get(m["kind"])
        if w and not m.get("under"):
            n[w] += 1
    sheets = sorted({str(m["sheet"]) for m in members if m.get("sheet") and not m.get("under")})
    joists = _joists(S, floor)
    joist = [f"any joist: {', '.join(joists['sheets'])} frames this floor with joists" + (f" ({joists['what']})" if joists["what"] else "") + " and does not draw them one by one"] if joists else []
    if not n:
        had = [r for r in S.members.get(floor, ())]
        low = sorted({str(m["sheet"]) for m in members if m.get("under")})
        return {"framing": False, "sheets": [], "kinds": {}, "under": low, "not_held": joist, "text": "NOT CHECKED against columns, walls, beams or stairs: "
                + ("the framing plan of this floor could not be used" if had else "no framing plan of this floor could be used")}
    said = [f"{k} {w}{'s' if k > 1 else ''}" for w, k in sorted(n.items(), key=lambda kv: -kv[1])]
    none = [w + "s" for w in ("column", "wall", "beam", "stair") if w not in n]
    text = f"Checked against {', '.join(said)} of {', '.join(sheets)}" + (f"; no {' and no '.join(none)} could be read there" if none else "")
    more = [m for m in members if m.get("under")]
    if more:
        by: Dict[str, int] = defaultdict(int)
        for m in more:
            by[_BLOCKING[m["kind"]]] += 1
        text += "; and against " + ", ".join(f"{k} {w}{'s' if k > 1 else ''}" for w, k in sorted(by.items())) + f" that hold{'s' if len(more) == 1 else ''} this slab from below and end{'s' if len(more) == 1 else ''} at it ({', '.join(sorted({str(m['sheet']) for m in more}))})"
    elif under and under["sheets"]:
        text += f"; the columns and walls of the floor below ({', '.join(under['sheets'])}) stand at the same places"
    out = []
    lost: Dict[str, str] = {}
    for r in S.members.get(floor, ()):
        s, reg = str((r.get("s_sheet") or {}).get("sheet_number")), r.get("registration") or {}
        if s not in sheets:
            lost.setdefault(s, str(reg.get("refused") or r.get("refused") or (None if _page(r) == frame else "it is laid on another architect's plan") or "it could not be lined up"))
    out += [f"what {s} draws: it could not be used ({w.removeprefix(s + ': ')})" for s, w in sorted(lost.items())]
    by_sheet: Dict[str, List[str]] = defaultdict(list)
    for s, name in no_lines:
        if s not in lost:
            by_sheet[s].append(name)
    out += [f"beam{'s' if len(v) > 1 else ''} {', '.join(v)} of {s}: named there, and the lines could not be read" for s, v in sorted(by_sheet.items())]
    if under and under["why"]:
        out.append(f"the columns and walls under this slab: {under['why']}")
    return {"framing": True, "sheets": sheets, "kinds": dict(n), "text": text, "not_held": out + joist}


def _unlooked(S: _Set, floor: str) -> List[str]:
    out = []
    blind = sorted(str(s["sheet"]) for pid, s in S.sheets[floor].items() if pid not in S.looked[floor])
    if blind and not S.looked[floor]:
        out.append(f"Pipe marks and drains without a tag were not read on {', '.join(blind)}: check that sheet for them, or read the drawings again.")
    n = S.round_marks[floor] + len(S.others[floor])
    if n:
        out.append(f"{n} more round mark{'s' if n > 1 else ''} of the plumbing plans of this floor {'are' if n > 1 else 'is'} no pipe the app could tell (a valve, a meter, a fixture's outlet, or a mark it does not know). No tag that was read points "
                   f"at {'them' if n > 1 else 'it'}, and {'they are' if n > 1 else 'it is'} not drawn as {'pipes' if n > 1 else 'a pipe'}: look the plan over for {'them' if n > 1 else 'it'}.")
    return out


def _as_shown(m: _Mark, q: Optional[_Mark] = None) -> _Mark:
    """A pipe of a row with the one line of the note the drawings show to be its own. What goes through the slab and where is settled before, by the row."""
    if q is not None and m.group and not m.shown and q.shown and R.can_order(q):       # a pipe drawn from the floor below: what is shown of it there
        s = R.lines(q.rows[0])[q.shown[0]]["service"]
        if s in m.group and list(m.group).count(s) == 1:
            out = _Mark(**{n: getattr(m, n) for n in _Mark.__slots__})
            out.service, out.group, out.shown = s, None, q.shown
            return out
    if m.shown and m.group and not R.can_order(m):           # the floor below left it fewer lines than its row has: its own is one of them
        ls = R.lines(m.rows[0]) if m.rows else []
        s = ls[m.shown[0]]["service"] if len(ls) > m.shown[0] and ls[m.shown[0]] else None
        if s in m.group:
            out = _Mark(**{n: getattr(m, n) for n in _Mark.__slots__})
            out.service, out.group, out.rows = s, None, [R.own(m.rows[0], m.shown[0])]
            return out
    if not m.shown or not m.group or not R.can_order(m):
        return m
    out = _Mark(**{n: getattr(m, n) for n in _Mark.__slots__})
    R.give(out, m.shown[0])
    return out


def _size(m: _Mark, q: Optional[_Mark], floor: str) -> Dict[str, Any]:
    got = []
    if m.floor != floor and m.rows:                        # the pipe is known from the floor below: what it says of its way up, and this floor's tag of its way down
        got = [dict(Z.pipe_size(r, m.service, way), sheet=r.get("plumbing_sheet")) for r, way in [(m.named, Z.DOWN)] * bool(m.named) + [(r, Z.UP) for r in m.rows]]
        out = Z.agreed(sorted(got, key=lambda s: s["status"] != "printed"))
        return dict(out, sheet=out.get("sheet") or m.sheet)
    for mark, way in ((m, Z.DOWN), (q, Z.UP)):
        for r in (mark.rows if mark else ()):
            if m.page != mark.page and way == Z.DOWN:
                continue
            s = Z.pipe_size(r, m.service, way)
            if s["status"] != "printed" and way == Z.DOWN and m.ways == (Z.UP,):
                continue
            got.append(dict(s, sheet=r.get("plumbing_sheet")))
    if not m.rows and m.size_text:
        v = Z.inches(re.sub(r"[\"”]", "", str(m.size_text)))
        if v in Z.NOMINAL:
            got.append({"status": "printed", "inches": v, "text": Z.said(v), "quote": str(m.size_text), "why": None, "sheet": m.sheet})
    if m.through_roof and not q:
        got = [dict(Z.pipe_size(r, m.service, Z.UP), sheet=r.get("plumbing_sheet")) for r in m.rows]
    if m.service is None and m.group:
        return {"status": "to_confirm", "inches": None, "text": None, "quote": None, "sheet": m.sheet, "why": _size_in_a_row(m)}
    out = Z.agreed(got)
    out.setdefault("sheet", m.sheet)
    if out["status"] == "printed" and _named_apart(m, q, surely=True):          # two names at one place: the size must stand on both plans
        own = sorted({p["inches"] for r in m.rows for p in Z.note_lines(r) if p["inches"] and Z.DOWN in p["ways"]})
        if own != [out["inches"]]:
            if not own:                                      # one size, at a tag that is not surely this pipe's
                one = f"{Z.said(out['inches'])} is printed on the floor below ({q.sheet}) at {'/'.join(q.tags)}"
                return dict(out, status="to_confirm", inches=None, text=None, differ=True, only_below=one, why=f"{one}, and it is not certain that this is the same pipe")
            return dict(out, status="to_confirm", inches=None, text=None, differ=True, why=(f"{m.sheet} prints {' and '.join(map(Z.said, own))} at {'/'.join(m.tags)}, and ")
                        + f"{q.sheet}, the floor below, {Z.said(out['inches'])} at {'/'.join(q.tags)}")
    return out


def _by_riser(S: _Set, m: _Mark, q: Optional[_Mark], floor: str, size: Dict[str, Any], rule: dict) -> Dict[str, Any]:
    """The pipe's size with what the riser diagrams say of its riser, its service and this slab. A size printed on the plan stands; where the diagram prints
    another, both are quoted and it is to confirm. For a pipe the drawing does not name among those of its row: each one's size, and the hole when one hole fits
    them all."""
    tags = [t for t in dict.fromkeys(m.tags or ([m.read_tag] if m.read_tag else []) or (q.tags if q else []) or ([q.read_tag] if q and q.read_tag else []))]
    if not S.risers.readings or not tags:
        return size
    if m.service is None:
        among = list(dict.fromkeys(m.left or m.group or ()))
        got = [(s, S.risers.through(tags[0], s, floor)) for s in among] if len(tags) == 1 else []
        if not got or any(g is None for _s, g in got) or size["status"] == "printed":
            return size
        say = [f"{s} {g['text'] or (Z.said(g['maybe']) + ' to confirm' if g['maybe'] else 'no size')}" for s, g in got]
        ok = [g for _s, g in got if g["status"] == "printed"]
        words = f"riser {tags[0]} is drawn on {', '.join(sorted({g['sheet'] for g in ok}))} with " + ", ".join(say) if ok else None
        most = [g["inches"] or g["maybe"] for _s, g in got]
        if len(ok) == len(got):
            if len({g["inches"] for g in ok}) == 1:
                one = next((g for g in ok if g.get("unsure_kind") == "shared"), None) or next((g for g in ok if g.get("unsure")), ok[0])
                return dict(one, on_plan=False, riser=f"{ok[0]['says']}: the same for each pipe it can be, {'so neither the size nor the pipe is sure' if one.get('unsure') else 'so the size is sure and the pipe is not'}", sheet=ok[0]["sheet"], maybe=None)
            holes = [Z.hole_for(g, rule) for g in ok]
            if len({h["d_in"] for h in holes}) == 1 and holes[0]["d_in"]:
                return dict(size, why=f"{words}; which of them this one is, the plan does not say. One hole fits them all", riser=words, hole=holes[0])
        if words:
            return dict(size, why=f"{words}, and the plan does not say which of them this one is" + (f": {'at most' if len(ok) == len(got) else 'the largest of them is'} {Z.said(max(most))}" if all(most) else ""), riser=words, **({"at_most": max(most)} if all(most) else {}))
        return size
    got = [g for t in tags for g in [S.risers.through(t, m.service, floor)] if g]
    if not got:
        return size if size["status"] == "printed" else dict(size, why=f"{size['why']}, and " + _not_on_a_diagram(S, tags, m.service, floor))
    ok = [g for g in got if g["status"] == "printed"]
    if size["status"] == "printed":                          # a size that is not sure says nothing against one the plan prints
        ok = [g for g in ok if not g.get("unsure")]
    if len({g["inches"] for g in ok}) > 1:
        return size if size["status"] == "printed" else dict(size, why=f"{size['why']}, and the riser diagrams print different sizes for {' and '.join(tags)}")
    g = next((g for g in ok if not g.get("unsure")), ok[0]) if ok else got[0]
    if size["status"] == "printed":
        if not ok:
            return size
        if size["inches"] in g["sides"]:                    # the size on one side of the slab is no contradiction: the diagram changes it at this floor
            return dict(size, on_plan=True, riser=g["says"] if g["inches"] == size["inches"] else f"{g['sheet']} prints {' and '.join(map(Z.said, g['sides']))} on the two sides of this floor")
        return dict(size, status="to_confirm", inches=None, text=None, quote=f"{size.get('quote') or size['text']}; {g['quote']}",
                    why=f"the plan and the riser diagram print different sizes: {size['text']} on {size.get('sheet') or m.sheet}, and {g['text']} on {g['sheet']}", against={"plan": size["text"], "riser": g["text"], "says": g["says"]})
    own = sorted({p["inches"] for mark in (m, q) if mark for r in mark.rows for p in Z.own_lines(r, m.service) if p["inches"]})
    changes = ok and len(own) > 1 and set(own) <= set(g["sides"]) and g["inches"] == max(own)      # the plans over and under the floor print what the diagram prints over and under it
    if not changes and (len(own) > 1 or own and ok and own != [g["inches"]]):         # the plans do not agree among themselves: the diagram is said beside them and settles nothing
        return dict(size, why=f"{size['why']}. {g['sheet']} prints {g['text']} for the riser", only_below=None) if ok else size
    if ok:
        return {"status": "printed", "inches": g["inches"], "text": g["text"], "quote": g["quote"], "why": None, "sheet": g["sheet"], "on_plan": False, "riser": g["says"],
                **({"unsure": g["unsure"], "unsure_kind": g["unsure_kind"]} if g.get("unsure") else {})}
    return dict(size, why=g["why"], quote=size.get("quote") or g["quote"], maybe=g.get("maybe"), **({"not_through": True} if g.get("not_through") else {}), **({"differ": True, "only_below": None} if g.get("clash") else {}), corner=g.get("on") if g.get("corner") else None, **({"corner_at": g["at"]} if g.get("corner") else {}))


def _not_on_a_diagram(S: _Set, tags: Sequence[str], service: Optional[str], floor: str) -> str:
    """Why the riser diagrams give this pipe no size: none draws it there, or one draws a pipe whose tag names it with others or only may name it ("P-1 THRU 4", "P-1-4")."""
    name = "/".join(tags)
    near: Dict[str, set] = defaultdict(set)
    for sh, t in {(str(q["sheet"]), str(q["tag"])) for (_no, sv), qs in S.risers.by.items() if sv == service for q in qs if floor in q["lines"] and RT.may_be(q["tag"], tags)}:
        near[sh].add(t)
    if near:
        say = "; ".join(f"{sh} draws {', '.join(sorted(ts)[:3])}{' and more' if len(ts) > 3 else ''}" for sh, ts in sorted(near.items()))
        return f"on the riser diagrams that were read, no pipe that is surely {name} alone has a size there ({say})"
    return f"the riser diagrams that were read do not draw a {service} pipe of riser {name} at this floor"


def _by_mark(S: _Set, x: dict, floor: str, size: Dict[str, Any]) -> Dict[str, Any]:
    """The outlet of a drain whose plan prints no size: what the riser diagrams print in front of the drain's own mark on this floor."""
    m = x["m"]
    if x["basis"] != "drain" or size["status"] == "printed" or m.floor != floor:
        return size
    own = next((d for d in (S.drain_marks or {}).get(str(m.drawn_on)) or () if math.dist(d["at"], m.sheet_at) <= 1.0), None)
    g = DM.size_of(S.riser_sheets, own["marks"], floor, own.get("shared") or ()) if own else None
    if not g:
        return size
    if g["status"] == "printed":
        return {"status": "printed", "inches": g["inches"], "text": g["text"], "quote": g["quote"], "why": None, "sheet": g["sheet"], "on_plan": False, "riser": g["says"]}
    return dict(size, why=g["why"], quote=g["quote"], maybe=g["maybe"], **({"differ": True} if g.get("differ") else {}))


def _size_in_a_row(m: _Mark) -> str:
    """Why a pipe of a row has no size: the note prints none, or it prints them and which pipe is which stays open."""
    ls = [q for r in m.rows[:1] for q in Z.note_lines(r)]
    sized = sum(1 for q in ls if q["inches"])
    if not sized:
        return "the plan prints no size beside it, and does not say which pipe of the row it is"
    return f"the note prints a size for {'each pipe' if sized == len(ls) else 'some pipes'} of the row, and the plan does not say which pipe is which"


def _dist_pt(a, b) -> float:
    return math.dist(a, b)


def _mark_shown(S: _Set, m: _Mark, floor: str, at) -> dict:
    """What a question about one pipe shows: the pipe on the plan that draws it, which may be the plan of the floor below."""
    below = m.floor != floor and next((p for p, s in S.sheets.get(m.floor, {}).items() if s["sheet"] == m.sheet), None)
    if below:
        return LK.look(m.sheet, [m.sheet_at], note=LK.note_of(m), page=below, title=f"the plan of {the_floor(m.floor)}" if m.floor != BELOW_SLAB else "the underground plan")
    return LK.look(m.sheet, [at], note=LK.note_of(m))


def _rows_shown(S: _Set, floor: str, ms: Sequence[_Mark]) -> List[dict]:
    """What a question about pipes side by side shows: the whole row of each of them, with its note."""
    out: Dict[Any, dict] = {}
    for m in ms:
        k = _row_of(m)
        row = [x for x in S.marks.get(floor, ()) if k and x.page == m.page and _row_of(x) == k] or [m]
        if m.page == S.page_of.get(floor):
            out.setdefault(k or id(m), LK.look(m.sheet, [x.at for x in row], note=LK.note_of(m), name="/".join(m.tags) or m.read_tag or None))
    return list(out.values())


def _questions(ask: List[dict], sleeves: List[dict], rule: dict, S: _Set, floor: str) -> List[dict]:
    out = []
    if rule["source"] == "none" and sleeves:
        out.append({"id": "hole_rule", "text": "How much larger than the pipe is the hole? The app suggests: " + Z.SUGGESTED["text"] + " (the app's suggestion, not the engineer's).",
                    "why": rule["why"], "sleeve_nos": [s["no"] for s in sleeves if s["pipe_size"]["status"] == "printed"], "answer": None})
    rows = [s["no"] for s in sleeves if s["service"].startswith("one of ")]
    open_ = [m for m in S.marks.get(floor, ()) if m.group and not m.shown and R.can_order(m) and S.order_helps(m)] if not S.order_said and not S.order_against else []
    if open_:                                            # asked once for the set: a yes or a no is an answer
        ex = next((m for m in open_ if m.tags), None) or open_[0]
        out.append({"id": "row_order", "text": f"{ex.sheet} draws the pipes of riser {'/'.join(ex.tags) or 'with no tag'} side by side with one note ({', '.join(ex.group)}), and other risers the same way. "
                    "Do the pipes stand in the order of the note, on every floor?",
                    "why": "the drawing does not say which pipe of the row is which. If you are not sure, leave it open: a wrong yes gives pipes the wrong service and size", "sleeve_nos": rows, "answer": None,
                    "at_pt": [round(v, 2) for v in ex.at] if ex.page == S.page_of.get(floor) else None, "looks": _rows_shown(S, floor, [ex])})
    like = [m for m in S.marks.get(floor, ()) if m.group and _row_of(m) in S.alike and any(_dist_pt(s["at_pt"], m.at) <= 1.0 for s in sleeves)] if S.alike_said not in ("yes", "no") else []
    if like:                                             # asked once for the set, about the rows the plans leave open
        names = list(dict.fromkeys("/".join(m.tags) or m.read_tag or "without a tag" for m in like))
        out.append({"id": "row_pattern", "text": f"At the risers whose pipes the plans tell apart, the pipes stand one after another as {S.alike_words}. Do the pipes of the other risers ({', '.join(names[:8])}{' and more' if len(names) > 8 else ''} on this floor) "
                    "stand the same way, on every floor?",
                    "why": "for these risers the drawing does not say which pipe of the row is which. If you are not sure, leave it open: a wrong yes gives pipes the wrong service and size",
                    "sleeve_nos": [s["no"] for s in sleeves if any(_dist_pt(s["at_pt"], m.at) <= 1.0 for m in like)], "answer": None,
                    "at_pt": [round(v, 2) for v in like[0].at] if like[0].page == S.page_of.get(floor) else None, "looks": _rows_shown(S, floor, like)})
    corner = [s for s in sleeves if s["pipe_size"].get("corner")] if S.corner_said not in ("yes", "no") else []
    if corner:
        s = corner[0]
        look = RL.of(S.riser_sheets, s["pipe_size"]["corner"], *s["pipe_size"]["corner_at"])
        out.append({"id": "riser_corner", "text": f"{s['pipe_size']['corner']} prints {Z.said(s['pipe_size']['maybe'])} in the corner between riser {s['tag']} and its branch, and at other risers the same way. Is that the size of the riser?",
                    "why": ("the size in the red box stands as near to the branch as to the blue riser. " if look else "the size stands as near to the branch as to the riser. Look at the riser diagram: ") + ("A" if look else "a") + " yes takes such a size for the riser at every riser of the set", "sleeve_nos": [x["no"] for x in corner], "answer": None, "at_pt": None, **({"piece": look} if look else {})})
    ppi = S.scales.get(S.page_of.get(floor) or "") or 1.0
    for q in ask:
        tags, sv = list(q.pop("tags", None) or ()), q.pop("service", None)
        same = [(math.dist(s["at_pt"], q["at_pt"]) / ppi, s["no"]) for s in sleeves if RT.same(tags, RT.split(s["tag"])) and s["service"] == sv] if tags and q.get("at_pt") else []
        if same:
            d, no = min(same)
            q["why"] += f". Sleeve {no} of this drawing is the same riser, {feet(d)} away: a yes here draws a second hole for it"
            q["sleeve_nos"] = [no]
        out.append(q)
    return out


def _sheets_used(S: _Set, floor: str, ppi: Optional[float], proofs: dict) -> List[dict]:
    from lib.plan_sheet import PT_PER_INCH
    k = PT_PER_INCH / ppi if ppi else 1.0

    def view(reg, why):
        reg = reg or {}
        return {"usable": bool(reg.get("usable")) and not why, "scale": scale_of(reg), **({"rotation": reg["rotation"]} if reg.get("rotation") else {}), "dx": reg.get("dx"), "dy": reg.get("dy"),
                "rms_in": None if reg.get("rms_in") is None else round(reg["rms_in"] * k, 2), "max_in": None if reg.get("max_in") is None else round(reg["max_in"] * k, 2),
                "margin": reg.get("margin"), "anchor_fraction": reg.get("anchor_fraction"), "why_not": why, "proofs": []}
    out = []
    for pid, s in sorted(S.sheets.get(floor, {}).items(), key=lambda kv: str(kv[1]["sheet"])):
        lu = view(s["reg"], s["why_not"])
        if lu["usable"]:
            lu["proofs"].append({"by": "corners", "ok": True, "text": f"{(s['reg'] or {}).get('anchors')} corners of the architect's walls fall on this sheet's"})
        lu["proofs"] += proofs.get(pid) or []
        out.append({"role": "plumbing", "sheet_number": s["sheet"], "title": S.titles.get(pid), "file_name": s["file"], "page_number": s["page"], "page_id": pid, "lineup": lu})
    seen = set()
    for r in S.members.get(floor, ()):
        sh = r.get("s_sheet") or {}
        if sh.get("page_id") in seen:
            continue
        seen.add(sh.get("page_id"))
        reg = r.get("registration") or {}
        out.append({"role": "framing", "sheet_number": sh.get("sheet_number"), "title": sh.get("sheet_title"), "file_name": sh.get("file_name"), "page_number": sh.get("page_number"),
                    "page_id": sh.get("page_id"), "lineup": view(reg, None if reg.get("usable") else reg.get("refused") or r.get("refused") or "it could not be lined up")})
    return out


def drops_in(doc: dict) -> List[dict]:
    """The pipes marked DROP that have no hole: they stand on the sheet as broken rings (lib.plan_sleeve_drop_sheet), and are not among those with no place."""
    return [n for n in doc.get("not_placed") or () if n.get("drop")]


def _counted(doc: dict, no: List[dict]) -> dict:
    no = sorted(no, key=lambda n: (str(n["reason"]), str(n["sheet"]), str(n["tag"]), n["at_sheet_pt"] or [0, 0]))
    s = doc["sleeves"]
    return dict(doc, not_placed=no, counts={"placed": len(s), "sized": sum(1 for x in s if x["hole"]["d_in"]), "to_confirm": sum(1 for x in s if x["confirm"]),
                                            "trouble": 0, "not_placed": sum(n["count"] for n in no if not n["settled"] and not n.get("drop")), "settled": sum(1 for n in no if n["settled"] and not n.get("drop")), "drops": sum(1 for n in no if n.get("drop"))})


# ── what the sheets themselves must say (the only step that opens pages) ────

#: a printed word of the architect's plan found again on the plumbing sheet's underlay: how near (real inches), how many, what share
WORD_IN, WORDS_MIN, WORDS_SHARE = 6.0, 5, 0.8


def words_agree(a_words: Sequence[tuple], p_words: Sequence[tuple], reg: dict, ppi: float) -> Optional[Dict[str, Any]]:
    """A second look at a line-up, by print: the room names both sheets print must stand at the same places. {by, ok, text}; None when too few names are on
    both to say. Words are (text, x, y)."""
    def names(ws):
        out = defaultdict(list)
        for t, x, y, *_ in ws:
            if re.fullmatch(r"[A-Z][A-Z/&.\-]{3,}", str(t).upper()):
                out[str(t).upper()].append((x, y))
        return out
    A, B = names(a_words), names([(w[0], *to_arch(w[1], w[2], reg)) for w in p_words])
    reach, near, off = 120.0 * ppi, [], 0
    for t in sorted(set(A) & set(B)):
        for q in B[t]:
            d = min(math.dist(q, p) for p in A[t])
            if d <= reach:
                near.append(d / ppi)
            else:
                off += 1
    if len(near) < WORDS_MIN:
        return None
    n = sum(1 for d in near if d <= WORD_IN)
    if n >= WORDS_SHARE * len(near):
        return {"by": "room names", "ok": True, "text": f"{n} of {len(near)} words both sheets print stand at the same place (within {WORD_IN:.0f} in)"}
    # words written by the plumber at his own places prove nothing against the line-up; words that all stand off by ONE step do
    return None if n >= 3 else _stepped(A, B, reach, ppi)


def _stepped(A, B, reach, ppi) -> Optional[Dict[str, Any]]:
    v = np.array([(q[0] - p[0], q[1] - p[1]) for t in sorted(set(A) & set(B)) for q in B[t] for p in A[t] if math.dist(p, q) <= reach])
    if not len(v):
        return None
    best = max((int((np.hypot(*(v - w).T) <= 2.0 * ppi).sum()), tuple(w)) for w in v)
    n = sum(len(B[t]) for t in set(A) & set(B))
    if best[0] >= max(WORDS_MIN, WORDS_SHARE * n) and math.hypot(*best[1]) > WORD_IN * ppi:
        return {"by": "room names", "ok": False, "text": f"the room names both sheets print stand {feet(math.hypot(*best[1]) / ppi)} apart when the sheets are laid over each other: the line-up is wrong"}
    return None


def read_sheets(*, plumbing: Sequence[dict], structure: Sequence[dict], scales: Dict[str, float], pages: Sequence[dict], open_page, progress=None,
                mine: Optional[Collection[str]] = None) -> Dict[str, Any]:
    """What `build_floors` needs beside the stored rows, read once and stored with them: {"scales", "titles", "grids", "rules", "proofs", "shifts",
    "page_sizes"}. `pages`: the set's page references; `open_page(ref)`: the page (lib.plan_page.PlanPage's face). A page that will not open is left out.
    `progress(done, of, text)` after each page. `mine`: the page ids of the set being drawn, when `pages` holds another set's too: a grid sheet of another
    set is not this set's."""
    from lib import plan_sleeve_beams as B
    from lib.plan_sleeves import sheet_dates
    from lib.plan_structural_concrete import printed_scales, sheet_pt_per_in
    refs = {str(p.get("page_id")): p for p in pages}
    titles = {k: str(p.get("sheet_title") or "") for k, p in refs.items()}
    S = _Set(list(plumbing), list(structure), scales, titles)
    out: Dict[str, Any] = {"scales": dict(S.scales), "titles": {}, "grids": {}, "rules": [], "proofs": {}, "shifts": {}, "page_sizes": {}, "others": other_sheets(pages),
                           "named": named_floors(pages), "unnamed": unnamed_sheets(pages), "unused": unused_sheets(pages), "beams": {}, "opening_notes": {}, "scale_notes": {}, "more_marks": {}, "crossed": {}, "fixtures": {}, "risers": [], "pipe_names": {}, "drain_marks": {}, "dates": {}, "several": {}}

    def several(pid, pg, ref, trade):
        """A sheet with the plans of several floors is laid on none of them. One that could not be looked at for it is not either."""
        if ref.get("piece"):                                # (it is one of them already: lib.plan_sheet_split)
            return
        got = PC.look(lambda: pg, titles.get(pid) or ref.get("sheet_title"), trade, "their holes")
        if got:
            out["several"][pid] = {**got, "text": PC.of_sheet(ref.get("sheet_number"), got.get("why"))}
    frames = {pid: ref for pid, ref in S.pages.items()}
    framing = {str(r["s_sheet"]["page_id"]): r["s_sheet"] for r in S.structure if (r.get("s_sheet") or {}).get("page_id")}
    p_sheets = {pid: (f, sh) for f in S.sheets for pid, sh in S.sheets[f].items()}
    notes = {k: p for k, p in refs.items() if K.is_discipline(p, "P") and k not in p_sheets}
    notes.update({str(p.get("page_id")): p for p in K.structural_notes_pages(pages) if str(p.get("page_id")) not in framing})
    todo = [("a", k, refs.get(k, v)) for k, v in sorted(frames.items())] + [("s", k, refs.get(k, v)) for k, v in sorted(framing.items())]
    todo += [("p", k, refs.get(k) or {"page_id": k, "file_name": v[1]["file"], "page_number": v[1]["page"], "sheet_number": v[1]["sheet"]}) for k, v in sorted(p_sheets.items())]
    todo += [("n", k, v) for k, v in sorted(notes.items())]
    a_words: Dict[str, list] = {}
    printed: Dict[str, List[float]] = {}
    s_ppi: Dict[str, Optional[float]] = {}
    by_grid: Dict[str, List[Tuple[float, str]]] = defaultdict(list)
    by_print: Dict[str, List[Tuple[float, str]]] = defaultdict(list)
    riser_sheet = lambda ref: bool(re.search(r"\bRISERS?\b", str(ref.get("sheet_title") or "").upper()))              # noqa: E731
    for i, (kind, pid, ref) in enumerate(todo):
        if kind == "p" and todo[i - 1][0] != "p":                   # the architect's and the engineer's sheets are read: the plans' scales are held against each other
            _settle_scales(out, by_grid, {}, refs)
        try:
            pg = open_page(ref)
        except Exception:
            logger.exception("the sheet %s could not be opened", ref.get("sheet_number"))
            pg = None
            if kind == "n" and riser_sheet(ref):            # it may draw any pipe: what it says was not seen (as in lib.plan_riser_sizes.sheets)
                out["risers"].append({"sheet": str(ref.get("sheet_number")), "title": ref.get("sheet_title"), "diagrams": [], "why": "it could not be opened"})
        if pg is not None:
            try:
                if kind == "a":
                    several(pid, pg, ref, False)
                    if pid not in out["scales"]:
                        v = _one_scale(pg)
                        if v:
                            out["scales"][pid] = v
                        else:
                            printed[pid] = _all_scales(pg)
                    a_words[pid] = [tuple(w[:3]) for w in pg.words]
                    O.look_into(out, pid, pg, out["scales"].get(pid), False)
                    out["page_sizes"][pid] = {"page_w_pt": round(float(pg.width), 2), "page_h_pt": round(float(pg.height), 2), "rotation": int(getattr(pg, "rotation", 0) or 0)}
                elif kind == "s":
                    g = G.read_grids(pg, sorted(printed_scales(pg)))
                    if g["status"] != "proven":
                        cols = [r["polygon_s"] for r in S.structure if r.get("element") == "column" and r.get("polygon_s") and str(r["s_sheet"].get("page_id")) == pid]
                        g["datum"] = G.read_datum(pg.directed_word_boxes, cols, _one_scale(pg))
                    out["grids"][pid] = g
                    k_ = s_ppi[pid] = g["ppi"] if g["status"] == "proven" else _one_scale(pg)
                    lined = {_page(r): r.get("registration") for r in S.structure if str((r.get("s_sheet") or {}).get("page_id")) == pid}
                    _by_lineup(out["scales"], [k_] if k_ else _all_scales(pg), lined.items(), printed)
                    for a_pid, reg in lined.items():
                        if a_pid and k_ and (reg or {}).get("usable"):
                            (by_grid if g["status"] == "proven" else by_print)[a_pid].append((k_ * scale_of(reg), str(ref.get("sheet_number"))))
                    outlines = [r["polygon_s"] for r in S.structure if r.get("polygon_s") and str((r.get("s_sheet") or {}).get("page_id")) == pid]
                    out["beams"][pid] = B.read_beams(pg, g["ppi"] if g["status"] == "proven" else _one_scale(pg) or sheet_pt_per_in(pg), outlines)
                    out["crossed"][pid] = OF.crossed(pg, k_)
                    said = B.opening_notes(Z.text_of_words(pg.directed_word_boxes))
                    if said:
                        out["opening_notes"][pid] = said
                elif kind == "p":
                    sh = p_sheets[pid][1]
                    several(pid, pg, ref, True)
                    out["rules"] += Z.rules_in(Z.text_of_words(pg.directed_word_boxes), ref.get("sheet_number"))
                    day = sheet_dates(pg.words)             # sorted: the last is the latest
                    if day:
                        out["dates"][pid] = day[-1]
                    if pid in titles:
                        out["titles"][pid] = titles[pid]
                    k_ = _one_scale(pg)
                    _by_lineup(out["scales"], [k_] if k_ else _all_scales(pg), [(sh["a_page"], sh["reg"])], printed)
                    if (sh["reg"] or {}).get("usable") and out["scales"].get(sh["a_page"]):
                        O.look_into(out, pid, pg, out["scales"][sh["a_page"]] / scale_of(sh["reg"]), True)
                    if k_ and sh["a_page"] and (sh["reg"] or {}).get("usable"):
                        by_print[sh["a_page"]].append((k_ * scale_of(sh["reg"]), str(ref.get("sheet_number"))))
                    marks = next((r for r in S.plumbing if r.get("record_type") == "pipe_symbols" and str(r.get("plumbing_page_id")) == pid), None)
                    if marks is not None and marks.get("status") != "failed":
                        try:                                        # open rings and boxed tags, which the stored reading has no place for
                            reg = sh["reg"] if (sh["reg"] or {}).get("usable") and not marks.get("placement_refused") else None
                            got = OR.read(pg, marks, [r for r in S.plumbing if r.get("record_type") == "stack" and str(r.get("plumbing_page_id")) == pid],
                                          (lambda x, y, reg=reg: to_arch(x, y, reg)) if reg else None)
                        except Exception:
                            logger.exception("open rings and boxed tags of a sheet could not be read")
                            got = None
                        if got and any(got.values()):
                            out["more_marks"][pid] = got
                    try:
                        drains = [s for s in (marks or {}).get("symbols") or () if "drain" in str(s.get("kind"))]
                        got = DM.beside(pg, *([(s["x"], s["y"], s.get("r") or 3.0) for s in drains if bool(s.get("size")) == sized] for sized in (False, True)))
                        if got:
                            out["drain_marks"][pid] = got
                    except Exception:
                        logger.exception("the marks beside the drains of a plan could not be read")
                    try:
                        got = PN.read(pg, [r for r in S.plumbing if r.get("record_type") == "stack" and str(r.get("plumbing_page_id")) == pid])
                        if any(got.values()):
                            out["pipe_names"][pid] = got
                    except Exception:
                        logger.exception("the names along the pipes of a plan could not be read")
                    if (sh["reg"] or {}).get("usable") and sh["a_page"] in a_words and out["scales"].get(sh["a_page"]):
                        got = words_agree(a_words[sh["a_page"]], [tuple(w[:3]) for w in pg.words], sh["reg"], out["scales"][sh["a_page"]])
                        if got:
                            out["proofs"][pid] = [got]
                else:
                    out["rules"] += Z.rules_in(Z.text_of_words(pg.directed_word_boxes), ref.get("sheet_number"))
                    if riser_sheet(ref):
                        try:
                            got = RS.read(pg, str(ref.get("sheet_number")), ref.get("sheet_title"))
                            try:
                                RL.keep(pg, got)            # what a question about it shows; without it the question stands in words
                            except Exception:
                                logger.exception("the picture of a size on a riser diagram could not be kept")
                            out["risers"].append(got)
                        except Exception:
                            logger.exception("a riser diagram could not be read")
                            out["risers"].append({"sheet": str(ref.get("sheet_number")), "title": ref.get("sheet_title"), "diagrams": [], "why": "it could not be read"})
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
        if progress:
            progress(i + 1, len(todo), f"{ref.get('sheet_number') or 'sheet'} read")
    _settle_scales(out, by_grid, by_print, refs)
    O.look_again(S, out, refs, open_page)
    drawn = lambda pid, kind: [r["polygon_s"] for r in S.structure if r.get("element") == kind and r.get("polygon_s") and str((r.get("s_sheet") or {}).get("page_id")) == pid]
    GS.add(out["grids"], {pid: {"sheet": str(sh.get("sheet_number")), "ppi": s_ppi.get(pid), "columns": drawn(pid, "column"), "walls": drawn(pid, "shear_wall")} for pid, sh in sorted(framing.items())},
           sorted({(S.page_of[f], tuple(sorted({str((r.get("s_sheet") or {}).get("page_id")) for r in S.members.get(f, ()) if _page(r) == S.page_of[f]}))) for f in S.sheets if S.page_of.get(f)}),
           pages, [*frames, *framing, *p_sheets], out["scales"], open_page, mine)
    if out["several"]:                                   # what stands on such a sheet ties no two plans together
        S = _Set(list(plumbing), list(structure), scales, titles, several=out["several"])
    out["shifts"] = _plan_shifts(S, out["scales"], refs, open_page, printed)
    return out


def _settle_scales(out: Dict[str, Any], by_grid: Dict[str, list], by_print: Dict[str, list], refs: Dict[str, dict]) -> None:
    """The scale a plan prints, held against the sheets that lie on it line for line. A grid proven by its own printed dimensions is right whatever a title
    says: its scale is used, and the drawing says so. Where no grid is proven and the printed scales of the sheets contradict one another, none is used."""
    per = lambda v: f"1 inch = {feet(72.0 / v)}"
    for pid, v in list(out["scales"].items()):
        name = str((refs.get(pid) or {}).get("sheet_number") or "the architect's plan")
        off = lambda w: abs(w - v) > SCALE_OFF * v
        got = by_grid.get(pid) or []
        if got and pid not in out["scale_notes"]:
            if max(w for w, _s in got) - min(w for w, _s in got) > SCALE_OFF * v:
                out["scales"].pop(pid)
                out["scale_notes"][pid] = {"ok": False, "text": f"the grid dimensions of {', '.join(sorted({s for _w, s in got}))} give {name} more than one scale"}
            elif off(got[0][0]):
                out["scales"][pid] = round(got[0][0], 6)
                out["scale_notes"][pid] = {"ok": True, "text": f"the scale printed on {name} ({per(v)}) is not the scale it is drawn at: {got[0][1]} lies on it line for line, and the printed dimensions of its grid lines give "
                                           f"{per(got[0][0])}. That one is used"}
        elif not got and any(off(w) for w, _s in by_print.get(pid) or ()):
            w, s = next(x for x in by_print[pid] if off(x[0]))
            out["scales"].pop(pid)
            out["scale_notes"][pid] = {"ok": False, "text": f"the scale of {name} is not sure: it prints {per(v)}, and {s}, which lies on it line for line, is printed at {per(w)}. Nothing on the sheets proves which is right"}


def _one_scale(pg) -> Optional[float]:
    """Points per real inch of the one scale a sheet prints; None when it prints none, or two."""
    from lib.plan_sleeves import page_scale
    from lib.plan_structural_concrete import printed_scales
    sc = printed_scales(pg)
    return next(iter(sc)) if len(sc) == 1 else page_scale(pg)[0] if not sc else None


def _all_scales(pg) -> List[float]:
    """Every scale a sheet prints (its plan's, a detail's), in points per real inch."""
    from lib.plan_scale import find_scale_notes
    return sorted({round(n.pt_per_in, 4) for n in find_scale_notes(list(pg.directed_word_boxes)) if n.pt_per_in})


def _by_lineup(scales: Dict[str, float], ppis: Sequence[float], pairs, printed: Dict[str, List[float]]) -> None:
    """The scale of a plan whose own was not read, from the sheet lined up with it (times what that sheet had to be stretched by). When either prints
    several scales, the plan's is the one that both of them print; when that is not exactly one, it stays unread."""
    for pid, reg in pairs:
        if not pid or pid in scales or not (reg or {}).get("usable"):
            continue
        k = scale_of(reg)
        got = [v * k for v in ppis]
        if printed.get(pid):
            got = [v for v in printed[pid] if any(abs(v - g) <= 2e-3 * v for g in got)]
        if len(got) == 1:
            scales[pid] = round(got[0], 6)


def _plan_shifts(S: _Set, scales: Dict[str, float], refs: Dict[str, dict], open_page, printed: Dict[str, List[float]]) -> Dict[Tuple[str, str], dict]:
    """Two neighbouring floors' plans that neither columns nor tagged pipes tie together, lined up with each other by the walls they share. Only a position the
    shared walls prove (lib.plan_align, the door every reader goes through) carries a sleeve from one floor to the next."""
    from lib import plan_align as AL
    from lib.plan_sheet import PT_PER_INCH, load_sheet, register_offset
    S.scales = {str(k): v for k, v in scales.items()}
    order = [f for f in S.floors if (f in S.sheets or f in S.members) and S.page_of.get(f)]
    pairs = [(S.page_of[b], S.page_of[a]) for a, b in zip(order, order[1:]) if S.page_of[a] != S.page_of[b]]
    if BELOW_SLAB in S.sheets and order:
        low = next((sh["a_page"] for sh in S.sheets[BELOW_SLAB].values() if sh["a_page"]), None)
        if low and low != S.page_of[order[0]]:
            pairs.append((S.page_of[order[0]], low))
    sheets: Dict[str, Any] = {}

    def sheet(pid):
        if pid not in sheets:
            try:
                pg = open_page(refs.get(pid) or S.pages[pid])
                try:
                    sheets[pid] = load_sheet(pg)
                finally:
                    pg.close()
            except Exception:
                sheets[pid] = None
        return sheets[pid]
    out: Dict[Tuple[str, str], dict] = {}
    for a, b in pairs:
        pa, pb = S.scales.get(a), S.scales.get(b)
        # a plan that prints two scales (its own and a detail's) has the one at which it lies on the next floor's plan line for line
        if not pa and pb and any(abs(v - pb) <= 1e-3 for v in printed.get(a, ())):
            pa = pb
        elif not pb and pa and any(abs(v - pa) <= 1e-3 for v in printed.get(b, ())):
            pb = pa
        if not pa or not pb or abs(pa - pb) > 1e-6:
            continue
        S.scales.update({a: pa, b: pb})
        S._shift.pop((a, b), None)
        if S.shift(a, b):
            scales.update({a: pa, b: pb})
            continue
        S.scales = dict(scales)
        if not sheet(a) or not sheet(b):
            continue
        try:
            reg = AL.proven_shift(sheet(a), sheet(b), census=register_offset, floors=True)
        except Exception:
            continue
        if reg.get("usable") and not reg.get("turned") and not reg.get("rotation") and abs(scale_of(reg) - 1.0) < 1e-6:
            scales.setdefault(a, pa)
            scales.setdefault(b, pb)
            S.scales = dict(scales)
            out[(a, b)] = {"dx": float(reg["dx"]), "dy": float(reg["dy"]), "err_in": 3 * float(reg.get("rms_in") or 1.0) * PT_PER_INCH / pa,
                           "how": f"{reg.get('anchors')} corners of the walls stand at the same places on both plans"}
    return out


__all__ = ["build_floors", "read_sheets", "words_agree", "feet", "of_a_sleeve_sheet", "other_sheets", "unnamed_sheets", "named_floors", "floor_rank", "the_floor", "CONTRACT_VERSION", "DRAFT"]
