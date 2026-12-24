"""The light lists do not read the pictures and throw them away.

They used to take every signature and photo from the database (8 MB for a job's
orientations) and drop them on the server. Now the database sends the first
characters of each picture, and _light_logbook -- the one place that says what
a picture is -- gives the same answer for the short one as for the whole one.

THAT EQUALITY IS THE TEST: thousands of made-up records, whole and shortened,
must come out of _light_logbook the same. A rule written twice would drift;
this is one rule, and a check that the short form feeds it the same answer.

On the in-memory database, and on a real MongoDB when LEVELOG_TEST_MONGO_URL
names one on this machine (see test_dob_status_real_mongo.py). CI has none, so
there the real one is SKIPPED.
"""

import asyncio
import copy
import os
import random
import re
import sys
import unittest
import uuid
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bson import ObjectId  # noqa: E402
from pymongo.errors import OperationFailure  # noqa: E402

import async_fake_mongo as fake  # noqa: E402
import test_a_list_of_logs_is_light as light  # noqa: E402
import server  # noqa: E402

URL = os.environ.get("LEVELOG_TEST_MONGO_URL", "")
LOCAL = urlparse(URL).hostname in ("localhost", "127.0.0.1", "::1") if URL else False

BIG = "iVBORw0KGgo" + "A" * 5000
#: Everything a picture field has held or could: real marks, blanks, notes that
#: only look long, objects, numbers, and nothing at all.
VALUES = ("data:image/png;base64," + BIG, BIG, "/9j/" + BIG, "x", "", " ", "   \n", None, 0, 1, True, False,
          " " * 40 + BIG, "\u00a0" + BIG, "é" + BIG, "a" + "é" * 5000, "=" + BIG, [], ["a"], {}, {"data": BIG},
          {"data": " "}, {"data": None}, {"affirmed": True}, light)
ABSENT = VALUES[-1]
STROKES = [[{"x": i, "y": i} for i in range(180)]] * 3
MARKS = (None, {}, "ink", 5, [], [{"paths": STROKES}], {"affirmed": True}, ABSENT) + tuple(
    {"affirmed": True, "paths": p} for p in (STROKES, [], None, "text", {}, {"a": 1}, 0, [None], [[]]))


def record(rnd):
    def put(row, *fields):
        for f in fields:
            v = rnd.choice(VALUES)
            if v is not ABSENT:
                row[f] = copy.deepcopy(v)
        return row

    def rows(*fields):
        return rnd.choice((None, "text", {}, [], [None, "a", 3, []] + [
            put({"name": f"n{i}"}, *fields) for i in range(rnd.randrange(4))]))
    data = put({"worker_name": "n", "worker_id": rnd.choice((None, "w"))}, "worker_signature")
    if rnd.random() < .6:
        data["workers"] = rows("worker_signature")
    if rnd.random() < .6:
        data["attendees"] = rows("worker_signature", "signature")
    if rnd.random() < .6:
        acts = rows()
        if isinstance(acts, list):
            for a in acts:
                if isinstance(a, dict) and rnd.random() < .8:
                    a["photos"] = rows("thumb_base64", "base64")
        data["activities"] = acts
    row = {"_id": ObjectId(), "date": rnd.choice(("2026-01-01", "2026-01-02")), "data": data}
    mark = rnd.choice(MARKS)
    if mark is not ABSENT:
        row["cp_signature"] = copy.deepcopy(mark)
    return row


class _TheSameAnswer:
    """`shorten(docs)` gives the stored records back as the database sends them."""

    def test_short_or_whole_the_light_record_is_the_same(self):
        rnd = random.Random(20261223)
        docs = [record(rnd) for _ in range(3000)]
        whole = {str(d["_id"]): server._light_logbook(copy.deepcopy(d)) for d in docs}
        short = self.shorten(docs)
        self.assertEqual(len(short), len(docs))
        for row in short:
            self.assertEqual(server._light_logbook(row), whole[str(row["_id"])])

    def test_a_picture_in_every_known_place_is_cut_short(self):
        pic = "data:image/png;base64," + BIG
        doc = {"_id": ObjectId(), "date": "2026-01-01", "data": {
            "worker_signature": pic, "workers": [{"worker_signature": pic}],
            "attendees": [{"worker_signature": pic, "signature": pic}],
            "activities": [{"photos": [{"thumb_base64": BIG, "base64": BIG}]}]},
            "cp_signature": {"affirmed": True, "paths": STROKES}}
        self.assertLess(len(str(self.shorten([doc])[0])), 600)


class OnTheFake(_TheSameAnswer, unittest.TestCase):

    def shorten(self, docs):
        c = fake.AsyncFakeCollection("logbooks")
        c.docs = docs
        return asyncio.run(server._rows_with_short_pictures(c, {}, server.LOGBOOK_PICTURE_SITES))


@unittest.skipUnless(LOCAL, "no local MongoDB named in LEVELOG_TEST_MONGO_URL")
class OnARealMongo(_TheSameAnswer, unittest.TestCase):

    def shorten(self, docs):
        async def go():
            from motor.motor_asyncio import AsyncIOMotorClient
            client = AsyncIOMotorClient(URL, serverSelectionTimeoutMS=5000)
            name = f"levelog_test_{uuid.uuid4().hex[:12]}"
            try:
                await client[name].logbooks.insert_many(docs)
                return await server._rows_with_short_pictures(
                    client[name].logbooks, {}, server.LOGBOOK_PICTURE_SITES)
            finally:
                await client.drop_database(name)
        return asyncio.run(go())


def _size(x):
    if isinstance(x, dict):
        return sum(map(_size, x.values()))
    if isinstance(x, list):
        return sum(map(_size, x))
    return len(x) if isinstance(x, str) else 0


class WhatTheServerReads(unittest.TestCase):
    """Counts the characters the database hands over, request by request."""

    def ask(self, path, refuse=False):
        read = []

        class Counting(fake._Cursor):
            def __aiter__(self):
                read.append(sum(map(_size, self._docs)))
                return super().__aiter__()

            async def to_list(self, n=None):
                read.append(sum(map(_size, self._docs)))
                return await super().to_list(n)

        plain, one = fake.AsyncFakeCollection.aggregate, fake.AsyncFakeCollection.find_one

        def aggregate(self, pipeline, **k):
            if refuse:
                raise OperationFailure("not here")
            return plain(self, pipeline, **k)

        async def find_one(self, *a, **k):
            doc = await one(self, *a, **k)
            read.append(_size(doc))
            return doc
        with patch.object(fake, "_Cursor", Counting), \
                patch.object(fake.AsyncFakeCollection, "aggregate", aggregate), \
                patch.object(fake.AsyncFakeCollection, "find_one", find_one):
            r = light.get(path)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json(), max(read)

    PATHS = (light.LIST + "?view=text", light.LIST + "?view=text&log_type=subcontractor_orientation&limit=500",
             f"/api/logbooks/{light.DAILY}?view=text", f"/api/logbooks/{light.SIGNED}?view=text",
             light.LIST + "/checkins-today?envelope=1&signatures=0")

    def test_no_picture_is_read(self):
        for path in self.PATHS:
            _, most = self.ask(path)
            self.assertLess(most, 5_000, path)

    def test_a_database_that_refuses_gives_the_same_answer_slowly(self):
        for path in self.PATHS:
            slow, fast = (re.sub(r"\d{4}-\d\d-\d\dT[^']*|(?<='checkin_id': ')\w+", "NEW EACH TIME", str(self.ask(path, refuse=no)[0]))
                          for no in (True, False))
            self.assertEqual(slow, fast, path)


if __name__ == "__main__":
    unittest.main()
