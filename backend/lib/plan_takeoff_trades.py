"""THE TAKEOFF'S TRADE SHEETS FROM THE STORED PASS ROWS: walls, plumbing
stacks, structure; and a painted plan's columns on the concrete (formwork) and
sheetrock (exposed faces, wrap) sheets (proven_column_lines).

The glyph counts, areas and legend symbols of lib.plan_takeoff_export are
bound by the chat's answer gate (plan_search.answer_is_grounded). The three
families here have no sentence the gate reads: their rows are written by the
operator's passes (plan_walls, plan_stacks, plan_structural) into their own
collections. So this module applies ONE written standard, row by row, to what
each row says about itself, and nothing here measures, counts or reads a PDF:

  A line is VERIFIED when every row under it
    * says what it is (a wall has a wall-type tag, a stack a tag that the
      pass's own vote read, a member a size or schedule it states);
    * says the scale it was measured at, and that scale verified (a wall row
      exists only in a drawing whose scale verified; a refused viewport is a
      row of its own and states no length);
    * where it is placed on another sheet (stacks, structure), carries a
      registration that is usable AND confident: the live floors of
      lib.plan_registration_confidence when the row records its anchor
      fraction, else - for rows written before the floor existed - a margin
      of at least LEGACY_MIN_MARGIN, the lowest margin among the verified
      levels the floors were calibrated on (regthresh/REPORT.md).
  Anything else is REFUSED, by name, with the reason, and listed on the
  "Not verified - refused" sheet. A refusal is never turned into a number.

TRACKS ARE NEVER ADDED. Every line is per drawing track (the filed set or the
owner's post-CO set); a total is per track, and a total whose parts include a
refused part says what is missing from it.

WALLS, GROSS AND NET ARE SEPARATE LINES. A wall row's `lf` is the length where
both faces are drawn or the drawing explains the joint, and its `opening_lf`
is the doorways the pass bridged inside the run (reported, never in `lf`).
  gross  = lf + opening_lf   (the run face to face; framing, with headers)
  net    = gross - the openings MATCHED BY POSITION   (sheetrock)
A bridged doorway is matched when exactly one stored door or window symbol
lies on it and that symbol lies on no other doorway of the page. An opening
no doorway holds, and a doorway no symbol holds, are listed - the first is
not deducted from anything (it is in no run's length), the second is not
deducted from the net.
SQUARE FEET ARE NOT GIVEN: a wall's height comes from the ceiling height on the
drawings (after the MEP runs in the ceiling; the deck for full-height or rated
walls), which is not read yet. The floor-to-floor a person may confirm is NEVER
used for a quantity: every wall SF line is a refused line (SF_REFUSED).

Pure: no database, no network, no PDF.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from lib.plan_sheet_roles import typical_label

from lib import plan_column_certificate as CERT
from lib import plan_riser_tags as RT

WALLS = "Walls"
STACKS = "Plumbing stacks"
STRUCTURE = "Structure"
#: the columns of a painted plan, by the trade that builds round them: the concrete trade forms them, the sheetrock trade
#: wraps their exposed faces (proven_column_lines)
CONCRETE = "Concrete"
MASONRY = "Masonry"            # block walls (the legend says CMU)
SHEETROCK = "Sheetrock"
TRADE_SHEETS = (WALLS, STACKS, STRUCTURE, CONCRETE, MASONRY, SHEETROCK)

VERIFIED, REFUSED = "Verified", "Refused"
#: a line about something that IS in the numbers and worth a person's look: never among what was left out
CHECK = "Counted - please check"
#: looked at, and shown to be something else than what is counted: in no number, and no question for a person
SETTLED = "Left out - settled"
#: no takeoff line carries this status any more: square feet from a floor-to-floor were removed
#: (Roy, 2026-12-15). Kept only so old imports do not break.
CONFIRMED = "Operator-confirmed height"
#: the one reason every wall square-foot line is refused
SF_REFUSED = ("Square feet not given: the wall height comes from the ceiling height on the drawings, "
              "which is not read yet")
SF_REFUSED_NOTE = SF_REFUSED[0].lower() + SF_REFUSED[1:]
#: beside square feet made from the wall result's lengths (lib.plan_wall_confirm)
SF_OPENINGS_IN = "door and window openings not taken out"
SF_FROM_WHOLE = ("openings are taken off this length; the square feet beside it are made from the whole length, "
                 "openings not taken out")
SF_NO_HEIGHT_HERE = "Square feet not given: no wall height for this floor yet"
#: the printed level table and the confirmed height may differ by this (inches)
LEVEL_TABLE_TOL_IN = 0.12
FILED_LABEL = "the filed set"

#: lib.plan_registration_confidence floors (recommended pair): the module's own
#: constants, not a copy, so a change there moves this standard too
from lib.plan_registration_confidence import MIN_ANCHOR_FRACTION, MIN_MARGIN  # noqa: E402
from lib import plan_walls as _pw  # noqa: E402  (THE wall length: _pw.wall_lf)
from lib import plan_wall_confirm as _wc  # noqa: E402  (THE wall material: _wc.material_of)
#: A registration row written before the anchor fraction was recorded:
#: every verified level of the calibration had margin >= 1.618, every known
#: wrong peak <= 1.158 (plan_registration_confidence docstring).
LEGACY_MIN_MARGIN = 1.618
MIN_ANCHORS = 8

#: a gap between two pieces of one wall run at least this wide (ft) can be a
#: doorway; narrower ones are junctions, a face running on, drafting gaps
DOORWAY_MIN_FT = 1.5
#: the doorway gaps of a row must add up to its opening_lf within this (ft)
RECONCILE_FT = 0.1
#: a doorway matched to a door symbol must be as wide as the symbol's extent
#: along the wall, within this (ft): a 4'-2" gap under a symbol 3'-4" wide is
#: not matched (A-100.00's D2: the printed dimension is 3'-4")
DOOR_WIDTH_TOL_FT = 0.4
SMALL_PT = 0.5
#: a painted piece thinner than this (inches) is never its own wall line (operator, 2026-12-21)
MIN_WALL_IN = 2.5
#: AN OPEN QUESTION NEVER HIDES PROVEN WALLS (2026-12-23). A floor where a layer nobody has answered draws paired faces
#: states the walls proven on it AT LEAST, with the open layer named beside them: the question decides only the rest.
#: Every such line's note starts with AT_LEAST (lib.plan_takeoff_plain reads it).
AT_LEAST = "at least"


def at_least_note(layers: str) -> str:
    """`layers`: what is known of the floor's layers that are not in the figure (layers_said)."""
    return f"{AT_LEAST}: the walls proven on this floor; {layers}"


def layers_said(track: str, unlisted: Sequence[dict], layer_says: Dict[Tuple[str, str], str], left_out) -> str:
    """The layers of a floor whose lines are not in its figure, each with where its question stands (2026-12-24): asked and
    waiting, not asked, or answered yes and not read again yet."""
    from lib import plan_layer_questions as _lq
    got: Dict[str, List[str]] = {"open": [], "left": [], "yes": []}
    for p in unlisted:
        a = layer_says.get((track, _lq.layer_key(p.get("layer"))))
        if a == _lq.NO:
            continue
        got["yes" if a == _lq.YES else "left" if _lq.question_id(track, _lq.layer_key(p.get("layer"))) in left_out else "open"].append(
            f"layer {p.get('layer')!r} ({float(p.get('paired_lf') or 0):g} LF of paired faces)")
    return ", ".join(x for x in (
        f"{', '.join(got['open'])} not counted until a person answers \"Are these walls?\" - that answer decides only the rest"
        if got["open"] else "",
        f"{', '.join(got['left'])} not counted, not known whether they are walls (not asked: {_lq.ASKED_RULE})" if got["left"] else "",
        f"{', '.join(got['yes'])} not counted yet: a person said they are walls, read the drawings again" if got["yes"] else "") if x)


class TLine(NamedTuple):
    trade: str
    item: str              # "Wall type P2" / "Stack S-2" / "Post"
    detail: str            # size, system, schedule
    basis: str             # "Gross LF (framing)" / "Net LF (sheetrock)" / "Located"
    level: str             # the floor as the drawing titles it
    sheet: str             # drawing sheet(s)
    track: str             # the drawing set it is per
    qty: Optional[float]
    unit: str
    method: str
    source: str            # "A-100.00: AR - 6.9.26.pdf p1"
    evidence: str          # what the rows say about themselves
    status: str            # Verified | Refused
    note: str = ""         # beside-figure / caveat on a verified line
    reason: str = ""       # why refused ("" on a verified line)
    typical: Tuple[str, ...] = ()   # the floors a TYPICAL-FLOOR sheet is counted for (plan_search.typical_levels), else ()
    header_lf: float = 0.0   # on a wall's gross line: the feet of it that is header over doorways, not wall
    # WALL FEET MEASURED OR SEEN AND NOT COUNTED (2026-12-24): the feet, the few words that say why, and the tag they carry
    held_lf: Optional[float] = None
    held_why: str = ""
    held_tag: str = ""
    # the tag they carry is a type: that type's total is not the whole of it while these feet are held
    # A GROSS LINE'S OPENINGS (2026-12-25): the feet of windows, doors and wide openings inside `qty`, no solid wall
    openings_lf: Optional[float] = None
    #: on a wall's length: the thicknesses its walls are drawn, ((inches, feet of wall), ...). Walls with no type can only be of a
    #: type that is drawn as thick as they are (lib.plan_takeoff_plain.may_be_of)
    thicks: Tuple[Tuple[float, float], ...] = ()
    #: on a wall's length: who gave its walls this type, one entry for each kind of run in it: (a name,) for walls typed by a
    #: person's answer, () for walls whose type the drawing gives
    typed_who: Tuple[Tuple[str, ...], ...] = ()


class Total(NamedTuple):
    trade: str
    item: str
    basis: str
    track: str
    qty: Optional[float]
    unit: str
    parts: int             # verified lines it adds
    missing: str           # what is NOT in it ("" when nothing is withheld)


class OpeningRow(NamedTuple):
    sheet: str
    track: str
    tag: str
    kind: str              # door | window
    matched: bool
    wall: str              # wall type of the doorway it sits on
    width_ft: Optional[float]
    note: str


class Result(NamedTuple):
    lines: List[TLine]
    refused: List[TLine]
    totals: List[Total]
    openings: List[OpeningRow]


# ── small helpers ──────────────────────────────────────────────────────────

def _f(x: Any) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _r2(x: float) -> float:
    return round(x + 1e-9, 2)


def track_label(track: Any, label: Any = None, src: Optional[dict] = None) -> str:
    if src and src.get("set_name"):
        return str(src["set_name"])
    if label:
        return str(label)
    return FILED_LABEL if track in (None, "filed") else f"the {track} set"


_SCALE = re.compile(r"""(\d+(?:/\d+)?)\s*(?:"|in)\s*=\s*(\d+)\s*'\s*(?:-?\s*(\d+)\s*")?""")


def pt_per_inch(scale_text: Any) -> Optional[float]:
    """Paper points per real inch of a printed scale note: 1/4" = 1'-0" -> 1.5."""
    m = _SCALE.search(str(scale_text or ""))
    if not m:
        return None
    n, _, d = m.group(1).partition("/")
    paper = float(n) / float(d or 1)
    real = 12.0 * float(m.group(2)) + float(m.group(3) or 0)
    return 72.0 * paper / real if real > 0 else None


def registration_ok(reg: Optional[dict]) -> Tuple[bool, str]:
    """(confident, why not) for a stored registration view, by the live floors
    where the row records its anchor fraction, else the legacy margin floor."""
    if not isinstance(reg, dict):
        return False, "no registration recorded on the row"
    if not reg.get("usable"):
        why = reg.get("why_not") or reg.get("refused")
        if isinstance(why, (list, tuple)):
            why = "; ".join(str(w) for w in why)
        return False, f"registration not usable: {why or 'refused by the pass'}"
    from lib.plan_align import PROOF_NOT_RECORDED, enough_kinds, not_proven, settled_by_sisters
    why = not_proven(reg)
    if why and why != PROOF_NOT_RECORDED:           # a row from before the proof is judged by the legacy floors below
        return False, why
    if reg.get("proven_by") == "evidence":          # placed by the drawings' evidence: it has no census peaks to compare
        ok = reg.get("frame_only") is True or settled_by_sisters(reg) or enough_kinds((reg.get("evidence") or {}).get("kinds"))      # not_proven asked for its walls
        return ok, "" if ok else "the kinds of evidence that placed the sheet are not on the row: run the pass again"
    anchors = reg.get("best_peak_anchors") or reg.get("anchors") or 0
    if anchors < MIN_ANCHORS:
        return False, f"registration holds only {anchors} anchors (need {MIN_ANCHORS})"
    margin, frac = _f(reg.get("margin")), _f(reg.get("anchor_fraction"))
    if frac is not None:
        if frac < MIN_ANCHOR_FRACTION:
            return False, f"registration anchor fraction {frac:.3f} under {MIN_ANCHOR_FRACTION:.2f}"
        if margin is None or margin < MIN_MARGIN:
            return False, f"registration margin {margin} under {MIN_MARGIN}"
        return True, ""
    if margin is None:
        return False, "registration margin not recorded"
    if margin < LEGACY_MIN_MARGIN:
        return False, (f"registration margin {margin:g} under {LEGACY_MIN_MARGIN} "
                       "(anchor fraction not recorded on this row)")
    return True, ""


def _reg_text(reg: Optional[dict]) -> str:
    if not isinstance(reg, dict):
        return "no registration"
    bits = ([f"margin {reg['margin']}"] if reg.get("margin") is not None else []) + [f"{reg.get('best_peak_anchors') or reg.get('anchors')} anchors"]
    if reg.get("rms_in") is not None:
        bits.append(f"rms {reg['rms_in']}in")
    if reg.get("anchor_fraction") is not None:
        bits.append(f"fraction {reg['anchor_fraction']}")
    if reg.get("wall_share_best") is not None:
        bits.append(f"walls on A walls {reg['wall_share_best']:.0%} (runner-up {reg.get('wall_share_second'):.0%})"
                    if reg.get("wall_share_second") is not None else f"walls on A walls {reg['wall_share_best']:.0%}")
    if reg.get("witness_text"):
        bits.append(reg["witness_text"])
    from lib.plan_align import PROOF_NOT_RECORDED, not_proven
    if reg.get("usable") and not_proven(reg) == PROOF_NOT_RECORDED:
        bits.append(PROOF_NOT_RECORDED)
    return ", ".join(bits)


def _src(sheet: str, fname: Any, page: Any) -> str:
    where = " ".join(x for x in (str(fname or "").strip(), f"p{page}" if page is not None else "") if x)
    return f"{sheet}: {where}" if where else sheet


def _join(xs: Iterable[str]) -> str:
    return "; ".join(dict.fromkeys(x for x in xs if x))


# ══════════════════════════════════════════════════════════════════════════
# WALLS
# ══════════════════════════════════════════════════════════════════════════

def _beside_checks(lines: List[TLine], wall_rows: Sequence[dict], sources: Dict[str, dict]) -> List[TLine]:
    """A PRINTED DIMENSION THE COUNT MISSES IS A LINE TO CHECK (ruled 2026-12-23): each `dim_check` row's sentence goes
    beside the wall total of its floor - the gross line of the run's type, else the floor's first wall gross line - as
    "check: ...", and so into the export. One line per place: the same dimension at the same place on several floors
    is said once, on the first, with the others named. It is no question and moves no number."""
    seen: Dict[tuple, List[Tuple[str, str, dict]]] = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "dim_check" or not p.get("say"):
            continue
        track = str(p.get("track") or p.get("drawing_track") or "filed")
        label = track_label(track, p.get("drawing_track_label"), sources.get(str(r.get("file_id") or "")))
        key = (label, p.get("text"), p.get("axis"), *(round(float(p.get(k) or 0)) for k in ("a", "b", "line_at")),
               round(float(p.get("measured_in") or 0)))
        seen.setdefault(key, []).append((label, str(r.get("sheet_number") or ""), p))
    said: Dict[int, List[str]] = defaultdict(list)
    for places in seen.values():
        label, sheet, p = sorted(places, key=lambda x: x[1])[0]
        gross = [i for i, l in enumerate(lines) if l.trade == WALLS and l.track == label and l.sheet == sheet
                 and l.basis.startswith("Gross")]
        if not gross:
            continue
        types = [t for t in p.get("types") or () if t]
        pick = next((i for i in gross if any(lines[i].item == f"Wall type {t}" for t in types)), None)
        if pick is None:
            pick = next((i for i in gross if lines[i].item == "Walls, type not shown"), gross[0])
        others = sorted({s_ for _l, s_, _p in places} - {sheet})
        said[pick].append("check: " + str(p["say"]) + (f" (the same on {', '.join(others)})" if others else ""))
    return [l._replace(note="; ".join([l.note] * bool(l.note) + said[i])) if i in said else l
            for i, l in enumerate(lines)]


def _doorways_left(gap_ft: Sequence[float], door_ft: float) -> Optional[int]:
    """How many of a row's unmatched gaps are the doorways still in its net: the gaps whose feet sum to `door_ft` (the
    row's opening feet less its windows and its matched doorways). None when no set of them does, or sets of
    different sizes do (a window cut from the wall is a gap too, and is not told apart by the row)."""
    gs = [g for g in gap_ft if g >= DOORWAY_MIN_FT][:12]
    sizes = {k for k in range(len(gs) + 1) for c in itertools.combinations(gs, k)
             if abs(sum(c) - door_ft) <= RECONCILE_FT}
    return sizes.pop() if len(sizes) == 1 else None


def _openings_left_out(p: dict, open_lf: float) -> Tuple[float, float, Optional[int]]:
    """(opening feet, of which doorway feet, how many doorways or None) of a wall row whose figure holds only its solid
    length (no type, asked, refused): its openings are in no figure, so its line says them (THE UNTYPED DOORWAY,
    2026-12-23)."""
    if open_lf <= RECONCILE_FT:
        return 0.0, 0.0, 0
    win = min(_f(p.get("window_lf")) or 0.0, open_lf)
    door = max(0.0, open_lf - win)
    ppi = pt_per_inch(p.get("scale_text"))
    nd = _doorways_left([(g[1] - g[0]) / ppi / 12.0 for g in _gaps(p)], door) if (ppi and door > RECONCILE_FT) else 0
    return open_lf, door, nd


def _left_out_words(open_ft: float, door_ft: float, n: Optional[int]) -> str:
    """"left out of this figure: 2 doorways (6 LF) in these walls' runs ...", or "" when there is none."""
    if open_ft <= RECONCILE_FT:
        return ""
    doors = (f"{n} doorway{'s' if n != 1 else ''} ({_r2(door_ft):g} LF)" if n else f"{_r2(door_ft):g} LF of doorway") \
        if door_ft > RECONCILE_FT else ""
    win = _r2(open_ft - door_ft)
    parts = [x for x in (doors, f"{win:g} LF of window" if win > RECONCILE_FT else "") if x]
    return ("left out of this figure: " + " and ".join(parts) + " in these walls' runs - the figure is solid wall "
            "only, and an opening's height is not drawn")


def _gaps(payload: dict) -> List[Tuple[float, float, float, float]]:
    """The gaps between the pieces of one wall row along its axis, as
    (from, to, perp_lo, perp_hi) in page points."""
    ax = payload.get("axis")
    ps = [p for p in payload.get("pieces") or [] if len(p) == 4]
    if not ps or ax not in ("h", "v"):
        return []
    a0, a1, p0, p1 = (0, 2, 1, 3) if ax == "h" else (1, 3, 0, 2)
    ps = sorted(ps, key=lambda q: q[a0])
    lo, hi = min(q[p0] for q in ps), max(q[p1] for q in ps)
    if payload.get("open_spans") is not None:          # its own drawn windows and doors (lib.plan_wall_gate)
        return [(float(a), float(b), lo, hi) for a, b in payload["open_spans"] if b - a > SMALL_PT]
    out, end = [], ps[0][a1]
    for q in ps[1:]:
        if q[a0] - end > SMALL_PT:
            out.append((end, q[a0], lo, hi))
        end = max(end, q[a1])
    return out


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _touches(sb, rc, axis) -> bool:
    """A door/window symbol belongs to a wall run only if it lies along the
    run (at its end, within the wall's thickness, or inside it) AND the run's
    centre line passes through the symbol's width across the wall (within one
    wall thickness). A door whose opening runs across the wall, even one
    standing half a foot from its face, is the other wall's."""
    if axis not in ("h", "v") or len(rc) != 4:
        return False
    a0, a1, q0, q1 = (0, 2, 1, 3) if axis == "h" else (1, 3, 0, 2)
    thick = rc[q1] - rc[q0]
    pad = max(3.0, thick)
    along = sb[a0] <= rc[a1] + pad and sb[a1] >= rc[a0] - pad
    centre = (rc[q0] + rc[q1]) / 2.0
    across = sb[q0] - pad <= centre <= sb[q1] + pad
    return along and across


def _opening_kind(row: dict) -> str:
    fam = str((row.get("payload") or {}).get("family") or "")
    return "window" if re.search(r"WINDOW", fam, re.I) else "door"


def _symbol_box(row: dict) -> Optional[Sequence[float]]:
    p = row.get("payload") or {}
    b = p.get("symbol_bbox")
    if b and len(b) == 4 and row.get("glyph_status") == "resolved":
        return b
    return None


_SIZE = re.compile(r"(?m)^\s*([A-Z]{1,2}\d{0,2})\b[^\n]{0,30}?(\d+)\s*'\s*-\s*(\d+)\s*\"\s*[Xx]\s*(\d+)\s*'\s*-\s*(\d+)\s*\"")


def opening_sizes(schedules: Iterable[dict]) -> Dict[str, Tuple[float, float]]:
    """tag -> (width_in, height_in), ONLY where a schedule cell prints the tag
    with `W'-I" X H'-I"`. A schedule that draws its types as panels with
    dimension strings (588's A-400.00) prints no such pair and gives nothing:
    the height is never guessed from the order of the numbers. A tag printed
    with two different sizes is dropped."""
    found: Dict[str, set] = defaultdict(set)
    for sc in schedules or []:
        pl = (sc.get("payload") if isinstance(sc.get("payload"), dict) else sc) or {}
        cells = [str(h.get("header") or "") for h in pl.get("columns") or [] if isinstance(h, dict)]
        for row in pl.get("rows") or []:
            cells += [str(c) for c in (row if isinstance(row, (list, tuple)) else [row])]
        for c in cells:
            for tag, wf, wi, hf, hi in _SIZE.findall(c):
                found[tag].add((int(wf) * 12.0 + int(wi), int(hf) * 12.0 + int(hi)))
    return {t: next(iter(v)) for t, v in found.items() if len(v) == 1}


