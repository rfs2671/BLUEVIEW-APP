"""IS EVERY ONE OF THEM RINGED? A PERSON SETTLES A COUNT TWO SOURCES DISAGREE ON.

The takeoff gives no number for a mark when one number is counted on the plans and the schedule has another, or when nothing in the set backs
the tags of a plumbing plan. What a person can settle by looking is how many the PLANS show.

ONE QUESTION FOR ONE KIND OF THING, not for each size and not for each floor (operator, 2026-12-30: "ridiculous for a GC to go
over a massive building floor by floor"). WH-1, WH-2 and WH-7 are one kind: what stands before the number. The picture rings
every one of them that is counted, also the sizes nobody doubts, with its size written on the ring, so nobody shows the app what
it has. The question is asked on ONE plan, the fullest; then the other plans are ONE more look, together:

  yes        the rings are the number on the plans that were shown
  no         the person taps what is wrong. The same plan is asked about once more with the rings as they are now, and only a yes
             on THAT picture gives a number (a No with no place shown is kept: no number, and the takeoff says a person said so)
  not_sure   no number; it is asked again

WHAT A TAP IS (_what): what stands there, never what the question was about. A counted one: nothing is added, and the person is
told. A tag the sheet prints and the app left out (lib.plan_printed_count, `left`): that tag. Else what a closer look reads there
(read_tag). Else, where the whole kind has one size, that one; and where it has several, "shown by a person, size not read": a
line of its own, in no size's number, and the sizes there are "at least".

WHAT IS LEARNED FROM IT. The app knows WHY it left a printed tag out. Every other tag of the kind left out for the same reason,
on every plan of the question, gets a ring marked NEW; and where a tag was only read on a closer look, the same place on the
other plans is looked at as closely. They count only after a yes on their picture. Nothing learned takes a counted place or a
flag away, and nothing leaves the project.

WHAT AN ANSWER REACHES. The plans that were shown, by the file's content, the page and the exact rings. When the drawing, the
app's places or the floors of the plan change, the old yes is not used and the plan is asked about again (`stale`). An answer from
when each size had its own question is read by what stands at its places, and its yes holds for that size where its rings are the
same.

EACH FLOOR ONCE. A mark's number is a sum over floors. A floor that stands on two sheets (a duct plan and a piping plan) is
asked about on one of them when both show the same ones, and the question says so; when they differ, or one is a part of the
floor, or the floor of a sheet is not known, nothing of theirs is asked or added, and the takeoff says why.

THE DISAGREEMENT NEVER GOES AWAY. A person's number stands beside what the schedule, the riser diagram or the architect's
plans say, and that they differ is listed under "Counted, but check" for the engineer.

NOT ASKED WHEN THE PLANS PROVE IT. Where the file prints the tag at every counted place, the picture reads the same, and
nothing else on those sheets could be taken for one (lib.plan_text_marks.prove), and each floor has one plan with a proven
title, the plans' number is given floor by floor, and only the schedule's other number is listed for the engineer.

AT MOST MAX_ASKED KINDS A PROJECT. First the marks whose own tags the app has a reason to doubt (as many kitchens as sinks are
not tagged), then those the schedule gives another number for, then those nothing confirms; in each the most pieces first. A
kind on more than MAX_PLANS plans is asked on its fullest ones. Which are asked does not depend on the answers. What is not asked
says so on the takeoff.

Pure: no database, no network. render(), tapped() and read_tag() draw on or measure a page they are handed.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_count_blocks
from lib import plan_floor_once as FO
from lib.plan_dates import day_words
from lib.plan_printed_count import SAID, letters

COLLECTION = "plan_count_answers"
KIND = "count_ringed"
PREFIX = "cnt_"
YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
BUTTONS = {YES: "Yes, every one has a ring", NO: "No, let me show you", NOT_SURE: "Not sure"}
#: how many kinds of things are asked about, and on how many plans one of them
MAX_ASKED, MAX_PLANS = 6, 12
MAX_TAPS = 24
#: a ring round a counted place (drawing points); smaller where two stand closer than that
RING_PT, RING_MIN_PT = 30.0, 9.0
#: a finger's reach round a ring's middle, as a share of the picture's width: 18 px on a phone at the largest size of the tap picture
REACH = 0.005
#: a tap is about a tag at most this far from it (drawing points): the thing itself stands beside its tag
BESIDE = 60.0
#: two taps this near are the same place
AGAIN = 20.0
#: two reads of a tag this near each other are the same tag (drawing points)
SAME_TAG = 9.0
#: ink darker than this (0 black, 255 white) is the sheet's own; the architect's plan under it is drawn paler
DARK = 110

EQUIPMENT, PLUMBING = "equipment", "plumbing"

Box = Sequence[float]


def _sha(v: Any, n: int = 16) -> str:
    return hashlib.sha1(repr(v).encode("utf-8")).hexdigest()[:n]


def is_count_id(question_id: Any) -> bool:
    return str(question_id).startswith(PREFIX)


def answer_doc_id(project_id: Any, question_id: Any) -> str:
    return "cntq:" + _sha(f"{project_id}|{question_id}", 24)


# ── what is in doubt ───────────────────────────────────────────────────────

def _boxes(bs: Iterable[Box]) -> List[List[float]]:
    return sorted(([round(float(v), 1) for v in b] for b in bs), key=lambda b: (b[1], b[0]))


def _title_floors(title: Any) -> List[str]:
    from lib.plan_plumbing_fixtures import level_name, title_levels
    try:
        return [level_name(str(lv)) for lv in title_levels(str(title or "")) or ()]
    except Exception:
        return []


def _proven(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]], held: Any, also: str = "tag_printed") -> bool:
    """The plans' own number stands without a person: every counted place is printed as text (plan_text_marks.prove), each
    sheet is a whole floor (or the floors its title names) and no floor is on two sheets. `held`: something else keeps these
    numbers back; `also` "each_printed": the places are proven, and others are printed that nobody can tell (plan_printed_count)."""
    if not rows or held or not all(True in ((r.get("payload") or {}).get("tag_printed"), (r.get("payload") or {}).get(also)) for r in rows):
        return False
    from lib.plan_tag_words import floor_title
    if any(p.get("mixed") or p.get("lost") or not p.get("sure") or not floor_title(p.get("sheet_title")) for p in pages):
        return False
    lv = [x for p in pages for x in p["levels"]]
    return not any(_same_level(a, b) for i, a in enumerate(lv) for b in lv[:i])


def _page_of(r: Dict[str, Any], titles: Dict[str, Any]) -> Dict[str, Any]:
    """the sheet of one counted row, with the floors it is counted for"""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    k, many = S._row_floor(r), S.typical_levels(r)
    named = _title_floors(r.get("sheet_title"))
    return {**{f: r.get(f) for f in ("file_id", "file_hash", "file_name", "page_number", "page_id", "sheet_number", "sheet_title")}, "boxes": [],
            "sure": bool(many or k or len(named) == 1), "typical": list(many or ()),
            "levels": [X._floor_word(lv) for lv in many] or ([str(titles.get(k) or k)] if k else named[:1] or [str(r.get("sheet_title") or r.get("sheet_number"))]),
            **({"mixed": True} if not many and len(named) > 1 else {})}       # several floors' plans on one sheet: which floor a new ring is on is not known


def equipment_kin(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every mark of the equipment schedules with every counted place, doubted or not, and the printed tags the app left out: what
    the picture of a question rings, and what a tap can be."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    from lib.plan_floor_once import as_counted
    records = as_counted(records)
    gb = S.glyph_books(records)
    if gb.totals is None:
        return []
    per_set = len(gb.tracks) > 1
    left: Dict[tuple, List[Dict[str, Any]]] = {}
    for c in records:
        for x in (c.get("left") or []) if c.get("record_type") == S.GLYPH_CENSUS else []:
            left.setdefault((x.get("track"), str(x["mark"])), []).append(x)
    out = []
    for track, book in (list(gb.tracks.items()) if per_set else [(None, gb.totals)]):
        for name, fam in sorted(book.families.items()):
            if fam.plan_only is not None:
                continue
            for tag in map(str, fam.tags):
                rows = [r for r in S._resolved(fam, [tag]) if r.get("bbox")]
                pages: Dict[tuple, Dict[str, Any]] = {}
                for r in rows:
                    p = pages.setdefault((str(r.get("file_id")), int(r.get("page_number") or 0)), _page_of(r, book.titles))
                    p["boxes"].append(r["bbox"])
                    p["printed"] = p.get("printed", True) and (r.get("payload") or {}).get("tag_printed") is True
                out.append({"source": EQUIPMENT, "track": str(track or "filed"), "trade": X._trade(fam), "item": name, "mark": tag, "noun": tag,
                            "away_all": X.left_out(fam, tag, "away_all"), "listed_away": _listed_away(fam, tag),
                            "set_label": gb.labels.get(track) or S._FILED_LABEL if per_set else "", "pages": list(pages.values()),
                            "says": S._qty_check(fam, [tag], S._resolved_n(fam, [tag]))[1],
                            "left": [x for (t, m), xs in left.items() if m == tag and (not per_set or t in (track, None)) for x in xs]})
    for (t, mark), xs in sorted(left.items(), key=str):          # a printed tag no schedule lists, of a kind one does
        like = next((k for k in out if letters(k["mark"]) == letters(mark) and (not per_set or t in (k["track"], None))), None)
        if like and not any(k["mark"] == mark for k in out):
            out.append(dict(like, mark=mark, noun=mark, pages=[], says=None, left=xs))
    return out


def equipment_items(records: Sequence[Dict[str, Any]], sources: Dict[str, dict]) -> List[Dict[str, Any]]:
    """The equipment marks whose number on the plans is not the schedule's, with every counted place."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    from lib.plan_floor_once import as_counted
    records = as_counted(records)
    gb = S.glyph_books(records)
    if gb.totals is None:
        return []
    per_set = len(gb.tracks) > 1
    books = list(gb.tracks.items()) if per_set else [(None, gb.totals)]
    out: List[Dict[str, Any]] = []
    for track, book in books:
        for name, fam in sorted(book.families.items()):
            if fam.why or fam.plan_only is not None or S._building_refused(book, fam):
                continue
            for tag in fam.tags:
                rows = S._resolved(fam, [tag])
                n = S._resolved_n(fam, [tag])
                state, q = S._qty_check(fam, [tag], n)
                if not n or state not in ("disagrees", "twice"):
                    continue
                short = (getattr(fam, "short", None) or {}).get(tag)
                again = [r for r in fam.again if r.get("label") == tag]         # (sheets that show the same ones once more)
                label = gb.labels.get(track) or S._FILED_LABEL if per_set else \
                    "; ".join(sorted({X._row_set(r, sources) for r in rows}))
                proven, least = None, False
                pages: Dict[tuple, Dict[str, Any]] = {}
                for r in rows + [None] + again:
                    if r is None:                        # what the text proves is said of the sheets that are counted
                        held = plan_count_blocks.against(book, name) or sum(str(x.get("label")) == str(tag) for x in fam.rows) != len(rows)
                        proven = _proven(rows, list(pages.values()), held)
                        # FEWER THAN THE SCHEDULE'S, each with its tag printed: at least so many, whatever else is printed. A tap on a picture
                        # settles it only where a tag nobody can tell stands on a plan that is shown
                        least = state == "disagrees" and n < q and (proven or _proven(rows, list(pages.values()), held, "each_printed"))
                        proven = proven or least and not any(x["open"] and not x["away"] for x in (short or {}).get("parts") or ())
                        if proven or least:
                            break
                        continue
                    p = pages.setdefault((str(r.get("file_id")), int(r.get("page_number") or 0)), _page_of(r, book.titles))
                    if r.get("bbox"):
                        p["boxes"].append(r["bbox"])
                    else:
                        p["lost"] = True                 # a counted place nobody can be shown
                out.append({"source": EQUIPMENT, "track": str(track or "filed"), "set_label": label, "trade": X._trade(fam),
                            "item": name, "mark": str(tag), "noun": str(tag), "found": n if proven or least else n + sum(S._weight(r) for r in again), "says": q,
                            "base": f"we found {n} on the plans but the schedule says {q}, so no number is given" if state == "disagrees" else
                                    f"we found {n} on the plans and the schedule says {q}, but the app cannot tell that each floor is counted once, "
                                    "so no number is given",
                            "against": f"the schedule says {q}", "pages": list(pages.values()), "scope": "building",
                            "proven": proven, "least": least, "blank": X._blank(fam, tag) or X.blank_once(fam) if short and short["blank"] else "",
                            "short_floor": X._and_then(short["why"], short["blank"]) if short and short["floor"] else "", "away": short["away"] if short else "",
                            "away_all": X.left_out(fam, tag, "away_all"), "listed_away": _listed_away(fam, tag),
                            "also": X.left_out(fam, tag), "listed": bool(short) and any(not x["again"] for x in short["parts"])})
                if out[-1]["also"] and not proven:       # (a printed tag of it is not in the number: said with it)
                    out[-1]["base"] += f". {_cap(out[-1]['also'])}"
    return out


