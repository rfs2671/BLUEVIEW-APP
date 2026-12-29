"""A count the take-off is not sure of never goes out bare, however it is said and whether or not the mark is named; a figure that is of
something else goes out as it is (lib.plan_count_figures, lib.plan_chat_counts). Made-up buildings, made-up answers, a fixed seed."""
import copy
import json
import random

import pytest

from lib import plan_chat_counts as cc
from tests import test_count_questions as Q
from tests.test_the_assistant_says_the_takeoffs_count import BY, Chat, NONE_GIVEN, lowest, private

EN = "zero one two three four five six seven eight nine ten eleven twelve".split()
ES = "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce".split()
YI = ("- \u05d0\u05d9\u05d9\u05e0\u05e1 \u05e6\u05d5\u05d5\u05d9\u05d9 \u05d3\u05e8\u05d9\u05d9 \u05e4\u05d9\u05e8 \u05e4\u05d9\u05e0\u05e3 \u05d6\u05e2\u05e7\u05e1 \u05d6\u05d9\u05d1\u05df "
      "\u05d0\u05db\u05d8 \u05e0\u05d9\u05d9\u05df \u05e6\u05e2\u05df \u05e2\u05dc\u05e3 \u05e6\u05d5\u05d5\u05e2\u05dc\u05e3").split()
ROMAN = "- I II III IV V VI VII VIII IX X XI XII".split()


def building(first, roof, how, fans=None):
    """WH-1 on two plans; `how`: "low" (at least), "held" (another number in the schedule), "exact". `fans`: (first, roof) of EF-1, which is exact"""
    def of(a, b, qty, y=200):
        spots = {"100": [(100 + 40 * k, y) for k in range(a)], "105": [(100 + 40 * k, y) for k in range(b)]}
        return Q.world(qty, spots=spots)
    recs = of(first, roof, {"low": "", "held": str(first + roof + 2), "exact": str(first + roof)}[how])
    for r in recs:
        if how == "low" and r.get("record_type") == "glyph" and r.get("label"):
            r["payload"]["generic_numbering"] = r["payload"]["tag_printed"] = True
    if fans:
        text = json.dumps(of(*fans, str(sum(fans)), 500), default=str)
        more = json.loads(text.replace("WH-1", "EF-1").replace("WALL HEATER", "EXHAUST FAN"))
        recs = Q.T._numbered([r for r in recs + more if r["record_type"] == "glyph"]) + [r for r in recs if r["record_type"] != "glyph"] + [
            r for r in more if r["record_type"] != "glyph" and (r.get("payload") or r).get("family")]
    return recs


def chat(recs, subject="WH-1"):
    c = Chat(recs)
    c.ask(subject)
    return c


def goes_out(c, answer, question="how many WH-1", trace=()):
    return cc.not_as_said(answer, [{"subject": "WH-1", "intent": "count", "records": c.records}], question, trace) == ""


def written(v, rnd):
    """a number as somebody might write it"""
    ways = [str(v), f"{v}x", f"x{v}", f"({v})", f"**{v}**", str(v).translate({48 + i: 0xFF10 + i for i in range(10)}), EN[v], EN[v].capitalize(), YI[v]]
    return rnd.choice(ways + ([ROMAN[v]] if v in (2, 3, 4, 5, 6, 7, 8, 9) else []))


def nonsense(rnd, n):
    """words nobody has a list of"""
    return " ".join("".join(rnd.choice("bdfgklmnprstvz") + rnd.choice("aeiou") for _ in range(rnd.randint(2, 4))) for _ in range(n))


@pytest.mark.parametrize("how", ["low", "held"])
def test_whatever_stands_around_it_a_bare_figure_of_the_mark_does_not_go_out(how):
    rnd, passed = random.Random(29), []
    for a, b in ((3, 2), (6, 4), (7, 5), (2, 9)):
        c = chat(building(a, b, how))
        ok = "At least %d WH-1. " % (a + b) if how == "low" else ""
        for _ in range(150):
            v = rnd.choice([a, b, a + b])
            text = f"{nonsense(rnd, rnd.randint(0, 4))} {written(v, rnd)} {nonsense(rnd, rnd.randint(0, 3))}".strip() + rnd.choice([".", "", "!"])
            text = rnd.choice(["", ok, "WH-1: ", "Yes. "]) + text
            if goes_out(c, text):
                passed.append(text)
    assert passed == []


SAID = ["There are {v}.", "{v}", "{v} in the whole building.", "In total {v}.", "{v} units.", "{v} on the plans.", "You need {v} units for the whole building.",
        "That comes to {v}.", "WH-1: a total of {v} or more", "For WH-1, apartments {v}", "WH-1 units {v}", "So order exactly {v}.", "About {v}.", "They are {v}.", "Count: {v}", "On the first floor {v}.", "The roof level {v}.", "The 2nd floor {v}.",
        "Per floor {v}.", "WH-1 units {v} and 1"]
