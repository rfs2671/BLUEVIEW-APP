"""A COUNT IS EXACT WHEN TWO DRAWINGS SAY IT (ruling 2026-12-27).

A door or window count read from the plans' tags is "at least" while the app could not look for tags it missed on a sheet. Two
readings of a schedule settle it:
  a) a schedule that lists every door under a number of its own: every number it lists for the floor is read on that floor's plan
     once, and no number is read there that it does not list;
  b) a type mark with a quantity: the tags read on the plans are as many as the schedule prints, for the floor or for the set.

`facts` is what the pass knows of the schedules and of the plans (written on the sheets' own health items, never a new item);
`settle` compares it with the rows as they stand now, people's answers in them, and lifts "at least" only from the counts that agree
and that nothing else holds open. A count that was already exact is not touched. Pure functions, no database."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

#: where the facts stand on a sheet's health item, and the words a settled row carries
FACTS, EXACT, EXACT_ANY = "schedule_says", "exact", "exact_any"
#: health that says a sheet of plans was not read whole, whatever the marks
_OPEN_SHEET = ("tag_outline_unread",)
_CHANGED = "read_after_counts"
#: a sheet that could not be read, and the steps of the reading that find its tags
NOT_READ, _TAG_STEPS = "sheet_not_read", ("plan", "tags", "door", "rooms", "file", "sheet")
#: how many numbers of a floor must stand on its plan before the schedule's own heading vouches for the plan's title
_VOUCH = 3


def levels_in(text: Any) -> List[str]:
    from lib.plan_sheet_roles import title_levels
    return list(title_levels(str(text or "")))


def levels_of(page: Dict[str, Any]) -> List[str]:
    """The floors a plan was read for: a typical plan's, a viewport's own, or its title's."""
    said = page.get("sheet_reading") or {}
    if page.get("typical_levels"):
        return [str(v) for v in page["typical_levels"]]
    if said.get("level") is not None:
        return [str(said["level"])]
    return [str(v) for v in said.get("levels") or []] or levels_in(page.get("sheet_title"))


# ── what the pass knows ────────────────────────────────────────────────────

def _why_not(f: Dict[str, Any]) -> str:
    if f.get("why_not") or f.get("picture"):
        return str(f.get("why_not") or "it was read from a picture")
    if f.get("total_disagrees"):
        return "its printed total is not what was read from it"
    if f.get("types_disagree"):
        return "its count by type is not what its rows add up to"
    if f.get("odd_rows") or f.get("left") or f.get("ambiguous") or f.get("picture_marks") or f.get("two_rows"):
        return "a row of it was not read"
    return ""


