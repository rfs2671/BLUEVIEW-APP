"""COUNTED ON THE PLANS: A NUMBER THAT STANDS THOUGH NO SECOND DRAWING GIVES IT (ruling 2026-12-31, on the ruling of 2026-12-14 that a
proven tag count is confirmed).

A door or window count is one of three:
  1. two drawings agree, a schedule gives the number, or a person looked (lib.plan_schedule_exact, lib.plan_elevation_marks);
  2. COUNTED ON THE PLANS: nothing on the plans speaks against it and nothing of them is unread, only a second drawing is missing. The
     number stands without "at least", and one line says what it rests on (`WORDS`). It never says that two drawings agree;
  3. at least: something is unread, unclear, open or in contradiction, and that is the reason that is said.

THE SECOND IS EARNED, NEVER ASSUMED. Of every plan of the floor that has the mark, all of these are proven, or the count stays "at least"
and says which one is not:
  -) a schedule that was read lists the mark: the outline alone does not prove what it is;
  a) nothing else holds the count open: no tag outline without a readable tag, no tag printed more often than it was read, no door drawn
     with no tag, no doubt, no contradiction with the elevations, and none of them left unmatched;
  b) the outline this kind of tag is drawn in is known, and the tags read on the sheet stand in it;
  c) the sheet's title names its floor, and a second source gives the same name;
  d) the sheet shows the whole floor, and no other plan that may show the floor is unread or without a floor in its title;
  e) the plan draws none of the type without its tag: the drawing that stands at its tags stands nowhere else (lib.plan_drawn_alike), or,
     for doors, every door drawn on the sheet was read and each has its tag (lib.plan_door_ledger).
A building's number takes the weakest of its floors', and needs every floor the drawings name to have been read.

`facts` is written in the pass, on the first sheet's own item; `settle` holds it against the rows as they stand now. No database."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

FACTS = "plans_say"
#: on a row: its sheet's number (the set's) stands on the plans; why it does not
PLANS, PLANS_ANY, WHY, WHY_ANY = "on_plans", "on_plans_any", "plans_why", "plans_why_any"
WORDS = "Counted on the plans. The app found no second drawing that gives the number"
#: a sheet titled with one of these shows a part of a floor
_PART = re.compile(r"\b(?:PART|PARTIAL|WING|ZONE|SECTOR|SEGMENT|HALF|SIDE|AREA|EAST|WEST|NORTH|SOUTH|ENLARGED|\d+\s*OF\s*\d+)\b", re.I)
_TAGS = "tags_counted_from_plans"
#: why a count of doors that are drawn and have no tag (an elevator's, a closet's by its printed width) never stands on the plans
NO_TAGS = "these doors have no tag, and the app found no second drawing that gives the number"


#: ... nor of a mark no schedule lists: its outline alone does not prove what it is (ruling 2026-12-31)
NOT_LISTED = "no schedule lists this mark"
#: where the reading proved nothing of the plans themselves, no other drawing closes what they may miss
NOT_CHECKED = "the app did not check the plans for doors and windows it may have missed"


# ── what the pass knows ────────────────────────────────────────────────────

def title_proven(page: Dict[str, Any], alone: Sequence[str]) -> bool:
    """The sheet's title names its floor, and two sources say so: two on the sheet, or one and a plan of another trade for that floor."""
    from lib import plan_title_block as ptb
    status = str((page.get("title_read") or {}).get("status") or "")
    if status == ptb.SETTLED:
        return True
    return status == ptb.SINGLE and not ptb.from_caption(page) and str(page.get("sheet_number") or "") not in alone \
        and str(page.get("printed_sheet_number") or page.get("sheet_number") or "") not in alone


def floors_named(title: Any, levels_in: Callable[[Any], List[str]]) -> List[str]:
    """The floors with rooms a plan's title names. The pipes under the lowest floor are no cellar where the title does not say cellar, and
    the framing of a bulkhead is what stands over the roof plan, which shows its doors."""
    said = str(title or "")
    if not re.search(r"(?i)\bPLANS?\b", said):
        return []
    over = {"bulkhead", "elevator_bulkhead"} if re.search(r"(?i)\bFRAMING\b", said) else set()
    under = {"cellar"} if re.search(r"(?i)\bUNDER\s*-?GROUND\b", said) and not re.search(r"(?i)\b(?:CELLAR|BASEMENT)\b", said) else set()
    return [lv for lv in levels_in(said) if str(lv) not in over | under]


