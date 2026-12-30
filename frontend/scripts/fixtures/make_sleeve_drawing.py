"""Makes sleeve_drawing.json, sleeve_place.png and sleeve_plan.png for the mount smoke: an INVENTED three-floor building through the real backend code
(lib/plan_sleeve_store), so the screen is mounted on the shapes the server really sends. Run: python scripts/fixtures/make_sleeve_drawing.py"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACK = HERE.parents[2] / "backend"
sys.path[:0] = [str(BACK), str(BACK / "tests")]

import test_sleeve_duct_and_riser_holes as D  # noqa: E402
import test_sleeve_fixture_outlets as F  # noqa: E402
import test_sleeve_holes_where_no_slab_is as N  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
import test_sleeve_shop_drawing_sheets as T  # noqa: E402
from lib import plan_sleeve_added as A  # noqa: E402
from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_shafts as SF  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

META = {"project": "Smoke Site", "date": "December 5, 2026"}
rows = T.crowded(9) + [M.ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}), (240, 60, "sanitary", {})),
                       M.riser("1", "S-90", "sanitary", 300, 250, '4" DN'), M.riser("2", "S-90", "sanitary", 300, 250, '4" UP')]
bath = F.Plan()
bath.room(230, 180).bathroom(tags=True)
bath.room(330, 180).bathroom(tags=True, drain=False)                # a tub without a drain mark: listed, not drawn
# a duct beside a pipe, one the next floor does not show, and a sprinkler riser
ducts = [D.sheet("1", [D.mark(302, 252, "12X8 UP", 12, 8), D.mark(520, 60, "8X8 UP", 8, 8)]), D.sheet("2", [D.mark(302, 252, "12X8 DN", 12, 8)]),
         D.sheet("1", [D.mark(560, 200, '4" STANDPIPE RISER UP', d=4)], trade="sprinkler"), D.sheet("2", [D.mark(560, 200, '4" STANDPIPE RISER UP/DN', d=4, tag="FSP-1")], trade="sprinkler")]
held = dict(D.held(ducts, plumbing=rows), fixtures=F.held({"P-102": bath}))
electric = {"sheets": [], "lighting": ["E-100"]}                      # lights, and no drawing that shows a riser
bare = S.floors(held, {}, electric=electric)
held["electric_rooms"] = {d["frame"]["a_page_id"]: [{"text": "ELECTRIC CLOSET", "at_pt": [420.0, 180.0]}] for d in bare if d["floor"]["key"] == "2"}
order = [d["floor"]["key"] for d in bare]
places, _why = A.carried(held, bare, "2", (424.0, 176.0), ["2"])
person_ = A.with_added({}, "filed", "r-smoke-one", A.said_by_person("electric", None, 4, 3, "across"), order, places,
                       {f: "the two plans show nothing at the same place" for f in order if f != "2"}, "Pat Smith", "u1", "2026-12-05T11:00:00")
# an elevator, a stair and a duct shaft, by their names and the walls about them
LIFT, STAIR, SHAFT = (470, 20, 540, 80), (130, 170, 185, 250), (560, 40, 590, 80)
held["shafts"] = {f"A{f}": {"names": [N.name("elevator", "ELEVATOR", LIFT), N.name("stair", "STAIR A", STAIR), N.name("shaft", "MECH SHAFT", SHAFT)], "rooms": []} for f in "123"}
walls = N.pages(N.ring(*LIFT), N.ring(*STAIR), N.ring(*SHAFT))
out = {}
RULE = {"rule": {"add_in": 2.0, "by": "Pat Smith", "at": "2026-12-05T10:00:00", "suggested_by_app": True}}
for name, person in (("no_rule", {}), ("ready", RULE), ("added", dict(RULE, added=person_["added"]))):
    docs = [H.in_plain_words(d) for d in S.floors(held, dict({"answers": []}, **person), electric=electric, walls=walls)]
    out[name] = {"list": S.list_payload(docs, person, sets=[{"track": "filed", "label": "Filed set"}], track="filed", made_at="2026-12-05T10:00:00Z", date=META["date"]),
                 "floors": {d["floor"]["key"]: S.floor_payload(d, person) for d in docs}}
made = S.drawn(next(d for d in docs if d["floor"]["key"] == "2"), {}, META)
png, w, h = H.picture(made["pdf"], 0, 1200, made["plan"], colours=64)
for k in ("ready", "added"):                                          # as a floor whose sizes come from the riser diagram says it
    out[k]["floors"]["2"]["sleeves"][0]["pipe_from"] = "size from P-501, 1st to 2nd floor"
two = next(d for d in docs if d["floor"]["key"] == "2")
page, corner = H.place_page(two, {})
from lib.plan_sleeve_pdf import write  # noqa: E402
place, pw, ph = H.picture(write([page], "Place", H.DRAFT), 0, 1500, colours=64)
(HERE / "sleeve_place.png").write_bytes(place)
out["map"] = {"width": pw, "height": ph, "corner_pt": list(corner), "pt_per_dot": page.w / pw, "ppi": two["frame"]["ppi"], "page_pt": list(A.page_of(two)), "rulers": A.rulers(two), "shown": A.shown(two), "draft": H.DRAFT,
              "said": [{"at": at, "dims": A.dims_of(at, two)[0]} for at in ([424.0, 176.0], [120.0, 60.0], [250.5, 210.25])]}
near = out["map"]["near"] = SF.map_of(two)
spots = [(x, y) for x in range(-40, 720, 19) for y in range(-40, 350, 17)]
out["map"]["held"] = []                                               # what the server says of a hole of a person's at each place: the screen must say the same
for i, (x, y) in enumerate(spots):
    size, trade = (None, 2, 4, 8)[i % 4], ("electric", "refrigerant")[i // 4 % 2]
    d_in = near["hole"]["by_size"][f"{size:g}"] if size else near["hole"]["none"]
    hole = E._Hole("X", (x * M.PPI, y * M.PPI), d_in / 2, bool(size), near["tol"], {"basis": "person", "trade": trade})
    got = [(t["of"], t["how"], t["area"]["kind"] if t["of"] == "area" else None) for t in SF.holds(hole, two)]
    out["map"]["held"].append(json.dumps({"at": list(hole.at), "size": size, "trade": trade, "says": got}))          # one line each
out["picture"] = {"width": w, "height": h, "pages": len(made["titles"]), "title": made["titles"][0], "draft": H.DRAFT}
(HERE / "sleeve_plan.png").write_bytes(png)
(HERE / "sleeve_drawing.json").write_text(json.dumps(out, indent=0, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
