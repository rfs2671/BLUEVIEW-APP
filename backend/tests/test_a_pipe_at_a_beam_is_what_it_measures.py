"""HOW FAR A PIPE STANDS IN A BEAM, AND WHETHER IT PASSES THE SLAB, ARE TWO FACTS. What the place is (a finding, or a place to check on site) is made of the two each time one of them is
known anew: a person says that the pipe goes through, that it ends, or takes it back, or the drawings show it (plan_clash_beam_floor.class_of). Made-up drawings only."""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_beam_is_proven_by_its_schedule as B  # noqa: E402
import test_a_drop_ends_at_its_fixture as D  # noqa: E402
import test_a_drop_is_always_on_the_sheet as A  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_drops_told as TD  # noqa: E402
from lib import plan_model3d_systems as M  # noqa: E402

X0, Y0 = 490.0, 267.0
#: where the pipe's middle is drawn at a beam that lies between y 250 and 284: {name: y}
AT = {"middle": Y0, "edge": 248.5, "clear": 200.0}
FINDING, SITE = "clash_flag", "clash_within_tolerance"
#: what it is where it passes the slab
IS = {"middle": FINDING, "edge": SITE, "clear": None}


def read(*pipes, rows=None):
    """The rows as the clash pass stores them, of a floor with a beam."""
    got = C.check_gated(rows or B.frame("3") + B.frame("4"), list(pipes), B.sheets(("3", "4")), sleeves=[], scales={"a3": 1.125, "a4": 1.125})
    import datetime
    return C.pass_rows(got, project_id="p", company_id="c", now=datetime.datetime(2026, 1, 1))


def drop(where, note="CW DROP", x=X0, tag="P-1", **k):
    return dict(B.pipe("3", x, AT[where], note=note, tag=tag), pipe_systems=["cold water"], **k)


def verdict(state, where="middle", x=X0, **k):
    hole = state in ("open", "through", "shown")
    return {"at": (x, AT[where]), "r": 1.1, "service": "cold water", "tag": "P-1", "hole": hole, "sure": state not in ("open", "called"), "state": state, "line": None if state == "open" else "CW DROP",
            "sheet": "P-103", "by": "Pat" if state in ("person", "through") else None, "why": "w", **k}


def told(*vs):
    return {"t": TD.Told([{"page_id": "a3", "floor": "3", "drops": list(vs)}])}


def beams(rows):
    return [r for r in rows if r.get("record_type") in (FINDING, SITE) and (r.get("frame") or {}).get("element") == "beam"]


def words(x):
    return " ".join(words(v) for v in (x.values() if isinstance(x, dict) else x)) if isinstance(x, (dict, list, tuple)) else str(x)


def book(payload):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(C.xlsx_bytes(payload)))
    return " ".join(str(c) for ws in wb for row in ws.iter_rows(values_only=True) for c in row if c is not None)


def seen(rows, *vs):
    """(what the place is, the list as it is sent to the screen, the workbook)."""
    got = TD.clash_rows(rows, told(*vs)) if vs else TD.clash_rows(rows, {})
    payload = C.route_payload(got)
    kinds = [r["record_type"] for r in beams(got)]
    assert len(kinds) <= 1
    return kinds[0] if kinds else None, payload, book(payload), got


@pytest.mark.parametrize("where", list(AT))
def test_the_place_is_what_it_measures_once_the_pipe_goes_through_and_only_then(where):
    rows = read(drop(where))
    kept = repr(rows)
    plain = read(drop(where, note="CW DN"))                                       # the same pipe with a note that says it goes down: what the list must come to
    first = seen(rows)
    assert first[0] == (SITE if where != "clear" else None)
    for state in ("open", "through", "person", "through", "shown", "called", "ends", "open"):
        kind, payload, sheet, got = seen(rows, verdict(state, where))
        if where == "clear":
            assert kind is None and not payload["items"]
            continue
        e, = beams(got)[0]["entries"]
        if state in ("through", "shown"):
            as_dn = beams(plain)[0]
            assert kind == IS[where] == as_dn["record_type"] and "site_why" not in e and "called_drop" not in e
            assert {k: e[k] for k in ("within_tolerance", "tolerance_basis", "overlap_in", "centre_depth_in")} == {k: as_dn["entries"][0][k] for k in ("within_tolerance", "tolerance_basis", "overlap_in", "centre_depth_in")}
            row = beams(got)[0]
            assert [row[k] for k in ("flag_id", "label", "kind", "of_kind", "overlap_in", "counts")] == [as_dn[k] for k in ("flag_id", "label", "kind", "of_kind", "overlap_in", "counts")]
            item, other = payload["items"][0], C.route_payload(plain)["items"][0]
            assert item["status"] == other["status"] and item.get("plain") == other.get("plain")
            assert payload["summary"]["headline"] == C.route_payload(plain)["summary"]["headline"]                  # the counts on the screen
            for text in (words(item), sheet):
                assert "goes on through this floor" in text and "not known" not in text
        else:
            assert kind == SITE and e["within_tolerance"] and e["measured"] == beams(rows)[0]["entries"][0]["measured"]
            why = {"open": "If this one goes on through this floor", "person": "Pat said that it ends", "called": "to be checked", "ends": "shown to end"}[state]
            assert why in e["site_why"] and why in words(payload["items"][0]) and why in sheet, state
    assert repr(rows) == kept                                                       # the stored rows are as they were: what is taken back leaves nothing
    assert seen(rows)[1] == first[1]


