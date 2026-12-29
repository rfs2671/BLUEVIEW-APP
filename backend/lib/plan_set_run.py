"""One run of a drawing set: from the tap on Upload to the last result. THE progress bar.

    plan_set_runs   one document a project, _id = project id: what was sent, how far the work is, and the
                    `view` every screen draws. The server works the view out every ten seconds and keeps
                    it, so a closed app, a second person and another screen all see the same one, and a
                    restart finds it where it was.
    plan_run_paces  what the finished runs took (the service's seconds a call, our own a megabyte): where
                    the next run's first estimate comes from.

look() is pure: (run, situation, now) -> (view, what to keep). It draws only what is known:
  - the BAR is work done over work there is, weighted by how long each kind takes. It is never a timer and
    never passes 98 in 100 while work is left. It moves only by work that was finished: a new idea of how much
    is left changes how far the next piece of work takes it, never where it stands. It goes back only when the
    work really did (a drawing added, a reading started again), and then the view says why;
  - the TIME is lib.plan_eta's range, kept steady: a new range replaces the one on the screen when it is
    really another one, and when the end moves later the reason is said.

A run is over when a reading has used EVERY drawing of it. A drawing that came in after the reading began is
read by a second one; a drawing that could not be read, or did not arrive, is named.
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from pymongo.errors import DuplicateKeyError

from lib import plan_eta, plan_file_left_out

log = logging.getLogger(__name__)

RUNS, PACES = "plan_set_runs", "plan_run_paces"
OPEN = "open"
#: a sending with no sign of life for this long has stopped (the app was closed while it sent)
UPLOAD_SILENT_S = 150
#: ...and, when some of the file had come, as long again as twice the rest of it takes at the speed it came with, to this
#: much: a locked phone goes on sending, and says nothing
UPLOAD_SILENT_MOST_S = 900
#: ...and this long (six of the phone's words) when a file of its name was sent after it: it is the one sent again
SENT_AGAIN_S = 30
#: a view older than this is not live: the server is starting
STALE_S = 60
MOST_FILES, MOST_BYTES, NOTES_KEPT, SAID_KEPT = 200, 5_000_000_000, 4, 40
#: until this share of the work is done the time is a first estimate: it may move without a word about why
FIRST_SHARE = 0.05
BAR_SLOW_FROM, BAR_MOST = 0.90, 0.98
#: an end that moved later by this share of the time left is said, and by this many seconds whatever is left
LATER_SHARE, LATER_LEAST_S, LATER_MOST_S = 0.15, 240.0, 600.0

#: the steps a person sees, in order: (key, words, the pieces of work in it)
STEPS = (
    ("send", "Sending the files", ("upload",)),
    ("open", "Opening the drawings", ("open",)),
    ("sheets", "Reading every sheet", ("pages",)),
    ("plans", "Reading the floor plans", ("door", "sheet_scope", "floors", "openings", "takeoff", "plan_only",
                                         "seeding", "areas", "wall_legend", "walls", "stairs", "voids", "set_questions")),
    ("agree", "Checking that the drawings agree with each other", ("set_health",)),
    ("pipes", "Finding pipes that run through floors", ("stacks", "plumbing")),
    ("structure", "Reading the structure", ("structure",)),
    ("model", "Building the 3D model", ("model3d",)),
    ("clash", "Looking for clashes and sleeves", ("clash",)),
    ("sleeves", "Drawing the sleeves of each floor", ("sleeves",)),
    ("saving", "Saving the results", ("writing",)),
    ("questions", "Getting the picture questions ready", ("questions",)),
)
#: what the reading of the floor plans is at, in plain words
PLAN_WORDS = {
    "door": "Reading the door list", "sheet_scope": "Reading the sheets that show more than one floor",
    "floors": "Reading the rooms and tags of each floor", "openings": "Counting doors and windows",
    "takeoff": "Counting the items on each floor", "plan_only": "Counting what only the plans show",
    "seeding": "Getting ready to measure", "areas": "Measuring the rooms", "wall_legend": "Reading the list of wall types", "walls": "Measuring the walls",
    "stairs": "Reading the stairs", "voids": "Finding the openings in the floors",
    "set_questions": "Checking which drawings belong together",
}
STEP_OF = {piece: key for key, _w, pieces in STEPS for piece in pieces}
WORDS = {key: words for key, words, _p in STEPS}
INDEX_STEPS, READ_STEPS = ("send", "open", "sheets"), ("plans", "agree", "pipes", "structure", "model", "clash", "sleeves",
                                                   "saving")


def _n(n: Any, one: str, many: str) -> str:
    return f"{int(n)} {one if int(n) == 1 else many}"


def _iso(t: Optional[datetime]) -> Optional[str]:
    return t.astimezone(timezone.utc).isoformat() if t else None


def _when(v: Any) -> Optional[datetime]:
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v)
        except ValueError:
            return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return None


# ── the bar ─────────────────────────────────────────────────────────────────

def _done_s(pieces: List[plan_eta.Piece]) -> Tuple[Dict[str, float], Dict[str, float]]:
    """({piece: units done}, {piece: seconds a unit})."""
    done: Dict[str, float] = {}
    each: Dict[str, float] = {}
    for p in pieces:
        key = f"{p.key}{'+' if p.again else ''}"
        done[key], each[key] = done.get(key, 0.0) + p.done, p.unit_s
    return done, each


def _share(pieces: List[plan_eta.Piece]) -> float:
    """Work done of all the work, each piece weighted by the seconds one unit of it takes."""
    done = left = 0.0
    for p in pieces:
        done += p.done * p.unit_s
        left += max(p.total - p.done, 0.0) * p.unit_s
    return done / (done + left) if done + left > 0 else 0.0


def _bar(run: dict, pieces: List[plan_eta.Piece], went_back: bool) -> Tuple[float, dict]:
    """The bar moves by the work finished since the last look, weighed as the work left is weighed now. So when
    what the work is thought to be changes (a file opened, a pace learned) the bar stands where it stood. A bar
    ahead of the share of work done takes shorter steps until they meet, one behind it longer ones."""
    kept = run.get("bar") or {}
    done, each = _done_s(pieces)
    raw = _share(pieces)
    shown = float(kept.get("shown") or 0.0)
    if not kept or went_back:
        shown = min(shown, raw) if kept else raw
    else:
        was = kept.get("done") or {}
        moved = sum(max(0.0, n - float(was.get(k) or 0.0)) * each[k] for k, n in done.items())
        left = sum(max(p.total - p.done, 0.0) * p.unit_s for p in pieces)
        if moved > 0:
            step = moved / max(sum(n * each[k] for k, n in done.items()) + left, moved)       # as a share of all of it
            if shown > raw:
                shown += step * max(0.25, ((1 - shown) / max(1 - raw, 1e-9)) ** 2)
            else:
                shown = min(max(raw, shown + step), shown + 3 * step)
        shown = min(shown, 1.0)
    drawn = shown if shown <= BAR_SLOW_FROM else (
        BAR_SLOW_FROM + (shown - BAR_SLOW_FROM) * (BAR_MOST - BAR_SLOW_FROM) / (1 - BAR_SLOW_FROM))
    return drawn, {"shown": shown, "done": {k: round(v, 4) for k, v in done.items()}}


# ── the time ────────────────────────────────────────────────────────────────

def _steady(kept: Optional[dict], lo: float, hi: float, now: datetime) -> Tuple[datetime, datetime, bool]:
    """(from, to, new?): the range on the screen stays while the new one says the same thing."""
    a, b = now + timedelta(seconds=lo), now + timedelta(seconds=hi)
    was_a, was_b = _when((kept or {}).get("from")), _when((kept or {}).get("to"))
    if was_a and was_b:
        slack = max(20.0, 0.08 * (lo + hi) / 2)
        left_a, left_b = (was_a - now).total_seconds(), (was_b - now).total_seconds()
        if abs(left_a - lo) <= slack and abs(left_b - hi) <= slack and left_a >= plan_eta.MIN_REMAINING_S:
            return was_a, was_b, False
    return a, b, True


LATER_WHY = {
    "call": "The service that reads the sheets is answering more slowly than before.",
    "away": "The service that reads the sheets is busy. We ask again by ourselves until it answers. Nothing is lost.",
    "was_away": "The service that reads the sheets was busy for a while, so this takes longer.",
    "no_answer": "The service that reads the sheets gave no answer for some of them for a while, so this takes longer.",
    "stuck": "The service that reads the sheets gives no answer for some of them. We keep trying for a while, then go on without them.",
    "open": "These drawings take longer to open than expected.",
    "ahead": "Other drawings are being read first.",
    "limit": "Your company has reached today's limit of drawing pages. Reading goes on by itself after midnight "
             "(New York time).",
    "found": "There is more on these sheets than the files showed at first.",
    "slow": "This step is taking longer than usual. We are still working on it.",
    "guess": "Now that more is done, we can see it takes longer than we first thought.",
}


#: nobody can say when the reading service is back (plan_eta.outage): said instead of a time
NO_END = "The reading service is busy. We keep trying. We cannot say yet when it will be ready."
#: ...and when it is not busy, but refuses us (the key, the money): ours to put right
PAUSED = ("Reading is paused on our side. It goes on by itself, and nothing has to be sent again. "
          "We cannot say yet when it will be ready.")
#: a refusal is a pause and no outage before nobody was answered for this long
OUTAGE_S = 20


def _in_about(seconds: float) -> str:
    """"about 5 hours", never less than it is: to 5 minutes up to an hour, to the half hour after that."""
    m = max(1, -(-int(seconds) // 60))
    if m >= 60:
        halves = -(-m // 30)
        return f"about {_n(halves // 2, 'hour', 'hours')}{' 30 minutes' if halves % 2 else ''}"
    return f"about {_n(m if m <= 10 else min(60, -(-m // 5) * 5), 'minute', 'minutes')}"


def _by_clock(at: datetime, now: datetime) -> str:
    """"7:50 PM", "12:05 AM tomorrow": New York time, to the next 5 minutes."""
    from lib import page_budget
    ny = page_budget.new_york()
    here = datetime.fromtimestamp(-(-at.timestamp() // 300) * 300, ny)
    days = (here.date() - now.astimezone(ny).date()).days
    return f"{here.hour % 12 or 12}:{here:%M %p}{'' if days <= 0 else ' tomorrow' if days == 1 else f' on {here:%A}'}"


def _busy_words(est: dict, idx: dict, now: Optional[datetime] = None) -> str:
    """The reading service is away: until when, by its own word, or that nobody can say, and when the work goes on without
    those sheets at the latest. `refused`: it answers, and only so many sheets get nothing."""
    at = _when(idx.get("without_at"))
    latest = f" With no answer by {_by_clock(at, now)}, we go on without the sheets that wait, and ask for them again later." if at and now else ""
    if idx.get("paused"):
        return PAUSED + latest
    stuck = _when(idx.get("stuck_at"))
    if stuck and now:
        n = max(1, idx.get("refused") or 0)
        return (f"The reading service gives no answer for {_n(n, 'sheet', 'sheets')}. We keep trying until {_by_clock(stuck, now)}, "
                f"then we go on without {'it' if n == 1 else 'them'}.")
    if est.get("no_end"):
        return (NO_END if not idx.get("refused") else (
            f"The reading service gives no answer for {_n(idx['refused'], 'sheet', 'sheets')}. We keep trying. "
            "We cannot say yet when it will be ready.")) + latest
    return (f"The reading service is busy and asked us to come back in {_in_about(est['needs']['away'])}. "
            "We try again by ourselves. Nothing is lost.")


def _work(est: dict) -> float:
    """All the calls of the sheets, made and to be made, as they are thought to be now."""
    return sum(p.total for p in est["pieces"] if p.key == "pages")


def _why_later(was: dict, est: dict, facts: dict) -> str:
    """What moved the end: the need that grew the most, and whether its pace or its amount did. `was`: how it stood when
    the time was last spoken of (base), `busy`: the service was away since then."""
    turned_away = "no_answer" if (was.get("busy") or {}).get("sheets") else "was_away"
    if was.get("away") and not est["needs"].get("away"):
        return turned_away
    if est.get("slow"):
        return "slow"
    needs, before = est["needs"], was.get("needs") or {}
    gone = float(was.get("gone") or 0)
    grew = {k: v - float(before.get(k) or 0) for k, v in needs.items()}
    if grew.get("wait", 0) > 0 and needs["wait"] > 60:
        return "limit"
    if grew.get("stuck", 0) > 60 or (grew.get("away", 0) > 60 and facts.get("stuck_s")):
        return "stuck"
    if grew.get("away", 0) > 60:
        return "away"
    top = max(grew, key=grew.get) if grew else ""
    if top == "ahead" and grew[top] > 30:
        return "ahead"
    paces, then = est["paces"], was.get("paces") or {}
    if top == "pages" and grew[top] > -gone:
        if est["needs"].get("away"):
            return "away"
        if was.get("busy"):
            return turned_away
        if paces["call_s"] > 1.1 * float(then.get("call_s") or paces["call_s"]) or \
                int(facts.get("pages_at_once") or 0) < int(was.get("side") or 0):       # turned away: fewer at once
            return "call"
        # more work than was thought, and the sheets that were read did take more calls than a drawing does
        calls = [p.get("calls") or 0 for f in facts.get("files") or [] for p in f.get("timed") or []]
        more = _work(est) > 1.05 * float(was.get("work") or _work(est)) and sum(calls) > plan_eta.CALLS_GUESS * len(calls)
        return "found" if more else "guess"
    if top == "open" and paces["open_s"] > 1.1 * float(then.get("open_s") or paces["open_s"]):
        return "open"
    return "guess"


# ── what the screen says ────────────────────────────────────────────────────

def _now_words(sit: dict, est: dict, now: Optional[datetime] = None) -> Tuple[Optional[str], str, str]:
    """(step, words, detail) of what runs now."""
    up, idx, rd, q = sit["upload"], sit["index"], sit["facts"]["reading"], sit["facts"]["questions"]
    if sit.get("limit_until"):
        return "sheets", "Waiting for tomorrow's pages", LATER_WHY["limit"]
    if rd.get("state") == "running":
        st = rd.get("pass") or {}
        stage, sub = st.get("stage"), st.get("sub") or {}
        key = STEP_OF.get(stage, "plans")
        detail = ""
        done, total = int(sub.get("done") or 0), int(sub.get("total") or 0)
        if sub.get("stage") == stage and total:
            what = {"set_health": "drawings checked", "stacks": "pipe tags read",
                    "structure": "structural drawings read"}.get(stage, "done")
            detail = f"{min(done, total)} of {total} {what}"
        elif sub.get("stage") == stage and sub.get("of_what"):
            detail = f"{sub['of_what']} {one_of(sub['what']) if sub['of_what'] == 1 else sub['what']}"
        if key == "plans" and stage in PLAN_WORDS:
            n = int((st.get("planned") or {}).get(stage) or 0)
            if n:
                detail = f"{min(int((st.get('done') or {}).get(stage) or 0), n)} of {_n(n, 'sheet', 'sheets')}"
            detail = PLAN_WORDS[stage] + (f": {detail}" if detail else "")
        return key, WORDS[key], detail
    if q.get("state") == "running":
        n = int(q.get("pages") or 0)
        return "questions", WORDS["questions"], f"{min(int(q.get('done') or 0), n)} of {_n(n, 'page', 'pages')} looked at" if n else ""
    if idx["open"] and idx.get("away"):     # whatever file is opened meanwhile, its sheets wait for the service
        return "sheets", "Reading is paused" if idx.get("paused") else "Waiting for the reading service", f"{idx['read']} of {_n(idx['all_pages'], 'sheet', 'sheets')} read. {_busy_words(est, idx, now)}"
    if idx["open"]:
        where = f"{idx['name']}: " if idx.get("name") else ""
        if idx.get("step") == "open":
            return "open", WORDS["open"], f"{where}{idx['opened']} of {_n(idx['pages'], 'sheet', 'sheets')} opened"
        if idx.get("step") == "pages":
            return "sheets", WORDS["sheets"], f"{idx['read']} of {_n(idx['all_pages'], 'sheet', 'sheets')} read"
        if up["sending"] and not idx.get("waiting"):
            return "send", WORDS["send"], f"{up['here']} of {_n(up['files'], 'file', 'files')} sent"
        if est["needs"]["ahead"] > 30:
            return "sheets", "Waiting for our turn", LATER_WHY["ahead"]
        return "open", "Getting the next file", f"{idx['read']} of {_n(idx['all_pages'], 'sheet', 'sheets')} read" if idx["read"] else ""
    if up["sending"]:
        return "send", WORDS["send"], f"{up['here']} of {_n(up['files'], 'file', 'files')} sent"
    if rd.get("state") == "queued":
        if est["needs"]["ahead"] > 30:
            place = rd.get("place")
            if place:
                from lib import reading_server
                return "plans", "Waiting for our turn", reading_server.place_words(place)
            return "plans", "Waiting for our turn", "Another job's drawings are being read first."
        return "plans", "Every sheet is read", "The floor plans are next."
    return "questions", "Finishing", ""


def one_of(what: str) -> str:
    """"floor plans checked for doors" of one: "floor plan checked for doors"."""
    return re.sub(r"^((?:\w+ )?\w+?)s\b", r"\1", what, count=1)


def needs_you(names: List[str]) -> str:
    """What a person has to do before the floor plans can be read; "" when nothing."""
    if not names:
        return ""
    it = "it" if len(names) == 1 else "them"
    return (f"{_names(names)} did not arrive. Send {it} again: the floor plans are read when every file is here. "
            f"Once the other sheets are read you can also go on without {it}.")


def _parts(est: dict, sit: dict, now: datetime) -> List[dict]:
    """The results, and when each is there to open."""
    rd, q = sit["facts"]["reading"], sit["facts"]["questions"]
    out = []

    def part(key, words, ready, lo, hi):
        waits = bool(sit.get("held")) and key != "sheets" and not ready         # for a person: no time is known
        none = ready or waits or est["no_end"]
        out.append({"key": key, "words": words, "ready": bool(ready), "waits": waits,
                    "ready_from": None if none else _iso(now + timedelta(seconds=lo)),
                    "ready_to": None if none else _iso(now + timedelta(seconds=hi))})
    part("sheets", "Every sheet that could be read, to look at and search" if sit.get("unread") else
         "Every sheet, to look at and search", not (sit["index"]["open"] or sit["upload"]["sending"]),
         est["index_low_s"], est["index_high_s"])
    if rd.get("state") != "off":
        part("results", "The lists, the 3D building and the problems to check", rd.get("state") == "done",
             est["read_low_s"], est["read_high_s"])
    if q.get("state") != "off":
        part("questions", "The picture questions", q.get("state") == "done" and q.get("outcome") in (None, "done"), est["low_s"], est["high_s"])
    return out


def _all_of(names: List[str]) -> str:
    """"the lists, the 3D building and the problems to check"."""
    the = [f"the {n}" for n in names]
    return " and ".join(x for x in (", ".join(the[:-1]), the[-1]) if x)


def results_words(made: dict) -> str:
    """The results that are there to open, as the list of results names them. `made`: server._set_run_made."""
    words = _all_of(made["made"]) if made["made"] else "the results"
    return words[0].upper() + words[1:]


def end_words(made: dict, questions: Optional[int]) -> Tuple[str, str]:
    """(for the headline when something could not be made, whole sentences): what a finished reading left, and only that.
    No result is called ready that is not there; one that could not be looked up (`unsure`) is said to be so.
    `questions`: how many wait for an answer; None: not known, or none were asked for."""
    there, lacking = made["made"] + (["picture questions"] if questions else []), made["lacking"]
    nothing = made["counted"] is False and len(lacking) == 2
    said = []
    if there and not nothing:
        said.append(f"{_all_of(there)[0].upper()}{_all_of(there)[1:]} {'is' if there == ['3D building'] else 'are'} ready.")
        if made["counted"] is False:
            said.append("Nothing could be counted for the lists.")
    if lacking:
        said.append(f"{_all_of(lacking)[0].upper()}{_all_of(lacking)[1:]} could not be made from these drawings. Takeoff & Model says why.")
    if made.get("unsure"):
        said.append(f"{_all_of(made['unsure'])[0].upper()}{_all_of(made['unsure'])[1:]} could not be looked up just now. Open Takeoff & Model to see.")
    if nothing and questions:
        said.append("The picture questions are ready.")
    if questions == 0:
        said.append("There is nothing to ask you.")
    short = "nothing could be counted or built from these drawings" if nothing else \
        f"{_all_of(lacking)} could not be made" if lacking else ""
    return short, " ".join(said)


def look(run: dict, sit: dict, now: datetime) -> Tuple[dict, dict]:
    """(view, fields of the run to keep). `sit` is gather()'s."""
    facts = sit["facts"]
    est = plan_eta.estimate(facts)
    # A FILE THAT CAME IS NOT MISSING: what was said of it goes
    away = f"missing:{'|'.join(sorted(sit['upload']['missing']))}"[:200]
    notes: List[dict] = [dict(n) for n in run.get("notes") or [] if not n["key"].startswith("missing:") or n["key"] == away]
    said = {n["key"] for n in notes}
    went_back = False

    def say(key: str, words: str) -> None:
        if key not in said:
            said.add(key)
            notes.append({"key": key, "words": words, "at": _iso(now)})
    keys = sit.get("keys") or sit["names"]
    known = run.get("known")
    if known is not None and set(keys) - set(known) and run.get("sending_over"):
        fresh = sorted(set(keys) - set(known))
        say(f"added:{','.join(fresh)}"[:200], f"{_n(len(fresh), 'more drawing file was', 'more drawing files were')} added, "
                                              "so there is more to read.")
        went_back = True
    for key, words in sit.get("events") or []:
        if key not in said:
            went_back = went_back or key.startswith("again")
            say(key, words)
    bar, kept_bar = _bar(run, est["pieces"], went_back)
    first_look = _share(est["pieces"]) < FIRST_SHARE and (went_back or not run.get("settled"))

    # WHAT WAITS FOR A PERSON HAS NO TIME: a file did not arrive, and the floor plans begin only when it is sent again,
    # or somebody says to go on without it. The sheets that are here are read meanwhile.
    held = sit.get("held") or []
    promise = run.get("promise") or {}
    start, end, new = _steady(promise, est["low_s"], est["high_s"], now)
    # LATER THAN SAID: against the earliest time the person was told since the last word about it, so that an end
    # that slides a minute at a time is said too. Before anything much is done the time is a first estimate, and
    # only a wait we know of (the page limit, other drawings) is news.
    mid = start + (end - start) / 2
    base = promise.get("base") or {}
    told = _when(base.get("mid"))
    here = {"mid": _iso(mid), "at": _iso(now), "needs": est["needs"], "paces": est["paces"], "work": _work(est),
            "side": facts.get("pages_at_once")}
    no_end = est["no_end"]
    if est["needs"]["away"] > 0:            # known until the end is spoken of again
        here["busy"] = {"sheets": bool(sit["index"].get("refused"))}
        base = {**base, "busy": here["busy"]} if base else base
    if no_end:                              # no time is said; what was said before it is kept, to be spoken of after
        base = {**(base or here), "away": True}
    elif not told or mid < told or went_back:
        base = here
    elif not held and mid > told + timedelta(seconds=min(max(LATER_LEAST_S, LATER_SHARE * (mid - now).total_seconds()), LATER_MOST_S)):
        kind = _why_later({**base, "gone": (now - (_when(base.get("at")) or now)).total_seconds()}, est, facts)
        if not first_look or kind in ("limit", "ahead", "was_away", "no_answer", "stuck"):
            later = {"key": f"later:{kind}:{_iso(now)}", "words": LATER_WHY[kind], "at": _iso(now)}
            if notes and notes[-1]["key"].startswith(f"later:{kind}:"):
                notes[-1] = later
            else:
                notes.append(later)
        base = here
    base = base if no_end else {k: v for k, v in base.items() if k != "away"}
    if est["slow"]:
        say(f"slow:{est['slow']}", LATER_WHY["slow"])
    timed = not (held or no_end)
    start, end = (start, end) if timed else (None, None)
    promise = None if held else {"from": _iso(start), "to": _iso(end), "base": base}

    key, words, detail = _now_words(sit, est, now)
    busy = _busy_words(est, sit["index"], now) if no_end else ""
    if busy not in detail:                  # the floor plans are read while the sheets of a later drawing wait
        detail = f"{detail}. {busy}" if detail else busy
    by_step: Dict[str, List[plan_eta.Piece]] = {}
    for p in est["pieces"]:
        by_step.setdefault(STEP_OF.get(p.key, "plans"), []).append(p)
    order = [s for s, _w, _p in STEPS]
    steps = []
    for s in order:
        ps = by_step.get(s)
        if (s in READ_STEPS and facts["reading"].get("state") == "off") or (s == "questions" and facts["questions"]["state"] == "off") \
                or (s in INDEX_STEPS and not facts["files"]) or (s == "send" and not sit["upload"]["files"]):
            continue
        over = (facts["reading"].get("state") == "done" if s in READ_STEPS
                else facts["questions"]["state"] == "done" if s == "questions"
                else not (sit["upload"]["sending"] or sit["upload"]["missing"]) if s == "send"
                else not sit["upload"]["sending"] and all(f.get("not_opened") == 0 for f in facts["files"]) if s == "open"
                else not (sit["index"]["open"] or sit["upload"]["sending"]))
        if not over and ps and s in READ_STEPS and facts["reading"].get("state") == "running" and key in READ_STEPS:
            over = order.index(s) < order.index(key)
        steps.append({"key": s, "words": WORDS[s], "state": "done" if over else "now" if s == key or (s == "send" and sit["upload"]["sending"]) else "next"})
    view = {"run_id": run.get("run_id"), "state": "working", "computed_at": _iso(now), "opened_at": _iso(_when(run.get("opened_at"))),
            "bar": round(bar, 4), "step": key, "words": words, "detail": detail, "steps": steps,
            "ready_from": _iso(start), "ready_to": _iso(end), "no_end": no_end, "rough": first_look,
            "sending": sit["upload"]["sending"], "needs_you": needs_you(held), "files_here": sit.get("files_here"),
            "basis": est["basis"], "parts": _parts(est, sit, now),
            "notes": [{"words": n["words"], "at": n["at"]} for i, n in enumerate(notes)     # the same words once: the last time
                      if all(n["words"] != m["words"] for m in notes[i + 1:])][-NOTES_KEPT:],
            "missing": sit["upload"]["missing"], "unread": sit.get("unread") or [],
            "reads_after": facts["reading"].get("state") != "off"}
    shown = list(run.get("shown") or [])
    if new and timed:
        shown = (shown + [{"at": _iso(now), "from": _iso(start), "to": _iso(end), "bar": round(bar, 3)}])[-SAID_KEPT:]
    keep = {"view": view, "bar": kept_bar, "promise": promise, "notes": notes[-20:], "shown": shown,
            "known": keys, "sending_over": bool(run.get("sending_over") or not sit["upload"]["sending"]),
            "seen": sit.get("seen") or {}, "settled": not first_look}
    return view, keep


