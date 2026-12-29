// Run: node src/components/modelViewerWalkUpDown.test.cjs
// Which way a stair goes up, and an automated walk over invented buildings from the lowest floor to the highest and back: with the buttons and with the
// arrow keys held. Two stairs side by side that climb opposite ways, of one flight or two, a landing at each end, walls round them.
const { loadEsm } = require('../utils/esmHarness.cjs');
const { runner } = require('../utils/walkRun.cjs');
const T = loadEsm('src/components/modelViewerWalkWords.js');
const { W, K, climb, whole } = runner();
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

const box = (x0, x1, y0, y1, z0, z1) => {
  const pos = []; for (const y of [y0, y1]) for (const [x, z] of [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]) pos.push(x, y, z);
  return { pos, idx: [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0] };
};
const join = (list) => { const pos = []; const idx = []; for (const b of list) { const n = pos.length / 3; pos.push(...b.pos); idx.push(...b.idx.map((i) => i + n)); } return { pos, idx }; };
const part = (style, lvl, m, extras = {}) => {
  const b = { min: { x: Infinity, y: Infinity, z: Infinity }, max: { x: -Infinity, y: -Infinity, z: -Infinity } };
  for (let i = 0; i < m.pos.length; i += 3) ['x', 'y', 'z'].forEach((k, q) => { b.min[k] = Math.min(b.min[k], m.pos[i + q]); b.max[k] = Math.max(b.max[k], m.pos[i + q]); });
  return { style, legendKind: style, lvl, box: b, extras, pos: Float32Array.from(m.pos), idx: Uint32Array.from(m.idx), from: 0, to: m.idx.length / 3 };
};
/**
 * `floors` storeys of a hall with two stairs in the middle of it. ways: for stair 1 and 2, 1 when it is printed to climb toward +x, -1 toward -x, 0 when
 * nothing is printed (its first flight, that is: the second one of a turning stair climbs back); `words` 'up', 'down' or 'both'; `on` the storeys that print it. `flights` 1 or 2. `wall` puts a wall over one end of the stairs' lowest storey.
 */
function house({ floors = 4, ways = [1, -1], on = () => true, flights = 1, rise = 10, wall = null, turn = false, words = 'both' }) {
  const parts = []; const levels = []; const t = 0.5; const wide = flights === 2 ? 6.5 : 3;
  const flip = (m) => (turn ? { pos: m.pos.map((v, i) => (i % 3 === 0 ? m.pos[i + 2] : i % 3 === 2 ? m.pos[i - 2] : v)), idx: m.idx } : m);
  for (let f = 0; f < floors; f++) {
    const lvl = `FLOOR_${f + 1}`; const y = 20 + f * rise; levels.push({ level: lvl, base: y });
    const w = (x0, x1, z0, z1) => parts.push(part('wall', lvl, flip(box(x0, x1, y, y + rise, z0, z1)), {}));
    w(-t, 44 + t, -t, 0); w(-t, 44 + t, 30, 30 + t); w(-t, 0, 0, 30); w(44, 44 + t, 0, 30);
    const zs = [10, 10 + wide + t];                       // the two stairs, a wall on either side of each
    for (const z of [zs[0] - t, zs[1] - t, zs[1] + wide]) w(16, 28, z, z + t);
    if (wall && f === 0) w(wall[0], wall[1], zs[0] - t, zs[1] + wide + t);
    if (f === floors - 1) continue;
    zs.forEach((z, k) => {
      const rects = flights === 1 ? [[16, 28, z, z + 3]] : [[18, 26, z, z + 3], [18, 26, z + 3.5, z + 6.5]];
      const say = (r, s, end) => { const at = [(r[0] + r[1]) / 2, (r[2] + r[3]) / 2]; return turn ? [at[1], at[0], 0, s, end] : [at[0], at[1], s, 0, end]; };
      const last = rects[rects.length - 1]; const both = [say(rects[0], ways[k], 0), say(last, flights === 2 ? -ways[k] : ways[k], 1)];
      const up = ways[k] && on(f, k) ? (words === 'both' ? both : words === 'up' ? both.slice(0, 1) : both.slice(1)) : null;
      parts.push(part('stair', lvl, flip(join(rects.map((r) => box(r[0], r[1], y, y + rise, r[2], r[3])))), { kind: 'stair', stair_no: k + 1, level_to: `FLOOR_${f + 2}`, outline_read: true, ...(up ? { way_up: up } : {}) }));
      parts.push(part('stair treads', lvl, flip(join(rects.flatMap((r) => Array.from({ length: flights === 1 ? 14 : 8 }, (_, i) => { const x = r[0] + ((r[1] - r[0]) * i) / (flights === 1 ? 13 : 7); return box(x - 0.04, x + 0.04, y, y + 0.05, r[2], r[3]); })))), { kind: 'stair treads', stair_no: k + 1 }));
    });
  }
  return W.makeWorld(parts, levels);
}
/** The way the first steps of a stair climb, as printed: +1 or -1 along the stair. */
const goes = (s, turn) => Math.sign(turn ? s.way.z[6] - s.way.z[0] : s.way.x[6] - s.way.x[0]);

