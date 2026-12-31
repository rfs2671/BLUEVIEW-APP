"""Shared by the plan-run tests: a fake Mongo that INTERLEAVES, the real app
over ASGI, a process that dies, and a plan-index run that pays at the HTTP
boundary.

YieldingDB is tests/async_fake_mongo with what a race or a queue needs:
every operation yields to the event loop first and then applies with no await
in between (a real server applies one document operation atomically), a
duplicate _id raises DuplicateKeyError, and $inc / $setOnInsert / upsert /
sort work.
"""
from __future__ import annotations

import asyncio
import copy
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
for p in (str(BACKEND), str(BACKEND / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
for k, v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"),
             ("JWT_SECRET", "smoke_test_secret"), ("APP_BASE_URL", "https://app.levelog.com")):
    os.environ.setdefault(k, v)

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402
from pymongo.errors import BulkWriteError, DuplicateKeyError  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeCollection, AsyncFakeDB, _Result, matches  # noqa: E402


class _SortedCursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for k, d in reversed(keys):
            self._docs.sort(key=lambda r: (r.get(k) is not None, r.get(k) if r.get(k) is not None else 0),
                            reverse=d < 0)
        return self

    def limit(self, n):
        self._docs = self._docs[:n] if n else self._docs
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    async def to_list(self, n=None):
        await asyncio.sleep(0)
        return [copy.deepcopy(d) for d in self._docs]

    def __aiter__(self):
        self._it = iter([copy.deepcopy(d) for d in self._docs])
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration


class YieldingCollection(AsyncFakeCollection):
    def find(self, flt=None, projection=None, **kw):
        cur = _SortedCursor([d for d in self.docs if matches(d, flt)])
        if kw.get("sort"):
            cur.sort(kw["sort"])
        return cur

    async def find_one(self, flt=None, projection=None, sort=None, **kw):
        await asyncio.sleep(0)
        rows = [d for d in self.docs if matches(d, flt)]
        if sort:
            rows = _SortedCursor(rows).sort(sort)._docs
        return copy.deepcopy(rows[0]) if rows else None

    async def count_documents(self, flt=None, **kw):
        await asyncio.sleep(0)
        return sum(1 for d in self.docs if matches(d, flt))

    #: the unique indexes production builds, beside _id
    UNIQUE = {"document_page_index": ("file_id", "page_number"),
              "project_files": ("project_id", "dropbox_path")}

    def _check_unique(self, doc):
        fields = self.UNIQUE.get(self.name)
        # production's project_files index is partial: a direct upload's "" is free
        if not fields or any(doc.get(f) in (None, "") for f in fields):
            return
        key = tuple(doc.get(f) for f in fields)
        if any(d is not doc and tuple(d.get(f) for f in fields) == key for d in self.docs):
            raise DuplicateKeyError(f"E11000 duplicate key {self.name} {key}")

    def _insert(self, doc):
        doc.setdefault("_id", ObjectId())
        if any(str(d.get("_id")) == str(doc["_id"]) for d in self.docs):
            raise DuplicateKeyError(f"E11000 duplicate key {self.name} {doc['_id']}")
        self._check_unique(doc)
        self.docs.append(copy.deepcopy(doc))

    async def insert_one(self, doc, **kw):
        await asyncio.sleep(0)
        self._insert(doc)
        return _Result(inserted_id=doc["_id"])

    async def insert_many(self, docs, **kw):
        await asyncio.sleep(0)
        wrong = []                          # (as the server does: `ordered=False` writes every other document, then says which it did not)
        for i, d in enumerate(docs):
            try:
                self._insert(d)
            except DuplicateKeyError as e:
                if kw.get("ordered", True):
                    raise
                wrong.append({"index": i, "code": 11000, "errmsg": str(e)})
        if wrong:
            raise BulkWriteError({"writeErrors": wrong, "nInserted": len(docs) - len(wrong)})
        return _Result(inserted_ids=[d["_id"] for d in docs])

    @staticmethod
    def _apply(d, update, inserting=False):
        def walk(path):
            cur = d
            parts = path.split(".")
            for p in parts[:-1]:
                cur = cur.setdefault(p, {})
            return cur, parts[-1]
        ops = dict(update)
        if inserting:
            for k, v in (ops.get("$setOnInsert") or {}).items():
                cur, last = walk(k)
                cur[last] = copy.deepcopy(v)
        for k, v in (ops.get("$set") or {}).items():
            cur, last = walk(k)
            cur[last] = copy.deepcopy(v)
        for k, v in (ops.get("$inc") or {}).items():
            cur, last = walk(k)
            cur[last] = (cur.get(last) or 0) + v
        for k in (ops.get("$unset") or {}):
            cur, last = walk(k)
            cur.pop(last, None)
        for k, v in (ops.get("$push") or {}).items():
            cur, last = walk(k)
            items = v["$each"] if isinstance(v, dict) and "$each" in v else [v]
            cur.setdefault(last, []).extend(copy.deepcopy(items))

    def _update(self, flt, update, upsert):
        for d in self.docs:
            if matches(d, flt):
                was = copy.deepcopy(d)
                self._apply(d, update)
                try:
                    self._check_unique(d)
                except DuplicateKeyError:
                    d.clear()
                    d.update(was)
                    raise
                return _Result(matched_count=1, modified_count=1, upserted_id=None), d
        if upsert:
            doc = {k: v for k, v in flt.items()
                   if not k.startswith("$") and not (isinstance(v, dict) and any(str(x).startswith("$") for x in v))}
            self._apply(doc, update, inserting=True)
            self._insert(doc)
            return _Result(matched_count=0, modified_count=0, upserted_id=doc["_id"]), doc
        return _Result(matched_count=0, modified_count=0, upserted_id=None), None

    async def update_one(self, flt, update, upsert=False, **kw):
        await asyncio.sleep(0)
        return self._update(flt, update, upsert)[0]

    async def update_many(self, flt, update, **kw):
        await asyncio.sleep(0)
        n = 0
        for d in self.docs:
            if matches(d, flt):
                self._apply(d, update)
                n += 1
        return _Result(matched_count=n, modified_count=n)

    async def find_one_and_update(self, flt, update, sort=None, upsert=False, return_document=None, **kw):
        await asyncio.sleep(0)
        rows = [d for d in self.docs if matches(d, flt)]
        if sort:
            rows = _SortedCursor(list(rows)).sort(sort)._docs
        if rows:
            self._apply(rows[0], update)
            return copy.deepcopy(rows[0])
        if upsert:
            return copy.deepcopy(self._update(flt, update, True)[1])
        return None

    async def delete_one(self, flt=None, **kw):
        await asyncio.sleep(0)
        for i, d in enumerate(self.docs):
            if matches(d, flt):
                del self.docs[i]
                return _Result(deleted_count=1)
        return _Result(deleted_count=0)

    async def delete_many(self, flt=None, **kw):
        await asyncio.sleep(0)
        keep = [d for d in self.docs if not matches(d, flt)]
        n = len(self.docs) - len(keep)
        self.docs[:] = keep
        return _Result(deleted_count=n)


class YieldingDB(AsyncFakeDB):
    def __getitem__(self, name):
        if name not in self._c:
            self._c[name] = YieldingCollection(name)
        return self._c[name]

    def snapshot(self):
        return {n: copy.deepcopy(c.docs) for n, c in self._c.items()}

    def restore(self, snap):
        for n, c in self._c.items():
            c.docs[:] = copy.deepcopy(snap.get(n, []))


# ── the app ─────────────────────────────────────────────────────────────────

PASSWORD = "pw-test-123"


def add_user(db, email, company, *, role="admin", operator=False):
    db.users.docs.append({"_id": ObjectId(), "email": email, "name": email,
                          "password": server.hash_password(PASSWORD), "role": role,
                          "company_id": company, "is_platform_operator": operator,
                          "account_status": "approved", "is_deleted": False})


def add_project(db, company, name="Tower"):
    pid = ObjectId()
    db.projects.docs.append({"_id": pid, "company_id": company, "name": name,
                             "status": "active", "is_deleted": False})
    return str(pid)


class Client:
    """The real app over ASGI, signed in per email."""

    def __init__(self):
        self.tokens = {}
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t")

    async def request(self, email, method, path, **kw):
        if email not in self.tokens:
            if hasattr(server, "auth_rate_limiter") and hasattr(server.auth_rate_limiter, "requests"):
                server.auth_rate_limiter.requests.clear()
            r = await self.http.post("/api/auth/login", json={"email": email, "password": PASSWORD})
            assert r.status_code == 200, r.text
            self.tokens[email] = r.json()["token"]
        headers = dict(kw.pop("headers", {}), Authorization=f"Bearer {self.tokens[email]}")
        return await self.http.request(method, path, headers=headers, **kw)


async def until(true, seconds=60.0):
    """Wait until `true()` is, a minute at most, then let what follows it happen. One fixed short wait was too short where
    the first reading that ends in a process loads the drawing libraries; the caller's own check says what did not come."""
    end = asyncio.get_running_loop().time() + seconds
    while not true() and asyncio.get_running_loop().time() < end:
        await settle()
    await settle()


async def settle(n=200):
    for _ in range(n):
        await asyncio.sleep(0)
    await asyncio.sleep(0.02)
    for _ in range(n):
        await asyncio.sleep(0)


# ── the process ─────────────────────────────────────────────────────────────

def forget_memory():
    """Everything a process holds that a restart loses."""
    for name in ("_GLYPH_PASS_RUNNING", "_GLYPH_PASS_PROGRESS", "_SPOT_RUNNING", "_SPOT_TASKS",
                 "_SPOT_BLOCKERS", "_RUN_LOCAL", "_KEPT_PAGES"):
        held = getattr(server, name, None)
        if held is not None:
            held.clear()


async def die(db):
    """The process is gone NOW: the database stays as it is, nothing cleans up."""
    snap = db.snapshot()
    me = asyncio.current_task()
    tasks = [t for t in asyncio.all_tasks() if t is not me]
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    db.restore(snap)
    forget_memory()


def age_leases(db):
    """Time passes: every lease a dead process left behind runs out."""
    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    for coll in ("plan_run_queue", "plan_run_slots", "plan_index_jobs"):
        for d in db[coll].docs:
            if d.get("lease_until"):
                d["lease_until"] = past
    for d in db["plan_run_queue"].docs:
        if d.get("not_before"):
            d["not_before"] = past


async def tick():
    """What the running server does on a timer: take over what a dead process
    left and start what is waiting."""
    fn = getattr(server, "_run_tick", None)
    if fn is not None:
        await fn()
    await settle()


# ── one plan file, paid for at the HTTP boundary ───────────────────────────

class PaidCalls:
    """Every POST the indexer makes to the vision model."""

    def __init__(self):
        self.posts = []

    def client(self, *a, **k):
        calls = self

        class _Resp:
            status_code = 200
            headers = {}

            def json(self):
                return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}

        class _Http:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, **kw):
                calls.posts.append(url)
                return _Resp()

        return _Http()


