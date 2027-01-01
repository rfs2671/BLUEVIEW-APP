"""THE SLEEVE DRAWING OVER HTTP, through the real app (sign-in, gates, handlers) with only the database replaced: who may see it, what a floor and its
files are, the rule and the answers of a person, and that nothing here opens a drawing or asks a paid reader. Made-up building."""
from __future__ import annotations

import asyncio
import base64
import io
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
for k, v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"), ("JWT_SECRET", "smoke_test_secret"), ("APP_BASE_URL", "https://app.levelog.com")):
    os.environ.setdefault(k, v)

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

PROJ, CO = ObjectId(), "co-a"
PEOPLE = {"admin": ("admin", CO, {}), "pm": (server.ROLE_PM, CO, {"pm_access": server.PM_ACCESS_FULL}), "pm_here": (server.ROLE_PM, CO, {"pm_access": "assigned", "assigned_projects": [str(PROJ)]}),
          "pm_elsewhere": (server.ROLE_PM, CO, {"pm_access": "assigned", "assigned_projects": [str(ObjectId())]}), "other_company": ("admin", "co-b", {}),
          "super": (server.ROLE_SUPERINTENDENT, CO, {"assigned_projects": [str(PROJ)]}), "cp": ("cp", CO, {"assigned_projects": [str(PROJ)]})}
BASE = f"/api/projects/{PROJ}/sleeve-drawings"
READS = ("", "/2", "/2/picture", "/2/sheet.pdf", "/2/schedule.xlsx", "/2/drawing.dxf", "/all/sheets.pdf", "/all/schedule.xlsx")
ROWS = [M.riser(f, t, sv, x, y, f'4" {w}') for t, sv, x, y in (("S-1", "sanitary", 60, 40), ("V-1", "vent", 330, 210)) for f, w in zip("123", ("UP", "UP&DN", "DN"))]
ROWS += [M.ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}))]


def held(run="r1", at=None, track="filed", beside=False):
    inp = {"plumbing": ROWS, "structure": [m for f in "123" for m in M.columns(f)], "scales": {f"A{f}": M.PPI for f in "123"}, "titles": {}, "grids": {f"S{f}": M.GRID for f in "123"},
           "shifts": [], "rules": [], "proofs": {}, "page_sizes": {}}
    return {"_id": ObjectId(), "project_id": str(PROJ), "record_type": S.R_INPUT, "track": track, "run": run, "data": S.pack(inp), "created_at": at or datetime(2026, 12, 24, 12, tzinfo=timezone.utc)}


PASSWORD_HASH = server.hash_password("pw-made-up-1")


def db_with(*docs):
    for c in (server._SLEEVE_FLOORS, server._SLEEVE_SHEETS, server._SLEEVE_PICTURES):      # what the last test's rows were worked out to is of no use to these
        c.clear()
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Made Up House", "status": "active", "is_deleted": False})
    for who, (role, co, more) in PEOPLE.items():
        db.users.docs.append(dict({"_id": ObjectId(), "email": f"{who}@x.test", "name": f"{who} person", "password": PASSWORD_HASH, "role": role, "company_id": co, "account_status": "approved",
                                   "is_deleted": False}, **more))
    db[S.COLLECTION].docs.extend(docs)
    return db


def ask(db, who, *calls):
    """[(status, response)] of real requests by one signed-in person."""
    async def go():
        out = []
        with patch.object(server, "db", db), patch.object(server, "_SLEEVE_ONE_AT_A_TIME", asyncio.Lock()):
            server.auth_rate_limiter._hits.clear()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                head = {}
                if who:
                    r = await c.post("/api/auth/login", json={"email": f"{who}@x.test", "password": "pw-made-up-1"})
                    assert r.status_code == 200, r.text
                    head = {"Authorization": f"Bearer {r.json()['token']}"}
                for method, path, body in calls:
                    out.append(await c.request(method, BASE + path, json=body, headers=head))
        return out
    return asyncio.run(go())


@pytest.fixture(autouse=True)
def fresh():
    for c in (server._SLEEVE_FLOORS, server._SLEEVE_SHEETS, server._SLEEVE_PICTURES):
        c.clear()


@pytest.mark.parametrize("who,ok", [("admin", True), ("pm", True), ("pm_here", True), ("pm_elsewhere", False), ("other_company", False), ("super", False), ("cp", False), (None, False)])
def test_who_may_see_and_change_the_sleeve_drawing(who, ok):
    db = db_with(held())
    got = ask(db, who, *[("GET", p, None) for p in READS], ("PUT", "/rule", {"add_in": 2}), ("PUT", "/2/answer", {"id": "ends:2", "value": "all"}))
    codes = {r.status_code for r in got}
    assert codes == {200} if ok else codes <= {401, 403, 404} and 200 not in codes, codes
    assert bool(db[S.ANSWERS].docs) == ok


