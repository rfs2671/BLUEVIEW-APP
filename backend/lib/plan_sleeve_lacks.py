"""WHAT A FLOOR'S SLEEVE DRAWING LACKS: the one place that says it. The floor list, the line over the plan, the red lines on the sheet and in the CAD file, the workbook
and the 3D all read what `mark` writes:

    doc["lacks"]      [{"services": ["sanitary", ..], "trade", "what", "sure", "short", "text"}], every one of them, in the order of TRADES
    doc["lacks_set"]  the same for what no floor of the set has: said once for the set

`what`: "no_plan" no plan of it was found for this floor; "not_used" there is one, and it could not be used; "failed" the app broke on it; "below" the floor under this one
lacks it, and a pipe that only that plan shows coming up is missing here; "no_pipe" its plans draw none of a service that a floor below and a floor above both have.

HOW IT IS KNOWN. From the floor's own sheets against what the set has on its other floors. The plumbing plans of a set are of one kind (one plan shows every pipe) or of
several (water and gas on one, sanitary and storm on another). The title says which; where no title names a service and two series of sheets run side by side floor after
floor, the series does, with the pipes they draw. A kind that most of the other floors have and this one has not is missing. What a plan draws it has, whatever its title
says; and a service that runs on below and above a floor whose own plans draw nothing of it is asked about there, whatever the sheets are called. `sure` is False where a floor may well have
none (a roof, a bulkhead, a cellar, a mezzanine): there it is a question to check, and no error."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set

PLUMBING, MECHANICAL, SPRINKLER = "plumbing", "mechanical", "sprinkler"
SERVICES = ("water", "sanitary", "vent", "storm", "gas")
_GROUP = {"cold water": "water", "hot water": "water", "hot water return": "water", "sanitary": "sanitary", "vent": "vent", "storm": "storm", "gas": "gas"}
_TITLE = (("water", r"\bWATER\b(?! CLOSET)|\b[CH]\.?W\.?\b"), ("sanitary", r"\bSANITARY\b|\bWASTE\b|\bSOIL\b|\bSEWER\b"), ("vent", r"\bVENTS?\b"), ("storm", r"\bSTORM\b|\bRAIN ?WATER\b|\bROOF DRAIN(?:S|AGE)?\b"), ("gas", r"\bGAS\b"))
#: what is missing, and who gives the place and size of its holes
WHAT = {MECHANICAL: "ducts", SPRINKLER: "sprinkler and standpipe risers"}
WHO = {PLUMBING: "plumber", MECHANICAL: "mechanical contractor", SPRINKLER: "sprinkler contractor"}
_EVERY = frozenset(SERVICES)


def _and(xs: Sequence[str]) -> str:
    xs = list(dict.fromkeys(xs))
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _or(xs: Sequence[str]) -> str:
    return _and(xs).replace(" and ", " or ")


def _order(gs) -> List[str]:
    return [s for s in SERVICES if s in gs]


def of_title(title: Any) -> FrozenSet[str]:
    """The services a title names; empty where it names none ("2ND FLOOR PLUMBING PLAN")."""
    t = re.sub(r"\bRAIN ?WATER\b", "STORM", str(title or "").upper())
    return frozenset(g for g, p in _TITLE if re.search(p, t))


def groups(services: Sequence[Any]) -> Dict[str, int]:
    """How many pipes of each service a sheet draws."""
    return dict(Counter(g for s in services for g in [_GROUP.get(str(s))] if g))


def _names(sheets: Sequence[Any]) -> str:
    """The numbers of the sheets; empty where none could be read."""
    return _and([str(s) for s in sheets if s not in (None, "", "None")])


def _series(sheet: Any) -> str:
    m = re.match(r"\s*([A-Z]+)[-. ]?(\d)", str(sheet or "").upper())
    return f"{m.group(1)}{m.group(2)}" if m else ""


class _Kinds:
    """The kinds of plumbing plan a set has: {key: the services it shows}. `key` is the services of the title, a series of sheets, or "" for a plan that shows every pipe."""

    def __init__(self, docs: Sequence[dict]):
        floors = [(d["floor"]["key"], d.get("plumbing_plans") or []) for d in docs]
        by: Dict[str, Set[str]] = defaultdict(set)            # floor -> the series of its sheets without a service in the title
        drawn: Dict[str, List[dict]] = defaultdict(list)
        for f, ps in floors:
            for p in ps:
                if not of_title(p["title"]):
                    by[f].add(_series(p["sheet"]))
                    drawn[_series(p["sheet"])].append(p["groups"])
        side = Counter(s for ss in by.values() if len(ss) > 1 for s in ss)
        shows = {s: frozenset(g for g in SERVICES if 2 * sum(1 for d in ds if d.get(g)) > sum(1 for d in ds if d)) for s, ds in drawn.items()}
        both = [s for s, n in side.items() if s and n >= 2 and shows[s]]
        #: series that stand side by side on several floors and do not draw the same pipes
        self.series = {s for s in both if any(not shows[s] & shows[t] for t in both if t != s)}
        self.names: Dict[Any, FrozenSet[str]] = {}            # what the title says, for the words
        self.shows: Dict[Any, FrozenSet[str]] = {}
        self.on: Dict[Any, Set[str]] = defaultdict(set)
        seen: Dict[Any, List[dict]] = defaultdict(list)
        for f, ps in floors:
            for p in ps:
                k = self.of(p)
                self.on[k].add(f)
                seen[k].append(p["groups"])
        titled = frozenset(g for k in seen if isinstance(k, frozenset) for g in k)
        for k, gs in seen.items():
            if k == "":
                self.names[k], self.shows[k] = frozenset(), _EVERY
            else:
                own = k if isinstance(k, frozenset) else shows[k]
                # the vents on a sanitary plan: drawn on most of its sheets, and named by no title of the set
                more = frozenset(g for g in _EVERY - titled if 2 * sum(1 for d in gs if d.get(g)) > sum(1 for d in gs if d)) if isinstance(k, frozenset) else frozenset()
                self.names[k], self.shows[k] = own, own | more
        self.every = frozenset(g for k, s in self.shows.items() if k != "" for g in s)

    def of(self, p: dict) -> Any:
        said = of_title(p["title"])
        if said:
            return said
        s = _series(p["sheet"])
        return s if s in self.series else ""


def _may_have_none(docs: Sequence[dict], i: int, has: Set[str]) -> bool:
    """A floor that may well have none of a service: not one of the numbered floors, and not between two floors that have it (what runs from one to the other goes through it)."""
    keys = [str(d["floor"]["key"]) for d in docs]
    return not keys[i].isdigit() and not (has & set(keys[:i]) and has & set(keys[i + 1:]))


def _most(has: Set[str], docs: Sequence[dict], i: int) -> bool:
    """Whether most of the other numbered floors have it; of a set without others, whether any floor has."""
    rest = [d["floor"]["key"] for j, d in enumerate(docs) if j != i]
    plain = [f for f in rest if str(f).isdigit()] or rest
    return 2 * sum(1 for f in plain if f in has) >= max(1, len(plain))


def _bare(why: Any, sheet: Any) -> str:
    """Why a sheet was not used, as it is said behind the sheet's own name; words of the program do not get out."""
    from lib import plan_sleeve_sheet as H
    t, no = " ".join(str(why or "").split()), re.escape(re.sub(r"\.00$", "", str(sheet))) + r"(?:\.00)?"
    t = re.sub(rf"^sheet {no} ", "it ", str(H.plain_words(re.sub(rf"^{no}: ", "", t)))).rstrip(".")
    return f"it {t}" if t.startswith("may ") else re.sub(r"^The (?=[a-z])", "the ", t)


