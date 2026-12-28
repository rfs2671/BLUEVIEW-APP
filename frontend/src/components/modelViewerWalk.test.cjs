// Run: node src/components/modelViewerWalk.test.cjs
// The walk through the building, over many invented buildings (rooms, doors, rooms with no door, stairs of one, two and three flights, stairs that are
// only a name, stairs that stand at a slant, buildings at a slant): nobody gets through a wall at any speed or picture rate, a walk begins on free
// ground, stairs meet both slabs, every floor is reached, nobody is trapped, and nothing is said to be read that was not.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const G = loadEsm('src/components/modelViewerWalkGrid.js');
const S = loadEsm('src/components/modelViewerWalkStairs.js');
const W = loadEsm('src/components/modelViewerWalkWorld.js');
const K = loadEsm('src/components/modelViewerWalker.js');
const H = loadEsm('src/components/modelViewerWalkShapes.js');
const P = loadEsm('src/components/modelViewerWalkPlan.js');
const T = loadEsm('src/components/modelViewerWalkWords.js');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');
const bare = (p) => read(p).replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '');

let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };
const rnd = (seed) => { let s = seed % 2147483646 + 1; return () => (s = (s * 16807) % 2147483647) / 2147483647; };

// ── a building made up ─────────────────────────────────────────────────────────────────────────────────────────────────
const box = (x0, x1, y0, y1, z0, z1) => {
  const p = [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]; const pos = []; for (const y of [y0, y1]) for (const [x, z] of p) pos.push(x, y, z);
  return { pos, idx: [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0] };
};
const join = (list) => { const pos = []; const idx = []; for (const b of list) { const n = pos.length / 3; pos.push(...b.pos); idx.push(...b.idx.map((i) => i + n)); } return { pos, idx }; };
const turned = (m, a) => { const c = Math.cos(a); const s = Math.sin(a); const pos = [...m.pos]; for (let i = 0; i < pos.length; i += 3) { const x = pos[i]; const z = pos[i + 2]; pos[i] = x * c - z * s; pos[i + 2] = x * s + z * c; } return { pos, idx: m.idx }; };
const part = (style, legendKind, lvl, m, extras = {}) => {
  const b = { min: { x: Infinity, y: Infinity, z: Infinity }, max: { x: -Infinity, y: -Infinity, z: -Infinity } };
  for (let i = 0; i < m.pos.length; i += 3) ['x', 'y', 'z'].forEach((k, q) => { b.min[k] = Math.min(b.min[k], m.pos[i + q]); b.max[k] = Math.max(b.max[k], m.pos[i + q]); });
  return { style, legendKind, lvl, box: b, extras, pos: Float32Array.from(m.pos), idx: Uint32Array.from(m.idx), from: 0, to: m.idx.length / 3 };
};
const lines = (x0, x1, z0, z1, along, n) => Array.from({ length: n }, (_, i) => { const q = i / (n - 1); return along === 'x' ? { x0: x0 + (x1 - x0) * q - 0.04, x1: x0 + (x1 - x0) * q + 0.04, z0, z1 } : { x0, x1, z0: z0 + (z1 - z0) * q - 0.04, z1: z0 + (z1 - z0) * q + 0.04 }; });
/** A stair well at (x, z): its outline boxes and its tread lines, of one, two or three flights. */
function well(kind, x, z, steps) {
  if (kind === 1) return { rects: [[x, x + 12, z, z + 3]], lines: lines(x, x + 12, z, z + 3, 'x', steps), w: 12, d: 3 };
  if (kind === 2) return { rects: [[x, x + 8, z, z + 3], [x, x + 8, z + 3.5, z + 6.5]], lines: [...lines(x, x + 8, z, z + 3, 'x', steps / 2), ...lines(x, x + 8, z + 3.5, z + 6.5, 'x', steps / 2)], w: 12, d: 6.5 };
  return { rects: [[x, x + 2.5, z, z + 6], [x + 2.6, x + 5, z + 6, z + 8.5], [x + 5.1, x + 7.6, z + 3.5, z + 6]], lines: [...lines(x, x + 2.5, z, z + 6, 'z', 8), ...lines(x + 2.6, x + 5, z + 6, z + 8.5, 'x', 4), ...lines(x + 5.1, x + 7.6, z + 3.5, z + 6, 'z', 4)], w: 7.6, d: 8.5 };
}
/** Rooms three deep and `n` wide round a hall down the middle, `floors` storeys; the stair stands at the end of the hall. */
function building(seed) {
  const R = rnd(seed); const parts = []; const levels = []; const names = [];
  const floors = 2 + Math.floor(R() * 4); const n = 3 + Math.floor(R() * 3); const deep = 11 + R() * 5; const t = 0.35 + R() * 0.4;
  const kind = 1 + (seed % 3); const named = seed % 5 === 0; const tilt = R() < 0.25 ? 0.1 + R() * 0.6 : 0; const roof = R() < 0.4;
  const steps = [14, 16, 18][Math.floor(R() * 3)]; const hall = 11; const rise = 9 + R() * 3;
  const xs = [0]; for (let i = 0; i < n; i++) xs.push(xs[i] + 10 + R() * 9);
  const X = xs[n] + 20; const zs = [0, deep, deep + hall, 2 * deep + hall];
  let y = 20;
  for (let f = 0; f < floors; f++) {
    const lvl = roof && f === floors - 1 ? 'ROOF' : `FLOOR_${f + 1}`; const top = y + rise;
    levels.push({ level: lvl, base: y });
    const wall = (x0, x1, z0, z1, gap = null) => {       // gap { at, w }: a door, with the wall over it
      const add = (a, b, c, d, y0, y1, ex) => { if (b - a > 0.05 && d - c > 0.05) parts.push(part('wall', 'wall', lvl, turned(box(a, b, y0, y1, c, d), tilt), ex)); };
      if (!gap) { add(x0, x1, z0, z1, y, top); return; }
      const lie = x1 - x0 > z1 - z0;
      if (lie) { add(x0, gap.at, z0, z1, y, top); add(gap.at + gap.w, x1, z0, z1, y, top); add(gap.at, gap.at + gap.w, z0, z1, y + 7, top, { above_opening: true }); } else { add(x0, x1, z0, gap.at, y, top); add(x0, x1, gap.at + gap.w, z1, y, top); add(x0, x1, gap.at, gap.at + gap.w, y + 7, top, { above_opening: true }); }
    };
    wall(-t, X + t, -t, 0); wall(-t, X + t, zs[3], zs[3] + t); wall(-t, 0, 0, zs[3]); wall(X, X + t, 0, zs[3]);
    for (const [z, near] of [[zs[1], 0], [zs[2], 1]]) for (let i = 0; i <= n; i++) {
      const a = xs[i]; const b = i < n ? xs[i + 1] : X; const w = 2.6 + R();
      // one room in five has a door nobody read
      const open = R() > 0.2; const at = a + 1 + R() * (b - a - w - 2);
      wall(a, b, z - t / 2, z + t / 2, open ? { at, w } : null);
      names.push({ level: lvl, x: (a + b) / 2, z: near ? (zs[2] + zs[3]) / 2 : deep / 2, text: `R${i}${near}` });
      if (i < n) wall(b - t / 2, b + t / 2, near ? zs[2] : 0, near ? zs[3] : zs[1], R() < 0.3 ? { at: (near ? zs[2] : 0) + 3, w: 3 } : null);
    }
    if (R() < 0.6) parts.push(part('column', 'column', lvl, turned(box(X / 3, X / 3 + 1.2, y, top, zs[1] + 5, zs[1] + 6.2), tilt)));
    if (f < floors - 1) {
      const q = well(kind, X - 17, zs[1] + 1.2, steps); const m = turned(join(q.rects.map(([a, b, c, d]) => box(a, b, y, y + rise, c, d))), tilt);
      const to = roof && f === floors - 2 ? 'ROOF' : `FLOOR_${f + 2}`;
      parts.push(part('stair', 'stair', lvl, m, { kind: 'stair', stair_no: 1, level_to: to, outline_read: !named }));
      if (!named) parts.push(part('stair treads', 'stair treads', lvl, turned(join(q.lines.map((l) => box(l.x0, l.x1, y, y + 0.05, l.z0, l.z1))), tilt), { kind: 'stair treads', stair_no: 1 }));
    }
    y = top;
  }
  return { parts, levels, names, floors, kind, named, tilt };
}
const spin = (me, max = 200, ask = { fwd: 0, side: 0, turn: 0 }) => { let t = 0; while (me.busy() && t < max) { me.step(1 / 60, ask); t += 1 / 60; } return t; };