def _typical_floor_name(n: str) -> str:
    """The floor a typical-plan line stands on, in words the floor readers take back ("4TH FLOOR (typical floor plan)")."""
    k = int(n)
    suffix = "TH" if 10 <= k % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(k % 10, "TH")
    return f"{k}{suffix} FLOOR (typical floor plan)"


def _floors_said(floors: Sequence[str]) -> str:
    fl = [str(x) for x in floors]
    return ("floor " + fl[0]) if len(fl) == 1 else "floors " + ", ".join(fl[:-1]) + " and " + fl[-1]


def wall_lines(wall_rows: Sequence[dict], opening_rows: Sequence[dict],
               sources: Dict[str, dict], height: Optional[dict] = None,
               level_table_in: Sequence[float] = (),
               sizes: Optional[Dict[str, Tuple[float, float]]] = None,
               deck_height: Optional[dict] = None, layer_answers: Optional[Dict[str, dict]] = None,
               wall_result: Optional[dict] = None) -> Result:
    from lib import plan_layer_questions as _lq
    layer_says = _lq.lookup(layer_answers or {})
    # A WALL'S TYPE IS WORKED OUT IN ONE PLACE (2026-12-24, lib.plan_wall_type): the takeoff, the exports and the 3D model
    # say the same of every wall
    from lib import plan_wall_type as _wt
    from lib.plan_tag_said import once as _said_once
    typed_by = _wt.Read(wall_rows, layer_answers)
    left_out = typed_by.left_out
    disagree: Dict[tuple, Dict[str, Any]] = {}       # walls of a two-material type: their LF on the "drawings disagree" line
    untagged: Dict[tuple, Dict[str, Any]] = {}       # layered walls no tag reaches: their LF under "type not shown"
    held_agg: Dict[tuple, Dict[str, Any]] = {}       # feet held back: ONE line per floor, tag and reason
    unread: Dict[tuple, Dict[str, Any]] = {}         # wall ink seen and not measured (lib.plan_walls "not_measured")
    said_no: Dict[tuple, Dict[str, Any]] = {}        # walls whose tag a person said is not their type
    no_def: Dict[tuple, Dict[str, Any]] = {}         # walls tagged with a tag no legend of the set defines
    asked_ut: Dict[tuple, Dict[str, Any]] = {}       # ... and walls a tag reaches that it does not settle
    parapets: Dict[tuple, Dict[str, Any]] = {}       # walls their own printed PARAPET note names: a line per height
    agg_notes: Dict[tuple, set] = defaultdict(set)
    lines: List[TLine] = []
    refused: List[TLine] = []
    openings: List[OpeningRow] = []

    def src_of(r):
        return sources.get(str(r.get("file_id") or ""))

    rows = [r for r in wall_rows if (r.get("record_type") or "wall") == "wall"]
    from lib.plan_model3d_views import key as _view_key          # one floor's plan of a sheet that draws several, else the page
    by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in rows:
        p = r.get("payload") or {}
        by_page[(_view_key(r.get("page_id"), r.get("sheet_number")), str(p.get("track") or p.get("drawing_track") or "filed"))].append(r)

    ops_by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for o in opening_rows:
        p = o.get("payload") or {}
        if p.get("kind") != "opening":
            continue
        ops_by_page[(_view_key(o.get("page_id"), o.get("sheet_number")), str(p.get("track") or "filed"))].append(o)

    # per (track, sheet, level, type): sums
    agg: Dict[tuple, Dict[str, Any]] = {}
    made_of: Dict[tuple, Dict[str, Any]] = {}          # concrete walls and disagreeing walls, by sheet
    not_shown: Dict[tuple, Dict[str, Any]] = {}
    conflicts: Dict[tuple, Dict[str, Any]] = {}      # a tag that points at a concrete wall the legend draws otherwise: ONE entry per building
    thin: Dict[tuple, Dict[str, Any]] = {}           # painted pieces under MIN_WALL_IN: never a line of their own
    typ_of: Dict[tuple, Tuple[str, ...]] = {}        # (track label, sheet, level) -> the floors a typical sheet stands for
    beside: Dict[Tuple[str, str], Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    track_missing: Dict[str, Dict[Tuple[str, str], float]] = defaultdict(lambda: defaultdict(float))
    held: Dict[Tuple[str, str, str], str] = {}       # (track label, sheet, level) -> the open layers, named

    for (page_id, track), prs in sorted(by_page.items(), key=lambda kv: (kv[0][1], str(kv[1][0].get("sheet_number")))):
        prs = _said_once(prs, pt_per_inch) or prs        # (lib.plan_tag_said: nothing is listed twice)
        first = prs[0]
        sheet = str(first.get("sheet_number") or "")
        title = str(first.get("sheet_title") or "")
        fsrc = src_of(first)
        label = track_label(track, (first.get("payload") or {}).get("drawing_track_label"), fsrc)
        source = _src(sheet, first.get("file_name"), first.get("page_number"))
        level = f"{title}".strip() or sheet
        # ONE drawing titled for several floors (payload.typical_levels): its walls count once on EACH floor it names
        typical = next(([str(n) for n in (p.get("payload") or {}).get("typical_levels") or []] for p in prs
                        if (p.get("payload") or {}).get("typical_levels")), [])
        floors = [_typical_floor_name(n) for n in typical] if all(n.isdigit() for n in typical) and typical else [level]
        typ_of[(label, sheet, level)] = tuple(typical) if floors != [level] else ()

        def refuse(kind_item, detail, reason, basis="Gross LF", qty_note=""):
            refused.append(TLine(WALLS, kind_item, detail, basis, level, sheet, label, None, "LF",
                                 "wall layer faces + wall-type tags + verified viewport scale",
                                 source, qty_note, REFUSED, "", reason))

        # A FLOOR WITH A LAYER NOBODY HAS ANSWERED (a layer outside the closed vocabulary that draws paired faces,
        # lib.plan_layer_questions): ONE refusal for the rest of the floor, naming the layer, and its PROVEN walls
        # stated AT LEAST beside it (2026-12-23: an open question never hides the walls the drawing proves)
        no_say = _lq.layer_undecided(prs)
        unl = [r.get("payload") or {} for r in prs if (r.get("payload") or {}).get("kind") == "unlisted_layer" and id(r) not in no_say]
        for r in prs:
            if id(r) in no_say:
                p_ = r.get("payload") or {}
                refuse("Lines on a layer that is not a wall layer by name", f"layer {p_.get('layer')!r}, {float(p_.get('paired_lf') or 0):g} LF",
                       f"not asked whether they are walls: {no_say[id(r)]}", qty_note="in no figure")
        hold = _lq.floor_hold(track, unl, layer_says, left_out) if unl else ""
        if hold:
            open_ = [p_ for p_ in unl if layer_says.get((track, _lq.layer_key(p_.get("layer")))) != _lq.NO]
            names = layers_said(track, unl, layer_says, left_out)
            refuse("Walls on this floor, the rest", f"{len(open_)} layer(s) not known to be walls or not", hold,
                   qty_note="the walls proven on this floor are stated as at least; these layers decide only the rest")
            track_missing[label][(sheet, f"{AT_LEAST}: {names}")] += 0.0
            held[(label, sheet, level)] = names

        # --- openings of this page, deduplicated by (tag, symbol)
        ops, seen = [], set()
        for o in ops_by_page.get((page_id, track), []):
            key = (o.get("label"), tuple(round(v) for v in (o.get("payload") or {}).get("symbol_at") or (o.get("bbox") or [])[:2]))
            if key in seen:
                continue
            seen.add(key)
            ops.append(o)
        sym_ops = [o for o in ops if _symbol_box(o)]
        used_gap: Dict[int, List[int]] = defaultdict(list)     # gap id -> opening idx
        used_op: Dict[int, List[int]] = defaultdict(list)
        gap_list: List[Tuple[dict, Tuple[float, float, float, float], str, float]] = []

        for r in prs:
            p = r.get("payload") or {}
            if p.get("kind") != "wall":
                continue
            ppi = pt_per_inch(p.get("scale_text"))
            if not ppi or (p.get("opening_lf") or 0) <= 0:
                continue
            ax = p.get("axis")
            cand = [(g, (g[1] - g[0]) / ppi / 12.0) for g in _gaps(p)]
            cand = [(g, w) for g, w in cand if w >= DOORWAY_MIN_FT]
            if abs(sum(w for _g, w in cand) - float(p["opening_lf"])) > RECONCILE_FT:
                continue              # the doorways cannot be told apart: nothing is matched on this row
            for g, w in cand:
                gap_list.append((r, g, ax, w))
        # A doorway the pass did not bridge lies BETWEEN two collinear runs of one
        # wall type. It is a header span only on the same proof as a bridged one:
        # exactly one door symbol lies on the gap, and is as wide as it.
        n_row_gaps = len(gap_list)
        typed_runs = []
        for r in prs:
            p = r.get("payload") or {}
            rc, ppi = p.get("rect"), pt_per_inch(p.get("scale_text"))
            if p.get("kind") == "wall" and r.get("status") == "typed" and p.get("wall_type") \
                    and rc and len(rc) == 4 and ppi and p.get("axis") in ("h", "v"):
                typed_runs.append((r, p, rc, ppi))
        for i, (ra, pa, rca, ppi_a) in enumerate(typed_runs):
            for rb, pb, rcb, _ppi_b in typed_runs[i + 1:]:
                if pa["wall_type"] != pb["wall_type"] or pa["axis"] != pb["axis"]:
                    continue
                ax = pa["axis"]
                a0, a1, q0, q1 = (0, 2, 1, 3) if ax == "h" else (1, 3, 0, 2)
                lo_r, hi_r = (rca, rcb) if rca[a1] <= rcb[a0] else (rcb, rca)
                if lo_r[a1] > hi_r[a0] or _overlap(rca[q0], rca[q1], rcb[q0], rcb[q1]) < 0.5 * min(
                        rca[q1] - rca[q0], rcb[q1] - rcb[q0]):
                    continue
                w = (hi_r[a0] - lo_r[a1]) / ppi_a / 12.0
                if w < DOORWAY_MIN_FT or w > 8.0:
                    continue
                if any(rx is not ra and rx is not rb and _overlap(lo_r[a1], hi_r[a0], rcx[a0], rcx[a1]) > 0
                       and _overlap(rca[q0], rca[q1], rcx[q0], rcx[q1]) > 0 for rx, _px, rcx, _pp in typed_runs):
                    continue                              # another run stands in the gap
                gap_list.append((ra, (lo_r[a1], hi_r[a0], min(rca[q0], rcb[q0]), max(rca[q1], rcb[q1])), ax, w))
        for gi, (r, g, ax, w) in enumerate(gap_list):
            for oi, o in enumerate(sym_ops):
                sb = _symbol_box(o)
                al, ah, pl, ph = (sb[0], sb[2], sb[1], sb[3]) if ax == "h" else (sb[1], sb[3], sb[0], sb[2])
                ppi_g = pt_per_inch((r.get("payload") or {}).get("scale_text")) or 1.5
                # the symbol's own extent along the wall is the opening's
                # width: a doorway that is not about that wide is not this door
                if abs((ah - al) / ppi_g / 12.0 - w) > DOOR_WIDTH_TOL_FT:
                    continue
                if _overlap(g[0], g[1], al, ah) >= 0.5 * (g[1] - g[0]) and _overlap(g[2] - 3, g[3] + 3, pl, ph) > 0:
                    used_gap[gi].append(oi)
                    used_op[oi].append(gi)
        # A WINDOW sits in the wall's own faces (no gap): it is matched when its
        # symbol lies wholly inside ONE wall run's length and across its band
        win_w: Dict[str, float] = defaultdict(float)
        mtags: Dict[str, List[str]] = defaultdict(list)       # wall row _id -> tags of matched openings
        cross_w: Dict[str, float] = defaultdict(float)        # header spans between two runs, per first run
        win_match: Dict[int, Tuple[dict, float]] = {}
        for oi, o in enumerate(sym_ops):
            if _opening_kind(o) != "window":
                continue
            sb = _symbol_box(o)
            hits = []
            for r in prs:
                p = r.get("payload") or {}
                rc, ppi = p.get("rect"), pt_per_inch(p.get("scale_text"))
                if p.get("kind") != "wall" or not rc or len(rc) != 4 or not ppi:
                    continue
                ax = p.get("axis")
                ral, rah, rpl, rph = (rc[0], rc[2], rc[1], rc[3]) if ax == "h" else (rc[1], rc[3], rc[0], rc[2])
                bal, bah, bpl, bph = (sb[0], sb[2], sb[1], sb[3]) if ax == "h" else (sb[1], sb[3], sb[0], sb[2])
                if bal >= ral - 1.0 and bah <= rah + 1.0 and _overlap(rpl - 1, rph + 1, bpl, bph) > 0 \
                        and bph - bpl <= (rph - rpl) + 6.0 and (bah - bal) >= (bph - bpl):
                    hits.append((r, (bah - bal) / ppi / 12.0))
            if len(hits) == 1:
                win_match[oi] = hits[0]
        matched_w: Dict[str, float] = defaultdict(float)      # wall row _id -> matched ft
        unmatched_gaps: Dict[str, List[float]] = defaultdict(list)
        by_gap: Dict[str, List[Tuple[float, float, float, float]]] = defaultdict(list)       # the gaps a symbol was matched to
        left_gaps: Dict[str, List[Tuple[float, float, float, float]]] = defaultdict(list)    # and those left
        win_gap: Dict[str, float] = defaultdict(float)        # of matched_w: windows' ft
        gap_syms: set = set()
        for gi, (r, g, ax, w) in enumerate(gap_list):
            rid = str(r.get("_id") or id(r))
            if gi < n_row_gaps:
                unmatched_gaps.setdefault(rid, [])
            if len(used_gap.get(gi, [])) == 1 and len(used_op[used_gap[gi][0]]) == 1:
                if gi >= n_row_gaps:
                    cross_w[rid] += w
                else:
                    matched_w[rid] += w
                    by_gap[rid].append(g)
                    win_gap[rid] += w if _opening_kind(sym_ops[used_gap[gi][0]]) == "window" else 0.0
                mtags[rid].append(str(sym_ops[used_gap[gi][0]].get("label") or ""))
                gap_syms.add(used_gap[gi][0])
            elif gi < n_row_gaps:
                left_gaps[rid].append(g)
        # A WINDOW IS TAKEN OFF ONCE (2026-12-25): the part of its symbol over a gap already left out of the solid wall is that gap,
        # the rest is wall drawn through the window - and the part of a gap a matched symbol already took is not taken again.
        # A symbol most of which lies in the gap is that gap's window drawn wider than it (its frame, its trim): the wall
        # beside the gap is wall
        win_at: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
        win_row: Dict[str, dict] = {}
        for oi, (r, _w) in win_match.items():
            if r.get("status") != "typed" or oi in gap_syms:
                continue
            rid, sb = str(r.get("_id") or id(r)), _symbol_box(sym_ops[oi])
            win_at[rid].append((sb[0], sb[2]) if r["payload"].get("axis") == "h" else (sb[1], sb[3]))
            win_row[rid] = r
            mtags[rid].append(str(sym_ops[oi].get("label") or ""))
        for rid, at in win_at.items():
            p = win_row[rid]["payload"]
            ppi = pt_per_inch(p.get("scale_text"))
            gaps_ = _pw._union((g[0], g[1]) for g in _gaps(p))
            thru = _pw._union(z for z in at if _pw._common([z], gaps_) < 0.5 * (z[1] - z[0]))       # drawn over the wall itself
            at = _pw._union(at)
            on = lambda gs: sum(_overlap(g[0], g[1], a, b) for g in gs for a, b in at) / ppi / 12.0      # noqa: E731
            took = on([g for g in _gaps(p) if not any(abs(g[0] - z[0]) < 0.01 for z in by_gap[rid])])
            matched_w[rid] += took
            win_gap[rid] += took
            win_w[rid] = _pw._span_len(_pw._minus(thru, gaps_)) / ppi / 12.0
            left_gaps[rid] = [g for g in left_gaps[rid] if (g[1] - g[0]) / ppi / 12.0 - on([g]) >= DOORWAY_MIN_FT]
        for rid, gs in left_gaps.items():
            unmatched_gaps[rid] += [w for r, g, _a, w in gap_list[:n_row_gaps] if str(r.get("_id") or id(r)) == rid and g in gs]
        n_open0 = len(openings)
        for oi, o in enumerate(ops):
            idx = sym_ops.index(o) if o in sym_ops else None
            tag, kind = str(o.get("label") or ""), _opening_kind(o)
            if idx is None:
                openings.append(OpeningRow(sheet, label, tag, kind, False, "", None,
                                           "not matched: the symbol's position is not stored"
                                           f" (tag {o.get('glyph_status') or 'unread'})"))
                continue
            gs = used_op.get(idx, [])
            if kind == "window" and idx in win_match:
                wr, ww = win_match[idx]
                openings.append(OpeningRow(sheet, label, tag, kind, True,
                                           str((wr.get("payload") or {}).get("wall_type") or "untyped"), _r2(ww),
                                           "deducted from the net of that wall type (symbol inside one wall run)"
                                           if wr.get("status") == "typed" else
                                           "on an untyped wall: nothing stated"))
            elif kind == "window":
                openings.append(OpeningRow(sheet, label, tag, kind, False, "", None,
                                           "not matched: the symbol lies inside no wall run, or inside more than one"))
            elif len(gs) == 1 and len(used_gap[gs[0]]) == 1:
                r, g, ax, w = gap_list[gs[0]]
                openings.append(OpeningRow(sheet, label, tag, kind, True,
                                           str((r.get("payload") or {}).get("wall_type") or "untyped"),
                                           _r2(w), "deducted from the net of that wall type"
                                           if r.get("status") == "typed"
                                           else "on an untyped wall: nothing stated"))
            elif len(gs) > 1:
                openings.append(OpeningRow(sheet, label, tag, kind, False, "", None,
                                           f"not matched: the symbol lies on {len(gs)} doorways of the plan"))
            else:
                openings.append(OpeningRow(sheet, label, tag, kind, False, "", None,
                                           "not matched: no bridged doorway of a measured wall holds it "
                                           "(in no wall's length, so nothing is deducted for it)"))

        # unmatched symbols that touch a wall run: said on that run's net line
        touch: Dict[str, List[str]] = defaultdict(list)
        for o, orow in zip(ops, openings[n_open0:]):
            sb = _symbol_box(o)
            if orow.matched or not sb:
                continue
            for r in prs:
                p = r.get("payload") or {}
                rc, ppi = p.get("rect"), pt_per_inch(p.get("scale_text"))
                if p.get("kind") != "wall" or not rc or len(rc) != 4 or not ppi:
                    continue
                if _touches(sb, rc, p.get("axis")):
                    ax = p.get("axis")
                    al, ah = (sb[0], sb[2]) if ax == "h" else (sb[1], sb[3])
                    inside = orow.kind == "window" or any(
                        gr is r and gi < n_row_gaps and _overlap(g[0], g[1], al, ah) >= 0.5 * (g[1] - g[0])
                        for gi, (gr, g, _a, _w) in enumerate(gap_list))
                    touch[str(r.get("_id") or id(r))].append((orow.tag, orow.kind, inside, id(orow)))

        # --- the rows
        for r in sorted(prs, key=lambda r: r.get("ordinal") or 0):
            p = r.get("payload") or {}
            kind = p.get("kind")
            if kind == "refused_viewport":
                refuse("Wall (drawing refused)", p.get("viewport") or "(untitled drawing)",
                       str(p.get("why") or "scale not verified")
                       + (f"; tags drawn in it: {', '.join(p['tags_in_it'])}" if p.get("tags_in_it") else ""), qty_note=
                       f"{p.get('wall_line_paper_pt')} pt of wall lines on paper; no length stated")
                track_missing[label][(sheet, "drawing with unverified scale, no length stated"
                                      if str(p.get("why") or "scale").startswith("scale") else
                                      "drawing whose walls could not be read, no length stated")] += 0.0
                continue
            if kind == "refused_sheet":
                refuse("Wall (sheet refused)", "", str(p.get("why") or "sheet refused"))
                track_missing[label][(sheet, "sheet refused: " + str(p.get("why") or ""))] += 0.0
                continue
            if kind == "unattached_tag":
                # a tag that names another wall for certain is not a tag that names none (2026-12-24)
                refuse("Wall-type tag", str(p.get("tag") or ""),
                       (str(p.get("why") or "") if p.get("names_others") else "tag names no wall: "
                        + _lq.as_asked(p.get("why"), *typed_by.asked.of_tag(r))),
                       basis="tag")
                continue
            if kind == "parapet_note":
                refuse("Parapet note", str(p.get("text") or ""), "the note names no wall: " + str(p.get("why") or ""),
                       basis="note")
                continue
            if kind == "not_measured":
                # WALL INK SEEN AND NOT MEASURED (2026-12-24): its feet and its reason on the page, one line per reason
                # (a line of each tag's own: one type's feet never stand under two types' names, 2026-12-25)
                tags_ = sorted({str(t) for t in p.get("tags") or []})
                u_ = unread.setdefault((label, track, sheet, level, str(p.get("what") or ""), ", ".join(tags_)), {
                    "lf": 0.0, "n": 0, "whys": [], "tags": tags_, "file": first.get("file_name"),
                    "page": first.get("page_number")})
                u_["lf"] += _pw.ink_lf(p)
                u_["n"] += int(p.get("n") or 1)
                u_["whys"] += [w_ for w_ in [str(p.get("why") or "")] if w_ and w_ not in u_["whys"]]
                continue
            if kind != "wall":
                continue
            if r.get("status") == "window":      # a frame or jamb inside a window opening: not a wall, no line
                continue
            # THE wall's length (lib.plan_walls.wall_lf): its own measured length plus the framing on column faces that
            # continues its line, once (ruling 2026-12-22, P1-3)
            own_lf, on_cols = _pw.wall_lf_parts(p)
            lf, open_lf = (_pw.wall_lf(p) if own_lf is not None else None), _f(p.get("opening_lf")) or 0.0
            if r.get("status") == _pw.PARAPET and p.get("parapet") and lf and lf > 0 and pt_per_inch(p.get("scale_text")):
                # A WALL ITS OWN PRINTED PARAPET NOTE NAMES (ruled 2026-12-23): its own line, in feet, at the printed
                # height when there is one; never a wall area from floor to floor
                pp = p["parapet"]
                pk = parapets.setdefault((label, track, sheet, level, pp.get("height_in")), {
                    "lf": 0.0, "n": 0, "notes": [], "tags": [], "doubt": [], "file": first.get("file_name"),
                    "page": first.get("page_number"), "scale": p.get("scale_text")})
                pk["lf"] += lf
                pk["n"] += 1
                o_, d_, n_ = _openings_left_out(p, open_lf)
                pk["open"] = pk.get("open", 0.0) + o_
                pk["door"] = pk.get("door", 0.0) + d_
                pk["nd"] = None if n_ is None or pk.get("nd", 0) is None else pk.get("nd", 0) + n_
                for k_, v_ in (("notes", pp.get("note")), ("doubt", pp.get("height_why"))):
                    if v_ and v_ not in pk[k_]:
                        pk[k_].append(v_)
                if p.get("wall_type") and str(p["wall_type"]) not in pk["tags"]:
                    pk["tags"].append(str(p["wall_type"]))
                continue
            tc = p.get("tag_conflict")
            if tc and not _lq.asks_type(p):       # (one that is asked is on its own line, with its feet: said.held)
                wk_ = tc.get("wall_kind") or "concrete"
                ck = (label, tc.get("tag"), tuple(tc.get("legend_in") or ()), tc.get("legend_kind"), round(float(tc.get("measured_in") or 0)),
                      "framed" if wk_ == "partition" else wk_)
                c_ = conflicts.setdefault(ck, {"walls": 0, "lf": 0.0, "sheets": []})
                c_["walls"] += 1
                c_["lf"] += lf or 0.0
                if sheet not in c_["sheets"]:
                    c_["sheets"].append(sheet)
            if (p.get("source") == "unlayered" and p.get("proof_by") and lf and lf > 0
                    and float(p.get("thick_in") or 0) < MIN_WALL_IN and "furring" not in (p.get("wall_kind"), p.get("wall_type"))):
                # A PAINTED PIECE THINNER THAN ANY WALL (a sliver of shading between two faces, a hatch edge): its length is
                # shown in the detail, never as a line to order from and never in a type's figure
                tn = thin.setdefault((label, track, sheet, level), {"lf": 0.0, "n": 0, "file": first.get("file_name"),
                                                                    "page": first.get("page_number")})
                tn["lf"] += lf
                tn["n"] += 1
                continue
            wt = p.get("wall_type")
            ppi = pt_per_inch(p.get("scale_text"))
            # WHAT THE WALL IS MADE OF, as the wall result says it (lib.plan_wall_confirm.material_of): concrete is the
            # concrete trade's, and a tag and a fill that disagree are in neither trade's figure
            material, said_type, said_note = ("framed", "", "")
            if p.get("source") == "unlayered":
                material, said_type, said_note = _wc.material_of(p)
                if p.get("material"):
                    material, said_note = p["material"], p.get("material_note") or ""
                    said_type = p.get("wall_type") or said_type
                if _lq.asks_type(p) and material == "concrete":
                    # its material is not in doubt, its type is asked (lib.plan_wall_type): counted as concrete, with where the question stands
                    a_ = typed_by.of(r)
                    said_note = a_.by_answer or a_.note or a_.why or said_note
            if material != "framed" and lf and lf > 0 and ppi and r.get("status") != "unproven":
                if material == "concrete":
                    key = (label, track, sheet, level, f"Concrete walls, {_wc.thickness_group(p.get('thick_in'))} in")
                elif material == "block":
                    key = (label, track, sheet, level, f"Block walls (CMU), {_wc.thickness_group(p.get('thick_in'))} in")
                else:
                    key = (label, track, sheet, level, f"Wall type {said_type}, drawings disagree")
                if p.get("split_floors"):
                    # one plan of several floors that reads differently on some: each group is its own line
                    said_ = p["split_floors"]
                    key = (label, track, sheet, f"{level} ({_floors_said(said_)})", key[4])
                    typ_of[(label, sheet, key[3])] = tuple(said_)
                m_ = made_of.setdefault(key, {"lf": 0.0, "n": 0, "notes": {}, "file": first.get("file_name"),
                                              "page": first.get("page_number"), "material": material})
                m_["lf"] += lf
                m_["n"] += 1
                if said_note:
                    m_["notes"][said_note] = None
                continue
            why = None
            layered = p.get("source") != "unlayered"
            status = r.get("status")
            said = typed_by.of(r)
            if said.less[0] > 0 and lf and lf > 0:
                # A STRETCH OF WALL IS COUNTED ONCE (2026-12-26, lib.plan_wall_once): the part that is another wall's is named with its
                # feet, and only the rest is this wall's
                off_ = min(lf, said.less[0])
                hk = held_agg.setdefault((label, track, sheet, level, "", "once", ""), {
                    "lf": 0.0, "n": 0, "say": said.less_say, "whys": [], "left": [], "tags": [], "file": first.get("file_name"),
                    "page": first.get("page_number"), "scale": p.get("scale_text")})
                hk["lf"] += off_
                hk["n"] += 1
                if said.less_why not in hk["whys"]:
                    hk["whys"].append(said.less_why)
                lf, open_lf = lf - off_, max(0.0, open_lf - said.less[1])
            wt, status, leg_note, by_answer = said.type, said.status, said.note, said.by_answer
            why = said.why or None
            if said.two_materials and why and lf and lf > 0:
                # AN OPEN MATERIAL: neither framing nor concrete until somebody answers - its feet on one line
                dg = disagree.setdefault((label, track, sheet, level, str(wt)), {
                    "lf": 0.0, "n": 0, "file": first.get("file_name"), "page": first.get("page_number"),
                    "scale": p.get("scale_text"), "said": said.two_materials})
                dg["lf"] += lf
                dg["n"] += 1
                beside[(label, sheet)]["other"] += lf
                continue
            if why is None and status == "untyped" and (layered and not p.get("proof_by") or p.get("unknown_tags")) and lf and lf > 0 and ppi:
                # A WALL NO TAG REACHES is never typed by its look: its LF counts under "type not shown", a line of the
                # floor's total (2026-12-23). A GUESS NEVER BEATS A TAG (lib.plan_walls.guess_never_beats_a_tag): a wall a
                # tag's leader reaches without settling it is in the floor's total too, on a line of its own that says why
                reached = bool(p.get("tag_reach") or p.get("guess_refused"))
                q_ = typed_by.asked.of_wall(track, _lq.wall_sig(r))
                # WHERE ITS QUESTION STANDS is read off the questions on the screen (2026-12-24)
                unk = [str(t) for t in p.get("unknown_tags") or []]
                ut = (said_no if said.by_answer else asked_ut if reached else no_def if unk else untagged).setdefault(
                    (label, track, sheet, level) + (() if said.by_answer else (q_,) if reached else (", ".join(unk),) if unk else ()), {"lf": 0.0, "n": 0, "file": first.get("file_name"),
                                                   "page": first.get("page_number"), "scale": p.get("scale_text"),
                                                   "open": 0.0, "door": 0.0, "nd": 0, "whys": []})
                no_q = typed_by.asked.why_not_wall(track, _lq.wall_sig(r)) if q_ == "not asked" else ""
                ut["why_not"] = no_q or ut.get("why_not", "")
                w_ = said.by_answer or _lq.as_asked(p.get("why"), q_, no_q)
                if (reached or said.by_answer) and w_ and w_ not in ut["whys"]:
                    ut["whys"].append(str(w_))
                if said.note:
                    ut.setdefault("notes", defaultdict(float))[said.note] += lf
                ut["lf"] += lf
                ut["n"] += 1
                _thick(ut, p, lf)
                o_, d_, n_ = _openings_left_out(p, open_lf)
                ut["open"] += o_
                ut["door"] += d_
                ut["nd"] = None if n_ is None or ut["nd"] is None else ut["nd"] + n_
                beside[(label, sheet)]["untyped"] += lf
                continue
            if why:
                pass
            elif status != "typed" or not wt:
                q_ = typed_by.asked.of_wall(track, _lq.wall_sig(r))
                why = (_lq.as_asked(p.get("why"), q_, typed_by.asked.why_not_wall(track, _lq.wall_sig(r)) if q_ == "not asked" else "")
                       or "no wall type") + (" (ambiguous between two types)"
                                                          if r.get("status") == "ambiguous" else "")
            elif lf is None or lf <= 0:
                why = "no length on the row"
            elif not ppi:
                why = f"no verified scale recorded on the row ({p.get('scale_text') or 'blank'})"
            if why and not said.held and r.get("status") == "untyped" and p.get("proof_by") and p.get("type_options") is not None and lf and lf > 0 and ppi:
                # A PAINTED wall whose LENGTH the architect's shading proves and whose TYPE the drawing does not show: its length
                # is stated by thickness, with the legend's entries of that thickness quoted - never as any one type
                kk = (label, track, sheet, level, p.get("wall_kind") or "partition", round(float(p.get("thick_in") or 0) * 2) / 2.0)
                ns = not_shown.setdefault(kk, {"lf": 0.0, "n": 0, "opts": {}, "file": first.get("file_name"), "page": first.get("page_number"),
                                              "scale": p.get("scale_text")})
                ns["lf"] += lf
                ns["n"] += 1
                o_, d_, n_ = _openings_left_out(p, open_lf)
                ns["open"] = ns.get("open", 0.0) + o_
                ns["door"] = ns.get("door", 0.0) + d_
                ns["nd"] = None if n_ is None or ns.get("nd", 0) is None else ns.get("nd", 0) + n_
                if p.get("confirmed_by"):
                    ns.setdefault("people", defaultdict(float))[p["confirmed_by"]] += lf
                for o_ in p.get("type_options") or []:
                    ns["opts"].setdefault(o_["tag"], o_.get("says") or "")
                beside[(label, sheet)]["untyped"] += lf
                continue
            if why and not said.held and p.get("source") == "unlayered" and r.get("status") not in ("typed", "unproven") and lf and lf > 0 and ppi:
                # a counted wall of a drawing with no CAD layers that has no type and no legend entry to quote: listed, as
                # the order page counts it
                kk = (label, track, sheet, level, p.get("wall_kind") or "partition", round(float(p.get("thick_in") or 0) * 2) / 2.0)
                ns = not_shown.setdefault(kk, {"lf": 0.0, "n": 0, "opts": {}, "file": first.get("file_name"), "page": first.get("page_number"),
                                              "scale": p.get("scale_text")})
                ns["lf"] += lf
                ns["n"] += 1
                beside[(label, sheet)]["untyped"] += lf
                continue
            if why:
                beside[(label, sheet)]["untyped" if r.get("status") != "typed" else "other"] += lf or 0.0
                track_missing[label][(sheet, f"{r.get('status') or 'refused'} wall length (LF)")] += lf or 0.0
                lo_ = _left_out_words(*_openings_left_out(p, open_lf))
                if lf and lf > 0:
                    # ONE LINE PER FLOOR, TAG AND REASON, WITH THE FEET (2026-12-24)
                    btw = [str(t) for t in p.get("between_types") or []] if status == "ambiguous" else []
                    tg_ = [str(t) for t in p.get("tags") or []] if status == "ambiguous" and len(p.get("tags") or []) > 1 else []
                    st_ = typed_by.asked.of_wall(track, _lq.wall_sig(r)) if not said.held else ""
                    hd = said.held or {"key": why, "open": st_ == "open", "q": "a person picked none of the types offered" if st_ == "answered" else "", "say": (
                        f"between walls tagged {' and '.join(btw)}, not tagged itself" if btw else
                        f"tagged {' and '.join(tg_)}, which do not agree" if tg_ else
                        _SHORT_WHY.get(why.split(" (")[0], why.split(" (ambiguous")[0]))}
                    q_ = "question open" if hd["open"] else hd.get("q") or (_confirm_question(why) if p.get("source") == "unlayered" else "not asked")
                    hk = held_agg.setdefault((label, track, sheet, level, str(wt or hd.get("tag") or ""), hd["key"], q_), {
                        "lf": 0.0, "n": 0, "say": hd["say"], "whys": [], "left": [], "tags": btw or tg_, "file": first.get("file_name"),
                        "page": first.get("page_number"), "scale": p.get("scale_text")})
                    hk["lf"] += lf
                    hk["n"] += 1
                    for z_, l_ in ((why, "whys"), (lo_, "left")):
                        if z_ and z_ not in hk[l_]:
                            hk[l_].append(z_)
                    continue
                refuse("Wall, no type" if not wt else f"Wall type {wt}", f"{_r2(lf or 0)} LF at {p.get('scale_text') or '?'}",
                       why, qty_note=f"length {_r2(lf or 0)} LF measured; not stated as any type"
                                     + (f"; {lo_}" if lo_ else ""))
                continue
            rid = str(r.get("_id") or id(r))
            gross = lf + open_lf + cross_w.get(rid, 0.0)
            matched = min(matched_w.get(rid, 0.0), open_lf) + win_w.get(rid, 0.0) + cross_w.get(rid, 0.0)
            net = gross - matched
            for floor in floors:
                k = (label, track, sheet, floor, wt)
                if leg_note:
                    agg_notes[k].add(leg_note)
                if by_answer:
                    agg_notes[k].add(by_answer)
                whose = (said.who,) if said.who else ()
                a = agg.setdefault(k, {"gross": 0.0, "net": 0.0, "matched": 0.0, "n": 0, "unm_gap": 0.0,
                                       "file": first.get("file_name"), "page": first.get("page_number"),
                                       "scale": p.get("scale_text"), "tags": 0})
                if not a.get("mats"):
                    # the type's own legend entry, whichever row comes first and whatever decided its type (2026-12-24)
                    a["mats"], a["boards"], a["mats_why"] = _materials(p, said.legend)
                a["gross"] += gross
                a["header"] = a.get("header", 0.0) + (gross - lf)
                a["net"] += net
                # SOLID AND GROSS BOTH KEPT (ruled 2026-12-23): the solid feet and the windows cut from the wall drawing
                # (a window whose symbol is matched on a wall drawn through it is no solid wall either)
                solid = max(0.0, lf - win_w.get(rid, 0.0))
                a["solid"] = a.get("solid", 0.0) + solid
                # THE CORNERS SAID (2026-12-23): a corner square is counted once, in one of the two walls that meet there
                a["corner_in"] = a.get("corner_in", 0.0) + (_f(p.get("corner_lf")) or 0.0)
                a["corner_trim"] = a.get("corner_trim", 0.0) + (_f(p.get("corner_trim_lf")) or 0.0)
                win_lf = min(max(_f(p.get("window_lf")) or 0.0, win_gap.get(rid, 0.0)), open_lf)
                a["window"] = a.get("window", 0.0) + win_lf
                a["col_faces"] = a.get("col_faces", 0.0) + on_cols
                a["matched"] += matched
                a["unm_gap"] += sum(unmatched_gaps.get(rid, []))
                # THE NET SAYS THE DOORWAYS IT STILL HOLDS (ruled 2026-12-23): a doorway's width is drawn, its height is not
                door_ft = max(0.0, open_lf - win_lf - max(0.0, min(matched_w.get(rid, 0.0), open_lf) - win_gap.get(rid, 0.0)))
                if door_ft > RECONCILE_FT:
                    gl = unmatched_gaps[rid] if rid in unmatched_gaps else [
                        (g[1] - g[0]) / ppi / 12.0 for g in _gaps(p)]
                    nd = _doorways_left(gl, door_ft)
                    a["door_left_ft"] = a.get("door_left_ft", 0.0) + door_ft
                    a["door_left_n"] = None if nd is None or a.get("door_left_n", 0) is None else a.get("door_left_n", 0) + nd
                a["window_left"] = a.get("window_left", 0.0) + max(0.0, net - solid - door_ft)
                a["n"] += 1
                a.setdefault("typed_who", {})[whose] = None
                _thick(a, p, solid)
                if p.get("confirmed_by"):
                    a.setdefault("people", defaultdict(float))[p["confirmed_by"]] += lf
                a["tags"] += len(p.get("tags") or [])
                if p.get("source") == "unlayered":        # walls read from a drawing with no CAD layers
                    a["unlayered"] = True
                    if p.get("type_by"):                  # HOW the type was got, in feet: a tag says nothing; every other way says so
                        a.setdefault("by_how", defaultdict(float))[p["type_by"]] += lf
                    elif p.get("type_note") and not by_answer:
                        a.setdefault("type_notes", set()).add(p["type_note"])
                a.setdefault("mtags", []).extend(mtags.get(rid, []))
                seen_t = {x[3] for x in a.setdefault("touch", [])}
                a["touch"].extend(x for x in touch.get(rid, []) if x[3] not in seen_t)
                if len(floors) > 1:
                    a["typical"] = typical_label(typical)

    for (label_, track_, sheet_, level_, wt_, _k, q_), hk in sorted(held_agg.items(), key=lambda kv: tuple(map(str, kv[0][1:]))):
        head = f"Tagged {wt_}, {_r2(hk['lf']):g} ft" if wt_ else f"Walls with no type, {_r2(hk['lf']):g} ft"
        refused.append(TLine(WALLS, f"Wall type {wt_}" if wt_ else "Wall, no type", f"{hk['n']} wall run(s), {_r2(hk['lf'])} LF at "
                             f"{hk['scale'] or '?'}", "Gross LF", level_, sheet_, label_, None, "LF",
                             "wall layer faces + wall-type tags + verified viewport scale", _src(sheet_, hk["file"], hk["page"]),
                             f"length {_r2(hk['lf'])} LF measured; not stated as any type"
                             + ("; " + "; ".join(hk["left"][:3]) if hk["left"] else ""), REFUSED, "",
                             f"{head}: not counted, {hk['say']}{', ' if q_ else ''}{q_}. " + "; ".join(hk["whys"][:4]),
                             held_lf=_r2(hk["lf"]), held_why=f"{hk['say']}{', ' if q_ else ''}{q_}", held_tag=wt_ or ", ".join(hk["tags"])))
    for (label_, track_, sheet_, level_, what_, _t), u_ in sorted(unread.items(), key=lambda kv: tuple(map(str, kv[0][1:]))):
        no_wall = what_ in NOT_WALL_INK
        refused.append(TLine(WALLS, "Wall lines not measured" if not no_wall else "Lines that are not walls",
                             f"{what_}: {u_['n']} place(s), {_r2(u_['lf'])} LF", "Gross LF", level_, sheet_, label_, None, "LF",
                             "wall-layer lines no measured wall holds", _src(sheet_, u_["file"], u_["page"]),
                             f"{_r2(u_['lf'])} LF drawn, not in any figure", REFUSED, "",
                             f"{_r2(u_['lf']):g} ft of {what_}: {'; '.join(u_['whys'][:4])}", held_lf=_r2(u_["lf"]),
                             held_why=(f"tagged {' or '.join(u_['tags'])}, " if u_["tags"] else "") + INK_WORDS.get(what_, what_),
                             held_tag=", ".join(u_["tags"])))
        if not no_wall:
            track_missing[label_][(sheet_, f"{what_}, not measured (LF)")] += u_["lf"]
    for (label_, track_, sheet_, level_, q_), ut in sorted(asked_ut.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        wait = q_ == "open"
        lines.append(TLine(WALLS, "Walls, type asked" if wait else "Walls, type not settled",
                           "walls a tag's leader reaches without saying which wall it names, or "
                           "that a guess would have typed against a tag: "
                           + ("never typed until a person answers" if wait else f"type not known ({ut['why_not']})"
                              if q_ == "not asked" else "a person answered that tag's question and did not give it to these walls"
                              if q_ == "answered" else "type not known"),
                           "Gross LF (type not shown)", level_, sheet_, label_, _r2(ut["lf"]), "LF",
                           "wall-layer faces (plan_walls) + wall-type tag leaders; scale " + str(ut["scale"])
                           + " verified for the drawing",
                           _src(sheet_, ut["file"], ut["page"]), f"{ut['n']} wall run(s); " + "; ".join(ut["whys"][:4]),
                           VERIFIED,
                           "; ".join(x for x in ("part of the floor's wall total; not any type's figure"
                                                 + (" until the tag's question is answered" if wait else ""), _left_out_words(ut["open"], ut["door"], ut["nd"]), *_noted(ut))
                                     if x), "", thicks=_thicks(ut)))
    for (label_, track_, sheet_, level_), ut in sorted(said_no.items(), key=lambda kv: (kv[0][1], kv[0][2])):
        lines.append(TLine(WALLS, "Walls, type not shown", "walls whose tag a person said is not their type",
                           "Gross LF (type not shown)", level_, sheet_, label_, _r2(ut["lf"]), "LF",
                           "wall-layer faces (plan_walls); scale " + str(ut["scale"]) + " verified for the drawing",
                           _src(sheet_, ut["file"], ut["page"]), f"{ut['n']} wall run(s); " + "; ".join(ut["whys"][:4]), VERIFIED,
                           "; ".join(x for x in ("part of the floor's wall total",
                                                 _left_out_words(ut["open"], ut["door"], ut["nd"]), *_noted(ut)) if x), "",
                           thicks=_thicks(ut)))
    for (label_, track_, sheet_, level_, tg_), ut in sorted(no_def.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        lines.append(TLine(WALLS, f"Walls tagged {tg_}, not in the legend", f"walls tagged {tg_}: no legend of the set defines "
                           "that tag, so what they are is not known",
                           "Gross LF (type not shown)", level_, sheet_, label_, _r2(ut["lf"]), "LF",
                           "wall-layer faces (plan_walls) + wall-type tag leaders; scale " + str(ut["scale"])
                           + " verified for the drawing",
                           _src(sheet_, ut["file"], ut["page"]), f"{ut['n']} wall run(s) tagged {tg_}", VERIFIED,
                           "; ".join(x for x in ("part of the floor's wall total; not any type's figure: ask the architect what "
                                                 f"{tg_} is", _left_out_words(ut["open"], ut["door"], ut["nd"]), *_noted(ut)) if x), ""))
    for (label_, track_, sheet_, level_), ut in sorted(untagged.items(), key=lambda kv: (kv[0][1], kv[0][2])):
        lines.append(TLine(WALLS, "Walls, type not shown", "walls no wall-type tag reaches: never typed by their look",
                           "Gross LF (type not shown)", level_, sheet_, label_, _r2(ut["lf"]), "LF",
                           "wall-layer faces (plan_walls); scale " + str(ut["scale"]) + " verified for the drawing",
                           _src(sheet_, ut["file"], ut["page"]), f"{ut['n']} wall run(s); no tag names their type", VERIFIED,
                           "; ".join(x for x in ("part of the floor's wall total; the type of these walls is not shown on "
                                                 "the drawing", _left_out_words(ut["open"], ut["door"], ut["nd"]), *_noted(ut)) if x),
                           "", thicks=_thicks(ut)))
    for (label_, track_, sheet_, level_, h_), pk in sorted(parapets.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4] or 0)):
        notes_ = "; ".join(f'"{x}"' for x in pk["notes"])
        lines.append(TLine(WALLS, f"Parapet, {_pw.feet_inches(h_)} high" if h_ else "Parapet, height not printed",
                           f"walls named a parapet by the printed note {notes_}",
                           "Gross LF (parapet)", level_, sheet_, label_, _r2(pk["lf"]), "LF",
                           "wall-layer faces (plan_walls) + the printed PARAPET note's leader; scale " + str(pk["scale"])
                           + " verified for the drawing",
                           _src(sheet_, pk["file"], pk["page"]),
                           f"{pk['n']} wall run(s)" + (f"; tagged {', '.join(pk['tags'])}" if pk["tags"] else ""), VERIFIED,
                           "; ".join(["part of the floor's wall total; length only: a parapet's area is never made from "
                                      "the floor-to-floor height"] + pk["doubt"]
                                     + [x for x in (_left_out_words(pk.get("open", 0.0), pk.get("door", 0.0),
                                                                    pk.get("nd", 0)),) if x]), ""))
    for (label_, track_, sheet_, level_, wt_), dg in sorted(disagree.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        lines.append(TLine(WALLS, f"Drawings disagree: wall type {wt_}",
                           f"the drawings disagree on wall type {wt_}'s material: {dg['said']}. Not framing, not concrete, "
                           f"until somebody answers which sheet is right (ask the architect)",
                           "Gross LF (drawings disagree)", level_, sheet_, label_, _r2(dg["lf"]), "LF",
                           "wall-layer faces (plan_walls) + wall-type tag leader; scale " + str(dg["scale"]) + " verified for the drawing",
                           _src(sheet_, dg["file"], dg["page"]), f"{dg['n']} wall run(s) tagged {wt_}", REFUSED,
                           "the length is measured; the material is not settled: in no trade's figure", ""))
    kind_words = {"partition": "partitions", "concrete": "concrete walls", "chase": "chases", "furring": "furring"}
    for (label_, track_, sheet_, level_, item_), m_ in sorted(made_of.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        trade_, how_, basis_ = {
            "concrete": (CONCRETE, "drawn as concrete on the plan", "Gross LF (concrete wall)"),
            "block": (MASONRY, "the legend names it block (CMU)", "Gross LF (block wall)"),
        }.get(m_["material"], (WALLS, "the tag and the fill on the drawing disagree", "LF, drawings disagree"))
        lines.append(TLine(trade_, item_, how_, basis_, level_, sheet_, label_,
                           _r2(m_["lf"]), "LF", "wall fill read against the legend + verified viewport scale",
                           _src(sheet_, m_["file"], m_["page"]), f"{m_['n']} wall run(s)", VERIFIED, "; ".join(m_["notes"]), ""))
    for (label_, track_, sheet_, level_, kind_, t_), ns in sorted(not_shown.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4], kv[0][5])):
        tags_ = sorted(ns["opts"])
        item_ = f"{t_:g} inch {kind_words.get(kind_, kind_)}, " + (f"type {' or '.join(tags_)}" if len(tags_) > 1 else
                                                                   f"type {tags_[0]} (the legend's only {t_:g} inch entry; not shown on the drawing)" if tags_ else
                                                                   "type not shown")
        said_ = _confirmed_note(ns.get("people"))
        lines.append(TLine(WALLS, item_, ("length from the architect's wall shading and from a person's confirmation" if said_ else
                                          "length proven by the architect's wall shading") + "; the type of these walls is not shown on the drawing",
                           "Gross LF (type not shown)", level_, sheet_, label_, _r2(ns["lf"]), "LF",
                           "wall paint read against the legend's samples + verified viewport scale",
                           _src(sheet_, ns["file"], ns["page"]), f"{ns['n']} wall run(s); no tag, no rule gave them a type", VERIFIED,
                           "; ".join(x for x in (said_, ("legend: " + "; ".join(f"{t} {ns['opts'][t]}".strip() for t in tags_)) if tags_ else "no legend entry has this thickness",
                                                 _left_out_words(ns.get("open", 0.0), ns.get("door", 0.0), ns.get("nd", 0))) if x),
                           "", thicks=((t_, _r2(ns["lf"])),)))
    for (label_, track_, sheet_, level_), tn in sorted(thin.items(), key=lambda kv: (kv[0][1], kv[0][2])):
        lines.append(TLine(WALLS, "Paint pieces too thin to be a wall", f"painted pieces under {MIN_WALL_IN:g} inches thick",
                           "Thin paint pieces (LF)", level_, sheet_, label_, _r2(tn["lf"]), "LF",
                           "wall paint read against the legend's samples + verified viewport scale",
                           _src(sheet_, tn["file"], tn["page"]), f"{tn['n']} piece(s)", VERIFIED,
                           "shown for completeness: not a wall, not in any type's length, not a line to order from", ""))
    for (label_, tag_, leg_, kind_, meas_, wk_), c_ in sorted(conflicts.items(), key=lambda kv: str(kv[0])):
        legw = "/".join(f"{x:g}" for x in leg_) or "?"
        refused.append(TLine(WALLS, f"Drawings disagree: tag {tag_}", f"tag {tag_} points at {wk_} walls",
                             "tag", "", ", ".join(c_["sheets"]), label_, None, "LF",
                             "wall-type tag leaders + wall paint read against the legend's samples", "",
                             f"{c_['walls']} wall piece(s), {_r2(c_['lf'])} LF, on {len(c_['sheets'])} sheet(s)", REFUSED, "",
                             f"the drawings disagree: tag {tag_} points at {wk_} walls, but the legend gives {tag_} as a {legw} inch "
                             f"{kind_} wall and these walls are {meas_:g} inch {wk_} ({c_['walls']} walls, {_r2(c_['lf'])} LF on "
                             f"{', '.join(c_['sheets'])}): type not chosen, ask the architect"))
    # untyped LF beside each sheet's typed figures
    for k, a in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        label, track, sheet, level, wt = k
        b = beside.get((label, sheet), {})
        note = []
        if a.get("people"):
            note.append(_confirmed_note(a["people"]))
        if a.get("col_faces"):
            note.append(f"{_r2(a['col_faces']):g} LF of it continues along column faces (framing on a column's face in "
                        f"this wall's line: counted here, once)")
        if b.get("untyped"):
            note.append(f"beside it on this sheet: {_r2(b['untyped'])} LF with no wall type (in no type)")
        note.extend(sorted(agg_notes.get(k) or ()))
        meth = ("wall-layer faces (plan_walls) + wall-type tag leader; scale "
                f"{a['scale']} verified for the drawing")
        if a.get("unlayered"):
            meth = ("wall faces read from the drawing (it has no CAD layers) + wall-type tag leader; kept only "
                    "where the rooms they close match the areas the sheet prints; scale "
                    f"{a['scale']} verified for the drawing")
            note = note + sorted(a.get("type_notes") or [])
            from lib.plan_walls import TYPE_BY_WORDS
            how = a.get("by_how") or {}
            if how and any(h != "tag" for h in how):
                note.append("how the type was got: " + "; ".join(
                    f"{_r2(v)} LF {TYPE_BY_WORDS.get(h, h)}" for h, v in sorted(how.items(), key=lambda kv: (kv[0] != "tag", kv[0]))))
        evid = f"{a['n']} wall run(s); typed by {a['tags']} tag read(s); scale verified"
        if a.get("typical"):
            note.append(a["typical"])
        source = _src(sheet, a["file"], a["page"])
        common = dict(trade=WALLS, item=f"Wall type {wt}", level=level, sheet=sheet, track=label,
                      unit="LF", method=meth, source=source, evidence=evid, status=VERIFIED)
        unm = _tag_counts([f"{t} {k}" for t, k, _i, _o in a.get("touch", [])])
        if unm:
            a["unm_tags"] = unm
            gross_basis = "Gross LF (measured wall runs)" if "studs" in a["mats"] and "concrete" not in a["mats"] else _gross_basis(a["mats"])
            gnote = [f"header span NOT in this figure for: {unm}; a framer must add those headers"]
        else:
            gross_basis, gnote = _gross_basis(a["mats"]), []
        # THE TRADES ARE THE LEGEND ENTRY'S OWN MATERIALS (2026-12-24): a trade it does not name gets no line
        mats = a["mats"]
        if a["mats_why"]:
            gnote = gnote + [a["mats_why"]]
        if "concrete" in mats:
            gnote = gnote + ["a poured or block wall per the legend: its thickness and reinforcement are per the structural "
                             "drawings"]
        # the figure says which feet it shows: solid wall, and the openings inside it (windows cut from the drawing)
        gnote = gnote + [f"gross {_r2(a['gross'])} LF = solid wall {_r2(a.get('solid', 0.0))} LF + openings "
                         f"{_r2(a['gross'] - a.get('solid', 0.0))} LF"
                         + (f" (of which {_r2(a['window'])} LF windows where the wall's fill stops at the jambs; "
                            "deducted from the net only where a window symbol is matched)" if a.get("window") else "")]
        if a.get("corner_in", 0.0) > 0.005 or a.get("corner_trim", 0.0) > 0.005:
            gnote = gnote + ["corners counted once: " + ", ".join(x for x in (
                f"{_r2(a['corner_in'])} LF of corner squares are in these runs" if a.get("corner_in", 0.0) > 0.005 else "",
                f"{_r2(a['corner_trim'])} LF trimmed off these runs where the wall they meet holds the corner"
                if a.get("corner_trim", 0.0) > 0.005 else "") if x)]
        a["gross_basis"] = gross_basis
        lines.append(TLine(detail="whole runs, doorways bridged inside them included",
                           basis=gross_basis, qty=_r2(a["gross"]), header_lf=_r2(a.get("header", 0.0)),
                           openings_lf=_r2(max(0.0, a["gross"] - a.get("solid", 0.0))), thicks=_thicks(a), typed_who=tuple(a.get("typed_who") or ()),
                           note="; ".join(note + gnote + [SF_REFUSED_NOTE]), **common))
        for mat_, basis_, said_ in (("studs", "Framing LF (plus headers)", "the studs the legend entry lists beside the concrete"),
                                    ("furring", "Furring LF", "the furring or channel the legend entry lists")):
            if mat_ in mats and (mat_ == "furring" and set(mats) & {"concrete", "studs"} or mat_ == "studs" and "concrete" in mats):
                lines.append(TLine(detail=said_, basis=basis_, qty=_r2(a["gross"]), note="; ".join(note), **common))
        nn = list(note)
        if a.get("boards"):
            nn.append("board layers as the legend prints them: " + "; ".join(f'"{b_}"' for b_ in a["boards"])
                      + " (this figure is the wall's length, not faces or layers)")
        if a.get("door_left_ft"):
            nd, ft = a.get("door_left_n"), _r2(a["door_left_ft"])
            nn.append((f"still includes {nd} doorway{'s' if nd != 1 else ''} ({ft:g} LF), not deducted" if nd
                       else f"still includes {ft:g} LF of doorway, not deducted")
                      + ": no door or window symbol is matched at them, and a doorway's height is not drawn")
        if a.get("window_left", 0.0) > RECONCILE_FT:
            nn.append(f"still includes {_r2(a['window_left']):g} LF of windows, not deducted: no window symbol is matched at them; "
                      f"the solid wall is {_r2(a.get('solid', 0.0)):g} LF")
        ins = _tag_counts([f"{t} {k}" for t, k, i, _o in a.get("touch", []) if i])
        outs = _tag_counts([f"{t} {k}" for t, k, i, _o in a.get("touch", []) if not i])
        if ins:
            nn.append("opening symbol(s) lie inside the measured length and are NOT deducted (listed on "
                      "'Wall openings'): " + ins)
        if outs:
            nn.append("opening(s) at this wall are already outside the measured length, nothing to deduct "
                      "(listed on 'Wall openings'): " + outs)
        nn.append("only openings whose symbol was read AND matched by position are deducted; "
                  "glazing drawn beside a door with no tag of its own (a sidelight) has no stored row: "
                  "not deducted, not listed")
        lines.append(TLine(detail="gross less the openings matched by position",
                           basis="Net LF (sheetrock)" if "gypsum" in mats else "Net LF (openings taken out)", qty=_r2(a["net"]),
                           note="; ".join(nn + [SF_REFUSED_NOTE]), **common))
        nm = len(a.get("mtags") or [])
        lines.append(TLine(detail="widths of the doorways a symbol was matched to (header span)",
                           basis="Openings matched (LF)", qty=_r2(a["matched"]),
                           note=(f"{nm} matched, {sum(1 for _ in a.get('touch', []))} not matched ({unm})" if unm
                                 else f"{nm} matched, 0 not matched"), **common))
        if unm:
            track_missing[label][(sheet, f"type {wt}: header span of unmatched opening(s) {unm}")] += 0.0

    sf_short = _square_feet(agg, lines, refused, height, level_table_in, sizes or {}, deck_height, wall_result)
    # a TYPICAL-FLOOR sheet (one plan titled for floors 5, 6, 7) is counted once per floor it names: every line of it stands on ONE of them
    # (a floor has its own deck height) and says which (`typical`: that floor)
    on_floor: Dict[tuple, Tuple[str, str]] = {}
    for (tr, sh, lv), ns in typ_of.items():         # (the sheet's own title first: a group of its floors, "split_floors", comes after it)
        for n in ns:
            on_floor.setdefault((tr, sh, _typical_floor_name(n)), (lv, n))
    each: List[TLine] = []
    for l in lines:
        lv, n = on_floor.get((l.track, l.sheet, l.level), (l.level, None))
        if (l.track, l.sheet, lv) in held:
            l = l._replace(note=at_least_note(held[(l.track, l.sheet, lv)]) + (f"; {l.note}" if l.note else ""))
        ns = typ_of.get((l.track, l.sheet, lv)) or ()
        if n is not None:
            each.append(l._replace(typical=(n,)))
        elif ns:
            said = typical_label(list(ns))
            each += [l._replace(level=_typical_floor_name(m), typical=(m,), note=f"{l.note}; {said}" if l.note else said) for m in ns]
        else:
            each.append(l)
    lines = each
    lines = _beside_checks(lines, wall_rows, sources)         # (after the floors are split: a check is said once, on the first)
    refused = [l._replace(typical=typ_of[(l.track, l.sheet, l.level)]) if typ_of.get((l.track, l.sheet, l.level)) else l for l in refused]
    totals = _wall_totals(lines, refused, track_missing, sf_short, wall_result)
    return Result(lines, refused, totals, openings)


#: not_measured lines (lib.plan_walls) that are no wall's: named with their feet, and no floor's total waits for them
NOT_WALL_INK = frozenset({"dashed lines", "stair lines", "boxes against a wall", "balcony or terrace edge",
                          "glazed partition or storefront"})


#: ... and the others in the few words the contractor's page has room for
INK_WORDS = {"concrete, not measured": "concrete drawn as one shape that is not a plain rectangle",
             "painted, not read": "painted like a concrete wall, without its dots",
             "piece against a column": "a short piece of wall against a column, its end cut at an angle",
             "tagged, drawn solid": "drawn as solid strips that were not read as walls",
             "tagged, a room's figure in it": "a printed room figure stands in the wall, where a rail is drawn too",
             "short concrete body": "a short concrete body as thick as a wall: a column, a pier or a wall's end",
             "one face only": "only one face of a wall is drawn",
             "furring in front of a wall": "furring or a lining drawn in front of a counted wall",
             "a column's wrap": "boards around a column that stands in a counted wall",
             "balcony or terrace edge": "a balcony's or terrace's edge: a rail or a slab edge, not a wall",
             "glazed partition or storefront": "glazed partition or storefront, not framing or sheetrock",
             "box in line with a wall": "a short box in line with a wall: a pier or a column",
             "one face over a gap": "one face runs over a gap in the wall: an opening or wall", "short pieces": "pieces shorter than a wall is thick",
             "one wall or two": "two walls side by side or the layers of one wall: the drawing does not say",
             "wall or window": "a stretch of a wall drawn differently and longer than one window is: wall or window, the drawing does not say",
             "short pieces on another layer": "short wall ends on another layer",
             "drawn curved or at an angle": "curved or angled lines with no second face",
             "lines beside a wall": "a line beside a wall, too close to be a wall of its own",
             "wall at a column": "wall faces not drawn at a column"}
_SHORT_WHY = {"no wall type": "the drawing marks no type on them", "no length on the row": "no length was read"}


def _confirm_question(why: Any) -> str:
    """Where the question about a wall of a drawing with no CAD layers stands ("are all walls of this apartment there", asked by
    lib.plan_wall_confirm), from the reason that module gave for leaving the wall out; "" when the reason says it itself."""
    from lib import plan_wall_confirm as wc
    if str(why or "").startswith(wc.WALLS_NOT_ASKED):
        return ""
    if why in (wc.REASON[wc.NOT_CONFIRMED], wc.REASON[wc.DISPUTED]):
        return "question open"
    return "answered" if str(why or "").startswith("a person said") else "not asked"


def _materials(p: Dict[str, Any], legend: Optional[Dict[str, Any]]) -> Tuple[List[str], List[str], str]:
    """(the materials of a wall's type, the legend's own words for its boards, why none is known): from the type's legend
    entry (lib.plan_wall_legend.materials_of); a painted wall's from the paint the legend gives its kind."""
    if p.get("source") == "unlayered":
        k = str(p.get("wall_kind") or p.get("body") or "")
        if not k:
            # NEVER STUDS FOR WANT OF A WORD (2026-12-24): elevator walls of concrete were ordered as framing and sheetrock
            return [], [], ("no trade is given: no plan of the set shows what this type is built of, so it is in no "
                            "framing, sheetrock or concrete figure")
        return {"concrete": (["concrete"], [], ""), "furring": (["furring", "gypsum"], [], "")}.get(k, (["studs", "gypsum"], [], ""))
    if not legend:
        return [], [], ("no trade is given: " + (str(p.get("legend_why")) if p.get("legend_why") else
                        "no legend entry was read for this type") + ", so what it is built of is not known")
    mats = list(legend.get("materials") or [])
    if not mats:
        return [], [], (f"no trade is given: the legend entry on {legend.get('sheet')} names no material that could be read, so "
                        f"what this type is built of is not known")
    return mats, list(legend.get("boards") or []), ""


def _gross_basis(mats: Sequence[str]) -> str:
    if "concrete" in mats:
        return "Gross LF (concrete)"
    if "studs" in mats:
        return "Gross LF (framing, plus headers)"
    if "furring" in mats:
        return "Gross LF (furring)"
    return "Gross LF (wall length)"


def _confirmed_note(people: Optional[Dict[str, float]]) -> str:
    """"12.5 LF of it confirmed by Ann (Project Manager) from the drawing", or ""."""
    return "; ".join(f"{_r2(v)} LF of it confirmed by {who} from the drawing" for who, v in sorted((people or {}).items()))


def _noted(ut: Dict[str, Any]) -> List[str]:
    """What the walls of a line have to say beside their feet: an answer given on them that no longer counts, with its feet."""
    return [f"{_r2(v):g} LF: {k}" for k, v in sorted((ut.get("notes") or {}).items())]


def _tag_counts(items: Sequence[str]) -> str:
    c: Dict[str, int] = {}
    for i in items:
        c[i] = c.get(i, 0) + 1
    return ", ".join(f"{k} x{n}" for k, n in sorted(c.items()))


def _thicks(d: Dict[str, Any]) -> Tuple[Tuple[float, float], ...]:
    return tuple((t, round(v, 2)) for t, v in sorted((d.get("thick") or {}).items()))


def _thick(d: Dict[str, Any], p: Dict[str, Any], lf: float) -> None:
    d.setdefault("thick", defaultdict(float))[round(float(p.get("thick_in") or 0), 1)] += lf


def _say(line: "TLine", more: Optional[str], **over) -> "TLine":
    """A takeoff line with one more sentence on its note."""
    if more:
        over["note"] = "; ".join(x for x in (over.get("note", line.note), more) if x)
    return line._replace(**over)


def _result_square_feet(agg, lines, refused, deck_height: dict, wall_result: dict) -> Tuple[set, Dict[tuple, str]]:
    """THE SQUARE FEET OF A WALL THE WALL RESULT HOLDS (lib.plan_wall_confirm.takeoff): for every NAMED floor of every
    drawing, that floor's length x that floor's own height - the same figures Takeoff adds up. A plan titled for
    floors 5, 6 and 7 has three lines, never one floor's height three times. -> (the agg keys these speak for,
    {(track label, item): why the total is only "at least"})."""
    from lib import plan_deck_height as _dh
    from lib import plan_wall_confirm as wc
    full = {str(tag) for t in deck_height.get("types") or [] for tag in t.get("tags") or []}
    floors = wall_result.get("floors") or []
    labels = {(k[1], k[2]): k[0] for k in agg}
    spoken: set = set()
    short: Dict[tuple, str] = {}
    types_open = bool(wall_result.get("types_open"))
    for track, sheet, wt in sorted({(f["track"], str(f["sheet"]), t) for f in floors
                                    for t in f.get("now_by_type") or {} if t in full}):
        keys = [k for k in agg if (k[1], k[2], k[4]) == (track, sheet, wt)]
        if not keys:
            continue
        label, a = labels[(track, sheet)], agg[keys[0]]
        made: List[TLine] = []
        missing: List[int] = []
        for f in floors:
            lf = (f.get("now_by_type") or {}).get(wt)
            if f["track"] != track or str(f["sheet"]) != sheet or not lf or f.get("floors_none"):
                continue
            for fl in (f["floors"] or [None]):
                level = wc._level_title(fl, f)
                got = _deck_lines(deck_height, (label, track, sheet, level, wt),
                                  {**a, "gross": lf, "net": lf})
                made += got
                if not got:
                    missing.append(fl)
        if not any(m.qty is not None for m in made) and not any(
                _deck_lines(deck_height, (label, t2, s2, wc._level_title(fl, g), wt), {**a, "gross": 1.0, "net": 1.0})
                for g in floors for t2, s2 in [(g["track"], str(g["sheet"]))] for fl in (g["floors"] or [None])
                if t2 == track and wt in (g.get("now_by_type") or {})):
            continue                                        # no floor of the set has a height: the refused lines stand
        spoken.update(keys)
        made = [_say(m, SF_OPENINGS_IN) for m in made]
        # THE ROWS BESIDE THEM say nothing that contradicts them: not "square feet not given", and the net length says
        # that the square feet are not made from it
        for i, ln in enumerate(lines):
            if ln.item == f"Wall type {wt}" and ln.track == label and ln.sheet == sheet and ln.unit == "LF":
                note = str(ln.note or "").replace("; " + SF_REFUSED_NOTE, "").replace(SF_REFUSED_NOTE, "")
                ln = _say(ln, None, note=note)
                lines[i] = _say(ln, SF_FROM_WHOLE) if ln.basis.startswith("Net LF") else ln
        lines.extend(made)
        common = dict(trade=WALLS, item=f"Wall type {wt}", sheet=sheet, track=label, unit="SF",
                      source=_src(sheet, a["file"], a["page"]),
                      evidence=f"{a['n']} wall run(s); scale verified; no wall height is read from a drawing")
        for fl in missing:
            level = wc._level_title(fl, next(f for f in floors if str(f["sheet"]) == sheet and f["track"] == track))
            why = (_dh.no_slab_reason(deck_height, level, wt) or SF_NO_HEIGHT_HERE)
            for basis in ("Gross SF (framing, plus headers)", "Net SF (sheetrock)"):
                refused.append(TLine(detail="", basis=basis, qty=None, level=level, method="not made: wall height is not read",
                                     status=REFUSED, note="", reason=why, **common))
        said = (["no wall height yet for floor " + ", ".join(str(x) for x in missing if x)] if missing else []) + \
               [f"{f['name']} not finished" for f in floors
                if f["track"] == track and str(f["sheet"]) == sheet and f["status"] == wc.NOT_FINISHED] + \
               (["walls with no tag are still to be answered"] if types_open else [])
        if said:
            short[(label, f"Wall type {wt}")] = "; ".join(x for x in (short.get((label, f"Wall type {wt}")),
                                                                     "; ".join(said)) if x)
    return spoken, short


def _square_feet(agg, lines, refused, height, level_table_in, sizes, deck_height=None, wall_result=None) -> Dict[tuple, str]:
    """Wall square feet are NEVER made here (operator ruling, Roy, 2026-12-15).
    A wall's square feet need the wall's own height: for sheetrock, the
    ceiling height after the MEP runs in the ceiling (and, for full-height or
    rated walls, the underside of the deck), per wall type. The floor-to-floor
    is none of those, so no quantity is made from it: `height`,
    `level_table_in` and `sizes` are accepted for the callers' sake and not
    read. Every (track, sheet, level, wall type) gets a refused gross line and
    a refused net line that say why. Nothing here can append to `lines`.

    ONE EXCEPTION (Roy, 2026-12-18, lib.plan_deck_height): a wall type whose printed assembly runs SLAB TO UNDERSIDE
    OF DECK, on a floor where a person PICKED one of the drawings' own deck heights. `deck_height` is
    {"questions", "answers", "types"} (None: nothing is asked, nothing changes). Only then are the refused
    lines for that (floor, wall type) replaced by lines that say who picked the height."""
    spoken, short = (_result_square_feet(agg, lines, refused, deck_height, wall_result)
                     if deck_height and wall_result else (set(), {}))
    for k, a in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4])):
        _lab, track, sheet, level, wt = k
        if k in spoken:
            continue
        if deck_height:
            made = _deck_lines(deck_height, k, a)
            if made:
                lines.extend(made)
                done = {said for m in made for said in ("Framing wall area", "Sheetrock") if m.basis.startswith(said)}
                common = dict(trade=WALLS, item=f"Wall type {wt}", level=level, sheet=sheet, track=_lab, unit="SF",
                              source=_src(sheet, a["file"], a["page"]),
                              evidence=f"{a['n']} wall run(s); scale verified; no wall height is read from a drawing")
                for basis, said in _sf_bases(a):
                    if said not in done:
                        refused.append(TLine(detail="", basis=basis, qty=None,
                                             method="not made: wall height is not read", status=REFUSED, note="",
                                             reason=SF_REFUSED, **common))
                continue
        common = dict(trade=WALLS, item=f"Wall type {wt}", level=level, sheet=sheet, track=_lab, unit="SF",
                      source=_src(sheet, a["file"], a["page"]),
                      evidence=f"{a['n']} wall run(s); scale verified; no wall height is read from a drawing")
        why = SF_REFUSED
        if deck_height and deck_height.get("no_slab"):
            from lib import plan_deck_height as _dh
            why = _dh.no_slab_reason(deck_height, level, wt) or SF_REFUSED
        for basis, _said in _sf_bases(a):
            refused.append(TLine(detail="", basis=basis, qty=None,
                                 method="not made: wall height is not read", status=REFUSED, note="",
                                 reason=why, **common))