# ── the run document ────────────────────────────────────────────────────────

def clean_files(files: Any) -> List[dict]:
    """What a phone says it is sending, made safe: names cut, sizes in bounds."""
    out: List[dict] = []
    for f in (files if isinstance(files, list) else [])[:MOST_FILES]:
        if not isinstance(f, dict):
            continue
        name = " ".join(str(f.get("name") or "").split())[:200]
        try:
            size = min(max(int(f.get("size") or 0), 0), MOST_BYTES)
            sent = min(max(int(f.get("sent") or 0), 0), size)
        except (TypeError, ValueError, OverflowError):
            continue
        if name:
            fid = f.get("id")
            out.append({"name": name, "size": size, "sent": sent, "over": f.get("over") is True,
                        **({"id": fid} if isinstance(fid, str) and re.fullmatch(r"[A-Za-z0-9_-]{4,80}", fid) else {})})
    return out


def _keyed(files: List[dict]) -> Dict[str, dict]:
    """{what tells one chosen file from another: the file}: the id its upload carries; else its name, its size
    and which of those it is. Two files of one name are two files, and so is a corrected one."""
    out: Dict[str, dict] = {}
    for f in files:
        key, n = f.get("id") or f"{f['name']}|{f['size']}", 1
        while key in out and not f.get("id"):
            n += 1
            key = f"{f['name']}|{f['size']}|{n}"
        out[key] = f
    return out


