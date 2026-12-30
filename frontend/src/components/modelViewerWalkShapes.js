/**
 * WHAT IS SEEN ON A WALK, AS PLAIN TRIANGLES. Pure: no 3D library (the one thing it needs of it, cutting a shape with holes into triangles, is
 * handed in as `cut`). For one floor: its walls and doors just as the model file has them, the slab under it with the holes of its stairs, the
 * lid over it where no floor is above, and the steps of the stairs that go up from it.
 */
import { drain, once } from '../utils/slices';
import { ringArea, rings, softenSteps } from './modelViewerWalkGrid';
import { SLAB_FT, daySteps, floorSteps, holesAt, roofSteps, slabSteps } from './modelViewerWalkWorld';

const list = () => ({ pos: [], nrm: [] });
function tri(o, a, b, c, n) { o.pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]); for (let i = 0; i < 3; i++) o.nrm.push(n[0], n[1], n[2]); }
/** Four corners in turn, seen from the side the normal points to; put the right way round whichever way they are given. */
function quad(o, a, b, c, d, n) {
  const ux = b[0] - a[0]; const uy = b[1] - a[1]; const uz = b[2] - a[2]; const vx = c[0] - a[0]; const vy = c[1] - a[1]; const vz = c[2] - a[2];
  const face = (uy * vz - uz * vy) * n[0] + (uz * vx - ux * vz) * n[1] + (ux * vy - uy * vx) * n[2];
  if (face >= 0) { tri(o, a, b, c, n); tri(o, a, c, d, n); } else { tri(o, a, c, b, n); tri(o, a, d, c, n); }
}

/** The shapes of a slab: { outer: ring, holes: [ring] } for every piece, from its field. */
export function piecesOf(g, field) {
  const all = rings(g, field).map((r) => ({ r, a: ringArea(r) }));
  if (!all.length) return [];
  const sign = Math.sign(all.reduce((b, q) => (Math.abs(q.a) > Math.abs(b.a) ? q : b)).a);      // the biggest ring goes round the outside
  const outer = all.filter((q) => Math.sign(q.a) === sign).map((q) => ({ outer: q.r, holes: [], a: Math.abs(q.a) })).sort((p, q) => p.a - q.a);
  for (const q of all) {
    if (Math.sign(q.a) === sign) continue;
    const home = outer.find((o) => o.a > Math.abs(q.a) && within(o.outer, q.r[0], q.r[1]));
    if (home) home.holes.push(q.r);
  }
  return outer;
}
function within(r, x, z) {
  let odd = false;
  for (let i = 0, j = r.length - 2; i < r.length; j = i, i += 2) if ((r[i + 1] > z) !== (r[j + 1] > z) && x < ((r[j] - r[i]) * (z - r[i + 1])) / (r[j + 1] - r[i + 1]) + r[i]) odd = !odd;
  return odd;
}

/** A slab's field with the ground of the stairs taken out of it. */
export function cutHoles(g, field, holes) {
  if (!holes.length) return field;
  const out = Float32Array.from(field);
  for (const h of holes) {
    const c0 = Math.max(0, Math.floor((h.x0 - g.x0) / g.c) - 6); const c1 = Math.min(g.w - 1, Math.ceil((h.x1 - g.x0) / g.c) + 6);
    const r0 = Math.max(0, Math.floor((h.z0 - g.z0) / g.c) - 6); const r1 = Math.min(g.h - 1, Math.ceil((h.z1 - g.z0) / g.c) + 6);
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) {
      const x = g.x0 + c * g.c; const z = g.z0 + r * g.c; const k = r * g.w + c;
      const d = Math.max(h.x0 - x, x - h.x1, h.z0 - z, z - h.z1);
      if (d < out[k]) out[k] = d === 0 ? -1e-4 : d;
    }
  }
  return out;
}