def _sf_bases(a) -> List[Tuple[str, str]]:
    """The square-foot lines a type could have, by what its legend entry lists: (basis, how its made line begins)."""
    mats = a.get("mats") or None                   # what a type is built of not known: both stay refused by name, no figure
    out = [("Gross SF (framing, plus headers)", "Framing wall area")] if mats is None or "studs" in mats else []
    if mats is None or "gypsum" in mats:
        out.append(("Net SF (sheetrock)", "Sheetrock"))
    return out or [("Gross SF (concrete)" if "concrete" in mats else "Gross SF (wall area)", "Wall area")]


def _deck_lines(deck_height: dict, k, a) -> List[TLine]:
    """The SF lines a person's pick makes for one (set, sheet, floor, wall type); [] when there is no pick for
    this floor and type (the refused lines then stand). A line with no measured length is never made here."""
    from lib import plan_deck_height as _dh
    _lab, track, sheet, level, wt = k
    w = {"item": f"Wall type {wt}", "wall_type": wt, "level": level, "track": _lab, "sheet": sheet,
         "gross_lf": a["gross"], "net_lf": a["net"]}
    got = _dh.wall_square_feet([w], deck_height.get("questions") or [], deck_height.get("answers") or {},
                               deck_height.get("types") or [])
    got = [g for g in got if g.get("qty") is not None]
    trades_ = {s_ for _b, s_ in _sf_bases(a)}
    got = [g for g in got if any(str(g.get("basis") or "").startswith(s_) for s_ in trades_)]
    out = []
    for g in got:
        out.append(TLine(trade=WALLS, item=f"Wall type {wt}", detail=g["arithmetic"], basis=g["basis"], level=level,
                         sheet=sheet, track=_lab, qty=g["qty"], unit="SF",
                         method=("wall LF (wall-layer faces + wall-type tag) x the height "
                                 + ("worked out from the drawings (floor to floor less the structural slab)" if g.get("settled")
                                    else "entered by a person" if g.get("entered")
                                    else "from an earlier answer a person kept" if g.get("kept")
                                    else "a person picked from the drawings' options"))
                                + (" x board layers on side 1 + side 2 as printed" if "Sheetrock" in g["basis"] else ""),
                         source=_src(sheet, a["file"], a["page"]),
                         evidence=f"{g['provenance']}; {g['floor']}", status=VERIFIED, note=g["provenance"]))
    return out


