"""CLASH v1 report: the flag list and one overlay crop per flag, from local PDFs. LOCAL, READ-ONLY.

    python scripts/clash_report.py --pdfs C:/Users/asddd/boyland-pdfs \\
        --tracks prod_tracks.json --out C:/Users/asddd/bv-worktrees/C1/flags
    python scripts/clash_report.py --pdfs ... --tracks ... --structural structural.json \\
        --stacks stacks.json --out ...

`--tracks` is the glyph pass's tracks as JSON, {track: [index row, ...]} (sheet_number,
sheet_title, file_name, page_number, page_id) - what server._glyph_pages returns, read
find()-only. Without `--structural` / `--stacks` the two inputs are computed here, exactly
as the glyph pass would (lib.plan_structural.run_tracks, lib.plan_stacks.run_stacks); with
them, their saved output is read ({"result": ...} as this script saves them, or the bare
result).

Writes, in --out:
  flags.json          lib.plan_clash.check: flags, within_tolerance, not_checked, skipped, summary
  review_items.json   one review_queue.from_clash item per flag (BUILT, NOT ENQUEUED)
  <nn>_<kind>_....png one overlay crop per flag, labelled "flag for engineer review" - or, for an
                      entry whose overlap is smaller than the sheets' registration residual,
                      "within drawing tolerance, verify on site" - with the overlap and the residual
  index.png           a contact sheet of every crop

Nothing is written anywhere else: no database, no network. Every flag says
plan_clash.FLAG_LABEL; nothing here says pass, fail or clear.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_clash as C  # noqa: E402
from scripts.probe_helpers import require_fields  # noqa: E402

DPI = 216                   # 3x display pt
PAD_PT = 60.0               # 40 in of context around the flagged geometry
MIN_W_PT = 420.0            # a narrow wall still gets a crop wide enough to read the room
SYSTEM_RGB = {"sanitary": (0, 70, 230), "vent": (0, 160, 190), "storm": (0, 140, 60),
              "cold water": (40, 90, 255), "hot water": (220, 60, 0), "hot water return": (200, 90, 40),
              "gas": (200, 160, 0)}


def _pdf(pdfs: Path, name: str) -> Path:
    p = pdfs / name
    if p.exists():
        return p
    want = re.sub(r"\s+", " ", re.sub(r"\s+\.pdf$", ".pdf", name)).strip().lower()
    for q in pdfs.iterdir():
        if re.sub(r"\s+", " ", q.name).strip().lower() == want:
            return q
    raise FileNotFoundError(name)


def _font(size):
    from PIL import ImageFont
    for f in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except Exception:
            pass
    return ImageFont.load_default()


def _of(f):
    """The clash kind an item is about: a within-tolerance item says which flag it left."""
    return f.get("of_kind") or f["kind"]


def _n(v):
    return "n/a" if v is None else f"{v:.2f}"


def _numbers(f):
    """The two numbers Roy's rule reads, on one line: the overlap and the residual (with its parts)."""
    r = f.get("residual")
    if r is None:
        return (f"overlap {f['overlap_in']:g} in  |  registration residual: not on the rows "
                f"(no max_in), the tolerance rule is not applied")
    return (f"overlap {f['overlap_in']:g} in  |  registration residual {r['residual_in']:g} in = "
            f"{C.RESIDUAL_RULE} = {_n(r['p_to_a_max_in'])} + {_n(r['s_to_a_max_in'])}  "
            f"(rms {_n(r['p_to_a_rms_in'])} / {_n(r['s_to_a_rms_in'])})")


def _sigma_line(f):
    """Per item: how many of its entries stay clashes at 3 sigma instead of the worst case."""
    ents = f.get("pieces") or f.get("stacks") or []
    bs = [C.sigma_bound(e.get("residual", f.get("residual"))) for e in ents]
    if not ents or any(b is None for b in bs):
        return "3-sigma sensitivity: not computed (the rows carry no rms residual); the ruling is the worst case"
    require_fields(ents, "overlap_in")          # the field is declared before it is counted on
    n = sum(1 for e, b in zip(ents, bs) if e["overlap_in"] >= b)
    return (f"sensitivity only: at 3 sigma ({bs[0]:g} in) {n} of {len(ents)} entries here would be a flag; "
            f"the ruling stays the worst case ({f.get('residual_in')} in)")


