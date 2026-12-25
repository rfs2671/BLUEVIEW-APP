"""ASK A PERSON ONLY WHAT THE APP CANNOT SETTLE, AND NEVER THE SAME THING TWICE (operator, 2026-12-21).

    "the first 10 questions were the same about same window symbol on different
    floors/areas. those answers that any basic ai can easily answer."

Baily 3846: the balcony-door tag G2 is a label inside an OVAL beside the door. A jamb line of the wall ends on the
oval's curve, so every piece of the oval touches the wall and the wall touches a hundred other lines: no ring was
found, 12 places were put to a person and he answered yes to all of them. Then the floor picture showed the places
as 5-pixel boxes on a phone (and the third of four was fetched before it was answered), and he said some were missing.

What this holds (each is SHOWN failing on main, where none of it exists):

  reader      a tag outline crossed by a wall line is read as a tag when it CLOSES; an outline that does not close, or
              a bigger box that only holds the label among other words, is not
  ask once    places that look the same (tag, cover, drawn surroundings) are one question with every picture, never
              across different looks; each place still gets its own stored answer, marked as from a group answer
  floors      the floors whose last question matches are one question
  superseded  when the pass reads the tag itself the old refusal is gone: the group is not asked, its answers are kept
              and the screen says so
  picture     a counted place is a ring that is still plainly green on a 380 px wide phone

Synthetic fixtures only: the repo is public, no drawing is committed.
"""
from __future__ import annotations

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import spot_post
import asyncio
import io
import math
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_tag_symbols as pts  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
MARIA = {"id": "u-maria", "full_name": "Maria Lopez", "role": "pm", "company_id": "c1"}
BLACK = (0, 0, 0)


# ── a synthetic oval tag crossed by a wall line ──────────────────────────────

def _line(p, q, colour=BLACK):
    r = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
    return {"rect": r, "colour": colour, "items": [("l", p, q)]}


def _cap(x0, x1, y_end, y_top):
    """The curved end of an oval: a polyline of 12 short lines from (x0, y_end) over y_top to (x1, y_end)."""
    pts = []
    for k in range(13):
        a = math.pi * k / 12
        pts.append((x0 + (x1 - x0) * (1 - math.cos(a)) / 2, y_end + (y_top - y_end) * math.sin(a)))
    items = [("l", pts[i], pts[i + 1]) for i in range(12)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"rect": (min(xs), min(ys), max(xs), max(ys)), "colour": BLACK, "items": items}, pts


def _oval(cx, cy, *, wall_on_it=True, open_side=False):
    """A pill 8 pt wide and 19 pt tall round (cx, cy): two straight sides and two curved ends. With `wall_on_it` a wall
    line 90 pt long ends exactly on a point of the top curve, and a second long wall runs from the first, as a jamb
    line does on the drawing; that joins the oval to everything round it."""
    x0, x1 = cx - 4.0, cx + 4.0
    top, pts_top = _cap(x0, x1, cy - 5.3, cy - 9.5)
    bot, _pts_bot = _cap(x0, x1, cy + 5.3, cy + 9.5)
    # the curves above go from (x0, y_end) to (x1, y_end): the sides join their ends
    sides = [_line((x0, cy - 5.3), (x0, cy + 5.3)), _line((x1, cy - 5.3), (x1, cy + 5.3))]
    if open_side:
        sides = sides[:1]
    out = [top, bot] + sides
    if wall_on_it:
        # the jamb line ends on a point of the top curve and is part of a closed run of wall (no loose end anywhere), so
        # the touching pieces form one component with the oval that is far bigger than a tag
        v = pts_top[3]
        ax, ay = v[0], v[1] - 50.0
        out += [_line((ax, ay), v), _line((ax, ay), (ax + 40.0, ay)), _line((ax + 40.0, ay), (ax + 40.0, ay + 40.0)),
                _line((ax + 40.0, ay + 40.0), (ax, ay + 40.0)), _line((ax, ay + 40.0), (ax, ay))]
    return out


