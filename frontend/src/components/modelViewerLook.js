/**
 * THE LOOK OF THE 3D BUILDING, AS PURE FUNCTIONS. No 3D library, no React, no clock: the viewer feeds in a part's
 * extras and gets back how to paint it; the suite runs them directly.
 *
 * One picture rule: the building reads at a glance. Walls are solid and calm (a warm wall colour with a darker top, so the
 * plan reads from above), windows are glass, doors are a different colour altogether (the leaf is the model's own geometry,
 * drawn open the way the drawing shows it), stairs are a soft translucent green. The printed-area boxes are NOT painted:
 * a box is where a label sits, not a room, so only the label's words are shown, beside where it sits.
 *
 * The colours are chosen here, from the part's kind and status, so a model made before windows, doors and openings
 * existed opens with the same look as one made after.
 */

/** How each kind of part is painted. `side` the faces, `top` the faces that point up (walls only), `opacity` 1 = solid. */
export const LOOK = {
  // An architect's card model: warm card, and a dark top where a wall is cut through, as a drawing inks a cut wall.
  wall: { side: '#F4ECDC', top: '#2C3742', opacity: 1 },
  wall_light: { side: '#FFFCF5', top: '#93A0AD', opacity: 1 },
  window: { side: '#8CC6E4', top: '#8CC6E4', opacity: 0.55 },
  door: { side: '#D08A4A', top: '#8C4F1C', opacity: 1 },
  opening: { side: '#EBBE3C', top: '#C79A12', opacity: 0.85 },
  stair: { side: '#3FAE93', top: '#3FAE93', opacity: 0.34 },
  'stair treads': { side: '#0F6F5C', top: '#0F6F5C', opacity: 1 },
  // A concrete column: cool grey with a dark top, clearly neither a wall nor a door.
  column: { side: '#A9B0B7', top: '#37424E', opacity: 1 },
};

/** Structural kinds (beams, joist bays, posts, pipe runs...) are painted in quiet concrete until the person asks for their colours. */
export const STRUCTURE_MUTE = { toward: '#8F969C', mix: 0.94, opacity: 0.07 };

function norm(x) {
  return String(x == null ? '' : x).replace(/_/g, ' ').trim().toLowerCase();
}

/**
 * What a part is, for painting: { style, legendKind }.
 *   style       a key of LOOK, 'area' (not painted), or 'other' (a structural kind that keeps the colour the model gave it)
 *   legendKind  the kind the legend and the counts know it by ('lighter wall' is a wall whose length is not confirmed)
 * A wall is "lighter" when its status says the drawing shows it but its length is not confirmed (status "unproven"), or
 * the model painted it with the material "wall_read". A wall whose status is "window", or a part of kind "window", is a window.
 */
export function partStyle(extras, materialName) {
  const x = extras && typeof extras === 'object' ? extras : {};
  const kind = norm(x.kind || x.class);
  const status = norm(x.status);
  const mat = norm(materialName);
  if (kind === 'window' || (kind === 'wall' && status === 'window') || (!kind && mat === 'window')) return { style: 'window', legendKind: 'window' };
  if (kind === 'door' || (!kind && mat === 'door')) return { style: 'door', legendKind: 'door' };
  if (kind === 'opening' || (!kind && mat === 'opening')) return { style: 'opening', legendKind: 'opening' };
  if (kind === 'wall' || (!kind && /^wall/.test(mat))) {
    if (status === 'unproven' || mat === 'wall read') return { style: 'wall_light', legendKind: 'lighter wall' };
    return { style: 'wall', legendKind: 'wall' };
  }
  if (kind === 'column') return { style: 'column', legendKind: 'column' };
  if (kind === 'apartment label') return { style: 'apartment', legendKind: 'apartment label' };
  if (kind === 'stair') return { style: 'stair', legendKind: 'stair' };
  if (kind === 'stair treads') return { style: 'stair treads', legendKind: 'stair treads' };
  if (kind === 'area label') return { style: 'area', legendKind: 'area label' };
  return { style: 'other', legendKind: kind || null };
}

/** The sentence under a floor when it holds lighter walls. Not folded away anywhere: it is on the first screen. */
export const LIGHTER_WALLS_LEGEND = 'Lighter walls: read from the drawing, length not confirmed';
export function lighterNote(n, where = 'on this floor') {
  const k = Number(n) || 0;
  if (k <= 0) return '';
  return `${LIGHTER_WALLS_LEGEND}. ${k} ${where}.`;
}