def test_a_session_token_in_the_address_opens_nothing():
    """In the header only, as for the sheet tiles: an address is kept in logs and histories."""
    db = db_with(held())

    async def go():
        with patch.object(server, "db", db):
            server.auth_rate_limiter._hits.clear()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                token = (await c.post("/api/auth/login", json={"email": "admin@x.test", "password": "pw-made-up-1"})).json()["token"]
                url = [("GET", p, None) for p in READS] + [("PUT", "/rule", {"add_in": 2}), ("PUT", "/2/answer", {"id": "ends:2", "value": "all"})]
                return [(await c.request(m, BASE + p, params={"token": token}, json=body)).status_code for m, p, body in url]
    assert set(asyncio.run(go())) == {401} and not db[S.ANSWERS].docs


def test_a_floor_its_picture_and_its_files():
    db = db_with(held())
    lst, one, plan, sheet, ends, pdf, xlsx, dxf, allpdf, none, bad = ask(
        db, "admin", ("GET", "", None), ("GET", "/2", None), ("GET", "/2/picture", None), ("GET", "/2/picture?view=sheet&page=1", None), ("GET", "/2/picture?view=ends", None), ("GET", "/2/sheet.pdf", None),
        ("GET", "/2/schedule.xlsx", None), ("GET", "/2/drawing.dxf", None), ("GET", "/all/sheets.pdf", None), ("GET", "/99", None), ("GET", "/2/picture?view=sheet&page=30", None))
    j = lst.json()
    assert j["status"] == "ready" and j["draft"] == "DRAFT FOR ENGINEER REVIEW" and [f["key"] for f in j["floors"]] == ["1", "2", "3"] and j["rule"]["needed"] and j["rule"]["suggested_add_in"] == 2.0
    f = one.json()
    assert [s["riser"] for s in f["sleeves"]] == ["S-1", "V-1"] and f["questions"][0]["kind"] == "ends" and len(f["questions"][0]["choices"]) == 2
    for r in (plan, sheet, ends):
        p = r.json()
        assert p["image"].startswith("data:image/png;base64,") and base64.b64decode(p["image"].split(",")[1])[:4] == b"\x89PNG" and p["draft"] == "DRAFT FOR ENGINEER REVIEW"
    from openpyxl import load_workbook
    from pypdf import PdfReader
    assert "DRAFT FOR ENGINEER REVIEW" in PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text() and len(PdfReader(io.BytesIO(allpdf.content)).pages) >= 3
    assert load_workbook(io.BytesIO(xlsx.content)).sheetnames[:2] == ["Not in this drawing", "Plumbing sleeves"] and dxf.content.startswith(b"999\r\nDRAFT FOR ENGINEER REVIEW") and dxf.content.endswith(b"  0\r\nEOF\r\n")
    for r, ext in ((pdf, "pdf"), (xlsx, "xlsx"), (dxf, "dxf")):
        assert "DRAFT" in r.headers["content-disposition"] and r.headers["content-disposition"].endswith(f'.{ext}"')
    assert none.status_code == bad.status_code == 404


def test_the_rule_is_picked_once_shows_on_every_floor_and_can_be_changed():
    db = db_with(held())
    a, put, b, again, c, bad = ask(db, "pm_here", ("GET", "/2", None), ("PUT", "/rule", {"add_in": 2}), ("GET", "", None), ("PUT", "/rule", {"add_in": 3}), ("GET", "/3", None), ("PUT", "/rule", {"add_in": 40}))
    assert {s["hole"] for s in a.json()["sleeves"]} == {"to confirm"}
    assert put.status_code == again.status_code == 200 and b.json()["rule"]["add_in"] == 2.0 and not b.json()["rule"]["needed"] and b.json()["rule"]["by"] == "pm_here person"
    assert all(s["hole"] == '8"' for s in c.json()["sleeves"]) and bad.status_code == 422
    assert [h["value"] for h in db[S.ANSWERS].docs[0]["history"]] == [2.0, 3.0] and len(db[S.ANSWERS].docs) == 1


