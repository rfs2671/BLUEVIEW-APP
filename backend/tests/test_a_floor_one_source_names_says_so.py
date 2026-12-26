"""A floor named by one reading of one title is used and says so, until a second source agrees. Invented sheets."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
from lib import plan_title_block as tb  # noqa: E402


def page(num, title, status=tb.SINGLE):
    return {"sheet_number": num, "sheet_title": title, "title_read": {"status": status, "sources": {}}}


def test_one_source_is_said_and_a_second_one_ends_it():
    one = [page("A-101", "1ST FLOOR PLAN"), page("A-102", "2ND FLOOR PLAN", tb.SETTLED), page("A-103", "3RD FLOOR PLAN"),
           page("S-103", "3RD FLOOR FRAMING PLAN")]
    assert tb.single_source_floors(one) == [("1", "A-101")]


def takeoff(title_only):
    line = X.Line("Equipment", "PTAC", "PTAC-1", "Floor", "1ST FLOOR PLAN", 2.0, "ea", "per the filed set", "A-101", "", "", "")
    return X.Takeoff([line], [], None, None, (), title_only)


def test_the_floors_line_says_so_and_the_number_stands():
    plain, said = P.plain(takeoff((("1", "A-101"),))), P.plain(takeoff(()))
    assert tb.TITLE_ONLY in plain.rows[0].caveat and tb.TITLE_ONLY not in said.rows[0].caveat
    assert (plain.rows[0].qty, plain.rows[0].checked) == (said.rows[0].qty, said.rows[0].checked)
    assert tb.TITLE_ONLY in P.html(plain, project_name="Acme")


def test_the_route_reads_the_stored_title_read():
    src = (Path(__file__).resolve().parent.parent / "server.py").read_text(encoding="utf-8")
    assert "single_source_floors(" in src and "number_read" not in src