def never_came(run: Optional[dict]) -> Dict[str, str]:
    """_lost, without what a person left out (lib/plan_file_left_out)."""
    return plan_file_left_out.wanted(run, _lost(run))


def _lost(run: Optional[dict]) -> Dict[str, str]:
    """{key: name} of the files that were sent in this run or one before it, did not arrive, and are not here since: they
    are missing from the numbers of every reading until they come (arrived, came)."""
    run = run or {}
    over = [] if run.get("state") == OPEN else (run.get("view") or {}).get("missing") or []
    return {**(run.get("never_came") or {}), **{_key(n): n for n in over}}


async def came(db, project_id: str, name: str) -> None:
    """A drawing of this name is stored, however it came."""
    await db[RUNS].update_one({"_id": str(project_id), "state": OPEN}, {"$unset": {f"never_came.{_key(name)}": "", f"left_out.{_key(name)}": ""}})


async def begin(db, project_id: str, company_id: str, *, by: Optional[str], source: str,
                read_after: bool = False, files: Optional[List[dict]] = None,
                now: Optional[datetime] = None) -> dict:
    """The project's open run, opened now when there is none. More files join the open one."""
    now = now or datetime.now(timezone.utc)
    pid = str(project_id)
    for last in (False, False, False, False, True):
        run = await _joined(db, pid, company_id, by, source, read_after, files, now, last)
        if run:                             # else it ended, or another request wrote it, in this very moment
            break
    return run


