/**
 * THE GROUND OF A FLOOR, AS A FINE GRID. Pure: numbers in, numbers out. No 3D library, no React.
 *
 * The walk through the building has to know, for every spot of a floor: how far the nearest wall is, whether the spot is in the
 * building or outside it, and which spots can be walked to from each other. All floors share one grid (quarter-foot squares; a
 * very big building gets bigger ones), so one floor's slab is another floor's ceiling, square for square.
 *
 * What takes long comes twice: `xSteps` a generator that can be put down between two rows (utils/slices.js), `x` the same in one go.
 */
import { drain } from '../utils/slices';

const ROWS = 90;                       // so many rows or columns of squares are done before the work may be put down

/** One grid over the whole building: x0, z0 its corner in feet, w by h squares of c feet. */
export function gridOver(box, pad = 6, most = 300000) {
  const wide = box.x1 - box.x0 + 2 * pad; const deep = box.z1 - box.z0 + 2 * pad;
  const c = Math.max(0.25, Math.sqrt((wide * deep) / most));
  return { x0: box.x0 - pad, z0: box.z0 - pad, c, w: Math.ceil(wide / c) + 1, h: Math.ceil(deep / c) + 1 };
}
export const colOf = (g, x) => Math.min(g.w - 1, Math.max(0, Math.round((x - g.x0) / g.c)));
export const rowOf = (g, z) => Math.min(g.h - 1, Math.max(0, Math.round((z - g.z0) / g.c)));
export const cellAt = (g, x, z) => rowOf(g, z) * g.w + colOf(g, x);
export const xOf = (g, i) => g.x0 + (i % g.w) * g.c;
export const zOf = (g, i) => g.z0 + Math.floor(i / g.w) * g.c;

/** How far a spot is from a triangle, squared; 0 inside it. The nearest point is left in `out`. */
export function toTriangle(px, pz, t, k, out) {
  const ax = t[k]; const az = t[k + 1]; const bx = t[k + 2]; const bz = t[k + 3]; const cx = t[k + 4]; const cz = t[k + 5];
  const s1 = (bx - ax) * (pz - az) - (bz - az) * (px - ax);
  const s2 = (cx - bx) * (pz - bz) - (cz - bz) * (px - bx);
  const s3 = (ax - cx) * (pz - cz) - (az - cz) * (px - cx);
  if ((s1 >= 0 && s2 >= 0 && s3 >= 0) || (s1 <= 0 && s2 <= 0 && s3 <= 0)) { out.x = px; out.z = pz; return 0; }
  let best = Infinity;
  for (let e = 0; e < 3; e++) {
    const x0 = e === 0 ? ax : e === 1 ? bx : cx; const z0 = e === 0 ? az : e === 1 ? bz : cz;
    const x1 = e === 0 ? bx : e === 1 ? cx : ax; const z1 = e === 0 ? bz : e === 1 ? cz : az;
    const dx = x1 - x0; const dz = z1 - z0; const n = dx * dx + dz * dz;
    const q = n > 0 ? Math.min(1, Math.max(0, ((px - x0) * dx + (pz - z0) * dz) / n)) : 0;
    const nx = x0 + dx * q; const nz = z0 + dz * q;
    const d = (px - nx) * (px - nx) + (pz - nz) * (pz - nz);
    if (d < best) { best = d; out.x = nx; out.z = nz; }
  }
  return best;
}

const near = { x: 0, z: 0 };
/** Marks in `mask` every square a triangle of `tris` (six numbers each) comes within `reach` feet of. */
export function markTriangles(g, tris, mask, reach = g.c * 0.55, value = 1) {
  for (let k = 0; k + 5 < tris.length; k += 6) {
    const x0 = Math.min(tris[k], tris[k + 2], tris[k + 4]) - reach; const x1 = Math.max(tris[k], tris[k + 2], tris[k + 4]) + reach;
    const z0 = Math.min(tris[k + 1], tris[k + 3], tris[k + 5]) - reach; const z1 = Math.max(tris[k + 1], tris[k + 3], tris[k + 5]) + reach;
    const c0 = Math.max(0, Math.ceil((x0 - g.x0) / g.c)); const c1 = Math.min(g.w - 1, Math.floor((x1 - g.x0) / g.c));
    const r0 = Math.max(0, Math.ceil((z0 - g.z0) / g.c)); const r1 = Math.min(g.h - 1, Math.floor((z1 - g.z0) / g.c));
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) {
      if (toTriangle(g.x0 + c * g.c, g.z0 + r * g.c, tris, k, near) <= reach * reach) mask[r * g.w + c] = value;
    }
  }
}

