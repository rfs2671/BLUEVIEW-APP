"""Asked about a mark, the assistant gives the take-off's number in the take-off's words, of the asker's own project, or none."""
import asyncio
import copy
import re
from unittest.mock import patch

import pytest
from bson import ObjectId

from tests import test_count_questions as Q
from tests.test_count_questions import PID, server

BOTH = "WH-1: 5 counted; the schedule says 7. The app may have missed 2. Look for them on the plans."
MORE = "WH-1: 5 counted, each with its tag printed; the schedule says 4. Check with the engineer."
OTHER = str(Q.OTHER)


def proven(qty="7"):
    recs = Q.world(qty)
    for r in recs:
        if r.get("record_type") == "glyph" and r.get("label"):
            r["payload"]["tag_printed"] = True
    return recs


class Chat:
    """search_plans, what the model is shown and what is sent, over made-up rows"""

    def __init__(self, recs, answers=()):
        self.h = Q.Harness(recs)
        self.h.db[Q.nq.COLLECTION].docs.extend(answers) if answers else None

    def ask(self, subject, pid=PID, intent="count"):
        recs = self.h.recs

        async def glyphs(p, subject="", **_k):
            return copy.deepcopy(recs) if str(p) == PID else []

        async def key(p, with_answers=True):
            return ""

        async def pages(p, **_k):
            return ["pg"]

        async def ranked(p, page_ids, name, intent):
            return [{"record_type": "schedule", "tier": "text", "quote": "WH-1 WALL HEATER", "sheet_number": "M-200.00", "payload": {}}], ["wh-1"]

        async def asis(p, subject, floor, *_a, **_k):
            return subject, floor, []

        async def none(*_a, **_k):
            return []

        async def go():
            with patch.object(server, "db", self.h.db), patch.object(server, "_glyph_evidence", glyphs), patch.object(server, "_plumbing_evidence", none), \
                    patch.object(server, "_takeoff_summary_fingerprint", key), patch.object(server, "_current_record_page_ids", pages), \
                    patch.object(server, "_ranked_for_subject", ranked), patch.object(server, "_interpret_query", asis):
                return await server.search_plans(pid, subject, intent=intent)
        self.records = asyncio.run(go())
        return server._render_records_for_model(self.records, subject)

    def sent(self, text, intent="count"):
        return server.gate_plan_answer(text, self.records, "WH-1", intent=intent)


def test_a_proven_count_the_schedule_disagrees_with_is_said_with_both_numbers():
    for qty, both, floor in (("7", BOTH, "WH-1, Floor 1: at least 3."), ("4", MORE, "WH-1, Floor 1: 3, each one counted has its tag printed.")):
        c = Chat(proven(qty))
        shown = c.ask("WH-1")
        assert both in shown and floor in shown
        for text in (both, f"**{both}**", both.rstrip("."), floor):
            assert c.sent(text) == (text, "grounded"), text
        assert c.sent(both, "attribute")[1] == "grounded"


@pytest.mark.parametrize("text", [
    "There are 5 WH-1.", "WH-1: the plans show 5.", "WH-1: 5 counted.", "WH-1: 7", "There are 12 WH-1.",
    BOTH.replace("5", "6"), BOTH.replace("7", "17"), BOTH + " So there are 5 WH-1.", BOTH + " In all 12."])
def test_a_part_of_it_or_another_number_is_replaced_by_the_whole_sentence(text):
    c = Chat(proven())
    c.ask("WH-1")
    assert c.sent(text) == (BOTH, "ungrounded")


def test_it_is_the_takeoffs_own_sentence():
    m = Q.model(proven())
    line = next(ln for ln in Q.nq.apply(Q.X.build(proven(), [], {}), m, {}).refused if ln.tag == "WH-1")
    c = Chat(proven())
    c.ask("how many WH-1")
    assert c.records[-1]["payload"]["says"][0] == line.reason + "."


def test_a_count_a_person_confirmed_is_said_as_one_and_half_an_answer_is_not():
    recs = Q.world("7")
    m, answers = Q.model(recs), {}
    (u,) = m["units"]                                       # one question for the kind: one plan alone, then the other plans together
    for i in range(2):
        answers = Q.said(m, answers, u, "yes")
        docs = [{**a, "_id": ObjectId(), "project_id": PID, "question_id": k} for k, a in answers.items()]
        c = Chat(recs, docs)
        shown = c.ask("WH-1")
        if i == 0:
            assert "WH-1: 5" not in shown and "state neither" in shown and "Questions about it are open" in shown or "question about it is open" in shown
            assert "5 counted" not in shown and "a person counted 5" not in shown
        else:
            assert "WH-1: a person counted 5 on the plans, but the schedule says 7. Check with the engineer." in shown