def _shown(page: Dict[str, Any]) -> List[str]:
    """The floors the drawing of a plan shows: those it was read for, and the bulkhead where the pairing proved that one drawing shows it with
    the roof (lib.plan_sheet_roles.one_roof_drawing). Of a sheet with a drawing for each, only the one that was read."""
    from lib.plan_schedule_exact import levels_of
    from lib.plan_sheet_roles import roof_and_bulkhead
    both = (page.get("sheet_reading") or {}).get("levels") or []
    return [str(v) for v in both] if levels_of(page) == ["roof"] and roof_and_bulkhead(both) and not page.get("viewport_bbox") else levels_of(page)


def facts(plans: Sequence[Tuple[str, Dict[str, Any]]], unread: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]],
          open_page: Callable[[Dict[str, Any]], Any], rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """`plans`: (sheet, page) of every plan whose doors and windows were read; `unread`: the plans the pairing refused, beside every other page
    of the set that may be one (lib.plan_unread_sheets)."""
    from lib import plan_drawn_alike, plan_elevation_marks, plan_scale, plan_unread_sheets
    from lib import plan_title_block as ptb
    from lib.plan_schedule_exact import levels_in, levels_of
    if not plans:
        return None
    alone = {s for _f, s in ptb.single_source_floors(pages)}
    sheets = []
    for sheet, page in plans:
        pg = open_page(page)
        sheets.append({"sheet": sheet, "ppi": plan_scale.proven_ppi(plan_scale.read_sheet(pg)), "drawings": pg.drawings, "legends": plan_drawn_alike.legends_of(pg),
                       "tags": plan_elevation_marks._plan_marks(sheet, page, open_page, rows, health)})
    drawn: Dict[str, Dict[str, List[Any]]] = defaultdict(dict)
    for (sheet, kind, mark), got in plan_drawn_alike.alike(sheets).items():
        drawn[sheet][f"{kind} {mark}"] = got["left"][:12]
    named = {lv for p in pages for lv in floors_named(p.get("sheet_title"), levels_in)}
    return {"sheets": [{"sheet": s, "levels": _shown(p), "title": bool(levels_of(p)) and title_proven(p, alone),
                        "part": bool(_PART.search(str(p.get("sheet_title") or ""))), "drawn": drawn.get(s, {})} for s, p in plans],
            "unread": [list(u) for u in plan_unread_sheets.unread(pages, [p for _s, p in plans], unread)], "levels": sorted(named)}


def put(health: Sequence[Dict[str, Any]], got: Optional[Dict[str, Any]], check: str) -> None:
    item = next((h for h in health if h.get("kind") == check), None) if got else None
    if item is not None:
        item[FACTS] = got


# ── what the rows say of it ────────────────────────────────────────────────

def _sheet_said(sheet: str) -> str:
    from lib.plan_unread_sheets import said as name
    return name(sheet)