/** A slab from its pieces: top, underside and edges. Each is a list of its own: they are lit by different floors. */
export function slabShapes(pieces, y0, y1, cut) {
  const top = list(); const under = list(); const edge = list();
  for (const p of pieces) {
    const flat = [...p.outer]; for (const h of p.holes) flat.push(...h);
    for (const [a, b, c] of cut(p.outer, p.holes)) {
      const A = [flat[a * 2], flat[a * 2 + 1]]; const B = [flat[b * 2], flat[b * 2 + 1]]; const C = [flat[c * 2], flat[c * 2 + 1]];
      const up = (B[1] - A[1]) * (C[0] - A[0]) - (B[0] - A[0]) * (C[1] - A[1]) > 0;
      const [P, Q] = up ? [B, C] : [C, B];
      tri(top, [A[0], y1, A[1]], [P[0], y1, P[1]], [Q[0], y1, Q[1]], [0, 1, 0]);
      tri(under, [A[0], y0, A[1]], [Q[0], y0, Q[1]], [P[0], y0, P[1]], [0, -1, 0]);
    }
    for (const r of [p.outer, ...p.holes]) for (let i = 0; i < r.length; i += 2) {
      const j = (i + 2) % r.length; const dx = r[j] - r[i]; const dz = r[j + 1] - r[i + 1]; const l = Math.hypot(dx, dz) || 1;
      const s = Math.sign(ringArea(p.outer)) || 1;                    // holes run the other way round, so the same side is out for them too
      quad(edge, [r[i], y0, r[i + 1]], [r[j], y0, r[j + 1]], [r[j], y1, r[j + 1]], [r[i], y1, r[i + 1]], [(s * dz) / l, 0, (-s * dx) / l]);
    }
  }
  return { top, under, edge };
}

/** The steps of one stair: { tread, riser, side }. */
export function stairShapes(s) {
  const tread = list(); const riser = list(); const side = list(); const T = 0.45;
  for (const q of s.steps) {
    const z = q.along === 'z'; const k = q.up ? 1 : -1;
    const P = (at, y, m) => (z ? [m, y, at] : [at, y, m]); const N = (a, m) => (z ? [m, 0, a] : [a, 0, m]);
    quad(riser, P(q.s0, q.top - q.rise, q.lo), P(q.s0, q.top - q.rise, q.hi), P(q.s0, q.top, q.hi), P(q.s0, q.top, q.lo), N(-k, 0));
    if (Math.abs(q.s1 - q.s0) < 0.02) continue;
    quad(tread, P(q.s0, q.top, q.lo), P(q.s0, q.top, q.hi), P(q.s1, q.top, q.hi), P(q.s1, q.top, q.lo), [0, 1, 0]);
    const a = q.top - q.rise - T; const b = q.top - T; const l = Math.hypot(b - a, q.s1 - q.s0);
    for (const m of [q.lo, q.hi]) quad(side, P(q.s0, a, m), P(q.s1, b, m), P(q.s1, q.top, m), P(q.s0, q.top, m), N(0, m === q.lo ? -1 : 1));
    const n = N(((b - a) / l) * k, 0); n[1] = -Math.abs(q.s1 - q.s0) / l;
    quad(side, P(q.s0, a, q.lo), P(q.s0, a, q.hi), P(q.s1, b, q.hi), P(q.s1, b, q.lo), n);
  }
  for (const b of s.lands) {
    const y0 = b.y - T; const c = [[b.x0, b.z0], [b.x1, b.z0], [b.x1, b.z1], [b.x0, b.z1]];
    quad(tread, ...c.map(([x, z]) => [x, b.y, z]), [0, 1, 0]);
    quad(side, ...c.map(([x, z]) => [x, y0, z]), [0, -1, 0]);
    c.forEach(([x, z], i) => { const [u, v] = c[(i + 1) % 4]; const l = Math.hypot(u - x, v - z) || 1; quad(side, [x, y0, z], [u, y0, v], [u, b.y, v], [x, b.y, z], [(v - z) / l, 0, (x - u) / l]); });
  }
  return { tread, riser, side };
}

/** The parts of a floor as the file has them, by what they are. What lies hidden in a slab is left out: it would flicker with the floor over it. */
export function partShapes(world, i) {
  const st = world.storeys[i];
  const out = { wall: list(), strong: list(), column: list(), glass: list(), door: list() };
  const high = (y) => (y > st.top - 0.1 && y < st.top + 0.05 ? st.top - 0.1 : y);      // a wall ends in the slab, not level with the floor over it: its edge would show there
  for (const q of world.own[i]) {
    const { pos, idx } = q.p; const o = out[q.kind];
    const from = (q.p.from || 0) * 3; const to = q.p.to == null ? idx.length : q.p.to * 3;
    for (let k = from; k < to; k += 3) {
      const a = idx[k] * 3; const b = idx[k + 1] * 3; const c = idx[k + 2] * 3;
      const ux = pos[b] - pos[a]; const uy = pos[b + 1] - pos[a + 1]; const uz = pos[b + 2] - pos[a + 2]; const vx = pos[c] - pos[a]; const vy = pos[c + 1] - pos[a + 1]; const vz = pos[c + 2] - pos[a + 2];
      const n = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx]; const l = Math.hypot(n[0], n[1], n[2]);
      if (l < 1e-9) continue;
      n[0] /= l; n[1] /= l; n[2] /= l;
      if (n[1] > 0.9 && pos[a + 1] > st.top - SLAB_FT - 0.05) continue;
      if (n[1] < -0.9 && pos[a + 1] < st.base + 0.05) continue;
      tri(o, [pos[a], high(pos[a + 1]), pos[a + 2]], [pos[b], high(pos[b + 1]), pos[b + 2]], [pos[c], high(pos[c + 1]), pos[c + 2]], n);
    }
  }
  return out;
}