def _g2(cx, cy):
    """The label turned a quarter (bottom to top), as on the sheet: a word box 6.5 wide and 8.7 tall."""
    return ("G2", cx - 3.2, cy - 4.4, cx + 3.2, cy + 4.3, "btt")


class ADimensionStringIsNotATagSymbol(unittest.TestCase):
    """Round 2: the second look read 8'-8" as a symbol on Baily A-102 and A-103 (a measurement between wall pieces
    that close round it)."""

    def test_a_dimension_in_a_closed_run_of_wall_is_not_read(self):
        word = ("8'-8\"", 2361.0 - 3.2, 335.0 - 4.4, 2361.0 + 3.2, 335.0 + 4.3, "btt")
        got = pts._ring_symbols(_oval(2361.0, 335.0), [word])
        self.assertEqual(got, [], "a measurement was read as a tag symbol")

    def test_a_tag_in_the_same_outline_still_is(self):
        got = pts._ring_symbols(_oval(2361.0, 335.0), [_g2(2361.0, 335.0)])
        self.assertEqual([s["text"] for s in got], ["G2"])

    def test_the_marks(self):
        for t in ("8'-8\"", "36\"", "2'-0\"4\"", "1'-0\u2033"):
            self.assertTrue(pts._is_dimension(t), t)
        for t in ("G2", "S36", "D36", "F1", "W-3", "A1"):
            self.assertFalse(pts._is_dimension(t), t)


class AnOvalTagCrossedByAWallLineIsRead(unittest.TestCase):
    def test_the_oval_is_a_tag_even_when_a_wall_line_ends_on_it(self):
        got = pts._ring_symbols(_oval(2361.0, 335.0), [_g2(2361.0, 335.0)])
        self.assertEqual([s["text"] for s in got], ["G2"], "the oval beside the balcony door is not read as a tag")
        self.assertAlmostEqual(got[0]["x"], 2361.0, delta=1.0)
        self.assertAlmostEqual(got[0]["y"], 335.0, delta=1.5)

    def test_without_a_wall_line_it_is_read_as_before(self):
        got = pts._ring_symbols(_oval(2361.0, 335.0, wall_on_it=False), [_g2(2361.0, 335.0)])
        self.assertEqual([s["text"] for s in got], ["G2"])
        self.assertFalse(got[0].get("tight"), "an uncrossed ring is found by the first look, not the second")

    def test_a_closed_outline_closes_and_an_open_one_does_not(self):
        def pieces_of(drawings):
            out = []
            for d in drawings:
                ends = []
                for it in d["items"]:
                    ends += [it[1], it[2]]
                out.append({"r": d["rect"], "ends": ends, "pts": ends, "n": len(d["items"])})
            return out
        for open_side, want in ((False, True), (True, False)):
            pcs = pieces_of(_oval(2361.0, 335.0, wall_on_it=False, open_side=open_side))
            cells = pts._end_index(pcs, range(len(pcs)))
            self.assertEqual(pts._closes(pcs, list(range(len(pcs))), cells), want)

    def test_four_stacked_ovals_are_four_tags(self):
        drawings, words = [], []
        for y in (335.0, 588.0, 828.0, 1065.0):
            drawings += _oval(2361.0, y)
            words.append(_g2(2361.0, y))
        got = pts._ring_symbols(drawings, words)
        self.assertEqual(sorted(round(s["y"]) for s in got), [335, 588, 828, 1065])

    def test_a_ring_found_again_on_the_same_tag_is_not_a_second_tag(self):
        have = [{"text": "D36", "x": 1461.0, "y": 771.0, "box": (1449.7, 764.8, 1471.9, 777.1)}]
        again = [{"text": "D36", "x": 1464.0, "y": 771.0, "box": (1455.5, 764.8, 1471.9, 777.1), "tight": True}]
        self.assertEqual(pts._drop_overlaps(again, have), [])

    def test_a_bigger_box_that_only_holds_the_label_does_not_hide_the_tag(self):
        # Baily: a rect round the door size and the tag ('36" x G2 100"') overlaps the oval and reads as other text
        have = [{"text": '36"XG2100"', "x": 2357.0, "y": 828.0, "box": (2349.7, 806.7, 2364.3, 850.9)}]
        found = [{"text": "G2", "x": 2360.2, "y": 828.0, "box": (2356.2, 818.6, 2364.3, 837.4), "tight": True}]
        self.assertEqual(pts._drop_overlaps(found, have), found)


