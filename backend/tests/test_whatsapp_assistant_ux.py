"""WhatsApp UX after the Phase 2 test.

  * Group names are WhatsApp subjects, fetched and stored; a raw …@g.us id is
    never returned for display ("Unnamed group" instead).
  * One config, read the same way by the app and the bot.
  * A switch that is off removes the facts from the agent's context too.
  * Per-project send window: Anytime (default) / Work hours / Custom; outside
    it alerts and the GC-group question wait for its start.
  * Reactions instead of filler: ✅ for "done N", 👍 for a discarded
    checklist, 🙏 / ❤️ for thanks / praise; a slow answer gets "typing…",
    never a 👀 (removed Oct 27, 2026). A failed
    reaction falls back to the old text; never both.
  * The bot names a job by its address; only linkers may unlink.
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only")

from fastapi import HTTPException  # noqa: E402

import server  # noqa: E402
from lib import wa_gc, wa_groups, wa_react  # noqa: E402
from tests._fake_mongo import FakeDb  # noqa: E402
from tests.test_whatsapp_phase0_security import (  # noqa: E402
    BOT_NUMBER, CO_A, GROUP, PROJ_A, _Db, _group_row, _payload,
)
from tests.test_whatsapp_gc_alerts import (  # noqa: E402
    ADMIN, NOON, PM, _Ctx, _confirm, _group_sends, _no_ai, _run as _arun,
    _violation, _world,
)


def _run(coro):
    return asyncio.run(coro)


# ══════════════════════════════════════════════════════════════════════════
# Group names
# ══════════════════════════════════════════════════════════════════════════

class GroupNames(unittest.TestCase):

    def test_an_id_is_never_a_name(self):
        for raw in ("120363424969499174@g.us", "120363424969499174", "", None,
                    "  ", "15551234567@c.us"):
            self.assertFalse(wa_groups.is_real_name(raw), raw)
            self.assertEqual(wa_groups.display_name(raw), "Unnamed group")
        self.assertEqual(wa_groups.display_name(" Main St GC "), "Main St GC")

    def _db(self, **row):
        return FakeDb(whatsapp_groups=[{"_id": "g1", "wa_group_id": GROUP,
                                         "project_id": "proj_a", "company_id": CO_A,
                                         "active": True, **row}],
                      # The group list is a job's page, so the job exists.
                      projects=[{"_id": "proj_a", "company_id": CO_A}],
                      whatsapp_messages=[
                          {"group_id": GROUP, "sender": "15550001111", "body": "hi"},
                          {"group_id": GROUP, "sender": "bot", "body": "hello"}])

    def test_a_missing_name_is_fetched_stored_and_shown(self):
        db = self._db()
        calls = []

        async def subject(gid):
            calls.append(gid)
            return "Main St GC"
        with patch.object(server, "db", db), \
                patch.object(server, "_fetch_group_subject", subject):
            out = _run(server.whatsapp_get_groups(
                "proj_a", {"id": "u", "company_id": CO_A, "role": "admin"}))
        self.assertEqual(calls, [GROUP])
        self.assertEqual((out[0]["group_name"], out[0]["has_name"]), ("Main St GC", True))
        self.assertEqual(db.whatsapp_groups.rows[0]["group_name"], "Main St GC")
        self.assertEqual(out[0]["message_count"], 1)          # the bot's row is not counted

    def test_unknown_subject_shows_unnamed_and_is_not_retried_within_the_hour(self):
        db = self._db(group_name=GROUP)                       # an id stored as the name
        calls = []

        async def nothing(gid):
            calls.append(gid)
            return ""
        with patch.object(server, "db", db), \
                patch.object(server, "_fetch_group_subject", nothing):
            out = _run(server.whatsapp_get_groups(
                "proj_a", {"id": "u", "company_id": CO_A, "role": "admin"}))
            _run(server.whatsapp_get_groups(
                "proj_a", {"id": "u", "company_id": CO_A, "role": "admin"}))
        self.assertEqual(out[0]["group_name"], "Unnamed group")
        self.assertNotIn("@g.us", out[0]["group_name"])
        self.assertEqual(len(calls), 1)                       # once an hour, not every read

    def test_a_numeric_subject_is_a_name(self):
        for name in ("123", "100-102", "2024"):
            self.assertTrue(wa_groups.is_real_name(name), name)
            self.assertEqual(wa_groups.display_name(name), name)
        for raw in ("120363424969499174", "15551234567-1600000000",
                    "120363424969499174@g.us"):
            self.assertFalse(wa_groups.is_real_name(raw), raw)

    def test_a_slow_waapi_never_holds_a_read_past_the_deadline(self):
        """Lookups run together under one deadline; a list read answers
        with Unnamed group instead of waiting on WaAPI (Codex P1)."""
        import time
        rows = [{"wa_group_id": f"12036300000000000{i}@g.us"} for i in range(10)]
        db = FakeDb(whatsapp_groups=[dict(r) for r in rows])

        async def slow(gid):
            await asyncio.sleep(30)
            return "Too late"
        start = time.monotonic()
        with patch.object(server, "db", db), \
                patch.object(server, "_fetch_group_subject", slow), \
                patch.object(wa_groups, "NAME_FETCH_DEADLINE_SECONDS", 0.2):
            out = _run(server._ensure_group_names(rows))
        self.assertLess(time.monotonic() - start, 2.0)
        self.assertTrue(all(not wa_groups.is_real_name(r.get("group_name")) for r in out))
        # Not marked as checked, so the next read tries again.
        self.assertFalse(any("name_checked_at" in r for r in db.whatsapp_groups.rows))

    def test_lookups_run_together(self):
        import time
        rows = [{"wa_group_id": f"12036300000000000{i}@g.us"} for i in range(5)]

        async def half_second(gid):
            await asyncio.sleep(0.3)
            return f"Group {gid[-6:-5]}"
        start = time.monotonic()
        with patch.object(server, "db", FakeDb()), \
                patch.object(server, "_fetch_group_subject", half_second):
            out = _run(server._ensure_group_names(rows))
        self.assertLess(time.monotonic() - start, 1.0)        # not 5 x 0.3 s
        self.assertTrue(all(wa_groups.is_real_name(r["group_name"]) for r in out))

    def test_lookups_per_read_are_capped(self):
        rows = [{"wa_group_id": f"{i}@g.us"} for i in range(25)]
        calls = []

        async def subject(gid):
            calls.append(gid)
            return ""
        with patch.object(server, "db", FakeDb()), \
                patch.object(server, "_fetch_group_subject", subject):
            _run(server._ensure_group_names(rows))
        self.assertEqual(len(calls), wa_groups.NAME_FETCH_LIMIT)

    def test_an_unnamed_group_is_never_the_auto_pick(self):
        db = _world()
        db.whatsapp_groups.rows[0]["group_name"] = ""          # "Main St Project" unknown
        with _Ctx(db=db):
            async def nothing(gid):
                return ""
            with patch.object(server, "_fetch_group_subject", nothing):
                r = _run(server._gc_propose_tick(NOON))
        self.assertEqual(r["asked"], 0)


# ══════════════════════════════════════════════════════════════════════════
# One config for app and bot
# ══════════════════════════════════════════════════════════════════════════

class OneConfig(unittest.TestCase):

    def test_a_partial_features_dict_reads_like_the_app_shows(self):
        cfg = server._effective_bot_config({"features": {"who_on_site": False}})
        self.assertEqual(cfg["features"]["who_on_site"], False)
        self.assertEqual(cfg["features"]["plan_queries"], True)      # was False in the bot
        self.assertEqual(cfg["features"]["address_mode"], "loose")   # was "strict" in the bot
        self.assertNotIn("cross_project_summary", cfg)

    def test_the_dead_key_is_accepted_and_ignored(self):
        db = FakeDb(whatsapp_groups=[_group_row(CO_A, "proj_a", _id="g1")])
        with patch.object(server, "db", db):
            out = _run(server.whatsapp_update_group_config(
                "g1", {"bot_enabled": True, "cross_project_summary": True},
                {"id": "u", "company_id": CO_A, "role": "admin"}))
        self.assertNotIn("cross_project_summary", out["bot_config"])
        self.assertNotIn("bot_config.cross_project_summary",
                         str(db.whatsapp_groups.rows[0]))


class TheContextFollowsTheSwitches(unittest.TestCase):

    def _ctx(self, features):
        db = _Db(projects=[PROJ_A], companies=[{"_id": CO_A, "name": "A GC"}])
        with patch.object(server, "db", db):
            return _run(server._agent_context_block(
                "proj_a", features, "loose", company_id=CO_A))

    def test_off_means_the_facts_are_gone_too(self):
        on = self._ctx({"who_on_site": True, "open_items": True, "dob_status": True})
        off = self._ctx({"who_on_site": False, "open_items": False, "dob_status": False})
        self.assertIn("OPEN ITEMS", on)
        self.assertIn("PERMITS", on)
        for word in ("ROSTER", "LAST WORKING DAY", "OPEN ITEMS", "PERMITS"):
            self.assertNotIn(word, off)
        self.assertIn("PROJECT:", off)


# ══════════════════════════════════════════════════════════════════════════
# Send window
# ══════════════════════════════════════════════════════════════════════════

def ET(h, m=0):
    """h:m New York time (EDT, UTC-4) on 2026-10-07."""
    return datetime(2026, 10, 7, tzinfo=timezone.utc) + timedelta(hours=h + 4, minutes=m)


class TheSendWindow(unittest.TestCase):

    def test_modes(self):
        self.assertTrue(wa_gc.in_send_window(ET(3), None))                    # default anytime
        self.assertTrue(wa_gc.in_send_window(ET(3), {"mode": "anytime"}))
        work = {"mode": "work_hours"}
        self.assertFalse(wa_gc.in_send_window(ET(6, 59), work))
        self.assertTrue(wa_gc.in_send_window(ET(7), work))
        self.assertTrue(wa_gc.in_send_window(ET(18, 59), work))
        self.assertFalse(wa_gc.in_send_window(ET(19), work))
        night = {"mode": "custom", "start": "22:00", "end": "06:00"}
        self.assertTrue(wa_gc.in_send_window(ET(23), night))
        self.assertTrue(wa_gc.in_send_window(ET(5, 59), night))
        self.assertFalse(wa_gc.in_send_window(ET(12), night))

    def test_validation(self):
        self.assertIsNone(wa_gc.clean_send_window({"mode": "custom", "start": "07:00",
                                                   "end": "07:00"}))
        self.assertIsNone(wa_gc.clean_send_window({"mode": "custom", "start": "25:00",
                                                   "end": "07:00"}))
        self.assertIsNone(wa_gc.clean_send_window({"mode": "soon"}))
        self.assertEqual(wa_gc.clean_send_window({"mode": "work_hours", "start": "x"})["mode"],
                         "work_hours")

    def test_alerts_wait_for_the_window_then_go(self):
        db = _world()
        with _Ctx(db=db) as c, _no_ai():
            _confirm()
            _run(server._set_whatsapp_project_fields(
                "proj_a", CO_A, {"send_window": {"mode": "work_hours"}}))
            _arun(server._gc_alerts_tick(ET(12)))                 # baseline
            db.dob_logs.rows.append(_violation("50"))
            r = _arun(server._gc_alerts_tick(ET(22)))             # 10 PM: held
            self.assertEqual((r["held"], len(_group_sends(c))), (1, 0))
            self.assertIsNone(_run(db[server.WA_LEDGER].find_one(
                {"_id": wa_gc.ledger_id("proj_a", "violation", "50")})))
            _arun(server._gc_alerts_tick(ET(7) + timedelta(days=1)))   # 7 AM
            self.assertEqual(len(_group_sends(c)), 1)

    def test_the_question_waits_too(self):
        from tests.test_whatsapp_phase1_foundations import ADMIN_PHONE, _start
        with _Ctx(db=_world()) as c:
            _start(ADMIN_PHONE)
            _run(server._set_whatsapp_project_fields(
                "proj_a", CO_A, {"send_window": {"mode": "custom",
                                                  "start": "08:00", "end": "17:00"}}))
            self.assertEqual(_run(server._gc_propose_tick(ET(20)))["asked"], 0)
            self.assertEqual(_run(server._gc_propose_tick(ET(8)))["asked"], 1)

    def test_the_setting_is_admin_only_and_validated(self):
        with _Ctx(db=_world()):
            out = _run(server.patch_project_whatsapp_alerts(
                "proj_a", {"send_window": {"mode": "custom", "start": "06:30",
                                           "end": "15:00"}}, ADMIN))
            self.assertEqual(out["send_window"],
                             {"mode": "custom", "start": "06:30", "end": "15:00"})
            for bad in ({"send_window": {"mode": "custom", "start": "06:30",
                                          "end": "06:30"}},
                        {"send_window": "anytime"}):
                with self.assertRaises(HTTPException) as e:
                    _run(server.patch_project_whatsapp_alerts("proj_a", bad, ADMIN))
                self.assertEqual(e.exception.status_code, 422)
            with self.assertRaises(HTTPException) as e:
                _run(server.patch_project_whatsapp_alerts(
                    "proj_a", {"send_window": {"mode": "anytime"}}, PM))
            self.assertEqual(e.exception.status_code, 403)
            fresh = _run(server.get_project_whatsapp_settings("proj_a", ADMIN))
            self.assertEqual(fresh["send_window"]["mode"], "custom")


# ══════════════════════════════════════════════════════════════════════════
# Reactions instead of filler
# ══════════════════════════════════════════════════════════════════════════

class Reactions(unittest.TestCase):

    def test_the_map_is_fixed(self):
        self.assertEqual(wa_react.REACTIONS, {
            "done": "👍", "complete": "✅", "saved": "📌",
            "thanks": "🙏", "praise": "❤️"})

    def test_only_a_bare_thanks_or_compliment_counts(self):
        for body, want in (("thanks", "thanks"), ("Thank you Levelog!", "thanks"),
                           ("great job", "praise"), ("you're the best", "praise"),
                           ("thanks, who's on site?", None),
                           ("great, now send A-101", None), ("ok", None),
                           ("who is on site", None)):
            self.assertEqual(wa_react.social_reaction(body), want, body)

    def _process(self, db, body, *, react_ok=True, agent_reply="answer",
                 agent_delay=0.0, msg_id="M1", reply_to_bot=False, typing=None):
        sent, reactions, agent_calls = [], [], []
        typing = [] if typing is None else typing

        async def type_(chat, on=True):
            typing.append((chat, on))
            return True

        async def send(chat, text, reply_to=None, **kw):
            sent.append(text)
            return {"ok": True}

        async def react(chat, mid, emoji):
            reactions.append((mid, emoji))
            return react_ok

        async def agent(**kw):
            agent_calls.append(kw)
            if agent_delay:
                await asyncio.sleep(agent_delay)
            return agent_reply

        async def no_detect(*a, **k):
            return None
        with patch.object(server, "db", db), \
                patch.object(server, "send_whatsapp_message", send), \
                patch.object(server, "_react_to_message", react), \
                patch.object(server, "_run_group_agent", agent), \
                patch.object(server, "_detect_material_request", no_detect), \
                patch.object(server, "_wa_typing", type_), \
                patch.object(server, "DM_TYPING_EVERY_SECONDS", 0.02), \
                patch.dict(os.environ, {"WAAPI_DISPLAY_NUMBER": BOT_NUMBER}):
            p = _payload(body, msg_id=msg_id)
            if reply_to_bot:
                # Tapped reply on the bot's checklist.
                p["data"]["message"]["_data"] = {"quotedMsg": {
                    "type": "chat", "fromMe": True, "body": "Checklist: 1. Clean up 2. Order rebar"}}
            _run(server._process_whatsapp_message(p))
        return sent, reactions, agent_calls

    def _db(self, **extra):
        return _Db(projects=[PROJ_A], whatsapp_groups=[_group_row(CO_A, "proj_a")],
                   **extra)

    def _checklist_db(self):
        return self._db(whatsapp_checklists=[{
            "_id": "cl1", "group_id": GROUP, "company_id": CO_A,
            "project_id": "proj_a", "generated_at": datetime.now(timezone.utc),
            "items": [{"text": "Clean up"}, {"text": "Order rebar"}]}])

    def test_done_n_reacts_with_a_check_and_sends_no_text(self):
        db = self._checklist_db()
        sent, reactions, _ = self._process(db, "done 2")
        self.assertEqual(reactions, [(f"false_{GROUP}_M1", "✅")])
        self.assertEqual(sent, [])
        self.assertTrue(db.whatsapp_checklists.rows[0]["items"][1]["completed"])

    def test_done_n_is_the_checklists_while_one_is_open_today(self):
        # Follow-up to #759: a punch item #2 assigned to this very sender
        # does not take "done 2" while today's checklist is open.
        from tests.test_whatsapp_phase0_security import HUMAN
        db = self._checklist_db()
        db.punch_items.rows.append({"_id": "proj_a:P-A-2", "pid": "P-A-2", "seq": 2, "status": "open",
                                    "project_id": "proj_a", "assignee": {"jid": f"{HUMAN}@c.us"}})
        sent, reactions, _ = self._process(db, "done 2")
        self.assertTrue(db.whatsapp_checklists.rows[0]["items"][1]["completed"])
        self.assertEqual(db.punch_items.rows[0]["status"], "open")
        # Not marked for the punch item: the attention run leaves it alone.
        (stored,) = [m for m in db.whatsapp_messages.rows if m.get("body") == "done 2"]
        self.assertNotIn("done_for", stored)

    def test_done_n_with_no_checklist_today_is_left_to_the_punch_item(self):
        from tests.test_whatsapp_phase0_security import HUMAN
        db = self._checklist_db()
        db.whatsapp_checklists.rows[0]["generated_at"] = datetime.now(timezone.utc) - timedelta(days=2)
        db.punch_items.rows.append({"_id": "proj_a:P-A-2", "pid": "P-A-2", "seq": 2, "status": "open",
                                    "project_id": "proj_a", "assignee": {"jid": f"{HUMAN}@c.us"}})
        sent, reactions, _ = self._process(db, "done 2")
        self.assertNotIn("completed", db.whatsapp_checklists.rows[0]["items"][1])   # not the old list
        self.assertEqual((sent, reactions), ([], []))                              # the punch run's
        (stored,) = [m for m in db.whatsapp_messages.rows if m.get("body") == "done 2"]
        self.assertEqual(stored["done_for"], "punch")                              # decided once

    def test_a_failed_reaction_falls_back_to_the_text_never_both(self):
        """As a reply to the bot's checklist: the bot may speak."""
        sent, reactions, _ = self._process(self._checklist_db(), "done 2", react_ok=False,
                                           reply_to_bot=True)
        self.assertEqual(len(reactions), 1)
        self.assertEqual(len(sent), 1)
        self.assertIn("marked complete", sent[0])

    def test_unaddressed_a_failed_reaction_says_nothing(self):
        """Oct 11 ruling: no wake word and no reply to the bot -- no text."""
        db = self._checklist_db()
        sent, reactions, _ = self._process(db, "done 2", react_ok=False)
        self.assertEqual((len(reactions), sent), (1, []))
        self.assertTrue(db.whatsapp_checklists.rows[0]["items"][1]["completed"])

    def test_missing_info_is_text_not_a_reaction(self):
        sent, reactions, _ = self._process(self._checklist_db(), "done 9", reply_to_bot=True)
        self.assertEqual(reactions, [])
        self.assertIn("not found", sent[0])
        sent, reactions, _ = self._process(self._checklist_db(), "done 9")
        self.assertEqual((reactions, sent), ([], []))

    def test_thanks_gets_a_prayer_and_no_text_or_agent(self):
        sent, reactions, agent = self._process(self._db(), "thanks levelog")
        self.assertEqual(reactions, [(f"false_{GROUP}_M1", "🙏")])
        self.assertEqual((sent, agent), ([], []))

    def test_praise_gets_a_heart_once_a_day_per_person(self):
        db = self._db()
        _, r1, _ = self._process(db, "levelog great job", msg_id="P1")
        _, r2, _ = self._process(db, "levelog great job", msg_id="P2")
        self.assertEqual(r1, [(f"false_{GROUP}_P1", "❤️")])
        self.assertEqual(r2, [])

    def test_unaddressed_thanks_gets_nothing(self):
        sent, reactions, _ = self._process(
            _Db(projects=[PROJ_A], whatsapp_groups=[_group_row(
                CO_A, "proj_a", features={**server._default_bot_config()["features"],
                                          "address_mode": "strict"})]),
            "thanks")
        self.assertEqual((sent, reactions), ([], []))

    def test_a_quick_answer_gets_text_only(self):
        sent, reactions, _ = self._process(self._db(), "levelog who is on site")
        self.assertEqual((sent, reactions), (["answer"], []))

    def test_a_slow_answer_gets_typing_never_eyes(self):
        """Oct 27, 2026: 👀 on a slow question read as "seen, not answering".
        The group sees "typing…" (refreshed, then stopped) and no reaction."""
        typing = []
        sent, reactions, _ = self._process(self._db(), "levelog who is on site",
                                           agent_delay=0.2, typing=typing)
        self.assertEqual(reactions, [])
        self.assertEqual(sent, ["answer"])
        self.assertGreaterEqual([on for _, on in typing].count(True), 2)
        self.assertEqual(typing[-1], (GROUP, False))

    def test_no_answer_leaves_no_reaction_to_take_back(self):
        typing = []
        sent, reactions, _ = self._process(self._db(), "levelog who is on site",
                                           agent_delay=0.2, agent_reply=None, typing=typing)
        self.assertEqual((reactions, sent), ([], []))
        self.assertEqual(typing[-1], (GROUP, False))

    def test_the_reaction_call_is_waapi_react_to_message(self):
        calls = []

        async def post(url, payload, headers):
            calls.append((url, payload))
            return 200, {"status": "success"}, None
        with patch.object(server, "WAAPI_INSTANCE_ID", "inst"), \
                patch.object(server, "WAAPI_TOKEN", "tok"), \
                patch.object(server, "_waapi_post_raw", post):
            ok = _run(server._react_to_message(GROUP, "false_x_M1", "✅"))
        self.assertTrue(ok)
        self.assertTrue(calls[0][0].endswith("/client/action/react-to-message"))
        self.assertEqual(calls[0][1], {"messageId": "false_x_M1", "reaction": "✅"})


