"""WHICH ROOM IS THIS, AND WHICH OF TWO AREAS IS RIGHT.

The plan prints a room's area under its name, and the apartment (Light & Air) table prints it again. Two things leave a printed
area out of the count (lib.plan_areas), and a person can settle both by looking at one picture:

  room_name   a figure whose room name could not be read: "Which room is this?", a few of the set's own room names, "It is not
              a room", "Not sure".
  room_area   the plan prints one figure and the table another for the same room: BOTH places in the picture, "Which one is
              right?", the two figures, "They are two different rooms", "Not sure".

WHICH TABLE ROW IS SHOWN is chosen by the apartment printed nearest to the label. That is not proof (about one in ten is wrong),
so it decides nothing: it only chooses the picture, and the person says whether the two are one room.

An answer counts for the drawing set and the places it was given for, and only while the file, the place and the figures are what
the picture showed: anything else is asked again. The same room at the same place on several floors is one question that names the
floors. At most MAX_PER_SET a set, those that settle the most rooms first; every other one is listed with the reason it is not
asked. AN ANSWER NEVER HIDES THE DISAGREEMENT: findings() lists it for the architect, answered or not.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_enclosed_names import is_no_room

COLLECTION = "plan_room_answers"
NAME_Q, AREA_Q = "room_name", "room_area"
YES, NO, NOT_SURE = "yes", "no", "not_sure"
#: at most this many room questions for one drawing set, answered ones included
MAX_PER_SET = 6
#: room names offered for a figure with no name
MAX_NAMES = 5
#: the same place on another floor's sheet (points)
SAME_PT = 12.0
#: an apartment's tag is looked for this far from a label (text heights)
TAG_REACH = 45.0
KIND_FINDING = "drawings_disagree_room_area"
_TBL, _PLAN = "Light & Air table", "plan label"

NOT_ASKED_CAP = f"at most {MAX_PER_SET} room questions are asked for one set of drawings, those that settle the most first"
NOT_ASKED_NO_ROW = ("the apartment printed nearest to this label has no row left in the apartment table that could be this room, so there "
                    "are no two figures to choose from")
NOT_ASKED_NO_TAG = "the app could not tell which apartment this label is in, so it does not know which row of the table to show"
NOT_ASKED_OLD = "the drawings were read before the app kept the apartment beside a label: they have to be read again first"
NOT_ASKED_BIG = ("it is more than three times the largest room named in this set, so it is taken for the area of a floor or a lot, not of a room, "
                 "and is not counted")
NOT_ASKED_NO_NAMES = "no room name was read anywhere in this set, so there is nothing to choose from"


# ── the apartment printed nearest to a label ───────────────────────────────

_APT = re.compile(r"^(?:APT|APARTMENT|UNIT)\.?#?$", re.I)
_APT_ID = re.compile(r"^(?:APT|APARTMENT|UNIT)\.?\s*#\s*(\S+)$", re.I)
_UNIT = re.compile(r"^(?:\d{1,2}[A-Z]{1,2}|[A-Z]|\d{1,3})$")


def _units_in(text: str) -> List[str]:
    parts = [p for p in re.split(r"[,&/\s#:]+", str(text).upper()) if p]
    return parts if parts and all(_UNIT.match(p) for p in parts) else []


def apartment_tags(word_boxes: Sequence[tuple]) -> List[Tuple[List[str], List[float]]]:
    """[(the apartments it names, its box)] for every "APT 2A", "APT #C" or "APT #" over "5A,6A,7A" printed on the sheet."""
    ltr = [w for w in word_boxes if w[5] == "ltr" and str(w[0]).strip()]
    out = []
    for w in ltr:
        got = _APT_ID.match(w[0])
        if got and _units_in(got.group(1)):
            out.append((_units_in(got.group(1)), [float(v) for v in w[1:5]]))
            continue
        if not _APT.match(w[0]):
            continue
        h = w[4] - w[2]
        cy = (w[2] + w[4]) / 2
        after = sorted((c for c in ltr if c is not w and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and 0 <= c[1] - w[3] <= 3 * h), key=lambda c: c[1])
        under = [c for c in ltr if 0 <= c[2] - w[4] <= 0.9 * h and c[1] < w[3] + 3 * h and c[3] > w[1] - 3 * h]
        for c in [x for x in after if x[0].strip() != "#"][:1] or sorted(under, key=lambda c: abs((c[1] + c[3]) - (w[1] + w[3])))[:1]:
            if _units_in(c[0]):
                out.append((_units_in(c[0]), [min(w[1], c[1]), min(w[2], c[2]), max(w[3], c[3]), max(w[4], c[4])]))
    return out


def beside_apartment(tags: Sequence[Tuple[List[str], List[float]]], box: Sequence[float], cells: Sequence[Any] = ()) -> Dict[str, Any]:
    """What a refused label's row keeps: {"near_apt": the apartments the nearest tag names ([] when none is near), "near_apt_box"}.
    `cells`: the table's rows; a heading inside the table is no apartment on the plan."""
    if cells:
        bx = [min(c.box[0] for c in cells), min(c.box[1] for c in cells), max(c.box[2] for c in cells), max(c.box[3] for c in cells)]
        tags = [t for t in tags if not (t[1][0] < bx[2] and t[1][2] > bx[0] and t[1][1] < bx[3] and t[1][3] > bx[1] - 40)]
    h = max(1.0, box[3] - box[1])
    mid = lambda b: ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)  # noqa: E731
    far = lambda t: ((mid(t[1])[0] - mid(box)[0]) ** 2 + (mid(t[1])[1] - mid(box)[1]) ** 2) ** 0.5  # noqa: E731
    near = min(tags, key=far, default=None)
    if near is None or far(near) > TAG_REACH * h:
        return {"near_apt": [], "near_apt_box": None}
    return {"near_apt": list(near[0]), "near_apt_box": [round(v, 1) for v in near[1]]}


