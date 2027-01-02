"""One company cannot read another's records, and an email carries only text.

Project reads follow the project's company, as the other project routes do.
Email bodies escape the values they carry, and recipient lists are checked.

Requests go through server.app over ASGI with the real dependencies. Only the
database is replaced, and nothing is sent.
"""

import asyncio
import os
import sys
import types
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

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
from lib import email_templates, renewal_digest  # noqa: E402

CO_A, CO_B, PROJ, OTHER_PROJ, EVENT, GATE_EVENT, ODD_EVENT, LOGBOOK = (ObjectId() for _ in range(8))
DAY = "2026-12-01"
GATE_DOC = server.preshift_affirmation_document_id(PROJ, DAY)
LINK = '<a href="https://evil.example">Reset your password</a>'
USERS = {name: ObjectId() for name in ("owner", "mate", "stranger", "contractor", "gone")}


@pytest.fixture
def db():
    d, now = AsyncFakeDB(), datetime.now(timezone.utc)
    live = {"is_deleted": False}
    d.projects.docs += [
        {"_id": PROJ, "company_id": str(CO_A), "name": "Tower", "status": "active", **live},
        {"_id": OTHER_PROJ, "company_id": str(CO_B), "name": "Annex", "status": "active", **live}]
    for _id, kind, doc in ((EVENT, "logbook", str(LOGBOOK)),
                           (GATE_EVENT, server.PRESHIFT_AFFIRMATION_DOC_TYPE, GATE_DOC),
                           (ODD_EVENT, "something_else", "x")):
        d.signature_events.docs.append({"_id": _id, "document_type": kind, "document_id": doc,
                                        "version": 1, "content_snapshot": {}, "signer": {"name": "S"},
                                        "timestamp": now, **live})
    d.logbooks.docs.append({"_id": LOGBOOK, "project_id": str(PROJ), "company_id": str(CO_A),
                            "log_type": "daily_jobsite", "date": DAY, **live})
    d.risk_scores.docs.append({"_id": ObjectId(), "project_id": str(PROJ), "calculated_at": now,
                               "model_version": server._stat_engine.MODEL_VERSION})
    for name, company, jobs, gone in (("owner", CO_A, [], False), ("mate", CO_A, [], False),
                                      ("stranger", CO_B, [], False),
                                      ("contractor", CO_B, [str(PROJ)], False),
                                      ("gone", CO_A, [], True)):
        d.users.docs.append({"_id": USERS[name], "email": f"{name}@example.com", "name": name,
                             "role": "admin", "company_id": str(company), "assigned_projects": jobs,
                             "account_status": "approved", "is_deleted": gone})
    pdf = types.ModuleType("weasyprint")
    pdf.HTML = lambda string: types.SimpleNamespace(write_pdf=lambda: b"%PDF")
    with patch.object(server, "db", d), patch.dict(sys.modules, weasyprint=pdf), \
            patch.object(server, "generate_single_logbook_html", AsyncMock(return_value="<p>x</p>")), \
            patch.object(server, "_logbook_flag_enabled_for", AsyncMock(return_value=True)):
        yield d


def call(who, method, path, **kw):
    headers = {"Authorization": "Bearer " + server.create_token(
        str(USERS[who]), f"{who}@example.com", "admin")}

    async def go():
        t = httpx.ASGITransport(app=server.app)
        async with httpx.AsyncClient(transport=t, base_url="http://t") as c:
            return await c.request(method, path, headers=headers, **kw)
    return asyncio.run(go())


READS = [
    f"/api/signature-events/{EVENT}", f"/api/signature-events/{GATE_EVENT}",
    f"/api/signature-events/document/logbook/{LOGBOOK}",
    f"/api/signature-events/verify/logbook/{LOGBOOK}",
    f"/api/signature-events/document/{server.PRESHIFT_AFFIRMATION_DOC_TYPE}/{GATE_DOC}",
    f"/api/signature-events/verify/{server.PRESHIFT_AFFIRMATION_DOC_TYPE}/{GATE_DOC}",
    f"/api/reports/logbook/{LOGBOOK}/pdf",
    *(f"/api/projects/{PROJ}/{p}" for p in (
        "risk-score", "risk-score/history", "defcon-status", "peer-cohort",
        "recent-complaint-buckets", "logbook/audit", "logbook/missing",
        "logbook/deficiencies", "logbook/attestations", "logbook/export"))]


@pytest.mark.parametrize("path", READS, ids=range(len(READS)))
def test_another_company_is_refused(db, path):
    r = call("stranger", "GET", path)
    assert r.status_code == 403, f"{path}: {r.status_code} {r.text[:120]}"


@pytest.mark.parametrize("who", ["owner", "contractor"])
@pytest.mark.parametrize("path", READS, ids=range(len(READS)))
def test_the_company_and_an_assigned_contractor_still_read(db, path, who):
    r = call(who, "GET", path)
    assert r.status_code == 200, f"{path}: {r.status_code} {r.text[:120]}"


def test_a_signature_on_a_closed_job_stays_readable(db):
    db.projects.docs[0].update(status="completed", is_deleted=True)
    db.logbooks.docs[0]["is_deleted"] = True
    assert call("owner", "GET", READS[0]).status_code == 200
    assert call("stranger", "GET", READS[0]).status_code == 403


def test_an_event_on_an_unknown_kind_of_document_is_not_served(db):
    assert call("owner", "GET", f"/api/signature-events/{ODD_EVENT}").status_code == 404


@pytest.mark.parametrize("project,ok", [(PROJ, True), (OTHER_PROJ, False)])
def test_a_site_tablet_prints_its_own_jobs_logbook_only(db, project, ok):
    device = {"id": "dev", "role": "site_device", "site_mode": True, "project_id": str(project)}
    coro = server.get_single_logbook_pdf(str(LOGBOOK), current_user=device, _approved=device)
    if ok:
        assert asyncio.run(coro).body == b"%PDF"
    else:
        with pytest.raises(server.HTTPException) as e:
            asyncio.run(coro)
        assert e.value.status_code == 403


