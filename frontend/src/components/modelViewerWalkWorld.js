/**
 * THE BUILDING A PERSON CAN WALK IN, AS NUMBERS. Pure: no 3D library, no React, no clock.
 *
 * Made from the parts of the model file (walls, columns, doors, stairs, printed names) and from nothing else:
 *   walls are solid   a person is a round thing nine inches about its middle; it slides along what it touches (moveBy)
 *   doors             the wall is open where the plan has a door or a gap; a door leaf never stops anybody
 *   floors            a floor's slab reaches as far as its own walls and those of the floor under it (modelViewerWalkGrid.js)
 *   stairs            only those the model carries, as steps, the way up that the plans print (modelViewerWalkStairs.js); a stair that is only a printed name is a place
 *   a missing door    is never made up: throughWall() says where the other side is, for a person who asks for it
 * A floor is worked out the first time it is needed (`floorAt`): one storey costs little, a tower of them all at once would not.
 */
import { drain, once } from '../utils/slices';
import { cellAt, colOf, distanceSteps, goingSteps, gridOver, insideSteps, markTriangles, onGroundSteps, patches, rowOf, toTriangle, wayTo, xOf, zOf } from './modelViewerWalkGrid';
import { makeRun, onWay, patchesOf } from './modelViewerWalkStairs';

export const BODY_FT = 0.75;          // nine inches
export const EYE_FT = 5.5;
export const SLAB_FT = 8 / 12;        // a plain slab: the model carries no thickness
export const THROUGH_FT = 14;         // how far "Go through" looks for the other side
const STANDS_LOW = 5;                 // what starts higher than this above the floor (the wall over a door) is walked under
const BUCKET = 3;                     // feet: walls are looked up in squares of this size

// What runs or hangs overhead is seen and never bumped into; a floor's own slab is made here (slabSteps), so the file's is left out.
const NOT_SOLID = new Set(['plumbing stack', 'pipe run', 'sprinkler run', 'sprinkler riser', 'duct run', 'duct riser', 'conduit run', 'electric run', 'electric riser', 'other riser', 'floor slab', 'beam', 'header', 'joist bay', 'hold-down zone']);
/** What a part is on a walk: 'wall' | 'strong' | 'column' | 'glass' | 'door' | null (left out: pipes, and what is only an outline on the floor). */
export function walkKind(p) {
  if (p.style === 'wall' || p.style === 'wall_light') return 'wall';
  if (p.style === 'window') return 'glass';
  if (p.style === 'door') return 'door';
  if (p.style === 'column') return 'column';
  if (p.style !== 'other' || p.box.max.y - p.box.min.y < 0.5 || NOT_SOLID.has(p.legendKind)) return null;
  return /post|column/.test(p.legendKind || '') ? 'column' : 'strong';
}

/**
 * A door stands wide open on a walk, square to its wall, or its leaf would stand in the way that it opens. Its hinge and the side it opens to
 * are the plan's own: each leaf is only turned further round that hinge.
 */
const SIDES = { east: [1, 0], west: [-1, 0], south: [0, 1], north: [0, -1] };
export function wideOpen(p) {
  const s = SIDES[p.extras && p.extras.swing_side]; const n = Math.max(1, Number(p.extras && p.extras.leaves) || 1);
  const from = (p.from || 0) * 3; const to = p.to == null ? p.idx.length : p.to * 3; const each = (to - from) / n;
  if (!s || each < 3 || each % 3) return p;
  const pos = []; const idx = [];
  for (let q = 0; q < n; q++) {
    const v = []; let cx = 0; let cz = 0;
    for (let k = 0; k < each; k++) { const a = p.idx[from + q * each + k] * 3; v.push(p.pos[a], p.pos[a + 1], p.pos[a + 2]); cx += p.pos[a]; cz += p.pos[a + 2]; }
    cx /= each; cz /= each;
    let xx = 0; let zz = 0; let xz = 0;
    for (let k = 0; k < v.length; k += 3) { const x = v[k] - cx; const z = v[k + 2] - cz; xx += x * x; zz += z * z; xz += x * z; }
    const a = 0.5 * Math.atan2(2 * xz, xx - zz); let ux = Math.cos(a); let uz = Math.sin(a);      // the way the leaf points
    if (ux * s[0] + uz * s[1] < 0) { ux = -ux; uz = -uz; }
    let half = 0; let mx = 0; let lo = Infinity;
    for (let k = 0; k < v.length; k += 3) { const t = (v[k] - cx) * ux + (v[k + 2] - cz) * uz; if (t > mx) mx = t; if (t < lo) lo = t; }
    half = (mx - lo) / 2;
    const hx = cx + ux * ((mx + lo) / 2 - half); const hz = cz + uz * ((mx + lo) / 2 - half);
    const c = ux * s[0] + uz * s[1]; const w = ux * s[1] - uz * s[0];                              // the turn from where it points to square
    for (let k = 0; k < v.length; k += 3) { const x = v[k] - hx; const z = v[k + 2] - hz; idx.push(pos.length / 3); pos.push(hx + x * c - z * w, v[k + 1], hz + x * w + z * c); }
  }
  return { ...p, pos: Float32Array.from(pos), idx: Uint32Array.from(idx), from: 0, to: idx.length / 3 };
}

