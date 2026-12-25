"""WHAT THE SECOND REVIEW OF THE SLEEVE DRAWING FOUND, each as one general rule on made-up readings (no customer drawing): a riser that steps aside makes the
hole that stands over the pipe below, a floor with no plan is named, structure under the slab counts, and what was not looked at is said."""
from __future__ import annotations

import asyncio
import inspect
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, BACKEND)
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_grid_lines as G  # noqa: E402
from lib import plan_sleeve_dxf as D  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_sleeve_store as W  # noqa: E402
from test_no_sleeve_is_invented_or_dropped_in_silence import META, cells, words  # noqa: E402
from test_sleeve_shop_drawing_places import GRID, PPI, build, columns, ends, member, riser, tags, why  # noqa: E402

RULE = {"add_in": 2.0}


def made(rows, **k):
    """`build`, without what an older version does not know: an old version must fail by what it draws and says."""
    takes = inspect.signature(P.build_floors).parameters
    return build(rows, **{a: v for a, v in k.items() if a in takes or a in ("floors", "structure")})


def said(doc):
    return " ".join([str(doc.get("reason"))] + [n["reason"] for n in doc["not_placed"]] + [n if isinstance(n, str) else n["text"] for n in doc["notes"]] + [q["why"] or "" for q in doc["questions"]])


def in_inches(s):
    return s["at_pt"][0] / PPI, s["at_pt"][1] / PPI


def lines(*ls, **k):
    """A tag's note of several lines."""
    return dict(k, note_strokes={"right": list(ls)})


# ── a riser that steps aside ────────────────────────────────────────────────

@pytest.mark.parametrize("flip", [False, True])
def test_the_hole_of_a_riser_that_steps_aside_stands_over_the_nearest_mark_not_over_any_mark_in_reach(flip):
    """Both marks lie within the reach of the pipe below, which stands right under one of them; on the plan above the pipe is within reach of that same one only, which says nothing of the hole here."""
    note, tag, sv = '1" HWR UP&DN', (500.0, 300.0), "hot water return"
    here = [riser("2", "W-5", sv, x, 100, note, tag_at=tag) for x in (202, 206)]
    d = build([riser("1", "W-5", sv, 206, 100, note, tag_at=tag), *(reversed(here) if flip else here), riser("3", "W-5", sv, 209, 100, '1" HWR DN', tag_at=tag)])["2"]
    s, = d["sleeves"]
    assert in_inches(s) == pytest.approx((206, 100), abs=0.1) and s["passes"]["from_below"] == "1"


@pytest.mark.parametrize("flip", [False, True])
def test_a_tag_that_could_not_be_read_steps_aside_like_any_other(flip):
    """Two arrows of one tag whose name was not read: one riser, one hole, and the hole says that the name was not read."""
    here = [riser("2", None, "cold water", x, 100, '1" CW UP&DN', tag_at=(500.0, 300.0), tag_read=False) for x in (200, 240)]
    d = build([riser("1", None, "cold water", 200, 100, '1" CW UP', tag_read=False), *(reversed(here) if flip else here)])["2"]
    s, = d["sleeves"]
    assert in_inches(s) == pytest.approx((200, 100), abs=0.1)


def test_a_riser_whose_name_was_not_read_is_not_shown_as_a_riser_without_a_name():
    d = build([riser("2", None, "sanitary", 100, 100, '4" S UP&DN', tag_read=False)], rule=RULE)["2"]
    t = words(d)
    assert "not read" in t and "name could not be read" in t
    assert any("not read" in str(c.value) for ws in cells(H.in_plain_words(d)) for r in ws for c in r)
    assert "not read" in str(W.floor_payload(H.in_plain_words(d), {})["sleeves"][0]["riser"])


def test_a_vent_drawn_twice_on_the_roof_may_be_one_pipe():
    d = build([riser("2", "V-2", "vent", 100, 100, '4" VENT UP&DN'), riser("R", "V-2", "vent", 100, 100, '4" VENT UP FROM BELOW'), riser("R", "V-2", "vent", 109, 100, '4" VENT UP')], floors="12R", structure=[])
    two = d["roof"]["sleeves"]
    assert two and (len(two) == 1 or all(any("one pipe" in c for c in s["doubt"]) for s in two))


# ── what a note says ───────────────────────────────────────────────────────

