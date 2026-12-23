"""The floor plan printed under a 3D floor (lib/plan_floor_picture.py): placed only when the sheet is proven to line up, cut to
exactly the patch asked for, and cleaned of small writing. Every page here is drawn by the test; no real drawing is used."""
import io
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from lib import plan_floor_picture as F  # noqa: E402

DPI = 250
K = DPI / 72.0


def page(draw=None, size=(700, 500), fmt="JPEG", **kw):
    im = Image.new("L", (round(size[0] * K), round(size[1] * K)), 255)
    if draw:
        draw(ImageDraw.Draw(im))
    b = io.BytesIO()
    im.save(b, format=fmt, **({"quality": 90} if fmt == "JPEG" else {}), **kw)
    return b.getvalue()


def shade(webp):
    return np.asarray(Image.open(io.BytesIO(webp)).convert("L"))


def rect(d, x0, y0, x1, y1):
    d.rectangle([x0 * K, y0 * K, x1 * K, y1 * K], fill=0)


def model(regs, elements=None):
    return {"origin_pt": {"x": 100.0, "y": 400.0, "pt_per_ft": 10.0}, "outline_ft": {"x0": 0.0, "x1": 40.0, "z0": -30.0, "z1": 0.0},
            "elements": elements or [{"level": "FLOOR_1", "sheet": "A-1", "kind": "wall"}, {"level": "FLOOR_2", "sheet": "A-2", "kind": "wall"}],
            "registrations": regs}


def reg(sheet, page_id, dx=0.0, dy=0.0, usable=True):
    return {"sheet_number": sheet, "page_id": page_id, "dx": dx, "dy": dy, "usable": usable, "created_at": "t"}


class Placement(unittest.TestCase):
    def test_a_floor_is_placed_by_its_own_shift(self):
        got = {p["level"]: p for p in F.placements(model([reg("A-1", "p1"), reg("A-2", "p2", 5.0, -7.0)]))}
        m = F.MARGIN_FT
        self.assertEqual(got["FLOOR_1"]["box_ft"], {"x0": -m, "z0": -30 - m, "x1": 40 + m, "z1": m})
        self.assertEqual(got["FLOOR_1"]["box_pt"], (100 - 10 * m, 100 - 10 * m, 500 + 10 * m, 400 + 10 * m))
        self.assertEqual(got["FLOOR_2"]["box_ft"], got["FLOOR_1"]["box_ft"])          # one board size for the whole stack
        self.assertEqual(got["FLOOR_2"]["box_pt"][0] - got["FLOOR_1"]["box_pt"][0], 5.0)
        self.assertEqual(got["FLOOR_2"]["box_pt"][1] - got["FLOOR_1"]["box_pt"][1], -7.0)

    def test_a_sheet_not_proven_to_line_up_gets_no_picture(self):
        for bad in (reg("A-2", "p2", usable=False), reg("A-2", "p2", dx=None), reg("A-2", None)):
            self.assertEqual([p["level"] for p in F.placements(model([reg("A-1", "p1"), bad]))], ["FLOOR_1"], bad)
        # one sheet number on two pages: nobody can say which of them this floor is
        self.assertEqual([p["level"] for p in F.placements(model([reg("A-1", "p1"), reg("A-2", "p2"), reg("A-2", "p9")]))], ["FLOOR_1"])
        self.assertEqual(F.placements({}), [])

    def test_the_address_changes_when_the_picture_would(self):
        a = F.placements(model([reg("A-1", "p1")]))[0]
        b = F.placements(model([reg("A-1", "p1", 1.0)]))[0]
        self.assertNotEqual(F.address("p", a), F.address("p", b))
        self.assertEqual(F.address("p", a), F.address("p", dict(a)))
        self.assertNotEqual(F.address("p", a), F.address("p", dict(a, made="later")))
        said = F.address("p", a).split("box=")[1].split("&")[0].split(",")
        self.assertEqual(F.clean_box(said), a["box_pt"])

    def test_a_box_that_is_not_one_is_refused(self):
        for bad in ([], ["1", "2", "3"], ["a", "1", "2", "3"], ["5", "5", "5", "9"], ["nan", "0", "9", "9"], ["0", "0", "1e9", "9"], ["inf", "0", "9", "9"]):
            self.assertIsNone(F.clean_box(bad), bad)


