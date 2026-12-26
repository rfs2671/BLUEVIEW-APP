"""ARE THESE WALLS? ONE QUESTION PER LAYER PER SET (2026-12-23, walls on any set).

A wall is read only from a layer in the CLOSED VOCABULARY (lib.plan_space_layers.role_of: NCS X-WALL, or a plain WALL /
WALLS / PARTITION / PARTITIONS, after any xref prefix). A layer named for what it is and not a wall (doors, dimensions,
hatch, columns: is_known_not_wall) is never asked about. EVERY OTHER LAYER that draws paired faces on a plan
(lib.plan_walls.unlisted_layers: lines MIN_T_IN to UNLISTED_MAX_T_IN apart, over UNLISTED_MIN_LF, in a drawing whose
scale verified) is written as an `unlisted_layer` row, and becomes ONE question for the set:

  "Are these walls?" - a plan crop with that layer's paired faces drawn in red, on the floor where it draws the most.
  ONE QUESTION PER (SET, LAYER NAME): the same layer on every floor of the set is one question, never asked twice.

THE ANSWER: yes | no | not_sure, stored for that layer name and set (track) - one document per question, its `rev` checked
inside the update, an evidence hash of what the picture showed echoed back (a stale one is 409) - with who answered,
their role and when, and the evidence it was given on (the pages and the paired length).
  yes       the layer draws walls: the next reading of the drawings reads it as a wall layer (the pass is handed it,
            lib.plan_glyph_pass.run_pass `layer_answers`); until then the floors it is on are refused ("read again")
  no        it does not: never asked again, and the floors it is on are no longer held for it
  not_sure  still open: the floors stay refused
A FLOOR'S WALLS ARE NOT CONFIRMED while an unlisted layer that draws paired faces on it is unanswered (the takeoff,
lib.plan_takeoff_trades.wall_lines, refuses the floor's wall figures; a named leftover beside a confirmed total is not
enough). Pure: no database, no network, no PDF (render_crop draws on the page it is handed).
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_dates import day_words
from lib.plan_words import entry_words

COLLECTION = "plan_layer_answers"
KIND = "layer_confirm"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
BUTTONS = {YES: "Yes, these are walls", NO: "No, they are not walls", NOT_SURE: "Not sure"}
ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}

RED = (220, 30, 30)


def _track(r: Dict[str, Any]) -> str:
    p = r.get("payload") or {}
    return str(p.get("track") or p.get("drawing_track") or "filed")


def layer_key(name: Any) -> str:
    return str(name or "").strip().upper()


def question_id(track: Any, layer: Any) -> str:
    """A question is its SET and its LAYER NAME (or, for a legend question, its key: CONFLICT:<tag>, STUD:<tag>,
    MISMATCH:<tag>:<inches>), nothing else."""
    k = str(layer or "")
    if not re.match(r"^(CONFLICT|STUD|MISMATCH|LAYER|THICK):", k):
        k = layer_key(k)
    elif k.startswith("LAYER:"):
        k = k[len("LAYER:"):]
    return "layer:" + hashlib.sha1(f"{track}|{k}".encode()).hexdigest()[:16]


def answer_doc_id(project_id: Any, qid: Any) -> str:
    """THE _id of a question's one answer document: a function of the project and the question only."""
    return "layerq:" + hashlib.sha1(f"{project_id}|{qid}".encode()).hexdigest()[:24]


def _fi(x: Any) -> str:
    from lib.plan_wall_legend import _fi as f
    return f(None if x is None else float(x))