def _wall_totals(lines: List[TLine], refused: List[TLine], track_missing: Dict[str, Dict[Tuple[str, str], float]],
                 sf_short: Optional[Dict[tuple, str]] = None, wall_result: Optional[dict] = None) -> List[Total]:
    out = []
    # A PERSON'S NO THAT STANDS is named on every wall total of its set, in the words of the first page (2026-12-31)
    from lib.plan_takeoff_plain import which_set
    said_no: Dict[str, List[str]] = defaultdict(list)
    doubt = {which_set(f["track"]) for f in (wall_result or {}).get("floors") or [] if f.get("doubt")}
    for f in (wall_result or {}).get("floors") or []:
        said_no[which_set(f["track"])] += [f"{f['name']} ({why})" for why in f.get("no_open") or []]
    by: Dict[Tuple[str, str, str], List[TLine]] = defaultdict(list)
    for ln in lines:
        if ln.trade == WALLS:
            by[(ln.track, ln.item, ln.basis)].append(ln)
    for (track, item, basis), ls in sorted(by.items()):
        parts = []
        for (sheet, what), lf in sorted(track_missing.get(track, {}).items()):
            parts.append(f"{sheet} {what}" + (f" {_r2(lf)}" if lf else ""))
        note = ("not in it (walls this type's figure cannot say, per sheet): " + "; ".join(parts)) if parts else ""
        short = (sf_short or {}).get((track, item)) if ls[0].unit == "SF" else None
        if short:
            note = "; ".join(x for x in (short if which_set(track) in doubt else f"at least - {short}", note) if x)
        if said_no.get(which_set(track)):
            note = "; ".join(x for x in (note, "not settled: " + "; ".join(said_no[which_set(track)])) if x)
        # a typical-floor sheet counts once per floor it is titled for
        out.append(Total(WALLS, item, basis, track, _r2(sum((l.qty or 0) * (len(l.typical) or 1) for l in ls)), ls[0].unit, len(ls),
                         note))
    return out


