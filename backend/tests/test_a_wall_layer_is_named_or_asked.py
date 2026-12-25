"""A WALL LAYER IS NAMED, OR A PERSON IS ASKED (2026-12-23, walls on any set; lib.plan_space_layers,
lib.plan_walls.unlisted_layers, lib.plan_layer_questions, lib.plan_takeoff_trades.wall_lines).

  * The closed vocabulary: NCS X-WALL(-minor), and a plain WALL / WALLS / PARTITION / PARTITIONS, after any xref prefix
    (BASE|..., BASE$0$...). Anything else is not a wall layer by its name.
  * A layer named for what it is and not a wall (doors, dimensions, hatch, columns, text) is never asked about.
  * EVERY OTHER layer that draws paired faces on a plan, in a drawing whose scale verified, is listed - ONE question per
    set and layer name ("Are these walls?"), never one per floor.
  * AN OPEN QUESTION NEVER HIDES PROVEN WALLS (2026-12-23, superseding "no wall figure of the floor is stated"): while
    such a layer on a floor is unanswered, the walls on wall layers are stated AT LEAST, with the open layer named
    beside them, and one refusal names the rest. The question decides only the rest.
  * Yes: the layer is read as walls the next time the drawings are read (until then the floor waits, "read again").
    No: never asked again, the floor is free.
  * PROPERTY: on generated sets of random layer names and walls, every stated LF comes from a layer that is a wall layer
    by name or by a person's Yes on this reading; on a floor where an unanswered layer draws walls every stated line is
    "at least" and names that layer, and on no other floor is any.

Every test reaches the new names through `_mod()`, so a tree without them fails by assertion, not at collection.
"""
from __future__ import annotations

import importlib
import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

Q = 1.5                     # 1/4" = 1'-0"
TAGS = "XR FLOOR PLANS|WALL TAGS"


def _mod(name, *attrs):
    try:
        m = importlib.import_module(name)
    except ImportError as e:
        raise AssertionError(f"{name} is not importable: {e}")
    for a in attrs:
        assert hasattr(m, a), f"{name} has no {a}"
    return m


def _takes(fn, *names):
    import inspect
    have = inspect.signature(fn).parameters
    for n in names:
        assert n in have, f"{fn.__module__}.{fn.__name__} takes no {n}"
    return fn


def _seg(x1, y1, x2, y2):
    return ("l", (x1, y1), (x2, y2))


def _draw(layer, *segs):
    xs = [v for s in segs for v in (s[1][0], s[2][0])]
    ys = [v for s in segs for v in (s[1][1], s[2][1])]
    return {"layer": layer, "items": list(segs), "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": None}


def h_wall(layer, y, x0, length_in, t_in):
    x1 = x0 + length_in * Q
    return _draw(layer, _seg(x0, y, x1, y), _seg(x0, y + t_in * Q, x1, y + t_in * Q))


def tag(text, cx, cy, leader_to):
    half = 10.0
    segs = [_seg(cx, cy - half, cx + half, cy), _seg(cx + half, cy, cx, cy + half),
            _seg(cx, cy + half, cx - half, cy), _seg(cx - half, cy, cx, cy - half)]
    lx, ly = leader_to
    start = (cx, cy - half) if ly < cy else (cx, cy + half)
    segs.append(_seg(start[0], start[1], lx, ly))
    return _draw(TAGS, *segs), (text, cx, cy)


class Page:
    def __init__(self, drawings, words=(), width=2000.0, height=1500.0):
        self.drawings, self.words, self.width, self.height = list(drawings), list(words), width, height


class VP:
    def __init__(self, bbox, verified=True, title="SECOND FLOOR PLAN"):
        self.drawing_bbox = self.bbox = bbox
        self.verified = verified
        self.pt_per_in = Q if verified else None
        self.title = title
        self.scale_text = '1/4" = 1\'-0"'
        self.refusal = "" if verified else "only 1 of 4 measured printed dimensions agree with 1/4\" = 1'-0\""


