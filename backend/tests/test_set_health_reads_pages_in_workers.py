"""set_health's callout-bubble read opens every page of the set and parses its words with pdfplumber - pure
Python, one core: 818 s of a 3155 s Baily run (2026-12-20), 110 pages, on a container with 32 cores. The pages are
independent, so lib.plan_set_health.missing_references now reads them in worker processes. What this pins:

  * the items are the ones the serial loop gives (SET_HEALTH_WORKERS=0 is that loop, kept as the fallback);
  * the parse of the words happens in a WORKER, not in this process (on main every page is parsed here);
  * the words a worker parsed come back into this process's cache, so the stage after (plan_disagree) hits;
  * a page that cannot be opened is read by its text alone, in both.
"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests._hand_pdf import write_bubble_pdf  # noqa: E402


def _make_pdf(path, stem):
    write_bubble_pdf(path, stem)


class SetHealthReadsPagesInWorkers(unittest.TestCase):
    def setUp(self):
        from lib import plan_page as PP
        self.PP = PP
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.pages, self.paths = [], {}
        for i in range(6):
            path = os.path.join(self.tmp.name, f"f{i}.pdf")
            _make_pdf(path, f"A-9{i}1")
            self.paths[i] = path
            self.pages.append({"file_id": i, "page_number": 1, "sheet_number": f"S-10{i}", "raw_text": ""})
        self.pages.append({"file_id": 99, "page_number": 1, "sheet_number": "S-199", "raw_text": "SEE A-777"})
        PP._WORDS.clear()
        self.addCleanup(PP._WORDS.clear)

    def _open(self, page):
        if page["file_id"] == 99:
            raise FileNotFoundError("no R2 object")
        return self.PP.PlanPage(self.paths[page["file_id"]], page["page_number"])

    def _run(self, workers):
        from lib import plan_set_health as H
        old = os.environ.get("SET_HEALTH_WORKERS")
        os.environ["SET_HEALTH_WORKERS"] = str(workers)
        try:
            return H.missing_references(self.pages, {f"S-10{i}" for i in range(6)} | {"S-199"}, self._open)
        finally:
            if old is None:
                os.environ.pop("SET_HEALTH_WORKERS", None)
            else:
                os.environ["SET_HEALTH_WORKERS"] = old

    def _count_parent_parses(self):
        calls = []
        real = self.PP._word_boxes_by_direction

        def spy(page):
            calls.append(1)
            return real(page)
        self.PP._word_boxes_by_direction = spy
        self.addCleanup(setattr, self.PP, "_word_boxes_by_direction", real)
        return calls

    def test_same_items_as_the_serial_loop(self):
        serial = self._run(0)
        self.PP._WORDS.clear()
        parallel = self._run(3)
        self.assertEqual(parallel, serial)
        # the page that opens in neither is read by its text, and named
        self.assertEqual([(r["sheet"], r["can_hold"]) for r in serial if r["kind"] == "sheet_not_read"], [("S-199", False)])
        subjects = {(r["sheet"], r["subject"]) for r in serial if r["kind"] != "sheet_not_read"}
        self.assertEqual(subjects, {(f"S-10{i}", f"A-9{i}1") for i in range(6)} | {("S-199", "A-777")})

    def test_the_words_are_parsed_in_workers_not_here(self):
        parses = self._count_parent_parses()
        self._run(3)
        self.assertEqual(len(parses), 0, "the parent parsed pages itself; the workers should have")

    def test_serial_switch_parses_here(self):
        parses = self._count_parent_parses()
        self._run(0)
        self.assertEqual(len(parses), 6)

    def test_the_parents_word_cache_is_filled_by_the_workers(self):
        self._run(3)
        for i in range(6):
            self.assertIsNotNone(self.PP._WORDS.get(self.PP._words_key(self.paths[i], 1)), i)
        parses = self._count_parent_parses()
        pg = self.PP.PlanPage(self.paths[0], 1)           # the next stage's read: a hit
        self.assertTrue(pg.directed_words)
        pg.close()
        self.assertEqual(len(parses), 0)

    def test_a_killed_worker_falls_back_to_the_serial_loop_with_the_same_items(self):
        import concurrent.futures as cf
        serial = self._run(0)
        self.PP._WORDS.clear()
        real = cf.ProcessPoolExecutor.submit

        def kill_the_worker(pool, fn, *a, **k):
            return real(pool, os._exit, 1)            # the worker process dies; the pool breaks
        cf.ProcessPoolExecutor.submit = kill_the_worker
        self.addCleanup(setattr, cf.ProcessPoolExecutor, "submit", real)
        got = self._run(2)
        self.assertEqual(got, serial)

    def test_a_worker_that_dies_while_the_pages_are_handed_out_changes_nothing(self):
        import concurrent.futures as cf
        serial = self._run(0)
        self.PP._WORDS.clear()
        real, sent = cf.ProcessPoolExecutor.submit, []

        def broken_after_the_first(pool, fn, *a, **k):
            sent.append(fn)
            if len(sent) > 1:
                raise cf.process.BrokenProcessPool("a child process terminated abruptly")
            return real(pool, fn, *a, **k)
        cf.ProcessPoolExecutor.submit = broken_after_the_first
        self.addCleanup(setattr, cf.ProcessPoolExecutor, "submit", real)
        self.assertEqual(self._run(2), serial)
        self.assertGreater(len(sent), 1)

    def test_a_pool_that_cannot_start_falls_back_to_the_serial_loop(self):
        import concurrent.futures as cf
        serial = self._run(0)
        self.PP._WORDS.clear()
        real = cf.ProcessPoolExecutor

        def cannot_spawn(*a, **k):
            raise OSError("cannot spawn")
        cf.ProcessPoolExecutor = cannot_spawn
        self.addCleanup(setattr, cf, "ProcessPoolExecutor", real)
        self.assertEqual(self._run(2), serial)

    def test_a_stuck_pool_times_out_into_the_serial_loop(self):
        import concurrent.futures as cf
        import time
        from lib import plan_set_health as H
        serial = self._run(0)
        self.PP._WORDS.clear()
        real = cf.ProcessPoolExecutor.submit

        def stuck(pool, fn, *a, **k):
            return real(pool, time.sleep, 6)           # a worker that never answers
        cf.ProcessPoolExecutor.submit = stuck
        self.addCleanup(setattr, cf.ProcessPoolExecutor, "submit", real)
        old = H._PAGE_TIMEOUT_S
        H._PAGE_TIMEOUT_S = 1
        self.addCleanup(setattr, H, "_PAGE_TIMEOUT_S", old)
        t = time.time()
        self.assertEqual(self._run(2), serial)
        self.assertLess(time.time() - t, 5.5)

    def _no_children_left(self):
        import multiprocessing
        deadline = time.time() + 15
        while time.time() < deadline:
            if not multiprocessing.active_children():
                return True
            time.sleep(0.2)
        return False

    def test_no_worker_process_is_left_after_a_normal_finish(self):
        self._run(2)
        self.assertTrue(self._no_children_left(), "worker processes outlived the stage")

    def test_no_worker_process_is_left_after_a_fallback(self):
        import concurrent.futures as cf
        real = cf.ProcessPoolExecutor.submit
        cf.ProcessPoolExecutor.submit = lambda pool, fn, *a, **k: real(pool, time.sleep, 30)   # stuck workers
        self.addCleanup(setattr, cf.ProcessPoolExecutor, "submit", real)
        from lib import plan_set_health as H
        old = H._PAGE_TIMEOUT_S
        H._PAGE_TIMEOUT_S = 1
        self.addCleanup(setattr, H, "_PAGE_TIMEOUT_S", old)
        self._run(2)
        self.assertTrue(self._no_children_left(), "a stuck worker was left running after the fallback")

    def test_a_fallback_keeps_the_pages_that_finished(self):
        import concurrent.futures as cf
        serial = self._run(0)
        self.PP._WORDS.clear()
        stuck_path = self.paths[3]
        real = cf.ProcessPoolExecutor.submit
        others = []

        def one_stuck(pool, fn, *a, **k):
            """The stuck page runs out of time only once every other page is done, however slowly this machine starts a
            worker: with a fixed 3 s the start-up alone could use it up and every page was then read again."""
            if a and a[0] == stuck_path:
                f = real(pool, time.sleep, 600)

                def out_of_time(timeout=None):
                    cf.wait(others, timeout=300)
                    raise cf.TimeoutError()
                f.result = out_of_time
                return f
            others.append(real(pool, fn, *a, **k))
            return others[-1]
        cf.ProcessPoolExecutor.submit = one_stuck
        self.addCleanup(setattr, cf.ProcessPoolExecutor, "submit", real)
        parses = self._count_parent_parses()
        got = self._run(2)
        self.assertEqual(got, serial)
        self.assertGreaterEqual(len(parses), 1)
        self.assertLessEqual(len(parses), 2, "the pages the workers finished were read again")

    def test_workers_are_bounded_by_the_memory_the_container_has_left(self):
        from lib import plan_set_health as H
        gb = 1 << 30
        self.assertEqual(H._workers_for_headroom(None), H._UNKNOWN_MEMORY_WORKERS)
        self.assertEqual(H._workers_for_headroom(3 * gb), 0)            # 3 GB left: serial
        self.assertEqual(H._workers_for_headroom(24 * gb), 4)           # 32 GB box, ~8 GB held: 4 x 4.5 GB
        self.assertEqual(H._workers_for_headroom(100 * gb), 21)         # (_MAX_WORKERS=4 and the page count cap it in _worker_count)

    def test_the_cgroup_limit_is_read_including_max_and_no_limit(self):
        from lib import plan_set_health as H
        gb = 1 << 30
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            mi = os.path.join(d, "meminfo")
            open(mi, "w").write("MemTotal: 99999999 kB\nMemAvailable: %d kB\n" % (20 * gb // 1024))
            # no cgroup files at all: the host's MemAvailable
            self.assertEqual(H._memory_headroom_bytes(d, mi), 20 * gb)
            # v2 with a limit: limit - current, when that is the smaller
            open(os.path.join(d, "memory.max"), "w").write(str(32 * gb) + "\n")
            open(os.path.join(d, "memory.current"), "w").write(str(24 * gb) + "\n")
            self.assertEqual(H._memory_headroom_bytes(d, mi), 8 * gb)
            # v2 "max" = no limit: the host figure stands
            open(os.path.join(d, "memory.max"), "w").write("max\n")
            self.assertEqual(H._memory_headroom_bytes(d, mi), 20 * gb)
            # v1 with the kernel's "no limit" number
            os.remove(os.path.join(d, "memory.max"))
            os.makedirs(os.path.join(d, "memory"))
            open(os.path.join(d, "memory", "memory.limit_in_bytes"), "w").write("9223372036854771712\n")
            open(os.path.join(d, "memory", "memory.usage_in_bytes"), "w").write("1000\n")
            self.assertEqual(H._memory_headroom_bytes(d, mi), 20 * gb)

    def test_the_real_memory_reading_on_this_machine(self):
        from lib import plan_set_health as H
        got = H._memory_headroom_bytes()
        _say_ok = got is not None and got > 0
        import warnings
        warnings.warn("set_health workers: headroom=%s MB -> %d workers" % (round(got / 1e6) if got else None,
                                                                               H._workers_for_headroom(got)), UserWarning)
        self.assertTrue(_say_ok, "no memory reading on this machine")

    def test_workers_run_at_lower_priority_where_the_os_has_nice(self):
        if not hasattr(os, "nice"):
            self.skipTest("no os.nice here (Windows)")
        import concurrent.futures as cf
        from lib import plan_set_health as H
        pool = H._make_pool(1)
        try:
            theirs = pool.submit(eval, "__import__('os').nice(0)").result()
        finally:
            pool.shutdown()
        self.assertEqual(theirs, os.nice(0) + 10)


if __name__ == "__main__":
    unittest.main()