async def _joined(db, pid: str, company_id: str, by, source: str, read_after: bool, files, now: datetime, last: bool) -> Optional[dict]:
    """begin(), once. None when the run was written since it was read: nothing was changed. `asks` counts what was
    asked of the run and what came for it, so a look that knew less cannot end it (end)."""
    run = await db[RUNS].find_one({"_id": pid})
    if not run or run.get("state") != OPEN:
        fresh = {"run_id": uuid.uuid4().hex, "company_id": str(company_id or ""), "opened_at": now, "by": by,
                 "source": source, "read_after": bool(read_after), "state": OPEN, "upload": None, "here": {}, "came": {},
                 "view": None, "bar": None, "promise": None, "notes": [], "shown": [], "known": None, "sending_over": False,
                 "seen": {}, "ended_at": None, "notified": False, "reading_asked": None, "questions_asked": None, "asks": 0, "settled": False,
                 "waits_told": None, "made": None, "never_came": _lost(run)}
        try:
            await db[RUNS].update_one({"_id": pid, "state": {"$ne": OPEN}}, {"$set": fresh}, upsert=not run)
        except DuplicateKeyError:           # opened by another request in the same moment
            pass
        run = await db[RUNS].find_one({"_id": pid})
    more: Dict[str, Any] = {}
    anew: Dict[str, str] = {}
    if read_after and not run.get("read_after"):
        more.update(read_after=True, by=by)
    elif by and not run.get("by"):          # opened by the server's own look, a moment before the person's word
        more["by"] = by
    if files is not None:
        had = _keyed((run.get("upload") or {}).get("files") or [])
        anew = plan_file_left_out.sent_again(run, had, _keyed(files))
        for key, f in _keyed(files).items():
            old = had.get(key) or {}
            had[key] = {**f, "sent": max(f["sent"], int(old.get("sent") or 0)) if old.get("size") == f["size"] else f["sent"],
                        "first": old.get("first") or now, "at": now}
        up = run.get("upload") or {}
        more["upload"] = {"files": list(had.values())[:MOST_FILES], "seen_at": now, "since": up.get("since") or now,
                          "sent_s": _sending_s(up) + _spoke_s(up.get("seen_at"), now)}
    same = {} if last else {"asks": run.get("asks")}
    got = await db[RUNS].update_one({"_id": pid, "run_id": run["run_id"], "state": OPEN, **same},
                                    {**({"$set": more} if more else {}), **({"$unset": anew} if anew else {}), "$inc": {"asks": 1}})
    return {**run, **more, "asks": int(run.get("asks") or 0) + 1} if got.matched_count or last else None


def _spoke_s(before: Any, now: datetime) -> float:
    """The seconds since the phone's last word, when it was sending all that time; 0 after a silence."""
    gap = (now - _when(before)).total_seconds() if _when(before) else 0.0
    return gap if 0 < gap <= UPLOAD_SILENT_S else 0.0


def _sending_s(up: dict) -> float:
    """How long files were on the wire. The hours between an upload that stopped and the next one are nobody's work: counted, they
    made the line so slow that the finished upload was half of the bar (2026-12-27)."""
    if up.get("sent_s") is not None:
        return float(up["sent_s"])
    first, last = _when(up.get("since")), _when(up.get("seen_at"))
    return min((last - first).total_seconds(), UPLOAD_SILENT_MOST_S) if first and last else 0.0


async def arrived(db, project_id: str, name: str, upload_id: str = "") -> None:
    """A file the phone was sending is saved: by the id of its upload, and counted by its name for a screen that
    gave no id. One write of its own fields, so the phone's next word about the files it sends cannot take it
    back; an upload answered twice counts once."""
    run = {"_id": str(project_id), "state": OPEN}
    one = {"$inc": {f"came.{_key(name)}": 1, "asks": 1}, "$unset": {f"never_came.{_key(name)}": "", f"left_out.{_key(name)}": ""}}
    if upload_id:
        run[f"here.{_key(upload_id)}"] = {"$ne": True}
        one["$set"] = {f"here.{_key(upload_id)}": True}
    await db[RUNS].update_one(run, one)


def _key(name: str) -> str:
    return hashlib.md5(str(name).encode("utf-8")).hexdigest()


async def keep(db, project_id: str, run: dict, fields: dict) -> None:
    await db[RUNS].update_one({"_id": str(project_id), "run_id": run["run_id"], "state": OPEN}, {"$set": fields})