@pytest.mark.parametrize("note, down", [(['4" S UP/3" DN'], 3.0), (['4" S UP', '3" DN'], 3.0), (['4" S UP', '& DN'], 4.0), (['4" S UP', '& DN TO BELOW'], 4.0), (['3" S DN', '4" UP'], 3.0)])
def test_the_half_of_a_note_that_names_no_service_belongs_to_the_line_beside_it(note, down):
    row = lines(*note)
    assert set(Z.ways_of(row, "sanitary") or ()) == {Z.UP, Z.DOWN}
    assert Z.pipe_size(row, "sanitary", "down")["inches"] == down


def test_a_half_that_could_belong_to_another_pipe_is_not_dropped_in_silence():
    """The line without a name stands first: whose it is the note does not say, and the pipe is asked about instead of being drawn as going up only."""
    row = lines('3" DN', '4" S UP')
    assert set(Z.ways_of(row, "sanitary") or ()) == {Z.UP, Z.DOWN} or getattr(Z, "unsure", lambda *a: None)(row, "sanitary")
    d = build([dict(riser("2", "S-1", "sanitary", 100, 100, None), **row)])["2"]
    assert d["sleeves"] or d["questions"]


@pytest.mark.parametrize("note", ["PROVIDE 1\" CLEARANCE ALL AROUND PIPE AT ALL FLOOR SLEEVES.", "SLEEVES AT FLOOR SLABS SHALL BE 1\" LARGER THAN THE PIPE ALL AROUND.",
                                  "OPENINGS THROUGH FLOORS FOR PIPES SHALL BE 1\" LARGER THAN THE PIPE DIAMETER ON EACH SIDE.", "FLOOR SLEEVES TO BE MIN 1\" LARGER THAN PIPE ON ALL SIDES."])
def test_an_inch_on_each_side_is_two_inches_of_hole(note):
    hole = Z.hole_for({"status": "printed", "inches": 4.0}, Z.rule_for(Z.rules_in(note, "P-001")))["d_in"]
    assert hole is None or hole >= Z.OUTSIDE[4.0] + 2.0, (note, hole)


@pytest.mark.parametrize("note", ['OPENINGS IN SLAB 2" LARGER THAN DIAMETER SHOWN ARE NOT PERMITTED.', 'HOLES IN FLOOR SLABS FOR CONDUIT SHALL BE 1" LARGER THAN CONDUIT DIAMETER.',
                                  'SLEEVES FOR PIPES THROUGH FLOORS SHALL BE 1" LARGER THAN PIPE FOR PIPING 2" AND SMALLER.', 'FLOOR SLEEVES SHALL BE 4" LARGER THAN PIPE DIAMETER WHERE PIPE IS INSULATED, 2" OTHERWISE.',
                                  'SPACE BETWEEN ADJACENT SLEEVES IN SLAB SHALL BE AT LEAST 3" GREATER THAN THE SLEEVE DIAMETER.', 'KEEP FLOOR SLEEVES 3" CLEAR ALL AROUND FROM REINFORCING.'])
def test_a_note_that_is_no_rule_for_every_pipe_gives_no_hole(note):
    assert Z.hole_for({"status": "printed", "inches": 4.0}, Z.rule_for(Z.rules_in(note, "P-001")))["d_in"] is None


# ── a row of pipes with one note ───────────────────────────────────────────

def test_a_row_with_more_circles_than_its_note_has_pipes_makes_no_more_holes_than_the_note():
    note = ["CW DN", "G DN", "HWR DN"]
    xs = (100, 106, 112, 118, 124)
    many = dict(group_systems=["cold water", "gas", "hot water return"], note_lines=note, row_size=5, row_complete=True, system_why="a row of pipes with one tag")
    top = [riser("3", "P-A", None, x, 100, None, tag_at=(300.0, 300.0), row_index=i, **many) for i, x in enumerate(xs)]
    low = [riser("2", "P-A", None, x, 100, None, tag_at=(300.0, 300.0), row_index=i, **dict(many, row_size=3, note_lines=["CW UP", "G UP", "HWR UP"])) for i, x in enumerate(xs[1:4])]
    d = build(top + low)["3"]
    assert len(d["sleeves"]) <= 3
    assert sum(n.get("count") or 1 for n in d["not_placed"] if not n["settled"]) >= 2


# ── the floors ─────────────────────────────────────────────────────────────