/** Whether a part hangs from the ceiling of this floor. A beam that carries this floor hangs under it, seen from the floor below: it stays where it is. */
const letsDown = (p, st) => / run$|^beam$|^header$/.test(p.legendKind) && p.box.min.y > st.base;
/** How far what hangs over a floor is let down (feet, never up): the walk's ceiling is a slab thick, and what the file draws inside it would not be seen. */
export function letDown(world, i) {
  const st = world.storeys[i]; const under = st.top - SLAB_FT - 0.04;
  let top = -Infinity;
  for (const p of world.over[i]) if (letsDown(p, st)) top = Math.max(top, p.box.max.y);
  return Math.min(1.5, Math.max(0, top - under));
}

/** What hangs over a floor, all of it in one list: { pos, nrm, tint }, a colour number for every corner. A line that goes up through the floor keeps its place. */
export function overShapes(world, i) {
  const by = letDown(world, i); const o = { pos: [], nrm: [], tint: [] };
  for (const p of world.over[i]) {
    const { pos, idx } = p; const d = letsDown(p, world.storeys[i]) ? by : 0;
    const from = (p.from || 0) * 3; const to = p.to == null ? idx.length : p.to * 3;
    for (let k = from; k < to; k += 3) {
      const a = idx[k] * 3; const b = idx[k + 1] * 3; const c = idx[k + 2] * 3;
      const ux = pos[b] - pos[a]; const uy = pos[b + 1] - pos[a + 1]; const uz = pos[b + 2] - pos[a + 2]; const vx = pos[c] - pos[a]; const vy = pos[c + 1] - pos[a + 1]; const vz = pos[c + 2] - pos[a + 2];
      const n = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx]; const l = Math.hypot(n[0], n[1], n[2]);
      if (l < 1e-9) continue;
      tri(o, [pos[a], pos[a + 1] - d, pos[a + 2]], [pos[b], pos[b + 1] - d, pos[b + 2]], [pos[c], pos[c + 1] - d, pos[c + 2]], [n[0] / l, n[1] / l, n[2] / l]);
      o.tint.push(p.tint, p.tint, p.tint);
    }
  }
  return o;
}

/** Everything of one floor. `cut` (outer ring, hole rings) -> triangles as rows of three corner numbers. */
export const floorShapes = (world, i, cut) => drain(shapeSteps(world, i, cut));
export const shapeSteps = (world, i, cut) => once(world.jobs, `shapes ${i}`, () => shapes(world, i, cut));
function* shapes(world, i, cut) {
  const g = world.grid; const st = world.storeys[i]; const next = world.storeys[i + 1];
  const field = yield* slabSteps(world, i); yield;
  const pieces = piecesOf(g, cutHoles(g, field, holesAt(world, i))); yield;
  const slab = slabShapes(pieces, st.base - SLAB_FT, st.base, cut); yield;
  // No floor stands on this one: it gets a plain lid, so nobody looks up into nothing.
  let lid = null;
  if (!(st.joined && next)) { const over = piecesOf(g, yield* roofSteps(world, i)); yield; lid = slabShapes(over, st.top - SLAB_FT, st.top, cut); yield; }
  const parts = partShapes(world, i); yield;
  const over = overShapes(world, i); yield;
  return { parts, over, slab, lid, stairs: world.stairs.filter((s) => s.lo === i).map(stairShapes) };
}

/** How a floor is lit, a dot for every square of its grid: how near a wall is, and how much daylight comes there. */
export const lightSteps = (world, i) => once(world.jobs, `light ${i}`, () => light(world, i));
function* light(world, i) {
  const f = yield* floorSteps(world, i); const near = yield* softenSteps(world.grid, f.solid, 1.1); const day = yield* daySteps(world, i);
  const px = new Uint8Array(near.length * 4);
  for (let k = 0; k < near.length; k++) { px[k * 4] = Math.min(255, near[k] * 255); px[k * 4 + 1] = day[k] * 255; px[k * 4 + 3] = 255; }
  return px;
}

/** All that has to be worked out before a floor can be drawn: its shapes, its light and the light of the floor under it (whose ceiling it is). `lit` says which light is there already. */
export function* readySteps(world, i, cut, lit = () => false) {
  yield* shapeSteps(world, i, cut);
  for (const q of [i, i - 1]) if (q >= 0 && !lit(q)) yield* lightSteps(world, q);
}
