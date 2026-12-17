"""lib.plan_stairs and the stair proof in lib.plan_model3d: stairs READ from the drawing, drawn only when proven.

Held here:
  - the flight detector: a true stair is a flight; parallel hatching, joists, tiles, a wrong spacing and a run
    of two lines are not;
  - a stair needs a printed label beside its flight (a pattern with no label is no stair), and every refusal
    says its reason;
  - the cross-floor proof: proven only where both floors show the stair, their outlines coincide (half of the
    smaller), and printed ids agree; one floor only / another id / a shifted outline are refusals;
  - the model's geometry: the shaft's footprint IS the read outline, tread lines are drawn only as read, a
    label-only stair keeps the thin marker, and a size that rests on an unverified scale is not placed;
  - the kill switch.
Synthetic rows only: no PDF, no database.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from lib import plan_model3d as M  # noqa: E402
from lib import plan_stairs as S  # noqa: E402
import tests.test_plan_model3d as T  # noqa: E402

PPI = 1.5          # 1/4" = 1'-0": 18 pt a foot
TREAD = 15.0       # 10 in at 1.5 pt/in
WIDTH = 54.0       # 36 in


def flight_segs(x0=100.0, y0=100.0, n=13, spacing=TREAD, width=WIDTH, vertical=False):
    """n tread lines `spacing` pt apart and `width` pt long, as (x0, y0, x1, y1)."""
    out = []
    for i in range(n):
        c = i * spacing
        out.append((y0 + c, x0, y0 + c, x0 + width) if vertical else (x0, y0 + c, x0 + width, y0 + c))
    return out


def word(text, x, y, w=14.0, h=8.0, d="ltr"):
    """A word box (text, x0, top, x1, bottom, direction) centred at (x, y)."""
    return (text, x - w / 2, y - h / 2, x + w / 2, y + h / 2, d)


# ══════════════════════════════════════════════════════════════════════════
# the flight detector
# ══════════════════════════════════════════════════════════════════════════

class Flights(unittest.TestCase):
    def test_a_true_stair_is_one_flight_with_its_lines_counted(self):
        (f,) = S.find_flights(flight_segs(), PPI)
        self.assertEqual(f["n"], 13)
        self.assertEqual(f["axis"], "h")
        self.assertAlmostEqual(f["spacing_in"], 10.0, places=1)
        self.assertAlmostEqual(f["len_in"], 36.0, places=1)
        self.assertEqual(tuple(round(v) for v in f["rect"]), (100, 100, 154, 280))

    def test_tread_lines_that_run_the_other_way_are_read_too(self):
        (f,) = S.find_flights(flight_segs(vertical=True), PPI)
        self.assertEqual((f["axis"], f["n"]), ("v", 13))

    def test_a_box_edge_drawn_twice_is_one_line(self):
        segs = flight_segs() + flight_segs()
        (f,) = S.find_flights(segs, PPI)
        self.assertEqual(f["n"], 13)

    def test_parallel_hatching_at_an_angle_is_no_flight(self):
        segs = [(100 + 6 * i, 100, 140 + 6 * i, 140) for i in range(20)]     # 45 degree hatch, evenly spaced
        self.assertEqual(S.find_flights(segs, PPI), [])

    def test_fine_hatching_too_close_to_be_treads_is_no_flight(self):
        self.assertEqual(S.find_flights(flight_segs(n=30, spacing=4.5), PPI), [])     # 3 in apart

    def test_joists_sixteen_inches_apart_are_no_flight(self):
        self.assertEqual(S.find_flights(flight_segs(n=15, spacing=24.0, width=300.0), PPI), [])   # 16 in apart

    def test_a_wrong_spacing_is_no_flight_even_with_many_lines(self):
        self.assertEqual(S.find_flights(flight_segs(n=12, spacing=30.0), PPI), [])        # 20 in apart

    def test_unevenly_spaced_lines_are_no_flight(self):
        gaps = [15, 22, 15, 9, 22, 15, 9, 22]
        ys, c = [], 100.0
        for g in gaps:
            ys.append(c)
            c += g
        segs = [(100.0, y, 154.0, y) for y in ys]
        self.assertEqual(S.find_flights(segs, PPI), [])

    def test_two_lines_are_not_a_flight(self):
        self.assertEqual(S.find_flights(flight_segs(n=2), PPI), [])

    def test_lines_too_short_to_be_a_stair_width_are_no_flight(self):
        self.assertEqual(S.find_flights(flight_segs(width=30.0), PPI), [])               # 20 in long

    def test_lines_of_different_lengths_are_no_flight(self):
        segs = [(100.0, 100.0 + 15 * i, 100.0 + 54 + (30 if i % 2 else 0), 100.0 + 15 * i) for i in range(10)]
        self.assertEqual(S.find_flights(segs, PPI), [])

    def test_a_break_line_between_two_runs_leaves_one_flight(self):
        segs = flight_segs(n=5) + flight_segs(y0=100 + 4 * TREAD + 4 * TREAD, n=6)       # a gap of four treads
        (f,) = S.find_flights(segs, PPI)
        self.assertEqual(f["n"], 11)

    def test_a_floor_pattern_layer_is_never_read_as_treads(self):
        lays = ["A-FLOOR-TILE-PATTERN"] * 13
        self.assertEqual(S.find_flights(flight_segs(), PPI, lays), [])

    def test_the_bounds_come_from_the_code_the_module_cites(self):
        lo, hi = S.TREAD_GOING_IN
        self.assertLessEqual(lo, 10.0)      # 588 draws its core stair at 10.0 in
        self.assertGreaterEqual(hi, 11.0)   # BC 1011.5.2: treads at least 11 in
        self.assertEqual(S.MIN_LINES, 3)
        self.assertEqual(S.EVEN_TOL, 0.10)
        text = open(S.__file__, encoding="utf8").read()
        self.assertIn("1011", text)


# ══════════════════════════════════════════════════════════════════════════
# a stair needs its label
# ══════════════════════════════════════════════════════════════════════════

class Labels(unittest.TestCase):
    def test_an_up_label_with_its_riser_count_is_a_direction(self):
        got = S.read_labels([word("UP", 120, 90), word("16", 134, 90)])
        (d,) = got["directions"]
        self.assertEqual((d["text"], d["direction"], d["risers"]), ("UP", "up", 16))

    def test_up_among_other_words_is_prose_not_a_label(self):
        self.assertEqual(S.read_labels([word("MAKE", 80, 90), word("UP", 100, 90), word("AIR", 118, 90)])["directions"], [])

    def test_stair_with_an_id_is_a_name_and_exit_stair_is_one(self):
        got = S.read_labels([word("STAIR", 100, 50, 28), word("2", 124, 50, 8), word("EXIT", 300, 80, 20),
                             word("STAIR", 326, 80, 28), word("A", 348, 80, 8)])
        self.assertEqual(sorted((n["id"], n["exit"]) for n in got["names"]), [("2", False), ("A", True)])

    def test_a_sentence_that_starts_with_stair_is_not_a_name(self):
        got = S.read_labels([word("STAIR", 100, 50, 28), word("AREAS:", 130, 50, 34), word("71", 160, 50)])
        self.assertEqual(got["names"], [])

    def test_a_label_names_its_nearest_flight_only(self):
        words = [word("UP", 127, 90), word("16", 141, 90)]
        got = S.read_stairs(flight_segs(), words, PPI)
        self.assertEqual(len(got["stairs"]), 1)
        self.assertEqual(got["stairs"][0]["directions"][0]["risers"], 16)

    def test_a_flight_with_no_label_is_a_pattern_and_never_a_stair(self):
        got = S.read_stairs(flight_segs(), [], PPI)
        self.assertEqual((got["stairs"], got["patterns"]), ([], 1))

    def test_a_label_far_from_every_flight_proves_nothing(self):
        words = [word("UP", 127, 90 + 20 * 18), word("16", 141, 90 + 20 * 18)]       # twenty feet away
        got = S.read_stairs(flight_segs(), words, PPI)
        self.assertEqual(got["stairs"], [])
        self.assertEqual(got["patterns"], 1)
        (r,) = got["refused"]
        self.assertIn("no drawn flight", r["why"])

    def test_an_up_label_with_no_flight_is_refused_with_its_reason(self):
        got = S.read_stairs([], [word("UP", 120, 90), word("16", 134, 90)], PPI)
        self.assertEqual(got["stairs"], [])
        self.assertIn("nothing proves a stair here", got["refused"][0]["why"])

    def test_a_printed_name_with_no_flight_is_a_label_only_stair(self):
        got = S.read_stairs([], [word("STAIR", 100, 50, 28), word("1", 124, 50, 8)], PPI)
        (s,) = got["stairs"]
        self.assertTrue(s["label_only"])
        self.assertEqual(s["names"][0]["id"], "1")

    def test_a_wall_type_tag_beside_the_name_is_not_the_stairs_id(self):
        # found on a real set: the diamond tag "P1B" sat on the line of "STAIRS"
        got = S.read_stairs([], [word("STAIRS", 100, 50, 35), word("P1B", 138, 50, 18)], PPI)
        (s,) = got["stairs"]
        self.assertIsNone(s["names"][0]["id"])
        got = S.read_stairs([], [word("STAIR", 100, 50, 28), word("B1", 130, 50, 12)], PPI)
        self.assertEqual(got["stairs"][0]["names"][0]["id"], "B1")

    def test_two_names_and_no_flight_make_two_label_only_stairs_not_a_crash(self):
        # found on a real set: the second name met the first one's flight-less entry
        words = [word("STAIR", 100, 50, 28), word("1", 124, 50, 8), word("STAIR", 400, 50, 28), word("2", 424, 50, 8)]
        got = S.read_stairs([], words, PPI)
        self.assertEqual(sorted(s["names"][0]["id"] for s in got["stairs"]), ["1", "2"])

    def test_two_flights_side_by_side_are_two_stairs(self):
        segs = flight_segs(x0=100) + flight_segs(x0=163)           # a scissor pair, 9 pt apart
        words = [word("UP", 127, 90), word("UP", 190, 90)]
        got = S.read_stairs(segs, words, PPI)
        self.assertEqual(len(got["stairs"]), 2)

    def test_the_same_treads_drawn_twice_are_one_flight_not_extra_treads(self):
        # found on a real set: a second layer of 6 lines lay over the first 6 treads of a 15-line flight
        main = flight_segs(x0=100, y0=100, n=15)
        again = flight_segs(x0=100, y0=100, n=6, width=WIDTH - 6)         # a second layer: the same treads, a little shorter
        got = S.read_stairs(main + again, [word("UP", 127, 90)], PPI)
        (s,) = got["stairs"]
        self.assertEqual([f["n"] for f in s["flights"]], [15])

    def test_lines_lying_inside_a_flights_own_outline_are_not_a_turn_of_it(self):
        # found on a real set: a break symbol of four short lines across the flight was grouped with it as a "turn"
        main = flight_segs(x0=100, y0=100, n=15)                           # lines along x, y 100..310
        inside = [(105.0 + 15 * i, 150.0, 105.0 + 15 * i, 200.0) for i in range(4)]     # four lines along y, inside it
        got = S.read_stairs(main + inside, [word("UP", 127, 90)], PPI)
        (s,) = got["stairs"]
        self.assertEqual(len(s["flights"]), 1)
        self.assertEqual(s["flights"][0]["n"], 15)

    def test_two_flights_that_turn_into_each_other_are_one_stair(self):
        first = flight_segs(x0=100, y0=100, n=4)                          # lines along x, y 100..145
        second = [(85.0 - 15 * i, 145.0, 85.0 - 15 * i, 199.0) for i in range(4)]   # lines along y, x 40..85
        got = S.read_stairs(first + second, [word("UP", 127, 90)], PPI)
        self.assertEqual(len(got["stairs"]), 1)
        self.assertEqual(len(got["stairs"][0]["flights"]), 2)


class FakePdfium:
    def __init__(self, box):
        self.box = box

    def get_mediabox(self):
        return self.box


class FakePage:
    def __init__(self, box, words, w=2592.0, h=1728.0):
        self._pg = FakePdfium(box)
        self.drawings = []
        self.width, self.height = w, h
        self.directed_word_boxes = words


class Frame(unittest.TestCase):
    """The text layer of a sheet whose media box does not start at (0, 0) is a whole sheet away from its ink."""

    def test_words_are_moved_into_the_inks_frame_when_that_is_proven(self):
        words = [("STAIR", -900.0 + 10 * i, 900.0 + 5 * i, -870.0 + 10 * i, 910.0 + 5 * i, "ltr") for i in range(20)]
        fp = S.framed(FakePage((-1296.0, -864.0, 1296.0, 864.0), words))
        self.assertIsInstance(fp, S._FramedPage)
        self.assertAlmostEqual(fp.directed_word_boxes[0][1], 396.0)
        self.assertAlmostEqual(fp.directed_word_boxes[0][2], 36.0)

    def test_a_normal_sheet_is_left_alone(self):
        words = [("STAIR", 100.0, 100.0, 130.0, 110.0, "ltr")]
        pg = FakePage((0.0, 0.0, 2592.0, 1728.0), words)
        self.assertIs(S.framed(pg), pg)

    def test_an_offset_media_box_with_words_already_inside_the_page_is_not_shifted(self):
        words = [("STAIR", 100.0 + i, 100.0, 130.0 + i, 110.0, "ltr") for i in range(10)]
        pg = FakePage((-1296.0, -864.0, 1296.0, 864.0), words)
        self.assertIs(S.framed(pg), pg)


# ══════════════════════════════════════════════════════════════════════════
# the cross-floor proof and the model
# ══════════════════════════════════════════════════════════════════════════

#: the base plan's frame; FLOOR_2 is offset (18, -9) from it (T.REGS)
OUT1 = (500.0, 500.0, 554.0, 725.0)          # 13 lines, 3 ft wide, 12.5 ft long


def tread_lines(rect, n=13):
    x0, y0, x1, y1 = rect
    step = (y1 - y0) / (n - 1)
    return [[x0, y0 + i * step, x1, y0 + i * step] for i in range(n)]


def stair_row(i, level, rect, *, ident=None, n_lines=13, verified=True, track="filed", offset=True, text=None):
    """A stored `stair` row (status read) on `level`; `rect` in the BASE frame, moved by that floor's offset."""
    pid, sn, title = T.PAGES[level]
    dx, dy = (18.0, -9.0) if (offset and level == "FLOOR_2") else (0.0, 0.0)
    r = (rect[0] + dx, rect[1] + dy, rect[2] + dx, rect[3] + dy)
    poly = [[r[0], r[1]], [r[2], r[1]], [r[2], r[3]], [r[0], r[3]]]
    return {"_id": f"stair{i}{level}", "record_type": "stair", "status": "read", "sheet_number": sn,
            "sheet_title": title, "page_id": pid,
            "payload": {"kind": "stair", "track": track, "floor": level, "stair_id": ident,
                        "id_text": text or (f"STAIR {ident}" if ident else None), "outline": [poly],
                        "bbox": list(r), "treads": tread_lines(r, n_lines) if n_lines else [],
                        "flights": [{"axis": "h", "rect": list(r), "n_lines": n_lines, "spacing_in": 10.0, "len_in": 36.0}],
                        "tread_lines": n_lines, "scale_text": T.SCALE, "scale_verified": verified,
                        "direction": "up", "labels": []}}


