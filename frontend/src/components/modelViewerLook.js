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
  wall: { side: '#EDE6D4', top: '#36414F', opacity: 1 },
  wall_light: { side: '#FFFCF3', top: '#8E9BAC', opacity: 1 },
  window: { side: '#9AD3F5', top: '#9AD3F5', opacity: 0.5 },
  door: { side: '#FF6A13', top: '#C2480A', opacity: 1 },
  opening: { side: '#F2C230', top: '#C79A12', opacity: 0.95 },
  stair: { side: '#36B8A6', top: '#36B8A6', opacity: 0.3 },
  'stair treads': { side: '#0F6F63', top: '#0F6F63', opacity: 1 },
};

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
 * if it clears every name already kept by `gap` pixels, and at most `max` of them. Pure and quick enough to run per frame.
 */
export function pickLabels(items, max = 40, gap = 4) {
  const order = (items || []).map((it, i) => i).sort((a, b) => (items[a].rank - items[b].rank) || (a - b));
  const kept = [];
  for (const i of order) {
    if (kept.length >= max) break;
    const a = items[i];
    let clash = false;
    for (const j of kept) {
      const b = items[j];
      if (Math.abs(a.x - b.x) < (a.w + b.w) / 2 + gap && Math.abs(a.y - b.y) < (a.h + b.h) / 2 + gap) { clash = true; break; }
    }
    if (!clash) kept.push(i);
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