async def end(db, project_id: str, run: dict, state: str, words: str, *, detail: str = "", gaps: bool = False,
              without: Tuple[str, ...] = (), now: Optional[datetime] = None) -> Optional[dict]:
    """The run is over: done, or stopped and why. The view when THIS call ended it, else None: another process did,
    or something was sent since `run` was read, and then it goes on. `gaps`: something that was sent is not in the
    results, and the words say what. `without`: the results that are not there."""
    now = now or datetime.now(timezone.utc)
    last = run.get("view") or {}
    done = state == "done"
    view = {**last, "run_id": run["run_id"], "state": state, "computed_at": _iso(now), "words": words, "detail": detail, "gaps": bool(gaps),
            "bar": 1.0 if done else last.get("bar") or 0.0, "ready_from": None, "ready_to": None, "ended_at": _iso(now),
            "steps": [dict(s, state="done") for s in last.get("steps") or []] if done else last.get("steps") or [],
            "parts": [dict(p, ready=p["key"] not in without, ready_from=None, ready_to=None) for p in last.get("parts") or []] if done
            else [dict(p, ready_from=None, ready_to=None) for p in last.get("parts") or []]}
    got = await db[RUNS].update_one({"_id": str(project_id), "run_id": run["run_id"], "state": OPEN, "asks": run.get("asks")},
                                    {"$set": {"state": state, "ended_at": now, "view": view, "notified": False}})
    return view if got.matched_count else None


def served(run: Optional[dict], now: datetime) -> Optional[dict]:
    """The view as a screen gets it. A view nobody has renewed says so: it is not dressed as a live one."""
    view = (run or {}).get("view")
    if not run:
        return None
    if not view:
        return {"run_id": run.get("run_id"), "state": "working", "bar": 0.0, "words": "Getting started", "detail": "",
                "step": None, "steps": [], "parts": [], "notes": [], "ready_from": None, "ready_to": None,
                "computed_at": None, "asleep": False, "missing": [], "reads_after": bool(run.get("read_after")),
                "sending": bool((run.get("upload") or {}).get("files"))}
    at = _when(view.get("computed_at"))
    asleep = run.get("state") == OPEN and (not at or (now - at).total_seconds() > STALE_S)
    gone = plan_file_left_out.of(run)
    return dict(view, asleep=asleep, server_time=_iso(now), missing=[n for n in view.get("missing") or [] if _key(n) not in gone],
                never_came=list(never_came(run).values()), left_out=plan_file_left_out.shown(run),
                asleep_words="The server is starting again. Nothing is lost; the work goes on by itself." if asleep else "")


def nobody_reads(view: dict, words: str) -> dict:
    """The served view while other servers should read and none is there (lib.reading_server): said by whoever is asked, as
    nobody renews it. No time, and nothing "is starting again". What waits for a person is still said."""
    if view.get("state") == "waiting":
        return dict(view, asleep=False, asleep_words="")
    return dict(view, words="Waiting for our turn", detail=words, ready_from=None, ready_to=None, no_end=True, asleep=False, asleep_words="",
                parts=[dict(p, ready_from=None, ready_to=None) for p in view.get("parts") or []])


# ── the paces of finished runs ──────────────────────────────────────────────

async def past_paces(db, project_id: str, runs_collection: str) -> dict:
    """What earlier runs took: this server's paces, and the reading steps of this job and of others."""
    rows = await db.plan_run_paces.find({}).sort("at", -1).to_list(20)      # by name: test_sorts_are_indexed reads it
    own: List[dict] = []
    others: List[dict] = []
    for d in await db[runs_collection].find(
            {"$or": [{"result": "ok"}, {"project_id": str(project_id)}]}).to_list(200):
        if str(d.get("project_id")) == str(project_id):
            own = [h for h in d.get("history") or [] if isinstance(h, dict)]
            if plan_eta.usable(d):
                own.append(plan_eta.run_summary(d))
        elif plan_eta.usable(d):
            others.append(plan_eta.run_summary(d))
    out = {k: [r[k] for r in rows if r.get(k)] for k in ("call_s", "open_s", "draw_s", "question_s")}
    return {**out, "own_runs": own[-plan_eta.KEEP_RUNS:], "other_runs": others}


def paces_of(facts: dict) -> Dict[str, float]:
    """What this run took, for the next: only what enough of it was seen of."""
    timed = [p for f in facts.get("files") or [] for p in f.get("timed") or [] if p.get("wait_s")]
    out: Dict[str, float] = {}
    if len(timed) >= 5:
        out["call_s"] = sum(p["wait_s"] for p in timed) / sum(p["calls"] + plan_eta.PAGE_BASE for p in timed)
        draws = [p["draw_s"] for p in timed if p.get("draw_s")]
        if draws:
            out["draw_s"] = sum(draws) / len(draws)
    work = sum(f.get("opened_work") or 0 for f in facts.get("files") or [])
    spent = sum(f.get("open_cpu_s") or 0 for f in facts.get("files") or [])
    if work > 3 and spent > 0:
        out["open_s"] = spent / work
    q = facts.get("questions") or {}
    if (q.get("done") or 0) >= 3 and q.get("spent_s"):
        out["question_s"] = float(q["spent_s"]) / q["done"]
    return {k: round(v, 3) for k, v in out.items()}


async def keep_paces(db, run: dict, facts: dict) -> None:
    got = paces_of(facts)
    if got:
        await db[PACES].update_one({"_id": run["run_id"]}, {"$set": {**got, "at": datetime.now(timezone.utc)}}, upsert=True)


# ── what is so right now ────────────────────────────────────────────────────

TURN_PAGES = 30
#: a job this old whose file has no row: the file is gone, not just saved (the rows are looked up before the jobs)
GONE_S = 60
#: how the queue records a reading that ended because a drawing was replaced or deleted under it
DRAWINGS_CHANGED = "drawings_changed"
#: the longest full reading measured, for another job's reading ahead of this one
READING_S = 25 * 60


def letter_of(name: str) -> str:
    """The discipline a file's name says, as the first letter of its sheet numbers."""
    words = re.findall(r"[a-z]+", str(name or "").lower())
    for w in words:
        if w in ("ar", "a", "arch", "architectural", "architecture"):
            return "a"
        if w in ("st", "s", "str", "struct", "structural", "structure", "sp", "ssp", "sd", "sprinkler"):
            return "s"
        if w in ("pl", "p", "plumbing"):
            return "p"
        if w in ("mh", "me", "m", "mep", "mech", "mechanical", "hvac"):
            return "m"
    return ""


def units_of(rows: List[tuple], known: Optional[Dict[str, dict]] = None) -> Dict[str, Any]:
    """What the reading will work on, from the files [(name, {pages, mb}, id of one read to its end)], before it has
    looked: pages by discipline and weight. `known` {id: {a, m, p, s, all}}: files whose sheets say it themselves
    (the sheets a newer drawing replaced are not in it); the name of a file says it for the others."""
    out: Dict[str, Any] = {"a": 0.0, "m": 0.0, "p": 0.0, "s": 0.0, "all": 0, "mb": 0.0, "tracks": 1}
    known = known or {}
    out["tracks"] = max(1, int((known.get("") or {}).get("tracks") or 1))
    for name, f, *rest in rows:
        n, letter = int(f.get("pages") or 0), letter_of(name)
        own = known.get(rest[0]) if rest and rest[0] else None
        if own is None and known and rest and rest[0]:
            continue                        # read, and not one sheet of it is in use
        if own and any(own.get(k) for k in "amps"):
            out["all"] += own["all"]
            out["mb"] += float(f.get("mb") or 0) * min(1.0, own["all"] / max(n, 1))
            for k in "amps":
                out[k] += own.get(k) or 0
            continue
        out["all"] += n
        out["mb"] += float(f.get("mb") or 0)
        for k, share in ({letter: 1.0} if letter else {"a": .4, "s": .2, "p": .2, "m": .2}).items():
            out[k] += n * share
    return out


def _once_each(rows: List[tuple], known: Dict[str, dict]) -> List[tuple]:
    """units_of's rows [(name, {pages, mb}, id, hash)]: of files with the same bytes one, the one that is in use."""
    out: List[tuple] = []
    seen = set()
    for row in sorted(rows, key=lambda x: x[2] not in known):
        if row[3] and row[3] in seen:
            continue
        seen.add(row[3])
        out.append(row[:3])
    return out