const median = (list) => { const s = [...list].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
const inBox = (b, x, z, by = 0) => x > b.x0 - by && x < b.x1 + by && z > b.z0 - by && z < b.z1 + by;
const boxTris = (b) => [b.x0, b.z0, b.x1, b.z0, b.x1, b.z1, b.x0, b.z0, b.x1, b.z1, b.x0, b.z1];

/**
 * makeWorld(parts, levels) -> the world.
 *   parts   [{ style, legendKind, lvl, box, pos, idx, from, to, extras, tint }]: a part with a `tint` (a number of the walk's colour list) hangs
 *           overhead: it is only drawn. Nothing about where a person can go is worked out from it.
 *      levels  [{ level, base }] from the bottom up
 *   names   [{ level, x, z, text, apartment }]
 */
export const makeWorld = (parts, levels, names = []) => drain(worldSteps(parts, levels, names));
export function* worldSteps(parts, levels, names = []) {
  const at = new Map(levels.map((l, i) => [l.level, i]));
  const own = levels.map(() => []); const over = levels.map(() => []);
  const all = { x0: Infinity, z0: Infinity, x1: -Infinity, z1: -Infinity };
  for (const p of parts) {
    const i = at.get(p.lvl); const kind = walkKind(p);
    if (i != null && p.tint != null) { over[i].push(p); continue; }
    if (i == null || !kind) continue;
    own[i].push({ p: kind === 'door' ? wideOpen(p) : p, kind, over: p.box.min.y > levels[i].base + STANDS_LOW, shapes: null });
    all.x0 = Math.min(all.x0, p.box.min.x); all.x1 = Math.max(all.x1, p.box.max.x); all.z0 = Math.min(all.z0, p.box.min.z); all.z1 = Math.max(all.z1, p.box.max.z);
  }
  const grid = Number.isFinite(all.x0) ? gridOver(all) : null;
  // A storey is as high as its walls are drawn; the next floor stands on it when it starts there.
  const storeys = levels.map((l, i) => {
    const next = levels[i + 1] ? levels[i + 1].base : null;
    const tops = own[i].filter((q) => !q.over && q.p.box.max.y - l.base > 6.5).map((q) => q.p.box.max.y);
    let top = median(tops);
    if (top == null) top = next != null && next - l.base < 25 ? next : l.base + 10;
    const joined = next != null && Math.abs(next - top) < 1.5;
    return { level: l.level, base: l.base, top: joined ? next : top, joined };
  });
  const world = { grid, storeys, stairs: [], places: [], floors: levels.map(() => null), names, own, over, jobs: new Map() };
  yield;
  for (const list of own) { let n = 0; for (const q of list) { shapesOf(q); if (++n % 200 === 0) yield; } yield; }

  // ── the stairs: the way up as printed, else the same way on every floor ─────────────────────────────────────────────────────────────────────────
  const treads = new Map();
  for (const p of parts) if (p.style === 'stair treads' && p.extras.stair_no != null) treads.set(`${p.lvl}|${p.extras.stair_no}`, patchesOf(p));
  const shafts = [];
  for (const p of parts) {
    const x = p.extras;
    if (p.style !== 'stair' || x.level_to == null) continue;
    const lo = at.get(p.lvl); const hi = at.get(String(x.level_to));
    if (lo == null || hi == null || !(storeys[hi].base > storeys[lo].base + 2)) continue;
    const no = x.stair_no == null ? shafts.length + 1 : Number(x.stair_no);
    const outline = x.outline_read === true || (x.outline_read == null && treads.has(`${p.lvl}|${x.stair_no}`));
    shafts.push({ no, lo, hi, outline, rects: outline ? patchesOf(p) : [], lines: treads.get(`${p.lvl}|${x.stair_no}`) || [], up: Array.isArray(x.way_up) ? x.way_up : null, x: (p.box.min.x + p.box.max.x) / 2, z: (p.box.min.z + p.box.max.z) / 2 });
  }
  world.shafts = shafts;
  const make = (s, flip, said) => makeRun(s.rects, s.lines, storeys[s.lo].base, storeys[s.hi].base, flip, said);
  const say = [];
  for (const no of [...new Set(shafts.map((s) => s.no))]) {
    const mine = shafts.filter((s) => s.no === no).sort((a, b) => a.lo - b.lo);
    const drawn = [];
    let lead = null;
    for (const s of mine) {
      const run = s.outline && grid && s.rects.every(square) ? make(s, false) : null;
      if (!run) { world.places.push({ no, lo: s.lo, hi: s.hi, x: s.x, z: s.z }); continue; }
      // every storey of one stair is told from the same end, whichever way its flights came out of the file
      const e = run.ends;
      if (!lead) lead = e;
      const as = Math.hypot(e[0].x - lead[0].x, e[0].z - lead[0].z) + Math.hypot(e[1].x - lead[1].x, e[1].z - lead[1].z);
      const other = Math.hypot(e[1].x - lead[0].x, e[1].z - lead[0].z) + Math.hypot(e[0].x - lead[1].x, e[0].z - lead[1].z);
      drawn.push({ s, turned: other < as - 0.01, run, read: s.up && s.up.length ? make(s, false, s.up) : null });
    }
    if (!drawn.length) continue;
    // printed on one storey at least, and nowhere the other way: the stair goes so on the storeys that print nothing too
    const told = drawn.filter((d) => d.read);
    for (const d of drawn) if (!d.read) {
      const all = told.map((t) => make(d.s, false, t.s.up));
      d.like = all.length && all.every((r) => r && Math.hypot(r.ends[0].x - all[0].ends[0].x, r.ends[0].z - all[0].ends[0].z) < 1.5) ? all[0] : null;
    }
    say.push({ no, drawn, lead, known: drawn.find((d) => d.read || d.like) });
    yield;
  }
  say.sort((a, b) => Number(!!b.known) - Number(!!a.known) || a.no - b.no);      // what was read comes first: its neighbour is set by it
  const runOf = (d, flip) => make(d.s, d.turned !== flip);
  const set = [];
  for (const q of say) {
    const score = [false, true].map((flip) => q.drawn.reduce((n, d) => {
      const e = d.turned !== flip ? [d.run.ends[1], d.run.ends[0]] : d.run.ends;
      return n + openBefore(world, d.s.lo, e[0]) + openBefore(world, d.s.hi, e[1]) - (d.read || d.like ? 0 : 2 * wallAcross(world, d.s.lo, runOf(d, flip)));
    }, 0));
    let flip = score[1] > score[0] + 0.2;
    if (!q.known && Math.abs(score[1] - score[0]) <= 0.2) {
      // Nothing says which way: two stairs side by side go opposite ways, so one leads on into the other; a lone one goes away from the corner.
      const dir = (f) => { const [a, b] = f ? [q.lead[1], q.lead[0]] : q.lead; return [b.x - a.x, b.z - a.z]; };
      const by = set.find((o) => Math.hypot(o.mx - (q.lead[0].x + q.lead[1].x) / 2, o.mz - (q.lead[0].z + q.lead[1].z) / 2) < 12);
      const d = dir(false);
      flip = by ? d[0] * by.dx + d[1] * by.dz > 0 : d[0] + d[1] < -1e-6;
    }
    const [a, b] = q.known ? (q.known.read || q.known.like).ends : flip ? [q.lead[1], q.lead[0]] : q.lead;
    set.push({ mx: (a.x + b.x) / 2, mz: (a.z + b.z) / 2, dx: b.x - a.x, dz: b.z - a.z });
    for (const d of q.drawn) world.stairs.push({ no: q.no, lo: d.s.lo, hi: d.s.hi, id: world.stairs.length, read: !!d.read, ...(d.read || d.like || runOf(d, flip)) });
    yield;
  }
  return world;
}

/** Whether an outline stands square to the building. Steps are only made for one that does: a slanting one is offered as a place instead. */
function square(r) {
  let a = 0;
  for (let k = 0; k < r.tris.length; k += 6) a += Math.abs((r.tris[k + 2] - r.tris[k]) * (r.tris[k + 5] - r.tris[k + 1]) - (r.tris[k + 4] - r.tris[k]) * (r.tris[k + 3] - r.tris[k + 1])) / 2;
  return a > 0.88 * (r.x1 - r.x0) * (r.z1 - r.z0);
}

/** The flat shapes of a part, worked out once. */
export const shapesOf = (q) => { if (!q.shapes) q.shapes = patchesOf(q.p); return q.shapes; };
/** The walls, columns and glass of a floor a person can bump into, as triangles seen from above. */
function solidTris(world, i) {
  const out = []; const kinds = [];
  for (const q of world.own[i]) {
    if (q.over || q.kind === 'door') continue;
    for (const s of shapesOf(q)) { for (const v of s.tris) out.push(v); for (let k = 0; k < s.tris.length; k += 6) kinds.push(q.kind === 'column' ? 1 : 0); }
  }
  return { tris: out, kinds };
}

/** 1 when there is room to stand before an end of a stair, less when it is tight. Looked at with the walls alone. */
function openBefore(world, i, end) {
  if (!world.bare) world.bare = new Map();
  if (!world.bare.has(i)) world.bare.set(i, solidTris(world, i).tris);
  const tris = world.bare.get(i); const o = { x: 0, z: 0 };
  let best = 0;
  for (const back of [1, 1.8, 2.6]) {
    const x = end.x - end.ix * back; const z = end.z - end.iz * back;
    let d = 9;
    for (let k = 0; k < tris.length; k += 6) {
      if (Math.min(tris[k], tris[k + 2], tris[k + 4]) > x + 2 || Math.max(tris[k], tris[k + 2], tris[k + 4]) < x - 2) continue;
      d = Math.min(d, Math.sqrt(toTriangle(x, z, tris, k, o)));
    }
    best += Math.min(1, d / BODY_FT) / 3;
  }
  return best;
}

/** 1 when a wall of the floor stands across the foot of a stair (nobody could step onto it), else 0. Walls under its high end are no hindrance. */
function wallAcross(world, i, run) {
  const { way } = run; const tris = world.bare.get(i); const o = { x: 0, z: 0 };
  for (let k = 0; k < way.s.length && way.y[k] < run.y0 + 3; k += 2) {
    for (let t = 0; t < tris.length; t += 6) {
      if (Math.min(tris[t], tris[t + 2], tris[t + 4]) > way.x[k] + 1 || Math.max(tris[t], tris[t + 2], tris[t + 4]) < way.x[k] - 1) continue;
      if (toTriangle(way.x[k], way.z[k], tris, t, o) < 0.04) return 1;
    }
  }
  return 0;
}

/** markTriangles, put down between two bunches of them. */
function* markSteps(g, tris, mask) { const each = 6 * 400; for (let k = 0; k < tris.length; k += each) { markTriangles(g, tris.slice(k, k + each), mask); yield; } }

// ── a floor, made ready ────────────────────────────────────────────────────────────────────────────────────────────────────

/** The outline and wall distances of a floor: all that its neighbours' slabs need of it. */
const groundOf = (world, i) => drain(groundSteps(world, i));
const groundSteps = (world, i) => once(world.jobs, `ground ${i}`, () => ground(world, i));
function* ground(world, i) {
  const g = world.grid;
  const { tris, kinds } = solidTris(world, i);
  const solid = new Uint8Array(g.w * g.h);
  yield* markSteps(g, tris, solid);
  const wallFar = yield* distanceSteps(g, solid);
  let field = yield* insideSteps(g, wallFar);
  if (i === 0) field = yield* onGroundSteps(g, solid, field);
  return { tris, kinds, solid, wallFar, field };
}

/** The slab under floor i (and, for i = the number of floors or an unjoined floor, over it): its field, above 0 where there is slab. */
export const slabField = (world, i) => drain(slabSteps(world, i));
export function* slabSteps(world, i) {
  const own = i < world.storeys.length ? (yield* groundSteps(world, i)).field : null;
  const under = i > 0 && world.storeys[i - 1].joined ? (yield* groundSteps(world, i - 1)).field : null;
  if (!under) return own;
  const out = Float32Array.from(own);
  for (let k = 0; k < out.length; k++) if (under[k] > out[k]) out[k] = under[k];
  return out;
}
/** The lid over a floor that no other floor stands on. Only walls as high as a room carry it: a low wall round a roof does not. */
export const roofField = (world, i) => drain(roofSteps(world, i));
export function* roofSteps(world, i) {
  const g = world.grid; const base = world.storeys[i].base; const tall = []; let low = false;
  for (const q of world.own[i]) {
    if (q.over || q.kind === 'door' || q.kind === 'column') continue;
    if (q.p.box.max.y - base < 6.5) { low = true; continue; }
    for (const s of shapesOf(q)) for (const v of s.tris) tall.push(v);
  }
  if (!low) return (yield* groundSteps(world, i)).field;
  const solid = new Uint8Array(g.w * g.h);
  yield* markSteps(g, tall, solid);
  return yield* insideSteps(g, yield* distanceSteps(g, solid));
}
/** Every box of ground the stairs take out of the slab under floor i. */
export const holesAt = (world, i) => world.stairs.filter((s) => s.hi === i).flatMap((s) => s.holes);

export function floorAt(world, i) {
  return world.floors[i] || drain(floorSteps(world, i));
}
/** The same, to be put down and carried on: what was begun a piece at a time and is needed now is only finished. */
export const floorSteps = (world, i) => once(world.jobs, `floor ${i}`, () => floor(world, i));
function* floor(world, i) {
  const g = world.grid; const st = world.storeys[i];
  const { tris, kinds, solid, wallFar, field } = yield* groundSteps(world, i);
  // On a roof the whole roof is walked on, not only the little house the stair comes up in.
  const open = i > 0 && /ROOF|BULKHEAD/i.test(st.level) ? yield* slabSteps(world, i) : field;
  const steps = world.stairs.filter((s) => s.lo === i || s.hi === i);
  const all = [...tris]; const kind = [...kinds];
  for (const s of steps) for (const b of s.holes) { all.push(...boxTris(b)); kind.push(2, 2); }
  // The edge of the floor is a rail nobody sees: the squares just outside it, joined to long ones.
  const out = new Uint8Array(g.w * g.h);
  for (let k = 0; k < out.length; k++) out[k] = open[k] <= 0 ? 1 : 0;
  for (let r = 1; r < g.h - 1; r++) {
    let from = -1;
    for (let x = 0; x <= g.w; x++) {
      const k = r * g.w + x;
      const edge = x < g.w && out[k] && x > 0 && x < g.w - 1 && open[k] > -0.6 && (!out[k - 1] || !out[k + 1] || !out[k - g.w] || !out[k + g.w] || !out[k - g.w - 1] || !out[k - g.w + 1] || !out[k + g.w - 1] || !out[k + g.w + 1]);
      if (edge && from < 0) from = x;
      if (!edge && from >= 0) { all.push(...boxTris({ x0: g.x0 + (from - 0.5) * g.c, x1: g.x0 + (x - 0.5) * g.c, z0: g.z0 + (r - 0.5) * g.c, z1: g.z0 + (r + 0.5) * g.c })); kind.push(3, 3); from = -1; }
    }
  }
  yield;
  const T = Float32Array.from(all); const K = Uint8Array.from(kind);
  const bw = Math.ceil((g.w * g.c) / BUCKET) + 1; const bh = Math.ceil((g.h * g.c) / BUCKET) + 1;
  const lists = Array.from({ length: bw * bh }, () => []);
  for (let k = 0; k < T.length; k += 6) {
    const c0 = Math.max(0, Math.floor((Math.min(T[k], T[k + 2], T[k + 4]) - 1.5 - g.x0) / BUCKET)); const c1 = Math.min(bw - 1, Math.floor((Math.max(T[k], T[k + 2], T[k + 4]) + 1.5 - g.x0) / BUCKET));
    const r0 = Math.max(0, Math.floor((Math.min(T[k + 1], T[k + 3], T[k + 5]) - 1.5 - g.z0) / BUCKET)); const r1 = Math.min(bh - 1, Math.floor((Math.max(T[k + 1], T[k + 3], T[k + 5]) + 1.5 - g.z0) / BUCKET));
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) lists[r * bw + c].push(k);
  }
  yield;
  const start = new Int32Array(lists.length + 1); let n = 0;
  lists.forEach((l, k) => { start[k] = n; n += l.length; });
  start[lists.length] = n;
  const item = new Int32Array(n); n = 0;
  for (const l of lists) for (const k of l) item[n++] = k;
  const f = { i, base: st.base, top: st.top, tris: T, kind: K, bw, bh, start, item, field: open, wallFar, solid, free: null, leaf: null, far: null, patch: null, main: 0, mouths: [], room: null };
  yield;
  // Where a person can stand, square by square: exactly as the walls stop them, so a way that is found can be walked.
  const block = new Uint8Array(solid);
  for (const s of steps) for (const b of s.holes) markTriangles(g, boxTris(b), block, 0.01);
  for (let k = 0; k < block.length; k++) if (open[k] <= 0) block[k] = 1;
  f.leaf = new Uint8Array(g.w * g.h); f.doors = [];                // an open door stops nobody, but nobody looks through it
  for (const q of world.own[i]) if (q.kind === 'door' && !q.over) for (const s of shapesOf(q)) { markTriangles(g, s.tris, f.leaf); f.doors.push((s.x0 + s.x1) / 2, (s.z0 + s.z1) / 2); }
  for (const s of steps) for (const b of s.holes) markTriangles(g, boxTris(b), f.leaf, 0.01);      // nor is a stairwell something to look along
  yield;
  f.far = yield* distanceSteps(g, block);
  f.free = new Uint8Array(g.w * g.h);
  const stand = (from, to) => { for (let k = from; k < to; k++) { const d = f.far[k]; f.free[k] = d > BODY_FT + g.c * 1.6 ? 1 : d > BODY_FT - g.c * 1.2 && clear(world, f, xOf(g, k), zOf(g, k), BODY_FT + 0.02) ? 1 : 0; } };
  for (let k = 0; k < f.free.length; k += g.w * 40) { stand(k, Math.min(f.free.length, k + g.w * 40)); yield; }
  const p = patches(g, f.free);
  f.patch = p.of; f.size = p.size;
  f.main = p.size.reduce((b, v, k) => (k && v > (p.size[b] || 0) ? k : b), 0);
  yield;
  for (const s of steps) for (const e of [0, 1]) if ((e === 0 ? s.lo : s.hi) === i) f.mouths.push(mouthOf(world, f, s, e));
  world.floors[i] = f;
  return f;
}