def _is(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


class _Plans:
    """One drawing set's plans beside its health as it stands now."""

    def __init__(self, got: Dict[str, Any], rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]], check: str, refused: str, unlisted: str):
        from lib import plan_schedule_exact as pse
        self.sheets = {s["sheet"]: s for s in got.get("sheets") or []}
        self.levels = {str(v) for v in got.get("levels") or []}
        self.read = pse._Read({"sheets": [[s["sheet"], s["levels"], ""] for s in got.get("sheets") or []], "unread": got.get("unread")},
                              rows, health, check, refused, unlisted)
        self.items = {str(h.get("sheet")): h for h in health if h.get("kind") == check}
        self.doors_clear = {str(led.get("sheet")) for h in health for led in h.get("ledger") or [] if led.get("read") and not led.get("failed")}
        self.doors_clear -= {str(h.get("sheet")) for h in health if h.get("kind") == _TAGS and h.get("class") not in ("mark", "width", "number", "two_widths")
                             and str(h.get("kind_of") or "door").startswith("door")}

    def of_floor(self, sheet: str, kind: str, mark: str, family: str) -> str:
        """"" when this sheet's count of the mark stands on the plans, else the reason it is "at least"."""
        s, item = self.sheets.get(sheet), self.items.get(sheet)
        if s is None or item is None or not family or family not in (item.get("reconciled_families") or []) or self.read.closed(sheet, mark):
            return f"the app could not check every tag on sheet {sheet}"
        return self.gap(sheet, kind, mark) or self.drawn(sheet, kind, mark)

    def gap(self, sheet: str, kind: str, mark: str) -> str:
        """What the app KNOWS to be missing from this sheet's count: it holds whatever another drawing shows (ruling 2026-12-31). That the app
        could not look for a door drawn with no tag is no such thing."""
        s = self.sheets.get(sheet)
        if s is None:
            return NOT_CHECKED
        if not s["title"]:
            return f"the title of sheet {sheet} is not proven, so its floor is not certain"
        if s["part"]:
            return f"sheet {sheet} shows a part of the floor"
        for other, o in self.sheets.items():
            if other != sheet and not o["levels"]:
                return f"sheet {other} does not name its floor and may show this one too"
        for other, levels in self.read.unread:
            if not levels or set(map(str, levels)) & set(map(str, s["levels"])):
                return f"{_sheet_said(other)} may show this floor too and was not read"
        return self.drawn(sheet, kind, mark, True)

    def drawn(self, sheet: str, kind: str, mark: str, known: bool = False) -> str:
        """the drawings of this type that have no tag; `known`: not where the app could not look for them"""
        left = self.sheets[sheet]["drawn"].get(f"{kind} {mark}")
        if left:
            return f"{len(left)} {_is(len(left), kind, kind + 's')} drawn like {_is(len(left), 'this one', 'these')} on sheet {sheet} {_is(len(left), 'has', 'have')} no tag"
        if left is None and not known and not (kind == "door" and sheet in self.doors_clear):
            return f"the app could not check sheet {sheet} for {kind}s drawn with no tag"
        return ""

    def of_building(self, sheets: Sequence[str], kind: str, mark: str, known: bool = False) -> str:
        """What the building's number wants beside its floors'."""
        for sheet, s in self.sheets.items():
            if sheet not in sheets and (why := self.drawn(sheet, kind, mark, known)):    # (a floor with none of its tags is one with none of them drawn)
                return why
        if self.read.unread:
            return f"{_sheet_said(self.read.unread[0][0])} may show more floors and was not read"
        lost = self.levels - {str(v) for s in self.sheets.values() for v in s["levels"]}
        if lost:
            from lib.plan_elevation_marks import floors_said
            return f"no plan of {floors_said(sorted(lost))} was read for its {kind}s"
        return ""


def _glyphs(records: Sequence[Dict[str, Any]], track: str) -> List[Dict[str, Any]]:
    from lib import plan_schedule_exact as pse
    return [r for r in records if r.get("record_type", "glyph") == "glyph" and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"
            and r.get("label") and r.get("glyph_status") == "resolved" and pse._track(r["payload"]) == track]


def plans_of(records: Sequence[Dict[str, Any]], *, check: str, refused: str, unlisted: str) -> Dict[str, _Plans]:
    """{drawing set: its plans as they stand now} of every set whose plans were proven"""
    from lib import plan_schedule_exact as pse
    from lib.plan_unread_sheets import floors, something_else
    out = {}
    for track, got in {pse._track(h): h[FACTS] for h in records if h.get("record_type") == "set_health" and h.get(FACTS)}.items():
        s = out[track] = _Plans(got, _glyphs(records, track), [h for h in records if h.get("record_type") == "set_health" and pse._track(h) == track], check, refused, unlisted)
        s.read.unread += [(str(r.get("sheet_number")), floors(r)) for r in records if isinstance(r.get("payload"), dict)
                          and r["payload"].get("refusal") and r["payload"].get("role") in ("opening", "architectural") and pse._track(r["payload"]) == track
                          and str(r.get("sheet_number")) not in s.sheets and not something_else(r)]      # (one refused for its air drawing still had its doors read)
    return out


