"""Upload claims and sent-alert rows are bookkeeping: they expire by themselves."""
from __future__ import annotations

import asyncio
import inspect
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server


class TheyHaveATimeToLive(unittest.TestCase):

    def test_claims_seven_days_alerts_ninety(self):
        made = []

        async def index(collection, *, keys, name, **opts):
            made.append((collection.name, keys, opts.get("expireAfterSeconds")))
        with patch.object(server, "db", H.YieldingDB()), patch.object(server, "_ensure_index_resilient", index):
            asyncio.run(server.ensure_plan_run_indexes())
        self.assertIn(("upload_claims", [("at", 1)], 7 * 86400), made)
        self.assertIn(("plan_alerts", [("at", 1)], 90 * 86400), made)

    def test_startup_builds_them(self):
        self.assertIn("await ensure_plan_run_indexes()", inspect.getsource(server.startup_event))


if __name__ == "__main__":
    unittest.main()