def test_a_finding_that_a_person_ends_stays_with_the_reason_and_comes_back():
    rows = read(drop("middle", note='1" CW DN'))
    assert beams(rows)[0]["record_type"] == FINDING
    kind, payload, sheet, got = seen(rows, verdict("person"))
    assert kind == SITE and len(payload["items"]) == 1 and "Pat said that it ends" in words(payload["items"][0]) and "Pat said that it ends" in sheet
    assert beams(got)[0]["entries"][0]["measured"]["within_tolerance"] is False
    assert seen(rows)[0] == FINDING


def test_one_member_with_two_pipes_is_a_finding_and_a_place_to_check():
    rows = read(drop("middle"), drop("middle", x=540.0, tag="P-2"))
    assert [(r["record_type"], len(r["entries"])) for r in beams(rows)] == [(SITE, 2)]
    got = beams(TD.clash_rows(rows, told(verdict("through"))))
    assert [(r["record_type"], [e["tag"] for e in r["entries"]], r["counts"]["entries"]) for r in got] == [(FINDING, ["P-1"], 1), (SITE, ["P-2"], 1)] and len({r["flag_id"] for r in got}) == 2
    both = beams(TD.clash_rows(rows, told(verdict("through"), verdict("through", x=540.0))))
    assert [(r["record_type"], len(r["entries"])) for r in both] == [(FINDING, 2)]
    for r in got:
        assert not (r.get("evidence") or {}).get("per_pipe") or len(r["evidence"]["per_pipe"]) == len(r["entries"])
    back = beams(TD.clash_rows([dict(r) for r in read(drop("middle", note="CW DN"), drop("middle", x=540.0, tag="P-2"))], told(verdict("person"))))
    assert [(r["record_type"], len(r["entries"])) for r in back] == [(SITE, 2)]           # a finding and a place to check that are one again


@pytest.mark.parametrize("where", ["middle", "edge"])
def test_a_note_that_was_not_read_and_a_person_who_says_it(where):
    rows = read(drop(where, note=None))
    assert "was not read" in beams(rows)[0]["entries"][0]["site_why"]
    ask = dict(line=None, asked=True, by=None)
    assert seen(rows, verdict("through", where, **ask))[0] == IS[where]
    kind, payload, sheet, _g = seen(rows, verdict("person", where, **ask))
    assert kind == SITE and "does not go through this floor's slab" in words(payload["items"][0]) and "does not go through this floor's slab" in sheet


def test_what_the_drawings_show_counts_at_the_reading_already():
    rows = read(drop("middle", drop_goes_on="P-102 says \"CW UP\" under it"))
    assert [r["record_type"] for r in beams(rows)] == [FINDING]
    assert "the drawings show that it goes on" in words(C.route_payload(rows)["items"][0])


def test_a_pipe_that_comes_up_from_below_is_not_what_is_said_of_this_floor():
    rows = read(drop("middle", note="CW UP"))
    assert [(r["floor"], r["record_type"]) for r in beams(rows)] == [("4", FINDING)]
    up = {"t": TD.Told([{"page_id": "a4", "floor": "4", "drops": [verdict("person")]}])}
    assert [(r["floor"], r["record_type"]) for r in beams(TD.clash_rows(rows, up))] == [("4", FINDING)]


# ── what the sleeve drawing says of it, to all ──────────────────────────────

LOWER = {"shown": [T.riser("1", "P-1", "cold water", 100, 100, "CW UP & DN")]}