for (const flights of [1, 2]) for (const turn of [false, true]) for (const [ways, words] of [[[1, -1], 'both'], [[-1, 1], 'up'], [[1, 1], 'down'], [[-1, -1], 'both']]) {
  const w = house({ flights, ways, turn, words, floors: 4 }); const name = `${flights === 1 ? 'straight' : 'turning'} stairs ${turn ? 'north-south' : 'east-west'}, printed ${ways.join(' ')} (${words})`;
  ok(w.stairs.length === 6 && w.stairs.every((s) => goes(s, turn) === ways[s.no - 1] && s.read === true), `${name}: every one climbs the way the plan prints`);
  const all = w.stairs.flatMap((s) => [[true, false], [false, false], [true, true], [false, true]].map(([up, hand]) => climb(w, s, up, hand)));
  ok(all.every((o) => o.arrived && !o.glide && o.jump < 0.6 && o.fall < 1e-6 && o.wall > 0.6), `${name}: all walked up and down, by button and by hand: no gap, no fall, no wall in the way`);
  ok(whole(w).join('') === '0123210', `${name}: from the lowest floor to the highest and back in one go`);
}
{
  // printed on one storey only: the others follow it, and say that it was not read there
  const w = house({ ways: [-1, 0], on: (f) => f === 2, floors: 5 }); const one = w.stairs.filter((s) => s.no === 1);
  ok(one.length === 4 && one.every((s) => goes(s) === -1) && one.map((s) => s.read).join() === 'false,false,true,false', 'printed on one storey, the stair goes that way on all of them, and only that one counts as read');
  ok(w.stairs.filter((s) => s.no === 2).every((s) => goes(s) === 1 && !s.read), 'a stair beside it with nothing printed climbs the other way, and does not count as read');
  const m = house({ ways: [1, 0], on: (f) => f === 2, floors: 5 }); ok(m.stairs.every((s) => goes(s) === (s.no === 1 ? 1 : -1)), 'and the other way round');
  const parts = house({ ways: [1, 1], on: () => true, floors: 3 }); ok(parts.stairs.every((s) => goes(s) === 1), 'two stairs that both climb one way are left so');
  // a mark that lies on no flight says nothing
  const base = { floors: 2, ways: [1, 0] }; const plain = house({ ...base, ways: [0, 0] });
  const with1 = (say) => { const S = loadEsm('src/components/modelViewerWalkStairs.js'); return S.makeRun([{ x0: 16, x1: 28, z0: 10, z1: 13 }], [], 0, 10, false, say); };
  ok(plain.stairs.length === 2 && with1([[90, 90, 1, 0, 0]]) === null && with1([[22, 11.5, 1, 0, 0], [22, 11.5, -1, 0, 1]]) === null && with1([[22, 11.5, -1, 0, 1]]).ends[0].x === 28, 'a mark off the stair, or two that disagree, say nothing');
}
for (const wall of [[27.4, 27.9], [16.1, 16.6]]) {
  const w = house({ ways: [0, 0], floors: 2, wall }); const s = w.stairs[0]; const o = climb(w, s, true);
  ok(o.arrived && Math.abs(s.ends[0].x - (wall[0] + wall[1]) / 2) > 5, `nothing printed and a wall across the end at ${wall[0]}: the foot is at the other end`);
}
{
  const world = house({ ways: [1, -1] }); const none = house({ ways: [0, 0] });
  ok(world.stairs.every((s) => s.read) && none.stairs.every((s) => !s.read) && /do not print which way/.test(T.WALK_WORDS.wayUnread), 'the walk knows, and can say, where the way up was not printed');
  ok(/stairs\.some\(\(q\) => !q\.read\) \? ` \$\{WALK_WORDS\.wayUnread\}`/.test(require('fs').readFileSync(require('path').join(__dirname, 'ModelViewerWalk.web.jsx'), 'utf8')), 'it says so on the card');
  const me = K.makeWalker(world); ok(me.start(0), 'a walk begins');
}
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