/** An end of a stair on a floor: where a person steps on it, and where they stand when they have left it. */
function mouthOf(world, f, s, e) {
  const m = s.ends[e];
  const out = { stair: s, end: e, x: m.x, z: m.z, ix: m.ix, iz: m.iz, half: m.half, gate: null };
  const x = m.x - m.ix * (BODY_FT + 0.35); const z = m.z - m.iz * (BODY_FT + 0.35);
  out.gate = freeNear(world, f, x, z, 30, (k) => f.size[f.patch[k]] * world.grid.c * world.grid.c > 6) || freeNear(world, f, x, z, 400) || { x, z };
  return out;
}

// ── standing and moving ────────────────────────────────────────────────────────────────────────────────────────────────────

const near = { x: 0, z: 0 };
const bucketOf = (g, f, x, z) => Math.min(f.bh - 1, Math.max(0, Math.floor((z - g.z0) / BUCKET))) * f.bw + Math.min(f.bw - 1, Math.max(0, Math.floor((x - g.x0) / BUCKET)));

/** Whether a person of `r` feet round fits at a spot of a floor. */
export function clear(world, f, x, z, r = BODY_FT - 0.01) {
  const g = world.grid; const b = bucketOf(g, f, x, z);
  for (let q = f.start[b]; q < f.start[b + 1]; q++) if (toTriangle(x, z, f.tris, f.item[q], near) < r * r) return false;
  return f.field[cellAt(g, x, z)] > 0;
}