NONE_GIVEN = "WH-1: we found 5 on the plans but the schedule says 7, so no number is given"


@pytest.mark.parametrize("text", ["There are 5 WH-1.", BOTH, "The first floor has 3 WH-1.", "There are at least 3 WH-1 on the first floor.",
                                  "WH-1 on the first floor: three.", "The roof has 2 wall heaters."])
def test_what_nothing_proves_gets_no_number_on_any_floor(text):
    c = Chat(Q.world("7"))
    shown = c.ask("WH-1")
    assert NONE_GIVEN in shown and "WH-1 3" not in shown and "WH-1 2" not in shown and shown.count("WH-1: state no number") == 2
    sent, how = c.sent(text)
    assert how == "ungrounded" and sent.startswith(NONE_GIVEN)
    assert c.sent(sent) == (sent, "grounded")


def test_the_takeoffs_words_are_there_also_when_its_questions_are_not_built_yet():
    c = Chat(Q.world("7"))
    with patch.object(server, "_count_model_of", side_effect=RuntimeError("not now")):
        c.ask("WH-1")
    from lib import plan_chat_counts as cc
    assert cc.settled(c.h.recs, None, {}, "WH-1")[0]["payload"]["says"] == [NONE_GIVEN + "."]


def test_a_count_the_schedule_agrees_with_is_shown_as_before():
    c = Chat(proven("5"))
    assert "own words" not in c.ask("WH-1") and not [r for r in c.records if r["record_type"] == "takeoff_count"]
    assert c.sent("There are 5 WH-1.")[1] == "grounded"


def test_only_the_marks_that_are_asked_about_and_only_a_count():
    c = Chat(proven())
    assert "own words" not in c.ask("WH-2") and "own words" not in c.ask("WH-1", intent="attribute")
    assert BOTH in c.ask("wall heaters")


def test_another_project_gets_nothing_of_it():
    c = Chat(proven())
    assert "5" not in c.ask("WH-1", pid=OTHER).replace("M-200", "") and not [r for r in c.records if r["record_type"] == "takeoff_count"]


WANT = "WH-1: at least 5: the schedule prints no readable number for it, so this count cannot be checked."
BY = WANT + "\nWH-1 by floor: Floor 1 at least 3; Roof at least 2."


def lowest(units=()):
    recs = proven("")
    for r in recs:
        if r.get("record_type") == "glyph" and r.get("label"):
            r["payload"]["generic_numbering"] = True
            if units and r["page_number"] == 1:
                r["unit"], r["glyph_status"] = units[r["ordinal"] % len(units)], "resolved"
                r["payload"].update(placement="placed", units={"tags": list(units), "method": "plan_tags", "zero_units": False, "multi_level": {}})
    return recs


def test_at_least_is_said_where_the_takeoff_says_it():
    recs = lowest()
    line = next(ln for ln in Q.X.build(copy.deepcopy(recs), [], {}).lines if ln.tag == "WH-1" and ln.scope == "Building")
    assert line.minimum and line.qty == 5 and WANT[6:-1].replace("at least 5", "at least this many") in line.check
    c = Chat(recs)
    shown = c.ask("WH-1")
    assert WANT in shown
    # no figure of it stands anywhere in what the model is shown without the words
    located = shown[shown.index("Located symbols"):]
    assert "WH-1 at least 3" in located and "WH-1 at least 2" in located and "WH-1 at least 5" in located
    assert not re.search(r"WH-1:? \d|WH-1: (?!at least)\d", located)


@pytest.mark.parametrize("text", [
    WANT, "There are at least 5 WH-1.", "The first floor has at least 3 WH-1.", "The roof has at least 2 WH-1.", "At least 5 wall heaters.",
    "WH-1 on the first floor: at least 3.", "There are at least 3 WH-1 on the first floor [M-100.00].", "**At least 5** WH-1."])
def test_a_figure_with_the_words_is_sent(text):
    c = Chat(lowest())
    c.ask("WH-1")
    assert c.sent(text) == (text, "grounded")


@pytest.mark.parametrize("text", [
    "There are 5 WH-1.", "The first floor has 3 WH-1.", "WH-1 on the first floor: 3.", "The roof has 2 WH-1.", "The roof has 2 wall heaters.",
    "There are 5 wall heaters.", "The first floor has three WH-1.", "WH-1 x3 on the first floor.", "3x WH-1 on the first floor.", "The roof has only two WH-1.",
    "At least 5 WH-1. The first floor has 3 WH-1.", "At least 5 WH-1 (5 exactly).", "WH-1 is on the first floor (3) at least.",
    "There are at least 5 WH-1, and 3 WH-1 are on the first floor."])
