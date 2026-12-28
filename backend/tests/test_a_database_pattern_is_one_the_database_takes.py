"""Mongo reads a "$regex" text with PCRE2, not with Python's `re`: a \\u2019 or a (?P<name>...) that Python takes makes the real database refuse
the whole read, and no test on a fake database (which runs Python's `re`) can see it. So every pattern handed to it is looked at here."""
import importlib
import re
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
#: written in Python's own spelling only: PCRE2 refuses these, or reads them as something else
PYTHON_ONLY = re.compile(r"(?<!\\)(?:\\\\)*(?:\\[uUL]|\\N\{|\\Z|\(\?P[<=>])")
USED = re.compile(r"\"\$regex\":\s*(?:([A-Za-z_][\w.]*)|(?:r?\"((?:[^\"\\]|\\.)*)\"))")


def _used():
    for path in [BACKEND / "server.py", *sorted((BACKEND / "lib").glob("*.py"))]:
        for n, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            for name, text in USED.findall(line):
                yield f"{path.name}:{n}", name, text


def _constants():
    return {(where, name) for where, name, _t in _used() if re.search(r"\.?[A-Z][A-Z_]{3,}$", name)}


def _value(name):
    mod, _, const = name.rpartition(".")
    text = (BACKEND / "server.py").read_text(encoding="utf-8")
    if not mod:
        m = re.search(rf"from lib\.(\w+) import [^\n]*\b{const}\b", text) or re.search(rf"from lib\.(\w+) import \((?:[^)]*\n)*?[^)]*\b{const}\b", text)
        mod = m.group(1) if m else ""
    m = re.search(rf"from lib import (\w+) as {mod}\b", text)
    return getattr(importlib.import_module("lib." + (m.group(1) if m else mod)), const) if mod else None


def test_the_scan_finds_the_patterns():
    names = {n for _w, n in _constants()}
    assert {"plan_named_levels.QUERY", "plan_named_levels.CONTEXT_QUERY", "plan_floor_to_floor.LEVEL_MARK_QUERY"} <= names


@pytest.mark.parametrize("where,name", sorted(_constants()))
def test_a_named_pattern_has_no_python_only_spelling(where, name):
    got = _value(name)
    assert isinstance(got, str), f"{where}: {name} was not found, so it is not checked"
    assert not PYTHON_ONLY.search(got), f"{where}: {name} holds {PYTHON_ONLY.search(got).group(0)}, which Mongo refuses"


def test_a_written_out_pattern_has_no_python_only_spelling():
    bad = [(w, t) for w, _n, t in _used() if t and PYTHON_ONLY.search(t)]
    assert not bad


def test_the_named_level_query_still_finds_what_it_found():
    from lib import plan_named_levels as nl
    rx = re.compile(nl.QUERY, re.I)
    for said in ("2ND FLOOR 126.21'", "ROOF 126.21\u2019", "CELLAR (98.40)", "+9\u2032 - 6", "\u00b1 10' - 0", "EL. 20", "ELEV: +12"):
        assert rx.search(said), said
    for said in ("2ND FLOOR", "ROOM 12", "WOOD DOOR"):
        assert not rx.search(said), said


@pytest.mark.parametrize("text,bad", [(r"a\u2019", True), (r"\\u2019", False), (r"(?P<n>x)", True), (r"x\Z", True), ("\u2019", False), (r"\bEL\b", False)])
def test_what_counts_as_python_only(text, bad):
    assert bool(PYTHON_ONLY.search(text)) is bad