# ══════════════════════════════════════════════════════════════════════════
# The job's address, and who may unlink
# ══════════════════════════════════════════════════════════════════════════

class AddressAndRoles(unittest.TestCase):

    def test_the_bot_names_the_job_by_its_address(self):
        self.assertEqual(wa_groups.project_label(
            {"name": "Church", "address": "12 Main St", "nickname": "The Church Job"}),
            "12 Main St")
        self.assertEqual(wa_groups.project_label({"name": "Church"}), "Church")

    def test_gc_alerts_use_the_address(self):
        db = _world()
        db.projects.rows[0]["address"] = "12 Main St"
        with _Ctx(db=db) as c, _no_ai():
            _confirm()
            _arun(server._gc_alerts_tick(NOON))
            db.dob_logs.rows.append(_violation("60"))
            _arun(server._gc_alerts_tick(NOON))
            self.assertIn("12 Main St", _group_sends(c)[0]["message"])

    def test_only_an_admin_or_the_projects_pm_may_unlink(self):
        db = FakeDb(whatsapp_groups=[_group_row(CO_A, "proj_a", _id="g1")])
        with patch.object(server, "db", db):
            for role in ("cp", "superintendent", "owner", "worker"):
                with self.subTest(role):
                    with self.assertRaises(HTTPException) as e:
                        _run(server.whatsapp_unlink_group(
                            "g1", {"id": "u", "company_id": CO_A, "role": role}))
                    self.assertEqual(e.exception.status_code, 403)
            with self.assertRaises(HTTPException) as e:      # PM, not on this project
                _run(server.whatsapp_unlink_group(
                    "g1", {"id": "u", "company_id": CO_A, "role": "pm",
                           "assigned_projects": ["proj_x"]}))
            self.assertEqual(e.exception.status_code, 403)
            with self.assertRaises(HTTPException) as e:      # admin of another company
                _run(server.whatsapp_unlink_group(
                    "g1", {"id": "u", "company_id": "co_b", "role": "admin"}))
            self.assertEqual(e.exception.status_code, 404)
            self.assertTrue(db.whatsapp_groups.rows[0]["active"])
            _run(server.whatsapp_unlink_group(
                "g1", {"id": "u", "company_id": CO_A, "role": "pm",
                       "assigned_projects": ["proj_a"]}))
            self.assertFalse(db.whatsapp_groups.rows[0]["active"])

    def test_the_platform_operator_keeps_unlink_access(self):
        """Admitted by flag by the shared rank test, whatever its retired
        "owner" role says (Codex P2)."""
        db = FakeDb(whatsapp_groups=[_group_row(CO_A, "proj_a", _id="g1")])
        with patch.object(server, "db", db):
            _run(server.whatsapp_unlink_group(
                "g1", {"id": "op", "company_id": CO_A, "role": "owner",
                       "is_platform_operator": True}))
        self.assertFalse(db.whatsapp_groups.rows[0]["active"])

    def test_an_admin_may_unlink(self):
        db = FakeDb(whatsapp_groups=[_group_row(CO_A, "proj_a", _id="g1")])
        with patch.object(server, "db", db):
            _run(server.whatsapp_unlink_group(
                "g1", {"id": "u", "company_id": CO_A, "role": "Admin"}))
        self.assertFalse(db.whatsapp_groups.rows[0]["active"])


