"""What somebody with no account can learn from the API, and how hard a
password is to guess."""

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BACKEND), str(Path(__file__).resolve().parent)]

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

import httpx  # noqa: E402
import pytest  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402


LIMITERS = (server.login_failure_limiter, server.login_failure_day_limiter,
            server.login_known_failure_limiter, server.auth_rate_limiter)


@pytest.fixture
def db(monkeypatch):
    d = AsyncFakeDB()
    d.users.docs.append({"_id": ObjectId(), "email": "ann@example.com", "name": "Ann", "role": "admin", "company_id": "co",
                         "password": server.hash_password("right-pw-1"), "account_status": "approved", "is_deleted": False})
    monkeypatch.setattr(server, "db", d)
    # The table of per-route limits has tests of its own.
    monkeypatch.setenv("RATE_LIMITS_DISABLED", "true")
    for limiter in LIMITERS:
        limiter.reset()
    server._login_known_addresses.clear()
    yield d
    for limiter in LIMITERS:
        limiter.reset()
    server._login_known_addresses.clear()


def call(method, path, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
            return await c.request(method, path, **kw)
    return asyncio.run(go())


def login(pw, ip, email="ann@example.com"):
    return call("POST", "/api/auth/login", json={"email": email, "password": pw}, headers={"X-Forwarded-For": ip}).status_code


@pytest.mark.parametrize("path", ["/openapi.json", "/docs", "/redoc"])
def test_the_route_map_is_not_served(path):
    assert call("GET", path).status_code == 404


def test_health_says_up_and_nothing_else(db):
    r = call("GET", "/api/health")
    assert r.status_code == 200 and set(r.json()) == {"status", "timestamp"}


def test_the_findings_are_not_there_for_a_stranger(db):
    assert call("GET", "/api/owner/health").status_code == 404


def test_answers_carry_the_browser_protections(db):
    for r in (call("GET", "/api/health"), call("GET", "/api/nothing")):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["strict-transport-security"]
        csp = r.headers["content-security-policy"]
        assert "https://app.levelog.com" in csp and "http://" not in csp


def test_a_page_never_tells_another_site_its_address(db):
    r = call("GET", "/checkin/some-project/some-tag")
    assert r.headers["content-type"].startswith("text/html") and r.headers["referrer-policy"] == "same-origin"


def test_only_our_own_sites_are_let_in(db):
    for origin in ("https://evil.test", "https://app.levelog.com.evil.test", "null"):
        assert "access-control-allow-origin" not in call("GET", "/api/version", headers={"Origin": origin}).headers
    r = call("GET", "/api/version", headers={"Origin": "https://app.levelog.com"})
    assert r.headers["access-control-allow-origin"] == "https://app.levelog.com"


def test_visitors_do_not_share_one_sign_in_limit(db):
    assert [login("right-pw-1", f"9.9.9.{i}") for i in range(15)] == [200] * 15
    assert 429 in [login("right-pw-1", "9.9.9.200") for _ in range(11)]


def test_the_ninth_tenth_and_eleventh_wrong_password(db):
    for i in range(9):
        assert login("wrong", f"8.8.8.{i}", "Ann@Example.com" if i % 2 else "ann@example.com") == 401
    assert login("right-pw-1", "8.8.1.1") == 200  # after nine she still gets in
    assert login("wrong", "8.8.8.10") == 401  # the tenth
    assert login("wrong", "8.8.8.11") == 429  # the eleventh
    assert login("right-pw-1", "8.8.8.12") == 429
    assert login("wrong", "8.8.8.12", "other@example.com") == 401


def test_an_email_nobody_has_answers_exactly_the_same(db):
    def codes(email, net):
        rs = [call("POST", "/api/auth/login", json={"email": email, "password": "wrong"},
                   headers={"X-Forwarded-For": f"{net}.{i}"}) for i in range(11)]
        return [(r.status_code, r.text) for r in rs]
    with patch.object(server, "verify_password", wraps=server.verify_password) as check:
        nobody = codes("nobody@example.com", "8.8.2")
        assert check.call_count == 10  # the same work, so the time says nothing either
    assert nobody == codes("ann@example.com", "8.8.3")


def test_waiting_out_fifteen_minutes_is_not_a_way_to_keep_guessing(db):
    for _ in range(50):
        server.login_failure_day_limiter.is_allowed("ann@example.com")
    assert login("right-pw-1", "8.8.8.1") == 429


def test_a_customer_is_not_kept_out_by_somebody_elses_guesses(db):
    assert login("right-pw-1", "7.7.7.7") == 200
    for i in range(12):
        login("wrong", f"8.8.8.{i}")
    assert login("right-pw-1", "7.7.7.7") == 200


def test_a_known_address_is_limited_too_and_known_for_a_day(db):
    assert login("right-pw-1", "7.7.7.7") == 200
    for _ in range(29):
        server._login_failed("ann@example.com", "7.7.7.7")
    assert login("wrong", "7.7.7.7") == 401  # the thirtieth
    assert login("right-pw-1", "7.7.7.7") == 429
    server.login_known_failure_limiter.reset()
    assert login("right-pw-1", "7.7.7.7") == 200
    server._login_known_addresses[("ann@example.com", "7.7.7.7")] -= 24 * 3600
    assert login("right-pw-1", "7.7.7.7") == 429


def test_signup_never_takes_a_role_or_a_company_from_the_caller(db):
    r = call("POST", "/api/auth/register", json={"email": "new@example.com", "password": "Str0ng-pass-1", "name": "New",
                                                 "role": "admin", "company_id": "co"})
    assert r.status_code == 200, r.text
    row = next(u for u in db.users.docs if u["email"] == "new@example.com")
    assert (row["role"], row["company_id"], row["account_status"]) == (server.ROLE_DEMO, None, "pending")
