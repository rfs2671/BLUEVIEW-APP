"""VENTS, ROOF DRAINS AND FLOOR DRAINS THAT CARRY NO ROUND TAG are read, named by the label beside them, and compared; what has no name is
counted and said (lib.plan_stacks_symbols, lib.plan_clash_symbols).

A roof plan prints "V.T.R." or "C.F.R.D" beside a small circle and has no round tags: every one of them was lost without a word.

Generated drawings with a known truth only. A tree without the change fails by assertion."""
from __future__ import annotations

import importlib
import math
import os
import random
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import _circle, _line, _poly, _ps, _tag  # noqa: E402
from tests.test_a_layerless_riser_is_followed_by_ink import BLACK, GREY, _filled_tri, _ink, _row_sheet  # noqa: E402

PEN = 1.86


def _mod(name):
    try:
        return importlib.import_module("lib." + name)
    except ImportError as e:
        raise AssertionError(f"lib.{name} is not importable: {e}")


def _w(text, x, y, h=8.0, d="ltr"):
    """A word whose box starts at x and is centred on y."""
    w = 0.6 * h * len(text)
    return (text, x, y - h / 2, x + w, y + h / 2, d) if d == "ltr" else (text, x - h / 2, y - w, x + h / 2, y, d)


class Page:
    def __init__(self, drawings, boxes=(), width=2592.0, height=1728.0):
        self.drawings, self.directed_word_boxes = list(drawings), list(boxes)
        self.words = [(b[0], (b[1] + b[3]) / 2, (b[2] + b[4]) / 2) for b in boxes]
        self.width, self.height = width, height


def _pipe(x, y, r=2.25, pen=PEN, colour=BLACK):
    return _ink(_circle(x, y, r, ""), colour, pen)


def _tagged():
    """The part of a sheet that proves its plumbing pen: a round tag whose arrow ends on one pipe."""
    page, centres = _row_sheet(1, lattice=False)
    return list(page.drawings), centres


def _read(*pages):
    """name_symbols over the pages of one set."""
    PS, Y = _ps("locate"), _mod("plan_stacks_symbols")
    cands = {}
    for i, p in enumerate(pages):
        got = PS.locate(p)
        assert "symbol_candidates" in got, "locate offers no pipe symbols"
        cands[i] = got["symbol_candidates"]
    out = Y.name_symbols(cands)
    return [out[i] for i in range(len(pages))]


def _kinds(found):
    return sorted(s["kind"] for s in found["symbols"])