def test_an_answer_draws_the_picked_place_and_two_people_at_once_lose_nothing():
    db = db_with(held())
    q, = [q for q in ask(db, "admin", ("GET", "/2", None))[0].json()["questions"] if q["id"] == "ends:2"]
    put, after, other, wrong, back, last = ask(db, "admin", ("PUT", "/2/answer", {"id": q["id"], "value": [q["choices"][0]["id"]]}), ("GET", "/2", None), ("PUT", "/2/answer", {"id": "ends:7", "value": "all"}),
                                         ("PUT", "/2/answer", {"id": "row_order", "value": "maybe"}), ("PUT", "/2/answer", {"id": q["id"], "value": None}), ("GET", "/2", None))
    assert put.status_code == 200 and len(after.json()["sleeves"]) == 3 and after.json()["answered"][0]["by"] == "admin person"
    assert other.status_code == wrong.status_code == 422 and back.status_code == 200 and len(last.json()["sleeves"]) == 2
    col, one = db[S.ANSWERS], db[S.ANSWERS].find_one

    async def stale(*a, **k):                        # somebody else's change lands between this person's look and his write
        d = await one(*a, **k)
        return dict(d, changed_at="earlier") if d else d
    col.find_one = stale
    r, = ask(db, "admin", ("PUT", "/rule", {"add_in": 3}))
    assert r.status_code == 409 and not (col.docs[0].get("rule") or {})


def test_before_a_reading_there_is_nothing_and_after_a_new_one_the_new_one_is_shown():
    j, floor = ask(db_with(), "admin", ("GET", "", None), ("GET", "/2", None))
    assert j.json() == {"status": "not_ready", "floors": [], "sets": []} and floor.status_code == 404
    db = db_with(held("old"), held("new", datetime(2026, 12, 24, 12, tzinfo=timezone.utc) + timedelta(hours=1)), {"_id": ObjectId(), "project_id": str(PROJ), "record_type": S.R_FAILED, "run": "x"})
    got = ask(db, "admin", ("GET", "", None))[0].json()
    assert got["made_at"].startswith("2026-12-24T13") and got["last_reading_failed"]
    two = ask(db_with(held(), held(track="post_co")), "admin", ("GET", "?set=post_co", None), ("GET", "?set=none", None))
    assert two[0].json()["set"] == "post_co" and [s["label"] for s in two[0].json()["sets"]] == ["Filed set", "Post-CO set"] and two[1].status_code == 404


def test_writing_a_reading_replaces_the_last_and_a_failed_one_keeps_it():
    db = db_with(held("old"))
    docs = [{"record_type": S.R_INPUT, "track": "filed", "data": held()["data"]}, {"record_type": S.R_UNDER, "track": "filed", "page_id": "S2", "data": b"x"}]
    with patch.object(server, "db", db):
        assert asyncio.run(server._write_sleeve_drawing(str(PROJ), docs, None, CO))
        kept = db[S.COLLECTION].docs
        assert len(kept) == 2 and {d["project_id"] for d in kept} == {str(PROJ)} and "old" not in {d["run"] for d in kept}
        asyncio.run(server._write_sleeve_drawing(str(PROJ), [], "RuntimeError: x", CO))
        assert sorted(d["record_type"] for d in db[S.COLLECTION].docs) == sorted([S.R_FAILED, S.R_INPUT, S.R_UNDER])


def test_the_work_stands_off_the_servers_own_thread():
    """While a floor is drawn, other people's requests still get their turn."""
    db = db_with(held())
    ticks = []

    async def beat():
        while True:
            ticks.append(asyncio.get_running_loop().time())
            await asyncio.sleep(0.01)

    async def go():
        t = asyncio.create_task(beat())
        with patch.object(server, "db", db), patch.object(server, "_SLEEVE_ONE_AT_A_TIME", asyncio.Lock()):
            await server.get_sleeve_picture(str(PROJ), "2", "plan", 1, True, None, {"name": "x"})
        t.cancel()
    asyncio.run(go())
    assert len(ticks) > 10 and max(b - a for a, b in zip(ticks, ticks[1:])) < 0.6


