"""THE FLOORS OF A SENTENCE ARE SAID FROM THE GROUND UP, the same way every time. They come out of sets of words, whose order
changes from one start of the program to the next: one take-off said "the roof and the cellar", the next "the cellar and the roof"."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from lib import plan_takeoff_export as X  # noqa: E402

#: what a take-off of six plans says of a window that only the second floor has, run in a program of its own
RUN = """
import sys; sys.path[:0] = [{backend!r}, {tests!r}]
import test_a_door_with_a_number_for_a_mark_has_its_line as B
from lib import plan_takeoff_export as X
B.FLOOR = dict(p1=("A-100.00", "CELLAR PLAN"), p2=("A-101.00", "1ST FLOOR PLAN"), p3=("A-102.00", "2ND FLOOR PLAN"),
               p4=("A-103.00", "3RD FLOOR PLAN"), p5=("A-104.00", "ROOF PLAN"), p6=("A-105.00", "BULKHEAD PLAN"))
B.PAGES = list(B.FLOOR)
t = X.build(B.records([(p, "WINDOW SCHEDULE", "W1", 1) for p in B.PAGES] + [("p3", "WINDOW SCHEDULE", "W5", 2)]))
print(next(w for ln in t.lines for w in ln.check.split("; ") if ln.tag == "W5" and "tag was found on" in w))
"""


def _said(seed):
    run = subprocess.run([sys.executable, "-B", "-c", RUN.format(backend=str(HERE.parent), tests=str(HERE))], capture_output=True,
                         text=True, env=dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONUTF8="1"), timeout=120)
    assert run.returncode == 0, run.stderr[-1500:]
    return run.stdout.strip().splitlines()[-1]


def test_two_starts_of_the_program_say_the_floors_the_same_way():
    said = {_said(seed) for seed in (1, 2, 3)}
    assert said == {"W5 is in the window schedule, but no W5 window tag was found on the cellar, floors 1, 3, the roof and the bulkhead."}


@pytest.mark.parametrize("levels, words", [
    (["roof", "3", "cellar", "2", "4"], "the cellar, floors 2 to 4 and the roof"),
    (["bulkhead", "roof", "penthouse", "1"], "floor 1, the penthouse, the roof and the bulkhead"),
    (["basement", "sub-cellar", "cellar"], "the sub-cellar, the cellar and the basement"),
    (["roof"], "the roof"), (["2", "1"], "floors 1, 2"),
])
def test_from_the_ground_up_whatever_order_they_come_in(levels, words):
    assert X._level_words(levels) == X._level_words(levels[::-1]) == X._level_words(set(levels)) == words
