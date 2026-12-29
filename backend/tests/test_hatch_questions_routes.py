"""WHAT DOES THIS HATCHING MEAN? THROUGH THE REAL APP: who may see and answer, what is refused, what is kept.

Real requests through server.app with only the database replaced (tests/async_fake_mongo.py); invented shapes.
  admin, PM          list the question, get its picture, answer it (200)
  superintendent, CP, pending   refused (403)
  a stale screen or a question that is gone (409), another answer than the four (422): nothing stored
Run alone: python -m pytest tests/test_hatch_questions_routes.py"""
from __future__ import annotations

import base64
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import test_column_questions_routes as C  # noqa: E402
from test_a_hatching_says_what_it_is import area, bar, settle  # noqa: E402

run = C.run


class Harness(C.Harness):
    def __init__(self):
        super().__init__()
        from lib import plan_clash as K
        from lib import plan_hatch_meaning as H
        self.col = H.COLLECTION
        self.db[K.COLLECTION].docs.append({"project_id": str(C.PROJ), "record_type": "clash_summary", "summary": {
            "hatch_questions": H.questions(settle([], [area(bar(500, 380, 200, 12))]))}})

    def ask(self, who="admin"):
        r = run(self.send(who, "GET", "hatch-questions"))
        assert r.status_code == 200, r.text[:300]
        return r.json()["questions"]

    def answer(self, who, q, answer="below", **kw):
        return run(self.send(who, "POST", f"hatch-questions/{q['id']}/answer", json={"answer": answer, "rev": q["rev"], "evidence_hash": q["evidence_hash"], **kw}))


class TheHatchQuestion(unittest.TestCase):
    def test_who_may_and_what_is_kept(self):
        for who in ("admin", "pm_assigned", "pm_full"):
            with self.subTest(who):
                h = Harness()
                q, = h.ask(who)
                self.assertEqual((q["answer"], q["rev"], q["count"], q["places"][0]["sheet"]), (None, 0, 1, "S-202"))
                r = self.assertAnswered(h.answer(who, q))
                self.assertIn("answered by", r["provenance"])
                doc, = h.db[h.col].docs
                self.assertEqual((doc["answer"], doc["answered_by_name"], doc["question_id"]), ("below", who.title(), q["id"]))
                self.assertEqual(h.ask(who)[0]["answer"], "below")
                self.assertEqual(run(self.pass_reads(h))[q["id"]]["answer"], "below")

    def assertAnswered(self, r):
        self.assertEqual(r.status_code, 200, r.text[:300])
        return r.json()

    async def pass_reads(self, h):
        with patch.object(server, "db", h.db):
            return await server._hatch_answers(str(C.PROJ))

    def test_who_may_not(self):
        h = Harness()
        q, = h.ask()
        for who in ("superintendent", "cp", "pending_pm"):
            for r in (run(h.send(who, "GET", "hatch-questions")), run(h.send(who, "GET", f"hatch-questions/{q['id']}/crop")), h.answer(who, q)):
                self.assertEqual(r.status_code, 403, who)
        self.assertEqual(h.db[h.col].docs, [])

    def test_a_stale_screen_a_gone_question_and_another_word_store_nothing(self):
        h = Harness()
        q, = h.ask()
        self.assertEqual(h.answer("admin", q, evidence_hash="old").status_code, 409)
        self.assertEqual(h.answer("admin", q, "brick").status_code, 422)
        self.assertEqual(h.answer("admin", dict(q, id="hatch_gone")).status_code, 409)
        self.assertEqual(h.db[h.col].docs, [])
        self.assertAnswered(h.answer("admin", q))
        self.assertEqual(h.answer("pm_full", q, "not").status_code, 409)                 # answered since that screen loaded
        self.assertAnswered(h.answer("pm_full", h.ask()[0], "not"))
        self.assertEqual([d["answer"] for d in h.db[h.col].docs], ["not"])

    def test_an_answer_that_is_taken_back_leaves_the_question_unanswered(self):
        h = Harness()
        first, = h.ask()
        q = self.assertAnswered(h.answer("admin", first))
        back = self.assertAnswered(h.answer("admin", q, "undo"))
        self.assertEqual((back["answer"], back["provenance"], back["rev"]), (None, None, 2))
        self.assertNotIn("applies", back)
        again, = h.ask("pm_full")
        self.assertEqual((again["answer"], again["provenance"]), (None, None))
        doc, = h.db[h.col].docs
        self.assertEqual((doc["answer"], doc["answered_by_name"]), (None, "Admin"))      # who took it back is kept
        self.assertAnswered(h.answer("admin", q, "undo"))                               # the same press sent twice
        r = h.answer("pm_full", q, "not")                                               # a screen from before it was taken back
        self.assertEqual(r.status_code, 409)
        self.assertIn("took back the answer", r.json()["detail"]["message"])
        self.assertEqual(self.assertAnswered(h.answer("pm_full", again, "not"))["answer"], "not")
        from lib import plan_clash_answers as A
        from lib import plan_hatch_meaning as H
        gone = {q["id"]: dict(doc, answer=None)}
        self.assertEqual(A.hatch_said([q], gone), {})
        got = settle([], [area(bar(500, 380, 200, 12))], answers=gone)
        self.assertEqual((len(got["open"]), H.questions(got)[0]["id"]), (1, q["id"]))    # the next reading asks it

    def test_the_second_of_two_people_reads_the_first_ones_words(self):
        h = Harness()
        q, = h.ask()
        self.assertEqual(h.answer("pm_full", q, "here").status_code, 200)
        r = h.answer("admin", q)
        self.assertEqual(r.status_code, 409)
        self.assertIn("(Concrete wall on this floor)", r.json()["detail"]["message"])

    def test_the_picture_is_cut_from_the_structural_sheet(self):
        from PIL import Image
        h, opened = Harness(), []
        q, = h.ask()

        class Page:
            width, height = 1000.0, 800.0

            def render(self, box, dpi):
                return Image.new("RGB", (int((box[2] - box[0]) * dpi / 72), int((box[3] - box[1]) * dpi / 72)), (255, 255, 255))

            def close(self):
                pass

        async def pages(pid):
            return [("t", [{"_id": k, "file_id": f"f-{k}", "page_number": 1} for k in ("s3", "a3")])], {}

        async def pdf(files, fid, _h=None):
            opened.append(fid)
            return fid
        with patch.object(server, "_glyph_pages", pages), patch.object(server, "_spot_pdf", pdf), patch("lib.plan_page.open_page", lambda p, n: Page()):
            server._HATCH_CROPS.clear()
            r = self.assertAnswered(run(h.send("admin", "GET", f"hatch-questions/{q['id']}/crop")))
        self.assertEqual(set(opened), {"f-s3"})
        self.assertEqual(base64.b64decode(r["image"].split(",")[1])[:4], b"\x89PNG")


if __name__ == "__main__":
    unittest.main()