def _flag_geometry(f):
    out = [tuple(p) for p in f["frame"]["polygon_a"]]
    for p in f.get("pieces") or []:
        out += [tuple(q) for q in p["points"]]
    for s in f.get("stacks") or []:
        out += [(s["x"] - s["r"], s["y"] - s["r"]), (s["x"] + s["r"], s["y"] + s["r"])]
    if f["kind"] == C.KIND_INCONSISTENCY:
        for s in (f["stack"], f["agreed"]):
            out += [(s["x"] - s["r"], s["y"] - s["r"]), (s["x"] + s["r"], s["y"] + s["r"])]
        for p in f.get("reclassified_pieces") or []:
            out += [tuple(q) for q in p["points"]]
    return out


def render_flag(f, pdfs: Path, plumbing_rows, out_png: Path):
    """One crop: the A plan, the frame polygon (red), its hold-down zones
    (purple) and their 2 in tolerance (dashed), every pipe of the plumbing
    sheet nearby (pale), the flagged pieces or stacks highlighted, and a
    header that says FLAG_LABEL with sheets, tags, track and both margins."""
    from PIL import Image, ImageDraw
    from lib.plan_page import PlanPage
    a = f["a_sheet"]
    pg = PlanPage(str(_pdf(pdfs, a["file_name"])), int(a["page_number"]))
    try:
        x0, y0, x1, y1 = C.bbox(_flag_geometry(f))
        grow = max(0.0, (MIN_W_PT - (x1 - x0)) / 2 - PAD_PT)
        x0, y0 = max(0.0, x0 - PAD_PT - grow), max(0.0, y0 - PAD_PT)
        x1, y1 = min(pg.width, x1 + PAD_PT + grow), min(pg.height, y1 + PAD_PT)
        base = pg.render((x0, y0, x1, y1), DPI)
    finally:
        pg.close()
    s = DPI / 72.0
    g = base.convert("L").point(lambda v: 255 - (255 - v) * 0.45).convert("RGBA")
    ov = Image.new("RGBA", g.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    T = lambda x, y: ((x - x0) * s, (y - y0) * s)        # noqa: E731
    # context: every pipe of the flagged plumbing sheet(s) in the crop, pale
    sheets = {x.strip() for x in str(f["plumbing"].get("sheet_number") or "").split(",")}
    for prow in plumbing_rows:
        if (prow.get("record_type") != "pipe_segments" or prow.get("track") != f["track"]
                or prow.get("plumbing_sheet") not in sheets
                or str((prow.get("a_sheet") or {}).get("page_id")) != str(a.get("page_id"))):
            continue
        for sg in prow.get("segments") or []:
            if x0 <= sg[0] <= x1 and y0 <= sg[1] <= y1:
                c = SYSTEM_RGB.get(sg[4], (90, 90, 90))
                d.line([T(sg[0], sg[1]), T(sg[2], sg[3])], fill=c + (90,), width=2)
        for cv, sy in prow.get("curves") or []:
            if cv and x0 <= cv[0][0] <= x1 and y0 <= cv[0][1] <= y1:
                c = SYSTEM_RGB.get(sy, (90, 90, 90))
                d.line([T(*p) for p in cv], fill=c + (90,), width=2)
    fr = f["frame"]
    d.polygon([T(*p) for p in fr["polygon_a"]], fill=(220, 20, 60, 55), outline=(220, 20, 60, 255),
              width=3)
    tol = C.pts(f["tolerance_in"])
    for z in fr["hold_down_zones"]:
        d.polygon([T(*p) for p in z["polygon_a"]], fill=(150, 0, 200, 70), outline=(150, 0, 200, 255),
                  width=3)
        zx0, zy0, zx1, zy1 = C.bbox(z["polygon_a"])
        _dashed_rect(d, T(zx0 - tol, zy0 - tol), T(zx1 + tol, zy1 + tol), (150, 0, 200, 255))
    for p in f.get("pieces") or []:
        c = SYSTEM_RGB.get(f.get("system"), (0, 0, 0))
        hot = p.get("hold_down_end") is not None
        col = (255, 120, 0, 255) if hot else c + (255,)
        d.line([T(*q) for q in p["points"]], fill=col, width=5 if hot else 4)
    for st in f.get("stacks") or []:
        cx, cy = T(st["x"], st["y"])
        rr = max(st["r"] * s, 6)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(230, 0, 160, 255), width=4)
        if _of(f) == C.KIND_STACK:
            _dashed_circle(d, cx, cy, (st["r"] + tol) * s, (230, 0, 160, 255))
    if f["kind"] == C.KIND_INCONSISTENCY:
        for p in f.get("reclassified_pieces") or []:
            d.line([T(*q) for q in p["points"]], fill=(150, 150, 150, 255), width=5)
        st, ag = f["stack"], f["agreed"]
        (cx, cy), (ax, ay) = T(st["x"], st["y"]), T(ag["x"], ag["y"])
        rr = max(st["r"] * s, 6)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(230, 0, 160, 255), width=4)
        _dashed_circle(d, ax, ay, rr, (0, 150, 90, 255))
        d.line([(ax, ay), (cx, cy)], fill=(0, 150, 90, 255), width=2)
    img = Image.alpha_composite(g, ov)
    dr = ImageDraw.Draw(img)
    if f["kind"] == C.KIND_INCONSISTENCY:
        st, ag = f["stack"], f["agreed"]
        cx, cy = T(st["x"], st["y"])
        dr.text((cx + 14, cy - 10), f"{st['tag_id']} as drawn ({st['plumbing_sheet']})",
                fill=(180, 0, 120, 255), font=_font(18))
        ax, ay = T(ag["x"], ag["y"])
        dr.text((ax + 14, ay - 10), f"{st['tag_id']} where {', '.join(ag['sheets'])} agree",
                fill=(0, 110, 60, 255), font=_font(18))
    for st in f.get("stacks") or []:
        cx, cy = T(st["x"], st["y"])
        dr.text((cx + 14, cy - 10), f"{st['tag_id']} ({st['plumbing_sheet']})", fill=(180, 0, 120, 255),
                font=_font(18))
    head = [w for line in _header(f) for w in (textwrap.wrap(line, 150) or [line])]
    F = _font(17)
    hh = 24 * len(head) + 12
    canvas = Image.new("RGB", (max(img.width, 1300), img.height + hh), (255, 255, 255))
    canvas.paste(img.convert("RGB"), (0, hh))
    cd = ImageDraw.Draw(canvas)
    cd.rectangle([0, 0, canvas.width, 30], fill=(255, 230, 0))
    for k, line in enumerate(head):
        cd.text((8, 6 + 24 * k), line, fill=(0, 0, 0), font=_font(19) if k == 0 else F)
    canvas.save(out_png)
    return canvas.size