def family_facts(fams: Dict[str, Dict[str, Any]], schedules: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{"name", "kind", "sheet", "why_not", "numbered", "rows": [[mark, [floors], quantity, type, width, height]], "by_type"}]"""
    from lib import plan_schedule_any as psa
    out = []
    for name, f in sorted(fams.items()):
        if f.get("kind") not in ("door", "window"):
            continue
        mine = [s for s in schedules if psa._CONTINUED.sub("", re.sub(r"\s+", " ", str(s.get("name") or "")).strip().upper()) == name]
        listed = list(dict.fromkeys([*(f.get("tags") or []), *(f.get("numeric") or []), *[t for t, _w in f.get("unproven") or []]]))
        places: Dict[str, List[str]] = defaultdict(list)
        for s in mine:
            for mark, place in s.get("row_places") or []:
                places[str(mark)].append(place)
        entries: Dict[str, Dict[str, Any]] = {}
        tables: Counter = Counter()                         # in how many tables of this name a mark stands
        for s in mine:
            read = psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]
            tables.update({e["mark"] for e in read})
            for e in read:
                entries.setdefault(e["mark"], e)
        digits = [t for t in listed if t.isdigit()]
        qty = f.get("qty") or {m: int(n) for m, n in (f.get("printed_qty") or {}).items() if str(n).isdigit()}
        numbered = len(digits) >= 3 and 2 * len(digits) > len(listed) and all(len(t) >= 3 for t in digits) \
            and all(int(n) == 1 for n in qty.values())
        if not numbered and not qty:
            continue
        rows = []
        for t in listed:
            e = entries.get(t) or {}
            here = places.get(t) or [""]
            # under two headings, or in two tables: whether a quantity is a floor's or the building's is not said, so it settles nothing
            many = len(here) > 1 or tables[t] > 1
            rows.append([t, levels_in(here[0]) if len(here) == 1 else [], None if many else qty.get(t), e.get("type"), e.get("width_said") or e.get("size_text"),
                         e.get("height_said"), here[0] if len(here) == 1 else ""])
        by_type = [r for s in mine for r in s.get("type_counts") or []]
        out.append({"name": name, "kind": f["kind"], "sheet": f.get("sheet"), "why_not": _why_not(f), "numbered": numbered, "rows": rows,
                    **({"by_type": by_type} if by_type else {})})
    return out


def facts(fams: Dict[str, Dict[str, Any]], schedules: Sequence[Dict[str, Any]], read: Sequence[Tuple[str, Dict[str, Any]]],
          unread: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """`read`: (sheet, page) of every plan whose doors and windows were read; `unread`: the plans the pairing refused, beside every other page
    of the set that may be one (lib.plan_unread_sheets)."""
    families = family_facts(fams, schedules)
    if not families:
        return None
    from lib import plan_title_block as ptb
    from lib import plan_unread_sheets
    try:
        alone = {s for _f, s in ptb.single_source_floors(pages)}
    except Exception:                                       # titles that cannot be compared prove nothing
        alone = {str(p.get("sheet_number") or "") for _s, p in read}

    def proven(p: Dict[str, Any]) -> str:
        status = str((p.get("title_read") or {}).get("status") or "")
        return "" if status not in ("settled", "single") else "alone" if str(p.get("printed_sheet_number") or p.get("sheet_number") or "") in alone else "yes"
    planned = {lv for p in pages if re.search(r"(?i)\bPLANS?\b", str(p.get("sheet_title") or "")) for lv in levels_in(p.get("sheet_title"))}
    return {"families": families, "sheets": [[s, levels_of(p), proven(p)] for s, p in read],
            "unread": [list(u) for u in plan_unread_sheets.unread(pages, [p for _s, p in read], unread)], "levels": sorted(planned)}


def put(health: Sequence[Dict[str, Any]], got: Optional[Dict[str, Any]], kind: str) -> None:
    """The facts, on the first sheet's own item of this reading."""
    if got:
        item = next((h for h in health if h.get("kind") == kind), None)
        if item is not None:
            item[FACTS] = got


# ── what the rows say of it ────────────────────────────────────────────────

def _track(x: Dict[str, Any]) -> str:
    return str(x.get("track") or "filed")


def _floor_of_number(mark: str, floors: Sequence[str]) -> Optional[str]:
    if len(floors) == 1:
        return floors[0]
    return None


class _Read:
    """One drawing set's facts beside its rows."""

    def __init__(self, got: Dict[str, Any], rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]], check: str, refused: str, unlisted: str):
        self.got, self.rows = got, rows
        self.sheets = {s: ([str(v) for v in lv], ok) for s, lv, ok in got.get("sheets") or []}
        self.unread = [(s, [str(v) for v in lv]) for s, lv in got.get("unread") or []]
        self.at: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            self.at[str(r.get("label"))].append(r)
        self.shut: Set[Tuple[str, str]] = set()             # (sheet, mark) something else holds open; mark "" is every mark
        self.strange: Dict[str, List[str]] = defaultdict(list)
        for h in health:
            sheet = str(h.get("sheet"))
            if h.get("kind") == refused:
                self.shut.add((sheet, str(h.get("subject"))))
            elif h.get("kind") == NOT_READ and str(h.get("subject") or "plan").split()[0] in _TAG_STEPS:
                self.unread.append((sheet, self.sheets[sheet][0] if sheet in self.sheets else levels_in(h.get("sheet_title"))))
            elif h.get("kind") in _OPEN_SHEET:
                self.shut.add((sheet, ""))
            elif h.get("kind") == unlisted and not (h.get("said_no") or h.get("another_thing")):      # (what is no door's tag)
                self.strange[sheet].append(str(h.get("family") or h.get("noun") or ""))
            elif h.get("kind") == check:
                if h.get("open", len(h.get("places") or [])):
                    self.shut.add((sheet, ""))
                self.shut.update((sheet, str(d.get("mark"))) for d in h.get("doubts") or [])
        self.vouched: Set[str] = set()

    def closed(self, sheet: str, mark: str) -> bool:
        return (sheet, "") in self.shut or (sheet, mark) in self.shut

    def titled(self, sheet: str) -> bool:
        ok = self.sheets.get(sheet, ([], ""))[1]
        return ok == "yes" or ok == "alone" and sheet in self.vouched

    def times(self, r: Dict[str, Any]) -> int:
        return len((r.get("payload") or {}).get("typical_levels") or [None])


