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

import pytest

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


class TheNameGoesToTheSymbolItStandsAt(unittest.TestCase):
    """Any closed outline nearer to a printed name than the pipe, whatever it is drawn in, keeps the name from the pipe."""

    def _alone(self, extra, words):
        d, _c = _tagged()
        f, = _read(Page(d + extra, words))
        self.assertEqual(f["symbols"], [])
        self.assertEqual(len(f["labels_alone"]), 1)
        return f

    def test_a_drain_drawn_in_another_pen_keeps_its_name(self):
        plain = _pipe(1026, 800)
        for drain in (_pipe(1000, 800, r=4, pen=.7), _pipe(1000, 800, r=4, pen=.7, colour=GREY), _pipe(1000, 800, r=11, pen=.7),
                      _ink(_poly([(996, 796), (1004, 796), (1004, 804), (996, 804), (996, 796)], ""), BLACK, PEN)):
            f = self._alone([drain, plain], [_w("FD", 1013 if drain["rect"][2] > 1010 else 1006, 800)])
            self.assertEqual([u["x"] for u in f["unread"]], [1026.0])

    def test_a_drain_with_its_name_inside_the_circle(self):
        f = self._alone([_pipe(1000, 800, r=6), _pipe(1012, 800)], [_w("FD", 996.5, 800, 6)])
        self.assertEqual([u["x"] for u in f["unread"]], [1012.0])

    def test_a_name_at_a_tagged_pipe_is_not_given_to_the_next_one(self):
        d, c = _tagged()
        x, y = c[0]
        f, = _read(Page(d + [_pipe(x + 42, y)], [_w("VTR", x + 5, y)]))
        self.assertEqual((f["symbols"], [u["x"] for u in f["unread"]]), ([], [round(x + 42, 2)]))

    def test_what_is_no_symbol_keeps_no_name(self):
        """A note's balloon, a dot, and the same drain drawn a second time in grey: the pipe beside them has its name."""
        d, _c = _tagged()
        for near in ([_pipe(1008, 786, r=6, pen=.7)], [_pipe(1000, 800, r=4, pen=.3, colour=GREY)]):
            f, = _read(Page(d + near + [_pipe(1000, 800)], [_w("VTR", 990, 790), _w("7", 1005.6, 786)]))
            self.assertEqual(_kinds(f), ["vent through the roof"])

    def test_names_as_offices_write_them(self):
        d, _c = _tagged()
        for words, kind, size in ((['4"-VTR'], "vent through the roof", '4"'), (['VTR-4"'], "vent through the roof", '4"'),
                                  (["VENT", "THRU", "ROOF"], "vent through the roof", None), (["TRENCH", "DRAIN"], "drain", None),
                                  (['4"', "RD", "TYP.", "OF", "4"], "roof drain", '4"')):
            x, boxes = 990, []
            for w in words:
                boxes.append(_w(w, x, 786))
                x = boxes[-1][3] + 3
            f, = _read(Page(d + [_pipe(1000, 800)], boxes))
            self.assertEqual([(s["kind"], s["size"]) for s in f["symbols"]], [(kind, size)], words)


