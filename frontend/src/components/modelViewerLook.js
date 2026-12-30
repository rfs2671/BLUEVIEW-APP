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

import { systemOf } from './modelViewerTrades';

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

/** The same parts on the night drawing (light ink on dark paper): there a cut wall is bright, as the drawing's own lines are. */
export const LOOK_DARK = {
  wall: { side: '#8FA3B4', top: '#EEF4F8', opacity: 1 },
  wall_light: { side: '#6C8194', top: '#A9BCCB', opacity: 1 },
  window: { side: '#6FC0EA', top: '#6FC0EA', opacity: 0.6 },
  door: { side: '#D98F4C', top: '#F2B679', opacity: 1 },
  opening: { side: '#E3B93F', top: '#F1CE62', opacity: 0.85 },
  stair: { side: '#3FBFA0', top: '#3FBFA0', opacity: 0.36 },
  'stair treads': { side: '#7FE3CB', top: '#7FE3CB', opacity: 1 },
  column: { side: '#7E93A6', top: '#D5E2EC', opacity: 1 },
};

/**
 * The structure (posts, strong walls, beams, floor framing, pipes), quiet until the person asks for the drawings' own colours.
 *   What stands up is solid. A strong wall is a quiet brick, so nobody takes it for a room wall; a post is dark and stands out.
 *   What is only an outline on the plan (`flat`: a beam, a stretch of floor framing) lies on the floor as a striped tint, never
 *   as a solid thing: the drawings do not say how high it is.
 */
const STRUCTURE = {
  'shear wall': [['#C58B7B', '#8A4B3C'], ['#A86F60', '#E6A996']],
  'bearing wall': [['#DCCBA8', '#75603A'], ['#9C8A66', '#E8D3A2']],
  'braced frame': [['#7F9DB5', '#3B5F7C'], ['#5F86A6', '#A9D0EE']],
  post: [['#4F7390', '#1C3A54'], ['#5C97C4', '#C4E4FB']],
  'structural post': [['#4F7390', '#1C3A54'], ['#5C97C4', '#C4E4FB']],
  'plumbing stack': [['#B4BABF', '#7F878E'], ['#667886', '#A3B3C0']],
  // drawn at their real depth, under the floor they carry
  // (a warm grey: a cold one is the colour of a storm pipe to eyes that lack the red or the green)
  beam: [['#948874', '#6B604E'], ['#A3947F', '#D9CCB8']],
  header: [['#948874', '#6B604E'], ['#A3947F', '#D9CCB8']],
  // concrete: seen through, so the drawing printed under it and what runs under it can still be read, and its openings are clear holes
  'floor slab': [['#8E979E', '#A9B1B6'], ['#8296A6', '#5F7587']],
};
const OUTLINE = {
  beam: [['#6B5B3E', 0.55], ['#D9CCB8', 0.5]],
  header: [['#A8457E', 0.5], ['#EE9CC8', 0.5]],
  'joist bay': [['#6E8291', 0.08], ['#9DB6C8', 0.08]],
};

/**
 * THE PAINT A PART WEARS: { side, top, opacity, front, striped }.
 *   style, kind  from partStyle     color  the colour the model file gave it ('#rrggbb')
 *   flat         an outline on the floor, not a standing thing
 *   dark         the night drawing  full   the structure in the drawings' own colours
 *   alone        the model has no room walls: its posts and columns are what there is to see, so they are drawn strong
 *   front        which of two faces in one place is seen (a strong wall lies inside a room wall): higher wins
 *   system       what runs in it, when the file says or may say (undefined = a file from before that was written: its pipes stay grey)
 *   faint        the room walls are only a ground for something else now: pale, so what runs over them is what is seen
 */