class Sheet:
    def __init__(self, *vps):
        self.viewports = list(vps)

    def at(self, x, y):
        hits = [v for v in self.viewports
                if v.drawing_bbox[0] <= x <= v.drawing_bbox[2] and v.drawing_bbox[1] <= y <= v.drawing_bbox[3]]
        return hits[0] if len(hits) == 1 else None


def read(drawings, words=(), sheet=None, **kw):
    pw = _mod("lib.plan_walls", "floor_walls")
    _takes(pw.floor_walls, *kw)
    return pw.floor_walls(Page(drawings, words), scale_sheet=sheet or Sheet(VP((0, 0, 2000, 1500))),
                          legend_thickest_in=12.0, **kw)


def tagged(layer, y, length_in, t_in, text="P2"):
    d, w = tag(text, 150, y + 60, leader_to=(150, y + t_in * Q))
    return [h_wall(layer, y, 100, length_in, t_in), d], [w]


class TheVocabularyIsClosed(unittest.TestCase):

    def test_these_names_are_wall_layers(self):
        sl = _mod("lib.plan_space_layers", "role_of")
        for n in ("A-WALL", "A-Wall", "XR FLOOR PLANS|A-Wall", "BASE|A-WALL-FULL", "BASE$0$PARTITION", "PARTITION",
                  "Partitions", "WALL", "walls", "X-REF|BASE$3$WALLS", "I-WALL"):
            self.assertEqual(sl.role_of(n), "wall", n)

    def test_these_names_are_not_and_are_never_asked_about(self):
        sl = _mod("lib.plan_space_layers", "role_of", "is_known_not_wall")
        for n in ("A-WALL-IDEN", "A-Anno-Dims", "S-Cols", "FIRE RATING HATCH", "A-Door", "A-GLAZ", "DIMENSIONS",
                  "BASE|A-FURN", "TEXT", "Defpoints", "WALL TAGS"):
            self.assertNotEqual(sl.role_of(n), "wall", n)
            self.assertTrue(sl.is_known_not_wall(n) or sl.role_of(n) in ("door", "glazing"), n)

    def test_a_name_that_says_nothing_is_neither(self):
        sl = _mod("lib.plan_space_layers", "role_of", "is_known_not_wall")
        for n in ("CONCRETE", "0", "Layer 12", "INT-PTN", "BASE|NEW WORK", "A-CMU", "GYP"):
            self.assertIsNone(sl.role_of(n), n)
            self.assertFalse(sl.is_known_not_wall(n), n)


    def test_a_wall_layer_with_a_minor_nobody_listed_is_asked_about(self):
        # layered set B draws A-Wall-Hidden and A-Wall-Open beside A-Wall: hidden walls (above, below) are not this floor's
        sl = _mod("lib.plan_space_layers", "role_of", "is_known_not_wall")
        for n in ("A-Wall-Hidden", "SITE_XREF|A-Wall-Open", "A-WALL-CNTR", "A-WALL-HEAD"):
            self.assertIsNone(sl.role_of(n), n)
            self.assertFalse(sl.is_known_not_wall(n), n)
        for n in ("A-WALL-EXST", "A-WALL-PRHT", "A-WALL-FULL-N", "A-WALL-DEMO"):
            self.assertEqual(sl.role_of(n), "wall", n)

    def test_a_layer_named_for_walls_is_never_dropped_by_another_word(self):
        # "A-WALL-ABOVE" or "WALL-ROOF" carry a not-wall word but are named for walls: asked, never dismissed by name.
        # Only words that say the layer annotates or fills walls (PATT, HATCH, DIMS, TAGS) make it known not to be.
        sl = _mod("lib.plan_space_layers", "role_of", "is_known_not_wall")
        for n in ("A-WALL-ABOVE", "WALL-ROOF", "A-WALL-STAIR", "X|PARTITION-FLOOR"):
            self.assertIsNone(sl.role_of(n), n)
            self.assertFalse(sl.is_known_not_wall(n), n)
        for n in ("A-WALL-PATT", "WALL HATCH", "A-WALL-DIMS", "PARTITION TAGS"):
            self.assertTrue(sl.is_known_not_wall(n), n)

    def test_furniture_kitchens_lights_and_overhead_ink_are_named_not_walls(self):
        # the reference set's AR draws A-TABLE, A-KITCHEN, A-ABOVE, A-BELOW and LIGHT in pairs: not one of them is a wall
        sl = _mod("lib.plan_space_layers", "is_known_not_wall")
        for n in ("A-TABLE", "A-KITCHEN", "A-ABOVE", "A-BELOW", "E-LIGHTING", "A-CABINETS", "A-OVHD", "SECTION CUT",
                  "UTILITY", "CLOUD", "propertyLINES", "STAIR1", "AR-SILL", "topo II CLASS", "ADJACENT", "DASHED", "A-HIDDEN"):
            self.assertTrue(sl.is_known_not_wall(n), n)

    def test_a_lineweight_says_nothing(self):
        # layered set A draws much of its plan on LIGHT-LINE: a pen weight, not a kind of thing. LIGHT alone is asked too.
        sl = _mod("lib.plan_space_layers", "is_known_not_wall")
        for n in ("LIGHT-LINE", "LIGHT LINE", "LIGHT", "HEAVY", "A-Detl-Medm", "CONCRETE"):
            self.assertFalse(sl.is_known_not_wall(n), n)

    def test_a_plumbing_fixture_is_named_not_walls(self):
        # layered set A's BATH layer draws a service sink: a fixture's outline, never asked (a closed word list)
        sl = _mod("lib.plan_space_layers", "is_known_not_wall")
        for n in ("BATH", "A-BATH", "TUB", "SINK", "WC", "TOILET", "LAV", "SHOWER", "URINAL", "VANITY", "P-SINKS"):
            self.assertTrue(sl.is_known_not_wall(n), n)
        for n in ("A-WALL-BATH", "BATH WALLS", "BATHROOM-PTN", "WCX"):    # named for walls, or not the word: asked
            self.assertFalse(sl.is_known_not_wall(n), n)

    def test_another_disciplines_layer_is_not_an_architects_wall(self):
        # layered set B: E-Elec, Z-Zon-Deduc; the reference set: G-IMPT. An "E-WALL" (an office's EXISTING wall) is named for walls: asked
        sl = _mod("lib.plan_space_layers", "is_known_not_wall")
        for n in ("E-Elec", "Z-Zon-Deduc", "G-IMPT", "M-HVAC-DUCT", "P-PIPE", "FP-SPRK", "X|C-TOPO"):
            self.assertTrue(sl.is_known_not_wall(n), n)
        for n in ("E-WALL", "A-GENM", "S-CONC", "I-FURR", "X-NEW"):
            self.assertFalse(sl.is_known_not_wall(n), n)

    def test_the_other_readings_keep_the_ncs_role(self):
        # the room outlines, the registration extent and the structural wall check read the NCS role as before - and,
        # A LAYER'S ROLE IS DECIDED ONCE (ruled 2026-12-23), a plainly named layer the role its name says, as the wall
        # count reads it (was: None for PARTITION, so set A's rooms saw no wall layer at all)
        sl = _mod("lib.plan_space_layers", "ncs_role_of")
        self.assertEqual(sl.ncs_role_of("PARTITION"), "wall")
        self.assertEqual(sl.ncs_role_of("A-Wall-Hidden"), "wall")
        self.assertEqual(sl.ncs_role_of("XR FLOOR PLANS|A-Wall"), "wall")


