"""What each drawing file weighs, and how long each of its pages took: what the time left is made from.

One document a file in `plan_page_times`: the weight of every page (found once, when the bytes are in
hand), how far the opening of the file is, and each finished page's own times. Bookkeeping only: nothing
here decides what is read, and nothing here can fail a file.
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import logging
import random
import re
import time
import zlib
from collections import Counter, deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

log = logging.getLogger(__name__)

COLLECTION = "plan_page_times"
WRITE_SECONDS = 5
_CHUNK = 1 << 20
#: no page measured held more than 66 MB; a stream that unpacks further is counted as this and left
_MOST = 400_000_000

#: calls a page of each kind makes: a scan 5, a page of plain text (a specification) none
SCAN, SPEC, DRAWING = 5.0, 0.0, 1.25


#: "/Name Do": a drawing placed here
_PLACED = re.compile(rb"/([^\s/<>\[\](){}%]+)\s+Do(?![^\s/<>\[\](){}%])")
_NAME = 200                                             # a name and its Do, cut by the end of a piece


def _unpacked(stream) -> tuple:
    """(bytes, text operators, {name: times placed}) of one content stream, counted in pieces and never held whole."""
    raw = getattr(stream, "_data", b"") or b""
    filters = stream.get("/Filter")
    filters = [str(f) for f in (filters if isinstance(filters, (list, tuple)) else [filters] if filters else [])]
    if filters[:1] == ["/ASCII85Decode"]:
        try:
            raw, filters = base64.a85decode(b"".join(raw.split()).split(b"~>")[0]), filters[1:]
        except ValueError:
            pass
    if filters != ["/FlateDecode"]:
        known = not filters                             # packed some other way: guessed, never too little
        return (len(raw) * (1 if known else 10), raw.count(b"Tj") + raw.count(b"TJ") + (0 if known else 1),
                Counter(_PLACED.findall(raw)) if known else Counter())
    size = marks = 0
    placed, tail = Counter(), b""
    z = zlib.decompressobj()
    data = raw
    while data and size < _MOST:
        try:
            out = z.decompress(data, _CHUNK)
        except zlib.error:
            break
        size += len(out)
        marks += out.count(b"Tj") + out.count(b"TJ")
        text, cut = tail + out, len(tail + out) - _NAME
        at = 0
        for m in _PLACED.finditer(text):
            if m.end() < len(text):                     # one that ends the piece may go on: it is met again
                placed[m.group(1)] += 1
                at = m.end()
        tail = text[max(at, cut, 0):]
        data = z.unconsumed_tail
        if not out and not data:
            break
    for name in _PLACED.findall(tail):
        placed[name] += 1
    return size, marks, placed


def _by_name(placed: Counter) -> Counter:
    """{a drawing's name as the page's list writes it: times placed}; one never seen placed counts once (`or 1`)."""
    out: Counter = Counter()
    for k, n in placed.items():
        out["/" + re.sub(r"#([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), k.decode("latin-1"))] += n
    return out


def _forms(resources, seen: Dict[Any, tuple], placed: Counter, depth: int = 0) -> tuple:
    """(bytes, text operators, pictures) of the drawings a page places in itself (form objects), which are parsed
    with it, each as often as it is placed. One used by many pages is unpacked once and counted on each."""
    size = marks = images = 0
    found = resources.get_object().get("/XObject") if resources is not None else None
    times = _by_name(placed) if found is not None else {}
    for name, ref in (found.get_object() if found is not None else {}).items():
        x = ref.get_object()
        if x.get("/Subtype") == "/Image":
            images += 1
        elif x.get("/Subtype") == "/Form":
            key = getattr(ref, "idnum", None) or id(x)
            if key not in seen:
                seen[key] = (0, 0, 0)                   # a form that places itself
                s, m, inside = _unpacked(x)
                more = _forms(x.get("/Resources"), seen, inside, depth + 1) if depth < 4 else (0, 0, 0)
                seen[key] = (s + more[0], m + more[1], more[2])
            n = times.get(str(name)) or 1
            size, marks, images = size + n * seen[key][0], marks + n * seen[key][1], images + seen[key][2]
    return min(size, _MOST), marks, images


def weigh(source) -> List[List[float]]:
    """[[MB of page content, expected calls]] for each page of a PDF (a path or a binary stream).
    [] when the file cannot be opened: the time is then guessed from the file's size."""
    import pypdf
    out: List[List[float]] = []
    seen: Dict[Any, tuple] = {}
    try:
        for page in pypdf.PdfReader(source).pages:
            size = marks = images = 0
            placed: Counter = Counter()
            try:
                got = page.get("/Contents")
                got = got.get_object() if got is not None else []
                for part in (got if isinstance(got, list) else [got]):
                    s, m, here = _unpacked(part.get_object())
                    size, marks = size + s, marks + m
                    placed.update(here)
                s, m, images = _forms(page.get("/Resources"), seen, placed)
                size, marks = size + s, marks + m
            except Exception:
                pass
            scan = not marks and images and size < 50_000
            out.append([round(size / 1e6, 3), SCAN if scan else DRAWING])
    except Exception as e:
        log.info("a file could not be weighed: %s", type(e).__name__)
        return []
    return out