class ASheetWithNoLayers(unittest.TestCase):

    def test_a_vent_is_named_by_the_label_beside_it(self):
        d, _c = _tagged()
        d.append(_pipe(1000, 800))
        f, = _read(Page(d, [_w("V.T.R.", 990, 790)]))
        self.assertEqual([(s["kind"], s["system"], s["through"], s["x"], s["y"]) for s in f["symbols"]],
                         [("vent through the roof", "vent", True, 1000.0, 800.0)])
        self.assertEqual(f["unread"], [])

    def test_a_pipe_that_a_round_tag_points_at_is_not_read_twice(self):
        d, centres = _tagged()
        x, y = centres[0]
        f, = _read(Page(d, [_w("V.T.R.", x - 10, y + 12)]))
        self.assertEqual((f["symbols"], f["unread"]), ([], []))
        self.assertEqual(len(f["labels_alone"]), 1)

    def test_a_roof_drain_and_its_overflow_drain_each_keep_their_own_label_and_size(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800), _pipe(1007.2, 800)]
        words = [_w('4"', 952, 795), _w("C.F.R.D", 965, 795, 7), _w('6"', 1014, 795), _w("O.D", 1027, 795)]
        f, = _read(Page(d, words))
        self.assertEqual([(s["x"], s["kind"], s["size"]) for s in sorted(f["symbols"], key=lambda s: s["x"])],
                         [(1000.0, "roof drain", '4"'), (1007.2, "overflow drain", '6"')])

    def test_a_circle_with_no_name_is_counted_with_its_place(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800), _pipe(1400, 900)]
        f, = _read(Page(d, [_w("FD", 995, 812)]))
        self.assertEqual(_kinds(f), ["floor drain"])
        self.assertEqual([(u["x"], u["y"]) for u in f["unread"]], [(1400.0, 900.0)])
        self.assertTrue(f["unread"][0]["why"])

    def test_the_grey_background_and_note_balloons_are_not_pipes(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800, colour=GREY, pen=0.6), _pipe(1200, 800, r=6.0), _pipe(1300, 800, pen=0.72)]
        f, = _read(Page(d, [_w("4", 1197.6, 800), _w("FD", 995, 812)]))
        self.assertEqual((f["symbols"], f["unread"]), ([], []))

    def test_a_round_symbol_of_another_size_is_counted_apart(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800, r=1.4), _pipe(1100, 800, pen=0.5), _pipe(1200, 800, r=0.6), _pipe(1300, 800, pen=0.5, colour=GREY)]
        f, = _read(Page(d))
        self.assertEqual((f["unread"], f["other_round"]), ([], 2))          # a dot and the grey background are neither

    def test_the_letter_d_is_not_a_circle(self):
        d, _c = _tagged()
        a = [math.radians(v) for v in range(-60, 61, 12)]
        pts = [(1000 + 2.25 * math.cos(v), 800 + 2.25 * math.sin(v)) for v in a]
        d.append(_ink(_poly(pts + [pts[0]], ""), BLACK, PEN))
        f, = _read(Page(d))
        self.assertEqual((f["unread"], f["other_round"]), ([], 0))

    def test_a_sentence_and_a_legend_line_name_nothing(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800), _pipe(1300, 800)]
        words = [_w("PIPE", 975, 812), _w("TO", 998, 812), _w("FD", 1011, 812),            # "PIPE TO FD"
                 _w("FD", 1310, 800), _w("FLOOR", 1350, 800), _w("DRAIN", 1380, 800)]      # legend: FD    FLOOR DRAIN
        f, = _read(Page(d, words))
        self.assertEqual(f["symbols"], [])
        self.assertEqual(len(f["unread"]), 2)

    def test_a_label_between_two_circles_names_neither(self):
        d, _c = _tagged()
        d += [_pipe(990, 800), _pipe(1015, 800)]
        f, = _read(Page(d, [_w("FD", 997.7, 800)]))
        self.assertEqual(f["symbols"], [])
        self.assertEqual((len(f["unread"]), len(f["labels_alone"])), (2, 1))

    def test_a_label_on_a_pointer_line_names_what_the_arrow_ends_on(self):
        d, _c = _tagged()
        d += [_pipe(1000, 800), _pipe(1102, 768)]                                         # the second stands right beside the words
        d += [_ink(_line((1096, 750), (1080, 750), ""), BLACK, 0.7), _ink(_line((1080, 750), (1016, 791), ""), BLACK, 0.7)]
        u = (-(1016 - 1003) / math.hypot(13, 7), 7 / math.hypot(13, 7))
        d.append(_filled_tri((1016 - 1.7 * u[1], 791 + 1.7 * u[0]), (1016 + 11 * u[0], 791 + 11 * u[1]), (1016 + 1.7 * u[1], 791 - 1.7 * u[0])))
        f, = _read(Page(d, [_w("PROVIDE", 1098, 750), _w("SCUPPER", 1135, 750)]))
        self.assertEqual([(s["x"], s["kind"]) for s in f["symbols"]], [(1000.0, "scupper")])
        self.assertEqual([u_["x"] for u_ in f["unread"]], [1102.0])

    def test_turned_lettering_names_its_symbol_too(self):
        d, _c = _tagged()
        d.append(_pipe(1000, 800))
        f, = _read(Page(d, [_w("V.T.R.", 1010, 812, d="btt")]))
        self.assertEqual(_kinds(f), ["vent through the roof"])

    def test_a_sheet_without_tags_takes_the_pen_of_the_other_sheets(self):
        d, _c = _tagged()
        roof = [_pipe(1000, 800), _pipe(500, 500)]
        _first, f = _read(Page(d), Page(roof, [_w("VTR", 992, 790)]))
        self.assertEqual((_kinds(f), len(f["unread"])), (["vent through the roof"], 1))

    def test_a_set_without_any_tag_takes_the_pen_of_a_symbol_that_carries_its_name(self):
        f, = _read(Page([_pipe(1000, 800), _pipe(500, 500), _pipe(700, 700, colour=GREY, pen=0.3)], [_w("VTR", 992, 790)]))
        self.assertEqual((_kinds(f), len(f["unread"])), (["vent through the roof"], 1))
        f, = _read(Page([_pipe(1000, 800)]))
        self.assertEqual((f["symbols"], f["unread"], f["pen"]), ([], [], []))