def _item(docs, i: int, trade: str, services: Sequence[str], what: str, *, plan: str, whole: bool, why: str = "", sheet: str = "", maybe: str = "", on: Set[str] = frozenset()) -> Dict[str, Any]:
    """`plan`: "sanitary and storm plan". `whole`: everything of its trade is missing. `sheet`, `why`: the sheet that could not be used, and the reason. `on`: the floors that have such a plan."""
    f = docs[i]["floor"]
    some = _drawn(docs[i], trade, services)
    sure = not (what == "no_plan" and _may_have_none(docs, i, on))
    name = WHAT.get(trade) or ("plumbing" if whole else f"{_and(services)} pipes")
    if what == "no_plan":
        short = f"no {plan} was found" + (" for certain" if maybe else "")
    elif what == "not_used":
        short = f"{sheet or 'its ' + plan} could not be used"
    else:
        short = "the app failed on it"
    if not sure:
        what_ = name if trade != PLUMBING else f"{_and(services)} pipes" if not whole else "pipes"
        text = f"CHECK: No {plan} was found for the {f['label']}. Do {what_} go through it? If they do, their holes are not in this drawing. {maybe}"
    else:
        says = {"no_plan": f"No {plan} of this floor was found. {maybe}", "not_used": f"{sheet + ', the ' + plan + ' of this floor,' if sheet else 'The ' + plan + ' of this floor'} could not be used{': ' + why if why else ''}.", "failed": why + ("" if why.endswith(".") else ".")}[what].strip()
        text = f"{name.upper()}: {'NOT COMPLETE' if some else 'NOT IN THIS DRAWING'}. {says} {'Only what the plans of other floors or other sheets show of them is drawn.' if some else ''} The {WHO[trade]} must give the place and size of each {'other ' if some else ''}hole."
    return {"trade": trade, "some": some, "services": list(services) if trade == PLUMBING else [trade], "what": what, "sure": sure, "whole": whole, "name": name, "plan": plan, "short": short, "why": why or None, "sheet": sheet or None, "text": " ".join(text.split())}


