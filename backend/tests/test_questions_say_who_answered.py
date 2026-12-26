"""An answered question is still there to see and change, and says who answered it: each of the three lists
gives `answered_by`, and the tag list keeps the finished ones apart under `answered` (they leave `questions`)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_wall_confirm_routes as W  # noqa: E402
import test_deck_height_routes as D  # noqa: E402
import test_a_person_confirms_what_the_drawing_read_cannot_settle as T  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402


class WhoAnswered(unittest.TestCase):
    def test_every_kind_of_question_says_who(self):
        g = dict(T._groups()[0], _id="g")
        done = T._answer_all(g, ["yes"] * len(g["spots"]))
        self.assertEqual({q["answered_by"] for q in psq.finished_questions([done])}, {T.MARIA["full_name"]})
        self.assertEqual(psq.finished_questions([g]), [])                         # an open group is asked, not listed as answered
        for name in ("plan_layer_questions", "plan_column_questions", "plan_wall_confirm"):
            source = (HERE.parent / "lib" / f"{name}.py").read_text(encoding="utf-8")
            self.assertEqual(source.count('"answered_by": str('), source.count('"provenance": provenance('), name)

    def test_walls(self):
        h = W.Harness()
        q = W.run(h.send("admin", "GET", "wall-questions")).json()["questions"][2]
        self.assertEqual(q["answered_by"], "")
        W.run(h.send("admin", "POST", f"wall-questions/{q['id']}/answer", json={"answer": "yes", "geometry_hash": q["geometry_hash"], **W.ver(h, "admin", q["id"])}))
        after = W.run(h.send("admin", "GET", "wall-questions")).json()["questions"]
        self.assertEqual(next(x for x in after if x["id"] == q["id"])["answered_by"], "Admin")

    def test_wall_heights(self):
        h = D.Harness()
        q = D.asyncio.run(h.send("admin", "GET", "deck-height-questions")).json()["questions"][0]
        self.assertEqual(q["answered_by"], "")
        r = D.asyncio.run(h.send("admin", "POST", f"deck-height-questions/{q['id']}/answer", json={"choice": q["options"][0]["id"]}))
        self.assertEqual(r.status_code, 200, r.text[:200])
        after = D.asyncio.run(h.send("admin", "GET", "deck-height-questions")).json()["questions"]
        self.assertIn("Admin", [x["answered_by"] for x in after])

    def test_a_finished_tag_group_stays_listed_with_its_names(self):
        h = W.Harness()
        groups = T._groups()
        done = T._answer_all(groups[0], ["yes"] * len(groups[0]["spots"]))
        done["project_id"] = str(W.PROJ)
        h.db[psq.COLLECTION].docs.append(done)
        body = W.run(h.send("admin", "GET", "spot-questions")).json()
        self.assertEqual(body["questions"], [])
        self.assertEqual(len(body["answered"]), len(done["spots"]) + 1)          # every place, and the last look
        self.assertEqual({q["answered_by"] for q in body["answered"]}, {T.MARIA["full_name"]})
        self.assertEqual({q["answer"] for q in body["answered"]}, {"yes"})
        spot = body["answered"][0]
        r = W.run(h.send("admin", "POST", f"spot-questions/{spot['group_id']}/{spot['spot_id']}/answer",
                         json={"verdict": spot["verdicts"]["no"], "shown": spot["shown"], "seen": spot["seen"]}))
        self.assertEqual(r.status_code, 200, r.text[:200])                        # and it can still be changed
        after = W.run(h.send("admin", "GET", "spot-questions")).json()
        said = [(q["group_id"], q["spot_id"]) for q in after["questions"] + after["answered"]]
        self.assertEqual(len(said), len(set(said)))                               # nothing stands on the screen twice


if __name__ == "__main__":
    unittest.main()
