"""A plan whose sheet number cannot be read takes its trade from what the rest of its file prints (the drawing list, the other
sheets' numbers), never from the file's name, and never where the file prints two trades. Invented data."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_text as pt  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402


def test_one_trade_in_the_files_printed_numbers_is_the_files_trade():
    assert tb.file_trade(["P-100", "P-101.00", "P-200"]) == "PL"
    assert tb.file_trade(["SP-100", "SP-200"]) == "SP"
    assert tb.file_trade(["T-001", "P-100"]) == "PL"                 # a title or general sheet names no trade
    assert tb.file_trade(["A-100", "P-100"]) == ""                   # two trades: not decided
    assert tb.file_trade([]) == ""
    assert tb.file_trade(["T-001"]) == ""


def test_it_beats_the_words_floor_plan_but_not_a_printed_number_or_trade_word():
    d = pt.discipline_for_page
    assert d("", "FIRST FLOOR PLAN", "other", file_trade="PL") == "PL"
    assert d("", "ROOF PLAN", "other", file_trade="SP") == "SP"
    assert d("", "FIRST FLOOR HVAC PLAN", "other", file_trade="PL") == "ME"
    assert d("A-101.00", "FIRST FLOOR PLAN", "other", file_trade="PL") == "AR"
    assert d("", "FIRST FLOOR PLAN", "other") == "AR"                # no printed trade: unchanged
    assert d("", "FIRST FLOOR PLAN", "PL") == "AR"                   # the file name alone still decides nothing
