"""One status for every floor that has pipes, sleeves or openings to check.

The list of floors starts from what there is to check (the plumbing rows, the sleeve sheets and the plumbing plans' printed
titles), never from what the check happened to find, so a step that fails for a floor cannot make the floor disappear: the floor
is still named, with the reason. A floor's line says what WAS checked and names its own gaps on the same line; what is never
checked on any floor is said once (`never_checked`). Three statuses: full (no gap of its own), partial, NOT CHECKED.

A floor is checked only by a FINISHED comparison: at least one pipe, sleeve or opening read and placed, and at least one piece of the structure read
and placed, on the same plan. A sheet that was laid on the plan and gave nothing is named with that reason; it never makes its floor "compared"."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib import plan_align
from lib.plan_parts import whose_words
from lib.plan_sheet_pieces import told
from lib.plan_text import SHEET_LEAD
from lib import plan_clash as C
from lib import plan_floor_order as FO
from lib import plan_sheet_kind as K

FULL, PARTIAL, NOT_CHECKED = "full", "partial", "not_checked"

NO_PLAN = "no structural plan for this floor"
NOT_READ = "the structural plan could not be read"
NOT_LINED_S = "the structural plan could not be lined up with the architect's plan"
NOT_LINED_P = "the plumbing plan could not be lined up with the architect's plan"
NO_PIPES = "the plumbing plan could not be read"
NONE_READ = "no pipe could be read on "                      # + the sheet's number: an empty reading is no reading
NOTHING_READ = "nothing was read on this floor's plumbing and sleeve drawings that could be compared"
NOT_MEMBERS = ("slab_opening",)                              # drawn on the structural plan, and no piece of the structure


def _plain_no(r: dict) -> str:
    return re.sub(r"\.00$", "", str(r.get("plumbing_sheet") or "")) or "the plumbing plan"


def _sheet_no(ref: Optional[dict]) -> str:
    return str((ref or {}).get("sheet_number") or "").replace(".00", "") or "the structural sheet"


def _floor_of(level: Any) -> str:
    s = str(level or "")
    return s[6:] if s.startswith("FLOOR_") and s[6:].isdigit() else s.lower()


def _level(floor: str) -> str:
    return f"FLOOR_{floor}" if floor.isdigit() else floor.upper()


def _words(floor: str) -> str:
    if floor.isdigit():
        return f"Floor {floor}"
    m = re.fullmatch(r"level_0*(\d+)", floor)
    return f"Level {m.group(1)}" if m else floor.replace("_", " ").capitalize()


#: coverage lines that are true of every floor of every project: said once, never on a floor
NEVER_LINES = ("ducts and sprinklers are not checked", "rebar is not read", "beam depth and pipe height are not drawn",
               "pipe heights are not drawn")
_GAPS = (("no beam is placed on this plan", "Pipes through beams not checked: no beam is placed on this plan"),
         ("no design riser is placed", "Risers not checked: none is placed on this plan"),
         ("no sleeve sheet is placed", "Sleeves not checked: no sleeve sheet is placed for this floor"),
         ("no horizontal pipe is placed", "Pipe runs not checked: none is placed on this plan"),
         ("no sideways pipe could be read", "Sideways pipes not checked: none could be read on this floor's plumbing plan"),
         ("ceiling pipes hang under", "Ceiling pipes not checked against the beams above"),
         ("printed beam and wall marks were not cross-checked", "Beam and wall marks not cross-checked"))


#: on a floor with steel beams, posts or bearing walls until the check that compares them says it did (steel_done)
STEEL_LEFT = "pipes that go up through the floors not checked against the steel beams, posts and bearing walls"
STEEL_DONE = "and pipes that go up through the floors against the steel beams, posts and bearing walls"
LINE_UP_1 = "the {} drawing's line-up on the plan is not independently confirmed"
SHEET_NOT_USED = "sleeves not checked: the sleeve drawing for this floor could not be used"


def is_steel_member(r: dict) -> bool:
    return r.get("element") in ("beam", "header", "post", "bearing_wall") and (r.get("attrs") or {}).get("material") != "concrete"


def _full_text(r: dict, bits: Sequence[str]) -> str:
    return " ".join([f"{_words(str(r['floor']))}: {r['done']}."] + [_sentence(s) for s in bits])


def steel_done(floors: Sequence[dict], lines: Sequence[dict]) -> None:
    """The floors where the upright pipes WERE compared with the steel beams, posts and bearing walls (lib.plan_clash_steel's line names them)
    lose that gap. A check that failed or did not run leaves it."""
    done = {(r.get("track"), str(f)) for r in lines if r.get("record_type") == "clash_line" and r.get("state") == "compared"
            and r.get("kind") == "steel_members" for f in r.get("floors") or []}
    gap = _sentence(STEEL_LEFT)[:-1]
    for r in floors:
        if (r.get("track"), str(r.get("floor"))) not in done or gap not in (r.get("gaps") or []) or r.get("status") == NOT_CHECKED:
            continue
        r["gaps"] = [g for g in r["gaps"] if g != gap]
        r["reasons"] = [x for x in r.get("reasons") or [] if x != STEEL_LEFT]
        r["done"] = f"{r.get('done')} {STEEL_DONE}"
        r["status"] = PARTIAL if r["gaps"] else FULL
        r["text"] = _full_text(r, r["gaps"])


def _of_sheet(gap: str, sheets: Iterable[str]) -> bool:
    low = str(gap).lower()
    return low.startswith(NONE_READ) and low[len(NONE_READ):] in {str(s).lower() for s in sheets}


def symbols_done(floors: Sequence[dict], lines: Sequence[dict]) -> None:
    """The pipes and drains WITHOUT a round tag that were read and compared with the concrete of a floor (`read_on` of lib.plan_clash_symbols' line:
    {floor: [sheets]}): that floor was compared for them, and its plumbing plan was not empty."""
    on: Dict[Tuple[Any, str], List[str]] = {}
    for l in lines:
        if l.get("record_type") == "clash_line" and l.get("state") == "compared":
            for f, sheets in (l.get("read_on") or {}).items():
                on.setdefault((l.get("track"), str(f)), []).extend(sheets)
    for r in floors:
        sheets = on.get((r.get("track"), str(r.get("floor"))))
        if not sheets:
            continue
        r["reasons"] = [x for x in r.get("reasons") or [] if not _of_sheet(x, sheets)]
        if r.get("status") == NOT_CHECKED:
            if r["reasons"] or not r.get("members"):         # (reasons left: something else than an unread plumbing plan stopped it)
                r["reasons"] = r["reasons"] or [NO_PLAN]
                r["text"] = _not_checked_text(str(r["floor"]), r["reasons"])
                continue
            r.update(done=f"pipes and drains without a round tag compared with {_join(r['members'])}", unconfirmed=True, status=PARTIAL,
                     gaps=[_sentence(LINE_UP_1.format("plumbing"))[:-1]] + list(r.get("gaps") or []))
        r["gaps"] = [g for g in r.get("gaps") or [] if not _of_sheet(g, sheets)]
        r["status"] = PARTIAL if r["gaps"] else FULL
        r["text"] = _full_text(r, r["gaps"])


#: what these lines are about: the pipes against the structure. A floor whose line says less may still have places on the list from another comparison
THE_CHECK = "Pipes compared with columns and walls"
#: a floor of which only the sleeve drawing was compared
HOLES_ONLY = "Only the pipe holes (sleeves) compared with columns and walls, not the pipes"
NOT_SAID = "pipes NOT CHECKED against columns and walls."


def _not_checked_text(floor: str, reasons: Sequence[str]) -> str:
    return f"{_words(floor)}: {NOT_SAID} " + "; ".join(r[0].upper() + r[1:] for r in reasons) + "."


def is_never_line(line: str) -> bool:
    return str(line).startswith(NEVER_LINES)


def never_words(*, concrete: bool, sleeves: bool) -> str:
    ducts = "ducts (other than openings on the sleeve drawing)" if sleeves else "ducts"
    return f"{ducts}, sprinklers, {'rebar, ' if concrete else ''}pipe heights"


def never_checked(*, concrete: bool, sleeves: bool) -> str:
    return f"Not part of this check: {never_words(concrete=concrete, sleeves=sleeves)}."


def _label(floors: Sequence[str]) -> str:
    w = C.floors_words(floors)
    w = w[4:] if w.startswith("the ") else w
    return w[:1].upper() + w[1:]


def summarise(rows: Sequence[dict], never: str) -> Dict[str, Any]:
    """ONE track's floor rows as the screen says them: {"line", "groups": [{"status", "text"}]}. A gap every compared floor
    shares is said once, in the line; a floor with any other gap is "in part"; floors that read the same are one group."""
    compared = [r for r in rows if r.get("status") != NOT_CHECKED]
    shared = [g for g in (compared[0].get("gaps") or [] if len(compared) > 1 else [])
              if all(g in (r.get("gaps") or []) for r in compared[1:])]
    own = lambda r: [g for g in r.get("gaps") or [] if g not in shared]
    parts = []
    holes = [r for r in compared if re.match(r"(?:sleeves|openings)\b", str(r.get("done")))]
    compared = [r for r in compared if r not in holes]
    sure = [r for r in compared if not r.get("unconfirmed")]
    for head, pick in ((THE_CHECK, [r for r in sure if not own(r)]), (f"{THE_CHECK} in part", [r for r in sure if own(r)]),
                       (f"{THE_CHECK}, line-up not independently confirmed", [r for r in compared if r.get("unconfirmed")]),
                       (HOLES_ONLY, holes)):
        if pick:
            parts.append(f"{head}: {C.floors_words([r['floor'] for r in pick])}.")
    missed = [r["floor"] for r in rows if r.get("status") == NOT_CHECKED]
    if missed:
        parts.append(f"Pipes not compared with columns and walls: {C.floors_words(missed)}.")
    parts.append(f"Not part of this check: {never}.")
    if shared:
        parts.append("On every floor: " + " ".join(g[:1].lower() + g[1:] + "."
                                                   for g in shared))
    groups: Dict[Tuple, List[str]] = {}
    for r in rows:
        if r.get("status") == NOT_CHECKED:
            key = (NOT_CHECKED, NOT_SAID, tuple(r.get("reasons") or []))
        else:
            key = (PARTIAL if own(r) else FULL, f"{r.get('done')}.", tuple(own(r)))
        groups.setdefault(key, []).append(r["floor"])
    return {"line": " ".join(parts),
            "groups": [{"status": status, "text": " ".join([f"{_label(floors)}: {done}"] + [_sentence(s) for s in bits])}
                       for (status, done, bits), floors in groups.items()]}


def _join(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _sentence(s: str) -> str:
    s = s.strip().rstrip(".")
    return s[:1].upper() + s[1:] + "."


def _gaps(covs: Sequence[dict], areas: int, hatched: int) -> List[str]:
    """The floor's own "not checked" lines, short. A line this does not know is kept as it is."""
    out: List[str] = []
    for line in (l for c in covs for l in c.get("not_checked") or []):
        if is_never_line(line):
            continue
        short = next((w for k, w in _GAPS if k in line), None)
        if short is None:
            short = re.sub("^" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?: ", "", line).replace(", not checked", " not checked")
            if hatched and short.endswith("was not checked as concrete") or areas and "could not be read" in short:
                continue                                  # already counted on the line
        out.append(short)
    return list(dict.fromkeys(out))


def _what_was_checked(covs: Sequence[dict], sleeves: int, placed: Sequence[dict]) -> str:
    if not covs:
        return "pipes checked against the structural walls and frames" if placed else ""
    counts = [c.get("counts") or {} for c in covs]
    total = lambda k: sum(n.get(k, 0) or 0 for n in counts)
    runs = any(str(l).startswith("horizontal pipe runs") for c in covs for l in c.get("checked") or [])
    old = not any("openings" in n for n in counts)              # a row from before the two were counted apart
    things = (["pipes"] if total("risers") or runs else []) + (["sleeves"] if total("sleeves") else []) \
        + (["openings"] if total("openings") or (old and total("sleeves")) else [])
    against = [w for k, w in (("columns", "columns"), ("shear_walls", "walls"), ("beams", "beams")) if total(k)]
    if not things or not against:
        return ""                                          # an empty list on one side is no comparison: the floor is not checked
    return f"{_join(things)} checked against {_join(against)}"


def _lands_in_sleeves(inconsistencies: Sequence[dict], track: Any, floor: str) -> bool:
    """The second proof a pipe drawing and a sleeve drawing give each other: each was lined up on the plan on its own, and the drawn pipes
    then stand ON holes of their own kind, each on its own hole, in greater number than at any other shift of the two drawings
    (plan_clash_match.line_up). That a pipe has some hole within a foot is no proof: among many holes it would, wherever it was laid."""
    return any(d.get("difference") == "summary" and d.get("track") == track and str(d.get("floor")) == floor
               and (d.get("line_up") or {}).get("proven") for d in inconsistencies or ())


def floor_statuses(*, structure: Sequence[dict], plumbing: Sequence[dict], sleeves: Sequence[dict],
                   sleeve_sheets: Sequence[dict], pages: Sequence[dict], coverage: Sequence[dict],
                   not_checked: Sequence[dict], reads: Sequence[dict], pair_refusals: Sequence[dict],
                   page_tracks: Optional[Dict[str, Any]] = None, inconsistencies: Sequence[dict] = ()) -> List[dict]:
    """[{"record_type": "clash_floor", track, floor, level, status, count, reasons, text}], one per (track, floor)."""
    idx = C._index_by_page(pages)

    def floors_of_ref(ref: Optional[dict]) -> List[str]:
        ref = ref or {}
        title = ref.get("sheet_title") or (idx.get(str(ref.get("page_id"))) or {}).get("sheet_title")
        return K.floor_keys(title)

    pipes: Dict[Tuple[Any, str], List[dict]] = {}
    for r in plumbing:
        if r.get("record_type") not in ("pipe_segments", "stack") or r.get("level") == C.BELOW_SLAB_LEVEL \
                or C._below_slab_text(r.get("placement_refused"), r.get("reason")):
            continue
        fls = floors_of_ref(r.get("a_sheet")) or floors_of_ref({"page_id": r.get("plumbing_page_id")})
        for fl in fls:
            pipes.setdefault((r.get("track"), fl), []).append(r)
    census: Set[Tuple[Any, str]] = set(pipes)
    for r in sleeves:
        census.add((r.get("track"), str(r.get("floor"))))
    for r in sleeve_sheets:
        if r.get("floor"):
            census.add((r.get("track"), str(r.get("floor"))))
    # a plumbing plan whose pipes were never read still names its floor
    tracks = sorted({t for t, _f in census} | {r.get("track") for r in structure} | {r.get("track") for r in reads}, key=str)
    for p in pages:
        if not K.is_discipline(p, "P"):
            continue
        t = (page_tracks or {}).get(str(p.get("page_id")), p.get("track"))
        for fl in K.floor_keys(p.get("sheet_title")):
            if t is not None:
                census.add((t, fl))
            elif not any(f == fl for _t, f in census):
                census.add((tracks[0] if len(tracks) == 1 else None, fl))

    out: List[dict] = []
    for track, floor in sorted(census, key=lambda k: (str(k[0]), FO.rank(k[1]), k[1])):
        level = _level(floor)
        prows = pipes.get((track, floor), [])
        srows = [r for r in sleeves if r.get("track") == track and str(r.get("floor")) == floor]
        covs = [c for c in coverage if c.get("track") == track and c.get("level") == level]
        mine_reads = [r for r in reads if r.get("track") == track and level in (r.get("levels") or [])]
        placed_struct = [r for r in structure if r.get("track") == track and r.get("polygon_a") and r.get("element") not in NOT_MEMBERS
                         and (r.get("level") == level or floor in floors_of_ref(r.get("a_sheet")) and r.get("level") is None)]
        counts = [c.get("counts") or {} for c in covs]
        compared = any(n.get("columns", 0) + n.get("shear_walls", 0) + n.get("beams", 0) for n in counts) if covs \
            else bool(placed_struct)
        refused = [n for n in not_checked if n.get("track") in (track, None)
                   and str(n.get("what", "")).split(" ")[0] in ("structure", "plan", "plumbing", "pipes", "sleeve", "stack", "structural")
                   and floor in floors_of_ref(n.get("a_sheet"))]
        placed_p = [r for r in prows if r.get("segments") is not None or r.get("curves") is not None or r.get("footprint_arch")]
        placed_sl = [r for r in srows if r.get("footprint_arch")]
        if any(str(n.get("what", "")).startswith("plumbing pair") for n in refused):
            placed_p = []
        # AN EMPTY READING IS NO READING: a sheet laid on the plan with no pipe read on it was not compared with anything
        read_p = [r for r in placed_p if r.get("footprint_arch") or r.get("segments") or r.get("curves") or r.get("runs")]
        none_read = [NONE_READ + s for s in sorted({_plain_no(r) for r in placed_p} - {_plain_no(r) for r in read_p})]
        areas = sum(len([a for a in (r.get("areas") or []) if not (a.get("round") or a.get("style") or a.get("ink"))])
                    + len(r.get("untied_marks") or []) for r in mine_reads)
        spots = sum(int(n.get("places") or 1) for n in not_checked if n.get("ink_place")
                    and n.get("track") == track and floor in [str(v) for v in (n.get("floors") or [])])
        hatched = len({a["style"] for r in mine_reads for a in (r.get("areas") or []) if a.get("style")})

        why_s: List[str] = []                       # what is missing on the concrete side
        for r in mine_reads:
            no = _sheet_no(r.get("s_sheet"))
            if r.get("unreadable"):
                why_s.append(f"{no} {r['unreadable']}")
            elif not (r.get("registration") or {}).get("usable", True):
                not_of_it = whose_words(r["registration"].get("refused") or r["registration"].get("verdict"))     # as the reading says it, as a row keeps it
                why_s.append(f"{no} is not compared: {not_of_it}" if not_of_it else f"{no} could not be lined up with the architect's plan")
            elif r.get("elements") == 0:
                why_s.append(f"{no} could not be read")
        if not compared and not why_s:
            if any(str(n.get("what", "")).startswith(("structure pair", "structure rows")) for n in refused):
                why_s.append(NOT_LINED_S)
            elif any(floor in K.floor_keys((idx.get(str(p.get("page_id"))) or p).get("sheet_title"))
                     for p in pages if K.is_discipline(p, "S")):
                why_s.append(NOT_READ)
            else:
                why_s.append(NO_PLAN)
            for r in pair_refusals:
                if r.get("sheet") and r.get("track") == track and any(floor in K.floor_keys(p.get("sheet_title")) for p in pages
                                                  if str(p.get("sheet_number")) == str(r.get("sheet"))):
                    why_s = [f"{str(r.get('sheet')).replace('.00', '')} is not paired with the architect's plan"]
        why_p: List[str] = []                       # what is missing on the pipe side
        if not placed_p and not placed_sl:
            why_p.append(NOT_LINED_P if prows or srows else NO_PIPES)
        elif len(placed_p) < len([r for r in prows]) and not placed_p:
            why_p.append(NOT_LINED_P)
        # the refusal's own cause, where the gate gave one: a title that could not be read is not a failed line-up
        several = sorted({told(r.get("placement_refused")) for r in prows if r.get("drawn_apart") and told(r.get("placement_refused"))})
        if several and NOT_LINED_P in why_p:
            why_p = [w for w in why_p if w != NOT_LINED_P] + several
        for side, why_, lined in (("plumbing", why_p, NOT_LINED_P), ("structure", why_s, NOT_LINED_S)):
            untitled = sorted({str(n.get("label") or "the plan").split(" ")[0] for n in refused
                               if str(n.get("what", "")).startswith(side + " pair")
                               and "title cannot be read" in str(n.get("reason"))})
            if untitled and lined in why_:
                why_[why_.index(lined)] = "the title of " + ", ".join(untitled) + " could not be read"
        if (placed_p or placed_sl) and compared and not why_p and not _what_was_checked(covs, len(placed_sl), read_p):
            why_p += none_read or [NOTHING_READ]
        extra: List[str] = [w for w in none_read if w not in why_p]
        unplaced = sorted({str(r.get("plumbing_sheet")) for r in prows if r not in placed_p and r.get("plumbing_sheet")})
        if unplaced and (placed_p or placed_sl):
            extra.append("some pipes on " + ", ".join(unplaced) + " are not placed on the plan")
        if any(r.get("track") == track and str(r.get("floor")) == floor and r.get("status") != "read" for r in sleeve_sheets):
            extra.append(SHEET_NOT_USED)
        if not covs and compared and not why_p:
            steel = not any((r.get("attrs") or {}).get("material") == "concrete" for r in placed_struct)
            if not steel:
                why_s.append("this floor's plan could not be checked (no floor or scale read from it)")
                compared = False

        if not covs and any(is_steel_member(r) for r in placed_struct):
            extra.append(STEEL_LEFT)
        done, bits = None, []
        if not compared or why_p:
            status = NOT_CHECKED
            reasons = list(dict.fromkeys((why_s if not compared else []) + why_p))
            text = _not_checked_text(floor, reasons)
        else:
            reasons = list(dict.fromkeys(why_s + extra))
            bits = ([f"{areas} concrete area{'s' if areas != 1 else ''} or members not read"] if areas else []) \
                + ([f"{hatched} hatching{'s' if hatched != 1 else ''} not checked"] if hatched else []) \
                + ([f"{spots} place{'s' if spots != 1 else ''} to check on site: a pipe or sleeve goes through an area the app cannot name"]
                   if spots else []) \
                + reasons \
                + [g for g in _gaps(covs, areas, hatched)
                   if not (SHEET_NOT_USED in reasons and g.startswith("Sleeves not checked: no sleeve sheet"))]
            status = PARTIAL if bits else FULL
            done = _what_was_checked(covs, len(placed_sl), read_p)
            text = " ".join([f"{_words(floor)}: {done}."] + [_sentence(s) for s in bits])
        # IS THE PIPE OR SLEEVE DRAWING PROVEN TO SIT WHERE IT WAS PUT? The line-up of one sheet on another is a shift
        # found from shared corners, which two different drawings can share by chance. Without a second proof the floor
        # is compared, never "checked". The proof is a second reading of the two drawings (plan_align), or the pipes that
        # land in their holes.
        unproven = lambda rows: any(plan_align.not_proven(r.get("registration")) for r in rows)
        sides = []
        if status != NOT_CHECKED and not _lands_in_sleeves(inconsistencies, track, floor):
            sides = (["plumbing"] if read_p and unproven(read_p) else []) + (["sleeve"] if placed_sl and unproven(placed_sl) else [])
        if sides:
            said = (LINE_UP_1.format(sides[0]) if len(sides) == 1 else
                    "the line-up of the plumbing and sleeve drawings on the plan is not independently confirmed")
            done = (done or "").replace("checked against", "compared with")
            bits = [said] + bits
            status = PARTIAL
            text = " ".join([f"{_words(floor)}: {done}."] + [_sentence(s) for s in bits])
        members = [w for w, k in (("columns", "columns"), ("walls", "shear_walls"), ("beams", "beams")) if any(n.get(k) for n in counts)]
        out.append({"record_type": "clash_floor", "members": members, "emit_version": C.EMIT_VERSION, "track": track, "floor": floor, "level": level,
                    "unconfirmed": bool(sides), "status": status, "count": areas, "reasons": reasons, "text": text,
                    "done": done, "gaps": [_sentence(b)[:-1] for b in bits]})
    return out
