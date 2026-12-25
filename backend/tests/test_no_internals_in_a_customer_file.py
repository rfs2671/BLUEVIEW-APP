"""No file a contractor downloads shows the program's insides: no file names of code, no build hash,
no "stored rows", no engineer words. The build id stays in the file's hidden properties."""
import io
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_clash as C  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_takeoff_plain_list as TP  # noqa: E402

SHA = "0123abcd4567ef890123abcd4567ef890123abcd"

#: what must never be in a downloaded file (a regex each, case ignored)
BANNED = (r"\blib[/\\.]plan", r"\.py\b", r"\bstored rows\b", r"\brows\b", r"\bbuild [0-9a-f]{6,}", r"\b[0-9a-f]{12,40}\b",
          r"registration", r"\bregistered\b", r"residual", r"glyph", r"\bsigma\b", r"\brms\b", r"post_co", r"post-co",
          r"\bplan gate\b", r"\bthe gate\b", r"\bthe pass\b", r"\bpass of\b", r"\bpayload\b", r"\bbbox\b",
          r"\bverified\b", r"\brefused\b", r"\btracks?\b", r"\bocr\b", r"plan_[a-z]+")

#: a reason as the reading code words them, with every internal word it has
ENGINEER = ("refused: no verified registration for this sheet; residual 0.4 in (glyph pass, lib/plan_walls.py), "
            "sigma and rms over the stored rows of the post_co track; OCR payload bbox; the plan gate")


def _takeoff():
    t = TP._takeoff()
    bad = t.refused[0]._replace(reason=ENGINEER) if t.refused else X.Line(
        "Areas", "Area", "", "Room", "", None, "sq ft", "", "A-100.00", "", "", "", ENGINEER)
    line = t.lines[0]._replace(check=ENGINEER, sentence=ENGINEER, tag="type Z")
    return t._replace(refused=list(t.refused) + [bad], lines=list(t.lines) + [line])


def _clash():
    p = TP._clash_payload()
    p["summary"] = {"sensitivity": "Moving a registration by its residual would change 1 item (glyph pass)."}
    p["not_checked"] = list(C.STANDING_LIMITS) + [{"what": "structure pair", "why": ENGINEER, "track": "post_co", "level": None}]
    p["inconsistencies"] = [{"track": "post_co", "level": "FLOOR_2", "where": "P-201 FLOOR_2 (post_co)", "note": ENGINEER}]
    p["items"][0]["note"] = ENGINEER
    return p


def _exports():
    """{name: (all the words a reader sees, workbook or None)} of every plan export."""
    out = {}
    t = _takeoff()
    for name, data in (
            ("takeoff.xlsx", X.write(t, project_name="588 Boyland", generated="2026-12-23", code_sha=SHA)),
            ("plan-clash.xlsx", C.xlsx_bytes(_clash(), project_name="588 Boyland", generated="2026-12-23", code_sha=SHA)),
            ("plan-clash not ready", C.xlsx_bytes({"status": "not_ready", "items": [], "not_checked": list(C.STANDING_LIMITS),
                                                   "inconsistencies": [],
                                                   "reason": "the last pass on 2026-12-20 could not compare plumbing with "
                                                             "structure: KeyError; the glyph pass must be run again"},
                                                  code_sha=SHA))):
        wb = load_workbook(io.BytesIO(data))
        words = [str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c is not None] + wb.sheetnames
        out[name] = ("\n".join(words), wb)
    page = PL.html(PL.plain(t, t.height), project_name="588 Boyland", generated="2026-12-23", code_sha=SHA)
    body = re.sub(r"<head>.*?</head>", " ", page, flags=re.S)
    out["takeoff.pdf"] = (re.sub(r"<[^>]+>", " ", body), None)
    return out


def test_no_export_shows_an_internal_word_or_a_build_hash():
    found = {(name, pat, m.group(0)) for name, (text, _wb) in _exports().items() for pat in BANNED
             for m in re.finditer(pat, text, re.I)}
    assert not found, sorted(found)[:20]


def test_the_build_is_kept_in_the_hidden_properties():
    for name, (_text, wb) in _exports().items():
        if wb is not None:
            assert wb.properties.keywords == f"build {SHA[:12]}", name
    t = _takeoff()
    page = PL.html(PL.plain(t, t.height), code_sha=SHA)
    assert f"<meta name='keywords' content='build {SHA[:12]}'>" in page


def test_a_project_or_drawing_file_name_is_never_reworded():
    name = "Park Rows Verified Registration Homes"
    t = _takeoff()
    named = t.lines[0]._replace(source="AR rows - verified.pdf p3")
    t = t._replace(lines=[named] + list(t.lines[1:]))
    for data in (X.write(t, project_name=name, code_sha=SHA), C.xlsx_bytes(_clash(), project_name=name, code_sha=SHA)):
        words = " | ".join(str(c) for ws in load_workbook(io.BytesIO(data)) for r in ws.iter_rows(values_only=True) for c in r if c)
        assert name in words
    assert "AR rows - verified.pdf p3" in " | ".join(
        str(c) for ws in load_workbook(io.BytesIO(X.write(t))) for r in ws.iter_rows(values_only=True) for c in r if c)
    assert name in PL.html(PL.plain(t, t.height), project_name=name)