def _dashed_rect(d, p0, p1, col, dash=8):
    (ax, ay), (bx, by) = p0, p1
    for (sx, sy), (ex, ey) in (((ax, ay), (bx, ay)), ((bx, ay), (bx, by)), ((bx, by), (ax, by)),
                               ((ax, by), (ax, ay))):
        L = math.hypot(ex - sx, ey - sy)
        n = max(1, int(L // dash))
        for i in range(0, n, 2):
            t0, t1 = i / n, min(1.0, (i + 1) / n)
            d.line([(sx + (ex - sx) * t0, sy + (ey - sy) * t0), (sx + (ex - sx) * t1, sy + (ey - sy) * t1)],
                   fill=col, width=2)


def _dashed_circle(d, cx, cy, r, col):
    for i in range(0, 36, 2):
        d.arc([cx - r, cy - r, cx + r, cy + r], i * 10, i * 10 + 10, fill=col, width=2)


def _header_inconsistency(f):
    fr, a = f["frame"], f["a_sheet"]
    c = f["counts"]
    ag = f["agreed"]
    lines = [f"{C.FLAG_LABEL.upper()}  -  drawing inconsistency (not a clash): {f['message']}",
             f"track {f['track']}  |  level {f['level']}  |  frame {fr['label']}  |  "
             f"A {a['sheet_number']} ({a['file_name']} p{a['page_number']})  |  "
             f"S {fr['s_sheet']['sheet_number']}  |  P {f['plumbing']['sheet_number']}",
             f"registration margins (best / second peak): {C.margins_text(f)}",
             f["detail"],
             f"at the agreed position the stack's overlap with the frame is {ag['overlap_in']:g} in "
             f"(registration residual {ag['residual_in'] if ag['residual_in'] is not None else 'n/a'} in)",
             f"{c['reclassified_pieces']} drawn pipe pieces on the offset stack are listed here instead of "
             f"as pipe flags ({c['straight']} straight, {c['curved']} curved; grey)"]
    if f.get("structure_note"):
        lines.append(f["structure_note"])
    lines.append("magenta: stack as drawn  |  green dashed: where the other floors agree  |  red: frame polygon")
    return lines


def _header(f):
    if f["kind"] == C.KIND_INCONSISTENCY:
        return _header_inconsistency(f)
    fr, a = f["frame"], f["a_sheet"]
    kind = {C.KIND_PIPE: "pipe pieces inside a shear wall / braced frame",
            C.KIND_HOLD_DOWN: f"pipe pieces within {f['tolerance_in']:g} in of a hold-down end post",
            C.KIND_STACK: f"stacks inside or within {f['tolerance_in']:g} in of a frame"}[_of(f)]
    c = f.get("counts") or {}
    tol = f["kind"] == C.KIND_TOLERANCE
    lines = [(f"{C.TOLERANCE_LABEL.upper()}  -  not a clash flag: {kind}" if tol
              else f"{C.FLAG_LABEL.upper()}  -  {kind}"),
             f"track {f['track']}  |  level {f['level']}  |  frame {fr['label']}  |  "
             f"A {a['sheet_number']} ({a['file_name']} p{a['page_number']})  |  S {fr['s_sheet']['sheet_number']}"
             f"  |  P {f['plumbing']['sheet_number']}" + (f"  |  system {f['system']}" if f.get("system") else ""),
             _numbers(f) + ("  -  every entry here is smaller than its residual" if tol else ""),
             f"registration margins (best / second peak): {C.margins_text(f)}"]
    if _of(f) == C.KIND_STACK:
        lines.append(f"{c.get('stacks')} riser(s), 0 horizontal runs  |  stacks: " + "; ".join(
            f"{s['tag_id']} {s['relation']}, overlap {s['overlap_in']:g} in vs residual "
            f"{s['residual_in'] if s.get('residual_in') is not None else 'n/a'}"
            + (f" (rim {s['edge_clearance_in']} in from the face)"
               if s.get("edge_clearance_in") is not None else "")
            + f", gap {s['distance_in']} in" for s in f["stacks"]))
    else:
        lines.append(f"pieces {c.get('pieces')} ({c.get('straight')} straight, {c.get('curved')} curved) = "
                     f"{c.get('runs')} horizontal run(s) + {c.get('risers')} riser(s)  |  "
                     f"within {f['tolerance_in']:g} in of an end post: {c.get('in_hold_down_zone')}  |  "
                     f"touching an end post as drawn: {c.get('touching_end_post')}  (orange = in the zone)")
    lines.append(_sigma_line(f))
    pb = f.get("pair_basis")
    if pb:
        lines.append(f"pair: A {pb['a']}  |  S {pb.get('s', 'n/a')}  |  P {', '.join(pb['p']) or 'n/a'}  |  "
                     f"both print {pb['level']}; registration only places the sheets")
    if f.get("structure_note"):
        lines.append(f["structure_note"])
    if _of(f) != C.KIND_STACK:
        ov = sorted(p["overlap_in"] for p in f.get("pieces") or [])
        if ov:
            lines.append(f"each piece's overlap against "
                         f"{'the end post' if _of(f) == C.KIND_HOLD_DOWN else 'the frame'}: "
                         f"min {ov[0]:g} / max {ov[-1]:g} in")
    lines.append("red: frame polygon  |  purple: hold-down zone (end post), dashed: +2 in  |  pale: the sheet's other pipes")
    return lines


def one_per_group(items):
    """The crops the rulings need: one per distinct place (frame tag, kind, system) - the filed
    track's FLOOR_4 when it has the place, else the first - and every inconsistency item of the
    filed track. The other floors and the owner's set repeat the same wall."""
    prefer = {"FLOOR_4": 0, "MEZZANINE": 1}
    best = {}
    for k, f in enumerate(items):
        place = (f["frame"].get("tag") or f["frame"]["label"], f["kind"], f.get("of_kind"), f.get("system"),
                 f["stack"]["tag_id"] if f["kind"] == C.KIND_INCONSISTENCY else None)
        rank = (f["track"] != "filed", prefer.get(f["level"], 9), k)
        if place not in best or rank < best[place][0]:
            best[place] = (rank, f)
    return [f for _r, f in sorted(best.values(), key=lambda t: t[0][2])]


def s_line(res):
    return res["summary"]["sensitivity"]["text"]


def _is_roof(title):
    from lib.plan_structural import title_level
    return title_level(title) in ("ROOF", "BULKHEAD") or "ROOF" in str(title or "").upper()


def render_roof_not_checked(res, pdfs: Path, plumbing_rows, pages, out_png: Path):
    """The roof area that is NOT checked, marked so. Left: the architectural roof plan the unplaced
    roof stacks and pipes were paired to, hatched and stamped NOT CHECKED. Right: the plumbing roof
    sheet around the stack tags that could not be placed (their own P-sheet position - the only one
    there is, because the registration to the roof was refused). Nothing here is a finding."""
    from PIL import Image, ImageDraw
    from lib.plan_page import PlanPage
    nc = [n for n in res["not_checked"] if n.get("what") in ("stack", "pipes")
          and (_is_roof((n.get("a_sheet") or {}).get("sheet_title"))
               or _is_roof((pages.get(next((r.get("plumbing_page_id") for r in plumbing_rows
                                            if r.get("plumbing_sheet") == n.get("plumbing_sheet")), None)) or {})
                           .get("sheet_title")))]
    if not nc:
        return None
    sheets = sorted({n["plumbing_sheet"] for n in nc if n.get("plumbing_sheet")})
    a = next((n["a_sheet"] for n in nc if n.get("a_sheet")), None)
    panels = []
    if a:
        pg = PlanPage(str(_pdf(pdfs, a["file_name"])), int(a["page_number"]))
        try:
            im = pg.render((0, 0, pg.width, pg.height), 72).convert("RGB")
        finally:
            pg.close()
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for x in range(-im.height, im.width, 28):
            d.line([(x, im.height), (x + im.height, 0)], fill=(220, 20, 60, 70), width=2)
        d.rectangle([0, 0, im.width - 1, im.height - 1], outline=(220, 20, 60, 255), width=6)
        im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
        d = ImageDraw.Draw(im)
        d.text((24, 24), f"NOT CHECKED: {a['sheet_number']} roof area (track {nc[0].get('track')})",
               fill=(200, 0, 40), font=_font(40))
        panels.append(im)
    for sh in sheets:
        tags = [r for r in plumbing_rows if r.get("plumbing_sheet") == sh and r.get("record_type") == "stack"
                and r.get("tag_at") and not r.get("footprint_arch")]
        row = next((r for r in plumbing_rows if r.get("plumbing_sheet") == sh and r.get("plumbing_file")), None)
        if not row:
            continue
        pg = PlanPage(str(_pdf(pdfs, row["plumbing_file"])), int(row["plumbing_page"]))
        try:
            xs = [t["tag_at"][0] for t in tags] or [pg.width / 2]
            ys = [t["tag_at"][1] for t in tags] or [pg.height / 2]
            x0, y0 = max(0, min(xs) - 150), max(0, min(ys) - 150)
            x1, y1 = min(pg.width, max(xs) + 150), min(pg.height, max(ys) + 150)
            im = pg.render((x0, y0, x1, y1), 108).convert("RGB")
        finally:
            pg.close()
        d = ImageDraw.Draw(im)
        for t in tags:
            cx, cy = (t["tag_at"][0] - x0) * 1.5, (t["tag_at"][1] - y0) * 1.5
            d.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], outline=(220, 20, 60), width=4)
            d.text((cx + 24, cy - 10), f"{t.get('tag_id')} - NOT CHECKED", fill=(200, 0, 40), font=_font(20))
        d.rectangle([0, 0, im.width - 1, im.height - 1], outline=(220, 20, 60), width=6)
        d.text((12, 8), f"NOT CHECKED: {sh} roof stacks, unplaced", fill=(200, 0, 40), font=_font(26))
        panels.append(im)
    why = sorted({n["reason"] for n in nc})[0]
    head = [f"NOT CHECKED  -  the roof: {len(nc)} stack/pipe entries on {', '.join(sheets)} are placed on no plan",
            "why: " + why, "limit: the roof has no checked frame to compare against; no flag or clear is claimed for it"]
    head = [w for line in head for w in (textwrap.wrap(line, 160) or [line])]
    H = max(p.height for p in panels) if panels else 100
    canvas = Image.new("RGB", (max(1300, sum(p.width for p in panels) + 8 * len(panels)), H + 24 * len(head) + 14),
                       (255, 255, 255))
    cd = ImageDraw.Draw(canvas)
    cd.rectangle([0, 0, canvas.width, 30], fill=(255, 230, 0))
    for k, line in enumerate(head):
        cd.text((8, 6 + 24 * k), line, fill=(0, 0, 0), font=_font(19) if k == 0 else _font(17))
    x = 0
    for p in panels:
        canvas.paste(p, (x, 24 * len(head) + 14))
        x += p.width + 8
    canvas.thumbnail((2600, 2600))
    canvas.save(out_png)
    return canvas.size


