"""AN ANSWER IS ABOUT THE SET OF DRAWINGS IT WAS GIVEN ON (Codex review of #1134). The filed set and the latest set are
asked apart, unless both tracks point at the very same file and page. And the picture and the floor notes that go with a
question are about one drawing: the crop cache knows which, and a blank box is found on whichever floor it is on.
Run alone: python -m pytest tests/test_one_answer_one_set.py
"""
from __future__ import annotations

import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import test_column_questions_routes as R  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402
from test_walls_from_taps import rooms_rows  # noqa: E402
from lib import plan_column_questions as cq  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def entry(track="filed", file_hash="S1", page=5, a_hash="A1"):
    return {"track": track, "sheet": "S-201", "at": [700.0, 800.0], "box": [692.0, 792.0, 708.0, 808.0],
            "box_a": [692.0, 792.0, 708.0, 808.0], "why": "not rectilinear", "size_in": [14.0, 14.0],
            "a_sheet": {"sheet_number": "A-102", "file_id": "a", "page_number": 2, "file_hash": a_hash},
            "s_page": {"sheet_number": "S-201", "file_id": "s", "page_number": page, "file_hash": file_hash}}


def units(e):
    return cq.units({("k", e["track"]): {"skipped": [copy.deepcopy(e)]}}, "P")


def yes(u):
    d = cq.make_answer("P", "c", u, "yes", user_id="u", name="Dana", role="pm", now=NOW)
    d["rev"] = 1
    return {d["question_id"]: d}


class AColumnAnswerStaysInItsSet(unittest.TestCase):
    def test_an_answer_on_the_filed_set_says_nothing_about_the_latest_one(self):
        filed, = units(entry())
        stored = yes(filed)
        self.assertEqual(cq.state(filed, stored), ("yes", False))
        for other in (entry("latest", file_hash="S2"), entry("latest", page=6), entry("latest", a_hash="A2"),
                      entry("latest", file_hash="")):
            latest, = units(other)
            self.assertIsNone(cq.state(latest, stored)[0], other)
            self.assertNotEqual(latest["id"], filed["id"])

    def test_the_very_same_file_and_page_serve_both(self):
        filed, = units(entry())
        latest, = units(entry("latest"))
        self.assertEqual(cq.state(latest, yes(filed)), ("yes", False))

    def test_a_stored_place_with_no_track_is_not_guessed(self):
        filed, = units(entry())
        for strip in (("track",), ("track", "src"), ("track", "why")):
            stored = yes(filed)
            for pl in stored[filed["id"]]["places"]:
                for k in strip:
                    pl.pop(k, None)
            self.assertIsNone(cq.state(filed, stored)[0], strip)
            self.assertEqual(cq.rev_of(filed, stored), 1, strip)      # (it can still be answered over)
        stored = yes(filed)
        stored[filed["id"]].pop("places")
        self.assertIsNone(cq.state(filed, stored)[0])


class ABlankBoxIsNotAFloorWhicheverFloorItIsOn(unittest.TestCase):
    def rows(self, target):
        out = []
        for k, page in enumerate((15, 16, 17)):
            o, w = F.oracle(15, [([f"{k + 2}A"], 100, 100)]), F.wall(15, 90, 90, status="typed", lf=10.0, wtype="P1")
            for r in (o, w):
                r.update(page_id=f"pg{page}", page_number=page, sheet_number=f"A-{page}",
                         sheet_title=f"PROPOSED {k + 2}{'ND' if k == 0 else 'RD' if k == 1 else 'TH'} FLOOR PLAN")
            w["_id"] = f"w-{page}"
            out += [o, w]
            if k == target:
                out.append({**o, "_id": "blank", "record_type": "wall", "status": "refused", "ordinal": 99,
                            "payload": {"kind": "refused_viewport", "viewport": "BOX", "why": "no walls in it",
                                        "wall_line_paper_pt": 0, "track": "filed"}})
        return out

    def test_first_middle_and_last(self):
        for target in (0, 1, 2):
            floors = wc.takeoff(self.rows(target), {})["floors"]
            self.assertEqual(len(floors), 3, (target, [f["name"] for f in floors]))
            self.assertEqual([bool(f.get("notes")) for f in floors], [k == target for k in range(3)], target)


class IdenticalApartmentsOfTwoSetsAreAskedApart(unittest.TestCase):
    def two(self, *, same_page):
        filed = rooms_rows([("2B", 15, 100, 100)])
        latest = rooms_rows([("2B", 15, 100, 100)] if same_page else [("2B", 18, 100, 100)])
        for r in latest:
            r["payload"]["track"] = "latest"
            r["_id"] = "l-" + str(r.get("_id"))
            if not same_page:
                r["file_hash"] = "H2"
        return wc.questions(filed + latest, {})["questions"]

    def test_two_sets_two_questions(self):
        qs = self.two(same_page=False)
        self.assertEqual(len(qs), 2, [q["id"] for q in qs])
        self.assertTrue(all(len(q["covers"]) == 1 for q in qs))

    def test_the_very_same_page_in_both_is_one_question(self):
        qs = self.two(same_page=True)
        self.assertEqual(len(qs), 1, [q["id"] for q in qs])


class TheColumnPictureIsOfTheDrawingsItCameFrom(unittest.TestCase):
    def test_another_source_file_or_page_is_another_picture(self):
        h = R.Harness()
        server._COLUMN_CROPS.clear()
        made = []

        class Pg:
            def close(self):
                pass

        async def items(pid):
            return [], {}, []

        async def pdf(files, file_id, file_hash=None):
            return "x.pdf"

        def render(s, a, u):
            made.append(1)
            return b"png%d" % len(made), 1, 1
        tr = next(r for r in h.struct if r.get("record_type") == "structure_track")
        with patch.object(server, "_spot_current_items", items), patch.object(server, "_spot_pdf", pdf), \
                patch.object(cq, "render_crop", render), patch("lib.plan_page.open_page", lambda *a: Pg()):
            qid = R.run(h.send("admin", "GET", "column-questions")).json()["questions"][0]["id"]
            get = lambda: R.run(h.send("admin", "GET", f"column-questions/{qid}/crop")).json()["image"]  # noqa: E731
            first = get()
            self.assertEqual((get(), len(made)), (first, 1))                              # the same drawings: kept
            seen = {first}
            for which, key, value in (("s_sheet", "file_hash", "new"), ("a_sheet", "file_hash", "new"),
                                      ("s_sheet", "page_number", 9), ("a_sheet", "page_number", 9)):
                for p in tr["pairs"]:
                    p[which][key] = value
                got = get()
                self.assertNotIn(got, seen, (which, key))
                seen.add(got)


if __name__ == "__main__":
    unittest.main()