def _listed_away(fam: Any, tag: str) -> bool:
    """whether a sheet nothing is counted on prints the mark"""
    return any(x["away"] for x in ((getattr(fam, "short", None) or {}).get(tag) or {}).get("parts") or ())


def number_said(it: Dict[str, Any]) -> str:
    """The number of a mark whose counted places all have their tag printed, beside the schedule's other one. TRUE ALSO WHERE THE APP MISSED A
    TAG: fewer than the schedule's are the least there are, and nobody is told that a drawing is wrong; more than it has are more, however
    many there are, and what the app knows it left out is said in place of the engineer."""
    n, q = it["found"], int(it["says"])
    if n < q:
        said = f"{n} counted; the schedule says {q}. The app may have missed {q - n}. Look for {'it' if q - n == 1 else 'them'} on the plans"
    else:
        said = f"{n} counted, each with its tag printed; the schedule says {q}" + ("" if it.get("listed") or n == q else ". Check with the engineer")
    return f"{it['mark']}: {said}" + (f". {_cap(it['also'])}" if it.get("also") else "")


def _then(m: Dict[str, Any]) -> str:
    """what follows "but the schedule says N": the tags that are printed elsewhere, and who to ask only where there are none"""
    return f". {_cap(m['away_all'])}" if m.get("away_all") else "" if m.get("listed_away") else ". Check with the engineer"


def plumbing_items(rows: Sequence[Dict[str, Any]], sources: Dict[str, dict]) -> List[Dict[str, Any]]:
    """The plumbing marks nothing in the set confirms (lib.plan_plumbing_fixtures: `evidence.ask`, the tags' places)."""
    from lib import plan_search as S
    from lib.plan_plumbing_fixtures import TRADE, level_name
    out: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
        if r.get("status") != "refused" or not isinstance(ev.get("ask"), list):
            continue                                      # (a reading from before the places were kept has no "ask")
        t = r.get("track")
        place = next((p for p in r.get("places") or [] if isinstance(p, dict)), {})
        label = (sources.get(str(place.get("file_id") or "")) or {}).get("set_name") or r.get("track_label") or (
            S._FILED_LABEL if t in (None, S._FILED) else f"the {t} set")           # as _plumbing_lines names it
        said = str(r.get("item") or "")
        it = out.setdefault((str(t or "filed"), str(r["mark"])), {
            "source": PLUMBING, "track": str(t or "filed"), "set_label": label, "trade": TRADE, "item": said, "mark": str(r["mark"]),
            "noun": re.sub(r"\s*\(.*\)$", "", said).lower() or str(r["mark"]), "found": 0, "says": None, "base": "", "against": "",
            "pages": [], "scope": str(r.get("scope") or "building"), "whys": []})
        it["whys"].append(str(r.get("refused") or ""))
        if not ev["ask"]:
            it["mixed"] = True
        if ev.get("against"):
            it["against"] = "; ".join(x for x in (it["against"], str(ev["against"])) if x)
        for a in ev["ask"]:
            names = [level_name(str(lv)) for lv in a["levels"]]
            p = next((p for p in it["pages"] if (p["file_id"], p["page_number"]) == (a.get("file_id"), a.get("page_number"))), None)
            if p is None:
                it["pages"].append({**{k: a.get(k) for k in ("file_id", "file_hash", "file_name", "page_number", "page_id",
                                                             "sheet_number", "sheet_title")},
                                    "boxes": list(a["boxes"]), "levels": names})
            else:
                p["levels"] += [n for n in names if n not in p["levels"]]
    for it in out.values():
        it["found"] = sum(len(p["boxes"]) * len(p["levels"]) for p in it["pages"])
    return list(out.values())


