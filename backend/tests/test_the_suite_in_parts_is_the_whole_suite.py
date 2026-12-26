"""GitHub runs the backend suite in parts, side by side. A file that is in no part never runs, and nobody would see it."""
import importlib.util
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci_test_parts.py"
YML = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location("ci_test_parts", SCRIPT)
parts_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parts_mod)


def _matrix():
    m = re.search(r"part: \[([\d, ]+)\]", YML)
    assert m, "tests.yml has no list of parts"
    return [int(x) for x in m.group(1).split(",")]


def _of():
    m = re.search(r"ci_test_parts\.py \$\{\{ matrix\.part \}\} (\d+)", YML)
    assert m, "tests.yml does not ask for the files of its part"
    return int(m.group(1))


def test_the_workflow_runs_every_part():
    assert _matrix() == list(range(1, _of() + 1))


@pytest.mark.parametrize("parts", [1, 2, 7, 12, 40])
def test_every_test_file_is_in_exactly_one_part(parts):
    every = parts_mod.files()
    assert len(every) > 1000
    seen = Counter(p for part in parts_mod.split(every, parts) for p in part)
    assert set(seen) == set(every) and set(seen.values()) == {1}


def test_what_the_workflow_prints_is_the_whole_suite():
    n = _of()
    seen = Counter()
    for k in range(1, n + 1):
        r = subprocess.run([sys.executable, str(SCRIPT), str(k), str(n)], capture_output=True, text=True, check=True)
        got = r.stdout.split()
        assert got
        seen.update(got)
    assert Counter(p.relative_to(parts_mod.BACKEND).as_posix() for p in parts_mod.files()) == seen


def test_a_part_that_does_not_exist_is_an_error_and_not_an_empty_list():
    for args in (["0", "4"], ["5", "4"]):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
        assert r.returncode != 0 and not r.stdout.strip()


def test_the_one_check_the_release_reads_is_red_when_a_part_is_not_green():
    """The release script reads the check named "backend suite (pytest)". It must need the parts, run even when one failed,
    and pass only on "success": a cancelled or skipped part is not a pass."""
    job = YML.split("\n  backend-tests:\n", 1)[1].split("\n  frontend-tests:\n", 1)[0]
    assert "name: backend suite (pytest)" in job
    assert "needs: [changes, backend-parts]" in job
    assert "always()" in job
    assert '[ "${{ needs.backend-parts.result }}" = "success" ]' in job