# ── places that look the same are asked once ─────────────────────────────────

def _detail(x, y, dx=0.0, dy=0.0, door=True):
    """The same balcony-door detail drawn at (x, y): a jamb, a door leaf, a swing, the sill, a bit off by (dx, dy)."""
    x, y = x + dx, y + dy
    ds = [_line((x - 12, y - 30), (x - 12, y + 30)), _line((x + 12, y - 30), (x + 12, y + 30)),
          _line((x - 12, y - 30), (x + 12, y - 30)), _line((x - 12, y + 30), (x + 12, y + 30))]
    if door:
        ds += [_line((x - 12, y + 12), (x + 6, y - 14)), _line((x - 12, y + 12), (x - 12, y - 14)),
               _line((x - 12, y - 14), (x + 6, y - 14))]
    return ds


class APlaceLooksLikeWhatIsDrawnAroundIt(unittest.TestCase):
    def test_the_same_detail_a_few_points_off_looks_the_same(self):
        a = Q.look_of(_detail(2361, 335), 2361, 335)
        b = Q.look_of(_detail(2361, 588, dx=0.0), 2361, 588)
        c = Q.look_of(_detail(2362, 332, dx=0.6, dy=-0.4), 2362, 332)
        self.assertTrue(Q.same_look(a, b))
        self.assertTrue(Q.same_look(a, c))

    def test_a_different_detail_does_not(self):
        a = Q.look_of(_detail(2361, 335), 2361, 335)
        b = Q.look_of(_detail(2361, 588, door=False), 2361, 588)
        self.assertFalse(Q.same_look(a, b), "a wall opening with no door leaf was grouped with a door")

    def test_an_empty_place_is_never_the_same_as_anything(self):
        self.assertFalse(Q.same_look([], []))
        self.assertFalse(Q.same_look(None, [1] * 50))


FLOORS = {3: ("A-103.00", "PROPOSED 3RD FLOOR PLAN", 16), 4: ("A-104.00", "PROPOSED 4TH FLOOR PLAN", 17),
          5: ("A-105.00", "PROPOSED 5TH FLOOR PLAN", 18)}


def _group(level, tag="D36", places=((900.0, 300.0), (1200.0, 300.0)), looks=None, hidden=None):
    sheet, title, n = FLOORS[level]
    page = {"file_id": "f-ar", "file_hash": FILE_HASH, "file_name": "AR.pdf", "page_number": n, "sheet_title": title}
    detail = {"track": "filed", "kind": "tag_count_refused", "sheet": sheet, "subject": tag,
              "detail": f"{tag} on {sheet} (filed set): not counted - the text layer prints it {len(places)} more time(s) "
                        f"than a tag symbol was read for (0 tag symbol(s) read, {len(places)} printed outside tables; "
                        f"x); a short count is not shown as confirmed"}
    look_a = Q.look_of(_detail(0, 0), 0, 0)
    look_b = Q.look_of(_detail(0, 0, door=False), 0, 0)
    looks = looks or [look_a, look_b][: len(places)]
    live = {"read": [], "unseated": list(places), "looks": [(x, y, lk) for (x, y), lk in zip(places, looks)]}
    if hidden:
        live["covers"] = [(places[0][0], places[0][1], hidden)]
    return Q.build_group("p1", detail, dict(page, sheet_number=sheet), "DOOR SCHEDULE", live, now=NOW, company_id="c1")