def _sheet(r: Dict[str, Any]) -> str:
    return str(r.get("sheet_number"))


def _numbered(s: _Read, fam: Dict[str, Any], vouch: bool) -> Dict[str, Tuple[List[str], str]]:
    """{floor: (its marks, its sheet)} of the floors whose every number is read once, on their own plan, and nothing else is."""
    mine = {str(r[0]) for r in fam["rows"]}
    under = {str(m): _floor_of_number(m, lv) for m, lv, *_ in fam["rows"]}
    here = {m: s.at.get(m) or [] for m in mine}
    # the numbers' own floors, where no heading says them: 201 is on the 2nd floor, if that is so of every number read
    digits = [m for m in mine if m.isdigit()]
    if all(under[m] in (None, str(int(m) // 100)) for m in digits) and all(
            str(int(m) // 100) in s.sheets.get(_sheet(r), ([], ""))[0] for m in digits for r in here[m]):
        under.update({m: str(int(m) // 100) for m in digits if under[m] is None})
    lost = [m for m in mine if under[m] is None]
    if any(len(here[m]) != 1 for m in lost):                # a number with no floor that is not read may be this floor's
        return {}
    for m in lost:
        lv = s.sheets.get(_sheet(here[m][0]), ([], ""))[0]
        under[m] = lv[0] if len(lv) == 1 else None
    out: Dict[str, Tuple[List[str], str]] = {}
    for floor in sorted({f for f in under.values() if f}):
        listed = [m for m in sorted(mine) if under[m] == floor]
        plans = [sh for sh, (lv, _ok) in s.sheets.items() if floor in lv]
        on = {str(r.get("label")) for m in mine for r in here[m] if _sheet(r) in plans}
        if not plans or any(len(s.sheets[p][0]) != 1 for p in plans) or any(not lv or floor in lv for _sh, lv in s.unread):
            continue
        if any(len(here[m]) != 1 or _sheet(here[m][0]) not in plans or s.times(here[m][0]) != 1 for m in listed) or on - set(listed):
            continue
        if any(not w or fam["kind"] in w.lower() for p in plans for w in s.strange.get(p, [])):
            continue
        if vouch:
            out[floor] = (listed, ", ".join(plans))
            continue
        if all(s.titled(p) for p in plans) and not any(s.closed(p, m) for p in plans for m in listed):
            out[floor] = (listed, ", ".join(plans))
    return out


def _whole_set_read(s: _Read) -> bool:
    """Every floor the set names has a plan whose tags were read."""
    named = set(s.got.get("levels") or []) | {str(v) for f in s.got["families"] for r in f["rows"] for v in r[1]}
    return not s.unread and named <= {lv for lvs, _ok in s.sheets.values() for lv in lvs}


def _thing(kind: str, n: int) -> str:
    return kind if n == 1 else f"{kind}s"


#: what the ledger of a sheet's doors (lib.plan_door_ledger._why) may hold against a tag that says nothing of whether the door is there: the
#: drawing at the tag was not made out, or a door with no tag is drawn near it
_NOT_MADE_OUT = re.compile(r"\d+ more (?:tags? stands? where no door could be read|(?:is|are) at a door drawn another way|"
                           r"doors? (?:is|are) drawn beside these tags with no tag)|\d+ of them (?:is at a door|are at doors) that could not be read")


def _kept(records: List[Dict[str, Any]], numbers: Set[Tuple[str, str, str]]) -> List[Dict[str, Any]]:
    """A NUMBER THE SCHEDULE LISTS ONCE AND ITS FLOOR'S PLAN PRINTS ONCE IS A DOOR, though the app cannot make out the drawing at the tag:
    `numbers` {(set, sheet, mark)} are no longer held by the ledger for that alone. Any other reason holds them as before."""
    def free(track, sheet, row) -> bool:
        return row["row"][0] == "mark" and (track, sheet, str(row["row"][1])) in numbers and row.get("tags") == 1 and not row.get("doubt") \
            and bool(row.get("why")) and all(_NOT_MADE_OUT.fullmatch(str(w)) for w in row["why"])
    freed: Set[Tuple[str, str, str]] = set()
    out = []
    for h in records:
        if h.get("record_type") == "set_health" and h.get("ledger"):
            leds = []
            for led in h["ledger"]:
                t, sheet = str(led.get("track") or _track(h)), str(led.get("sheet"))
                go = [x for x in led.get("rows") or [] if free(t, sheet, x)]
                freed |= {(t, sheet, str(x["row"][1])) for x in go}
                leds.append(dict(led, rows=[x for x in led["rows"] if x not in go]) if go else led)
            h = dict(h, ledger=leds)
        out.append(h)
    # (the sheet's own note that such a tag "is in no sure number" goes with it)
    return [h for h in out if not (h.get("record_type") == "set_health" and h.get("kind") == "tags_counted_from_plans" and h.get("subject")
                                   and (_track(h), str(h.get("sheet")), str(h["subject"])) in freed and "in no sure number" in str(h.get("detail")))]


def _settled(s: _Read, numbers: Optional[Set[Tuple[str, str]]] = None) -> Dict[int, Tuple[str, str]]:
    """{id(row): (its floor's words, the whole count's words)} of the rows two drawings agree on; `numbers` takes (sheet, mark) of the
    doors that have a number of their own."""
    fams = [f for f in s.got.get("families") or [] if not f.get("why_not")]
    # a plan's title that no other sheet repeats is vouched for by a schedule that lists that floor's numbers under its name
    for f in fams:
        if f.get("numbered"):
            said = {lv for r in f["rows"] for lv in r[1]}
            for floor, (listed, plans) in _numbered(s, f, True).items():
                if floor in said and (len(listed) >= _VOUCH or len(_numbered(s, f, True)) > 1):
                    s.vouched |= set(plans.split(", "))
    out: Dict[int, Tuple[str, str]] = {}
    for f in fams:
        kind = f["kind"]
        rows_of = lambda m: [r for r in s.at.get(str(m)) or [] if str((r.get("payload") or {}).get("family")) == f["name"]]       # noqa: E731
        if f.get("numbered"):
            for _floor, (listed, _plans) in _numbered(s, f, False).items():
                n = len(listed)
                words = (f"the {kind} schedule lists this one {kind} for the floor, read once on its plan" if n == 1 else
                         f"the {kind} schedule lists the same {n} {kind}s for the floor, each read once on its plan")
                for m in listed:
                    for r in rows_of(m):
                        out[id(r)] = (words, words)
                        if numbers is not None:
                            numbers.add((_sheet(r), str(m)))
            continue
        for m, floors, qty, *_ in f["rows"]:
            on = rows_of(m)
            if not qty or not on or sum(s.times(r) for r in on) != int(qty) or any(s.closed(_sheet(r), str(m)) for r in on):
                continue
            sheets = {_sheet(r) for r in on}
            if any(not s.titled(x) for x in sheets):
                continue
            if len(floors) > 1:                             # "2ND THRU 4TH FLOOR": of each, or of all of them? It does not say
                continue
            if floors:                                      # the quantity stands under one floor's heading
                plans = [x for x, (lv, _ok) in s.sheets.items() if set(lv) & set(floors)]
                if not sheets <= set(plans) or any(not lv or set(lv) & set(floors) for _x, lv in s.unread):
                    continue
                if any(s.closed(x, str(m)) or not s.titled(x) for x in plans):      # another plan of the floor still has a tag in doubt
                    continue
            elif not _whole_set_read(s) or any(s.closed(x, str(m)) or not s.titled(x) for x in s.sheets):
                continue
            n = int(qty)
            words = f"the {kind} schedule gives the same quantity: {n}" + ("" if floors else " in the whole building")
            for r in on:
                out[id(r)] = (words, words)
    return out


def settle(records: Sequence[Dict[str, Any]], *, check: str, refused: str, unlisted: str, not_read: Iterable[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The records with "at least" lifted from every count two drawings agree on. Only a row that is open is changed."""
    facts_of = {_track(h): h[FACTS] for h in records if h.get("record_type") == "set_health" and h.get(FACTS)}
    if not facts_of or any(h.get("record_type") == "set_health" and h.get("kind") == _CHANGED for h in records):
        return list(records)

    def is_row(r: Dict[str, Any]) -> bool:
        px = r.get("payload")
        return r.get("record_type", "glyph") == "glyph" and isinstance(px, dict) and px.get("kind") == "opening" and bool(r.get("label"))
    done: Dict[int, Tuple[str, str]] = {}
    numbers: Set[Tuple[str, str, str]] = set()
    for track, got in facts_of.items():
        rows = [r for r in records if is_row(r) and _track(r["payload"]) == track and r.get("glyph_status") == "resolved"]
        health = [h for h in records if h.get("record_type") == "set_health" and _track(h) == track]
        s = _Read(got, rows, health, check, refused, unlisted)
        s.unread += [(str(r.get("sheet_number")), levels_in(r.get("sheet_title"))) for r in records if isinstance(r.get("payload"), dict)
                     and r["payload"].get("refusal") and r["payload"].get("role") in ("opening", "architectural") and _track(r["payload"]) == track]
        mine: Set[Tuple[str, str]] = set()
        done.update(_settled(s, mine))
        numbers |= {(track, sheet, m) for sheet, m in mine}
    out = []
    for r in records:
        words = done.get(id(r))
        px = r.get("payload") or {}
        if words and (px.get("open") or px.get("open_any")):
            r = dict(r, payload=dict({k: v for k, v in px.items() if k not in ("unlooked", "unlooked_any", "alone", "alone_any")},
                                     open=False, open_any=False, **{EXACT: words[0], EXACT_ANY: words[1]}))
        out.append(r)
    return _kept(out, numbers) if numbers else out


def said(rows: Sequence[Dict[str, Any]], whole: bool) -> str:
    """Why a count is exact, when every row of it is and nothing opened one since; and what is drawn beside it with no tag."""
    px = [r["payload"] for r in rows if isinstance(r.get("payload"), dict)]
    key = EXACT_ANY if whole else EXACT
    if not px or not all(p.get(key) and not p.get("open_any" if whole else "open") for p in px):
        return ""
    words = "; ".join(dict.fromkeys(str(p[key]) for p in px))
    n = max(int(p.get("untagged_any" if whole else "untagged") or 0) for p in px)
    return words + (f"; {n} more {'is' if n == 1 else 'are'} drawn with no tag the app can read and {'is' if n == 1 else 'are'} not in this number" if n else "")


# ── a schedule that numbers every door: one line per type ─────────────────

_WHY = re.compile(r"the (?:door|window) schedule lists (?:this one|the same \d+) (?:doors?|windows?) for the floor, (?:each )?read once on its plan")


def _inches(said: Any) -> str:
    """3' - 0" and 3'-0'' are one size: 3'-0"."""
    s = re.sub(r"''|\u201d|\u2033", '"', str(said or "").strip())
    return re.sub(r"\s*-\s*", "-", s.replace("\u2019", "'").replace("\u2032", "'"))


def _size(row: Sequence[Any]) -> Tuple[str, str]:
    return _inches(row[4]), _inches(row[5])


def _by_inches(size: Tuple[str, str]):
    from lib.plan_schedule_any import length
    def one(said):
        try:
            return float(length(said, "") or 0)
        except Exception:                                   # (a size the app cannot measure is put by its words)
            return 0.0
    return [one(s) for s in size], size


def _sizes_said(sizes: Sequence[Tuple[str, str]]) -> str:
    """5'-0" x 7'-0" / 8'-0": every size of the type, one side said once when all have it; "" when a size is not read."""
    sizes = sorted(dict.fromkeys(sizes), key=_by_inches)
    if any(not w and not h for w, h in sizes):
        return ""
    both = lambda s: " x ".join(x for x in s if x)          # noqa: E731
    ws, hs = list(dict.fromkeys(w for w, _h in sizes)), list(dict.fromkeys(h for _w, h in sizes))
    if len(sizes) == 1:
        return both(sizes[0])
    if len(ws) == 1 and all(hs):
        return both((ws[0], " / ".join(hs)))
    if len(hs) == 1 and all(ws):
        return both((" / ".join(ws), hs[0]))
    return "; ".join(both(s) for s in sizes)


def _number_order(m: str):
    return (not m.isdigit(), int(m) if m.isdigit() else 0, m)


def by_type(lines: Sequence[Any], records: Sequence[Dict[str, Any]], set_labels: Dict[Any, str], trade: str) -> List[Any]:
    """The takeoff's lines with every numbered door on the line of its type: how many, each size with its own count, and the numbers.
    A number whose type was not read keeps its own line. The numbers are added up, none twice, and no other line is touched."""
    rows: Dict[Tuple[str, str], Dict[str, List[Any]]] = {}
    for h in records:
        for f in (h.get(FACTS) or {}).get("families") or [] if h.get("record_type") == "set_health" else ():
            if f.get("numbered"):
                label = set_labels.get(h.get("track")) or set_labels.get(_track(h)) or ""
                rows[(label, f["name"])] = {str(r[0]).upper(): r for r in f["rows"] if str(r[3] or "").strip()}
    if not rows:
        return list(lines)

    def row_of(ln):
        got = rows.get((ln.set_label, ln.item)) or (next(iter(rows.values())) if len(rows) == 1 and next(iter(rows))[0] == "" and next(iter(rows))[1] == ln.item else None)
        return (got or {}).get(str(ln.tag).upper()) if ln.trade == trade and ln.qty is not None else None
    # what the schedule lists of the type and no plan prints: said on the type's own line, with the numbers
    there = {(ln.set_label, ln.item, str(ln.tag).upper()) for ln in lines if ln.scope == "Building" and row_of(ln) is not None}
    lost: Dict[Tuple, List[str]] = {}
    for (label, name), by_mark in rows.items():
        for m, r in by_mark.items():
            if (label, name, m) not in there and any(k[:2] == (label, name) for k in there):
                lost.setdefault((label, name, str(r[3]).strip().upper()), []).append(m)
    doubted = {str(h.get("subject")).upper() for h in records if h.get("record_type") == "set_health" and h.get("subject")}     # seen there, not counted
    doubted |= {str(x["row"][1]).upper() for h in records if h.get("record_type") == "set_health" for led in h.get("ledger") or []
                for x in led.get("rows") or [] if x["row"][0] == "mark" and x.get("drop")}
    groups: Dict[Tuple, List[Any]] = {}
    out: List[Any] = []
    for ln in lines:
        r = row_of(ln)
        if r is None:
            out.append(ln)
            continue
        key = (ln.set_label, ln.item, str(r[3]).strip().upper(), ln.scope, ln.level, ln.unit)
        if key not in groups:
            groups[key] = []
            out.append(key)
        groups[key].append((ln, r))
    order = iter(sorted(groups, key=lambda k: (k[0], k[1], [(not x.isdigit(), int(x) if x.isdigit() else 0, x) for x in re.findall(r"\d+|\D+", k[2])])))
    # (a line of its own kind of tuple is told from a group's key by its type)
    return [_one_line(k := next(order), groups[k], lost.get(k[:3], []) if k[3] == "Building" else (), doubted) if type(x) is tuple else x for x in out]


def _one_line(key: Tuple, mine: Sequence[Tuple[Any, Sequence[Any]]], lost: Sequence[str] = (), doubted: Iterable[str] = ()) -> Any:
    mine = sorted(mine, key=lambda x: _number_order(str(x[1][0])))
    first, n = mine[0][0], sum(ln.qty for ln, _r in mine)
    kind = "window" if "WINDOW" in first.item.upper() else "door"
    count: Counter = Counter()
    for ln, r in mine:
        count[_size(r)] += ln.qty
    sized = "" if len(count) < 2 else "; ".join(
        f"{_num(c)} {'is' if c == 1 else 'are'} {' x '.join(x for x in s if x) or 'of a size the app could not read'}" for s, c in sorted(count.items(), key=lambda x: _by_inches(x[0])))
    least = bool(lost) or any(ln.minimum for ln, _r in mine)
    said = list(dict.fromkeys(p for ln, _r in mine for p in str(ln.check or "").split("; ") if p and not _WHY.fullmatch(p)))
    exact = not least and all(_WHY.search(str(ln.check or "")) for ln, _r in mine)
    why = "" if not exact else f"the {kind} schedule lists this one {kind} of the type, read once on its floor's plan" if n == 1 else (
        f"the {kind} schedule lists the same {_num(n)} {kind}s of this type, each read once on its floor's plan")
    numbers = ", ".join(str(r[0]) for _ln, r in mine)
    for some, what in (([m for m in lost if m not in doubted], "not found on the plans"), ([m for m in lost if m in doubted], "not counted")):
        if some:
            said.append(f"{len(some)} more of this type {'is' if len(some) == 1 else 'are'} in the {kind} schedule and {'was' if len(some) == 1 else 'were'} "
                        f"{what}: {', '.join(sorted(some, key=_number_order))}")
    join = lambda k: "; ".join(dict.fromkeys(x for ln, _r in mine for x in str(getattr(ln, k) or "").split("; " if k == "source" else ", ") if x))     # noqa: E731
    return first._replace(tag=key[2], qty=n, sheets=join("sheets").replace("; ", ", "), source=join("source"), minimum=least,
                          check="; ".join(x for x in [why, *said] if x), size=_sizes_said([_size(r) for _ln, r in mine]), sizes=sized, numbers=numbers,
                          sentence=f"{'At least ' if least else ''}{_num(n)} {_thing(kind, n)} of type {key[2]}: {numbers}")


def _num(n: Any) -> Any:
    return int(n) if float(n).is_integer() else n