/**
 * The words printed for a room's area label: the model's label is "area 2B" or "area MECHANICAL ROOM"; the tag is the
 * apartment number when the drawing printed one. Returns '' when the label says nothing a person can read.
 */
export function roomName(extras) {
  const x = extras && typeof extras === 'object' ? extras : {};
  let t = String(x.tag == null ? '' : x.tag).trim();
  if (!t) t = String(x.label == null ? '' : x.label).replace(/^\s*area\s+/i, '').trim();
  if (!t || /^(area|none|null|refused)$/i.test(t)) return '';
  if (t.length > 3 && t === t.toUpperCase()) t = t.charAt(0) + t.slice(1).toLowerCase();   // MECHANICAL ROOM -> Mechanical room
  return t.length > 22 ? `${t.slice(0, 21)}…` : t;
}

/**
 * The floor a person lands on: the lowest one. A building opens one floor at a time, not as a heap of every floor.
 * `floors` is bottom to top. Returns null for a one-floor model (there is nothing to pick between).
 */
export function openingFloor(floors) {
  const list = Array.isArray(floors) ? floors : [];
  return list.length > 1 ? list[0] : null;
}

/**
 * How far back a camera must sit, looking along -dir at `center`, for every one of `corners` [{x,y,z}] to land inside
 * `fill` (0.9) of the picture. Closed form: each corner needs distance >= its depth toward the camera plus its sideways
 * and upward reach over the field of view. `dir` is the unit vector from the target to the camera; world up is +Y.
 */
export function fitDistance(corners, center, dir, vfov, aspect, fill = 0.9) {
  const th = Math.tan(vfov / 2);
  const tw = th * aspect;
  // camera basis: right = up x dir (normalised), up2 = dir x right
  let rx = dir.z; let rz = -dir.x;       // (0,1,0) x dir
  let rn = Math.hypot(rx, rz);
  if (rn < 1e-9) { rx = 1; rz = 0; rn = 1; }
  rx /= rn; rz /= rn;
  const ux = dir.y * rz - dir.z * 0;     // dir x right
  const uy = dir.z * rx - dir.x * rz;
  const uz = dir.x * 0 - dir.y * rx;
  let need = 0;
  for (const p of corners) {
    const dx = p.x - center.x; const dy = p.y - center.y; const dz = p.z - center.z;
    const sx = Math.abs(dx * rx + dz * rz);
    const sy = Math.abs(dx * ux + dy * uy + dz * uz);
    const depth = dx * dir.x + dy * dir.y + dz * dir.z;       // toward the camera
    need = Math.max(need, depth + sx / (tw * fill), depth + sy / (th * fill));
  }
  return need;
}

/** The eight corners of a box {min,max}. */
export function boxCorners(b) {
  const out = [];
  for (let i = 0; i < 8; i++) out.push({ x: i & 1 ? b.max.x : b.min.x, y: i & 2 ? b.max.y : b.min.y, z: i & 4 ? b.max.z : b.min.z });
  return out;
}

/**
 * WHICH ROOM NAMES FIT. Names never sit on top of each other: `items` [{ x, y, w, h, rank }] (the centre on screen, the size
 * of the tag, and how much it matters: lower rank wins). Returns a Set of the indexes to show, best first, each one kept only
 * if it clears every name already kept by `gap` pixels, and at most `max` of them. An item may carry `y2`, a second place to try
 * when the first is taken; one that is kept there has its `y` set to it and `second` = true. Quick enough to run per frame.
 */
export function pickLabels(items, max = 40, gap = 4) {
  const order = (items || []).map((it, i) => i).sort((a, b) => (items[a].rank - items[b].rank) || (a - b));
  const kept = [];
  for (const i of order) {
    if (kept.length >= max) break;
    const a = items[i];
    const free = (y) => {
      for (const j of kept) {
        const b = items[j];
        if (Math.abs(a.x - b.x) < (a.w + b.w) / 2 + gap && Math.abs(y - b.y) < (a.h + b.h) / 2 + gap) return false;
      }
      return true;
    };
    if (free(a.y)) kept.push(i);
    else if (a.y2 != null && free(a.y2)) { a.y = a.y2; a.second = true; kept.push(i); }
  }
  return new Set(kept);
}