# ══════════════════════════════════════════════════════════════════════════
# PLUMBING STACKS
# ══════════════════════════════════════════════════════════════════════════

_TALLY = re.compile(r"(\w+)\s+x(\d+)")
_VOTE_PART = re.compile(r"((?:\w+\s+x\d+(?:,\s*)?)+)\s+of\s+\d+\s+renderings")


def tag_vote_ok(read: Any) -> Tuple[bool, str]:
    """Re-apply the pass's own voting rule (plan_stacks.vote) to the tally it
    recorded on the row: the winning reading has at least two votes, at least
    twice any other's, and a majority of the readings that read anything.
    A tag read by one glyph per half has two tallies; a hyphenated number
    (3-4) has one per digit."""
    s = str(read or "")
    parts = _VOTE_PART.findall(s)
    if len(parts) < 2 or "contested" in s or "unread" in s:
        return False, "the tag reading carries no decisive vote tally"
    for part in parts:
        tallies = sorted((int(n) for _t, n in _TALLY.findall(part)), reverse=True)
        win, other, read_n = tallies[0], (tallies[1] if len(tallies) > 1 else 0), sum(tallies)
        if win < 2 or win < 2 * other or 2 * win <= read_n:
            return False, f"the tag reading's vote is not decisive ({part.strip()})"
    return True, ""


def _ordinal_floor(level: str) -> str:
    n = str(level).replace("FLOOR_", "")
    if not n.isdigit():
        return n
    end = "TH" if n[-2:] in ("11", "12", "13") else {"1": "ST", "2": "ND", "3": "RD"}.get(n[-1], "TH")
    return f"{n}{end} FLOOR"


def _stack_level(r: dict) -> str:
    from lib import plan_sheet_kind as K
    t = (r.get("a_sheet") or {}).get("sheet_title") or ""
    if r.get("level") == "BELOW_SLAB":
        return f"under-slab plan, paired to {t or r.get('arch_sheet')}".strip()
    fl = r.get("floors") or ()
    if fl and set(fl) != set(K.floors_of(t)):          # floor 5's pipe sheet on the plan of floors 4 to 6: floor 5's stacks
        return ", ".join(_ordinal_floor(f) for f in fl)
    if str(r.get("level") or "").startswith("FLOOR_"):
        return f"FLOOR {r['level'][6:]}"
    return str(t or r.get("arch_sheet") or "")


def stack_lines(stack_rows: Sequence[dict], sources: Dict[str, dict]) -> Result:
    from lib.plan_sheet_pieces import apart_of
    rows = []
    seen = set()
    for r in stack_rows:
        if r.get("record_type") != "stack":
            continue
        # rows an earlier pass stored twice (one tag circle drawn as two identical paths, Baily's plumbing
        # plans) are one stack: the same sheet, tag position, leader and status
        # (the same tag on ANOTHER architect's plan is the same pipe on another floor: a sheet titled for floors 2-3 is laid on both)
        k = (r.get("track"), r.get("plumbing_page_id"), tuple(r.get("tag_at") or ()), tuple(r.get("stack_at") or ()),
             tuple(r.get("leader_tip") or ()), r.get("status"), r.get("level"), tuple(r.get("floors") or ()), r.get("arch_sheet"))
        if r.get("tag_at") and k in seen:
            continue
        seen.add(k)
        rows.append(r)
    cross = next((r for r in stack_rows if r.get("record_type") == "stack_crosscheck"), None)
    not_on_riser = set((cross or {}).get("crosscheck", {}).get("on_plans_not_riser") or []) if cross else set()
    cross_ids = ((cross or {}).get("crosscheck") or {}).get("ids") or {}
    lines: List[TLine] = []
    refused: List[TLine] = []
    agg: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        track = str(r.get("track") or "filed")
        a_sheet = r.get("a_sheet") or {}
        label = track_label(track, None, sources.get(str(a_sheet.get("file_id") or "")))
        psheet = str(r.get("plumbing_sheet") or "")
        tag = str(r.get("tag_id") or "(tag unread)")
        source = _src(psheet, r.get("plumbing_file"), r.get("plumbing_page"))
        level = _stack_level(r)
        why = None
        ok_reg, why_reg = registration_ok(r.get("registration"))
        apart = apart_of(r)
        if apart:                                # the sheet draws the plans of several floors: none of its pipes is on a floor yet
            why = apart["said"]                  # (a tag that no pipe was found for has no reason of its own)
        elif r.get("status") != "located":
            why = f"not located: {r.get('reason') or r.get('status')}"
        elif not r.get("tag_id") or not r.get("tag_letter") or not r.get("tag_number"):
            why = "the tag could not be read"
        elif r.get("findings"):
            why = "the tag and the pipe disagree: " + "; ".join(r["findings"])
        elif not tag_vote_ok(r.get("tag_read"))[0]:
            why = tag_vote_ok(r.get("tag_read"))[1]
        elif RT.same(tag, not_on_riser):
            why = f"{tag} is on the plans but on no riser diagram (the cross-check disagrees)"
        elif not ok_reg:
            why = why_reg
        elif r.get("placement_refused") or not r.get("at_arch"):
            why = str(r.get("placement_refused") or "no placement on the architectural plan")
        if why:
            refused.append(TLine(STACKS, f"Stack {tag}", str(r.get("tag_system") or ""), "Located", level, psheet,
                                 label, None, "ea", "split-circle tag voted OCR + leader to pipe circle",
                                 source, f"registration: {_reg_text(r.get('registration'))}", REFUSED, "", why))
            continue
        k = (label, track, psheet, tag, tuple(r.get("floors") or ()), str(r.get("arch_sheet") or ""))
        a = agg.setdefault(k, {"n": 0, "level": level, "on": r.get("typical_plan"), "source": source, "reg": r.get("registration"),
                               "arch": r.get("arch_sheet"), "sys": r.get("tag_system"),
                               "drawn": set(), "aim": 0.0})
        a["n"] += 1
        a["apart"] = a.get("apart") or r.get("drawn_elsewhere")
        a["drawn"].add(r.get("pipe_drawn") or "?")
        a["aim"] = max(a["aim"], r.get("aim_off_pt") or 0.0)
    for (label, track, psheet, tag, on, _arch), a in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][2], _tagkey(kv[0][3]), kv[0][4:])):
        many = tuple(f.replace("FLOOR_", "") for f in on) if len(on) > 1 else ()         # one drawing, a location on each floor it names
        riser = cross_ids.get(tag, {}).get("risers") or []
        rtxt = ("on riser diagram " + ", ".join(f"{s} x{n}" for s, n in riser)) if riser else "no riser diagram entry"
        lines.append(TLine(STACKS, f"Stack {tag}", f"{a['sys']} stack, one per leader end",
                           "Located on this floor", a["level"], psheet, label, float(a["n"]), "ea",
                           "split-circle tag voted OCR + leader to pipe circle; placed on "
                           f"{a['arch']}{', the ' + a['on'] + ',' if a['on'] and on else ''} by title-level pairing and registration",
                           a["source"], f"{rtxt}; registration: {_reg_text(a['reg'])}; "
                           f"pipe circle {'/'.join(sorted(a['drawn']))}; leader tip {a['aim']}pt from circle" + (f"; {a['apart']}" if a.get("apart") else ""),
                           VERIFIED, "one riser passes every floor: do not add floors to get a stack count", typical=many))
    totals = []
    by: Dict[str, List[TLine]] = defaultdict(list)
    for ln in lines:
        by[ln.track].append(ln)
    for track, ls in sorted(by.items()):
        miss = _group_missing([(_short(x.reason), f"{x.item} {x.sheet}") for x in refused if x.track == track])
        ids = sorted({l.item for l in ls})
        new = _group_missing([(_short(x.reason), f"{x.item} {x.sheet}") for x in refused if x.track == track and x.item not in ids])
        totals.append(Total(STACKS, "Distinct stack IDs located", "IDs", track, float(len(ids)), "ids", len(ls),
                            ("not located or not placed: " + new) if new else ""))
        totals.append(Total(STACKS, "Stack-floor locations (a riser counted once per floor)", "Floor locations",
                            track, float(sum((l.qty or 0) * (len(l.typical) or 1) for l in ls)), "ea", len(ls),
                            ("not located or not placed: " + miss) if miss else ""))
    return Result(lines, refused, totals, [])


def _short(reason: str, n: int = 90) -> str:
    """The reason in at most `n` letters, ended where a part or a word of it ends."""
    if len(reason) <= n:
        return reason
    head = reason[:n + 1]
    return head[:head.rindex("; ")] if "; " in head[:n] else (head[:head.rindex(" ")] if " " in head else head[:n]).rstrip(" ,:(") + " ..."


def _group_missing(pairs: List[Tuple[str, str]]) -> str:
    """"3 x <reason> [where, where]" for the refused parts a total lacks."""
    g: Dict[str, List[str]] = defaultdict(list)
    for reason, where in pairs:
        g[reason].append(where)
    return "; ".join(f"{len(ws)} x {reason} [{', '.join(sorted(dict.fromkeys(ws)))}]" for reason, ws in sorted(g.items()))


def _tagkey(t: str):
    m = re.match(r"([A-Z]+)-?(\d+)", t)
    return (m.group(1), int(m.group(2))) if m else (t, 0)


# ══════════════════════════════════════════════════════════════════════════
# STRUCTURE
# ══════════════════════════════════════════════════════════════════════════

_ELEMENT_NAME = {"shear_wall": "Shear wall", "bearing_wall": "Bearing wall", "post": "Post",
                 "beam": "Beam", "header": "Header", "hold_down": "Hold-down", "joist_bay": "Joist bay",
                 "joist_span": "Joist span", "wall": "Wall (unclassified)"}


def _detail(r: dict) -> str:
    a = r.get("attrs") or {}
    el = r.get("element")
    if el == "shear_wall":
        sch = a.get("schedule") or {}
        spec = sch.get("STUDS") or sch.get("END MEMBERS") or ""
        return f"{r.get('tag') or '?'} ({a.get('system') or ''}); studs {spec}".strip()
    if el == "bearing_wall":
        return "stud bearing wall"
    if el == "post":
        if a.get("in_shear_wall"):
            # a post inside a shear wall can be sized by a leader label AND by
            # the shear wall schedule's end members, and the two can disagree
            # (S-102.00 SW 3: three 6SW16 labels, two posts so sized): the
            # count stands, the size is not stated
            return "in a shear wall: size not stated (leader label and schedule can both name it)"
        return a.get("size") or "size not stated"
    if el in ("beam", "header"):
        return a.get("size") or (f"size not stated; {a.get('default')}" if a.get("default") else "size not stated")
    if el == "hold_down":
        spec = (a.get("spec") or [{}])[0].get("text") or ""
        return f"at {r.get('tag')}: {spec}"[:120]
    if el == "joist_bay":
        return f"{a.get('size') or 'size not stated'} @ {a.get('spacing_in')}in o.c., {a.get('direction')}"
    return ""


#: the item of a concrete column line, before its size (lib.plan_takeoff_plain builds its rows from the floor lines)
COLUMN_ITEM = "Concrete column"
#: the columns of a set together, whatever their size: a sum of the lines above it, never added to them
ALL_COLUMNS = "All concrete columns"
#: the note of a refused line that stands for a floor with no number at all (the By floor page then says "not counted")
NO_NUMBER = "no number for this floor"
#: the note of a refused line about a floor whose number IS in the total: what it says of can only make that number larger
MAY_BE_MORE = "in the number, and there may be more"
#: in the note of a size's line on a floor where some counted column has no settled size
NOT_IN_FIGURE = "are not in this figure"
#: columns the outline reader placed where no count by mark exists: always "at least"
OUTLINE_ITEM = COLUMN_ITEM + " counted from outlines"
_COLUMN_METHOD = "columns counted by their schedule mark on the structural plan; size from the column schedule"


_ALIKE = {"outline_without_mark": ("outline on {sheet} is drawn like a column, {size}, and carries no mark",
                                   "outlines on {sheet} are drawn like columns, {size}, and carry no mark"),
          "outline_other_size": ("outline on {sheet} is drawn like a column, {size}, not in the schedule, and carries no mark",
                                 "outlines on {sheet} are drawn like columns, {size}, not in the schedule, and carry no mark"),
          "plain_outline": ("plain outline of a column's size, {size}, on {sheet} carries no mark: is it a column",
                            "plain outlines of a column's size, {size}, on {sheet} carry no mark: are they columns"),
          "in_schedule_box": ("outline on {sheet}, {size}, stands inside the column schedule's table and is not counted",
                              "outlines on {sheet}, {size}, stand inside the column schedule's table and are not counted")}
#: what is named and does not unfinish a floor, one line a kind: (words, whether the places are given)
_SAID = {"bubble": ("in a plain circle on {sheet}, and the schedule gives no round size for that mark: read as a grid, detail or view "
                    "bubble and not counted", True),
         "dashed": ("drawn broken on {sheet}: a column under or over this slab, not counted on this floor", True),
         "mark_in_words": ("printed on {sheet} in a line of words, with no column outline at it: not taken as a column", True),
         "scheduled_one_side_not_found": ("starts or ends at this floor in the schedule and {sheet} shows no column with that mark: not "
                                          "counted on this floor", False),
         "number_not_taken_as_mark": ("", False)}
#: so many places in one line at most: a longer list goes on in the next line, and a settled kind says how many more there are
PLACES_A_LINE, PLACES_SETTLED = 100, 12


def floor_words(level: str) -> str:
    """"FLOOR_4" -> "4th floor", "ELEVATOR_BULKHEAD" -> "Elevator bulkhead"."""
    m = re.fullmatch(r"FLOOR_(\d+)", str(level))
    if not m:
        return str(level).replace("_", " ").capitalize()
    n = int(m.group(1))
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} floor"


def _in_line(words: str) -> str:
    return words[:1].lower() + words[1:]


def _and(names: Sequence[str]) -> str:
    names = list(names)
    return ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1] if names else ""


def _spots(named: Sequence[dict]) -> str:
    """Where things stand on their sheet, as a person measures it on the print."""
    got = []
    for n in named:
        try:
            got.append((float(n["at"][0]) / 72, float(n["at"][1]) / 72))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    if not got:
        return ""
    (x, y), more = got[0], got[1:]
    return f" (on the sheet {x:.1f} in from the left, {y:.1f} in from the top" + \
        ("; then " + "; ".join(f"{x:.1f}, {y:.1f}" for x, y in more) if more else "") + ")"


