"""A PERMANENT DELETE OF A PROJECT TAKES NO DRAWING ANOTHER PROJECT STILL OPENS (server.hard_delete_project).

It removed the stored file of each of its project_files rows without asking whether a row of another project names the same one. The real route,
an in-memory database and an in-memory bucket.
Run alone: python -m pytest tests/test_a_deleted_project_leaves_the_files_of_others.py"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from bson import ObjectId

sys.path.insert(0, str(Path(__file__).resolve().parent))

from beta_files_harness import CO, Harness, server  # noqa: E402
from lib import drawing_files  # noqa: E402


class Job(Harness):
    """A project that may be deleted, a second one, and the operator who deletes."""

    def __init__(self):
        super().__init__()
        self.db.projects.docs[0].update(no_completion_attested=True, no_completion_reason="never built", no_completion_attested_by="u")
        self.other = ObjectId()
        self.db.projects.docs.append({"_id": self.other, "company_id": CO, "name": "Annex", "status": "active", "is_deleted": False})
        self.db.users.docs[0]["is_platform_operator"] = True

    def file(self, key, *, project=None, **more):
        row = {"_id": ObjectId(), "project_id": str(project or self.pid), "company_id": CO, "name": "plan.pdf", "r2_key": key, "is_deleted": False, **more}
        for k in (key, more.get("read_r2_key")):
            if k:
                self.store.objects.setdefault(k, b"%PDF")
        self.db.project_files.docs.append(row)
        return row

    def purge(self):
        got = self.send("admin", "DELETE", "hard-delete", params={"confirm_name": "Tower"})
        assert got.status_code == 200, got.text
        assert [p["_id"] for p in self.db.projects.docs] == [self.other]
        assert not [r for r in self.db.project_files.docs if str(r.get("project_id")).startswith(self.pid)]
        return got.json()["deleted"]

    def listing(self):
        """a bucket that can be listed (today's cannot: server._r2_delete_prefix)"""
        self.store.list_objects_v2 = lambda Prefix="", **kw: {"Contents": [{"Key": k} for k in sorted(self.store.objects) if k.startswith(Prefix)]}
        return self


@pytest.mark.parametrize("how", ["its drawing", "the version its pages were read from", "a row in the bin", "a row with no project"])
def test_a_file_another_project_names_is_kept_and_counted(how):
    j = Job()
    j.file("shared")
    j.file("own")
    theirs = {"its drawing": lambda: j.file("shared", project=j.other),
              "the version its pages were read from": lambda: j.file("newer", project=j.other, read_r2_key="shared"),
              "a row in the bin": lambda: j.file("shared", project=j.other, is_deleted=True),
              "a row with no project": lambda: j.file("shared", project=j.other)}[how]()
    if how == "a row with no project":
        del j.db.project_files.docs[-1]["project_id"]
    got = j.purge()
    assert "shared" in j.store.objects and "own" not in j.store.objects
    assert got["r2_objects_kept_shared"] == 1 and got["r2_objects_kept_unchecked"] == 0
    assert theirs in j.db.project_files.docs


def test_two_rows_of_the_project_itself_hold_nothing():
    """they all go: neither keeps the file for the other, nor does the new version of the set that is being read beside it"""
    j = Job()
    j.file("twice")
    j.file("twice")
    j.file("new")
    j.file("new", project=drawing_files.next_id(j.pid))
    j.file("read from")
    j.file("another", read_r2_key="read from")
    got = j.purge()
    assert j.store.objects == {} and got["r2_objects_kept_shared"] == 0


def test_when_nobody_can_say_who_uses_a_file_it_is_kept():
    j = Job().listing()
    prefix = f"{CO}/{j.pid}/f/1/plan.pdf"
    j.file("a")
    j.file("b")
    j.file(prefix)
    find = j.db.project_files.find

    def broken(flt=None, *a, **k):
        if "$nin" in str(flt):
            raise RuntimeError("no connection")
        return find(flt, *a, **k)
    with patch.object(j.db.project_files, "find", broken):
        got = j.purge()
    assert set(j.store.objects) == {"a", "b", prefix}
    assert (got["r2_objects_kept_shared"], got["r2_objects_kept_unchecked"]) == (0, 3)


def test_what_stays_today_stays():
    """(the version the pages were read from is removed by no key of its own: unchanged here)"""
    j = Job()
    j.file("new", read_r2_key="old")
    j.purge()
    assert set(j.store.objects) == {"old"}


def test_the_sweep_by_name_takes_no_file_of_another_project_either():
    """a file under this project's own name, opened by a row of the other: named by a row here too, or by none"""
    j = Job().listing()
    at = lambda n: f"{CO}/{j.pid}/{n}"                                # noqa: E731
    j.file(at("both.pdf"))
    j.file(at("both.pdf"), project=j.other)
    j.file(at("theirs.pdf"), project=j.other)
    j.file(at("newer.pdf"), project=j.other, read_r2_key=at("read.pdf"))
    j.file(at("own.pdf"))
    j.store.objects[at("nobody.pdf")] = b"%PDF"
    got = j.purge()
    assert set(j.store.objects) == {at(n) for n in ("both.pdf", "theirs.pdf", "newer.pdf", "read.pdf")}
    assert got["r2_objects_kept_shared"] == 4


def test_the_pictures_of_the_pages_go_with_the_project_and_the_others_keep_theirs():
    """every picture's name holds its own file's id, in both projects with the same drawing"""
    j = Job()
    for row in (j.file("shared"), j.file("shared", project=j.other)):
        key = f"plans/{row['project_id']}/{row['_id']}/page_1.jpg"
        j.store.objects[key] = b"jpg"
        j.db.document_page_index.docs.append({"_id": ObjectId(), "file_id": str(row["_id"]), "project_id": row["project_id"], "page_number": 1, "page_jpeg_r2_key": key})
    j.purge()
    assert set(j.store.objects) == {"shared", key}