/** Position of a triangle (its index in a merged mesh) in the list of parts merged into it: the part that owns it, or -1. */
export function partAtTriangle(starts, tri) {
  let lo = 0; let hi = (starts || []).length - 1; let at = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (starts[mid] <= tri) { at = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return at;
}

/**
 * THE APARTMENT'S NAME for the floor on screen. A printed box that serves several floors reads "5M,6M,7M": the floor being
 * looked at gets only its own ("5M" on the 5th floor). `level` is the part's level ("FLOOR_5"). When no token starts with
 * the floor's number the first one is said, and a label with a single name is said as it is.
 */
export function apartmentName(extras, level) {
  const x = extras && typeof extras === 'object' ? extras : {};
  const raw = String(x.label == null ? (x.tag == null ? '' : x.tag) : x.label).replace(/^\s*(apt\.?|apartment)\s*#?\s*/i, '').trim();
  const toks = raw.split(/[,;/\s]+/).filter(Boolean);
  if (!toks.length) return '';
  const lv = String(level == null ? (x.level == null ? '' : x.level) : level);
  const m = lv.match(/(\d+)/);
  let pick = toks[0];
  if (m && toks.length > 1) {
    const n = String(Number(m[1]));
    const own = toks.find((t) => (t.match(/^0*(\d+)/) || [])[1] === n);
    if (own) pick = own;
  }
  return pick.length > 8 ? `${pick.slice(0, 7)}\u2026` : pick;
}

const APT_LIKE = /^\d{1,2}[A-Z]{1,2}$/;

/**
 * WHICH NAMES THE PICTURE CAN SHOW. `cands` [{ text, cat, slot, x, y, z }]: cat 'apartment' (a part of kind "apartment label"),
 * 'tag' (a printed room box whose tag looks like an apartment number, "2B") or 'room' (a printed room box with a room's name).
 * Returns [{ text, x, y, z, slot, tier }]:
 *   tier 0  an apartment name, once per apartment per floor (several boxes for one apartment are put at their middle)
 *   tier 1  a room name that is printed once on its floor (a corridor, a mechanical room)
 *   tier 2  a room name printed more than once on its floor: shown only when the picture is zoomed in, and where each one sits
 * Where the model has apartment labels on a floor, the room boxes' tags are rooms too (tier 2); where it does not, the tags are
 * the apartments. The same word is never put all over a floor by default.
 */
export function nameTags(cands) {
  const list = Array.isArray(cands) ? cands : [];
  const hasApt = new Set(list.filter((c) => c.cat === 'apartment').map((c) => c.slot));
  const out = [];
  const groups = new Map();
  for (const c of list) {
    if (!c.text) continue;
    const apt = c.cat === 'apartment' || (c.cat === 'tag' && !hasApt.has(c.slot));
    const key = `${c.slot}|${apt ? 'a' : 'r'}|${c.text}`;
    if (!groups.has(key)) groups.set(key, { apt, items: [] });
    groups.get(key).items.push(c);
  }
  for (const g of groups.values()) {
    const first = g.items[0];
    if (g.apt) {
      const n = g.items.length;
      out.push({ text: first.text, slot: first.slot, tier: 0, x: g.items.reduce((a, c) => a + c.x, 0) / n, y: Math.min(...g.items.map((c) => c.y)), z: g.items.reduce((a, c) => a + c.z, 0) / n });
    } else if (g.items.length === 1 && !APT_LIKE.test(first.text)) out.push({ text: first.text, slot: first.slot, tier: 1, x: first.x, y: first.y, z: first.z });
    else for (const c of g.items) out.push({ text: c.text, slot: c.slot, tier: 2, x: c.x, y: c.y, z: c.z });
  }
  return out;
}

/**
 * THE PICTURE SHAPE THAT FITS A FLOOR. For a camera looking along -dir at `center`, the width over height of a picture in
 * which the corners fill `fill` of BOTH the width and the height (smaller = taller). Found by halving: the picture is wide
 * enough once a still wider one would not let the camera come any closer.
 */
export function fitAspect(corners, center, dir, vfov, fill = 0.92) {
  const best = fitDistance(corners, center, dir, vfov, 1000, fill);
  let lo = 0.05; let hi = 20;
  for (let i = 0; i < 40; i++) {
    const mid = Math.sqrt(lo * hi);
    if (fitDistance(corners, center, dir, vfov, mid, fill) <= best * 1.0005) hi = mid; else lo = mid;
  }
  return hi;
}