/** Whether a person can get from a spot to that part of the floor without touching anything: looked for exactly, in steps of 3/4 inch. */
function sameSide(w, f, x0, z0, home) {
  const c = 0.0625; const g = w.grid; const wd = Math.ceil((g.w * g.c) / c); const X = g.x0; const Z = g.z0; const seen2 = new Set(); const todo = [[Math.round((x0 - X) / c), Math.round((z0 - Z) / c)]];
  for (let h = 0; h < todo.length && h < 400000; h++) for (const [a, e] of [[1, 0], [-1, 0], [0, 1], [0, -1], [0, 0]]) {
    const x = todo[h][0] + a; const z = todo[h][1] + e; const k = z * wd + x;
    if (seen2.has(k)) continue; seen2.add(k);
    if (!W.clear(w, f, X + x * c, Z + z * c)) continue;
    if (f.patch[G.cellAt(g, X + x * c, Z + z * c)] === home) return true;
    todo.push([x, z]);
  }
  return false;
}
const N = Number(process.env.WALK_N) || 20;
const bad = { start: 0, wall: 0, room: 0, slab: 0, rise: 0, order: 0, mouth: 0, floor: 0, down: 0, trap: 0, hidden: 0, out: 0, fake: 0, picks: 0 };
const seen = { stairs: 0, places: 0, steps: 0, rooms: 0, shut: 0, kinds: new Set() };
for (let seed = 1; seed <= N; seed++) {
  const b = building(seed * 7919); const w = W.makeWorld(b.parts, b.levels, b.names); const R = rnd(seed * 31); const me = K.makeWalker(w);
  seen.kinds.add(`${b.kind}${b.named ? 'n' : ''}${b.tilt ? 't' : ''}`); seen.stairs += w.stairs.length; seen.places += w.places.length;
  if ((b.named || b.tilt) && w.stairs.length) bad.fake++;                       // no steps for a stair that is only a name, or that stands at a slant
  if (w.stairs.length + w.places.length !== b.floors - 1) bad.fake++;
  // a stair meets both slabs, step by step
  for (const s of w.stairs) {
    const lo = w.storeys[s.lo].base; const hi = w.storeys[s.hi].base; const n = s.way.y.length;
    if (Math.abs(s.way.y[0] - lo) > 1e-3 || Math.abs(s.way.y[n - 1] - hi) > 1e-3 || Math.abs(s.steps[s.steps.length - 1].top - hi) > 1e-3 || Math.abs(s.steps[0].top - s.rise - lo) > 1e-3) bad.slab++;
    for (let i = 1; i < n; i++) if (s.way.y[i] < s.way.y[i - 1] - 1e-4) { bad.rise++; break; }
    for (let i = 1; i < s.steps.length; i++) if (Math.abs(s.steps[i].top - s.steps[i - 1].top - s.rise) > 1e-3) { bad.rise++; break; }
    if (s.flights !== b.kind || s.rise > 0.9) bad.order++;
    const l = K.lineOf(w, s);
    for (let i = 1; i < l.s.length; i++) if (Math.hypot(l.x[i] - l.x[i - 1], l.z[i] - l.z[i - 1]) > 0.8 || Math.abs(l.y[i] - l.y[i - 1]) > 0.8) { bad.rise++; break; }
  }
  for (let i = 0; i < b.floors; i++) {
    const f = W.floorAt(w, i);
    for (const m of f.mouths) if (!W.clear(w, f, m.gate.x, m.gate.z)) bad.mouth++;
    const q = W.startOn(w, i);
    if (!q || !W.clear(w, f, q.x, q.z) || f.patch[G.cellAt(w.grid, q.x, q.z)] !== f.main || q.far < 6) bad.start++;
    // at any speed and any picture rate: the same side of every wall
    me.start(i); let home = f.patch[G.cellAt(w.grid, me.x, me.z)];
    const at = { x: me.x, z: me.z, hit: 0 };
    for (let k = 0; k < 160; k++) {
      const a = R() * 7; const far = [0.05, 0.4, 3, 40, 900][k % 5];
      W.moveBy(w, f, at, Math.cos(a) * far, Math.sin(a) * far);
      seen.steps++;
      if (!W.clear(w, f, at.x, at.z)) bad.wall++;
      const c = W.freeNear(w, f, at.x, at.z, 3); if ((!c || f.patch[c.cell] !== home) && !sameSide(w, f, at.x, at.z, home)) bad.room++;
      if (!(f.field[G.cellAt(w.grid, at.x, at.z)] > 0)) bad.out++;
    }
    for (const dt of [1 / 240, 1 / 60, 1 / 20, 0.5, 9]) for (let k = 0; k < 40; k++) {
      me.start(i); const ask = { fwd: 1, side: R() * 2 - 1, turn: R() * 2 - 1 }; for (let s = 0; s < 12; s++) me.step(dt, ask);
      if (me.mode === 'floor' && me.i === i) { const c = W.freeNear(w, f, me.x, me.z, 3); if ((!c || f.patch[c.cell] !== home) && !sameSide(w, f, me.x, me.z, home)) bad.room++; }
    }
    // nobody is trapped: from every shut room "Go through" leads on, wall by wall, to the rest of the floor
    const got = new Set([f.main]); const todo = [];
    for (let p = 1; p < f.size.length; p++) if (p !== f.main && f.size[p] * w.grid.c * w.grid.c > 4) todo.push(p);
    seen.rooms += todo.length + 1; seen.shut += todo.length;
    const ways = new Map();
    for (const p of todo) {
      const k = f.patch.indexOf(p); let cell = k; for (let q = k; q < f.patch.length; q++) if (f.patch[q] === p && f.far[q] > f.far[cell]) cell = q;
      const to = new Set();
      for (let a = 0; a < 16; a++) {
        const spot = { x: G.xOf(w.grid, cell), z: G.zOf(w.grid, cell), hit: 0 }; const dx = Math.cos((a * Math.PI) / 8); const dz = Math.sin((a * Math.PI) / 8);
        W.moveBy(w, f, spot, dx * 60, dz * 60);
        const t = W.throughWall(w, f, spot.x, spot.z, dx, dz);
        if (t) { if (!W.clear(w, f, t.x, t.z)) bad.wall++; to.add(f.patch[G.cellAt(w.grid, t.x, t.z)]); }
      }
      ways.set(p, to);
    }
    for (let grown = true; grown;) { grown = false; for (const [p, to] of ways) if (!got.has(p) && [...to].some((q) => got.has(q))) { got.add(p); grown = true; } }
    if (todo.some((p) => !got.has(p))) bad.trap++;
    // the plan: a place becomes dots and dots the same place again
    const fit = P.fitPlan(P.boundsOn(w, i), 146, 122); const d = P.toDots(fit, q.x, q.z); const e = P.toFeet(fit, d.x, d.y);
    if (Math.hypot(e.x - q.x, e.z - q.z) > 1e-6 || d.x < 0 || d.y < 0 || d.x > 146 || d.y > 122) bad.picks++;
  }
  // every floor, from the lowest to the highest and down again, with nothing but the buttons a person sees
  me.start(0);
  for (const up of [true, false]) for (let i = up ? 0 : b.floors - 1; up ? i < b.floors - 1 : i > 0; i += up ? 1 : -1) {
    const gate = W.floorAt(w, i).mouths.find((m) => m.end === (up ? 0 : 1)); const place = w.places.find((q) => (up ? q.lo : q.hi) === i);
    if (gate) me.climb(gate.stair, up); else if (place) me.byName(place, up);
    spin(me);
    if (me.i !== i + (up ? 1 : -1) || me.mode !== 'floor' || Math.abs(me.y - w.storeys[me.i].base) > 1e-6 || !W.clear(w, W.floorAt(w, me.i), me.x, me.z)) { if (up) bad.floor++; else bad.down++; me.start(i + (up ? 1 : -1)); }
  }
}
console.log(`-- ${N} buildings: ${seen.stairs} stairs with steps, ${seen.places} that are places only, ${seen.rooms} rooms (${seen.shut} with no door), ${seen.steps} pushes, kinds ${[...seen.kinds].sort().join(' ')}`);
ok(seen.stairs > N && seen.places > N / 5 && seen.shut > N, 'the invented buildings have stairs, stairs that are only a name, and rooms with no door');
ok(!bad.start, `a walk begins on free ground, in the biggest part of the floor, with something to see (${bad.start})`);
ok(!bad.wall && !bad.room, `nobody is ever in a wall or on its other side, whatever the speed and the picture rate (${bad.wall}, ${bad.room})`);
ok(!bad.out, `nobody walks off the floor (${bad.out})`);
ok(!bad.slab && !bad.rise, `every stair starts on one slab, ends on the next and only ever goes up between them, all its risers alike (${bad.slab}, ${bad.rise})`);
ok(!bad.order, `flights are joined in the order they meet (${bad.order})`);
ok(!bad.mouth, `there is room to stand before and after every stair (${bad.mouth})`);
ok(!bad.floor && !bad.down, `every floor is reached by its stairs, up and down again (${bad.floor}, ${bad.down})`);
ok(!bad.trap, `from every room with no door "Go through" leads back to the rest of the floor (${bad.trap})`);
ok(!bad.fake, `steps are made only for a stair whose outline was read; the others are places (${bad.fake})`);
ok(!bad.picks, `a place on the small plan is that place on the floor (${bad.picks})`);