/** What is touched after a move: `hit` 0 nothing, 1 a wall, 2 a column, 3 a stair, 4 the edge of the floor. */
const HITS = [1, 2, 3, 4];
/**
 * Moves a person on a floor by (dx, dz) feet, however far in one go: in steps shorter than the body is thick, so no wall is ever jumped,
 * pushed back out of what they touch, so they slide along it. `at` { x, z, hit } is changed. A step that ends in something is not taken.
 */
export function moveBy(world, f, at, dx, dz) {
  const g = world.grid; const len = Math.hypot(dx, dz);
  at.hit = 0;
  if (!(len > 0) || !Number.isFinite(len)) return at;
  const n = Math.min(4000, Math.ceil(len / (BODY_FT * 0.3)));
  const sx = dx / n; const sz = dz / n;
  for (let k = 0; k < n; k++) {
    let x = at.x + sx; let z = at.z + sz;
    for (let turn = 0; turn < 6; turn++) {
      const b = bucketOf(g, f, x, z);
      let deep = BODY_FT * BODY_FT; let nx = 0; let nz = 0; let what = -1;
      for (let q = f.start[b]; q < f.start[b + 1]; q++) {
        const t = f.item[q]; const d = toTriangle(x, z, f.tris, t, near);
        if (d < deep - 1e-9) { deep = d; nx = near.x; nz = near.z; what = f.kind[t / 6]; }
      }
      if (what < 0) break;
      at.hit = Math.max(at.hit, HITS[what] === 4 ? (at.hit || 4) : HITS[what] === 1 ? 1 : at.hit || HITS[what]);
      const d = Math.sqrt(deep);
      if (d < 1e-6) { x = at.x; z = at.z; break; }
      const out = (BODY_FT + 1e-4) / d;
      x = nx + (x - nx) * out; z = nz + (z - nz) * out;
    }
    if (!clear(world, f, x, z)) { if (k === 0 || Math.abs(sx) + Math.abs(sz) < 1e-9) return at; continue; }
    if (Math.hypot(x - at.x, z - at.z) < 1e-5) return at;       // pressed into a corner: nothing more to be had this way
    at.x = x; at.z = z;
  }
  return at;
}