# ── the questions the stored rows raise ────────────────────────────────────

def _p(r: Dict[str, Any]) -> Dict[str, Any]:
    return r.get("payload") or {}


def _track(r: Dict[str, Any]) -> str:
    from lib import plan_areas as A
    return str(A._row_track(r) or "filed")


def _floors(r: Dict[str, Any]) -> List[str]:
    from lib import plan_search as S
    got = [str(x) for x in S.typical_levels(r)]
    if got:
        return got
    lv = S._title_level(r.get("sheet_title"))
    return [str(lv)] if lv is not None else []


def _times(r: Dict[str, Any]) -> int:
    from lib import plan_search as S
    return max(1, len(S.typical_levels(r)))


def _page(r: Dict[str, Any]) -> tuple:
    """THE SET OF DRAWINGS, the file and the page. One file may stand in two sets, and an answer is for the set it was given for: every
    key a row is found by begins here or in _page_of, so none is without its set."""
    return (_track(r), str(r.get("file_hash") or r.get("file_id") or ""), str(r.get("page_number")))


def _page_of(u: Dict[str, Any], p: Dict[str, Any]) -> tuple:
    """_page of one place of a question."""
    return (u["track"], str(p["file_hash"] or p["file_id"] or ""), str(p["page_number"]))


def _box_key(box: Sequence[float]) -> tuple:
    return tuple(round(float(v), 1) for v in box or ())


def _spot(r: Dict[str, Any]) -> tuple:
    """The row's own place: its set, its page, its printed box."""
    return _page(r) + (_box_key(_p(r).get("printed_box")),)


def _at(r: Dict[str, Any]) -> tuple:
    """... and its apartment."""
    return _spot(r) + (str(r.get("unit") or ""),)


def _named(r: Dict[str, Any]) -> tuple:
    """The rows of one room name on one page of one set."""
    return _page(r) + (str(_p(r).get("name")),)


def _kind(r: Dict[str, Any]) -> Optional[str]:
    """"label" (a plan label whose figure the table does not have) | "line" (a table row whose own label was not found) |
    "unread" | None"""
    from lib import plan_areas as A
    k, sb = A.stated_kind(r), list(_p(r).get("stated_by") or [])
    if k == "unread":
        return "unread"
    if k == "refused":
        return "label" if sb[:1] == [_PLAN] else "line"
    return "line" if k == "table" else None


def _table_figure(r: Dict[str, Any]) -> Optional[float]:
    v = _p(r).get("printed_sf")
    if v is None:
        v = (_p(r).get("stated_values") or {}).get("table")
    return float(v) if isinstance(v, (int, float)) else None


def _letter(units: Sequence[Any]) -> tuple:
    """The apartments' letters: 5N, 6N and 7N are one apartment on three floors."""
    return tuple(sorted({re.sub(r"^\d+(?=[A-Z])", "", str(u or "")) for u in units}))