def settle(records: Sequence[Dict[str, Any]], *, check: str, refused: str, unlisted: str) -> List[Dict[str, Any]]:
    """The records with "at least" lifted from every count that only wants a second drawing and has all else, and the true reason on every
    other that wants one. A row that is open for any other reason keeps it."""
    from lib import plan_elevation_marks as pem
    from lib import plan_schedule_exact as pse
    from lib.plan_spot_questions import noun
    plans = plans_of(records, check=check, refused=refused, unlisted=unlisted)
    if not plans or any(h.get("record_type") == "set_health" and h.get("kind") == pse._CHANGED for h in records):
        return list(records)
    change: Dict[int, Dict[str, Any]] = {}
    for track, s in plans.items():
        health = [h for h in records if h.get("record_type") == "set_health" and pse._track(h) == track]
        rows = _glyphs(records, track)
        by: Dict[Tuple[str, str], Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any], str]]]] = defaultdict(lambda: defaultdict(list))
        for r in rows:
            by[("", str(r["label"]))][str(r.get("sheet_number"))].append((r, r["payload"], str(r["payload"].get("family") or "")))
        for h in health:
            if h.get("kind") == unlisted and (h.get("proven") or {}).get("count") or h.get("kind") == _TAGS and h.get("counted"):
                by[(str(h["kind"]), str(h.get("subject")))][str(h.get("sheet"))].append((h, h, str(h.get("family") or "") if h.get("kind") == unlisted else ""))
        for (what, mark), sheets in by.items():
            why: Dict[str, str] = {}
            kind = "door"
            for sheet, its in sheets.items():
                family, px = its[0][2], [p for _r, p, _f in its]
                kind = noun(family) if family else str(px[0].get("kind_of") or px[0].get("noun") or "door").split()[0]
                kind = kind if kind in ("door", "window") else "door"
                if any(p.get("open") and not p.get("alone") for p in px):
                    why[sheet] = "-"                        # (it says so itself)
                elif not any(p.get("alone") for p in px):
                    why[sheet] = ""
                elif any(p.get(pem.DIFFERS) for p in px):
                    why[sheet] = "-"
                elif why_not(px, False):                    # (the elevations show the same, and the plans want something else: lib.plan_elevation_marks)
                    why[sheet] = why_not(px, False)
                elif what == unlisted:
                    why[sheet] = NOT_LISTED
                elif what == _TAGS and its[0][1].get("class") == "mark":    # (counted by its own tag only where no schedule of its kind was read)
                    why[sheet] = f"no {kind} schedule was read"
                elif any(p.get(pem.SECOND) in pem.UNCLEAR for p in px):
                    why[sheet] = "-"
                elif any(p.get("count_basis") == "tag_symbol_ocr" for p in px):
                    why[sheet] = "the plan is a picture, and not all of its door and window tags could be read"
                elif what == _TAGS and its[0][1].get("class") in ("untagged", "elevator"):
                    why[sheet] = NO_TAGS
                else:
                    why[sheet] = s.of_floor(sheet, kind, mark, family)
            every = why_not([p for its in sheets.values() for _r, p, _f in its], True) or next((w for w in sorted(why.values(), key=lambda w: w == "-") if w), "") or s.of_building(list(sheets), kind, mark)
            for sheet, its in sheets.items():
                for r, px, _f in its:
                    new: Dict[str, Any] = {}
                    if px.get("alone") and px.get("open"):
                        new.update({"open": False, "alone": None, PLANS: True, pem.SECOND: None} if not why[sheet] else {WHY: why[sheet]} if why[sheet] != "-" else {})
                    if px.get("alone_any") and px.get("open_any") and not px.get(pem.DIFFERS_ANY) and px.get(pem.SECOND_ANY) not in pem.UNCLEAR:
                        new.update({"open_any": False, "alone_any": None, PLANS_ANY: True, pem.SECOND_ANY: None} if not every else {WHY_ANY: every} if every != "-" else {})
                    if new:
                        change[id(r)] = new
    return [r if id(r) not in change else pem._with(r, change[id(r)]) if r.get("record_type") == "set_health"
            else dict(r, payload=pem._with(r["payload"], change[id(r)])) for r in records]


def said(rows: Sequence[Dict[str, Any]], whole: bool) -> str:
    """The line of a count that stands on the plans: some of its rows do, and none is open."""
    px = [r["payload"] for r in rows if isinstance(r.get("payload"), dict)]
    return WORDS if any(p.get(PLANS_ANY if whole else PLANS) for p in px) and not any(p.get("open_any" if whole else "open") for p in px) else ""


def why_not(px: Sequence[Dict[str, Any]], whole: bool) -> str:
    return next((str(p[WHY_ANY if whole else WHY]) for p in px if p.get(WHY_ANY if whole else WHY)), "")


#: ... and the reason in a line's check
REASON = re.compile(r"at least this many: ((?:the app could not check (?:every tag on )?sheet |the title of sheet |sheet \S+ (?:shows a part|may show |does not name )|page \S+ of .+? may show |no plan of |"
                    r"\d+ (?:doors?|windows?) drawn like |these doors have no tag|the app did not check the plans |no schedule lists this mark|no (?:door|window) schedule was read)[^;]*)")