/** For every square, how far (in feet) the nearest square with mask === value is. Exact, square centre to square centre. */
export const distanceTo = (g, mask, value = 1) => drain(distanceSteps(g, mask, value));
export function* distanceSteps(g, mask, value = 1) {
  const { w, h, c } = g; const FAR = 1e12;
  const n = Math.max(w, h);
  const d = new Float64Array(w * h); const f = new Float64Array(n); const v = new Int32Array(n); const z = new Float64Array(n + 1);
  for (let i = 0; i < d.length; i++) d[i] = mask[i] === value ? 0 : FAR;
  const line = (len, at, step) => {
    for (let q = 0; q < len; q++) f[q] = d[at + q * step];
    let k = 0; v[0] = 0; z[0] = -Infinity; z[1] = Infinity;
    for (let q = 1; q < len; q++) {
      let s = (f[q] + q * q - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]);
      while (s <= z[k]) { k--; s = (f[q] + q * q - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]); }
      k++; v[k] = q; z[k] = s; z[k + 1] = Infinity;
    }
    k = 0;
    for (let q = 0; q < len; q++) { while (z[k + 1] < q) k++; d[at + q * step] = (q - v[k]) * (q - v[k]) + f[v[k]]; }
  };
  const some = (from, to, one) => { for (let q = from; q < to; q++) one(q); };
  for (let x = 0; x < w; x += ROWS) { some(x, Math.min(w, x + ROWS), (q) => line(h, q, w)); yield; }
  for (let r = 0; r < h; r += ROWS) { some(r, Math.min(h, r + ROWS), (q) => line(w, q * w, 1)); yield; }
  const out = new Float32Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = d[i] >= FAR ? 1e6 : Math.sqrt(d[i]) * c;
  return out;
}

/** Numbers every patch of touching squares where open[i] is 1: { of: patch number per square (0 = none), size: squares per patch }. */
export function patches(g, open) {
  const { w, h } = g;
  const of = new Int32Array(w * h); const size = [0]; const stack = new Int32Array(w * h);
  for (let s = 0; s < of.length; s++) {
    if (!open[s] || of[s]) continue;
    const id = size.length; let n = 0; let top = 0;
    stack[top++] = s; of[s] = id;
    while (top) {
      const i = stack[--top]; n++;
      const x = i % w;
      if (x > 0 && open[i - 1] && !of[i - 1]) { of[i - 1] = id; stack[top++] = i - 1; }
      if (x < w - 1 && open[i + 1] && !of[i + 1]) { of[i + 1] = id; stack[top++] = i + 1; }
      if (i >= w && open[i - w] && !of[i - w]) { of[i - w] = id; stack[top++] = i - w; }
      if (i < w * (h - 1) && open[i + w] && !of[i + w]) { of[i + w] = id; stack[top++] = i + w; }
    }
    size.push(n);
  }
  return { of, size };
}

/**
 * WHERE THE BUILDING IS. The plans print no outline of a floor, so it is taken from its walls: a round thing 9 feet across is rolled
 * round the building from outside, and what it cannot reach is in the building. It does not fit through a window or a door that
 * was not read, so a gap in an outer wall does not let the outside in; a real courtyard stays outside.
 * Returns a field in feet: above 0 inside (its zero line runs along the outer face of the walls), below 0 outside.
 */
export const insideField = (g, wallFar, roll = 4.5) => drain(insideSteps(g, wallFar, roll));
export function* insideSteps(g, wallFar, roll = 4.5) {
  const { w, h } = g;
  const open = new Uint8Array(w * h);
  for (let i = 0; i < open.length; i++) open[i] = wallFar[i] >= roll ? 1 : 0;
  for (let x = 0; x < w; x++) { open[x] = 1; open[(h - 1) * w + x] = 1; }
  for (let r = 0; r < h; r++) { open[r * w] = 1; open[r * w + w - 1] = 1; }
  yield;
  const p = patches(g, open);
  yield;
  const rim = new Uint8Array(w * h);
  for (let i = 0; i < rim.length; i++) rim[i] = open[i] && p.of[i] === p.of[0] ? 1 : 0;
  const far = yield* distanceSteps(g, rim);
  const field = new Float32Array(w * h);
  for (let i = 0; i < field.length; i++) field[i] = far[i] - roll + g.c * 0.3;
  return field;
}