/** The free spot nearest to (x, z), within `reach` squares, that `ok` agrees to; null when there is none. */
export function freeNear(world, f, x, z, reach = 60, ok = null) {
  const g = world.grid; const c0 = colOf(g, x); const r0 = rowOf(g, z);
  let best = -1; let bd = Infinity;
  for (let d = 0; d <= reach && d * d <= bd * 1.01; d++) {
    for (let q = -d; q <= d; q++) for (const [c, r] of d ? [[c0 + q, r0 - d], [c0 + q, r0 + d], [c0 - d, r0 + q], [c0 + d, r0 + q]] : [[c0, r0]]) {
      if (c < 0 || r < 0 || c >= g.w || r >= g.h) continue;
      const k = r * g.w + c;
      if (!f.free[k] || (ok && !ok(k))) continue;
      const n = (c - c0) * (c - c0) + (r - r0) * (r - r0);
      if (n < bd) { bd = n; best = k; }
    }
  }
  return best < 0 ? null : { x: xOf(g, best), z: zOf(g, best), cell: best };
}

/** How far one sees from a spot along (dx, dz) (one foot long) before a wall or the edge of the floor, at most `most` feet. */
export function seesFar(world, f, x, z, dx, dz, most = 60) {
  const g = world.grid; const step = g.c * 0.8;
  for (let d = step; d < most; d += step) {
    const k = cellAt(g, x + dx * d, z + dz * d);
    if (f.solid[k] || f.leaf[k] || f.field[k] <= 0) return d;
  }
  return most;
}

