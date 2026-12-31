"""A NUMBER THAT IS GIVEN IS NEVER SHOWN AS "NOT COUNTED" BECAUSE OF A SENTENCE THAT STANDS BESIDE IT (2026-12-30).

A line about things that ARE in the number is marked so in the code (`counted=True`), and the plain page took it for a refusal where it did not
know its words. The sentences are not listed here by hand: every call in the code that writes such a line is looked up in its source, each
has to be reached by a drawing below, and each sentence that comes out goes through the page, the PDF's page and the Excel file beside a number.
Run alone: python -m pytest tests/test_a_counted_number_is_never_said_to_be_not_counted.py
"""
from __future__ import annotations

import ast
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_a_printed_tag_is_counted_only_where_it_is_one_more import NOTE, old_answer  # noqa: E402
from test_every_printed_tag_is_counted_once import Set, THREE, X, box, mid, say  # noqa: E402
from test_every_skipped_tag_is_in_one_list import EIGHT, FIVE, eight, flat, more_sheet, on_the_page, with_print  # noqa: E402

from lib import plan_takeoff_plain as PL  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def written():
    """{(file, first line, last line)} of every call that writes a line with `counted` (one that takes the mark away, counted=False, writes a refusal)"""
    out = set()
    for p in [*sorted((BACKEND / "lib").glob("*.py")), BACKEND / "server.py"]:
        text = p.read_text(encoding="utf-8")
        for n in ast.walk(ast.parse(text)) if "counted=" in text else ():
            name = getattr(getattr(n, "func", None), "id", "") or getattr(getattr(n, "func", None), "attr", "")
            if isinstance(n, ast.Call) and name in ("Line", "_replace") and any(k.arg == "counted" and getattr(k.value, "value", None) is not False for k in n.keywords):
                out.add((p.name, n.lineno, n.end_lineno))
    return out


def confirmed(**said):
    """five units the schedule has, one of them shown by a person; `said`: what else the app knows of the mark"""
    s = with_print(("HP-1 ON ROOF CURB", flat("HP-1 ON ROOF CURB", 1200, 300)), qty=FIVE)
    m = s.model()
    (u,), (it,) = m["units"], [i for i in m["items"] if i["mark"] == "HP-1"]
    it.update(said)
    return s.takeoff(say(u, say(u, {}, "no", points=[(1210, 303)]), "yes", points=[(1210, 303)]), m)


def none_of_them():
    """a person took every place off, and says that this is right"""
    s = Set({1: [("HP-1", 100, 100), ("HP-2", 400, 400)]}, {1: {0, 1}}, tags=("HP-1", "HP-2"), qty={"HP-1": 2, "HP-2": 1}, notes=[(1, "PROVIDE HP-1 HERE", 700, 700)])
    m = s.model()
    (u,), (it,) = m["units"], [i for i in m["items"] if i["mark"] == "HP-1"]
    it.update(against="", says=None, short_floor="", away="", blank="")
    return s.takeoff(say(u, say(u, {}, "no", [mid(box(100, 100))]), "yes"), m)


def scenarios():
    """drawings, and what people said of them, in which each sentence of the count is written"""
    for qty in (FIVE, {"HP-1": 3, "HP-2": 2}, {"HP-1": 4, "HP-2": 2}, {}):
        for t in ("HP-1 IN CLOSET", "HP-7", "CORRIDOR"):
            yield with_print((t, flat(t, 1200, 300)), qty=qty).takeoff()
    yield Set({1: THREE + [("HP-7", 700, 700)]}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 3, "HP-2": 1}).takeoff()
    marks = [t for t, _x, _y in EIGHT]
    for qty in ({}, {t: 1 for t in marks}):
        s = eight({"M-501.00": marks}, qty=qty)
        more_sheet(s, "pg9", "M-102.00", "2ND FLOOR HVAC PLAN", [])
        s.texts = [t for t in s.texts if t["page_id"] != "pg9"]
        yield s.takeoff()
    yield confirmed()
    yield confirmed(against="the schedule says 7", says=7)
    for said in (dict(short_floor="sheet M-109.00 prints 1 more HP-1 tag for the 9TH FLOOR"), dict(blank="the app could read no tags on M-102.00"),
                 dict(blank="the app could read no tags on M-102.00", says=None), dict(away="sheet M-109.00 prints 1 more HP-1 tag, not counted (a plan of a part)")):
        yield confirmed(**{"against": "", "short_floor": "", "blank": "", "away": "", **said})
    yield none_of_them()
    s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 2, "HP-2": 1})
    yield s.takeoff(old_answer(s, 1, removed=[0]))
    yield s.takeoff(old_answer(s, 1, answer="no"))
    s = Set({1: THREE}, {1: {0, 1, 2, 3}}, tags=("HP-1", "HP-2"), qty={"HP-1": 99, "HP-2": 1}, notes=[(1, NOTE, 700, 600), (1, "PROVIDE HP-2 HERE", 700, 700)])
    m = s.model()
    (u,) = m["units"]
    yield s.takeoff(say(u, say(u, {}, "no", [(700 + 36, 703)]), "yes"), m)
    doors = {"record_type": "set_health", "kind": "tags_counted_from_plans", "class": "untagged", "subject": '36" doors', "sheet": "A-101.00", "count": 1, "track": "filed", "floor": "1ST FLOOR PLAN",
             "levels": ["1"], "counted": False, "in_the_count": True, "detail": "1 door is counted by its tag and drawn wider than it says: look at it"}
    yield X.build([*with_print(qty=FIVE).records(), doors], [], {})
    # a No whose place is gone, of a mark that is counted now
    mark = {"record_type": "set_health", "kind": "plan_tag_not_in_schedule", "subject": "C01", "sheet": "A-101.00", "track": "filed", "found_by_shape": True, "family": "DOOR SCHEDULE",
            "proven": {"count": 1, "size": None}}
    aside = {"record_type": "set_health", "kind": "mark_answer_set_aside", "subject": "C01", "sheet": "", "track": "filed", "noun": "door", "answer": "no",
             "said": "Maria on 30 Dec 2026 said C01 on sheet A-102.00 is not a door tag"}
    yield X.build([*with_print(qty=FIVE).records(), mark, aside], [], {})