def test_the_drawings_that_show_it_going_on_say_so_to_all():
    """A plan under it that takes it on: a hole without a question, a pipe that goes on in the 3D, and a finding at a beam."""
    from lib import plan_drops as DR
    row = A.drop("2", "P-1", 100)
    docs = T.build([*D.LOW, *LOWER["shown"], row], riser_sheets=A.LOST)
    hole, = [s for s in docs["2"]["sleeves"] if s["tag"] == "P-1"]
    assert hole["drop_on"]["line"] == "CW DROP" and not hole.get("whole")
    v, = TD.verdicts(docs["2"])
    assert v["state"] == "shown" and v["hole"] and v["sure"] and "goes on through the floor" in v["why"]
    t = TD.Told([{k: f[k] for k in ("page_id", "floor", "drops")} for f in M.risers_of(list(docs.values())) if f["page_id"]])
    stood = t.row(D.stored(row, arch_page_id="A2"), "FLOOR_2")
    assert "goes on through the floor" in stood["drop_goes_on"] and "drop" not in stood and "drop_open" not in stood
    r = DR.stamp([D.stored(x) for x in (*LOWER["shown"], row)], [], D.SCALES)[-1]
    assert "drop" not in r and "goes on through the floor" in r["drop_goes_on"]


def test_over_http_the_list_the_workbook_the_sheet_and_the_3d_follow_one_answer(monkeypatch):
    """Said to end, said to go through, taken back: each time the four say the same of the pipe, whose middle is inside a beam."""
    import asyncio
    from unittest.mock import patch

    import test_sleeve_drawing_routes as W
    from lib import plan_sleeve_store as SV
    from lib import rate_limits

    def ask(call):                                        # (more sign-ins than five minutes allow)
        rate_limits.reset_counter()
        return W.ask(db, "admin", call)[0]
    server, pid = W.server, str(W.PROJ)
    row = A.drop("2", "P-1", 100)
    inp = {"plumbing": [*D.LOW, D.WATER, row], "structure": [m for f in "123" for m in T.columns(f)], "scales": D.SCALES, "titles": {}, "grids": {f"S{f}": T.GRID for f in "123"}, "shifts": [], "rules": [],
           "proofs": {}, "page_sizes": {}, "risers": A.LOST}
    db = W.db_with(dict(W.held(), data=SV.pack(inp)))
    # the same pipe in the clash pass, at a beam of the 2nd floor: the plan and the place are those of the sleeve drawing
    dx, dy = X0 - 100 * T.PPI, Y0 - 100 * T.PPI
    stored = read(drop("middle"))
    for r in beams(stored):
        r.update(track="filed", floor="2", level="FLOOR_2", a_sheet={"page_id": "A2", "sheet_number": "A-102.00"})
        r["frame"] = dict(r["frame"], polygon_a=[[x - dx, y - dy] for x, y in r["frame"]["polygon_a"]])
        for e in r["entries"]:
            e.update(x=e["x"] - dx, y=e["y"] - dy)
    db[C.COLLECTION].docs += [dict(r, _id=f"c{i}", project_id=pid) for i, r in enumerate(r for r in stored if r in beams(stored) or r["record_type"] == "clash_summary")]
    monkeypatch.setattr(server, "_model3d_soon", lambda *_a, **_k: None)
    server._CLASH_LISTS.clear()

    async def look():
        with patch.object(server, "db", db):
            await server._model3d_make_risers(pid)
            return (await server._clash_stored(pid))["payload"], (await server._drops_told(pid))[0]["filed"]

    def four():
        payload, t = asyncio.run(look())
        doc = ask(("GET", "/2", None)).json()
        stood = t.row(D.stored(row, arch_page_id="A2"), "FLOOR_2")
        item, = payload["items"]
        hole, = [s for s in doc["sleeves"] if s["riser"] == "P-1"] or [None]
        sheet = "ring" if doc["drops"] else "hole, to confirm" if "may end here" in " ".join(hole["confirm"]) else "hole"
        assert bool(hole) != bool(doc["drops"])
        return (item["status"], sheet, "ends" if stood.get("drop") else "open" if stood.get("drop_open") else "on", words(item), book(payload))
    site, finding = C.STATUS_WITHIN, C.route_payload(read(drop("middle", note="CW DN")))["items"][0]["status"]
    assert site != finding
    q = next(q for q in ask(("GET", "/2", None)).json()["questions"] if q["kind"] == "drops")
    put = lambda value, **k: ask(("PUT", "/2/answer", {"id": q["id"], "value": value, **k}))                    # noqa: E731
    first = four()
    assert first[:3] == (site, "hole, to confirm", "open")
    looked = [c["id"] for c in q["choices"]]
    assert put("yes", looked=looked).status_code == 200
    ends = four()
    assert ends[:3] == (site, "ring", "ends") and "said that it ends" in ends[3] and "said that it ends" in ends[4]
    assert put(looked, looked=looked).status_code == 200
    on = four()
    assert on[:3] == (finding, "hole", "on") and "said that it goes on through this floor" in on[3] and "said that it goes on through this floor" in on[4]
    assert put("not_sure").status_code == 200
    assert four() == first