def _order(seed):
    code = ("import sys; sys.path[:0]=[%r,%r]\nfrom lib import plan_sleeve_places as P\nfrom test_sleeve_shop_drawing_places import *\n"
            "def lv(r,n): r['a_sheet']=dict(r['a_sheet'],page_id=f'L{n}',sheet_title=f'LEVEL {n} PLAN'); return r\n"
            "rows=[lv(riser('1',f'S-{n}','sanitary',100,100,'4\" UP&DN'),n) for n in (3,1,4,2,5)]\n"
            "print([d['floor']['key'] for d in P.build_floors(plumbing=rows,structure=[],scales={f'L{n}':1.5 for n in range(1,6)})])") % (BACKEND, str(Path(__file__).resolve().parent))
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ, PYTHONHASHSEED=str(seed)), check=True).stdout.strip()


def test_floors_named_level_stand_in_their_own_order_whatever_the_day():
    got = {_order(s) for s in (1, 2, 3)}
    assert len(got) == 1
    numbers = [int(k.strip("' ").split("_")[-1]) for k in got.pop().strip("[]").split(",") if "roof" not in k]
    assert numbers == [1, 2, 3, 4, 5]


def test_a_floor_whose_plumbing_plan_is_missing_is_named_and_is_not_passed_over():
    rows = [riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("3", "S-1", "sanitary", 100, 100, '4" DN')]
    d = made(rows, named=["1", "2", "3"])
    assert "2" in d, "the 2nd floor went missing without a word"
    assert not d["2"]["sleeves"] and "No plumbing plan" in d["2"]["reason"] and "S-1" in str([n["tag"] for n in d["2"]["not_placed"]])
    assert all(s["passes"]["basis"] != "both_floors" for s in d["3"]["sleeves"]), "the 1st floor is not the floor below the 3rd"


def test_pipes_that_go_up_from_the_top_plan_are_listed_at_a_roof_nobody_drew():
    d = made([riser("1", "V-1", "vent", 100, 100, '4" UP'), riser("2", "V-1", "vent", 100, 100, '4" VENT UP&DN VTR')], floors="12")
    assert "roof" in d and any(n["tag"] == "V-1" for n in d["roof"]["not_placed"])


def test_a_plumbing_plan_whose_title_names_no_floor_is_named_everywhere():
    left = [{"sheet": "P-109", "title": "PLUMBING PENTHOUSE PLAN", "page_id": "x"}]
    rows = [riser("1", "S-1", "sanitary", 100, 100, '4" UP')]
    d = made(rows, unnamed=left)
    assert any("P-109" in said(x) + words(x) for x in d.values())
    from lib.plan_sleeve_pdf import write
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(write([H.cover_page([], dict(META, unnamed_sheets=left))], "t", H.DRAFT))
    assert "PENTHOUSE" in f[0].get_textpage().get_text_range()
    f.close()


def test_a_title_that_names_no_floor_is_found_among_the_pages():
    pages = [{"page_id": str(i), "sheet_number": n, "sheet_title": t, "discipline": "P"} for i, (n, t) in enumerate((("P-101", "PLUMBING GROUND FLOOR PLAN"), ("P-102", "PLUMBING SECOND FLOOR PLAN"),
             ("P-103", "PLUMBING TYPICAL FLOOR PLAN"), ("P-104", "PLUMBING TYPICAL FLOOR PLAN (3RD THRU 9TH)"), ("P-300", "PLUMBING RISER DIAGRAM")))]
    find = getattr(P, "unnamed_sheets", lambda p: [])
    assert [u["sheet"] for u in find(pages)] == ["P-103"]              # a GROUND FLOOR is a floor with a name of its own, and (3RD THRU 9TH) says which floors


# ── what holds the slab ────────────────────────────────────────────────────

def test_a_column_that_stands_only_under_the_slab_is_in_the_way_like_one_that_goes_on():
    st = [m for f in "123" for m in columns(f)] + [member("1", "column", 300, 100, 324, 124, tag="T9")]
    d = build([riser("2", "S-1", "sanitary", 312, 112, '4" S UP&DN')], structure=st, rule=RULE)["2"]
    t = [x for x in d["trouble"] if "column" in x["text"]]
    assert t and d["sleeves"][0]["trouble"] and "under this slab" in t[0]["text"]