class ASheetWithLayers(unittest.TestCase):

    def _sheet(self, *more):
        d = _tag(400, 400) + [_line((411.3, 400), (500, 400), "P-TEXT"),
                              _poly([(500, 398), (506, 400), (500, 402), (500, 398)], "P-TEXT"), _circle(508, 400, 2.25, "P-Pipe-Sswr-Vent")]
        return Page(d + list(more))

    def test_a_circle_on_a_pipe_layer_is_a_pipe_of_that_system(self):
        f, = _read(self._sheet(_circle(1000, 800, 2.25, "P-Pipe-Strm-Dran"), _circle(1200, 800, 2.25, "P-Pipe-Other")))
        self.assertEqual([(s["kind"], s["system"]) for s in f["symbols"]], [("pipe", "storm")])
        self.assertEqual([u["x"] for u in f["unread"]], [1200.0])

    def test_a_drain_on_the_drain_layer_is_one_drain(self):
        lay = "P-Fixt-Dran-Roof"
        rings = [_circle(1000, 800, r, lay) for r in (2.2, 4.0, 6.7)] + [_circle(1013.2, 800, r, lay) for r in (2.2, 4.0, 6.5)]
        square = _poly([(1500, 900), (1504, 900), (1504, 904), (1500, 904), (1500, 900)], "P-Fixt-Dran-Flor")
        bare = _poly([(1700, 900), (1704, 900), (1704, 904), (1700, 904), (1700, 900)], "P-Fixt-Dran-Flor")
        f, = _read(self._sheet(*rings, square, _circle(1502, 902, 1.7, "P-Fixt-Dran-Flor"), bare,
                               _circle(1900, 900, 2.25, "XREF|P-Fixt-Dran-Flor"), _circle(1800, 900, 2.25, "P-Fixt-Dran-Text")))
        self.assertEqual(_kinds(f), ["drain", "roof drain", "roof drain"])
        self.assertEqual([round(u["x"]) for u in f["unread"]], [1702])

    def test_a_tank_on_the_drain_layer_is_no_drain(self):
        """A storage tank's outline with its pipe ends inside; beside it the drain of the same room, and a dome drain with bolts about its rim."""
        lay = "P-Fixt-Dran-Flor"
        for r in (9.0, 16.0, 21.0):
            ports = [_circle(1000 + r * dx, 800 + r * dy, r / 16, lay) for dx, dy in ((-.3, 0), (0, 0), (.3, 0), (0, .9), (0, -.9), (.9, 0), (-.9, 0))]
            dome = [_circle(1200, 800, q, lay) for q in (r, .6 * r, .4 * r)] + [
                _circle(1200 + .85 * r * dx, 800 + .85 * r * dy, r / 16, lay) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            f, = _read(self._sheet(_circle(1000, 800, r, lay), *ports, _circle(1000 + 2 * r, 800, 2.6, lay), *dome))
            self.assertEqual(sorted(round(s["x"]) for s in f["symbols"]), sorted([1000 + 2 * round(r), 1200]), r)
            self.assertEqual((f["unread"], f["other_round"]), ([], 1), r)


class NothingMissedNothingInvented(unittest.TestCase):

    NAMES = {"V.T.R.": "vent through the roof", "FD": "floor drain", "F.D.": "floor drain", "R.D.": "roof drain", "O.D": "overflow drain",
             "AD-2": "area drain", "C.O.": "cleanout"}

    def test_every_drawn_symbol_is_named_or_counted_and_nothing_else_is(self):
        rnd = random.Random(20261223)
        for trial in range(120):
            d, _c = _tagged()
            boxes, truth, bare = [], {}, set()
            cells = [(700 + 130 * i, 150 + 90 * j) for i in range(10) for j in range(15)]
            rnd.shuffle(cells)
            r = 2.25 * rnd.uniform(0.9, 1.1)
            for k, (x, y) in enumerate(cells[:rnd.randint(5, 60)]):
                x, y = round(x + rnd.uniform(-15, 15), 2), round(y + rnd.uniform(-15, 15), 2)
                what = rnd.random()
                if what < 0.45:
                    t = rnd.choice(list(self.NAMES))
                    h = rnd.uniform(6, 11)
                    side, gap = rnd.choice("UDLR"), rnd.uniform(0.2, 1.7) * h
                    w = 0.6 * h * len(t)
                    bx, by = {"U": (x - w / 2, y - r - gap - h / 2), "D": (x - w / 2, y + r + gap + h / 2),
                              "L": (x - r - gap - w, y), "R": (x + r + gap, y)}[side]
                    boxes.append(_w(t, bx, by, h))
                    d.append(_pipe(x, y, r))
                    truth[(x, y)] = self.NAMES[t]
                elif what < 0.6:
                    d.append(_pipe(x, y, r))
                    bare.add((x, y))
                elif what < 0.7:
                    d.append(_pipe(x, y, r, pen=0.6, colour=GREY))
                elif what < 0.8:
                    d += [_pipe(x, y, 7.0, pen=1.08)]
                    boxes.append(_w("3", x - 2.4, y))
                elif what < 0.9:
                    boxes += [_w("SEE", x - 30, y), _w("FD", x - 10, y), _w("SCHEDULE", x + 4, y)]
                else:
                    d.append(_ink(_poly([(x - 2, y - 2), (x + 2, y - 2), (x + 2, y + 2), (x - 2, y + 2), (x - 2, y - 2)], ""), BLACK, PEN))
            f, = _read(Page(d, boxes))
            got = {(s["x"], s["y"]): s["kind"] for s in f["symbols"]}
            self.assertEqual((sorted(got.items() - truth.items()), sorted(truth.items() - got.items()), trial), ([], [], trial))
            self.assertEqual({(u["x"], u["y"]) for u in f["unread"]}, bare, trial)


class TheStoredRow(unittest.TestCase):

    def test_the_new_row_stands_beside_the_old_ones_and_changes_none(self):
        PS = _ps("run_stacks")
        d, _c = _tagged()
        plain, more = Page(d), Page(d + [_pipe(1000, 800), _pipe(1100, 900)], [_w("V.T.R.", 990, 790)])
        p = {"page_id": "p", "sheet_number": "P-106", "sheet_title": "PLUMBING - ROOF PLAN", "page_number": 1, "discipline": "PLUMBING"}

        def rows(page):
            return PS.run_stacks([("filed", [p])], lambda pg: page, reader=lambda png: [], place=False)["rows"]
        a, b = rows(plain), rows(more)
        new = [r for r in b if r["record_type"] == "pipe_symbols"]
        self.assertEqual(len(new), 1)
        self.assertEqual([r for r in a if r["record_type"] == "stack"], [r for r in b if r["record_type"] == "stack"])
        self.assertEqual({r["record_type"] for r in b} - {r["record_type"] for r in a}, set())
        r = new[0]
        self.assertEqual((r["plumbing_page_id"], r["track"], len(r["symbols"]), len(r["unread"])), ("p", "filed", 1, 1))
        self.assertIsNone(r["symbols"][0]["at_arch"])
        self.assertTrue(r["placement_refused"])

    def test_a_reader_that_fails_is_said_on_the_row_and_loses_no_stack(self):
        from unittest.mock import patch
        PS, Y = _ps("run_stacks"), _mod("plan_stacks_symbols")
        d, _c = _tagged()
        p = {"page_id": "p", "sheet_number": "P-106", "sheet_title": "PLUMBING - ROOF PLAN", "page_number": 1, "discipline": "PLUMBING"}
        with patch.object(Y, "candidates", side_effect=ValueError("x")):
            rows = PS.run_stacks([("filed", [p])], lambda pg: Page(d), reader=lambda png: [], place=False)["rows"]
        self.assertEqual([r["status"] for r in rows if r["record_type"] == "pipe_symbols"], ["failed"])
        self.assertTrue([r for r in rows if r["record_type"] == "stack"])


# ── the comparison ─────────────────────────────────────────────────────────

PPI = 1.5
A_REF = {"page_id": "a", "sheet_number": "A-900", "sheet_title": "ROOF PLAN"}
REG = {"dx": 0.0, "dy": 0.0, "usable": True, "margin": 4.0, "max_in": 0.5, "rms_in": 0.3}


def _symbol(kind, x, y, system="storm", label="X", through=True):
    return {"x": x, "y": y, "r": 2.25, "kind": kind, "system": system, "through": through, "how": "label", "label": label, "size": None,
            "at_arch": [x, y]}


def _row(symbols=(), unread=(), **kw):
    return dict({"record_type": "pipe_symbols", "status": "read", "track": "filed", "plumbing_sheet": "P-106", "plumbing_page_id": "p",
                 "arch_sheet": "A-900", "arch_page_id": "a", "a_sheet": A_REF, "registration": REG, "placement_refused": None,
                 "symbols": list(symbols), "unread": list(unread), "labels_alone": [], "tags_lost": [], "other_round": 0}, **kw)


def _hole(system, x, y):
    return {"record_type": "sleeve", "track": "filed", "floor": "roof", "a_sheet": A_REF, "sheet": {"page_id": "s", "sheet_title": "ROOF SLEEVES"},
            "system": system, "kind": "round", "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 4.0}}


def _ctx(row, holes=(), structure=(), arch=None, lined=True):
    M = _mod("plan_clash_more")
    seg = {"record_type": "pipe_segments", "track": "filed", "plumbing_page_id": "p", "arch_page_id": "a"}
    page = types.SimpleNamespace(directed_word_boxes=list(arch or ()), close=lambda: None)
    return M.Ctx(plumbing=[row, seg], sleeves=list(holes), structure=list(structure), scales={"a": PPI},
                 pages=[dict(A_REF, page_number=1)], facts={"labels": {"a": [{"text": "MECH ROOM", "x": 1000, "y": 780}]}},
                 gated={"plumbing": [seg], "sleeves": list(holes), "structure": list(structure)},
                 result={"floors": [{"floor": "roof", "track": "filed", "status": "checked"}] if lined else []},
                 open_page=(lambda r: page) if arch is not None else None)


def _run(*a, **kw):
    Z = _mod("plan_clash_symbols")
    out = Z.clash_more(_ctx(*a, **kw))
    return out["items"], out["lines"]


FAR = 120 * PPI          # ten feet on the building


class TheComparison(unittest.TestCase):

    def test_a_drain_with_its_hole_is_no_item_and_one_without_is(self):
        s = [_symbol("roof drain", 1000, 800, label="R.D."), _symbol("overflow drain", 1010, 800, label="O.D")]
        items, lines = _run(_row(s), [_hole("storm", 1003, 800), _hole("storm", 1010, 803)])
        self.assertEqual(items, [])
        self.assertTrue([l for l in lines if l["state"] == "compared" and l["kind"] == "unread_pipe_symbols"])
        items, _l = _run(_row(s), [_hole("storm", 1000 + FAR, 800), _hole("storm", 1010 + FAR, 800)])
        self.assertEqual(len(items), 1)                                       # a pair of drains is one place
        self.assertIn("about 10 ft", items[0]["story"][0])
        self.assertIn("mech room", items[0]["place"].lower())
        self.assertEqual((items[0]["status"], len(items[0]["crop"]["marks"])), ("flag", 2))

    def test_one_hole_serves_one_pipe(self):
        s = [_symbol("roof drain", 1000, 800), _symbol("overflow drain", 1010, 800)]
        items, _l = _run(_row(s), [_hole("storm", 1005, 800)])
        self.assertEqual(len(items), 1)

    def test_a_hole_of_another_kind_does_not_count_and_one_of_no_told_kind_does(self):
        s = [_symbol("roof drain", 1000, 800)]
        self.assertEqual(len(_run(_row(s), [_hole("vent", 1000, 800)])[0]), 1)
        self.assertEqual(len(_run(_row(s), [_hole(None, 1000, 800), _hole("storm", 1900, 800)])[0]), 0)

    def test_the_vents_of_a_roof_are_one_item(self):
        s = [_symbol("vent through the roof", 600 + 200 * i, 800, "vent", "VTR") for i in range(5)]
        items, _l = _run(_row(s), [_hole("vent", 600, 803)] + [_hole("vent", 700 + 200 * i, 800) for i in range(6)])
        self.assertEqual(len(items), 1)
        self.assertIn("4 of 5 vents", items[0]["title"])

    def test_not_proven_to_line_up_is_check_on_site(self):
        items, _l = _run(_row([_symbol("roof drain", 1000, 800)]), [_hole("storm", 1000 + FAR, 800)], lined=False)
        self.assertEqual(items[0]["status"], "within_tolerance")
        self.assertIn("Check on site", items[0]["story"][1])

    def test_a_drain_in_a_column(self):
        col = {"element": "column", "tag": "C4", "track": "filed", "a_sheet": A_REF, "s_sheet": {"page_id": "st", "sheet_number": "S-106"},
               "level": "ROOF", "registration": REG, "attrs": {"material": "concrete", "drawn_as": "at_level"},
               "polygon_a": [[980, 780], [1020, 780], [1020, 820], [980, 820]]}
        items, _l = _run(_row([_symbol("roof drain", 1000, 800)]), structure=[col])
        self.assertEqual([(i["status"], i["rank"]) for i in items], [("flag", 1)])
        self.assertIn("concrete column", items[0]["title"])
        self.assertEqual(_run(_row([_symbol("roof drain", 1100, 800)]), structure=[col])[0], [])

    def test_the_architects_drain_elsewhere_is_said(self):
        far = [_w("AREA", 1000 + FAR, 800), _w("DRAIN", 1024 + FAR, 800)]
        items, _l = _run(_row([_symbol("roof drain", 1000, 800)]), arch=far)
        self.assertEqual(len(items), 1)
        self.assertIn("AREA DRAIN", items[0]["story"][0])
        near = [_w("R.D.", 1005, 812)]
        self.assertEqual(_run(_row([_symbol("roof drain", 1000, 800)]), arch=near)[0], [])

    def test_a_round_outline_wider_than_a_drain_is_not_compared_and_said(self):
        s = dict(_symbol("drain", 1000, 800, "drain"), r=14 * PPI)
        items, lines = _run(_row([s]), [_hole("sanitary", 1000 + FAR, 800)])
        self.assertEqual(items, [])
        self.assertTrue(any("wider than 24 in" in l["why"] for l in lines if l["state"] == "not_compared"), lines)

    def test_untagged_pipes_are_called_compared_only_where_their_plan_was(self):
        """A plan the gate refused, or a floor with no concrete read, has compared nothing."""
        pipe = _symbol("pipe", 1000, 800, "sanitary", None, None)
        row = _row([pipe])
        self.assertFalse([l for l in _run(row)[1] if l["state"] == "compared" and "1 pipe" in l["text"]])
        ctx = _ctx(row)
        ctx.gated["plumbing"] = []
        lines = _mod("plan_clash_symbols").clash_more(ctx)["lines"]
        self.assertEqual([l["state"] for l in lines], ["not_compared"])

    def test_a_drain_of_another_sort_says_nothing(self):
        far = [_w("R.D.", 1000 + FAR, 800)]
        items, lines = _run(_row([_symbol("area drain", 1000, 800)]), arch=far)
        self.assertEqual(items, [])
        self.assertTrue(any("prints no drain of that sort" in l["why"] for l in lines if l["state"] == "not_compared"), lines)
        self.assertFalse(any("architect" in l["text"] for l in lines if l["state"] == "compared"), lines)
        self.assertEqual(_run(_row([_symbol("floor drain", 1000, 800, "drain")]), arch=far)[0], [])

    def test_a_plan_whose_drains_were_all_moved_is_one_item(self):
        s = [_symbol("floor drain", 300 + 200 * i, 800, "drain") for i in range(8)]
        items, _l = _run(_row(s), [_hole("sanitary", 300, 1500)])
        self.assertEqual((len(items), len(items[0]["crop"]["marks"])), (1, 8))
        self.assertIn("8 places", items[0]["title"])

    def test_a_sheet_that_was_read_and_not_compared_is_not_called_compared(self):
        _i, lines = _run(_row([_symbol("area drain", 1000, 800)], level="BELOW_SLAB"))
        self.assertEqual([l["state"] for l in lines], ["not_compared"])

    def test_what_was_not_read_is_said_with_its_places(self):
        u = [{"x": 1000, "y": 790, "r": 2, "why": "no name", "at_arch": [1000, 790]}, {"x": 1001, "y": 760, "r": 2, "why": "no name", "at_arch": [1001, 760]}]
        _i, lines = _run(_row(unread=u))
        said = [l for l in lines if l["state"] == "not_compared"]
        self.assertEqual(said[0]["what"], "P-106: 2 pipes or drains on this sheet were not read")
        self.assertIn("near mech room (2)", said[0]["why"])

    def test_a_plan_that_is_not_placed_makes_no_item_and_says_so(self):
        s = dict(_symbol("roof drain", 1000, 800), at_arch=None)
        items, lines = _run(_row([s], placement_refused="no"), [_hole("storm", 1000 + FAR, 800)])
        self.assertEqual(items, [])
        self.assertTrue([l for l in lines if l["state"] == "not_compared" and "1 roof drain" in l["what"]])

    def test_every_drain_far_from_a_hole_is_an_item_and_no_other_is(self):
        rnd = random.Random(7)
        for trial in range(80):
            symbols, holes, lost = [], [], set()
            for i in range(rnd.randint(1, 6)):
                x, y = 300 + 200 * (i % 6) + 0.0, 300 + 250 * (i // 6) + 0.0
                symbols.append(_symbol("floor drain", x, y, "drain", "FD"))
                a = rnd.uniform(0, 2 * math.pi)
                off = rnd.choice((rnd.uniform(0, 29), rnd.uniform(31, 60))) * PPI
                holes.append(_hole(rnd.choice(("sanitary", "storm")), x + off * math.cos(a), y + off * math.sin(a)))
                if off > 30 * PPI:
                    lost.add((x, y))
            rnd.shuffle(holes)
            items, _l = _run(_row(symbols), holes)
            self.assertEqual({tuple(i["crop"]["marks"][0][:2]) for i in items}, lost, trial)


if __name__ == "__main__":
    unittest.main()
