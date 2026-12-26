"""A WALL IS COUNTED ONCE, AND ONLY WALLS ARE COUNTED (2026-12-23, walls on any set; lib.plan_walls.floor_walls).

  1. TWO COUNTED WALLS WHOSE BANDS OVERLAP ALONG THE SAME STRETCH ARE ONE WALL. An exterior wall drawn with its
     inner layers on the wall layer (layered set B: a stud line 7" in, the inner face 10" in, each drawn only in
     places) read as a 7 1/2" wall AND a 10" wall over the same feet. They are one wall: the outermost pair of
     faces. Its thickness is settled when exactly one thickness of the legend fits it, else it is one wall whose
     "thickness is not settled" - counted once, at most.
     INVARIANT, over random layouts: no point of the plan lies inside two counted parallel walls.
  2. HATCH IS FILL. A stroke inside another wall's band, or a family of short, parallel, evenly spaced strokes of
     one length, is fill and never a wall (layered set B: 1,191 pieces of 2" "wall", about 460 LF). A real thin
     wall (a 2 1/2" furring) beside the hatch is a wall.
  3. A STAIR'S RAIL IS NOT A WALL. A pair of lines along a flight, starting and stopping with it (a rail between
     two flights, the flight's open edge), is "not counted, stair". The stair's enclosure, which runs past the
     flight to the landings, is a wall.
  4. LENGTH AT CORNERS, ONE RULE FOR EVERY SET. A wall runs to the FACE of the wall it butts into; at an L corner of
     two walls exactly one takes the corner square - the longer, as lib.plan_walls_ink.cut_rectangles gives a
     painted set's corner (equal: the horizontal one). The square was in neither figure before.

Every test reaches the new names through the result's keys, so a tree without them fails by assertion.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

Q = 1.5                     # 1/4" = 1'-0": points per real inch
WALL = "A-WALL"


def _seg(x1, y1, x2, y2):
    return ("l", (x1, y1), (x2, y2))


def _draw(layer, *segs, filled=False):
    xs = [v for s in segs for v in (s[1][0], s[2][0])]
    ys = [v for s in segs for v in (s[1][1], s[2][1])]
    return {"layer": layer, "items": list(segs), "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": None,
            "filled": filled, "width": 0.7}


def hl(y, x0, x1, layer=WALL):
    return _draw(layer, _seg(x0, y, x1, y))


def vl(x, y0, y1, layer=WALL):
    return _draw(layer, _seg(x, y0, x, y1))


class Page:
    def __init__(self, drawings, words=(), boxes=(), width=4000.0, height=3000.0):
        self.drawings, self.words, self.width, self.height = list(drawings), list(words), width, height
        self.directed_word_boxes = list(boxes)


class VP:
    def __init__(self, bbox, title="SECOND FLOOR PLAN"):
        self.drawing_bbox = self.bbox = bbox
        self.verified = True
        self.pt_per_in = Q
        self.title = title
        self.scale_text = '1/4" = 1\'-0"'
        self.refusal = ""
        self.note = None


class Sheet:
    def __init__(self, *vps):
        self.viewports = list(vps)

    def at(self, x, y):
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


TAGS = "XR FLOOR PLANS|WALL TAGS"


def _tag(text, cx, cy, leader_to, half=10.0):
    """A wall-type diamond at (cx, cy), its leader to `leader_to`: (drawing, word)."""
    segs = [_seg(cx, cy - half, cx + half, cy), _seg(cx + half, cy, cx, cy + half),
            _seg(cx, cy + half, cx - half, cy), _seg(cx - half, cy, cx, cy - half)]
    segs.append(_seg(cx - half, cy, leader_to[0], leader_to[1]))
    return _draw(TAGS, *segs), (text, cx, cy)


def read(drawings, boxes=(), **kw):
    import inspect
    from lib import plan_walls as pw
    kw.setdefault("legend_thickest_in", 12.0)
    if "legend_thicknesses" not in inspect.signature(pw.floor_walls).parameters:
        kw.pop("legend_thicknesses", None)     # a tree without it fails on what it reads, not on the call
    return pw.floor_walls(Page(drawings, boxes=boxes), scale_sheet=Sheet(VP((0, 0, 4000, 3000))), **kw)


def box(w):
    ps = w["pieces"]
    return (min(q[0] for q in ps), min(q[1] for q in ps), max(q[2] for q in ps), max(q[3] for q in ps))


def overlaps(res):
    """Pairs of counted parallel walls with a common area (points)."""
    ws = res["walls"]
    bad = []
    for i, a in enumerate(ws):
        for b in ws[i + 1:]:
            if a["axis"] != b["axis"]:
                continue
            A, B = box(a), box(b)
            ix, iy = min(A[2], B[2]) - max(A[0], B[0]), min(A[3], B[3]) - max(A[1], B[1])
            if ix > 0.3 and iy > 0.3:
                bad.append((a["id"], b["id"], round(ix, 1), round(iy, 1)))
    return bad


def total(res):
    return round(sum(w["lf"] for w in res["walls"]), 2)


def h_band(y, x0, x1, t_in, layer=WALL):
    return [hl(y, x0, x1, layer), hl(y + t_in * Q, x0, x1, layer)]


def v_band(x, y0, y1, t_in, layer=WALL):
    return [vl(x, y0, y1, layer), vl(x + t_in * Q, y0, y1, layer)]


# ══════════════════════════════════════════════════════════════════════════
# 1. overlapping bands are one wall
# ══════════════════════════════════════════════════════════════════════════

def exterior(y0, x0, length_in, t_in, layer_in, layer_spans, inner_spans):
    """An exterior wall drawn like layered set B's: the outer face (and two skins) along the whole length; a layer
    line `layer_in` inside it, and the inner face `t_in` inside it, each only on its spans (fractions of the length)."""
    x1 = x0 + length_in * Q
    d = [hl(y0, x0, x1), hl(y0 + 0.48 * Q, x0, x1), hl(y0 + 0.96 * Q, x0, x1)]
    for f0, f1 in layer_spans:
        d.append(hl(y0 + layer_in * Q, x0 + f0 * (x1 - x0), x0 + f1 * (x1 - x0)))
    for f0, f1 in inner_spans:
        d.append(hl(y0 + t_in * Q, x0 + f0 * (x1 - x0), x0 + f1 * (x1 - x0)))
    return d


class OverlappingBandsAreOneWall(unittest.TestCase):

    def test_the_two_readings_of_one_exterior_wall_are_one_wall(self):
        # the inner face is missing over the middle third, the stud line over the two ends: before, a 7" wall ran the
        # whole length (one face continuing over the middle) AND a 10" wall stood over the ends - the ends twice
        dr = exterior(400, 100, 480, 10.0, 7.0, [(0.3, 0.7)], [(0.0, 0.3), (0.7, 1.0)])
        res = read(dr, legend_thicknesses=[3.75, 6.125, 10.0])
        self.assertEqual(overlaps(res), [])
        self.assertLessEqual(total(res), 40.0 + 0.01)                 # 480 in: counted once, at most
        w = max(res["walls"], key=lambda w: w["lf"])
        self.assertAlmostEqual(w["lf"], 40.0, places=1)
        self.assertEqual(round(w["thick_in"], 2), 10.0)               # the outermost pair of faces
        self.assertIs(w.get("thickness_settled"), True, w)
        self.assertEqual(w.get("legend_thick_in"), 10.0)

    def test_two_legend_thicknesses_that_fit_leave_it_not_settled(self):
        dr = exterior(400, 100, 480, 10.0, 7.0, [(0.3, 0.7)], [(0.0, 0.3), (0.7, 1.0)])
        res = read(dr, legend_thicknesses=[10.0, 10.25])
        w = max(res["walls"], key=lambda w: w["lf"])
        self.assertIs(w.get("thickness_settled"), False, w)
        self.assertIn("thickness not settled", w.get("thickness_why", ""))
        self.assertAlmostEqual(total(res), 40.0, places=1)

    def test_none_that_fits_leaves_it_not_settled_and_counted_once(self):
        dr = exterior(400, 100, 480, 10.0, 7.0, [(0.3, 0.7)], [(0.0, 0.3), (0.7, 1.0)])
        res = read(dr, legend_thicknesses=[11.0, 12.5])               # layered set B: drawn 10", legend 11" or 12 1/2"
        w = max(res["walls"], key=lambda w: w["lf"])
        self.assertIs(w.get("thickness_settled"), False, w)
        self.assertAlmostEqual(total(res), 40.0, places=1)

    def test_two_walls_side_by_side_are_two(self):
        # a 4" partition and a 6" one 1 1/2" apart (a chase between them): their bands do not overlap, two walls
        dr = h_band(400, 100, 400, 4.0) + h_band(400 + 5.5 * Q, 100, 400, 6.0)
        res = read(dr, legend_thicknesses=[4.0, 6.0])
        self.assertEqual(sorted(round(w["thick_in"], 1) for w in res["walls"]), [4.0, 6.0])
        self.assertAlmostEqual(total(res), 2 * 300 / Q / 12, places=1)
        # (2026-12-25, changed on purpose: a legend with an 11 1/2" wall too, and no tag: one wall or two is not known; held)
        res = read(dr, legend_thicknesses=[4.0, 6.0, 11.5])
        self.assertEqual((res["walls"], [(m["what"], round(m["lf"], 1)) for m in res["not_measured"]]), ([], [("one wall or two", 16.7)]))

    def test_random_layouts_never_count_a_point_twice(self):
        rng = random.Random(20261223)
        bad = []
        for n in range(150):
            drawn, length = [], {}
            for k in range(rng.randint(1, 3)):
                y0 = 200 + 300 * k
                L = rng.choice((120, 240, 300, 480, 600))
                t = rng.choice((8.0, 10.0, 12.0))
                lay = rng.uniform(2.5, t - 2.5)

                def spans():
                    cuts = sorted(rng.random() for _ in range(rng.choice((0, 2, 4))))
                    pts = [0.0] + cuts + [1.0]
                    return [(a, b) for i, (a, b) in enumerate(zip(pts, pts[1:])) if i % 2 == 0 and b - a > 0.05] \
                        or [(0.0, 1.0)]
                drawn += exterior(y0, 100, L, t, lay, spans(), spans())
                length[k] = L / 12.0
            res = read(drawn, legend_thicknesses=[4.0, 6.0, 8.0, 10.0, 12.0])
            ov = overlaps(res)
            if ov:
                bad.append((n, "a point inside two counted walls", ov[:3]))
                continue
            if total(res) > sum(length.values()) + 0.05:
                bad.append((n, "counted more than drawn", total(res), sum(length.values())))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 150 layouts")


# ══════════════════════════════════════════════════════════════════════════
# 2. hatch is fill
# ══════════════════════════════════════════════════════════════════════════

def hatched_v_wall(x, y0, length_in, t_in, spacing_in, rng=None, family=True):
    """A vertical wall `t_in` thick with cross strokes face to face every `spacing_in` (and its diagonals)."""
    y1 = y0 + length_in * Q
    d = v_band(x, y0, y1, t_in)
    y = y0 + spacing_in * Q
    while y < y1 - 0.5:
        yy = y if family or rng is None else y + rng.uniform(-0.4, 0.4) * spacing_in * Q
        d.append(hl(yy, x, x + t_in * Q))
        d.append(_draw(WALL, _seg(x, yy, x + t_in * Q, yy - t_in * Q)))
        y += spacing_in * Q
    return d


class HatchIsFill(unittest.TestCase):

    def test_cross_strokes_in_a_wall_are_not_walls(self):
        # layered set B: a 6" wall with a stroke across it every 2": 0.5 ft "walls" 2" thick, by the hundred
        res = read(hatched_v_wall(500, 200, 144, 6.0, 2.0))
        self.assertEqual([(w["axis"], round(w["lf"], 2)) for w in res["walls"]], [("v", 12.0)])
        self.assertTrue(res.get("fill"), "the fill strokes are not said")
        self.assertGreater(sum(f["strokes"] for f in res["fill"]), 50)

    def test_strokes_across_a_band_at_no_even_spacing_are_fill_too(self):
        rng = random.Random(7)
        res = read(hatched_v_wall(500, 200, 144, 6.0, 3.0, rng=rng, family=False))
        self.assertEqual([(w["axis"], round(w["lf"], 2)) for w in res["walls"]], [("v", 12.0)])

    def test_a_family_of_short_parallel_strokes_alone_is_fill(self):
        # a pattern on the wall layer with no wall round it: 6" strokes every 2"
        d = [hl(800 + i * 2 * Q, 300, 300 + 6 * Q) for i in range(20)]
        res = read(d)
        self.assertEqual(res["walls"], [])

    def test_random_hatchings_beside_real_thin_walls(self):
        rng = random.Random(1223)
        bad = []
        for n in range(120):
            drawn, want = [], []
            for k in range(rng.randint(1, 3)):
                x = 200 + 500 * k
                L = rng.choice((36, 60, 96, 144, 240))
                t = rng.choice((4.0, 6.0, 8.0, 12.0))
                drawn += hatched_v_wall(x, 300, L, t, rng.choice((1.5, 2.0, 2.5, 3.0, 4.0)), rng=rng,
                                        family=rng.random() < 0.7)
                want.append(("v", round(L / 12.0, 2), t))
                if rng.random() < 0.7:
                    # a 2 1/2" furring beside it, a real wall: it must survive
                    g = rng.uniform(1.5, 6.0)
                    fl = rng.choice((36, 48, 96))
                    drawn += v_band(x + (t + g) * Q, 320, 320 + fl * Q, 2.5)
                    want.append(("v", round(fl / 12.0, 2), 2.5))
            res = read(drawn)
            got = sorted((w["axis"], round(w["lf"], 2), round(w["thick_in"], 1)) for w in res["walls"])
            if got != sorted(want):
                bad.append((n, got, sorted(want)))
        self.assertEqual(bad[:3], [], f"{len(bad)} of 120 hatchings")


# ══════════════════════════════════════════════════════════════════════════
# 3. a stair's rail is not a wall
# ══════════════════════════════════════════════════════════════════════════

def flight(x0, y0, n=12, going_in=11.0, width_in=42.0, layer="A-STAIR"):
    """`n` vertical tread lines `going_in` apart, `width_in` long: travel along x."""
    return [vl(x0 + i * going_in * Q, y0, y0 + width_in * Q, layer) for i in range(n)]


def word(text, x, y):
    return (text, x - 6, y - 3, x + 6, y + 3, "ltr")


class AStairsRailIsNotAWall(unittest.TestCase):

    def setUp(self):
        x0, y0 = 600.0, 600.0
        self.x1 = x0 + 11 * 11.0 * Q                                   # the last tread line
        rail = h_band(y0 + 42.0 * Q, x0, self.x1, 4.0)                 # along the flight, starting and stopping with it
        enclosure = h_band(y0 - 8.0 * Q, x0 - 60 * Q, self.x1 + 60 * Q, 8.0)   # runs past it to the landings
        self.res = read(flight(x0, y0) + rail + enclosure, boxes=[word("UP", x0 + 40, y0 + 30)])

    def test_the_rail_is_not_counted_and_is_named(self):
        self.assertEqual([round(w["thick_in"], 1) for w in self.res["walls"]], [8.0])
        nc = [x for x in self.res.get("not_counted") or [] if x["why"].startswith("stair")]
        self.assertEqual(len(nc), 1, self.res.get("not_counted"))
        self.assertAlmostEqual(nc[0]["lf"], 121.0 / 12, places=1)

    def test_the_enclosure_is_a_wall(self):
        self.assertAlmostEqual(self.res["walls"][0]["lf"], (121.0 + 120.0) / 12, places=1)

    def between_flights(self, strokes):
        y = 600 + 42.0 * Q
        slanted = [_draw("A-HATCH", _seg(x, y + 4.0 * Q, x + 4.0 * Q, y)) for x in strokes]
        res = read(flight(600.0, 600.0) + h_band(y, 600.0, self.x1, 4.0) + slanted, boxes=[word("UP", 640, 630)])
        return [round(w["thick_in"], 1) for w in res["walls"]], len(res.get("not_counted") or [])

    def test_a_hatched_wall_between_two_flights_is_a_wall(self):
        self.assertEqual(self.between_flights(range(602, 775, 6)), ([4.0], 0))

    def test_a_rail_the_break_line_crosses_is_still_a_rail(self):
        self.assertEqual(self.between_flights((680, 682, 684, 686, 688, 690)), ([], 1))

    def test_with_no_flight_the_same_pair_is_a_wall(self):
        res = read(h_band(600 + 42.0 * Q, 600, self.x1, 4.0), boxes=[word("UP", 640, 630)])
        self.assertEqual(len(res["walls"]), 1)
        self.assertFalse(res.get("not_counted"))


# ══════════════════════════════════════════════════════════════════════════
# 4. corners
# ══════════════════════════════════════════════════════════════════════════

def ring(x0, y0, w_in, h_in, t_in):
    """A closed rectangle of walls `t_in` thick, outside `w_in` x `h_in`, drawn the way CAD trims it: each outer face
    runs corner to corner, each inner face between the inner corners - at every corner both walls stop at the other's
    face (the reference set's A-101.00, its four corners)."""
    X, Y, t = x0 + w_in * Q, y0 + h_in * Q, t_in * Q
    return [hl(y0, x0, X), hl(Y, x0, X), vl(x0, y0, Y), vl(X, y0, Y),
            hl(y0 + t, x0 + t, X - t), hl(Y - t, x0 + t, X - t), vl(x0 + t, y0 + t, Y - t), vl(X - t, y0 + t, Y - t)]


class CornersAreTakenOnce(unittest.TestCase):

    def test_the_longer_wall_takes_each_l_corner(self):
        res = read(ring(200, 200, 240, 120, 6.0))                      # 20' x 10' outside, 6" walls
        h = sorted(round(w["lf"], 2) for w in res["walls"] if w["axis"] == "h")
        v = sorted(round(w["lf"], 2) for w in res["walls"] if w["axis"] == "v")
        self.assertEqual(h, [20.0, 20.0])                              # outside to outside
        self.assertEqual(v, [9.0, 9.0])                                # face to face
        self.assertTrue(all(w.get("corner_lf") for w in res["walls"] if w["axis"] == "h"))

    def test_equal_walls_give_the_corner_to_the_horizontal_one(self):
        res = read(ring(200, 200, 120, 120, 6.0))
        self.assertEqual(sorted(round(w["lf"], 2) for w in res["walls"] if w["axis"] == "h"), [10.0, 10.0])
        self.assertEqual(sorted(round(w["lf"], 2) for w in res["walls"] if w["axis"] == "v"), [9.0, 9.0])

    def test_a_wall_butting_another_runs_to_its_face(self):
        # a T: the through wall keeps its length, the stem runs to its face (and takes nothing more)
        t = 6.0 * Q
        through = [hl(200, 100, 700), hl(200 + t, 100, 380), hl(200 + t, 380 + 4 * Q, 700)]
        stem = [vl(380, 200 + t, 500), vl(380 + 4 * Q, 200 + t, 500)]
        res = read(through + stem)
        got = sorted((w["axis"], round(w["lf"], 2)) for w in res["walls"])
        self.assertEqual(got, [("h", round(600 / Q / 12, 2)), ("v", round((300 - t) / Q / 12, 2))])

    def test_a_corner_drawn_with_its_layers_is_taken_once(self):
        # layered set B's exterior corners: the stem's faces run 2" into the through wall's band, and the layers
        # turning the corner are drawn as short skins INSIDE the square. The square is the longer wall's, once; the
        # stem runs to its face; the skins are that corner, not walls of their own.
        t = 10 * Q
        through = h_band(200, 200 + t, 800, 10)
        stem = v_band(200, 200 + t - 3, 600, 10)
        skins = [hl(203, 200, 200 + t), hl(207.5, 200, 200 + t), vl(203, 203, 200 + t), vl(206, 203, 200 + t)]
        res = read(through + stem + skins)
        sq = (200, 200, 200 + t, 200 + t)
        inside = [w for w in res["walls"] if all(sq[0] - 0.5 <= q[0] and q[2] <= sq[2] + 0.5 and sq[1] - 0.5 <= q[1]
                                                 and q[3] <= sq[3] + 0.5 for q in w["pieces"])]
        self.assertEqual(inside, [])
        got = sorted((w["axis"], round(w["lf"], 2)) for w in res["walls"])
        self.assertEqual(got, [("h", round(600 / Q / 12, 2)), ("v", round((400 - t) / Q / 12, 2))])

    def test_a_thin_reading_joined_over_a_thicker_wall_is_counted_once(self):
        # layered set B's north wall: the outer face runs the whole length; a skin 3" in is drawn only at the two
        # ends, the inner face 10" in only between them. The 3" reading joined along the outer face is the same wall
        # where the 10" one stands: one wall, its length counted once.
        res = read([hl(200, 200, 800), hl(204.5, 200, 300), hl(204.5, 700, 800), hl(215, 300, 700)])
        self.assertEqual(overlaps(res), [])
        self.assertAlmostEqual(total(res), 600 / Q / 12, delta=0.02, msg=[(w["thick_in"], w["lf"]) for w in res["walls"]])

    def test_a_stub_between_two_windows_is_read_once_along_its_length(self):
        # layered set A's exterior wall between two windows: a 10" wall 18 3/4" long, closed at both ends. Its two
        # ends read as a perpendicular "wall" 18 3/4" thick over the same box; each lies inside the other's band.
        # It is one wall, along its length (the thinner reading) - before, both readings were dropped as strokes
        # across each other and the stub was in no figure. (The same box standing free, no window at it and no wall in
        # line, is a column-like box: 2026-12-24, never a wall.)
        x0, y0, t, L, win = 600.0, 300.0, 10.0, 18.75, 36.0 * Q
        x1, y1 = x0 + t * Q, y0 + L * Q
        ring = [vl(x0, y0, y1), vl(x1, y0, y1), hl(y0, x0, x1), hl(y1, x0, x1)]
        far = [vl(x, *s) for x in (x0, x1) for s in ((y0 - win - 300, y0 - win), (y1 + win, y1 + win + 300))]
        glass = [vl(x, a, a + win, "A-GLAZ") for x in (x0, x1) for a in (y0 - win, y1)]
        res = read(ring + far + glass, legend_thickest_in=20.0)
        self.assertEqual({(w["axis"], w["thick_in"]) for w in res["walls"]}, {("v", 10.0)})
        self.assertAlmostEqual(total(res), (L + 2 * 300 / Q) / 12, delta=0.03)
        alone = read(ring, legend_thickest_in=20.0)
        self.assertEqual(alone["walls"], [])
        self.assertTrue(alone.get("not_counted"), "the box is named, never dropped without a word")

    def test_a_corner_whose_other_leg_is_a_stub_is_the_walls(self):
        # layered set A's north-east corner: the other leg is a stub between the corner and a window, shorter than it
        # is thick (a short piece, counted nowhere). The corner square was in no figure; the wall takes it.
        t = 10.0
        x1 = 500.0
        res = read([hl(200, 200, x1 + t * Q), hl(200 + t * Q, 200, x1),
                    vl(x1 + t * Q, 200, 200 + t * Q + 10), vl(x1, 200 + t * Q, 200 + t * Q + 10),
                    hl(200 + t * Q + 10, x1, x1 + t * Q)])
        hs = [w for w in res["walls"] if w["axis"] == "h"]
        self.assertEqual(len(hs), 1, res["walls"])
        self.assertAlmostEqual(hs[0]["lf"], (x1 + t * Q - 200) / Q / 12, delta=0.02)
        self.assertEqual([q["axis"] for q in res["short_pieces"]], ["v"])

    def test_a_corner_at_a_doors_jamb_goes_to_the_longer_wall(self):
        # layered set B's closet: a 4" partition runs on across a 30" door; past the door it turns down into the
        # closet's 4 ft west wall. The L's square is the longer wall's - the one the door interrupts - not the
        # closet wall's (before, only a run's two outer ends could take a corner, and the square went to the short wall).
        t = 4.0
        y0, y1 = 200.0, 200.0 + t * Q
        xd0, xv = 400.0, 439.0                     # the door from 400 to the closet wall's outer face at 439
        xv1 = xv + t * Q
        yb = 290.0
        d = [hl(y0, 200, xd0), hl(y1, 200, xd0),                       # the wall west of the door
             hl(y0, xv, 700), hl(y1, xv1, 700),                         # east of it, its outer face to the corner
             vl(xv, y0, yb), vl(xv1, y1, yb),                           # the closet's west wall
             _draw("XR FLOOR PLANS|A-Door", _seg(xd0 + 2, y0 + 1, xd0 + 2, y1 + 30 * Q))]   # the door's leaf in the gap
        res = read(d, widest_door_in=36.0)
        self.assertEqual(len([w for w in res["walls"] if w["axis"] == "h"]), 1, "the wall runs on across its door")
        self.assertEqual(overlaps(res), [])
        hs = [w for w in res["walls"] if w["axis"] == "h"]
        vs = [w for w in res["walls"] if w["axis"] == "v"]
        self.assertAlmostEqual(sum(w["lf"] for w in hs), ((xd0 - 200) + (700 - xv)) / Q / 12, delta=0.02, msg=hs)
        self.assertAlmostEqual(sum(w["lf"] for w in vs), (yb - y1) / Q / 12, delta=0.02, msg=vs)

    def test_a_local_thickening_is_its_own_wall_and_the_rest_keeps_its_reading(self):
        # layered set A's west wall: an 11 1/4" exterior wall 60 ft long tagged 2, thickened to 17 1/2" for 3 ft at
        # each of two columns, each tagged 5 (the columns' enclosure, its own wall type); the inner face steps out
        # around each column. The thickenings are type 5; the rest of the long wall keeps type 2 - before, all 60 ft
        # became one wall "tagged 2, 5" whose thickness was not settled.
        t, T = 11.25, 17.5
        y0, y1 = 200.0, 200.0 + 60 * 12 * Q
        cols = (400.0, 900.0)
        L = 36 * Q
        d = [vl(300, y0, y1)]
        edges = [y0] + [z for c in cols for z in (c, c + L)] + [y1]
        for a0, b0 in zip(edges[::2], edges[1::2]):
            d.append(vl(300 + t * Q, a0, b0))
        for c in cols:
            d += [vl(300 + T * Q, c, c + L), hl(c, 300 + t * Q, 300 + T * Q), hl(c + L, 300 + t * Q, 300 + T * Q)]
        words = []
        for text, y in (("2", 300.0), ("2", 1100.0), ("5", 400 + L / 2), ("5", 900 + L / 2)):
            dd, w = _tag(text, 380.0, y, (300 + T * Q if text == "5" else 300 + t * Q, y))
            d.append(dd)
            words.append(w)
        from lib import plan_walls as pw
        res = pw.floor_walls(Page(d, words=words), scale_sheet=Sheet(VP((0, 0, 4000, 3000))), legend_thickest_in=20.0,
                             legend_thicknesses=[t, T], legend_tags={"2": t, "5": T})
        self.assertEqual(overlaps(res), [])
        got = sorted((str(w["type"]), w["lf"]) for w in res["walls"] if w["axis"] == "v")
        self.assertEqual(sorted({g[0] for g in got}, key=str), ["2", "5"], got)
        self.assertAlmostEqual(sum(g[1] for g in got), 60.0, delta=0.05)
        self.assertAlmostEqual(sum(g[1] for g in got if g[0] == "5"), 6.0, delta=0.05)

    def test_random_rings(self):
        rng = random.Random(23)
        bad = []
        for n in range(120):
            W, H = rng.randint(6, 40) * 12, rng.randint(6, 40) * 12
            t = rng.choice((4.0, 6.0, 8.0, 10.0))
            res = read(ring(150, 150, W, H, t))
            want = (2 * W + 2 * (H - 2 * t)) if W >= H else (2 * H + 2 * (W - 2 * t))
            if abs(total(res) - want / 12.0) > 0.02 or overlaps(res):
                bad.append((n, W, H, t, total(res), round(want / 12.0, 2)))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 120 rings")


class ATagWithTwoLeaders(unittest.TestCase):
    """A TAG WITH TWO LEADERS (2026-12-23). Layered set B's closets: a diamond between two closet walls draws a leader
    from each side corner; the longer one ends at the closet's doors (no wall), the shorter one on the closet's 4"
    wall. Before, only the longest leader was read and the tag was "its leader reaches no wall"."""

    def test_the_leader_that_reaches_a_wall_types_it(self):
        t = 4.0
        x0 = 600.0
        d = [vl(x0, 200, 400), vl(x0 + t * Q, 200, 400)]                  # the closet's wall
        cx, cy, half = x0 - 20.0, 300.0, 10.0
        segs = [_seg(cx, cy - half, cx + half, cy), _seg(cx + half, cy, cx, cy + half),
                _seg(cx, cy + half, cx - half, cy), _seg(cx - half, cy, cx, cy - half),
                _seg(cx - half, cy, cx - half - 40.0, cy),                      # the long leader, to nothing
                _seg(cx + half, cy, x0 + 1.0, cy)]                              # the short one, onto the wall
        d.append(_draw(TAGS, *segs))
        from lib import plan_walls as pw
        res = pw.floor_walls(Page(d, words=[("1", cx, cy)]), scale_sheet=Sheet(VP((0, 0, 4000, 3000))),
                             legend_thickest_in=12.0)
        self.assertEqual(res["unattached"], [])
        self.assertEqual([(w["axis"], w["type"]) for w in res["walls"]], [("v", "1")])


if __name__ == "__main__":
    unittest.main()