def test_an_answer_is_about_the_set_of_drawings_it_was_given_on():
    """The filed set and the post-CO set show the same place on paper: what a person said of the one was never said of the other. The hole rule is the job's."""
    db = db_with(held(), held(track="post_co"))
    look = lambda r: (len(r.json()["sleeves"]), [q["id"] for q in r.json()["questions"] if q["id"].startswith("ends:")], [a["value"] for a in r.json()["answered"]])      # noqa: E731
    filed, rule, a, b, co, a2, b2, again, a3, b3 = ask(
        db, "admin", ("PUT", "/2/answer", {"id": "ends:2", "value": "all"}), ("PUT", "/rule", {"add_in": 2}), ("GET", "/2", None), ("GET", "/2?set=post_co", None),
        ("PUT", "/2/answer?set=post_co", {"id": "ends:2", "value": "none"}), ("GET", "/2", None), ("GET", "/2?set=post_co", None),
        ("PUT", "/2/answer?set=post_co", {"id": "ends:2", "value": None}), ("GET", "/2", None), ("GET", "/2?set=post_co", None))
    assert {r.status_code for r in (filed, rule, co, again)} == {200}
    assert look(a) == look(a2) == look(a3) == (4, [], ["all"]), "the other set's answer changes nothing here"
    assert look(b) == look(b3) == (2, ["ends:2"], []), "nobody was asked about this set"
    assert look(b2) == (2, [], ["none"])
    assert all(s["hole"] == '6"' for r in (a, b) for s in r.json()["sleeves"] if s["riser"] in ("S-1", "V-1"))
    doc, = db[S.ANSWERS].docs
    assert [x["set"] for x in doc["answers"]] == ["filed"] and [h.get("set") for h in doc["history"]] == ["filed", None, "post_co", "post_co"]


def test_an_answer_that_does_not_say_its_set_holds_for_none():
    old = S.with_answer(None, {"id": "row_order", "text": "?"}, "row_order", "yes", "a person", "2026-12-24")
    assert [S.of_set(old, t)["answers"] for t in ("filed", "post_co")] == [[], []] and old["answers"]
    new = S.with_answer_of_set(old, "filed", {"id": "row_order", "text": "?"}, "row_order", "no", "a person", "2026-12-25")
    assert [a["value"] for a in S.of_set(new, "filed")["answers"]] == ["no"] and len(new["answers"]) == 2


def own_sheet(floor):
    return {"_id": ObjectId(), "project_id": str(PROJ), "record_type": "clash_sleeve_sheet", "sheet": {"file_name": "Our sleeves.pdf"}, "floor": floor}


def test_the_drawing_is_made_only_when_a_person_asks_for_it():
    db = db_with(held())
    with patch.object(server, "_sleeve_floors", side_effect=AssertionError("a drawing was made and nobody asked")):
        first, = ask(db, "admin", ("GET", "?ask=1", None))
    assert first.json() == {"status": "not_asked", "can": True, "own": [], "floors": [], "sets": []}
    put, after, again = ask(db, "admin", ("PUT", "/ask", None), ("GET", "?ask=1", None), ("PUT", "/ask", None))
    assert put.status_code == again.status_code == 200 and after.json()["status"] == "ready" and after.json()["floors"]
    d, = db[S.ANSWERS].docs
    assert d["asked_by"] == "admin person" and d["rule"]["add_in"] == 2 and len(d.get("history") or []) <= 1


def test_a_job_with_its_own_sleeve_sheets_is_told_and_may_still_ask():
    db = db_with(held())
    db["plan_clash"].docs.extend(own_sheet(f) for f in ("3", "2", "2", "ROOF"))
    db[S.ANSWERS].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "rule": {"add_in": 3}})      # from before there was a button
    first, _put, after = ask(db, "admin", ("GET", "?ask=1", None), ("PUT", "/ask", None), ("GET", "?ask=1", None))
    own = [{"name": "Our sleeves.pdf", "floors": ["2", "3", "ROOF"]}]
    assert first.json()["status"] == "not_asked" and first.json()["own"] == own
    assert after.json()["status"] == "ready" and after.json()["own"] == own
    assert db[S.ANSWERS].docs[0]["rule"]["add_in"] == 3                                                 # the size somebody picked stands


def test_a_rule_picked_before_there_was_a_button_was_asking():
    db = db_with(held())
    db[S.ANSWERS].docs.append({"_id": ObjectId(), "project_id": str(PROJ), "rule": {"add_in": 1}})
    assert ask(db, "admin", ("GET", "?ask=1", None))[0].json()["status"] == "ready"


def test_an_app_from_before_the_button_sees_what_it_saw():
    assert ask(db_with(held()), "admin", ("GET", "", None))[0].json()["status"] == "ready"


def test_asking_before_a_reading_is_refused_and_keeps_nothing():
    db = db_with()
    got, lst = ask(db, "admin", ("PUT", "/ask", None), ("GET", "?ask=1", None))
    assert got.status_code == 409 and not db[S.ANSWERS].docs and lst.json()["status"] == "not_ready"


@pytest.mark.parametrize("who", ["super", "cp", "other_company", "pm_elsewhere", None])
def test_who_may_not_see_the_drawing_may_not_ask_for_it(who):
    db = db_with(held())
    got = ask(db, who, ("PUT", "/ask", None), ("GET", "?ask=1", None))
    assert not {r.status_code for r in got} - {401, 403, 404} and not db[S.ANSWERS].docs