async def save_weight(db, project_id: str, file_id: str, data: bytes) -> None:
    """Weigh a file whose bytes are in hand. Never raises."""
    import io
    try:
        pages = await asyncio.to_thread(weigh, io.BytesIO(data))
        await db[COLLECTION].update_one(
            {"_id": str(file_id)},
            {"$set": {"project_id": str(project_id), "weight": pages, "size": len(data),
                      "hash": hashlib.md5(data).hexdigest(), "begun_at": None, "opened": {}, "ever": {}, "going": {}, "refused": {},
                      "times": {}, "at": datetime.now(timezone.utc)}}, upsert=True)
    except Exception as e:
        log.warning("a file's weight was not kept: %r", e)


#: the paid calls made for the page being read in this task
_CALLS: contextvars.ContextVar = contextvars.ContextVar("plan_page_calls", default=None)


def count_calls() -> List[float]:
    """Begin counting this page's [calls, calls that were turned away or timed out, seconds waited for a service that
    turned us away, 1 when it was turned away in an outage]. Each page is read in its own task, so the counts of two
    pages never mix."""
    box = [0, 0, 0.0, 0]
    _CALLS.set(box)
    return box


def called() -> None:
    box = _CALLS.get()
    if box is not None:
        box[0] += 1


def turned_away() -> None:
    """The service said 'too many' (429), was overloaded, or did not answer in time."""
    box = _CALLS.get()
    if box is not None:
        box[1] += 1


def came_back(times: int) -> None:
    """Those refusals were of an outage that is over (Away.of_an_outage): no sign that we ask for too much at once."""
    box = _CALLS.get()
    if box is not None:
        box[1], box[3] = max(0, box[1] - times), 1


def paused(seconds: float) -> None:
    box = _CALLS.get()
    if box is not None:
        box[2] += max(0.0, seconds)


class Refused:
    """How one call was refused, over all its asks (kept while its page waits its turn: server._KEPT_PAGES)."""

    def __init__(self, page: Any = None):
        self.page = page or id(self)        # one page asked again by another reading of its file is the same page
        #: `own`: how often it was refused again though a call SENT AFTER a refusal of it (`mark`) was answered: the service
        #: was there, and not for this page
        self.own, self.since, self.times, self.until, self.mark = 0, None, 0, 0.0, None
        self.in_all = 0                     # ...and how many calls those were, over every time it stepped back
        self.beside = (0, 0)                # Away's (clean, came_back) at its first refusal
        self.sent_at = self.last = 0.0      # when it was sent, and refused, the last time
        self.ends: Optional[float] = None   # when it is given up at the latest, once it is proven that it is the page
        #: refused() said no. `later`: it may be asked again later (the service is busy). `of_page`: it is the page that is
        #: wrong, and that is proven; neither: it was asked for as long as we ask, and nobody knows
        self.later = self.of_page = False

    def goes_on(self, kept: Optional[dict], now: float) -> None:
        """What a server before this one knew of it (keep_refusal): a restart does not begin its time again."""
        if kept:
            self.since, self.in_all = now - max(0.0, time.time() - float(kept["since"])), int(kept.get("in_all") or 0)