class FakeR2:
    def __init__(self):
        self.objects = {}
        self.puts = []

    def get_object(self, Bucket=None, Key=None):
        data = self.objects[Key]
        return {"Body": type("B", (), {"read": lambda self_: data})()}

    def put_object(self, Bucket=None, Key=None, Body=None, **kw):
        self.objects[Key] = Body
        self.puts.append(Key)

    def copy_object(self, Bucket=None, Key=None, CopySource=None, **kw):
        self.objects[Key] = self.objects[CopySource["Key"]]


def indexer_patches(paid: PaidCalls, r2: FakeR2, pages_in):
    """Patches for server._index_pdf_file: no poppler, no model, no R2 - the
    paid call is still made through the real _index_single_page. `pages_in`
    is {file bytes: page count}."""
    from unittest.mock import patch

    from lib import page_clock, plan_extract, plan_text
    from quick_away import quick_away

    def total(path):
        with open(path, "rb") as fh:
            return pages_in[fh.read()]

    async def extract(*, image_b64, vlm_call, **kw):
        await vlm_call(image_b64, "read the sheet", 16)
        fields = copy.deepcopy(plan_extract.EMPTY_FIELDS)
        return {"fields": fields, "flags": {}, "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}

    def upload(data, key, content_type):
        r2.put_object(Key=key, Body=data)
        return f"https://r2.test/{key}"

    async def nothing(*a, **k):
        return None

    def no_text(path, *_a):
        raise ValueError("no text layer in the test file")

    import asyncio as _a
    # fresh per test: a semaphore belongs to the event loop that first waited on it
    fresh = [patch.object(server, name, _a.Semaphore(getattr(server, name)._value))
             for name in ("_PDF_INDEX_FILE_SEMAPHORE", "_PLAN_PAGE_PREP_SEMAPHORE")]
    return fresh + [
        patch.object(page_clock, "SERVICE", quick_away()),
        patch.object(server, "_r2_client", r2),
        patch.object(server, "QWEN_API_KEY", "test-key"),
        patch.object(server, "ServerHttpClient", paid.client),
        patch.object(server, "_pdf_total_pages", total),
        patch.object(server, "_pdf_page_texts", lambda p: []),
        patch.object(server, "_render_pdf_page", lambda p, n, dpi: b"jpeg-%d" % n),
        patch.object(server, "_upload_to_r2", upload),
        patch.object(server, "_generate_embedding", nothing),
        patch.object(server, "_auto_aggregate_project_model", nothing),
        patch.object(server, "_ocr_configured", lambda: False),
        patch.object(plan_text, "file_context", no_text),
        patch.object(plan_extract, "extract_page", extract),
    ]


def add_file(db, r2: FakeR2, project_id, company, data: bytes, name="AR.pdf"):
    fid = ObjectId()
    key = f"{company}/{project_id}/{name}-{fid}"
    r2.objects[key] = data
    db.project_files.docs.append({"_id": fid, "project_id": project_id, "company_id": company,
                                  "name": name, "r2_key": key, "is_deleted": False})
    return str(fid)


async def drain_index(limit=40):
    """The plan index worker, until nothing is claimable."""
    done = []
    for _ in range(limit):
        job = await server._claim_plan_index_job("w-test")
        if not job:
            return done
        status = await server._run_plan_index_job(job, "w-test")
        done.append((str(job["_id"]), status))
    return done