def _some_spots(named: Sequence[dict], n: int) -> str:
    """The first places of a settled kind, and how many more there are."""
    got = _spots(named[:PLACES_SETTLED])
    return got[:-1] + (f"; and {n - PLACES_SETTLED} more" if n > PLACES_SETTLED else "") + ")" if got else ""


def _mark_order(m: str):
    d = re.search(r"\d+", m)
    return (re.sub(r"\d.*", "", m), int(d.group()) if d else 0, m)


def _level_order(level: str):
    m = re.fullmatch(r"FLOOR_(\d+)", str(level))
    return (1, int(m.group(1)), "") if m else (0 if level in ("CELLAR", "FOUNDATION") else 2, 0, str(level))


def _sizes(by_size: Dict[str, int]) -> str:
    return ", ".join(f"{z} ({n})" for z, n in sorted(by_size.items(), key=lambda t: (-t[1], t[0])))


def _is_outline_column(r: dict) -> bool:
    return (r.get("record_type") == "structure" and r.get("element") == "column"
            and (r.get("attrs") or {}).get("system") == "concrete_column")


def _s_sheet(r: dict) -> str:
    return str((r.get("s_sheet") or {}).get("sheet_number") or "")


def _below_words(r: dict) -> str:
    """How an outline the reader takes for a column under the slab is drawn, as it was measured: that it is under the slab is said only
    where its outline is broken and it is hatched too."""
    cover = (r.get("attrs") or {}).get("outline_cover")
    if isinstance(cover, (int, float)) and cover >= 0.95:
        return "hatched inside a whole outline, of this floor or of the one below"
    if (r.get("evidence") or {}).get("hatch_strokes"):
        return "drawn broken and hatched, as a column under the slab is"
    return "drawn another way than the columns of this floor"


def _middle(r: dict) -> Optional[Tuple[float, float]]:
    """The middle of a row's outline on its structural sheet, in points."""
    p = r.get("polygon_s") or []
    return (sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p)) if p else None


def _outline_columns(rows: Sequence[dict], col: dict, row: dict, label: str, sched_why: str):
    """(lines, refused, unfinished) for the columns the outline reader placed on floors no count by mark holds. Nothing proves
    such a number whole: it is "at least", with the floors and the reason."""
    floors = {str(lv): f for lv, f in (col.get("floors") or {}).items() if isinstance(f, dict)}
    read = {s for f in floors.values() for s in str(f.get("sheet") or "").split(", ") if s}
    mine = [r for r in rows if str(r.get("level") or "") not in floors and _s_sheet(r) not in read]
    lines, refused, unfinished = [], [], []
    here: Dict[Tuple[str, str], int] = defaultdict(int)
    unplaced: Dict[Tuple[str, str], int] = defaultdict(int)
    below: Dict[Tuple[str, str], Dict[Tuple[str, str], list]] = defaultdict(lambda: defaultdict(list))
    for r in mine:
        k = (str(r.get("level") or ""), _s_sheet(r))
        if (r.get("attrs") or {}).get("drawn_as") == "below":
            below[k][_below_words(r), str((r.get("attrs") or {}).get("size_in") or "")].append(r)
        elif r.get("placement") == "placed" and registration_ok(r.get("registration"))[0]:
            here[k] += 1
        else:
            unplaced[k] += 1
    item = OUTLINE_ITEM
    for (lv, ssh), n in sorted(here.items(), key=lambda t: _level_order(t[0][0])):
        why = sched_why or "this floor was not counted by mark"
        lines.append(TLine(STRUCTURE, item, "", "Count", floor_words(lv), ssh, label, float(n), "ea",
                           "outlines drawn like concrete columns on the structural plan, with no mark read", ssh, "", VERIFIED,
                           "at least this many on this floor"))
    if lines:
        unfinished.append(f"counted from drawn outlines, not by mark, on the "
                          f"{_and(list(dict.fromkeys(_in_line(l.level) for l in lines)))} ({why})")
    def left(lv, ssh, n, said):
        refused.append(TLine(STRUCTURE, item, "", "Count", floor_words(lv), ssh, label, None, "ea", "", ssh, "", REFUSED, "",
                             f"Columns, {_in_line(floor_words(lv))}: {n} outline{'s' if n > 1 else ''} on {ssh} {said}."))
    for (lv, ssh), n in sorted(unplaced.items(), key=lambda t: _level_order(t[0][0])):
        left(lv, ssh, n, "drawn like columns could not be placed on the architect's plan and are not counted")
    for (lv, ssh), by in sorted(below.items(), key=lambda t: _level_order(t[0][0])):
        for why in dict.fromkeys(w for w, _z in by):
            groups = {z: rs for (w, z), rs in by.items() if w == why}
            each = "; ".join(f"{len(rs)} at {z + ' in' if z else 'a size not read'}{_spots([{'at': _middle(q)} for q in rs])}" for z, rs in sorted(groups.items()))
            left(lv, ssh, sum(map(len, groups.values())), f"{why}, not counted on this floor: {each}")
    if lines:
        # a structural plan nothing was read from: its columns are in no number
        used = {l.sheet for l in lines} | read
        for x in row.get("refused") or []:
            sn = str((x or {}).get("sheet") or "")
            if sn and sn not in used:
                unfinished.append(f"sheet {sn} not counted")
                refused.append(TLine(STRUCTURE, item, "", "Count", sn, sn, label, None, "ea", "", sn, "", REFUSED, "",
                                     f"Columns, sheet {sn}: not counted - {x.get('reason')}."))
    return lines, refused, unfinished


def _floor_lines(lv: str, f: dict, sched: str, label: str):
    """(count lines, refused and please-check lines, unfinished words) of one floor counted by mark."""
    lines: List[TLine] = []
    refused: List[TLine] = []
    words = floor_words(lv)
    sheet = str(f.get("sheet") or "")
    both = ", ".join(x for x in (sheet, sched) if x)
    named = [n for n in f.get("named") or [] if isinstance(n, dict)]
    by_size = {str(z): int(n) for z, n in (f.get("by_size") or {}).items()}
    short = int(f.get("count") or 0) - sum(by_size.values())
    if short > 0:                                       # counted, and in no size: still in the number
        by_size["size not settled"] = by_size.get("size not settled", 0) + short

    def left(what: str, why: str, where: str = both, status: str = REFUSED, note: str = ""):
        note = note or (MAY_BE_MORE if status == REFUSED and f.get("count") is not None else "")
        refused.append(TLine(STRUCTURE, COLUMN_ITEM, what, "Count", words, where, label, None, "ea", _COLUMN_METHOD, where or sched,
                             "", status, note, why))
    def settled(why: str):
        left("", why, note="", status=SETTLED)

    def parts(ns: Sequence[dict]):
        """A list with more places than one line holds, in as many lines as it takes: nothing open is cut short."""
        return [ns[i:i + PLACES_A_LINE] for i in range(0, len(ns), PLACES_A_LINE)]
    exact = CERT.floor_exact(f)
    no_number = f.get("count") is None
    why_not = [] if exact else CERT.not_proven(f)
    open_ = [n for n in named if n.get("open")]
    kind = lambda n: str(n.get("kind") or "")                                                    # noqa: E731
    unfinished = [] if exact else [f"{_in_line(words)} ({'not counted' + (f': {sheet}' if sheet else '') if no_number else '; '.join(why_not)})"]
    # a column whose size is in question is in the number and in no size's figure
    unsized = sum(n for z, n in by_size.items() if z.startswith("size "))
    typical = f"one plan drawn for the {_and([_in_line(floor_words(x)) for x in f['typical']])}: counted once on each" \
        if f.get("typical") else ""
    beside = [x for x in ("no scale on this sheet, sizes not checked" if any(kind(n) == "sizes_not_checked" for n in open_) else "",
                          typical) if x]
    for z, n in sorted(by_size.items()):
        apart = "" if z.startswith("size ") or not unsized else \
            f"{words}: {unsized} column(s) with a size to settle {NOT_IN_FIGURE}"
        lines.append(TLine(STRUCTURE, f"{COLUMN_ITEM} {z.lower()}", z, "Count", words, sheet, label, float(n), "ea", _COLUMN_METHOD,
                           f"{sheet}; column schedule {sched}", "", VERIFIED,
                           "; ".join(([] if exact else ["at least this many on this floor"]) + beside + ([apart] if apart else []))))
    if f.get("count") == 0:
        lines.append(TLine(STRUCTURE, ALL_COLUMNS, "", "Count", words, sheet, label, 0.0, "ea", _COLUMN_METHOD,
                           f"{sheet}; column schedule {sched}", "", VERIFIED,
                           "; ".join(([] if exact else ["at least this many on this floor"]) + beside)))
    if no_number:
        left("", f"Columns, {words}: no number is given - {'; '.join(why_not)}.", note=NO_NUMBER)
    else:
        for p in f.get("certificate") or []:
            if p.get("held") is not True and p.get("proof") in (CERT.ONE_DRAWING, CERT.SCALE):
                left("", f"Columns, {words}: at least {f.get('count')}, not proven whole - {p.get('said')} ({sheet}).")
    # outlines with no mark are many and alike: one line a kind and size, with the number and every place
    ended = sorted({str(n.get("mark")) for n in named if kind(n) == "scheduled_one_side_not_found" and not n.get("open") and n.get("ends")}, key=_mark_order)
    alike: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for n in open_:
        if kind(n) in _ALIKE and not n.get("mark"):
            alike[(kind(n), str(n.get("size") or ""))].append(n)
    for k, size, ns in [(k, size, part) for (k, size), all_ in alike.items() for part in parts(all_)]:
        said = _ALIKE[k][0 if len(ns) == 1 else 1].format(sheet=sheet, size=size or "size not read")
        left("", f"Columns, {words}: {len(ns)} {said}{_spots(ns)}." + (
            f" The schedule ends {_and(ended)} below this floor: {'it' if len(ns) == 1 else 'one of them'} may be {'that column' if len(ended) == 1 else 'one of those'}."
            if ended else ""))
    # marks the schedule runs through this floor and the plan does not show: one line, with every mark
    # (the schedule has it at this floor only where it starts there or runs through; any other reason is said as it was found)
    runs = lambda n: kind(n).startswith("scheduled_") and n.get("mark") and not n.get("ends") and not n.get("at")      # noqa: E731
    absent = sorted({str(n.get("mark")) for n in open_ if runs(n)}, key=_mark_order)
    if absent:
        left(absent[0] if len(absent) == 1 else "",
             f"Column {_and(absent)}, {words}: the column schedule has {'it' if len(absent) == 1 else 'them'} at this floor and no "
             f"confirmed outline carries {'its' if len(absent) == 1 else 'their'} mark on {sheet} (schedule {sched}).")
    # columns drawn on the sheet and in no floor's number, or away from its plan: one line a reason, with every mark and size
    away: Dict[tuple, List[dict]] = defaultdict(list)
    for n in open_:
        if kind(n) in ("apart", "not_placed"):
            away[(kind(n), str(n.get("why")))].append(n)
    for why, ns in [(why, part) for (_k, why), all_ in away.items() for part in parts(all_)]:
        many = Counter((str(n.get("mark") or "no mark"), str(n.get("size") or "size not read")) for n in ns)
        what = ", ".join(f"{m}, {z}" + (f" ({c} times)" if c > 1 else "") for (m, z), c in sorted(many.items(), key=lambda t: _mark_order(t[0][0])))
        left("", f"Columns, {words}: {len(ns)} outline{'s drawn like columns' if len(ns) > 1 else ' drawn like a column'} on {sheet} not counted ({what}) - "
                 f"{why}{_spots(ns)}.")
    same: Dict[tuple, List[dict]] = {}
    for n in open_:
        if not runs(n) and not (kind(n) in _ALIKE and not n.get("mark")) \
                and kind(n) not in ("apart", "not_placed", "unsplit_sheet"):
            same.setdefault((kind(n), n.get("mark"), n.get("why"), n.get("size")), []).append(n)
    for k, ns in [(k, part) for (k, *_), all_ in same.items() for part in parts(all_)]:
        n = ns[0]
        mark = f"Column {n['mark']}" if n.get("mark") and k != "number_not_taken_as_mark" else "Columns"
        why = str(n.get("why") or "something on this sheet could not be read")
        if k == "contradiction":
            why = why.replace("contradiction: ", "").replace(" in, scheduled", f" in on {sheet}, scheduled") + f" on {sched}"
        elif k in ("two_plans", "unread_sheet"):
            why = why.replace("not counted: ", "")
        else:
            size = str(n.get("size") or "")
            why = f"{why}{f', {size}' if size and size not in why else ''} ({both.replace(', ', ', schedule ', 1)})"
        left(str(n.get("mark") or ""), f"{mark}, {words}: {f'{len(ns)} times: ' if len(ns) > 1 else ''}{why}{_spots(ns)}.")
    broken = {n.get("mark") for n in named if kind(n) == "dashed"}
    for k, (said, placed) in _SAID.items():
        ns = [n for n in named if kind(n) == k and not n.get("open")
              and not (k == "scheduled_one_side_not_found" and n.get("mark") in broken)]
        ns.sort(key=lambda n: _mark_order(str(n.get("mark") or "")))
        if k == "number_not_taken_as_mark":             # what is printed is quoted, never turned into a mark
            for n in ns:
                settled(f"Columns, {words}: on {sheet} {n.get('why')}{_spots([n])}.")
        elif ns:
            many = Counter(str(n.get("mark") or "an outline with no mark") for n in ns)
            marks = _and([m + (f" ({c} times)" if c > 1 else "") for m, c in many.items()])
            settled(f"Columns, {words}: {marks} - {said.format(sheet=sheet)}{_some_spots(ns, len(ns)) if placed else ''}.")
    # any other kind that is named and settled: its own reason, with its mark, size and place. Nothing named goes unsaid
    rest: Dict[tuple, List[dict]] = defaultdict(list)
    for n in named:
        if not n.get("open") and kind(n) not in _SAID and kind(n) not in ("size_contradiction", "size_gap"):
            rest[(n.get("mark"), str(n.get("why") or kind(n).replace("_", " ")), n.get("size"))].append(n)
    for (mark, why, size), ns in rest.items():
        settled(f"{f'Column {mark}' if mark else 'Columns'}, {words}: {f'{len(ns)} times: ' if len(ns) > 1 else ''}{why}"
                f"{f', {size}' if size and str(size) not in why else ''} ({sheet}): not counted on this floor{_some_spots(ns, len(ns))}.")
    # everything else drawn at a column's size and left out for two reasons: one short line for each reason and size, with its places
    for g in sorted((g for g in f.get("left_out") or [] if isinstance(g, dict)), key=lambda g: (bool(g.get("space")), not g.get("solid"))):
        n = int(g.get("n") or 0)
        one, many_, are = (("piece of concrete", "pieces of concrete", "too long for a column and not counted") if g.get("walls") else
                           ("patch of ink", "patches of ink", "larger than any column and not counted") if g.get("ink") else
                           ("outline of a column's size", "outlines of a column's size", "in the file and not counted") if g.get("unseen") else
                           ("space of a column's size between other lines", "spaces of a column's size between other lines", "no outline of a column")
                           if g.get("space") else ("outline of a column's size", "outlines of a column's size", "no column of this floor"))
        settled(f"Columns, {words}: {n} {many_ if n != 1 else one} on {sheet}, {g.get('size') or 'size not read'}: {are} - {g.get('why')}"
                f"{_some_spots([{'at': p} for p in g.get('at') or []], n)}.")
    # ── counted, and worth a look ──
    if unsized:
        split = "; ".join(f"{n} at {z.lower()}" if not z.startswith("size ") else f"{n} with a {z}"
                          for z, n in sorted(by_size.items(), key=lambda t: t[0].startswith("size ")))
        left("", f"Columns, {words}: {f.get('count')} columns - {split}. A size to settle is in the number of columns and in "
                 "no size's figure.", status=CHECK)
    gaps: Dict[str, List[str]] = defaultdict(list)
    for n in named:
        if kind(n) == "size_contradiction":
            why = str(n.get("why") or "").replace("contradiction: ", "").replace(" in, scheduled", f" in on {sheet}, scheduled")
            left(str(n.get("mark") or ""), f"Column {n.get('mark')}, {words}: {why} on {sched}{_spots([n])}. It is counted; which "
                                           "size is right?", status=CHECK)
        elif kind(n) == "size_gap":
            gaps[str(n.get("why") or "").replace("size not settled: ", "")].append(str(n.get("mark")))
    for why, marks in gaps.items():
        many = Counter(marks)
        left("", f"Column{'s' if len(many) > 1 else ''} {_and(list(many))}, {words}: counted, but no size is given - {why} "
                 f"(schedule {sched}).", status=CHECK)
    arch = f.get("architect") or {}
    for d in arch.get("differences") or []:
        mark, _, said = str(d).partition(": ")
        left(mark, f"Column {mark}, {words}: the structural and architect's plans differ - {said}. The structural "
                   "plan's count is used.", f"{arch.get('s_sheet')}, {arch.get('a_sheet')}", CHECK)
    return lines, refused, unfinished


def column_lines(rows_in: Sequence[dict]) -> Result:
    """The concrete columns of each drawing set, by size and floor, from the structure step's rows. A floor the mark reader
    looked at is its alone, a zero included; another floor's outline count is "at least", with the reason. Every item that keeps
    a floor's count from being complete is a refused line, and every difference on a column that IS counted a please-check line,
    in words that name the column and both sheets."""
    lines: List[TLine] = []
    refused: List[TLine] = []
    totals: List[Total] = []
    tracks = {str(r.get("track") or "filed"): r for r in rows_in if r.get("record_type") == "structure_track"}
    outline_rows: Dict[str, List[dict]] = defaultdict(list)
    for r in rows_in:
        if _is_outline_column(r):
            outline_rows[str(r.get("track") or "filed")].append(r)
    for track in list(tracks) + [t for t in outline_rows if t not in tracks]:
        r = tracks.get(track) or {}
        col = r.get("columns_by_mark") or {}
        mine = [q for q in outline_rows.get(track, []) if (q.get("attrs") or {}).get("size_from") != "column schedule"]
        if not col and not mine:
            continue
        label = track_label(track, None, None)
        if r.get("borrowed_from") or r.get("structure_notes") or any(q.get("structure_note") for q in mine):
            label = f"{label} (structure per the filed set)"
        sched = ", ".join(str(x) for x in col.get("schedule_sheets") or [])
        by_item: Dict[str, List[TLine]] = defaultdict(list)
        unfinished: List[str] = []

        def whole(name: str, sheet: str, said: str):
            refused.append(TLine(STRUCTURE, COLUMN_ITEM, "", "Count", name, sheet, label, None, "ea", _COLUMN_METHOD, sheet, "",
                                 REFUSED, "", said))
        no_count = ""
        if col.get("failed"):
            no_count = "the count by mark failed"
            whole("", "", "Columns, all floors: the column reader failed on this set, so columns were not counted by mark. The rest of "
                          "the structure was read.")
            unfinished.append("columns were not counted by mark")
        for u in col.get("unread_schedules") or []:
            sn = str((u or {}).get("sheet") or "a sheet")
            so = ", so columns were not counted by mark" if not sched else ", so a column only it lists is in no number"
            whole(str(u.get("title") or sn), sn, f"Columns, sheet {sn}: Sheet {sn} is a column schedule and could not be read{so}.")
            if sched or not mine:                           # else the reason stands with the outline count below
                unfinished.append(f"column schedule {sn} could not be read")
        if not col.get("failed") and not sched:
            unread = [str((u or {}).get("sheet")) for u in col.get("unread_schedules") or []]
            no_count = f"the column schedule could not be read: {_and(unread)}" if unread else "no column schedule was read"
        # a sheet that could be a plan, was not read and names no floor: it stands against the whole count
        for u in [u for u in col.get("skipped_sheets") or [] if u.get("open") and not u.get("levels")]:
            sn = str(u.get("sheet") or "a sheet")
            whole(str(u.get("title") or sn), sn,
                  f"Columns, sheet {sn}: Sheet {sn} ({u.get('title') or 'no title'}) holds columns but its floor isn't clear."
                  if u.get("holds") else f"Columns, sheet {sn} ({u.get('title') or 'no title'}): not read - {u.get('why')}.")
            unfinished.append(f"sheet {sn}")
        floors = {str(lv): f for lv, f in (col.get("floors") or {}).items() if isinstance(f, dict)}
        said_of: Dict[tuple, int] = {}
        for lv in sorted(floors, key=_level_order):
            got, left, undone = _floor_lines(lv, floors[lv], sched, label)
            if floors[lv].get("typical"):
                # one plan drawn for several floors: what it says of each of them is said once, naming them all
                words = floor_words(lv)
                fresh = []
                for ln in left:
                    key = (ln.sheet, ln.status, ln.detail, ln.reason.replace(words, "{}"))
                    if key in said_of:
                        old = refused[said_of[key]]
                        refused[said_of[key]] = old._replace(reason=old.reason.replace(": ", f" and {words}: ", 1).replace(
                            " and ", ", ", max(0, old.reason.split(": ")[0].count(" and "))))
                    else:
                        said_of[key] = len(refused) + len(fresh)
                        fresh.append(ln)
                left = fresh
            for ln in got:
                by_item[ln.item].append(ln)
            lines += got
            refused += left
            unfinished += undone
        got, left, undone = _outline_columns(mine, col, r, label, no_count)
        lines += got
        refused += left
        unfinished += undone
        for ln in got:
            by_item[ln.item].append(ln)
        # the floors the schedule or the drawings name and nothing was counted for: the building's number is short by them
        whole_ = CERT.building(col)
        for lv, marks in whole_["missing"] if sched and not col.get("failed") else ():
            words = floor_words(lv)
            has = f"the column schedule {sched} has {_and(sorted(marks, key=_mark_order))} at this floor" if marks else \
                "the drawings name this floor"
            refused.append(TLine(STRUCTURE, COLUMN_ITEM, "", "Count", words, "", label, None, "ea", _COLUMN_METHOD, sched, "", REFUSED,
                                 NO_NUMBER, f"Columns, {words}: {has} and no structural plan of it was counted. Its columns are in no number."))
            unfinished.append(f"{_in_line(words)} (no plan of it was counted)")
        if not whole_["exact"] and not unfinished:
            unfinished.append("not every floor is proven whole")
        missing = f"at least this many: {'; '.join(unfinished)}" if unfinished else ""
        for item, ls in sorted(by_item.items()):
            if item != ALL_COLUMNS:
                # a column whose size is still a question may be one more of this size
                asked = list(dict.fromkeys(x for l in ls for x in l.note.split("; ") if NOT_IN_FIGURE in x))
                totals.append(Total(STRUCTURE, item, "Count", label, float(sum(l.qty or 0 for l in ls)), "ea", len(ls),
                                    f"at least this many: {'; '.join(unfinished + asked)}" if asked else missing))
        every = [l for ls in by_item.values() for l in ls]
        if (every or floors) and set(by_item) != {OUTLINE_ITEM}:
            totals.append(Total(STRUCTURE, ALL_COLUMNS, "Count", label, float(sum(l.qty or 0 for l in every)) if every else None, "ea",
                                len(every), missing))
    return Result(lines, refused, totals, [])


