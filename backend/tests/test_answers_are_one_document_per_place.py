"""ONE ANSWER DOCUMENT PER PLACE, AND A STALE SCREEN NEVER OVERWRITES ANOTHER PERSON'S ANSWER (ruling 2026-12-22, review of
370d3691: P1-8 and the id P2). The "Is this a column?" and "Do the blue lines cover every wall?" routes, through the real app.

  Each place's answer is ONE document with a deterministic _id. Its `rev` goes up by one on every answer, and is checked
  INSIDE the update's filter: a screen that sends a rev other than the stored one - or none - gets 409 naming who answered,
  and nothing is written. The screen also echoes the question's `evidence_hash` (what its picture showed): a different
  one is 409. Two first answers at the same moment: the second insert hits the _id and is 409.
  An older store with two documents for one place reads the canonical one.
Run alone: python -m pytest tests/test_answers_are_one_document_per_place.py
"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_column_questions_routes as CR  # noqa: E402
import test_wall_confirm_routes as WR  # noqa: E402
from lib import plan_column_questions as cq  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from lib import question_links  # noqa: E402

run = CR.run


def body(q, value, **over):
    b = {"answer": value, "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"]}
    b.update(over)
    return {k: v for k, v in b.items() if v is not ...}


class ColumnAnswers(unittest.TestCase):
    route = "column-questions"
    pick = 0

    def harness(self):
        return CR.Harness()

    def coll(self, h):
        return h.db[cq.COLLECTION]

    def q(self, h, who="admin"):
        r = run(h.send(who, "GET", self.route))
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.json()["questions"][self.pick]

    def post(self, h, who, q, value, **over):
        return run(h.send(who, "POST", f"{self.route}/{q['id']}/answer", json=body(q, value, **over)))

    def answer_of(self, h):
        return self.q(h)["answer"]

    def test_a_stale_screen_is_409_naming_who_answered_and_nothing_is_written(self):
        h = self.harness()
        q = self.q(h)
        self.assertEqual(q["rev"], 0)
        self.assertEqual(self.post(h, "admin", q, "yes").status_code, 200)
        late = self.post(h, "pm_full", q, "no")                           # the same old screen: rev 0
        self.assertEqual(late.status_code, 409)
        self.assertIn("Admin", str(late.json()["detail"]))
        docs = self.coll(h).docs
        self.assertEqual([(d["answer"], d["answered_by_name"], d["rev"]) for d in docs], [("yes", "Admin", 1)])
        self.assertEqual(self.answer_of(h), "yes")

    def test_a_missing_rev_or_evidence_hash_or_another_picture_is_409(self):
        h = self.harness()
        q = self.q(h)
        for over in ({"rev": ...}, {"evidence_hash": ...}, {"evidence_hash": "0" * 16}, {"rev": 5}):
            with self.subTest(over=over):
                self.assertEqual(self.post(h, "admin", q, "yes", **over).status_code, 409)
        self.assertEqual(self.coll(h).docs, [])

    def test_a_correction_with_the_current_rev_updates_the_one_document(self):
        h = self.harness()
        q = self.q(h)
        a = self.post(h, "admin", q, "yes")
        self.assertEqual(a.status_code, 200)
        self.assertEqual(a.json()["rev"], 1)
        q2 = self.q(h)
        self.assertEqual((q2["rev"], q2["answer"]), (1, "yes"))
        self.assertEqual(a.json()["evidence_hash"], q2["evidence_hash"])
        b = self.post(h, "pm_full", q2, "no")
        self.assertEqual(b.status_code, 200, b.text[:200])
        docs = self.coll(h).docs
        self.assertEqual(len(docs), 1)
        self.assertEqual((docs[0]["answer"], docs[0]["rev"], docs[0]["answered_by_name"]), ("no", 2, "Pm_Full"))
        self.assertEqual(str(docs[0]["_id"]), self.doc_id(h, q))
        self.assertEqual(self.answer_of(h), "no")

    def test_two_first_answers_at_the_same_moment_store_one_and_refuse_the_other(self):
        # both screens read "no answer" (rev 0) before either wrote: the write itself must refuse the second (the
        # deterministic _id), not only the read before it
        import server
        h = self.harness()
        coll = self.coll(h)
        first = run(server._store_answer(coll, "the-place", 0, {"answer": "yes", "answered_by_name": "Admin"}))
        second = run(server._store_answer(coll, "the-place", 0, {"answer": "no", "answered_by_name": "Pm_Full"}))
        self.assertEqual((first[0], second[0]), (True, False))
        self.assertEqual(second[1]["answered_by_name"], "Admin")
        self.assertEqual([(d["_id"], d["answer"], d["rev"]) for d in coll.docs], [("the-place", "yes", 1)])
        # and a write with an old rev after another person's: the rev is in the update's filter
        third = run(server._store_answer(coll, "the-place", 0, {"answer": "no"}))
        fourth = run(server._store_answer(coll, "the-place", 1, {"answer": "no", "answered_by_name": "Pm_Full"}))
        stale = run(server._store_answer(coll, "the-place", 1, {"answer": "yes"}))
        self.assertEqual((third[0], fourth[0], stale[0]), (False, True, False))
        self.assertEqual([(d["answer"], d["rev"]) for d in coll.docs], [("no", 2)])

    def test_an_older_store_with_two_documents_for_one_place_reads_the_canonical_one(self):
        h = self.harness()
        q = self.q(h)
        self.post(h, "admin", q, "yes")
        self.post(h, "admin", self.q(h), "no")
        d = copy.deepcopy(self.coll(h).docs[0])
        d.update(_id="dup", answer="yes", rev=7)
        self.coll(h).docs.append(d)
        self.assertEqual(self.answer_of(h), "no")

    def doc_id(self, h, q):
        return cq.answer_doc_id(str(CR.PROJ), q["id"])


class WallAnswers(ColumnAnswers):
    route = "wall-questions"
    pick = 2

    def harness(self):
        return WR.Harness()

    def coll(self, h):
        return h.db[wc.COLLECTION]

    def doc_id(self, h, q):
        # the list hands out a name for a link (lib.question_links); the document is the STORED id's
        self.assertRegex(q["id"], r"^q_[0-9a-f]{32}$")
        stored = question_links.find(wc.questions(h.rows, {})["units"], q["id"])["id"]
        return wc.answer_doc_id(str(WR.PROJ), stored)


class AnswerDocumentsAreDeterministic(unittest.TestCase):
    def test_the_id_is_a_function_of_the_project_and_the_place(self):
        self.assertEqual(cq.answer_doc_id("p", "col_1"), cq.answer_doc_id("p", "col_1"))
        self.assertNotEqual(cq.answer_doc_id("p", "col_1"), cq.answer_doc_id("q", "col_1"))
        self.assertNotEqual(wc.answer_doc_id("p", "a:b"), cq.answer_doc_id("p", "a:b"))


if __name__ == "__main__":
    unittest.main()
