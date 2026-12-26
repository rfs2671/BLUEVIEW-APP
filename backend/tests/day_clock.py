"""Whole days of drawing sets in seconds: the real server (upload, index worker, run queue, set run) on a clock that
jumps to the next thing to happen, a stand-in reading service, the fake database.

    async def day(d):
        a = await d.company("co-a"); d.start()
        await d.send("co-a", a, [("AR.pdf", 12)]); await asyncio.sleep(3600); view = await d.bar("co-a", a)
    day_clock.run(day, answer)

`answer(page, nth ask of the page, now) -> (status | "connect" | "timeout", headers, seconds)`: what the service does.
Nothing here waits on the wall clock, and nothing outside run() sees the other time."""
from __future__ import annotations

import asyncio
import base64
import collections
import contextlib
import copy
import datetime as _d
import logging
import selectors
import sys
import time
from datetime import datetime, timezone
from unittest.mock import patch

import anyio.to_thread
import httpx
import plan_run_harness as H
from plan_run_harness import server

from lib import drawing_files, page_clock, plan_extract

_Real = _d.datetime


class _Clock:
    def __init__(self):
        self.began, self.t = time.time(), 0.0


class _Selector(selectors.SelectSelector):
    def __init__(self, clock):
        super().__init__()
        self.clock = clock

    def select(self, timeout=None):
        got = super().select(0)
        if not got and timeout is None:
            raise RuntimeError("nothing will ever happen")
        if not got and timeout > 0:
            self.clock.t += timeout
        return got


class _Loop(asyncio.SelectorEventLoop):
    def __init__(self, clock):
        super().__init__(_Selector(clock))
        self.clock = clock

    def time(self):
        return 1000.0 + self.clock.t

    def run_in_executor(self, _executor, fn, *a):       # no thread: it would live in the other time
        f = self.create_future()
        try:
            r = fn(*a)
        except BaseException as e:                      # noqa: B036 - given to the one who waits
            f.set_exception(e)
        else:
            f.set_result(r)
        return f


def _datetime(clock):
    class Meta(type):
        def __instancecheck__(cls, o):
            return isinstance(o, _Real)

    class Now(_Real, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):
            return _Real.fromtimestamp(clock.began + clock.t, tz)

        @classmethod
        def utcnow(cls):
            return _Real.fromtimestamp(clock.began + clock.t, timezone.utc).replace(tzinfo=None)
    return Now


