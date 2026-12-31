"""Makes sleeve_drawing.json, sleeve_looks.json, sleeve_place.png and sleeve_plan.png for the mount smoke: an INVENTED three-floor building through the real backend code
(lib/plan_sleeve_store), so the screen is mounted on the shapes the server really sends. Run: python scripts/fixtures/make_sleeve_drawing.py"""
import base64
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACK = HERE.parents[2] / "backend"
sys.path[:0] = [str(BACK), str(BACK / "tests")]

import test_a_drop_ends_at_its_fixture as DROP  # noqa: E402
import test_sleeve_duct_and_riser_holes as D  # noqa: E402
import test_sleeve_fixture_outlets as F  # noqa: E402
import test_sleeve_holes_where_no_slab_is as N  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
import test_sleeve_shop_drawing_sheets as T  # noqa: E402
from lib import plan_sleeve_added as A  # noqa: E402
from lib import plan_sleeve_engineer as E  # noqa: E402
from lib import plan_sleeve_looks as LK  # noqa: E402
from lib import plan_sleeve_shafts as SF  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

META = {"project": "Smoke Site", "date": "December 5, 2026"}
rows = T.crowded(9) + [M.ends("2", (120, 130, "sanitary", {}), (180, 130, "vent", {}), (240, 60, "sanitary", {})),
                       M.riser("1", "S-90", "sanitary", 300, 250, '4" DN'), M.riser("2", "S-90", "sanitary", 300, 250, '4" UP')]
# pipes the plans mark DROP and no sheet ends: one question, with the plan itself round each riser
rows += [M.riser(f, tag, "cold water", x, 235, "CW DROP") for f, tag, x in (("2", "W-21", 60), ("2", "W-22", 420), ("2", "W-23", 600))]
bath = F.Plan()
bath.room(230, 180).bathroom(tags=True)
bath.room(330, 180).bathroom(tags=True, drain=False)                # a tub without a drain mark: listed, not drawn
# a duct beside a pipe, one the next floor does not show, and a sprinkler riser
ducts = [D.sheet("1", [D.mark(302, 252, "12X8 UP", 12, 8), D.mark(520, 60, "8X8 UP", 8, 8)]), D.sheet("2", [D.mark(302, 252, "12X8 DN", 12, 8)]),
         D.sheet("1", [D.mark(560, 200, '4" STANDPIPE RISER UP', d=4)], trade="sprinkler"), D.sheet("2", [D.mark(560, 200, '4" STANDPIPE RISER UP/DN', d=4, tag="FSP-1")], trade="sprinkler")]
held = dict(D.held(ducts, plumbing=rows), fixtures=F.held({"P-102": bath}), risers=[DROP.unread("W-21", "W-22", "W-23", service="cold water")])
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
                 "floors": {d["floor"]["key"]: S.floor_payload(d, person, docs) for d in docs}}
made = S.drawn(next(d for d in docs if d["floor"]["key"] == "2"), {}, META)
png, w, h = H.picture(made["pdf"], 0, 1200, made["plan"], colours=64)
for k in ("ready", "added"):                                          # as a floor whose sizes come from the riser diagram says it
    out[k]["floors"]["2"]["sleeves"][0]["pipe_from"] = "size from P-501, 1st to 2nd floor"
two = next(d for d in docs if d["floor"]["key"] == "2")


def plan_of(sheet):
    """The plumbing plan of a floor as its drawing file has it: the rooms and fixtures in grey, each pipe with its arrow and printed note in black."""
    import fitz
    p = fitz.open().new_page(width=700 * M.PPI + 60, height=360 * M.PPI + 60)
    grey, q = (0.62, 0.64, 0.66), M.PPI
    for x in range(0, 700, 90):
        p.draw_rect((x * q, 60 * q, (x + 86) * q, 330 * q), color=grey, width=1.2)
        p.draw_rect(((x + 6) * q, 195 * q, (x + 36) * q, 255 * q), color=grey, width=0.6, radius=0.2)
        p.draw_oval(((x + 50) * q, 200 * q, (x + 66) * q, 226 * q), color=grey, width=0.6)
        p.insert_text(((x + 44) * q, 300 * q), "BATH", fontsize=5, color=grey)
    for r in rows:
        if r["plumbing_page_id"] != sheet:
            continue
        for x, y in [r["stack_at"]] if r["record_type"] == "stack" else [(t["x"], t["y"]) for t in r["symbols"]]:
            p.draw_circle((x, y), 2.2, color=(0, 0, 0), width=0.8)
        if r["record_type"] == "stack":
            x, y = r["tag_at"]
            p.draw_line((r["stack_at"][0] + 3, r["stack_at"][1]), (x - 13, y), color=(0, 0, 0), width=0.5)
            p.draw_circle((x, y), 11, color=(0, 0, 0), fill=(1, 1, 1), width=0.8)
            p.insert_text((x - 9, y + 2), r["tag_id"], fontsize=6)
            p.insert_text((x + 14, y + 2), (r["note_strokes"] or {"right": [""]})["right"][0], fontsize=7)
    return p


class Leaf:
    """That page, with what plan_sleeve_looks asks of a lib.plan_page page."""

    def __init__(self, sheet):
        self.p = plan_of(sheet)
        self.width, self.height = self.p.rect.width, self.p.rect.height
        self.directed_word_boxes = [(w[4], w[0], w[1], w[2], w[3], 0) for w in self.p.get_text("words")]

    def render(self, clip, dpi):
        import fitz
        from PIL import Image
        m = self.p.get_pixmap(clip=fitz.Rect(*clip), dpi=int(dpi))
        return Image.frombytes("RGB", (m.width, m.height), m.samples)


looks, leaves = {}, {}
for qd in two["questions"]:
    got = [k for k in LK.pages(qd, docs, two) if k["page_id"].startswith("P-10")]
    looks[qd["id"]] = []
    for k in got:
        leaf = leaves.setdefault(k["page_id"], Leaf(k["page_id"]))
        lpng, lw, lh = LK.render(leaf, k, 760, leaf.directed_word_boxes)
        looks[qd["id"]].append({"image": base64.b64encode(lpng).decode("ascii"), "width": lw, "height": lh, "pages": len(got), "title": f"{k['sheet']}, {k['label']}", "draft": H.DRAFT})
(HERE / "sleeve_looks.json").write_text(json.dumps({k: v for k, v in looks.items() if v}, indent=0) + "\n", encoding="utf-8", newline="\n")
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
