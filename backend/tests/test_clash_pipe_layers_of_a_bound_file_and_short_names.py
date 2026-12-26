"""Pipes on layers of a bound reference file ("PB-FLOOR|P-SANR-PIPE") or with short office names ("P-SAN") are read when the sheet proves they are its own
pipe work; otherwise the layers are named, and no sentence says that an arrow misses its pipe or that a floor's pipes were compared."""
import math
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_floors as F  # noqa: E402
from lib import plan_clash_pages as CP  # noqa: E402
from lib import plan_stacks as PS  # noqa: E402

W, H = 2592.0, 1728.0
STANDARD = ("P-SANR-PIPE", "P-SANR-VENT", "P-DOMW-CPIP", "P-DOMW-HPIP", "P-STRM-PIPE", "P-NGAS-PIPE")
SHORT = ("P-SAN", "P-VENT", "P-CW", "P-HW", "P-STORM", "P-GAS")


def stroke(items, layer, colour=(0, 0, 0)):
    xs, ys = [p[0] for it in items for p in it[1:]], [p[1] for it in items for p in it[1:]]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": layer, "colour": colour, "width": 0.7, "filled": False, "type": "s"}


def circle(x, y, r, layer, colour=(0, 0, 0)):
    k, c = 0.5523 * r, []
    for a in range(4):
        t, u = a * math.pi / 2, (a + 1) * math.pi / 2
        p, q = (x + r * math.cos(t), y + r * math.sin(t)), (x + r * math.cos(u), y + r * math.sin(u))
        c.append(("c", p, (p[0] - k * math.sin(t), p[1] + k * math.cos(t)), (q[0] + k * math.sin(u), q[1] - k * math.cos(u)), q))
    return stroke(c, layer, colour)


def line(x0, y0, x1, y1, layer, colour=(0, 0, 0)):
    return stroke([("l", (x0, y0), (x1, y1))], layer, colour)


def sheet(layers, colour=(0, 0, 0), more=(), n=6, spread=1.0):
    """A plan with a pipe seen end-on and a run to it for each of n pipes, spread over the sheet, over a grey background of walls."""
    ds = [line(300, 200 + 90 * k, 2000, 200 + 90 * k, "X-ARCH|A-WALL", (170, 170, 170)) for k in range(12)]
    for k in range(n):
        x, y, l = 400 + 250 * k * spread, 300 + 150 * k * spread, layers[k % len(layers)]
        ds += [circle(x, y, 3.0, l, colour), line(x + 3, y, x + 120 * spread, y, l, colour)]
    return types.SimpleNamespace(drawings=ds + list(more), width=W, height=H, words=[], rotation=0)


def read(pages, monkeypatch):
    """What the stacks reader sees on each page: [(pipes, runs, systems, the reason it gives when it sees none)]."""
    rows = [{"page_id": f"p{k}", "sheet_number": f"P-10{k}", "sheet_title": "1ST FLOOR PLUMBING PLAN"} for k in range(len(pages))]
    got = []
    keep = PS.locate

    def seen(page, **kw):
        out = keep(page, **kw)
        got.append((out["pipes"], len(out["pipe_segments"]), {PS.layer_system(s[2]) for s in out["pipe_segments"]}))
        return out
    with monkeypatch.context() as m:
        m.setattr(PS, "locate", seen)
        PS.run_stacks([("filed", rows)], lambda p: pages[int(p["page_id"][1:])], reader=lambda png: [])
    return got


@pytest.mark.parametrize("names", [["PB-FLOOR|" + s for s in STANDARD], ["PB-FLOOR$0$" + s for s in STANDARD], ["PB-FLOOR|" + s for s in SHORT], SHORT])
def test_pipes_of_a_bound_plumbing_file_and_of_short_names_are_read_like_the_standard_ones(names, monkeypatch):
    usual, his = read([sheet(STANDARD)], monkeypatch), read([sheet(names)], monkeypatch)
    assert usual == his and his[0][0] == 6 and his[0][1] == 6
    assert {"sanitary", "vent", "cold water", "hot water", "storm", "gas"} <= his[0][2]


@pytest.mark.parametrize("names, kw", [
    (["PB-FLOOR|P-SANR-PIPE"], {"more": [line(300, 200, 900, 200, "PB-FLOOR|A-WALL")]}),       # the file brings a building too: a background
    (["PB-FLOOR|P-SANR-PIPE", "PB-CELLAR|P-SANR-PIPE"], {}),                                    # two files: which is this floor's?
    (["PB-FLOOR|P-SANR-PIPE"], {"colour": (170, 170, 170)}),                                    # pale, as backgrounds are
    (["X-Gas Notes|P-SANR-PIPE"], {}),                                                          # a note
    (["PB-FLOOR|P-SANR-PIPE"], {"spread": 0.1}),                                                # samples in one corner
    (["P-SAN"], {"spread": 0.1}),
])
def test_what_is_not_proven_to_be_the_sheets_own_pipe_work_is_not_read_and_is_named(names, kw, monkeypatch):
    pg = sheet(names, **kw)
    assert read([pg], monkeypatch)[0][:2] == (0, 0)
    from lib import plan_pipe_layers as N
    said = PS.no_pipe_layer(N.named(pg))
    assert said.startswith(CP.NO_PIPE_LAYER) and all(l in said for l in names)
    assert CP.plain_reason(said) == said and "arrow" not in said


def test_a_sheet_with_its_own_pipes_takes_none_from_a_bound_file(monkeypatch):
    own = read([sheet(STANDARD)], monkeypatch)
    both = sheet(STANDARD, more=[circle(500, 1500, 3.0, "PB-FLOOR|P-SANR-PIPE"), line(503, 1500, 900, 1500, "PB-FLOOR|P-SANR-PIPE"), circle(950, 1500, 3.0, "P-SAN")])
    assert read([both], monkeypatch) == own


def test_a_roof_with_three_pipes_in_a_corner_is_read_by_what_the_other_plans_prove(monkeypatch):
    roof = lambda: sheet(["PB-ROOF|P-SANR-VENT"], n=3, spread=0.1)
    assert read([roof()], monkeypatch)[0][0] == 0
    assert [g[0] for g in read([sheet(["PB-FLOOR|" + s for s in STANDARD]), roof()], monkeypatch)] == [6, 3]


def test_lettering_and_fixtures_are_no_pipes():
    from lib import plan_pipe_layers as N
    assert not any(N.usual_name(l) for l in ("P-SAN-TEXT", "P-ANNO", "P-TEXT - CW", "P-FIXT", "P-EQPM", "P-VENTILATION", "A-WALL", "P-SANR-FIXT"))


def test_a_floor_of_which_only_the_holes_were_compared_is_not_said_to_have_its_pipes_compared():
    rows = [{"floor": "1", "status": F.PARTIAL, "done": "pipes and sleeves checked against columns and walls", "gaps": ["one thing"]},
            {"floor": "2", "status": F.PARTIAL, "done": "sleeves checked against columns and walls", "gaps": ["no pipe could be read on P-101"]}]
    said = F.summarise(rows, "ducts")["line"]
    assert "Pipes compared with columns and walls in part: floor 1." in said
    assert "Only the pipe holes (sleeves) compared with columns and walls, not the pipes: floor 2." in said
