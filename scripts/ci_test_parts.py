"""The backend suite in parts that run side by side on GitHub.

    python scripts/ci_test_parts.py PART PARTS      the files of one part, one per line, as seen from backend/

Every test file is in exactly one part (backend/tests/test_the_suite_in_parts_is_the_whole_suite.py). Big files are dealt
out first, each to the part with the least so far, so the parts end at about the same time. A file is never split.
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def files():
    """What pytest collects by itself: test_*.py and *_test.py, in every folder below tests/."""
    tests = BACKEND / "tests"
    return sorted({p for pat in ("test_*.py", "*_test.py") for p in tests.rglob(pat)})


def split(paths, parts):
    out = [[] for _ in range(parts)]
    load = [0] * parts
    for p in sorted(paths, key=lambda p: (-p.stat().st_size, p.as_posix())):
        k = load.index(min(load))
        out[k].append(p)
        load[k] += p.stat().st_size + 4000        # a small file still costs its imports
    return [sorted(x) for x in out]


def main(part, parts):
    if not 1 <= part <= parts:
        sys.exit(f"part {part} of {parts} does not exist")
    mine = split(files(), parts)[part - 1]
    if not mine:
        sys.exit("no test file in this part: pytest would then run everything or nothing")
    for p in mine:
        print(p.relative_to(BACKEND).as_posix())


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
