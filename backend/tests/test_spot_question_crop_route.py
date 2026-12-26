"""THE EXISTING SPOT-QUESTION CROP ROUTE STILL ANSWERS (guard added after the deck-height work broke it).

GET /api/projects/{id}/spot-questions/{group}/{spot}/crop, through the real app (middleware, real JWT, the route's
own dependencies) with only the database, the PDF fetch and the page renderer replaced: it must return 200 and a
base64 PNG with its size. The break it guards: an edit meant for the deck-height crop landed here and made the
route unpack the PNG bytes as a pair.
Run alone: python -m pytest tests/test_spot_question_crop_route.py"""
from __future__ import annotations

import asyncio
import base64
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402
from PIL import Image  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402

CO = "co-spot"
PROJ = ObjectId()


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (30, 20), (250, 204, 21)).save(b, "PNG")
    return b.getvalue()


class _Page:
    def close(self):
        pass


def _call(role: str):
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "T", "status": "active", "is_deleted": False})
    uid = ObjectId()
    db.users.docs.append({"_id": uid, "email": "a@spot.test", "name": "a", "full_name": "A", "company_id": CO,
                          "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False,
                          "password": "x", "role": role})
    db[psq.COLLECTION].docs.append({"_id": "g1", "project_id": str(PROJ), "status": psq.READY, "file_id": "f1",
                                    "file_hash": "h", "page_number": 1, "spots": [{"id": "s1"}]})

    async def items(_pid):
        return [], {}, {}

    async def pdf(*a, **k):
        return "unused.pdf"

    tok = server.create_token(str(uid), "a@spot.test", role, company_id=CO)

    async def go():
        with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
                patch.object(server, "_spot_pdf", pdf), patch("lib.plan_page.open_page", lambda *a, **k: _Page()), \
                patch.object(psq, "render_crop", lambda pg, g, spot, **kw: _png()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.get(f"/api/projects/{PROJ}/spot-questions/g1/s1/crop",
                                   headers={"Authorization": f"Bearer {tok}"})
    return asyncio.run(go())


class SpotCrop(unittest.TestCase):
    def test_the_crop_route_returns_200_and_an_image(self):
        r = _call("admin")
        self.assertEqual(r.status_code, 200, r.text[:300])
        j = r.json()
        self.assertTrue(j["image"].startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(j["image"].split(",", 1)[1])[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual((j["width"], j["height"]), (30, 20))

    def test_a_superintendent_is_refused(self):
        self.assertEqual(_call("superintendent").status_code, 403)


if __name__ == "__main__":
    unittest.main()