def _drawn(doc: dict, trade: str, services: Sequence[str]) -> bool:
    """Whether holes of it are drawn on this floor all the same: known from the floor below, or from another sheet."""
    if trade == PLUMBING:
        return any(_GROUP.get(str(s.get("service"))) in services for s in doc.get("sleeves") or ())
    return any((r.get("kind") == "duct") == (trade == MECHANICAL) for r in doc.get("ducts") or ())


def _plumbing(docs: Sequence[dict], i: int, K: _Kinds) -> List[Dict[str, Any]]:
    d = docs[i]
    plans, drawn, out = d.get("plumbing_plans") or [], bool(d["frame"].get("ppi")), []
    if any(b["trade"] == PLUMBING for b in d.get("broke") or ()):
        return [_item(docs, i, PLUMBING, SERVICES, "failed", plan="plumbing plan", whole=True, why=" ".join(b["text"] for b in d["broke"] if b["trade"] == PLUMBING))]
    if not plans:
        return [_item(docs, i, PLUMBING, SERVICES, "no_plan", plan="plumbing plan", whole=True, on={d_["floor"]["key"] for d_ in docs if d_.get("plumbing_plans")}, maybe=" ".join(d.get("plumbing_maybe") or ()))]
    good = [p for p in plans if not p["why"]] if drawn else []
    have = frozenset(g for p in good for g in K.shows[K.of(p)])
    if K.every and not any(K.of(p) == "" for p in good):      # a plan without a service in its title that stands alone shows what it draws
        have |= frozenset(g for p in good if isinstance(K.of(p), str) for g, n in p["groups"].items() if n >= 2)
    word = lambda k: f"{_and(_order(K.names[k]))} plan" if K.names[k] else "plumbing plan"                     # noqa: E731
    n = Counter({s: sum(p["groups"].get(s, 0) for p in good) for s in SERVICES})      # what this floor's own plans draw
    bad = [p for p in plans if p not in good]
    kinds = list(dict.fromkeys(K.of(p) for p in bad))
    for k in kinds:
        gone = K.shows[k] - have
        its = [p for p in bad if K.of(p) == k]
        if gone:
            why = "; ".join(dict.fromkeys(_bare(p["why"], p["sheet"]) for p in its if p["why"])) or _bare(d.get("reason"), "")
            out.append(_item(docs, i, PLUMBING, _order(gone), "not_used", plan=word(k), whole=k == "", why=why, sheet=_names([p["sheet"] for p in its])))
            have |= gone
    for k in K.shows:
        role = isinstance(k, frozenset) and any(isinstance(K.of(p), frozenset) and K.of(p) & k for p in good)      # a plan of this floor does the same work under another title
        others = [[p for p in q.get("plumbing_plans") or () if K.of(p) != k] for j, q in enumerate(docs) if j != i and q["floor"]["key"] in K.on[k]]
        beside = {s: sorted(sum(p["groups"].get(s, 0) for p in ps) for ps in others)[len(others) // 2] if others else 0 for s in SERVICES}      # what the other plans draw of it where this one is there too
        gone = K.shows[k] - have - frozenset(s for s in SERVICES if n[s] >= (1 if role else 2) and n[s] > 2 * beside[s])
        if k != "" and gone and not any(K.of(p) == k for p in plans) and _most(K.on[k], docs, i):
            out.append(_item(docs, i, PLUMBING, _order(gone), "no_plan", plan=word(k), whole=False, on=K.on[k], maybe=" ".join(t for t in d.get("plumbing_maybe") or () if of_title(t) & gone)))
            have |= gone
    told = {s for x in out for s in x["services"]}
    on = lambda ds, s: any(p["groups"].get(s) for q in ds for p in q.get("plumbing_plans") or () if not p["why"])                     # noqa: E731
    none = [s for s in SERVICES if good and s not in told and not n[s] and on(docs[:i], s) and on(docs[i + 1:], s)]
    if none:
        what = f"no {_or(none)} pipe was read on the plans of this floor"
        out.append({"trade": PLUMBING, "some": False, "services": none, "what": "no_pipe", "sure": False, "whole": False, "name": f"{_and(none)} pipes", "plan": "", "short": what, "why": None, "sheet": None,
                    "text": f"CHECK: {what[0].upper()}{what[1:]}, and floors below and above it have them. If they run through it, their holes are not in this drawing. Look whether one of its plumbing plans is missing."})
    return out


def _trade(docs: Sequence[dict], i: int, trade: str) -> List[Dict[str, Any]]:
    info = docs[i].get("duct_info")
    plan = f"{trade} plan"
    its = [b["text"] for b in docs[i].get("broke") or () if b["trade"] == trade]
    if its:
        return [_item(docs, i, trade, (), "failed", plan=plan, whole=True, why=" ".join(its))]
    if info is None:
        return []
    its = [s for s in info.get("sheets") or () if s["trade"] == trade]
    if any(s["used"] for s in its):
        return []
    if its:
        return [_item(docs, i, trade, (), "not_used", plan=plan, whole=True, sheet=_names([s["sheet"] for s in its]), why="; ".join(dict.fromkeys(_bare(s["why_not"], s["sheet"]) for s in its if s["why_not"])))]
    on = {d["floor"]["key"] for d in docs if any(s["trade"] == trade for s in (d.get("duct_info") or {}).get("sheets") or ())}
    if not on or not _most(on, docs, i):
        return []
    from lib import plan_sleeve_ducts as DU
    return [_item(docs, i, trade, (), "no_plan", plan=plan, whole=True, on=on, maybe=" ".join(DU.maybe_said((info.get("maybe") or {}).get(trade) or (), trade, "this floor")))]


def _broke(doc: dict) -> List[Dict[str, Any]]:
    """What the app failed on beside a whole trade: one hole, or the comparison with the job's own sleeve sheet."""
    return [{"trade": b["trade"], "services": [], "what": "failed", "sure": True, "whole": False, "name": b["name"], "plan": "", "short": "the app failed on it", "why": b["text"], "sheet": None, "text": b["text"]}
            for b in doc.get("broke") or () if b.get("name")]


def _of_set(docs: Sequence[dict]) -> List[Dict[str, Any]]:
    """What no floor of the set has."""
    out = []
    one = lambda trade, services, text: {"trade": trade, "services": services, "what": "no_plan", "sure": False, "text": text}                                                    # noqa: E731
    plans = [p for d in docs for p in d.get("plumbing_plans") or ()]
    seen = {g for p in plans for g in (*p["groups"], *of_title(p["title"]))}
    if seen and not any(p.get("unnamed") for p in plans):      # a pipe whose service could not be read may be any
        gone = [s for s in SERVICES if s not in seen]
        if gone:
            out.append(one(PLUMBING, gone, f"No {_or(gone)} pipe was read on any plumbing plan of this set. If the building has any, their holes are not in these drawings."))
    infos = [d["duct_info"] for d in docs if d.get("duct_info") is not None]
    for trade in (MECHANICAL, SPRINKLER) if docs else ():
        if not any(s["trade"] == trade for info in infos for s in info.get("sheets") or ()):
            said = f"No {trade} plan that could be used was found in this set" if infos else f"The {trade} plans were not looked for in this reading"
            out.append(one(trade, [trade], f"{said}: the holes of {WHAT[trade]} are not in these drawings. The {WHO[trade]} must give the place and size of each."))
    return out


def mark(docs: List[dict]) -> List[dict]:
    """The floors, lowest first, each with what its drawing lacks."""
    K, own = _Kinds(docs), []
    for i, d in enumerate(docs):
        own.append([*_plumbing(docs, i, K), *_trade(docs, i, MECHANICAL), *_trade(docs, i, SPRINKLER), *_broke(d)])
    whole = _of_set(docs)
    out = []
    for i, d in enumerate(docs):
        below = [x for x in own[i - 1] if x["trade"] == PLUMBING and (x["sure"] or x["whole"])] if i and d["frame"].get("ppi") and not any(x["trade"] == PLUMBING and x["whole"] for x in own[i]) else []
        more = []
        for x in below:
            label = docs[i - 1]["floor"]["label"]
            how = {"no_plan": "was found", "not_used": "could be used", "failed": "could be worked out"}[x["what"]]
            more.append({**x, "what": "below", "sure": False, "whole": False, "short": f"no {x['plan']} of the {label}, the floor below, was used", "text": f"No {x['plan']} of the {label}, the floor below, {how}: a pipe that only that plan shows coming up through this slab is not in this drawing."})
        said = [x["text"] for x in more if docs[i - 1].get("plumbing_plans")]          # of a floor without any plumbing plan the notes say it already
        out.append(dict(d, lacks=own[i] + more, lacks_set=whole, **({"notes": [*(d.get("notes") or ()), *said]} if said else {})))
    return out


def of(doc: dict, electric: bool = False) -> List[Dict[str, Any]]:
    """Everything the drawing of this floor lacks by itself: what the red lines say. `electric`: with the electric risers, which no floor has (lib.plan_sleeve_added)."""
    e = doc.get("electric") if electric else None
    return [x for x in doc.get("lacks") or () if x["what"] != "below"] + ([{"trade": "electric", "services": ["electric"], "what": "no_plan", "sure": True, "whole": True, "text": f"{e['head']}. {e['text']}"}] if e else [])


def lines(doc: dict) -> List[Dict[str, Any]]:
    """Every sentence of it, the floor below's with them, as the screen shows them: [{"text", "sure"}]."""
    return [{"text": x["text"], "sure": bool(x["sure"])} for x in doc.get("lacks") or ()]


def first_words(doc: dict) -> Optional[str]:
    """The first words of the floor's line: "Missing: sanitary, vent and storm pipes (no sanitary and storm plan was found). To check: no sprinkler plan was found."."""
    got = of(doc)
    out = []
    for head, some in (("Missing", False), ("Not complete", True)):
        sure: Dict[str, List[str]] = defaultdict(list)
        for x in got:
            if x["sure"] and bool(x.get("some")) == some:
                sure[x["short"]].append(x["name"])
        if sure:
            out.append(f"{head}: {'; '.join(f'{_and(v)} ({k})' for k, v in sure.items())}.")
    ask = [x["plan"] for x in got if not x["sure"] and x["what"] != "no_pipe"]
    if ask:
        words = [p.removesuffix(" plan") for p in ask]
        out.append(f"To check: no {words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' or ' + words[-1]} plan was found for this floor.")
    out += [f"To check: {x['short']}." for x in got if x["what"] == "no_pipe"]
    out += [f"Not complete: {x['short']}." for x in doc.get("lacks") or () if x["what"] == "below"]
    return " ".join(out) or None


def for_the_3d(doc: dict) -> List[Dict[str, str]]:
    """What the model lacks of the pipes of this floor: [{"what", "why"}]."""
    out = []
    for x in of(doc):
        if x["trade"] == PLUMBING and x["what"] in ("no_plan", "not_used", "no_pipe"):
            why = {"no_plan": f"no {x['plan']} of this floor was found in this set", "no_pipe": x["short"], "not_used": f"{x['sheet'] + ', the' if x['sheet'] else 'the'} {x['plan']} of this floor{',' if x['sheet'] else ''} could not be used"}[x["what"]]
            out.append({"what": "Plumbing pipes" if x["whole"] else f"{_and(x['services'])[0].upper()}{_and(x['services'])[1:]} pipes",
                        "why": why})
    return out


__all__ = ["mark", "of", "lines", "first_words", "for_the_3d", "of_title", "groups", "SERVICES"]