class ACountedNumber(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """every sentence of a line that is marked as counted, with the call that wrote it"""
        cls.calls, cls.lines, cls.takeoffs = written(), {}, []
        new, replace = X.Line.__new__, X.Line._replace

        def seen(ln):
            at = sys._getframe(2)
            if ln.counted:
                for c in cls.calls:
                    if c[0] == Path(at.f_code.co_filename).name and c[1] <= at.f_lineno <= c[2]:
                        cls.lines.setdefault(c, {})[ln.reason] = ln
            return ln
        with patch.object(X.Line, "__new__", staticmethod(lambda c, *a, **k: seen(new(c, *a, **k)))), patch.object(X.Line, "_replace", lambda self, **k: seen(replace(self, **k))):
            cls.takeoffs = list(scenarios())

    def test_every_call_that_writes_such_a_line_is_reached(self):
        self.assertGreaterEqual(len(self.calls), 13)
        self.assertEqual(sorted(self.calls - set(self.lines)), [], "a sentence no drawing here makes the app say: add one")

    def test_no_sentence_beside_a_number_takes_it_away(self):
        from openpyxl import load_workbook
        for call, lines in sorted(self.lines.items()):
            for said, ln in lines.items():
                for scopes in ((X.BUILDING,), (X.FLOOR,), (X.FLOOR, X.BUILDING)):
                    for least in (False, True):
                        tk = X.Takeoff([X.Line(ln.trade, ln.item, "HP-1", scope, "1ST FLOOR" if scope == X.FLOOR else "", 7.0, "ea", ln.set_label, "", "", "", "", minimum=least) for scope in scopes],
                                       [ln._replace(tag=tag) for tag in ("HP-1", "(all)")])
                        page = PL.plain(tk)
                        (row,) = page.rows
                        self.assertEqual((row.qty, row.minimum, row.why, len(page.not_checked)), (7, least, "", 0), (call, said))
                        self.assertEqual(len(page.to_check), 1, (call, said))
                        self.assertNotIn(PL.NOT_COUNTED + " - ", "".join(PL.html(page)), said)
                first = load_workbook(io.BytesIO(X.write(tk)), read_only=True).worksheets[0]
                words = [str(c) for r in first.iter_rows(values_only=True) for c in r if c is not None]
                self.assertIn("7", " ".join(words), said)
                self.assertNotIn(PL.NOT_COUNTED + " - ", " ".join(words), said)

    def test_a_mark_with_a_number_and_no_refusal_has_it_on_the_page(self):
        n = 0
        for tk in self.takeoffs:
            page = PL.plain(tk)
            held = {(ln.item, ln.tag) for ln in tk.refused if not ln.counted}
            for item, tag in sorted({(ln.item, ln.tag) for ln in tk.lines} - held):
                if (item, "(all)") in held or not any(ln.qty for ln in tk.lines if (ln.item, ln.tag) == (item, tag)):
                    continue
                n += 1
                (row,) = [r for r in page.rows if r.what.split(",")[0].split(" ")[0] == tag.split(",")[0].split(" ")[0]]
                self.assertTrue(row.qty and not row.why, (tag, row, [ln.reason for ln in tk.refused if ln.tag == tag]))
        self.assertGreater(n, 40)

    def test_a_mark_no_schedule_lists_is_at_least_with_that_sentence(self):
        tk = with_print(("HP-7", flat("HP-7", 1200, 300)), qty={}).takeoff()
        (row,) = [r for r in PL.plain(tk).rows if r.what.startswith("HP-7")]
        self.assertEqual((row.qty, row.minimum, row.minimum_why), (1, True, "At least this many - no schedule lists it. Ask the engineer what it is"))
        self.assertIn("HP-7: 1 counted, but no schedule lists it. Ask the engineer what it is", on_the_page(tk, "HP-7"))


if __name__ == "__main__":
    unittest.main()