def _place(r: Dict[str, Any]) -> Dict[str, Any]:
    return {"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
            "page_number": r.get("page_number"), "floors": _floors(r), "times": _times(r), "box": [float(v) for v in _p(r).get("printed_box") or ()]}


def _qid(*key: Any) -> str:
    return "room-" + hashlib.sha1(repr(key).encode("utf-8", "surrogatepass")).hexdigest()[:24]


def mine(question_id: Any) -> bool:
    return str(question_id).startswith("room-")


def _seal(u: Dict[str, Any]) -> Dict[str, Any]:
    """The question with its id (the set, the sheet and the place) and its geometry_hash: every file, place and figure its answer is for."""
    first = u["places"][0]
    u["id"] = _qid(u["track"], u["kind"], first["sheet"], [round(v) for v in first["box"][:2]], u["name"], u["printed"])
    def seal(floors) -> str:
        return hashlib.sha1(repr([u["kind"], u["track"], u["name"], u["printed"], u.get("table"), [
            (str(p["file_hash"] or p["file_id"]), p["page_number"], p["box"], floors(p), p.get("units"), p.get("table_box"), p.get("boxes"))
            for p in u["places"]]]).encode()).hexdigest()[:16]
    u["geometry_hash"] = seal(lambda p: p["floors"])
    # the same place on the same page, stored while the one floor its title names ("LEVEL 2 PLAN") had no number yet
    u["geometry_was"] = seal(lambda p: [] if p["times"] == 1 else p["floors"]) if any(len(p["floors"]) == 1 and p["times"] == 1 for p in u["places"]) else None
    u["rooms"] = sum(p["times"] * len(p.get("boxes") or [0]) for p in u["places"])
    u["sf"] = round(u["rooms"] * u["printed"], 1)
    return u