def _ordered(groups):
    r = Q.rank(groups, {}, batch=Q.BATCH_ASK_ONCE)
    return r["ordered"], r["batch"]


class PlacesThatLookTheSameAreOneQuestion(unittest.TestCase):
    def test_the_same_spot_on_three_floors_is_one_question_with_three_pictures(self):
        gs = [_group(3), _group(4), _group(5)]
        ordered, batch = _ordered(gs)
        qs = Q.questions_for(ordered, in_batch=batch)
        many = [q for q in qs if q["kind"] == "spot_group"]
        # place 1 (a door) is the same on 3 floors; place 2 (an opening with no door) is the same on 3 floors
        self.assertEqual(len(many), 2)
        for q in many:
            self.assertEqual(len(q["members"]), 3)
            self.assertEqual(len(q["singles"]), 3)
            self.assertEqual(q["buttons"]["yes"], "Yes, all of them")
            self.assertEqual(q["buttons"]["no"], "No, let me look one by one")
        singles = [q for q in qs if q["kind"] == "spot"]
        self.assertEqual(singles, [], "a place that is in a group question was asked again on its own")

    def test_never_across_different_looks(self):
        a = _group(3, places=((900.0, 300.0),))
        b = _group(4, places=((900.0, 300.0),), looks=[Q.look_of(_detail(0, 0, door=False), 0, 0)])
        ordered, batch = _ordered([a, b])
        qs = Q.questions_for(ordered, in_batch=batch)
        self.assertEqual([q["kind"] for q in qs if q["kind"] != "complete"], ["spot", "spot"])

    def test_a_place_with_no_look_read_is_asked_alone(self):
        a = _group(3, places=((900.0, 300.0),))
        b = _group(4, places=((900.0, 300.0),))
        for g in (a, b):
            g["spots"][0]["look"] = None
        ordered, batch = _ordered([a, b])
        qs = Q.questions_for(ordered, in_batch=batch)
        self.assertEqual([q["kind"] for q in qs if q["kind"] != "complete"], ["spot", "spot"])

    def test_an_answered_place_keeps_its_answer_and_is_not_asked_again(self):
        gs = [_group(3, places=((900.0, 300.0),)), _group(4, places=((900.0, 300.0),)),
              _group(5, places=((900.0, 300.0),))]
        gs[0] = Q.answer_spot(gs[0], gs[0]["spots"][0]["id"], "yes", user_id="u", name="Maria Lopez", role="pm", now=NOW)
        ordered, batch = _ordered(gs)
        qs = Q.questions_for(ordered, in_batch=batch)
        many = [q for q in qs if q["kind"] == "spot_group"]
        self.assertEqual(len(many), 1)
        self.assertEqual(len(many[0]["members"]), 2, "the place already answered was put in the group question again")
        again = [q for q in qs if q["kind"] == "spot" and q["answer"] == "yes"]
        self.assertEqual(len(again), 1, "the answered place disappeared from the list")

    def test_a_group_answer_is_stored_on_every_place_with_who_when_and_that_it_was_a_group(self):
        g = _group(3)
        for sp in g["spots"]:
            out = Q.answer_spot(g, sp["id"], "yes", user_id="u-maria", name="Maria Lopez", role="pm", now=NOW,
                                via=Q.VIA_GROUP, group_size=6)
            g = out
        for sp in g["spots"]:
            self.assertEqual((sp["answer"], sp["answered_by_name"], sp["via"], sp["group_size"]), ("yes", "Maria Lopez", "group", 6))
            self.assertEqual(sp["answered_at"], NOW)

    def test_the_last_question_is_asked_once_a_floor(self):
        gs = [_group(3), _group(4), _group(5)]
        done = []
        for g in gs:
            for sp in g["spots"]:
                g = Q.answer_spot(g, sp["id"], "yes", user_id="u", name="Maria Lopez", role="pm", now=NOW)
            done.append(g)
        ordered, batch = _ordered(done)
        qs = Q.questions_for(ordered, in_batch=batch)
        whole = [q for q in qs if q["kind"].startswith("complete")]
        self.assertEqual([q["floor"] for q in whole], sorted(q["floor"] for q in whole))
        self.assertEqual(len(whole), 3)

    def test_floors_whose_places_differ_do_not_share_the_last_question(self):
        gs = [_group(3), _group(4, places=((900.0, 300.0),), looks=[Q.look_of(_detail(0, 0), 0, 0)])]
        done = []
        for g in gs:
            for sp in g["spots"]:
                g = Q.answer_spot(g, sp["id"], "yes", user_id="u", name="Maria Lopez", role="pm", now=NOW)
            done.append(g)
        ordered, batch = _ordered(done)
        qs = Q.questions_for(ordered, in_batch=batch)
        self.assertEqual([q["kind"] for q in qs if q["kind"].startswith("complete")], ["complete", "complete"])