class Away:
    """The reading service while it turns us away. A REFUSED CALL IS NOT BILLED, SO IT IS ASKED AGAIN, AND NOT GIVEN UP:
    after the pause the service asked for (Retry-After), else after growing ones, the same for every page under way.
    Before 2026-12-24 every sheet met in such a stretch was marked failed at once, and the floor plans were read
    without it.

    ONE REFUSAL IS NOT AN OUTAGE. While other calls are answered, a refused one waits only its own short pause,
    whatever pause it was told, and after OWN_MOST of them it steps back: the file goes on, and comes back to the page
    (`Refused.later`). Nobody waits behind it: a file that only waits gives way (server._index_pdf_file).

    WHO IS TO BLAME (2026-12-26). A PAGE ONLY WITH PROOF: PROOF calls sent after its refusal were answered and it was
    refused again, by a service that answers most others at once (proven). The last sheets of a set, met by an
    outage, have no such proof, and were given up as bad pages before. A proven page is given up after ALONE_S from its
    first refusal, with an error of its own (500, 502) after ERROR_S, or after OWN_MOST. IN ANY OTHER CASE IT IS THE
    SERVICE: the call is asked for GIVE_UP_S, past the hour the service named itself, and nobody checks a drawing for it
    (how long a file waits for that: server._index_pdf_file).
    Refused for the key or for money (401, 402, 403) it is ours to put right: `paused`, and asked seldom.

    WHEN IT IS BACK is known only while the service names a time at least as long as it has been away already
    (`named`, never cut). A short pause named again and again is no promise, and neither is one answer: away again
    before STEADY others, nothing is known until so many were given (`unsteady`)."""

    FIRST_S, MOST_S, GAP_S, LOOK_S, PAUSED_S = 5.0, 60.0, 2.0, 5.0, 300.0
    #: the first and the longest pause while no answer comes at all: such an ask may be billed, a refused one is not
    SILENT_S = (30.0, 900.0)
    GIVE_UP_S, ERROR_S, ALONE_S, OWN_MOST, PROOF, STALE_S = 12 * 3600.0, 1200.0, 7200.0, 5, 2, 900.0
    #: nobody answered for so long is an outage; so many answers without one, and it is back
    QUIET_S, STEADY = 20.0, 3
    #: a longer Retry-After is asked about once in this time all the same: an ask costs nothing
    TOLD_MOST_S = 3600.0

    def __init__(self, clock=time.monotonic, sleep=None, rand=random.random):
        self.clock, self.sleep, self.rand = clock, sleep or (lambda s: asyncio.sleep(s)), rand
        self.since: Optional[float] = None          # the first refusal since the last answer
        self.until, self.last, self.times, self.answers, self.waiting = 0.0, 0.0, 0, 0, 0
        self.told = False                           # `until` is the service's own word
        self.named: Optional[float] = None          # when it said it is back, whole, while that can be believed
        self._met: Dict[Any, Refused] = {}          # the pages refused since the last answer
        self._out: Dict[int, float] = {}            # the calls on their way now, and since when
        self.unsteady: Optional[float] = None       # it comes and goes, since then
        self._calm: Optional[int] = None            # answers since the last outage; None: there was none
        self._before = self._ended = 0.0            # when that one began and ended
        self._answered = 0.0                        # the last answer
        self._lost: Dict[str, tuple] = {}           # given up as bad: {number and bytes of a page: (since, when)}
        self._sent: deque = deque(maxlen=64)        # when the last calls that were answered had been sent
        self.clean = self.came_back = 0             # calls answered at once, and after they had been refused
        self.paused = self.silent = False           # the last refusal was for the key or money; was an answer that never came

    def _long_ago(self) -> bool:
        """Nobody has asked for a while: what was then says nothing about now."""
        return self.since is not None and self.clock() > max(self.last, self.until) + self.STALE_S

    def _over(self) -> None:
        self.since, self.until, self.times, self.told, self.named, self._met = None, 0.0, 0, False, None, {}
        self.paused = self.silent = False

    def proven(self, call: Refused) -> bool:
        """The service was there for the others, and not for this page. One that turns everybody away now and then is not."""
        return call.in_all >= self.PROOF and self.clean - call.beside[0] >= self.came_back - call.beside[1]

    def of_pages(self) -> bool:
        """It is the pages and not the service: every page refused since the last answer is proven to be the one."""
        return bool(self._met) and not self.paused and all(self.proven(c) for c in self._met.values())

    def answered_since(self, call: Refused) -> bool:
        """Somebody sent after `call` was answered: the service is there."""
        return any(t > call.sent_at for t in self._sent)

    def of_an_outage(self, call: Refused) -> bool:
        """`call` is answered, and was refused in the last outage only, one that is really over."""
        return call.since is not None and self.unsteady is None and self._before <= call.last <= self._ended

    def answered_at(self) -> Optional[float]:
        """The last answer to anybody, on the wall clock."""
        return time.time() - (self.clock() - self._answered) if self.answers else None

    @staticmethod
    def _same(call: Refused) -> str:
        """The page without its file (server._try_key: file, number, bytes)."""
        return str(call.page).partition(":")[2] or str(call.page)

    def sent(self, call: Refused) -> None:
        self._out[id(call)] = call.sent_at = self.clock()

    def back(self, call: Refused) -> None:
        self._out.pop(id(call), None)

    def _names(self, now: float, retry_after: Optional[float]) -> None:
        """The service's word on when it is back, before `until` is moved."""
        known = self.named is not None and now < self.named
        if retry_after is None:
            self.named = self.named if known else None
            return
        end = now + retry_after
        if known and end <= self.named + self.MOST_S:       # it keeps to its word, or is back sooner
            self.named = end if now >= self.until else max(self.named, end)
        else:
            self.named = end if retry_after >= now - self.since else None

    def answered(self, call: Optional[Refused] = None) -> None:
        now = self.clock()
        if call is not None and call.since is not None and self.since is not None and now - self.since >= self.QUIET_S \
                and call.sent_at > self.since:          # an outage ends: this very call was refused in it
            again = self._calm is not None and self._calm < self.STEADY
            self.unsteady = (self._before if self.unsteady is None else self.unsteady) if again else None
            self._before, self._ended, self._calm = self.since, now, 0
        if self._calm is not None:
            self._calm += 1
            if self._calm >= self.STEADY:
                self.unsteady = None
        self._over()
        self.answers += 1
        self._answered = now
        self._sent.append(now if call is None else call.sent_at)
        if call is not None and call.since is not None:
            self.came_back += 1
        else:
            self.clean += 1

    def refused(self, call: Refused, retry_after: Optional[float] = None, *, error: bool = False,
                paused: bool = False, silent: bool = False) -> bool:
        """Note one refusal. True: wait() and ask again; False: not now (`call.later`, `call.of_page`). `error`: it may be
        the page's own; `paused`: the key or money; `silent`: no answer came in time."""
        now = self.clock()
        if self._long_ago():
            self._over()
        self.last, self.since = now, now if self.since is None else self.since
        call.last = now
        self.paused, self.silent = paused, silent
        self._met[call.page] = call
        if call.since is None:
            call.since = now
            since, at = self._lost.get(self._same(call), (0.0, None))
            if at is not None and now - at <= self.ALONE_S:     # another section of it, or its second copy: known already
                call.since, call.in_all = since, self.PROOF
        if call.mark is None:
            call.beside, call.mark = (self.clean, self.came_back), now
        elif beside := sum(t > call.mark for t in self._sent):
            call.own, call.in_all, call.mark = call.own + 1, call.in_all + beside, now
        call.times += 1
        first, longest = self.SILENT_S if silent else (self.FIRST_S, self.MOST_S)
        grown = lambda n: min(first * 2 ** min(n - 1, 10), longest) * (0.8 + 0.4 * self.rand())
        call.until = now + grown(call.times)
        its_own = self.of_pages()
        most = (self.ERROR_S if error else self.ALONE_S) if its_own else max(
            self.GIVE_UP_S, min((self.named or 0.0) - call.since + self.STALE_S, 2 * self.GIVE_UP_S))
        left = most - (now - call.since)
        call.ends = call.since + (self.ERROR_S if error else self.ALONE_S) if self.proven(call) else None
        enough = call.own >= self.OWN_MOST and self.proven(call)
        if left <= 0 or call.own >= self.OWN_MOST:
            call.of_page = its_own if left <= 0 else error and enough
            call.later = left > 0 and not call.of_page
            if not call.later:
                self._met.pop(call.page, None)
            if call.of_page:
                self._lost[self._same(call)] = (call.since, now)
            return False
        self._names(now, None if paused else retry_after)
        if paused:                                  # nothing changes before somebody puts it right
            self.until, self.told = max(self.until, now + min(self.PAUSED_S, left)), False
            return True
        told = None if retry_after is None else min(max(retry_after, self.GAP_S), self.TOLD_MOST_S)
        if now >= self.until:                       # pages refused in one moment are one refusal
            self.times += 1
            self.until, self.told = now + min(grown(self.times) if told is None else told, left), told is not None
        elif told is not None:
            self.until, self.told = max(self.until, now + min(told, left)), True
        return True

    def closed(self) -> bool:
        """We would not ask it now: it turned us away, and the pause is not over."""
        return self.since is not None and not self._long_ago() and self.clock() < self.until

    async def wait(self, call: Optional[Refused] = None, leave=lambda: False) -> float:
        """Until the service may be asked again, or leave(); the seconds it took. One page asks first and the others a
        little after it: when it is refused too, they go on waiting. An answer to anybody ends the pause of all: then
        only the call's own is left. Looked at every LOOK_S."""
        began, place = self.clock(), self.waiting
        self.waiting += 1
        try:
            while not leave():
                until = self.until + place * self.GAP_S if self.since is not None else call.until if call else 0.0
                left = until - self.clock()
                if left <= 0 and self.silent and place and any(at > self.since for at in self._out.values()):
                    left = self.LOOK_S              # one of us asks already, and it takes minutes to know
                if left <= 0:
                    break
                await self.sleep(min(left, self.LOOK_S))
        finally:
            self.waiting -= 1
        return self.clock() - began

    def said(self) -> Optional[Dict[str, Any]]:
        """{since, until, told, named, others, pages, paused} on the wall clock while the service turns us away, else None.
        `until`: we ask again then; `told`: because it said so. `named`: when it said it is back, whole, or None when
        that is not known. `others`: calls sent before the first refusal are still being answered, so it is one page
        that is refused. `pages`: how many get no answer, when it is about them and not the service."""
        if self.since is None or self._long_ago():
            return None
        now, wall = self.clock(), time.time()
        return {"since": round(wall - (now - self.since), 1), "until": round(wall + self.until - now, 1), "told": self.told,
                "named": None if self.named is None else round(wall + self.named - now, 1),
                "others": any(at <= self.since for at in self._out.values()), "paused": self.paused,
                "pages": len(self._met) if self.of_pages() else 0}

    def for_the_bar(self) -> Optional[Dict[str, Any]]:
        """said(); and while it only answers now and then, that it is away and nobody knows until when."""
        now, got = self.clock(), self.said()
        if self.unsteady is None or now - max(self._answered, self.last) > self.STALE_S:
            return got
        return {"until": round(time.time(), 1), "told": False, "pages": 0, "paused": False, **(got or {}), "named": None, "others": False,
                "since": round(time.time() - (now - self.unsteady), 1)}


