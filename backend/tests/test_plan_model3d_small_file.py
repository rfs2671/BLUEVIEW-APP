"""The 3D file is small and says the same thing (lib.plan_model3d.write_glb).

A shape that repeats (nearly every wall, post and pipe) is in the file ONCE; each part carries its own place and size.
What a person sees must not move by it: every point of every part is compared, in millimetres, with the mesh it came
from. Synthetic parts only, made at random over the whole range of sizes; no project's drawings."""
import json
import math
import os
import random
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from lib import plan_model3d as M  # noqa: E402

MM_PER_FT = 304.8
#: the most a point may move by being stored: far under the 1 mm that would matter on site
MOST_MM = 0.1


def drawn(js, blob, node):
    """(points in feet, facings, triangles) the way a glTF viewer makes them - written here, apart from the module."""
    prim = js["meshes"][node["mesh"]]["primitives"][0]

    def read(i):
        a = js["accessors"][i]
        view = js["bufferViews"][a["bufferView"]]
        wide = {"VEC3": 3, "SCALAR": 1}[a["type"]]
        return np.frombuffer(blob, {5126: "<f4", 5123: "<u2", 5125: "<u4"}[a["componentType"]], a["count"] * wide,
                             view.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, 3)
    at, by = np.array(node.get("translation", [0, 0, 0]), float), np.array(node.get("scale", [1, 1, 1]), float)
    facing = read(prim["attributes"]["NORMAL"]).astype(float) / by
    return (at + read(prim["attributes"]["POSITION"]) * by, facing / np.linalg.norm(facing, axis=1, keepdims=True),
            read(prim["indices"]))


def part(i, kind="post", **extra):
    return {"kind": kind, "name": f"{kind} | A-1 | FLOOR_1 | proven | row{i}",
            "extras": dict({"id": f"row{i}", "kind": M.plain(kind), "level": "FLOOR_1", "label": f"part {i}"}, **extra)}


def box(x, y, z, dx, dy, dz, bottom=True):
    m = M.Mesh()
    m.box(x, x + dx, y, y + dy, z, z + dz, bottom=bottom)
    return m


def turned_wall(x, z, long, thick, angle, y0, y1):
    """A wall drawn off the axes: the prism build_track makes of it."""
    c, s = math.cos(angle), math.sin(angle)
    pts = [(x + a * c - b * s, z + a * s + b * c) for a, b in ((0, 0), (long, 0), (long, thick), (0, thick))]
    m = M.Mesh()
    m.flat(pts, y0)
    m.flat(pts, y1)
    for i in range(4):
        (xa, za), (xb, zb) = pts[i], pts[(i + 1) % 4]
        nx, nz = zb - za, -(xb - xa)
        ln = math.hypot(nx, nz)
        m.quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (nx / ln, 0, nz / ln))
    return m


def anything(rng, i):
    """One part of a random kind, place and size: a quarter inch to four hundred feet, up to a 900 ft elevation."""
    def size():
        return 10 ** rng.uniform(math.log10(1 / 48), math.log10(400))
    x, z, y = rng.uniform(-400, 400), rng.uniform(-400, 400), rng.uniform(-60, 900)
    which = i % 5
    m = M.Mesh()
    if which == 0:
        return box(x, y, z, size(), size(), size())
    if which == 1:
        return box(x, y, z, size(), size(), size(), bottom=False)
    if which == 2:
        m.cylinder(x, z, size() / 8, y, y + size(), sides=rng.choice((12, 16, 20)))
        return m
    if which == 3:
        return turned_wall(x, z, size(), size(), rng.uniform(0.05, 3.1), y, y + size())
    m.flat([(x, z), (x + size(), z), (x + size(), z + size()), (x, z + size())], y)      # no thickness at all
    return m