# ── the route: one answer for many, and a refusal that is gone ───────────────

from test_a_person_confirms_what_the_drawing_read_cannot_settle import (  # noqa: E402
    FILE_HASH, PID, _evidence, _groups, _noop, _no_blockers, REFUSED, _health)
import server  # noqa: E402
from fastapi import HTTPException  # noqa: E402


class TheRoutes(unittest.TestCase):
    def test_one_answer_lands_on_every_place_and_each_is_stored_with_its_own_who(self):
        gs = [_group(3, tag="D36"), _group(4, tag="D36")]
        for g in gs:
            g["project_id"] = PID
        db, _ = _evidence(groups=gs)
        members = [{"group_id": g["_id"], "spot_id": g["spots"][0]["id"]} for g in gs]
        with patch.object(server, "db", db), patch.object(server, "audit_log", _noop):
            out = asyncio.run(server.answer_spot_questions_many(
                PID, spot_post.many(server, db, members, "yes"), current_user=MARIA))
        self.assertEqual(out["answered"], 2)
        stored = {d["_id"]: d for d in db["plan_spot_questions"].docs}
        for g, m in zip(gs, members):
            sp = next(s for s in stored[g["_id"]]["spots"] if s["id"] == m["spot_id"])
            self.assertEqual((sp["answer"], sp["answered_by_name"], sp["via"], sp["group_size"]), ("yes", "Maria Lopez", "group", 2))
            other = [s for s in stored[g["_id"]]["spots"] if s["id"] != m["spot_id"]]
            self.assertTrue(all(s["answer"] is None for s in other), "a place the person did not see was answered")

    def test_a_member_answered_meanwhile_stops_the_whole_call_before_anything_is_written(self):
        gs = [_group(3, tag="D36"), _group(4, tag="D36")]
        for g in gs:
            g["project_id"] = PID
        gs[1] = dict(Q.answer_spot(gs[1], gs[1]["spots"][0]["id"], "no", user_id="u", name="x", role="pm", now=NOW), project_id=PID)
        db, _ = _evidence(groups=gs)
        members = [{"group_id": g["_id"], "spot_id": g["spots"][0]["id"]} for g in gs]
        with patch.object(server, "db", db), patch.object(server, "audit_log", _noop):
            with self.assertRaises(HTTPException) as cm:
                asyncio.run(server.answer_spot_questions_many(
                    PID, spot_post.many(server, db, members, "yes"), current_user=MARIA))
        self.assertEqual(cm.exception.status_code, 409)
        first = next(d for d in db["plan_spot_questions"].docs if d["_id"] == gs[0]["_id"])
        self.assertIsNone(first["spots"][0]["answer"])

    def test_a_refusal_the_pass_no_longer_makes_is_not_asked_and_the_answers_are_kept(self):
        gs = _groups()
        # the person said yes to all four G2 places on A-103 and "some are missing" to the last question
        g3 = next(g for g in gs if g["tag"] == "G2" and g["sheet_number"] == "A-103.00")
        for sp in g3["spots"]:
            g3 = Q.answer_spot(g3, sp["id"], "yes", user_id="u", name="Roy", role="admin", now=NOW)
        g3 = Q.answer_spot(g3, Q.COMPLETE, "no", user_id="u", name="Roy", role="admin", now=NOW)
        gs = [g3 if g["_id"] == g3["_id"] else g for g in gs]
        db, _ = _evidence(groups=gs)
        # a later reading counts G2 on A-103 itself: its refusal is gone from the pass's health
        db.plan_set_health.docs[:] = [h for h in db.plan_set_health.docs
                                      if not (h.get("subject") == "G2" and h.get("sheet") == "A-103.00")]
        with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers):
            out = asyncio.run(server.list_spot_questions(PID, current_user=MARIA))
        self.assertFalse([q for q in out["questions"] if q["tag"] == "G2" and q["sheet"] == "A-103.00"],
                         "G2 on A-103 is asked although the app reads it")
        said = out["summary"]["read_by_app"]
        self.assertEqual([r["sheet"] for r in said], ["A-103.00"])
        self.assertIn("kept on record", said[0]["says"])
        self.assertIn("4 yes", said[0]["says"])
        self.assertIn("some are missing", said[0]["says"])
        kept = next(d for d in db["plan_spot_questions"].docs if d["_id"] == g3["_id"])
        self.assertEqual([s["answer"] for s in kept["spots"]], ["yes"] * 4)
        self.assertEqual(kept["completeness"]["answer"], "no")
        # the other floors are still asked
        left = next(g["_id"] for g in gs if g["tag"] == "G2" and g["sheet_number"] == "A-104.00")
        self.assertTrue([q for q in out["questions"] if any(m["group_id"] == left for m in q.get("members") or [q])])