class WhatCannotBeReadIsCounted(unittest.TestCase):

    def test_with_no_pen_proven_every_closed_circle_is_counted(self):
        f, = _read(Page([_pipe(1000, 800), _pipe(1100, 800), _pipe(1200, 900)]))
        self.assertEqual((f["symbols"], f["unread"], len(f["unproven"])), ([], [], 3))

    def test_a_large_symbol_in_the_plumbing_pen_is_counted(self):
        d, _c = _tagged()
        for r in (5.0, 10.0):
            f, = _read(Page(d + [_pipe(1000, 800, r=r)]))
            self.assertEqual((f["symbols"], f["other_round"]), ([], 1), r)
        f, = _read(Page(d + [_pipe(1000, 800, r=10.0)], [_w("RD", 1012, 800)]))
        self.assertEqual(_kinds(f), ["roof drain"])

    def test_a_circle_of_another_size_on_a_pipe_layer_is_counted(self):
        s = ASheetWithLayers()
        f, = _read(s._sheet(_circle(1000, 800, 4.5, "P-Pipe-Sswr"), _circle(1100, 800, 12.0, "P-Pipe-Sswr"), _circle(1200, 800, 0.9, "P-Pipe-Sswr")))
        self.assertEqual((f["symbols"], [u["x"] for u in f["unread"]], f["other_round"]), ([], [1000.0, 1100.0], 1))

    def test_the_box_of_a_valve_is_no_circle(self):
        """Its four corners lie on one circle; so do those of a bow tie. In lines or in curves that run straight."""
        for r in (2.25, 4.0):
            a = r / math.sqrt(2)
            p = [(1000 - a, 800 - a), (1000 + a, 800 - a), (1000 + a, 800 + a), (1000 - a, 800 + a), (1000 - a, 800 - a)]
            box = _poly(p, "P-Pipe-Domh")
            tie = _poly([(p[0][0] + 100, p[0][1]), (p[1][0] + 100, p[1][1]), (p[3][0] + 100, p[3][1]), (p[2][0] + 100, p[2][1]), (p[0][0] + 100, p[0][1])],
                        "P-Pipe-Domh")
            third = lambda u, v, k: (u[0] + (v[0] - u[0]) * k / 3, u[1] + (v[1] - u[1]) * k / 3)
            curved = dict(box, items=[("c", u, third(u, v, 1), third(u, v, 2), v) for u, v in zip(p, p[1:])])
            for shape in ([box, tie], [curved]):
                f, = _read(ASheetWithLayers()._sheet(*shape))
                self.assertEqual((f["symbols"], f["unread"], f["other_round"]), ([], [], 0), r)
            d, _c = _tagged()
            f, = _read(Page(d + [_ink(curved, BLACK, PEN)]))
            self.assertEqual((f["symbols"], f["unread"], f["other_round"]), ([], [], 0), r)

    def test_a_circle_with_a_gap_at_a_pipes_size_is_counted_and_a_small_elbow_is_not(self):
        s = ASheetWithLayers()
        f, = _read(s._sheet(_circle(1000, 800, 2.25, "P-Pipe-Sswr", quarters=3), _circle(1100, 800, 0.9, "P-Pipe-Sswr", quarters=3)))
        self.assertEqual((f["symbols"], f["unread"], f["other_round"]), ([], [], 1))

    def test_a_drawing_with_layer_names_of_its_own(self):
        """No layer is a pipe layer by its name's form: what carries a printed name is named, the rest is counted, a note's balloon is neither."""
        page = Page([_circle(1000, 800, 2.25, "PLUMB-VENT"), _circle(1100, 800, 2.25, "PLUMB-VENT"), _circle(1200, 800, 4, "PLUMB-DRAIN"),
                     _circle(1300, 800, 6, "PLUMB-NOTE"), _circle(1400, 800, 2.25, "XREF|PLUMB-VENT")], [_w("VTR", 992, 790), _w("RD", 1206, 800)])
        f, = _read(page)
        self.assertEqual((_kinds(f), [u["x"] for u in f["unproven"]]), (["roof drain", "vent through the roof"], [1100.0]))


