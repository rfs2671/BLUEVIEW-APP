"""A WALL MADE OF WINDOWS AND DOORS HAS NO HOLE IN IT (lib.plan_wall_runs). Two windows side by side, a door with fixed glass
beside it: each piece ends at the next one, not at a wall. Invented walls only, at many angles, scales and thicknesses."""
import math
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
for _k in ("GEMINI_API_KEY", "QWEN_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(_k, None)

from lib import plan_doors as PD  # noqa: E402
from lib import plan_model3d as M  # noqa: E402

DARK, TAN = (0, 0, 0), (253, 245, 200)
SCALES = {'1/8" = 1\'-0"': 0.75, '3/16" = 1\'-0"': 1.125, '1/4" = 1\'-0"': 1.5}


class Sheet:
    """A wall along x from (0, 0), in inches, laid on the page turned by `deg` at a scale of `ppi` points an inch."""

    def __init__(self, deg=0.0, ppi=1.125, t=9.5):
        self.deg, self.ppi, self.t = deg, ppi, t
        self.drawings, self.quads, self.words = [], [], []
        self.x = 0.0

    def at(self, x, y):
        r = math.radians(self.deg)
        x, y = x * self.ppi, y * self.ppi
        return (900.0 + x * math.cos(r) - y * math.sin(r), 700.0 + x * math.sin(r) + y * math.cos(r))

    def _put(self, items, fill=None, width=0.5, colour=DARK):
        pts = [p for it in items for p in it[1:]]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.drawings.append({"items": items, "width": None if fill else width, "colour": fill or colour, "filled": bool(fill),
                              "layer": "", "rect": (min(xs), min(ys), max(xs), max(ys)), "closed": False, "dashes": None})

    def line(self, x0, y0, x1, y1, **kw):
        self._put([("l", self.at(x0, y0), self.at(x1, y1))], **kw)

    def box(self, x0, y0, x1, y1, **kw):
        p = [self.at(*q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        self._put([("l", p[i], p[(i + 1) % 4]) for i in range(4)], **kw)

    def wall(self, w, row=True):
        a, b = self.x, self.x + w
        self.box(a, 0, b, self.t, fill=TAN)
        self.box(a, 0, b, self.t)
        if row:
            self.quads.append([self.at(*q) for q in ((a, 0), (b, 0), (b, self.t), (a, self.t))])
        self.x = b
        return self

    def window(self, w, lines=4, bar=False, frame=True):
        a, b, mid = self.x, self.x + w, self.x + w / 2
        for k in range(lines):
            y = self.t * (k + 1) / (lines + 1)
            for x0, x1 in ([(a + 1, mid - 2), (mid + 2, b - 1)] if bar else [(a + 1, b - 1)]):
                self.line(x0, y, x1, y)
        if frame:
            for x in (a + 0.5, b - 0.5):
                self.line(x, 1, x, self.t - 1)
        self.x = b
        return self

    def unit(self, w):
        """a heating unit drawn against the inside of the window that was just drawn"""
        a = self.x - w
        for y in (self.t + 1, self.t + 4, self.t + 7, self.t + 10):
            self.line(a + 6, y, a + w - 6, y)
        for x in (a + 6, a + w - 6):
            self.line(x, self.t + 1, x, self.t + 10)
        return self

    def deep_unit(self, w, short=2.0):
        """a heating unit set half into the wall's inner face, with more lines than the window it stands under"""
        a, b = self.x - w + short, self.x - short
        for k in range(6):
            self.line(a, self.t - 4 + 1.5 * k, b, self.t - 4 + 1.5 * k)
        for x in (a, b):
            self.line(x, self.t - 4, x, self.t + 3.5)
        return self

    def glass(self, w):
        a, b = self.x, self.x + w
        self.line(a, self.t / 2, b, self.t / 2)
        for x in (a, b):
            self.line(x, 1, x, self.t - 1)
        self.x = b
        return self

    def door(self, w, words=None):
        """a leaf open square, hinged on a frame, with its swing"""
        a, b = self.x, self.x + w
        for x in (a, b):
            self.line(x, 1, x, self.t - 1)
        self.box(b - 2, self.t, b, self.t + w)
        k = 0.5522847498 * w
        p = [self.at(b, self.t + w), self.at(b - k, self.t + w), self.at(a, self.t + k), self.at(a, self.t)]
        self._put([("c", *p)])
        if words:
            self.say(words, (a + b) / 2, -8)
        self.x = b
        return self

    def arc(self, hx, hy, r, a0, a1, dash=True, **kw):
        """a swing about (hx, hy) from a0 to a1 degrees, in broken lines or whole"""
        n = 14
        for i in range(n):
            u, v = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + (0.65 if dash else 1.0)) / n
            p = [(hx + r * math.cos(math.radians(w)), hy + r * math.sin(math.radians(w))) for w in (u, v)]
            self.line(*p[0], *p[1], width=0.24, **kw)

    def half_open(self, w):
        """a door drawn a third of the way open: its leaf at 60 degrees, the way of its swing in broken lines"""
        a, b = self.x, self.x + w
        for x in (a, b):
            self.line(x, 1, x, self.t - 4)
        y, r = self.t - 1, math.radians(60)
        u, n = (math.cos(r), math.sin(r)), (-math.sin(r), math.cos(r))
        q = [(a + u[0] * s + n[0] * k, y + u[1] * s + n[1] * k) for s, k in ((2, -1), (w - 1, -1), (w - 1, 1), (2, 1))]
        for i in range(4):
            self.line(*q[i], *q[(i + 1) % 4], width=0.24)
        self.arc(a, y, w, 90, 0)
        self.x = b
        return self

    def window_with_a_door(self, w, door):
        """one frame: glass, a bar across it, and a door hung at the far end, its leaf and swing in broken lines"""
        a, b = self.x, self.x + w
        bar, y = b - door, self.t / 2
        for k in (-1.2, 1.2):
            self.line(a + 1, y + k, bar - 1, y + k)
            self.line(bar + 1, y + k, b - 1, y + k)
        for x in (a + 0.5, bar - 1, bar + 1, b - 0.5):
            self.line(x, y - 2, x, y + 2)
        for x in (a, b):
            self.line(x, 0, x, self.t)
        self.arc(b, y, door, 90, 180)
        for i in range(8):
            self.line(b - 1, y + door * i / 8, b - 1, y + door * (i + 0.6) / 8)
        self.x = b
        return self

    def say(self, text, x, y):
        for i, w in enumerate(text.split()):
            cx, cy = self.at(x, y)
            cx += (i - 1) * 12
            self.words.append((w, cx - 5, cy - 4, cx + 5, cy + 4, "ltr"))

    def rows(self, scale):
        out = []
        for q in self.quads:
            xs, ys = [p[0] for p in q], [p[1] for p in q]
            pay = {"kind": "wall", "scale_text": scale, "level": "FLOOR_1", "pieces": [[min(xs), min(ys), max(xs), max(ys)]]}
            if self.deg % 90:
                pay["quads"] = [[list(p) for p in q]]
            out.append({"record_type": "wall", "track": "filed", "page_id": "p1", "file_id": "f", "page_number": 1, "sheet_number": "A-1",
                        "sheet_title": "FIRST FLOOR PLAN", "file_name": "a.pdf", "project_id": "p", "payload": pay})
        return out

    def page(self):
        return types.SimpleNamespace(drawings=self.drawings, directed_word_boxes=self.words, words=[], width=2000.0, height=1500.0,
                                     close=lambda: None)

    def read(self, scale, marks=()):
        kw = {"openings": marks} if marks else {}
        rows = M.door_rows(self.rows(scale), lambda _pg: self.page(), project_id="p", company_id="c", **kw)
        assert len(rows) == 1 and not rows[0]["refused"], rows
        return rows[0]


def lay(s):
    """solid end, two windows with a mullion and a unit each, fixed glass, a door, solid end"""
    s.wall(24).window(60).unit(60)
    s.x += 4
    s.window(60).unit(60).glass(28).door(36, "36\" x 88\"").wall(20)
    return s


def closed(row, s, ends=None):
    """the inches of the wall line nothing stands on"""
    th = math.radians(s.deg)
    got = [(0.0, ends or 24.0), (s.x - (ends or 20.0), s.x)]
    for d in row["doors"] + row["windows"] + row["openings"]:
        back = PD._frame_fns(float(d.get("frame_deg") or 0.0))[1]
        ends = [back((a, d["c"]) if d["axis"] == "h" else (d["c"], a)) for a in (d["a0"], d["a1"])]
        got.append(tuple(sorted(((x - 900.0) * math.cos(th) + (y - 700.0) * math.sin(th)) / s.ppi for x, y in ends)))
    hole, cur = 0.0, 0.0
    for a, b in sorted(got):
        hole = max(hole, a - cur)
        cur = max(cur, b)
    return hole


class TheWallIsClosed(unittest.TestCase):
    def test_at_every_angle_scale_and_thickness(self):
        for scale, ppi in SCALES.items():
            for deg in (0.0, 3.0, -5.2, 12.0, 30.0, 41.0, 90.0, 84.8, 180.0):
                for t in (8.0, 9.5, 14.0):
                    s = lay(Sheet(deg, ppi, t))
                    r = s.read(scale)
                    with self.subTest(scale=scale, deg=deg, t=t):
                        self.assertEqual([len(r["windows"]), len(r["doors"])], [3, 1], (r["windows"], r["doors"]))
                        self.assertLess(closed(r, s), 1.5)
                        self.assertAlmostEqual(r["doors"][0]["width_in"], 36, delta=1.5)
                        self.assertEqual(sum(1 for w in r["windows"] if w.get("beside_door")), 1)

    def test_a_run_that_cannot_be_read_costs_no_window_found_before_it(self):
        from unittest.mock import patch
        from lib import plan_wall_runs as WR
        s = Sheet(0.0, 1.5).wall(60).window(48).wall(60)
        with patch.object(WR, "complete", side_effect=ValueError("a drawing nobody thought of")):
            r = s.read('1/4" = 1\'-0"')
        self.assertEqual((r["refused"], len(r["windows"])), (None, 1))

    def test_windows_in_a_row_of_two_to_five(self):
        for n in (2, 3, 5):
            for deg in (0.0, -5.2, 22.0):
                s = Sheet(deg).wall(30)
                for _ in range(n):
                    s.window(48)
                    s.x += 4
                s.x -= 4
                s.wall(30)
                with self.subTest(n=n, deg=deg):
                    r = s.read('3/16" = 1\'-0"')
                    self.assertEqual(len(r["windows"]), n)
                    self.assertLess(closed(r, s, 30), 1.0)         # the four inches of frame between two are no slit in the wall
                    for w in r["windows"]:
                        self.assertAlmostEqual(w["width_in"], 48, delta=3)

    def test_a_sash_whose_lines_break_at_its_middle_bar(self):
        for deg in (0.0, -5.2, 90.0):
            s = Sheet(deg, 1.5, 11.0).wall(30).window(60, bar=True).wall(30)
            with self.subTest(deg=deg):
                self.assertEqual(len(s.read('1/4" = 1\'-0"')["windows"]), 1)

    def test_a_faint_window_where_its_mark_is_printed(self):
        """two lines of its own are not proof; with its mark beside it they are"""
        for deg in (0.0, -5.2):
            s = Sheet(deg, 1.5, 11.0).wall(30).window(60, lines=2).wall(30)
            x, y = s.at(60, -10)
            mark = [{"page_id": "p1", "label": "W-1", "payload": {"kind": "opening", "family": "WINDOW SCHEDULE", "symbol_at": [x, y]}}]
            with self.subTest(deg=deg):
                self.assertEqual(len(s.read('1/4" = 1\'-0"', mark)["windows"]), 1)
                self.assertEqual(s.read('1/4" = 1\'-0"')["windows"], [])


def mark(s, x, y, kind="DOOR"):
    px, py = s.at(x, y)
    return {"page_id": "p1", "label": "X-1", "payload": {"kind": "opening", "family": f"{kind} SCHEDULE", "symbol_at": [px, py]}}


class ADoorDrawnByItsSwing(unittest.TestCase):
    def test_a_leaf_drawn_half_open_closes_its_wall_where_it_is_marked(self):
        for scale, ppi in list(SCALES.items())[1:]:          # (at 1/8" the broken swing and the frame run into each other)
            for deg in (0.0, -5.2, 90.0, 180.0):
                for said in ("size", "mark"):
                    s = Sheet(deg, ppi).wall(50)                   # beside it no wall: a window
                    a = s.x
                    s.half_open(36).window(60).wall(50)
                    s.say('60" x 60"', a + 68, -20)
                    if said == "size":
                        s.say('36" x 100"', a + 18, -8)
                    r = s.read(scale, [mark(s, a + 18, -8)] if said == "mark" else ())
                    with self.subTest(scale=scale, deg=deg, said=said):
                        self.assertEqual((len(r["doors"]), len(r["windows"])), (1, 1))
                        self.assertAlmostEqual(r["doors"][0]["width_in"], 36, delta=2)
                        self.assertLess(closed(r, s, 50), 9.0)

    def test_two_swings_that_meet_are_one_pair_of_leaves(self):
        for deg in (0.0, 90.0, 180.0):
            for leaf in (30, 36):
                for said in (True, False):
                    s = Sheet(deg, 1.5, 11.0).wall(80)
                    a, y = s.x, 5.5
                    for x in (a, a + 2 * leaf):
                        s.line(x, 0, x, 11)
                    s.arc(a, y, leaf, 90, 0)
                    s.arc(a + 2 * leaf, y, leaf, 90, 180)
                    s.x = a + 2 * leaf
                    s.wall(80)
                    r = s.read('1/4" = 1\'-0"', [mark(s, a + leaf, -10)] if said else ())
                    with self.subTest(deg=deg, leaf=leaf, said=said):
                        self.assertEqual(len(r["doors"]), int(said))
                        if said:
                            d = r["doors"][0]
                            self.assertEqual((d["hinge"], d["leaves"]), ("both", 2))
                            self.assertAlmostEqual(d["width_in"], 2 * leaf, delta=2)
                            self.assertAlmostEqual(d["leaf_in"], leaf, delta=2)

    def test_the_door_in_a_windows_frame_takes_its_part_and_the_glass_is_the_rest(self):
        for deg in (0.0, 90.0, 180.0):
            for w, door in ((60, 34), (84, 34), (70, 30)):
                for said in (True, False):
                    s = Sheet(deg, 1.5, 11.0).wall(50)
                    a = s.x
                    s.window_with_a_door(w, door).wall(50)
                    marks = [mark(s, a + 12, -10, "WINDOW")] + ([mark(s, a + w - 14, -10)] if said else [])
                    r = s.read('1/4" = 1\'-0"', marks)
                    with self.subTest(deg=deg, w=w, door=door, said=said):
                        self.assertEqual((len(r["windows"]), len(r["doors"])), (1, int(said)))
                        self.assertAlmostEqual(r["windows"][0]["width_in"], w - door if said else w, delta=4)
                        self.assertLess(closed(r, s, 50), 5.0)
                        if said:
                            self.assertAlmostEqual(r["windows"][0]["unit_in"], w, delta=3)


    def test_a_thick_pier_at_the_windows_end_hides_no_door_in_its_frame(self):
        """The bar between the glass and the door is as deep as the glass: a pier twice as thick beside it changes nothing."""
        for deg in (0.0, 90.0, 180.0):
            for deep in (0.0, 6.0, 9.0):
                s = Sheet(deg, 1.5, 11.0)
                s.box(0, 0, 50, s.t + deep, fill=TAN)
                s.box(0, 0, 50, s.t + deep)
                s.quads.append([s.at(*q) for q in ((0, 0), (50, 0), (50, s.t + deep), (0, s.t + deep))])
                s.x = 50
                s.window_with_a_door(84, 34)
                s.box(s.x, 0, s.x + 50, s.t + deep, fill=TAN)
                s.box(s.x, 0, s.x + 50, s.t + deep)
                s.quads.append([s.at(*q) for q in ((s.x, 0), (s.x + 50, 0), (s.x + 50, s.t + deep), (s.x, s.t + deep))])
                r = s.read('1/4" = 1\'-0"', [mark(s, 62, -10, "WINDOW"), mark(s, 120, -10)])
                with self.subTest(deg=deg, deep=deep):
                    self.assertEqual((len(r["windows"]), len(r["doors"])), (1, 1))
                    self.assertAlmostEqual(r["windows"][0]["width_in"], 50, delta=4)


class TheHeatingUnitIsNotTheWindow(unittest.TestCase):
    def one(self, deg, scale, name, t, w, marked=True, lines=2):
        s = Sheet(deg, scale, t).wall(50)
        a = s.x
        s.window(w, lines=lines).deep_unit(w).wall(50)
        return s, s.read(name, [mark(s, a + w / 2, -10, "WINDOW")] if marked else ())

    def test_the_window_stands_in_its_wall_and_is_as_wide_as_the_gap(self):
        for deg in (0.0, 90.0, 180.0, 270.0):
            for scale, name in ((1.5, '1/4" = 1\'-0"'), (1.125, '3/16" = 1\'-0"')):
                for t in (12.0, 14.0, 18.0):
                    for w in (30, 40, 60):
                        s, r = self.one(deg, scale, name, t, w)
                        with self.subTest(deg=deg, scale=scale, t=t, w=w):
                            self.assertEqual(len(r["windows"]), 1)
                            d = r["windows"][0]
                            self.assertAlmostEqual(d["width_in"], w, delta=4.1)      # (the frame's own inches)
                            mid = s.at(50 + w / 2, t / 2)
                            self.assertAlmostEqual(d["c"], mid[1] if d["axis"] == "h" else mid[0], delta=3.0 * scale)

    def test_with_no_window_of_its_own_beside_it_what_was_read_stands(self):
        """No lines of a window in the gap: nothing better is read, so nothing is taken away."""
        for t in (12.0, 14.0):
            _s, r = self.one(0.0, 1.5, '1/4" = 1\'-0"', t, 40, marked=False, lines=0)
            self.assertLessEqual(len(r["windows"]), 1)


class WhereTheWallsReaderStoppedAtGlass(unittest.TestCase):
    """A stretch the reader of the walls set aside as glass and frame (its row "window"), with few lines of its own."""

    def go(self, w, lines, marked, sized=False, deg=0.0):
        s = Sheet(deg, 1.5, 11.0).wall(30)
        a = s.x
        s.window(w, lines=lines).wall(30)
        if sized:
            s.say(f'{w}" x 60"', a + w / 2, -8)
        scale, rows = '1/4" = 1\'-0"', s.rows('1/4" = 1\'-0"')
        q = [s.at(*p) for p in ((a, 0), (a + w, s.t))]
        r = [min(q[0][0], q[1][0]), min(q[0][1], q[1][1]), max(q[0][0], q[1][0]), max(q[0][1], q[1][1])]
        rows.append(dict(rows[0], payload={"kind": "not_counted", "why": "window: glass and frame", "scale_text": scale, "level": "FLOOR_1", "rect": r}))
        x, y = s.at(a + w / 2, -14)
        mark = [{"page_id": "p1", "label": "W-1", "payload": {"kind": "opening", "family": "WINDOW SCHEDULE", "symbol_at": [x, y]}}] if marked else []
        got = M.door_rows(rows, lambda _pg: s.page(), project_id="p", company_id="c", openings=mark)
        return len(got[0]["windows"])

    def test_one_line_between_two_frames_is_a_window_where_its_mark_stands(self):
        for w in (30, 60, 110):
            for deg in (0.0, 90.0):
                with self.subTest(w=w, deg=deg):
                    self.assertEqual(self.go(w, 1, True, deg=deg), 1)
                    self.assertEqual(self.go(w, 1, False, deg=deg), 0)
                    self.assertEqual(self.go(w, 1, False, sized=True, deg=deg), 0)
                    self.assertEqual(self.go(w, 0, True, deg=deg), 0)

    def test_a_long_shop_front_needs_its_mark(self):
        for w in (144, 190):
            self.assertEqual((self.go(w, 2, True), self.go(w, 2, False)), (1, 0), w)
        self.assertEqual(self.go(260, 3, True), 0)


class NothingIsInvented(unittest.TestCase):
    def read(self, s):
        r = s.read('3/16" = 1\'-0"')
        return len(r["windows"]), len(r["doors"])

    def test_a_blank_gap_stays_a_gap(self):
        for deg in (0.0, -5.2, 30.0):
            s = Sheet(deg).wall(40)
            s.x += 60
            s.wall(40)
            self.assertEqual(self.read(s), (0, 0))

    def test_a_wall_that_was_not_read_is_no_window(self):
        """four lines, framed at both ends, over a wall's own fill"""
        for deg in (0.0, -5.2, 30.0):
            s = Sheet(deg).wall(40)
            a = s.x
            s.wall(60, row=False)
            s.x = a
            s.window(60).wall(40)
            self.assertEqual(self.read(s)[0], 0, deg)

    def test_a_bench_in_front_of_a_wall(self):
        for deg in (0.0, -5.2):
            s = Sheet(deg).wall(160)
            for y in (10.5, 13, 16, 19):
                s.line(40, y, 100, y)
            for x in (40, 100):
                s.line(x, 10.5, x, 19)
            self.assertEqual(self.read(s), (0, 0))

    def test_lines_that_only_pass_by(self):
        """a pipe run across the gap does not end at the walls"""
        for deg in (0.0, -5.2):
            s = Sheet(deg).wall(40)
            for y in (2, 4, 6, 8):
                s.line(-50, y, 220, y)
            s.x += 60
            s.wall(40)
            self.assertEqual(self.read(s)[0], 0)

    def test_a_run_that_breaks_off_keeps_only_what_is_printed(self):
        s = Sheet(-5.2).wall(40).window(60)
        s.x += 40
        s.wall(40)
        self.assertEqual(self.read(s)[0], 0)
        s = Sheet(-5.2).wall(40).window(60)
        s.say('60" x 60"', 70, -9)
        s.x += 40
        s.wall(40)
        self.assertEqual(self.read(s)[0], 1)

    def test_a_dotted_pier_beside_a_door_is_no_glass(self):
        """concrete between a wall and a door's frame, a finish line along it; without its dots the same lines are glass"""
        for deg in (0.0, -5.2, 90.0):
            for dots in (False, True):
                s = Sheet(deg).wall(40)
                a = s.x
                s.glass(20)
                for k in range(40 if dots else 0):
                    x, y = a + 0.8 + 18.4 * ((k * 0.618) % 1), 1 + 7.5 * ((k * 0.377) % 1)
                    s.line(x, y, x + 0.6, y + 0.5, width=0.24)
                s.door(36, '36" x 84"').wall(40)
                with self.subTest(deg=deg, dots=dots):
                    self.assertEqual(self.read(s), (0 if dots else 1, 1))

    def test_a_locker_is_no_door(self):
        """a leaf and a swing with no size and no mark beside it"""
        for w in (12, 36):
            s = Sheet(0.0).wall(40).glass(20).door(w).glass(20).wall(40)
            self.assertEqual(self.read(s)[1], 0, w)


class TheModelClosesIt(unittest.TestCase):
    def test_a_window_band_a_door_and_the_wall_above_it(self):
        s = lay(Sheet(-5.2))
        row = s.read('3/16" = 1\'-0"')
        els = []
        M._door_elements(els, [row], M._Refusals(), lambda _r, _k: (0.0, 0.0, 13.5, {"bottom": 0.0, "top": 10.0}, "FLOOR_1"), {}, None, "read", {})
        kinds = sorted((e["kind"], e["status"]) for e in els)
        self.assertEqual(kinds.count(("wall", "window")), 3)
        self.assertEqual(kinds.count(("door", "swing drawn")), 1)
        self.assertTrue(any(e["extra"].get("above_opening") for e in els if e["kind"] == "wall"))


if __name__ == "__main__":
    unittest.main()
