"""EVERY PICTURE QUESTION, FROM THE LIST TO ITS PICTURE TO ITS ANSWER, WHATEVER THE DRAWING PRINTS.

What happened (live, 2026-12-23): a wall question's id is built from the drawing's own words. One floor was titled with a
"/" in it. The app sent it as %2F, the server read it back as "/", no route matched, and the picture AND every answer
(yes, no, not sure) gave 404. The person pressed several times and could not go on.

This walks EVERY kind of question over the real app (all middleware, a real JWT, only the database and the PDF renderer
replaced): the list -> the picture -> the answer -> the list again, once for each hard word in HARD, printed as the title,
the sheet number, the tag, the apartment and the file name.

  A NEW KIND CANNOT BE LEFT OUT  `test_every_question_route_is_walked` reads the routes of the app. A question or picture
                                 route that is not in KINDS fails here, with what to add.
  THE LINK ITSELF                every id a list hands out is made of plain letters only, so nothing between the phone and
                                 the server (which may decode %2F, join "//" or resolve "..") can change it.
  OLD LISTS                      a screen opened before the update holds the id as it is stored: that still works.
  ANSWERS ALREADY GIVEN          are stored under the id as it always was, and are still found.
Run alone: python -m pytest tests/test_every_question_link_works.py
"""
from __future__ import annotations

import asyncio
import copy
import io
import os
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402
from PIL import Image  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_clash as pc  # noqa: E402
from lib import plan_clash_concrete as pcc  # noqa: E402
from lib import plan_clash_more as pcm  # noqa: E402
from lib import plan_column_questions as cq  # noqa: E402
from lib import plan_deck_height as dh  # noqa: E402
from lib import plan_disagree as pd  # noqa: E402
from lib import plan_hatch_meaning as hm  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_set_questions as setq  # noqa: E402
from lib import plan_sheet_check as sc  # noqa: E402
from lib import plan_size_questions as sq  # noqa: E402
from lib import plan_spot_questions as psq  # noqa: E402
from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_width_questions as wq  # noqa: E402
from lib.plan_set_health import COLLECTION as HEALTH  # noqa: E402
from lib.plan_structural import COLLECTION as STRUCT  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402
import test_a_hatching_says_what_it_is as HT  # noqa: E402
import test_column_questions_routes as C  # noqa: E402
from tests import test_deck_height as U  # noqa: E402

CO, OTHER_CO = "co-links", "co-other"
PROJ, SISTER, FOREIGN = ObjectId(), ObjectId(), ObjectId()      # SISTER: another job of the same company

#: words a drawing, a file or a person can really hold, each with what breaks a link
HARD = ["CELLAR", "BULKHEAD / ROOF", "/ROOF/", "A//B", "..", "A/../B", "../../plan-set-questions/x", "WHERE?", "LOT #4", "50% SET",
        "%2F", "%252F", "A+B", "A & B = C; D", "ÉTAGE Nº 2 “ROOF”", "x/crop", "x/answer", "x/crop/crop", "answer", "back\\slash",
        "two\nlines", " spaces ", "PLAN 1:50", "{x}", "日本"]

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
PLAIN = re.compile(r"[A-Za-z0-9_.\-]+")          # what encodeURIComponent leaves as it is: escaped twice, still the same


def seg(text) -> str:
    """One part of a link, exactly as the app writes it (encodeURIComponent)."""
    return quote(str(text), safe="-_.!~*'()")


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (30, 20), (250, 204, 21)).save(b, "PNG")
    return b.getvalue()


class _Page:
    width, height = 1700.0, 1100.0

    def close(self):
        pass


def _upserting(col):
    plain = col.update_one

    async def go(flt, update, upsert=False, **kw):
        r = await plain(flt, update, **kw)
        if r.matched_count == 0 and upsert:
            col.docs.append({**{k: v for k, v in flt.items() if not k.startswith("$")}, **update.get("$set", {})})
        return r
    col.update_one = go


# ── what each kind has stored when the drawing prints `word` ────────────────────────────────────────────────────────────