class PrintedNamesOnASheetWithLayers(unittest.TestCase):

    def _sheet(self, *more, words=()):
        p = ASheetWithLayers()._sheet(*more)
        return Page(p.drawings, words)

    def test_a_printed_name_names_the_circle_beside_it(self):
        f, = _read(self._sheet(_circle(1000, 800, 2.25, "P-Pipe-Sswr-Vent"), _circle(1200, 800, 4, "P-FIXT"), _circle(1400, 800, 4, "P-FIXT"),
                               _circle(1600, 800, 4, "P-Fixt-Dran-Flor"), words=[_w("V.T.R.", 990, 790), _w("R.D.", 1206, 800), _w("F.D.", 1606, 800)]))
        self.assertEqual([(s["x"], s["kind"], s["through"]) for s in sorted(f["symbols"], key=lambda s: s["x"])],
                         [(1000.0, "vent through the roof", True), (1200.0, "roof drain", True), (1600.0, "floor drain", True)])

    def test_the_architects_name_at_his_own_drain_is_not_the_plumbers(self):
        """A roof whose background plan prints "AD" at its own drain, drawn twice; the plumbing drawing's drain and pipe stand beside it."""
        back = [_circle(1020, 800, 3, "XREF|A-PLUMBING FIXTURE"), _circle(1020, 830, 9, "P-Fixt-Dran-Roof"), _circle(1028, 806, 2.25, "P-Pipe-Strm")]
        f, = _read(self._sheet(*back, words=[_w("AD", 1005, 800, 10), _w("AD", 1005.2, 800, 10)]))
        self.assertEqual(sorted(s["kind"] for s in f["symbols"]), ["pipe", "roof drain"])
        self.assertEqual([(a["text"], "background" in a["why"]) for a in f["labels_alone"]], [("AD", True)])
        f, = _read(self._sheet(_circle(1020, 800, 9, "P-Fixt-Dran-Roof"), words=[_w("AD", 1000, 800)]))
        self.assertEqual(_kinds(f), ["roof drain"])                          # its layer says which drain it is

    def test_a_name_drawn_twice_names_one_symbol(self):
        for sheet in (self._sheet(_circle(1000, 800, 2.25, "P-Pipe-Sswr"), _circle(1026, 800, 2.25, "P-Pipe-Sswr"), words=[_w("FD", 1006, 800), _w("FD", 1006.3, 800)]),
                      Page(_tagged()[0] + [_pipe(1000, 800), _pipe(1026, 800)], [_w("FD", 1006, 800), _w("FD", 1006.3, 800)])):
            f, = _read(sheet)
            self.assertEqual([s["x"] for s in f["symbols"] if s["kind"] == "floor drain"], [1000.0])

    def test_a_name_goes_to_no_pipe_of_another_kind_and_to_none_past_an_unread_symbol(self):
        square = _poly([(1200, 796), (1208, 796), (1208, 804), (1200, 804), (1200, 796)], "P-Fixt-Dran-Flor")
        f, = _read(self._sheet(_circle(1000, 800, 2.25, "P-Pipe-Domc"), square, _circle(1230, 800, 2.25, "P-Pipe-Sswr"),
                               words=[_w("V.T.R.", 990, 790), _w("FD", 1210, 800)]))
        self.assertEqual(sorted((s["x"], s["kind"], s["system"]) for s in f["symbols"]), [(1000.0, "pipe", "cold water"), (1230.0, "pipe", "sanitary")])
        self.assertEqual(sorted(a["text"] for a in f["labels_alone"]), ["FD", "V.T.R."])