async def _extract(*, image_b64, vlm_call, **kw):
    """One call a page. As the real extractor: a call that failed is a flag, not an error."""
    fields, flags = copy.deepcopy(plan_extract.EMPTY_FIELDS), {}
    try:
        await vlm_call(image_b64, "read", 16)
        fields["sheet_title"] = base64.b64decode(image_b64).decode()
    except Exception as e:
        flags["title_block"] = [plan_extract._call_failed_flag(e)]
    return {"fields": fields, "flags": flags, "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}


async def _in_line(fn, *a, **_k):
    """What the web server gives to a thread (a big upload is written to disk there) is done here, as run_in_executor:
    the clock cannot see a thread at work and would jump over hours of the day while it writes."""
    return fn(*a)


class Day:
    def __init__(self, clock, answer, read_s=300.0):
        self.clock, self.answer, self.read_s = clock, answer, read_s
        self.db, self.r2, self.pages = H.YieldingDB(), H.FakeR2(), {}
        self.posts, self.asked, self.paid = [], collections.Counter(), collections.Counter()
        self.readings, self.tasks = [], []
        #: what the stand-in reading is said to have made (it stores no rows); None: the server looks for itself
        self.made = {"made": ["lists", "3D building", "problems to check"], "lacking": [], "counted": True}

    @property
    def now(self) -> float:
        return self.clock.t

    def away(self):
        return page_clock.Away(clock=lambda: 1000.0 + self.clock.t, rand=lambda: .5)

    # ── the service ──
    def client(self, *a, timeout=None, **k):
        day = self

        class _Http:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, json=None, **kw):
                page = base64.b64decode(json["messages"][0]["content"][0]["image_url"]["url"].split(",")[1]).decode()
                code, head, seconds = day.answer(page, day.asked[page], day.now)
                day.asked[page] += 1
                day.posts.append((day.now, page, code))
                if code == "timeout":
                    await asyncio.sleep(timeout or 600)
                    raise httpx.ReadTimeout("slow")
                await asyncio.sleep(seconds)
                if code == "connect":
                    raise httpx.ConnectError("no route")
                day.paid[page] += code == 200

                class _Response:
                    status_code, headers, text = code, head, "busy"

                    def json(self):
                        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
                return _Response()
        return _Http()

    # ── the reading and the questions, which have tests of their own ──
    async def _reading(self, pid, actor=None, progress=None):
        self.readings.append((self.now, pid, len({(d["file_id"], d["page_number"]) for d in self.db.document_page_index.docs
                                                  if d["project_id"] == pid and d.get("page_complete")})))
        await asyncio.sleep(self.read_s)
        return {"written": 3}

    async def _questions(self, pid):
        await asyncio.sleep(60)
        return {}

    @contextlib.contextmanager
    def patched(self):
        async def said(v):
            return v
        look = server._set_run_made
        now = _datetime(self.clock)
        with contextlib.ExitStack() as st:
            st.enter_context(patch.object(time, "monotonic", lambda: 1000.0 + self.clock.t))
            st.enter_context(patch.object(time, "time", lambda: self.clock.began + self.clock.t))
            for name, m in list(sys.modules.items()):
                if m is not None and (name in ("server", "plan_run_harness") or name.startswith(("lib.", "jwt."))) \
                        and getattr(m, "datetime", None) is _Real:
                    st.enter_context(patch.object(m, "datetime", now))
            for p in H.indexer_patches(self, self.r2, self.pages):
                st.enter_context(p)
            for target, name, value in (
                    (page_clock, "SERVICE", self.away()), (server, "db", self.db),
                    (anyio.to_thread, "run_sync", _in_line),
                    (server, "_render_pdf_page", lambda path, n, dpi: open(path, "rb").read() + b"|%d" % n),
                    (plan_extract, "extract_page", _extract), (server, "_plan_glyph_pass", self._reading),
                    (server, "_set_run_made", lambda p: said(self.made) if self.made else look(p)),
                    (server, "_spot_prepare", self._questions), (server, "_spot_blockers", lambda p: said({})),
                    (server, "_no_usable_pages", lambda p, **k: said(None)), (server, "_unkept_copy_refusal", lambda p: said(None)),
                    (drawing_files, "refused_at_the_door", lambda b: None), (server, "_enqueue_sheet_tiles", lambda *a, **k: said("off")),
                    (server, "_warm_takeoff_summary", lambda p: said(None)), (server, "POPPLER_OK", True)):
                st.enter_context(patch.object(target, name, value))
            st.enter_context(patch.dict("os.environ", {"PLAN_OPEN_WORKERS": "0"}))
            self.forget()
            level = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            try:
                yield self
            finally:
                logging.disable(level)
                self.forget()

    @staticmethod
    def forget():
        server.auth_rate_limiter.reset()
        H.forget_memory()
        for name in ("_SET_RUN_PACES", "_SET_RUN_UNITS", "_SWITCH_LOCKS"):
            getattr(server, name, {}).clear()

    # ── the people and the server process ──
    def start(self):
        async def ticks():
            while True:
                await server._run_tick()
                await asyncio.sleep(10)
        self.tasks = [asyncio.create_task(server._plan_index_worker()), asyncio.create_task(ticks())]
        server._PLAN_INDEX_WORKER_TASK = self.tasks[0]

    async def killed(self):
        """The process is gone at once, as in a crash; the next one starts."""
        await H.die(self.db)
        page_clock.SERVICE = self.away()
        self.start()

    async def company(self, co):
        self.client_ = getattr(self, "client_", None) or H.Client()
        H.add_user(self.db, f"{co}@t.test", co)
        pid = H.add_project(self.db, co)
        await self.ask(co, "GET", "/api/projects")
        return pid

    async def ask(self, co, method, path, **kw):
        return await self.client_.request(f"{co}@t.test", method, path, **kw)

    async def send(self, co, pid, files, tag="1", read_after=True, arrive=None):
        """files [(name, pages[, bytes that say what it is])], chosen together and sent one after the other; `arrive`:
        the names that get here (all). -> the ids of the ones that did."""
        rows = []
        for name, pages, *data in files:
            data = data[0] if data else b"%PDF-" + f"{co}/{name}/{tag}".encode()
            self.pages[data] = pages
            rows.append((name, data, {"name": name, "size": len(data), "sent": 0, "id": f"up-{co}-{name}-{tag}"}))
        r = await self.ask(co, "POST", f"/api/projects/{pid}/plan-set-run/sending", json={"read_after": read_after, "files": [x[2] for x in rows]})
        assert r.status_code == 200, r.text
        ids = []
        for name, data, said in rows:
            if arrive is not None and name not in arrive:
                continue
            r = await self.ask(co, "POST", f"/api/projects/{pid}/upload-file", files={"file": (name, data, "application/pdf")}, data={"upload_id": said["id"]})
            assert r.status_code == 200, r.text
            ids.append(r.json()["id"])
        return ids

    async def bar(self, co, pid):
        return (await self.ask(co, "GET", f"/api/projects/{pid}/plan-set-run")).json()["run"]

    def left(self, view):
        """(low, high) seconds from now on the screen, None when no time is said"""
        if not view.get("ready_from"):
            return None
        return tuple(datetime.fromisoformat(view[k]).timestamp() - self.clock.began - self.now for k in ("ready_from", "ready_to"))

    async def over(self, co, pid, most=6 * 3600, step=60.0):
        """The bar's last word: the first look at which it does not work any more."""
        end = self.now + most
        while self.now < end:
            await asyncio.sleep(step)
            view = await self.bar(co, pid)
            if view and view["state"] != "working":
                return view
        raise AssertionError(f"not over after {most} s: {view and (view['state'], view['words'], view['detail'])}")

    def job(self, name):
        return next(j for j in self.db["plan_index_jobs"].docs if j["file_name"] == name)

    def ended(self, name):
        """seconds from the start of the day to the end of a file's reading"""
        return self.job(name)["finished_at"].timestamp() - self.clock.began


def run(go, answer=None, **kw):
    clock = _Clock()
    day = Day(clock, answer or (lambda page, n, now: (200, {}, 30)), **kw)
    loop = _Loop(clock)
    with day.patched():
        try:
            return loop.run_until_complete(go(day))
        finally:
            tasks = asyncio.all_tasks(loop)
            for t in tasks:
                t.cancel()
            loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            loop.close()
            server._PLAN_INDEX_WORKER_TASK = None