def test_a_figure_that_lost_the_words_is_replaced_at_every_scope(text):
    c = Chat(lowest())
    c.ask("WH-1")
    assert c.sent(text) == (BY, "ungrounded")
    assert c.sent(BY)[1] == "grounded"                                           # what is sent instead passes itself


def test_the_same_where_the_answer_is_read_as_one_about_a_property():
    c = Chat(lowest())
    c.ask("WH-1")
    assert c.sent("The first floor has 3 WH-1.", "attribute") == (BY, "ungrounded")


def test_an_apartment_too():
    c = Chat(lowest(("1A",)))
    shown = c.ask("WH-1")
    assert "each unit (1A) has at least 3" in shown or "1A at least 3" in shown, shown
    assert c.sent("Apartment 1A has at least 3 WH-1.")[1] == "grounded"
    assert c.sent("Apartment 1A has 3 WH-1.")[1] == "ungrounded" and c.sent("1A has 3 WH-1.")[1] == "ungrounded"


def test_a_count_that_is_exact_is_sent_as_before():
    c = Chat(proven("5"))
    shown = c.ask("WH-1")
    assert "at least" not in shown
    for text in ("The first floor has 3 WH-1.", "There are 5 WH-1."):
        assert c.sent(text) == (text, "grounded")


# ── a private chat: no gate reads those answers but this one ───────────────

def private(chat, *answers):
    """what goes out when the model looks the marks up, then says each of `answers` in turn"""
    from tests.test_dm_brain import FakeLLM, resp, text, use
    llm = FakeLLM(resp(use("search_plans", {"subject": "WH-1"})), *[resp(text(a)) for a in answers])
    shown = server._render_records_for_model(chat.records, "WH-1")
    ctx = {"text": "how many WH-1", "ident": {}, "sent": []}

    async def look(ctx_, name, args):
        ctx_["plan_evidence"] = [{"subject": "WH-1", "intent": "count", "records": chat.records}]
        return shown

    async def go():
        with patch.object(server, "_dm_brain_client", lambda: llm), patch.object(server, "_dm_brain_exec", look):
            return await server._dm_brain_run(ctx, [{"role": "user", "content": ctx["text"]}], "system")
    return asyncio.run(go()), llm


def test_a_private_chat_asks_again_and_then_says_the_takeoffs_words():
    c = Chat(lowest())
    c.ask("WH-1")
    out, llm = private(c, "The first floor has 3 WH-1.", "The first floor has at least 3 WH-1.")
    assert (out["reply"], len(llm.calls)) == ("The first floor has at least 3 WH-1.", 3)
    assert "at least" in llm.calls[-1]["messages"][-1]["content"]
    out, _ = private(c, "The first floor has 3 WH-1.", "3 WH-1 are on the first floor.")
    assert (out["reply"], out["stop"]) == (BY, "count_certainty")


@pytest.mark.parametrize("text", ["WH-1:\n- Floor 1: 3\n- Roof: at least 2", "There are at least 5 WH-1. There are 3 of them on the first floor.", "The drawings show 5 WH-1.", "The drawings show five WH-1."])
def test_a_list_under_the_mark_is_read_as_the_marks(text):
    c = Chat(lowest())
    c.ask("WH-1")
    assert private(c, text, text)[0]["reply"] == BY


@pytest.mark.parametrize("text", ["WH-1:\n- Floor 1: at least 3\n- Roof: at least 2", "WH-1 is a wall heater, 4 kW.", "At least 5 WH-1. The meeting is at 3."])
def test_an_answer_that_keeps_the_words_goes_out_as_it_is(text):
    from lib import plan_chat_counts as cc
    c = Chat(lowest())
    c.ask("WH-1")
    assert cc.not_as_said(text, [{"records": c.records}]) == ""


def test_a_private_chat_gives_no_floors_number_of_a_mark_in_doubt():
    c = Chat(Q.world("7"))
    c.ask("WH-1")
    out, _ = private(c, "The first floor has 3 WH-1.", "The first floor has at least 3 WH-1.")
    assert out["stop"] in ("unverified", "count_certainty") and "3" not in out["reply"]
    out, _ = private(c, "The plans show 5 WH-1.", "The plans show 5 WH-1.")           # (a number that is in what it was shown)
    assert out["reply"].startswith(NONE_GIVEN) and out["stop"] == "count_certainty"
