"""ASK A PERSON WHAT THE DRAWING READ CANNOT SETTLE (operator, 2026-12-17).

    "why for any uncertainty wont ask to have clear confident answers for human
    in the loop? few questions that really cant get by himself...."

WHAT IS ASKED. Only a refusal a person can settle by LOOKING at the drawing:
the pass refuses a tag on a floor when the text layer prints it more often
than a tag symbol was read for (set health `tag_count_refused`: "D36 on
A-102.00: 9 tag symbols read, 14 printed"). The pass knows how many it could
not read; this module finds WHERE (the text layer's words with no symbol round
them: lib.plan_tag_symbols.unseated_labels) and asks, for each place, one
yes/no question over a crop of that exact spot: "Is this a D36 door?"

NEVER ASKED
  * what the app proved: a floor the pass counted is not a question;
  * a refusal whose live re-read does not reproduce the pass's own numbers (the
    group is `unmatched`: the places cannot be told from what the pass refused,
    so nothing is asked and the refusal stands);
  * anything that needs more than reading the drawing.

THE ANSWER. yes - a tag of that type is printed here and counts; no - the
printed word is not that tag (a note, a dimension, another thing); not sure -
the spot stays refused and the floor stays refused. A floor's count becomes a
figure only when EVERY spot of that tag on that sheet is answered yes or no:
the app's own symbol reads (the ones the pass dropped because the sheet was
short) plus the yes answers. Each answer keeps who gave it, their role, and the
date. The figure is NEVER presented as the app's own reading:

    "counted by <name>, <role>, <date>: confirmed by a person from the drawing"

KEPT PER PAGE HASH AND SPOT. A group is keyed by the project, the drawing set,
the sheet, the tag and the PAGE HASH (the file's content hash and the page
number). A re-read of unchanged drawings keeps the answers; a changed drawing
has a new hash, the old group is voided (kept, never applied) and the spots are
asked again.

WHERE IT ENTERS. `apply_to_records` is the one place a person-confirmed count
joins the evidence the gate, the takeoff (xlsx / plain / PDF) and the chat all
read (server._glyph_evidence): it adds the located rows - marked
`payload.person_confirmed`, count_basis "person" for the person's and
"tag_symbol" for the app's - raises the census by exactly those rows, and
withdraws the `tag_count_refused` item they answer. A building total then
follows the existing rule untouched: it is a figure only when every floor is
counted (by the app or by a person), and its line says which.

Pure: no database, no network. The routes, the page read and the audit are
server.py's.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_dates import local_day

COLLECTION = "plan_spot_questions"
KIND = "tag_count_refused"
#: set health: a person answered every place "not a tag", the sheet reconciles and the app read none: a confirmed 0
NONE_CONFIRMED = "tag_zero_confirmed_by_person"
#: set health: the same, but the sheet does not reconcile: the mark is "not found" there, never counted as 0
NONE_FOUND = "tag_none_found_by_person"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

PENDING, READY, UNMATCHED, VOID = "pending", "ready", "unmatched", "void"
#: a group with a printed place nobody can judge from a picture (the tag is under a dimension or other text):
#: nothing in it is asked, and the floor stays refused with the reason on the takeoff
UNASKABLE = "unaskable"

#: how a person-counted row is marked (count_basis) and its payload key
PERSON_BASIS = "person"
PERSON_KEY = "person_confirmed"

#: the sentence every presentation of a person's count ends with
PERSON_SAYS = "confirmed by a person from the drawing"

#: the id of a group's LAST question: "is every <tag> on this floor boxed?" A floor is a
#: figure only when a person also says its list of places is COMPLETE - the printed-text
#: counter can miss a tag (stacked, split, under another word), and the answers only cover
#: the places it found.
COMPLETE = "complete"

#: an answer given once for a set of places that look the same (stored on each place, `via`)
VIA_GROUP = "group"

#: the words a typical-floor sheet's provenance ends with (operator ruling 2026-12-17)
TYPICAL_SAYS = "typical floor \u2013 answered once, counted for floors {floors}"

#: the first ordinal of a row a person's count adds to a page (no pass row has one)
ORDINAL_BASE = 900000

#: a batch of questions is about this many spots (a group is never split: a
#: floor's count needs every one of its spots)
BATCH = 10

#: the list the screen is given holds this many places at most: places that look the same are asked ONCE, and that
#: only works when they are in the same list (the same spot on several floors)
BATCH_ASK_ONCE = 60

#: the crop is this many drawing points wide and high round the spot
CROP_W, CROP_H = 270.0, 187.5
#: the CLOSE crop of one place in a group picture (ask once): the tag, the door beside it and the size printed along it,
#: in a window small enough to read on a phone two to a row
TIGHT_W, TIGHT_H = 96.0, 66.0

#: a counted place on the whole-floor picture is ringed at this radius (drawing points)
FLOOR_RING_PT = 40.0

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager",
              "sm": "Site Manager"}

_TYPICAL_FLOORS = re.compile(r"titled for floors ([0-9, and]+?):")
#: bumped when the READER (what a group's places and symbols are built from) changes: every stored group made by an
#: older reader is rebuilt on the next prepare (answers carried over), so a group is never kept on an old rule
READER_VERSION = 5

_NUMBERS = re.compile(r"\((\d+) tag symbol\(s\) read, (\d+) printed outside tables")


# ── identity ────────────────────────────────────────────────────────────────

def page_hash(file_hash: Any, page_number: Any) -> str:
    """The drawing page as the answers know it: the file's content hash and
    the page number. A re-upload of the same file is the same page; any change
    to the file is a new one."""
    key = f"{file_hash or ''}|{int(page_number or 0)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def page_of(pages: Dict[Tuple, Dict[str, Any]], doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The project's current page an answer's document is about: {(drawing set, file hash, page number): page}. The same PDF
    may be in two drawing sets, and an answer given for one set is never put on the other's page. A page whose set is not
    known is keyed by its file and number alone."""
    at = (doc.get("file_hash"), int(doc.get("page_number") or 0))
    return pages.get((str(doc.get("track") or "filed"), *at)) or pages.get(at)


def group_id(project_id: Any, track: Any, sheet: Any, tag: Any, phash: str) -> str:
    key = "|".join([str(project_id), KIND, str(track or "filed"), str(sheet or ""),
                    str(tag or ""), phash])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def spot_id(gid: str, x: float, y: float) -> str:
    return hashlib.sha1(f"{gid}|{round(float(x))}|{round(float(y))}".encode("utf-8")).hexdigest()[:12]