export function paintOf(style, kind, color, { flat = false, dark = false, full = false, alone = false, system = undefined, faint = false, slab = SLAB_SEEN.floor } = {}) {
  const run = system === undefined ? null : systemOf(kind, system, dark);
  if (run) return { side: run.side, top: run.top, opacity: 1, front: 4, striped: run.banded };
  if (norm(kind) === 'floor slab') { const [side, top] = STRUCTURE['floor slab'][dark ? 1 : 0]; return { side, top, opacity: slab[1], topOpacity: slab[0], front: 0, striped: false }; }
  const base = faint && FAINT[style] ? { ...(dark ? LOOK_DARK : LOOK)[style], ...FAINT[style][dark ? 1 : 0] } : (dark ? LOOK_DARK : LOOK)[style];
  if (base) {
    if (style === 'column' && alone) { const [side, top] = STRUCTURE.post[dark ? 1 : 0]; return { side, top, opacity: 1, front: 3, striped: false }; }
    return { side: base.side, top: base.top, opacity: base.opacity, front: style === 'wall' || style === 'wall_light' ? 0 : style === 'column' ? 3 : 2, striped: false };
  }
  const own = color || '#aaaaaa';
  const k = norm(kind);
  if (flat) {
    const [tint, o] = (OUTLINE[k] || [['#7A6A9C', 0.3], ['#B9A8E0', 0.3]])[dark ? 1 : 0];
    return { side: full ? own : tint, top: full ? own : tint, opacity: full ? Math.max(0.55, o) : o, front: k === 'joist bay' ? 0 : 1, striped: true };
  }
  if (full) return { side: own, top: shade(own, dark ? 1.35 : 0.55), opacity: 1, front: 2, striped: false };
  const [side, top] = (STRUCTURE[k] || [['#A9AFB4', '#5C666F'], ['#75879A', '#BECBD6']])[dark ? 1 : 0];
  return { side, top, opacity: 1, front: 2, striped: false };
}

/**
 * How much of a floor slab hides what is behind it: [its flat faces, its edge]. On one floor the drawing under it is still read; in the whole building a
 * slab is its edge, so what goes up through the floors is seen; with the structure alone it is concrete.
 */
export const SLAB_SEEN = { floor: [0.13, 0.6], whole: [0.05, 0.5], bare: [0.5, 0.9], bareWhole: [0.72, 1] };
/** The rooms as a ground for the pipes: the walls low and light, with a line along the top that is grey and not ink. */
const FAINT = {
  wall: [{ side: '#EFE9DC', top: '#868478' }, { side: '#3D566A', top: '#8CA5B8' }],
  wall_light: [{ side: '#F7F3EA', top: '#C9C6BA' }, { side: '#36505F', top: '#5F7889' }],
  door: [{ side: '#E3CBB2', top: '#CBAA88' }, { side: '#6D5B4A', top: '#94795F' }],
  window: [{ side: '#C3DCE8', top: '#C3DCE8' }, { side: '#4B7C97', top: '#4B7C97' }],
  opening: [{ side: '#EADBAF', top: '#D9C68B' }, { side: '#6E6238', top: '#85774A' }],
};