/** The lowest floor stands on the ground: a spot with walls on three of its four sides is on it too (a garage that is open at one end). */
export const groundField = (g, solid, field) => drain(onGroundSteps(g, solid, field));
export function* onGroundSteps(g, solid, field) {
  const { w, h } = g;
  const n = new Uint8Array(w * h);
  for (let r = 0; r < h; r++) {
    let hit = 0;
    for (let x = 0; x < w; x++) { const i = r * w + x; if (solid[i]) hit = 1; n[i] += hit; }
    hit = 0;
    for (let x = w - 1; x >= 0; x--) { const i = r * w + x; if (solid[i]) hit = 1; n[i] += hit; }
  }
  for (let x = 0; x < w; x++) {
    let hit = 0;
    for (let r = 0; r < h; r++) { const i = r * w + x; if (solid[i]) hit = 1; n[i] += hit; }
    hit = 0;
    for (let r = h - 1; r >= 0; r--) { const i = r * w + x; if (solid[i]) hit = 1; n[i] += hit; }
  }
  const on = new Uint8Array(w * h);
  for (let i = 0; i < on.length; i++) on[i] = n[i] >= 3 || field[i] > 0 ? 1 : 0;
  yield;
  const a = yield* distanceSteps(g, on, 0); const b = yield* distanceSteps(g, on, 1);
  const out = new Float32Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = Math.max(field[i], a[i] - b[i]);
  return out;
}

/** The edge of the field's inside as closed rings of points [x, z, x, z, ...], in feet, thinned out. Inside lies on the left of the way round. */
export function rings(g, field, slack = 0.06) {
  const { w, h, c } = g;
  const next = new Map(); const at = new Map();
  const P = (i, side) => {                        // the point on a square's side: side 0 = towards x+1, 1 = towards z+1
    const key = i * 2 + side;
    if (!at.has(key)) {
      const j = side ? i + w : i + 1;
      const a = field[i]; const b = field[j];
      const q = Math.min(0.999, Math.max(0.001, a / (a - b)));
      at.set(key, side ? [xOf(g, i), zOf(g, i) + q * c] : [xOf(g, i) + q * c, zOf(g, i)]);
    }
    return key;
  };
  const link = (a, b) => { const l = next.get(a); if (l) l.push(b); else next.set(a, [b]); };
  for (let r = 0; r < h - 1; r++) for (let x = 0; x < w - 1; x++) {
    const i = r * w + x;
    const tl = field[i] > 0; const tr = field[i + 1] > 0; const br = field[i + w + 1] > 0; const bl = field[i + w] > 0;
    if (tl === tr && tr === br && br === bl) continue;
    const T = () => P(i, 0); const R = () => P(i + 1, 1); const B = () => P(i + w, 0); const L = () => P(i, 1);
    // walk round the square's corners: from where the inside is left to where it is entered again
    const n = (tl ? 1 : 0) + (tr ? 2 : 0) + (br ? 4 : 0) + (bl ? 8 : 0);
    if (n === 1) link(T(), L()); else if (n === 2) link(R(), T()); else if (n === 4) link(B(), R()); else if (n === 8) link(L(), B());
    else if (n === 3) link(R(), L()); else if (n === 6) link(B(), T()); else if (n === 12) link(L(), R()); else if (n === 9) link(T(), B());
    else if (n === 7) link(B(), L()); else if (n === 14) link(L(), T()); else if (n === 13) link(T(), R()); else if (n === 11) link(R(), B());
    else if (n === 5) { link(T(), L()); link(B(), R()); } else if (n === 10) { link(R(), T()); link(L(), B()); }
  }
  const out = [];
  for (const start of [...next.keys()]) {
    let k = start; const ring = [];
    while (next.has(k)) { const l = next.get(k); const n = l.pop(); if (!l.length) next.delete(k); const p = at.get(k); ring.push(p[0], p[1]); k = n; if (k === start) break; }
    if (ring.length >= 8) { const t = thin(ring, slack); if (t.length >= 6) out.push(t); }
  }
  return out;
}