// ── one plain room, looked at closely ──────────────────────────────────────────────────────────────────────────────────
{
  const y = 0; const wall = (a, b, c, d) => part('wall', 'wall', 'FLOOR_1', box(a, b, y, 10, c, d));
  const two = [wall(-0.5, 40.5, -0.5, 0), wall(-0.5, 40.5, 20, 20.5), wall(-0.5, 0, 0, 20), wall(40, 40.5, 0, 20), wall(19.75, 20.25, 0, 20)];
  const w = W.makeWorld(two, [{ level: 'FLOOR_1', base: 0 }], [{ level: 'FLOOR_1', x: 10, z: 10, text: 'Lobby' }, { level: 'FLOOR_1', x: 30, z: 10, text: 'Store' }]);
  const me = K.makeWalker(w); me.start(0); const ask = { fwd: 1, side: 0, turn: 0 };
  const hold = (s) => { for (let t = 0; t < s; t += 1 / 60) me.step(1 / 60, ask); };
  const put = (x, z, yaw) => { me.start(0); me.x = x; me.z = z; me.yaw = yaw; };
  put(10, 10, -Math.PI / 2); hold(1);
  ok(Math.abs(me.x - 10 - 4.5) < 0.8 && !me.offer, `one second of walking is about 4.5 feet (${(me.x - 10).toFixed(1)}), and nothing is offered on the way`);
  put(18, 10, -Math.PI / 2); hold(0.4); ok(!me.offer, 'a wall that is only touched offers nothing');
  hold(1.2); ok(me.offer && me.x < 19.1 && me.x > 18.9 && me.name() === 'Lobby', 'pushed at for half a second it offers the way through, and still stands');
  me.through(); spin(me); ok(me.x > 20.9 && me.mode === 'floor' && me.name() === 'Store' && !me.offer, 'and only the button goes through');
  put(18.9, 10, -Math.PI / 4); const z0 = me.z; hold(1); ok(z0 - me.z > 2.2 && me.x < 19.01, `at a slant one slides along the wall (${(z0 - me.z).toFixed(1)} ft)`);
  put(1, 10, Math.PI / 2); hold(1.5); ok(!me.offer, 'at the outer wall nothing is offered: there is nothing behind it');
  put(5, 5, 0); ok(me.goTo(30, 10) === 'short', 'a tap on the other side of a wall with no door goes as near as it can'); spin(me); ok(me.offer && me.x < 19.3, 'and then asks');
  put(5, 5, 0); ok(me.goTo(15, 15) === 'ok', 'a tap in the same room'); spin(me); ok(Math.hypot(me.x - 15, me.z - 15) < 0.6, 'is walked to');
  put(10, 10, 0); const down = me.point(0, -0.5, -1); ok(down.floor && Math.abs(down.floor.z) < 1.2, 'a finger on the floor means that spot'); ok(me.point(0, 0, -1).wall === true, 'a finger on a wall means the floor before it');
  me.step(1 / 60, { fwd: 0, side: 0, turn: 0 }); for (let i = 0; i < 60; i++) me.step(1 / 60, { fwd: 0, side: 0, turn: 0 }); ok(!me.busy(), 'nobody moves: nothing is left to draw');
}
// ── a door is opened square to its wall, round its own hinge ───────────────────────────────────────────────────────────
{
  let off = 0;
  for (const [side, sx, sz] of [['east', 1, 0], ['west', -1, 0], ['south', 0, 1], ['north', 0, -1]]) for (const open of [20, 30, 45, 60, 89]) for (const hand of [1, -1]) {
    // a leaf 3 long from the hinge (5, 5), `open` degrees off its wall towards the side it opens to
    const a = (open * Math.PI) / 180; const ux = sx ? sx * Math.sin(a) : hand * Math.cos(a); const uz = sz ? sz * Math.sin(a) : hand * Math.cos(a);
    const m = join([box(0, 3, 0, 7, -0.07, 0.07)]); for (let i = 0; i < m.pos.length; i += 3) { const l = m.pos[i]; const t = m.pos[i + 2]; m.pos[i] = 5 + l * ux - t * uz; m.pos[i + 2] = 5 + l * uz + t * ux; }
    const p = W.wideOpen(part('door', 'door', 'FLOOR_1', m, { swing_side: side, leaves: 1 }));
    let far = 0; let wide = 0; for (let i = 0; i < p.pos.length; i += 3) { const x = p.pos[i] - 5; const z = p.pos[i + 2] - 5; far = Math.max(far, x * sx + z * sz); wide = Math.max(wide, Math.abs(x * sz) + Math.abs(z * sx)); }
    if (Math.abs(far - 3) > 0.01 || wide > 0.09) off++;
  }
  ok(!off, `every door leaf stands square to its wall, its hinge where it was (${off})`);
  const odd = part('door', 'door', 'FLOOR_1', box(0, 3, 0, 7, 0, 0.14), {}); ok(W.wideOpen(odd) === odd, 'a door whose side was not read is left as it is drawn');
}
// ── the slabs: a hole where the stair is, a lid where no floor is above ────────────────────────────────────────────────
{
  const area = (l) => { let a = 0; for (let i = 0; i < l.pos.length; i += 9) a += Math.abs((l.pos[i + 3] - l.pos[i]) * (l.pos[i + 8] - l.pos[i + 2]) - (l.pos[i + 6] - l.pos[i]) * (l.pos[i + 5] - l.pos[i + 2])) / 2; return a; };
  // stands in for the 3D library's own way of cutting a shape: each piece is measured by its rings instead
  const wh = [part('wall', 'wall', 'FLOOR_1', box(0, 40, 0, 10, 0, 0.5)), part('wall', 'wall', 'FLOOR_1', box(0, 40, 0, 10, 29.5, 30)), part('wall', 'wall', 'FLOOR_1', box(0, 0.5, 0, 10, 0, 30)), part('wall', 'wall', 'FLOOR_1', box(39.5, 40, 0, 10, 0, 30))];
  const q = well(1, 14, 12, 16); const up = wh.map((p) => part('wall', 'wall', 'FLOOR_2', { pos: [...p.pos].map((v, i) => (i % 3 === 1 ? v + 10 : v)), idx: [...p.idx] }));
  const st = part('stair', 'stair', 'FLOOR_1', join(q.rects.map(([a, b, c, d]) => box(a, b, 0, 10, c, d))), { stair_no: 1, level_to: 'FLOOR_2', outline_read: true });
  const tr = part('stair treads', 'stair treads', 'FLOOR_1', join(q.lines.map((l) => box(l.x0, l.x1, 0, 0.05, l.z0, l.z1))), { stair_no: 1 });
  const w = W.makeWorld([...wh, ...up, st, tr], [{ level: 'FLOOR_1', base: 0 }, { level: 'FLOOR_2', base: 10 }]);
  const pieces = (i) => H.piecesOf(w.grid, H.cutHoles(w.grid, W.slabField(w, i), W.holesAt(w, i)));
  const size = (list) => list.reduce((n, p) => n + Math.abs(G.ringArea(p.outer)) / 2 - p.holes.reduce((m, h) => m + Math.abs(G.ringArea(h)) / 2, 0), 0);
  const a0 = size(pieces(0)); const a1 = size(pieces(1));
  ok(Math.abs(a0 - 1200) < 30 && Math.abs(a0 - a1 - 36) < 2, `a floor of 1200 square feet has that much slab (${a0.toFixed(0)}), the one above it lacks the stair's 36 (${(a0 - a1).toFixed(1)})`);
  ok(w.storeys[0].joined && w.storeys[0].top === 10, 'the ceiling of a floor is the slab of the next one');
  const s = H.stairShapes(w.stairs[0]); ok(Math.abs(area(s.tread) - 36) < 0.5, `the treads cover the whole outline (${area(s.tread).toFixed(1)} of 36)`);
  const p1 = H.partShapes(w, 0).wall;
  let buried = 0; for (let i = 0; i < p1.pos.length; i += 3) if (p1.nrm[i + 1] > 0.9 || p1.pos[i + 1] > 9.95) buried++;
  ok(!buried, 'the tops of the walls lie in the slab over them and are not drawn: nothing flickers under the feet');
  // the way up is chosen, and is the same on every floor
  const tall = []; const lv = []; for (let f = 0; f < 5; f++) { lv.push({ level: `FLOOR_${f + 1}`, base: f * 10 }); for (const p of [...wh, ...(f < 4 ? [st, tr] : [])]) tall.push({ ...part(p.style, p.legendKind, `FLOOR_${f + 1}`, { pos: [...p.pos].map((v, i) => (i % 3 === 1 ? v + f * 10 : v)), idx: [...p.idx] }, { ...p.extras, ...(p.style === 'stair' ? { level_to: `FLOOR_${f + 2}` } : {}) }) }); }
  const t = W.makeWorld(tall, lv); ok(t.stairs.length === 4 && t.stairs.every((e) => Math.abs(e.ends[0].x - t.stairs[0].ends[0].x) < 0.1), 'a stair goes up the same way on every floor');
  ok(W.nameHere && P.namesOn([{ text: 'A', x: 1, z: 1 }, { text: 'Bathroom', x: 1.2, z: 1 }], { k: 10, ox: 50, oy: 50 }, 300, 300).length === 1, 'names on the big plan do not lie on each other');
}
// ── the words, and what the screen promises ────────────────────────────────────────────────────────────────────────────
{
  const say = Object.values(T.WALK_WORDS).join(' ');
  ok(T.WALK_WORDS.truth === 'Drawn from the plans. Some doors may be missing, and the steps are drawn to fit between the floors.' && T.WALK_WORDS.noDoor === 'No door was read here' && /^No stair was read here/.test(T.WALK_WORDS.noStair), 'it says what it is drawn from, and what was not read');
  ok(T.stairButton(true, 'FLOOR_3') === 'Up to 3rd floor' && T.stairButton(false, 'FLOOR_1') === 'Down to 1st floor' && T.stairButton(true, 'ROOF') === 'Up to the roof', 'the stair buttons say where they go');
  ok(!/\b(track|registration|tolerance|verified|modelled|glyph|accurate|guarantee|mesh|collision|render)\b/i.test(say), 'plain words');
  const web = bare('src/components/ModelViewer.web.jsx'); const walk = bare('src/components/ModelViewerWalk.web.jsx'); const scene = bare('src/components/modelViewerWalkScene.js');
  ok(/title=\{WALK_WORDS\.start\}/.test(web) && T.WALK_WORDS.start === 'Walk through' && !/Take the tour|Stop tour/.test(web + read('src/components/modelViewerGuide.js')), 'one button, "Walk through"; the tour is gone');
  ok(/calm=\{reducedMotion\(\)\}/.test(web) && /if \(!calm && from\.pos\)/.test(scene), 'less motion asked for: no flight in');
  ok(/touchAction: 'none'/.test(walk) && /addEventListener\('touchmove', held, \{ passive: false \}\)/.test(walk) && /createPortal\(body, document\.body\)/.test(walk), 'the page does not move under the fingers');
  ok(/again = me\.busy\(\) \|\| hands\.held/.test(scene) && /if \(again\) wake\(\)/.test(scene) && /document\.hidden/.test(scene), 'nothing is drawn while nobody moves, or out of sight');
  ok(/drop\(i\); if \(lights\[i\]\)/.test(scene) && /walk\.dispose\(\); loan\.back\(\)/.test(walk), 'on leaving everything is freed and the drawing surface goes back');
  ok(!/from 'three/.test(walk + scene) && !/fontSize: (?:[0-9]|1[0-5])\b/.test(walk), 'the 3D library is handed in, and no word is smaller than 16');
}
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
