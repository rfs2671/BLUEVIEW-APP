"""THE FLOOR PLAN PRINTED UNDER A 3D FLOOR.

The 3D model (lib/plan_model3d.py) is drawn in the base plan's own coordinates, so a floor's architectural plan can be laid under
its parts exactly where it belongs. This module says WHERE (which patch of which sheet, and which patch of the model that is, in
feet) and makes the clean picture of that patch.

  * `placements`  one row per floor of a built track. A floor gets a row ONLY when its sheet is the base plan or registers to it
                  (`usable`, the same test every part of that floor passed). Anything else gets none: a drawing laid down in
                  the wrong place would be worse than none.
  * `picture`     the patch cut from the page image the indexer already stored, loose small writing taken out, scaled down, one
                  grey channel. No PDF is opened and no model is asked anything.

The picture is an illustration: nothing is ever measured from it, and the viewer says small writing is left out of it."""
from __future__ import annotations

import hashlib
import io
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: raised whenever `picture` would draw the same patch differently: it is part of the stored name, so an old one is never served
PICTURE_VERSION = 1
#: the longest side of the picture, in dots
MAX_EDGE = 2048
#: the patch reaches this far past the parts of the model, in feet
MARGIN_FT = 1.5
#: loose marks smaller than this both ways (sheet points) are writing, ticks and dots: they are left out
SMALL_MARK_PT = 15.0
#: a patch larger than this (sheet points) is no floor plan on any real sheet
_MAX_PT = 8000.0