# ── the floor picture is plainly visible on a phone ──────────────────────────

class TheFloorPictureCanBeSeenOnAPhone(unittest.TestCase):
    def test_a_counted_place_is_a_ring_still_plainly_green_at_380_px(self):
        from PIL import Image

        class FakePage:
            width, height = 2592.0, 1728.0

            def render(self, clip, dpi):
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)),
                                 (255, 255, 255))
        g = _group(3, tag="G2", places=((2361.0, 335.0), (2361.0, 588.0), (2361.0, 828.0), (2361.0, 1065.0)))
        for sp in g["spots"]:
            g = Q.answer_spot(g, sp["id"], "yes", user_id="u", name="Roy", role="admin", now=NOW)
        png = Q.render_floor(FakePage(), g, width_px=3200)
        im = Image.open(io.BytesIO(png)).convert("RGB")
        small = im.resize((380, int(380 * im.height / im.width)), Image.LANCZOS)
        k = 380 / 2592.0
        for sp in g["spots"]:
            cx, cy = int(sp["x"] * k), int(sp["y"] * k)
            patch_ = [small.getpixel((x, y)) for x in range(cx - 12, cx + 13) for y in range(cy - 12, cy + 13)
                      if 0 <= x < small.width and 0 <= y < small.height]
            greenish = [p for p in patch_ if p[1] > p[0] + 40 and p[1] > p[2] + 40]
            self.assertGreaterEqual(len(greenish), 40, "a counted place is a hairline on a phone, not a ring")


# ── round 2: a place in a group is cut close, and the screen says only what is true ──────────────────────────────