def label_only_row(i, level, ident="1"):
    pid, sn, title = T.PAGES[level]
    return {"_id": f"stairlab{i}{level}", "record_type": "stair", "status": "label_only", "sheet_number": sn,
            "sheet_title": title, "page_id": pid,
            "payload": {"kind": "stair", "track": "filed", "floor": level, "stair_id": ident, "id_text": f"STAIR {ident}",
                        "outline": None, "treads": [], "flights": [], "at": [527.0 + (18.0 if level == "FLOOR_2" else 0), 612.0 - (9.0 if level == "FLOOR_2" else 0)]}}


def refused_row(i, level, why):
    pid, sn, title = T.PAGES[level]
    return {"_id": f"stairref{i}{level}", "record_type": "stair", "status": "refused", "sheet_number": sn,
            "sheet_title": title, "page_id": pid,
            "payload": {"kind": "stair_refused", "track": "filed", "floor": level, "why": why}}


def build(*stairs, regs=None):
    W, Sx, K, A = T.rows("filed")
    return M.build_track("filed", wall_rows=W, structure_rows=Sx, stack_rows=K, area_rows=A,
                         level_record=T.LEVELS, registrations=regs if regs is not None else T.REGS,
                         stair_rows=list(stairs))


def shafts(m):
    return [e for e in m["elements"] if e["kind"] == "stair"]