def placements(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[{level, sheet, page_id, box_pt: (x0, y0, x1, y1) on that sheet, box_ft: {x0, z0, x1, z1} in the model}], one per floor
    whose sheet is proven to line up. `result` is build_track's; every floor gets the same patch of the building, so the
    boards of a stack are all one size."""
    o = result.get("origin_pt") or {}
    out = result.get("outline_ft") or {}
    if not o.get("pt_per_ft") or not all(k in out for k in ("x0", "x1", "z0", "z1")):
        return []
    ppf = float(o["pt_per_ft"])
    parts: Dict[str, Counter] = {}
    for e in result.get("elements") or []:
        if e.get("level") and e.get("sheet") and e.get("kind") not in ("stair", "stair treads"):
            parts.setdefault(str(e["level"]), Counter())[str(e["sheet"])] += 1
    regs: Dict[str, List[dict]] = {}
    for r in result.get("registrations") or []:
        regs.setdefault(str(r.get("sheet_number")), []).append(r)
    ft = {"x0": out["x0"] - MARGIN_FT, "z0": out["z0"] - MARGIN_FT, "x1": out["x1"] + MARGIN_FT, "z1": out["z1"] + MARGIN_FT}
    rows = []
    for level, sheets in parts.items():
        sheet = sheets.most_common(1)[0][0]
        got = [r for r in regs.get(sheet, []) if r.get("usable") and r.get("page_id")]
        if len(got) != 1 or got[0].get("dx") is None or got[0].get("dy") is None:
            continue                      # not proven to line up, or two pages carry the number: no picture
        dx, dy = float(got[0]["dx"]), float(got[0]["dy"])
        box = (ft["x0"] * ppf + o["x"] + dx, ft["z0"] * ppf + o["y"] + dy, ft["x1"] * ppf + o["x"] + dx, ft["z1"] * ppf + o["y"] + dy)
        rows.append({"level": level, "sheet": sheet, "page_id": str(got[0]["page_id"]),
                     "made": str(got[0].get("created_at") or ""), "box_pt": tuple(round(v, 1) for v in box), "box_ft": {k: round(v, 3) for k, v in ft.items()}})
    return rows


def digest(page_id: str, made: str, box_pt: Sequence[float]) -> str:
    """What the picture depends on, as a short name: another drawing, patch or way of drawing gives another name."""
    said = "|".join([str(PICTURE_VERSION), page_id, made, *(f"{v:.1f}" for v in box_pt)])
    return hashlib.sha256(said.encode()).hexdigest()[:16]


def address(project_id: str, p: Dict[str, Any]) -> str:
    """Where the viewer fetches a placement's picture. The name changes when the picture would, so it may be kept for good."""
    box = ",".join(f"{v:.1f}" for v in p["box_pt"])
    return f"/api/projects/{project_id}/plan-model3d/floor/{p['page_id']}.webp?box={box}&v={digest(p['page_id'], p['made'], p['box_pt'])}"


def clean_box(values: Sequence[Any]) -> Optional[Tuple[float, float, float, float]]:
    """Four numbers from an address, as a box, or None when they are not one."""
    try:
        x0, y0, x1, y1 = (round(float(v), 1) for v in values)
    except (TypeError, ValueError):
        return None
    if not all(abs(v) < 1e5 for v in (x0, y0, x1, y1)) or not (1 < x1 - x0 < _MAX_PT and 1 < y1 - y0 < _MAX_PT):
        return None
    return x0, y0, x1, y1


def _writing(dark, k: float):
    """Where the loose small writing of `dark` (True = ink, `k` dots a point) is. A mark is writing when it is small both ways;
    the stroke under a room's name, with whatever letters touch it, goes with the name. Whatever touches a wall, a door or a
    long line stays. Worked in bands: a whole sheet's marks numbered at once would take a gigabyte of a small server."""
    import numpy as np
    from scipy import ndimage
    h, w = dark.shape
    gone = np.zeros((h, w), bool)
    small, longest, reach = SMALL_MARK_PT * k, 110.0 * k, int(12.0 * k)
    lap, step = int(longest) + reach + 2, max(1400, int(4 * longest))
    for y in range(0, h, step):
        y0, y1 = max(0, y - lap), min(h, y + step + lap)
        lab, n = ndimage.label(dark[y0:y1], np.ones((3, 3), bool))
        if not n:
            continue
        found = ndimage.find_objects(lab)
        size = [(s[0].stop - s[0].start, s[1].stop - s[1].start) for s in found]
        drop = np.zeros(n + 1, bool)
        for i, (sh, sw) in enumerate(size, 1):
            drop[i] = sh < small and sw < small
        marks = drop[lab]
        for i, (sh, sw) in enumerate(size, 1):
            if drop[i] or not ((sh < small and sw <= longest) or (sw < small and sh <= longest)):
                continue
            s = found[i - 1]
            if sw >= sh:
                near = marks[max(0, s[0].start - reach):s[0].stop, s[1]].any(axis=0)
            else:
                near = marks[s[0], max(0, s[1].start - reach):s[1].stop + reach].any(axis=1)
            drop[i] = near.mean() > 0.3
        for i, s in enumerate(found, 1):          # cut through by the band's own edge: the next band sees it whole
            if drop[i] and ((s[0].start == 0 and y0 > 0) or (s[0].stop == y1 - y0 and y1 < h)):
                drop[i] = False
        out = drop[lab]
        gone[y0:y1] |= ndimage.binary_dilation(out, iterations=2) & (out | (lab == 0))
    return gone


def picture(page_image: bytes, dpi: float, box_pt: Sequence[float], *, max_edge: int = MAX_EDGE) -> Optional[bytes]:
    """The patch `box_pt` (sheet points, top left origin) of a page image rendered at `dpi`, as a one-channel WebP: paper is
    white, ink is dark. A patch that reaches past the sheet's edge is paper there, so the picture always covers exactly the
    patch asked for. None when nothing of the patch is on the page."""
    import numpy as np
    from PIL import Image
    img = Image.open(io.BytesIO(page_image))
    said = (img.info.get("dpi") or (0, 0))[0]       # the renderer writes its own dots per inch into the picture: that is the truth
    k = (float(said) if round(said) in (250, 300) else float(dpi)) / 72.0
    if img.format == "JPEG":
        img.draft("L", img.size)                     # grey straight from the file: a third of the memory
    img = img.convert("L")
    x0, y0, x1, y1 = (int(round(v * k)) for v in box_pt)
    cx0, cy0, cx1, cy1 = max(x0, 0), max(y0, 0), min(x1, img.width), min(y1, img.height)
    if cx1 - cx0 < 8 or cy1 - cy0 < 8:
        return None
    a = np.full((y1 - y0, x1 - x0), 255, np.uint8)
    a[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] = np.asarray(img.crop((cx0, cy0, cx1, cy1)))
    del img
    a[_writing(a < 190, k)] = 255
    a[a > 235] = 255
    h, w = a.shape
    r = max(h, w) / float(max_edge)
    im = Image.fromarray(a)
    if r > 1:
        im = im.resize((max(1, round(w / r)), max(1, round(h / r))), Image.BOX)
        # a hairline thinner than a dot has gone grey in the scaling: it is brought back up, evenly for every line
        lut = [255 - round(255 * min(1.0, ((255 - v) / 255.0) * 1.9) ** 0.8) for v in range(256)]
        im = im.point(lut)
    buf = io.BytesIO()
    im.save(buf, format="WEBP", quality=58, method=4)
    return buf.getvalue()