def _names(names: List[str], most: int = 3) -> str:
    """"AR.pdf", "AR.pdf and ST.pdf", "AR.pdf, ST.pdf, PL.pdf and 2 more"."""
    names = list(dict.fromkeys(names))
    if len(names) > most:
        return f"{', '.join(names[:most])} and {len(names) - most} more"
    return " and ".join(x for x in (", ".join(names[:-1]), names[-1]) if x) if names else ""


def _still_out(chosen: Dict[str, dict], here: dict, came: Dict[str, int], kept_as: dict, names: List[str],
               seen_at: Any, now: datetime, bps: float = 0.0) -> Tuple[List[dict], List[dict], int]:
    """(the chosen files that are not here, those of them that stopped coming, how many files were chosen in all).

    A FILE SENT AGAIN IS THE SAME FILE. The id of an upload lives in the memory of the screen that sends it, so
    after a reload, or from another phone, it has another one. A file that stopped coming is no longer waited for
    when a file of its name was sent after it: one for one, the same size first."""
    files, came = list(chosen.values()), dict(came)
    for f in files:                         # what came with an id is that file's own
        if f.get("id") and here.get(_key(f["id"])) and _key(f["name"]) in came:
            came[_key(f["name"])] -= 1
    waiting = []
    for f in files:
        if f.get("id"):
            there = here.get(_key(f["id"])) or f["id"] in kept_as
        else:                               # by its name: as many as came with it
            left = came.get(_key(f["name"]), 1 if f["name"] in names else 0)
            there, came[_key(f["name"])] = left > 0, left - 1
        if not there:
            waiting.append(f)

    def silent_s(f: dict) -> float:
        last = min((t for t in (_when(f.get("at")), _when(seen_at)) if t), default=now)
        return (now - last).total_seconds()
    began = lambda f: _when(f.get("first")) or now
    stands, gone = set(), set()             # files that already stand for an earlier one; files sent again
    for same_size in (True, False):
        for f in reversed([f for f in waiting if f.get("over") or silent_s(f) > SENT_AGAIN_S]):
            after = [g for g in files if g["name"] == f["name"] and id(g) not in stands and f.get("first") and began(g) > began(f)
                     and (g["size"] == f["size"] or not same_size)] if id(f) not in gone else []
            if after:
                stands.add(id(after[0]))
                gone.add(id(f))
            elif not same_size and id(f) not in gone and came.get(_key(f["name"]), 0) > 0:
                came[_key(f["name"])] -= 1      # it came, and the screen that sent it did not get to say so
                gone.add(id(f))
    waiting = [f for f in waiting if id(f) not in gone]
    rest = sum(f["size"] - f["sent"] for f in waiting if not f.get("over"))
    on_its_way = 2 * rest / bps if bps > 0 and any(0 < f["sent"] < f["size"] for f in waiting if not f.get("over")) else 0.0
    silent = min(UPLOAD_SILENT_S + on_its_way, max(UPLOAD_SILENT_S, UPLOAD_SILENT_MOST_S))
    return waiting, [f for f in waiting if f.get("over") or silent_s(f) > silent], len(files) - len(gone)


async def _place_among_readers(db, mine: dict, reading: Dict[str, Any], reading_left, readers: int) -> None:
    """The place in line, in the order the readings are really taken in, and when a reader is free for this one."""
    from lib import reading_server, run_queue
    line = await run_queue.place_in_line(db, mine)

    async def left(j: dict) -> Tuple[float, float]:
        got = await reading_left(j) if reading_left is not None else None
        return got or (float(reading_server.READING_SECONDS), 0.0)
    reading["ahead_s"], reading["ahead_var"] = reading_server.starts_in(
        [await left(j) for j in line["running"]], [await left(j) for j in line["before"]], readers)
    reading["place"] = 1 + len({str(j.get("project_id")) for j in line["before"]} - {str(mine.get("project_id"))})


