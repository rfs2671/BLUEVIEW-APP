"""A new password ends the sessions opened with the old one, a tablet that is
switched off is signed out, and only Dropbox can speak for Dropbox."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BACKEND), str(Path(__file__).resolve().parent)]

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402

ADMIN, CP, TABLET, PROJ = ObjectId(), ObjectId(), ObjectId(), ObjectId()
OLD, NEW = "old-pass-1", "new-pass-2"
HASH = server.hash_password(OLD)
FRESH = server.REISSUED_TOKEN_HEADER


@pytest.fixture
def db(monkeypatch):
    d = AsyncFakeDB()
    d.companies.docs.append({"_id": ObjectId(), "id": "co", "name": "Co", "is_deleted": False})
    d.projects.docs.append({"_id": PROJ, "name": "Tower", "company_id": "co", "status": "active", "is_deleted": False})
    for _id, email, role in ((ADMIN, "ann@example.com", "admin"), (CP, "carl@example.com", "cp")):
        d.users.docs.append({"_id": _id, "email": email, "name": email, "role": role, "company_id": "co",
                             "password": HASH, "account_status": "approved", "is_deleted": False})
    d.site_devices.docs.append({"_id": TABLET, "username": "gate-1", "password": HASH, "project_id": str(PROJ),
                                "company_id": "co", "is_active": True, "is_deleted": False})
    monkeypatch.setattr(server, "db", d)
    monkeypatch.setenv("RATE_LIMITS_DISABLED", "true")
    limiters = (server.auth_rate_limiter, server.login_failure_limiter, server.login_failure_day_limiter)
    for limiter in limiters:
        limiter.reset()
    yield d
    for limiter in limiters:
        limiter.reset()


def call(method, path, token=None, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
            headers = {**({"Authorization": f"Bearer {token}"} if token else {}), **kw.pop("headers", {})}
            return await c.request(method, path, headers=headers, **kw)
    return asyncio.run(go())


def sign_in(email="ann@example.com", pw=OLD):
    r = call("POST", "/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def me(token):
    return call("GET", "/api/auth/me?ended=1", token)


def aged(token, days=10):
    claims = jwt.decode(token, options={"verify_signature": False})
    claims["iat"] = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    return jwt.encode(claims, server.JWT_SECRET, algorithm=server.JWT_ALGORITHM)


def test_changing_my_password_ends_the_other_session_and_keeps_this_one(db):
    phone, laptop = sign_in(), sign_in()
    r = call("PUT", "/api/auth/password", laptop, json={"current_password": OLD, "new_password": NEW})
    assert r.status_code == 200, r.text
    assert me(phone).status_code == 401
    assert me(r.headers[FRESH]).status_code == 200
    assert me(sign_in(pw=NEW)).status_code == 200


def test_a_token_from_before_this_release_works_until_the_password_changes(db):
    claims = jwt.decode(sign_in(), options={"verify_signature": False})
    del claims["sk"]
    token = jwt.encode(claims, server.JWT_SECRET, algorithm=server.JWT_ALGORITHM)
    assert me(token).status_code == 200
    db.users.docs[0].update(server._new_password_fields(NEW))
    assert me(token).status_code == 401


def test_an_ended_session_is_not_handed_a_new_one(db):
    token = aged(sign_in())
    assert FRESH in me(token).headers
    db.users.docs[0].update(server._new_password_fields(NEW))
    r = me(token)
    assert r.status_code == 401 and FRESH not in r.headers


def test_a_renewed_token_is_still_the_same_session(db):
    db.users.docs[0].update(server._new_password_fields(NEW))
    fresh = me(aged(sign_in(pw=NEW))).headers[FRESH]
    assert me(fresh).status_code == 200
    db.users.docs[0].update(server._new_password_fields(OLD))
    assert me(fresh).status_code == 401


def test_an_admin_setting_a_new_password_signs_that_person_out(db):
    carl = sign_in("carl@example.com")
    ann = sign_in()
    r = call("PUT", f"/api/admin/users/{CP}", ann, json={"name": "Carl"})
    assert r.status_code == 200, r.text
    assert me(carl).status_code == 200  # an ordinary edit changes nothing
    r = call("PUT", f"/api/admin/users/{CP}", ann, json={"password": NEW})
    assert r.status_code == 200, r.text
    assert me(carl).status_code == 401 and me(ann).status_code == 200


@pytest.mark.parametrize("change", [{"is_active": False}, {"is_deleted": True}])
def test_a_tablet_that_is_switched_off_or_removed_is_signed_out(db, change):
    token = aged(sign_in("gate-1"))
    assert me(token).status_code == 200
    db.site_devices.docs[0].update(change)
    r = me(token)
    assert r.status_code == 401 and FRESH not in r.headers


def test_a_tablet_given_a_new_password_is_signed_out(db):
    token, ann = sign_in("gate-1"), sign_in()
    r = call("PUT", f"/api/admin/site-devices/{TABLET}", ann, json={"device_name": "Gate"})
    assert r.status_code == 200 and me(token).status_code == 200
    r = call("PUT", f"/api/admin/site-devices/{TABLET}", ann, json={"password": NEW})
    assert r.status_code == 200, r.text
    assert me(token).status_code == 401
    assert me(sign_in("gate-1", NEW)).status_code == 200


def test_the_app_is_told_in_words_it_knows(db):
    """The text frontend/src/utils/sessionSurvival.js compares with. An app that
    does not know it deletes unsent work on a 401 from /auth/me, so it gets a
    503 there and a 401 everywhere else."""
    token = sign_in()
    db.users.docs[0].update(server._new_password_fields(NEW))
    assert me(token).json()["detail"] == "Session ended"
    js = (BACKEND.parent / "frontend/src/utils/sessionSurvival.js").read_text(encoding="utf-8")
    assert "detail === 'Session ended'" in js
    assert call("GET", "/api/auth/me", token).status_code == 503
    photo = {"data": {"activity_id": "a", "photo_id": "p"}, "files": {"file": ("p.jpg", b"x", "image/jpeg")}}
    assert call("POST", "/api/logbooks/x/activity-photo", token, **photo).status_code == 503
    assert call("POST", "/api/logbooks/x/activity-photo?ended=1", token, **photo).status_code == 401
    r = call("GET", "/api/projects", token)
    assert (r.status_code, r.json()["detail"]) == (401, "Session ended")


@pytest.mark.parametrize("path, extra", [("/api/admin/users", {"role": "cp"}), ("/api/owner/admins", {"company_name": "Co"})])
def test_adding_a_removed_person_again_does_not_revive_the_old_phone(db, path, extra):
    email = "carl@example.com"
    row = db.users.docs[1]
    if "owner" in path:
        row["role"] = "admin"
        row["company_id"] = str(db.companies.docs[0]["_id"])
        db.users.docs[0]["is_platform_operator"] = True
    phone = sign_in(email)
    boss = sign_in()
    row.update({"is_deleted": True, "deleted_at": datetime.now(timezone.utc)})
    r = call("POST", path, boss, json={"email": email, "name": "Carl", "password": "An0ther-Str0ng!pw",
                                       "company_id": "co", **extra})
    assert r.status_code == 200, r.text
    assert not row.get("is_deleted") and row["_id"] == CP, "the old account was not the one restored"
    assert me(phone).status_code == 401


def test_a_tablet_added_again_under_the_same_name_can_sign_in(db):
    db.site_devices.docs[0]["is_deleted"] = True
    again = {**db.site_devices.docs[0], "_id": ObjectId(), "is_deleted": False}
    db.site_devices.docs.append(again)
    r = me(sign_in("gate-1"))
    assert r.status_code == 200 and r.json()["id"] == str(again["_id"])


def test_a_removed_tablet_cannot_sign_in(db):
    db.site_devices.docs[0]["is_deleted"] = True
    r = call("POST", "/api/auth/login", json={"email": "gate-1", "password": OLD})
    assert r.status_code == 401


def test_the_session_key_is_never_sent_to_anyone(db):
    for row in (*db.users.docs, *db.site_devices.docs):
        row["session_key"] = "KEEP-ME-HERE"
    ann, gate = sign_in(), sign_in("gate-1")
    for path, token in (("/api/auth/me?ended=1", ann), ("/api/auth/me?ended=1", gate), ("/api/admin/users", ann),
                        (f"/api/admin/users/{CP}", ann), ("/api/admin/site-devices", ann),
                        (f"/api/admin/site-devices/{TABLET}", ann), (f"/api/projects/{PROJ}/site-devices", ann)):
        r = call("GET", path, token)
        assert r.status_code == 200, (path, r.text)
        assert "KEEP-ME-HERE" not in r.text and "session_key" not in r.text, path


def test_editing_an_admin_returns_no_secret(db):
    db.users.docs[0]["is_platform_operator"] = True
    r = call("PUT", f"/api/owner/admins/{ADMIN}", sign_in(), json={"password": "An0ther-Str0ng!pw"})
    assert r.status_code == 200, r.text
    assert "session_key" not in r.text and '"password"' not in r.text


def test_every_hashed_password_is_a_new_account_or_goes_through_the_helper():
    """A new password on an EXISTING account must also end its sessions. Outside
    the helper, hash_password( may appear only where an account is made. A new
    place fails here until somebody has decided which of the two it is."""
    import ast
    tree = ast.parse((BACKEND / "server.py").read_text(encoding="utf-8"))
    found = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = sum(isinstance(c, ast.Call) and getattr(c.func, "id", "") == "hash_password" for c in ast.walk(fn))
            if n:
                found[fn.name] = n
    assert found == HASHED_WHERE_ACCOUNTS_ARE_MADE


HASHED_WHERE_ACCOUNTS_ARE_MADE = {
    "_new_password_fields": 1,                   # the helper
    "_no_account_hash": 1,                       # nobody's: sign-in compares with it
    "register": 1, "create_admin_user": 1, "create_admin_with_company": 1, "owner_add_company_admin": 1,
    "create_site_device": 1, "create_project_site_device": 1,
    "startup_event": 4,                          # the first accounts of an empty database
}


# ── Dropbox ──────────────────────────────────────────────────────────────


def test_the_text_in_a_dropbox_link_is_shown_and_never_run(db):
    r = call("GET", "/api/dropbox/callback", params={"error": "<script>alert(1)</script><img src=x onerror=alert(2)>"})
    assert "<script>alert" not in r.text and "<img" not in r.text and "&lt;script&gt;" in r.text


def test_what_dropbox_answers_is_shown_and_never_run(db, monkeypatch):
    class Dropbox:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k):
            return httpx.Response(400, json={"error_description": "<img src=x onerror=alert(1)>"})
    monkeypatch.setattr(server, "ServerHttpClient", Dropbox)
    state = jwt.encode({"user_id": str(ADMIN)}, server.JWT_SECRET, algorithm=server.JWT_ALGORITHM)
    r = call("GET", "/api/dropbox/callback", params={"code": "c", "state": state})
    assert r.status_code == 200 and "<img" not in r.text and "&lt;img" in r.text


NOTICE = json.dumps({"list_folder": {"accounts": ["dbid:1"]}}).encode()


def notice(signature=None, body=NOTICE):
    return call("POST", "/api/dropbox/webhook", content=body,
                headers={"X-Dropbox-Signature": signature} if signature is not None else {})


def sign(body, key="s3cret"):
    return hmac.new(key.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def synced(db, monkeypatch):
    monkeypatch.setattr(server, "DROPBOX_APP_SECRET", "s3cret")
    db.dropbox_connections.docs.append({"_id": ObjectId(), "company_id": "co", "account_id": "dbid:1"})
    db.projects.docs[0]["dropbox_folder_path"] = "/plans"
    started = []

    async def sync(*a):
        started.append(a)
    monkeypatch.setattr(server, "_sync_project_to_r2", sync)
    return started


def test_a_signed_notice_starts_the_sync(synced):
    assert notice(sign(NOTICE)).status_code == 200
    assert synced == [(str(PROJ), "co", "/plans")]


def test_anything_else_starts_nothing(synced):
    for signature in (None, "", "0" * 64, sign(NOTICE, "other"), sign(b"{}"), "\u00e9".encode("latin-1")):
        assert notice(signature).status_code == 403
    assert synced == []


def test_with_no_secret_nothing_is_accepted(synced, monkeypatch):
    monkeypatch.setattr(server, "DROPBOX_APP_SECRET", "")
    assert notice(sign(NOTICE, "")).status_code == 403
    assert synced == []


def test_dropbox_can_still_check_the_address(db):
    r = call("GET", "/api/dropbox/webhook", params={"challenge": "abc"})
    assert r.text == "abc" and r.headers["content-type"].startswith("text/plain")