class TheFileSaysTheSame(unittest.TestCase):
    def test_every_point_facing_and_triangle_of_every_part_comes_back(self):
        rng = random.Random(20261223)
        meshes = [anything(rng, i) for i in range(400)]
        parts = [part(i) for i in range(400)]
        js, blob = M.read_glb(M.write_glb(parts, meshes, name="m", extras={"track": "filed"}))
        nodes = M.element_nodes(js)
        self.assertEqual([n["name"] for n in nodes], [p["name"] for p in parts])
        self.assertEqual([n["extras"] for n in nodes], [p["extras"] for p in parts])
        worst = 0.0
        for n, m in zip(nodes, meshes):
            pts, facing, tri = drawn(js, blob, n)
            want = np.array(m.pos)
            self.assertEqual(pts.shape, want.shape)
            worst = max(worst, float(np.abs(pts - want).max()) * MM_PER_FT)
            self.assertTrue((tri.reshape(-1) == np.array(m.idx)).all())
            self.assertGreater(float((facing * np.array(m.nrm)).sum(1).min()), 0.99999)
            lo, hi = M.node_bounds(js, n)
            self.assertLess(float(np.abs(lo - want.min(0)).max()) * MM_PER_FT, MOST_MM)
            self.assertLess(float(np.abs(hi - want.max(0)).max()) * MM_PER_FT, MOST_MM)
        self.assertLess(worst, MOST_MM)

    def test_a_viewer_that_moves_the_points_in_place_can_open_it(self):
        """The app's viewer writes every point back in feet into the array it read (three.js applyMatrix4). Whole-number
        positions (KHR_mesh_quantization) would be cut to whole feet by that, so positions stay 32-bit floats; and no
        size is 0 or below, which would leave a part with no facing or inside out."""
        rng = random.Random(7)
        js, _b = M.read_glb(M.write_glb([part(i) for i in range(50)], [anything(rng, i) for i in range(50)],
                                        name="m", extras={}))
        self.assertNotIn("extensionsRequired", js)
        for n in M.element_nodes(js):
            at = js["meshes"][n["mesh"]]["primitives"][0]["attributes"]
            self.assertEqual({js["accessors"][at[k]]["componentType"] for k in at}, {5126})
            self.assertGreater(min(n.get("scale", [1, 1, 1])), 0)

    def test_the_facing_rule_is_the_same_as_the_one_it_replaced(self):
        rng = np.random.default_rng(3)
        for _ in range(2000):
            p, q, r, n = rng.uniform(-200, 200, (4, 3))
            self.assertAlmostEqual(M._facing(p, q, r, n), float(np.dot(np.cross(q - p, r - p), n)), delta=1e-4)


class AShapeIsStoredOnce(unittest.TestCase):
    def _file(self, n):
        rng = random.Random(1)
        meshes = [box(rng.uniform(0, 90), 10, rng.uniform(0, 90), rng.uniform(1, 40), 9.5, 0.5, bottom=False) for _ in range(n)]
        for m in meshes[::3]:
            m.pos, m.nrm, m.idx = [], [], []
            m.cylinder(rng.uniform(0, 90), rng.uniform(0, 90), rng.uniform(0.1, 0.4), 10, 20)
        return M.write_glb([part(i, "wall" if i % 3 else "stack") for i in range(n)], meshes, name="m", extras={})

    def test_a_thousand_walls_and_pipes_are_a_handful_of_shapes(self):
        js, blob = M.read_glb(self._file(1500))
        self.assertEqual(len(M.element_nodes(js)), 1500)
        points = {js["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"] for n in M.element_nodes(js)}
        self.assertLess(len(points), 10)          # one wall; one pipe, or a few that differ in the last digits
        self.assertLess(len(js["meshes"]), 10)
        self.assertLess(len(blob), 40_000)        # not fifteen hundred of them

    def test_one_more_part_costs_its_words_and_place_only(self):
        a, b = self._file(300), self._file(600)
        words = len(json.dumps([part(i)["extras"] for i in range(300)])) + 300 * 60
        self.assertLess(len(b) - len(a), words + 300 * 160)

    def test_two_colours_of_one_shape_stay_two_colours(self):
        js, _b = M.read_glb(M.write_glb([part(1, "post"), part(2, "beam")], [box(0, 0, 0, 1, 2, 3), box(5, 5, 5, 3, 2, 1)],
                                        name="m", extras={}))
        a, b = M.element_nodes(js)
        name = lambda n: js["materials"][js["meshes"][n["mesh"]]["primitives"][0]["material"]]["name"]  # noqa: E731
        self.assertEqual((name(a), name(b)), ("post", "beam"))


if __name__ == "__main__":
    unittest.main()