class ALayerThatDrawsPairedFacesIsListed(unittest.TestCase):

    def test_an_unnamed_layer_with_paired_faces_is_listed_with_its_length(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        res = read(dr + [h_wall("INT-PTN", 600, 100, 240, 4)], ws)
        self.assertEqual(res["by_type"], {"P2": 10.0})              # the named wall layer is read as before
        u = res.get("unlisted_layers")
        self.assertTrue(u, "an unnamed layer drawing 20 LF of paired faces was not listed")
        self.assertEqual([(x["layer"], x["paired_lf"]) for x in u], [("INT-PTN", 20.0)])

    def test_its_row_comes_last_and_moves_no_other_rows_ordinal(self):
        # the reference set's AR p11: an A-GENM row written before an unattached tag moved the tag's ordinal (a stored row's
        # identity). Every other row is written exactly as without the layer.
        dr, ws = tagged("A-WALL", 100, 120, 6)
        far = tag("W9", 1500, 1300, leader_to=(1500, 1360))               # a leader to no wall: an unattached row
        extra = [h_wall("INT-PTN", 600, 100, 240, 4)]
        with_it = _rows(read(dr + [far[0]] + extra, ws + [far[1]]))
        without = _rows(read(dr + [far[0]] + extra, ws + [far[1]], not_wall_layers=["INT-PTN"]))
        self.assertEqual(with_it[-1]["payload"]["kind"], "unlisted_layer")
        self.assertEqual(with_it[:-1], without)

    def test_a_layer_named_for_what_it_is_is_not_listed(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        res = read(dr + [h_wall("A-Anno-Dims", 600, 100, 240, 4), h_wall("FIRE RATING HATCH", 800, 100, 240, 4),
                         h_wall("A-Door", 1000, 100, 240, 2)], ws)
        self.assertFalse(res.get("unlisted_layers"), res.get("unlisted_layers"))

    def test_a_single_line_or_a_short_pair_is_not_listed(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        lone = _draw("CONCRETE", _seg(100, 600, 700, 600))
        short = h_wall("GYP", 800, 100, 30, 4)                       # 2.5 LF: under UNLISTED_MIN_LF
        res = read(dr + [lone, short], ws)
        self.assertFalse(res.get("unlisted_layers"), res.get("unlisted_layers"))

    def test_paired_faces_in_a_drawing_whose_scale_did_not_verify_are_not_listed(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        sheet = Sheet(VP((0, 0, 1000, 500)), VP((0, 501, 2000, 1500), verified=False, title="ENLARGED PLAN"))
        res = read(dr + [h_wall("INT-PTN", 600, 100, 240, 4)], ws, sheet=sheet)
        self.assertFalse(res.get("unlisted_layers"))

    def test_a_sheet_with_no_wall_layer_still_lists_what_it_draws(self):
        res = read([h_wall("INT-PTN", 600, 100, 240, 4)])
        self.assertEqual(res["refusal"], "no wall layer on this sheet")
        self.assertEqual([x["layer"] for x in res.get("unlisted_layers") or []], ["INT-PTN"])

    def test_a_yes_reads_it_as_walls_and_a_no_drops_it(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        extra = h_wall("INT-PTN", 600, 100, 240, 4)
        yes = read(dr + [extra], ws, wall_layers=["int-ptn"])
        self.assertFalse(yes.get("unlisted_layers"))
        self.assertEqual(round(yes["untyped_lf"], 1), 20.0)          # read as a wall: untyped, no tag reaches it
        no = read(dr + [extra], ws, not_wall_layers=["INT-PTN"])
        self.assertFalse(no.get("unlisted_layers"))
        self.assertEqual(no["untyped_lf"], 0.0)

    def test_an_xref_prefix_does_not_make_two_layers(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        res = read(dr + [h_wall("BASE|INT-PTN", 600, 100, 240, 4), h_wall("X$0$INT-PTN", 900, 100, 120, 4)], ws)
        self.assertEqual([(x["layer"], x["paired_lf"]) for x in res.get("unlisted_layers") or []], [("INT-PTN", 30.0)])


def _rows(res, sheet="A-102", title="SECOND FLOOR PLAN", page_id="p2", track="filed"):
    pw = _mod("lib.plan_walls", "wall_rows")
    page = {"page_id": page_id, "file_id": "f1", "file_name": "AR.pdf", "page_number": 2, "sheet_number": sheet,
            "sheet_title": title, "file_hash": "h1"}
    return pw.wall_rows(res, page, track=track)


def _takeoff(rows, answers=None):
    tt = _mod("lib.plan_takeoff_trades", "wall_lines")
    _takes(tt.wall_lines, "layer_answers")
    return tt.wall_lines(rows, [], {}, layer_answers=answers or {})


class TheFloorWaits(unittest.TestCase):

    def setUp(self):
        dr, ws = tagged("A-WALL", 100, 120, 6)
        self.rows = _rows(read(dr + [h_wall("INT-PTN", 600, 100, 240, 4)], ws))

    def test_the_rows_carry_the_layer(self):
        u = [r for r in self.rows if (r.get("payload") or {}).get("kind") == "unlisted_layer"]
        self.assertEqual(len(u), 1)
        self.assertEqual(u[0]["payload"]["layer"], "INT-PTN")
        self.assertEqual(u[0]["payload"]["paired_lf"], 20.0)
        self.assertTrue(u[0]["payload"]["pieces"])

    def test_the_proven_walls_are_stated_at_least_with_the_open_layer_named(self):
        # layered set A showed 0 LF and the reference set held a 487 LF floor for 8.4 LF on A-GENM: the proven walls are stated
        res = _takeoff(self.rows)
        got = [l for l in res.lines if l.qty is not None and l.basis.startswith("Gross LF (")]
        self.assertEqual([(l.item, l.qty) for l in got], [("Wall type P2", 10.0)], res.lines)
        for l in got:
            self.assertTrue(l.note.startswith("at least:"), l.note)
            self.assertIn("INT-PTN", l.note)
        why = " ".join(l.reason for l in res.refused)
        self.assertIn("INT-PTN", why)
        self.assertIn("Are these walls?", why)
        self.assertIn("at least", " ".join(t.missing for t in res.totals))

    def test_a_no_frees_the_floor_and_a_yes_waits_for_a_new_reading(self):
        lq = _mod("lib.plan_layer_questions", "units", "make_answer")
        u = lq.units(self.rows)[0]
        no = {u["id"]: lq.make_answer("p", "c", u, "no", user_id="u", name="A", role="pm", now="2026-12-23")}
        res = _takeoff(self.rows, no)
        self.assertTrue([l for l in res.lines if l.item == "Wall type P2" and l.qty == 10.0], res.lines)
        self.assertFalse([l for l in res.lines if l.note.startswith("at least")])
        yes = {u["id"]: lq.make_answer("p", "c", u, "yes", user_id="u", name="A", role="pm", now="2026-12-23")}
        res = _takeoff(self.rows, yes)
        got = [l for l in res.lines if l.qty is not None and l.basis.startswith("Gross LF (")]
        self.assertEqual([(l.item, l.qty) for l in got], [("Wall type P2", 10.0)])
        self.assertTrue(all(l.note.startswith("at least:") for l in got))
        self.assertIn("read the drawings again", " ".join(l.reason for l in res.refused))

    def test_not_sure_keeps_it_waiting(self):
        lq = _mod("lib.plan_layer_questions", "units", "make_answer")
        u = lq.units(self.rows)[0]
        ns = {u["id"]: lq.make_answer("p", "c", u, "not_sure", user_id="u", name="A", role="pm", now="x")}
        got = [l for l in _takeoff(self.rows, ns).lines if l.qty is not None]
        self.assertTrue(got and all(l.note.startswith("at least:") for l in got))

    def test_the_plain_list_says_at_least_and_names_the_layer(self):
        pp = _mod("lib.plan_takeoff_plain", "plain")
        res = _takeoff(self.rows)

        class T:
            lines, refused, trades = [], [], res
        rows = [r for r in pp.plain(T).rows if r.trade == "Walls" and r.qty is not None]
        self.assertTrue(rows, "no wall row in the plain list")
        for r in rows:
            self.assertTrue(r.minimum, r)
            self.assertIn("(at least)", r.what)
            self.assertIn("INT-PTN", r.checked_text)


class OneQuestionPerLayerPerSet(unittest.TestCase):

    def test_the_same_layer_on_three_floors_is_one_question_and_another_set_is_another(self):
        lq = _mod("lib.plan_layer_questions", "units", "person_question", "by_track")
        rows = []
        for i, lf in enumerate((120, 240, 180)):
            dr, ws = tagged("A-WALL", 100, 120, 6)
            rows += _rows(read(dr + [h_wall("INT-PTN", 600, 100, lf, 4)], ws), sheet=f"A-10{i}", page_id=f"p{i}")
        dr, ws = tagged("A-WALL", 100, 120, 6)
        rows += _rows(read(dr + [h_wall("INT-PTN", 600, 100, 240, 4)], ws), sheet="A-101", page_id="q1", track="bulletin")
        us = lq.units(rows)
        self.assertEqual(sorted((u["track"], u["layer"]) for u in us), [("bulletin", "INT-PTN"), ("filed", "INT-PTN")])
        f = next(u for u in us if u["track"] == "filed")
        self.assertEqual([pg["sheet"] for pg in f["pages"]], ["A-101", "A-102", "A-100"])   # most paired faces first
        q = lq.person_question(f, {}, 1, 2)
        self.assertEqual(q["question"], "Are these walls?")
        self.assertEqual(q["kind"], "layer_confirm")
        self.assertIn("INT-PTN", q["help"])
        self.assertTrue(q["evidence_hash"] and q["geometry_hash"])
        self.assertEqual(q["rev"], 0)

    def test_the_answer_is_stored_for_the_layer_and_set_with_its_evidence(self):
        lq = _mod("lib.plan_layer_questions", "units", "make_answer", "by_track", "answer_doc_id")
        dr, ws = tagged("A-WALL", 100, 120, 6)
        u = lq.units(_rows(read(dr + [h_wall("INT-PTN", 600, 100, 240, 4)], ws)))[0]
        a = lq.make_answer("p1", "c1", u, "yes", user_id="u1", name="Pat", role="pm", now="2026-12-23")
        self.assertEqual((a["track"], a["layer"], a["answer"]), ("filed", "INT-PTN", "yes"))
        self.assertEqual(a["evidence"][0]["sheet"], "A-102")
        self.assertEqual(lq.by_track({u["id"]: a}), {"filed": {"INT-PTN": "yes"}})
        self.assertEqual(lq.answer_doc_id("p1", u["id"]), lq.answer_doc_id("p1", u["id"]))
        self.assertNotEqual(lq.answer_doc_id("p1", u["id"]), lq.answer_doc_id("p2", u["id"]))


NAMED = ["A-WALL", "BASE|A-Wall", "PARTITION", "X$0$WALLS"]
KNOWN_NOT = ["A-Anno-Dims", "FIRE RATING HATCH", "A-Door", "S-Cols", "A-FURN", "TEXT"]
UNKNOWN = ["CONCRETE", "0", "Layer 12", "INT-PTN", "BASE|NEW WORK", "A-CMU", "GYP", "XR|E-WALLS NEW", "STUD"]


class TheTagLayer(unittest.TestCase):

    def test_the_ncs_wall_identification_layer_holds_the_tags(self):
        # layered set B draws its wall-type diamonds on A-Wall-Iden, the NCS name for wall tags
        pw = _mod("lib.plan_walls", "WALL_TAG_LAYER")
        for n in ("WALL TAGS", "A-WALL-TAG", "XR FLOOR PLANS|WALL TAGS", "A-Wall-Iden", "X|A-WALL-IDEN"):
            self.assertTrue(pw.WALL_TAG_LAYER.search(n), n)
        for n in ("A-DOOR-IDEN", "A-Detl-Iden", "A-AREA-IDEN", "SYMBOL", "A-WALL"):
            self.assertFalse(pw.WALL_TAG_LAYER.search(n), n)


class ThePictureIsDrawn(unittest.TestCase):

    def test_a_piece_stored_right_to_left_is_drawn(self):
        # layered set B: a layer's piece stored (x1, y1, x0, y0) crashed the picture (PIL wants x0 <= x1)
        lq = _mod("lib.plan_layer_questions", "render_crop")
        from PIL import Image

        class Pg:
            width, height = 1000.0, 800.0

            def render(self, clip, dpi):
                return Image.new("RGB", (max(1, int((clip[2] - clip[0]) * dpi / 72)), max(1, int((clip[3] - clip[1]) * dpi / 72))), "white")
        png, w, h = lq.render_crop([(Pg(), {"rect": [100, 100, 400, 300], "pieces": [[380, 290, 120, 110]]})], width_px=400)
        self.assertTrue(png.startswith(b"\x89PNG") and w > 0 and h > 0)


class NeverAWrongConfirmedLength(unittest.TestCase):
    """Generated floors: random layers, each drawing one random wall. Whatever the answers, (1) no confirmed wall LF is
    stated on a floor where a layer that is not a wall layer by name, nor answered No, draws a wall; (2) every
    confirmed LF is exactly the tagged walls on layers that are wall layers by name or by a Yes on THIS reading."""

    N = 300

    def test_generated_floors(self):
        lq = _mod("lib.plan_layer_questions", "units", "make_answer")
        rng = random.Random(20261223)
        bad = []
        for n in range(self.N):
            k = rng.randint(1, 4)
            layers = [rng.choice(NAMED + KNOWN_NOT + UNKNOWN + UNKNOWN) for _ in range(k)]
            if not any(l in NAMED for l in layers) and rng.random() < 0.7:
                layers[0] = rng.choice(NAMED)
            drawn, words, truth = [], [], {}
            for i, layer in enumerate(layers):
                y = 100 + 220 * i
                length = rng.choice((60, 96, 144, 240, 300))
                t = rng.choice((4, 5, 6, 8))
                d, w = tag(f"P{i + 1}", 150 + 300 * i, y + 60, leader_to=(150 + 300 * i, y + t * Q))
                drawn += [h_wall(layer, y, 100 + 300 * i, length, t), d]
                words.append(w)
                truth[i] = (layer, length / 12.0)
            # a person's answers, chosen at random, BEFORE (`read_with`) or only AFTER (`told`) this reading
            told, read_with = {}, {}
            for layer in set(layers):
                if layer in UNKNOWN and rng.random() < 0.6:
                    ans = rng.choice(("yes", "no", "not_sure"))
                    told[layer] = ans
                    if ans != "not_sure" and rng.random() < 0.5:
                        read_with[layer] = ans
            from lib.plan_space_layers import own_layer_name
            kw = {"wall_layers": [own_layer_name(l) for l, a in read_with.items() if a == "yes"],
                  "not_wall_layers": [own_layer_name(l) for l, a in read_with.items() if a == "no"]}
            rows = _rows(read(drawn, words, **kw))
            answers = {}
            for u in lq.units(rows):
                orig = next((l for l in told if own_layer_name(l).upper() == u["layer"].upper()), None)
                if orig:
                    answers[u["id"]] = lq.make_answer("p", "c", u, told[orig], user_id="u", name="A", role="pm", now="x")
            res = _takeoff(rows, answers)
            stated = [l for l in res.lines if l.qty is not None and l.basis.startswith("Gross LF (")]
            confirmed = {l.item: l.qty for l in stated}
            # what a correct reader may say
            # a floor waits on a layer nobody answered No, that this reading did not already read as walls
            open_ = sorted({own_layer_name(l) for l in layers if l in UNKNOWN and read_with.get(l) != "yes"
                            and told.get(l) != "no"})
            waiting = bool(open_)
            least = [l for l in stated if l.note.startswith("at least:")]
            if waiting and (len(least) != len(stated) or any(o not in l.note for l in least for o in open_)):
                bad.append((n, "a line on a waiting floor is not 'at least' naming the open layer", layers, told, read_with))
                continue
            if not waiting and least:
                bad.append((n, "'at least' on a floor nothing waits on", layers, told, read_with))
                continue
            want = {f"Wall type P{i + 1}": round(lf, 2) for i, (layer, lf) in truth.items()
                    if layer in NAMED or read_with.get(layer) == "yes"}
            got = {k: round(v, 2) for k, v in confirmed.items()}
            if got != want:
                bad.append((n, "wrong stated LF", layers, told, read_with, got, want))
        self.assertEqual(bad[:5], [], f"{len(bad)} of {self.N} generated floors")


if __name__ == "__main__":
    unittest.main()