def _from_outlines(row: dict) -> bool:
    """A concrete member read from its drawn outline alone (lib.plan_structural_concrete), for the clash check: nothing on the
    drawing proves such a list whole or names its members, so it is no quantity."""
    a = row.get("attrs") or {}
    return a.get("material") == "concrete" and a.get("size_from") != "column schedule"


def _outline_members(rows: Sequence[dict]) -> List[TLine]:
    """One line a set for the concrete beams, walls and openings the outline reader found: how many, and that none is counted."""
    by: Dict[str, Counter] = defaultdict(Counter)
    sheets: Dict[str, dict] = defaultdict(dict)
    for r in rows:
        t = str(r.get("track") or "filed")
        by[t][str(r.get("element") or "member").replace("_", " ")] += 1
        sheets[t][_s_sheet(r)] = True
    return [TLine(STRUCTURE, "Concrete member", "", "Count", "", ", ".join(s for s in sheets[t] if s), track_label(t, None, None), None,
                  "ea", "", "", "", REFUSED, "",
                  f"Concrete {_and(sorted(k + ('s' if not k.endswith('s') else '') for k in by[t]))}: the outlines read from the "
                  "structural plans are used to find clashes and are not counted here.") for t in by]


def tracks_by_mark(rows_in: Sequence[dict]) -> set:
    """The drawing sets whose column schedule was read: their columns are counted by its marks (column_lines), nowhere else."""
    return {str(r.get("track") or "filed") for r in rows_in or [] if r.get("record_type") == "structure_track"
            and (r.get("columns_by_mark") or {}).get("schedule_sheets") and not (r.get("columns_by_mark") or {}).get("failed")}


def _held_to_the_marks(proof: Dict[str, Any], structure_rows: Sequence[dict]) -> Dict[Any, Tuple[str, str]]:
    """{page of the proof: ("differs" | "open", words)}: the floors where the count by the schedule's marks is another number than
    the columns laid on the architect's plan (the page's concrete figures are then refused), or is not proven whole."""
    from lib import plan_column_proof as _cp
    marked = tracks_by_mark(structure_rows)
    floors = {(str(r.get("track") or "filed"), str(lv)): f for r in structure_rows or [] if r.get("record_type") == "structure_track"
              and str(r.get("track") or "filed") in marked
              for lv, f in ((r.get("columns_by_mark") or {}).get("floors") or {}).items() if isinstance(f, dict)}
    if not floors:
        return {}
    levels_of: Dict[Any, set] = defaultdict(set)
    for r in structure_rows:
        if r.get("record_type") == "structure" and r.get("level"):
            for n in _cp._key_page(r.get("a_sheet") or {}):
                levels_of[n].add((str(r.get("track") or "filed"), str(r["level"])))
    on: Dict[Any, set] = {pk: {x for n in (pk, fl.get("s_key")) if n for x in levels_of.get(n, ()) if x in floors}
                          for pk, fl in proof["pages"].items()}
    laid: Dict[tuple, Optional[int]] = {}
    for pk, fl in proof["pages"].items():
        n = None if fl["reason"] else len(fl["columns"]) + len(fl.get("person_cols") or [])
        for x in on[pk]:
            laid[x] = None if n is None or laid.get(x, 0) is None else laid.get(x, 0) + n
    out: Dict[Any, Tuple[str, str]] = {}
    for pk, xs in on.items():
        for x in sorted(xs, key=lambda x: _level_order(x[1])):
            f, n = floors[x], laid[x]
            by, exact, words = f.get("count"), CERT.floor_exact(f), _in_line(floor_words(x[1]))
            if n is not None and by is not None and (n != by if exact else n < by):
                out[pk] = ("differs", f"the {words}: {'' if exact else 'at least '}{_cp._n(int(by), 'column')} by the marks of the column "
                                      f"schedule on {f.get('sheet')}, and {n} laid on this plan")
                break
            if not exact:
                out.setdefault(pk, ("open", f"the count of the {words} by the marks of the column schedule is not proven whole"))
    return out


def structure_lines(rows_in: Sequence[dict], sources: Dict[str, dict], covered: Optional[set] = None) -> Result:
    """The structural plan's members by sheet and floor. COLUMNS ARE COUNTED ONCE. Where the set's column schedule was read,
    the count by its marks is the only one (column_lines). Where it was not, a floor whose architect's drawing is read is
    counted from the entities the Concrete trade counts (`covered`: the pages proven_column_lines decided, and prints); the
    outlines of every other floor are "at least", with the reason. A column that no reader names as concrete and no
    architect's drawing corroborates is refused."""
    from lib import plan_column_proof as _cp
    covered = set(covered or ())
    marked = tracks_by_mark(rows_in)

    def proven(r):
        return str(r.get("track") or "filed") not in marked and any(n in covered for n in _cp._key_page(r.get("a_sheet") or {}))
    # what stands under the slab is in neither count of the floor: it stays, to be named
    cols = column_lines([r for r in rows_in if not (_is_outline_column(r) and proven(r)
                                                    and (r.get("attrs") or {}).get("drawn_as", "at_level") == "at_level")])
    outlined, rows = [], []
    no_arch: Dict[tuple, Dict[str, Any]] = {}
    for r in rows_in:
        if r.get("record_type") != "structure" or _is_outline_column(r):
            continue
        if r.get("element") == "column":
            if proven(r):
                continue                                   # proven_column_lines counts it, from the one set of entities
            s_sheet, a_sheet = r.get("s_sheet") or {}, r.get("a_sheet") or {}
            k = (str(r.get("track") or "filed"), str(s_sheet.get("sheet_number") or ""), str(a_sheet.get("sheet_number") or ""))
            no_arch.setdefault(k, {"n": 0, "r": r})["n"] += 1
        elif _from_outlines(r):
            outlined.append(r)
        else:
            rows.append(r)
    failed = [TLine(STRUCTURE, "Structure", "", "Count", "", "", track_label(None, None, None), None, "ea", "", "", "", REFUSED, "",
                    "The structure was not checked: reading the structural drawings failed, so no beam, post, column or wall is "
                    "counted from them.") for r in rows_in if r.get("record_type") == "structure_unavailable"][:1]
    lines: List[TLine] = []
    refused: List[TLine] = []
    agg: Dict[tuple, Dict[str, Any]] = {}
    # a hold-down is verified only if its shear wall is, on the same sheet
    sw_ok: Dict[tuple, bool] = {}
    for r in rows:
        if r.get("element") == "shear_wall":
            sw_ok[(r.get("track"), (r.get("s_sheet") or {}).get("sheet_number"), r.get("tag"))] = \
                r.get("placement") == "placed" and registration_ok(r.get("registration"))[0]
    for r in rows:
        if int((r.get("attrs") or {}).get("leg") or 1) > 1:
            continue                     # another leg of a wall already counted
        track = str(r.get("track") or "filed")
        s_sheet, a_sheet = r.get("s_sheet") or {}, r.get("a_sheet") or {}
        label = track_label(track, None, sources.get(str(a_sheet.get("file_id") or "")))
        note_track = r.get("structure_note")
        if note_track:
            label = f"{label} (structure per the filed set)"
        ssh = str(s_sheet.get("sheet_number") or "")
        level = str(s_sheet.get("sheet_title") or r.get("level") or "")
        el = str(r.get("element") or "")
        item = _ELEMENT_NAME.get(el, el)
        detail = _detail(r)
        source = _src(ssh, s_sheet.get("file_name"), s_sheet.get("page_number"))
        ok_reg, why_reg = registration_ok(r.get("registration"))
        why = None
        if r.get("placement") != "placed" or r.get("refused"):
            why = str(r.get("refused") or f"not placed: {r.get('placement')}")
        elif not ok_reg:
            why = why_reg
        elif el == "wall":
            why = "a wall the pass could not classify (no braced-frame or bearing-wall hatch)"
        elif el == "hold_down" and not sw_ok.get((r.get("track"), ssh, r.get("tag"))):
            why = f"its shear wall {r.get('tag')} is not verified"
        elif el == "shear_wall" and not (r.get("attrs") or {}).get("schedule"):
            why = f"{r.get('tag') or 'a shear wall'} has no row in the shear wall schedule"
        if why:
            refused.append(TLine(STRUCTURE, item, detail, "Count", level, ssh, label, None, "ea",
                                 "framing-plan layer geometry, registered to " + str(a_sheet.get("sheet_number")),
                                 source, f"registration: {_reg_text(r.get('registration'))}", REFUSED, "", why))
            continue
        k = (label, track, ssh, level, el, detail, str(a_sheet.get("sheet_number")))
        a = agg.setdefault(k, {"n": 0, "item": item, "source": source, "reg": r.get("registration"),
                               "lengths": [], "arch": a_sheet.get("sheet_number"),
                               "note": note_track or ""})
        said = ((r.get("attrs") or {}).get("spec") or [{}])[0] if el == "hold_down" else {}
        if said.get("sheet"):
            a["spec"] = " ".join(str(x) for x in (said["sheet"], said.get("detail")) if x)
        a["n"] += 1
        if (r.get("attrs") or {}).get("length_in") is not None:
            a["lengths"].append(r["attrs"]["length_in"])
    for k, a in sorted(agg.items(), key=lambda kv: (kv[0][1], kv[0][2], kv[0][4], kv[0][5])):
        label, track, ssh, level, el, detail, arch = k
        method = (f"framing-plan layer geometry ({ssh}); " +
                  ("a hold-down is counted at each end member of the wall, not drawn on the plan"
                   # the sheet its words were read from, when the row keeps it
                   + (f", as {a['spec']} says; " if a.get("spec") else " - check the set's hold-down detail; ")
                   if el == "hold_down" else "") + f"placed on {arch} by title-level pairing and registration")
        note = a["note"]
        lines.append(TLine(STRUCTURE, a["item"], detail, "Count", level, ssh, label, float(a["n"]), "ea", method,
                           a["source"], f"registration: {_reg_text(a['reg'])}", VERIFIED,
                           (note + "; " if note else "") +
                           ("length not stated: the S sheet's scale is not verified on the row" if a["lengths"] else "")))
        if el in ("beam", "header", "shear_wall", "bearing_wall") and a["lengths"]:
            refused.append(TLine(STRUCTURE, a["item"], detail, "Length (LF)", level, ssh, label, None, "LF",
                                 "framing-plan layer geometry", a["source"],
                                 f"{_r2(sum(a['lengths']) / 12)} LF at an assumed 1/4\" = 1'-0\" (not stated)",
                                 REFUSED, "", "the S sheet's scale was assumed, not verified, when the row was "
                                 "written: no length is stated"))
    for (track, ssh, arch), a in sorted(no_arch.items()):
        r = a["r"]
        s_sheet, a_sheet = r.get("s_sheet") or {}, r.get("a_sheet") or {}
        label = track_label(track, None, sources.get(str(a_sheet.get("file_id") or "")))
        why = (f"{_cp._n(a['n'], 'column')} of {ssh or 'the structural plan'} registered to {arch or 'a page'}, whose "
               f"architect's drawing is not read: a column count is verified only where the architect's drawing "
               f"corroborates it (the Concrete trade's count)")
        refused.append(TLine(STRUCTURE, "Columns", "", "Count", str(s_sheet.get("sheet_title") or r.get("level") or ""),
                             ssh, label, None, "ea", "framing-plan layer geometry, registered to " + str(arch),
                             _src(ssh, s_sheet.get("file_name"), s_sheet.get("page_number")),
                             f"registration: {_reg_text(r.get('registration'))}", REFUSED, "", why))
    totals = []
    by: Dict[Tuple[str, str], List[TLine]] = defaultdict(list)
    for ln in lines:
        by[(ln.track, ln.item)].append(ln)
    for (track, item), ls in sorted(by.items()):
        miss = _group_missing([(_short(x.reason), x.level) for x in refused
                               if x.track == track and x.item == item and x.basis == "Count"])
        totals.append(Total(STRUCTURE, item, "Count", track, float(sum(l.qty or 0 for l in ls)), "ea", len(ls),
                            ("not in it: " + miss) if miss else ""))
    return Result(lines + cols.lines, failed + refused + _outline_members(outlined) + cols.refused, totals + cols.totals, [])


# ══════════════════════════════════════════════════════════════════════════

def _fi(inches: float) -> str:
    from lib.plan_project_settings import feet_inches
    return feet_inches(float(inches))


# ══════════════════════════════════════════════════════════════════════════
# COLUMNS (a painted plan's column rows, plan_walls COLUMN)
# ══════════════════════════════════════════════════════════════════════════

#: a column's size is named to this many inches (the paint is measured to a few hundredths; a column is drawn whole)
COLUMN_SIZE_STEP_IN = 0.5
COLUMN_SF_REFUSED = ("Column square feet not given: a column runs from the slab to the underside of the deck, and no one "
                     "has picked this floor's deck height from the drawings' options")
WRAP_NOT_SHOWN = "wrap not shown on the drawing"


def _size_word(x: float) -> str:
    v = round(float(x) / COLUMN_SIZE_STEP_IN) * COLUMN_SIZE_STEP_IN
    return f'{v:g}"'


def _deck_pick(deck_height: Optional[dict], level: str) -> Optional[Dict[str, Any]]:
    """The deck height a person picked for this floor (lib.plan_deck_height: the same pick the walls' square feet use), or
    None. -> {"inches", "text", "provenance"}."""
    if not deck_height:
        return None
    from lib import plan_deck_height as _dh
    tok = _dh.floor_token_of(level)
    # the same rule the walls' square feet use (plan_deck_height.wall_square_feet): every question of this floor has an
    # applied answer and they give one height, else there is no height
    same = [q for q in deck_height.get("questions") or [] if tok and q.get("level_token") == tok]
    got = [_dh.applied(q, deck_height.get("answers") or {}) for q in same]
    if not got or any(not g or g.get("height_in") is None for g in got) \
            or not all(abs(float(g["height_in"]) - float(got[0]["height_in"])) < 0.01 for g in got):
        return None
    a = got[0]
    from fractions import Fraction
    # the wall height the floor's standing answer gives today (lib.plan_deck_height.applied: height_in / height_text) -
    # the same figure the walls' square feet use
    return {"inches": float(Fraction(a["height_in"]).limit_denominator(64)), "text": a["height_text"],
            "provenance": _dh.provenance(a)}


#: a structural column the architect draws differently, or a column the architect draws that the structural plan does not
#: show: a line of its own, for the engineer (refused: it goes to the review queue)
COLUMN_CONTRADICTION = "Engineer to confirm"


#: FURRING ON COLUMNS (ruling 2026-12-22, corrected: NO SILENT UNDERCOUNT): framing thicker than board (1-1/4 in) on a
#: column's face that continues no counted wall. Its type is not shown on the drawing: a framing line of its own.
FURRING_ITEM = "Furring on columns, type not shown"
#: (ruling 2026-12-22, P1-2) framing on a column's face that continues the lines of walls of DIFFERENT types: neither wall gets
#: it (lib.plan_walls_ink.FACE_UNPROVEN); its length is measured once (the union along the line) and stands on this line
UNPROVEN_BESIDE_ITEM = "Wall beside a column, type not proven"
#: a round column's exposed arc and wrap are not measured: the face pieces are read along straight faces only
ROUND_FACES_NOT_PROVEN = ("a round column: the length of its arc left exposed, or wrapped in board, is not measured from the "
                          "drawing (faces are read along straight sides only) - measure on the drawing")
FURRING_SF_REFUSED = ("Square feet not given: no deck height picked for this floor (the board on the furring runs the "
                      "column's height)")


def _furring_lines(fl: dict, loc: dict, label: str, sheet: str, level: str, deck_height: Optional[dict],
                   lines: List[TLine], refused: List[TLine], missing: Dict[str, List[Tuple[str, str]]]) -> None:
    """One floor's furring on columns: every concrete body the architect paints there (fl["arch_rows"]), WHATEVER the
    structural plan says of the bodies - the furring is framing the drawing shows. FRAMING: "N pieces, X LF"; SHEETROCK: the
    board drawn on the furring's room side (LF; SF = LF x the picked deck height, refused without one). A piece refused by
    name (its thickness or length not measured, or not accounted), and a body read before its pieces were measured, are
    refused lines and the totals' `missing`."""
    from lib import plan_column_proof as _cp
    from lib import plan_walls_ink as _ink
    fur, bad, old, beside = [], [], 0, []
    for r in fl.get("arch_rows") or []:
        p = r.get("payload") or {}
        fps = p.get("face_pieces")
        if fps is None:
            old += int(p.get("face_framed") or 0)
            continue
        for fp in fps:
            if fp.get("outcome") == _ink.FACE_FURRING:
                fur.append(fp)
            elif fp.get("outcome") == _ink.FACE_REFUSED:
                bad.append(fp)
            elif fp.get("outcome") == _ink.FACE_UNPROVEN:
                beside.append(fp)
    meth = ("framing painted on a concrete body's face, thicker than board (1-1/4 in) and in no counted wall's line, "
            "measured along the face at the drawing's verified scale")

    def at_words(ps):
        return "; ".join(f"({fp['at'][0]:.0f}, {fp['at'][1]:.0f})" for fp in ps[:6] if fp.get("at")) + \
            ("; ..." if len(ps) > 6 else "")
    if fur:
        n = len(fur)
        lf = _r2(sum(float(fp.get("length_in") or 0.0) for fp in fur) / 12.0)
        board = _r2(sum(float(fp.get("board_in") or 0.0) for fp in fur) / 12.0)
        said = (f"{_cp._n(n, 'piece')}, {lf:g} LF of furring on column faces at {at_words(fur)} on the sheet: thicker "
                f"than {_cp.BOARD_MAX_WORDS} board, in no wall's line")
        ev = "; ".join(f"{float(fp.get('length_in') or 0):g} in long, {float(fp.get('thick_in') or 0):g} in thick"
                       + (f", board on the room side {float(fp.get('board_in') or 0):g} in" if fp.get("board_in") else "")
                       for fp in fur[:12])
        common = dict(item=FURRING_ITEM, detail=said, method=meth, evidence=ev, status=VERIFIED, **loc)
        lines.append(TLine(trade=WALLS, basis="Count", qty=float(n), unit="ea", **common))
        lines.append(TLine(trade=WALLS, basis="Gross LF (framing)", qty=lf, unit="LF", note="type not shown on the drawing",
                           **common))
        if board > 0:
            lines.append(TLine(trade=SHEETROCK, basis="Board on the room side (LF)", qty=board, unit="LF", **common))
            h = _deck_pick(deck_height, level)
            if h is None:
                refused.append(TLine(trade=SHEETROCK, basis="Board SF (room side x height)", qty=None, unit="SF",
                                     **{**common, "status": REFUSED, "reason": FURRING_SF_REFUSED,
                                        "method": "not made: no deck height picked for this floor"}))
            else:
                h_ft = h["inches"] / 12.0
                lines.append(TLine(trade=SHEETROCK, basis="Board SF (room side x height)", qty=_r2(board * h_ft),
                                   unit="SF", note=h["provenance"],
                                   **{**common, "detail": f"{board:g} LF board on the furring's room side x {h['text']} "
                                                          f"({_r2(h_ft):g} ft) = {_r2(board * h_ft):g} SF",
                                      "evidence": f"{h['provenance']}; {ev}",
                                      "method": "the furring's room-side board x the deck height a person picked from "
                                                "the drawings' options"}))
    if beside:
        lf_b = _r2(sum(float(fp.get("unproven_in") or 0.0) for fp in beside) / 12.0)
        whys = sorted({str(fp.get("why") or "") for fp in beside})
        said_b = (f"{_cp._n(len(beside), 'piece')} of framing on column faces at {at_words(beside)} on the sheet, "
                  f"{lf_b:g} LF along the line (once): " + "; ".join(whys))
        lines.append(TLine(trade=WALLS, item=UNPROVEN_BESIDE_ITEM, detail=said_b, basis="Gross LF (type not proven)",
                           qty=lf_b, unit="LF", method="framing painted on a concrete body's face in the line of walls of "
                                                       "different types, measured once along the line",
                           evidence=said_b, status=VERIFIED, note="type not proven: walls of different types meet it",
                           **loc))
    if bad:
        whys = sorted({str(fp.get("why") or "refused") for fp in bad})
        said = (f"{_cp._n(len(bad), 'piece')} on a column face at {at_words(bad)} on the sheet, not measured: "
                + "; ".join(whys))
        refused.append(TLine(trade=WALLS, item=FURRING_ITEM, detail=said, basis="Gross LF (framing)", qty=None, unit="LF",
                             method=meth, evidence=said, status=REFUSED, reason="; ".join(whys), **loc))
        missing[label].append((f"{_cp._n(len(bad), 'piece')} on a column face refused ({'; '.join(whys)})", sheet))
    if old:
        said = (f"{_cp._n(old, 'framed piece')} on column faces read before their length was measured: re-read the "
                f"drawing to measure them")
        refused.append(TLine(trade=WALLS, item=FURRING_ITEM, detail=said, basis="Gross LF (framing)", qty=None, unit="LF",
                             method=meth, evidence=said, status=REFUSED, reason=said, **loc))
        missing[label].append((said, sheet))