def parse_numbers(detail: Any) -> Optional[Tuple[int, int]]:
    """(symbols read, printed) as the pass said them in its refusal, or None."""
    m = _NUMBERS.search(str(detail or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def refusal_items(health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The set-health items a person can settle, as the pass wrote them."""
    return [h for h in health or [] if h.get("kind") == KIND and h.get("sheet") and h.get("subject")
            and parse_numbers(h.get("detail")) is not None]


# ── a group: one tag on one sheet ───────────────────────────────────────────

def typical_levels_of(health: Iterable[Dict[str, Any]], track: Any, sheet: Any) -> List[str]:
    """The floors a typical-floor sheet is counted for (set health `typical_floor_sheet`:
    "... one drawing titled for floors 5, 6, 7: ..."), else []."""
    for h in health or []:
        if h.get("kind") == "typical_floor_sheet" and str(h.get("sheet")) == str(sheet) \
                and str(h.get("track") or "filed") == str(track or "filed"):
            m = _TYPICAL_FLOORS.search(str(h.get("detail") or ""))
            if m:
                return [x for x in re.findall(r"\d+", m.group(1))]
    return []


def _h_rules_of(rules):
    return [tuple(r) for r in rules or []]


def uncounted_places(words: Sequence[Sequence[Any]], mark: str, read_boxes: Sequence[Sequence[float]],
                     unseated: Sequence[Tuple[float, float]], *, pair_pt: float = 12.0,
                     rules: Optional[Sequence[Any]] = None, extra_places: Sequence[Tuple[float, float]] = (),
                     regions: Optional[Sequence[Dict[str, Any]]] = None, verticals: Optional[Sequence[Any]] = None
                     ) -> List[Tuple[float, float]]:
    """Where the text layer prints `mark` that the count neither read as a symbol NOR asks about: a printed place the
    pass set aside (in a shape it does not count) or that the page-level count missed. Shown to the person in orange
    on the whole-floor picture so a tag the list left out can be SEEN.

    THE PLACES ARE THE PASS'S OWN: the same one-to-one split-word pairing (lib.plan_tag_symbols._print_hits: stacked
    "S/36/S/36" is two places, never three) and, when `rules` (the page's horizontal rules) are given, the same table-row
    test (a "D36" in a schedule table on a plan sheet is not a place; a tag turned a quarter is not a table row), so the
    question flow can never ask about more places than the pass printed. `words`: lib.plan_tag_symbols.word_frame
    boxes. `pair_pt` is kept for callers; the pairing distance is the pass's (plan_tag_symbols.PAIR_PT)."""
    from lib import plan_tag_symbols as pts
    words = [tuple(w) if len(w) > 5 else tuple(w) + ("ltr",) for w in words]
    if regions is None:                 # no page given: the same proof, from the words and the rules
        regions = pts.proven_regions(words, _h_rules_of(rules), list(verticals or []))
    out: List[Tuple[float, float]] = []
    for w in pts._print_hits(words, mark):
        x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        if any(b[0] - 3 <= x <= b[2] + 3 and b[1] - 3 <= y <= b[3] + 3 for b in read_boxes):
            continue
        if any(abs(x - ux) < 6 and abs(y - uy) < 6 for ux, uy in unseated):
            continue
        if any(abs(x - ex) < 6 and abs(y - ey) < 6 for ex, ey in extra_places):
            continue
        if not any(abs(x - ox) < 6 and abs(y - oy) < 6 for ox, oy in out):
            out.append((round(float(x), 2), round(float(y), 2)))
    return out


#: a ROOM LABEL: the one kind of cover that leaves the place answerable ("is there a door here?"): the person
#: can see a room, a wall and a door swing. A dimension string, a note or a symbol callout on top of the tag
#: leaves nothing to judge, so no question is asked about such a place.
ROOM_LABEL = re.compile(r"(?i)^(bath|bed|living|kitchen|corridor|closet|storage|laundry|hall|lobby|stair|"
                        r"entry|foyer|pantry|dining|office|toilet|lavatory|vestibule|elevator|mech|bike|trash|"
                        r"refuse|apt|room|lounge|gym|utility|porch|balcon|terrace)")
COVER_FRACTION = 0.3      # share of the tag's box another text span must cover to count as "on top of it"


def _overlap(a: Sequence[float], b: Sequence[float]) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def cover_of(words: Sequence[Sequence[Any]], drawings: Sequence[Dict[str, Any]], mark: str,
             x: float, y: float) -> Optional[str]:
    """What hides the printed tag `mark` at (x, y), or None when it is in the clear. The tag's text box is
    covered when ANOTHER text span overlaps at least COVER_FRACTION of it (a room label, a dimension string).
    A white filled shape alone is NOT taken as a cover: the tag's own pill is one, and the file does not say
    which of two paths was painted on top, so a shape could not be told from the tag's outline (a visible
    G2 pill was flagged by it on Baily). The answer is the covering label's own text ("BATHROOM"), or
    "other text" for a dimension string. A tag that is covered cannot be read off the picture by
    a person: the question asked about it is "is there a door here?", not "is this an S36?"."""
    letters = mark.rstrip("0123456789")
    digits = mark[len(letters):]
    parts = {mark, letters, digits} - {""}
    from lib.plan_tag_symbols import normal_mark
    holds = re.compile(rf"(?<![A-Z]){re.escape(mark)}(?![0-9])")

    def is_own(t):
        """the tag's own word: the mark however it is punctuated ("W1:"), or a text that holds it ("D3/D4")"""
        return t in parts or normal_mark(t) in parts or bool(holds.search(str(t).upper()))
    own = [w for w in words if is_own(w[0]) and abs((w[1] + w[3]) / 2 - x) < 16 and abs((w[2] + w[4]) / 2 - y) < 16]
    if own:
        box = (min(w[1] for w in own), min(w[2] for w in own), max(w[3] for w in own), max(w[4] for w in own))
    else:
        box = (x - 12.0, y - 6.0, x + 12.0, y + 6.0)
    area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
    over = []
    for w in words:
        if w in own or is_own(w[0]):
            continue
        a = _overlap(box, (w[1], w[2], w[3], w[4]))
        if a / area >= COVER_FRACTION:
            over.append((a, str(w[0])))
    if over:
        named = [t for _a, t in sorted(over, reverse=True) if ROOM_LABEL.search(t)]
        return named[0] if named else "other text"
    return None


def noun(family: Any) -> str:
    f = str(family or "").upper()
    own = f.split(" - ")[0]                     # ("WINDOW SCHEDULE - DOOR & WINDOW SCHEDULE": the table's own title, then its sheet's)
    if ("DOOR" in own) != ("WINDOW" in own):
        f = own
    return "door" if "DOOR" in f else "window" if "WINDOW" in f else "item"


def build_group(project_id: Any, item: Dict[str, Any], page: Dict[str, Any], family: Any,
                live: Dict[str, Any], *, now: datetime, company_id: Any = None,
                typical: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """One group from a refusal item, the page it is on and a LIVE re-read of
    that page: {"read": [symbols that read as the tag (not table, not grid)],
    "unseated": [(x, y) of each printed place with no symbol round it]}.

    The live read must reproduce the pass's own numbers - `read` n and
    `unseated` printed-minus-read - or the group is UNMATCHED and nothing is
    asked: a place the pass did not count cannot be put to a person."""
    tag, sheet = str(item["subject"]), str(item["sheet"])
    track = str(item.get("track") or "filed")
    ph = page_hash(page.get("file_hash"), page.get("page_number"))
    gid = group_id(project_id, track, sheet, tag, ph)
    read_n, printed = parse_numbers(item.get("detail")) or (0, 0)
    reads = [{"x": round(float(s["x"]), 2), "y": round(float(s["y"]), 2),
              "box": [round(float(v), 2) for v in s["box"]], "shape": s.get("shape")}
             for s in live.get("read") or []]
    looks = [(float(x), float(y), list(lk)) for x, y, lk in live.get("looks") or []]

    def _look(x, y):
        for lx, ly, lk in looks:
            if abs(lx - x) < 6 and abs(ly - y) < 6:
                return lk
        return None
    spots = [{"id": spot_id(gid, x, y), "x": round(float(x), 2), "y": round(float(y), 2),
              "answer": None, "look": _look(float(x), float(y))} for x, y in live.get("unseated") or []]
    # every printed place the text layer knows that nothing counted and the pass did not refuse on is a
    # question too (a tag buried under a dimension string): the floor picture never carries an unlabelled
    # mark for a person to notice. They are asked after the pass's own places.
    extra = [{"id": spot_id(gid, x, y), "x": round(float(x), 2), "y": round(float(y), 2),
              "answer": None, "extra": True, "look": _look(float(x), float(y))} for x, y in live.get("other") or []]
    covers = [(float(c[0]), float(c[1]), str(c[2])) for c in live.get("covers") or []]
    n_unseated = len(spots)
    # a place that stands in a table-like structure (a ruled table, a titled list, a column of marks) is ASKED as such: "a tag on
    # the plan, or a row of a table?" - the table heuristics only decide what to ask, never what to leave out
    tables = [(float(t_[0]), float(t_[1]), [float(v) for v in t_[2]] if len(t_) > 2 and t_[2] else None)
              for t_ in live.get("tables") or []]
    # symbols of the tag in ANOTHER shape than the schedule draws it in (a floor-finish F1 in a rectangle on a plan whose
    # F1 DOOR tag is a hexagon): the pass accounts for them in its numbers ("read") and counts NONE of them, so they are
    # never part of the count a person confirms
    accounted_n = len(live.get("accounted") or [])
    spots = spots + [e for e in extra if all(e["id"] != t["id"] for t in spots)]
    # WHY THE APP THINKS A PLACE MAY NOT BE A TAG: only which places to ask about together. It excuses nothing.
    asides = [(float(a[0]), float(a[1]), a[2]) for a in live.get("aside") or []]
    for sp in spots:
        for ax, ay, why in asides:
            if abs(ax - sp["x"]) < 6 and abs(ay - sp["y"]) < 6:
                sp["aside"] = {"reason": str(why.get("reason")), "shape": str(why.get("shape") or "none"),
                               "layer": str(why.get("layer") or "")}
                break
        for tx, ty, tbox in tables:
            if abs(tx - sp["x"]) < 6 and abs(ty - sp["y"]) < 6:
                sp["table_like"] = True
                if tbox:
                    sp["table_box"] = tbox
                    # ONE OWNER PER PLACE: a set-aside reason that was read (legend, another kind's mark, part of a word) keeps
                    # the place; "a different shape" of a table cell is the cell itself, so that place is the table's
                    if (sp.get("aside") or {}).get("reason") == "other_shape":
                        sp.pop("aside")
                break
        for cx, cy, cover in covers:
            if abs(cx - sp["x"]) < 6 and abs(cy - sp["y"]) < 6:
                sp["hidden_by"] = cover
                if cover == "other text":
                    sp["unaskable"] = True
        for jx, jy, text, times in live.get("compound") or []:
            # ONE TAG THAT SAYS HOW MANY ("(2)D3"): a yes would count one of them, so nobody is asked; the count stays "at least"
            if int(times) > 1 and abs(jx - sp["x"]) < 6 and abs(jy - sp["y"]) < 6:
                sp.update(unaskable=True, says_many=str(text))
    doc: Dict[str, Any] = {
        "_id": gid, "project_id": str(project_id), "company_id": company_id, "kind": KIND,
        "track": track, "sheet_number": sheet, "sheet_title": page.get("sheet_title"),
        "file_id": page.get("file_id"), "file_hash": page.get("file_hash"),
        "file_name": page.get("file_name"), "page_number": page.get("page_number"),
        "page_hash": ph, "tag": tag, "family": family, "noun": noun(family),
        "refusal_detail": str(item.get("detail") or ""),
        "symbols_read_n": read_n, "printed_n": printed, "accounted_n": accounted_n, "reader_version": READER_VERSION,
        "read_symbols": reads, "spots": spots, "completeness": None, "status": READY,
        "outlines_reconciled": bool(live.get("reconciled")),
        "typical_levels": [str(x) for x in typical or []],
        "created_at": now, "updated_at": now}
    shapes = {r.get("shape") for r in reads}
    if len(shapes) > 1:
        doc["status"] = UNMATCHED
        doc["unmatched_reason"] = ("the symbols read for it are drawn in more than one shape; "
                                   "which counts is the pass's rule, not a person's")
    elif len(reads) + accounted_n + len(spots) > printed:
        # THE QUESTION FLOW NEVER ASKS ABOUT MORE PLACES THAN THE PASS PRINTED: read + asked is at most printed
        doc["status"] = UNMATCHED
        doc["unmatched_reason"] = (
            f"a new read of the page found {len(reads)} symbol(s) and {len(spots)} place(s) to ask about, more than "
            f"the {printed} the pass printed; nothing is asked until the two agree")
    elif len(reads) + accounted_n != read_n or n_unseated != printed - read_n or not spots:
        doc["status"] = UNMATCHED
        doc["unmatched_reason"] = (
            f"a new read of the page found {len(reads) + accounted_n} symbol(s) and {n_unseated} unseated "
            f"place(s); the pass refused on {read_n} read of {printed} printed")
    if doc["status"] == READY and any(sp.get("unaskable") for sp in spots):
        n = len([sp for sp in spots if sp.get("unaskable")])
        doc["status"] = UNASKABLE
        doc["unaskable_n"] = n
        doc["unmatched_reason"] = unaskable_sentence(doc)
    return doc


def unaskable_sentence(group: Dict[str, Any]) -> str:
    many = [str(s["says_many"]) for s in group.get("spots") or [] if s.get("says_many")]
    if many:
        return (f"{group['tag']} on the {floor_name(group.get('sheet_title'), group.get('sheet_number'))}: a tag reads "
                f"\"{many[0]}\", and the app cannot tell how many that stands for. Count {'them' if len(many) > 1 else 'it'} on "
                f"the drawing")
    n = int(group.get("unaskable_n") or len([s for s in group.get("spots") or [] if s.get("unaskable")]))
    return (f"{group['tag']} on the {floor_name(group.get('sheet_title'), group.get('sheet_number'))}: "
            f"{n} tag{'s are' if n != 1 else ' is'} printed under other text, so "
            f"{'they' if n != 1 else 'it'} cannot be checked from a picture. Count "
            f"{'them' if n != 1 else 'it'} on the drawing")


def _completeness(group: Dict[str, Any]) -> Optional[str]:
    c = group.get("completeness")
    return c.get("answer") if isinstance(c, dict) and c.get("answer") in ANSWERS else None


def needs_completeness(group: Dict[str, Any]) -> bool:
    """Is "is every tag on this floor circled?" still a question for this floor? Never when NOTHING is circled (no tag the app
    read and no yes from a person: the mark is then "not found", or a confirmed 0: confirmed_count). Excusing places never
    skips it by itself. Not when both sides of the sheet reconcile (every
    printed place is counted or a spot a person answers, and every outline of the schedule's shape holds a printed mark:
    plan_openings.outlines_reconciled), nor when every place in doubt is one the app set aside as not looking like a tag and no
    person has said it is one: nothing was found missing."""
    return not group.get("outlines_reconciled") and bool(circled_count(group))


def circled_count(group: Dict[str, Any]) -> int:
    """How many places the floor picture would circle: the symbols the app read (not the ones withdrawn) and a person's yes."""
    return len(group.get("read_symbols") or []) - len(withdrawn_reads(group)) + len(_counted_yes(group))


def held_back(group: Dict[str, Any]) -> bool:
    """A question that DEPENDS on a set-aside place waits for it: "is every tag circled?" is not asked while this floor has a
    place in a set-aside question nobody has answered."""
    return any(is_set_aside(group, sp) for sp in group.get("spots") or [])


# ── WHAT A BUTTON SAYS ──────────────────────────────────────────────────────
# Every button of every question carries an explicit VERDICT. The server stores the verdict it is sent; it never works out
# what a "yes" meant from the words, the set-aside reason or the group's state. A place is stored in `answer` as
# yes = "tag" and no = "not a tag" (the only meaning an earlier stored row ever had, so none is rewritten).

V_TAG, V_NOT_TAG, V_UNSURE, V_ONE_BY_ONE = "tag", "not_a_tag", "not_sure", "open_one_by_one"
V_ALL_MARKED, V_MISSING = "all_marked", "tag_missing"
PLACE_ANSWER = {V_TAG: YES, V_NOT_TAG: NO, V_UNSURE: NOT_SURE}
FLOOR_ANSWER = {V_ALL_MARKED: YES, V_MISSING: NO, V_UNSURE: NOT_SURE}
#: {wording kind (up to its colon): {button: verdict}}
VERDICTS = {
    "single": {"yes": V_TAG, "no": V_NOT_TAG, "not_sure": V_UNSURE},
    "same": {"yes": V_TAG, "no": V_ONE_BY_ONE, "not_sure": V_UNSURE},
    "table": {"yes": V_TAG, "no": V_NOT_TAG, "not_sure": V_ONE_BY_ONE},
    "aside": {"yes": V_NOT_TAG, "no": V_ONE_BY_ONE, "not_sure": V_ONE_BY_ONE},
    "floor": {"yes": V_ALL_MARKED, "no": V_MISSING, "not_sure": V_UNSURE},
    "floors": {"yes": V_ALL_MARKED, "no": V_MISSING, "not_sure": V_UNSURE},
    "floorset": {"yes": V_ALL_MARKED, "no": V_ONE_BY_ONE, "not_sure": V_ONE_BY_ONE},
    "outline": {"yes": V_TAG, "no": V_NOT_TAG, "not_sure": V_UNSURE},
}


def single_kind(sp: Dict[str, Any]) -> str:
    return "single:hidden" if sp.get("hidden_by") else "single:table" if sp.get("table_like") else "single:plain"


def group_kind(members: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]]) -> str:
    """THE ONE TEST of what a question about several places is worded as. The builder words it by this and the answer path
    checks what the person was shown by it."""
    if all(is_set_aside(g, sp) for g, sp in members):
        return "aside:" + ",".join(sorted({str(sp["aside"].get("reason")) for _g, sp in members}))
    first = members[0][1]
    if first.get("table_box") and all(sp.get("table_box") and same_table(sp["table_box"], first["table_box"])
                                      for _g, sp in members) and not any(is_set_aside(g, sp) for g, sp in members):
        return "table"
    return "same:hidden" if first.get("hidden_by") else "same:plain"


def shown_hash(kind: str, places: Iterable[Tuple[Any, Any]]) -> str:
    """A question as it was shown: its wording kind and exactly the places (group, place) it was about."""
    text = kind + "|" + "|".join(sorted(f"{g}/{s}" for g, s in places))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]


def floor_places(groups: Sequence[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """What a floor question was about: each floor's places."""
    return [(str(g["_id"]), str(sp["id"])) for g in groups for sp in g.get("spots") or []]


def _stamp(q: Dict[str, Any], kind: str, places: Iterable[Tuple[Any, Any]]) -> Dict[str, Any]:
    q["shown"] = shown_hash(kind, places)
    q["verdicts"] = dict(VERDICTS[kind.split(":")[0]])
    return q


def posted_kind(groups: Dict[str, Dict[str, Any]], members: Sequence[Dict[str, Any]], *, many: bool
                ) -> Optional[Tuple[str, List[Tuple[str, str]]]]:
    """(wording kind, places) of the question a post says it answers, from the groups AS STORED - the same functions the
    builder words it by - or None when the posted members are not one question."""
    if not members or any(groups.get(m["group_id"]) is None for m in members):
        return None
    if all(m["spot_id"] == COMPLETE for m in members):
        gs = [groups[g] for g in dict.fromkeys(m["group_id"] for m in members)]
        return ("floors" if many else "floor"), floor_places(gs)
    pairs = []
    for m in members:
        g = groups[m["group_id"]]
        sp = next((x for x in g.get("spots") or [] if x.get("id") == m["spot_id"]), None)
        if sp is None:
            return None
        pairs.append((g, sp))
    return (group_kind(pairs) if many else single_kind(pairs[0][1])), [(g["_id"], sp["id"]) for g, sp in pairs]


def is_set_aside(group: Dict[str, Any], sp: Dict[str, Any]) -> bool:
    """This open place is asked in a set-aside question ("these look like wall-type marks, not window tags. Right?"), where a
    group's YES means "none of them is a tag"."""
    return bool(sp.get("aside")) and not sp.get("unaskable") and not sp.get("tapped") \
        and sp.get("answer") is None and not any(sp.get("id") == d.get("id") for d in disputed_spots(group))


def state(group: Dict[str, Any]) -> str:
    """open (a spot, or the floor's completeness, not answered), unsure (a spot
    not sure, or the floor NOT confirmed whole) or complete (every spot yes or
    no AND the floor confirmed whole)."""
    ans = [s.get("answer") for s in group.get("spots") or []]
    if not ans or any(a not in ANSWERS for a in ans) or disputed_spots(group):
        return "open"
    if NOT_SURE in ans:
        return "unsure"
    if not needs_completeness(group):
        return "complete"
    c = _completeness(group)
    return "open" if c is None else "complete" if c == YES else "unsure"


def _read_hit(sp: Dict[str, Any], r: Dict[str, Any]) -> bool:
    b = r.get("box") or [r["x"] - 1, r["y"] - 1, r["x"] + 1, r["y"] + 1]
    return b[0] - 3 <= sp["x"] <= b[2] + 3 and b[1] - 3 <= sp["y"] <= b[3] + 3


def disputed_spots(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """THE PLACES IN DISPUTE: answered NO by a person, not decided again since, and now read by the app as a tag (a symbol it
    reads stands on the place). The two disagree; the floor is not counted from either until the person looks again with
    both readings in front of them (the question the screen asks: question_text). Answers are kept; only a new answer to
    that place settles it."""
    if group.get("status") != READY:
        return []
    return [sp for sp in group.get("spots") or []
            if sp.get("answer") == NO and not sp.get("redecided")
            and any(_read_hit(sp, r) for r in group.get("read_symbols") or [])]


def is_disputed(group: Dict[str, Any], spot: Dict[str, Any]) -> bool:
    return bool(spot.get("_dispute")) or any(spot is d or d.get("id") == spot.get("id") for d in disputed_spots(group))


def withdrawn_reads(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The symbols the app read that a person, shown both readings, said are NOT a tag (a re-decided no): never counted."""
    nos = [sp for sp in list(group.get("spots") or []) + list(group.get("earlier_spots") or [])
           if sp.get("answer") == NO and sp.get("redecided")]
    return [r for r in group.get("read_symbols") or [] if any(_read_hit(sp, r) for sp in nos)]


def _counted_yes(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The places a person said yes to that add to the count: not one a symbol the app read already stands on (the person
    agreed with the app's reading there: it is counted once, as the app's)."""
    return [sp for sp in group.get("spots") or [] if sp.get("answer") == YES
            and not any(_read_hit(sp, r) for r in group.get("read_symbols") or [])]


def open_items(group: Dict[str, Any]) -> int:
    """Questions still to ask of a group: spots not answered yes or no, and the
    completeness question unless it was answered yes or no."""
    n = len([s for s in group.get("spots") or [] if s.get("answer") not in (YES, NO)]) + len(disputed_spots(group))
    return n + (0 if _completeness(group) in (YES, NO) or not needs_completeness(group) or held_back(group) else 1)


def answer_spot(group: Dict[str, Any], spot: str, answer: str, *, user_id: str, name: str,
                role: str, now: datetime, via: Optional[str] = None, verdict: Optional[str] = None,
                group_size: Optional[int] = None, dispute: Optional[bool] = None) -> Optional[Dict[str, Any]]:
    """The group with one question answered (a copy), or None when the group is
    not a READY one, the question is not in it, or the answer is not one of the
    three. `spot` is a spot's id, or COMPLETE for "is every tag on this floor
    boxed?" - which can be answered only once every spot has been looked at.
    Changing a spot's answer takes the completeness answer back: the picture
    the person judged has changed. An answer may be changed until the floor is
    counted from it."""
    if answer not in ANSWERS or group.get("status") != READY:
        return None
    out = dict(group, spots=[dict(s) for s in group.get("spots") or []])
    out["rev"] = int(group.get("rev") or 0) + 1
    who = dict(answered_by=str(user_id), answered_by_name=name, answered_by_role=role, answered_at=now, rev=out["rev"])
    if verdict:
        who["verdict"] = verdict        # what the button said, stored as sent
    if via:
        # ONE ANSWER FOR MANY MATCHING PLACES (ask once): every place still gets its own stored answer with who and
        # when; this says it came from a group answer, and how many places that one answer covered
        who.update(via=via, group_size=int(group_size or 0))
    if spot == COMPLETE:
        if any(s.get("answer") not in ANSWERS for s in out["spots"]):
            return None
        out["completeness"] = dict(who, answer=answer)
        out["updated_at"] = now
        return out
    for s in out["spots"]:
        if s["id"] == spot:
            # `dispute`: the caller knows the place is in dispute (the pass's own rows count it: server._spot_no_clashes);
            # otherwise it is one when a symbol the app read stands on it (disputed_spots).
            in_dispute = (bool(dispute) if dispute is not None
                          else any(_read_hit(s, r) for r in group.get("read_symbols") or []))
            if s.get("answer") == NO and in_dispute and answer == NOT_SURE and not s.get("redecided"):
                # "NOT SURE" ON A PLACE IN DISPUTE SETTLES NOTHING (a place already re-decided is not in dispute: "not sure" there
                # is an ordinary unsure answer - not counted, the floor not complete): the person's no stays, the place stays in dispute (the
                # floor is not counted from either reading), and the unsure look is kept on record
                s["unsure_look"] = {"by": str(user_id), "name": name, "at": now}
                out["updated_at"] = now
                return out
            if s.get("answer") == NO and answer in (YES, NO) and in_dispute:
                # A NO THAT IS ANSWERED AGAIN WHILE IT IS IN DISPUTE IS A DELIBERATE RE-DECISION (the app reads the place
                # after the no: the person was shown both and looked again). The latest answer wins; the earlier no stays on
                # record. An ordinary edit (no -> yes -> no before any reading disagreed) is NOT one.
                s["redecided"] = s.get("redecided") or {"earlier_answer": NO, "earlier_by": s.get("answered_by_name"),
                                                          "earlier_at": s.get("answered_at")}
            else:
                s.pop("redecided", None)
            s.pop("unsure_look", None)
            s.pop("named", None)
            s.update(answer=answer, **who)
            if isinstance(out.get("completeness"), dict) and out["completeness"].get("answer") in (YES, NO):
                out["earlier_completeness"] = out["completeness"]       # kept on record: a spot's change reopens the floor
            out["completeness"] = None
            out["updated_at"] = now
            return out
    return None


# -- ONE WRITE RULE FOR EVERY ANSWER: what the client saw is what the write replaces ---------------------------------

def _iso(d: Any) -> str:
    return d.isoformat() if isinstance(d, (datetime, date)) else str(d or "")


def answer_stamp(group: Dict[str, Any], spot: str) -> str:
    """What is stored for one question right now, as one short string: "" when it has no answer, else the group's
    revision number (`rev`, an INTEGER that goes up by one on every answer written to the group) at the write that stored
    this answer. The list carries it (`seen`) and a write sends it back: the write replaces only what the person saw (see
    write_conflict). An integer survives the database exactly; a timestamp does not (Mongo keeps milliseconds and drops
    the time zone, so a stamp built from the in-memory time never matched the stored one: a false "someone else answered").
    An answer written before revisions existed is stamped "answer|who", with no time."""
    if spot == COMPLETE:
        a = group.get("completeness") if isinstance(group.get("completeness"), dict) else None
    else:
        a = next((x for x in group.get("spots") or [] if x.get("id") == spot), None)
    if not a or a.get("answer") not in ANSWERS:
        return ""
    if a.get("rev") is not None:
        return f"r{int(a['rev'])}"
    return f"{a['answer']}|{a.get('answered_by') or ''}"


def write_conflict(group: Optional[Dict[str, Any]], spot: str, seen: Any,
                   current_page_hash: Optional[str] = None, dispute: bool = False) -> Optional[str]:
    """None when the answer may be written; else why not, in words a person can read. THE ONE CHECK every writer goes
    through (the single-answer route, the group answer, any other): the group is asked (READY), its drawing is the
    current one, and what is stored for the question is what the person's screen showed - nobody else answered it since
    the list was loaded."""
    # (a place IN DISPUTE is answerable whichever reader made its group: the person's no is a statement about a place of the
    # drawing, and the floor stays blocked until it is looked at again - refusing the answer would block it for good)
    if not group or group.get("status") != READY or not (current_reader(group) or dispute):
        return "that question is no longer open"
    own = group.get("page_hash") or page_hash(group.get("file_hash"), group.get("page_number"))
    if current_page_hash is not None and current_page_hash != own:
        return "the drawing was replaced; that question is no longer open"
    if spot != COMPLETE and not any(x.get("id") == spot for x in group.get("spots") or []):
        return "that question is no longer open"
    if answer_stamp(group, spot) != str(seen or ""):
        return "someone else answered this since you loaded it"
    return None


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").replace("_", " ").title() or "Team member")


def when(d: Any) -> str:
    day = local_day(d)
    if day:
        return f"{day.day} {day.strftime('%b %Y')}"
    return d if isinstance(d, str) else ""


def people(group: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Who answered, in the order they did: (name, role, date)."""
    seen: List[Tuple[str, str, str]] = []
    c = group.get("completeness") if isinstance(group.get("completeness"), dict) else None
    for s in sorted([s for s in group.get("spots") or [] if s.get("answered_by")]
                    + ([c] if c and c.get("answered_by") else []),
                    key=lambda s: str(s.get("answered_at") or "")):
        p = (str(s.get("answered_by_name") or "a team member"), role_name(s.get("answered_by_role")),
             when(s.get("answered_at")))
        if p not in seen:
            seen.append(p)
    return seen


def provenance(group: Dict[str, Any]) -> str:
    """"counted by Maria Lopez, Project Manager, 17 Dec 2026: confirmed by a
    person from the drawing" - every person who answered a spot of the group."""
    who = people(group)
    if not who or group.get("person_no_overruled") or disputed_spots(group):
        return ""               # nothing is confirmed where a person's no and the app's reading disagree
    out = "counted by " + " and ".join(", ".join(p for p in w if p) for w in who) + f": {PERSON_SAYS}"
    lv = [str(x) for x in group.get("typical_levels") or []]
    if len(lv) > 1:
        out += " (" + TYPICAL_SAYS.format(floors=", ".join(lv)) + ")"
    many = [sp for sp in group.get("spots") or [] if sp.get("via") == VIA_GROUP and sp.get("answer") == YES]
    if many:
        out += f" (one answer covered {max(int(sp.get('group_size') or 0) for sp in many)} matching places)"
    cov = [sp for sp in group.get("spots") or [] if sp.get("answer") == YES and sp.get("hidden_by")]
    if cov:
        names = []
        for sp in cov:
            p = ", ".join(x for x in (str(sp.get("answered_by_name") or "a team member"),
                                      role_name(sp.get("answered_by_role")), when(sp.get("answered_at"))) if x)
            if p not in names:
                names.append(p)
        out += (f"; door type {group['tag']} from the drawing's own text (covered on the printed sheet); "
                f"door confirmed by {' and '.join(names)}")
    return out


def confirmed_count(group: Dict[str, Any]) -> Optional[int]:
    """The floor's count: the symbols the app read plus the places a person
    said yes to. None until the group is complete."""
    if group.get("status") != READY or state(group) != "complete":
        return None
    n = len(group.get("read_symbols") or []) - len(withdrawn_reads(group)) + len(_counted_yes(group))
    printed = int(group.get("printed_n") or 0)
    if printed and n > printed:
        return None                 # never more confirmed than the text layer prints
    if n == 0 and not (group.get("outlines_reconciled") and any(sp.get("answer") == NO for sp in group.get("spots") or [])):
        return None                 # nothing found is not 0 unless a person looked and the sheet reconciles
    return n


# ── what a place LOOKS like, so places that look the same are asked once ─────

#: the window round a place, in drawing points, and the grid its drawn lines are quantised on
LOOK_RX, LOOK_RY, LOOK_CELL = 36.0, 30.0, 2.0
#: two places look the same when this share of their drawn marks match within one grid cell, both ways (same_look)
LOOK_SAME = 0.9
#: a place with fewer marks than this has nothing to compare: it is never grouped
LOOK_MIN = 12


def look_of(drawings: Sequence[Dict[str, Any]], x: float, y: float) -> List[int]:
    """What the drawing looks like round (x, y): every drawn line in the window LOOK_RX x LOOK_RY, sampled every
    2 pt along its length and put on a LOOK_CELL grid RELATIVE TO THE PLACE (so the same detail stacked on another
    floor, a few points off, gives the same marks). Walls, door leaves, swings, the tag's own outline: all of it,
    in every colour. The text of the page is not part of it (a different room label must not split a group; the
    group key carries the tag and what covers it). Sorted, unique integers; [] when the window holds nothing."""
    import math
    out = set()
    x0, x1, y0, y1 = x - LOOK_RX, x + LOOK_RX, y - LOOK_RY, y + LOOK_RY
    for d in drawings:
        r = d.get("rect")
        if not r or r[2] < x0 or r[0] > x1 or r[3] < y0 or r[1] > y1:
            continue
        for it in d["items"]:
            if it[0] == "l":
                p, q = it[1], it[2]
            elif it[0] == "c":
                p, q = it[1], it[4]
            else:
                continue
            ln = math.dist(p, q)
            if ln > 600:
                continue
            n = int(ln / 2.0) + 1
            for k in range(n + 1):
                t = k / n
                px, py = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
                if x0 <= px <= x1 and y0 <= py <= y1:
                    out.add((int(round((px - x) / LOOK_CELL)) + 64) * 256 + int(round((py - y) / LOOK_CELL)) + 64)
    return sorted(out)


def _near(marks: set) -> set:
    """`marks` and every mark one grid cell (2 pt) away in any direction: the tolerance two drawn details are compared at."""
    out = set()
    for v in marks:
        for dx in (-256, 0, 256):
            for dy in (-1, 0, 1):
                out.add(v + dx + dy)
    return out


def same_look(a: Optional[Sequence[int]], b: Optional[Sequence[int]]) -> bool:
    """True when two places look the same: at least LOOK_SAME of the first's marks lie within one grid cell (2 pt) of a
    mark of the second AND the other way round (the lower of the two counts), so a detail drawn a point or two off still matches but a
    door leaf, a swing or a wall that one place has and the other lacks does not. A place with too few marks to compare
    is never the same as anything."""
    if not a or not b or len(a) < LOOK_MIN or len(b) < LOOK_MIN:
        return False
    sa, sb = set(a), set(b)
    na, nb = _near(sa), _near(sb)
    fa = len(sa & nb) / float(len(sa))
    fb = len(sb & na) / float(len(sb))
    return min(fa, fb) >= LOOK_SAME


def open_spots(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The places of a READY group not yet answered yes or no (an answered place keeps its answer and is never asked again)."""
    if group.get("status") != READY:
        return []
    return [s for s in group.get("spots") or [] if s.get("answer") not in (YES, NO) or any(s is d for d in disputed_spots(group))]


def tap_spot(group: Dict[str, Any], spot: str, now: Any) -> Dict[str, Any]:
    """THE PERSON TAPPED A PLACE THIS GROUP ALREADY ASKS ABOUT (or settled as "not a tag"): that place is the one asked, by
    itself and outside the limit, never a second place for the same tag. An earlier answer is taken back and kept on record."""
    out = dict(group, spots=[dict(s) for s in group.get("spots") or []], rev=int(group.get("rev") or 0) + 1, updated_at=now)
    for s in out["spots"]:
        if s["id"] == spot:
            if s.get("answer") in ANSWERS:
                s["said_before"] = {k: s[k] for k in ("answer", "answered_by_name", "answered_at") if s.get(k)}
            for k in ("answered_by", "answered_by_name", "answered_by_role", "answered_at", "verdict", "via", "group_size", "named",
                      "redecided", "unsure_look", "rev"):
                s.pop(k, None)
            s.update(answer=None, tapped=True)
    if isinstance(out.get("completeness"), dict) and out["completeness"].get("answer") in (YES, NO):
        out["earlier_completeness"] = out["completeness"]
    out["completeness"] = None
    return out


def said_when(place: Dict[str, Any]) -> float:
    """when a person last spoke about this place, taking an answer back included (0: never)"""
    at = place.get("answered_at") or (place.get("said_before") or {}).get("answered_at")
    try:
        at = at if isinstance(at, datetime) else datetime.fromisoformat(str(at))
    except ValueError:
        return 0.0
    # the database keeps milliseconds: one answer read twice is one moment
    return int((at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp() * 1000) / 1000.0


def newer(said: Optional[Dict[str, Any]], place: Dict[str, Any]) -> bool:
    """THE LATEST WORD ABOUT A PLACE IS THE ONE THAT STANDS, in every document that holds the place: does `said`, given in
    another one, replace what this one has? An answer taken back ("not sure") is a word like any other."""
    if not said or said.get("answer") not in ANSWERS:
        return False
    if place.get("answer") not in (YES, NO) and said["answer"] == NOT_SURE:
        return False                                        # neither says anything: nothing to put there
    if place.get("answer") is None and not place.get("said_before"):
        return True
    return said_when(said) > said_when(place)


def carry(group: Dict[str, Any], said: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    """The group with what a person said LAST about the same place elsewhere (`said(spot)`: the answer's own fields, or None)
    put on every place where nobody has spoken since: a place is never asked about twice, and an answer taken back or changed
    in one copy does not live on in another."""
    spots, n, moved, rev = [], 0, False, int(group.get("rev") or 0) + 1
    for sp in group.get("spots") or []:
        got = said(sp)
        if not newer(got, sp):
            spots.append(sp)
            continue
        n += 1
        moved = moved or sp.get("answer") in ANSWERS
        spots.append(dict({k: v for k, v in sp.items() if k not in _SAID and k != "unsure_look"}, **got, rev=rev))
    if not n:
        return group
    out = dict(group, spots=spots, rev=rev)
    if moved and isinstance(out.get("completeness"), dict):         # as answer_spot: a changed answer reopens the floor
        if out["completeness"].get("answer") in (YES, NO):
            out["earlier_completeness"] = out["completeness"]
        out["completeness"] = None
    return out


_SAID = ("answer", "verdict", "answered_by", "answered_by_name", "answered_by_role", "answered_at", "via", "group_size", "redecided",
         "named")               # the other mark the person gave this place: that is what they said, not "no" (plan_sheet_check.said_of)


def said_at(spots: Iterable[Dict[str, Any]], sp: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """the last answer given at this very place in another document of the same drawing ("not sure" included)"""
    s = max((s for s in spots if s.get("answer") in ANSWERS and abs(s["x"] - sp["x"]) < 2 and abs(s["y"] - sp["y"]) < 2),
            key=said_when, default=None)
    return {k: s[k] for k in _SAID if s.get(k) is not None} if s else None


# ── ONE DRAWING IN TWO SETS IS ASKED ABOUT ONCE ──

def _same_reading(g: Dict[str, Any]) -> Any:
    at = lambda ps: tuple(sorted((round(float(p["x"]), 1), round(float(p["y"]), 1)) for p in ps or []))
    return (g.get("page_hash"), str(g.get("tag")), at(g.get("read_symbols")), at(g.get("spots")))


def twins(groups: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{id of a group: the group it is a copy of}: the same page of the same file in two drawing sets, read the same way. The
    city-filed set's (else the first set's) is the one that is asked and answered."""
    first: Dict[Any, Dict[str, Any]] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for g in sorted((g for g in groups if g.get("status") in (READY, UNASKABLE) and g.get("page_hash")),
                    key=lambda g: (str(g.get("track") or "filed") != "filed", str(g.get("track")), str(g["_id"]))):
        one = first.setdefault(_same_reading(g), g)
        if one is not g and (one.get("track") or "filed") != (g.get("track") or "filed"):
            out[str(g["_id"])] = one
    return out


def with_twins(groups: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The groups, each copy holding the answers given on the one that is asked."""
    copy_of = twins(groups)
    out = []
    for g in groups:
        one = copy_of.get(str(g["_id"]))
        if one is not None:
            at = {(round(float(s["x"]), 1), round(float(s["y"]), 1)): s for s in one.get("spots") or []}
            spots = []
            for s in g.get("spots") or []:
                o = at[(round(float(s["x"]), 1), round(float(s["y"]), 1))]
                spots.append(dict({k: v for k, v in s.items() if k not in _SAID}, **{k: o[k] for k in _SAID if k in o}))
            g = dict(g, spots=spots, completeness=one.get("completeness"))
        out.append(g)
    return out


#: the most places or floors one group answer may cover: the answer route (answer_spot_questions_many) refuses more
MAX_GROUP = 60


def split_to_limit(members: List[Any]) -> List[List[Any]]:
    """`members` as lists of at most MAX_GROUP, as even as possible (never a list of one, so each is still a group)."""
    n = len(members)
    if n <= MAX_GROUP:
        return [members]
    k = -(-n // MAX_GROUP)
    size, extra = divmod(n, k)
    out, i = [], 0
    for j in range(k):
        step = size + (1 if j < extra else 0)
        out.append(members[i:i + step])
        i += step
    return out


TABLE_BOX_TOL_PT = 12.0


def same_table(a: Sequence[float], b: Sequence[float]) -> bool:
    """two table boxes are the SAME TABLE (drawn on this floor and the next): the same columns and the same top, each within
    TABLE_BOX_TOL_PT. The bottom may differ: the next floor's copy has a row more or less."""
    return len(a) == 4 and len(b) == 4 and all(abs(float(a[i]) - float(b[i])) <= TABLE_BOX_TOL_PT for i in (0, 1, 2))


def spot_clusters(groups: Sequence[Dict[str, Any]]) -> List[List[Tuple[Dict[str, Any], Dict[str, Any]]]]:
    """The open places of `groups` that can be asked ONCE: lists of (group, spot) of the same tag and noun, the same
    cover, and the SAME LOOK (same_look against the cluster's first place), two places or more. Never across
    different looks, never a place that is unaskable, never one with no look read. The order is the order of
    the groups given (the ranking)."""
    seeds: List[Dict[str, Any]] = []
    # THE ROWS OF ONE TABLE ARE ONE QUESTION, whatever their marks (A2, B1, D1 ...) and looks: "these N entries are rows of one
    # table, not tags". Keyed on the table (its place and size on the sheet: the same table drawn on every floor sheet is one);
    # two places or more.
    tables: List[Dict[str, Any]] = []
    for g in groups:
        for sp in open_spots(g):
            if sp.get("table_box") and sp.get("table_like") and not sp.get("unaskable") and not sp.get("tapped") and not is_set_aside(g, sp) \
                    and not any(sp is d for d in disputed_spots(g)):
                for c in tables:
                    if c["track"] == (g.get("track") or "filed") and same_table(c["box"], sp["table_box"]):
                        c["members"].append((g, sp))
                        break
                else:
                    tables.append({"track": g.get("track") or "filed", "box": sp["table_box"], "members": [(g, sp)]})
    taken = {(g["_id"], sp["id"]) for c in tables if len(c["members"]) >= 2 for g, sp in c["members"]}
    # THE PLACES SET ASIDE, ONE QUESTION FOR EACH LOOK (same reason, outline shape, layer and family; every floor and sheet),
    # whatever the mark; letters that are pieces of a word are one group. One place is a group too.
    asides: Dict[Tuple[str, ...], List[Tuple[Dict[str, Any], Dict[str, Any]]]] = {}
    for g in groups:
        for sp in open_spots(g):
            a = sp.get("aside")
            if not is_set_aside(g, sp):
                continue
            # a legend's entries, and letters that are pieces of words, are one question each for the whole set
            key = (g.get("track") or "filed", a["reason"]) if a["reason"] in ("word_piece", "legend") else \
                (g.get("track") or "filed", a["reason"], a["shape"], a["layer"], str(g.get("noun") or ""))
            asides.setdefault(key, []).append((g, sp))
    taken |= {(g["_id"], sp["id"]) for ms in asides.values() for g, sp in ms}
    for g in groups:
        for sp in open_spots(g):
            if (g["_id"], sp["id"]) in taken:
                continue
            if sp.get("unaskable") or sp.get("tapped") or not sp.get("look") or any(sp is d for d in disputed_spots(g)):
                continue
            key = (g.get("track") or "filed", g["tag"], g.get("noun"), str(sp.get("hidden_by") or ""), bool(sp.get("table_like")))
            for c in seeds:
                if c["key"] == key and same_look(c["look"], sp["look"]):
                    c["members"].append((g, sp))
                    break
            else:
                seeds.append({"key": key, "look": sp["look"], "members": [(g, sp)]})
    out_ = [part for ms in asides.values() for part in split_to_limit(ms)]
    out_ += [part for c in tables if len(c["members"]) >= 2 for part in split_to_limit(c["members"])]
    return out_ + [part for c in seeds if len(c["members"]) >= 2 for part in split_to_limit(c["members"])]


def cluster_id(members: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]]) -> str:
    return "many-" + hashlib.sha1("|".join(sorted(f"{g['_id']}/{sp['id']}" for g, sp in members)).encode("utf-8")).hexdigest()[:16]


def refusal_current(group: Dict[str, Any], items: Sequence[Dict[str, Any]]) -> bool:
    """True while the pass still refuses the tag the group was made for (same sheet, tag and set). When the pass has
    since READ the tag itself, the refusal is gone and the group is not asked (it stays on record). A refusal whose
    WORDS changed (a re-read improved 9 of 14 to 12 of 14) is still a refusal: the group stays asked and is refreshed
    (`refresh_group`), never hidden."""
    return any(str(i.get("sheet")) == str(group.get("sheet_number")) and str(i.get("subject")) == str(group.get("tag"))
               and str(i.get("track") or "filed") == str(group.get("track") or "filed") for i in items)


def raw_refusals(health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """EVERY refusal item of the kind, parseable or not. `refusal_items` keeps only those whose numbers can be read (a
    group can be built only from those); whether a refusal still EXISTS is decided from this one, so a refusal whose
    words no longer parse is never mistaken for a refusal that is gone."""
    return [h for h in health or [] if h.get("kind") == KIND and h.get("sheet") and h.get("subject")]


def superseded_groups(groups: Sequence[Dict[str, Any]], health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The READY groups whose refusal is really gone: the reading is a finished one and no refusal of the kind (parseable
    or not) is left for the group's sheet and tag."""
    health = list(health or [])
    raw = raw_refusals(health)
    if not (raw or reading_finished(health)):
        return []
    return [g for g in groups if g.get("status") == READY and not refusal_current(g, raw)]


def on_the_picture(groups: Sequence[Dict[str, Any]], check: Optional[Dict[str, Any]], health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The groups of one sheet whose tags its floor picture circles. A CIRCLE IS A COUNTED TAG: a question whose refusal is gone
    counts nothing any more, and what the last reading counts is on the sheet's own check."""
    if check is None or not groups:
        return list(groups)
    gone = {g["_id"] for g in superseded_groups(groups, health)}
    return [g for g in groups if g["_id"] not in gone]


def unparseable_refusals(health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Refusals that exist but whose numbers cannot be read: nothing can be asked about them, and the screen says so."""
    ok = {id(h) for h in refusal_items(health)}
    return [h for h in raw_refusals(health) if id(h) not in ok]


def stale_groups(groups: Sequence[Dict[str, Any]], current: Dict[Tuple[str, str], str]) -> List[Dict[str, Any]]:
    """Groups built from another version of their page: `current` is {(track, sheet): the page_hash the pass reads now}.
    A re-uploaded drawing makes every group made from the old file stale (the place is asked again from the new one)."""
    out = []
    for g in groups:
        if g.get("status") in (VOID,):
            continue
        key = (str(g.get("track") or "filed"), str(g.get("sheet_number")))
        own = g.get("page_hash") or page_hash(g.get("file_hash"), g.get("page_number"))
        if key in current and current[key] != own:
            out.append(g)
    return out


def void_and_back(groups: Sequence[Dict[str, Any]], current: Dict[Tuple[str, str], str]) -> List[Dict[str, Any]]:
    """The groups with answers that were retired because another file stood in their sheet's place, and whose own drawing is
    the sheet's again."""
    return [g for g in groups if g.get("status") == VOID and g.get("void_from", READY) == READY
            and any(sp.get("answer") in (YES, NO) for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or []))
            and current.get((str(g.get("track") or "filed"), str(g.get("sheet_number"))))
            == (g.get("page_hash") or page_hash(g.get("file_hash"), g.get("page_number")))]


def reading_finished(health: Iterable[Dict[str, Any]]) -> bool:
    """True when the set-health reading is a FINISHED one: some record exists and none says the reading failed or was
    never made. A finished reading with no refusal items means the app reads every tag itself; an unavailable or
    not-yet-assessed reading says nothing about any tag, so nothing may be retired on it."""
    from lib import plan_set_health as H
    kinds = {h.get("kind") for h in health or []}
    return bool(kinds) and not (kinds & {H.SET_HEALTH_UNAVAILABLE, H.SET_HEALTH_NOT_ASSESSED})


def refusal_changed(group: Dict[str, Any], items: Sequence[Dict[str, Any]]) -> bool:
    """The pass still refuses the tag but in other words (other numbers): the group's places are out of date."""
    mine = [i for i in items if str(i.get("sheet")) == str(group.get("sheet_number"))
            and str(i.get("subject")) == str(group.get("tag"))
            and str(i.get("track") or "filed") == str(group.get("track") or "filed")]
    return bool(mine) and all(str(i.get("detail") or "") != str(group.get("refusal_detail") or "") for i in mine)


def refresh_group(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """`new` (built from the changed refusal) carrying what people already said: the answer of every place that is
    still a place, kept as given. A place that is no longer asked (the app reads it now) keeps its answer on record in
    `earlier_spots`. The last question is asked again only when what it was about has moved (_same_floor)."""
    done = {sp["id"]: sp for sp in old.get("spots") or []}
    # an answer given earlier to a place that was dropped and has come back is carried forward too: an earlier "no" is
    # never asked fresh and then silently outvoted
    for sp in old.get("earlier_spots") or []:
        if sp.get("answer") is not None:
            done.setdefault(sp["id"], sp)
    spots = []
    for sp in new.get("spots") or []:
        prev = done.pop(sp["id"], None)
        if prev and prev.get("answer") is not None:
            sp = dict(prev, look=sp.get("look"), x=sp["x"], y=sp["y"],
                      **({"hidden_by": sp["hidden_by"]} if sp.get("hidden_by") else {}),
                      **({"table_like": True} if sp.get("table_like") else {}),
                      **({"table_box": sp["table_box"]} if sp.get("table_box") else {}),
                      **({"aside": sp["aside"]} if sp.get("aside") else {}))
        elif prev:                              # tapped on the floor picture, or an answer taken back by it: still so
            sp = dict(sp, **{k: prev[k] for k in ("tapped", "said_before") if prev.get(k)})
        spots.append(sp)
    out = dict(new, spots=spots, created_at=old.get("created_at") or new.get("created_at"))
    # A PERSON'S "NO" IS NEVER OVERRIDDEN AND NEVER LOST: when a place somebody said no to is now a symbol the app read, the
    # two disagree. The place goes back among the group's places with its no kept as given (a place IN DISPUTE:
    # disputed_spots), the floor is not counted from either, and the screen asks that one place again with both readings
    # in front of the person. Their latest answer wins (answer_spot) and the earlier one stays on record.
    for sp in list(done.values()):
        if sp.get("answer") == NO and not sp.get("redecided") \
                and any(_read_hit(sp, r) for r in out.get("read_symbols") or []):
            spots.append(dict(done.pop(sp["id"])))
    out["spots"] = spots
    out["rev"] = max(int(old.get("rev") or 0), int(new.get("rev") or 0))
    left = [sp for sp in done.values() if sp.get("answer") is not None]
    looked = old.get("completeness")
    if looked and not left and _same_floor(old, out):
        out["completeness"] = looked            # the same tags, places and answers: the look that was given on them stands
        looked = None
    if left or looked:
        out["earlier_spots"] = left
        if looked:
            out["earlier_completeness"] = looked
    return out


def _same_floor(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """two readings of one drawing found the same tags, the same places to ask about and hold the same answers"""
    def what(g):
        return (sorted((round(float(r["x"])), round(float(r["y"]))) for r in g.get("read_symbols") or []),
                sorted((sp["id"], str(sp.get("answer"))) for sp in g.get("spots") or []))
    return a.get("page_hash") == b.get("page_hash") and what(a) == what(b)


def current_reader(group: Dict[str, Any]) -> bool:
    """A group made by the reader in force. One made by an older reader (its places or numbers may follow a rule since
    corrected) is neither asked, answered nor counted until the next prepare rebuilds it - its answers are kept."""
    return group.get("reader_version") == READER_VERSION


def reads_key(sheet_item: Optional[Dict[str, Any]], tag: Any) -> Optional[str]:
    """where a reading of the sheet reads this tag, as one short string (None: the reading does not say)"""
    if not sheet_item or "reads" not in sheet_item:
        return None
    at = sorted((round(float(r["x"])), round(float(r["y"]))) for r in sheet_item["reads"] or [] if str(r.get("mark")) == str(tag))
    return hashlib.sha1(repr(at).encode()).hexdigest()[:16]


def rebuild_reason(group: Optional[Dict[str, Any]], item: Dict[str, Any], reads: Optional[str] = None) -> Optional[str]:
    """ONE DECISION, EVERY PREPARE: why a group is built again from a new read of its page (None: leave it). Answers are
    carried over by refresh_group, so rebuilding is never a loss. A group is rebuilt when it does not exist or was never
    finished (pending), the pass's refusal changed or its reading reads OTHER tags in the same numbers (`reads`: reads_key),
    it was made by an older reader (reader_version), or it could not be
    asked (unmatched: the reason may be stale, a read may have failed once). Only a group that is asked and current is left."""
    if group is None or group.get("status") in (PENDING, VOID):
        return "new"
    if group.get("reader_version") != READER_VERSION:
        return "older reader"
    if refusal_changed(group, [item]):
        return "refusal changed"
    if reads and group.get("reads_key") and group["reads_key"] != reads:
        return "other tags read"
    if group.get("status") == UNMATCHED:
        return "was unmatched"
    return None


def _row_hits(nos: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """[(place, the pass's row that counts it)]: one row per place."""
    out = []
    for sp in nos:
        for r in rows:
            if r.get("record_type") not in (None, "glyph"):
                continue
            px = r.get("payload") if isinstance(r.get("payload"), dict) else r
            if px.get("count_basis") == PERSON_BASIS:
                continue
            pts_ = [px.get("label_at"), px.get("symbol_at")]
            box = px.get("symbol_bbox") or px.get("label_box")
            hit = any(p_ and abs(float(p_[0]) - sp["x"]) < 6 and abs(float(p_[1]) - sp["y"]) < 6 for p_ in pts_)
            if not hit and box:
                hit = box[0] - 3 <= sp["x"] <= box[2] + 3 and box[1] - 3 <= sp["y"] <= box[3] + 3
            if hit:
                out.append((sp, r))
                break
    return out


def _all_nos(group: Dict[str, Any], redecided: bool) -> List[Dict[str, Any]]:
    return [sp for sp in list(group.get("spots") or []) + list(group.get("earlier_spots") or [])
            if sp.get("answer") == NO and bool(sp.get("redecided")) == redecided]


def no_clashes(group: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """THE PLACES A PERSON SAID NO TO THAT THE APP'S OWN ROWS COUNT: `rows` are the pass's glyph rows of this tag on this
    page (the app's reading, not a person's). A person's "no" always wins over the app's reading, so when the two
    disagree about a place nothing is counted for the floor and the disagreement is shown (apply_to_records) - until the
    person looks again (a re-decided no is no clash)."""
    return [{"x": sp["x"], "y": sp["y"], "by": sp.get("answered_by_name"), "at": str(sp.get("answered_at") or "")}
            for sp, _r in _row_hits(_all_nos(group, False), rows)]


def redecided_no_rows(group: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The pass's rows on places a person, shown both readings, said again are NOT a tag: withdrawn from the count."""
    return [r for _sp, r in _row_hits(_all_nos(group, True), rows)]


def no_conflict_sentence(group: Dict[str, Any], clashes: Sequence[Dict[str, Any]], read_n: Optional[int] = None) -> str:
    n = len(clashes)
    counted = f"{read_n} read by the app, " if read_n is not None else ""
    return (f"{group['tag']} on the {floor_name(group.get('sheet_title'), group.get('sheet_number'))}: {counted}{n} in "
            f"dispute (a person said no to {n} place{'s' if n != 1 else ''} that the app now reads as a tag). The two "
            f"disagree, so nothing is counted for this floor until {'that place is' if n == 1 else 'those places are'} "
            f"looked at again in the app's questions")


def dispute_question(group: Dict[str, Any], clash: Dict[str, Any], info: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The question for a place in dispute whose floor no longer has a refusal to ask about (the app counts the tag itself
    and a person's no stands against one of its rows): the same single question the screen answers, built from the group
    and the clash place. None when the group cannot take the answer."""
    sp = next((x for x in group.get("spots") or [] if x.get("answer") == NO and not x.get("redecided")
               and abs(x["x"] - clash["x"]) < 6 and abs(x["y"] - clash["y"]) < 6), None)
    if sp is None or group.get("status") != READY:
        return None
    return _single_spot(group, dict(sp, _dispute=True), info or {})


#: every field an answer write sets on a group (and puts back, whole, when a later group of the same call fails)
WRITE_FIELDS = ("spots", "completeness", "earlier_completeness", "rev", "updated_at")
def unread_places(groups: Sequence[Dict[str, Any]]) -> int:
    """How many printed places the app could not read and nobody has answered: every place of a group that is asked
    (READY) or that cannot be asked (UNASKABLE) and has no answer. A group whose refusal is gone is not in `groups`.
    This is the only number the screen may give for "tags the app could not read"."""
    n = 0
    for g in groups:
        if g.get("status") in (READY, UNASKABLE):
            n += sum(1 for sp in g.get("spots") or [] if sp.get("answer") not in ("yes", "no"))
    return n


def read_by_app_sentence(group: Dict[str, Any], read_n: Optional[int] = None) -> str:
    """What to tell the people whose answers a later reading made unnecessary. Their answers are kept; none is changed."""
    spots = group.get("spots") or []
    c = _completeness(group)
    floor = floor_range_words(floor_name(group.get("sheet_title"), group.get("sheet_number")))
    many = [(len([s for s in spots if s.get("answer") == a]), w) for a, w in ((YES, "yes"), (NO, "no"), (NOT_SURE, "not sure"))]
    said = ", ".join([f"{n} {w}" for n, w in many if n] + (['"some are missing" to the last question'] if c == NO else []))
    kept = (f" The answers given here ({said}) are kept on record and not changed." if said
            else " The answers given here are kept on record and not changed." if was_answered(group) else "")
    no = [s for s in list(spots) + list(group.get("earlier_spots") or []) if s.get("answer") == NO]
    clash = (f" {len(no)} place{'s were' if len(no) != 1 else ' was'} answered no, and the app's own reading may count "
             f"{'them' if len(no) != 1 else 'it'}: where the app and a person disagree, check it on the drawing.") if no else ""
    return (f"{group['tag']} on the {floor}: the app now reads every one itself from the tag outline and the drawing's "
            f"text, so nobody has to count them.{kept}{clash}")


def was_answered(group: Dict[str, Any]) -> bool:
    """did anybody answer a question about this tag on this sheet"""
    return _completeness(group) in ANSWERS or any(s.get("answer") in ANSWERS for s in list(group.get("spots") or [])
                                                  + list(group.get("earlier_spots") or []))


# ── what a person is asked: few, ranked by what they finish ─────────────────

def floor_name(title: Any, sheet: Any) -> str:
    t = str(title or "").strip()
    t = re.sub(r"(?i)^(proposed|existing)\s+", "", t)
    t = re.sub(r"(?i)\b(?:proposed|existing)\s+(?=floors?\b)", "", t)                # "1st PROPOSED FLOOR PLAN"
    t = re.sub(r"\b(?:FLOORS?|ROOF|CELLAR|BASEMENT|BULKHEAD)\b", lambda m: m.group(0).lower(), t) if not t.isupper() else t
    t = re.sub(r"(?i)\s+plans?$", "", t).strip() or str(sheet or "this sheet")
    return t.lower() if t.isupper() else t


def rank(groups: Sequence[Dict[str, Any]], blockers: Optional[Dict[Tuple[str, str], Sequence[str]]] = None,
         batch: int = BATCH) -> Dict[str, Any]:
    """The open groups, most useful first, and the batch to show now.

    IMPACT is what a person's answers FINISH: each group finishes one floor's
    count of a tag; the last open group of a tag also finishes its WHOLE-
    BUILDING total - but only when nothing else blocks that total (`blockers`:
    {(track, tag): [reasons]}, e.g. a sheet no one has read). A group's score
    is what it finishes per spot answered, so the questions that finish the
    most with the fewest answers come first; ties by sheet.

    A batch is whole groups until it holds about `batch` spots (never a part of
    a group: a floor needs every spot). Nothing already complete, unmatched or
    voided is asked."""
    blockers = blockers or {}
    live = [g for g in groups if g.get("status") == READY and state(g) != "complete" and open_items(g)]
    by_tag: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for g in groups:
        if g.get("status") == READY:
            by_tag.setdefault((g.get("track") or "filed", g["tag"]), []).append(g)
    scored = []
    for g in live:
        key = (g.get("track") or "filed", g["tag"])
        mine_open = [x for x in by_tag[key] if state(x) != "complete"]
        asks = sum(open_items(x) for x in mine_open)
        free = not blockers.get(key)
        # the building total is finished by ALL of this tag's open groups together
        building = 1.0 if free else 0.0
        n_open = max(1, open_items(g))
        score = (1.0 + building * (n_open / max(1, asks))) / n_open
        scored.append((-score, str(g.get("sheet_number")), g["tag"], g))
    scored.sort(key=lambda t: t[:3])
    ordered = [t[3] for t in scored]
    chosen: List[Dict[str, Any]] = []
    spots = 0
    for g in ordered:
        if chosen and spots >= batch:
            break
        chosen.append(g)
        spots += open_items(g)
    out_groups = []
    for g in ordered:
        key = (g.get("track") or "filed", g["tag"])
        mine_open = [x for x in by_tag[key] if state(x) != "complete"]
        last = len(mine_open) == 1
        out_groups.append({
            "group": g, "finishes_building": bool(last and not blockers.get(key)),
            "building_blocked_by": list(blockers.get(key) or [])})
    return {"ordered": out_groups, "batch": [g["_id"] for g in chosen],
            "batch_spots": spots, "open_spots": sum(open_items(g) for g in ordered)}


def article(tag: str) -> str:
    """"an F1", "a D36": by how the first letter is said; "an 18" door", "a 30" door": by how the number is."""
    said = str(tag or "").strip()
    if said[:1].isdigit():
        return "an" if re.match(r"(?:8\d{0,2}|1[18])(?![\d,])", said) else "a"
    return "an" if said[:1].upper() in "AEFHILMNORSX" else "a"


def callout_text(group: Dict[str, Any], spot: Dict[str, Any]) -> str:
    """For a place where the tag's text is covered: the drawing's own words, quoted, and what covers them."""
    tag = group["tag"]
    letters = tag.rstrip("0123456789")
    spaced = f"{letters} {tag[len(letters):]}" if letters and tag[len(letters):] else tag
    cover = str(spot.get("hidden_by") or "")
    by = ("another label printed on top of it" if cover == "another label"
          else "other text printed on top of it" if cover == "other text" else f"the {cover} label printed on top of it")
    return f"The drawing's own text says \"{spaced}\" here, but it is covered by {by}."


def typical_words(group: Dict[str, Any]) -> str:
    lv = [str(x) for x in group.get("typical_levels") or []]
    return (f" This one drawing is for floors {', '.join(lv[:-1])} and {lv[-1]}: your answer counts for each of them."
            if len(lv) > 1 else "")


def question_text(group: Dict[str, Any], spot: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """The words on the screen. One plain question; the buttons say what each
    answer does. A place where the tag's own text is covered is asked as "is there a door here?"."""
    tag, n = group["tag"], group.get("noun") or "item"
    if spot and is_disputed(group, spot):
        where = floor_name(group.get("sheet_title"), group.get("sheet_number"))
        by = str(spot.get("answered_by_name") or "a team member")
        return {
            "question": (f"This place was named {spot['named']}; the app reads {article(tag)} {tag} {n} here. Look again:" if spot.get("named")
                         else f"You said this is not {article(tag)} {tag} {n}; the app reads one here. Look again:"),
            "where": f"{where} (sheet {group.get('sheet_number')})",
            "help": (f"{by} {'named this place ' + str(spot['named']) if spot.get('named') else 'answered No for this place'} ({when(spot.get('answered_at'))}). The app's own reading now finds a {tag} "
                     f"tag symbol on it (the green box); the yellow box marks the printed word {tag}. Look at the drawing: is "
                     f"this {article(tag)} {tag} {n}? Your answer now is the one that counts, and the earlier one stays on record."),
            "yes": f"Yes, it is {article(tag)} {tag} {n}", "no": "No, it is not (keep my no)", "not_sure": "Not sure",
        }
    if spot and spot.get("hidden_by"):
        typ = typical_words(group)
        where = floor_name(group.get("sheet_title"), group.get("sheet_number"))
        return {
            "question": f"Is there {article(n)} {n} here?",
            "where": f"{where} (sheet {group.get('sheet_number')})",
            "callout": callout_text(group, spot),
            "help": (f"The yellow box is where the drawing prints {tag}. Look at the yellow box and the wall "
                     f"around it: is there {article(n)} {n} here (a {n} swing or an opening in the wall)?{typ}"),
            "yes": f"Yes, there is {article(n)} {n}", "no": f"No {n}", "not_sure": "Not sure",
        }
    where = floor_name(group.get("sheet_title"), group.get("sheet_number"))
    typ = typical_words(group)
    if spot and spot.get("table_like"):
        return {
            "question": f"Is this {article(tag)} {tag} {n} on the plan, or a row in a table?",
            "where": f"{where} (sheet {group.get('sheet_number')})",
            "help": (f"The yellow box marks the printed word {tag}; it stands in what looks like a table or a list. If it is "
                     f"{article(tag)} {tag} tag on the drawing, answer Yes. If it is only an entry in a table or list (a row, "
                     f"a legend), answer No: it is not {article(tag)} {n} and is not counted.{typ}"),
            "yes": f"Yes, it is {article(tag)} {tag} {n} on the plan", "no": "No, it is a row in a table (not a tag)",
            "not_sure": "Not sure",
        }
    return {
        "question": f"Is this {article(tag)} {tag} {n}?",
        "where": f"{where} (sheet {group.get('sheet_number')})",
        "help": (f"The yellow box marks the printed word {tag}. Any green box is a {tag} mark "
                 f"that is already counted. Is the yellow one {article(tag)} {tag} {n} on the drawing?{typ}"),
        "yes": f"Yes, it is {article(tag)} {tag} {n}", "no": "No, it is not", "not_sure": "Not sure",
    }


def complete_text(group: Dict[str, Any]) -> Dict[str, str]:
    """ONE COMPLETENESS QUESTION PER FLOOR: the picture is the plan with every counted door and window tag circled;
    the person looks for one with no circle, and taps it."""
    where = floor_name(group.get("sheet_title"), group.get("sheet_number"))
    typ = typical_words(group)
    return {
        "question": "Are all the door and window tags on this floor circled?",
        "where": f"{where} (sheet {group.get('sheet_number')})",
        "help": (f"Every door tag that is counted has a green circle and every window tag a blue one. Make the picture "
                 f"bigger and slide over the whole plan. If a door or window tag has no circle, answer \"No\" and tap it.{typ}"),
        "yes": "Yes, every one has a circle", "no": "No, one has no circle", "not_sure": "Not sure",
    }


def would_finish(groups: Sequence[Dict[str, Any]], blockers: Optional[Dict[Tuple[str, str], Sequence[str]]],
                 items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What answering EVERY open question would complete, tag by tag: the
    tags whose WHOLE-BUILDING total would become a figure, and the tags that
    would only finish floor by floor (a sheet nobody read, or a refusal here
    that cannot be put to a person, still blocks the building). The banner is
    worded from this, never from the number of questions alone."""
    blockers = blockers or {}
    asked = {(str(g.get("track") or "filed"), str(g.get("sheet_number")), str(g.get("tag")))
             for g in groups if g.get("status") == READY}
    tags: Dict[Tuple[str, str], List[str]] = {}
    for g in groups:
        if g.get("status") == READY and state(g) != "complete" and open_items(g):
            tags.setdefault((str(g.get("track") or "filed"), str(g["tag"])), []).append(
                floor_name(g.get("sheet_title"), g.get("sheet_number")))
    building: List[str] = []
    floors_only: List[Dict[str, Any]] = []
    blocked: Dict[Tuple[str, str], List[str]] = {}
    for (track, tag), floors in sorted(tags.items(), key=lambda kv: kv[0][1]):
        why = list(blockers.get((track, tag)) or [])
        loose = sorted({str(i["sheet"]) for i in items
                        if str(i["subject"]) == tag and str(i.get("track") or "filed") == track
                        and (track, str(i["sheet"]), tag) not in asked})
        if loose:
            why.append("not every refused sheet can be put to a person: " + ", ".join(loose))
        if why:
            blocked[(track, tag)] = why
            floors_only.append({"tag": tag, "floors": floors, "why": why[0]})
        else:
            building.append(tag)
    return {"building": building, "floors_only": floors_only, "blocked": blocked}


def _and(words: Sequence[str]) -> str:
    w = list(words)
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " and " + w[-1]


def banner(open_n: int, finish: Dict[str, Any]) -> str:
    """"12 quick questions would finish the D36 and S36 counts for the whole building" - only
    what the answers would really finish."""
    if not open_n:
        return ""
    q = f"{open_n} quick question{'s' if open_n != 1 else ''}"
    b = list(finish.get("building") or [])
    f = [x["tag"] for x in finish.get("floors_only") or []]
    if b and not f:
        return f"{q} would finish the {_and(b)} counts for the whole building"
    if b and f:
        return (f"{q} would finish the {_and(b)} counts for the whole building, and the {_and(f)} "
                f"counts floor by floor")
    if f:
        return (f"{q} would finish the {_and(f)} counts floor by floor; the whole-building total "
                f"would still not be finished")
    if finish.get("some"):
        return f"{q} would add to the door and window counts"
    return ""


# ── the answers, as located rows the gate and the takeoff read ──────────────

def person_note(rows: Sequence[Dict[str, Any]]) -> str:
    """The provenance sentence for a set of located rows, '' when none was
    counted by a person. Says, floor by floor, what the app read and what a
    person added, then who - so a total says which part is whose."""
    per_group: Dict[str, Dict[str, Any]] = {}
    for r in rows or []:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        g = p.get("person_group")
        if not isinstance(g, dict):
            continue
        e = per_group.setdefault(g["id"], {"floor": g.get("floor") or "", "app": 0, "person": 0,
                                           "who": g.get("provenance") or ""})
        e["person" if p.get("count_basis") == PERSON_BASIS else "app"] += 1
    if not per_group:
        return ""
    # the tags the app read on such a floor are its own rows, on the same sheet of the same set
    on = {(str(r.get("sheet_number")), str(r["payload"].get("track") or "filed")): r["payload"]["person_group"]["id"]
          for r in rows if isinstance(r.get("payload"), dict) and isinstance(r["payload"].get("person_group"), dict)}
    for r in rows:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        gid = on.get((str(r.get("sheet_number")), str(p.get("track") or "filed")))
        if gid and not isinstance(p.get("person_group"), dict) and r.get("label"):
            per_group[gid]["app"] += 1
    segs = [f"{e['floor']}: {e['app']} read by the app, {e['person']} added by a person"
            for e in per_group.values()]
    who = list(dict.fromkeys(e["who"] for e in per_group.values() if e["who"]))
    return "; ".join(segs) + (" - " + "; ".join(who) if who else "")


def located_records(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The records plan_emit.glyph_rows writes for one confirmed group: one for
    each symbol the app read (count_basis tag_symbol) and one for each place a
    person said yes to (count_basis person)."""
    from lib import plan_tally as ptal
    tag = group["tag"]
    who = provenance(group)
    floor = floor_name(group.get("sheet_title"), group.get("sheet_number"))
    recs: List[Dict[str, Any]] = []
    gone = withdrawn_reads(group)
    for s in group.get("read_symbols") or []:
        if any(s is g_ for g_ in gone):
            continue                    # a person, shown both readings, said this is not a tag
        recs.append({
            "label_at": (s["x"], s["y"]), "label_box": tuple(s["box"]), "label_text": tag,
            "symbol_at": (s["x"], s["y"]), "symbol_bbox": tuple(s["box"]), "at_arch": None,
            "tag": tag, "unit": None, "glyph_status": ptal.RESOLVED, "placement": "refused",
            "count_confirmed": True, "count_basis": "tag_symbol",
            "how": f"count confirmed; placement not proven: counted from its {s.get('shape') or 'tag'} "
                   f"tag symbol (read by the app; the sheet's other places were counted by a person)",
            "reason": "refused: no membership map; placement not proven"})
    for s in _counted_yes(group):
        box = (s["x"] - 16, s["y"] - 9, s["x"] + 16, s["y"] + 9)
        who_s = "; ".join(f"{n}, {r}, {d}" for n, r, d in [(
            str(s.get("answered_by_name") or "a team member"), role_name(s.get("answered_by_role")),
            when(s.get("answered_at")))])
        said = (f"door type {tag} from the drawing's own text (covered on the printed sheet); "
                f"door confirmed by {who_s}") if s.get("hidden_by") else f"counted by {who_s}: {PERSON_SAYS}"
        recs.append({
            "label_at": (s["x"], s["y"]), "label_box": box, "label_text": tag,
            "symbol_at": None, "symbol_bbox": None, "at_arch": None,
            "tag": tag, "unit": None, "glyph_status": ptal.RESOLVED, "placement": "refused",
            "count_confirmed": True, "count_basis": PERSON_BASIS,
            "how": said,
            "reason": f"refused: no membership map; {said}",
            "_person": {"by": s.get("answered_by_name"), "role": role_name(s.get("answered_by_role")),
                        "at": when(s.get("answered_at")), "spot": s["id"], "provenance": who,
                        "floor": floor}})
    return recs


def _sheet_row(x: Dict[str, Any], group: Dict[str, Any], page_id: str, family: str) -> bool:
    """A located row the pass stored for this family on this group's page."""
    px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
    return (x.get("record_type") == "glyph" and str(x.get("page_id")) == page_id and px.get("family") == family
            and "label_at" in px and px.get("mech_count") is not None
            and str(px.get("track") or "filed") == group["track"])


def _withdrawn_row(x: Dict[str, Any], group: Dict[str, Any], page_id: str, family: str) -> bool:
    """The stored row of a read tag a person said is not a tag."""
    if not _sheet_row(x, group, page_id, family) or str(x.get("label")) != group["tag"]:
        return False
    at = x["payload"]["label_at"]
    return any(abs(at[0] - s["x"]) <= 2 and abs(at[1] - s["y"]) <= 2 for s in withdrawn_reads(group))


def withdraw_row(records: Sequence[Dict[str, Any]], track: str, sheet: str, mark: str, at: Dict[str, Any]
                 ) -> Tuple[List[Dict[str, Any]], int]:
    """The stored row of one counted tag, taken out, with the sheet's and the census's numbers."""
    from lib import plan_search as S
    def row(x):
        px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
        return (x.get("record_type") == "glyph" and str(x.get("sheet_number")) == sheet and "label_at" in px
                and str(px.get("track") or "filed") == track)
    gone = next((x for x in records if row(x) and str(x.get("label")) == mark
                 and abs(x["payload"]["label_at"][0] - at["x"]) <= 2 and abs(x["payload"]["label_at"][1] - at["y"]) <= 2), None)
    if gone is None:
        return list(records), 0
    family, page_id = gone["payload"].get("family"), gone.get("page_id")
    out = []
    for x in records:
        if x is gone:
            continue
        px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
        if row(x) and x.get("page_id") == page_id and px.get("family") == family and px.get("mech_count") is not None:
            x = dict(x, payload=dict(px, mech_count=int(px["mech_count"]) - 1))
        elif (x.get("record_type") == S.GLYPH_CENSUS and x.get("kind") == "family" and x.get("family") == family
              and str(x.get("track") or "filed") == track and mark in (x.get("tags") or ())):
            x = dict(x, count=int(x.get("count") or 0) - 1)
        out.append(x)
    return out, 1


def apply_to_records(records: Sequence[Dict[str, Any]], groups: Sequence[Dict[str, Any]],
                     pages: Dict[Tuple[Any, int], Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(records, applied). `records` is what server._glyph_evidence read (rows,
    censuses, set health). Each COMPLETE group whose refusal is still the pass's
    (same sheet, tag, set and words) and whose page is still in the project (its
    hash is current) is turned into located rows; the census of its family is
    raised by exactly those rows; the refusal it answers is withdrawn. Anything
    else - not sure, a spot unanswered, a changed page, a changed refusal -
    leaves the records exactly as they were.

    `pages`: {(file_hash, page_number): the page's citation fields} for the
    project's CURRENT pages."""
    from lib import plan_emit as emit
    from lib import plan_openings as op
    from lib import plan_search as S
    recs = list(records)
    applied: List[Dict[str, Any]] = []
    # a row number no row has: answers are applied in more than one call, and each goes on where the last one stopped
    next_ordinal: Dict[str, int] = {}
    for x in recs:
        if x.get("record_type") == "glyph" and int(x.get("ordinal") or 0) >= ORDINAL_BASE:
            at_ = str(x.get("page_id"))
            next_ordinal[at_] = max(next_ordinal.get(at_, 0), int(x["ordinal"]))
    # A PERSON'S "NO" ALWAYS WINS (the only place it is enforced on the takeoff): where the app's own rows count a place a
    # person said no to - whether the refusal changed, went away, or never moved - the floor's rows are withdrawn and the
    # disagreement is shown as the floor's refusal. Never counted, never "confirmed by a person".
    from lib import plan_search as _S
    blocked: set = set()
    for g in groups:
        if g.get("status") not in (READY, UNASKABLE, UNMATCHED) or not any(
                sp.get("answer") == NO for sp in list(g.get("spots") or []) + list(g.get("earlier_spots") or [])):
            continue
        page = page_of(pages, g)
        if page is None or page_hash(g.get("file_hash"), g.get("page_number")) != g.get("page_hash"):
            continue
        mine = [x for x in recs if x.get("record_type") == "glyph" and x.get("label") == g["tag"]
                and str(x.get("page_id")) == str(page.get("page_id"))
                and (x.get("payload") or {}).get("count_basis") != PERSON_BASIS]
        wrapped = [dict(x, payload=x.get("payload") or {}) for x in mine]
        clashes = no_clashes(g, wrapped)
        if not clashes:
            # a no the person made again after seeing both readings: only the app's rows on those places are withdrawn
            hit_ids = {id(x) for x, w_ in zip(mine, wrapped) if any(w_ is r for r in redecided_no_rows(g, wrapped))}
            if hit_ids:
                family = next((((x.get("payload") or {}).get("family")) for x in mine), None)
                kept = []
                for x in recs:
                    if id(x) in hit_ids:
                        continue
                    px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
                    if (x.get("record_type") == "glyph" and str(x.get("page_id")) == str(page.get("page_id")) and family
                            and px.get("family") == family and px.get("mech_count") is not None):
                        x = dict(x, payload=dict(px, mech_count=max(0, int(px["mech_count"]) - len(hit_ids))))
                    if x.get("record_type") == _S.GLYPH_CENSUS and x.get("kind") == "family" and x.get("scope") == _S.OPENING \
                            and family and x.get("family") == family and str(x.get("track") or "filed") == g["track"]:
                        x = dict(x, count=max(0, int(x.get("count") or 0) - len(hit_ids)))
                    kept.append(x)
                recs = kept
            continue
        blocked.add(g["_id"])
        gone = {id(x) for x in mine}
        sentence = no_conflict_sentence(g, clashes, len(mine))
        out_recs = []
        for x in recs:
            if id(x) in gone:
                continue
            if x.get("record_type") == "set_health" and x.get("kind") == KIND and str(x.get("sheet")) == g["sheet_number"] \
                    and str(x.get("subject")) == g["tag"] and str(x.get("track") or "filed") == g["track"]:
                continue
            out_recs.append(x)
        fam_rows = [x for x in mine]
        family = next((((x.get("payload") or {}).get("family")) for x in fam_rows), None)
        for i, x in enumerate(out_recs):
            px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
            if (x.get("record_type") == "glyph" and str(x.get("page_id")) == str(page.get("page_id")) and family
                    and px.get("family") == family and px.get("mech_count") is not None):
                out_recs[i] = dict(x, payload=dict(px, mech_count=max(0, int(px["mech_count"]) - len(mine))))
            if x.get("record_type") == _S.GLYPH_CENSUS and x.get("kind") == "family" and x.get("scope") == _S.OPENING \
                    and family and x.get("family") == family and str(x.get("track") or "filed") == g["track"]:
                out_recs[i] = dict(x, count=max(0, int(x.get("count") or 0) - len(mine)))
        out_recs.append({"record_type": "set_health", "kind": KIND, "sheet": g["sheet_number"], "subject": g["tag"],
                         "track": g["track"], "family": family or g.get("family"), "person_no_overruled": clashes,
                         "detail": f"{g['tag']} on {g['sheet_number']} ({g['track']} set): not counted - {sentence}"})
        recs = out_recs
        applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"], "count": 0, "conflict": clashes})
    for g in groups:
        if g["_id"] in blocked:
            continue
        if g.get("status") == UNASKABLE:
            page = page_of(pages, g)
            if page is None or page_hash(g.get("file_hash"), g.get("page_number")) != g.get("page_hash"):
                continue
            sentence = unaskable_sentence(g)
            for i, x in enumerate(recs):
                if (x.get("record_type") == "set_health" and x.get("kind") == KIND
                        and str(x.get("sheet")) == g["sheet_number"] and str(x.get("subject")) == g["tag"]
                        and str(x.get("track") or "filed") == g["track"]
                        and str(x.get("detail") or "") == g["refusal_detail"]):
                    recs[i] = dict(x, detail=f"{x['detail']}. {sentence}")
            continue
        if g.get("status") != READY:
            continue
        nothing = not circled_count(g)
        # A YES COUNTS WHEN IT IS GIVEN: a floor whose other places are still open, or whose last look has not been taken, adds
        # the places a person named and stays "at least" (its refusal stands) - never three answers that change nothing
        partial = state(g) != "complete" or (confirmed_count(g) is None and not nothing)
        if partial and not _counted_yes(g):
            continue
        page = page_of(pages, g)
        if page is None or page_hash(g.get("file_hash"), g.get("page_number")) != g.get("page_hash"):
            continue
        h = next((x for x in recs if x.get("record_type") == "set_health" and x.get("kind") == KIND
                  and str(x.get("sheet")) == g["sheet_number"] and str(x.get("subject")) == g["tag"]
                  and str(x.get("track") or "filed") == g["track"]
                  and (partial or str(x.get("detail") or "") == g["refusal_detail"])), None)
        if h is None:
            continue
        if not current_reader(g) and not partial and (h.get("counted") is None
                                                      or parse_numbers(h.get("detail")) != (g.get("symbols_read_n"), g.get("printed_n"))):
            continue                                    # an older reader's group stands while this reading has its very numbers
        if partial and h.get("counted") is None:
            continue
        if nothing and not partial:
            # EVERY PLACE ANSWERED "not a tag" AND NOTHING READ: the refusal is answered. A confirmed 0 only when the sheet
            # reconciles; otherwise "not found" on this floor (lib.plan_takeoff_export._not_found_lines)
            zero = confirmed_count(g)
            recs = [x for x in recs if x is not h]
            recs.append({"record_type": "set_health", "kind": NONE_CONFIRMED if zero == 0 else NONE_FOUND,
                         "sheet": g["sheet_number"], "subject": g["tag"], "track": g["track"], "family": g.get("family"),
                         "levels": op._title_levels(g), "sheet_title": g.get("sheet_title"),
                         "by": ", ".join(dict.fromkeys(str(p[0]) for p in people(g))),
                         "detail": f"{g['tag']} on {g['sheet_number']}: a person checked the places printed there; none is a tag"})
            if zero == 0:
                applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"], "count": 0,
                                "provenance": provenance(g)})
            continue
        cen = next((c for c in recs if c.get("record_type") == S.GLYPH_CENSUS and c.get("kind") == "family"
                    and c.get("scope") == S.OPENING and str(c.get("track") or "filed") == g["track"]
                    and g["tag"] in (c.get("tags") or ())), None)
        if cen is None:
            continue
        family = cen.get("family")
        located = located_records(g)
        removed = 0
        if h.get("counted") is not None:
            # the pass stored a row for every tag it read: what a person said yes to is added, and a read one a person
            # said is not a tag is taken out
            located = [r for r in located if "_person" in r]
            if partial:
                here = [x for x in recs if _sheet_row(x, g, str(page.get("page_id")), family) and str(x.get("label")) == g["tag"]]
                located = [r for r in located if not any(
                    abs(x["payload"]["label_at"][0] - r["label_at"][0]) < 6 and abs(x["payload"]["label_at"][1] - r["label_at"][1]) < 6
                    for x in here)]
                for r in located:
                    r["count_confirmed"] = False
                if not located:
                    continue
            kept = recs if partial else [x for x in recs if not _withdrawn_row(x, g, str(page.get("page_id")), family)]
            removed = len(recs) - len(kept)
            recs = kept
            if removed or not located:
                for i, x in enumerate(recs):
                    px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
                    if removed and _sheet_row(x, g, str(page.get("page_id")), family):
                        recs[i] = dict(x, payload=dict(px, mech_count=int(px["mech_count"]) - removed))
                    elif removed and x is cen:
                        recs[i] = cen = dict(x, count=int(x.get("count") or 0) - removed)
            if not located:
                recs = [x for x in recs if x is not h]
                applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"], "count": 0,
                                "provenance": provenance(g)})
                continue
        person_of = {id(r): r.pop("_person") for r in located if "_person" in r}
        if not located:
            recs = [x for x in recs if x is not h]
            applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"], "count": 0,
                            "provenance": provenance(g)})
            continue
        rows = emit.glyph_rows(
            {"records": located, "method": "sheet_scope", "fallback_reason": None,
             "registration": {"dx": 0.0, "dy": 0.0, "usable": True, "anchors": None, "refused": None},
             "refused_tags": []},
            mech=page, arch=page, family=family, pass_key=f"{g['sheet_number']}|person|{family}",
            units={"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}},
            widest_door={}, mech_count=len(located))
        # A TAG ON A SHEET DRAWN FOR SEVERAL FLOORS STANDS ON EACH OF THEM, whoever found it: the reading's own word for the
        # sheet, as its read rows carry it
        floors = typical_levels_of([x for x in recs if x.get("record_type") == "set_health"], g["track"], g["sheet_number"]) \
            or [str(x) for x in g.get("typical_levels") or []]
        for r, rec in zip(rows, located):
            # an ordinal no other row has: one per page, counted up across groups
            r["ordinal"] = next_ordinal[str(page.get("page_id"))] = next_ordinal.get(str(page.get("page_id")), ORDINAL_BASE - 1) + 1
            r["payload"].update(kind=op.KIND, opening_version=op.OPENING_VERSION, track=g["track"])
            if id(rec) in person_of:
                r["payload"][PERSON_KEY] = person_of[id(rec)]
            if len(floors) > 1:
                r["payload"]["typical_levels"] = floors
            r["payload"]["person_group"] = {"id": g["_id"], "floor": floor_name(g.get("sheet_title"), g.get("sheet_number")),
                                            "provenance": provenance(g)}
        match = [r for r in rows if S.glyph_in_census(r, cen)]
        if len(match) != len(rows):
            continue                                    # the rows would not be in the census: not applied
        # THE SHEET'S ROWS MUST NUMBER WHAT ITS READ LOCATED (plan_search._invariant:
        # payload.mech_count is one number per sheet and family): the sheet's
        # located rows are now the app's plus the ones a person counted
        extra = len(rows)
        base = 0
        out_recs = []
        for x in recs:
            if x is h and not partial:
                continue
            px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
            if (x.get("record_type") == "glyph" and str(x.get("page_id")) == str(page.get("page_id"))
                    and px.get("family") == family and "label_at" in px and px.get("mech_count") is not None
                    and str(px.get("track") or "filed") == g["track"]):
                base = int(px["mech_count"])
                x = dict(x, payload=dict(px, mech_count=base + extra))
            out_recs.append(x)
        for r in rows:
            r["payload"]["mech_count"] = base + extra
        recs = out_recs + rows
        for c in recs:
            if c.get("record_type") == S.GLYPH_CENSUS and c.get("kind") == "family" \
                    and c.get("scope") == cen.get("scope") and c.get("track") == cen.get("track") \
                    and c.get("family") == family:
                c["count"] = int(c.get("count") or 0) + len(rows)
        # THE DOORS A PERSON COUNTED HERE are no longer said to be left out (lib.plan_door_ledger)
        from lib import plan_door_ledger as pdl
        recs = pdl.answered(recs, page_id=page.get("page_id"), sheet=g["sheet_number"], track=g["track"], mark=g["tag"],
                            places=[(s["x"], s["y"]) for s in _counted_yes(g)])
        applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"],
                        "count": len(rows), "provenance": provenance(g)})
    return recs, applied


# ── the crop: the exact spot, the printed tag highlighted ───────────────────

def crop_box(page_w: float, page_h: float, x: float, y: float, *, tight: bool = False
            ) -> Tuple[float, float, float, float]:
    cw, ch = (TIGHT_W, TIGHT_H) if tight else (CROP_W, CROP_H)
    x0 = min(max(0.0, x - cw / 2), max(0.0, page_w - cw))
    y0 = min(max(0.0, y - ch / 2), max(0.0, page_h - ch))
    return (x0, y0, min(page_w, x0 + cw), min(page_h, y0 + ch))


def render_crop(page: Any, group: Dict[str, Any], spot: Dict[str, Any], *, width_px: int = 900,
                tight: bool = False) -> bytes:
    """A PNG of the spot: `page` is a lib.plan_page.PlanPage. The place asked
    about is a thick yellow box; tags the app already counted in the same view
    are green. Nothing else is drawn on the drawing."""
    from io import BytesIO
    from PIL import ImageDraw
    clip = crop_box(page.width, page.height, spot["x"], spot["y"], tight=tight)
    dpi = max(72, int(72 * width_px / (clip[2] - clip[0])))
    img = page.render(clip, dpi)
    k = img.width / (clip[2] - clip[0])
    d = ImageDraw.Draw(img)

    def rect(box, colour, w):
        x0, y0, x1, y1 = ((box[0] - clip[0]) * k, (box[1] - clip[1]) * k,
                          (box[2] - clip[0]) * k, (box[3] - clip[1]) * k)
        for i in range(w):
            d.rectangle((x0 - i, y0 - i, x1 + i, y1 + i), outline=colour)
    for s in group.get("read_symbols") or []:
        b = s["box"]
        if clip[0] - 20 <= (b[0] + b[2]) / 2 <= clip[2] + 20 and clip[1] - 20 <= (b[1] + b[3]) / 2 <= clip[3] + 20:
            rect((b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3), (22, 163, 74), 3 if tight else 4)
            if not tight:
                _chip(d, img, ((b[0] - 3 - clip[0]) * k, (b[1] - 3 - clip[1]) * k, (b[2] + 3 - clip[0]) * k, (b[3] + 3 - clip[1]) * k))
    sx, sy = spot["x"], spot["y"]
    rect((sx - 17, sy - 10, sx + 17, sy + 10), (250, 204, 21), 6)
    rect((sx - 21, sy - 14, sx + 21, sy + 14), (120, 53, 15), 2)
    if spot.get("hidden_by"):
        img = _with_callout(img, callout_text(group, spot), ((sx - clip[0]) * k, (sy - clip[1]) * k))
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _chip(d: Any, img: Any, box: Tuple[float, float, float, float]) -> None:
    """"already counted" on a green box, so a person never answers about the neighbouring door."""
    size = max(14, img.size[0] // 55)
    font = _font(size)
    text = "already counted"
    w = d.textlength(text, font=font) + size * 0.8
    h = size * 1.5
    x0 = min(max(0.0, box[0]), img.size[0] - w)
    y1 = box[1]
    y0 = y1 - h if y1 - h >= 0 else box[3]
    d.rectangle((x0, y0, x0 + w, y0 + h), fill=(22, 163, 74))
    d.text((x0 + size * 0.4, y0 + size * 0.2), text, fill=(255, 255, 255), font=font)


def _font(size: int) -> Any:
    from PIL import ImageFont
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def _with_callout(img: Any, text: str, at: Tuple[float, float]) -> Any:
    """The crop with a band under it that quotes the drawing's own text, and a thick pointer from the
    band to the yellow box. The words are in the picture so they survive a zoom, a screenshot or a print."""
    from PIL import Image, ImageDraw
    W, H = img.size
    size = max(22, W // 30)
    font = _font(size)
    probe = ImageDraw.Draw(img)
    lines: List[str] = []
    cur = ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if probe.textlength(t, font=font) <= W - 2 * size:
            cur = t
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    band = int(size * 1.4 * len(lines) + size * 1.6)
    out = Image.new("RGB", (W, H + band), (255, 247, 205))
    out.paste(img, (0, 0))
    d = ImageDraw.Draw(out)
    y = H + int(size * 0.8)
    for ln in lines:
        d.text((size, y), ln, fill=(60, 30, 5), font=font)
        y += int(size * 1.4)
    d.line((0, H, W, H), fill=(120, 53, 15), width=4)
    # the pointer: from the band up to the box, ending in an arrow head under the box
    sx, sy = at
    tip = (sx, sy + size * 0.9)
    base = (min(max(sx, size * 2), W - size * 2), H)
    d.line((base, tip), fill=(185, 28, 28), width=max(5, size // 5))
    ax, ay = tip
    d.polygon([(ax, ay - size * 0.1), (ax - size * 0.5, ay + size * 0.8), (ax + size * 0.5, ay + size * 0.8)],
              fill=(185, 28, 28))
    return out


BLUE = (37, 99, 235)
FLOOR_MARGIN_PT = 150.0


#: a tag that prints a door's width, counted by it: a green circle as a door mark has, no larger than the tag needs
WIDTH_TAG = "door width"
WIDTH_RING_PT = 14.0
BESIDE_WIDTH_PT = 18.0


def _colour_of(what: Any, family: Any, mark: Any) -> str:
    """door, window or item: what a counted tag's circle says it is. One schedule of doors AND windows is told by its marks' letter"""
    f = str(family or "").upper()
    if "DOOR" in f.split(" - ")[0] and "WINDOW" in f.split(" - ")[0] and re.match(r"W(IN)?[-. ]?\d", str(mark or "").upper()):
        return "window"
    return noun(family) if family else str(what or "item")


def width_tag_at(check: Optional[Dict[str, Any]], p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """the counted width tag a place a person spoke of is on, else None: that door is in the count by its width already"""
    for t in (check or {}).get("widths") or []:
        b = t.get("box") or [t["x"] - 9, t["y"] - 6, t["x"] + 9, t["y"] + 6]
        if b[0] - 2 <= float(p["x"]) <= b[2] + 2 and b[1] - 2 <= float(p["y"]) <= b[3] + 2:
            return t
        o = p.get("box")
        if o and o[0] <= t["x"] <= o[2] and o[1] <= t["y"] <= o[3]:
            return t
    # A DOOR'S MARK BESIDE ITS WIDTH IS THE SAME DOOR, and so is a tap that caught what stands beside the oval
    if _colour_of(None, ((check or {}).get("marks") or {}).get(p.get("mark")) or p.get("mark_family"), p.get("mark")) == "door":
        near = sorted(((t["x"] - float(p["x"])) ** 2 + (t["y"] - float(p["y"])) ** 2, i) for i, t in enumerate((check or {}).get("widths") or []))
        if near and near[0][0] < BESIDE_WIDTH_PT ** 2:
            return check["widths"][near[0][1]]
    return None


def floor_marks(groups: Sequence[Dict[str, Any]], check: Optional[Dict[str, Any]] = None
                ) -> Tuple[List[Tuple[float, float, str]], List[Tuple[float, float]]]:
    """(counted [(x, y, noun)], not counted [(x, y)]) on one sheet, from its groups and its outline check"""
    counted: List[Tuple[float, float, str]] = []
    other: List[Tuple[float, float]] = []
    marks = (check or {}).get("marks") or {}
    for g in groups:
        what = _colour_of(g.get("noun"), g.get("family"), g.get("tag"))
        for s_ in g.get("read_symbols") or []:
            b = s_["box"]
            counted.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, what))
        for s_ in g.get("spots") or []:
            if s_.get("answer") == YES:
                counted.append((float(s_["x"]), float(s_["y"]), what))
            else:
                other.append((float(s_["x"]), float(s_["y"])))
    for r in (check or {}).get("reads") or []:
        if not any(abs(r["x"] - x) < 6 and abs(r["y"] - y) < 6 for x, y, _n in counted):
            counted.append((float(r["x"]), float(r["y"]), _colour_of(r.get("noun"), marks.get(r.get("mark")), r.get("mark"))))
    # A DOOR COUNTED BY THE WIDTH PRINTED AT IT is counted: its tag has a circle like any other
    for t in (check or {}).get("widths") or []:
        counted.append((float(t["x"]), float(t["y"]), WIDTH_TAG))
    for p_ in (check or {}).get("places") or []:
        if p_.get("answer") == YES and p_.get("mark"):
            if any(abs(p_["x"] - x) < 2 and abs(p_["y"] - y) < 2 for x, y, _n in counted):
                continue
            if width_tag_at(check, p_) is not None:
                continue
            counted.append((float(p_["x"]), float(p_["y"]), _colour_of(None, marks.get(p_["mark"]) or p_.get("mark_family"), p_["mark"])))
        elif p_.get("answer") != NO:
            other.append((float(p_["x"]), float(p_["y"])))
    return counted, other


def floor_box(page: Any) -> Tuple[float, float, float, float]:
    """EVERYTHING DRAWN ON THE SHEET. A person who says "every tag has a circle" answers for the whole sheet, so the picture
    is never cut to the tags the app happens to know: one outside that cut could not be seen, and an honest yes would make
    a short count final."""
    w, h = float(page.width), float(page.height)
    boxes = [d["rect"] for d in getattr(page, "drawings", None) or [] if d.get("rect")]
    if not boxes:
        return (0.0, 0.0, w, h)
    try:
        from lib import plan_tag_symbols as pts
        boxes += [(b[1], b[2], b[3], b[4]) for b in pts.word_frame(page)[0] or []]
    except Exception:                       # the words' places are not known: the whole sheet
        return (0.0, 0.0, w, h)
    x0, y0, x1, y1 = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    got = (max(0.0, x0 - FLOOR_MARGIN_PT), max(0.0, y0 - FLOOR_MARGIN_PT), min(w, x1 + FLOOR_MARGIN_PT), min(h, y1 + FLOOR_MARGIN_PT))
    return got if got[2] - got[0] > 1 and got[3] - got[1] > 1 else (0.0, 0.0, w, h)


def circles(groups: Sequence[Dict[str, Any]], check: Optional[Dict[str, Any]] = None) -> str:
    """the circles a floor picture shows, as one short string: an answer about the picture holds for exactly these"""
    counted, _other = floor_marks(groups, check)
    return hashlib.sha1(repr(sorted((round(x), round(y), n) for x, y, n in counted)).encode()).hexdigest()[:12]


def render_floor(page: Any, group: Optional[Dict[str, Any]] = None, *, width_px: int = 3200,
                 groups: Optional[Sequence[Dict[str, Any]]] = None, check: Optional[Dict[str, Any]] = None,
                 plan_only: bool = False) -> bytes:
    """A PNG of the sheet (`plan_only`: without the empty paper round what is drawn, floor_box) with every tag counted so far circled: doors in
    green, windows in blue. Nothing else is drawn. The person looks for a tag with no circle. `page` is a
    lib.plan_page.PlanPage."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    groups = list(groups) if groups is not None else [group] if group is not None else []
    clip = (floor_box(page) if plan_only
            else (0.0, 0.0, float(page.width), float(page.height)))
    dpi = max(24, int(72 * width_px / (clip[2] - clip[0])))
    img = page.render(clip, dpi)
    k = img.width / (clip[2] - clip[0])
    d = ImageDraw.Draw(img)
    # A COUNTED PLACE MUST BE SEEN ON A PHONE: a ring FLOOR_RING_PT round it, a thick line, and a wash inside
    w = max(6, int(round(k * 2.5 if plan_only else k * 6.0)))
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    counted, uncounted = floor_marks(groups, check)

    # A RING MUST NEVER ENCLOSE A TAG THAT WAS NOT COUNTED: the ring shrinks to fit between two close tags (never below half
    # the gap), so the unread tag stands plainly outside any circle
    def ring(cx, cy, colour, r=FLOOR_RING_PT):
        for ux, uy in uncounted:
            dist = ((ux - cx) ** 2 + (uy - cy) ** 2) ** 0.5
            if dist > 0.0:
                r = min(r, max(dist - 8.0, dist * 0.5))
        x, y, r = (cx - clip[0]) * k, (cy - clip[1]) * k, r * k
        od.ellipse((x - r, y - r, x + r, y + r), fill=colour + (70,))
        for i in range(w):
            d.ellipse((x - r - i, y - r - i, x + r + i, y + r + i), outline=colour)
    for cx, cy, what in counted:
        ring(cx, cy, BLUE if what == "window" else (22, 163, 74), WIDTH_RING_PT if what == WIDTH_TAG else FLOOR_RING_PT)
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    buf = BytesIO()
    if plan_only:                           # a whole sheet is a large picture: line work needs few colours
        img = img.quantize(48, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    img.save(buf, "PNG", optimize=not plan_only)
    return buf.getvalue()


# ── the questions as the screen lists them ───────────────────────────────────

def _plural(noun: str, n: int) -> str:
    return noun if n == 1 else noun + "s"


def floor_order_key(name: Any) -> Tuple[int, str]:
    """Floors are listed in building order (2nd, 3rd, 5th to 7th): by the first floor number the name carries; a name
    with none (a roof, a cellar) goes last, in the order it came."""
    m = re.search(r"(\d+)\s*(?:st|nd|rd|th)\b", str(name or ""), re.I)
    return (int(m.group(1)) if m else 10 ** 6, "")


def floor_range_words(name: Any) -> str:
    """'5th, 6th, 7th floor' -> '5th to 7th floor' when the numbers run on without a gap; anything else is left as it is."""
    t = str(name or "")
    m = re.match(r"^((?:\d+(?:st|nd|rd|th))(?:,\s*\d+(?:st|nd|rd|th))+)\s+(floors?)$", t, re.I)
    if not m:
        return t
    parts = re.findall(r"\d+(?:st|nd|rd|th)", m.group(1), re.I)
    nums = [int(re.match(r"\d+", x).group(0)) for x in parts]
    if len(parts) < 3 or nums != list(range(nums[0], nums[0] + len(nums))):
        return t
    return f"{parts[0]} to {parts[-1]} {m.group(2)}"


def _place_label(floor: str, i: int, floors: Sequence[str]) -> str:
    """The words under one picture of a group: the floor, and which place on it when the floor has more than one."""
    same = [k for k, f in enumerate(floors) if f == floor]
    return floor if len(same) == 1 else f"{floor}, place {same.index(i) + 1}"


def _single_spot(g: Dict[str, Any], s: Dict[str, Any], info: Dict[str, Any]) -> Dict[str, Any]:
    words = question_text(g, s)
    what = f"the {floor_name(g.get('sheet_title'), g.get('sheet_number'))} count of {g['tag']}"
    if info.get("finishes_building"):
        what += f" and the whole-building total of {g['tag']}"
    return _stamp({
        "kind": "spot", "group_id": g["_id"], "spot_id": s["id"], "tag": g["tag"], "sheet": g.get("sheet_number"),
        "floor": floor_name(g.get("sheet_title"), g.get("sheet_number")),
        "question": words["question"], "where": words["where"], "help": words["help"],
        "callout": words.get("callout") or "", "hidden": bool(s.get("hidden_by")), "followup": bool(s.get("tapped")),
        "buttons": {"yes": words["yes"], "no": words["no"], "not_sure": words["not_sure"]},
        # a place IN DISPUTE is asked again as an open question: its stored no is not shown as the answer
        "answer": None if is_disputed(g, s) else s.get("answer"), "seen": answer_stamp(g, s["id"]),
        "answered_by": str(s.get("answered_by_name") or "") if s.get("answer") and not is_disputed(g, s) else "",
        **({"dispute": {"earlier_answer": NO, "by": s.get("answered_by_name"), "at": str(s.get("answered_at") or "")}}
           if is_disputed(g, s) else {}),
        "finishes": f"Answering these finishes {what}.",
        "building_blocked_by": info.get("building_blocked_by") or []}, single_kind(s), [(g["_id"], s["id"])])


def _single_complete(g: Dict[str, Any], info: Dict[str, Any]) -> Dict[str, Any]:
    cw = complete_text(g)
    what = f"the {floor_name(g.get('sheet_title'), g.get('sheet_number'))} count of {g['tag']}"
    if info.get("finishes_building"):
        what += f" and the whole-building total of {g['tag']}"
    return _stamp({
        "kind": "complete", "group_id": g["_id"], "spot_id": COMPLETE, "tag": g["tag"],
        "sheet": g.get("sheet_number"), "floor": floor_name(g.get("sheet_title"), g.get("sheet_number")),
        "question": cw["question"], "where": cw["where"], "help": cw["help"],
        "buttons": {"yes": cw["yes"], "no": cw["no"], "not_sure": cw["not_sure"]},
        "answer": (g.get("completeness") or {}).get("answer"), "seen": answer_stamp(g, COMPLETE),
        "answered_by": str((g.get("completeness") or {}).get("answered_by_name") or "") if (g.get("completeness") or {}).get("answer") else "",
        "finishes": f"This last look is what lets {what} count: a count is only as good as its list of places.",
        "building_blocked_by": info.get("building_blocked_by") or []}, "floor", floor_places([g]))


def _floor_question(mem: Sequence[Dict[str, Any]], info_of: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """one look at one floor, for every mark whose list of places it completes"""
    q = _single_complete(mem[0], info_of[mem[0]["_id"]])
    q["tap"] = True
    if len(mem) == 1:
        return q
    answers = {(g.get("completeness") or {}).get("answer") for g in mem}
    who = dict.fromkeys(str((g.get("completeness") or {}).get("answered_by_name") or "") for g in mem)
    q.update(answered_by=" and ".join(n for n in who if n) if len(answers) == 1 and answers != {None} else "")
    q.update(tag=", ".join(dict.fromkeys(g["tag"] for g in mem)), answer=answers.pop() if len(answers) == 1 else None,
             members=[{"group_id": g["_id"], "spot_id": COMPLETE, "seen": answer_stamp(g, COMPLETE),
                       "floor": q["floor"], "sheet": g.get("sheet_number")} for g in mem],
             finishes="One look settles this floor's lists of places.")
    return _stamp(q, "floors", floor_places(mem))


def finished_questions(groups: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions of the groups that are finished, one a place and the look at the floor: to see what was answered, by
    whom, and to change it. `finishes` is empty: nothing waits for them."""
    out: List[Dict[str, Any]] = []
    for g in groups:
        if g.get("status") != READY or state(g) != "complete":
            continue
        cards = [_single_spot(g, s, {}) for s in g.get("spots") or []]
        if needs_completeness(g):
            cards.append(_single_complete(g, {}))
        out += [dict(q, finishes="") for q in cards]
    return out


def _aside_words(reason: str, shape: str, layer: str, noun_: str) -> Tuple[str, str]:
    """(one, several): what the app thinks the set-aside places are, in the person's words"""
    if reason == "word_piece":
        return "a letter that is part of a word, not a tag", "letters that are parts of words, not tags"
    if reason == "legend":
        return f"an entry in a legend (a key to the tags), not a {noun_} tag", f"entries in a legend (a key to the tags), not {noun_} tags"
    if reason == "other_shape":
        tail = f"in a different shape from the {noun_} tags on the schedule, not a {noun_} tag"
        return f"a mark drawn {tail}", f"marks drawn in a different shape from the {noun_} tags on the schedule, not {noun_} tags"
    up = layer.upper()
    kind = "wall-type " if "WALL" in up else "room " if "ROOM" in up else "keynote " if "KEYNOTE" in up else ""
    if kind:
        return f"a {kind}mark, not a {noun_} tag", f"{kind}marks, not {noun_} tags"
    return f"a mark of another kind, not a {noun_} tag", f"marks of another kind, not {noun_} tags"


def _aside_question(cid: str, members, singles, info) -> Dict[str, Any]:
    """ONE QUESTION FOR ONE LOOK: "These N look like wall-type marks, not window tags. Right?" Yes excuses exactly the
    places shown (each stored as "not a tag"); No or Not sure opens them one at a time."""
    g, s = members[0]
    a = s["aside"]
    n = len(members)
    floors = [floor_range_words(floor_name(m.get("sheet_title"), m.get("sheet_number"))) for m, _sp in members]
    nouns = list(dict.fromkeys(m.get("noun") or "item" for m, _sp in members))
    noun_ = nouns[0] if len(nouns) == 1 else "door or window"
    one, several = _aside_words(a["reason"], a["shape"], a["layer"], noun_)
    tags = ", ".join(dict.fromkeys(m["tag"] for m, _sp in members))
    lead = f"These {n} look like {several}" if n > 1 else f"This looks like {one}"
    question = f"{lead}. Right?"
    help_ = ("Each yellow box marks what the app set aside. Look at every picture. Answer Yes only if NONE of them is a real "
             "tag; they are then left out of the count. If any of them is a tag, or you cannot tell, you are shown "
             "them one at a time.")
    buttons = {"yes": "Yes, none of them is a tag", "no": "No, let me look one by one",
               "not_sure": "Not sure: show me one at a time"}
    if a["reason"] == "other_shape":
        # ONLY WHAT WAS READ is stated (the shape differs); what the places ARE is asked, not guessed. The stored meaning is
        # the set-aside question's: its first button is "none of them is a tag"
        question = f"Are these {n} {noun_} tags?" if n > 1 else f"Is this a {noun_} tag?"
        help_ = (f"The schedule draws its {noun_} tags in another shape. Look at every picture. Answer No only if NONE of them "
                 f"is a tag; they are then left out of the count. If any of them is a tag, or you cannot tell, you are shown "
                 f"them one at a time.")
        buttons = {"yes": f"No, none of them is a {noun_} tag", "no": "Yes, or some are: let me look one by one",
                   "not_sure": "Not sure: show me one at a time"}
    return _stamp({
        "kind": "spot_group", "group_id": cid, "spot_id": cid, "tag": tags, "sheet": None,
        "floor": ", ".join(dict.fromkeys(floors)), "set_aside": a["reason"],
        "question": question,
        "where": f"{n} place{'s' if n != 1 else ''}: " + ", ".join(dict.fromkeys(floors)),
        "help": help_,
        "callout": "", "hidden": False,
        "buttons": buttons,
        "not_sure_opens_singles": True, "answer": None,
        "members": [{"group_id": m["_id"], "spot_id": sp["id"], "seen": answer_stamp(m, sp["id"]),
                     "floor": f, "sheet": m.get("sheet_number"), "label": f"{m['tag']} {i + 1}"}
                    for i, ((m, sp), f) in enumerate(zip(members, floors))],
        "singles": singles,
        "finishes": f"One answer settles {n} place{'s' if n != 1 else ''}.",
        "building_blocked_by": info.get("building_blocked_by") or []},
        group_kind(members), [(m["_id"], sp["id"]) for m, sp in members])


def fold_question(qs: Sequence[Dict[str, Any]], spot_of) -> Dict[str, Any]:
    """Places that do NOT look alike as one question with every picture (plan_sheet_check.fold_to_fit), each picture named by
    the tag it would be. "No" opens them one at a time."""
    members = [dict(m, tag=q["tag"], label=f"{q['tag']}, {m.get('floor') or q.get('floor')}")
               for q in qs for m in q.get("members") or [q]]
    seen: Dict[str, int] = {}
    for m in members:
        seen[m["label"]] = seen.get(m["label"], 0) + 1
    count: Dict[str, int] = {}
    for m in members:
        if seen[m["label"]] > 1:
            count[m["label"]] = count.get(m["label"], 0) + 1
            m["label"] = f"{m['label']}, place {count[m['label']]}"
    members = [{k: m.get(k) for k in ("group_id", "spot_id", "seen", "floor", "sheet", "label")} for m in members]
    singles = [s for q in qs for s in q.get("singles") or [q]]
    pairs = [spot_of(m["group_id"], m["spot_id"]) for m in members]
    tags = list(dict.fromkeys(str(q["tag"]) for q in qs))
    floors = list(dict.fromkeys(str(m["floor"]) for m in members))
    n = len(members)
    nouns = {str(g.get("noun") or "item") for g, _s in pairs}
    what = _plural(nouns.pop(), 2) if len(nouns) == 1 else "tags"
    cid = cluster_id(pairs)
    return _stamp({
        "kind": "spot_group", "group_id": cid, "spot_id": cid, "tag": ", ".join(tags), "sheet": None, "floor": ", ".join(floors),
        "question": f"Are all {n} of these {tags[0]} {what}?" if len(tags) == 1 else
                    f"Is each of these {n} places the tag written under its picture?",
        "where": f"{n} places: " + ", ".join(floors),
        "help": ("Each picture is a different place, and they do not all look alike. Look at every one. The yellow box marks the "
                 "printed tag. If any is not that tag, answer No and you will be shown them one at a time."),
        "callout": "", "hidden": bool(qs[0].get("hidden")), "not_sure_opens_singles": True,
        "buttons": {"yes": "Yes, all of them", "no": "No, let me look one by one", "not_sure": "Not sure: show me one at a time"},
        "answer": NOT_SURE if all(sp.get("answer") == NOT_SURE for _g, sp in pairs) else None,
        "members": members, "singles": singles, "finishes": f"One answer settles {n} places.",
        "building_blocked_by": list(dict.fromkeys(b for q in qs for b in q.get("building_blocked_by") or []))},
        group_kind(pairs), [(g["_id"], sp["id"]) for g, sp in pairs])


def questions_for(ordered: Sequence[Dict[str, Any]], *, in_batch: Optional[Iterable[str]] = None,
                  hold: Iterable[Tuple[str, str]] = ()) -> List[Dict[str, Any]]:
    """THE LIST THE SCREEN SHOWS, ASKING EACH THING ONCE. `ordered`: rank()'s ordered groups
    ({"group", "finishes_building", "building_blocked_by"}), most useful first. Places that look the same (same tag,
    same cover, same drawn surroundings: spot_clusters) become ONE question with every picture; the floors whose last
    floors' last questions are asked ONCE PER FLOOR (_floor_question). A place already answered is shown as it was (its own answer
    stands), and a group's own places are never merged with a different look. Each group question carries `singles`, the
    individual questions, for "No, let me look one by one"."""
    keep = set(in_batch) if in_batch is not None else None
    infos = [i for i in ordered if keep is None or i["group"]["_id"] in keep]
    groups = [i["group"] for i in infos]
    info_of = {i["group"]["_id"]: i for i in infos}
    cl_of: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], Dict[str, Any]]]] = {}
    for members in spot_clusters(groups):
        for g, sp in members:
            cl_of[(g["_id"], sp["id"])] = members
    out: List[Dict[str, Any]] = []
    done: set = set()
    for info in infos:
        g = info["group"]
        for s in g.get("spots") or []:
            members = cl_of.get((g["_id"], s["id"]))
            if not members:
                out.append(_single_spot(g, s, info))
                continue
            cid = cluster_id(members)
            if cid in done:
                continue
            done.add(cid)
            members = sorted(members, key=lambda ms: floor_order_key(floor_name(ms[0].get("sheet_title"), ms[0].get("sheet_number"))))
            singles = [_single_spot(m, sp, info_of[m["_id"]]) for m, sp in members]
            tag, noun = g["tag"], g.get("noun") or "item"
            n = len(members)
            floors = [floor_range_words(floor_name(m.get("sheet_title"), m.get("sheet_number"))) for m, _sp in members]
            covered = bool(s.get("hidden_by"))
            kind = group_kind(members)
            places = [(m["_id"], sp_["id"]) for m, sp_ in members]
            if kind.startswith("aside"):
                out.append(_aside_question(cid, members, singles, info))
                continue
            if kind == "table":
                names = ", ".join(dict.fromkeys(m["tag"] for m, _sp in members))
                where_ = ", ".join(dict.fromkeys(floor_range_words(floor_name(m.get("sheet_title"), m.get("sheet_number")))
                                                 for m, _sp in members))
                out.append(_stamp({
                    "kind": "spot_group", "group_id": cid, "spot_id": cid, "tag": names, "sheet": None, "floor": where_,
                    "table_rows": True,
                    "question": f"Are these {n} entries ({names}) tags on the plan, or rows of one table?",
                    "where": f"{n} entries that stand in one table (drawn on {where_})",
                    "help": (f"Each yellow box marks a printed {names} that stands in what looks like one table or list. If they are "
                             f"only the table's entries (rows, a legend), answer \"No, table rows\": none of them is a tag and none is "
                             f"counted. If they are all tags drawn on the plan, answer Yes."),
                    "callout": "", "hidden": False,
                    "buttons": {"yes": "Yes, all tags on the plan", "no": "No, they are table rows (not tags)",
                                "not_sure": "Not sure: show me one at a time"},
                    "all_or_none": True, "not_sure_opens_singles": True,
                    "answer": NOT_SURE if all(sp_.get("answer") == NOT_SURE for _m, sp_ in members) else None,
                    "members": [{"group_id": m["_id"], "spot_id": sp_["id"], "seen": answer_stamp(m, sp_["id"]),
                                 "floor": where_, "sheet": m.get("sheet_number"), "label": f"{m['tag']} {i + 1}"}
                                for i, (m, sp_) in enumerate(members)],
                    "singles": singles,
                    "finishes": f"One answer settles {n} entries.",
                    "building_blocked_by": info.get("building_blocked_by") or []}, kind, places))
                continue
            out.append(_stamp({
                "kind": "spot_group", "group_id": cid, "spot_id": cid, "tag": tag, "sheet": None,
                "floor": ", ".join(dict.fromkeys(floors)),
                "question": (f"Is there {article(noun)} {noun} at each of these {n} places?" if covered
                             else f"Are all {n} of these {tag} {_plural(noun, 2)}?"),
                "where": f"{n} places that look the same: " + ", ".join(dict.fromkeys(floors)),
                "help": (f"Each picture is a different place on the drawings, and they all look the same. The yellow box "
                         f"marks the printed {tag}. If every one is {article(tag)} {tag} {noun}, answer Yes once for all of them. "
                         f"If any looks different, answer No and you will be shown them one at a time."),
                "callout": "", "hidden": covered,
                "buttons": {"yes": "Yes, all of them", "no": "No, let me look one by one", "not_sure": "Not sure"},
                # "Not sure" on the group is stored on every place; read back, the group is NOT SURE (as a single place is),
                # so the screen goes on to the other questions and only comes back to it last
                "answer": NOT_SURE if all(sp.get("answer") == NOT_SURE for _m, sp in members) else None,
                "members": [{"group_id": m["_id"], "spot_id": sp["id"], "seen": answer_stamp(m, sp["id"]),
                             "floor": f, "sheet": m.get("sheet_number"),
                                             "label": _place_label(f, i, floors)}
                                            for i, ((m, sp), f) in enumerate(zip(members, floors))],
                "singles": singles,
                "finishes": f"One answer settles {n} places of {tag}.",
                "building_blocked_by": info.get("building_blocked_by") or []}, kind, places))
    # ONE COMPLETENESS QUESTION PER FLOOR, after the places asked about on it. Held while a sheet has a doubtful outline
    # or a tapped place nobody has answered (`hold`: {(set, sheet)}): the picture it would show is not finished
    held = set(hold)
    # (a floor with a place nobody has answered cannot be confirmed: its look is asked when they are, never as a question
    # whose every Yes is refused)
    waits = {(str(g.get("track") or "filed"), str(g.get("sheet_number"))) for g in (i["group"] for i in ordered)
             if g.get("status") == READY and any(s.get("answer") not in ANSWERS for s in g.get("spots") or [])}
    floors_: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for g in groups:
        key = (str(g.get("track") or "filed"), str(g.get("sheet_number")))
        if key in waits or key in held:
            continue
        if g.get("status") == READY and not held_back(g) \
                and (needs_completeness(g) or (g.get("completeness") or {}).get("answer") is not None):
            floors_.setdefault(key, []).append(g)
    for key, mem in sorted(floors_.items(), key=lambda kv: floor_order_key(floor_name(kv[1][0].get("sheet_title"), kv[0][1]))):
        # after the last place asked about on that floor
        ids = {g["_id"] for g in mem}
        last = max((i for i, q in enumerate(out) if q.get("group_id") in ids
                    or any(m["group_id"] in ids for m in q.get("members") or [])), default=len(out) - 1)
        out.insert(last + 1, _floor_question(mem, info_of))
    return out
