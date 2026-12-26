"""WHAT TYPE IS THIS WALL? ONE PLACE SAYS IT (2026-12-24).

A wall's stated type is worked out here and nowhere else, from three things: the stored row (what the drawing's tag says),
the questions the set still leaves open (two sheets that define a tag differently, a wall drawn off its legend's
thickness, a tag whose leader ends where walls meet) and the answers people gave. The takeoff and its exports
(lib.plan_takeoff_trades.wall_lines), the 3D model (lib.plan_model3d.build_track) and any screen that names a wall's
type read it: none of them reads `wall_type` off the row by itself. While a question is open no screen states the type:
every one says "tagged X, being asked".

Read(wall_rows, layer_answers).of(row) -> Said:
  status     the status that stands: typed / untyped / ambiguous / ... (an answer may type a wall, or untype it)
  type       the type stated, or the tag that is waiting
  why        "" when the wall is counted as it stands; else why it is counted as no type, in one sentence
  held       {"key", "say", "open"}: why the feet are held back, in the few words a contractor reads (`say`), one `key` per
             reason, `open`: a question about it is asked and not answered; None when nothing is held
  by_answer  whose answer typed it (never said to be a tag)
  note       what the legend leaves open beside a type that counts
  two_materials  the sheets that name two materials for the tag, while nobody answered: no trade's figure
  legend     the legend entry that stands for the type (the one a person chose when two sheets differ), or None
Pure: no database, no network."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, NamedTuple, Optional, Sequence, Tuple


class Said(NamedTuple):
    status: str
    type: Optional[str]
    why: str = ""
    held: Optional[Dict[str, Any]] = None
    by_answer: str = ""
    note: str = ""
    two_materials: str = ""
    legend: Optional[Dict[str, Any]] = None
    who: str = ""            # the person whose answer gave this wall its type
    less: Tuple[float, float] = (0.0, 0.0)       # feet (and feet of openings) of it that are counted with the wall beside it
    less_why: str = ""       # why, in a sentence, and in a few words
    less_say: str = ""


def _track(r: Dict[str, Any]) -> str:
    p = r.get("payload") or {}
    return str(p.get("track") or p.get("drawing_track") or "filed")


#: what a wall keeps of its type's legend entry
LEGEND_KEYS = ("sheet", "page", "title", "thick_in", "thick_from", "full_height", "rating", "materials", "boards", "variant_why")


def _entries(r: Dict[str, Any]):
    """Every (tag, its legend entry) a stored row holds."""
    p = r.get("payload") or {}
    if p.get("kind") == "wall" and p.get("legend") and p.get("wall_type"):
        yield str(p["wall_type"]), p["legend"]
    if p.get("kind") == "unattached_tag" and p.get("legend"):
        yield str(p.get("tag")), p["legend"]
    for o in p.get("thickness_options") or []:
        if o.get("legend"):
            yield str(o["tag"]), o["legend"]
    for t, e in (p.get("type_legends") or {}).items():
        yield str(t), e


class Read:
    def __init__(self, wall_rows: Sequence[Dict[str, Any]], layer_answers: Optional[Dict[str, Dict[str, Any]]] = None):
        from lib import plan_layer_questions as lq
        self.lq = lq
        a = layer_answers or {}
        # THE QUESTIONS ON THE SCREEN (2026-12-24): what waits, what is answered and what is not asked is read from that list
        self.asked = lq.Asked(wall_rows, a)
        # an answer about one tag or one wall stands only while its question is still raised: it can always be changed
        live = self.asked.ids | self.asked.left_out | self.asked.gone
        # (a wall between two tags is in a question whose id changes with its walls: raised while any of them is asked about)
        # (an answer about a tag: while that very tag is on the drawing, for the walls its question shows - tag_answers_now)
        a = {q: d for q, d in lq.tag_answers_now(a, self.asked.tag_units).items() if d.get("kind") != lq.BETWEEN_Q
             or lq.question_id(d.get("track"), d.get("key")) in live
             or any(self.asked.of_wall(str(d.get("track")), str(s)) for s in d.get("covers") or ())}
        self.legend_answers = {(str(d.get("track")), str(d.get("key"))): d for d in a.values()
                               if str(d.get("key") or "").startswith(("CONFLICT:", "STUD:"))}
        self.thick_says = lq.thickness_says(a)
        self.thick_was = {(tr, sig): v for (tr, _k, sig), v in self.thick_says.items()}
        self.mismatch_says = lq.mismatch_says(a)
        self.tag_picks = lq.tag_says(a)
        self.tag_disputes = lq.tag_disputes(a)
        self.between_picks = lq.between_says(a)
        self.between_disputes = lq.between_disputes(a)
        # EIGHT QUESTIONS AT MOST PER SET (2026-12-23): what is not asked is named "type not known", never waited on
        self.left_out = self.asked.left_out
        # A TYPE'S LEGEND ENTRY BY ITS TAG (2026-12-24), whatever decided the type: the one for the wall's own plan (a legend
        # may be limited to some floors), else the set's when every plan has the same
        self.by_tag: Dict[Tuple[str, ...], Dict[str, Any]] = {}
        for r in wall_rows:
            p = r.get("payload") or {}
            for tag, e in _entries(r):
                for k in ((_track(r), tag, str(r.get("page_id"))), (_track(r), tag)):
                    old = self.by_tag.setdefault(k, e)
                    if (old.get("sheet"), old.get("page")) != (e.get("sheet"), e.get("page")):
                        self.by_tag[k] = {}
        # what the set's legend leaves to ask, per (track, tag)
        self.open: Dict[Tuple[str, str], set] = defaultdict(set)
        self.places: Dict[Tuple[str, str], list] = {}
        # A TYPE WHOSE SHEETS NAME TWO MATERIALS (ruled 2026-12-23): (track, tag) -> what each sheet calls it
        self.two: Dict[Tuple[str, str], str] = {}
        for r in wall_rows:
            p = r.get("payload") or {}
            if p.get("kind") != "legend_issue":
                continue
            k = (str(p.get("track") or "filed"), str(p.get("tag")))
            self.open[k].add(str(p.get("issue")))
            if p.get("issue") == "stud_width":
                self.places[(*k, "STUD")] = list(p.get("places") or [])
            if p.get("issue") == "legend_conflict":
                self.places[k] = list(p.get("places") or [])
                if p.get("material_differs"):
                    self.two[k] = "; ".join(f"{x.get('sheet')} calls it \"{x.get('title')}\"" for x in p.get("places") or [])
        self.roof = lq.roof_edges(wall_rows)           # (no type is offered for a roof's outline, nor kept from an earlier answer)
        self._once: Dict[Tuple[str, str], Any] = {}
        self._count_once(wall_rows)

    def _count_once(self, wall_rows: Sequence[Dict[str, Any]]) -> None:
        """A STRETCH OF WALL IS COUNTED ONCE (2026-12-26, lib.plan_wall_once), whatever was answered and when: the walls the
        drawing types first, then those a person's answer types, the longest first. Two answers that give one stretch two types
        disagree: neither is counted until one of them is changed."""
        from lib.plan_wall_once import Stretches, wall_lf
        st = Stretches(wall_rows)
        if not st:
            return
        said = {k: self._of(st.row[k]) for k in st.at}
        counts = [k for k, s in said.items() if s.status == "typed" and s.type and not s.why]
        mine = sorted((k for k in counts if said[k].who), key=lambda k: (-wall_lf(st.row[k]), self.lq.wall_sig(st.row[k])))
        owners = [k for k in counts if not said[k].who]
        drawn = set(owners)
        sig = lambda k: (_track(st.row[k]), self.lq.wall_sig(st.row[k]))                                    # noqa: E731
        for k in mine:
            for o in mine:
                if o != k and said[o].type != said[k].type and (t := st.taken(st.row[k], [o])) and t.lf >= 1.0 \
                        and not (st.taken(st.row[k], drawn) or t._replace(whole=False)).whole:
                    self._once[sig(k)] = ("two", t, said[o])
        for k in mine:
            if sig(k) in self._once:
                continue
            t = st.taken(st.row[k], owners)
            if t:
                self._once[sig(k)] = ("counted", t, said[id(t.by)])
            if not t or not t.whole:
                owners.append(k)
        for k, s in said.items():
            if k not in counts and (t := st.taken(st.row[k], owners)):
                self._once[sig(k)] = ("counted", t, said[id(t.by)])

    def of(self, r: Dict[str, Any]) -> Said:
        """What the wall is, and how much of it is another wall's stretch (`less`: feet, feet of openings)."""
        s = self._of(r)
        if (r.get("payload") or {}).get("source") == "unlayered" or not (self._once or self.asked.taken):
            return s
        k = (_track(r), self.lq.wall_sig(r))
        got = self._once.get(k)
        if got is None:
            t = self.asked.taken.get(k)
            if t is None or not t[0].whole or s.status == "typed" and not s.why:
                return s
            got = ("asked" if t[1] else "counted", t[0], None)
        how, t, other = got
        p = t.by.get("payload") or {}
        mine = f"{s.who or 'a person'} said it is type {s.type}. " if s.who and s.type else ""
        if how == "two":
            a, b = (f"{x.who or 'a person'} said type {x.type}" for x in (s, other))
            return s._replace(why=f"it is drawn against another wall, one wall's layers or two walls, and two answers give the one stretch two types: "
                              f"{a} of this one and {b} of the other. It is counted as neither until one of the answers is changed",
                              held={"key": "answers", "say": f"two answers disagree (type {s.type} or type {other.type}) about one stretch", "open": True})
        name = f"type {other.type}" if other is not None and other.type else f"tagged {p['wall_type']}" if p.get("wall_type") else ""
        there = "in the question about that wall" if how == "asked" else f"counted {'as ' + name if name else 'already'}"
        if t.one:
            why = f"{mine}It is a layer of the wall beside it, {there}: the stretch is counted once, there"
            say = "a layer of a wall that is counted once"
        else:
            why = (f"{mine}It is drawn against a wall {there}: its layers, or two walls side by side, the drawing does not say which. "
                   "The stretch is counted once, there")
            say = "drawn against a wall that is " + ("asked about" if how == "asked" else "counted") + ": one wall's layers or two walls, the drawing does not say"
        if t.whole:
            return s._replace(why=why, held={"key": "once", "say": say, "open": how == "asked"})
        return s._replace(less=(t.lf, t.open_lf), less_why=why, less_say=say)

    def entry(self, track: str, tag: Any, page_id: Any) -> Optional[Dict[str, Any]]:
        """The set's legend entry of a tag, for a plan (LEGEND keys of lib.plan_wall_legend), or None."""
        return self.by_tag.get((track, str(tag), str(page_id))) or self.by_tag.get((track, str(tag))) or None

    def _tagged_otherwise(self, r: Dict[str, Any], p: Dict[str, Any], track: str) -> Said:
        """A PAINTED WALL WHOSE TAG THE LEGEND DRAWS OTHERWISE (2026-12-24): "tagged X, drawn N", held out of every total, as on
        a layered set; a tag of another kind of wall is the architect's to settle and is not asked."""
        lq, tm, c = self.lq, self.lq.asks_type(p), p["tag_conflict"]
        said = str(p.get("type_note") or "") or f"tagged {c['tag']}, drawn {float(c.get('measured_in') or 0):g} inches thick: type not chosen"
        if not tm:
            return Said("untyped", None, said, {"key": "mismatch", "say": "the legend draws that tag otherwise: ask the architect",
                                                "open": False, "tag": c["tag"]})
        key = lq.mismatch_key(p)
        a = self.mismatch_says.get((track, str(tm["tag"]), lq.wall_sig(r))) or ("", "")
        if a[0] == "yes":
            return Said("typed", str(tm["tag"]), who=a[1] or "a person", by_answer=f"typed {tm['tag']} by {a[1] or 'a person'}'s answer: tagged so and drawn "
                        f"{float(tm['drawn_in']):g} inches thick, the legend gives {float(tm['legend']['thick_in']):g}", legend=tm["legend"])
        if a[0] == "no":
            return Said("untyped", None, "", None, f"tagged {tm['tag']}, which a person said it is not (drawn {float(tm['drawn_in']):g} "
                        f"inches thick, the legend gives {float(tm['legend']['thick_in']):g})")
        qid = lq.question_id(track, key)
        not_asked = qid in self.left_out
        return Said("untyped", None, said + (f" ({self.asked.why_not(qid)})" if not_asked
                                             else ", not counted until a person answers"),
                    {"key": "mismatch", "say": "drawn thickness differs from the legend", "open": not not_asked, "tag": str(tm["tag"])})

    def _of(self, r: Dict[str, Any]) -> Said:
        from lib.plan_wall_legend import _fi
        lq = self.lq
        p, track = r.get("payload") or {}, _track(r)
        wt, status = p.get("wall_type"), str(r.get("status") or "")
        why = by = note = two = who = ""
        held: Optional[Dict[str, Any]] = None
        legend, stored = p.get("legend"), wt
        if p.get("source") == "unlayered" and p.get("tag_conflict") and p.get("kind") == "wall" and status == "untyped":
            return self._tagged_otherwise(r, p, track)
        if p.get("gate") and p.get("kind") == "wall" and status == "typed":
            # THE LAST GATE (lib.plan_wall_gate, 2026-12-24): the tags that reach this wall do not agree on what it is
            g = p["gate"]
            return Said("typed", str(wt), g["why"], {"key": g["key"], "say": g["say"], "open": False}, legend=legend)
        if p.get("source") == "unlayered" or p.get("kind") != "wall":
            return Said(status, wt, legend=legend, note=str(p.get("gate_note") or ""))
        sig = lq.wall_sig(r)
        pick = self.tag_picks.get((track, sig)) if status in ("untyped", "ambiguous") else None
        bp = self.between_picks.get((track, sig)) if status == "ambiguous" else None
        if bp and pick and bp[0] != pick[0]:
            # a wall between two types that a loose tag's leader also reaches: two answers that disagree type nothing
            why = (f"two answers disagree: {bp[1] or 'a person'} said this wall is type {bp[0]}, {pick[1] or 'a person'} "
                   f"said tag {pick[0]} names it - not counted as any type until it is settled")
            held = {"key": "answers", "say": f"two answers disagree (type {bp[0]} or type {pick[0]})", "open": True}
        elif status in ("untyped", "ambiguous") and (track, sig) in self.tag_disputes:
            # tags of two types, each said to name this wall: two types on the same feet type nothing
            sides = "; ".join(self.tag_disputes[(track, sig)])
            why = f"two answers disagree ({sides}): not counted as any type until it is settled"
            held = {"key": "answers", "say": f"two answers disagree ({sides})", "open": True}
        elif bp:
            wt, status, who = bp[0], "typed", bp[1] or "a person"
            by = (f"typed {bp[0]} by {bp[1] or 'a person'}'s answer: a wall between walls tagged "
                  f"{' and '.join(p.get('between_types') or [])}, not tagged on the drawing")
        elif pick:
            # the person's pick for this very wall comes before the answer for every wall of its thickness
            wt, status, who = pick[0], "typed", pick[1] or "a person"
            by = (f"typed {pick[0]} by {pick[1] or 'a person'}'s answer to which wall tag {pick[0]} names "
                  f"(its leader ends where walls meet): not tagged on the drawing")
        elif status == "untyped" and (track, sig) in self.roof:
            note = self.roof[(track, sig)]
        elif status == "untyped" and p.get("thickness_options") and not p.get("struct_mark"):
            hit = self.thick_says.get((track, lq.thickness_key(p), sig))
            if hit:
                wt, status, who = hit[0], "typed", hit[1] or "a person"
                drawn = p.get("drawn_in") if p.get("drawn_in") is not None else p["thickness_options"][0]["thick_in"]
                by = (f"{lq._inches(drawn)} walls with no tag, typed {hit[0]} by {hit[1] or 'a person'}'s answer: not tagged on "
                      f"the drawing")
        if status == "untyped" and (not p.get("thickness_options") or (track, sig) in self.roof) and (track, sig) in self.thick_was:
            t_, who_ = self.thick_was[(track, sig)]
            note = (f"{who_ or 'a person'} picked type {t_} for it, which no longer counts: " +
                    str(self.roof.get((track, sig)) or p.get("options_why") or p.get("why") or "it is in no question now"))
        # A TAGGED PIECE ASKED WITH THE WALL IT IS A PART OF (lib.plan_layer_questions.tagged_in_line)
        off = p.get("legend") if p.get("legend_mismatch") and status == "typed" else None
        lined = bool(off) and lq.question_id(track, lq.mismatch_key(p)) not in (self.asked.ids | self.asked.left_out) \
            and self.asked.of_wall(track, sig)
        lp = self.between_picks.get((track, sig)) if lined else None
        lp = None if lp and lp[0] == str(wt) else lp            # (said to be what its tag says: that answer counts below)
        if lined and (track, sig) in self.between_disputes:
            sides = "; ".join(self.between_disputes[(track, sig)])
            return Said(status, str(wt), f"tagged {wt}, and two answers about it disagree ({sides}): not counted as any type until it "
                        "is settled", {"key": "answers", "say": f"two answers disagree ({sides})", "open": True}, legend=legend)
        if lp:
            by = (f"typed {lp[0]} by {lp[1] or 'a person'}'s answer for the wall it is a part of: tagged {wt}, which the legend draws "
                  f"{_fi(float(off.get('thick_in') or 0))} thick, and drawn {_fi(float(p.get('thick_in') or 0))}")
            wt, who = lp[0], lp[1] or "a person"
        if status == "typed" and wt:
            wt = str(wt)
            k = (track, wt)
            if not legend or wt != str(stored or ""):
                legend = self.entry(track, wt, r.get("page_id"))
            issues = self.open.get(k) or set()
            if "legend_conflict" in issues:
                a = lq.legend_state(f"CONFLICT:{wt}", self.legend_answers.get((track, f"CONFLICT:{wt}")), self.places.get(k) or [])
                not_asked = lq.question_id(track, f"CONFLICT:{wt}") in self.left_out
                if a["entry"] is not None:
                    note = f"wall type {wt} as a person chose between the two sheets that define it"
                    legend = a["entry"]
                else:
                    two = self.two.get(k) or ""
                    why = f"two sheets of the set define wall type {wt} differently: " + (
                        f"type not known ({self.asked.why_not(lq.question_id(track, f'CONFLICT:{wt}'))})"
                        if not_asked else "not counted as any type until a person answers which one is right")
                    held = {"key": "conflict", "say": "two sheets define this type differently", "open": not not_asked}
            stud = lq.legend_state(f"STUD:{wt}", self.legend_answers.get((track, f"STUD:{wt}")), self.places.get((track, wt, "STUD")) or [])
            if "stud_width" in issues and not (stud["entry"] is not None and stud["answer"] == "yes"):
                q_ = self.asked.of(lq.question_id(track, f"STUD:{wt}"))
                note = (note + "; " if note else "") + (
                    f"the legend gives wall type {wt}'s stud no width ("
                    + ("asked" if q_ == "open" else "a person said it is not the one its entry prints elsewhere: ask the architect"
                       if q_ == "answered" else "not asked" if q_ else "ask the architect") + ")")
            if "note_vs_section" in issues:
                note = (note + "; " if note else "") + (f"the legend's note and its drawing of wall type {wt} differ, so its thickness "
                                                        "is not known: ask the architect")
            if (legend or {}).get("variant_why"):
                note = (note + "; " if note else "") + str(legend["variant_why"])
            if p.get("built_up") and not why:
                b_ = p["built_up"]
                note = (note + "; " if note else "") + (
                    f"drawn {_fi(b_['drawn_in'])} between its two face lines and {_fi(b_['with_in'])} more to the line outside them: "
                    f"{_fi(b_['total_in'])}, as the legend")
            if p.get("legend_mismatch") and not why and not lp:
                lg = p.get("legend") or {}
                key = lq.mismatch_key(p)
                a, *by_whom = self.mismatch_says.get((track, wt, sig)) or ("",)
                if a == "yes":
                    who = who or next(iter(by_whom), "") or "a person"
                if a == "no":
                    # its drawing carries the tag all the same: named so, never "no tag reaches it"
                    status, by = "untyped", (f"tagged {wt}, which a person said it is not (drawn "
                                             f"{_fi(float(p.get('thick_in') or 0))} thick, the legend gives "
                                             f"{_fi(float(lg.get('thick_in') or 0))})")
                elif a != "yes" and lined == "answered":
                    # (the answer for the wall it is a part of picked no type: nobody said what the tagged piece is)
                    why = (f"tagged {wt}, drawn {_fi(float(p.get('thick_in') or 0))} thick; the legend on {lg.get('sheet')} gives {wt} as "
                           f"{_fi(float(lg.get('thick_in') or 0))}, and a person said the walls in its line are none of the types "
                           "offered, or not all one type: type not known")
                    held = {"key": "mismatch", "say": "drawn thickness differs from the legend, and a person picked no type for its line",
                            "open": False, "q": "answered"}
                elif a != "yes":
                    not_asked = lined == "not asked" if lined else lq.question_id(track, key) in self.left_out
                    no_q = self.asked.why_not_wall(track, sig) if lined else self.asked.why_not(lq.question_id(track, key))
                    why = (f"tagged {wt}, drawn {_fi(float(p.get('thick_in') or 0))} thick between its two face lines; the legend on {lg.get('sheet')} "
                           f"gives {wt} as {_fi(float(lg.get('thick_in') or 0))}: "
                           + (f"type not known ({no_q})" if not_asked else f"not counted as {wt} until a person answers"))
                    held = {"key": "mismatch", "say": "drawn thickness differs from the legend", "open": not not_asked}
        return Said(status, wt, why, held, by, note, two, legend, who if status == "typed" else "")


__all__ = ["Read", "Said", "LEGEND_KEYS"]