class Picture(unittest.TestCase):
    def test_the_patch_is_exactly_the_one_asked_for(self):
        # a thick wall whose left edge is at 200 pt: in a patch from 150 to 350 it starts a quarter of the way across
        a = shade(F.picture(page(lambda d: rect(d, 200, 120, 230, 380)), DPI, (150, 100, 350, 400)))
        dark = np.where((a < 100).mean(axis=0) > 0.5)[0]
        self.assertAlmostEqual(dark[0] / a.shape[1], 0.25, delta=0.006)
        self.assertAlmostEqual(dark[-1] / a.shape[1], 0.40, delta=0.006)
        self.assertAlmostEqual(a.shape[1] / a.shape[0], 200 / 300, delta=0.005)

    def test_past_the_edge_of_the_sheet_is_paper_and_the_shape_holds(self):
        a = shade(F.picture(page(lambda d: rect(d, 0, 0, 40, 300)), DPI, (-100, 0, 100, 300)))
        self.assertAlmostEqual(a.shape[1] / a.shape[0], 200 / 300, delta=0.005)
        self.assertGreater(a[:, :a.shape[1] // 2 - 6].min(), 230)
        self.assertLess(a[:, int(a.shape[1] * 0.55)].mean(), 60)
        self.assertIsNone(F.picture(page(), DPI, (5000, 5000, 5100, 5100)))

    def test_writing_goes_and_the_drawing_stays(self):
        def d_(d):
            rect(d, 100, 100, 104, 300)                                  # a wall
            rect(d, 104, 200, 160, 203)                                  # a wall standing on it, no writing near
            for i in range(6):
                rect(d, 200 + i * 9, 150, 206 + i * 9, 160)              # six letters
            rect(d, 198, 163, 256, 164)                                  # the line under them
            rect(d, 300, 240, 360, 242)                                  # a loose line with no writing over it: a drawn line
        a = shade(F.picture(page(d_), DPI, (50, 50, 450, 350)))
        s = a.shape[1] / 400.0
        box = lambda x0, y0, x1, y1: a[int((y0 - 50) * s):int((y1 - 50) * s), int((x0 - 50) * s):int((x1 - 50) * s)]  # noqa: E731
        self.assertGreater(box(190, 145, 262, 170).min(), 230)
        self.assertLess(box(101, 120, 103, 280).mean(), 60)
        self.assertLess(box(110, 200.5, 155, 202.5).mean(), 90)
        self.assertLess(box(305, 240, 355, 242).mean(), 110)

    def test_the_bands_a_tall_sheet_is_read_in_leave_no_seam(self):
        def d_(d):
            for y in range(20, 1180, 14):
                rect(d, 60, y, 66, y + 8)                                # writing all the way down
            rect(d, 100, 10, 103, 1190)                                  # one wall all the way down
        a = shade(F.picture(page(d_, size=(200, 1200)), DPI, (0, 0, 200, 1200)))
        s = a.shape[0] / 1200.0
        self.assertGreater(a[:, int(50 * s):int(75 * s)].min(), 230)
        self.assertLess(a[int(20 * s):int(1180 * s), int(101.5 * s)].max(), 90)

    def test_the_pictures_own_dots_per_inch_win(self):
        # rendered at 300 and said so in the file, while the name's rule says 250: placed by what the file says
        im = Image.new("L", (round(700 * 300 / 72), round(500 * 300 / 72)), 255)
        ImageDraw.Draw(im).rectangle([200 * 300 / 72, 100 * 300 / 72, 240 * 300 / 72, 400 * 300 / 72], fill=0)
        b = io.BytesIO()
        im.save(b, format="JPEG", quality=90, dpi=(300, 300))
        a = shade(F.picture(b.getvalue(), 250, (100, 100, 300, 400)))
        dark = np.where((a < 100).mean(axis=0) > 0.5)[0]
        self.assertAlmostEqual(dark[0] / a.shape[1], 0.5, delta=0.01)

    def test_a_big_patch_is_kept_small(self):
        a = shade(F.picture(page(size=(1500, 900)), DPI, (0, 0, 1500, 900)))
        self.assertEqual(max(a.shape), F.MAX_EDGE)


class Route(unittest.TestCase):
    """GET .../plan-model3d/floor/{page_id}.webp through the app: the project's own pages only, made once, kept by the browser."""

    PID = "64b000000000000000000001"
    FID = "64b000000000000000000002"

    def _client(self, owner="p1"):
        import server
        from fastapi.testclient import TestClient

        async def user():
            return {"_id": "u1", "id": "u1", "role": "admin", "company_id": "co_a", "account_status": "approved", "full_name": "T", "assigned_projects": []}

        async def yes(*_a, **_k):
            return None

        class Col:
            def __init__(self, rows):
                self.rows = rows

            async def find_one(self, q, *_a):
                for r in self.rows:
                    if str(r["_id"]) == str(q["_id"]) and all(str(r.get(k)) == str(v) for k, v in q.items() if k == "project_id"):
                        return dict(r)
                return None

        class Db:
            document_page_index = Col([{"_id": self.PID, "file_id": self.FID, "page_number": 1, "file_name": "a.pdf", "file_hash": "h"}])
            project_files = Col([{"_id": self.FID, "project_id": owner, "name": "a.pdf"}])
        kept, fetched = {}, []

        class R2:
            def get_object(self, Bucket, Key):
                return {"Body": io.BytesIO(kept[Key])}

        async def fetch(p):
            fetched.append(p)
            return page(lambda d: rect(d, 100, 100, 110, 300))
        server.app.dependency_overrides[server.get_current_user] = user
        self.addCleanup(server.app.dependency_overrides.clear)
        for name, v in (("db", Db()), ("_assert_project_access", yes), ("_r2_client", R2()), ("R2_BUCKET_NAME", "b"), ("_fetch_page_jpeg", fetch),
                        ("_upload_to_r2", lambda data, key, ct: kept.__setitem__(key, data))):
            p = patch.object(server, name, v)
            p.start()
            self.addCleanup(p.stop)
        return TestClient(server.app), kept, fetched

    def test_made_once_then_served_from_the_store(self):
        c, kept, fetched = self._client()
        u = f"/api/projects/p1/plan-model3d/floor/{self.PID}.webp?box=50,50,250,350&v=x"
        a = c.get(u)
        self.assertEqual(a.status_code, 200, a.text)
        self.assertEqual(a.headers["content-type"], "image/webp")
        self.assertIn("immutable", a.headers["cache-control"])
        self.assertIn("private", a.headers["cache-control"])
        b = c.get(u)
        self.assertEqual(b.content, a.content)
        self.assertEqual((len(kept), len(fetched)), (1, 1))
        self.assertTrue(next(iter(kept)).startswith(f"plans/p1/{self.FID}/"))

    def test_another_projects_page_and_nonsense_are_not_found(self):
        c, _k, fetched = self._client(owner="p2")
        self.assertEqual(c.get(f"/api/projects/p1/plan-model3d/floor/{self.PID}.webp?box=50,50,250,350").status_code, 404)
        self.assertEqual(c.get(f"/api/projects/p2/plan-model3d/floor/{self.PID}.webp?box=50,50").status_code, 404)
        self.assertEqual(c.get("/api/projects/p2/plan-model3d/floor/zzz.webp?box=50,50,250,350").status_code, 404)
        self.assertEqual(fetched, [])


if __name__ == "__main__":
    unittest.main()
