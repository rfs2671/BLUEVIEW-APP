"""Makes sleeve_drawing.json and sleeve_plan.png for the mount smoke: an INVENTED three-floor building through the real backend code
(lib/plan_sleeve_store), so the screen is mounted on the shapes the server really sends. Run: python scripts/fixtures/make_sleeve_drawing.py"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACK = HERE.parents[2] / "backend"
sys.path[:0] = [str(BACK), str(BACK / "tests")]

import test_sleeve_duct_and_riser_holes as D  # noqa: E402
import test_sleeve_fixture_outlets as F  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
import test_sleeve_shop_drawing_sheets as T  # noqa: E402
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
out = {}
for name, person in (("no_rule", {}), ("ready", {"rule": {"add_in": 2.0, "by": "Pat Smith", "at": "2026-12-05T10:00:00", "suggested_by_app": True}})):
    docs = [H.in_plain_words(d) for d in S.floors(held, dict({"answers": []}, **person))]
    out[name] = {"list": S.list_payload(docs, person, sets=[{"track": "filed", "label": "Filed set"}], track="filed", made_at="2026-12-05T10:00:00Z", date=META["date"]),
                 "floors": {d["floor"]["key"]: S.floor_payload(d, person) for d in docs}}
made = S.drawn(next(d for d in docs if d["floor"]["key"] == "2"), {}, META)
png, w, h = H.picture(made["pdf"], 0, 1200, made["plan"], colours=64)
out["picture"] = {"width": w, "height": h, "pages": len(made["titles"]), "title": made["titles"][0], "draft": H.DRAFT}
(HERE / "sleeve_plan.png").write_bytes(png)
(HERE / "sleeve_drawing.json").write_text(json.dumps(out, indent=0, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
