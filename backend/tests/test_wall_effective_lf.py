"""ONE EFFECTIVE LENGTH PER WALL ROW (ruling 2026-12-22, review of 370d3691: P1-3).

  lib.plan_walls.wall_lf is the ONE place a wall row's length is read: its measured length plus the length of the pieces on
  column faces that continue its line (lf_on_column_faces). The export (plan_takeoff_trades), the wall confirmation
  (plan_wall_confirm: its questions and /wall-takeoff) and the reader's own totals all call it; no other code reads the
  carried field, or a stored wall's raw `lf`, for a quantity. The export and the route agree.
Run alone: python -m pytest tests/test_wall_effective_lf.py
"""
from __future__ import annotations

import copy
import re
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import wall_confirm_fixture as F  # noqa: E402
from test_wall_confirm import ans  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_walls as W  # noqa: E402


def confirm_all(rows):
    a = {}
    for u in wc.questions(rows, {})["questions"]:
        a.update(ans(u, wc.YES))
    return wc.takeoff(rows, a)


def floor_totals(t):
    return {f["name"]: f["lf_total"] for f in t["floors"]}


class TheOneFunction(unittest.TestCase):
    def test_it_is_the_measured_length_plus_the_carried_length(self):
        self.assertEqual(W.wall_lf({"lf": 10.0}), 10.0)
        self.assertEqual(W.wall_lf({"lf": 10.0, "lf_on_column_faces": 1.3}), 11.3)
        self.assertEqual(W.wall_lf({"lf": None}), 0.0)
        self.assertEqual(W.wall_lf({"payload": {"lf": 4.0, "lf_on_column_faces": 2.0}}), 6.0)


class TheWallConfirmationCountsTheCarriedLength(unittest.TestCase):
    def test_the_route_takeoff_includes_the_length_carried_from_column_faces(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="typed", lf=100.0)]
        r2 = copy.deepcopy(rows)
        for r in r2:
            if r["payload"]["kind"] == "wall":
                r["payload"]["lf_on_column_faces"] = 5.0
        self.assertEqual(floor_totals(confirm_all(rows)), {"2nd floor": 100.0})
        self.assertEqual(floor_totals(confirm_all(r2)), {"2nd floor": 105.0})

    def test_the_question_says_the_length_a_yes_puts_in_the_takeoff(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="unproven", lf=30.0, measured="P1A")]
        rows[1]["payload"]["lf_on_column_faces"] = 2.0
        u = wc.questions(rows, {})["questions"][0]
        self.assertAlmostEqual(u["lf"], 32.0, delta=0.01)


class TheExportAndTheRouteAgree(unittest.TestCase):
    def test_the_carried_length_moves_both_by_the_same_amount(self):
        from test_takeoff_trade_sheets import wall as tt_wall
        a = tt_wall("w1", "P1A", 10.0)
        b = copy.deepcopy(a)
        b["payload"]["lf_on_column_faces"] = 1.3
        gross = lambda rs: sum(l.qty for l in TT.build(wall_rows=rs).lines if l.basis.startswith("Gross"))  # noqa: E731
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="typed", lf=10.0)]
        r2 = copy.deepcopy(rows)
        r2[1]["payload"]["lf_on_column_faces"] = 1.3
        d_export = gross([b]) - gross([a])
        d_route = floor_totals(confirm_all(r2))["2nd floor"] - floor_totals(confirm_all(rows))["2nd floor"]
        self.assertAlmostEqual(d_export, 1.3, delta=0.01)
        self.assertAlmostEqual(d_route, d_export, delta=0.01)


def strip_python(src: str) -> str:
    """The code only: comments and docstrings removed (a sentence SAYING a field name is not a read of it)."""
    import io
    import tokenize
    out = []
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT:
            continue
        if tok.type == tokenize.STRING and prev in (None, tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT, tokenize.NL):
            out.append((tok.start, '""'))
            prev = tok.type
            continue
        out.append((tok.start, tok.string))
        prev = tok.type
    return " ".join(s for _p, s in out)


class NoOtherCodeReadsTheRawField(unittest.TestCase):
    #: the writers of the field: the reader that measures it and the row writer that stores it, and the one function
    WRITERS = {"lib/plan_walls_ink.py", "lib/plan_walls.py"}

    def files(self):
        out = [BACKEND / "server.py"]
        out += sorted((BACKEND / "lib").glob("*.py"))
        out += sorted((BACKEND / "routes").glob("*.py")) if (BACKEND / "routes").exists() else []
        return out

    def test_only_the_one_function_and_the_writers_name_the_carried_field(self):
        bad = []
        for f in self.files():
            rel = f.relative_to(BACKEND).as_posix()
            code = strip_python(f.read_text(encoding="utf-8"))
            if "lf_on_column_faces" in code and rel not in self.WRITERS:
                bad.append(rel)
        self.assertEqual(bad, [])

    def test_the_consumers_of_stored_wall_rows_never_read_a_raw_lf(self):
        raw = re.compile(r"""\b(?:p|payload|_p\s*\(\s*\w+\s*\))\s*(?:\.\s*get\s*\(\s*["']lf["']|\[\s*["']lf["']\s*\])""")
        bad = []
        for rel in ("lib/plan_takeoff_trades.py", "lib/plan_wall_confirm.py", "server.py"):
            code = strip_python((BACKEND / rel).read_text(encoding="utf-8"))
            bad += [(rel, m.group(0)) for m in raw.finditer(code)]
        self.assertEqual(bad, [])
        for rel in ("lib/plan_takeoff_trades.py", "lib/plan_wall_confirm.py"):
            self.assertRegex(strip_python((BACKEND / rel).read_text(encoding="utf-8")), r"\bwall_lf\s*\(", rel)

    def test_the_one_function_is_defined_once(self):
        defs = [f.relative_to(BACKEND).as_posix() for f in self.files()
                if re.search(r"^def wall_lf\(", f.read_text(encoding="utf-8"), re.M)]
        self.assertEqual(defs, ["lib/plan_walls.py"])


if __name__ == "__main__":
    unittest.main()
