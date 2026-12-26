"""A LAYER IS PROVEN TO HOLD WALLS BY ITS TAGS (2026-12-23, walls on any set; lib.plan_walls.floor_walls).

Layered set A draws part of its walls on a layer named for a lineweight (LIGHT-LINE) and tags them with wall-type
diamonds on its SYMBOL layer. A layer's name says nothing; its TAGS can prove it. Proof needs BOTH facts, at no fewer
than PROOF_MIN_PLACES places:

  - a wall-type diamond (its text a tag the set's legend defines) has a leader that ends on the layer's paired faces;
  - the pair's drawn thickness matches the legend thickness of THAT tag (within 1/2").

A proven layer is read as walls with no question. On it, a pair whose thickness is no wall type's (a door's outline,
a tub's) is named "not counted", never counted. The diamonds give the walls their TYPE.

A plan that draws its tags on a wall-tag layer reads those, exactly as before: the symbol layer is read only where no
wall-tag layer draws a diamond.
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
LEGEND = {"11": 4.75, "9": 6.0, "2": 11.25}


def _draw(layer, *segs):
    xs = [v for s in segs for v in (s[1][0], s[2][0])]
    ys = [v for s in segs for v in (s[1][1], s[2][1])]
    return {"layer": layer, "items": list(segs), "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": None,
            "filled": False, "width": 0.5}


def pair(layer, y, x0, x1, t_in):
    return [_draw(layer, ("l", (x0, y), (x1, y))), _draw(layer, ("l", (x0, y + t_in * Q), (x1, y + t_in * Q)))]


def diamond(cx, cy, text, reach, layer="SYMBOL", hw=8.0):
    """A diamond centred (cx, cy) with a leader from its bottom corner `reach` points down."""
    n, e, s, w = (cx, cy - hw), (cx + hw, cy), (cx, cy + hw), (cx - hw, cy)
    d = _draw(layer, ("l", n, e), ("l", e, s), ("l", s, w), ("l", w, n), ("l", s, (cx, cy + hw + reach)))
    return d, (text, cx, cy)


class Page:
    def __init__(self, drawings, words=()):
        self.drawings, self.words, self.width, self.height = list(drawings), list(words), 4000.0, 3000.0
        self.directed_word_boxes = []


class VP:
    def __init__(self, bbox):
        self.drawing_bbox = self.bbox = bbox
        self.verified, self.pt_per_in, self.title = True, Q, "SECOND FLOOR PLAN"
        self.scale_text, self.refusal, self.note = '1/4" = 1\'-0"', "", None


class Sheet:
    def __init__(self, *vps):
        self.viewports = list(vps)

    def at(self, x, y):
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


def build(n_tags, t_in=4.75, tag="11", extra=(), layer="LIGHT-LINE", base=()):
    """`n_tags` walls of `t_in` on `layer`, each tagged `tag` by a diamond above it whose leader ends in its band."""
    drawings, words = [], []
    drawings += [_draw("PARTITION", ("l", (100, 2500), (900, 2500))), _draw("PARTITION", ("l", (100, 2509), (900, 2509)))]
    for k in range(n_tags):
        y = 300 + 300 * k
        drawings += pair(layer, y, 200, 700, t_in)
        d, w = diamond(450, y - 30, tag, 30 - 8 + t_in * Q / 2)
        drawings.append(d)
        words.append(w)
    drawings += list(extra)
    drawings += list(base)
    return drawings, words


def read(drawings, words, legend=LEGEND):
    from lib import plan_walls as pw
    import inspect
    kw = {"legend_thickest_in": 12.0}
    if "legend_tags" in inspect.signature(pw.floor_walls).parameters:
        kw["legend_tags"] = dict(legend)
    return pw.floor_walls(Page(drawings, words), scale_sheet=Sheet(VP((0, 0, 4000, 3000))), **kw)


def asked(res):
    return [u["layer"] for u in res.get("unlisted_layers") or []]


def proven(res):
    return [p["layer"] for p in res.get("proven_layers") or []]


class TheTagsProveTheLayer(unittest.TestCase):

    def test_three_tags_on_their_thickness_prove_it_and_type_its_walls(self):
        res = read(*build(3))
        self.assertEqual(asked(res), [])
        self.assertEqual(proven(res), ["LIGHT-LINE"])
        self.assertEqual(len(res["proven_layers"][0]["places"]), 3)
        typed = [w for w in res["walls"] if w["status"] == "typed"]
        self.assertEqual(sorted(w["type"] for w in typed), ["11", "11", "11"])

    def test_two_tags_are_not_enough(self):
        res = read(*build(2))
        self.assertEqual(asked(res), ["LIGHT-LINE"])
        self.assertEqual(proven(res), [])

    def test_tags_on_pairs_of_another_thickness_prove_nothing(self):
        res = read(*build(4, t_in=3.0))
        self.assertEqual(asked(res), ["LIGHT-LINE"])
        self.assertEqual(proven(res), [])

    def test_a_diamond_the_legend_does_not_define_proves_nothing(self):
        res = read(*build(4, tag="AA-300"))
        self.assertEqual(asked(res), ["LIGHT-LINE"])

    def test_on_a_proven_layer_a_pair_of_no_wall_types_thickness_is_named_not_counted(self):
        door = pair("LIGHT-LINE", 1500, 200, 400, 2.5)                 # a door outline: 2 1/2" is no type's
        res = read(*build(3, extra=door))
        self.assertEqual(proven(res), ["LIGHT-LINE"])
        nc = [n for n in res["not_counted"] if n.get("layer") == "LIGHT-LINE"]
        self.assertEqual(len(nc), 1, res["not_counted"])
        self.assertIn("no wall type", nc[0]["why"])
        self.assertFalse(any(abs(w["thick_in"] - 2.5) < 0.1 for w in res["walls"]))

    def test_a_wall_tag_layer_keeps_the_symbol_layer_unread(self):
        # the plan draws its tags on a wall-tag layer: the symbol diamonds are not tags, the layer is not proven
        d, w = diamond(450, 2470, "9", 30 - 8 + 4.5, layer="A-WALL-IDEN")
        drawings, words = build(3, base=[d])
        res = read(drawings, words + [w])
        self.assertEqual(proven(res), [])
        self.assertEqual(asked(res), ["LIGHT-LINE"])

    def test_random_proofs(self):
        rng = random.Random(1223)
        bad = []
        for n in range(60):
            good = rng.randint(0, 5)
            t_in = rng.choice((4.75, 6.0))
            tag = "11" if t_in == 4.75 else "9"
            wrong = rng.random() < 0.3
            res = read(*build(good, t_in=(t_in + 1.5) if wrong else t_in, tag=tag))
            want = good >= 3 and not wrong
            if (proven(res) == ["LIGHT-LINE"]) != want or (want and asked(res)) or (good and not want and not asked(res)):
                bad.append((n, good, t_in, wrong, proven(res), asked(res)))
        self.assertEqual(bad[:5], [], f"{len(bad)} of 60")


class InnerLinesAreTheWallsOwn(unittest.TestCase):
    """LINES INSIDE A COUNTED WALL ARE ITS OWN (2026-12-23). Layered set A draws each partition's faces on PARTITION
    and its stud lines, 1" in from each face, on LIGHT-LINE: measured on its second floor, 496 of LIGHT-LINE's 612 LF
    of "paired faces" lie between a counted wall's faces, and no wall-type tag's leader ends on one at its type's
    thickness. A pair of an unlisted layer that lies inside a counted wall's band is that wall's inner lines: named, not
    asked, never counted again. Only the rest of the layer is asked, by its own length."""

    def test_stud_lines_inside_a_partition_are_not_asked(self):
        wall = pair("PARTITION", 400, 200, 800, 6.0)
        studs = pair("LIGHT-LINE", 400 + 1.0 * Q, 200, 800, 4.0)
        res = read(wall + studs, [])
        self.assertEqual(asked(res), [])
        inner = [n for n in res["not_counted"] if n.get("layer") == "LIGHT-LINE"]
        self.assertEqual(len(inner), 1)
        self.assertIn("inside", inner[0]["why"])
        self.assertAlmostEqual(sum(w["lf"] for w in res["walls"] if w["thick_in"] > 5), (600 + 0) / Q / 12 + 800 / Q / 12 * 0,
                               delta=0.05)

    def test_only_the_rest_of_the_layer_is_asked_by_its_own_length(self):
        wall = pair("PARTITION", 400, 200, 800, 6.0)
        studs = pair("LIGHT-LINE", 400 + 1.0 * Q, 200, 800, 4.0)
        alone = pair("LIGHT-LINE", 1400, 200, 500, 4.0)               # 300 pt = 16.7 ft outside any wall
        res = read(wall + studs + alone, [])
        self.assertEqual(asked(res), ["LIGHT-LINE"])
        u = res["unlisted_layers"][0]
        self.assertAlmostEqual(u["paired_lf"], 300 / Q / 12, delta=0.2)


def outline(layer, x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return _draw(layer, *[("l", pts[i], pts[i + 1]) for i in range(4)])


def filled_pair(layer, x0, y0, x1, y1):
    """A concrete fill's two long edges (what an unlisted CONCRETE layer pairs)."""
    if (x1 - x0) >= (y1 - y0):
        return [_draw(layer, ("l", (x0, y0), (x1, y0))), _draw(layer, ("l", (x0, y1), (x1, y1)))]
    return [_draw(layer, ("l", (x0, y0), (x0, y1))), _draw(layer, ("l", (x1, y0), (x1, y1)))]