def refusals(m):
    return [r for r in m["refused_detail"] if r["kind"] == "stair"]


class CrossFloorProof(unittest.TestCase):
    def test_the_same_outline_on_two_floors_is_one_proven_stair(self):
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1))
        (e,) = shafts(m)
        self.assertEqual((e["level"], e["level_to"], e["stair_no"]), ("FLOOR_1", "FLOOR_2", 1))
        self.assertEqual(refusals(m), [])

    def test_the_node_says_what_was_read_in_plain_words(self):
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1))
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        self.assertEqual(n["extras"]["read_text"], "outline and 13 tread lines read on A-1; same stair on A-2")
        self.assertIn("overlap", n["extras"]["proven_by"])

    def test_a_stair_on_one_floor_only_is_refused_naming_the_floor(self):
        m = build(stair_row(1, "FLOOR_2", OUT1))
        self.assertEqual(shafts(m), [])
        (r,) = refusals(m)
        self.assertIn("only one floor", r["why"])
        self.assertIn("floor 2", r["why"])

    def test_two_floors_that_print_different_ids_are_refused(self):
        m = build(stair_row(1, "FLOOR_1", OUT1, ident="A"), stair_row(1, "FLOOR_2", OUT1, ident="B"))
        self.assertEqual(shafts(m), [])
        why = " ".join(r["why"] for r in refusals(m))
        self.assertIn("two different stairs", why)
        self.assertIn("STAIR A", why)
        self.assertIn("STAIR B", why)

    def test_the_same_printed_id_on_two_floors_is_said_in_the_proof(self):
        m = build(stair_row(1, "FLOOR_1", OUT1, ident="A"), stair_row(1, "FLOOR_2", OUT1, ident="A"))
        (e,) = shafts(m)
        self.assertIn("both print the id A", e["proven_by"])

    def test_one_floor_printing_an_id_and_the_other_none_is_not_a_clash(self):
        m = build(stair_row(1, "FLOOR_1", OUT1, ident="A"), stair_row(1, "FLOOR_2", OUT1))
        self.assertEqual(len(shafts(m)), 1)

    def test_an_outline_shifted_by_more_than_half_its_width_is_refused(self):
        shifted = (OUT1[0] + 36.0, OUT1[1], OUT1[2] + 36.0, OUT1[3])     # 36 of 54 pt: overlap 33%
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", shifted))
        self.assertEqual(shafts(m), [])
        self.assertTrue(all("overlaps the nearest stair" in r["why"] and "at least 50%" in r["why"] for r in refusals(m)))
        self.assertEqual(len(refusals(m)), 2)

    def test_an_outline_with_no_overlap_at_all_says_the_stair_is_on_one_floor_only(self):
        # the owners' duplex stairs: floor 3 draws them, floor 4's nearest outline is another stair elsewhere
        far = (OUT1[0] + 400.0, OUT1[1], OUT1[2] + 400.0, OUT1[3])
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(2, "FLOOR_2", far))
        self.assertEqual(shafts(m), [])
        why = " ".join(r["why"] for r in refusals(m))
        self.assertIn("only one floor", why)
        self.assertNotIn("overlaps the nearest stair", why)

    def test_an_outline_shifted_by_less_than_half_is_the_same_stair(self):
        shifted = (OUT1[0] + 18.0, OUT1[1], OUT1[2] + 18.0, OUT1[3])     # overlap 67%
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", shifted))
        self.assertEqual(len(shafts(m)), 1)

    def test_a_floor_that_shows_only_part_of_a_flight_is_still_that_stair(self):
        # the first floor's plan cuts the flight short: 9 of its 13 lines; its centroid is feet from the other's
        part = (OUT1[0], OUT1[1], OUT1[2], OUT1[1] + 8 * 18.75)
        m = build(stair_row(1, "FLOOR_1", part, n_lines=9), stair_row(1, "FLOOR_2", OUT1))
        (e,) = shafts(m)
        self.assertIn("100%", e["proven_by"])

    def test_a_scissor_stair_is_two_proven_stairs_not_one(self):
        left = (400.0, 500.0, 454.0, 725.0)
        rows = [stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1),
                stair_row(2, "FLOOR_1", left), stair_row(2, "FLOOR_2", left)]
        m = build(*rows)
        self.assertEqual(sorted(e["stair_no"] for e in shafts(m)), [1, 2])

    def test_a_stair_that_runs_up_two_floors_is_one_numbered_stair(self):
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1), stair_row(1, "FLOOR_3", OUT1))
        es = shafts(m)
        self.assertEqual({e["stair_no"] for e in es}, {1})
        self.assertEqual(sorted((e["level"], e["level_to"]) for e in es), [("FLOOR_1", "FLOOR_2"), ("FLOOR_2", "FLOOR_3")])
        self.assertEqual({e["run_from"] for e in es}, {"FLOOR_1"})
        self.assertEqual({e["run_to"] for e in es}, {"FLOOR_3"})
        self.assertEqual({tuple(e["run_sheets"]) for e in es}, {("A-1", "A-2", "A-3")})

    def test_two_read_stairs_that_both_agree_with_one_above_are_not_picked_between(self):
        near = (OUT1[0] + 10.0, OUT1[1], OUT1[2] + 10.0, OUT1[3])
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(2, "FLOOR_1", near), stair_row(1, "FLOOR_2", OUT1))
        self.assertEqual(shafts(m), [])
        self.assertTrue(any("does not say which" in r["why"] for r in refusals(m)))

    def test_a_label_only_stair_is_proven_by_position_as_before(self):
        m = build(label_only_row(1, "FLOOR_1"), label_only_row(1, "FLOOR_2"))
        (e,) = shafts(m)
        self.assertFalse(e["outline_read"])
        self.assertIn("same registered position", e["proven_by"])

    def test_a_printed_name_inside_the_other_floors_read_outline_is_the_same_stair(self):
        m = build(stair_row(1, "FLOOR_1", OUT1), label_only_row(1, "FLOOR_2"))
        self.assertEqual(len(shafts(m)), 1)

    def test_the_stair_rows_the_reader_refused_are_refused_in_the_model_with_its_reason(self):
        m = build(refused_row(1, "FLOOR_1", "the UP label has no drawn flight within 6 ft: nothing proves a stair here"))
        (r,) = refusals(m)
        self.assertIn("nothing proves a stair here", r["why"])

    def test_a_size_resting_on_an_unverified_scale_is_not_placed(self):
        m = build(stair_row(1, "FLOOR_1", OUT1, verified=False), stair_row(1, "FLOOR_2", OUT1, verified=False))
        self.assertEqual(shafts(m), [])
        self.assertTrue(all("printed scale note alone" in r["why"] for r in refusals(m)))

    def test_a_stair_on_a_sheet_that_does_not_register_is_never_placed_approximately(self):
        regs = [T.reg("FLOOR_1", base=True), T.reg("FLOOR_2", usable=False, refused="no peak"), T.reg("FLOOR_3")]
        m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1), regs=regs)
        self.assertEqual(shafts(m), [])

    def test_the_overlap_test_is_the_one_documented(self):
        a = [(0, 0, 10, 10)]
        self.assertAlmostEqual(M.outline_overlap(a, [(5, 0, 15, 10)]), 0.5)
        self.assertAlmostEqual(M.outline_overlap(a, [(2, 2, 4, 4)]), 1.0)       # the smaller lies inside
        self.assertAlmostEqual(M.outline_overlap(a, [(20, 0, 30, 10)]), 0.0)
        self.assertEqual(M.STAIR_OVERLAP_MIN, 0.5)