/** The way with the longest free view from a spot: { yaw, far }. Yaw 0 looks along -z, and grows to the left. */
export function longestView(world, f, x, z, ways = 36) {
  let best = 0; let far = -1;
  for (let k = 0; k < ways; k++) {
    const a = (k / ways) * Math.PI * 2;
    const dx = -Math.sin(a); const dz = -Math.cos(a);
    // a view is only as good as it is wide: the shorter of its two sides counts too
    const d = seesFar(world, f, x, z, dx, dz);
    const side = Math.min(seesFar(world, f, x, z, -Math.sin(a + 0.2), -Math.cos(a + 0.2), 30), seesFar(world, f, x, z, -Math.sin(a - 0.2), -Math.cos(a - 0.2), 30));
    const v = d + side * 0.6;
    if (v > far) { far = v; best = a; }
  }
  return { yaw: best, far };
}

/**
 * WHERE A WALK BEGINS on a floor: a free spot in its biggest connected part, with room round it and the longest view. Where pipes or
 * ducts that are on show run overhead: where the most of them are seen, looking along them. The same every time. Null when nobody can
 * stand on this floor.
 */
export const startOn = (world, i) => drain(startSteps(world, i));
export const startSteps = (world, i) => once(world.jobs, `start ${i}`, () => start(world, i));
function* start(world, i) {
  const f = yield* floorSteps(world, i); const g = world.grid;
  if (!f.main) return null;
  const list = [];
  for (let k = 0; k < f.free.length; k++) if (f.patch[k] === f.main) list.push(k);
  const under = yield* underRuns(world, f, list);
  if (under) return under;
  let best = null; let score = -Infinity;
  const inside = yield* daySteps(world, i);
  const every = Math.max(1, Math.floor(list.length / 420));
  let looked = 0;
  for (let n = Math.floor(every / 2); n < list.length; n += every) {
    if (++looked % 40 === 0) yield;
    const k = list[n]; const x = xOf(g, k); const z = zOf(g, k);
    const room = Math.min(f.far[k], 4);
    if (room < 1.4 && score > 0) continue;
    const v = longestView(world, f, x, z, 24);
    // In among the rooms rather than out by an open edge: doors near by, and a view that ends at something.
    let doors = 0;
    for (let q = 0; q < f.doors.length && doors < 5; q += 2) {
      const dx = f.doors[q] - x; const dz = f.doors[q + 1] - z; const d = Math.hypot(dx, dz);
      if (d > 2 && d < 24 && seesFar(world, f, x, z, dx / d, dz / d, d) > d - 1.6) doors++;
    }
    // and not through a slit between two walls: how far one sees across the whole picture, not only down its middle
    let wide = 0; let mid = 16;
    for (let e = -4; e <= 4; e++) {
      const d = seesFar(world, f, x, z, -Math.sin(v.yaw + e * 0.14), -Math.cos(v.yaw + e * 0.14), 30);
      wide += d / 9; if (e > -3 && e < 3) mid = Math.min(mid, d);
    }
    const s = Math.min(v.far, 50) + Math.min(room, 2.6) * 9 + doors * 5 + wide * 3 + mid * 3 - inside[k] * 40;
    if (s > score) { score = s; best = { x, z, yaw: v.yaw, far: v.far }; }
  }
  if (!best) { const k = list[0]; best = { x: xOf(g, k), z: zOf(g, k), yaw: 0, far: 0 }; }
  return best;
}

