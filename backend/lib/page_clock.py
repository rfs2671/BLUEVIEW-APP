"""What each drawing file weighs, and how long each of its pages took: what the time left is made from.

One document a file in `plan_page_times`: the weight of every page (found once, when the bytes are in
hand), how far the opening of the file is, and each finished page's own times. Bookkeeping only: nothing
here decides what is read, and nothing here can fail a file.
"""
from __future__ import annotations

import asyncio
import base64
import contextvars
import logging
import re
import time
import zlib
from collections import Counter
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


def _times(placed: Counter, name: str) -> int:
    """How often a form is placed; one that is never seen placed counts once."""
    return sum(n for k, n in placed.items() if "/" + re.sub(
        r"#([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), k.decode("latin-1")) == name) or 1


def _forms(resources, seen: Dict[Any, tuple], placed: Counter, depth: int = 0) -> tuple:
    """(bytes, text operators, pictures) of the drawings a page places in itself (form objects), which are parsed
    with it, each as often as it is placed. One used by many pages is unpacked once and counted on each."""
    size = marks = images = 0
    found = resources.get_object().get("/XObject") if resources is not None else None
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
            n = _times(placed, str(name))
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
            {"$set": {"project_id": str(project_id), "weight": pages, "size": len(data), "opened": {}, "going": {},
                      "times": {}, "at": datetime.now(timezone.utc)}}, upsert=True)
    except Exception as e:
        log.warning("a file's weight was not kept: %r", e)


#: the paid calls made for the page being read in this task
_CALLS: contextvars.ContextVar = contextvars.ContextVar("plan_page_calls", default=None)


def count_calls() -> List[int]:
    """Begin counting this page's [calls, calls that were turned away or timed out]. Each page is read in its
    own task, so the counts of two pages never mix."""
    box = [0, 0]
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
                  going={}, begun_at=self.now())
        self._opened: Dict[str, float] = {}

    def opened(self, page: int, seconds: float) -> None:
        self._opened[str(int(page))] = round(float(seconds), 2)
        self._set(opened=dict(self._opened), opened_at=self.now())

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
        while True:
            await asyncio.sleep(WRITE_SECONDS)
            await self.write()

    async def close(self) -> None:
        self.began = {}
        self._set(going={})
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
    out["opened_pages"], out["open_cpu_s"] = len(opened), sum(opened.values())
    out["pages_read"] = len(times)
    if opened:
        over = float(row.get("open_s") or 0)
        out["open_wall_s"] = over or max(0.0, float(row.get("opened_at") or 0) - float(row["begun_at"]))
        out["opening"] = not over
    if state == "over":
        return dict(out, over=True, to_open=[], to_read=[], going=[])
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
    out["step"] = row.get("step") if here else None
    return out