def test_a_beam_the_framing_plan_names_and_the_structure_pass_did_not_keep_is_in_the_way():
    beam = {"S2": {"beams": [{"mark": "2BM-9", "polygon_s": [[250 * PPI, 180 * PPI], [400 * PPI, 180 * PPI], [400 * PPI, 210 * PPI], [250 * PPI, 210 * PPI]], "width_in": 30.0}], "unread": ["2BM-8"]}}
    d = made([riser("2", "ST-2", "storm", 320, 195, '6" ST UP&DN')], beams=beam, rule=RULE)["2"]
    assert any("beam 2BM-9" in x["text"] for x in d["trouble"])
    assert "2BM-8" in words(d), "a beam whose lines were not read is not passed over"


def test_a_beam_drawn_as_two_broken_lines_with_its_mark_between_is_read_and_one_without_lines_is_named():
    from types import SimpleNamespace
    B = pytest.importorskip("lib.plan_sleeve_beams")
    dash = lambda y: [{"colour": (0, 0, 0), "items": [("l", (x, y), (x + 8, y))]} for x in range(100, 300, 12)]
    word = lambda t, x, y: (t, x - 12, y - 3, x + 12, y + 3, "ltr")
    page = SimpleNamespace(drawings=dash(200.0) + dash(236.0), directed_word_boxes=[word("2BM-9", 200, 218), word("2BM-8", 200, 260), word("B1", 200, 300)])
    got = B.read_beams(page, 1.5)
    b, = got["beams"]
    assert b["mark"] == "2BM-9" and b["width_in"] == pytest.approx(24, abs=0.1) and "2BM-8" in got["unread"]
    assert B.read_beams(page, None)["beams"] == [], "without a scale no width is known"


def test_what_a_framing_plan_says_of_openings_is_found_among_its_notes():
    B = pytest.importorskip("lib.plan_sleeve_beams")
    got = B.opening_notes('1. CONCRETE SHALL BE 5000 PSI. 2. SEE THE ARCHITECT FOR OPENINGS. 3. NO CORE SHALL BE MADE IN A SLAB WITHOUT A WRITTEN APPROVAL OF THE ENGINEER. 4. TOP OF SLAB IS +10.00.')
    assert got == ["3. NO CORE SHALL BE MADE IN A SLAB WITHOUT A WRITTEN APPROVAL OF THE ENGINEER."]