/** Drops the points of a closed ring that lie within `slack` of the line between their neighbours that stay. */
function thin(ring, slack) {
  const n = ring.length / 2;
  let far = 0; let fd = -1;
  for (let i = 1; i < n; i++) { const d = Math.hypot(ring[i * 2] - ring[0], ring[i * 2 + 1] - ring[1]); if (d > fd) { fd = d; far = i; } }
  const keep = new Uint8Array(n + 1); keep[0] = keep[far] = keep[n] = 1;
  const X = (i) => ring[(i % n) * 2]; const Z = (i) => ring[(i % n) * 2 + 1];
  const todo = [[0, far], [far, n]];
  while (todo.length) {
    const [a, b] = todo.pop();
    const dx = X(b) - X(a); const dz = Z(b) - Z(a); const len = Math.hypot(dx, dz) || 1e-9;
    let m = -1; let md = slack;
    for (let i = a + 1; i < b; i++) { const d = Math.abs((X(i) - X(a)) * dz - (Z(i) - Z(a)) * dx) / len; if (d > md) { md = d; m = i; } }
    if (m >= 0) { keep[m] = 1; todo.push([a, m], [m, b]); }
  }
  const out = [];
  for (let i = 0; i < n; i++) if (keep[i]) out.push(ring[i * 2], ring[i * 2 + 1]);
  return out;
}

/** Twice the area inside a ring; its sign says which way round it goes. */
export function ringArea(r) {
  let a = 0;
  for (let i = 0; i < r.length; i += 2) { const j = (i + 2) % r.length; a += r[i] * r[j + 1] - r[j] * r[i + 1]; }
  return a;
}

/** A soft picture of `mask`: every square the average of the squares within `reach` feet, twice over. 0..1. */
export const soften = (g, mask, reach) => drain(softenSteps(g, mask, reach));
export function* softenSteps(g, mask, reach) {
  const { w, h } = g; const k = Math.max(1, Math.round(reach / g.c));
  let a = Float32Array.from(mask); let b = new Float32Array(w * h);
  for (let pass = 0; pass < 2; pass++) {
    for (let r = 0; r < h; r++) {
      let s = 0;
      for (let x = -k; x <= k; x++) s += a[r * w + Math.min(w - 1, Math.max(0, x))];
      for (let x = 0; x < w; x++) { b[r * w + x] = s / (2 * k + 1); s += a[r * w + Math.min(w - 1, x + k + 1)] - a[r * w + Math.max(0, x - k)]; }
    }
    yield;
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let r = -k; r <= k; r++) s += b[Math.min(h - 1, Math.max(0, r)) * w + x];
      for (let r = 0; r < h; r++) { a[r * w + x] = s / (2 * k + 1); s += b[Math.min(h - 1, r + k + 1) * w + x] - b[Math.max(0, r - k) * w + x]; }
    }
    yield;
  }
  return a;
}

/** How far a person would have to go, in feet, from the nearest square of `from` to every square, through squares where open is 1. */
export const goingFar = (g, open, from, most = 80) => drain(goingSteps(g, open, from, most));
export function* goingSteps(g, open, from, most = 80) {
  const { w, h, c } = g;
  const d = new Float32Array(w * h).fill(1e6);
  let now = []; let step = 0;
  for (let i = 0; i < d.length; i++) if (from[i]) { d[i] = 0; now.push(i); }
  while (now.length && step * c < most) {           // a ring at a time: straight and slanting steps in turn make the rings eight-sided
    step++;
    const next = []; const slant = step % 2 === 0;
    for (const i of now) {
      const x = i % w; const r = (i - x) / w;
      for (let q = 0; q < (slant ? 8 : 4); q++) {
        const nx = x + (q === 0 ? 1 : q === 1 ? -1 : q === 4 || q === 5 ? 1 : q > 5 ? -1 : 0);
        const nr = r + (q === 2 ? 1 : q === 3 ? -1 : q === 4 || q === 6 ? 1 : q === 5 || q === 7 ? -1 : 0);
        if (nx < 0 || nr < 0 || nx >= w || nr >= h) continue;
        const j = nr * w + nx;
        if (d[j] < 1e6 || !open[j]) continue;
        d[j] = step * c; next.push(j);
      }
    }
    now = next;
    if (step % 24 === 0) yield;
  }
  return d;
}

