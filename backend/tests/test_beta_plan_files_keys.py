"""SAME-NAMED FILES DO NOT OVERWRITE EACH OTHER.

The Dropbox sync stored `{company}/{project}/{filename}` from a RECURSIVE
listing, so A/plan.pdf and B/plan.pdf were two rows over one object, a sync
could overwrite an app upload of the same name, and deleting one row deleted
the other row's drawing.

Run alone: python -m pytest tests/test_beta_plan_files_keys.py
"""
import unittest

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from beta_files_harness import Harness, pdf, server  # noqa: E402

A, B = pdf(1, width=500), pdf(2, width=600)


class EveryFileKeepsItsOwnBytes(unittest.TestCase):

    def test_the_same_name_in_two_folders(self):
        h = Harness()
        h.dropbox = {"/Job/A/plan.pdf": A, "/Job/B/plan.pdf": B}
        h.sync()
        rows = {r["dropbox_path"]: r for r in h.rows()}
        self.assertEqual(h.bytes_of(rows["/job/a/plan.pdf"]), A)
        self.assertEqual(h.bytes_of(rows["/job/b/plan.pdf"]), B)

    def test_a_sync_does_not_overwrite_an_app_upload(self):
        h = Harness()
        r = h.upload("plan.pdf", A)
        self.assertEqual(r.status_code, 200, r.text)
        h.dropbox = {"/Job/plan.pdf": B}
        h.sync()
        self.assertEqual(h.bytes_of(h.row(r.json()["id"])), A)

    def test_a_changed_file_is_a_new_object_and_the_old_one_goes(self):
        h = Harness()
        h.dropbox = {"/Job/plan.pdf": A}
        h.sync()
        old = h.rows()[0]["r2_key"]
        h.dropbox = {"/Job/plan.pdf": B}
        h.sync()
        row = h.rows()[0]
        self.assertNotEqual(row["r2_key"], old)
        self.assertEqual(h.bytes_of(row), B)
        self.assertEqual(list(h.store.objects), [row["r2_key"]])

    def test_an_unchanged_file_keeps_its_stored_key(self):
        h = Harness()
        h.dropbox = {"/Job/plan.pdf": A}
        h.sync()
        h.db.project_files.docs[0]["r2_key"] = "co-files/old/plan.pdf"
        h.sync()
        self.assertEqual(h.rows()[0]["r2_key"], "co-files/old/plan.pdf")


class ADeleteTakesOnlyItsOwnObject(unittest.TestCase):

    def _two_rows_on_one_key(self):
        """What production holds today for a collided pair."""
        h = Harness()
        h.dropbox = {"/Job/A/plan.pdf": A, "/Job/B/plan.pdf": B}
        h.sync()
        one, two = h.db.project_files.docs
        h.store.objects = {"shared/plan.pdf": A}
        one["r2_key"] = two["r2_key"] = "shared/plan.pdf"
        return h, str(one["_id"]), str(two["_id"])

    def test_the_object_stays_while_another_row_uses_it(self):
        h, one, two = self._two_rows_on_one_key()
        r = h.send("admin", "DELETE", f"files/{one}")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(h.bytes_of(h.row(two)), A)
        self.assertFalse(r.json()["r2_deleted"])

    def test_the_last_row_takes_it(self):
        h, one, two = self._two_rows_on_one_key()
        h.send("admin", "DELETE", f"files/{one}")
        r = h.send("admin", "DELETE", f"files/{two}")
        self.assertTrue(r.json()["r2_deleted"])
        self.assertEqual(h.store.objects, {})

    def test_a_changed_file_leaves_a_shared_old_object_alone(self):
        h, one, two = self._two_rows_on_one_key()
        h.dropbox = {"/Job/A/plan.pdf": pdf(3), "/Job/B/plan.pdf": B}
        h.sync()
        self.assertEqual(h.bytes_of(h.row(two)), A)


class TheListSaysWhichRowsStillShare(unittest.TestCase):

    def test_only_rows_on_one_object_are_marked(self):
        h = Harness()
        h.dropbox = {"/Job/A/plan.pdf": A, "/Job/B/plan.pdf": B}
        h.sync()
        got = h.send("admin", "GET", "dropbox-files").json()
        self.assertEqual([f["shares_stored_copy"] for f in got], [False, False])
        for d in h.db.project_files.docs:
            d["r2_key"] = "shared/plan.pdf"
        got = h.send("admin", "GET", "dropbox-files").json()
        self.assertEqual([f["shares_stored_copy"] for f in got], [True, True])


class TheNameRepairNeverOverwrites(unittest.TestCase):

    def test_a_decoded_name_does_not_land_on_another_file(self):
        h = Harness()
        h.db.project_files.docs.extend([
            {"_id": server.ObjectId(), "project_id": h.pid, "company_id": "co-files", "name": "a plan.pdf",
             "r2_key": f"co-files/{h.pid}/a plan.pdf"},
            {"_id": server.ObjectId(), "project_id": h.pid, "company_id": "co-files", "name": "a%20plan.pdf",
             "r2_key": f"co-files/{h.pid}/a%20plan.pdf"}])
        h.store.objects = {f"co-files/{h.pid}/a plan.pdf": A, f"co-files/{h.pid}/a%20plan.pdf": B}
        r = h.send("admin", "POST", "repair-file-names")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual([h.bytes_of(d) for d in h.rows()], [A, B])


if __name__ == "__main__":
    unittest.main()