#: one service, one process: what one page learns every page knows
SERVICE = Away()


async def refusal_kept(db, file_id: str, page: int, file_hash: str) -> Optional[dict]:
    """How this page was refused before the server was started again: {since, in_all}. Never raises."""
    try:
        row = await db[COLLECTION].find_one({"_id": str(file_id)}, {f"refused.{int(page)}": 1}) or {}
        got = (row.get("refused") or {}).get(str(int(page))) or {}
        return got if got.get("hash") == file_hash and got.get("since") else None
    except Exception as e:
        log.warning("an earlier refusal was not looked up: %r", e)
        return None


async def keep_refusal(db, file_id: str, page: int, file_hash: str, call: Optional[Refused]) -> None:
    """Since when a page is refused, for the server that may come after this one, and until when it is asked for once it is
    proven to be the page (`until`), for the time that is told; None: it is answered, or given up.
    Never raises."""
    field = f"refused.{int(page)}"
    try:
        await db[COLLECTION].update_one({"_id": str(file_id)}, {"$unset": {field: ""}} if call is None else {"$set": {field: {
            "hash": file_hash, "since": round(time.time() - (SERVICE.clock() - call.since), 1), "in_all": call.in_all,
            "until": None if call.ends is None else round(time.time() + call.ends - SERVICE.clock(), 1)}}})
    except Exception as e:
        log.warning("a refusal was not kept: %r", e)