class ModelGeometry(unittest.TestCase):
    def setUp(self):
        self.m = build(stair_row(1, "FLOOR_1", OUT1), stair_row(1, "FLOOR_2", OUT1))
        self.js, _b = M.read_glb(self.m["glb"])
        self.ox, self.oy, self.ppf = self.m["origin_pt"]["x"], self.m["origin_pt"]["y"], self.m["origin_pt"]["pt_per_ft"]

    def nodes(self, kind):
        return [n for n in M.element_nodes(self.js) if n["extras"]["kind"] == kind]

    def test_the_shafts_footprint_is_the_read_outline(self):
        (n,) = self.nodes("stair")
        lo, hi = M.node_bounds(self.js, n)
        self.assertAlmostEqual(float(lo[0]), (OUT1[0] - self.ox) / self.ppf, places=3)
        self.assertAlmostEqual(float(hi[0]), (OUT1[2] - self.ox) / self.ppf, places=3)
        self.assertAlmostEqual(float(lo[2]), (OUT1[1] - self.oy) / self.ppf, places=3)
        self.assertAlmostEqual(float(hi[2]), (OUT1[3] - self.oy) / self.ppf, places=3)
        self.assertAlmostEqual(float(hi[0] - lo[0]), 3.0, places=3)            # 54 pt at 18 pt/ft
        self.assertAlmostEqual(float(hi[2] - lo[2]), 12.5, places=3)

    def test_the_shaft_runs_floor_to_floor_and_is_translucent(self):
        (n,) = self.nodes("stair")
        lo, hi = M.node_bounds(self.js, n)
        lv = self.m["levels"]
        self.assertAlmostEqual(float(lo[1]), lv["FLOOR_1"]["bottom"], places=3)
        self.assertAlmostEqual(float(hi[1]), lv["FLOOR_2"]["bottom"], places=3)
        self.assertLess(M.COLOURS["stair"][3], 0.6)

    def test_tread_lines_are_drawn_as_read_one_strip_each_at_the_lower_floor(self):
        (n,) = self.nodes("stair treads")
        self.assertEqual(n["extras"]["tread_lines"], 13)
        lo, hi = M.node_bounds(self.js, n)
        self.assertLess(float(hi[1]) - self.m["levels"]["FLOOR_1"]["bottom"], 0.2)
        # 13 thin strips of 6 faces: 13 boxes' vertices and no more
        acc = self.js["accessors"][self.js["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
        self.assertEqual(acc["count"], 13 * 24)
        self.assertEqual(self.m["stairs"]["tread_nodes"], 1)

    def test_no_treads_are_drawn_where_none_were_read(self):
        m = build(stair_row(1, "FLOOR_1", OUT1, n_lines=0), stair_row(1, "FLOOR_2", OUT1, n_lines=0))
        js, _b = M.read_glb(m["glb"])
        self.assertEqual([n for n in M.element_nodes(js) if n["extras"]["kind"] == "stair treads"], [])
        self.assertEqual(len([n for n in M.element_nodes(js) if n["extras"]["kind"] == "stair"]), 1)

    def test_no_riser_landing_or_step_is_drawn_and_the_node_says_so(self):
        (n,) = self.nodes("stair")
        self.assertIn("no risers, landings or steps", n["extras"]["height_status"])
        self.assertIn("not the enclosure", n["extras"]["footprint_basis"])
        lo, hi = M.node_bounds(self.js, n)
        # a prism over the outline: a rectangle's two caps and four sides, nothing else
        acc = self.js["accessors"][self.js["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
        self.assertEqual(acc["count"], 2 * 4 * 2 + 4 * 4)      # two caps seen from both sides, four sides

    def test_a_label_only_stair_keeps_the_thin_marker_and_its_honest_text(self):
        m = build(label_only_row(1, "FLOOR_1"), label_only_row(1, "FLOOR_2"))
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        self.assertIn("size is not read", n["extras"]["footprint_basis"])
        self.assertEqual([x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair treads"], [])
        lo, hi = M.node_bounds(js, n)
        self.assertAlmostEqual(float(hi[0] - lo[0]), 2 * M.STAIR_DISC_R_FT, places=2)

    def test_the_counts_say_one_stair_however_many_nodes_draw_it(self):
        self.assertEqual(self.m["counts"]["stair"], 1)
        self.assertEqual(self.m["counts"]["stair treads"], 1)
        self.assertEqual(self.m["rows"]["stairs"], {"rows": 2, "drawn": 2, "refused": 0})
        self.assertEqual(len(self.m["elements"]), sum(c["drawn"] for k, c in self.m["rows"].items() if k != "stairs")
                         + self.m["stairs"]["shafts"] + self.m["stairs"]["tread_nodes"])

    def test_a_project_with_no_stair_rows_says_nothing_new(self):
        m = build()
        self.assertNotIn("stairs", m["rows"])
        self.assertNotIn("stair", m["counts"])


class KillSwitch(unittest.TestCase):
    def test_on_by_default_and_off_by_the_variable(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STAIRS_ENABLED", None)
            self.assertTrue(S.enabled())
        for off in ("0", "false", "No", "OFF"):
            with patch.dict(os.environ, {"STAIRS_ENABLED": off}):
                self.assertFalse(S.enabled(), off)
        with patch.dict(os.environ, {"STAIRS_ENABLED": "1"}):
            self.assertTrue(S.enabled())

    def test_the_glyph_pass_reads_no_stair_when_it_is_off(self):
        import inspect
        from lib import plan_glyph_pass as GP
        src = inspect.getsource(GP.run_pass)
        self.assertIn("plan_stairs.enabled()", src)
        self.assertIn('"stairs": stairs', src)


class Rows(unittest.TestCase):
    PAGE = {"project_id": "p", "company_id": "c", "file_id": "f", "file_hash": "h", "file_name": "AR.pdf",
            "page_id": "pg1", "page_number": 12, "sheet_number": "A-101", "sheet_title": "SECOND FLOOR PLAN",
            "discipline": "AR"}

    def result(self):
        segs = flight_segs()
        words = [word("UP", 127, 90), word("16", 141, 90)]
        got = S.read_stairs(segs, words, PPI)
        for s in got["stairs"]:
            s.update(viewport="SECOND FLOOR PLAN", scale_text='1/4" = 1\'-0"', ppi=PPI, scale_verified=True, scale_basis="verified")
        return {"refusal": None, "stairs": got["stairs"], "refused": got["refused"], "patterns": got["patterns"]}

    def test_a_row_cites_its_page_and_says_what_was_read(self):
        (r,) = S.stair_rows(self.result(), self.PAGE, track="filed")
        self.assertEqual((r["record_type"], r["status"], r["sheet_number"], r["page_id"]), ("stair", "read", "A-101", "pg1"))
        p = r["payload"]
        self.assertEqual((p["kind"], p["track"], p["floor"], p["tread_lines"]), ("stair", "filed", "FLOOR_2", 13))
        self.assertEqual(len(p["outline"]), 1)
        self.assertTrue(any("13 tread lines" in e for e in p["evidence"]))
        self.assertTrue(p["scale_verified"])

    def test_a_refused_label_is_a_row_with_its_reason(self):
        res = {"refusal": None, "stairs": [], "patterns": 0, "refused": S.read_stairs([], [word("DN", 120, 90)], PPI)["refused"]}
        (r,) = S.stair_rows(res, self.PAGE, track="filed")
        self.assertEqual((r["status"], r["payload"]["kind"]), ("refused", "stair_refused"))
        self.assertIn("nothing proves a stair here", r["payload"]["why"])


# ══════════════════════════════════════════════════════════════════════════
# the printed width (Baily AR p15, 3/16" scale: lines measure 32.5 in, the plan prints 3'-0")
# ══════════════════════════════════════════════════════════════════════════

class PrintedWidth(unittest.TestCase):
    P = 1.125                       # 3/16" = 1'-0": 13.5 pt a foot
    SPACING = 10.7                  # 9.51 in
    SHORT = 36.6                    # a tread LINE that stops 1.75 in short of each wall: 32.5 in

    def read(self, dims=(), width_pt=None, label_x=None):
        width_pt = self.SHORT if width_pt is None else width_pt
        segs = flight_segs(x0=700.0, y0=1771.0, n=15, spacing=self.SPACING, width=width_pt, vertical=True)
        # the flight runs along x 1771..1921, its lines 700..700+width_pt along y
        words = [word("UP", 1760, 718, w=14.0, h=10.0)] + list(dims)
        got = S.read_stairs(segs, words, self.P)
        return got

    def dim(self, text, d="ttb"):
        # inside the flight: x within the lines' run, y within their length
        return word(text, 1850, 718, w=13.0, h=19.0, d=d)

    def test_lines_that_stop_short_are_sized_by_the_printed_width(self):
        got = self.read(dims=[self.dim("3'-0\"")])
        (s,) = got["stairs"]
        (f,) = s["flights"]
        self.assertAlmostEqual(f["drawn_len_in"], 32.5, places=1)
        self.assertEqual(f["printed_len_in"], 36.0)
        self.assertAlmostEqual(f["len_in"], 36.0, places=1)
        r = f["rect"]
        self.assertAlmostEqual((r[3] - r[1]) / self.P, 36.0, places=1)
        # symmetric about the lines, which are left as drawn
        self.assertAlmostEqual(r[1] - 700.0, (700.0 + self.SHORT) - r[3], places=1)
        self.assertTrue(any("stop short of the sides" in e for e in S.evidence_of(dict(s, scale_basis="verified"))))

    def test_a_dimension_that_agrees_changes_nothing(self):
        got = self.read(dims=[self.dim("3'-0\"")], width_pt=40.5)
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["len_in"], 36.0, places=1)
        self.assertEqual(f["width_basis"], "drawn, agrees with the printed width")

    def test_a_printed_width_far_from_the_lines_refuses_the_stair(self):
        got = self.read(dims=[self.dim("5'-0\"")])
        self.assertEqual(got["stairs"], [])
        (r,) = got["refused"]
        self.assertEqual(r["kind"], "width")
        self.assertIn("32.5 in", r["why"])
        self.assertIn("60 in", r["why"])

    def test_no_printed_width_keeps_the_drawn_length_said_as_drawn(self):
        got = self.read()
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["len_in"], 32.5, places=1)
        self.assertNotIn("printed_len_in", f)

    def test_text_not_running_along_the_treads_is_not_a_width(self):
        got = self.read(dims=[self.dim("3'-0\"", d="ltr")])      # a landing run, not a tread length
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["len_in"], 32.5, places=1)

    def test_the_row_carries_drawn_and_printed_widths(self):
        got = self.read(dims=[self.dim("3'-0\"")])
        res = {"refusal": None, "stairs": got["stairs"], "refused": got["refused"], "patterns": 0}
        (r,) = S.stair_rows(res, {"sheet_title": "SECOND FLOOR PLAN", "page_id": "pg"}, track="filed")
        fl = r["payload"]["flights"][0]
        self.assertEqual((fl["drawn_len_in"], fl["printed_len_in"], fl["width_basis"]), (32.5, 36.0, "printed"))
        poly = r["payload"]["outline"][0]
        ys = [q[1] for q in poly]
        self.assertAlmostEqual((max(ys) - min(ys)) / self.P, 36.0, places=1)

    def test_a_refused_width_is_a_refused_row_with_the_reason(self):
        got = self.read(dims=[self.dim("5'-0\"")])
        res = {"refusal": None, "stairs": got["stairs"], "refused": got["refused"], "patterns": 0}
        (r,) = S.stair_rows(res, {"sheet_title": "SECOND FLOOR PLAN", "page_id": "pg"}, track="filed")
        self.assertEqual((r["status"], r["payload"]["kind"]), ("refused", "stair_refused"))


# ══════════════════════════════════════════════════════════════════════════
# filled treads, and a tread edge drawn in pieces
# ══════════════════════════════════════════════════════════════════════════

class FilledTreadsAndPieces(unittest.TestCase):
    P = 1.125
    SP = 10.7

    def lines(self, n=15, width_pt=36.6, skip=None, split=None, gap=0.0):
        """Vertical-run flight like Baily p15 (tread lines run along y 700..700+width_pt, x steps by SP).
        `split` is the index of one line drawn as five pieces with `gap` pt between them."""
        out = []
        for i in range(n):
            x = 1771.0 + i * self.SP
            if i == skip:
                continue
            if i == split:
                step = width_pt / 5.0
                for k in range(5):
                    out.append((x, 700.0 + k * step, x, 700.0 + (k + 1) * step - gap))
            else:
                out.append((x, 700.0, x, 700.0 + width_pt))
        return out

    def fills(self, n=15, y0=698.0, y1=738.5):
        return [(1771.0 + i * self.SP, y0, 1771.0 + (i + 1) * self.SP, y1) for i in range(n - 1)]

    def read(self, segs, fills=(), dims=()):
        words = [word("UP", 1760, 718, w=14.0, h=10.0)] + list(dims)
        return S.read_stairs(segs, words, self.P, None, None, fills)

    def test_filled_treads_size_a_flight_that_prints_no_width(self):
        got = self.read(self.lines(), self.fills())
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["drawn_len_in"], 32.5, places=1)
        self.assertAlmostEqual(f["len_in"], 36.0, places=1)
        self.assertEqual(f["width_basis"], "drawn_treads_filled")
        self.assertAlmostEqual(f["rect"][1], 698.0)
        self.assertAlmostEqual(f["rect"][3], 738.5)

    def test_fills_that_disagree_with_the_lines_refuse_the_stair_with_both_numbers(self):
        got = self.read(self.lines(), self.fills(y1=780.0))
        self.assertEqual(got["stairs"], [])
        (r,) = got["refused"]
        self.assertEqual(r["kind"], "width")
        self.assertIn("32.5 in", r["why"])
        self.assertIn("filled treads", r["why"])

    def test_fills_and_a_printed_width_that_disagree_refuse_the_stair(self):
        segs = self.lines(width_pt=38.25)                      # 34 in
        dim = word("3'-1 1/2\"", 1850, 719, w=13.0, h=19.0, d="ttb")
        got = self.read(segs, self.fills(), [dim])
        self.assertEqual(got["stairs"], [])
        self.assertIn("37.5 in", got["refused"][0]["why"])

    def test_fills_and_a_printed_width_that_agree_say_so(self):
        dim = word("3'-0\"", 1850, 719, w=13.0, h=19.0, d="ttb")
        got = self.read(self.lines(), self.fills(), [dim])
        (f,) = got["stairs"][0]["flights"]
        self.assertEqual(f["width_basis"], "printed, agrees with the filled treads")
        self.assertAlmostEqual(f["len_in"], 36.0, places=1)

    def test_a_big_background_fill_is_not_a_tread(self):
        got = self.read(self.lines(), [(0.0, 0.0, 3000.0, 3000.0)])
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["len_in"], 32.5, places=1)
        self.assertEqual(f.get("width_basis"), None)

    def test_a_fill_on_only_a_few_cells_is_not_a_width(self):
        got = self.read(self.lines(), self.fills()[:2])
        (f,) = got["stairs"][0]["flights"]
        self.assertAlmostEqual(f["len_in"], 32.5, places=1)

    def test_page_fills_keeps_small_filled_shapes_only(self):
        ds = [{"filled": True, "rect": (0, 0, 10, 40)},
              {"filled": False, "rect": (0, 0, 10, 40)},
              {"filled": True, "rect": (0, 0, 900, 40)}]
        self.assertEqual(S.page_fills(ds), [(0.0, 0.0, 10.0, 40.0)])

    def test_a_tread_edge_drawn_in_touching_pieces_is_one_line(self):
        got = self.read(self.lines(n=16, split=8))
        (f,) = got["stairs"][0]["flights"]
        self.assertEqual(f["n"], 16)

    def test_pieces_with_a_real_gap_are_not_joined(self):
        got = self.read(self.lines(n=16, split=8, gap=2.0))
        (f,) = got["stairs"][0]["flights"]
        self.assertEqual(f["n"], 15)

    def test_near_equal_lines_chained_together_are_not_one_line(self):
        # twenty short strokes 0.1 pt apart across (a hatch) would chain into one cluster under single-link grouping
        items = [(100.0 + 0.1 * k, 0.0, 20.0, "") for k in range(20)] + [(100.0 + 0.1 * k, 20.0, 40.0, "") for k in range(20)]
        got = S._join_pieces(items, 50.0)
        self.assertTrue(all(it[2] - it[1] <= 40.0 for it in got))

    def test_a_tread_line_is_never_joined_to_a_wall_on_its_row(self):
        items = [(100.0, 0.0, 54.0, ""), (100.0, 54.0, 400.0, "")]      # a full tread line, then a long wall line
        self.assertEqual(len(S._join_pieces(items, 50.0)), 2)

    def test_two_edges_on_different_lines_are_never_joined(self):
        items = [(100.0, 0.0, 20.0, ""), (101.0, 20.0, 40.0, "")]      # 1 pt apart across: two lines
        self.assertEqual(len(S._join_pieces(items, 50.0)), 2)


if __name__ == "__main__":
    unittest.main()