/** '#rrggbb' made darker (k < 1) or lighter (k > 1). */
export function shade(hex, k) {
  const n = parseInt(String(hex).slice(1), 16) || 0;
  return `#${[16, 8, 0].map((q) => Math.min(255, Math.round(((n >> q) & 255) * k)).toString(16).padStart(2, '0')).join('')}`;
}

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
 * apartment number when the drawing printed one. Returns '' when the label says nothing a person can read ("(label not read whole)" is
 * the reader's note to itself, not a name).
 */
export function roomName(extras) {
  const x = extras && typeof extras === 'object' ? extras : {};
  let t = String(x.tag == null ? '' : x.tag).trim();
  if (!t) t = String(x.label == null ? '' : x.label).replace(/^\s*area\s+/i, '').trim();
  if (!t || /^(area|none|null|refused)$/i.test(t) || /^\(.*\)$/.test(t) || /not read/i.test(t)) return '';
  if (t.length > 3 && t === t.toUpperCase()) t = t.charAt(0) + t.slice(1).toLowerCase();   // MECHANICAL ROOM -> Mechanical room
  return t.length > 22 ? `${t.slice(0, 21)}…` : t;
}

/**
 * The floor a person lands on: the lowest one. A building opens one floor at a time, not as a heap of every floor; a building of
 * one floor opens on it, with its name, its rooms and its view from above. `floors` is bottom to top; null when it holds none.
 */
export function openingFloor(floors) {
  const list = Array.isArray(floors) ? floors : [];
  return list.length ? list[0] : null;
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

/**
 * THE POSE THAT HOLDS `corners` IN THE FREE PART OF THE PICTURE, looking along -dir: { x, y, z, dist }, the point the camera looks at and how
 * far back it sits. `w` x `h` dots, `free` { top, bottom, left, right } the dots along its edges that something else stands on, `fill` how much
 * of the free part is used. Worked out for the free part itself, corner by corner: a thing is never fitted to the middle and then pushed
 * aside, because its near end moves further than its middle and would go over the edge. It ends up in the middle of the free part as it is seen.
 */
export function fitFrame(corners, dir, vfov, w, h, free, fill = 0.94, least = 0) {
  const { top = 0, bottom = 0, left = 0, right = 0 } = free || {};
  const dot = (2 * Math.tan(vfov / 2)) / h;                         // one dot, for something one foot away
  const ky = Math.min(1, (0.6 * h) / Math.max(top + bottom, 1e-9)); const kx = Math.min(1, (0.6 * w) / Math.max(left + right, 1e-9));
  const n = Math.hypot(dir.x, dir.z);
  const rx = n < 1e-9 ? 1 : dir.z / n; const rz = n < 1e-9 ? 0 : -dir.x / n;
  const ux = dir.y * rz; const uy = dir.z * rx - dir.x * rz; const uz = -dir.y * rx;
  const o = { x: 0, y: 0, z: 0 };
  for (const p of corners) { o.x += p.x / corners.length; o.y += p.y / corners.length; o.z += p.z / corners.length; }
  const deep = corners.map((p) => (p.x - o.x) * dir.x + (p.y - o.y) * dir.y + (p.z - o.z) * dir.z);
  const axis = (at, from, to) => {
    const mid = (from + to) / 2; const half = ((to - from) / 2) * fill;
    return { at, lo: mid - half, hi: mid + half };
  };
  const side = axis(corners.map((p) => (p.x - o.x) * rx + (p.z - o.z) * rz), (left * kx - w / 2) * dot, (w / 2 - right * kx) * dot);
  const high = axis(corners.map((p) => (p.x - o.x) * ux + (p.y - o.y) * uy + (p.z - o.z) * uz), (bottom * ky - h / 2) * dot, (h / 2 - top * ky) * dot);
  const past = (q, k, pick) => pick(...q.at.map((v, i) => v + k * deep[i]));
  const need = (q) => (past(q, q.hi, Math.max) - past(q, q.lo, Math.min)) / (q.hi - q.lo);
  const dist = Math.max(need(side), need(high), least);
  const middle = (q) => {
    let a = past(q, q.hi, Math.max) - q.hi * dist; let b = past(q, q.lo, Math.min) - q.lo * dist;
    for (let i = 0; i < 30; i++) {
      const s = (a + b) / 2; let l = Infinity; let r = -Infinity;
      for (let k = 0; k < deep.length; k++) { const t = (q.at[k] - s) / (dist - deep[k]); if (t < l) l = t; if (t > r) r = t; }
      if (l + r > q.lo + q.hi) a = s; else b = s;
    }
    return (a + b) / 2;
  };
  const sx = middle(side); const sy = middle(high);
  return { x: o.x + rx * sx + ux * sy, y: o.y + uy * sy, z: o.z + rz * sx + uz * sy, dist };
}

/** The eight corners of a box {min,max}. */
export function boxCorners(b) {
  const out = [];
  for (let i = 0; i < 8; i++) out.push({ x: i & 1 ? b.max.x : b.min.x, y: i & 2 ? b.max.y : b.min.y, z: i & 4 ? b.max.z : b.min.z });
  return out;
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
 * Returns [{ text, x, y, z, slot, tier, sheet }] (`sheet` the drawing the name is printed on, when the cands say):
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
      out.push({ text: first.text, slot: first.slot, tier: 0, x: g.items.reduce((a, c) => a + c.x, 0) / n, y: Math.min(...g.items.map((c) => c.y)), z: g.items.reduce((a, c) => a + c.z, 0) / n, sheet: first.sheet });
    } else if (g.items.length === 1 && !APT_LIKE.test(first.text)) out.push({ text: first.text, slot: first.slot, tier: 1, x: first.x, y: first.y, z: first.z, sheet: first.sheet });
    else for (const c of g.items) out.push({ text: c.text, slot: c.slot, tier: 2, x: c.x, y: c.y, z: c.z, sheet: c.sheet });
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