class TheStructuralOutlineDecides(unittest.TestCase):
    """CONCRETE ON A STRUCTURAL OUTLINE (2026-12-23). Layered set A draws its concrete fill on CONCRETE and the
    structure's columns and shear walls as closed outlines on an S-discipline layer (S-Cols) on the same sheet. A
    concrete pair on a structural outline under 3:1 is a COLUMN - named for the columns lane, never a wall, never
    asked; on one at least 3:1, a shear WALL - counted. Concrete on no structural outline is asked."""

    def test_a_concrete_square_on_a_column_outline_is_a_column(self):
        ink = []
        for x in (600, 900, 1200):                                     # three: 6 LF, enough to be asked otherwise
            box = (x, 600, x + 12 * Q, 600 + 24 * Q)
            ink += filled_pair("CONCRETE", *box) + [outline("S-Cols", *box)]
        res = read(ink, [])
        self.assertEqual(asked(res), [])
        col = [n for n in res["not_counted"] if n.get("layer") == "CONCRETE"]
        self.assertEqual(len(col), 1)
        self.assertIn("column", col[0]["why"])
        self.assertEqual(col[0]["columns"], 3)

    def test_a_concrete_band_on_a_shear_wall_outline_is_a_wall(self):
        box = (600, 600, 600 + 10 * Q, 600 + 20 * 12 * Q)
        res = read(filled_pair("CONCRETE", *box) + [outline("S-Cols", *box)], [])
        self.assertEqual(asked(res), [])
        ws = [w for w in res["walls"] if abs(w["thick_in"] - 10.0) < 0.3]
        self.assertEqual(len(ws), 1)
        self.assertAlmostEqual(ws[0]["lf"], 20.0, delta=0.1)

    def test_concrete_on_no_structural_outline_is_asked(self):
        box = (600, 600, 600 + 12 * Q, 600 + 24 * Q)
        res = read(filled_pair("CONCRETE", *box) * 3 + filled_pair("CONCRETE", 900, 600, 900 + 12 * Q, 900), [])
        self.assertEqual(asked(res), ["CONCRETE"])


if __name__ == "__main__":
    unittest.main()