def wall_rows(word):
    """Apartment `word` and the core on a floor plan whose viewport and title are `word`."""
    rows = [F.oracle(15, [([f"2A {word}"], 100, 100)]),
            F.wall(15, 90, 90, status="unproven", lf=30.0, measured="P1A"),
            F.wall(15, 1500, 90, status="unproven", lf=50.0, thick=12.0, measured="W1")]
    for r in rows:
        r["sheet_title"] = word
        r["payload"]["viewport"] = word
    return rows


def printing(x, word):
    """The rows of tests/test_column_questions_routes.py with `word` printed in every sheet's number."""
    if isinstance(x, dict):
        return {k: printing(v, word) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return type(x)(printing(v, word) for v in x)
    return f"{x} {word}" if isinstance(x, str) and re.fullmatch(r"[AS]-\d{3}", x) else x


def layer_row(word):
    """A layer whose name is `word`, drawing two faces of something: "Are these walls?" """
    return {"_id": f"layer {word}", "record_type": "wall", "page_id": "pg layer", "sheet_number": word, "sheet_title": word, "file_id": word,
            "file_hash": word, "file_name": f"{word}.pdf", "page_number": 3,
            "payload": {"kind": "unlisted_layer", "track": "filed", "layer": word, "paired_lf": 20.0, "n_pieces": 2, "rect": [10, 10, 90, 20],
                        "pieces": [[10, 10, 90, 12], [10, 18, 90, 20]]}}


#: every maker of ids on the list of door and window questions; a set asks at most three of them at once
MAKERS = ("tag", "place", "width", "size")


def seed_spot(db, pid, word, makers=MAKERS):
    page = {"file_hash": f"hash {word}", "file_id": word, "file_name": f"{word}.pdf", "page_number": 1, "sheet_title": word}
    item = {"kind": psq.KIND, "sheet": word, "subject": word, "track": "filed",
            "detail": "(1 tag symbol(s) read, 2 printed outside tables"}
    live = {"read": [{"x": 10, "y": 10, "box": [5, 5, 15, 15], "shape": "circle"}], "unseated": [(50, 50)]}
    if "tag" in makers:
        db[psq.COLLECTION].docs.append(psq.build_group(pid, item, page, "DOOR", live, now=NOW, company_id=CO))
        # the reading still refuses the tag (a group nothing refuses any more is not asked), and it left a place aside on another sheet
        db[HEALTH].docs.append({**item, "_id": ObjectId(), "project_id": pid})
    other = dict(sheet_page(word), sheet_title=word)
    check = sc.health_item(other["sheet_number"], "filed", word, [{"x": 40, "y": 40, "families": ["DOOR"], "words": ["7"], "plain": True}],
                           [], {word: "DOOR"}, [], {}, ["DOOR"])
    if "place" in makers:
        db[HEALTH].docs.append({**check, "_id": ObjectId(), "project_id": pid})
        db[sc.COLLECTION].docs.append(sc.build(pid, check, other, None, now=NOW, company_id=CO))
    if "size" in makers:
        # a type whose schedule and plan give two widths: which size will you order
        sheet = other["sheet_number"]
        door = {"sheet": sheet, "box": [10.0, 10.0, 50.0, 30.0], "label": [20.0, 12.0, 30.0, 20.0], "tag": None, "width_in": 36.0,
                "leaves": 1, "near": word, "levels": ["2"]}
        db[HEALTH].docs.append({"_id": ObjectId(), "project_id": pid, "record_type": "set_health", "kind": sq.DOUBT, "sheet": sheet, "subject": word,
                                "family": f"DOOR SCHEDULE {word}", "track": "filed", "kind_of": "door", "scheduled_in": 38.0,
                                "by_width": [{"width_in": 36.0, "leaves": 1, "count": 1, "sheets": {sheet: 1}}],
                                "schedule_place": {"sheet": sheet, "box": [5.0, 5.0, 60.0, 15.0], "mark_box": None, "text": "3'-2\""},
                                "doubt_places": [door], "content": {sheet: "s"}, "detail": word})
    if "width" not in makers:
        return
    # doors with no width printed: the width question of the set (its picture is on the sheet the check is on)
    db[HEALTH].docs.append({"_id": ObjectId(), "project_id": pid, "record_type": "set_health", "kind": wq.ITEMS, "class": "untagged",
                            "kind_of": "door", "sheet": other["sheet_number"], "track": "filed", "count": 2, "counted": False,
                            "confirm_width_in": 36, "leaves": 1, "subject": 'about 36" doors, from the drawing', "detail": word,
                            "places": [[10.0, 10.0, 50.0, 30.0], [110.0, 10.0, 150.0, 30.0]]})


def sheet_page(word):
    return {"file_hash": f"hash {word}", "file_id": word, "file_name": f"{word}.pdf", "page_number": 2, "sheet_number": f"{word} 2",
            "_id": "page 2", "page_id": "page 2"}


def deck_built(pid, word):
    slabs = [dict(r, sheet_number=f"{r['sheet_number']} {word}", file_id=word, file_hash=word, page_id=word) for r in U.SLABS]
    levels = copy.deepcopy(U.LEVELS)
    for iv in levels["intervals"]:
        iv["from"] = f"{iv['from']} {word}"
    types = dh.full_height_types(U.LEGEND)
    facts = dh.slab_facts(slabs)
    built = dh.build_questions(pid, levels, facts, types, texts=dh.slab_texts(slabs))
    built["levels"], built["facts"] = levels, facts
    return built, types, []


def seed_set(db, pid, word):
    page = {"page_id": word, "page_number": 2, "sheet_number": "", "sheet_title": word, "file_id": word, "file_name": f"{word}.pdf",
            "file_hash": word}
    q = setq.detect(pid, "filed", [(page, "not in the plan series")])[0]
    db[setq.COLLECTION].docs.append({**{k: v for k, v in q.items() if k != "id"}, "_id": q["id"], "project_id": pid,
                                     "company_id": CO, "code": "Q1", "status": setq.OPEN, "figures": []})


def seed_disagreement(db, pid, word):
    page = {"label": word, "file_id": word, "file_hash": word, "page_number": 1}
    db[HEALTH].docs.append({**pd._item(pd.KIND_SIZE, word, f"{word} 3'-0\"", "filed", "The two sheets differ.",
                                       [pd._place(page, [1, 2, 3, 4], word, "flagged")]), "_id": ObjectId(), "project_id": pid})


CLASH_PAGE = {"page_id": "clash-page", "file_id": "f", "file_hash": "h", "page_number": 1}


def seed_clash(db, pid, word):
    """One place of the list whose stored id is the drawing's own word, one as the checks make them, and a place not read."""
    crop = {"page_id": CLASH_PAGE["page_id"], "sheet": word, "box": [0, 0, 30, 20], "marks": []}
    made = pcm.item(kind="test", key=(word, "P-1"), track="filed", floors=["2"], sheets=[word], title=f"A pipe by {word}", place=word, story=["Look here."],
                    status=pcm.SITE, rank=pcm.OTHER, crop=crop)
    rows = pc.pass_rows({"items": [], "not_checked": [pc._not_checked(word, word, "filed", None, None, "not known", id=f"spot {word}", crop=crop, ink_place=1)], "summary": {},
                         "more": [made, dict(made, id=f"{word}", title="Another pipe")]}, project_id=pid, company_id=CO, now=NOW)
    db[pc.COLLECTION].docs.extend(dict(r, _id=ObjectId()) for r in rows)
    # a hatching nothing names, on a structural sheet numbered `word`: its question is kept with the list
    area = dict(HT.area(HT.bar(500, 380, 200, 12)), layer=word)
    qs = hm.questions(HT.settle([], [area]))
    for q in qs:
        q["sheets"] = [word]
        q["places"] = [dict(p, sheet=word, page_id=CLASH_PAGE["page_id"]) for p in q["places"]]
    next(r for r in db[pc.COLLECTION].docs if r.get("record_type") == "clash_summary").setdefault("summary", {})["hatch_questions"] = qs


# ── every kind: how it is listed, how the app builds its links, what it sends ───────────────────────────────────────────

class Kind:
    def __init__(self, listed, rows, picture=None, answer=None, body=None, answered=None, ids=("id",), routes=()):
        self.listed, self.rows, self.picture, self.answer = listed, rows, picture, answer
        self.body, self.answered, self.ids, self.routes = body, answered, ids, routes


def version(q):
    """What the screen saw: the drawn lines, and the place's answer document (a stale one is refused)."""
    return {k: q[k] for k in ("geometry_hash", "rev", "evidence_hash")}


KINDS = {
    "wall": Kind("wall-questions", "questions",
                 picture=lambda q: f"wall-questions/{seg(q['id'])}/crop",
                 answer=lambda q: f"wall-questions/{seg(q['id'])}/answer",
                 body=lambda q: {"answer": "yes", **version(q)},
                 answered=lambda q: q["answer"] == "yes",
                 # (put-back is walked by test_a_wall_taken_out_is_put_back)
                 routes=("wall-questions/{question_id}/crop", "wall-questions/{question_id}/answer", "wall-questions/{question_id}/put-back")),
    "column": Kind("column-questions", "questions",
                   picture=lambda q: f"column-questions/{seg(q['id'])}/crop",
                   answer=lambda q: f"column-questions/{seg(q['id'])}/answer",
                   body=lambda q: {"answer": "yes", **version(q)},
                   answered=lambda q: q["answer"] == "yes",
                   routes=("column-questions/{question_id}/crop", "column-questions/{question_id}/answer")),
    "layer": Kind("layer-questions", "questions",
                  picture=lambda q: f"layer-questions/{seg(q['id'])}/crop",
                  answer=lambda q: f"layer-questions/{seg(q['id'])}/answer",
                  body=lambda q: {"answer": "no", **version(q)},
                  answered=lambda q: q["answer"] == "no",
                  routes=("layer-questions/{question_id}/crop", "layer-questions/{question_id}/answer")),
    "slab": Kind("deck-height-questions", "questions",
                 picture=lambda q: f"deck-height-questions/{seg(q['id'])}/crop?part={q['pictures'][0]['part']}&n={q['pictures'][0]['n']}&k={q['pictures'][0]['k']}",
                 answer=lambda q: f"deck-height-questions/{seg(q['id'])}/answer",
                 body=lambda q: {"choice": "not_sure", "evidence": q["evidence"], "floor_revs": q["floor_revs"]},
                 routes=("deck-height-questions/{question_id}/crop", "deck-height-questions/{question_id}/answer")),
    "spot": Kind("spot-questions", "questions", ids=("group_id", "spot_id"),
                 picture=lambda q: f"spot-questions/{seg(q['group_id'])}/{seg(q['spot_id'])}/crop",
                 answer=lambda q: f"spot-questions/{seg(q['group_id'])}/{seg(q['spot_id'])}/answer",
                 body=lambda q: {"verdict": q["verdicts"].get("yes") or q["choices"][0]["value"], "shown": q["shown"], "seen": q.get("seen") or "",
                                 **({"mark": q["marks"][0]} if q.get("marks") else {})},
                 routes=("spot-questions/{group_id}/{spot_id}/crop", "spot-questions/{group_id}/{spot_id}/answer")),
    "set": Kind("plan-set-questions", "questions",
                answer=lambda q: f"plan-set-questions/{seg(q['id'])}/answer",
                body=lambda q: {"answer": "exclude"},
                answered=lambda q: q["status"] == setq.ANSWERED,
                routes=("plan-set-questions/{question_id}/answer", "plan-set-questions/{question_id}/amend")),
    "disagreement": Kind("drawing-disagreements", "findings", ids=("key",),
                         picture=lambda q: f"drawing-disagreements/{seg(q['key'])}/{q['places'][0]['n']}/crop",
                         routes=("drawing-disagreements/{key}/{n}/crop",)),
    "hatch": Kind("hatch-questions", "questions",
                  picture=lambda q: f"hatch-questions/{seg(q['id'])}/crop",
                  answer=lambda q: f"hatch-questions/{seg(q['id'])}/answer",
                  body=lambda q: {"answer": "below", "rev": q["rev"], "evidence_hash": q["evidence_hash"]},
                  answered=lambda q: q["answer"] == "below",
                  routes=("hatch-questions/{question_id}/crop", "hatch-questions/{question_id}/answer")),
    "clash": Kind("plan-clash", "items", picture=lambda q: f"plan-clash/{seg(q['id'])}/crop", routes=("plan-clash/{item_id}/crop",)),
    "clash place not read": Kind("plan-clash", "not_checked", picture=lambda q: f"plan-clash/{seg(q['id'])}/crop"),
}


class World:
    """One company with two jobs, and a job of another company. `word` is printed on every drawing of PROJ."""

    def __init__(self, word="FLOOR PLAN", makers=MAKERS):
        self.word, self.db = word, AsyncFakeDB()
        for pid, co in ((PROJ, CO), (SISTER, CO), (FOREIGN, OTHER_CO)):
            self.db.projects.docs.append({"_id": pid, "company_id": co, "name": "Tower", "status": "active", "is_deleted": False})
        self.user = {"_id": ObjectId(), "email": "a@links.test", "name": "Ann", "full_name": "Ann", "company_id": CO, "role": "admin",
                     "assigned_projects": [str(PROJ), str(SISTER)], "account_status": "approved", "is_deleted": False, "password": "x"}
        self.db.users.docs.append(self.user)
        _upserting(self.db[wc.COLLECTION])
        pid = str(PROJ)
        self.db["plan_records"].docs.append({"_id": ObjectId(), "project_id": pid, "quote": "x", "created_at": "2026-12-01"})
        cols, struct = (printing(x, word) for x in C.rows())
        self.walls = {pid: wall_rows(word) + [layer_row(word)] + cols}
        self.struct = {pid: struct}
        seed_spot(self.db, pid, word, makers)
        seed_set(self.db, pid, word)
        seed_disagreement(self.db, pid, word)
        seed_clash(self.db, pid, word)

    async def _rows(self, pid, collection, **_how):
        return copy.deepcopy((self.struct if collection == STRUCT else self.walls).get(str(pid), []))

    async def _deck(self, pid):
        if str(pid) != str(PROJ):
            return {"questions": [], "not_asked": [], "why_none": "nothing", "levels": U.LEVELS, "facts": []}, [], []
        return deck_built(str(pid), self.word)

    def ask(self, method, path, body=None, project=PROJ):
        async def items(_pid):
            return [], {("filed", f"{self.word} 2"): sheet_page(self.word)} if str(_pid) == str(PROJ) else {}, {}

        async def pages(_pid, **_kw):
            return [("filed", [CLASH_PAGE])] if "plan-clash" in path or "hatch-questions" in path else [], {}

        async def pdf(*_a, **_k):
            return "unused.pdf"

        async def blockers(_pid):
            return {}
        tok = server.create_token(str(self.user["_id"]), self.user["email"], "admin", company_id=CO)
        server._DECK_BUILT.clear()

        async def go():
            with patch.object(server, "db", self.db), patch.object(server, "_takeoff_pass_rows", self._rows), \
                    patch.object(server, "_deck_build", self._deck), patch.object(server, "_spot_current_items", items), \
                    patch.object(server, "_glyph_pages", pages), patch.object(server, "_spot_pdf", pdf), \
                    patch.object(server, "_spot_blockers", blockers), \
                    patch("lib.plan_page.open_page", lambda *a, **k: _Page()), \
                    patch.object(wc, "render_crop", lambda *a, **k: (_png(), 30, 20)), \
                    patch.object(wc, "stack_pictures", lambda pics: pics[0]), \
                    patch.object(hm, "render", lambda *a, **k: (_png(), 30, 20)), \
                    patch.object(cq, "render_crop", lambda *a, **k: (_png(), 30, 20)), \
                    patch.object(lq, "render_crop", lambda *a, **k: (_png(), 30, 20)), \
                    patch.multiple(psq, render_crop=lambda *a, **k: _png(), render_floor=lambda *a, **k: _png()), \
                    patch.object(wq, "render_place", lambda *a, **k: _png()), patch.object(sq, "render", lambda *a, **k: _png()), \
                    patch.object(pd, "render_place", lambda *a, **k: _png()), \
                    patch.object(pcc, "render_crop", lambda *a, **k: Image.new("RGB", (30, 20))), \
                    patch.object(dh, "render_crop_info", lambda *a, **k: (_png(), True)):
                # httpx's ASGI transport hands the app the DECODED path, as uvicorn does: %2F arrives as "/"
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                    return await c.request(method, f"/api/projects/{project}/{path}", headers={"Authorization": f"Bearer {tok}"},
                                           **({"json": body} if body is not None else {}))
        return asyncio.run(go())

    def questions(self, kind, project=PROJ):
        r = self.ask("GET", kind.listed, project=project)
        assert r.status_code == 200, (kind.listed, r.status_code, r.text[:300])
        return [q for q in r.json()[kind.rows] if kind.rows != "not_checked" or q.get("crop")]      # that list holds plain sentences too


class EveryKindIsWalked(unittest.TestCase):
    def _walk(self, name, makers=MAKERS):
        kind = KINDS[name]
        for word in HARD:
            with self.subTest(kind=name, printed=word):
                w = World(word, makers)
                qs = w.questions(kind)
                self.assertTrue(qs, "the list is empty: this kind was not walked")
                if name == "spot":          # every maker of ids that was seeded is on this list
                    known = {sc.PREFIX: "place", wq.PREFIX: "width", sq.PREFIX: "size"}
                    self.assertEqual({known.get(q["group_id"][:3], "tag") for q in qs}, set(makers), qs)
                bad = []
                pictured = [q for q in qs if kind.picture and q.get("pictures") != []]      # a slab question may cite no sheet
                self.assertTrue(pictured or not kind.picture, "no question has a picture: the pictures were not walked")
                for q in qs:
                    if q in pictured:
                        r = w.ask("GET", kind.picture(q))
                        if r.status_code != 200 or not r.json()["image"].startswith("data:image/png"):
                            bad.append(("picture", r.status_code, r.text[:80]))
                    if kind.answer:
                        r = w.ask("POST", kind.answer(q), kind.body(q))
                        if r.status_code != 200:
                            bad.append(("answer", r.status_code, r.text[:80]))
                self.assertEqual(bad, [], f"{name}: a drawing that prints {word!r} breaks the link")
                if kind.answered:                       # and the list says so: the answer landed on ITS question
                    self.assertTrue(all(kind.answered(q) for q in w.questions(kind)))

    def test_wall_questions(self):
        self._walk("wall")

    def test_a_wall_taken_out_is_put_back(self):
        kind = KINDS["wall"]
        for word in HARD:
            with self.subTest(printed=word):
                w = World(word)
                q = next(q for q in w.questions(kind) if q["unit"] == "core")
                line = w.ask("GET", kind.picture(q)).json()["walls"][0]
                x0, y0, x1, y1 = line["at"]
                tap = {"x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "says": "not_wall", "wall": line["key"]}
                r = w.ask("POST", kind.answer(q), {"answer": "no", "missing_taps": [tap], **version(q)})
                self.assertEqual(r.status_code, 200, r.text[:200])
                out = next(q for q in w.questions(kind) if q.get("taken_out"))["taken_out"][0]
                self.assertRegex(out["place"], PLAIN)
                r = w.ask("POST", f"wall-questions/{seg(out['place'])}/put-back", {"wall": out["key"]})
                self.assertEqual(r.status_code, 200, r.text[:200])
                self.assertEqual([q for q in w.questions(kind) if q.get("taken_out")], [])

    def test_column_questions(self):
        self._walk("column")

    def test_hatch_questions(self):
        self._walk("hatch")

    def test_layer_questions(self):
        self._walk("layer")

    def test_slab_questions(self):
        self._walk("slab")

    def test_tag_questions(self):
        self._walk("spot", ("tag", "size"))
        self._walk("spot", ("place", "width"))

    def test_drawing_set_questions(self):
        self._walk("set")

    def test_disagreements(self):
        self._walk("disagreement")

    def test_clash_places(self):
        self._walk("clash")
        self._walk("clash place not read")

    def test_a_clash_list_opened_before_the_update_still_gets_its_picture(self):
        for word in HARD:
            with self.subTest(printed=word):
                self.assertEqual(World(word).ask("GET", f"plan-clash/{seg(f'spot {word}')}/crop").status_code, 200)

    def test_every_id_a_list_hands_out_is_plain_letters(self):
        bad = [(name, q[field]) for word in HARD for w in (World(word), World(word, ("size",))) for name, kind in KINDS.items()
               for q in w.questions(kind) for field in kind.ids if not PLAIN.fullmatch(q[field]) or ".." in q[field]]
        self.assertEqual(bad, [])

    def test_a_link_escaped_twice_on_the_way_still_works(self):
        """"%" written as "%25" by something in between changes nothing in an id with nothing to escape."""
        for word in ("CELLAR", "BULKHEAD / ROOF"):
            w = World(word)
            for name, kind in KINDS.items():
                for q in w.questions(kind):
                    if kind.picture and q.get("pictures") != []:
                        with self.subTest(kind=name, printed=word):
                            self.assertEqual(w.ask("GET", kind.picture(q).replace("%", "%25")).status_code, 200)

    def test_every_question_route_is_walked(self):
        """Any route of a project that shows a picture of a drawing, or takes an answer to a question, by an id."""
        found = set()
        for r in server.app.routes:
            m = re.match(r"^/api/projects/\{project_id\}/(.+)$", getattr(r, "path", ""))
            tail = re.sub(r":\w+\}", "}", m.group(1)) if m else ""
            if "{" in tail and (re.match(r"[a-z0-9-]*(questions?|disagreements)/", tail) or tail.endswith("/crop")):
                found.add(tail)
        walked = {t for k in KINDS.values() for t in k.routes}
        self.assertEqual(found - walked, set(), "a question route no test walks: add its kind to KINDS in this file (and hand "
                                                "its ids out through lib.question_links if they are made from words)")
        self.assertEqual(walked - found, set(), "KINDS names a route the app does not have")


class TheStoredIdIsUnchanged(unittest.TestCase):
    def _stored_id(self, w, kind="apartment"):
        return next(u["id"] for u in wc.questions(w.walls[str(PROJ)], {})["questions"] if u["kind"] == kind)

    def test_an_answer_is_stored_under_the_id_it_always_had(self):
        w = World("BULKHEAD / ROOF")
        self.assertEqual(self._stored_id(w), "pg15:filed:BULKHEAD / ROOF:apartment:2A BULKHEAD / ROOF")
        for q in w.questions(KINDS["wall"]):
            r = w.ask("POST", KINDS["wall"].answer(q), {"answer": "no", **version(q)})
            self.assertEqual(r.status_code, 200, r.text[:120])
            self.assertEqual(r.json()["id"], q["id"])
        self.assertEqual({d["question_id"] for d in w.db[wc.COLLECTION].docs}, {self._stored_id(w), self._stored_id(w, "core")})

    def test_an_answer_given_before_is_still_the_questions_answer_and_can_be_changed(self):
        w = World("BULKHEAD / ROOF")
        u = next(u for u in wc.questions(w.walls[str(PROJ)], {})["questions"] if u["kind"] == "core")
        w.db[wc.COLLECTION].docs.append({"_id": ObjectId(), **wc.make_answer(PROJ, CO, u, "yes", user_id="u", name="Bo", role="admin", now=NOW)})
        q = next(q for q in w.questions(KINDS["wall"]) if q["unit"] == "core")
        self.assertEqual(q["answer"], "yes")
        r = w.ask("POST", KINDS["wall"].answer(q), {"answer": "no", **version(q)})
        self.assertEqual(r.status_code, 200, r.text[:120])
        # ONE answer for the place, whichever way it was stored before (ruling 2026-12-22, P1-8): the document under the place's own _id
        # is the one that counts, and it can be changed again
        mine = [d for d in w.db[wc.COLLECTION].docs if d["_id"] == wc.answer_doc_id(PROJ, u["id"])]
        self.assertEqual([d["answer"] for d in mine], ["no"])
        q = next(q for q in w.questions(KINDS["wall"]) if q["unit"] == "core")
        self.assertEqual(q["answer"], "no")
        self.assertEqual(w.ask("POST", KINDS["wall"].answer(q), {"answer": "yes", **version(q)}).status_code, 200)
        self.assertEqual([d["answer"] for d in w.db[wc.COLLECTION].docs if d["_id"] == mine[0]["_id"]], ["yes"])

    def test_a_screen_opened_before_the_update_still_gets_its_picture_and_its_answer(self):
        for word in HARD:
            with self.subTest(printed=word):
                w = World(word)
                raw = self._stored_id(w)
                seen = version(next(q for q in w.questions(KINDS["wall"]) if q["unit"] == "apartment"))
                self.assertEqual(w.ask("GET", f"wall-questions/{seg(raw)}/crop").status_code, 200)
                self.assertEqual(w.ask("POST", f"wall-questions/{seg(raw)}/answer", {"answer": "yes", **seen}).status_code, 200)


class NothingElseIsReached(unittest.TestCase):
    def test_a_question_of_one_job_cannot_be_reached_through_another(self):
        w = World("BULKHEAD / ROOF")
        for name, kind in KINDS.items():
            q = w.questions(kind)[0]
            for other in (SISTER, FOREIGN):
                with self.subTest(kind=name, other=other == FOREIGN):
                    if kind.picture:
                        self.assertIn(w.ask("GET", kind.picture(q), project=other).status_code, (403, 404))
                    if kind.answer:
                        self.assertIn(w.ask("POST", kind.answer(q), kind.body(q), project=other).status_code, (403, 404, 409))
        for coll in (wc.COLLECTION, cq.COLLECTION, lq.COLLECTION):
            self.assertEqual(w.db[coll].docs, [])
        self.assertTrue(all(s["answer"] is None for g in w.db[psq.COLLECTION].docs for s in g["spots"]))
        self.assertTrue(all(q["status"] == setq.OPEN for q in w.db[setq.COLLECTION].docs))

    def test_an_id_nobody_has_is_refused_cleanly(self):
        w = World("BULKHEAD / ROOF")
        for word in HARD + ["x/../../../../projects", "wall-takeoff"]:
            with self.subTest(sent=word):
                self.assertEqual(w.ask("GET", f"wall-questions/{seg(word)}/crop").status_code, 404)
                self.assertIn(w.ask("POST", f"wall-questions/{seg(word)}/answer", {"answer": "yes", "geometry_hash": "x"}).status_code, (404, 409))
        self.assertEqual(w.db[wc.COLLECTION].docs, [])

    def test_a_link_that_takes_slashes_steals_no_other_route(self):
        """The first route that matches wins: each real path must still be answered by its own."""
        def goes_to(method, path):
            from starlette.routing import Match
            scope = {"type": "http", "method": method, "path": path, "root_path": "", "headers": []}
            return next((r.endpoint.__name__ for r in server.app.routes if hasattr(r, "endpoint") and r.matches(scope)[0] == Match.FULL), None)
        base = f"/api/projects/{PROJ}"
        for method, path, want in (
                ("GET", "/wall-questions", "list_wall_questions"), ("GET", "/wall-takeoff", "wall_takeoff"),
                ("GET", "/spot-questions/g/s/crop", "spot_question_crop"), ("POST", "/spot-questions/g/s/answer", "answer_spot_question"),
                ("POST", "/spot-questions/prepare", "prepare_spot_questions"),
                ("GET", "/deck-height-questions/q/crop", "deck_height_crop"), ("POST", "/deck-height-questions/q/answer", "answer_deck_height_question"),
                ("GET", "/drawing-disagreements/k/0/crop", "drawing_disagreement_crop"),
                ("GET", "/plan-clash", "get_plan_clash"), ("GET", "/plan-clash.xlsx", "get_plan_clash_xlsx"), ("GET", "/plan-clash/a/b/crop", "get_plan_clash_crop"),
                ("POST", "/plan-set-questions/q/answer", "answer_plan_set_question"),
                ("GET", "/column-questions", "list_column_questions"), ("GET", "/layer-questions", "list_layer_questions"),
                ("GET", "/column-questions/a/b/crop", "column_question_crop"), ("POST", "/layer-questions/a/b/answer", "answer_layer_question"),
                ("GET", "/wall-questions/a/b/crop", "wall_question_crop"), ("POST", "/wall-questions/a/b/answer", "answer_wall_question")):
            with self.subTest(path=path):
                self.assertEqual(goes_to(method, base + path), want)


if __name__ == "__main__":
    unittest.main()