class APlaceInAGroupIsCutCloseAndTheCountsAreTrue(unittest.TestCase):
    class FakePage:
        width, height = 2592.0, 1728.0

        def render(self, clip, dpi):
            from PIL import Image
            return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), (255, 255, 255))

    def test_the_close_crop_is_a_third_the_width_so_the_tag_the_door_and_its_size_are_big_on_a_phone(self):
        wide = Q.crop_box(2592, 1728, 1300, 800)
        tight = Q.crop_box(2592, 1728, 1300, 800, tight=True)
        self.assertGreaterEqual(wide[2] - wide[0], 2.5 * (tight[2] - tight[0]))
        self.assertLessEqual(tight[2] - tight[0], 100.0)
        # the door leaf (36 in = 40 pt at 3/16") and the tag fit in it
        self.assertGreaterEqual(tight[2] - tight[0], 90.0)

    def test_the_close_picture_puts_each_printed_point_on_more_pixels(self):
        from PIL import Image
        g = _group(3, tag="G2", places=((2361.0, 335.0),))
        far = Image.open(io.BytesIO(Q.render_crop(self.FakePage(), g, g["spots"][0], width_px=700))).size
        near_png = Q.render_crop(self.FakePage(), g, g["spots"][0], width_px=700, tight=True)
        near = Image.open(io.BytesIO(near_png)).size
        px_per_pt_far = far[0] / (Q.CROP_W)
        px_per_pt_near = near[0] / (Q.TIGHT_W)
        self.assertGreater(px_per_pt_near, 2.5 * px_per_pt_far)

    def test_the_crop_route_takes_a_tight_flag(self):
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        self.assertIn("tight: bool = False", src.split("async def spot_question_crop")[1][:300])
        self.assertIn("psq.render_crop(pg, g, spot, tight=tight)", src)

    def test_unread_places_counts_only_places_nobody_answered_in_groups_still_asked_or_unaskable(self):
        a = _group(3, tag="D36")
        b = dict(_group(4, tag="D36"), status=Q.UNASKABLE)
        c = dict(_group(5, tag="D36"), status=Q.UNMATCHED)
        a = Q.answer_spot(a, a["spots"][0]["id"], "yes", user_id="u", name="Roy", role="admin", now=NOW)
        self.assertEqual(Q.unread_places([a, b, c]), 1 + 2, "answered places, and groups that are not asked, are not counted")

    def test_the_server_summary_carries_the_number_and_the_group_ids_the_screen_needs(self):
        src = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        body = src.split("async def list_spot_questions")[1].split("@api_router.post")[0]
        self.assertIn('"unread_places": psq.unread_places(live)', body)
        self.assertIn('"read_by_app": [{"group_id": g["_id"]', body)

    def test_a_group_read_by_the_app_is_not_in_the_questions(self):
        gs = [_group(3), _group(4)]
        gone = {gs[0]["_id"], gs[1]["_id"]}
        ordered, batch = _ordered([g for g in gs if g["_id"] not in gone])
        self.assertEqual(Q.questions_for(ordered, in_batch=batch), [])


class FloorsAreListedInBuildingOrder(unittest.TestCase):
    def test_floor_range_words_only_joins_a_run_with_no_gap(self):
        self.assertEqual(Q.floor_range_words("5th, 6th, 7th floor"), "5th to 7th floor")
        self.assertEqual(Q.floor_range_words("5th, 6th, 8th floor"), "5th, 6th, 8th floor")
        self.assertEqual(Q.floor_range_words("2nd floor"), "2nd floor")
        self.assertEqual(Q.floor_range_words("Roof"), "Roof")

    def test_the_group_lists_its_floors_in_order_whatever_order_they_came_in(self):
        gs = [_group(5), _group(3), _group(4)]
        ordered, batch = _ordered(gs)
        many = [q for q in Q.questions_for(ordered, in_batch=batch) if q["kind"] == "spot_group"]
        for q in many:
            order = [m["floor"] for m in q["members"]]
            keys = [Q.floor_order_key(f) for f in order]
            self.assertEqual(keys, sorted(keys), order)
            self.assertEqual(q["where"].split(": ", 1)[1], ", ".join(dict.fromkeys(order)))

    def test_the_sentence_to_a_person_whose_answers_were_kept_says_a_range_of_floors_as_a_range(self):
        g = _group(5)
        g = dict(g, sheet_title="5th, 6th, 7th floor")
        self.assertIn("on the 5th to 7th floor:", Q.read_by_app_sentence(g))


if __name__ == "__main__":
    unittest.main()
