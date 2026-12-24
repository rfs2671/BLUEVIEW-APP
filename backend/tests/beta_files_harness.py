"""Shared harness for the three plan-file tests (test_beta_plan_files_*.py):
the real app over ASGI, a fake database (tests/async_fake_mongo.py) and a fake
object store that keeps what was written."""
from __future__ import annotations

import asyncio
import io
import os
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
os.environ.setdefault("QWEN_API_KEY", "")

import httpx  # noqa: E402
import pypdf  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from plan_run_harness import YieldingDB
from async_fake_mongo import AsyncFakeDB  # noqa: E402

CO = "co-files"
ROLES = {"admin": {"role": "admin"}, "pm_assigned": {"role": "pm", "pm_access": "assigned"},
         "superintendent": {"role": "superintendent"}, "cp": {"role": "cp"}}


def pdf(pages: int = 1, *, password: str = "", width: int = 612) -> bytes:
    w = pypdf.PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width, 792)
    if password:
        w.encrypt(password)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


class Store:
    """The bucket: what is in it now."""

    def __init__(self):
        self.objects: dict = {}

    def put_object(self, Bucket, Key, Body, ContentType=None, **kw):
        self.objects[Key] = bytes(Body)

    def get_object(self, Bucket, Key, **kw):
        data = self.objects[Key]
        return {"Body": io.BytesIO(data), "ContentLength": len(data)}

    def delete_object(self, Bucket, Key, **kw):
        self.objects.pop(Key, None)

    def delete_objects(self, Bucket, Delete, **kw):
        out = []
        for o in Delete["Objects"]:
            if self.objects.pop(o["Key"], None) is not None:
                out.append(o)
        return {"Deleted": out}

    def copy_object(self, Bucket, CopySource, Key, **kw):
        self.objects[Key] = self.objects[CopySource["Key"]]

    def list_objects_v2(self, **kw):
        return {}


class _Resp:
    def __init__(self, status_code=200, payload=None, content=b""):
        self.status_code = status_code
        self._payload = payload or {}
        self.content = content
        self.text = ""

    def json(self):
        return self._payload


def _queue_like_mongo(jobs):
    """The fake database has no upsert; the plan index queue, the file summary and the
    page rows are written by one."""
    plain = jobs.update_one

    async def update_one(flt, update, upsert=False, **kw):
        got = await plain(flt, update)
        if upsert and not got.matched_count:
            await jobs.insert_one({**flt, **(update.get("$setOnInsert") or {}), **(update.get("$set") or {})})
        return got
    jobs.update_one = update_one


class Harness:
    def __init__(self):
        self.db = YieldingDB()   # $inc, find_one_and_update and duplicate _id, as Mongo
        _queue_like_mongo(self.db[server.PLAN_INDEX_JOBS])
        _queue_like_mongo(self.db["plan_file_summaries"])
        _queue_like_mongo(self.db.document_page_index)
        self.store = Store()
        self.project_id = ObjectId()
        self.pid = str(self.project_id)
        self.db.projects.docs.append({"_id": self.project_id, "company_id": CO, "name": "Tower",
                                      "status": "active", "is_deleted": False})
        self.users = {}
        for key, extra in ROLES.items():
            doc = {"_id": ObjectId(), "email": f"{key}@files.test", "name": key, "full_name": key.title(),
                   "company_id": CO, "assigned_projects": [self.pid], "account_status": "approved",
                   "is_deleted": False, "password": "x", **extra}
            self.db.users.docs.append(doc)
            self.users[key] = doc
        #: what Dropbox holds: {path: bytes}
        self.dropbox: dict = {}

    def patched(self):
        class _P:
            def __init__(p):
                p.patches = [patch.object(server, "db", self.db),
                             patch.object(server, "_r2_client", self.store),
                             patch.object(server, "R2_BUCKET_NAME", "bucket"),
                             patch.object(server, "R2_PUBLIC_URL", "https://files.test"),
                             patch.object(server, "dropbox_api_call", self._dropbox)]

            def __enter__(p):
                for x in p.patches:
                    x.start()

            def __exit__(p, *a):
                for x in reversed(p.patches):
                    x.stop()
        return _P()

    async def _dropbox(self, company_id, method, url, **kw):
        import hashlib
        import json
        if url.endswith("list_folder"):
            return _Resp(payload={"has_more": False, "entries": [
                {".tag": "file", "path_lower": p.lower(), "name": p.rsplit("/", 1)[-1], "size": len(b),
                 "content_hash": hashlib.sha256(b).hexdigest(), "server_modified": "2026-12-01T00:00:00Z"}
                for p, b in self.dropbox.items()]})
        if url.endswith("files/download"):
            path = json.loads(kw["headers"]["Dropbox-API-Arg"])["path"]
            return _Resp(content={p.lower(): b for p, b in self.dropbox.items()}[path])
        raise AssertionError(url)

    def sync(self):
        with self.patched():
            asyncio.run(server._sync_project_to_r2(self.pid, CO, "/Job"))

    def send(self, who, method, path, **kw):
        u = self.users[who]
        tok = server.create_token(str(u["_id"]), u["email"], u["role"], company_id=CO)

        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.request(method, f"/api/projects/{self.pid}/{path}",
                                       headers={"Authorization": f"Bearer {tok}"}, **kw)
        with self.patched():
            return asyncio.run(go())

    def upload(self, name, data, who="admin"):
        return self.send(who, "POST", "upload-file", files={"file": (name, data, "application/pdf")})

    def rows(self):
        return list(self.db.project_files.docs)

    def row(self, file_id):
        return next(r for r in self.db.project_files.docs if str(r["_id"]) == str(file_id))

    def bytes_of(self, row) -> bytes:
        return self.store.objects.get(row.get("r2_key") or "")