def contact_sheet(pngs, out_png: Path, cols=4, w=480, footer=None):
    from PIL import Image, ImageDraw
    thumbs = []
    for p in pngs:
        im = Image.open(p).convert("RGB")
        im.thumbnail((w, w * 2))
        thumbs.append((p, im))
    if not thumbs:
        return None
    rows = math.ceil(len(thumbs) / cols)
    hmax = max(im.height for _p, im in thumbs) + 22
    sheet = Image.new("RGB", (cols * (w + 8), rows * hmax + 70), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    d.text((8, 8), f"{C.FLAG_LABEL.upper()} / {C.TOLERANCE_LABEL.upper()} - {len(thumbs)} crops "
                   f"(flags, within-tolerance items, drawing inconsistencies)", fill=(0, 0, 0), font=_font(22))
    for k, (p, im) in enumerate(thumbs):
        x, y = (k % cols) * (w + 8), 40 + (k // cols) * hmax
        sheet.paste(im, (x, y + 20))
        d.text((x + 2, y + 2), Path(p).stem[:60], fill=(0, 0, 0), font=_font(13))
    if footer:
        d.text((8, sheet.height - 28), footer[:230], fill=(0, 0, 0), font=_font(14))
    sheet.save(out_png)
    return sheet.size


def _result(path):
    got = json.load(open(path, encoding="utf-8"))
    return got.get("result", got)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdfs", required=True)
    ap.add_argument("--tracks", help="{track: [index rows]} (needed unless both inputs are given)")
    ap.add_argument("--structural", help="saved plan_structural.run_tracks output")
    ap.add_argument("--stacks", help="saved plan_stacks.run_stacks output")
    ap.add_argument("--out", required=True)
    ap.add_argument("--company-id", default="(company)")
    ap.add_argument("--project-id", default="(project)")
    ap.add_argument("--no-crops", action="store_true")
    ap.add_argument("--all-crops", action="store_true",
                    help="a crop for every flag and inconsistency (default: one per distinct place)")
    args = ap.parse_args(argv)
    pdfs, out = Path(args.pdfs), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tracks = None
    if args.tracks:
        tracks = [(t, list(ps)) for t, ps in json.load(open(args.tracks, encoding="utf-8")).items()
                  if not t.startswith("_")]

    def open_page(p):
        from lib.plan_page import PlanPage
        return PlanPage(str(_pdf(pdfs, p["file_name"])), int(p["page_number"]))

    if args.structural:
        st = _result(args.structural)
    else:
        from lib import plan_structural
        st = plan_structural.run_tracks(tracks, open_page)
    # a row's registration carries no rms_in / max_in (T3's rows): the S->A residual is read from the
    # track summary's pairs, which keep the whole registration
    groups = [st] if "rows" in st else list(st.values())
    structure = [r for t in groups
                 for r in C.with_s_residuals(t["rows"], (t.get("summary") or {}).get("pairs") or [])]
    if args.stacks:
        plumbing = _result(args.stacks)["rows"]
    else:
        from lib import plan_stacks
        plumbing = plan_stacks.run_stacks(tracks, open_page, None, 56.0)["rows"]
    pages = {}
    for _t, ps in (tracks or []):
        for p in ps:
            pages[str(p.get("page_id"))] = p
    res = C.check_gated(structure, plumbing, list(pages.values()))
    json.dump(res, open(out / "flags.json", "w", encoding="utf-8"), indent=1, default=str)
    items = C.review_items(res["flags"], args.company_id, args.project_id,
                           now=datetime.now(timezone.utc))
    json.dump(items, open(out / "review_items.json", "w", encoding="utf-8"), indent=1, default=str)
    pngs = []
    if not args.no_crops:
        items = res["flags"] + res["inconsistencies"] + res["within_tolerance"]
        for k, f in enumerate(items if args.all_crops else one_per_group(items), 1):
            name = re.sub(r"[^A-Za-z0-9_.-]+", "_", "_".join(str(x) for x in (
                f"{k:02d}", f["track"], f["level"], f["frame"]["label"].split(" (")[0],
                f["plumbing"]["sheet_number"],
                f.get("system") or ("stacks" if _of(f) == C.KIND_STACK else f["stack"]["tag_id"]),
                f["kind"] if f["kind"] != C.KIND_TOLERANCE else f"{f['kind']}_{f['of_kind']}")))
            png = out / f"{name}.png"
            render_flag(f, pdfs, plumbing, png)
            f["crop"] = str(png)
            pngs.append(png)
        roof = render_roof_not_checked(res, pdfs, plumbing, pages, out / "roof_not_checked.png")
        if roof:
            pngs.append(out / "roof_not_checked.png")
        contact_sheet(pngs, out / "index.png", footer=s_line(res))
        json.dump(res, open(out / "flags.json", "w", encoding="utf-8"), indent=1, default=str)
    s = res["summary"]
    print(f"{s['flags']} flags ({C.FLAG_LABEL}), {s['within_tolerance']} items ({C.TOLERANCE_LABEL}), "
          f"{s['inconsistencies']} drawing inconsistencies "
          f"({s['reclassified_pieces']} pipe pieces reclassified), {s['not_checked']} not checked, "
          f"{s['skipped']} skipped")
    for k, v in s["by_track_kind"].items():
        print(f"  {k}: {v}")
    print("  " + s_line(res))
    return res


if __name__ == "__main__":
    main()
