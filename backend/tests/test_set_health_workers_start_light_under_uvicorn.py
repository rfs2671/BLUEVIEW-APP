"""The set_health worker pool, started the way production starts the app: `uvicorn backend.server:app` from the repo
root (a NAMESPACE package `backend`; the module itself puts backend/ on sys.path), with a stub app in place of server.

A spawn worker re-imports the parent's __main__ and the modules it needs. The workers must stay light: neither
`server` nor `backend.server` may be in a worker's sys.modules (a worker that loaded the app would be a second copy of
a ~4 GB process, times the worker count), and `lib.plan_set_health` must import there. #1119 was silently off in prod
because the app loads as `backend.server`, not `server`; this pins the layout rather than reasoning about it.

CONTROL: the same check against a __main__ that imports `server` at module level (a harness script without a
__main__ guard did exactly that to every worker) must FAIL - see test_the_control_main_that_imports_server_is_caught.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

sys.path.insert(0, BACKEND)
from tests._hand_pdf import write_bubble_pdf  # noqa: E402,F401

STUB = r'''
import asyncio, os, sys, tempfile
sys.path.insert(0, {backend!r})          # what server.py does for itself
from fastapi import FastAPI
from lib import plan_set_health as H
from lib import plan_page as PP

app = FastAPI()
_tmp = tempfile.mkdtemp(prefix="shw-")
_paths = []
from tests._hand_pdf import write_bubble_pdf
for i in range(6):
    f = os.path.join(_tmp, "f%d.pdf" % i); write_bubble_pdf(f, "A-9%d1" % i); _paths.append(f)
_pages = [{{"file_id": i, "page_number": 1, "sheet_number": "S-10%d" % i, "raw_text": ""}} for i in range(6)]

def open_page(p):
    return PP.PlanPage(_paths[p["file_id"]], 1)

PROBE = ("(lambda sys, os: dict(pid=os.getpid(), server='server' in sys.modules, "
         "**{{'backend_server': 'backend.server' in sys.modules}}, "
         "plan_set_health=bool(__import__('lib.plan_set_health') and 'lib.plan_set_health' in sys.modules), "
         "rss=(__import__('psutil').Process().memory_info().rss if __import__('importlib.util').util.find_spec('psutil') else None), "
         "main=getattr(sys.modules.get('__main__'), '__file__', None)))(__import__('sys'), __import__('os'))")

@app.get("/health")
def health():
    return {{"ok": True}}

@app.get("/run")
async def run():
    items = await asyncio.to_thread(H.missing_references, _pages, {{"S-10%d" % i for i in range(6)}}, open_page)
    pool = H._make_pool(2)
    try:
        # the real worker function first (so its imports are in), then the probe, on every worker
        futs = [pool.submit(H._page_bubble_refs, _paths[i], 1, None, None) for i in range(4)]
        [f.result() for f in futs]
        probes = [pool.submit(eval, PROBE).result() for _ in range(4)]
    finally:
        pool.shutdown()
    return {{"items": [(r["sheet"], r["subject"]) for r in items], "probes": probes}}
'''

CTL_MAIN = r'''
import sys
sys.path.insert(0, {backend!r})
import server                               # the control: a __main__ that loads the app at module level
import uvicorn
if __name__ == "__main__":
    uvicorn.run("backend.stubapp:app", host="127.0.0.1", port=int(sys.argv[1]))
'''


def _say(msg):
    """Shown in the pytest warnings summary, so a quiet CI log (-q) still carries it."""
    import warnings
    warnings.warn("set_health workers: " + msg, UserWarning, stacklevel=2)


def _uvicorn_script():
    """The `uvicorn` console script - the Dockerfile CMD runs this, not `python -m uvicorn` (a different __main__).
    Missing is a FAILURE: a skipped test proves nothing about the layout."""
    import shutil
    here = os.path.dirname(sys.executable)
    for cand in (shutil.which("uvicorn"), os.path.join(here, "uvicorn"), os.path.join(here, "uvicorn.exe"),
                 os.path.join(here, "Scripts", "uvicorn.exe"), os.path.join(here, "Scripts", "uvicorn")):
        if cand and os.path.isfile(cand):
            return cand
    raise AssertionError("the uvicorn console script is not installed; this test cannot be skipped")


def _free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def _get(port, path, tries=120):
    last = None
    for _ in range(tries):
        try:
            return json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=60).read())
        except Exception as e:
            last = e
            time.sleep(0.5)
    raise last


class WorkersStartLightUnderUvicorn(unittest.TestCase):
    def _serve(self, control=False):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "backend"))          # a NAMESPACE package, as in the image (no __init__.py)
        open(os.path.join(tmp.name, "backend", "stubapp.py"), "w", encoding="utf8").write(STUB.format(backend=BACKEND))
        open(os.path.join(tmp.name, "server.py"), "w", encoding="utf8").write("LOADED = True\n")
        port = _free_port()
        if control:
            main = os.path.join(tmp.name, "ctl_main.py")
            open(main, "w", encoding="utf8").write(CTL_MAIN.format(backend=tmp.name))
            cmd = [sys.executable, main, str(port)]
        else:
            cmd = [_uvicorn_script(), "backend.stubapp:app", "--host", "127.0.0.1", "--port", str(port)]
        env = dict(os.environ, PYTHONUTF8="1", SET_HEALTH_WORKERS="2")
        env.pop("PYTHONPATH", None)
        proc = subprocess.Popen(cmd, cwd=tmp.name, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (proc.terminate(), proc.wait(timeout=30)))
        _get(port, "/health")
        return _get(port, "/run")

    def test_workers_hold_neither_server_nor_backend_server(self):
        got = self._serve()
        self.assertEqual(sorted(map(tuple, got["items"])), sorted((f"S-10{i}", f"A-9{i}1") for i in range(6)))
        self.assertTrue(got["probes"])
        _say("uvicorn: %s python: %s CI: %s" % (_uvicorn_script(), sys.version.split()[0], os.environ.get("CI")))
        for pr in got["probes"]:
            _say("worker pid=%s __main__ file=%s rss_mb=%s server=%s backend.server=%s lib.plan_set_health=%s" % (
                pr["pid"], pr["main"], round(pr["rss"] / 1e6) if pr["rss"] else None, pr["server"],
                pr["backend_server"], pr["plan_set_health"]))
        for pr in got["probes"]:
            self.assertFalse(pr["server"], pr)
            self.assertFalse(pr["backend_server"], pr)
            self.assertTrue(pr["plan_set_health"], pr)

    def test_the_control_main_that_imports_server_is_caught(self):
        got = self._serve(control=True)
        self.assertTrue(any(pr["server"] for pr in got["probes"]),
                        "the check cannot fail: a worker of a main that imports server did not show it")


if __name__ == "__main__":
    unittest.main()