const RUN_STEP = 2;                   // feet between two dots along a line
/** The lines that run sideways over a floor as dots [x, z, ux, uz, ...]: where, and which way the line goes there. Only what is not inside a wall. */
export function runDots(world, i, shut) {
  const g = world.grid; const out = []; const seen = new Set();
  world.over[i].forEach((p, n) => {
    if (!/ run$/.test(p.legendKind)) return;
    const from = (p.from || 0) * 3; const to = p.to == null ? p.idx.length : p.to * 3;
    for (let k = from; k < to; k += 3) {
      let len = 0; let ax = 0; let az = 0; let ux = 0; let uz = 0;
      for (let e = 0; e < 3; e++) {
        const a = p.idx[k + e] * 3; const b = p.idx[k + ((e + 1) % 3)] * 3; const dx = p.pos[b] - p.pos[a]; const dz = p.pos[b + 2] - p.pos[a + 2]; const l = Math.hypot(dx, dz);
        if (l > len) { len = l; ax = p.pos[a]; az = p.pos[a + 2]; ux = dx / l; uz = dz / l; }
      }
      if (len < 1) continue;
      for (let d = Math.min(len, RUN_STEP) / 2; d < len; d += RUN_STEP) {
        const x = ax + ux * d; const z = az + uz * d;
        const key = `${n}|${Math.round(x / RUN_STEP)}|${Math.round(z / RUN_STEP)}`;
        if (seen.has(key) || x < g.x0 || z < g.z0 || x > g.x0 + (g.w - 1) * g.c || z > g.z0 + (g.h - 1) * g.c || shut[cellAt(g, x, z)]) continue;
        seen.add(key); out.push(x, z, ux, uz);
      }
    }
  });
  return out;
}
const RUN_NEAR = 4; const RUN_FAR = 34;      // feet: a line nearer than this is over the picture, one farther off is too small to count
/** Of `list`, the spot and the way to look with the most of the lines overhead in the picture; null when there are next to none. */
function* underRuns(world, f, list) {
  if (!world.over[f.i].some((p) => / run$/.test(p.legendKind))) return null;
  const g = world.grid; const shut = shutOf(world, f); const dots = runDots(world, f.i, shut);
  // what stands upright on this floor and comes down to the eyes or lower: right before them it would hide all the rest
  const posts = world.over[f.i].filter((p) => !/ run$|^beam$|^header$/.test(p.legendKind) && p.box.min.y < f.base + EYE_FT + 1.5)
    .map((p) => ({ x: (p.box.min.x + p.box.max.x) / 2, z: (p.box.min.z + p.box.max.z) / 2, r: Math.max(p.box.max.x - p.box.min.x, p.box.max.z - p.box.min.z) / 2 }));
  yield;
  let best = null; let score = -Infinity; const WAYS = 24; const every = Math.max(1, Math.floor(list.length / 200)); let looked = 0;
  const VX = Array.from({ length: WAYS }, (_, w) => -Math.sin((w / WAYS) * Math.PI * 2)); const VZ = Array.from({ length: WAYS }, (_, w) => -Math.cos((w / WAYS) * Math.PI * 2));
  for (let n = Math.floor(every / 2); n < list.length; n += every) {
    const k = list[n]; const x = xOf(g, k); const z = zOf(g, k); const room = Math.min(f.far[k], 2.6);
    if (room < 1.4 && best) continue;
    if (++looked % 12 === 0) yield;
    const sum = new Float64Array(WAYS);
    const by = posts.filter((p) => Math.hypot(p.x - x, p.z - z) - p.r < 9 && !shut[cellAt(g, p.x, p.z)]);
    if (by.some((p) => Math.hypot(p.x - x, p.z - z) - p.r < 2)) continue;
    for (let q = 0; q < dots.length; q += 4) {
      const dx = dots[q] - x; const dz = dots[q + 1] - z; const d = Math.hypot(dx, dz);
      if (d < RUN_NEAR || d > RUN_FAR) continue;
      let open = true;
      for (let s = 0.4; s < d && open; s += 0.4) if (shut[cellAt(g, x + (dx * s) / d, z + (dz * s) / d)]) open = false;
      if (!open) continue;
      for (let w = 0; w < WAYS; w++) {
        const vx = VX[w]; const vz = VZ[w]; const mid = (dx * vx + dz * vz) / d;
        if (mid < 0.77) continue;                                          // out of the picture
        const along = Math.abs(dots[q + 2] * vx + dots[q + 3] * vz);
        sum[w] += (mid > 0.93 ? 1 : 0.4) * Math.min(1, 10 / d) * (0.35 + 0.65 * along * along);
      }
    }
    for (let w = 0; w < WAYS; w++) {
      if (sum[w] < 4 || sum[w] + 34 < score) continue;                      // nothing much, or not to be made good by any view
      const a = (w / WAYS) * Math.PI * 2; let mid = 16;
      for (let e = -2; e <= 2; e++) mid = Math.min(mid, seesFar(world, f, x, z, -Math.sin(a + e * 0.14), -Math.cos(a + e * 0.14), 16));
      const far = seesFar(world, f, x, z, -Math.sin(a), -Math.cos(a), 40);
      if (far < 6) continue;                                               // with the nose at a wall
      let hid = 0;
      for (const p of by) {
        const dx = p.x - x; const dz = p.z - z; const d = Math.hypot(dx, dz);
        if ((dx * -Math.sin(a) + dz * -Math.cos(a)) / d > 0.8) hid += (9 - d + p.r) * 2.5;
      }
      const s = sum[w] + mid + far * 0.25 + room * 3 - hid;
      if (s > score) { score = s; best = { x, z, yaw: a, far }; }
    }
  }
  return best;
}

/** The way on foot from one spot of a floor to another: { pts, short } or null. */
export function wayOn(world, f, x, z, tx, tz) {
  const a = freeNear(world, f, x, z, 12); const b = freeNear(world, f, tx, tz, 14, (k) => f.patch[k] === (a ? f.patch[a.cell] : 0)) || freeNear(world, f, tx, tz, 24);
  if (!a || !b) return null;
  const w = wayTo(world.grid, f.free, f.far, a.cell, b.cell);
  if (!w) return null;
  const off = Math.hypot(b.x - tx, b.z - tz);
  return { ...w, short: w.short || off > 3 || (off > 0.5 && !sees(world, f, b.x, b.z, tx, tz)) };      // two feet away behind a wall is not there
}

/** Whether no wall stands between two spots. (An open door may.) */
export function sees(world, f, x0, z0, x1, z1) {
  const g = world.grid; const d = Math.hypot(x1 - x0, z1 - z0);
  for (let s = g.c; s < d; s += g.c) if (f.solid[cellAt(g, x0 + ((x1 - x0) * s) / d, z0 + ((z1 - z0) * s) / d)]) return false;
  return true;
}

