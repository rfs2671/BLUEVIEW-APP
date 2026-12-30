"""A CONCRETE BEAM drawn as two broken lines is read when its mark is a row of the beam schedule, its width is that row's and both its ends are proven; and only a
pipe that passes the slab it hangs under is held against it. Made-up drawings only."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_clash as C  # noqa: E402
from lib import plan_structural_concrete as SC  # noqa: E402
try:                                                    # absent on the code before: every test then fails, none is skipped
    from lib import plan_scheduled_beams as SB
except ImportError:
    SB = None

PPI = 1.125
BLACK = (0, 0, 0)


def _d(items, width=1.0, filled=False):
    xs, ys = [p[0] for it in items for p in it[1:]], [p[1] for it in items for p in it[1:]]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": filled, "colour": BLACK, "width": width}


def solid(x0, y0, x1, y1):
    """A column as it is drawn: a closed heavy outline with a speckle in it."""
    P = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    out = [_d([("l", P[i], P[(i + 1) % 4]) for i in range(4)], 1.02)]
    for k in range(8):
        x, y = x0 + (x1 - x0) * (k + 1) / 9, y0 + (y1 - y0) * (((k * 5) % 8) + 1) / 9
        out.append(_d([("l", (x, y), (x + 1.0, y + 0.8))], 0.12))
    return out


def broken(x0, y, x1, dash=14.0, gap=6.0, sliver=False):
    out, x = [], x0
    while x < x1 - 1e-6:
        e = min(x + dash, x1)
        if sliver:
            a, b, c, d = (x, y - .6), (e, y - .6), (e, y + .6), (x, y + .6)
            out.append(_d([("l", a, b), ("l", b, c), ("l", c, a), ("l", a, c), ("l", c, d), ("l", d, a)], 0.0, True))
        else:
            out.append(_d([("l", (x, y), (e, y))]))
        x = e + gap
    return out


def word(t, x, y, h=8.0):
    return (t, x, y, x + 5.0 * len(t), y + h, "ltr")


def table(rows, x=1700.0, y=300.0, heads=("MARK", "WIDTH", "DEPTH"), title=("BEAM", "SCHEDULE")):
    out = [word(title[0], x + 20, y), word(" ".join(title[1:]), x + 24 + 5 * len(title[0]), y)]
    out += [word(h, x + 80 * i, y + 20) for i, h in enumerate(heads)]
    for n, r in enumerate(rows):
        out += [word(t, x + 80 * i, y + 40 + 18 * n) for i, t in enumerate(r)]
    return out


class Page:
    def __init__(self, drawings, boxes, scale=True):
        self.drawings, self.directed_word_boxes = drawings, list(boxes)
        self.directed_words = [("3/16\"", 1421.0, 1563.0, "ltr"), ("=", 1448.0, 1563.0, "ltr"), ("1'-0\"", 1473.0, 1563.0, "ltr")] if scale else []
        self.directed_words += [(b[0], (b[1] + b[3]) / 2, (b[2] + b[4]) / 2, b[5]) for b in boxes]
        self.words = [(t, x, y) for t, x, y, _q in self.directed_words]
        self.width, self.height, self.rotation = 2592.0, 1728.0, 0

    def close(self):
        pass


ROWS = [("5BM-1", '12"', '16"'), ("5BM-2", '30"', '24"')]
COLS = solid(480, 495, 500, 535) + solid(794, 495, 814, 535)


def band(width_in=30, x0=500.0, x1=800.0, x1b=None, **kw):
    w = width_in * PPI
    return broken(x0, 515 - w / 2, x1, **kw) + broken(x0, 515 + w / 2, x1b or x1, **kw)


def read(drawings, boxes, **kw):
    got = SC.read_concrete(Page(drawings, boxes, **kw))
    return [e for e in got["elements"] if e["element"] == "beam"], got.get("beams_refused") or []


class TheSchedule(unittest.TestCase):
    def test_its_rows_are_read_with_their_sizes(self):
        got = SB.schedule(table(ROWS + [("5BM-3", "1'-6\"", "2'-0\"")]))["rows"]
        self.assertEqual({k: (v["width_in"], v["depth_in"]) for k, v in got.items()}, {"5BM1": (12, 16), "5BM2": (30, 24), "5BM3": (18, 24)})

    def test_other_column_heads_and_one_size_column(self):
        self.assertEqual(SB.schedule(table([("CB-4", '10"', '24"')], heads=("BEAM", '"B"', '"D"')))["rows"]["CB4"]["width_in"], 10)
        self.assertEqual(SB.schedule(table([("CB-4", "14x24")], heads=("MARK", "SIZE")))["rows"]["CB4"]["width_in"], 14)

    def test_another_table_is_no_beam_schedule(self):
        for title in (("COLUMN", "SCHEDULE"), ("LINTEL", "SCHEDULE"), ("STEEL", "BEAM SCHEDULE"), ("SEE", "BEAM SCHEDULE")):
            self.assertEqual(SB.schedule(table(ROWS, title=title))["rows"], {}, title)

    def test_two_sheets_that_disagree_give_no_width(self):
        a, b = SB.schedule(table(ROWS)), SB.schedule(table([("5BM-2", '24"', '24"')]))
        self.assertIsNone(SB.joined([a, b])["5BM2"]["width_in"])
        self.assertEqual(SB.joined([a, b])["5BM1"]["width_in"], 12)

    def test_two_depths_are_no_depth_in_one_table_and_over_the_sheets(self):
        one = lambda *ds: SB.schedule(table([("5BM-8", '12"', d) for d in ds]))      # noqa: E731
        for ds in (('24"', '36"'), ('36"', '24"'), ('24"', '36"', '24"'), ('24"', "2?")):
            for got in (one(*ds)["rows"], SB.joined([one(d) for d in ds]), SB.joined([one(*ds), one(ds[0])])):
                self.assertEqual((got["5BM8"]["width_in"], got["5BM8"]["depth_in"]), (12, None), ds)
                self.assertIn("prints two depths", SB.two_depths(got["5BM8"]))
        self.assertEqual(SB.schedule(table([("5BM-8", "12x24"), ("5BM-8", "12x36")], heads=("MARK", "SIZE")))["rows"]["5BM8"]["depth_in"], None)
        for ds in (('24"', '24"'), ('24"', "2'-0\""), ('24"', "-")):         # the same depth twice, or none beside it, is that depth
            self.assertEqual([r["5BM8"]["depth_in"] for r in (one(*ds)["rows"], SB.joined([one(d) for d in ds]))], [24, 24], ds)


class TheBeam(unittest.TestCase):
    MARK = [word("5BM-2", 640, 511)]

    def test_mark_width_and_ends_make_a_beam(self):
        for sliver in (False, True):
            beams, refused = read(COLS + band(sliver=sliver), self.MARK + table(ROWS))
            self.assertEqual([(b["tag"], b["attrs"]["width_in"], b["attrs"]["depth_in"], b["attrs"]["ends"]) for b in beams], [("5BM-2", 30, 24, ["column", "column"])])
            self.assertEqual(refused, [])

    def test_a_beam_with_two_depths_says_so_and_gives_none(self):
        beams, refused = read(COLS + band(), self.MARK + table(ROWS + [("5BM-2", '30"', '36"')]))
        self.assertEqual([(b["tag"], b["attrs"]["width_in"], b["attrs"]["depth_in"]) for b in beams], [("5BM-2", 30, None)])
        self.assertEqual(beams[0]["attrs"]["depth_why"], "the beam schedule prints two depths for this mark (24 in and 36 in)")
        self.assertEqual(refused, [])
        self.assertNotIn("depth_why", read(COLS + band(), self.MARK + table(ROWS))[0][0]["attrs"])

    def test_a_mark_the_schedule_does_not_have_is_no_beam(self):
        beams, refused = read(COLS + band(), [word("5BM-7", 640, 511)] + table(ROWS))
        self.assertEqual(beams, [])
        self.assertIn("no row", refused[0]["why"])

    def test_without_a_schedule_nothing_is_a_beam(self):
        beams, refused = read(COLS + band(), self.MARK)
        self.assertEqual(beams, [])
        self.assertIn("no beam schedule was read", refused[0]["why"])

    def test_a_width_that_disagrees_is_no_beam(self):
        beams, refused = read(COLS + band(width_in=24), self.MARK + table(ROWS))
        self.assertEqual(beams, [])
        self.assertIn("drawn 24 in wide and the beam schedule says 30 in", refused[0]["why"])

    def test_a_mark_the_schedule_gives_two_widths_is_no_beam(self):
        beams, refused = read(COLS + band(), self.MARK + table(ROWS + [("5BM-2", '24"', '24"')]))
        self.assertEqual(beams, [])
        self.assertEqual([r["mark"] for r in refused], ["5BM-2"])
        self.assertNotIn("None", refused[0]["why"])

    def test_a_band_without_a_mark_is_no_beam(self):
        self.assertEqual(read(COLS + band(), table(ROWS)), ([], []))

    def test_an_end_that_nothing_proves_is_no_beam(self):
        beams, refused = read(solid(480, 495, 500, 535) + band(x1=800, x1b=880), self.MARK + table(ROWS))
        self.assertEqual(beams, [])
        self.assertIn("could not be told", refused[0]["why"])

    def test_two_lines_that_stop_together_end_it(self):
        beams, _r = read(solid(480, 495, 500, 535) + band(), self.MARK + table(ROWS))
        self.assertEqual([b["attrs"]["ends"] for b in beams], [["column", "line"]])

    def test_a_beam_drawn_with_whole_lines_is_told_as_not_read(self):
        w = 15 * PPI
        d = COLS + [_d([("l", (500, 515 + s * w), (800, 515 + s * w))]) for s in (-1, 1)]
        beams, refused = read(d, self.MARK + table(ROWS))
        self.assertEqual(beams, [])
        self.assertIn("no two broken lines", refused[0]["why"])

    def test_a_sheet_with_no_scale_measures_nothing(self):
        beams, refused = read(COLS + band(), self.MARK + table(ROWS), scale=False)
        self.assertEqual(beams, [])
        self.assertIn("no single scale", refused[0]["why"])

    def test_the_schedule_of_another_sheet_of_the_set(self):
        other = Page([], table(ROWS))
        opened = []

        def open_page(p):
            opened.append(p)
            return other
        pages = [{"sheet_number": "S-400", "sheet_title": "SCHEDULES"}, {"sheet_number": "S-105", "sheet_title": "5TH FLOOR FRAMING PLAN"}]
        rows = SB.of_pages(pages, open_page)
        got = SC.read_concrete(Page(COLS + band(), self.MARK), of_set=rows)
        self.assertEqual([e["tag"] for e in got["elements"] if e["element"] == "beam"], ["5BM-2"])
        SC.read_concrete(Page(COLS + band(), table(ROWS) + self.MARK), of_set=rows)
        self.assertEqual(len(opened), 1)

    def test_a_beam_that_was_read_is_never_said_to_be_unread_as_well(self):
        lone = [word("SW-1", 900, 700), word("SW-2", 1000, 900)]
        got = SC.read_concrete(Page(COLS + band(), self.MARK + table(ROWS) + lone))
        self.assertEqual([m["mark"] for m in got["untied_marks"] if "BM" in m["mark"]], [])

    def test_what_was_not_read_is_said_on_the_floor(self):
        self.assertEqual(SB.lines([{"mark": "5BM-2", "why": "x"}, {"mark": "5BM-2", "why": "x"}], "S-105"), ["S-105: beam 5BM-2 is not checked: x"])


# ── which pipes can stand in it ─────────────────────────────────────────────

REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100, "corners_arch": 1000, "corners_other": 1000,
       "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5, "wall_share_best": 0.5, "wall_share_second": 0.1, "wall_check": True, "independently_confirmed": True}
WORDS = {"3": "THIRD", "4": "FOURTH", "5": "FIFTH"}


def sheets(floors):
    out = []
    for f in floors:
        out += [{"page_id": "a" + f, "sheet_number": "A-10" + f, "sheet_title": f"{WORDS[f]} FLOOR PLAN"},
                {"page_id": "s" + f, "sheet_number": "S-10" + f, "sheet_title": f"{WORDS[f]} FLOOR FRAMING PLAN"},
                {"page_id": "p" + f, "sheet_number": "P-10" + f, "sheet_title": f"{WORDS[f]} FLOOR PLUMBING PLAN"}]
    return out


def box(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def a_of(f):
    return {"page_id": "a" + f, "sheet_number": "A-10" + f, "sheet_title": f"{WORDS[f]} FLOOR PLAN"}


def member(f, element, poly, tag=None):
    return {"record_type": "structure", "track": "t", "element": element, "tag": tag, "polygon_a": poly, "attrs": {"material": "concrete", "drawn_as": "at_level"},
            "level": "FLOOR_" + f, "a_sheet": a_of(f), "s_sheet": {"page_id": "s" + f, "sheet_number": "S-10" + f}, "registration": dict(REG)}


def frame(f, dx=0.0, beam=True):
    """Eight columns that stand nowhere in a regular row, and a beam; the plan of this floor lies `dx` to the right on its sheet."""
    out = [member(f, "column", box(x + dx, y, 20, 27)) for x, y in ((100, 100), (330, 110), (610, 95), (905, 130), (120, 420), (370, 450), (640, 405), (930, 440))]
    return out + ([member(f, "beam", box(400 + dx, 250, 180, 34), "9BM-1")] if beam else [])


def pipe(f, x, y=267.0, note=None, tag="ST-7"):
    return {"record_type": "stack", "track": "t", "tag_id": tag, "plumbing_page_id": "p" + f, "plumbing_sheet": "P-10" + f, "a_sheet": a_of(f), "level": "FLOOR_" + f,
            "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 3.0}, "pipe_systems": ["storm"], "registration": dict(REG), "note_lines": [note] if note else []}


def check(rows, pipes, floors=("3", "4"), sleeves=()):
    got = C.check_gated(rows, pipes, sheets(floors), sleeves=list(sleeves), scales={"a" + f: 1.125 for f in floors})
    of = lambda k: [i for i in got[k] if (i.get("frame") or {}).get("element") == "beam"]      # noqa: E731
    return of("flags"), of("within_tolerance"), got


class TheSlab(unittest.TestCase):
    BOTH = staticmethod(lambda dx=0.0: frame("3") + frame("4", dx))

    def test_down_and_up_and_down_are_held_against_the_same_floor(self):
        for note in ('6" DN', '6" UP&DN', '6" UP & DN'):
            flags, site, _g = check(self.BOTH(), [pipe("3", 490, note=note)])
            self.assertEqual([(f["floor"], f["kind"]) for f in flags], [("3", "vertical_through_beam")], note)
            self.assertEqual(site, [])

    def test_up_is_held_against_the_floor_above_and_not_its_own(self):
        flags, site, _g = check(self.BOTH(), [pipe("3", 490, note='4" UP')])
        self.assertEqual([f["floor"] for f in flags], ["4"])
        self.assertEqual(site, [])

    def test_up_where_the_floor_above_has_no_beam_there_is_nothing(self):
        flags, site, _g = check(frame("3") + frame("4", beam=False), [pipe("3", 490, note='4" UP')])
        self.assertEqual((flags, site), ([], []))

    def test_the_two_plans_are_laid_on_one_another_first(self):
        flags, _s, _g = check(self.BOTH(250.0), [pipe("3", 490, note='4" UP')])
        self.assertEqual([round(e["x"]) for f in flags for e in f["entries"]], [740])
        self.assertEqual(check(self.BOTH(250.0), [pipe("3", 740, note='4" UP')])[:2], ([], []))

    def test_an_unread_note_is_a_place_to_look_at_with_the_reason(self):
        for note in (None, "SEE DETAIL"):
            flags, site, _g = check(self.BOTH(), [pipe("3", 490, note=note)])
            self.assertEqual(flags, [], note)
            self.assertEqual([s["floor"] for s in site], ["3"])
            self.assertIn("was not read", site[0]["entries"][0]["site_why"])

    def test_no_framing_plan_above_is_a_place_to_look_at_with_the_reason(self):
        flags, site, _g = check(frame("3"), [pipe("3", 490, note='4" UP')], floors=("3",))
        self.assertEqual(flags, [])
        self.assertIn("no plan of a floor above", site[0]["entries"][0]["site_why"])
        flags, site, _g = check(frame("3") + frame("5"), [pipe("3", 490, note='4" UP')], floors=("3", "5"))
        self.assertEqual(flags, [])
        self.assertIn("no plan of floor 4", site[0]["entries"][0]["site_why"])

    def test_one_pipe_drawn_on_both_floors_is_one(self):
        flags, _s, _g = check(self.BOTH(), [pipe("3", 490, note='6" UP'), pipe("4", 490.5, note='6" DN')])
        self.assertEqual([(f["floor"], len(f["entries"])) for f in flags], [("4", 1)])

    def test_the_floor_below_can_speak_for_a_note_that_was_not_read(self):
        flags, site, _g = check(self.BOTH(), [pipe("3", 490, note='6" UP'), pipe("4", 490.5)])
        self.assertEqual([(f["floor"], len(f["entries"])) for f in flags], [("4", 1)])
        self.assertEqual(site, [])

    def test_floors_whose_columns_change_are_still_laid_on_one_another(self):
        import random
        at = [(1100 * r.random(), 100 + 700 * r.random()) for r in [random.Random(7)] for _k in range(45)]
        low = [member("3", "column", box(x, y, 20, 27)) for x, y in at[:30]] + [member("3", "beam", box(400, 850, 180, 34))]
        high = [member("4", "column", box(x + 60, y, 20, 27)) for x, y in at[15:30]] + [member("4", "column", box(x, y, 20, 27)) for x, y in at[30:]]
        flags, site, _g = check(low + high + [member("4", "beam", box(460, 850, 180, 34))], [pipe("3", 490, y=867, note='4" UP')])
        self.assertEqual([(f["floor"], round(f["entries"][0]["x"])) for f in flags], [("4", 550)])
        self.assertEqual(site, [])

    def test_floors_that_share_too_few_columns_are_not_laid_on_one_another(self):
        other = [member("4", "column", box(61 * k % 1000 + 7, 900 + 37 * k % 300, 14, 31)) for k in range(12)] + [member("4", "beam", box(400, 250, 180, 34))]
        flags, site, _g = check(frame("3") + other, [pipe("3", 490, note='4" UP')])
        self.assertEqual(flags, [])
        self.assertIn("could not be laid on one another", site[0]["entries"][0]["site_why"])

    def test_a_sideways_pipe_passes_no_slab_and_the_floor_says_so(self):
        run_ = {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "a_sheet": a_of("3"), "level": "FLOOR_3",
                "segments": [[450, 200, 450, 330, None]], "segments_p": [], "systems": {}, "registration": dict(REG)}
        flags, site, got = check(self.BOTH(), [run_])
        self.assertEqual((flags, site), ([], []))
        self.assertIn("sideways pipes of P-103 are drawn across beams", " ".join(t for c in got["coverage"] for t in c["not_checked"]))

    def test_an_upright_pipe_without_a_tag_in_a_beam_is_a_place_to_look_at(self):
        import math
        q = [(490 + 3 * math.cos(math.pi * k / 8), 267 + 3 * math.sin(math.pi * k / 8)) for k in range(17)]
        row = {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "a_sheet": a_of("3"), "level": "FLOOR_3",
               "segments": [[*a, *b, None] for a, b in zip(q, q[1:])], "segments_p": [], "systems": {}, "registration": dict(REG)}
        self.assertEqual([p[0] for p in C._pieces(row)], ["upright"])
        flags, site, _g = check(self.BOTH(), [row])
        self.assertEqual((flags, len(site)), ([], 1))
        self.assertIn("UP or DN was not read", site[0]["entries"][0]["site_why"])

    def test_a_place_with_a_reason_claims_no_number_for_it(self):
        from lib.plan_clash_concrete import site_sentence
        why, near = {"what": "riser", "centre_depth_in": 7.0, "site_why": "The note was not read."}, {"what": "riser", "centre_depth_in": 0.5}
        self.assertEqual(site_sentence([{"entries": [why], "residual_in": 2.0}]), "The note was not read. Measure before drilling or pouring.")
        both = site_sentence([{"entries": [why, near], "residual_in": 2.0}])
        self.assertTrue(both.startswith("The note was not read. Drawn with the middle") and "0.5 in" in both and "7.0" not in both, both)

    def test_a_hole_in_a_beam_needs_no_note(self):
        hole = {"record_type": "sleeve", "track": "t", "floor": "3", "kind": "round", "system": "sanitary", "printed_text": "4", "printed_size_in": 4, "a_sheet": a_of("3"),
                "sheet": {"page_id": "sl3", "sheet_number": None}, "registration": dict(REG), "footprint_arch": {"type": "circle", "x": 490, "y": 267, "r": 2.25, "size_confirmed": True}}
        flags, _s, _g = check(self.BOTH(), [], sleeves=[hole])
        self.assertEqual([f["source"] for f in flags], ["sleeve"])

    def test_a_column_is_held_to_every_pipe_as_before(self):
        _f, _s, got = check(self.BOTH(), [pipe("3", 110, y=113, note='4" UP')])
        self.assertEqual([(f["floor"], f["frame"]["element"]) for f in got["flags"]], [("3", "column")])


if __name__ == "__main__":
    unittest.main()