DICHO = ["Son {v} en total.", "Hay {v}.", "Hay {v} WH-1.", "Se necesitan {v} para el edificio.", "En total, {v} unidades.", "El techo tiene {v}.", "En el primer piso {v}.", "Los planos muestran {v} calentadores."]
GEZOGT = ["\u05e1'\u05d6\u05e2\u05e0\u05e2\u05df \u05d3\u05d0 {v}.", "\u05e1\u05da \u05d4\u05db\u05dc {v}.", "\u05d0\u05d9\u05df \u05d2\u05d0\u05e0\u05e6\u05df \u05d1\u05d9\u05dc\u05d3\u05d9\u05e0\u05d2 {v} WH-1.",
          "{v} \u05d0\u05d5\u05d9\u05e4\u05df \u05d3\u05d0\u05da."]


@pytest.mark.parametrize("how", ["low", "held"])
@pytest.mark.parametrize("ways, words", [(SAID, EN), (DICHO, ES), (GEZOGT, YI)], ids=["english", "spanish", "yiddish"])
def test_in_the_three_languages_in_digits_and_in_words(how, ways, words):
    for a, b in ((3, 2), (7, 4)):
        c = chat(building(a, b, how))
        bad = [w.format(v=n) for w in ways for v in (a, b, a + b) for n in (v, words[v]) if goes_out(c, w.format(v=n))]
        assert bad == []


LEAST = {"en": ["At least {v} WH-1.", "There are at least {v}.", "Order at least {v}, WH-1.", "{v} at least."], "es": ["Hay al menos {v}.", "Por lo menos {v} en total.", "Son como m\u00ednimo {v} WH-1."],
         "yi": ["\u05e1'\u05d6\u05e2\u05e0\u05e2\u05df \u05d3\u05d0 \u05dc\u05e4\u05d7\u05d5\u05ea {v}.", "\u05d5\u05d5\u05d9\u05d9\u05e0\u05d9\u05d2\u05e1\u05d8\u05e0\u05e1 {v} WH-1."]}


def test_with_the_words_at_it_a_figure_goes_out_and_of_a_mark_in_doubt_not_even_then():
    low, held = chat(building(7, 4, "low")), chat(building(7, 4, "held"))
    for lang, words in (("en", EN), ("es", ES), ("yi", YI)):
        for w in LEAST[lang]:
            for n in (7, 4, 11, words[7], words[4], words[11]):
                assert goes_out(low, w.format(v=n)), (w, n)
                assert not goes_out(held, w.format(v=n)), (w, n)


#: a number that is not a count of the mark, said of any number
ELSE = ["It is on floor {v}.", "They are on floors {v} and 12.", "See sheet M-{v}01.", "See note {v}.", "See detail {v} on the mechanical plans.", "The set is dated {v}/14/2026.", "Issued March {v}.",
        "The meeting is at {v}.", "The meeting is at {v} pm.", "The delivery is at {v}:30.", "The lobby is {v} SF.", "The room is {v} x 14.", "It is {v}'-6\" high.", "Each one is {v} kW.",
        "EF-1: {v}", "There are {v} EF-1.", "Apartment {v}B has none.", "The building has {v} floors.", "I looked at {v} sheets.", "It takes {v} days.", "It costs ${v}.", "Construction is type V.",
        "Est\u00e1n en el piso {v}.", "El edificio tiene {v} pisos.", "La reuni\u00f3n es a las {v}.", "\u05e1'\u05d0\u05d9\u05d6 \u05d0\u05d5\u05d9\u05e3 \u05e9\u05d8\u05d0\u05e7 {v}.", "It is {v}% done.",
        "{v} people are on site.", "There are {v} roof drains.", "Toilets: {v}.", "The building has {v} dwelling units."]
#: the same with the number in words
ELSE_SAID = ["It is on floor {v}.", "See note {v}.", "The building has {v} floors.", "I looked at {v} sheets.", "It takes {v} days.", "Each one weighs {v} pounds.", "There are {v} EF-1.",
             "It is a {v}-story building."]


@pytest.mark.parametrize("how", ["low", "held"])
def test_a_figure_that_is_of_something_else_goes_out(how):
    for a, b in ((3, 2), (5, 4)):
        c = chat(building(a, b, how, fans=(a, b)))
        held_back = []
        for v in (a, b, a + b):
            assert not goes_out(c, f"There are {v}.", "how many WH-1 and how many EF-1")
            for text in ELSE + [w.replace("{v}", EN[v]) for w in ELSE_SAID]:
                for before in ("",) + (("At least %d WH-1. " % (a + b),) if how == "low" else ()):
                    if not goes_out(c, before + text.format(v=v), "how many WH-1 and how many EF-1"):
                        held_back.append(before + text.format(v=v))
        assert held_back == []


def test_a_list_of_two_marks_each_with_its_own_certainty():
    c = chat(building(3, 2, "low", fans=(3, 2)), "heaters and fans")
    q = "how many WH-1 and EF-1"
    assert goes_out(c, "EF-1: 5\n- Floor 1: 3\n- Roof: 2\nWH-1: at least 5\n- Floor 1: at least 3", q)
    assert goes_out(c, "There are 5 EF-1 and at least 5 WH-1.", q)
    for text in ("EF-1: 5\nWH-1: 5", "EF-1: 5\nWH-1: at least 5\n- Floor 1: 3", "5 EF-1 and 5 WH-1.", "EF-1 and WH-1: 5 each.", "WH-1: at least 5. Exhaust fans: 5. Wall heaters: 5."):
        assert not goes_out(c, text, q), text