async def forget_refusals(db, file_id: str) -> None:
    """The file is read to its end. Never raises."""
    try:
        await db[COLLECTION].update_one({"_id": str(file_id)}, {"$unset": {"refused": ""}})
    except Exception as e:
        log.warning("refusals were not forgotten: %r", e)


class SideBySide:
    """How many pages are read at once: `most`, one fewer after a page the service turned away (never under
    one), and one more again after `calm` pages in a row without trouble."""

    def __init__(self, most: int, calm: int = 4):
        self.most, self.calm, self.now, self._good = max(1, int(most)), calm, max(1, int(most)), 0

    def page(self, trouble: bool) -> int:
        if trouble:
            self.now, self._good = max(1, self.now - 1), 0
        else:
            self._good += 1
            if self._good >= self.calm and self.now < self.most:
                self.now, self._good = self.now + 1, 0
        return self.now


class FileClock:
    """The times of one file while it is read. Methods are safe from any thread and never raise."""

    def __init__(self, db, project_id: str, file_id: str, clock=time.time):
        self.db, self.pid, self.fid, self.now = db, str(project_id), str(file_id), clock
        self.fields: Dict[str, Any] = {}
        self.began: Dict[int, float] = {}
        self.fresh, self.at0 = False, 0.0

    def _set(self, **fields) -> None:
        self.fields.update({k.replace("__", "."): v for k, v in fields.items()})

    def start(self, total: int, todo: Sequence[int]) -> None:
        self.fresh, self.at0 = True, self.now()
        self._set(total=int(total), todo=[int(p) for p in todo], opened={}, open_s=0.0, step="open",
                  going={}, begun_at=self.now(), away=None)
        self._opened: Dict[str, float] = {}

    def opened(self, page: int, seconds: float) -> None:
        self._opened[str(int(page))] = round(float(seconds), 2)
        self._set(opened=dict(self._opened), opened_at=self.now(), **{f"ever__{int(page)}": True})

    def known(self, hints: Dict[int, float]) -> None:
        """The file is open: how many calls each page is expected to make."""
        self._set(step="pages", open_s=round(self.now() - self.at0, 1), hints={str(k): v for k, v in hints.items()})

    def side_by_side(self, n: int) -> None:
        self._set(side=int(n))

    def page_began(self, page: int) -> None:
        self.began[page] = self.now()
        self._set(going={str(p): t for p, t in self.began.items()})

    def page_ended(self, page: int, *, calls: int = 0, draw_s: float = 0.0, wait_s: float = 0.0,
                   read: bool = True) -> None:
        self.began.pop(page, None)
        self._set(going={str(p): t for p, t in self.began.items()})
        if read:
            self.fields[f"times.{int(page)}"] = {"calls": int(calls), "draw_s": round(draw_s, 2),
                                                 "wait_s": round(wait_s, 2), "at": self.now()}

    async def write(self) -> None:
        fields, self.fields = self.fields, {}
        if not fields:
            return
        try:
            await self.db[COLLECTION].update_one(
                {"_id": self.fid}, {"$set": dict(fields, project_id=self.pid, at=datetime.now(timezone.utc))},
                upsert=True)
        except Exception as e:
            log.warning("page times not kept: %r", e)

    async def keep_writing(self) -> None:
        """While a file is read: its times are written every few seconds."""
        told = None
        while True:
            await asyncio.sleep(WRITE_SECONDS)
            away = SERVICE.for_the_bar()
            if away or told:
                self._set(away=away)
            told = away
            await self.write()

    async def close(self) -> None:
        self.began = {}
        self._set(going={}, away=None)
        await self.write()


