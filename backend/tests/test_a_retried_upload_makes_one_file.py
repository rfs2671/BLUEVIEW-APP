"""The phone gave up at 120 s, the server had already saved the file, and the
retry saved a second copy that was read (and paid for) again. The app sends an
upload id; the same id answers with the same file."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case, _world

PDF = b"%PDF-1.4 test"


class _Upload(_Case):

    def go(self, body, r2=None):
        db, pids = _world()
        pid = pids["co-a"][0]
        r2 = r2 or H.FakeR2()

        def upload(data, key, content_type):
            r2.put_object(Key=key, Body=data)
            return f"https://r2.test/{key}"

        async def send(c, upload_id="up-1"):
            return await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/upload-file",
                                   files={"file": ("AR.pdf", PDF, "application/pdf")},
                                   data={"upload_id": upload_id} if upload_id else {})
        with patch.object(server, "_r2_client", r2), patch.object(server, "_upload_to_r2", upload), \
                patch.object(server, "QWEN_API_KEY", None):
            return db, r2, self.drive(db, lambda c: body(c, send))


class TheSameUploadId(_Upload):

    def test_a_retry_after_success_answers_with_the_first_file(self):
        async def body(c, send):
            return await send(c), await send(c)
        db, r2, (one, two) = self.go(body)
        self.assertEqual((one.status_code, two.status_code), (200, 200), two.text)
        self.assertEqual(len(db.project_files.docs), 1, "the retry made a second copy")
        self.assertEqual(one.json()["id"], two.json()["id"])
        self.assertEqual(len(r2.puts), 1)

    def test_a_retry_says_what_the_first_answer_said_about_reading(self):
        async def body(c, send):
            return await send(c), await send(c)
        _db, _r2, (one, two) = self.go(body)
        self.assertEqual(two.json().get("read"), one.json()["read"])

    def test_a_retry_while_the_first_is_still_saving(self):
        async def body(c, send):
            await c.request("co-a@t.test", "GET", "/api/auth/me")
            return await asyncio.gather(send(c), send(c))
        db, _r2, got = self.go(body)
        self.assertEqual(len(db.project_files.docs), 1)
        self.assertEqual(sorted(r.status_code for r in got), [200, 409], [r.text for r in got])

    def test_a_failed_save_can_be_retried(self):
        class Flaky(H.FakeR2):
            fails = 1

            def put_object(self, **kw):
                if self.fails:
                    self.fails -= 1
                    raise RuntimeError("storage blinked")
                return super().put_object(**kw)

        async def body(c, send):
            return await send(c), await send(c)
        db, _r2, (one, two) = self.go(body, Flaky())
        self.assertEqual((one.status_code, two.status_code), (500, 200), two.text)
        self.assertEqual(len(db.project_files.docs), 1)

    def test_a_deleted_file_can_be_uploaded_again(self):
        async def body(c, send):
            await send(c)
            await server.db.project_files.update_many({}, {"$set": {"is_deleted": True}})
            return await send(c)
        db, _r2, again = self.go(body)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(len(db.project_files.docs), 2)

    def test_without_an_id_nothing_changes(self):
        async def body(c, send):
            await send(c, None)
            await send(c, None)
        db, _r2, _ = self.go(body)
        self.assertEqual(len(db.project_files.docs), 2)


if __name__ == "__main__":
    unittest.main()