def _joisted():
    j = [dict(member(f, "joist_bay", 0, 0, 600, 200), attrs={"size": "8J12", "spacing_in": 16}) for f in "123"]
    return build([riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN')], structure=[m for f in "123" for m in columns(f)] + j, rule=RULE)["2"]


def test_a_floor_of_joists_is_not_spoken_of_as_a_poured_slab():
    d = _joisted()
    t = words(d)
    assert "joist" in t.lower() and "NOT CHECKED against any joist" in t
    assert not any(w in t.lower() for w in ("pour", "reinforcing", "stud rail"))
    book = " ".join(str(c.value) for ws in cells(H.in_plain_words(d)) for r in ws for c in r if c.value)
    assert "joist" in book and "joist" in str(W.floor_payload(H.in_plain_words(d), {})["checked"]["text"])
    assert "joist" in D.dxf(H.in_plain_words(d), META).decode("ascii")


def test_the_engineers_own_words_on_openings_are_quoted_on_every_paper():
    note = "4. NO CORE SHALL BE MADE IN A SLAB WITHOUT A WRITTEN APPROVAL OF THE ENGINEER."
    d = H.in_plain_words(made([riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN')], opening_notes={"S2": [note]}, rule=RULE)["2"])
    book = " ".join(str(c.value) for ws in cells(d) for r in ws for c in r if c.value)
    for paper in (words(d), book, D.dxf(d, META).decode("ascii"), str(W.floor_payload(d, {}))):
        assert "WITHOUT A WRITTEN APPROVAL" in " ".join(paper.split())


def test_a_framing_sheet_that_could_not_be_used_is_not_covered_by_the_one_that_could():
    bad = dict(member("2", "column", 500, 400, 512, 418), placement="unplaced", polygon_a=None, s_sheet={"page_id": "S2b", "sheet_number": "S-202", "sheet_title": "FRAMING PLAN PART B", "file_name": "s.pdf", "page_number": 2},
               registration={"usable": False, "refused": "the walls of the two sheets do not agree"})
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN')], structure=[m for f in "123" for m in columns(f)] + [bad], rule=RULE)["2"]
    assert "NOT CHECKED against what S-202 draws" in words(d)
    assert "S-202" in W.floor_payload(H.in_plain_words(d), {})["checked"]["text"]


# ── grid lines and the scale ───────────────────────────────────────────────

def test_no_dimension_runs_to_a_name_that_another_line_of_the_sheet_has_too():
    """Grid 2 is proven, and a second line called 2 was left out as unproven: "from 2" could be either."""
    left = [{"name": "2", "why": "no printed distance reaches it"}]
    g = dict(GRID, left_out=left)
    x = G.to_grid((210 * PPI, 100 * PPI), g, PPI)
    assert x is None or "2" != str(x["x"].get("grid") or x["x"].get("name") or x["x"].get("from"))
    d = build([riser("2", "S-1", "sanitary", 210, 100, '4" S UP&DN')], grids={"S2": g}, rule=RULE)["2"]
    s, = d["sleeves"]
    assert "of 2" not in str(H.dim_words((s["dims"] or {}).get("x"), s["tolerance_in"], None))


def test_a_proven_grid_wins_over_the_scale_a_title_prints():
    out = {"scales": {"A2": 0.75}, "scale_notes": {}}
    settle = getattr(P, "_settle_scales", lambda *a: None)
    settle(out, {"A2": [(1.5, "S-102")]}, {}, {"A2": {"sheet_number": "A-102"}})
    assert out["scales"]["A2"] == 1.5 and "S-102" in out["scale_notes"]["A2"]["text"]
    out = {"scales": {"A2": 0.75}, "scale_notes": {}}
    settle(out, {}, {"A2": [(1.5, "S-102")]}, {"A2": {"sheet_number": "A-102"}})
    assert "A2" not in out["scales"], "two printed scales that contradict one another, nothing proven: neither is used"


# ── the papers ─────────────────────────────────────────────────────────────

def test_a_sheet_made_in_the_evening_carries_the_day_it_was_in_new_york():
    assert W.date_of("2026-12-25T00:30:00+00:00") == "December 24, 2026"
    assert H.day_words("2026-12-25T00:30:00+00:00") == "December 24, 2026"
    assert W.date_of("2026-07-01T03:59:00+00:00", None) == "June 30, 2026" and W.date_of("2026-12-24") == "December 24, 2026"


def test_the_drawing_file_shows_the_marks_that_were_not_read_and_keeps_the_letters_of_a_name():
    from test_sleeve_shop_drawing_places import base
    rows = [riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN'), base("2", record_type="pipe_symbols", symbols=[], unread=[{"x": 300.0, "y": 90.0, "r": 3.0, "at_arch": (300.0, 90.0), "why": "the app could not read a name there"}])]
    d = H.in_plain_words(build(rows, rule=RULE)["2"])
    t = D.dxf(d, {"project": "Se\u00f1or O\u2019Brien \u2013 \u00c9glise"}).decode("ascii")
    assert "Senor O'Brien - Eglise" in t
    assert "MARK-NOT-READ" in t and "\n?\n" in t.replace("\r", "")


def test_the_phone_gives_the_same_tolerance_as_the_sheet():
    d = H.in_plain_words(build([riser("2", "S-1", "sanitary", 100, 100, '4" S UP&DN')], rule=RULE)["2"])
    d["tolerance"] = dict(d["tolerance"])
    assert Z.said(d["tolerance"]["total_in"]) in W.floor_payload(d, {})["tolerance"]


def test_the_list_begins_under_the_plan_when_it_does_not_all_go_there():
    rows = [riser("2", f"S-{i}", "sanitary", 20 + 60 * (i % 25), 30 + 72 * (i // 25), '4" S UP&DN') for i in range(300)]
    got = H.sheets(H.in_plain_words(build(rows, rule=RULE)["2"]), {}, META)
    assert len(got["pages"]) >= 2
    import pypdfium2 as pdfium
    f = pdfium.PdfDocument(H.write(got["pages"], "t", H.DRAFT))
    assert "SLEEVE SCHEDULE" in f[0].get_textpage().get_text_range()
    f.close()


def test_the_words_round_a_crowded_place_are_put_where_they_were_and_quickly():
    """The search for free places looks at the few lines near a place, not at all of them, and gives the same answer."""
    import random
    from lib import plan_sleeve_place_text as T
    r = random.Random(5)
    t = T.Taken((0, 0, 1000, 1000))
    for i in range(300):
        x, y = r.uniform(0, 900), r.uniform(0, 900)
        t.add(i, [(x, y, x + 30, y + 8)], [(x, y, x + r.uniform(-60, 60), y + r.choice((0.0, r.uniform(-60, 60))))], open=i % 5 == 0)
    boxes, segs, own = t.boxes, t.segs, [t.boxes[3][1]]

    def one(b, s):                                       # clipped, one by one
        lo, hi = 0.0, 1.0
        for p, q, a, z in ((s[0], s[2], b[0], b[2]), (s[1], s[3], b[1], b[3])):
            if abs(q - p) < 1e-9:
                if not a < p < z:
                    return False
            else:
                u, v = sorted(((a - p) / (q - p), (z - p) / (q - p)))
                lo, hi = max(lo, u), min(hi, v)
        return hi - lo > 1e-6
    for _ in range(200):
        x, y = r.uniform(0, 900), r.uniform(0, 900)
        b, s = (x, y, x + 40, y + 10), (x, y, x + r.uniform(-90, 90), y + r.uniform(-90, 90))
        want = T.TEXT * sum(q[0] < b[2] + 1.2 and q[2] > b[0] - 1.2 and q[1] < b[3] + 1.2 and q[3] > b[1] - 1.2 for _w, q in boxes) + T.THROUGH * sum(one(b, q) for _w, q in segs)
        assert t.cost([b], []) == want
        got = t.cost([], [s], own) - sum(T.ALONG * bool(T._along(__import__("numpy").array([q], float), s if not hasattr(T, "_pairs") else __import__("numpy").array([s], float))) for _w, q in segs)
        assert round(got) == T.THROUGH * sum(one(q, s) for w, q in boxes if w not in t.open and q != own[0])


def test_the_list_of_floors_without_a_drawing_comes_last_and_another_job_does_not_wait():
    import server
    src = inspect.getsource(server.get_sleeve_sheets_pdf)
    assert src.index("_sleeve_sheet(got, d)") < src.index("_slv.cover")

    async def go():
        there: set = set()
        order = []

        async def make(job, hold):
            async with server._sleeve_turn(job, lambda: job in there):
                if job not in there:
                    order.append(f"start {job}")
                    await hold()
                    there.add(job)
                    order.append(f"end {job}")
        slow = asyncio.Event()
        first = [asyncio.create_task(make("one", slow.wait)) for _ in range(2)]
        await asyncio.sleep(0)
        await asyncio.wait_for(make("two", lambda: asyncio.sleep(0)), 5)
        slow.set()
        await asyncio.gather(*first)
        return order
    assert asyncio.run(go()) == ["start one", "start two", "end two", "end one"]


def test_a_service_without_a_riser_name_is_said_without_a_computer_word():
    from types import SimpleNamespace as N
    for tag, said in ((None, "its tag says vent and its line is drawn as sanitary"), ("V-1", "its tag says vent (V-1) and its line is drawn as sanitary")):
        m = N(rows=[{"tag_id": tag, "tag_system": "vent"}], service="sanitary", also=[], tags=[], sheet="P-101", page="p")
        assert said in P._doubts(m, None, {})


@pytest.mark.parametrize("why, said", [
    ("the sheet is drawn mirrored against the architect's plan; registration not confident: margin 1.09 under 1.30 over the second peak", ["mirrored", "lined up"]),
    ("the offset (1.0, 2.0) holds 9 anchors; registration not confident: margin 1.03 under 1.30; wall check: no", ["lined up"]), ("it is laid on another architect's plan", ["another architect"])])
def test_a_framing_sheet_that_was_not_used_is_named_with_a_reason_a_builder_can_read(why, said):
    rows = [riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" DN')]
    lost = member("2", "shear_wall", 0, 0, 90, 12, placement="refused", polygon_a=None, refused=why, s_sheet={"page_id": "S9", "sheet_number": "S-209", "sheet_title": "PART PLAN", "file_name": "s.pdf", "page_number": 9}, registration={"usable": False, "refused": why})
    d = H.in_plain_words(build(rows, structure=columns("1") + columns("2") + [lost], rule=RULE)["2"])
    t, = [t for t in H.not_held(d) if "S-209" in t]
    assert all(w in t for w in said) and not any(w in t for w in ("registration", "margin", "peak", "anchor", "offset")) and t.count("lined up") <= 1