# ── emails ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("trigger", sorted(email_templates.TRIGGER_RENDERERS))
def test_no_template_carries_markup_from_a_value(trigger):
    ctx = {k: LINK for k in ("recipient_name", "project_name", "project_address", "permit_job_number",
                             "permit_work_type", "current_expiration", "new_expiration", "report_date",
                             "title")}
    ctx.update(lines=[LINK], action_link='https://x.example/"><script>', days_until_expiry=7)
    _, html, _ = email_templates.render_for_trigger(trigger, ctx)
    assert "evil.example" in html, "the value should be shown, as text"
    assert LINK not in html and "<script>" not in html and "&amp;lt;" not in html


def test_the_renewal_digest_escapes_the_company():
    alert = types.SimpleNamespace(kind=renewal_digest.AlertKind.PERMIT_1YR, threshold_days=5, days=5,
                                  expiry_label="Permit", expiry_date=DAY, permit_job_number=LINK,
                                  project_name=LINK)
    assert LINK not in renewal_digest.digest_html([alert], LINK)


def test_the_dob_alert_is_text(db):
    sent = AsyncMock(return_value={"status": "sent"})
    with patch("lib.notifications.send_notification", sent), patch.object(server, "RESEND_API_KEY", "x"), \
            patch.object(server, "_critical_dob_alert_recipients", AsyncMock(return_value=["a@example.com"])):
        asyncio.run(server._send_critical_dob_alert(
            {"_id": PROJ, "company_id": str(CO_A), "name": LINK},
            {"ai_summary": LINK, "next_action": LINK, "record_type": "violation"}, event="new"))
    assert LINK not in sent.call_args.kwargs["html"] and LINK in sent.call_args.kwargs["text"]


def note(who, recipients):
    sent = AsyncMock(return_value={"status": "sent"})
    with patch("lib.notifications.send_notification", sent), \
            patch.object(server, "_generate_annotation_screenshot", AsyncMock()), \
            patch.object(server.asyncio, "sleep", AsyncMock()):
        r = call(who, "POST", "/api/annotations", json={
            "project_id": str(PROJ), "file_id": "f", "comment": LINK, "recipients": recipients})
    assert r.status_code == 200, r.text
    return r.json(), [c.kwargs for c in sent.call_args_list]


def test_a_plan_note_reaches_only_people_on_the_job_and_is_text(db):
    saved, mails = note("owner", [str(i) for i in USERS.values()])
    assert sorted(m["recipient"] for m in mails) == ["contractor@example.com", "mate@example.com"]
    assert all(LINK not in m["html"] for m in mails)
    assert str(USERS["stranger"]) not in saved["recipients"]


def test_a_reply_is_text(db):
    saved, _ = note("owner", [str(USERS["mate"])])
    sent = AsyncMock(return_value={"status": "sent"})
    with patch("lib.notifications.send_notification", sent):
        asyncio.run(server._send_reply_notification(
            saved, {"id": "t", "user_id": str(USERS["mate"]), "message": LINK}))
    assert LINK not in sent.call_args.kwargs["html"]


# ── the daily report's address list ─────────────────────────────────────────

def save_list(emails):
    return call("owner", "PUT", f"/api/projects/{PROJ}/report-settings", json={"report_email_list": emails})


def many(n):
    return [f"v{i}@example.com" for i in range(n)]


@pytest.mark.parametrize("bad", ["not an address", "a@b", LINK, "a@example.com, b@example.com"])
def test_a_bad_address_is_refused_and_nothing_is_saved(db, bad):
    assert save_list(["ok@example.com", bad]).status_code == 422
    assert not db.projects.docs[0].get("report_email_list")


def test_a_list_is_cleaned_and_capped(db):
    r = save_list([" Bank@Example.com ", "bank@example.com", ""])
    assert r.status_code == 200 and r.json()["report_email_list"] == ["bank@example.com"]
    assert save_list(many(server.REPORT_EMAIL_LIST_MAX)).status_code == 200
    assert save_list(many(server.REPORT_EMAIL_LIST_MAX + 1)).status_code == 422


def test_an_old_list_can_still_be_trimmed(db):
    """The app sends the whole list back to remove one address."""
    db.projects.docs[0]["report_email_list"] = ["broken", *many(40)]
    assert save_list(["broken", *many(39)]).status_code == 200
    assert save_list(many(39)).status_code == 200
    assert save_list([*many(39), "new@example.com"]).status_code == 422


@pytest.mark.parametrize("emails", [["not an address"], [f"p{i}@example.com" for i in range(26)]])
def test_a_refused_project_edit_leaves_the_trade_list_alone(db, emails):
    """The trades are saved in a write of their own, so the addresses have to
    be judged before it: a 422 means nothing changed."""
    before = [{"id": "t1", "trade": "Concrete", "company": "Ames", "status": "active"}]
    db.projects.docs[0]["trade_assignments"] = [dict(r) for r in before]
    r = call("owner", "PUT", f"/api/projects/{PROJ}", json={
        "trade_assignments": [{"trade": "Steel", "company": "Beta"}],
        "report_email_list": emails})
    assert r.status_code == 422, r.text
    assert db.projects.docs[0]["trade_assignments"] == before
    assert not db.projects.docs[0].get("report_email_list")


def test_the_project_edit_applies_the_same_check(db):
    r = call("owner", "PUT", f"/api/projects/{PROJ}", json={"report_email_list": ["not an address"]})
    assert r.status_code == 422, r.text[:200]
