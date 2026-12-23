"""EVERY PLAN COLLECTION SAYS WHETHER IT HOLDS A PERSON'S ANSWER. The takeoff summary is cached against a fingerprint
that hashes the collections of lib.plan_answers.ANSWER_COLLECTIONS; a new one that is named nowhere fails here.
Run alone: python -m pytest tests/test_plan_answer_registry.py
"""
from __future__ import annotations

import importlib
import re
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from lib.plan_answers import ANSWER_COLLECTIONS  # noqa: E402

#: plan collections that hold what a PASS read or worked out, not what a person answered
NO_ANSWER = {"plan_walls", "plan_areas", "plan_structural", "plan_stacks", "plan_stairs", "plan_model3d", "plan_clash",
             "plan_legend_counts", "plan_light_fixture_counts", "plan_plumbing_counts", "plan_set_health",
             "plan_opening_schedules", "plan_ocr_reads",
             # where a slab note's words sit on its sheet (lib.plan_note_locate): a box the machine found, keyed by the file's
             # content - no person's answer
             "plan_note_boxes"}
#: hashed by the fingerprint on its own, whether or not the takeoff answers are
HASHED_APART = {"plan_set_questions"}
NAME = re.compile(r"^(?:\w*_)?COLLECTION(?:_\w+)?\s*=\s*[\"'](\w+)[\"']", re.M)


class EveryPlanCollectionIsClassified(unittest.TestCase):
    def found(self):
        out = {}
        for f in sorted((BACKEND / "lib").glob("plan_*.py")):
            for name in NAME.findall(f.read_text(encoding="utf-8")):
                out[name] = f.name
        return out

    def test_every_collection_is_an_answer_or_says_it_is_not(self):
        found = self.found()
        self.assertTrue(set(ANSWER_COLLECTIONS) <= set(found))
        unknown = {n: f for n, f in found.items() if n not in set(ANSWER_COLLECTIONS) | NO_ANSWER | HASHED_APART}
        self.assertEqual(unknown, {}, "add it to lib.plan_answers if a person's answer is stored there, else to NO_ANSWER")

    def test_the_fingerprint_reads_the_registry_and_names_no_answer_collection_itself(self):
        src = (BACKEND / "server.py").read_text(encoding="utf-8")
        body = src[src.index("async def _takeoff_summary_fingerprint"):src.index("async def _takeoff_summary_build")]
        self.assertIn("for coll in ANSWER_COLLECTIONS", body)


if __name__ == "__main__":
    unittest.main()
