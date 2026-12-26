"""A LEGEND ISSUE THAT IS FOR THE ARCHITECT IS NEVER LISTED AS A QUESTION (lib.plan_layer_questions.legend_units).

The legend pass (lib.plan_wall_legend.apply) writes one row per thing it found: two sheets that define a type
differently (legend_conflict: a person picks the sheet), a stud with no width that the entry prints elsewhere
(stud_width: a person says yes or no), an entry whose note and section list different layers (note_vs_section: "ask the
architect", both quoted, never one picked) and a thickness that is the structural engineer's (structural_thickness: the
structural rule settles it). Only the first two are questions a person on the job can answer. The other two were listed
as questions and the questions screen failed on them: a layered set with a note-vs-section entry got no list at all.

INVARIANT: every question the rows raise renders as a question; no row of a kind that has no question is listed.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def lq():
    from lib import plan_layer_questions as m
    return m


def issue(kind, tag, **place):
    return {"page_id": "lp14", "sheet_number": "A-001", "file_hash": "h1", "file_id": "f1", "page_number": 14,
            "status": "unattached",
            "payload": {"kind": "legend_issue", "issue": kind, "tag": tag, "track": "filed", "why": f"{kind} of {tag}",
                        "material_differs": False,
                        "places": [{"sheet": "A-001", "page": 14, "title": "INTERIOR PARTITION", "thick_in": None,
                                    "file_hash": "h1", **place}]}}


ROWS = [issue("note_vs_section", "2A", no_width_stud="ROW OF METAL STUD", width_elsewhere='1-5/8" STEEL STUD'),
        issue("note_vs_section", "3"),
        issue("structural_thickness", "7"),
        issue("stud_width", "4", no_width_stud="METAL STUD", width_elsewhere='3-5/8" STUD'),
        issue("stud_width", "5", no_width_stud="METAL STUD"),
        issue("legend_conflict", "13")]


class OnlyAQuestionAPersonCanAnswerIsListed(unittest.TestCase):

    def test_note_vs_section_and_structural_thickness_are_not_listed(self):
        got = sorted((u["kind"], u["tag"]) for u in lq().units(ROWS))
        self.assertEqual(got, [("legend_conflict", "13"), ("stud_width", "4")])

    def test_every_listed_question_renders(self):
        us = lq().units(ROWS)
        for i, u in enumerate(us, 1):
            q = lq().person_question(u, {}, i, len(us))
            self.assertTrue(q["question"])
            self.assertEqual(q["id"], u["id"])

    def test_the_questions_route_lists_a_set_with_a_note_for_the_architect(self):
        import test_layer_questions_routes as R
        h = R.Harness()
        h.walls = list(ROWS)
        res = R.run(h.send("pm_full", "GET", "layer-questions"))
        self.assertEqual(res.status_code, 200, res.text[:300])
        self.assertEqual(sorted(q["tag"] for q in res.json()["questions"]), ["13", "4"])


if __name__ == "__main__":
    unittest.main()