/** Which way to look after a stair: along the way that leads on into the floor, or, where none does, the longest view. */
export function wayAhead(world, f, x, z) {
  const to = startOn(world, f.i); const w = to && wayOn(world, f, x, z, to.x, to.z);
  if (w && w.pts.length >= 4) {
    // the farthest spot of the way that can be seen from here: through the door, not at the wall beside it
    let bx = 0; let bz = 0; let run = 0;
    for (let k = 2; k < w.pts.length && run < 40; k += 2) {
      const ax = w.pts[k - 2]; const az = w.pts[k - 1]; const l = Math.hypot(w.pts[k] - ax, w.pts[k + 1] - az); run += l;
      for (let q = 0.5; q <= l; q += 0.5) {
        const dx = ax + ((w.pts[k] - ax) * q) / l - x; const dz = az + ((w.pts[k + 1] - az) * q) / l - z; const d = Math.hypot(dx, dz);
        if (d > Math.hypot(bx, bz) && sees(world, f, x, z, x + dx, z + dz)) { bx = dx; bz = dz; }
      }
    }
    if (Math.hypot(bx, bz) > 2) {
      // a little to either side of it, where most of the picture is open: the way often runs close along a wall
      const to2 = Math.atan2(-bx, -bz); let best = to2; let most = -1;
      for (let q = -6; q <= 6; q++) {
        const a = to2 + q * 0.087; let v = -Math.abs(q) * 0.12;
        for (let e = -4; e <= 4; e++) v += Math.sqrt(seesFar(world, f, x, z, -Math.sin(a + e * 0.1), -Math.cos(a + e * 0.1), 25));
        if (v > most) { most = v; best = a; }
      }
      return best;
    }
  }
  return longestView(world, f, x, z).yaw;
}

/**
 * THE OTHER SIDE OF A WALL a person pushes at: the first free spot straight on, or a little to the side of straight on. Null when the building ends
 * there, or when the same spot is a few steps away through an opening.
 */
export function throughWall(world, f, x, z, dx, dz) {
  const g = world.grid; const here = freeNear(world, f, x, z, 6);
  for (const a of [0, 0.35, -0.35]) {
    const ux = dx * Math.cos(a) - dz * Math.sin(a); const uz = dx * Math.sin(a) + dz * Math.cos(a);
    let wall = false;
    for (let d = 0.5; d < THROUGH_FT; d += g.c * 0.6) {
      const px = x + ux * d; const pz = z + uz * d; const k = cellAt(g, px, pz);
      if (f.field[k] <= 0) break;
      if (f.solid[k]) wall = true;
      if (!wall || !f.free[k] || !clear(world, f, xOf(g, k), zOf(g, k))) continue;
      const t = { x: xOf(g, k), z: zOf(g, k), dist: d };
      if (here && f.patch[here.cell] === f.patch[k]) {
        const w = wayTo(g, f.free, f.far, here.cell, k, 6000);
        if (w && !w.short && lengthOf(w.pts) < d + 7) break;                       // round the corner is as good
      }
      return t;
    }
  }
  return null;
}
export const lengthOf = (pts) => { let n = 0; for (let k = 2; k < pts.length; k += 2) n += Math.hypot(pts[k] - pts[k - 2], pts[k + 1] - pts[k - 1]); return n; };

// ── names ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────

/** The walls of a floor with those over its doors: a room ends there, and what runs under the ceiling is not seen past it. */
function shutOf(world, f) {
  if (!f.shut) {
    f.shut = new Uint8Array(f.solid);
    for (const q of world.own[f.i]) if (q.over) for (const s of shapesOf(q)) markTriangles(world.grid, s.tris, f.shut);
  }
  return f.shut;
}
/** The printed name of where a person stands: the nearest one that can be seen from there with no wall and no door between. '' when none can. */
export function nameHere(world, f, x, z) {
  const g = world.grid;
  const shut = shutOf(world, f);
  if (!f.names) {
    f.names = world.names.filter((n) => n.level === world.storeys[f.i].level);
  }
  let best = ''; let bd = 14 * 14;
  for (const n of f.names) {
    const d = (n.x - x) * (n.x - x) + (n.z - z) * (n.z - z);
    if (d >= bd) continue;
    const len = Math.sqrt(d); const steps = Math.ceil(len / (g.c * 0.7)); let seen = true;
    for (let k = 1; k < steps && seen; k++) if (shut[cellAt(g, x + ((n.x - x) * k) / steps, z + ((n.z - z) * k) / steps)]) seen = false;
    if (seen) { bd = d; best = n.text; }
  }
  return best;
}

/** How bright each square of a floor is by day, 0..1: light comes in where the outer wall is open and fades on its way through the rooms. */
export const daylight = (world, i) => drain(daySteps(world, i));
export const daySteps = (world, i) => once(world.jobs, `day ${i}`, () => day(world, i));
function* day(world, i) {
  const f = yield* floorSteps(world, i); const g = world.grid; const n = g.w * g.h;
  const open = new Uint8Array(n); const from = new Uint8Array(n);
  let any = false;
  for (let k = 0; k < n; k++) open[k] = f.solid[k] || f.field[k] <= 0 ? 0 : 1;
  for (let k = g.w; k < n - g.w; k++) if (open[k] && (f.field[k - 1] <= 0 || f.field[k + 1] <= 0 || f.field[k - g.w] <= 0 || f.field[k + g.w] <= 0)) { from[k] = 1; any = true; }
  const out = new Float32Array(n);
  if (!any) return out.fill(0.4);
  yield;
  const d = yield* goingSteps(g, open, from, 60);
  for (let k = 0; k < n; k++) out[k] = open[k] ? Math.exp(-d[k] / 13) : 0;
  return out;
}
export { onWay };