def test_what_another_tool_of_the_turn_said_is_its_own_figure():
    c = chat(lowest())
    text = "At least 5 WH-1. 5 glaziers signed in today."
    assert goes_out(c, text, "how many WH-1 and who is here", [{"tool": "who_on_site", "result": "5 glaziers, 2 helpers"}])
    assert goes_out(c, text, "how many WH-1 and how many glaziers")
    assert not goes_out(c, text, "how many WH-1", [{"tool": "search_plans", "result": "5 glaziers"}])       # (nobody returned it: it cannot be told)


def test_the_mark_asked_for_in_another_language_or_looked_up_twice_is_no_other_thing():
    c = chat(lowest())
    assert not goes_out(c, "Hay 5 calentadores.", "cu\u00e1ntos calentadores hay")
    hits = [{"subject": s, "intent": "count", "records": c.records} for s in ("WH-1", "radiators")]
    assert cc.not_as_said("There are 5 radiators.", hits, "how many radiators") != ""
    other = {"subject": "roof drains", "intent": "count", "records": [{"record_type": "element", "quote": "ROOF DRAIN", "payload": {}}]}
    assert cc.not_as_said("At least 5 WH-1. Drains on the roof: 2.", [hits[0], other], "how many WH-1 and drains") == ""


@pytest.mark.parametrize("text", ["In the building 5.", "5 w/ thermostats.", "One of the plans shows 5.", "There is five on the roof plan and three below."])
def test_words_that_look_like_a_place_or_a_measure_hide_no_count(text):
    assert not goes_out(chat(lowest()), text)


def test_one_is_a_count_only_where_it_is_said_as_one():
    c = chat(building(4, 1, "low"))
    for text in ("There is one on the roof.", "The roof has one.", "One.", "One WH-1 is on the roof.", "Hay uno.", "Only one.", "The roof has only one WH-1."):
        assert not goes_out(c, text), text
    for text in ("This one is a wall heater.", "One of the sheets is not read.", "One thing: ask the engineer.", "Es un calentador de pared.", "Which one do you mean?"):
        assert goes_out(c, text), text


def test_nobodys_figure_counts_only_where_the_marks_count_was_asked():
    c = Chat(building(3, 2, "low", fans=(4, 1)))
    c.ask("WH-1")
    hit = [{"subject": "WH-1", "intent": "location", "records": [r for r in c.records if not cc.is_one(r)]}]       # (looked up for where, not for how many)
    for text in ("5 found nearby.", "There are 5."):
        assert cc.not_as_said(text, hit, "where are the WH-1") == ""
        assert cc.not_as_said(text, hit, "where are the WH-1 and how many WH-1") != ""
    assert cc.not_as_said("WH-1 is on Floor 1 and the roof. There are 3 there.", hit, "where are the WH-1") != ""
    c.ask("EF-1")
    assert cc.not_as_said("There are 5.", [{"subject": "EF-1", "intent": "count", "records": c.records}], "how many EF-1") == ""


def test_answers_with_exact_counts_are_untouched():
    rnd, c = random.Random(7), chat(building(3, 2, "exact"))
    for text in [w.format(v=v) for w in SAID + DICHO + GEZOGT + ELSE for v in (2, 3, 5)] + [f"{nonsense(rnd, 2)} {written(5, rnd)}" for _ in range(100)]:
        assert goes_out(c, text)
        assert not cc.overstated(text, c.records)


@pytest.mark.parametrize("text", ["Five.", "WH-1 \u2014 V", "WH-1: a total of 5 or more", "WH-1 units 5", "The plans show units 5 of WH-1", "WH-1: at least 5. So order exactly five.",
                                  "Cinco.", "WH-1: cinco", "\u05e4\u05d9\u05e0\u05e3"])
def test_the_groups_gate_too(text):
    c = chat(lowest())
    assert c.sent(text) == (BY, "ungrounded")
    assert c.sent(BY)[1] == "grounded"


@pytest.mark.parametrize("text", ["There are 5.", "5", "There are 5 in the whole building.", "In total 5.", "5 units.", "5 on the plans.", "Son 5 en total.",
                                  "You need 5 units for the whole building."])
def test_a_private_chat_sends_the_takeoffs_sentence_instead(text):
    out, _ = private(chat(lowest()), text, text, text)
    assert out["reply"] == BY
    out, _ = private(chat(Q.world("7")), text, text, text)
    assert out["reply"].startswith(NONE_GIVEN)


def test_the_words_of_the_takeoff_pass_themselves():
    for how in ("low", "held"):
        c = chat(building(7, 4, how))
        assert goes_out(c, cc.fallback(copy.deepcopy(c.records)))
        for line in cc.lines(c.records):
            assert goes_out(c, line)
