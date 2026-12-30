"""A floor plan whose walls are a picture is said to be one, on the 3D card, the clash card and the takeoff's wall lines
(lib.plan_empty.pictures): never "the scale is not confirmed" or a silent "not ready"."""
import itertools
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_empty as E, plan_model3d as M, plan_takeoff_plain as PL  # noqa: E402
from lib import plan_walls as W, plan_walls_rooms as R, plan_walls_unlayered as U  # noqa: E402

BOXES = [(0, 0, 900, 500), (0, 520, 200, 700), (300, 520, 420, 640)]        # the plan, and two details under it
PAGE = {"page_id": "p1", "file_id": "f1", "file_name": "AR.pdf", "page_number": 3, "sheet_number": "A-9", "sheet_title": "1ST FLOOR PLAN"}


def rows(cover, page=PAGE):
    """The rows the wall reader stores for a sheet of BOXES with no proven scale, each covered by pictures as told."""
    sheet = NS(viewports=[NS(drawing_bbox=b, title=f"view {i}", verified=False, pt_per_in=None, refusal="two scales", scale_text="")
                          for i, b in enumerate(BOXES)])
    with patch.object(U, "image_cover", lambda _p, b: cover[BOXES.index(tuple(b))]), patch.object(U, "read_tags", lambda *_: []), \
            patch.object(R, "printed_rooms", lambda _b: {"labels": [1], "oracle": [], "single": []}):
        got = U.floor_walls(NS(directed_word_boxes=[]), scale_sheet=sheet)
    return W.wall_rows(got, page, track="filed")


def wall(n=1):
    return {"page_number": n, "sheet_number": f"A-{n}", "payload": {"kind": "wall"}}


def test_a_picture_is_named_whatever_the_scale_and_only_the_plan_speaks_for_the_sheet():
    for cover in itertools.product((0.0, 0.3, 0.5, 1.0), repeat=3):
        got = rows(cover)
        for c, r in zip(cover, got):
            assert ("raster image" in r["payload"]["why"]) == (c >= U.RASTER_SHARE), cover
        assert [bool(r["payload"].get("picture")) for r in got] == [cover[0] >= U.RASTER_SHARE, False, False]
        assert bool(E.pictures(got)) == (cover[0] >= U.RASTER_SHARE)      # a detail that is a picture says nothing of the plan


def test_a_wall_read_on_any_plan_means_pictures_are_not_why():
    pic = rows((1, 0, 0))
    assert E.pictures(pic) and E.pictures(pic + [wall()]) is None and E.pictures([]) is None
    assert E.picture_model(pic + [wall()]) is None


def test_the_takeoff_says_it_too():
    said = PL.short_reason("Walls", rows((1, 0, 0))[0]["payload"]["why"])
    assert "are a picture" in said and "scale" not in said


def test_the_3d_card_is_told_and_other_reasons_stay():
    regs = [{"record_type": M.RECORD_REGISTRATION, "track": "filed", "page_id": "p1", "sheet_number": "A-9", "is_base": True, "usable": True}]
    areas = [{"record_type": "area", "page_id": "p1", "sheet_number": "A-9", "payload": {}}]
    for walls, plain in ((rows((1, 0, 0)), True), (rows((0, 0, 0)), False)):
        with patch.object(M, "resolve_levels", lambda _r: {"ok": True, "levels": {"FLOOR_1": {}}}), \
                patch.object(M, "check_floor_to_floor", lambda *_: {"state": "none"}):
            m = M.build_track("filed", wall_rows=walls, structure_rows=[], stack_rows=[], area_rows=areas, level_record={}, registrations=regs)
        said = M.summary({"filed": m}, "x")
        assert said["status"] == "not_ready"
        # what planTools.js shows as it is written (ALREADY_PLAIN)
        assert bool(re.match(r"nothing could be built\b", said["reason"], re.I)) == plain
        assert ("(A-9) the walls are a picture" in said["reason"]) == plain
        assert (E.ASK_FOR_LINES in said["reason"]) == plain
        assert ("could not prove the scale" in said["reason"]) != plain


def test_the_clash_card_is_told_and_only_when_nothing_was_compared():
    pic = rows((1, 0, 0))
    none = {"status": "not_ready", "reason": "Nothing was compared, so this is not a clean result."}
    got = E.picture_clash(none, pic)
    assert got["reason"].startswith(none["reason"]) and "are a picture" in got["reason"] and got["reason"].endswith(E.ASK_FOR_LINES)
    assert "picture" not in none["reason"]                                # the shared answer is not changed
    for other in (dict(none, status="ready"), dict(none, reason="The last run could not finish."), {"status": "not_ready", "reason": None}):
        assert E.picture_clash(other, pic) is other
    assert E.picture_clash(none, pic + [wall()]) is none


def test_many_sheets_are_named_in_order_and_cut():
    many = [r for n in (12, 3, 1, 7, 9, 2) for r in rows((1, 0, 0), page=dict(PAGE, page_number=n, sheet_number=f"A-{n}"))]
    assert "plans (A-1, A-2, A-3, A-7 and 2 more) the walls" in E.pictures(many)