def asks_type(p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a painted wall's stored row asks about its tag ("tagged X, drawn N"), or None. A concrete wall is counted by the
    thickness it is drawn: a yes and a no give the same feet, so nobody is asked, whichever reading wrote the row (2026-12-26;
    lib.plan_walls.tag_mismatch writes none now)."""
    c = p.get("tag_conflict") or {}
    return None if "concrete" in (c.get("wall_kind"), c.get("legend_kind")) else p.get("tag_mismatch")


def legend_units(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The wall-legend questions the rows raise, one per (set, kind, tag[, drawn thickness]):
      legend_conflict  two sheets define a tag differently: "Is wall type 13 the one on A-102.00 ...?" (Yes: that
                       sheet's; No: the other's)
      stud_width       an entry names a stud with no width and prints one elsewhere: "Is the stud 2 1/2"?"
      legend_mismatch  walls tagged X are drawn more than 1/2" off the legend's X: "Are these walls type X?"
    A stud with no width printed ANYWHERE in its entry is not a yes / no question: it stays a refusal ("ask the
    architect") and is not listed here."""
    out = []
    seen = set()
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "legend_issue":
            continue
        tr, tag, kind = _track(r), str(p.get("tag")), str(p.get("issue"))
        places = p.get("places") or []
        # only what a person on the job can answer: a note that differs from its section is the architect's to settle
        # (both quoted, never one picked), a thickness that is the structural engineer's is the structural rule's
        if kind not in ("legend_conflict", "stud_width"):
            continue
        if kind == "stud_width" and not (places and places[0].get("width_elsewhere")):
            continue
        key = f"{'CONFLICT' if kind == 'legend_conflict' else 'STUD'}:{tag}"
        if (tr, key) in seen:
            continue
        seen.add((tr, key))
        geo = hashlib.sha1(repr([key, [(x.get("file_hash"), x.get("page"), x.get("thick_in"), x.get("title"))
                                       for x in places]]).encode()).hexdigest()[:16]
        out.append({"id": question_id(tr, key), "kind": kind, "track": tr, "key": key, "tag": tag, "layer": "",
                    "why": p.get("why"), "places": places, "pages": [], "paired_lf": 0.0, "geometry_hash": geo})
    mm: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    lined = {id(m) for ms in tagged_in_line(wall_rows).values() for m in ms}
    for r in wall_rows:
        p = r.get("payload") or {}
        if id(r) in lined:
            continue                                   # asked with the wall it is a part of (_between_each)
        if p.get("kind") == "wall" and (p.get("legend_mismatch") or asks_type(p)):
            mm[(_track(r), mismatch_key(p))].append(r)
    for (tr, key), rs in sorted(mm.items()):
        p0 = rs[0]["payload"]
        sheets = list(dict.fromkeys(str(r.get("sheet_number") or "") for r in rs))
        lf = round(sum(float((r.get("payload") or {}).get("lf") or 0) for r in rs), 1)
        geo = hashlib.sha1(repr([key, sorted((str(r.get("file_hash")), r.get("page_number"), tuple(r["payload"].get("rect") or ()))
                                             for r in rs)]).encode()).hexdigest()[:16]
        first = rs[0]
        tm = asks_type(p0) or {}
        lg0 = p0.get("legend") if p0.get("legend_mismatch") else tm.get("legend")
        # EVERY PLAN IT COVERS IS PICTURED, and the answer is for exactly the walls shown (2026-12-24): the same mechanism
        # as the question per thickness (covers, history, dispute, asked again for a wall not on the list)
        out.append({"id": question_id(tr, key), "kind": MISMATCH_Q, "track": tr, "key": key,
                    "tag": str(tm["tag"] if tm else p0["wall_type"]), "layer": "", "legend": lg0,
                    "drawn_in": tm["drawn_in"] if tm else p0.get("drawn_in") if p0.get("drawn_in") is not None else p0.get("thick_in"),
                    "sheets": sheets, "lf": lf, "n": len(rs), "paired_lf": lf, "geometry_hash": geo,
                    "covers": sorted(wall_sig(r) for r in rs), "options": {},
                    "places": [dict(lg0 or {}, **{k: first.get(k) for k in ("file_hash",)})],
                    "pages": _pages_of(rs)})
    return out


def _pages_of(rs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every plan the wall rows are on, the plan with the most feet first, with its walls as a picture's pieces."""
    on: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rs:
        on[str(r.get("page_id"))].append(r)
    pages = []
    for _pid, prs in sorted(on.items(), key=lambda kv: (-sum(float(r["payload"].get("lf") or 0) for r in kv[1]), kv[0])):
        f = prs[0]
        pages.append({"sheet": f.get("sheet_number"), "title": f.get("sheet_title"), "page_id": f.get("page_id"),
                      "file_id": f.get("file_id"), "file_hash": f.get("file_hash"), "page_number": f.get("page_number"),
                      "paired_lf": round(sum(float(r["payload"].get("lf") or 0) for r in prs), 2),
                      "rect": _union([r["payload"].get("rect") for r in prs]),
                      "pieces": [q for r in prs for q in (r["payload"].get("pieces") or [r["payload"].get("rect")])],
                      "n_pieces": len(prs)})
    return pages


#: walls tagged a type the legend draws in another thickness (yes / no; no choice to pick)
MISMATCH_Q = "legend_mismatch"


def mismatch_key(p: Dict[str, Any]) -> str:
    if p.get("mismatch_key"):
        return str(p["mismatch_key"])
    return f"MISMATCH:{p.get('wall_type')}:{round(float(p.get('thick_in') or 0) * 2) / 2.0:g}"


def _union(rects):
    rs = [r for r in rects if r and len(r) == 4]
    if not rs:
        return None
    return [min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)]


def units(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every question the stored rows raise: the layer questions (one per set and layer, every floor it draws paired
    faces on, the floor with the most first; largest first), then the legend questions (legend_units), then the
    questions per thickness about the walls no tag reaches (thickness_units)."""
    return (layer_units(wall_rows) + legend_units(wall_rows) + thickness_units(wall_rows) + tag_units(wall_rows)
            + between_units(wall_rows))


#: a drawing titled so, naming no floor, is no floor plan
_NO_FLOOR_PLAN = re.compile(r"\b(?:SITE|PLOT|ELEVATIONS?|SECTIONS?|DETAILS?|RISERS?|DIAGRAMS?)\b", re.I)


def layer_undecided(wall_rows: Sequence[Dict[str, Any]]) -> Dict[int, str]:
    """{id(a layer's row): why its question is not asked}: an answer that could count no wall (2026-12-25). The sheet's walls are
    not counted for another reason, or every drawing the lines are in is no floor plan."""
    from lib.plan_sheet_roles import title_levels
    refused = {(r.get("page_id"), _track(r)): str((r.get("payload") or {}).get("why") or "") for r in wall_rows
               if (r.get("payload") or {}).get("kind") == "refused_sheet"}
    out = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "unlisted_layer":
            continue
        why = refused.get((r.get("page_id"), _track(r))) or ""
        titles = [str(t or "") for t in p.get("viewports") or []]
        if why and not why.startswith("no wall layer"):
            out[id(r)] = f"no wall is counted on this sheet whatever the answer: {why}"
        elif titles and all(_NO_FLOOR_PLAN.search(t) and not title_levels(t) for t in titles):
            out[id(r)] = f"they are on {', '.join(dict.fromkeys(titles))}, which is no floor plan"
    return out


def layer_units(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One question per (set, layer), with every floor it draws paired faces on, the floor with the most first. Lines whose
    answer could count no wall are not asked about (layer_undecided)."""
    no = layer_undecided(wall_rows)
    walls_on = {str(r.get("page_id")) for r in wall_rows if (r.get("payload") or {}).get("kind") == "wall"}
    by: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    names: Dict[Tuple[str, str], str] = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "unlisted_layer" or id(r) in no:
            continue
        k = (_track(r), layer_key(p.get("layer")))
        names.setdefault(k, str(p.get("layer")))
        by[k].append(r)
    out = []
    for (track, lk), rs in by.items():
        pages = []
        for r in sorted(rs, key=lambda r: -float((r.get("payload") or {}).get("paired_lf") or 0)):
            p = r["payload"]
            pages.append({"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "page_id": r.get("page_id"),
                          "file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "page_number": r.get("page_number"),
                          "paired_lf": float(p.get("paired_lf") or 0), "rect": p.get("rect"), "pieces": p.get("pieces") or [],
                          "n_pieces": p.get("n_pieces"), "walls_counted": str(r.get("page_id")) in walls_on})
        geo = hashlib.sha1(repr([lk, [(pg["file_hash"], pg["page_number"], round(pg["paired_lf"], 1), pg["n_pieces"])
                                      for pg in pages]]).encode()).hexdigest()[:16]
        out.append({"id": question_id(track, lk), "kind": KIND, "track": track, "layer": names[(track, lk)],
                    "key": "LAYER:" + lk,
                    "pages": pages, "paired_lf": round(sum(pg["paired_lf"] for pg in pages), 1), "geometry_hash": geo})
    out.sort(key=lambda u: (-u["paired_lf"], u["layer"]))
    return out


def answer_of(u_or_qid: Any, answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The answer stored for a question, with its history. A question about tagged walls has every earlier answer about its
    walls, or about walls of its look, in it (2026-12-25): its id is made of its walls, of their thickness or of the tag's place,
    so another plan read, or a wall read a little thinner, made it another question and what was said was gone without a word."""
    qid = u_or_qid["id"] if isinstance(u_or_qid, dict) else str(u_or_qid)
    own = (answers or {}).get(qid)
    if not isinstance(u_or_qid, dict) or u_or_qid.get("kind") not in _KIN:
        return own
    kin = [_as_asked_here(u_or_qid, a) for q, a in (answers or {}).items() if q != qid and _KIN[u_or_qid["kind"]](u_or_qid, a)]
    if u_or_qid["kind"] == BETWEEN_Q:
        kin += _said_of_tagged(answers, u_or_qid.get("own") or ())
    if not kin:
        return own
    evs = _events_once([own] * bool(own) + kin)
    last = own or evs[-1]
    return dict({k: v for k, v in last.items() if k != "history"}, rev=int((own or {}).get("rev") or 1) if own else 0,
                history=[{k: v for k, v in e.items() if k not in ("history", "_id", "rev")} for e in evs if e is not last])


def _events_once(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every answer of these stored answers, oldest first, each once (one is in the history of the next)."""
    seen: Dict[str, Dict[str, Any]] = {}
    for d in docs:
        for e in events_of(d):
            seen.setdefault(repr([str(e.get(k)) for k in ("answered_by", "answered_at", "answer", "choice", "question_id")]), e)
    return sorted(seen.values(), key=_when_key)


def _same_between(u: Dict[str, Any], a: Dict[str, Any]) -> bool:
    """Is a stored answer about this question's walls, or about walls between the same types, drawn as thick?"""
    from lib.plan_wall_legend import ALIKE_IN
    if a.get("kind") != BETWEEN_Q or str(a.get("track")) != str(u.get("track")):
        return False
    if set(map(str, a.get("covers") or ())) & set(map(str, u.get("covers") or ())):
        return True
    return set(a.get("options") or ()) == set(u.get("options") or ()) and a.get("thickness_in") is not None \
        and u.get("thickness_in") is not None and abs(float(a["thickness_in"]) - float(u["thickness_in"])) <= ALIKE_IN


def _same_mismatch(u: Dict[str, Any], a: Dict[str, Any]) -> bool:
    """Is a stored answer about these walls, or about walls of the same tag drawn as thick?"""
    from lib.plan_wall_legend import ALIKE_IN
    if a.get("kind") != MISMATCH_Q or (str(a.get("track")), str(a.get("tag"))) != (str(u.get("track")), str(u.get("tag"))):
        return False
    if set(map(str, a.get("covers") or ())) & set(map(str, u.get("covers") or ())):
        return True
    t = a.get("thickness_in")
    if t is None:                                       # (an answer stored without it: its key has it)
        m = re.match(r"^MISMATCH:.*?:(\d+(?:\.\d+)?)(?::|$)", str(a.get("key") or ""))
        t = m.group(1) if m else None
    return t is not None and u.get("drawn_in") is not None and abs(float(t) - float(u["drawn_in"])) <= ALIKE_IN


#: a tag read this near where it was is the same tag (points): two tags beside each other stand farther apart than one is wide
SAME_TAG_PT = 7.0


def _tag_places(u: Dict[str, Any]) -> List[Tuple[str, Optional[Tuple[float, float]]]]:
    """[(page, where on it)] of the tag a question or a stored answer is about, one for each floor. A stored answer from before
    its places were kept has the first one in its key, and of the other floors only the page (None)."""
    if u.get("tag_places"):
        return [(str(pg), (float(x), float(y))) for pg, x, y in u["tag_places"]]
    m = re.match(r"^TAG:.*:(\d+):(-?\d+),(-?\d+)((?:\+\d+)*)$", str(u.get("key") or ""))
    return [(m.group(1), (float(m.group(2)), float(m.group(3))))] + [(pg, None) for pg in m.group(4).split("+") if pg] if m else []


def _same_tag(u: Dict[str, Any], a: Dict[str, Any]) -> bool:
    """AN ANSWER BELONGS TO ITS TAG (2026-12-25): is a stored answer about this very tag, read a little beside where it was, or
    asked with other floors? Another tag of the same type that reaches one of the same walls is another tag: what it was said
    to name says nothing of this one."""
    if a.get("kind") != TAG_Q or (str(a.get("track")), str(a.get("tag"))) != (str(u.get("track")), str(u.get("tag"))):
        return False
    on = lambda d, pg: {str(s) for s in d.get("covers") or () if str(s).split("|")[1:2] == [pg]}               # noqa: E731
    if int(u.get("tags_n") or 1) > int(a.get("tags_n") or 1) and a.get("answer") != YES:
        return False                    # "None" said of one tag says nothing of the other tag asked with it now
    return any(p == q and (max(abs(x[0] - y[0]), abs(x[1] - y[1])) <= SAME_TAG_PT if x and y else bool(on(u, p)) and on(u, p) == on(a, p))
               for p, x in _tag_places(u) for q, y in _tag_places(a))


def tag_answers_now(answers: Dict[str, Dict[str, Any]], units: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The stored answers, those about a tag as far as that tag is still on the drawing (2026-12-25): one whose tag no question of
    `units` is about - a revised sheet moved it, or has it no more - says nothing now, and one says nothing of a wall its tag's
    question does not show. It stays stored; the tag, where it stands now, is asked."""
    out = {}
    for q, a in (answers or {}).items():
        if a.get("kind") == TAG_Q:
            on = {str(s) for u in units if u.get("kind") == TAG_Q and _same_tag(u, a) for s in u.get("covers") or ()}
            if not on:
                continue
            here = lambda e: dict(e, covers=[s for s in e.get("covers") or () if str(s) in on])                # noqa: E731
            a = dict(here(a), **({"history": [here(e) for e in a["history"]]} if a.get("history") else {}))
        out[q] = a
    return out


def _named(e: Dict[str, Any]) -> frozenset:
    """The walls an answer of "which wall does this tag name?" names."""
    return frozenset(map(str, (e.get("choice_covers") or {}).get(str(e.get("choice"))) or [e.get("choice")])) \
        if e.get("answer") == YES and e.get("choice") else frozenset()


def _as_asked_here(u: Dict[str, Any], a: Dict[str, Any]) -> Dict[str, Any]:
    """Another question's stored answer, for the question `u`: a pick of one of a tag's walls is that wall's pick here too."""
    if a.get("kind") != TAG_Q:
        return a
    out = []
    for e in events_of(a):
        e, on = dict(e), set(map(str, e.get("covers") or ()))
        c = next((c for c, sigs in (u.get("choice_covers") or {}).items() if _named(e) and _named(e) == set(map(str, sigs)) & on), None)
        if e.get("answer") == YES and e.get("choice"):
            e.setdefault("said", f"picked {_wall_words((e.get('options') or {}).get(str(e['choice'])), str(e['choice']))}")
        if c is not None:
            e.update(choice=c, choice_covers={c: sorted(_named(e))})
        out.append({k: v for k, v in e.items() if k != "history"})
    return dict(out[-1], history=out[:-1])


def _wall_words(v: Any, choice: str) -> str:
    return str(v or "another wall") if choice == TAG_ALL or not v else f"the wall {v}"


def _said_of_tagged(answers: Dict[str, Dict[str, Any]], sigs: Sequence[str]) -> List[Dict[str, Any]]:
    """ONE WALL, ONE STANDING ANSWER (2026-12-25): a yes to "are these walls type 2?" about a tagged wall that is now asked with
    the wall it is a part of (tagged_in_line) is an answer here too: another pick for it is a dispute, never silently the last."""
    out = []
    for (_tr, tag, sig), st in _mismatch_standing(answers).items():
        if sig in sigs and not st["disputed"] and st["answer"] == YES:
            e = {k: v for k, v in st["event"].items() if k not in ("history", "settles", "_id", "rev")}
            out.append(dict(e, kind=BETWEEN_Q, choice=tag, covers=[sig], said=f"said the wall tagged {tag} is type {tag}"))
    return out


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """The answer that stands for this question: yes / no / not_sure, or None (none, or two people disagree). A layer's is
    bound to the layer NAME and the SET (the ruling's key), not to the geometry: a re-read that moves a line keeps it; one
    about the legend to the entry it chose (legend_state); one about walls to the walls it covered (thickness_state)."""
    st = state_of(u, answers)
    return None if st["disputed"] or st["stale"] else st["answer"]


def state_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """`standing` for any question, with "stale": what was answered no longer settles it."""
    if u.get("kind") in ABOUT_WALLS:
        return thickness_state(u, answers)
    if u.get("kind") == KIND:
        return dict(standing(events_of(answer_of(u, answers)), {"": "said they are not walls"}), stale=False)
    return legend_state(u["key"], answer_of(u, answers), u.get("places") or [])


def is_answered(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> bool:
    """Does an answer of this question decide any of its walls now, or do two people disagree about it: it stays on the
    screen to be changed, whatever its feet (2026-12-24)."""
    st = state_of(u, answers)
    return bool(st["disputed"] or st.get("counts") or (st["answer"] in (YES, NO) and not st["stale"]))


def rev_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    a = answer_of(u["id"], answers)
    return 0 if not a else int(a.get("rev") or 1)


def evidence_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    """What the question's picture showed and which answer stood when it was made: the layer's paired faces on every page
    (geometry hash), the page the crop is cut from, and the answer rev. The screen echoes it back; any other is 409."""
    first = (u.get("pages") or u.get("places") or [{}])[0]
    return hashlib.sha1(repr([u["id"], u["geometry_hash"], str(first.get("file_hash") or ""),
                              first.get("page_number") or first.get("page"), rev_of(u, answers)]).encode()).hexdigest()[:16]


#: what an answer about the legend keeps of the entry it chose (2026-12-24)
CHOSE = ("sheet", "title", "thick_in", "rating", "materials", "no_width_stud", "width_elsewhere")


def _chose(e: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The legend entry an answer chose, as it was: stored with it (`chose`); an answer from before that: the evidence it was
    given on (the first entry for a yes, the second for a no)."""
    if e.get("chose"):
        return e["chose"]
    ev = [x for x in e.get("evidence") or [] if "thick_in" in x]
    n = 1 if e.get("answer") == NO and str(e.get("key") or "").startswith("CONFLICT:") else 0
    return {k: ev[n].get(k) for k in ("sheet", "title", "thick_in")} if e.get("answer") in (YES, NO) and len(ev) > n else None


def _is_entry(x: Dict[str, Any], chose: Dict[str, Any]) -> bool:
    return all((x.get(k) or None) == (v or None) for k, v in chose.items())


def legend_state(key: str, a: Optional[Dict[str, Any]], places: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """`standing` for a question about the legend itself (CONFLICT / STUD), its answers compared by the ENTRY each chose,
    plus "entry": the chosen entry as it is among the choices now; "stale": the entry that was chosen is no longer one of
    them (the legend changed): nothing stands and it is asked again."""
    conflict = str(key).startswith("CONFLICT:")
    evs = [dict(e, said=(f"chose {c.get('title')}, {_fi(c.get('thick_in'))} on {c.get('sheet')}" if conflict else
                         "said yes, that width" if e.get("answer") == YES else "said no"))
           if (c := _chose(e)) else e for e in events_of(a)]

    def same(e):
        c = _chose(e)
        return (repr(sorted((k, str(c.get(k))) for k in ("sheet", "title", "thick_in"))) if conflict and c else e.get("answer"))
    st = dict(standing(evs, None, same), entry=None, stale=False)
    if st["answer"] in (YES, NO) and not st["disputed"]:
        c = _chose(st["event"])
        now = [x for x in places if c and _is_entry(x, c)]
        if now:
            st["entry"] = now[0]
        elif c or conflict:
            st["stale"] = True
    return st


def _mismatch_standing(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    """{(track, tag, wall place): what stands}, from every answer about walls of that tag, whichever question it was given in."""
    return {(str(a.get("track")), str(a.get("tag")), sig): st for a, sig, st in
            wall_says(_one_list(answers, MISMATCH_Q, lambda a: (str(a.get("track")), str(a.get("tag")))), MISMATCH_Q)}


def mismatch_says(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str, str], Tuple[str, str]]:
    """{(track, tag, wall place): (yes | no, who)}: a standing answer (not disputed) for exactly the walls its screen
    showed. An answer stored without that list covers none: those walls are asked again."""
    return {k: (st["answer"], st["who"]) for k, st in _mismatch_standing(answers).items()
            if not st["disputed"] and st["answer"] in (YES, NO)}


def _one_list(answers: Dict[str, Dict[str, Any]], kind: str, key) -> Dict[Any, Dict[str, Any]]:
    """The stored answers of one kind as one list of answers per `key`: a wall's own are the ones whose screen showed it,
    whichever question it was in."""
    by: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for a in (answers or {}).values():
        if a.get("kind") == kind:
            by[key(a)].append(a)
    out = {}
    for k, docs in by.items():
        evs = _events_once(docs)
        out[k] = dict({x: v for x, v in evs[-1].items() if x != "history"}, kind=kind, track=docs[0].get("track"), tag=docs[0].get("tag"),
                      history=[{x: v for x, v in e.items() if x != "history"} for e in evs[:-1]])
    return out


def _layer_state(a: Optional[Dict[str, Any]]) -> Optional[str]:
    """The answer that stands for a layer: one two people disagree about is open (None)."""
    st = standing(events_of(a))
    return None if st["disputed"] else st["answer"]


def by_track(answers: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """{track: {layer name: yes | no}} - what the next reading of each set is handed (lib.plan_glyph_pass.run_pass
    `layer_answers`). not_sure is not an answer the pass acts on."""
    out: Dict[str, Dict[str, str]] = defaultdict(dict)
    for a in (answers or {}).values():
        if a.get("layer") and a.get("track") and str(a.get("key") or "LAYER:").startswith("LAYER:") \
                and _layer_state(a) in (YES, NO):
            out[str(a["track"])][str(a["layer"])] = _layer_state(a)
    return dict(out)


def lookup(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """{(track, LAYER): answer} - what the takeoff checks a floor's unlisted layers against."""
    return {(str(a.get("track")), layer_key(a.get("layer"))): _layer_state(a)
            for a in (answers or {}).values() if a.get("layer") and a.get("track") and _layer_state(a)
            and str(a.get("key") or "LAYER:").startswith("LAYER:")}


def floor_hold(track: str, unlisted: Sequence[Dict[str, Any]], answers_by_key: Dict[Tuple[str, str], str],
               not_asked: Sequence[str] = ()) -> str:
    """Why a floor's walls cannot be confirmed for the unlisted layers on it, or "" when every one is answered No.
    A layer whose question is not asked (`not_asked`: question ids, lib.plan_layer_questions.asked) is named as not
    known, never as waiting for an answer."""
    open_, reread, left = [], [], []
    for p in unlisted:
        a = answers_by_key.get((track, layer_key(p.get("layer"))))
        if a == NO:
            continue
        words = f"{p.get('layer')!r} ({float(p.get('paired_lf') or 0):g} LF of paired faces)"
        if a != YES and question_id(track, layer_key(p.get("layer"))) in set(not_asked):
            left.append(words)
            continue
        (reread if a == YES else open_).append(words)
    why = []
    if left:
        why.append("the drawing draws paired faces on a layer that is not a wall layer by name: " + ", ".join(left)
                   + f" - not asked ({ASKED_RULE}), so whether they "
                     "are walls is not known")
    if open_:
        why.append("the drawing draws paired faces on a layer that is not a wall layer by name, and nobody has said "
                   "whether they are walls: " + ", ".join(open_) + " - answer \"Are these walls?\"")
    if reread:
        why.append("a person said " + ", ".join(reread) + " draws walls: read the drawings again to count them")
    return "; ".join(why)


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").title() or "Unknown")


def provenance(a: Dict[str, Any]) -> str:
    return f"answered by {a.get('answered_by_name')}, {role_name(a.get('answered_by_role'))}, {_day(a.get('answered_at'))}"


def _legend_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    if u["kind"] == MISMATCH_Q:
        return _mismatch_question(u, answers, number, of)
    ans = state(u, answers)
    st = state_of(u, answers)
    pl = u.get("places") or [{}]
    tag = u["tag"]
    if u["kind"] == "legend_conflict":
        a, b = pl[0], (pl[1] if len(pl) > 1 else {})

        def says(x):
            return f"{x.get('title')}, {_fi(x.get('thick_in'))}" + (f", {x.get('rating')} hour" if x.get("rating") else "")
        question = f"Is wall type {tag} the one on {a.get('sheet')}: {says(a)}?"
        buttons = {YES: f"Yes, as on {a.get('sheet')}", NO: f"No, as on {b.get('sheet')}: {says(b)}", NOT_SURE: "Not sure"}
        helps = (f"Two sheets of this set define wall type {tag} differently: {u.get('why')}. The picture shows both "
                 f"entries. Until this is answered, walls tagged {tag} are not counted as any type.")
        where = f"{a.get('sheet')} and {b.get('sheet')}"
    else:
        e = pl[0]
        question = f"Wall type {tag}: is its stud as the entry prints elsewhere ({e.get('width_elsewhere')})?"
        buttons = {YES: "Yes, that width", NO: "No, ask the architect", NOT_SURE: "Not sure"}
        helps = (f"On {e.get('sheet')}, wall type {tag}'s drawing says \"{e.get('no_width_stud')}\" with no width. "
                 f"The same entry prints {e.get('width_elsewhere')}. The app never assumes a stud width.")
        where = str(e.get("sheet"))
    return {"kind": u["kind"], "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"wall type {tag}", "question": question, "layer": "", "track": u["track"], "tag": tag,
            "where": where, "help": helps, "finishes": "Answering lets the walls tagged " + tag + " be counted.",
            "floors": u.get("sheets") or [], "sheets": u.get("sheets") or [], "geometry_hash": u["geometry_hash"],
            "buttons": buttons, "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers), "answer": ans,
            **_standing_words(st, "walls tagged " + tag + " are counted as no type",
                              "The legend on the drawings changed since: that entry is no longer one of the two."
                              if u["kind"] == "legend_conflict" else "The legend on the drawings changed since.")}


def _standing_words(st: Dict[str, Any], none: str, changed: str) -> Dict[str, Any]:
    """The state of a question that is not about a list of walls, for its screen: who answered it, or why it is open."""
    out = {"disputed": st["disputed"], "stale": st["stale"],
           "answered_by": str(st["event"].get("answered_by_name") or "") if st["event"] and not st["disputed"] and not st["stale"] else "",
           "provenance": provenance(st["event"]) if st["event"] and not st["disputed"] and not st["stale"] else ""}
    if st["disputed"]:
        out["callout"] = "; ".join(st["sides"]) + f". These disagree, so {none} until it is settled: look, then answer."
    elif st["stale"]:
        out["callout"] = f"{st['said']}. {changed} You are asked again."
    return out


def _mismatch_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    st = thickness_state(u, answers)
    tag, lg = u["tag"], u.get("legend") or {}
    plans = _plural(len(u["pages"]), "floor plan")
    callout = []
    if st["disputed"]:
        callout.append("; ".join(st["sides"]) + ". These disagree, so the walls are counted as no type until it is settled: "
                       "look at every plan, then answer.")
    elif st["stale"] and st["said"]:
        callout.append(_stale_words(st))
    by = st["event"] if not st["stale"] else None
    sheets = [str(pg.get("sheet") or "") for pg in u["pages"]]
    drawn = _inches(u.get("drawn_in"))
    return {"kind": u["kind"], "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"walls tagged {tag}, drawn {drawn} thick", "layer": "", "track": u["track"], "tag": tag,
            "question": (f"Are these walls type {tag}? {u['lf']:,.0f} ft on {plans} carry tag {tag} and are drawn {drawn} "
                         f"thick; the legend gives {_inches(lg.get('thick_in') or 0)}."),
            "where": ", ".join(sheets),
            "help": (f"The walls in red carry tag {tag}. They are drawn {drawn} thick, measured between the wall's two face lines. "
                     f"The legend on {lg.get('sheet')} says type {tag} is {_inches(lg.get('thick_in') or 0)} thick. "
                     f"Look at the picture of every plan. Press Yes to count all of these walls as type {tag}. "
                     f"Press No to count them with the walls whose type is not shown."),
            "finishes": f"Your answer decides {u['lf']:,.0f} ft of wall, on {plans}.",
            "plans": [{"sheet": pg.get("sheet"), "title": pg.get("title"), "lf": pg.get("paired_lf")} for pg in u["pages"]],
            "floors": sheets, "sheets": sheets, "lf": u["lf"], "geometry_hash": u["geometry_hash"],
            "buttons": {YES: f"Yes, type {tag}", NO: "No, type not shown", NOT_SURE: "Not sure"},
            "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers),
            "disputed": st["disputed"], "stale": st["stale"],
            "answer": None if (st["disputed"] or not by) else st["answer"],
            "answered_by": str(by.get("answered_by_name") or "") if by and not st["disputed"] else "",
            "provenance": provenance(by) if by and not st["disputed"] else "",
            **({"callout": " ".join(callout)} if callout else {})}


def _stale_words(st: Dict[str, Any]) -> str:
    """What was answered, for a question that now shows walls without an answer of their own."""
    return (f"{st['said']}, for some of these walls only. That still counts for the walls it was given on; the others have no "
            "answer yet." if st.get("counts") else
            f"{st['said']}, for other walls than the ones shown now. That answer decides none of these: you are asked again.")


#: the questions whose answer is for a list of walls
ABOUT_WALLS = ("wall_thickness", "tag_wall", "wall_between_types", "legend_mismatch")


def _layer_finishes(u: Dict[str, Any], sheets: Sequence[str]) -> str:
    """What answering about a layer does: a count is confirmed only on a sheet that has one (2026-12-25)."""
    on = list(dict.fromkeys(str(pg.get("sheet") or "") for pg in u["pages"] if pg.get("walls_counted", True)))
    off = [s for s in sheets if s not in on]
    return " ".join(x for x in (
        f"Answering lets the wall count of {f'{len(on)} floors' if len(on) > 1 else on[0]} be confirmed." if on else "",
        f"No wall is counted on {', '.join(off)} now, and a No leaves it so." if off else "",
        "A Yes needs the drawings read again to count the new walls.") if x)


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    """One question as the questions screen shows it."""
    q = _question_of(u, answers, number, of)
    if u.get("against"):
        # ONE WALL OR TWO (lib.plan_wall_once): the wall behind the one in red is never a second question, nor counted beside it
        ts = [_inches(t) for t in u["against"]]
        q["help"] += (f" Another pair of lines, {' and '.join(ts)} thick, is drawn against the wall in red: its layers, or a second wall. "
                      "The drawing does not say which, so this stretch is counted once, as you answer here.")
    if u.get("not_twice"):
        q["callout"] = " ".join(x for x in (q.get("callout"), _not_twice_words(*u["not_twice"])) if x)
    return q


def _not_twice_words(lost: float, t: Any) -> str:
    p = t.by.get("payload") or {}
    return (f"{lost:,.0f} ft of these walls " + ("are a layer of" if t.one else "stand against") + " a wall that is counted already"
            + (f" as type {p['wall_type']}" if p.get("wall_type") and t.by.get("status") == "typed" else "")
            + ": that stretch is counted once, there. Your answer adds nothing for it.")


def _question_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    if u.get("kind") == THICK:
        return _thickness_question(u, answers, number, of)
    if u.get("kind") == TAG_Q:
        return _tag_question(u, answers, number, of)
    if u.get("kind") == BETWEEN_Q:
        return _between_question(u, answers, number, of)
    if u.get("kind") != KIND:
        return _legend_question(u, answers, number, of)
    first = u["pages"][0]
    sheets = list(dict.fromkeys(str(pg.get("sheet") or "") for pg in u["pages"]))
    ans = state(u, answers)
    many = len(sheets) > 1
    return {"kind": KIND, "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"the red lines on {first.get('sheet')}", "question": "Are these walls?",
            "layer": u["layer"], "track": u["track"],
            "where": (f"{first.get('sheet')}" + (f" (and {len(sheets) - 1} more floor{'s' if len(sheets) > 2 else ''}: "
                                                 f"{', '.join(sheets[1:])})" if many else "")),
            "help": (f"The red lines are everything the drawings put on the layer \"{u['layer']}\" that is drawn as two "
                     f"faces of something: {u['paired_lf']:g} LF on {len(sheets)} floor{'s' if many else ''}. The layer's "
                     f"name does not say what it is. Yes reads it as walls on every floor of this set; No leaves it out."),
            "finishes": _layer_finishes(u, sheets),
            "floors": sheets, "sheets": sheets, "geometry_hash": u["geometry_hash"], "buttons": dict(BUTTONS),
            "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers), "answer": ans,
            **_standing_words(state_of(u, answers), "the layer's lines are in no figure", "")}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any, choice: Optional[str] = None, prior: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The answer document. A question per thickness (THICK) also stores the type picked (`choice`: one of the types the
    question offered, required with a yes - ValueError otherwise), the walls it covers, every earlier answer of the
    question (`history`, from `prior`) and whether it was given on a screen that showed a dispute (`settles`)."""
    # EVERY KIND OF QUESTION KEEPS ITS HISTORY AND ITS DISPUTES THE SAME WAY (2026-12-24)
    hist = list((prior or {}).get("history") or []) + (
        [{k: v for k, v in prior.items() if k not in ("history", "_id", "rev")}] if prior else [])
    settles = bool(prior) and bool(state_of(u, {u["id"]: prior})["disputed"])
    if u.get("kind") in ABOUT_WALLS:
        if answer == YES and u["kind"] != MISMATCH_Q and str(choice or "") not in (u.get("options") or {}):
            raise ValueError(f"pick one of the types offered: {', '.join(u.get('options') or {})}")
        return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
                "choice": str(choice) if answer == YES and u["kind"] != MISMATCH_Q else None, "track": u["track"], "layer": "", "key": u["key"],
                "kind": u["kind"], "tag": u.get("tag") or "",
                "thickness_in": u.get("thickness_in") if u.get("thickness_in") is not None else u.get("drawn_in"),
                "geometry_hash": u["geometry_hash"],
                # (a No about a wall and the tagged piece in its line says nothing of the piece's own tag)
                "covers": [x for x in u["covers"] if answer != NO or x not in (u.get("own") or ())], "options": dict(u["options"]),
                **({"choice_covers": {k: list(v) for k, v in u["choice_covers"].items()}} if u.get("choice_covers") else {}),
                **({"tag_places": [list(x) for x in u["tag_places"]]} if u.get("tag_places") else {}),
                **({"tags_n": u["tags_n"]} if u.get("tags_n") else {}),
                "settles": settles, "history": hist,
                "evidence": [{"sheet": pg.get("sheet"), "file_hash": pg.get("file_hash"), "page_number": pg.get("page_number"),
                              "lf": pg.get("paired_lf")} for pg in u["pages"]],
                "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}
    pl = u.get("places") or []
    n = 1 if answer == NO and u.get("kind") == "legend_conflict" else 0
    chose = {k: pl[n].get(k) for k in CHOSE if pl[n].get(k) is not None} if answer in (YES, NO) and len(pl) > n else None
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "settles": settles, "history": hist, **({"chose": chose} if chose else {}),
            "track": u["track"], "layer": u["layer"], "key": u.get("key") or ("LAYER:" + layer_key(u["layer"])),
            "kind": u.get("kind") or KIND, "tag": u.get("tag"), "geometry_hash": u["geometry_hash"],
            "evidence": [{"sheet": pg.get("sheet"), "file_hash": pg.get("file_hash"), "page_number": pg.get("page_number"),
                          "paired_lf": pg.get("paired_lf")} for pg in u["pages"]] +
                        [{"sheet": x.get("sheet"), "file_hash": x.get("file_hash"), "page_number": x.get("page"),
                          "thick_in": x.get("thick_in"), "title": x.get("title")} for x in u.get("places") or []],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


def crop_box(rect: Sequence[float], page_w: float, page_h: float, pad_pt: float = 90.0) -> Tuple[float, float, float, float]:
    x0, y0, x1, y1 = rect
    return (max(0.0, x0 - pad_pt), max(0.0, y0 - pad_pt), min(page_w, x1 + pad_pt), min(page_h, y1 + pad_pt))


def crop_targets(u: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What a question's picture shows, one tile each: {file_id, file_hash, page_number, rect, pieces, label}. A layer:
    the floor where it draws the most, its paired faces filled red. A legend question: each legend entry asked about
    boxed red (and, for walls drawn off their legend, the walls on the plan)."""
    if u.get("kind") in ("tag_wall", "wall_between_types"):
        return [dict(t) for t in u.get("tiles") or []]
    out = []
    for pg in (u.get("pages") or [])[:None if u.get("kind") in (THICK, MISMATCH_Q) else 1]:
        if pg.get("rect"):
            out.append({"file_id": pg.get("file_id"), "file_hash": pg.get("file_hash"), "page_number": pg.get("page_number"),
                        "rect": pg["rect"], "pieces": pg.get("pieces") or [], "label": str(pg.get("sheet") or "")})
    for x in (u.get("places") or [])[:None if u.get("kind") == THICK else 2]:
        if x.get("bbox") and x.get("file_id"):
            b = x["bbox"]
            out.append({"file_id": x.get("file_id"), "file_hash": x.get("file_hash"), "page_number": x.get("page"),
                        "rect": [b[0] - 20, b[1] - 260, b[2] + 330, b[3] + 120], "box": b, "pieces": [],
                        "label": str(x.get("sheet") or "")})
    return out


def render_crop(tiles: Sequence[Tuple[Any, Dict[str, Any]]], *, width_px: int = 1400):
    """The question's picture: each (page, target) tile one under the other. -> (png bytes, width, height)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    imgs = []
    for page, t in tiles:
        clip = crop_box(t["rect"], float(page.width), float(page.height), pad_pt=90.0 if t.get("pieces") else 10.0)
        dpi = max(36, min(220, int(72 * width_px / max(1.0, clip[2] - clip[0]))))
        img = page.render(clip, dpi).convert("RGB")
        k = img.width / max(1.0, clip[2] - clip[0])
        over = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(over)
        for q in t.get("pieces") or []:
            # a piece is stored corner to corner, either way round (a band read right to left): order it
            x0, x1 = sorted((float(q[0]), float(q[2])))
            y0, y1 = sorted((float(q[1]), float(q[3])))
            d.rectangle(((x0 - clip[0]) * k - 1, (y0 - clip[1]) * k - 1, (x1 - clip[0]) * k + 1, (y1 - clip[1]) * k + 1),
                        fill=RED + (110,), outline=RED + (255,), width=2)
        for x0, y0, x1, y1 in t.get("boxes") or ([t["box"]] if t.get("box") else []):
            d.rectangle(((x0 - clip[0]) * k - 6, (y0 - clip[1]) * k - 6, (x1 - clip[0]) * k + 6, (y1 - clip[1]) * k + 6),
                        outline=RED + (255,), width=5)
        imgs.append(Image.alpha_composite(img.convert("RGBA"), over).convert("RGB"))
    gap = 16
    w = max(i.width for i in imgs)
    h = sum(i.height for i in imgs) + gap * (len(imgs) - 1)
    out = Image.new("RGB", (w, h), (255, 255, 255))
    y = 0
    for i in imgs:
        out.paste(i, (0, y))
        y += i.height + gap
    buf = BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue(), out.width, out.height


# ── EIGHT QUESTIONS AT MOST PER SET, MOST FEET FIRST (ruled 2026-12-23) ─────────────────────────────────────────────
#
# Every question a set's walls raise is weighed by the feet its answer decides: a layer's paired faces, the walls tagged
# with a type the legend leaves open, the walls drawn off their legend's thickness, the walls no tag reaches. The set is
# asked the MAX_PER_SET with the most feet; every other one is named with its feet as "type not known" - never asked,
# never waited on. AN ANSWERED QUESTION STAYS LISTED (2026-12-24): one whose answer decides any wall now, or that two people
# disagree about, is on the screen to be changed, however many bigger ones a later reading raises; it takes no other's place.

MAX_PER_SET = 8
#: a question that decides less wall than this (feet) is not asked (2026-12-24): it is named with its feet, as those past the limit are
MIN_FT = 4.0


def feet(u: Dict[str, Any], wall_rows: Sequence[Dict[str, Any]]) -> float:
    """The feet a question's answer decides."""
    if u.get("kind") in ("legend_conflict", "stud_width", "note_vs_section") or (
            str(u.get("key") or "").startswith(("CONFLICT:", "STUD:")) and u.get("kind") != "legend_mismatch"):
        return round(sum(float((r.get("payload") or {}).get("lf") or 0) for r in wall_rows
                         if (r.get("payload") or {}).get("kind") == "wall" and _track(r) == u.get("track")
                         and str((r.get("payload") or {}).get("wall_type") or "") == str(u.get("tag"))), 2)
    return round(float(u.get("lf") or u.get("paired_lf") or 0), 2)


def not_asked_why(ft: Optional[float] = None) -> str:
    """Why a question that was raised is not on the screen, from the feet it decides."""
    return NOT_ASKED_WHY if ft is None or ft >= MIN_FT else f"not asked: it is about less than {MIN_FT:g} ft of wall"


def unit_words(u: Dict[str, Any]) -> str:
    """A question in a few words, for the list of those not asked."""
    k = u.get("kind")
    if k == KIND:
        return f"walls on layer {u.get('layer')!r}: not known whether they are walls"
    if k == THICK:
        return f"{_inches(u['thickness_in'])} walls with no tag: type not known"
    if k == "legend_mismatch":
        lg = u.get("legend") or {}
        return (f"walls tagged {u.get('tag')} drawn {_fi(u.get('drawn_in'))} thick, the legend gives "
                f"{_fi(lg.get('thick_in'))}: type not known")
    if k == "legend_conflict":
        return f"walls tagged {u.get('tag')}, which two sheets define differently: type not known"
    if k == BETWEEN_Q:
        return (f"{'a wall' if int(u.get('walls') or 1) == 1 else str(u['walls']) + ' walls'} on {', '.join(dict.fromkeys(str(pg.get('sheet')) for pg in u['pages']))} between walls tagged {' and '.join(u['between'])}: type not "
                f"known")
    if k == TAG_Q:
        return (f"tag {u.get('tag')} on {u['pages'][0].get('sheet')}, whose leader ends where walls meet: which wall it "
                f"names is not known")
    return f"walls tagged {u.get('tag')}, whose stud the legend leaves open: type not known"


def asked(wall_rows: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None, *,
          evidence: bool = True) -> Dict[str, Any]:
    """{"units": the questions asked (at most MAX_PER_SET per set, most feet first, and every answered one), "not_asked":
    [{"id", "kind", "track", "what", "lf"}] (most feet first; none with an answer that stands)}."""
    keep, left = _ranked(wall_rows, answers, evidence)[:2]
    return {"units": keep, "not_asked": [{"id": u["id"], "kind": u["kind"], "track": str(u.get("track")), "what": unit_words(u),
                                          "lf": f_} for f_, u in left]}


def _once_each(us: List[Dict[str, Any]], wall_rows: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]],
               evidence: bool) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[Tuple[str, str], Tuple[Any, bool]]]:
    """A STRETCH OF WALL IS ASKED ABOUT ONCE (2026-12-26, lib.plan_wall_once): (the questions, those left with no wall of
    their own, {(track, wall place): (what of it is another wall's, whether that wall is itself in a question)}).

    A wall the drawing's own tags type has the stretch first, then the walls of an answer that stands, then the question with
    the most feet; a No gives its stretch back. An answered question keeps its walls and says what its answer does not count;
    the id of a question is never changed by this."""
    from lib.plan_wall_once import Stretches
    st = Stretches(wall_rows)
    if not st:
        return us, [], {}
    by_sig: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for r in st.row.values():
        by_sig[(_track(r), wall_sig(r))].append(r)
    owners = {k for k, r in st.row.items() if r.get("status") == "typed" and not r["payload"].get("legend_mismatch")}
    asked_: set = set()                                        # the walls whose stretch a question has
    stands = {u["id"]: state(u, answers) if answers and u.get("covers") else None for u in us}
    out: Dict[str, Dict[str, Any]] = {}
    gone, blocked = [], {}
    for u in sorted((u for u in us if u.get("covers")), key=lambda u: (stands[u["id"]] != YES, -feet(u, wall_rows), str(u["id"]))):
        if stands[u["id"]] == NO:
            continue
        # (of a tag's walls, an answer has only the one it names)
        mine = _named(state_of(u, answers)["event"] or {}) if u["kind"] == TAG_Q and stands[u["id"]] == YES else u["covers"]
        rows = sorted((r for s in mine for r in by_sig.get((str(u.get("track")), str(s)), ())),
                      key=lambda r: (-float(r["payload"].get("lf") or 0), wall_sig(r)))
        off = {}
        for r in rows:
            t = st.taken(r, owners)
            if t:
                off[wall_sig(r)] = t
            if not t or not t.whole:
                owners.add(id(r))
                if stands[u["id"]] != YES:
                    asked_.add(id(r))
        # (another wall's lines run along these ones: said in the question, the stretch is counted once)
        mates = [q for r in rows if wall_sig(r) not in off for q in st.with_(r) if id(q) not in {id(x) for x in rows}]
        if mates:
            u = out[u["id"]] = dict(u, against=sorted({float(q["payload"].get("thick_in") or 0) for q in mates}))
        if not off:
            continue
        lost = round(sum(t.lf for t in off.values()), 2)
        if stands[u["id"]] is not None or (answers and answer_of(u, answers) and is_answered(u, answers)):
            out[u["id"]] = dict(u, not_twice=(lost, next(iter(off.values()))))
            continue
        for s, t in off.items():
            if t.whole:
                blocked[(str(u.get("track")), s)] = (t, id(t.by) in asked_)
        whole = {s for s, t in off.items() if t.whole}
        if whole >= set(map(str, u["covers"])):
            gone.append(u)
        elif u["kind"] in (THICK, MISMATCH_Q):
            out[u["id"]] = _shown_only(u, [r for r in rows if wall_sig(r) not in whole],
                                       round(sum(t.lf for s, t in off.items() if s not in whole), 2))
    lost_ = {u["id"] for u in gone}
    return [out.get(u["id"], u) for u in us if u["id"] not in lost_], gone, blocked


def _shown_only(u: Dict[str, Any], rs: Sequence[Dict[str, Any]], less: float) -> Dict[str, Any]:
    """A question about walls with only the walls `rs`, `less` feet of which are another wall's; its id and key as they were."""
    covers = sorted(wall_sig(r) for r in rs)
    lf = round(sum(float(r["payload"].get("lf") or 0) for r in rs) - less, 2)
    return dict(u, pages=_pages_of(rs), covers=covers, n=len(rs), lf=lf, paired_lf=lf,
                sheets=list(dict.fromkeys(str(r.get("sheet_number") or "") for r in rs)),
                geometry_hash=hashlib.sha1(repr([u["key"], covers]).encode()).hexdigest()[:16])


def _ranked(wall_rows, answers, evidence):
    """(the questions asked, [(feet, a question not asked)], [questions all of whose walls are another wall's stretch],
    {(track, wall place): what of it is another wall's} of the walls taken out of a question for that)"""
    us = (layer_units(wall_rows) + legend_units(wall_rows) + thickness_units(wall_rows, evidence=evidence)
          + tag_units(wall_rows) + between_units(wall_rows))
    us, gone, blocked = _once_each(us, wall_rows, answers, evidence)
    if answers and any(u["kind"] == TAG_Q for u in us):
        two = tag_disputes(tag_answers_now(answers, us))
        us = [dict(u, two_types=two) if u["kind"] == TAG_Q else u for u in us]
    by: Dict[str, List[Tuple[float, Dict[str, Any]]]] = defaultdict(list)
    for u in us:
        by[str(u.get("track"))].append((feet(u, wall_rows), u))
    keep, left = [], []
    # (before any plan's walls are read, no question has feet: what the legend alone raises is asked)
    least = MIN_FT if any((r.get("payload") or {}).get("kind") in ("wall", "unlisted_layer") for r in wall_rows) else 0.0
    for tr in sorted(by):
        ranked = sorted(by[tr], key=lambda fu: (-fu[0], str(fu[1]["id"])))
        for n, (f_, u) in enumerate(ranked):
            if n < MAX_PER_SET and f_ >= least or (answers and answer_of(u, answers) and is_answered(u, answers)):
                keep.append(u)
            else:
                left.append((f_, u))
    return keep, left, gone, blocked


class Asked:
    """THE ONE LIST OF THE QUESTIONS ON THE SCREEN (2026-12-24): every sentence that says a wall waits for an answer, was
    not asked or was answered is read from here (lib.plan_wall_type, lib.plan_takeoff_trades), never worked out again."""

    def __init__(self, wall_rows: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None):
        keep, left, gone, self.taken = _ranked(wall_rows, answers, False)
        self.ids = {u["id"] for u in keep}
        #: the questions left with no wall of their own: every stretch of theirs is counted, or asked about, with another wall
        self.gone = {u["id"] for u in gone}
        self.left_out = {u["id"] for _f, u in left}
        self._feet = {u["id"]: f_ for f_, u in left}
        self.waits = {u["id"] for u in keep if state(u, answers or {}) not in (YES, NO)}
        self._walls: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        self._tags: Dict[Tuple[str, str, str, Tuple[int, int]], str] = {}
        #: every question about a tag that is raised, asked or not
        self.tag_units = [u for u in keep + [u for _f, u in left] + gone if u["kind"] == TAG_Q]
        for u in keep + [u for _f, u in left]:
            for page, at in u.get("tags_at") or ():
                self._tags[(str(u.get("track")), str(u.get("tag")), page, at)] = u["id"]
            for sig in u.get("covers") or ():
                self._walls[(str(u.get("track")), str(sig))].append(u["id"])

    def of(self, qid: str) -> str:
        """"open" (on the screen, waiting) / "answered" / "not asked" (the set's limit) / "" (no such question)."""
        return ("open" if qid in self.waits else "answered") if qid in self.ids else "not asked" if qid in self.left_out else ""

    def of_wall(self, track: str, sig: str) -> str:
        """The same for the questions a wall is in: "open" when any of them waits."""
        got = {self.of(q) for q in self._walls.get((track, sig), ())}
        return next((x for x in ("open", "answered", "not asked") if x in got), "")

    def why_not(self, qid: str) -> str:
        """Why a question that was raised is not asked."""
        return not_asked_why(self._feet.get(qid))

    def why_not_wall(self, track: str, sig: str) -> str:
        return not_asked_why(max((self._feet.get(q, 0.0) for q in self._walls.get((track, sig), ())), default=None))

    def of_tag(self, r: Dict[str, Any]) -> Tuple[str, str]:
        """(as `of`, why it is not asked) for the question of a tag that names no wall."""
        p = r.get("payload") or {}
        q = self._tags.get((_track(r), str(p.get("tag")), str(r.get("page_id")), _at(p)))
        st = self.of(q) if q else ""
        return st, self.why_not(q) if st == "not asked" else ""


def _at(p: Dict[str, Any]) -> Tuple[int, int]:
    x, y = (p.get("at") or [0, 0])[:2]
    return round(float(x)), round(float(y))


#: how a reader's sentence says that a question is raised; whether it is asked is known only from the list on the screen
_ASKED_END = re.compile(r"(?:: which it names is asked|: asked in that tag's question|: asked, never typed|: asked)$")


def as_asked(why: Any, state: str, why_not: str = "") -> str:
    """A reader's reason with its last words made true (2026-12-24): what is asked says so, what is not says why not."""
    s = str(why or "")
    m = _ASKED_END.search(s)
    if not m or state == "open":
        return s
    names = "which it names" in m.group(0)
    return s[:m.start()] + (": the drawing does not say which it names" if names else "") + (
        "; a person answered its question" if state == "answered" else f" ({why_not or NOT_ASKED_WHY})" if state == "not asked" else "")


#: why a question that was raised is not on the screen
NOT_ASKED_WHY = f"not asked: the set's {MAX_PER_SET} questions with the most feet are asked"
#: the same where the feet of the question itself are not at hand
ASKED_RULE = f"the set's {MAX_PER_SET} questions with the most feet are asked, none about less than {MIN_FT:g} ft of wall"


def not_asked_ids(wall_rows: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None) -> set:
    return {x["id"] for x in asked(wall_rows, answers, evidence=False)["not_asked"]}


# ── WHAT TYPE ARE THESE WALLS? ONE QUESTION PER THICKNESS PER SET (ruled 2026-12-23) ────────────────────────────
#
# The layered walls no tag reaches, grouped by the legend thickness they are drawn at and the legend's types of that
# thickness (lib.plan_wall_legend.apply: `thickness_options`) - the layerless walls' rule (lib.plan_wall_confirm.
# type_questions). One picture of every plan they are on; the feet that move. One type: offered and pre-filled; two or
# more: all offered, none pre-filled. A wall carrying a structural wall mark is never asked (the structural rule). An
# answer covers exactly the walls its screen showed (their place: file, page, line); a wall read later is asked again.
# A No ("they are different types") types nothing; two people's different answers are a DISPUTE, and nothing is typed
# until somebody answers from the screen that shows both (`settles`).

THICK = "wall_thickness"
THICK_BUTTONS = {YES: "", NO: "None of these, or not all one type", NOT_SURE: "Not sure"}


def thickness_key(p: Dict[str, Any]) -> str:
    """THICK:<inches>:<tags>: the thickness the walls are drawn at and the types they are offered (and so their materials);
    set for the whole set by lib.plan_wall_legend.apply (alike)."""
    if p.get("thickness_key"):
        return str(p["thickness_key"])
    opts = p.get("thickness_options") or []
    return f"THICK:{float(opts[0]['thick_in']):g}:" + "/".join(str(o["tag"]) for o in opts) if opts else ""


def wall_sig(r: Dict[str, Any]) -> str:
    """A wall's place: its drawing file, page, direction and box (points)."""
    p = r.get("payload") or {}
    rc = p.get("rect") or []
    return (f"{r.get('file_hash') or r.get('file_id')}|{r.get('page_number')}|{p.get('axis')}|"
            + ",".join(f"{float(v):.0f}" for v in rc))


def _askable_thick(r: Dict[str, Any]) -> bool:
    p = r.get("payload") or {}
    return (p.get("kind") == "wall" and r.get("status") == "untyped" and p.get("source") != "unlayered"
            and bool(p.get("thickness_options")) and not p.get("struct_mark") and float(p.get("lf") or 0) > 0)


#: the levels a roof plan is drawn at: what stands on its edge is a parapet, and what a plan above a bulkhead draws is that roof's outline
ROOF_LEVELS = frozenset({"ROOF", "BULKHEAD", "BULKHEAD_TOP"})
ROOF_EDGE = "it is the outline of a roof plan, drawn like a wall: a parapet or a roof's edge is no partition, so no wall type is offered for it"


def roof_edges(wall_rows: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """{(track, wall_sig): why no type is offered} (2026-12-26): the untagged walls on the OUTLINE of a plan that is a roof's and
    no floor's. On the outline: nothing the plan draws as a wall stands beyond it on one of its sides, along most of its length. The
    walls of a bulkhead stand inside the roof's parapet and are asked as before; the thickness alone never says what an outline is."""
    from lib import plan_title_floors as TF
    by: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    roof: Dict[str, bool] = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or p.get("source") == "unlayered" or p.get("axis") not in ("h", "v") or not p.get("rect"):
            continue
        title = str(r.get("sheet_title") or "")
        if title not in roof:
            t = TF.parse(title)
            roof[title] = t["status"] == "named" and not t["other_levels"] and bool(t["tokens"]) and set(t["tokens"]) <= ROOF_LEVELS
        if roof[title]:
            by[(_track(r), str(r.get("page_id")), str(p.get("viewport") or ""))].append(r)
    out: Dict[Tuple[str, str], str] = {}
    for (track, _page, _vp), rs in by.items():
        boxes = [[float(v) for v in r["payload"]["rect"]] for r in rs]
        for r, b in zip(rs, boxes):
            if not _askable_thick(r):
                continue
            i, j = (1, 0) if r["payload"]["axis"] == "h" else (0, 1)          # i: across the wall, j: along it
            for side in (-1, 1):
                seen = sorted((max(b[j], o[j]), min(b[j + 2], o[j + 2])) for o in boxes if o is not b
                              and (o[i + 2] <= b[i] + 1 if side < 0 else o[i] >= b[i + 2] - 1))
                held, at = 0.0, b[j]
                for u, v in seen:
                    held += max(0.0, v - max(u, at))
                    at = max(at, v)
                if held < 0.5 * (b[j + 2] - b[j]):
                    out[(track, wall_sig(r))] = ROOF_EDGE
                    break
    return out


# ── THE SAME PLACE ON ANOTHER FLOOR: evidence in the question, never a second question, never copied ──
#
# Two floor plans of one set are lined up by a vote: every pair of walls (one on each plan, same direction, thickness
# within REG_THICK_IN, at least REG_MIN_LF long) votes the shift between their matching corners. The shift is used only
# when it wins decisively (REG_MIN_VOTES votes within REG_BIN_PT, and REG_RATIO times any other shift); otherwise the
# plans are not compared. A wall is at the same place when, shifted, its centreline is within SAME_PLACE_PT of the
# other's and they overlap along their length by more than SAME_OVERLAP of the shorter.

REG_MIN_VOTES = 10
REG_RATIO = 2.0
REG_BIN_PT = 1.5
REG_THICK_IN = 0.6
REG_MIN_LF = 3.0
SAME_PLACE_PT = 4.0
SAME_OVERLAP = 0.5


def _reg_walls(ws: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [w for w in ws if w.get("rect") and w.get("axis") in ("h", "v") and w.get("thick_in") is not None
            and float(w.get("lf") or 0) >= REG_MIN_LF]


def floor_offset(a: Sequence[Dict[str, Any]], b: Sequence[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
    """The shift (points) that puts plan a's walls (payloads) on plan b's, or None when no shift wins decisively."""
    votes: List[Tuple[float, float]] = []
    bb = _reg_walls(b)
    for wa in _reg_walls(a):
        ra = wa["rect"]
        for wb in bb:
            if wa["axis"] != wb["axis"] or abs(float(wa["thick_in"]) - float(wb["thick_in"])) > REG_THICK_IN:
                continue
            rb = wb["rect"]
            votes.append((rb[0] - ra[0], rb[1] - ra[1]))
            votes.append((rb[2] - ra[2], rb[3] - ra[3]))
    if not votes:
        return None
    from collections import Counter
    bins = Counter((round(x), round(y)) for x, y in votes)
    reach = int(REG_BIN_PT)

    def score(c):
        return sum(bins.get((c[0] + i, c[1] + j), 0) for i in range(-reach, reach + 1) for j in range(-reach, reach + 1))

    def near(c):
        return [v for v in votes if abs(v[0] - c[0]) <= REG_BIN_PT and abs(v[1] - c[1]) <= REG_BIN_PT]
    scored = sorted(((score(k), k) for k, _n in bins.most_common(24)), reverse=True)
    n, win = scored[0]
    rival = max([m for m, k in scored[1:] if abs(k[0] - win[0]) > 2 * REG_BIN_PT or abs(k[1] - win[1]) > 2 * REG_BIN_PT]
                or [0])
    if n < REG_MIN_VOTES or n < REG_RATIO * rival:
        return None
    vs = near(win)
    xs, ys = sorted(v[0] for v in vs), sorted(v[1] for v in vs)
    return (xs[len(xs) // 2], ys[len(ys) // 2])


def same_place(a: Dict[str, Any], b: Dict[str, Any], off: Tuple[float, float]) -> bool:
    """Wall a, shifted by off, lies on wall b."""
    if a.get("axis") != b.get("axis") or not a.get("rect") or not b.get("rect") \
            or abs(float(a.get("thick_in") or 0) - float(b.get("thick_in") or 0)) > REG_THICK_IN:
        return False
    ra = (a["rect"][0] + off[0], a["rect"][1] + off[1], a["rect"][2] + off[0], a["rect"][3] + off[1])
    rb = b["rect"]
    i, j = (1, 0) if a["axis"] == "h" else (0, 1)          # i: across the wall, j: along it
    if abs((ra[i] + ra[i + 2]) / 2 - (rb[i] + rb[i + 2]) / 2) > SAME_PLACE_PT:
        return False
    lo, hi = max(ra[j], rb[j]), min(ra[j + 2], rb[j + 2])
    return hi - lo > SAME_OVERLAP * min(ra[j + 2] - ra[j], rb[j + 2] - rb[j])


def _elsewhere(rs: Sequence[Dict[str, Any]], every: Sequence[Dict[str, Any]], options: Dict[str, str],
               cache: Dict[Tuple[str, str], Optional[Tuple[float, float]]]) -> List[Dict[str, Any]]:
    """[{"tag", "lf" (the asked walls' feet), "n", "sheets", "offered"}]: what the other floors' drawings tag at the
    same place as these asked walls."""
    on: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    sheet: Dict[str, str] = {}
    for r in every:
        if (r.get("payload") or {}).get("kind") == "wall" and (r.get("payload") or {}).get("source") != "unlayered":
            on[str(r.get("page_id"))].append(r)
            sheet[str(r.get("page_id"))] = str(r.get("sheet_number") or "")
    got: Dict[str, Dict[str, Any]] = {}
    for r in rs:
        here = str(r.get("page_id"))
        for there, others in on.items():
            if there == here:
                continue
            if (here, there) not in cache:
                cache[(here, there)] = floor_offset([x["payload"] for x in on[here]], [x["payload"] for x in others])
            off = cache[(here, there)]
            if off is None:
                continue
            tags = sorted({str(o["payload"]["wall_type"]) for o in others if o.get("status") == "typed"
                           and o["payload"].get("wall_type") and same_place(r["payload"], o["payload"], off)})
            for t in tags:
                g = got.setdefault(t, {"tag": t, "lf": 0.0, "walls": set(), "sheets": set(), "offered": t in options})
                if id(r) not in g["walls"]:
                    g["walls"].add(id(r))
                    g["lf"] += float(r["payload"]["lf"])
                g["sheets"].add(sheet[there])
    out = [{"tag": g["tag"], "lf": round(g["lf"], 2), "n": len(g["walls"]), "sheets": sorted(g["sheets"]),
            "offered": g["offered"]} for g in got.values()]
    out.sort(key=lambda e: (-e["lf"], e["tag"]))
    return out


def _evidence_words(ev: Sequence[Dict[str, Any]]) -> List[str]:
    out = []
    for e in ev:
        on = " and ".join(e["sheets"]) if len(e["sheets"]) <= 2 else ", ".join(e["sheets"][:-1]) + " and " + e["sheets"][-1]
        s = (f"The same wall on {on} is tagged {e['tag']}." if e["n"] == 1 else
             f"{e['lf']:,.0f} ft of these walls are tagged {e['tag']} at the same place on {on}.")
        if not e["offered"]:
            s += f" Type {e['tag']} is not one of the types offered for this thickness."
        out.append(s)
    return out


def thickness_units(wall_rows: Sequence[Dict[str, Any]], *, evidence: bool = True) -> List[Dict[str, Any]]:
    """One question per (set, thickness, types offered): every plan its walls are on, the plan with the most feet first."""
    by: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    out_of: Dict[str, Dict[str, Tuple[float, str]]] = defaultdict(dict)       # the walls no such question shows, with why
    edges = roof_edges(wall_rows)
    for r in wall_rows:
        if _askable_thick(r):
            if (_track(r), wall_sig(r)) in edges:
                out_of[_track(r)][wall_sig(r)] = (float(r["payload"].get("lf") or 0), ROOF_EDGE)
                continue
            by[(_track(r), thickness_key(r["payload"]))].append(r)
        elif (r.get("payload") or {}).get("options_why") and r.get("status") == "untyped":
            out_of[_track(r)][wall_sig(r)] = (float(r["payload"].get("lf") or 0), str(r["payload"]["options_why"]))
    reg: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
    out = []
    for (track, key), rs in by.items():
        opts = rs[0]["payload"]["thickness_options"]
        pages = _pages_of(rs)
        p0 = rs[0]["payload"]
        covers = sorted(wall_sig(r) for r in rs)
        geo = hashlib.sha1(repr([key, covers]).encode()).hexdigest()[:16]
        lf = round(sum(float(r["payload"]["lf"]) for r in rs), 2)
        # a tag in the inside of a corner, its leader into the other leg, SUGGESTS its type (lib.plan_walls CORNER_TAG_IN):
        # pre-filled only when every suggestion of the question agrees and the type is offered; never chosen
        sug: Dict[str, float] = defaultdict(float)
        for r in rs:
            if r["payload"].get("suggested_type"):
                sug[str(r["payload"]["suggested_type"])] += float(r["payload"]["lf"])
        out.append({"id": question_id(track, key), "kind": THICK, "track": track, "key": key, "layer": "", "tag": "",
                    # what is DRAWN (2026-12-24), never the offered type's thickness
                    "thickness_in": float(p0["drawn_in"] if p0.get("drawn_in") is not None else opts[0]["thick_in"]),
                    "fill": p0.get("fill"), "no_fill_drawn": any(o.get("fill_not_drawn") for o in opts),
                    "options": {str(o["tag"]): str(o.get("says") or "") for o in opts},
                    "materials": {str(o["tag"]): str(o.get("material") or "") for o in opts},
                    "pages": pages, "lf": lf, "paired_lf": lf, "n": len(rs), "covers": covers, "geometry_hash": geo,
                    "out_of": out_of.get(track) or {},
                    "places": [o["place"] for o in opts if o.get("place")],
                    "suggested": {k: round(v, 2) for k, v in sorted(sug.items())},
                    # the legend draws no type this thick: the types offered are the ones the set's own tags put on
                    # walls drawn this thick (lib.plan_wall_legend.apply), said so in the question
                    "not_in_legend": all(o.get("from_tags") for o in opts),
                    "elsewhere": _elsewhere(rs, [r for r in wall_rows if _track(r) == track],
                                            {str(o["tag"]): "" for o in opts}, reg) if evidence else []})
    out.sort(key=lambda u: (-u["lf"], u["key"]))
    return out


def _inches(x: Any) -> str:
    """A wall's thickness in inches, as a legend prints it: 4 3/4", 12 1/8" (never 1'-1/8")."""
    from fractions import Fraction
    v = round(float(x) * 16) / 16.0
    whole = int(v)
    frac = Fraction(v - whole).limit_denominator(16)
    return " ".join(t for t in (str(whole) if whole else "", str(frac) if frac else "") if t) + '"' if (whole or frac) else '0"'


def _when_key(e: Dict[str, Any]) -> str:
    return str(e.get("answered_at") or "")


def events_of(a: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every answer a question was ever given, oldest first (its history, then the stored one)."""
    return sorted(list((a or {}).get("history") or []) + ([a] if a else []), key=_when_key)


def standing(events: Sequence[Dict[str, Any]], label: Optional[Dict[str, str]] = None, same=None) -> Dict[str, Any]:
    """WHAT A LIST OF ANSWERS LEAVES (2026-12-24), oldest first: {"answer", "choice", "who", "event" (the answer that stands),
    "disputed", "sides" [the answers that disagree, in words], "said", "settled_by"}. Each person's own last yes or no counts;
    their own "Not sure" takes only their own back, and never anybody else's. Two people's different answers are a DISPUTE
    until an answer given on the screen that showed it (`settles`). `same(event)`: what is compared (default: the answer and
    its pick)."""
    st: Dict[str, Any] = {"answer": None, "choice": None, "who": "", "uid": "", "disputed": False, "sides": [], "said": "",
                          "event": None}
    same = same or (lambda e: (e.get("answer"), str(e.get("choice")) if e.get("answer") == YES and e.get("choice") else None))
    by: Dict[str, Dict[str, Any]] = {}                           # person -> their own answer that stands, in order given
    unsure = None

    def words(e) -> str:
        ans = e.get("answer")
        pick = (label or {}).get(str(e.get("choice")))
        return (f"{e.get('answered_by_name') or 'someone'} "
                + ("was not sure" if ans == NOT_SURE else e["said"] if e.get("said") else
                   f"picked {pick or 'type ' + str(e.get('choice'))}" if ans == YES and e.get("choice") else
                   "said yes" if ans == YES else (label or {}).get("", "said they are different types"
                                                                  if e.get("kind") in (THICK, None) else "said no"))
                + f" on {_day(e.get('answered_at'))}")
    for e in events:
        ans, uid = e.get("answer"), str(e.get("answered_by") or e.get("answered_by_name") or "")
        if ans not in ANSWERS:
            continue
        if ans == NOT_SURE:
            unsure = e
            if not st["disputed"]:
                by.pop(uid, None)
            continue
        if e.get("settles") and st["disputed"]:
            st.update(disputed=False, sides=[], settled_by=words(e))
            by = {}
        by.pop(uid, None)
        others = [x for x in by.values() if same(x) != same(e)]
        if others or st["disputed"]:
            if not st["disputed"]:
                st["sides"] = [words(x) for x in others]
                st.pop("settled_by", None)
            st["disputed"] = True
            st["sides"] = st["sides"] + [words(e)]
        by[uid] = e
    e = list(by.values())[-1] if by else unsure
    if e is not None:
        st.update(answer=e.get("answer"), choice=e.get("choice") if e.get("answer") == YES else None, event=e,
                  who=e.get("answered_by_name") or "", uid=e.get("answered_by"), said=words(e))
    return st


def _said(a: Optional[Dict[str, Any]], label: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """What a question's stored answers leave, for the whole question (standing)."""
    return standing(events_of(a), label)


def wall_says(answers: Dict[str, Dict[str, Any]], kind: str):
    """Yields (the stored answer, wall place, standing) for every wall any answer of a question of `kind` COVERED: resolved
    wall by wall, only from the answers whose own list holds that wall (2026-12-24)."""
    for a in (answers or {}).values():
        if a.get("kind") != kind:
            continue
        evs = events_of(a)
        lists = [(e, frozenset(str(s) for s in e.get("covers") or ())) for e in evs]
        done: Dict[tuple, Dict[str, Any]] = {}
        for sig in sorted(set().union(*(c for _e, c in lists))) if lists else ():
            mine = tuple(i for i, (_e, c) in enumerate(lists) if sig in c)
            if kind == TAG_Q:                               # (what two picks say of THIS wall: that the tag names it, or not)
                yield a, sig, standing([evs[i] for i in mine], same=lambda e: sig in _named(e))
                continue
            if mine not in done:
                done[mine] = standing([evs[i] for i in mine])
            yield a, sig, done[mine]


def _day(when: Any) -> str:
    return day_words(when)


def thickness_state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """What stands for a question about walls, read wall by wall: `standing` when one answer covers every wall shown;
    "disputed" when two people disagree about any of them; "stale" when some wall shown has no answer of its own while
    others do, or never was on an answered screen ("said": what was answered for the others)."""
    a = answer_of(u, answers)
    label = (dict({k: (v if k == TAG_ALL else f"the wall {v}") for k, v in (u.get("options") or {}).items()},
                  **{"": "said none of these walls"}) if u.get("kind") == TAG_Q else
             {"": f"said they are not type {u.get('tag')}"} if u.get("kind") == MISMATCH_Q else
             {"": "said neither of them" if int(u.get("walls") or 1) == 1 else "said neither, or not all one type"} if u.get("kind") == BETWEEN_Q else None)
    evs = events_of(a)
    lists = [frozenset(str(s) for s in e.get("covers") or ()) for e in evs]
    per: Dict[tuple, Dict[str, Any]] = {}
    of, of_own = [], []
    for sig in u.get("covers") or ():
        mine = tuple(i for i, c in enumerate(lists) if str(sig) in c)
        if mine not in per:
            per[mine] = standing([evs[i] for i in mine], label)
        (of_own if sig in (u.get("own") or ()) else of).append(per[mine])
    if of_own and of and all(s["answer"] == NO for s in of) and not any(s["disputed"] for s in of_own):
        # (the walls with no tag are answered; the tagged piece in their line keeps what its own tag's answer says)
        per = {i: s for i, s in enumerate(of)}
    else:
        of += of_own
    out = dict(standing([], label), stale=False)
    bad = next((s for s in per.values() if s["disputed"]), None)
    if bad:
        return dict(bad, stale=False)
    yes = [s for s in per.values() if s["answer"] in (YES, NO)]
    kinds = {(s["answer"], s["choice"]) for s in yes}
    if yes and len(kinds) == 1 and all(s["answer"] in (YES, NO) for s in of):
        return dict(max(yes, key=lambda s: _when_key(s["event"])), stale=False)
    if yes:
        out.update(stale=True, said="; ".join(dict.fromkeys(s["said"] for s in yes)), counts=True)
    elif of and all(s["answer"] == NOT_SURE for s in of):
        return dict(max(per.values(), key=lambda s: _when_key(s["event"])), stale=False)
    elif a:
        old = standing(evs, label)
        out.update(stale=True, said=old["said"] if old["answer"] in (YES, NO) or old["disputed"] else "")
    return out


def thickness_says(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str, str], Tuple[str, str]]:
    """{(track, thickness key, wall place): (the type a person picked, who)} for every standing pick (a yes that covered that
    wall, not disputed): the takeoff counts those walls as that type, said to be that person's answer."""
    return {(str(a.get("track")), str(a.get("key")), sig): (str(st["choice"]), st["who"])
            for a, sig, st in wall_says(answers, THICK) if not st["disputed"] and st["answer"] == YES and st["choice"]}


def _tag_names(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, str]]:
    """{(track, wall place): {a tag's type: who said that such a tag names the wall}}: every standing pick of "which wall does
    this tag name?", EACH TAG'S OWN ANSWERS BY THEMSELVES (2026-12-25; _same_tag): two tags of one type may name two walls."""
    docs = [a for a in (answers or {}).values() if a.get("kind") == TAG_Q]
    of: List[List[Dict[str, Any]]] = []                          # the stored answers of one tag each
    for a in docs:
        mine = [g for g in of if any(_same_tag(b, a) for b in g)]
        of = [g for g in of if not any(g is m for m in mine)] + [[b for g in mine for b in g] + [a]]
    out: Dict[Tuple[str, str], Dict[str, str]] = defaultdict(dict)
    for g in of:
        for a, sig, st in wall_says(_one_list(dict(enumerate(g)), TAG_Q, lambda _a: 0), TAG_Q):
            # the walls the pick names: that wall on every floor of the question, or every wall offered (TAG_ALL)
            if not st["disputed"] and st["answer"] == YES and st["choice"] and sig in _named(st["event"]):
                out[(str(a.get("track")), sig)].setdefault(str(st["event"].get("tag") or a.get("tag")), st["who"])
    return out


def tag_says(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], Tuple[str, str]]:
    """{(track, wall place): (the tag, who)}: the walls the picks of "which wall does this tag name?" give one type."""
    return {k: next(iter(v.items())) for k, v in _tag_names(answers).items() if len(v) == 1}


def tag_disputes(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], List[str]]:
    """{(track, wall place): the answers, in words} where the answers about tags of two types name the same wall."""
    return {k: [f"{who or 'a person'} said tag {t} names it" for t, who in sorted(v.items())]
            for k, v in _tag_names(answers).items() if len(v) > 1}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _thick_prefill(u: Dict[str, Any]) -> Optional[str]:
    """The type the question opens on: the one a corner tag suggests when all its suggestions agree and it is offered,
    else the legend's only type of that thickness, else none: never a type the legend draws otherwise, nor a concrete one
    on walls the plan does not fill as concrete - and only when EVERYTHING the question shows agrees with it (2026-12-24):
    no other floor's drawing tags one of these walls otherwise."""
    got = _prefill_of(u)
    return None if any(e["tag"] != got for e in u.get("elsewhere") or []) else got


def _prefill_of(u: Dict[str, Any]) -> Optional[str]:
    opts, sug = u["options"], u.get("suggested") or {}
    if len(sug) == 1 and next(iter(sug)) in opts:
        return next(iter(sug))
    if sug:
        return None
    if u.get("not_in_legend") or u.get("no_fill_drawn"):
        return None
    return next(iter(opts)) if len(opts) == 1 else None


def _suggested_words(u: Dict[str, Any]) -> str:
    return " ".join(f"{v:,.0f} ft of these walls are in the corner of a tag {k} whose leader ends in the wall they meet."
                    for k, v in u["suggested"].items())


def no_longer(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> List[str]:
    """NO PART OF AN ANSWER STOPS COUNTING WITHOUT A WORD (2026-12-25): the walls this question's answers covered that the
    drawing, read again, gives another reason to leave untyped: their feet, what was said of them, and that reason."""
    a = answer_of(u, answers)
    gone: Dict[Tuple[str, str], List[float]] = defaultdict(list)
    for _a, sig, st in wall_says({"": a} if a else {}, THICK):
        if sig in (u.get("out_of") or {}) and sig not in u["covers"] and st["answer"] == YES and not st["disputed"]:
            lf, why = u["out_of"][sig]
            gone[(st["said"], why)].append(lf)
    return [f"{sum(v):,.1f} ft of the walls that answer was given on are no longer counted by it ({said}): {why}."
            for (said, why), v in gone.items()]


def _thickness_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    st = thickness_state(u, answers)
    t = _inches(u["thickness_in"])
    looks = " and filled as concrete" if u.get("fill") else ""
    plans = _plural(len(u["pages"]), "floor plan")
    opts = u["options"]
    callout = []
    if st["disputed"]:
        callout.append("; ".join(st["sides"]) + ". These disagree, so nothing is counted as a type until it is settled: "
                       "look at every plan, then answer.")
    elif st["stale"] and st["said"]:
        callout.append(_stale_words(st))
    callout += no_longer(u, answers)
    by = st["event"] if not st["stale"] else None
    sheets = [str(pg.get("sheet") or "") for pg in u["pages"]]
    return {"kind": THICK, "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"{t} walls with no tag", "layer": "", "track": u["track"], "tag": "",
            "question": (f"{t} {'concrete ' if u.get('fill') else ''}walls with no tag: {u['lf']:,.0f} ft on {plans}. "
                         f"What type are they?"),
            "where": ", ".join(sheets),
            "help": (f"The walls in red are drawn {t} thick{looks} and no wall-type tag reaches them. "
                     + ((f"THE LEGEND DRAWS NO WALL TYPE {t} THICK. "
                         + ("The type" if len(opts) == 1 else "The types")
                         + f" offered here {'is' if len(opts) == 1 else 'are'} the one{'' if len(opts) == 1 else 's'} "
                           f"this set's own tags put on other walls drawn {t} thick - not the legend's: ")
                        if u.get("not_in_legend") else
                        ("The legend's " + ("type of that thickness is " if len(opts) == 1 else "types of that thickness are ")))
                     + "; ".join(f"{k}: {entry_words(k, v) or 'no words beside it'}" for k, v in opts.items())
                     + ("; the picture shows those entries of the legend" if u.get("places") else "")
                     + ". There is a picture of every plan they are on: look at each. Your answer is for all of them. "
                       "If none of these types is right, some are no walls, or they are not all one type, press None of these, or not all one type."),
            "finishes": (f"Your pick counts these {u['lf']:,.0f} ft on {plans} as the type you pick. "
                         "It is counted as your answer, never as a tag."),
            "plans": [{"sheet": pg.get("sheet"), "title": pg.get("title"), "lf": pg.get("paired_lf")} for pg in u["pages"]],
            "floors": sheets, "sheets": sheets, "thickness_in": u["thickness_in"], "lf": u["lf"],
            "choices": [{"value": k, "text": f"All of them are type {k}" + (f": {w}" if (w := entry_words(k, v)) else "")} for k, v in opts.items()],
            # what the other floors' drawings tag at the same place: said, never copied, never a second question
            "evidence": _evidence_words(u.get("elsewhere") or []) + ([_suggested_words(u)] if u.get("suggested") else []),
            "prefill": _thick_prefill(u),
            "buttons": dict(THICK_BUTTONS), "geometry_hash": u["geometry_hash"], "rev": rev_of(u, answers),
            "evidence_hash": evidence_hash(u, answers), "disputed": st["disputed"], "stale": st["stale"],
            "answer": None if (st["disputed"] or not by) else st["answer"],
            "choice": None if (st["disputed"] or not by) else st["choice"],
            "answered_by": str(by.get("answered_by_name") or "") if by and not st["disputed"] else "",
            "provenance": provenance(by) if by and not st["disputed"] else "",
            **({"callout": " ".join(callout)} if callout else {})}


# ── WHICH WALL DOES THIS TAG NAME? A tag whose leader ends where walls meet (ruled 2026-12-23) ──────────────────────
#
# The tag names no wall (lib.plan_walls.attach); the walls without a type its leaders reach (lib.plan_walls.
# tag_candidates) are offered, a picture of each in red with the tag boxed. One wall: pre-filled; more: none is. A pick
# types that wall as the tag, said to be a person's answer; "None of these walls" types nothing; two different picks are
# a dispute (as for THICK).

TAG_Q = "tag_wall"
TAG_BUTTONS = {YES: "", NO: "None of these walls", NOT_SURE: "Not sure"}


def _sig_of(r: Dict[str, Any], c: Dict[str, Any]) -> str:
    return wall_sig({"file_hash": r.get("file_hash"), "file_id": r.get("file_id"), "page_number": r.get("page_number"),
                     "payload": {"axis": c.get("axis"), "rect": c.get("rect")}})


#: the answer "every wall offered" of a tag question (ruled 2026-12-23: this wall / that wall / both)
TAG_ALL = "*"


def _same_tag_look(a: Dict[str, Any], b: Dict[str, Any], off: Tuple[float, float]) -> Optional[List[int]]:
    """b is a's question on another floor - the same tag, its box at a's shifted by off, and each wall offered on the
    same place, of the same thickness and length (to 0.1 ft): b's candidate for each of a's (in a's order), else None."""
    if a["tag"] != b["tag"] or len(a["candidates"]) != len(b["candidates"]) or a["track"] != b["track"] or a.get("tags_n") != b.get("tags_n"):
        return None
    if abs(a["at"][0] + off[0] - b["at"][0]) > SAME_PLACE_PT or abs(a["at"][1] + off[1] - b["at"][1]) > SAME_PLACE_PT:
        return None
    got: List[int] = []
    for c in a["candidates"]:
        m = [j for j, d in enumerate(b["candidates"]) if j not in got and abs(float(c["lf"]) - float(d["lf"])) <= 0.1
             and same_place({"axis": c["axis"], "thick_in": c["thick_in"], "rect": c["rect"]},
                            {"axis": d["axis"], "thick_in": d["thick_in"], "rect": d["rect"]}, off)]
        if len(m) != 1:
            return None
        got.append(m[0])
    return got


def _one_per_walls(one: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """TAGS OF ONE TYPE THAT REACH THE SAME WALLS ARE ONE QUESTION (2026-12-26): the walls offered and what an answer counts are
    the same for each of them, so nobody is asked twice. Every one of the tags is boxed in the picture."""
    by: Dict[Tuple, List[Dict[str, Any]]] = {}
    for u in one:
        by.setdefault((u["track"], u["tag"], str(u["pages"][0]["page_id"]), tuple(u["covers"])), []).append(u)
    out = []
    for us in by.values():
        u = us[0]
        if len(us) > 1:
            us = sorted(us, key=lambda x: x["key"])
            key = us[0]["key"] + "".join("&" + x["key"].rsplit(":", 1)[1] for x in us[1:])
            boxes = [x["tiles"][0]["box"] for x in us]
            around = lambda rc: [f(rc[i], *(b[i] for b in boxes)) for i, f in enumerate((min, min, max, max))]        # noqa: E731
            u = dict(us[0], id=question_id(us[0]["track"], key), key=key, tags_n=len(us), tags_at=[x for v in us for x in v["tags_at"]],
                     tag_places=[x for v in us for x in v["tag_places"]],
                     tiles=[dict(t, boxes=boxes, rect=around(t["rect"])) for t in us[0]["tiles"]],
                     geometry_hash=hashlib.sha1(repr([key, us[0]["covers"]]).encode()).hexdigest()[:16])
        out.append(u)
    return sorted(out, key=lambda u: (-u["lf"], u["key"]))


def tag_units(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One question per tag that names no wall and reaches at least one wall without a type. With two or more walls
    offered, "every one of them" (TAG_ALL) is an answer too. THE SAME LOOK ON OTHER FLOORS (the same tag at the same place,
    the same walls of the same sizes, the floors registered by their walls - floor_offset) is one question: an answer
    covers that wall on every one of those floors."""
    one = _one_per_walls(_tag_units_each(wall_rows))
    if len(one) < 2:
        return one
    walls_on: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") == "wall" and p.get("source") != "unlayered" and p.get("rect"):
            walls_on[str(r.get("page_id"))].append(p)
    offs: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
    used, out = set(), []
    for i, u in enumerate(one):
        if i in used:
            continue
        used.add(i)
        group = [(u, list(range(len(u["candidates"]))))]
        for j in range(i + 1, len(one)):
            v = one[j]
            if j in used or v["pages"][0]["page_id"] == u["pages"][0]["page_id"]:
                continue
            k = (str(u["pages"][0]["page_id"]), str(v["pages"][0]["page_id"]))
            if k not in offs:
                offs[k] = floor_offset(walls_on[k[0]], walls_on[k[1]])
            if offs[k] is None:
                continue
            m = _same_tag_look(u, v, offs[k])
            if m is not None:
                used.add(j)
                group.append((v, m))
        if len(group) == 1:
            out.append(u)
            continue
        cc = {c["sig"]: [g[0]["candidates"][g[1][n]]["sig"] for g in group] for n, c in enumerate(u["candidates"])}
        if TAG_ALL in u["choice_covers"]:
            cc[TAG_ALL] = sorted(x for v_ in cc.values() for x in v_)
        pages = [pg for g in group for pg in g[0]["pages"]]
        key = u["key"] + "".join(f"+{g[0]['pages'][0]['page_number']}" for g in group[1:])
        lf = round(sum(g[0]["lf"] for g in group), 2)
        tags_at = [x for g in group for x in g[0]["tags_at"]]
        spots = [x for g in group for x in g[0]["tag_places"]]
        covers = sorted({x for v_ in cc.values() for x in v_})
        out.append(dict(u, id=question_id(u["track"], key), key=key, pages=pages, lf=lf, covers=covers, choice_covers=cc, tags_at=tags_at, tag_places=spots,
                        floors_same=len(group),
                        geometry_hash=hashlib.sha1(repr([key, covers]).encode()).hexdigest()[:16]))
    out.sort(key=lambda u: (-u["lf"], u["key"]))
    return out


def _tag_units_each(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "unattached_tag" or not p.get("candidates") or p.get("source") == "unlayered":
            continue
        tr, tag = _track(r), str(p.get("tag"))
        at = p.get("at") or [0, 0]
        key = f"TAG:{tag}:{str(r.get('file_hash') or r.get('file_id'))[:12]}:{r.get('page_number')}:{at[0]:.0f},{at[1]:.0f}"
        cands = [dict(c, sig=_sig_of(r, c)) for c in p["candidates"]]
        box = p.get("box") or [at[0] - 10, at[1] - 10, at[0] + 10, at[1] + 10]
        tiles = []
        for i, c in enumerate(cands, 1):
            rc = c["rect"]
            tiles.append({"file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "page_number": r.get("page_number"),
                          "rect": [min(rc[0], box[0]), min(rc[1], box[1]), max(rc[2], box[2]), max(rc[3], box[3])],
                          "pieces": c.get("pieces") or [rc], "box": box,
                          "label": f"{r.get('sheet_number') or ''}: picture {i}"})
        opts = {c["sig"]: f"{_inches(c['thick_in'])}, {float(c['lf']):,.0f} ft" for c in cands}
        cc = {c["sig"]: [c["sig"]] for c in cands}
        if len(cands) > 1:
            opts[TAG_ALL] = "every wall shown" if len(cands) > 2 else "both walls"
            cc[TAG_ALL] = sorted(c["sig"] for c in cands)
        out.append({"id": question_id(tr, key), "kind": TAG_Q, "track": tr, "key": key, "tag": tag, "layer": "",
                    "options": opts, "choice_covers": cc,
                    "candidates": cands, "tiles": tiles, "at": at, "tags_at": [(str(r.get("page_id")), _at(p))],
                    "tag_places": [[str(r.get("page_number")), round(float(at[0]), 1), round(float(at[1]), 1)]],
                    "pages": [{"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "page_id": r.get("page_id"),
                               "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                               "page_number": r.get("page_number"), "paired_lf": max(float(c["lf"]) for c in cands)}],
                    "lf": round(max(float(c["lf"]) for c in cands), 2), "covers": sorted(c["sig"] for c in cands),
                    "geometry_hash": hashlib.sha1(repr([key, sorted(c["sig"] for c in cands)]).encode()).hexdigest()[:16]})
    out.sort(key=lambda u: (-u["lf"], u["key"]))
    return out


def _tag_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    st = thickness_state(u, answers)
    tag = u["tag"]
    sheet = str(u["pages"][0].get("sheet") or "")
    callout = []
    if st["disputed"]:
        callout.append("; ".join(st["sides"]) + ". These disagree, so the tag "
                       "names no wall until it is settled: look at every picture, then answer.")
    elif st["stale"] and st["said"]:
        callout.append(_stale_words(st))
    elif st["answer"] == YES and st["event"]:
        two = u["two_types"] if "two_types" in u else tag_disputes(answers)
        callout += [f"{'; '.join(x)[:1].upper()}{'; '.join(x)[1:]}. Tags of two types on one wall disagree, so that wall is counted as "
                    "no type until one of the answers is changed." for x in dict.fromkeys(
                        tuple(two[k]) for k in ((u["track"], x) for x in sorted(_named(st["event"]))) if k in two)]
    by = st["event"] if not st["stale"] else None
    cs = u["candidates"]
    one = len(cs) == 1
    n_tags = int(u.get("tags_n") or 1)
    it, boxed = ("it reaches", "the tag boxed") if n_tags == 1 else ("they reach", f"the {n_tags} tags boxed")
    sheets = list(dict.fromkeys(str(pg.get("sheet") or "") for pg in u["pages"]))
    many = len(sheets) > 1
    where = sheet + (f" (the same tag and walls on {', '.join(sheets[1:])})" if many else "")
    choices = [{"value": c["sig"], "text": (f"The wall in red{'' if one else f' in picture {i}'}: "
                                            f"{_inches(c['thick_in'])} thick, {float(c['lf']):,.0f} ft"
                                            + (f" on each of {len(sheets)} floors" if many else ""))}
               for i, c in enumerate(cs, 1)]
    if TAG_ALL in (u.get("options") or {}):
        choices.append({"value": TAG_ALL, "text": ("Both walls" if len(cs) == 2 else f"All {len(cs)} walls")
                        + f": {sum(float(c['lf']) for c in cs):,.0f} ft" + (" on each floor" if many else "")})
    return {"kind": TAG_Q, "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"tag {tag} on {sheet}", "layer": "", "track": u["track"], "tag": tag,
            "question": (f"Which wall does tag {tag} name? Its leader ends where walls meet on {where}." if n_tags == 1 else
                         f"Which wall do the {n_tags} tags {tag} name? Their leaders end where walls meet on {where}."),
            "where": where,
            "help": (("The tag's leader ends where walls meet, so the drawing does not say which wall it names. "
                      if n_tags == 1 else "Each tag's leader ends where the same walls meet, so the drawing does not say which wall they name. ")
                     + (f"The picture shows the wall {it} in red, {boxed}. " if one else
                        f"Each of the {len(cs)} pictures shows one wall {it} in red, {boxed}. ")
                     + ("Until it is answered none of them is counted as any type. " if not one else "")
                     + ("Pick the wall the tag names" if n_tags == 1 else "Pick the wall the tags name") + (", or both" if len(cs) == 2 else ", or all of them" if not one else "")
                     + ", or press None of these walls."
                     + (f" The same tag reaches the same walls on {', '.join(sheets[1:])}: your answer counts there too."
                        if many else "")),
            "finishes": ("Your pick counts that wall as type " + tag + ", as your answer, never as a tag on the drawing."),
            "plans": [{"sheet": sh, "lf": u["lf"]} for sh in sheets], "floors": sheets, "sheets": sheets, "lf": u["lf"],
            "choices": choices,
            "evidence": [], "prefill": cs[0]["sig"] if one else None,
            "buttons": dict(TAG_BUTTONS), "geometry_hash": u["geometry_hash"], "rev": rev_of(u, answers),
            "evidence_hash": evidence_hash(u, answers), "disputed": st["disputed"], "stale": st["stale"],
            "answer": None if (st["disputed"] or not by) else st["answer"],
            "choice": None if (st["disputed"] or not by) else st["choice"],
            "answered_by": str(by.get("answered_by_name") or "") if by and not st["disputed"] else "",
            "provenance": provenance(by) if by and not st["disputed"] else "",
            **({"callout": " ".join(callout)} if callout else {})}


# ── A WALL BETWEEN TWO TAGS OF DIFFERENT TYPES (ruled 2026-12-23) ───────────────────────────────────────────────────
#
# One wall broken by its own openings shares the tag of any of its pieces (lib.plan_walls.join_runs); a piece between
# two pieces tagged differently, with no single joint to cut at, is never given either: it is asked which it is.

BETWEEN_Q = "wall_between_types"
BETWEEN_BUTTONS = {YES: "", NO: "Neither of these", NOT_SURE: "Not sure"}


def between_units(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The walls between two tags of different types. WALLS OF ONE LOOK ARE ONE QUESTION (2026-12-24), as the walls no tag
    reaches are: between the same types, filled alike and drawn within ALIKE_IN of one thickness, each in its own picture.
    The answer is for all of them, resolved wall by wall."""
    from lib.plan_wall_legend import ALIKE_IN
    groups: List[List[Dict[str, Any]]] = []
    for u in sorted(_between_each(wall_rows), key=lambda u: (u["thickness_in"] or 0, u["key"])):
        g = next((g for g in groups if g[0]["track"] == u["track"] and g[0]["fill"] == u["fill"]
                  and g[0]["options"] == u["options"] and g[0]["between"] == u["between"]
                  and abs(float(g[0]["thickness_in"] or 0) - float(u["thickness_in"] or 0)) <= ALIKE_IN), None)
        g.append(u) if g else groups.append([u])
    out = []
    for g in groups:
        n = sum(int(u.get("walls") or 1) for u in g)
        if n == 1:
            out.append(g[0])
            continue
        g.sort(key=lambda u: (-u["lf"], u["key"]))
        a, covers = g[0], sorted(x for u in g for x in u["covers"])
        key = f"BETWEEN:{'/'.join(sorted(a['between']))}:{min(float(u['thickness_in'] or 0) for u in g):g}" + (f":{a['fill']}" if a["fill"] else "")
        pages: Dict[str, Dict[str, Any]] = {}
        for pg in (pg for u in g for pg in u["pages"]):
            old = pages.setdefault(str(pg.get("page_id") or (pg.get("file_id"), pg.get("page_number"))), dict(pg, paired_lf=0.0))
            old["paired_lf"] = round(old["paired_lf"] + float(pg["paired_lf"] or 0), 2)
        tiles = [dict(t, label=f"{t['label']}: picture {i}") for i, t in enumerate((t for u in g for t in u["tiles"]), 1)]
        out.append(dict(a, id=question_id(a["track"], key), key=key, tiles=tiles, pages=list(pages.values()), walls=n,
                        tagged=[x for u in g for x in u.get("tagged") or ()], own=sorted(x for u in g for x in u.get("own") or ()),
                        openings=all(u["openings"] for u in g), lf=round(sum(u["lf"] for u in g), 2), covers=covers,
                        geometry_hash=hashlib.sha1(repr([key, covers]).encode()).hexdigest()[:16]))
    out.sort(key=lambda u: (-u["lf"], u["key"]))
    return out


def _between_options(p: Dict[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """({type: what the legend says it is}, [the types not offered, in words]) for a wall between two tags. A type the legend
    draws in another thickness than this wall (AGREE_IN) is not offered (2026-12-24): a 10 inch wall is no 6 1/8 inch type."""
    from lib.plan_wall_legend import AGREE_IN
    said, off, t = {}, [], p.get("thick_in")
    for x in map(str, p.get("between_types") or []):
        e = (p.get("type_legends") or {}).get(x) or {}
        th = e.get("thick_in")
        if th is not None and t is not None and abs(float(th) - float(t)) > AGREE_IN:
            off.append(f"type {x} is not offered: the legend gives it as {_inches(th)}")
            continue
        said[x] = f"type {x}" + (": " + ", ".join(z for z in (str(e.get("title") or "").strip(), _inches(th) if th is not None else
                                                              "thickness not given") if z) if e else "")
    return said, off


def tagged_in_line(wall_rows: Sequence[Dict[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
    """{id(a wall between two tags): the walls that ONE WALL IS ASKED ABOUT ONCE with (2026-12-25)}: a wall that goes on from its end
    between the same two faces, tagged one of its two types, which the legend draws in another thickness. It was asked by itself
    "is it that type?", the one answer that is not true."""
    far = 1.0
    off = [r for r in wall_rows if (r.get("payload") or {}).get("legend_mismatch") and (r["payload"].get("rect"))
           and r["payload"].get("source") != "unlayered" and r.get("status") == "typed"]
    out: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    taken = set()
    for r in wall_rows if off else ():
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or r.get("status") != "ambiguous" or len(p.get("between_types") or []) < 2 \
                or p.get("source") == "unlayered" or not p.get("rect"):
            continue
        opts, _off = _between_options(p)
        i, j = (1, 0) if p.get("axis") == "h" else (0, 1)
        a = p["rect"]
        for m in off:
            q = m["payload"]
            b, t = q["rect"], str(q.get("wall_type"))
            if id(m) in taken or not opts or t in opts or t not in map(str, p["between_types"]) or q.get("axis") != p.get("axis") \
                    or _track(m) != _track(r) or str(m.get("page_id")) != str(r.get("page_id")) \
                    or abs(a[i] - b[i]) > far or abs(a[i + 2] - b[i + 2]) > far or min(abs(a[j + 2] - b[j]), abs(b[j + 2] - a[j])) > far:
                continue
            taken.add(id(m))
            out[id(r)].append(m)
    return dict(out)


def _between_each(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    lined = tagged_in_line(wall_rows)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or r.get("status") != "ambiguous" or len(p.get("between_types") or []) < 2 \
                or p.get("source") == "unlayered" or not p.get("rect"):
            continue
        tr, sig = _track(r), wall_sig(r)
        key = f"BETWEEN:{sig}"
        opts, off = _between_options(p)
        if not opts:
            continue
        more = lined.get(id(r)) or []
        tiles = [{"file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "page_number": r.get("page_number"),
                  "rect": q["rect"], "pieces": q.get("pieces") or [q["rect"]], "label": str(r.get("sheet_number") or "")}
                 for q in [p] + [m["payload"] for m in more]]
        lf = float(p.get("lf") or 0) + sum(float(m["payload"].get("lf") or 0) for m in more)
        out.append({"id": question_id(tr, key), "kind": BETWEEN_Q, "track": tr, "key": key, "tag": "", "layer": "",
                    "options": opts, "off": off, "between": [str(t) for t in p["between_types"]], "tiles": tiles,
                    "openings": bool(p.get("between_openings")),
                    "pages": [{"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "page_id": r.get("page_id"),
                               "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                               "page_number": r.get("page_number"), "paired_lf": lf}],
                    **({"walls": 1 + len(more), "own": sorted(wall_sig(m) for m in more), "tagged": [
                        (str(m["payload"]["wall_type"]), float(m["payload"].get("lf") or 0), (m["payload"].get("legend") or {}).get("thick_in"))
                        for m in more]} if more else {}),
                    "thickness_in": p.get("thick_in"), "fill": str(p.get("fill") or ""),
                    "lf": round(lf, 2), "covers": [sig] + [wall_sig(m) for m in more],
                    "geometry_hash": hashlib.sha1(repr([key, sorted(p["between_types"])]).encode()).hexdigest()[:16]})
    out.sort(key=lambda u: (-u["lf"], u["key"]))
    return out


def _between_standing(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(track, wall place): what stands} for every wall a question about walls between two tags showed; a tagged piece's own
    answer (_said_of_tagged) is in it."""
    shown = {str(s) for a in (answers or {}).values() if a.get("kind") == BETWEEN_Q for e in events_of(a) for s in e.get("covers") or ()}
    all_ = dict(answers or {}, **{f"own:{i}": e for i, e in enumerate(_said_of_tagged(answers, shown))}) if shown else {}
    return {(str(a.get("track")), sig): st for a, sig, st in wall_says(_one_list(all_, BETWEEN_Q, lambda a: str(a.get("track"))), BETWEEN_Q)}


def between_says(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], Tuple[str, str]]:
    """{(track, wall place): (the type picked, who)} for every standing pick of a wall between two tags."""
    return {k: (str(st["choice"]), st["who"]) for k, st in _between_standing(answers).items()
            if not st["disputed"] and st["answer"] == YES and st["choice"]}


def between_disputes(answers: Dict[str, Dict[str, Any]]) -> Dict[Tuple[str, str], List[str]]:
    """{(track, wall place): the answers that disagree, in words}."""
    return {k: st["sides"] for k, st in _between_standing(answers).items() if st["disputed"]}


#: which stored answers of another question are about a question's own walls, per kind of question
_KIN = {BETWEEN_Q: _same_between, MISMATCH_Q: _same_mismatch, TAG_Q: _same_tag}


def _between_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    st = thickness_state(u, answers)
    sheets = list(dict.fromkeys(str(pg.get("sheet") or "") for pg in u["pages"]))
    sheet, tags, n = ", ".join(sheets), list(u["between"]), int(u.get("walls") or 1)
    drawn = f" {'It is' if n == 1 else 'They are'} drawn {_inches(u['thickness_in'])} thick." if u.get("thickness_in") else ""
    drawn += "".join(f" {x[:1].upper()}{x[1:]}." for x in u.get("off") or ())
    own = u.get("tagged") or []
    drawn += (f" {sum(x[1] for x in own):,.0f} ft of them carry tag " + " and ".join(
        t + (f", which the legend gives as {_inches(th)}" if th is not None else "") for t, th in sorted({(x[0], x[2]) for x in own}, key=str))
              + ": the tag and the drawing do not agree there, so they are asked with the wall they are a part of.") if own else ""
    callout = []
    if st["disputed"]:
        callout.append("; ".join(st["sides"]) + ". These disagree, so the wall is counted as no type until it is "
                       "settled: look at the picture, then answer.")
    elif st["stale"] and st["said"]:
        callout.append(_stale_words(st))
    by = st["event"] if not st["stale"] else None
    return {"kind": BETWEEN_Q, "id": u["id"], "group_id": "layers", "spot_id": u["id"], "number": number, "of": of,
            "title": f"a wall on {sheet}" if n == 1 else f"{n} walls on {sheet}", "layer": "", "track": u["track"], "tag": "",
            "question": (f"The wall in red on {sheet} lies between walls tagged {' and '.join(tags)}"
                         + (", past doors or windows" if u.get("openings") else "") + ". What type is it?" if n == 1 else
                         (f"{n} walls on {sheet} are in one line with walls tagged {' and '.join(tags)}: {u['lf']:,.0f} ft. " if own else
                          f"{n} walls on {sheet} each lie between walls tagged {' and '.join(tags)}: {u['lf']:,.0f} ft. ") +
                         "What type are they?"),
            "where": sheet,
            "help": (("The wall in red is one line with the walls on either side of it"
                      + (", broken only by doors or windows, " if u.get("openings") else ", ") + f"and those walls are tagged {' and '.join(tags)}. The drawing does not say which one this part is. "
                      "Pick its type, or press Neither of these.") if n == 1 else
                     f"Each picture shows one of these walls in red. It is one line with the walls on either side of it, and those "
                     f"are tagged {' and '.join(tags)}. " + ("" if own else "The drawing does not say which type the red part is. ") + "Look at every picture. "
                     "Your answer is for all of them. If they are not all one type, press Neither, or not all one type.") + drawn,
            "finishes": f"Your pick counts these {u['lf']:,.0f} ft as the type you pick, as your answer, never as a tag.",
            "plans": [{"sheet": pg.get("sheet"), "lf": pg.get("paired_lf")} for pg in u["pages"]], "floors": sheets, "sheets": sheets, "lf": u["lf"],
            "choices": [{"value": t, "text": x[:1].upper() + x[1:] if n == 1 else f"All of them are {x}"} for t, x in u["options"].items()], "evidence": [], "prefill": None,
            "buttons": dict(BETWEEN_BUTTONS, **({NO: "Neither, or not all one type"} if n > 1 else {})), "geometry_hash": u["geometry_hash"], "rev": rev_of(u, answers),
            "evidence_hash": evidence_hash(u, answers), "disputed": st["disputed"], "stale": st["stale"],
            "answer": None if (st["disputed"] or not by) else st["answer"],
            "choice": None if (st["disputed"] or not by) else st["choice"],
            "answered_by": str(by.get("answered_by_name") or "") if by and not st["disputed"] else "",
            "provenance": provenance(by) if by and not st["disputed"] else "",
            **({"callout": " ".join(callout)} if callout else {})}


__all__ = ["MISMATCH_Q", "mismatch_says", "standing", "events_of", "state_of", "legend_state", "is_answered", "BETWEEN_Q", "between_units", "between_says", "TAG_Q", "TAG_ALL", "tag_units", "tag_says", "tag_disputes", "tag_answers_now", "MAX_PER_SET", "asked", "Asked", "NOT_ASKED_WHY", "feet", "unit_words", "not_asked_ids", "THICK", "thickness_units", "floor_offset", "same_place", "thickness_key", "wall_sig", "thickness_state", "thickness_says",
           "COLLECTION", "KIND", "YES", "NO", "NOT_SURE", "ANSWERS", "BUTTONS", "question_id", "answer_doc_id", "units",
           "state", "rev_of", "evidence_hash", "by_track", "lookup", "floor_hold", "person_question", "make_answer",
           "render_crop", "crop_targets", "layer_key", "legend_units", "layer_units", "mismatch_key"]