/**
 * THE WAY THERE: from square `a` to square `b` through squares where open is 1, keeping off the walls where there is room
 * (`far` = feet to the nearest wall). Returns points [x, z, x, z, ...] in feet, straightened, or null. When `b` cannot be reached the
 * way goes to the reachable square nearest to it, and `short` is true.
 */
export function wayTo(g, open, far, a, b, limit = 400000) {
  const { w, h } = g;
  if (!open[a]) return null;
  const cost = new Float32Array(w * h).fill(Infinity); const from = new Int32Array(w * h).fill(-1); const done = new Uint8Array(w * h);
  const bx = b % w; const br = Math.floor(b / w);
  const guess = (i) => { const dx = Math.abs((i % w) - bx); const dr = Math.abs(Math.floor(i / w) - br); return Math.max(dx, dr) + 0.414 * Math.min(dx, dr); };
  const heap = []; const key = [];
  const put = (i, k) => { let n = heap.length; heap.push(i); key.push(k); while (n) { const p = (n - 1) >> 1; if (key[p] <= k) break; heap[n] = heap[p]; key[n] = key[p]; n = p; } heap[n] = i; key[n] = k; };
  const take = () => {
    const top = heap[0]; const i = heap.pop(); const k = key.pop(); const n = heap.length;
    if (n) { let p = 0; for (;;) { let q = 2 * p + 1; if (q >= n) break; if (q + 1 < n && key[q + 1] < key[q]) q++; if (key[q] >= k) break; heap[p] = heap[q]; key[p] = key[q]; p = q; } heap[p] = i; key[p] = k; }
    return top;
  };
  cost[a] = 0; put(a, guess(a));
  let best = a; let bestG = guess(a); let seen = 0;
  while (heap.length && seen < limit) {
    const i = take();
    if (done[i]) continue;
    done[i] = 1; seen++;
    const gi = guess(i);
    if (gi < bestG) { bestG = gi; best = i; }
    if (i === b) break;
    const x = i % w; const r = (i - x) / w;
    for (let dr = -1; dr <= 1; dr++) for (let dx = -1; dx <= 1; dx++) {
      if (!dx && !dr) continue;
      const nx = x + dx; const nr = r + dr;
      if (nx < 0 || nr < 0 || nx >= w || nr >= h) continue;
      const j = nr * w + nx;
      if (!open[j] || done[j] || (dx && dr && (!open[r * w + nx] || !open[nr * w + x]))) continue;
      const k = cost[i] + (dx && dr ? 1.414 : 1) * (1 + 1.4 * Math.max(0, 2 - far[j]));
      if (k < cost[j]) { cost[j] = k; from[j] = i; put(j, k + guess(j)); }
    }
  }
  const end = done[b] ? b : best;
  const cells = [];
  for (let i = end; i >= 0; i = from[i]) cells.push(i);
  cells.reverse();
  const pts = [];
  for (let k = 0; k < cells.length;) {
    pts.push(xOf(g, cells[k]), zOf(g, cells[k]));
    if (k === cells.length - 1) break;
    let q = k + 1;
    for (let step = 48; step >= 1; step = step >> 1) while (q + step < cells.length && q + step - k <= 120 && seesAlong(g, open, far, cells[k], cells[q + step])) q += step;
    k = q;
  }
  return { pts, short: end !== b, end };
}

/** Whether the straight line between two squares stays on open squares, and no nearer to a wall than its two ends unless there is room. */
function seesAlong(g, open, far, a, b) {
  const { w } = g;
  const x0 = a % w; const r0 = Math.floor(a / w); const dx = (b % w) - x0; const dr = Math.floor(b / w) - r0;
  const n = Math.max(Math.abs(dx), Math.abs(dr)) * 2;
  const least = Math.min(far[a], far[b], 1.5) - g.c * 1.5;
  for (let k = 1; k < n; k++) {
    const i = Math.round(r0 + (dr * k) / n) * w + Math.round(x0 + (dx * k) / n);
    if (!open[i] || far[i] < least) return false;
  }
  return true;
}