def _near_box(a: Sequence[float], b: Sequence[float], tol: float = SAME_PT) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def _lines(rows: Sequence[Dict[str, Any]]) -> Dict[tuple, List[Dict[str, Any]]]:
    """{_named: the table's rows whose own label was not found}, one entry a printed row whatever apartments it names."""
    by: Dict[tuple, Dict[tuple, Dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        if _kind(r) != "line" or _table_figure(r) is None or not _p(r).get("printed_box"):
            continue
        ln = by[_named(r)].setdefault(
            _spot(r), {"sf": _table_figure(r), "box": [float(v) for v in _p(r)["printed_box"]], "units": [], "rows": [],
                        "labels": int(_p(r).get("plan_labels") or 0)})
        ln["units"].append(r.get("unit"))
        ln["rows"].append(r)
    # a stored row's box can reach into the row under it: one line of print is as high as the lowest row on the page
    low: Dict[tuple, float] = {}
    for r in rows:
        b = _p(r).get("printed_box")
        if b and _TBL in (_p(r).get("stated_by") or []) and _kind(r) != "label":
            low[_page(r)] = min(low.get(_page(r), 9e9), float(b[3]) - float(b[1]))
    for key, v in by.items():
        for ln in v.values():
            ln["show"] = ln["box"][:3] + [min(ln["box"][3], round(ln["box"][1] + low[key[:-1]], 1))]
    return {k: list(v.values()) for k, v in by.items()}


def _short_of(lines: Sequence[Dict[str, Any]]) -> int:
    """How many of these table rows have no label of their own on the plan: rows of one figure, less the labels that print it."""
    by: Dict[float, List[Dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        by[ln["sf"]].append(ln)
    return sum(max(0, len(v) - v[0]["labels"]) for v in by.values())


def _pairs(rows: Sequence[Dict[str, Any]], lines: Dict[tuple, List[Dict[str, Any]]]):
    """-> ([(label row, table line)], [(label row, why there is no pair)])"""
    pairs, left = [], []
    by: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if _kind(r) == "label":
            by[_named(r)].append(r)
    for key, ls in by.items():
        taken: set = set()

        def far(r):
            a, b = _p(r).get("near_apt_box"), _p(r).get("printed_box")
            return (a[0] + a[2] - b[0] - b[2]) ** 2 + (a[1] + a[3] - b[1] - b[3]) ** 2 if a and b else 9e18
        for r in sorted(ls, key=lambda r: (far(r), _at(r))):
            if "near_apt" not in _p(r):
                left.append((r, NOT_ASKED_OLD))
                continue
            near = {str(u) for u in _p(r).get("near_apt") or []}
            if not near:
                left.append((r, NOT_ASKED_NO_TAG))
                continue
            ln = next((x for x in lines.get(key, []) if near & {str(u) for u in x["units"]} and id(x) not in taken), None)
            if ln is None:
                left.append((r, NOT_ASKED_NO_ROW))
                continue
            taken.add(id(ln))
            pairs.append((r, ln))
    return pairs, left


def _label_figure(r: Dict[str, Any]) -> Optional[float]:
    v = (_p(r).get("stated_values") or {}).get("plan_label")
    return float(v) if isinstance(v, (int, float)) else None


def _names(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, List[float]]]:
    """{set: {a room name read on it: its figures}}, "BEDROOM #2" as BEDROOM; only names the closed lists know as a room's."""
    from lib import plan_areas as A
    out: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if A.stated_kind(r) in ("twice", "plan", "table") and isinstance(_p(r).get("printed_sf"), (int, float)):
            n = re.sub(r"\s*#?\s*\d+[A-Z]?$", "", re.sub(r"^(CLOSET) OF .*", r"\1", str(_p(r).get("name") or ""))).strip()
            if len(n) > 2 and (A._is_room_name(n) or A._is_a_space(n)):
                out[_track(r)][n].append(float(_p(r)["printed_sf"]))
    return out


def _offered(names: Dict[str, List[float]], sf: float, why: str, near: Sequence[str] = ()) -> List[str]:
    """The few names that are possible: those printed round the figure first (lib.plan_enclosed_names), then the rooms of the nearest size."""
    beside = [n for n in names if re.search(r'"[^"]*\b' + re.escape(n) + r'\b[^"]*"', why)]
    size = sorted(names, key=lambda n: (min(abs(v - sf) / max(v, sf, 1.0) for v in names[n]), -len(names[n]), n))
    out: Dict[str, str] = {}                            # "LIVINGROOM" and "LIVING ROOM" are one name
    for n in list(near) + beside + size:
        out.setdefault(re.sub(r"\W", "", n), n)
    return list(out.values())[:MAX_NAMES]


def units(rows: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Every room question the stored rows raise ("units"), and every left-out area no question can be made of ("left": the row and why)."""
    out: List[Dict[str, Any]] = []
    pairs, left = _pairs(rows, _lines(rows))

    def join(u: Dict[str, Any], same) -> None:
        """The same room at the same place on another floor is the same question."""
        to = next((x for x in out if x["kind"] == u["kind"] and x["track"] == u["track"] and x["name"] == u["name"]
                   and x["printed"] == u["printed"] and same(x)
                   and all((p["file_hash"], p["page_number"]) != (u["places"][0]["file_hash"], u["places"][0]["page_number"]) for p in x["places"])
                   and _near_box(x["places"][0]["box"], u["places"][0]["box"])), None)
        if to is None:
            out.append(u)
        else:
            to["places"] += u["places"]
    order = lambda r: (str(r.get("sheet_number") or ""), _at(r))  # noqa: E731
    for r, ln in sorted(pairs, key=lambda x: order(x[0])):
        sf = _label_figure(r)
        if sf is None:
            continue
        pl = dict(_place(r), units=[str(u) for u in ln["units"]], table_box=ln["box"], table_shown=ln["show"], apt_box=_p(r).get("near_apt_box"))
        join({"kind": AREA_Q, "track": _track(r), "set_label": _p(r).get("drawing_track_label"), "name": str(_p(r).get("name")),
              "printed": sf, "table": ln["sf"], "letter": _letter(ln["units"]), "places": [pl]},
             lambda x, ln=ln: x["table"] == ln["sf"] and x["letter"] == _letter(ln["units"]))
    names = _names(rows)
    groups: List[List[Dict[str, Any]]] = []             # figures alike and side by side on one sheet are one look
    for r in sorted((r for r in rows if _kind(r) == "unread" and _p(r).get("printed_box") and _p(r).get("printed_sf") is not None), key=order):
        b = _p(r)["printed_box"]
        reach = 9.0 * max(1.0, b[3] - b[1])
        g = next((g for g in groups if _page(g[0]) == _page(r) and _p(g[0])["printed_sf"] == _p(r)["printed_sf"]
                  and any(_near_box(_p(x)["printed_box"], b, reach) for x in g)), None)
        g.append(r) if g is not None else groups.append([r])
    for g in groups:
        r, tr = g[0], _track(g[0])
        offer = _offered(names.get(tr, {}), float(_p(r)["printed_sf"]), str(_p(r).get("why") or ""),
                         [n for x in g for n in _p(x).get("near_names") or []])
        if not offer:
            left += [(x, NOT_ASKED_NO_NAMES) for x in g]
            continue
        if names.get(tr) and float(_p(r)["printed_sf"]) > 3 * max(v for vs in names[tr].values() for v in vs):
            left += [(x, NOT_ASKED_BIG) for x in g]
            continue
        join({"kind": NAME_Q, "track": tr, "set_label": _p(r).get("drawing_track_label"), "name": "", "printed": float(_p(r)["printed_sf"]),
              "n": len(g), "offer": offer,
              "places": [dict(_place(r), boxes=[[float(v) for v in _p(x)["printed_box"]] for x in g])]}, lambda x, g=g: x["n"] == len(g))
    seen: set = set()
    for u in map(_seal, out):                           # two pages of a set under one sheet number: each its own question
        if u["id"] in seen:
            u["id"] = _qid(u["id"], _page_of(u, u["places"][0]), u.get("letter"), u.get("table"))
        seen.add(u["id"])
    return {"units": out, "left": left}


# ── what was answered ──────────────────────────────────────────────────────

def answer_doc_id(project_id: Any, qid: Any) -> str:
    return "roomq:" + hashlib.sha1(f"{project_id}|{qid}".encode()).hexdigest()[:24]


def options(u: Dict[str, Any]) -> Dict[str, str]:
    """{what a button sends: its words}"""
    if u["kind"] == AREA_Q:
        return {"plan": f"{u['printed']:g} sq ft, as on the plan", "table": f"{u['table']:g} sq ft, as in the apartment table"}
    return {n: n for n in u["offer"]}


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """lib.plan_layer_questions.standing for this question, from the answers given on THIS picture; "stale": what was answered was
    said of another file, place or figure, so it settles nothing now."""
    from lib import plan_layer_questions as lq
    evs = lq.events_of((answers or {}).get(u["id"]))
    now = [e for e in evs if e.get("geometry_hash") and e["geometry_hash"] in (u["geometry_hash"], u.get("geometry_was"))]
    words = dict(options(u), **{"": "said they are two different rooms" if u["kind"] == AREA_Q else "said it is not a room"})
    return dict(lq.standing(now, words), stale=bool(evs) and not now, before=lq.standing(evs, words)["said"] if evs and not now else "")


def settled(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The answer that decides this question now (yes with its pick, or no), or None."""
    st = state(u, answers)
    if st["disputed"] or st["stale"] or st["answer"] not in (YES, NO):
        return None
    if st["answer"] == YES and st["choice"] not in options(u) and u["kind"] == AREA_Q:
        return None
    return st["event"]


def rev_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    a = (answers or {}).get(u["id"])
    return 0 if not a else int(a.get("rev") or 1)


def evidence_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    return hashlib.sha1(repr([u["id"], u["geometry_hash"], sorted(options(u)), rev_of(u, answers)]).encode()).hexdigest()[:16]


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str, role: str, now: Any,
                choice: Optional[str] = None, prior: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The answer document; every earlier answer of the question is kept in `history`. ValueError: a pick that was not offered."""
    if answer == YES and str(choice or "") not in options(u):
        raise ValueError("pick one of the answers offered: " + ", ".join(options(u).values()))
    hist = list((prior or {}).get("history") or []) + ([{k: v for k, v in prior.items() if k not in ("history", "_id", "rev")}] if prior else [])
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "kind": u["kind"], "track": u["track"],
            "answer": answer, "choice": str(choice) if answer == YES else None, "geometry_hash": u["geometry_hash"], "name": u["name"],
            "printed": u["printed"], "table": u.get("table"), "settles": bool(prior) and state(u, {u["id"]: prior})["disputed"], "history": hist,
            "evidence": [{"sheet": p["sheet"], "file_hash": p["file_hash"], "page_number": p["page_number"], "box": p["box"]} for p in u["places"]],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


def provenance(a: Dict[str, Any]) -> str:
    from lib import plan_layer_questions as lq
    return lq.provenance(a)


def _who(a: Dict[str, Any]) -> str:
    from lib import plan_layer_questions as lq
    return f"{a.get('answered_by_name')}, {lq.role_name(a.get('answered_by_role'))}, {lq._day(a.get('answered_at'))}"


# ── which are asked ────────────────────────────────────────────────────────

def asked(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{"units": the questions on the screen, "not_asked": the others, each with its true reason}. At most MAX_PER_SET a set: the
    answered ones, which stay to be changed, then those that settle the most rooms, then the most square feet."""
    got = units(rows)
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for u in got["units"]:
        by[u["track"]].append(u)
    keep, cut = [], []
    for tr in sorted(by):
        us = sorted(by[tr], key=lambda u: (settled(u, answers) is None, -u["rooms"], -u["sf"], u["id"]))
        keep += us[:MAX_PER_SET]
        cut += us[MAX_PER_SET:]
    after = {_at(r): r for r in apply(rows, answers, got)}
    told = [{"id": u["id"], "track": u["track"], "sheet": u["places"][0]["sheet"], "says": _subject(u), "why": NOT_ASKED_CAP} for u in cut]
    for r, why in got["left"]:
        if _kind(after.get(_at(r), r)):                 # (an answer about its neighbour may have settled it)
            sf = _label_figure(r) if _kind(r) == "label" else _p(r).get("printed_sf")
            told.append({"id": _qid("left", _at(r)), "track": _track(r), "sheet": r.get("sheet_number"), "why": why,
                         "says": f"{float(sf):g} sq ft" + (f" printed for {_p(r).get('name')}" if _kind(r) == "label" else " with no room name read")})
    return {"units": keep, "not_asked": told}


def _subject(u: Dict[str, Any]) -> str:
    return (f"{u['name']}: {u['printed']:g} sq ft on the plan, {u['table']:g} in the apartment table" if u["kind"] == AREA_Q
            else f"{u['printed']:g} sq ft with no room name read")


def _floor_words(u: Dict[str, Any]) -> str:
    fl = list(dict.fromkeys(f for p in u["places"] for f in p["floors"]))
    if len(fl) > 1:
        return f"Your answer counts for floors {', '.join(fl[:-1])} and {fl[-1]}: the same room is drawn at the same place."
    sheets = list(dict.fromkeys(str(p["sheet"]) for p in u["places"]))
    return f"Your answer counts for sheets {', '.join(sheets)}: the same room is drawn at the same place." if len(sheets) > 1 else ""


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    """The question as the screen gets it."""
    st = state(u, answers)
    first = u["places"][0]
    sheets = list(dict.fromkeys(str(p["sheet"] or "") for p in u["places"]))
    where = f"sheet {', '.join(sheets)}" + (f" ({u['set_label']})" if u.get("set_label") else "")
    note = ("; ".join(st["sides"]) + ". These disagree, so neither is used until it is settled: look at the picture, then answer." if st["disputed"]
            else f"{st['before']}. The drawing changed since then, so it is asked again." if st["stale"] and st["before"] else "")
    floors = _floor_words(u)
    if u["kind"] == AREA_Q:
        apt = ", ".join(first["units"])
        q = "Which one is right?"
        head = f"{u['name']}, apartment {apt}: {u['printed']:g} or {u['table']:g} sq ft"
        help_ = (f"The top picture is the plan: it prints {u['printed']:g} sq ft for this room. The bottom picture is the apartment table: it "
                 f"prints {u['table']:g} sq ft for apartment {apt}. Check that both are the same room, then pick the right area.")
        fin = "Your answer is the area used for this room. The architect's two different figures stay on the list of differences."
        no = "They are two different rooms"
        alt = (f"Top: the plan on sheet {first['sheet']}, {u['printed']:g} sq ft boxed in red. Bottom: the apartment table on the same sheet, "
               f"{u['table']:g} sq ft for apartment {apt} boxed in red.")
    else:
        many = u["n"] > 1
        q = "Which room is this?" if not many else "Which room are these in?"
        head = f"{u['printed']:g} sq ft on sheet {first['sheet']}"
        help_ = ((f"The {u['n']} red boxes are areas" if many else "The red box is an area") + " printed on the plan. The app could not read the room's name. "
                 "Look at the drawing round it and pick the room. If its name is not on a button, press Not sure.")
        fin = "Your answer names the room, and its area is counted."
        no = "It is not a room" if not many else "They are not rooms"
        alt = f"The plan on sheet {first['sheet']}: {u['printed']:g} sq ft boxed in red."
    by = st["event"] if not st["stale"] else None
    return {"kind": u["kind"], "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of, "title": head, "layer": "",
            "track": u["track"], "question": q, "where": f"{head}, {where}" if u["kind"] == AREA_Q else where,
            "help": " ".join(x for x in (note, help_, floors) if x), "finishes": fin, "alt": alt, "sheets": sheets,
            "floors": list(dict.fromkeys(f for p in u["places"] for f in p["floors"])), "rooms": u["rooms"],
            "choices": [{"value": k, "text": v} for k, v in options(u).items()], "prefill": None, "buttons": {"no": no, "not_sure": "Not sure"},
            "answer": st["answer"] if by and not st["disputed"] else None, "choice": st["choice"] if by and not st["disputed"] else None,
            "disputed": st["disputed"], "provenance": provenance(by) if by and not st["disputed"] else None,
            "geometry_hash": u["geometry_hash"], "evidence_hash": evidence_hash(u, answers), "rev": rev_of(u, answers)}


def crop_targets(u: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The picture's tiles (lib.plan_layer_questions.render_crop): the place on the plan, and for two areas the table's row under it."""
    p = u["places"][0]
    page = {k: p.get(k) for k in ("file_id", "file_hash", "page_number")}
    box, grow = p["box"], lambda b, x, y: [b[0] - x, b[1] - y, b[2] + x, b[3] + y]
    if u["kind"] == NAME_Q:
        bs = p["boxes"]
        return [dict(page, rect=grow([min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)], 170, 105), boxes=bs)]
    a = p.get("apt_box") or box                         # the apartment's own tag is in the picture
    seen = grow([min(box[0], a[0]), min(box[1], a[1]), max(box[2], a[2]), max(box[3], a[3])], 70, 45)
    h = box[3] - box[1]
    return [dict(page, rect=seen, boxes=[[box[0] - 2 * h, box[1] - 1.2 * h, box[2] + 2 * h, box[3]]]),
            dict(page, rect=grow(p["table_box"], 90, 45), boxes=[p["table_shown"]])]


# ── what an answer does ────────────────────────────────────────────────────

def _with(r: Dict[str, Any], **changes: Any) -> Dict[str, Any]:
    p = {k: v for k, v in {**_p(r), **changes}.items() if not (k in ("left_out", "person_says") and v is None)}
    return dict(r, payload=p)


def apply(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], got: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The area rows as the answers leave them; `rows` is not changed, and with no answer that counts they are what they were.
    Two areas of one room are counted ONCE, in the table's row, with the figure picked; the plan's label is listed as that room."""
    if not answers:
        return list(rows)
    got = got or units(rows)
    on: Dict[tuple, Dict[str, Any]] = {}
    lines = _lines(rows)
    paired: Dict[tuple, set] = defaultdict(set)          # _named -> the table rows an answer gave to a label
    label_at: Dict[tuple, tuple] = {}
    for u in got["units"]:
        ev = settled(u, answers)
        if ev is None:
            continue
        who = _who(ev)
        for p in u["places"]:
            pg = _page_of(u, p)
            for b in p.get("boxes") or [p["box"]]:
                at = pg + (_box_key(b),)
                if u["kind"] == NAME_Q:
                    fig = f"{u['printed']:g} SF"
                    on[at] = (dict(name=str(ev["choice"]), stated_by=[_PLAN], person_says=f"The room was named by {who}.",
                                   why=f"stated once, on the plan; its room name was picked by a person ({who}). Not checked")
                              if ev["answer"] == YES and not is_no_room(ev["choice"]) else
                              dict(name=str(ev["choice"]), left_out="answered", why=f"{fig} stands under \"{ev['choice']}\", which is no room, said {who}")
                              if ev["answer"] == YES else
                              dict(name="(no room name)", left_out="answered", why=f"{fig} is not a room's area, said {who}"))
                    continue
                key = pg + (u["name"],)
                label_at[at] = key
                if ev["answer"] == NO:
                    on[at] = dict(printed_sf=u["printed"], stated_by=[_PLAN], person_says=f"A room of its own, said {who}.",
                                  why=f"stated once, on the plan; not the room of the apartment table's {u['table']:g} SF, said {who}. Not checked")
                    continue
                tb = _box_key(p["table_box"])
                paired[key].add(tb)
                apt = ",".join(p["units"])
                picked, other = (u["printed"], u["table"]) if ev["choice"] == "plan" else (u["table"], u["printed"])
                src, no = ("plan", "apartment table") if ev["choice"] == "plan" else ("apartment table", "plan")
                on[at] = dict(printed_sf=u["printed"], left_out="answered",
                              why=f"{u['printed']:g} SF is the plan's figure for the {u['name']} the apartment table lists for APT {apt}, and that room "
                                  f"is counted there once")
                on[pg + (tb,)] = dict(printed_sf=picked, stated_by=[_PLAN if ev["choice"] == "plan" else _TBL],
                                      person_says=f"The {no} prints {other:g} SF for it; the {src}'s figure was picked by {who}.",
                                      why=f"the {src}'s figure, picked by a person ({who}); the {no} prints {other:g} SF for the same room. Not checked")
    if not on:
        return list(rows)
    # A TABLE WHOSE EVERY ROW HAS ITS LABEL leaves no row the other labels could disagree with: they are rooms the table does not list
    whole = {k for k, tbs in paired.items()
             if _short_of(lines.get(k, [])) - len(tbs) <= 0}
    open_labels = {_named(r) for r in rows if _kind(r) == "label" and _spot(r) not in on}
    out = []
    for r in rows:
        k = _kind(r)
        ch = on.get(_spot(r)) if k else None
        key = _named(r)
        if ch is not None:
            out.append(_with(r, **ch))
        elif k == "label" and key in whole and _label_figure(r) is not None:
            out.append(_with(r, printed_sf=_label_figure(r), stated_by=[_PLAN],
                             person_says="The apartment table does not list this room.",
                             why="stated once, on the plan: after a person's answer every row of the apartment table for this room name has its own "
                                 "label, so this label is another room. Not checked"))
        elif k == "line" and _p(r).get("printed_sf") is None and key in set(label_at.values()) and key not in open_labels:
            out.append(_with(r, printed_sf=_table_figure(r), stated_by=[_TBL],
                             why="stated once, in the Light & Air table: no plan label of this name is left that could be its own. Not checked"))
        else:
            out.append(r)
    return out


# ── the architect's list ───────────────────────────────────────────────────

def findings(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every label whose figure the apartment table does not have, for the list of places the drawings disagree. An answer adds a line to
    it and never takes it away."""
    from lib import plan_disagree as pd
    got = units(rows)
    out, told = [], set()

    def place(p, box, what, printed, role):
        return {**{k: p.get(k) for k in ("sheet", "file_id", "file_hash", "page_number")}, "box": box, "printed": printed, "what": what, "role": role}
    for u in got["units"]:
        if u["kind"] != AREA_Q:
            continue
        ev = settled(u, answers)
        for p in u["places"]:
            told.add(_page_of(u, p) + (_box_key(p["box"]),))
            s = (f"Sheet {p['sheet']}: the plan prints {u['printed']:g} SF for {u['name']} by apartment {', '.join(p['units'])}, and the apartment table prints "
                 f"{u['table']:g} SF.")
            s += ("" if ev is None else f" {_who(ev)}, said they are two different rooms." if ev["answer"] == NO
                  else f" The takeoff uses {u['printed'] if ev['choice'] == 'plan' else u['table']:g} SF, picked by {_who(ev)}.")
            out.append(pd._item(KIND_FINDING, p["sheet"], f"{u['name']} {p['units']} {p['box'][:2]} {_page_of(u, p)}", u["track"], s,
                                [place(p, p["box"], "plan", f"{u['printed']:g} SF", "flagged"), place(p, p["table_box"], "apartment table", f"{u['table']:g} SF", "other")]))
    for r in rows:
        if _kind(r) != "label" or _spot(r) in told or _label_figure(r) is None:
            continue
        p, sf = _place(r), _label_figure(r)
        out.append(pd._item(KIND_FINDING, p["sheet"], f"{_p(r).get('name')} {p['box'][:2]} {_page(r)}", _track(r),
                            f"Sheet {p['sheet']}: the plan prints {sf:g} SF for {_p(r).get('name')}, and the apartment table has no such figure for a room of "
                            "this name.", [place(p, p["box"], "plan", f"{sf:g} SF", "flagged")]))
    return out


__all__ = ["COLLECTION", "NAME_Q", "AREA_Q", "MAX_PER_SET", "KIND_FINDING", "apartment_tags", "beside_apartment", "units", "asked", "apply", "findings",
           "options", "state", "settled", "mine", "person_question", "crop_targets", "make_answer", "answer_doc_id", "evidence_hash", "rev_of", "provenance"]