def side_by_side_opened(files: Sequence[Dict[str, Any]], workers: int) -> float:
    """How many pages were really opened side by side in this run (memory may allow fewer than there are processes):
    their processor seconds over the clock's. Three quarters of `workers` until enough was seen."""
    if workers <= 1:
        return 1
    # while a file is being opened the pages under way are half done, on average, and not counted yet
    cpu = sum((f.get("open_cpu_s") or 0) * (1 + (workers - 1) / 2 / max(1, f.get("opened_pages") or 1) * bool(f.get("opening")))
              for f in files if f.get("open_wall_s"))
    wall = sum(f.get("open_wall_s") or 0 for f in files)
    if wall <= 0:
        return 0.75 * workers
    trust = wall / (wall + 40.0)
    return min(float(workers), max(1.0, trust * cpu / wall + (1 - trust) * 0.75 * workers))


def file_facts(row: Optional[dict], *, state: str, size: float, now: float) -> Dict[str, Any]:
    """One stored file as lib.plan_eta reads it. state: queued | running | over."""
    from lib import plan_eta
    row = row or {}
    out: Dict[str, Any] = {"bytes": float(size or 0), "bytes_left": 0.0}
    times = row.get("times") or {}
    out["timed"] = [{"calls": t.get("calls") or 0, "wait_s": t.get("wait_s") or 0, "draw_s": t.get("draw_s") or 0,
                     "at": t.get("at") or 0} for t in times.values()]
    out["read_units"] = sum((t.get("calls") or 0) + plan_eta.PAGE_BASE for t in times.values())
    weight = row.get("weight") or []
    if not weight:
        weight = [[p["mb"], p["calls"]] for p in plan_eta.guess_file(float(size or 0) / 1e6)]
        total = int(row.get("total") or 0)
        if total:
            mb = sum(w[0] for w in weight) / total
            weight = [[mb, plan_eta.CALLS_GUESS]] * total
        out["guessed"] = not total
    n = len(weight)
    opened = {int(p): float(s) for p, s in (row.get("opened") or {}).items()} if row.get("begun_at") else {}
    out["pages"], out["mb"] = n, sum(w[0] for w in weight)
    out["opened_work"] = sum(plan_eta.open_work(weight[p - 1][0]) for p in opened if 0 < p <= n)
    # A FILE OPENED AGAIN (it gave way, or the server restarted) IS NO PROGRESS: each page counts once in the bar
    once = {int(p) for p in row.get("ever") or {}} | set(opened)
    out["opened_once"] = sum(plan_eta.open_work(weight[p - 1][0]) for p in once if 0 < p <= n)
    out["opened_pages"], out["open_cpu_s"] = len(opened), sum(opened.values())
    out["pages_read"] = len(times)
    if opened:
        over = float(row.get("open_s") or 0)
        out["open_wall_s"] = over or max(0.0, float(row.get("opened_at") or 0) - float(row["begun_at"]))
        out["opening"] = not over
    if state == "over":
        return dict(out, over=True, to_open=[], to_read=[], going=[], not_opened=0)
    here = state == "running" and bool(row.get("begun_at"))
    todo = [int(p) for p in row["todo"]] if here and row.get("todo") is not None else list(range(1, n + 1))
    hints = row.get("hints") or {} if here else {}
    going = {int(p): float(t) for p, t in (row.get("going") or {}).items()} if here else {}
    out["to_open"] = ([{"mb": w[0]} for i, w in enumerate(weight, 1) if i not in opened]
                      if not (here and row.get("step") == "pages") else [])
    since = float(row.get("begun_at") or 0)
    ended = {int(p) for p, t in times.items() if not here or (t.get("at") or 0) >= since}
    calls = lambda p: float(hints.get(str(p), weight[p - 1][1] if p <= n else plan_eta.CALLS_GUESS))
    out["to_read"] = [{"calls": calls(p)} for p in todo if p not in going and p not in ended]
    out["going"] = [{"calls": calls(p), "spent_s": max(0.0, now - t)} for p, t in going.items()]
    out["not_opened"] = n - sum(1 for p in once if 0 < p <= n)
    out["step"] = row.get("step") if here else None
    if out["step"] == "open" and not out["not_opened"]:
        out["step"] = "pages"
    return out