def plumbing_kin(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The plumbing marks that have a number. The reading keeps no place of theirs, so they have no ring, and a tap that reads one of
    them is not a new one."""
    out: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        if r.get("mark") and r.get("status") == "counted":
            said = str(r.get("item") or "")
            out.setdefault((str(r.get("track") or "filed"), str(r["mark"])), {
                "source": PLUMBING, "track": str(r.get("track") or "filed"), "trade": "", "item": said, "mark": str(r["mark"]), "set_label": "",
                "noun": re.sub(r"\s*\(.*\)$", "", said).lower() or str(r["mark"]), "pages": [], "says": None, "unplaced": True})
    return list(out.values())


def printed_titles(items: Sequence[Dict[str, Any]], pages: Iterable[Dict[str, Any]]) -> None:
    """Each page with the title its sheet prints (the page index keeps it; the reading's own may carry the number the set gave the floor)."""
    of = {(str(p.get("file_id")), int(p.get("page_number") or 0), str(p.get("file_hash"))): p.get("sheet_title") for p in pages}
    for it in items:
        for p in it["pages"]:
            p["title_printed"] = of.get((str(p.get("file_id")), int(p.get("page_number") or 0), str(p.get("file_hash"))))


def drop_gone(items: Sequence[Dict[str, Any]], live: Iterable[Tuple[Any, Any, Any]]) -> None:
    """A page that is not one of the job's current drawings any more is asked about by nobody, and no answer to it is used."""
    now = {(str(f), int(n or 0), str(h)) for f, n, h in live}
    for it in items:
        for p in it["pages"]:
            if (str(p.get("file_id")), int(p.get("page_number") or 0), str(p.get("file_hash"))) not in now:
                p["gone"] = True


def is_proven(it: Dict[str, Any]) -> bool:
    return bool(it.get("proven")) and bool(it["pages"]) and not any(p.get("gone") for p in it["pages"])


def _doubt(it: Dict[str, Any]) -> int:
    """0: something in the set says the plans' own tags are not all there; 1: the schedule gives another number; 2: nothing
    confirms the tags"""
    return 0 if it["source"] == PLUMBING and it["against"] else 1 if it["source"] == EQUIPMENT else 2


def questions(items: Sequence[Dict[str, Any]], project_id: Any = "", kin: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """{"units": the questions, one a kind, "items": the marks in doubt, each page with its `unit` id or `why_not`, "kinds": every
    kind there is, asked about or not}. `kin`: all the marks (equipment_kin), for the picture and for what a tap is."""
    items = [dict(it, pages=[dict(p) for p in it["pages"]]) for it in items]
    weigh = lambda p: len(p["boxes"]) * max(1, len(p["levels"]))  # noqa: E731
    kinds: Dict[tuple, Dict[str, Any]] = {}
    for m in [*items, *kin]:
        k = kinds.setdefault((m["source"], letters(m["mark"])), {"source": m["source"], "kind": letters(m["mark"]), "marks": [], "nouns": {}, "unplaced": [], "pages": {}})
        if m.get("unplaced") and not any((i["source"], i["mark"]) == (m["source"], m["mark"]) for i in items):
            k["unplaced"].append(m["mark"])
        if m["mark"] not in k["marks"]:
            k["marks"].append(m["mark"])
            k["nouns"][m["mark"]] = m["noun"]
    # what can be asked of each mark
    for it in sorted(items, key=lambda i: (i["track"], _doubt(i), -i["found"], i["mark"], i["item"])):
        it["pages"] = pages = sorted(it["pages"], key=lambda p: (str(p.get("sheet_number")), p.get("page_number") or 0))
        if is_proven(it):
            continue
        if it.get("mixed") or any(p.get("mixed") for p in pages):
            it["why_not"] = "Not asked: one sheet shows several plans, or one floor is drawn more than once. Count it by hand"
            continue
        if any(p.get("gone") for p in pages):
            it["why_not"] = "Not asked: the app looks at the newest drawings first. Read the drawings again"
            continue
        if any(p.get("lost") or not p["boxes"] or not p.get("file_id") or not p.get("file_hash") for p in pages) or not pages:
            it["why_not"] = "Not asked: the app has no picture of every place"
            continue
        FO.once(pages)
        whys = [p["not_added"] for p in pages if p.get("not_added")]
        it["why_not"] = ". ".join(dict.fromkeys(whys)) or None
        again = [p for p in pages if p.get("once")]
        it["ask"] = [p for p in pages if not p.get("once") and not p.get("not_added")]
        if again:
            there = _and([f"{FO.sheet_name(p)} shows the same ones as {p['once']}" for p in again])
            it["base"] = f"we found {it['found']} on the plans, but {there}" + (f", and {it['against']}" if it["against"] else "") + ", so no number is given"
            it["found"] = sum(weigh(p) for p in it["ask"])
    # the kinds that are asked about
    order: Dict[tuple, List[Dict[str, Any]]] = {}
    for it in items:
        if it.get("ask"):
            order.setdefault((it["source"], letters(it["mark"])), []).append(it)
    ranked = sorted(order, key=lambda k: (min(map(_doubt, order[k])), -sum(i["found"] for i in order[k]), k[1], k[0]))
    units: List[Dict[str, Any]] = []
    for n, k in enumerate(ranked):
        u, mine = kinds[k], order[k]
        cap = f"Not asked: the app asks about {MAX_ASKED} kinds of things at most. Count it by hand"
        if n < MAX_ASKED:
            sums: Dict[tuple, int] = {}
            for it in mine:
                for p in it["ask"]:
                    sums[_sheet(p)] = sums.get(_sheet(p), 0) + weigh(p)
            picked = set(sorted(sums, key=lambda s: (-sums[s], s))[:MAX_PLANS])
            cap = f"Not asked: the app shows {MAX_PLANS} plans of one kind at most. Count the others by hand"
            for it in mine:
                for p in it["ask"]:
                    if _sheet(p) in picked:
                        p["unit"] = PREFIX + _sha([str(project_id), "kind", *k], 20)
                        _add(u, it, p, asked=True)
            _fill(u, items, kin, picked)
            u["id"], u["asked"] = PREFIX + _sha([str(project_id), "kind", *k], 20), True
            u["against"] = "; ".join(dict.fromkeys(f"{it['mark']}: {it['against']}" if len(mine) > 1 else it["against"] for it in mine if it["against"]))
            units.append(u)
        for it in mine:
            if any(not p.get("unit") for p in it["ask"]):
                it["why_not"] = ". ".join(x for x in (it.get("why_not"), cap) if x)
    for k, u in kinds.items():
        if not u.get("asked"):
            u["id"], u["against"] = PREFIX + _sha([str(project_id), "kind", *k], 20), ""
            _fill(u, items, kin, None)
        u["marks"].sort(key=lambda t: (len(t), t))
        for p in u["pages"].values():
            p["places"].sort(key=lambda x: (x["box"][1], x["box"][0], x["mark"]))
            at = [[x["mark"], [round(v) for v in x["box"]]] for x in p["places"]]
            # (read as more floors later: asked again. The one floor its title names, numbered since: the same picture)
            p["bases"] = [_sha([p["file_hash"], p["page_number"], at, f])
                          for f in (sorted(FO.floors_of(p) or map(str, p["levels"])), *([[p["was"]]] if p["was"] else []))]
            p["base_hash"] = p["bases"][0]
        # the fullest plan of what is in doubt first: the one that is looked at alone
        u["pages"] = sorted(u["pages"].values(), key=lambda p: (-p["settles"], str(p.get("sheet_number")), p["page_number"], p["key"]))
        # one size in the whole kind: the question names it, so what a person shows is that one
        u["one"] = u["marks"][0] if len(u["marks"]) == 1 and not any(x["mark"] != u["marks"][0] for p in u["pages"] for x in p["left"]) else None
        u["noun"] = u["nouns"][u["marks"][0]] if len(u["marks"]) == 1 else u["kind"]
    return {"units": units, "items": items, "kinds": list(kinds.values()), "kin": [*items, *kin]}


def _sheet(p: Dict[str, Any]) -> Tuple[str, int]:
    return str(p.get("file_hash")), int(p.get("page_number") or 0)


def _add(u: Dict[str, Any], m: Dict[str, Any], p: Dict[str, Any], asked: bool = False) -> Dict[str, Any]:
    """The page of a kind with one mark's counted places on it. A page two sets share is one page, for both, when it is counted the
    same way in both."""
    at = _boxes(p["boxes"])
    key = "%s:%d" % _sheet(p)
    was = u["pages"].get(key)
    if was is not None and m["track"] not in was["tracks"]:
        same = [x["box"] for x in was["places"] if x["mark"] == m["mark"]]
        if (same and same != at) or was["levels"] != list(p["levels"]):          # the same page, counted another way in another set: its own look
            key += ":" + m["track"]
    q = u["pages"].setdefault(key, {"key": key, "tracks": [], "set": "", "places": [], "left": [], "asked": [], "settles": 0, "old": {}, "was": "", "levels": list(p["levels"]),
                                    "also": [], "sure": p.get("sure"), "mixed": p.get("mixed"), "file_hash": str(p.get("file_hash")), "page_number": int(p.get("page_number") or 0),
                                    **{k: p.get(k) for k in ("file_id", "file_name", "page_id", "sheet_number", "sheet_title", "typical")}})
    if m["track"] not in q["tracks"]:
        q["tracks"].append(m["track"])
        q["set"] = " and ".join(x for x in (q["set"], str(m.get("set_label") or "")) if x)
    if not any(x["mark"] == m["mark"] for x in q["places"]):
        q["places"] += [{"mark": m["mark"], "box": b} for b in at]
    for x in m.get("left") or []:
        if str(x.get("page_id")) == str(p.get("page_id")) and x["why"] not in _NO_PLACE and not any(o["box"] == list(x["box"]) for o in q["left"]):
            q["left"].append({"mark": m["mark"], "box": [float(v) for v in x["box"]], "why": x["why"], "line": x.get("line") or m["mark"]})
    if asked:
        p["at"] = key
        q["also"] += [s for s in p.get("also") or () if s not in q["also"]]
        if m["mark"] not in q["asked"]:
            q["asked"].append(m["mark"])
            q["settles"] += len(at) * max(1, len(p["levels"]))
    # the rings of the question this mark had by itself on this page, as an answer to it was kept
    rounded, was = [[round(v) for v in b] for b in at], str(p.get("title_printed") or "")
    old = q["old"].setdefault(m["mark"], {"boxes": at, "base": []})
    bases = [_sha([str(p["file_hash"]), int(p["page_number"] or 0), m["mark"], rounded, sorted(FO.floors_of(p) or map(str, p["levels"]))])]
    # (stored while the set did not yet number the one floor its title names: "LEVEL 2 PLAN")
    if was and was != str(p.get("sheet_title") or "") and len(p["levels"]) == 1 and not p.get("mixed"):
        q["was"] = was if asked else q["was"]
        bases.append(_sha([str(p["file_hash"]), int(p["page_number"] or 0), m["mark"], rounded, [was]]))
    old["base"] += [b for b in bases if b not in old["base"]]
    return q


#: printed tags that were left out because they are no place of their own
_NO_PLACE = ("it is printed twice in one place",)


def _fill(u: Dict[str, Any], items: Sequence[Dict[str, Any]], kin: Sequence[Dict[str, Any]], picked: Optional[set]) -> None:
    """The other marks of the kind on its plans, and the plans none of the marks in doubt stands on. `picked` None: a kind that is not
    asked about, all its plans."""
    here = [m for m in [*items, *kin] if (m["source"], letters(m["mark"])) == (u["source"], u["kind"])]
    for m in here:
        for p in m["pages"]:
            if picked is None or _sheet(p) in picked:
                if p.get("file_hash") and p["boxes"]:
                    _add(u, m, p)
    if picked is not None:
        on = [FO.floors_of(q) for q in u["pages"].values()]
        floors = {f for fs in on for f in fs or ()}
        for m in here:
            for p in m["pages"]:
                fs = FO.floors_of(p)
                if _sheet(p) in picked or p.get("printed") or p.get("gone") or not p.get("file_hash") or not p["boxes"] or not fs or None in on or fs & floors \
                        or len(u["pages"]) >= MAX_PLANS:
                    continue
                _add(u, m, p)
    # what is left out of a mark none of which is counted on the page
    for q in u["pages"].values():
        for m in here:
            for x in m.get("left") or []:
                if str(x.get("page_id")) == str(q.get("page_id")) and x["why"] not in _NO_PLACE and not any(o["box"] == list(x["box"]) for o in q["left"]):
                    q["left"].append({"mark": m["mark"], "box": [float(v) for v in x["box"]], "why": x["why"], "line": x.get("line") or m["mark"]})


def _centre(b: Box) -> Tuple[float, float]:
    return (float(b[0]) + float(b[2])) / 2, (float(b[1]) + float(b[3])) / 2


# ── what a person said ─────────────────────────────────────────────────────

def _doc(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return (answers or {}).get(u["id"])


def _is_off(b: Box, off: Sequence[Sequence[float]]) -> bool:
    return any(math.dist(_centre(b), o[:2]) <= 3.0 for o in off)


def _what(u: Dict[str, Any], pg: Dict[str, Any], pt: Dict[str, Any], off: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """What stands where a person tapped: {"how": "counted" | "print" | "read" | "only" | "none", "mark", "box"?}. A tag is what
    a tap is about when no other thing it could be about stands less than twice as far."""
    at = (float(pt["x"]), float(pt["y"]))
    if pt.get("at"):                                       # a closer look read the tag there: that tag, wherever the finger was
        same = [(math.dist(pt["at"], _centre(x["box"])), how, x) for how, xs in (("counted", pg["places"]), ("print", pg["left"])) for x in xs
                if not _is_off(x["box"], off) and not (how == "counted" and pt.get("insist"))]
        d, how, x = min(same, key=lambda n: n[0], default=(math.inf, "", {}))
        if d <= SAME_TAG:
            return {"how": how, "mark": x["mark"], "box": x["box"], "why": (x.get("why"), x.get("line"))}
    near = [(math.dist(at, _centre(x["box"])), how, x) for how, xs in (("counted", pg["places"]), ("print", pg["left"])) for x in xs
            if not _is_off(x["box"], off) and not (how == "counted" and pt.get("insist"))]
    near = sorted((n for n in near if n[0] <= 2 * BESIDE), key=lambda n: n[0])
    tie = False
    if near and near[0][0] <= BESIDE:
        d, how, x = near[0]
        rival = next((e for e, h, o in near[1:] if not (h == how == "counted") and (h != how or o["mark"] != x["mark"])), None)
        if rival is None or rival >= 2 * d:
            return {"how": how, "mark": x["mark"], "box": x["box"], "why": (x.get("why"), x.get("line"))}
        tie = True
    if pt.get("read") in u["unplaced"]:
        return {"how": "counted", "mark": pt["read"]}
    if pt.get("read") in u["marks"]:
        return {"how": "read", "mark": pt["read"]}
    if u["one"] and not tie:
        return {"how": "only", "mark": u["one"]}
    return {"how": "none", "mark": None}


def _spot(p: Dict[str, Any], w: Dict[str, Any]) -> Tuple[float, float]:
    """where the thing a person showed stands: its printed tag, the tag a closer look read, else where they tapped"""
    return _centre(w["box"]) if w["how"] == "print" else tuple(map(float, p.get("at") or (p["x"], p["y"])))


def _by(a: Dict[str, Any]) -> Dict[str, Any]:
    """who said it, and when: kept with a place, whoever settles the plan after"""
    return {k: a.get(k) for k in ("answered_by", "answered_by_name", "answered_by_role", "answered_at")}


def _said(got: Any) -> Dict[str, Any]:
    """what is kept of a closer look: the size, and where its tag stands. `got`: the size, or (size, x, y)"""
    mark, *at = (got,) if isinstance(got, str) else got
    return {"read": mark, **({"at": [round(float(v), 1) for v in at]} if at else {})}


def looks(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{page key: what people said of the page: "points" and "off" (raw, as stored), "rings", "known": what they showed that was
    already counted, "hash", "state": yes | no | not_sure | None, "stale", "ok": {mark: yes}, "sure": the places a person showed
    were confirmed, "who": the answer that settled it}}. A ring a person put on or took off carries who that was (`who`), and whether it
    was confirmed on the places the app counts of that size now (`sure`)."""
    doc = _doc(u, answers) or {}
    kept = {e.get("key"): e for e in doc.get("pages") or []}
    out: Dict[str, Dict[str, Any]] = {}
    reasons = set()
    for pg in u["pages"]:
        e = kept.get(pg["key"])
        v: Dict[str, Any] = {"entry": e, "ok": {}, "stale": False, "who": e, "sure": False, "old": []}
        valid: List[bool] = []                            # of each point of an older answer: said on the places counted now
        off_by: Dict[Tuple[float, float], Dict[str, Any]] = {}
        if e is not None:
            v["points"], v["off"] = [dict(p) for p in e.get("points") or []], [list(o) for o in e.get("off") or []]
        else:                                             # (from when each size had a question of its own)
            v["points"], v["off"] = [], []
            for a in sorted((a for a in (answers or {}).values() if "pages" not in a and str(a.get("file_hash")) == pg["file_hash"]
                             and int(a.get("page_number") or 0) == pg["page_number"] and a.get("mark") in u["marks"]
                             and (not a.get("tracks") or set(a["tracks"]) & set(pg["tracks"]))), key=lambda a: str(a.get("mark"))):
                v["old"].append(a)
                old = pg["old"].get(a["mark"])
                holds = bool(old) and a.get("base_hash") in old["base"]
                v["points"] += [{"x": float(x), "y": float(y), "by": _by(a)} for x, y in a.get("added") or []]
                valid += [holds and a.get("answer") == YES] * len(a.get("added") or [])
                if holds:
                    for i in a.get("removed") or []:
                        if 0 <= int(i) < len(old["boxes"]):
                            v["off"].append(list(_centre(old["boxes"][int(i)])))
                            off_by[_centre(old["boxes"][int(i)])] = a
                    if a.get("answer") == YES:
                        v["ok"][a["mark"]] = a
                elif a.get("answer") == YES:
                    v["stale"] = True
                v["who"] = a
        v["is"], v["valid"], v["off_by"] = [_what(u, pg, p, v["off"]) for p in v["points"]], valid, off_by
        reasons |= {w["why"] for w in v["is"] if w["how"] == "print"}
        out[pg["key"]] = v
    for pg in u["pages"]:
        v = out[pg["key"]]
        rs = [{"x": _centre(x["box"])[0], "y": _centre(x["box"])[1], "mark": x["mark"], "by": "off" if _is_off(x["box"], v["off"]) else "app"} for x in pg["places"]]
        shown: List[Dict[str, Any]] = []
        for n, (p, w) in enumerate(zip(v["points"], v["is"])):
            if w["how"] == "counted":
                continue
            x, y = _spot(p, w)
            if not any(math.dist((x, y), (o["x"], o["y"])) <= (3.0 if w["how"] == "print" else SAME_TAG if p.get("at") else 1.0) for o in shown):
                shown.append({"x": x, "y": y, "mark": w["mark"], "by": "new" if p.get("same_place") else "person", "who": p.get("by"), "sure": v["entry"] is None and v["valid"][n]})
        for x in pg["left"]:
            c = _centre(x["box"])
            if (x["why"], x["line"]) in reasons and not any(math.dist(c, (o["x"], o["y"])) <= 3.0 for o in shown):
                shown.append({"x": c[0], "y": c[1], "mark": x["mark"], "by": "off" if _is_off(x["box"], v["off"]) else "new", "learned": True})
        v["rings"] = rs + shown
        v["known"] = [w["mark"] for p, w in zip(v["points"], v["is"]) if w["how"] == "counted" and not p.get("told")]
        hashes = [_sha([b, [[round(r["x"], 1), round(r["y"], 1), r["mark"], r["by"]] for r in v["rings"]]]) for b in pg["bases"]]
        v["hash"] = hashes[0]
        e = v["entry"]
        if e is not None:
            v["state"] = next((s for s in ANSWERS if e.get("answer") == s and e.get("rings_hash") in hashes), None)
            v["stale"] = e.get("answer") == YES and v["state"] is None and e.get("base") not in pg["bases"]
            v["sure"] = v["state"] == YES
            for r in v["rings"]:
                r["sure"] = v["sure"]
        else:
            for r in rs:
                if r["by"] == "off":
                    r.update({"who": next((a for at, a in v["off_by"].items() if math.dist(at, (r["x"], r["y"])) <= 3.0), None)})
                    r["sure"] = bool(r["who"]) and r["who"].get("answer") == YES
            v["sure"] = any(r.get("sure") for r in v["rings"])
            new = any(r["by"] == "new" for r in v["rings"])
            olds = [a.get("answer") for a in v["old"] if a["mark"] in pg["asked"] and not a.get("showed") and a.get("base_hash") in (pg["old"].get(a["mark"]) or {}).get("base", ())]
            v["state"] = (YES if pg["asked"] and set(pg["asked"]) <= set(v["ok"]) and not new else
                          NO if NO in olds else NOT_SURE if NOT_SURE in olds and YES not in olds else None)
            if new:                                       # (more was found since: that yes was not about these rings)
                v["ok"] = {m: a for m, a in v["ok"].items() if not any(r["by"] == "new" and r["mark"] == m for r in v["rings"])}
            v["stale"] = v["stale"] and v["state"] is None
    return out


def of_this_picture(a: Optional[Dict[str, Any]], u: Dict[str, Any]) -> bool:
    """what the answer says of the question's plans was said on the places the app counts on them now"""
    now = {p["key"]: p["bases"] for p in u["pages"]}
    return bool(a) and all(e.get("base") in (None, *now.get(e.get("key"), ())) for e in a.get("pages") or [])


def shown(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], vs: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The plans of the look that is open: one plan by itself, and once one is settled all the others together. With nothing open:
    every plan. Several come as they lie in the drawings, floor after floor."""
    vs = vs or looks(u, answers)
    todo = [p for p in u["pages"] if vs[p["key"]]["state"] != YES]
    if len(todo) == len(u["pages"]):
        return todo[:1]
    return sorted(todo or u["pages"], key=lambda p: (str(p.get("file_name")), int(p["page_number"])))


def geometry_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], vs: Optional[Dict[str, Any]] = None) -> str:
    """the plans the look shows, and the rings on them"""
    vs = vs or looks(u, answers)
    return _sha([[p["key"], vs[p["key"]]["hash"]] for p in shown(u, answers, vs)])


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], vs: Optional[Dict[str, Any]] = None) -> Tuple[Optional[str], bool]:
    """(the answer that holds, stale). A No that showed places is no answer yet: the rings changed, and the plan is open."""
    vs = vs or looks(u, answers)
    on = [vs[p["key"]] for p in shown(u, answers, vs)]
    said = {v["state"] for v in on}
    return (said.pop() if len(said) == 1 else None), any(v["stale"] for v in on)


def ring_count(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], key: Any = None, mark: Any = None) -> int:
    """the rings of one page (or of the look that is open), of one mark or of all"""
    vs = looks(u, answers)
    keys = [key] if key else [p["key"] for p in shown(u, answers, vs)]
    return sum(1 for k in keys for r in vs[k]["rings"] if r["by"] != "off" and (mark is None or r["mark"] == mark))


def rev_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    a = _doc(u, answers)
    return int(a.get("rev") or 1) if a else 0


def evidence_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    return _sha([u["id"], geometry_hash(u, answers), rev_of(u, answers)])


def page_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], key: Any = None) -> Optional[Dict[str, Any]]:
    """one of the plans the look shows; the first with no key"""
    on = shown(u, answers)
    return next((p for p in on if p["key"] == key), None) if key else on[0]


def rings(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], key: Any = None) -> List[Dict[str, Any]]:
    """[{x, y, r, n, mark, by}] every ring of one plan's picture: `by` "app" | "person" | "new" (found because of what a person
    showed) | "off" (taken off by a person, no number)."""
    out = [dict(r) for r in looks(u, answers)[key or page_of(u, answers)["key"]]["rings"]]
    n = 0
    for a in out:
        near = min((math.dist((a["x"], a["y"]), (b["x"], b["y"])) for b in out if b is not a), default=RING_PT * 4)
        a["r"] = max(RING_MIN_PT, min(RING_PT, near * 0.48))
        if a["by"] != "off":
            n += 1
            a["n"] = n
    return out


def ring_share(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], width_pt: float, key: Any = None) -> float:
    """the smallest ring's width as a share of the picture's: the tap picture opens so large that a finger hits it"""
    return round(min((2 * r["r"] for r in rings(u, answers, key)), default=2 * RING_PT) / max(1.0, width_pt), 5)


def tapped(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], points: Sequence[Sequence[float]], reach: float = 0.0,
           key: Any = None) -> Tuple[List[Dict[str, Any]], List[List[float]]]:
    """(points, off) of one plan after a person tapped these places (drawing points): on a ring (or within `reach` of its middle) takes
    it off, or puts one that was taken off back; anywhere else shows a place that has none. A place that is already counted is
    said to be (`known`), and shown a second time it is taken as another one than that."""
    pg = page_of(u, answers, key)
    v = looks(u, answers)[pg["key"]]
    pts, off = [dict(p) for p in v["points"]], [list(o) for o in v["off"]]
    for p, w in zip(pts, v["is"]):
        if w["how"] == "counted":
            p["told"] = True
    others = [e for e in (_doc(u, answers) or {}).get("pages") or [] if e.get("key") != pg["key"]]      # (what they taught is rung here too)
    up = [(r["x"], r["y"]) for r in v["rings"] if r.get("learned")]
    for x, y in points:
        at = {**(answers or {}), u["id"]: {"pages": [*others, {"key": pg["key"], "points": pts, "off": off}]}}
        # (a ring one of these same taps taught the app was not on the screen: a tap there shows a place, it takes nothing off)
        hit = min((r for r in rings(u, at, pg["key"]) if math.dist((r["x"], r["y"]), (x, y)) <= max(r["r"] * 1.1, reach)
                   and not (r.get("learned") and r["by"] == "new" and (r["x"], r["y"]) not in up)),
                  key=lambda r: math.dist((r["x"], r["y"]), (x, y)), default=None)
        if hit is None:
            seen = [p for p in pts if p.get("told") and math.dist((p["x"], p["y"]), (x, y)) <= AGAIN]
            pts = [p for p in pts if not any(p is q for q in seen)] + [{"x": round(float(x), 1), "y": round(float(y), 1), **({"insist": True} if seen else {})}]
        elif hit["by"] == "off":
            off = [o for o in off if math.dist(o[:2], (hit["x"], hit["y"])) > 3.0]
        elif hit["by"] == "app" or hit.get("learned"):
            off.append([round(hit["x"], 1), round(hit["y"], 1)])
        else:
            keep = []
            for p in pts:
                w = _what(u, pg, p, off)
                c = _spot(p, w)
                if w["how"] == "counted" or math.dist(c, (hit["x"], hit["y"])) > 3.0:
                    keep.append(p)
            pts = keep
    return pts, off


def unread(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], key: Any, points: Sequence[Sequence[float]], reach: float = 0.0) -> List[int]:
    """the taps nothing that is stored says the size of: they are worth a closer look"""
    pg = page_of(u, answers, key)
    pts, off = tapped(u, answers, points, reach, key)
    return [i for i, (x, y) in enumerate(points) for p in pts if (p["x"], p["y"]) == (round(float(x), 1), round(float(y), 1)) and _what(u, pg, p, off)["how"] == "none"]


def read_places(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> List[Tuple[str, Tuple[float, float], bool]]:
    """[(plan, place, read)] where people showed one that nothing stored names: its size is known (`read` by a closer look, or there is only one) or not yet, and
    the same places of the other plans are worth a look too"""
    return [(k, tuple(p.get("at") or (p["x"], p["y"])), w["how"] != "none") for k, v in looks(u, answers).items() for p, w in zip(v["points"], v["is"])
            if w["how"] in ("read", "only", "none") and not p.get("same_place")]


def with_sizes(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], named: Dict[Tuple[str, Tuple[float, float]], str]) -> Dict[str, Dict[str, Any]]:
    """`answers` with the sizes a closer look read since: {(plan, place): (mark, x, y)}. The places stay as the person showed them."""
    doc = _doc(u, answers)
    if not doc or not named:
        return answers
    pages = [{**e, "points": [{**p, **_said(named[(e.get("key"), (p["x"], p["y"]))])} if (e.get("key"), (p["x"], p["y"])) in named else p for p in e.get("points") or []]}
             for e in doc.get("pages") or []]
    return {**answers, u["id"]: {**doc, "pages": pages}}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], answer: str, *,
                points: Sequence[Sequence[float]] = (), reach: float = 0.0, user_id: str, name: str, role: str, now: Any, key: Any = None,
                reads: Optional[Dict[int, str]] = None, same_place: Optional[Dict[str, List[Dict[str, Any]]]] = None,
                named: Optional[Dict[Any, str]] = None) -> Dict[str, Any]:
    """The kind's one answer document after this answer. `key`: the plan the places were tapped on. `reads`: {tap: (the mark a closer look
    read there, x, y)}. `same_place`: {plan: what a closer look read at those places on the other plans}. `named`: with_sizes. Each plan keeps who settled it."""
    was_up = geometry_hash(u, answers)                     # (the picture this is the answer to)
    answers = with_sizes(u, answers, named or {})
    vs = looks(u, answers)
    on = {p["key"] for p in shown(u, answers, vs)}
    by = {"answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}
    showed = bool(answer == NO and points)
    here = page_of(u, answers, key)["key"]
    pages = []
    for pg in u["pages"]:
        v, k = vs[pg["key"]], pg["key"]
        e = dict(v["entry"] or {"key": k, "points": v["points"], "off": v["off"]})
        if v["entry"] is None and v["state"] and v["who"]:                # settled in an answer of its own size's question: it stays that person's
            e.update({"answer": v["state"], "rings_hash": v["hash"], "base": pg["base_hash"], **{f: v["who"].get(f) for f in by}})
        if showed and k == here:
            e = {"key": k, **by}
            e["points"], e["off"] = tapped(u, answers, points, reach, k)
            for p in e["points"]:
                p.setdefault("by", by)
            for i, got in (reads or {}).items():
                x, y = round(float(points[i][0]), 1), round(float(points[i][1]), 1)
                for p in e["points"]:
                    if (p["x"], p["y"]) == (x, y):
                        p.update(_said(got))
        elif k not in on and v["state"] != YES:
            for p in (same_place or {}).get(k) or []:
                at = (round(float(p["x"]), 1), round(float(p["y"]), 1))
                if not any(math.dist(at, (o["x"], o["y"])) <= 6.0 for o in e["points"]):
                    e["points"] = [*e["points"], {"x": at[0], "y": at[1], **_said((p["mark"], *at)), "same_place": True}]
        elif k in on and not showed:
            e.update({"answer": answer, "rings_hash": v["hash"], "base": pg["base_hash"], **by})
        if any(e.get(f) for f in ("points", "off", "answer")):
            pages.append({**e, "file_hash": pg["file_hash"], "page_number": pg["page_number"], "sheet_number": pg.get("sheet_number")})
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer, "kind": u["kind"], "marks": u["marks"],
            "showed": showed, "geometry_hash": was_up, "pages": pages, **by}


def _who(a: Dict[str, Any]) -> str:
    from lib.plan_spot_questions import role_name
    clean = lambda s: re.sub(r"[;:]", " ", str(s or "")).strip()  # noqa: E731
    return f"{clean(a.get('answered_by_name')) or 'a team member'}, {clean(role_name(a.get('answered_by_role')))}, {day_words(a.get('answered_at'))}"


def provenance(a: Dict[str, Any]) -> str:
    return f"answered by {_who(a)}"


# ── a closer look at one place ─────────────────────────────────────────────

def read_tag(page: Any, x: float, y: float, marks: Sequence[str], near: float = BESIDE) -> Optional[Tuple[str, float, float]]:
    """(mark, x, y): the one tag of `marks` that stands beside this place, read from a close picture of it, twice at two sizes with the
    same result; None when it is not read for certain. Where the picture as it is says no tag, once more with its dark ink alone: a
    tag is often drawn over the pale room names of the architect's plan, and the two are read as one word. The engine of the
    schedules' pictures (lib.plan_ocr), nothing leaves."""
    from io import BytesIO
    from lib import plan_ocr
    from lib.plan_text_marks import plain_tag
    if not plan_ocr.available():
        return None
    known = {plain_tag(m): m for m in marks}
    w, h = float(page.width), float(page.height)
    clip = (max(0.0, x - 1.4 * near), max(0.0, y - 1.4 * near), min(w, x + 1.4 * near), min(h, y + 1.4 * near))
    if clip[2] - clip[0] < 9 or clip[3] - clip[1] < 9:
        return None

    def look(dpi: int, dark: bool) -> List[Tuple[float, str, float, float]]:
        img, buf, k = page.render(clip, dpi).convert("RGB"), BytesIO(), 72.0 / dpi
        if dark:
            img = img.convert("L").point(lambda v: 0 if v < DARK else 255).convert("RGB")
        img.save(buf, "PNG")
        return sorted((math.dist((x, y), (clip[0] + px * k, clip[1] + py * k)), known[plain_tag(t)], clip[0] + px * k, clip[1] + py * k)
                      for px, py, t, _score in plan_ocr._boxes(buf.getvalue()) if plain_tag(t) in known)
    for dark in (False, True):
        first = look(216, dark)
        if not first or first[0][0] > near:
            continue
        got = []
        for at in (first, look(324, dark)):
            if not at or at[0][0] > near or any(o[1] != at[0][1] and o[0] < 2 * at[0][0] for o in at[1:]):
                return None
            got.append(at[0])
        return got[1][1:] if got[0][1] == got[1][1] and math.dist(got[0][2:], got[1][2:]) <= 6.0 else None
    return None


def is_counted(pg: Dict[str, Any], x: float, y: float) -> bool:
    return any(math.dist(_centre(p["box"]), (x, y)) <= AGAIN for p in pg["places"])


# ── the question on the screen ─────────────────────────────────────────────

def _and(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _things(noun: str, n: int) -> str:
    if n == 1 or noun[:1].isupper():
        return noun
    return noun if noun.endswith("s") else noun + "s"


def _floors_said(pages: Sequence[Dict[str, Any]]) -> str:
    """their floors, in short: "2nd floor", also where all that names one is a sheet's title"""
    short = lambda lv: _title_floors(lv) if re.search(r"\bPLANS?\b", str(lv).upper()) else []  # noqa: E731
    return _and(list(dict.fromkeys(f for p in pages for lv in p["levels"] for f in short(lv) or [lv])))


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int = 0, of: int = 0) -> Dict[str, Any]:
    vs = looks(u, answers)
    ans, stale = state(u, answers, vs)
    on = shown(u, answers, vs)
    vv = [vs[p["key"]] for p in on]
    rs = [r for v in vv for r in v["rings"]]
    n = sum(r["by"] != "off" for r in rs)
    put, new, off = (sum(r["by"] == b for r in rs) for b in ("person", "new", "off"))
    known = [m for v in vv for m in v["known"]]
    a = next((v["who"] for v in vv if v["state"] and v["who"]), None) or {}
    noun, marks = u["noun"], u["marks"]
    several = len(on) > 1
    looked = any(vs[p["key"]]["state"] == YES for p in u["pages"])            # (a plan is settled: this is the last look, at the others)
    others = looked and ans is None
    more = not looked and not several and len(u["pages"]) > 1 and ans is None  # the first look: the other plans come after a yes
    drawn = "" if u["kind"] == noun or noun == marks[0] else f" The drawing writes {marks[0]} beside {'it' if n == 1 else 'them'}."
    sizes = "" if len(marks) == 1 else (f" Each ring has its size written on it ({_and(marks[:6])}{' and more' if len(marks) > 6 else ''}). All of these sizes are "
                                        "counted already, so you do not have to show them."
                                        + (f" {_and(u['unplaced'])} {'is' if len(u['unplaced']) == 1 else 'are'} counted too, with no ring." if u["unplaced"] else ""))
    changed = ", ".join(x for x in (f"{put} put on" if put else "", f"{off} taken off" if off else "") if x)
    also = list(dict.fromkeys(s for p in on for s in p["also"]))
    typical = [p for p in on if len(p["levels"]) > 1]
    things = _things(noun, 2)
    found = f"We found the same miss on {_floors_said([p for p, v in zip(on, vv) if any(r['by'] == 'new' for r in v['rings'])])}: {new} more. "
    sets = len({t for p in u["pages"] for t in p["tracks"]}) > 1              # (two drawing sets: each plan says whose it is)
    where = _floors_said(on) + f" (sheet{'s' if several else ''} {_and([str(p.get('sheet_number')) for p in on])})"
    return {"kind": KIND, "id": u["id"], "group_id": "counts", "spot_id": u["id"], "number": number, "of": of, "tap": True,
            "title": f"{things} on {_and([str(p.get('sheet_number')) for p in on])}", "tag": marks[0] if len(marks) == 1 else u["kind"],
            "sheet": str(on[0].get("sheet_number") or ""),
            "question": (found if new and several else "") + (f"Does every {noun} on these plans have a ring?" if several else
                                                             f"Does every {noun} on this plan have a ring{' now' if changed or new else ''}?"),
            "where": where,
            "help": (("The drawings changed since this was answered, so it is asked again. " if stale else "")
                     + (f"{len(known)} of the places you showed {'is' if len(known) == 1 else 'are'} counted already ({_and(list(dict.fromkeys(known)))}), so nothing was added there. "
                        if known and ans is None else "")
                     + (f"The rings are as you left them ({changed}). " if changed and ans is None else "")
                     + (found if new and not several else "") + ("The rings that say NEW were found because of what you showed. " if new else "")
                     + (f"{'These are the other plans' if several else 'This is the other plan'}, and this is the last look for {things}. " if others else "")
                     + f"There {'is 1 ring' if n == 1 else f'are {n} rings'}{f' on {len(on)} plans' if several else ', each with a number' if len(marks) == 1 else ''}.{drawn}{sizes} "
                     f"Make the picture bigger and look over {'every plan' if several else 'the whole plan'}. If one has no ring, or a ring is round something else, answer No and tap it."
                     + (f" The same floor is also on sheet{'s' if len(also) > 1 else ''} {_and(also)}: it is counted once, from this sheet." if also else "")
                     + (f" {'One' if several else 'This one'} plan is for {len(typical[0]['levels'])} floors, and each floor counts the same." if typical else "")),
            "finishes": ("" if len(marks) == 1 else "All the sizes are asked about here together, and each ring has its size written on it. ") + f"A Yes makes this the number for {'these plans' if several else 'this plan'}"
                        + (f". For the engineer it stays listed: {u['against']}." if u["against"] and u["source"] == EQUIPMENT else ", with your name on it.")
                        + (f" Then one last look at the other plans together ({len(u['pages']) - 1}), and that is all for {things}." if more else ""),
            "tap_title": "Tap what is wrong",
            "tap_help": f"Tap each {noun} that has no ring. Tap a ring that is round something else to take it off. Then look once more.",
            "rings": n, "more_plans": more, "buttons": dict(BUTTONS), "picture_hash": geometry_hash(u, answers, vs), "geometry_hash": geometry_hash(u, answers, vs),
            "plans": [{"key": p["key"], "sheet": str(p.get("sheet_number") or ""), "name": _floors_said([p]) + (f", {p['set']}" if sets and p["set"] else ""), "rings": sum(r["by"] != "off" for r in v["rings"]),
                       "new": sum(r["by"] == "new" for r in v["rings"])} for p, v in zip(on, vv)],
            "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers), "answer": ans, "stale": stale,
            "answered_by": str(a.get("answered_by_name") or "") if ans else "", "provenance": provenance(a) if ans and a else ""}


# ── the picture ────────────────────────────────────────────────────────────

GREEN, BLUE, ORANGE, GREY = (22, 163, 74), (37, 99, 235), (194, 65, 12), (120, 120, 120)


def ring_words(u: Dict[str, Any], r: Dict[str, Any]) -> str:
    """what is written on a ring: its size where the kind has several, else its number; and NEW where the app found it because of
    what a person showed (never told by the colour alone)"""
    word = str(r["n"]) if len(u["marks"]) == 1 else str(r["mark"] or "size not read")
    return f"NEW {word}" if r["by"] == "new" else word


def render(page: Any, u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], *, key: Any = None, width_px: int = 3200) -> Tuple[bytes, int, int, Tuple[float, ...]]:
    """(png, width, height, the part of the sheet it shows): the whole plan, a ring round each counted place with its size - green
    the app's, blue a person's, orange and NEW what was found because of a person's; a grey broken one where a person took it off."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    from lib.plan_spot_questions import _font, floor_box
    clip = floor_box(page)
    img = page.render(clip, max(24, int(72 * width_px / (clip[2] - clip[0])))).convert("RGB")
    k = img.width / (clip[2] - clip[0])
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    colours = {"app": GREEN, "person": BLUE, "new": ORANGE}
    all_ = [dict(r, px=(r["x"] - clip[0]) * k, py=(r["y"] - clip[1]) * k, pr=r["r"] * k) for r in rings(u, answers, key)]
    for r in all_:
        if r["by"] != "off":
            od.ellipse((r["px"] - r["pr"], r["py"] - r["pr"], r["px"] + r["pr"], r["py"] + r["pr"]), fill=colours[r["by"]] + (45,))
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    d = ImageDraw.Draw(img)
    w = max(3, int(round(k * 2.2)))
    for r in all_:
        x, y, q = r["px"], r["py"], r["pr"]
        if r["by"] == "off":
            for s in range(0, 360, 40):
                d.arc((x - q, y - q, x + q, y + q), s, s + 20, fill=GREY, width=w)
            continue
        colour = colours[r["by"]]
        d.ellipse((x - q - w, y - q - w, x + q + w, y + q + w), outline=colour, width=w)
        size = max(14, int(min(q * 0.7, 15 * k) * (1 if len(u["marks"]) == 1 else 0.75)))
        font, text = _font(size), ring_words(u, r)
        tw = d.textlength(text, font=font)
        # the words stand on the ring's top right, clear of the tag inside it
        cx, cy = min(x + q * 0.8, img.width - tw - size * 0.5), max(size * 0.7, y - q * 0.8)
        d.rounded_rectangle((cx - size * 0.3, cy - size * 0.65, cx + tw + size * 0.3, cy + size * 0.65), radius=size * 0.4, fill=colour)
        d.text((cx, cy - size * 0.6), text, fill=(255, 255, 255), font=font)
    buf = BytesIO()
    img = img.quantize(64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    img.save(buf, "PNG")
    return buf.getvalue(), img.width, img.height, tuple(clip)


# ── what the takeoff says ──────────────────────────────────────────────────

#: how a number got here that the plans prove by themselves. It is said of the places that are counted, and not that there are no others
PRINTED = "each one counted has its tag printed"
_OWN = re.compile(r"^\S+: \d+ counted(?:, each with its tag printed)?; the schedule says |^\S+: \d+ counted, but no schedule lists it|\bNot asked: the app |\btheir numbers are not added\b|[Qq]uestions? about it (?:is|are) open|\btook \d+ off on\b|\bshowed \d+ more on\b|\bsaid that not every one is counted on\b|\b[Aa] person (?:counted|said)\b|"
                  rf"^(?:\S+: )?(?i:{SAID})")


def is_own(reason: Any) -> bool:
    """a sentence this module wrote whole: shown as it is"""
    return bool(_OWN.search(str(reason or "")))


def _same_level(a: str, b: str) -> bool:
    from lib.plan_takeoff_plain import floor_key
    return a == b or floor_key(a) == floor_key(b)


def apply(takeoff: Any, model: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Any:
    """The takeoff with every number a person confirmed put in, and with the true state of the others said."""
    from lib.plan_takeoff_export import BUILDING, FLOOR, Line, typical_check
    units = {u["id"]: u for u in model["units"]}
    seen = {i: looks(u, answers) for i, u in units.items()}
    counted = lambda v, mark: sum(1 for r in v["rings"] if r["mark"] == mark and r["by"] != "off")  # noqa: E731
    lines, refused = list(takeoff.lines), list(takeoff.refused)
    put: set = set()                                      # (mark, plan) with its number from here: _also_shown adds nothing to it
    for it in model["items"]:
        mine = lambda ln: (ln.trade, ln.item, ln.tag, ln.set_label) == (it["trade"], it["item"], it["mark"], it["set_label"])  # noqa: B023,E731
        old = [ln for ln in refused if mine(ln) and (ln.scope == BUILDING or it["scope"] == "floor") and not ln.counted]
        if old and it.get("why_not"):                     # said once, on the building's line, and not again on each of the sheets
            refused = [ln for ln in refused if not (mine(ln) and ln.scope == FLOOR and FO.NOT_ADDED in ln.reason)]
        if not old:
            continue                                      # another part of the takeoff said something else about it
        alone = is_proven(it)
        if alone or it.get("least") and not any(p.get("gone") for p in it["pages"]) and not any(v["state"] or v["ok"].get(it["mark"]) for i in {p.get("unit") for p in it["pages"]} & set(units) for v in seen[i].values()):
            low = f"at least this many: {it['against']}" if it.get("least") else f"at least this many: {it['blank']}" if it.get("blank") else ""
            new = [Line(it["trade"], it["item"], it["mark"], FLOOR, lv, float(len(p["boxes"])), "ea", it["set_label"], str(p.get("sheet_number") or ""),
                        f"{p.get('sheet_number')}: {p.get('file_name') or ''} p{p.get('page_number')}",
                        "; ".join([PRINTED] + ([typical_check(p["typical"])] if p.get("typical") else []) + ([low] if low else [])), "", minimum=bool(low))
                   for p in it["pages"] for lv in p["levels"]]
            lines = [ln for ln in lines if not mine(ln)] + new
            opened = "" if alone else ". " + _cap(it.get("why_not") or f"a question about it is open ({len(it['pages'])} plan{'s' if len(it['pages']) != 1 else ''})")
            refused = [ln for ln in refused if not any(ln is o for o in old)] + [old[0]._replace(scope=BUILDING, level="", counted=True, reason=number_said(it) + opened)]
            continue
        done, opened, said_no = [], 0, 0
        for p in it["pages"]:
            u = units.get(p.get("unit"))
            if u is None:
                continue
            v = seen[u["id"]][p["at"]]
            by_mark = v["ok"].get(it["mark"])
            if v["state"] == YES or by_mark:
                done.append((p, counted(v, it["mark"]), by_mark or v["who"]))
            else:
                said_no += v["state"] == NO
                opened += v["state"] != NO
        on_its = {p.get("at") for p in it["pages"]}
        for u in units.values():                          # one of them on a plan the app had none of them on
            for q in u["pages"] if u["source"] == it["source"] and it["mark"] in u["marks"] else ():
                v = seen[u["id"]][q["key"]]
                if q["key"] not in on_its and it["track"] in q["tracks"] and v["state"] == YES and counted(v, it["mark"]):
                    done.append((q, counted(v, it["mark"]), v["who"]))
                    put.add((it["track"], it["mark"], q["key"]))
        new: List[Any] = []
        for p, n, a in done:
            by = f"counted by {_who(a)}: confirmed by a person from the drawing"
            for lv in p["levels"]:
                if n:
                    new.append(Line(it["trade"], it["item"], it["mark"], FLOOR, lv, float(n), "ea", it["set_label"], str(p.get("sheet_number") or ""),
                                    f"{p.get('sheet_number')}: {p.get('file_name') or ''} p{p.get('page_number')}", by, ""))
        whole = bool(done) and sum(p.get("at") is not None for p, _n, _a in done) == sum(not p.get("once") for p in it["pages"])      # (a mark with no plan to show is never settled)
        # a plan whose every ring a person took off counts none: its floors are settled, and no older number of theirs stays
        settled_on = [lv for p, _n, _a in done for lv in p["levels"]]
        lines = [ln for ln in lines if not (mine(ln) and any(_same_level(ln.level, lv) for lv in settled_on))] + new
        total = sum(n * len(p["levels"]) for p, n, _a in done)
        on = _and(settled_on)
        head = old[0]
        # the plans that are settled have nothing left out any more
        settled = old if whole else [ln for ln in old if ln.scope == FLOOR and any(_same_level(ln.level, lv) for lv in settled_on)]
        refused = [ln for ln in refused if not any(ln is o for o in settled)]
        name = it["mark"] if it["source"] == EQUIPMENT else f"{it['mark']} ({it['noun']})"
        if done and it["against"] and (whole or it["scope"] == "floor") and not (whole and it["says"] is not None and total == it["says"]):
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=(
                f"{name}: a person counted {total} on {'the plans' if whole and it['scope'] == 'building' else on}, but {it['against']}"
                + _then(it))))
        elif done and it.get("short_floor"):              # (confirmed on the plans there are, and a floor has none)
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=f"{name}: a person counted {total} on {on}, and that is the least there are. {_cap(it['short_floor'])}"))
        elif done and it.get("blank"):                    # (... and the app could not read one more: the schedule's own number stands)
            least = "" if it["says"] is not None and total == int(it["says"]) else ", and that is the least there are"
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=f"{name}: a person counted {total} on {on}{least}. {_cap(it['blank'])}"))
        elif done and it.get("away"):                     # (the plans that were shown are settled, and another sheet prints more)
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=f"{name}: a person counted {total} on {on}. {_cap(it['away'])}"))
        elif whole and not total:                         # (never gone without a word)
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=f"{name}: a person counted none on {on}"))
        rest = [ln for ln in old if not any(ln is o for o in settled)]
        bits = []
        if done and it["scope"] == "building":
            bits.append(f"a person counted {total} on {on}")
        if said_no:
            bits.append(f"a person said that not every one is counted on {said_no} plan{'s' if said_no != 1 else ''}, and did not show which: "
                        "count them by hand")
        if opened:
            bits.append(f"a question about it is open ({opened} plan{'s' if opened != 1 else ''})")
        if it.get("why_not"):
            bits.append(it["why_not"])
        if bits and rest:
            tail = ". ".join(b[:1].upper() + b[1:] for b in bits)
            refused = [ln._replace(reason=f"{(it['base'] or ln.reason).rstrip('.')}. {tail}") if any(ln is o for o in rest) else ln for ln in refused]
    return _set_aside(_also_shown(takeoff._replace(lines=lines, refused=refused), model, answers, seen, put), model, answers, seen)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _whose(rings: Sequence[Dict[str, Any]], v: Dict[str, Any]) -> str:
    """who put these rings on or took them off; whoever settled the plan where that was not kept"""
    return _and(list(dict.fromkeys(_who(r.get("who") or v["who"]) for r in rings)))


def _by_print(m: Dict[str, Any], key: str) -> bool:
    """every counted place of the mark on this plan is proven by the drawing's own print: that number stands"""
    return is_proven(m) if "proven" in m else any(p.get("printed") is True and key.split(":")[:2] == ("%s:%d" % _sheet(p)).split(":") for p in m["pages"])


def _set_aside(takeoff: Any, model: Dict[str, Any], answers: Dict[str, Dict[str, Any]], seen: Dict[str, Dict[str, Any]]) -> Any:
    """A PERSON'S WORD IS NEVER LOST. What someone said of a mark that no open question is about and no number holds (a ring taken off that
    the print proves, a No, a place shown and never confirmed) is listed once as something to check, with their name."""
    from lib.plan_takeoff_export import BUILDING, Line
    if not answers:
        return takeoff
    refused = list(takeoff.refused)
    for u in model.get("kinds") or ():
        vs = seen.get(u["id"]) or looks(u, answers)
        for pg in u["pages"]:
            v = vs[pg["key"]]
            if u.get("asked") and v["state"] != YES and pg["asked"]:
                continue                                  # (its question is open, and shows what was said)
            on, said = _and(pg["levels"]), []             # [(mark or None, what, who, how many)]
            here = {m["mark"]: m for m in reversed(model.get("kin") or ()) if (m["source"], letters(m["mark"])) == (u["source"], u["kind"]) and m["track"] in pg["tracks"]}
            for mark in u["marks"]:
                if mark in pg["asked"] and v["state"] == YES:
                    continue                              # (the number is what they said)
                rs = [r for r in v["rings"] if r["mark"] == mark]
                off = [r for r in rs if r["by"] == "off" and not r.get("learned") and (not r.get("sure") or mark in here and _by_print(here[mark], pg["key"]))]
                put = [r for r in rs if r["by"] == "person" and not r.get("sure")]
                said += [(mark, "off", _whose(off, v), len(off))] * bool(off) + [(mark, "put", _whose(put, v), len(put))] * bool(put)
                for a in v["old"]:                        # an answer to the mark's own question, on places that are counted otherwise now
                    if a["mark"] == mark and a.get("base_hash") not in (pg["old"].get(mark) or {}).get("base", ()) and a.get("removed"):
                        said.append((mark, "off", _who(a), len(a["removed"])))
                    if a["mark"] == mark and a.get("answer") == NO and not a.get("added") and not a.get("removed"):
                        said.append((mark, "no", _who(a), 0))
            e = v["entry"]
            if e is not None and e.get("answer") == NO and not e.get("points") and not e.get("off"):
                said.append((None, "no", _who(e), 0))
            for mark, what, who, n in said:
                m = here.get(mark) or next(iter(here.values()), None)
                if m is None:
                    continue
                name, held = mark or u["kind"], next((len(p["boxes"]) for p in m["pages"] if mark and ("%s:%d" % _sheet(p)) == ":".join(pg["key"].split(":")[:2])), None)
                now = f" The app counts {held} there now." if held is not None else ""
                text = {"off": f"{name}: {who} took {n} off on {on}.{now} Look at it on the drawing",
                        "put": f"{name}: {who} showed {n} more on {on}, and nobody has confirmed it.{now} Look at it on the drawing",
                        "no": f"{name}: {who} said that not every one is counted on {on}, and did not show which.{now} Look at it on the drawing"}[what]
                if not any(ln.reason == text for ln in refused):
                    refused.append(Line(m["trade"], m["item"], name, BUILDING, "", None, "ea", m["set_label"] or next(
                        (ln.set_label for ln in [*takeoff.lines, *takeoff.refused] if ln.item == m["item"]), ""), str(pg.get("sheet_number") or ""),
                        f"{pg.get('sheet_number')}: {pg.get('file_name') or ''} p{pg['page_number']}", "", "", text, counted=True))
    return takeoff._replace(refused=refused)


def _also_shown(takeoff: Any, model: Dict[str, Any], answers: Dict[str, Dict[str, Any]], seen: Dict[str, Dict[str, Any]], put: Any = ()) -> Any:
    """What people showed of the sizes nobody had a doubt about, and the places whose size nobody could read: each on the line it
    belongs to, the second on a line of its own, and never lost."""
    from lib.plan_takeoff_export import BUILDING, FLOOR, Line
    lines, refused = list(takeoff.lines), list(takeoff.refused)
    if not answers:
        return takeoff
    for u in model.get("kinds") or ():
        vs = seen.get(u["id"]) or looks(u, answers)
        for mark in [*u["marks"], None]:
            flag: Dict[Any, List[Any]] = {}               # the schedule's other number, said once for all the floors
            for pg in u["pages"]:
                v = vs[pg["key"]]
                if mark is not None and mark in pg["asked"]:
                    continue                              # (what was asked about is settled in apply())
                # (a place of a size waits for the yes on its picture, given on what is counted of that size now: _set_aside)
                put_on = [r for r in v["rings"] if r["mark"] == mark and r["by"] in ("person", "new") and (mark is None or r.get("sure"))]
                took = [r for r in v["rings"] if r["mark"] == mark and r["by"] == "off" and not r.get("learned") and r.get("sure")]
                of_sets: Dict[Any, Dict[str, Any]] = {}   # the mark once in each drawing set that has this plan
                for m in model.get("kin") or ():
                    if (m["source"], letters(m["mark"])) == (u["source"], u["kind"]) and m["track"] in pg["tracks"] and (mark is None or m["mark"] == mark):
                        of_sets.setdefault(m["track"], m)
                for m in of_sets.values():
                    gone = [] if mark is not None and _by_print(m, pg["key"]) else took
                    more, less = len(put_on), len(gone)
                    if not more - less or not v["who"]:
                        continue
                    who, sheet = _whose([*put_on, *gone], v), str(pg.get("sheet_number") or "")
                    src = f"{sheet}: {pg.get('file_name') or ''} p{pg['page_number']}"
                    of_set = lambda ln: not m["set_label"] or ln.set_label == m["set_label"]  # noqa: B023,E731
                    of_mark = [i for i, ln in enumerate(lines) if ln.item == m["item"] and of_set(ln) and (ln.tag == mark if mark else letters(ln.tag) == u["kind"])]
                    label = lines[of_mark[0]].set_label if of_mark else m["set_label"] or next((ln.set_label for ln in [*lines, *refused] if ln.item == m["item"]), "")
                    floors = _and(pg["levels"])
                    if mark is None:
                        for lv in pg["levels"]:
                            lines.append(Line(m["trade"], m["item"], f"{u['kind']}, size not read", FLOOR, lv, float(more), "ea", label, sheet, src,
                                              f"shown by a person, size not read ({who}): in no size's number", ""))
                        for i in of_mark:
                            ln = lines[i]
                            if ln.scope == BUILDING or any(_same_level(ln.level, lv) for lv in pg["levels"]):
                                lines[i] = ln._replace(minimum=True, check="; ".join(x for x in (ln.check, (
                                    f"at least this many: a person showed {more} more on {floors} whose size is not read")) if x))
                        continue
                    if (m["track"], mark, pg["key"]) in put or (m["track"], mark, pg["key"]) in {(i["track"], i["mark"], p.get("at")) for i in model["items"] for p in i["pages"]}:
                        continue
                    on_floors = [ln for ln in (lines[i] for i in of_mark) if ln.scope == FLOOR]
                    if not of_mark or on_floors and not any(_same_level(ln.level, lv) for ln in on_floors for lv in pg["levels"]):
                        lines += [Line(m["trade"], m["item"], mark, FLOOR, lv, float(more), "ea", label, sheet, src,
                                       f"counted by {who}: confirmed by a person from the drawing", "") for lv in pg["levels"] if more > 0]
                    said = " and ".join(x for x in (f"{more} more shown" if more else "", f"{less} taken off" if less else "") if x)
                    for i in of_mark:
                        ln = lines[i]
                        times = len(pg["levels"]) if ln.scope == BUILDING else sum(_same_level(ln.level, lv) for lv in pg["levels"])
                        if times and ln.qty is not None and ln.scope in (BUILDING, FLOOR):
                            check = "; ".join(x for x in ln.check.split("; ") if not re.match(r"schedule QTY \d+ agrees$", x))
                            lines[i] = ln._replace(qty=ln.qty + times * (more - less), check="; ".join(x for x in (check, f"{said} by {who} on {floors}") if x))
                    if m.get("says") is not None:
                        f = flag.setdefault((m["item"], label), [m, 0, [], sheet, src])
                        f[1], f[2] = f[1] + (more - less) * len(pg["levels"]), f[2] + list(pg["levels"])
            for (_item, label), (m, net, on, sheet, src) in flag.items():
                now = [i for i, ln in enumerate(lines) if (ln.item, ln.tag, ln.set_label, ln.scope) == (m["item"], mark, label, BUILDING) and ln.qty is not None]
                if net and now and str(m["says"]) == f"{lines[now[0]].qty:g}":          # (with what they said it is the schedule's number)
                    ln = lines[now[0]]
                    lines[now[0]] = ln._replace(check="; ".join(x for x in (f"schedule QTY {m['says']} agrees", ln.check) if x))
                elif net:
                    refused.append(Line(m["trade"], m["item"], mark, BUILDING, "", None, "ea", label, sheet, src, "", "", (
                        f"{mark}: a person counted {abs(net)} {'more' if net > 0 else 'fewer'} on {_and(on)} than the app, but the schedule says {m['says']}"
                        + _then(m)), counted=True))
        if not u.get("asked"):
            new = [(pg, sum(r["by"] == "new" for r in vs[pg["key"]]["rings"])) for pg in u["pages"]]
            m = next((m for m in model.get("kin") or () if (m["source"], letters(m["mark"])) == (u["source"], u["kind"])), None)
            if m and any(n for _p, n in new):
                refused.append(Line(m["trade"], m["item"], u["kind"], BUILDING, "", None, "ea", m["set_label"], "", "", "", "", (
                    f"{u['kind']}: a person counted one the app had left out, and there are {sum(n for _p, n in new)} more like it on "
                    f"{_floors_said([p for p, n in new if n])}. Look at them by hand")))
    return takeoff._replace(lines=lines, refused=refused)