class NothingMissedNothingInvented(unittest.TestCase):

    def test_a_name_never_goes_past_a_nearer_symbol_and_every_circle_is_told(self):
        """Random sheets in both forms: at each name one symbol that is or is not drawn as a pipe, and a plain pipe near by."""
        rnd = random.Random(5)
        for trial in range(120):
            layered = trial % 2
            d, boxes, named, plain, lost = [], [], set(), set(), 0
            for k in range(rnd.randint(2, 14)):
                x, y = 700 + 150 * (k % 7), 300 + 200 * (k // 7)
                good, gap = rnd.random() < 0.5, round(rnd.uniform(0.5, 6), 1)
                r = 2.25 if good else rnd.uniform(2, 8)
                boxes.append(_w("FD", x + r + gap, y))
                right = round(boxes[-1][3] + gap + rnd.uniform(1.5, 7) + 2.25, 1)
                if layered:
                    at = _circle(x, y, 2.25, "P-Pipe-Sswr") if good else _circle(x, y, r, rnd.choice(("XREF|A-FLOR", "P-TEXT")))
                    d += [at, _circle(right, y, 2.25, "P-Pipe-Sswr")]
                else:
                    at = _pipe(x, y) if good else _pipe(x, y, r, pen=rnd.choice((0.3, 0.7)), colour=rnd.choice((BLACK, GREY)))
                    d += [at, _pipe(right, y)]
                plain.add(right)
                if good:
                    named.add((round(x, 2), y))
                else:
                    lost += 1
            rnd.shuffle(d)
            f, = _read(self._tagged_page(layered, d, boxes))
            drains = {(s["x"], s["y"]) for s in f["symbols"] if s["kind"] == "floor drain"}
            self.assertEqual((drains, len(f["labels_alone"])), (named, lost), trial)
            told = {u["x"] for u in f["unread"]} | {s["x"] for s in f["symbols"] if s["kind"] == "pipe"}
            self.assertEqual(told, plain, trial)

    @staticmethod
    def _tagged_page(layered, d, boxes):
        return Page((list(ASheetWithLayers()._sheet().drawings) if layered else _tagged()[0]) + d, boxes)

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


def _column(x, y, w, h):
    return {"element": "column", "tag": "C4", "track": "filed", "a_sheet": A_REF, "s_sheet": {"page_id": "st", "sheet_number": "S-106"},
            "level": "ROOF", "registration": REG, "attrs": {"material": "concrete", "drawn_as": "at_level"},
            "polygon_a": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]}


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

    def test_an_untagged_pipe_in_a_column_is_an_item(self):
        """The run check leaves a lone circle to the riser check, and that one takes tagged pipes only."""
        col = _column(980, 780, 40, 40)
        pipe = _symbol("pipe", 1000, 800, "storm", None, None)
        items, lines = _run(_row([pipe]), structure=[col])
        self.assertEqual([(i["status"], i["rank"], i["title"]) for i in items], [("flag", 1, "Storm pipe without a round tag in a concrete column")])
        self.assertTrue(any("1 pipe without a round tag against the concrete" in l["text"] for l in lines if l["state"] == "compared"))
        self.assertEqual(_run(_row([dict(pipe, x=1100, at_arch=[1100, 800])]), structure=[col])[0], [])

    def test_an_untagged_pipe_that_ends_a_run_through_the_same_column_is_not_said_twice(self):
        col = _column(980, 780, 40, 40)
        ctx = _ctx(_row([_symbol("pipe", 1000, 800, "storm", None, None)]), structure=[col])
        run = {"source": "pipe", "track": "filed", "a_sheet": A_REF, "frame": {"polygon_a": col["polygon_a"]}, "entries": [{"points": [[1002, 800], [1200, 800]]}]}
        ctx.result["flags"] = [run]
        Z = _mod("plan_clash_symbols")
        self.assertEqual(Z.clash_more(ctx)["items"], [])
        run["entries"][0]["points"] = [[1002, 812], [1200, 812]]                # another pipe's run
        self.assertEqual(len(Z.clash_more(ctx)["items"]), 1)

    def test_every_untagged_pipe_in_concrete_is_said_and_no_other(self):
        rnd = random.Random(3)
        for trial in range(60):
            pipes, cols, truth = [], [], set()
            for i in range(rnd.randint(1, 8)):
                x, y = 300 + 200 * (i % 4), 300 + 200 * (i // 4)
                w, h = rnd.uniform(18, 60), rnd.uniform(18, 60)
                cols.append(_column(x - w / 2, y - h / 2, w, h))
                inside = rnd.random() < 0.5
                px = x + rnd.uniform(-.5, .5) * (w - 8) if inside else x + w / 2 + rnd.uniform(12, 40)
                py = y + rnd.uniform(-.5, .5) * (h - 8)
                pipes.append(_symbol("pipe", round(px, 2), round(py, 2), rnd.choice(("storm", "sanitary", "vent", "gas")), None, None))
                if inside:
                    truth.add((round(px, 2), round(py, 2)))
            items, _l = _run(_row(pipes), structure=cols)
            self.assertEqual({tuple(m[:2]) for i in items for m in i["crop"]["marks"]}, truth, trial)

    def test_pipes_that_may_end_here_are_one_item_to_check_on_site(self):
        """A pipe known by its layer, and a rain leader: the drawing does not say whether they go through."""
        s = [_symbol("pipe", 600, 800, "storm", None, None), _symbol("pipe", 800, 800, "sanitary", None, None), _symbol("rain leader", 1000, 800, "storm", "RWL", None)]
        items, lines = _run(_row(s), [_hole("storm", 603, 800), _hole("storm", 600, 1200)])
        self.assertEqual([(i["status"], i["rank"], len(i["crop"]["marks"])) for i in items], [("within_tolerance", 3, 2)])
        self.assertIn("do not say whether they go through", items[0]["story"][1])
        self.assertFalse(any("does not go through" in str(l.get("why")) for l in lines), lines)
        self.assertEqual(_run(_row(s), [_hole("storm", 603, 800), _hole("sanitary", 800, 803), _hole("storm", 1000, 800)])[0], [])

    def test_untagged_pipes_on_a_floor_with_nothing_to_compare_are_said(self):
        items, lines = _run(_row([_symbol("pipe", 1000, 800, "storm", None, None)]))
        self.assertEqual((items, sorted(l["what"] for l in lines)), ([], ["P-106: 1 pipe without a round tag against concrete and sleeves"]))

    def test_nothing_read_is_never_called_compared(self):
        self.assertFalse([l for l in _run(_row(), [_hole("storm", 1000, 800)])[1] if l["state"] == "compared"])
        _i, lines = _run(_row(unproven=[{"x": 1000 + i, "y": 790, "r": 2, "why": "w", "at_arch": [1000 + i, 790]} for i in range(3)]), [_hole("storm", 1000, 800)])
        self.assertEqual([l["state"] for l in lines], ["not_compared"])
        self.assertIn("3 circles that may be pipes, drains or something else were not read", lines[0]["what"])
        self.assertIn("near mech room (3)", lines[0]["why"])

    def test_a_hole_12_to_30_in_off_is_said_with_its_distance(self):
        items, _l = _run(_row([_symbol("floor drain", 1000, 800, "drain", "FD")]), [_hole("sanitary", 1000 + 25 * PPI, 800)])
        self.assertEqual([i["status"] for i in items], ["within_tolerance"])
        self.assertIn("about 25 in away", items[0]["story"][0])
        self.assertIn("Check on site", items[0]["story"][1])
        vents = [_symbol("vent through the roof", 600 + 200 * i, 800, "vent", "VTR") for i in range(5)]
        items, _l = _run(_row(vents), [_hole("vent", 600 + 200 * i + 25 * PPI, 800) for i in range(5)])
        self.assertEqual([(i["title"], i["status"]) for i in items], [("5 of 5 vents have no sleeve where they are drawn", "within_tolerance")])

    def test_the_hole_at_a_tagged_pipe_is_not_free_for_the_drain_beside_it(self):
        row, holes = _row([_symbol("floor drain", 1000, 800, "drain", "FD")]), [_hole("sanitary", 1000 + 20 * PPI, 800)]
        tagged = {"record_type": "stack", "track": "filed", "plumbing_page_id": "p", "arch_page_id": "a", "a_sheet": A_REF, "system": "sanitary",
                  "footprint_arch": {"type": "circle", "x": 1000 + 21 * PPI, "y": 800, "r": 2.25}}
        ctx = _ctx(row, holes)
        ctx.gated["plumbing"].append(tagged)
        items = _mod("plan_clash_symbols").clash_more(ctx)["items"]
        self.assertEqual([i["status"] for i in items], ["flag"])
        self.assertIn("fewer drain sleeves", items[0]["story"][0])

    def test_a_vent_at_a_wall_without_a_sleeve_is_one_place(self):
        vents = [_symbol("vent through the roof", 600 + 200 * i, 800, "vent", "VTR") for i in range(3)]
        items, _l = _run(_row(vents), [_hole("vent", 600, 800)], structure=[_column(980, 780, 40, 40)])
        marks = sorted(tuple(m[:2]) for i in items for m in i["crop"]["marks"])
        self.assertEqual(marks, [(800, 800), (1000, 800)])
        self.assertIn("no hole for it either", next(i for i in items if i["rank"] == 1)["story"][1])
        self.assertIn("2 of 3 vents", next(i for i in items if i["rank"] == 2)["title"])

    def test_a_roof_drain_beside_a_floor_drain_are_both_measured(self):
        s = [_symbol("roof drain", 1000, 800), _symbol("floor drain", 1012, 800, "drain")]
        items, _l = _run(_row(s), [_hole("storm", 1000 + 2 * FAR, 800), _hole("sanitary", 1012 + FAR, 800)])
        self.assertEqual(len(items), 1)
        self.assertIn("about 10 ft", items[0]["story"][0])
        self.assertIn("storm or drain sleeve", items[0]["story"][0])

    def test_the_words_for_what_was_not_read_claim_no_missing_tag(self):
        u = [{"x": 1000, "y": 790, "r": 2, "why": _mod("plan_stacks_symbols").NOT_READ, "at_arch": None}] * 2
        _i, lines = _run(_row(unread=u, tags_lost=[(1, 2)] * 2))
        text = " ".join(l["what"] + l["why"] for l in lines)
        self.assertNotIn("no round tag", text)
        self.assertNotIn("pipes or drains", text)
        self.assertIn("may be among the 2 round symbols", text)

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
        self.assertEqual(said[0]["what"], "P-106: 2 round symbols the size of a pipe or larger were not read")
        self.assertIn("near mech room (2)", said[0]["why"])

    def test_a_plan_that_is_not_placed_makes_no_item_and_says_so(self):
        s = dict(_symbol("roof drain", 1000, 800), at_arch=None)
        items, lines = _run(_row([s], placement_refused="no"), [_hole("storm", 1000 + FAR, 800)])
        self.assertEqual(items, [])
        self.assertTrue([l for l in lines if l["state"] == "not_compared" and "1 roof drain" in l["what"]])

    def test_every_drain_without_its_hole_at_it_is_an_item_and_no_other_is(self):
        """At it (12 in), 12 to 30 in off (check on site, with the distance), or none within 30 in (the engineer)."""
        rnd = random.Random(7)
        for trial in range(80):
            symbols, holes, lost = [], [], {}
            for i in range(rnd.randint(1, 6)):
                x, y = 300 + 200 * (i % 6) + 0.0, 300 + 250 * (i // 6) + 0.0
                symbols.append(_symbol("floor drain", x, y, "drain", "FD"))
                a = rnd.uniform(0, 2 * math.pi)
                off = rnd.choice((rnd.uniform(0, 11.5), rnd.uniform(12.5, 29.5), rnd.uniform(30.5, 60))) * PPI
                holes.append(_hole(rnd.choice(("sanitary", "storm")), x + off * math.cos(a), y + off * math.sin(a)))
                if off > 12 * PPI:
                    lost[(x, y)] = ("flag" if off > 30 * PPI else "within_tolerance", off / PPI)
            rnd.shuffle(holes)
            items, _l = _run(_row(symbols), holes)
            self.assertEqual({tuple(i["crop"]["marks"][0][:2]): i["status"] for i in items}, {k: v[0] for k, v in lost.items()}, trial)
            for i in items:
                inches = lost[tuple(i["crop"]["marks"][0][:2])][1]
                self.assertIn(f"about {round(inches)} in" if inches < 36 else f"about {round(inches / 12)} ft", i["story"][0])


class WhatTheReviewersFound(unittest.TestCase):
    """A name goes to its own symbol or to none; a pipe in an opening is no missing hole; nothing is lost in silence."""

    def _seg(self, a, b, pen=.7):
        return _ink(_line(a, b, ""), BLACK, pen)

    def test_a_drain_drawn_in_pieces_keeps_its_name_from_the_pipe_beside_it(self):
        d, _c = _tagged()
        sq = [(996, 796), (1004, 796), (1004, 804), (996, 804), (996, 796)]
        box = _ink(_poly(sq, ""), BLACK, .7)
        cross = _ink(_line((996, 796), (1004, 804), ""), BLACK, .7)
        ring = _pipe(1000, 800, r=4, pen=.7)
        half = lambda it: dict(ring, items=it, rect=(min(p[0] for i in it for p in i[1:]), min(p[1] for i in it for p in i[1:]), max(p[0] for i in it for p in i[1:]), max(p[1] for i in it for p in i[1:])))
        n = len(ring["items"])
        shapes = {"four lines": [self._seg(a, b) for a, b in zip(sq, sq[1:])], "square with a cross": [dict(box, items=[*box["items"], *cross["items"]])],
                  "circle with a cross": [dict(ring, items=[*ring["items"], *cross["items"]])], "two arcs": [half(ring["items"][:n // 2]), half(ring["items"][n // 2:])],
                  "short pieces": [half([i]) for i in ring["items"]],
                  "a hexagon": [_ink(_poly([(1000 + 4 * math.cos(k * math.pi / 3), 800 + 4 * math.sin(k * math.pi / 3)) for k in range(7)], ""), BLACK, .7)],
                  "a trench drain": [_ink(_poly([(964, 797), (1003, 797), (1003, 803), (964, 803), (964, 797)], ""), BLACK, .7)]}
        for what, shape in shapes.items():
            f, = _read(Page(d + shape + [_pipe(1026, 800)], [_w("FD", 1006, 800)]))
            self.assertNotIn(1026.0, [s["x"] for s in f["symbols"]], what)
            self.assertIn(1026.0, [u["x"] for u in f["unread"]], what)

    def test_a_name_with_a_pipe_run_or_a_wall_past_it_keeps_its_symbol(self):
        d, _c = _tagged()
        for more in ([self._seg((900, 806), (1200, 806))], [self._seg((1000, 802.25), (1000, 1000), PEN)], [self._seg((985, 700), (985, 900)), self._seg((980, 700), (980, 900))]):
            f, = _read(Page(d + more + [_pipe(1000, 800)], [_w("VTR", 1006, 800)]))
            self.assertEqual(_kinds(f), ["vent through the roof"])

    def test_a_line_from_the_name_without_a_solid_arrowhead_is_followed_too(self):
        d, _c = _tagged()
        near, real, lab = _pipe(1022, 800), _pipe(1080, 850), [_w("FD", 1006, 800)]
        leader = lambda *p: _ink(_poly(list(p), ""), BLACK, .7)
        for what, lines in {"bare": [leader((1005, 800), (990, 800), (990, 850), (1077.7, 850))], "ends inside": [leader((1005, 800), (990, 800), (990, 850), (1080, 850))],
                            "open V": [leader((1005, 800), (990, 800), (990, 850), (1077.7, 850)), leader((1072, 847), (1077.7, 850)), leader((1077.7, 850), (1072, 853))],
                            "starts further off": [leader((993, 800), (990, 800), (990, 850), (1077.7, 850))],
                            "a line under the words": [leader((1016, 806), (1004, 806), (990, 850), (1077.7, 850))]}.items():
            f, = _read(Page(d + [near, real] + lines, lab))
            self.assertEqual([s["x"] for s in f["symbols"]], [1080.0], what)
        f, = _read(Page(d + [near, leader((1005, 800), (990, 800), (990, 850), (1060, 850))], lab))
        self.assertEqual((f["symbols"], len(f["labels_alone"])), ([], 1))                # it ends on nothing: the pipe beside the words is not its symbol

    def test_a_name_on_two_lines(self):
        d, _c = _tagged()
        for a, b, kind in (("ROOF", "DRAIN", "roof drain"), ("FLOOR", "DRAIN", "floor drain"), ("AREA", "DRAIN", "area drain"), ("OVERFLOW", "DRAIN", "overflow drain")):
            f, = _read(Page(d + [_pipe(1200, 800)], [_w(a, 1190, 812), _w(b, 1190, 822)]))
            self.assertEqual(_kinds(f), [kind])

    def test_circles_of_a_pipes_size_in_another_colour_are_counted(self):
        d, _c = _tagged()
        f, = _read(Page(d + [_pipe(1200 + 30 * i, 800, colour=(0, 0, 255)) for i in range(5)] + [_pipe(1200 + 30 * i, 900, colour=GREY, pen=.5) for i in range(4)]))
        self.assertEqual((f["symbols"], f["other_round"]), ([], 5))

    def test_a_pipe_in_a_drawn_opening_is_not_said_to_have_no_hole(self):
        far = _hole("storm", 1000 + FAR, 800)
        opening = dict(_hole("storm", 1000, 800), kind="opening", footprint_arch={"type": "rect", "x": 1000, "y": 800, "w": 60, "h": 60, "polygon": [[970, 770], [1030, 770], [1030, 830], [970, 830]]})
        slab = dict(_column(960, 760, 80, 80), element="slab_opening")
        self.assertEqual(len(_run(_row([_symbol("roof drain", 1000, 800)]), [far])[0]), 1)
        self.assertEqual(_run(_row([_symbol("roof drain", 1000, 800)]), [far, opening])[0], [])
        self.assertEqual(_run(_row([_symbol("roof drain", 1000, 800)]), [far], structure=[slab])[0], [])

    def test_a_toilets_hole_is_no_floor_drains(self):
        toilet = dict(_hole("sanitary", 1000 + 11 * PPI, 800), printed_size_in=10)
        items, _l = _run(_row([_symbol("floor drain", 1000, 800, "drain", "FD")]), [toilet, _hole("sanitary", 1000 + FAR, 800)])
        self.assertEqual(len(items), 1)
        items, _l = _run(_row([_symbol("floor drain", 1000, 800, "drain", "FD")]), [dict(toilet, printed_size_in=6)])
        self.assertEqual(items, [])

    def test_a_vent_at_a_column_and_the_beam_that_meets_it_is_one_place(self):
        items, _l = _run(_row([_symbol("vent through the roof", 600, 800, "vent", "VTR")]), [_hole("vent", 600, 800)],
                         structure=[_column(590, 790, 20, 20), dict(_column(500, 795, 300, 10), element="beam", tag="B1")])
        self.assertEqual(len(items), 1)
        self.assertIn("B1", str(items[0]["detail"]) + str(items[0]["story"]))


if __name__ == "__main__":
    unittest.main()


def test_a_living_room_with_a_kitchen_is_said_in_words():
    from types import SimpleNamespace
    from lib import plan_clash_symbols as PCS
    ctx = SimpleNamespace(facts={"labels": {"a": [{"text": "LIVING KITCHEN", "x": 10, "y": 10}]}})
    assert PCS._near(ctx, "a", 12, 12, 1.0) == "Living room and kitchen"


# ── a name with a line to another symbol, large and thin circles, and one count of the roof's drains ──────

def _four(x, y, a, pen=.7, c=BLACK):
    p = [(x - a, y - a), (x + a, y - a), (x + a, y + a), (x - a, y + a), (x - a, y - a)]
    return [_ink(_line(u, v, ""), c, pen) for u, v in zip(p, p[1:])]


@pytest.mark.parametrize("what", ["pointer 340", "pointer 500", "grey pointer", "square above", "circle of 52 pt"])
def test_the_riser_beside_a_drains_name_does_not_get_it_when_the_name_may_be_another_symbols(what):
    ink = {"pointer 340": [_pipe(665, 800), _ink(_line((1005, 800), (667, 800), ""), BLACK, .7)], "pointer 500": [_pipe(505, 800), _ink(_line((1005, 800), (507, 800), ""), BLACK, .7)],
           "grey pointer": [_pipe(900, 800), _ink(_line((1005, 800), (901, 800), ""), GREY, .7)], "square above": _four(1011, 786, 4), "circle of 52 pt": [_pipe(975, 800, r=26, pen=.7)]}[what]
    d, _c = _tagged()
    f, = _read(Page(d + ink + [_pipe(1022, 800)], [_w("FD", 1006, 800, 8)]))
    assert f["symbols"] == [] and [l["text"] for l in f["labels_alone"]] == ["FD"], f["symbols"]
    assert (1022.0, 800.0) in [(u["x"], u["y"]) for u in f["unread"]]


def test_a_grey_line_to_the_only_symbol_gives_it_the_name_and_a_line_to_nothing_changes_nothing():
    d, _c = _tagged()
    grey = _ink(_line((1005, 800), (901, 800), ""), GREY, .7)
    f, = _read(Page(d + [_pipe(900, 800), grey], [_w("FD", 1006, 800, 8)]))
    assert [(s["x"], s["kind"]) for s in f["symbols"]] == [(900.0, "floor drain")]
    f, = _read(Page(d + [_pipe(1022, 800), grey], [_w("FD", 1006, 800, 8)]))          # a wall's line of the plan behind ends beside the words
    assert [(s["x"], s["kind"]) for s in f["symbols"]] == [(1022.0, "floor drain")]


@pytest.mark.parametrize("r", [2.25, 4.5, 9.0, 14.0])
def test_thin_circles_in_the_plumbing_ink_are_counted_whatever_their_size(r):
    d, _c = _tagged()
    f, = _read(Page(d + [_pipe(600, 800)] + [_pipe(1200 + 60 * i, 1000, r=r, pen=.7) for i in range(4)], [_w("V.T.R.", 590, 790)]))
    assert f["other_round"] == 4


def _roof(places, printed, **kw):
    drains = [_symbol("roof drain", x + 12 * PPI * k, y) for x, y, n in places for k in range(n)]
    return _run(_row(drains), arch=[_w("R.D.", x, y) for x, y in printed], **kw)


def test_eight_roof_drains_against_two_are_one_line_with_both_numbers_and_every_place():
    items, _l = _roof([(400, 400, 2), (1200, 400, 2), (400, 1100, 2), (1200, 1100, 2)], [(620, 500), (1100, 700)])
    assert len(items) == 1 and items[0]["title"] == "The two plans show a different number of roof drains"
    said = " ".join(items[0]["story"])
    assert "draws 8 roof drains here and" in said and "prints 2." in said and "At 4 places" in said and len(items[0]["crop"]["marks"]) == 8
    assert sum(d["value"].count("2 at ") for d in items[0]["detail"] if d["label"] == "Places") == 4


def test_the_same_number_at_other_places_keeps_a_line_for_each_place():
    items, _l = _roof([(400, 400, 1), (1200, 1100, 1)], [(620, 500), (1000, 800)])
    assert sorted(i["title"] for i in items) == ["Roof drain: the architect shows another place"] * 2