def proven_column_lines(wall_rows: Sequence[dict], sources: Dict[str, dict], deck_height: Optional[dict] = None,
                 structure_rows: Sequence[dict] = (), column_answers: Optional[Dict[str, dict]] = None,
                 project_id: Any = "", proof: Optional[Dict[str, Any]] = None) -> Result:
    """THE COLUMN LINES, one group per (set, sheet, floor, size). A wall's length stops at a column's faces; the column is
    its own line:
      Concrete   count; around (the perimeter: formwork length); formwork SF = around x height
      Sheetrock  faces left exposed (not buried in a wall); wrap SF = the exposed faces the drawing shows board on x height.
                 Where no board is drawn on the column the exposed length stands with "wrap not shown on the drawing".
    THE STRUCTURAL PLAN DECIDES (rulings 2026-12-22, lib.plan_column_proof): the count, the size, the length around and the
    formwork are the registered structural plan's columns inside the drawing, each at its own size. The faces and the wrap
    are the architect's geometry: given for the columns matched to a body the architect paints, "for N of M columns", and
    refused for the rest with each one's reason. Every structural column the architect draws differently, and every
    free-standing body the architect draws that the structural plan does not show, is a line of its own for the engineer.
    A floor the architect's drawing does not corroborate is refused, with why. A body that is neither is a "concrete piece,
    check on site". The height is the floor's deck height a person picked (lib.plan_deck_height); with no pick the SF lines
    are refused and say why."""
    from lib import plan_column_proof as _cp
    from lib import plan_column_questions as _cq
    from lib import plan_walls_ink as _ink
    lines: List[TLine] = []
    refused: List[TLine] = []
    if proof is None:
        proof = _cp.decide(wall_rows, structure_rows, column_answers, project_id=project_id)
    meth = ("the structural plan's columns registered to the architect's floor plan, inside the drawing, each at the "
            "structural plan's size + verified viewport scale; corroborated by the architect's painted concrete bodies")
    # what every column total of a track lacks (review of #1134: a refused floor, or a structural column outside the
    # drawing, never drops out of a total silently) and, per (track, item), how many columns the faces are for
    track_missing: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    #: what the furring totals lack (a piece refused by name, a body read before its pieces were measured)
    furring_missing: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    of_cols: Dict[Tuple[str, str], List[int]] = defaultdict(lambda: [0, 0])
    marked, held = tracks_by_mark(structure_rows), _held_to_the_marks(proof, structure_rows)
    for pk, fl in sorted(proof["pages"].items(), key=lambda kv: str(kv[0])):
        how, words = held.get(pk) or ("", "")
        if how == "differs":
            # TWO COUNTS OF ONE FLOOR: neither concrete figure is confirmed until a person has looked
            why = f"the two column counts of this floor differ ({words}): no concrete figure is given for it"
            fl = dict(fl, reason=why, sentence=why + ": check")
        rep = fl["rep"]
        rp = rep.get("payload") or {}
        sheet = str(rep.get("sheet_number") or "")
        level = str(rep.get("sheet_title") or "").strip() or sheet
        track = str(rp.get("track") or rp.get("drawing_track") or "filed")
        label = track_label(track, rp.get("drawing_track_label"), sources.get(str(rep.get("file_id") or "")))
        from lib.plan_search import typical_levels as _typical_levels
        typ = tuple(_typical_levels(rep))
        src = _src(sheet, rep.get("file_name"), rep.get("page_number"))
        loc = dict(level=level, sheet=sheet, track=label, source=src, typical=typ)
        mult = len(typ) or 1
        _furring_lines(fl, loc, label, sheet, level, deck_height, lines, refused, furring_missing)
        # `gone`: no number of this floor can be said. A floor whose only fault is outlines nobody could measure has one, "at least"
        least = fl.get("least") if fl["reason"] and (fl["columns"] or fl.get("person_cols")) else None
        gone = fl["reason"] if not least else None
        at_least = f"{AT_LEAST}: {least}" if least else ""
        if fl["reason"]:
            track_missing[label].append((least or f"floor refused: {gone}", sheet))
        elif how == "open":
            track_missing[label].append((words, sheet))
        outside = fl.get("outside") or []
        out_say = ""
        if outside:
            by_sh: Dict[str, int] = defaultdict(int)
            for s in outside:
                by_sh[str(s.get("sheet") or "the structural plan")] += 1
            out_say = "; ".join(f"{sh_} shows {_cp._n(n_, 'column')} outside the drawing's box: not counted"
                                for sh_, n_ in sorted(by_sh.items()))
            at = "; ".join(f"({s['centre'][0]:.0f}, {s['centre'][1]:.0f})" for s in outside[:6]) + \
                ("; ..." if len(outside) > 6 else "")
            refused.append(TLine(trade=CONCRETE, item="Columns outside the drawing", detail=f"{out_say} (at {at})",
                                 basis="Count", qty=None, unit="ea", method=meth,
                                 evidence=f"structural columns registered to this sheet outside every drawing's box",
                                 status=REFUSED, reason=out_say, **loc))
            track_missing[label].append((f"{_cp._n(len(outside), 'structural column')} outside the drawing's box", sheet))
        # NOTHING VANISHES (ruling 2026-12-22): every outline the structural reader skipped that is left out by its size,
        # or lies outside the drawing's box, is named with its size and place
        nc = fl.get("not_counted") or []
        if nc:
            def _nc(e):
                sz = (_cp.size_words(e["size_in"]) if e.get("size_in") else "of unmeasured size")
                where = (f"at ({e['at'][0]:.0f}, {e['at'][1]:.0f}) on the sheet" if e.get("at") is not None
                         else "not placed (its pair records no registration)")
                return f"{e.get('sheet') or 'the structural plan'}: an outline {sz} {where}, {e['for']}"
            # outlines outside the drawing (an engineer's seal, a title block) are named ONCE per sheet, with their places
            # (and strips thinner than any column), with their places
            outs: Dict[tuple, List[Any]] = defaultdict(list)
            parts_nc = []
            for e in sorted(nc, key=lambda e: (str(e.get("sheet")), tuple(e.get("at") or ()))):
                if e["for"] in _cp.NOT_COUNTED_AS_A_COUNT and e.get("at") is not None:
                    outs[(str(e.get("sheet") or "the structural plan"), e["for"])].append(e["at"])
                else:
                    parts_nc.append(_nc(e))
            for (sh_, for_), ats in sorted(outs.items()):
                parts_nc.append(f"{sh_}: {_cp._n(len(ats), 'outline')} {for_}, at " +
                                ", ".join(f"({x:.0f}, {y:.0f})" for x, y in ats))
            said_nc = "; ".join(parts_nc)
            refused.append(TLine(trade=CONCRETE, item=_cp.NOT_COUNTED_ITEM, detail=said_nc, basis="Count", qty=None,
                                 unit="ea", method=meth, evidence="outlines the structural reader skipped",
                                 status=REFUSED, reason=f"not counted: {_cp._n(len(nc), 'outline')} named here", **loc))
        # the bodies the architect paints that are not columns
        pieces: Dict[tuple, Dict[str, Any]] = {}
        for r, why in fl["pieces"]:
            p = r.get("payload") or {}
            a_, b_ = sorted(float(v) for v in p.get("size_in") or (0.0, 0.0))
            pc = pieces.setdefault((_size_word(a_), _size_word(b_), why), {"n": 0, "at": []})
            pc["n"] += 1
            pc["at"].append([round(float(z), 1) for z in (p.get("rect") or [])[:2]])
        for (a_w, b_w, why), pc in sorted(pieces.items()):
            s_ = "s" if pc["n"] != 1 else ""
            at = "; ".join(f"({x:g}, {y:g})" for x, y in pc["at"][:6]) + ("; ..." if len(pc["at"]) > 6 else "")
            refused.append(TLine(trade=CONCRETE, item=f"Concrete piece {a_w} x {b_w}",
                                 detail=f"{pc['n']} concrete piece{s_} {a_w} x {b_w} at {at} on the sheet: {_cp.PIECE}",
                                 basis="Count", qty=None, unit="ea",
                                 method="a concrete body read from the architect's paint that is not a column of the "
                                        "structural plan", evidence=f"{pc['n']} bod{'ies' if pc['n'] != 1 else 'y'}",
                                 status=REFUSED, reason=f"{_cp.PIECE}: {why}", **loc))
        # the contradictions, each its own line for the engineer
        for s in fl["columns"]:
            if s.get("contradiction"):
                refused.append(TLine(trade=CONCRETE, item="Column drawn differently", detail=s["contradiction"],
                                     basis=COLUMN_CONTRADICTION, qty=None, unit="ea", method=meth,
                                     evidence=f"structural {s.get('label') or 'column'} at ({s['centre'][0]:.0f}, "
                                              f"{s['centre'][1]:.0f}) on the sheet", status=REFUSED,
                                     reason=s["contradiction"], **loc))
        for a in fl["architect_only"]:
            refused.append(TLine(trade=CONCRETE, item="Column the structural plan does not show", detail=a["sentence"],
                                 basis=COLUMN_CONTRADICTION, qty=None, unit="ea", method=meth,
                                 evidence="a free-standing concrete body read from the architect's paint", status=REFUSED,
                                 reason=a["sentence"], **loc))
        for a in fl.get("at_skipped") or []:
            refused.append(TLine(trade=CONCRETE, item="Column the structural reader could not measure", detail=a["sentence"],
                                 basis=COLUMN_CONTRADICTION, qty=None, unit="ea", method=meth,
                                 evidence="a concrete body read from the architect's paint, at an outline the structural "
                                          "reader skipped", status=REFUSED, reason=a["sentence"], **loc))
        # outlines the structural reader could not measure that a person said ARE columns: counted, size not measured
        pc = fl.get("person_cols") or []
        if pc:
            k_pc = len(pc)
            at = "; ".join(f"({e['at'][0]:.0f}, {e['at'][1]:.0f})" for e in pc[:6]) + ("; ..." if k_pc > 6 else "")
            said_pc = (f"{k_pc} column{'s' if k_pc != 1 else ''} at {at} on the sheet: an outline the structural reader could "
                       f"not measure, that a person said is a column ({_cq.SIZE_NOT_MEASURED})")
            common_pc = dict(item="Columns, size not measured", method=meth + "; a person answered \"Is this a column?\"",
                             **loc)
            if gone:
                refused.append(TLine(trade=CONCRETE, detail=said_pc, basis="Count", qty=None, unit="ea", evidence=said_pc,
                                     status=REFUSED, reason=fl["sentence"], **common_pc))
            else:
                of_cols[(label, common_pc["item"])][1] += k_pc * mult
                lines.append(TLine(trade=CONCRETE, detail=said_pc, basis="Count", qty=float(k_pc), unit="ea",
                                   evidence=said_pc, status=VERIFIED, note="; ".join(x for x in (at_least, "a person confirmed; size not measured") if x),
                                   **common_pc))
                why_pc = (f"{_cq.SIZE_NOT_MEASURED}: the structural reader could not measure the outline - measure it on "
                          f"the structural drawing")
                for trade, basis, unit in ((CONCRETE, "Around (LF, formwork length)", "LF"),
                                           (CONCRETE, "Formwork SF (around x height)", "SF"),
                                           (SHEETROCK, "Faces left exposed (LF)", "LF")):
                    refused.append(TLine(trade=trade, detail=said_pc, basis=basis, qty=None, unit=unit, evidence=said_pc,
                                         status=REFUSED, reason=why_pc, **common_pc))
        groups: Dict[str, Dict[str, Any]] = {}
        for s in fl["columns"]:
            g = groups.setdefault(_cp.shaped(s["size_in"], s.get("shape")), {"cols": [], "a": s["size_in"],
                                                                             "shape": s.get("shape") or ""})
            g["cols"].append(s)
        # THE STRUCTURE TRADE COUNTS THE SAME ENTITIES (ruling 2026-12-22): its column count of this floor is this one, and
        # a floor refused here is refused there
        k_ent = len(fl["columns"]) + len(fl.get("person_cols") or [])
        # ... unless the set's column schedule was read: the count by its marks is then the Structure trade's (column_lines)
        if fl["has_plan"] and (k_ent or gone) and track not in marked:
            ssh_ = "/".join(fl.get("structural_sheets") or []) or "the structural plan"
            said_s = (f"{_cp._n(k_ent, 'column')} on {ssh_}, registered to {sheet}: the same columns as the Concrete trade's "
                      f"count of this floor")
            if gone:
                refused.append(TLine(trade=STRUCTURE, item="Columns", detail=fl["sentence"], basis="Count", qty=None,
                                     unit="ea", method=meth, evidence=fl["sentence"], status=REFUSED,
                                     reason=fl["sentence"], **loc))
            else:
                lines.append(TLine(trade=STRUCTURE, item="Columns", detail=said_s, basis="Count", qty=float(k_ent),
                                   unit="ea", method=meth, evidence=fl["sentence"], status=VERIFIED, note=at_least, **loc))
        if not groups:
            if gone:
                refused.append(TLine(trade=CONCRETE, item="Columns", detail=fl["sentence"], basis="Count", qty=None,
                                     unit="ea", method=meth, evidence=fl["sentence"], status=REFUSED, reason=fl["sentence"],
                                     **loc))
            continue
        for sz, g in sorted(groups.items()):
            cols = g["cols"]
            M = len(cols)
            matched = [s for s in cols if s["match"] is not None]
            N = len(matched)
            a_w, b_w = (_size_word(v) for v in sorted(g["a"]))
            rnd = g["shape"] == _cp.SHAPE_ROUND
            size_said = f"{b_w} round" if rnd else f"{a_w} x {b_w}{' ' + g['shape'] if g['shape'] else ''}"
            item = f"Columns {size_said} concrete"
            per_ft = sum(s["perimeter_in"] for s in cols) / 12.0

            def _paint(s):                       # the matched body and any part of it (an L painted as two bodies)
                return [s["match"]] + list(s.get("part_bodies") or [])
            exp_ft = sum(float((b.get("payload") or {}).get("exposed_in") or 0.0) for s in matched for b in _paint(s)) / 12.0
            wrap_ft = sum(float((b.get("payload") or {}).get("wrapped_in") or 0.0) for s in matched for b in _paint(s)) / 12.0
            s_ = "s" if M != 1 else ""
            of = f" for {N} of {M} columns" if N < M else ""
            said = f"{M} column{s_} {size_said}, {_r2(per_ft):g} ft around"
            if N and rnd:
                said += "; the faces of a round column are not measured"
            elif N:
                said += (f", {_r2(exp_ft):g} ft of faces left exposed{of}" +
                         (f", {_r2(wrap_ft):g} ft of them wrapped in board on the drawing" if wrap_ft > 0 else f"; {WRAP_NOT_SHOWN}"))
            else:
                said += f"; faces left exposed for 0 of {M} columns"
            sheets = sorted({str(s.get("sheet")) for s in cols if s.get("sheet")})
            by_mass = sum(1 for s in matched if s.get("by_mass"))
            ev = (f"{fl['sentence']}; {M} of them {size_said} on {'/'.join(sheets) or 'the structural plan'}, "
                  f"{N} matched to the architect's paint" +
                  (f" ({by_mass} matched through the concrete mass: part of the column painted as one with a concrete "
                   f"wall, its faces there buried)" if by_mass else ""))
            common = dict(item=item, method=meth, **loc)
            if gone:
                refused.append(TLine(trade=CONCRETE, detail=said, basis="Count", qty=None, unit="ea", evidence=ev,
                                     status=REFUSED, reason=fl["sentence"], **common))
                continue
            of_cols[(label, item)][0] += N * mult
            of_cols[(label, item)][1] += M * mult
            lines.append(TLine(trade=CONCRETE, detail=said, basis="Count", qty=float(M), unit="ea", evidence=ev,
                               status=VERIFIED, note="; ".join(x for x in (at_least, (out_say + "; not counted here: check") if out_say else "") if x),
                               **common))
            lines.append(TLine(trade=CONCRETE, detail=said, basis="Around (LF, formwork length)", qty=_r2(per_ft), unit="LF",
                               evidence=ev, status=VERIFIED, **common))
            if N and rnd:
                # A ROUND COLUMN'S FACES: what of its arc is left exposed or wrapped is not measured from the paint (the
                # face pieces are read along straight faces only): refused by name, never a straight-face number
                for basis_ in ("Faces left exposed (LF)",):
                    refused.append(TLine(trade=SHEETROCK, detail=said, basis=basis_, qty=None, unit="LF", evidence=ev,
                                         status=REFUSED, reason=ROUND_FACES_NOT_PROVEN, **common))
                wrap_ft = 0.0
            elif N:
                note = (f"board shown on {_r2(wrap_ft):g} ft of these faces" if wrap_ft > 0 else WRAP_NOT_SHOWN)
                k_strip = sum(int((s["match"].get("payload") or {}).get("face_strips") or 0) for s in matched)
                if k_strip:
                    # (their length is printed beside their count: out of the quantities, never out of sight)
                    unmeasured = sum(1 for s in matched if (s["match"].get("payload") or {}).get("face_strips")
                                     and (s["match"].get("payload") or {}).get("face_pieces") is None)
                    strip_in = sum(float(fp_.get("length_in") or 0.0) for s in matched
                                   for fp_ in (s["match"].get("payload") or {}).get("face_pieces") or []
                                   if fp_.get("outcome") == _ink.FACE_SHORT)
                    how_long = (f"length not measured on {unmeasured} column{'s' if unmeasured != 1 else ''}" if unmeasured
                                else f"{_r2(strip_in):g} in in all")
                    note += (f"; {k_strip} short piece{'s' if k_strip != 1 else ''} ({how_long}) on faces not read as "
                             f"board (thinner than {_cp.BOARD_MIN_WORDS}: a frame's edge or a shim, neither wrap nor wall)")
                k_fr = sum(int((s["match"].get("payload") or {}).get("face_framed") or 0) for s in matched)
                if k_fr:
                    note += (f"; {k_fr} framed piece{'s' if k_fr != 1 else ''} on faces (not board: thicker than "
                             f"{_cp.BOARD_MAX_WORDS}; that face length is covered, not exposed; each is furring or a "
                             f"wall's, stated on its own line)")
                lines.append(TLine(trade=SHEETROCK, detail=said, basis="Faces left exposed (LF)", qty=_r2(exp_ft), unit="LF",
                                   evidence=ev, status=VERIFIED, note=(f"for {N} of {M} columns; " + note) if N < M else note,
                                   **common))
            if N < M:
                whys = []
                for s in cols:
                    if s["match"] is None and s["contradiction"] not in whys:
                        whys.append(s["contradiction"])
                k = M - N
                refused.append(TLine(trade=SHEETROCK, detail=said, basis="Faces left exposed (LF)", qty=None, unit="LF",
                                     evidence=f"{k} column{'s' if k != 1 else ''} with no matching body on the architect's "
                                              f"drawing: faces and wrap need its geometry", status=REFUSED,
                                     reason=" | ".join(whys), **common))
            h = _deck_pick(deck_height, level)
            sf = [(CONCRETE, "Formwork SF (around x height)", per_ft, "around (structural)")]
            if wrap_ft > 0:
                sf.append((SHEETROCK, "Wrap SF (faces shown wrapped x height)", wrap_ft, "wrapped faces" + of))
            for trade, basis, ft, what in sf:
                if h is None:
                    refused.append(TLine(trade=trade, detail=said, basis=basis, qty=None, unit="SF",
                                         evidence=ev, status=REFUSED, reason=COLUMN_SF_REFUSED,
                                         **{**common, "method": "not made: no deck height picked for this floor"}))
                    continue
                h_ft = h["inches"] / 12.0
                qty = _r2(ft * h_ft)
                lines.append(TLine(trade=trade, detail=f"{_r2(ft):g} LF {what} x {h['text']} ({_r2(h_ft):g} ft) = {qty:g} SF",
                                   basis=basis, qty=qty, unit="SF", evidence=f"{h['provenance']}; {ev}", status=VERIFIED,
                                   note=h["provenance"],
                                   **{**common, "method": f"column {what} x the deck height a person picked from the "
                                                          f"drawings' options"}))
    totals = []
    by: Dict[Tuple[str, str, str, str], List[TLine]] = defaultdict(list)
    for ln in lines:
        by[(ln.trade, ln.track, ln.item, ln.basis)].append(ln)
    for (trade, track, item, basis), ls in sorted(by.items()):
        miss = []
        if item in (FURRING_ITEM, UNPROVEN_BESIDE_ITEM):
            if furring_missing.get(track):
                miss.append("not in it: " + _group_missing(furring_missing[track]))
            totals.append(Total(trade, item, basis, track, _r2(sum((l.qty or 0) * (len(l.typical) or 1) for l in ls)),
                                ls[0].unit, len(ls), "; ".join(miss)))
            continue
        n_, m_ = of_cols.get((track, item), (0, 0))
        if basis in ("Faces left exposed (LF)", "Wrap SF (faces shown wrapped x height)") and n_ < m_:
            miss.append(f"for {n_} of {m_} columns: the faces of the {m_ - n_} the architect's drawing does not match "
                        f"are not in it")
        if track_missing.get(track):
            miss.append("not in it (column floors this figure cannot say): " + _group_missing(track_missing[track]))
        totals.append(Total(trade, item, basis, track, _r2(sum((l.qty or 0) * (len(l.typical) or 1) for l in ls)),
                            ls[0].unit, len(ls), "; ".join(miss)))
    return Result(lines, refused, totals, [])


def build(*, wall_rows: Sequence[dict] = (), opening_rows: Sequence[dict] = (),
          stack_rows: Sequence[dict] = (), structure_rows: Sequence[dict] = (),
          sources: Optional[Dict[str, dict]] = None, height: Optional[dict] = None,
          level_table_in: Sequence[float] = (), schedules: Sequence[dict] = (),
          deck_height: Optional[dict] = None, column_answers: Optional[Dict[str, dict]] = None,
          project_id: Any = "", layer_answers: Optional[Dict[str, dict]] = None,
          wall_result: Optional[dict] = None) -> Result:
    sources = dict(sources or {})
    parts = []
    proof = None
    if wall_rows:
        from lib import plan_column_proof as _cp
        proof = _cp.decide(wall_rows, structure_rows, column_answers, project_id=project_id)
        # the wall lines read the rows as THE wall result says (lib.plan_wall_confirm): a person's yes counts here too.
        # The column proof reads the stored rows: a confirmation is not a drawing.
        walls_read = wall_rows
        if wall_result:
            from lib import plan_wall_confirm as _wc
            walls_read = _wc.takeoff_rows(wall_rows, wall_result)
        parts.append(wall_lines(walls_read, opening_rows, sources, height, level_table_in,
                                opening_sizes(schedules), deck_height, layer_answers=layer_answers, wall_result=wall_result))
        if wall_result:
            wall_rows = _wc.stamp_floors(wall_rows, wall_result)
        parts.append(proven_column_lines(wall_rows, sources, deck_height, structure_rows, column_answers, project_id, proof=proof))
    if stack_rows:
        parts.append(stack_lines(stack_rows, sources))
    if structure_rows:
        parts.append(structure_lines(structure_rows, sources, covered=(proof or {}).get("covered")))
    return Result([l for p in parts for l in p.lines], [l for p in parts for l in p.refused],
                  [t for p in parts for t in p.totals], [o for p in parts for o in p.openings])


def file_ids(*row_sets: Iterable[dict]) -> List[str]:
    """The files these rows cite, for plan_sources.source_of."""
    ids = []
    for rows in row_sets:
        for r in rows or []:
            ids.append(r.get("file_id"))
            for k in ("a_sheet", "s_sheet"):
                if isinstance(r.get(k), dict):
                    ids.append(r[k].get("file_id"))
    return [i for i in dict.fromkeys(ids) if i]