async def _ahead(db, pid: str, company_id: str, ours: List[dict], left_pages: int, clocks_of) -> Tuple[float, float]:
    """(calls, MB) of other jobs' pages that will be read before ours are through. Companies take turns of
    TURN_PAGES; the same company's older files come first."""
    others = await db["plan_index_jobs"].find({"status": {"$in": ["queued", "running"]},
                                               "project_id": {"$ne": pid}}).to_list(500)
    if not others or not ours:
        return 0.0, 0.0
    first = min((_when(j.get("enqueued_at")) or datetime.now(timezone.utc)) for j in ours)
    clocks = await clocks_of([str(j["_id"]) for j in others])
    left: Dict[str, List[float]] = {}
    for j in others:
        if j.get("not_before") and _when(j["not_before"]) > datetime.now(timezone.utc) + timedelta(minutes=10):
            continue
        same = str(j.get("company_id") or "") == company_id
        if same and j.get("status") != "running" and (_when(j.get("enqueued_at")) or first) > first:
            continue
        weight = (clocks.get(str(j["_id"])) or {}).get("weight") or []
        n = max(int(j.get("pages_total") or 0) or len(weight) or 12, 1) - int(j.get("pages_done") or 0)
        mb = (sum(w[0] for w in weight) / len(weight)) if weight else plan_eta.MB_A_PAGE
        got = left.setdefault(str(j.get("company_id") or ""), [0.0, 0.0])
        got[0] += max(n, 0)
        got[1] += max(n, 0) * mb
    turns = max(1, -(-left_pages // TURN_PAGES))
    calls = mb = 0.0
    for company, (n, weight_mb) in left.items():
        take = n if company == company_id else min(n, turns * TURN_PAGES)
        calls += take * plan_eta.CALLS_GUESS
        mb += weight_mb * take / n if n else 0.0
    return calls, mb


def _is_drawing(row: dict) -> bool:
    """A file whose sheets the reading of the floor plans works on, once they are read."""
    return (str(row.get("name") or "").lower().endswith(".pdf") and not row.get("is_deleted") and not row.get("read_problem")
            and row.get("drawing_track") != "ignored"
            and not str((row.get("index_status") or {}).get("state") or "").startswith("skipped"))


def _twins(jobs: List[dict], clocks: Dict[str, dict], older: Dict[str, dict], kept: Dict[str, dict]) -> set:
    """The files whose bytes another file of the job has: its sheets are the same sheets, and its pages are copied in
    seconds and paid for once (server._plan_jobs_due, _copy_twin_pages). Not one a new reading was asked for."""
    def mark(fid: str) -> Optional[str]:
        return (clocks.get(fid) or older.get(fid) or {}).get("hash")
    has: Dict[str, str] = {}
    for fid, row in kept.items():
        if fid in older and _is_drawing(row) and mark(fid):
            has.setdefault(mark(fid), fid)
    out = set()
    for j in jobs:                          # in the order they are read
        fid = str(j["_id"])
        if not mark(fid) or j.get("status") == "failed":
            continue
        if mark(fid) in has and str(j.get("source") or "upload") in ("upload", "dropbox_sync", "service_back"):
            out.add(fid)
        else:
            has.setdefault(mark(fid), fid)
    return out


async def gather(db, project_id: str, run: dict, now: datetime, *, pass_state: Optional[dict] = None,
                 question_pages=None, paces: Optional[dict] = None, workers: int = 1, readings_at_once: int = 1,
                 service: Optional[dict] = None, set_units=None, reading_left=None, without_at=None, readers: int = 0) -> dict:
    """Everything look() needs, read from the queues and the page clocks. `service`: page_clock.SERVICE.said(), the
    reading service while it turns everybody away. `set_units()`: {file id: what the floor-plan reading works on in it}
    of the sheets already read. `reading_left(queue row)`: (seconds, variance) left of another job's reading. `without_at(since)`: when the work
    goes on without the sheets that were not answered since then. `readers`: how many readings all reading servers take
    together, where others than the web server read (lib.reading_server); 0 where it reads itself."""
    from lib import page_budget, page_clock
    pid, company_id = str(project_id), str(run.get("company_id") or "")
    opened = _when(run.get("opened_at")) or now

    async def clocks_of(ids: List[str]) -> Dict[str, dict]:
        rows = await db[page_clock.COLLECTION].find({"_id": {"$in": ids}}).to_list(500) if ids else []
        return {str(r["_id"]): r for r in rows}

    since_opened = lambda t: (_when(t) or opened) >= opened - timedelta(seconds=5)
    # THE FILES BEFORE THEIR JOBS: a file is saved with a mark (`to_index`) that goes when its job is there. Read in
    # this order, a file between the two is seen by one of them, and never taken for done.
    kept = {str(r["_id"]): r for r in await db["project_files"].find(
        {"project_id": pid}, {"name": 1, "size": 1, "is_deleted": 1, "to_index": 1, "upload_id": 1, "read_problem": 1,
                              "index_status": 1, "page_count": 1, "drawing_track": 1, "created_at": 1, "content_changed_at": 1}).to_list(5000)}
    kept_as = {r["upload_id"]: r for r in kept.values() if r.get("upload_id")}
    active = ("queued", "running")
    jobs = [j for j in await db["plan_index_jobs"].find({"project_id": pid}).to_list(2000)
            if (j.get("status") in active or since_opened(j.get("enqueued_at"))
                or (j.get("finished_at") and since_opened(j["finished_at"])))       # was at work when the run opened
            and not (kept.get(str(j["_id"])) or {}).get("is_deleted")]
    working = {str(j["_id"]) for j in jobs if j.get("status") in active}
    saved = {fid: r for fid, r in kept.items()
             if r.get("to_index") and fid not in working and not r.get("is_deleted") and not r.get("read_problem")}
    jobs = [j for j in jobs if str(j["_id"]) not in saved] + [
        {"_id": fid, "file_name": r.get("name"), "status": "queued", "company_id": company_id,
         "enqueued_at": (r["to_index"] or {}).get("at") if isinstance(r["to_index"], dict) else None}
        for fid, r in saved.items()]
    jobs.sort(key=lambda j: (j.get("status") == "queued", _when(j.get("enqueued_at")) or opened))
    clocks = await clocks_of([str(j["_id"]) for j in jobs])
    # THE DRAWINGS THAT WERE HERE BEFORE: nothing of them is indexed now, and the floor plans are read from them too
    ours = {str(j["_id"]) for j in jobs}
    before = [fid for fid, r in kept.items() if fid not in ours and _is_drawing(r)]
    older = {str(r["_id"]): r for r in await db[page_clock.COLLECTION].find(
        {"_id": {"$in": before}}, {"weight": 1, "hash": 1}).to_list(5000)} if before else {}
    older = {fid: older.get(fid) or {} for fid in before}
    twins = _twins(jobs, clocks, older, kept)
    files, names, there, keys, rows, events = [], [], [], [], [], []
    removed = (await db["plan_reading_files"].find_one({"project_id": pid}) or {}).get("removed") or {}
    unread = [str(r.get("name") or "A file") for r in kept.values()
              if r.get("read_problem") and not r.get("is_deleted")
              and since_opened(r.get("content_changed_at") or r.get("created_at"))]
    ended: List[Tuple[datetime, str]] = []          # drawings with sheets to read the plans from, and since when
    taken: List[Tuple[datetime, str]] = []          # ...and the ones deleted since they were read, and when
    index = {"open": False, "waiting": False, "name": None, "step": None, "opened": 0, "pages": 0, "read": 0, "all_pages": 0}
    limit_until = None
    deleted_names: List[str] = []
    left_pages, not_begun, side = 0, 0, plan_eta.PAGES_AT_ONCE
    for j in jobs:
        fid, name = str(j["_id"]), str(j.get("file_name") or "")
        clock = clocks.get(fid) or {}
        status = j.get("status")
        state = "running" if status == "running" else "queued" if status == "queued" else "over"
        if fid not in kept and (fid in removed or (_when(j.get("enqueued_at")) or now) < now - timedelta(seconds=GONE_S)):
            # DELETED BY A PERSON: nothing is missing from the numbers, nothing of it is counted, and one sent in its
            # place has its own row. `removed` is only kept until the next reading ends (server._record_reading_files):
            # after that it is gone all the same, as its row is
            if status == "done" and _when(removed.get(fid)):
                taken.append((_when(removed[fid]), name))
            deleted_names.append(name)
            names.append(name)
            continue
        f = page_clock.file_facts(clock, state=state, size=float(clock.get("size") or 4e6), now=now.timestamp())
        total = int(j.get("pages_total") or 0)
        n = f["pages"]
        if fid in twins:                    # none of its sheets is new: copied, but for what the first one lacks
            f.update(pages=0, mb=0.0, guessed=False)
            if not (clock.get("times") or (state == "running" and clock.get("begun_at"))):
                f.update(to_open=[], to_read=[], going=[])
        elif status == "failed" and not f["pages_read"]:
            f.update(pages=total, guessed=False)            # damaged: what was guessed of it are no sheets
        if state == "queued" and total and int(j.get("pages_done") or 0):      # it gave way part read
            left = max(total - int(j["pages_done"]), 0)
            f["to_read"] = f["to_read"][:left]
        if state == "queued" and j.get("wait_reason") == page_budget.WAIT_REASON and _when(j.get("not_before")) \
                and _when(j["not_before"]) > now:
            limit_until = _when(j["not_before"])
        row = kept.get(fid) or {}
        deleted = state == "over" and not row and status == "failed"
        if deleted:
            pass                            # a broken one deleted: nothing is missing from the numbers
        elif status == "failed" and not f["pages_read"]:
            unread.append(name)
        elif state == "over":
            if status in ("done", "failed") and _when(j.get("finished_at")) and row.get("drawing_track") != "ignored":
                ended.append((_when(j["finished_at"]), name))
        files.append(f)
        names.append(name)
        if not deleted:
            there.append(name)
        keys.append(row.get("upload_id") or (f"{name}|{int(row['size'])}" if row.get("size") else name))
        if name not in unread:
            rows.append((name, {**f, "pages": n, "mb": sum(w[0] for w in clock.get("weight") or []) or f["mb"]},
                         fid if state == "over" else None, clock.get("hash")))
        index["all_pages"] += f["pages"]
        did = f["pages"] if state == "over" and status != "failed" else max(int(j.get("pages_done") or 0), 0) if total else 0
        index["read"] += 0 if fid in twins else max(0, did - int(j.get("pages_lost") or 0))
        if state != "over":
            index["open"] = True
            left_pages += len(f["to_read"]) + len(f["going"])
            not_begun += len(f["to_read"])
        if state == "running":
            side = int(clock.get("side") or side)
            index.update(name=name, step=f.get("step"), opened=f["opened_pages"], pages=n)
            if int(j.get("attempts") or 0) > 1:
                events.append((f"restart:{fid}:{j.get('attempts')}",
                               "The server restarted. Nothing is lost: the sheets already read are kept."))
    # what the phone says it is sending and is not here yet
    up = run.get("upload") or {}
    chosen = _keyed(plan_file_left_out.still_sent(run, up.get("files") or []))
    began, seen, went = _when(up.get("since")), _when(up.get("seen_at")), sum(f["sent"] for f in up.get("files") or [])
    waiting, stopped, n_up = _still_out(chosen, run.get("here") or {}, run.get("came") or {}, kept_as, names, up.get("seen_at"), now,
                                        went / max(_sending_s(up), 5.0) if began and seen else 0.0)
    missing, coming = [f["name"] for f in stopped], [f for f in waiting if not any(f is g for g in stopped)]
    # a file of exactly the bytes' number of another one is taken for its copy until it is here (its content says then)
    sizes = {int(r.get("size") or 0) for r in kept.values() if not r.get("is_deleted")}
    for f in waiting:
        if any(f is g for g in coming):
            copy = f["size"] > 10_000 and f["size"] in sizes
            sizes.add(f["size"])
            pages = [] if copy else plan_eta.guess_file(f["size"] / 1e6)
            row = {"bytes": float(f["size"]), "bytes_left": float(f["size"] - f["sent"]), "guessed": not copy,
                   "to_open": pages, "to_read": pages, "pages": len(pages), "mb": sum(p["mb"] for p in pages)}
            files.append(row)
            names.append(f["name"])
            there.append(f["name"])
            keys.append(next(k for k, c in chosen.items() if c is f))
            if not copy:
                rows.append((f["name"], row, None, None))
            index["all_pages"] += len(pages)
    upload = {"files": n_up, "here": n_up - len(waiting), "sending": bool(coming), "missing": missing}
    sent = sum(f["sent"] if f in waiting else f["size"] for f in up.get("files") or [])
    calls, mb = await _ahead(db, pid, company_id, [j for j in jobs if j.get("status") in ("queued", "running")],
                             left_pages, clocks_of)
    index["waiting"] = calls > 0 and not any(j.get("status") == "running" for j in jobs)
    later = None                            # a page that is being read has its place in today's limit already
    if not_begun:
        try:
            later = page_budget.wait_for(not_begun, await page_budget.pages_left(db, company_id), await page_budget.limit_for(db, company_id), now)
        except Exception as e:
            log.warning("today's pages were not counted: %r", e)
    wait_s = max([0.0] + [(t - now).total_seconds() for t in (limit_until, later) if t])

    # the reading of the plans
    # THE READING TAKES EVERY DRAWING OF THE JOB, not only the ones this run brought in
    for fid in before:
        r, weight = kept[fid], older[fid].get("weight") or []
        n = len(weight) or int(r.get("page_count") or 0) or len(plan_eta.guess_file(float(r.get("size") or 4e6) / 1e6))
        rows.append((str(r.get("name") or ""), {"pages": n, "mb": sum(w[0] for w in weight) or n * plan_eta.MB_A_PAGE}, fid, older[fid].get("hash")))
    q_rows = await db["plan_run_queue"].find({"status": {"$in": ["queued", "running"]}, "kind": "read"}).to_list(200)
    mine = await db["plan_run_queue"].find_one({"_id": f"read:{pid}"}) or {}

    async def units() -> Dict[str, Any]:
        known: Dict[str, dict] = {}
        if set_units is not None and any(row[2] for row in rows):
            try:
                known = await set_units()
            except Exception as e:          # then the files' names and weights say it
                log.warning("what the reading works on is not known: %r", e)
        return units_of(_once_each(rows, known), known)
    # a reading that runs says it itself, once it has looked
    reading: Dict[str, Any] = {} if mine.get("status") == "running" and (pass_state or {}).get("units") else {"units": await units()}
    finished = _when(mine.get("finished_at"))
    outcome, again = None, None
    # A DRAWING THE READING DID NOT HAVE: still on its way, or read to its end after the reading began
    begun = _when(mine.get("started_at"))
    late = [n for t, n in ended if begun and t > begun] + [
        str(j.get("file_name") or "") for j in jobs if j.get("status") in active
        and (kept.get(str(j["_id"])) or {}).get("drawing_track") != "ignored"] + [
        f["name"] for f in coming]
    # ...and one it had that was deleted since: it reads nothing it cannot find again at its end (server lost_meanwhile)
    gone = [n for t, n in taken if begun and t > begun] if any(not r.get("is_deleted") for r in kept.values()) else []
    if mine.get("status") == "running":
        reading.update(state="running", spent_s=(now - begun).total_seconds() if begun else 0.0, **{"pass": pass_state or {}})
        if late or gone:
            again = {"state": "queued", "units": reading.get("units") or await units()}
        if gone:
            events.append((f"gone:{_iso(begun)}:{len(gone)}", f"{_names(gone)} {'was' if len(set(gone)) == 1 else 'were'} deleted while the floor "
                                                              "plans are being read. The floor plans may have to be read once more."))
        if int(mine.get("starts") or 0) > 1:
            events.append((f"again:read:{_iso(_when(mine.get('enqueued_at')))}:{mine.get('starts')}",
                           "The server restarted, so the floor plans are being read again from the start."))
    elif mine.get("status") == "queued":
        reading.update(state="queued")
    elif finished and finished >= opened and (late or gone or mine.get("error_type") == DRAWINGS_CHANGED) and run.get("read_after"):
        reading.update(state="queued")
        events.append((f"more:{_iso(finished)}", f"{_names(late)} came in after the floor plans were begun, so they are read "
                                                 f"once more with {'it' if len(set(late)) == 1 else 'them'}." if late else
                       f"{_names(gone) or 'A drawing'} was {'deleted' if gone else 'changed or deleted'} after the floor plans were begun, "
                       "so they are read once more."))
    elif finished and finished >= opened and (run.get("reading_asked") or not index["open"]):
        reading.update(state="done")
        outcome = mine.get("status")
    else:
        reading.update(state="queued" if run.get("read_after") else "off")
    if reading["state"] == "queued":
        ahead = ahead_var = 0.0
        for j in q_rows:
            if str(j.get("project_id")) == pid:
                continue
            if j.get("status") == "queued" and mine.get("status") == "queued" and \
                    (_when(j.get("enqueued_at")) or now) > (_when(mine.get("enqueued_at")) or now):
                continue
            spent = (now - _when(j["started_at"])).total_seconds() if j.get("status") == "running" and j.get("started_at") else 0
            left = await reading_left(j) if reading_left is not None else None
            left = left or plan_eta.reading_left(None, spent, READING_S)
            ahead, ahead_var = ahead + left[0], ahead_var + left[1]
        reading["ahead_s"] = ahead / max(1, readings_at_once)
        reading["ahead_var"] = ahead_var / max(1, readings_at_once) ** 2
        if readers and mine.get("status") == "queued":
            await _place_among_readers(db, mine, reading, reading_left, readers)

    # the picture questions
    asked = await db["plan_run_queue"].find_one({"_id": f"questions:{pid}"}) or {}
    questions: Dict[str, Any] = {"state": "later" if run.get("read_after") else "off", "pages": 0, "done": 0}
    # MADE FROM THE LAST READING: begun after it ended. Any others are of the reading before, whoever asked for them
    q_from = _when(asked.get("started_at")) or _when(asked.get("enqueued_at"))
    if asked.get("status") in ("queued", "running") and reading["state"] in ("done", "off"):
        questions.update(state="running", known=True)
        if question_pages is not None:
            total, done = await question_pages(pid, _when(asked.get("started_at")))
            begun = _when(asked.get("started_at"))
            questions.update(pages=total, done=done,
                             spent_s=(now - begun).total_seconds() if begun and asked.get("status") == "running" else 0.0)
    elif reading["state"] == "done" and run.get("read_after") and asked.get("finished_at") and q_from and finished \
            and q_from >= finished:
        questions.update(state="done", outcome=asked.get("status"))
    # THE SERVICE TURNS EVERYBODY AWAY: whoever has a sheet to be read waits for it, first in line or not
    if not service:                         # said by another server process that reads a file now
        away = [c["away"] for c in clocks.values() if c.get("away")]
        service = away[0] if away else None
    away_s = back_s = 0.0
    at = now.timestamp()
    # a sheet that is proven to be the one: asked for until then, and a moment more (page_clock.keep_refusal)
    stuck = max((float(r["until"]) + 60 for j in jobs if j.get("status") in active
                 for r in ((clocks.get(str(j["_id"])) or {}).get("refused") or {}).values() if r.get("until")), default=0.0)
    if service and left_pages and not service.get("others") and not limit_until and at - float(service["since"]) >= OUTAGE_S:
        index["away"], index["refused"] = float(service["since"]), int(service.get("pages") or 0)
        index["paused"] = bool(service.get("paused"))
        away_s = at - index["away"]
        named = service.get("named")        # a moment past it, we are only just asking again
        back_s = max(30.0, float(named) - at) if named and at < float(named) + 60 else 0.0
        unanswered = [_when(j["service_since"]) for j in jobs if j.get("status") in active and j.get("service_since")]
        if unanswered and without_at is not None:
            index["without_at"] = await without_at(min(unanswered))
            stuck = min(stuck, index["without_at"].timestamp()) if stuck else 0.0
            back_s = min(back_s, max(30.0, (index["without_at"] - now).total_seconds())) if back_s else 0.0
        if index["refused"] and stuck:
            index["stuck_at"], back_s = datetime.fromtimestamp(stuck, timezone.utc), max(30.0, stuck - at)
    # ...and the floor plans wait for a file that did not arrive, until a person does something
    asked_now = mine.get("status") in active
    held = missing if missing and run.get("read_after") and reading["state"] == "queued" and not asked_now else []
    if deleted_names:
        events.append((f"deleted:{len(deleted_names)}:{_names(deleted_names)}"[:200],
                       f"{_names(deleted_names)} {'was' if len(set(deleted_names)) == 1 else 'were'} deleted, so {'it is' if len(set(deleted_names)) == 1 else 'they are'} not read."))
    emptied = _names(deleted_names) if deleted_names and not (there or before or missing or coming or unread) else ""
    facts = {"files": files, "away_s": away_s, "back_s": back_s, "stuck_s": max(0.0, stuck - at) if stuck else 0.0, "upload": {"sent": sent, "seconds": _sending_s(up)},
             "workers": page_clock.side_by_side_opened(files, workers), "pages_at_once": side, "ahead_calls": calls, "ahead_mb": mb, "wait_s": wait_s, "reading": reading,
             "questions": questions, "paces": paces or {}, "again": again}
    unread = list(dict.fromkeys(unread))
    if missing:
        events.append((f"missing:{'|'.join(sorted(missing))}"[:200], f"{_names(missing)} did not arrive. Send {'it' if len(missing) == 1 else 'them'} again."))
    for name in unread:
        events.append((f"unread:{name}", f"{name} could not be read. The work goes on with the other drawings."))
    return {"facts": facts, "names": names, "there": there, "keys": keys, "events": events, "limit_until": limit_until, "upload": upload,
            "held": held, "never_came": list(never_came(run).values()), "emptied": emptied, "files_here": sum(1 for r in kept.values() if not r.get("is_deleted")),
            "index": index, "outcome": outcome, "unread": unread, "file_ids": [str(j["_id"]) for j in jobs]}