class TheGcGroupsOwnSwitch(unittest.TestCase):
    """bot_enabled=false on the GC group: no DOB alerts there, and it is never
    offered as the GC group."""

    def _bot_off(self, db, gid_index=0):
        cfg = server._default_bot_config()
        cfg["bot_enabled"] = False
        db.whatsapp_groups.rows[gid_index]["bot_config"] = cfg

    def test_no_alerts_while_off_and_no_backlog_after(self):
        db = _world()
        with _Ctx(db=db) as c, _no_ai():
            _confirm()
            _arun(server._gc_alerts_tick(NOON))              # baseline
            self._bot_off(db)
            db.dob_logs.rows.append(_violation("70"))
            r = _arun(server._gc_alerts_tick(NOON))
            self.assertEqual((r["bot_off"], r["posted"], r["seen_while_off"]), (1, 0, 1))
            self.assertEqual(_group_sends(c), [])
            db.whatsapp_groups.rows[0]["bot_config"]["bot_enabled"] = True
            _arun(server._gc_alerts_tick(NOON))
            self.assertEqual(_group_sends(c), [])               # not posted later
            db.dob_logs.rows.append(_violation("71"))
            _arun(server._gc_alerts_tick(NOON))
            self.assertEqual(len(_group_sends(c)), 1)           # new ones resume

    def test_bot_off_outside_the_window_is_still_recorded_as_seen(self):
        """Found while the bot was off AND outside work hours, then the bot is
        switched back on before the window opens: never posted (Codex P1)."""
        db = _world()
        with _Ctx(db=db) as c, _no_ai():
            _confirm()
            _run(server._set_whatsapp_project_fields(
                "proj_a", CO_A, {"send_window": {"mode": "work_hours"}}))
            _arun(server._gc_alerts_tick(ET(12)))                 # baseline
            self._bot_off(db)
            db.dob_logs.rows.append(_violation("73"))
            r = _arun(server._gc_alerts_tick(ET(22)))             # off, and 10 PM
            self.assertEqual(r["seen_while_off"], 1)
            db.whatsapp_groups.rows[0]["bot_config"]["bot_enabled"] = True
            _arun(server._gc_alerts_tick(ET(7) + timedelta(days=1)))
            self.assertEqual(_group_sends(c), [])

    def test_switched_off_between_check_and_send(self):
        db = _world()
        with _Ctx(db=db) as c, _no_ai():
            _confirm()
            _arun(server._gc_alerts_tick(NOON))
            db.dob_logs.rows.append(_violation("72"))
            real = server._gc_group_bound_to
            calls = {"n": 0}

            async def flip(*a, **k):
                calls["n"] += 1
                if calls["n"] == 2:                             # the re-check before sending
                    self._bot_off(db)
                return await real(*a, **k)
            with patch.object(server, "_gc_group_bound_to", flip):
                _arun(server._gc_alerts_tick(NOON))
            self.assertEqual(_group_sends(c), [])

    def test_a_group_with_its_bot_off_is_never_proposed(self):
        from tests.test_whatsapp_phase1_foundations import ADMIN_PHONE, _start
        db = _world()
        self._bot_off(db)                                       # "Main St Project"
        with _Ctx(db=db) as c:
            _start(ADMIN_PHONE)
            self.assertEqual(_run(server._gc_propose_tick(NOON))["asked"], 0)

if __name__ == "__main__":
    unittest.main()
