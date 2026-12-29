// Run: node src/utils/slices.test.cjs
// Long work in short pieces: the same answer as in one go, taken over half done by whoever needs it now, stopped for good when asked; and the walk
// through a building is worked out so: no piece of it is a big part of the whole.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const { drain, inSlices, once } = loadEsm('src/utils/slices.js');
const G = loadEsm('src/components/modelViewerWalkGrid.js');
const W = loadEsm('src/components/modelViewerWalkWorld.js');
const H = loadEsm('src/components/modelViewerWalkShapes.js');
let pass = 0; let fail = 0;
const ok = (c, m) => { if (c) { pass += 1; console.log('  PASS ', m); } else { fail += 1; console.log('  FAIL ', m); } };

function* count(n, seen) { for (let i = 0; i < n; i++) { seen.push(i); yield; } return n * 2; }
/** A clock on which every piece takes 5, and a list of what waits its turn. */
function bench() { const q = []; let t = 0; return { q, opt: { ms: 12, now: () => (t += 5), later: (f) => q.push(f), drop: () => {} }, run: (n = 1e9) => { let turns = 0; while (q.length && turns < n) { q.shift()(); turns++; } return turns; } }; }
{
  ok(drain(count(4, [])) === 8, 'in one go: the answer');
  const b = bench(); const seen = []; let got = null; inSlices(count(9, seen), (v) => { got = v; }, b.opt);
  ok(got === null && !seen.length, 'nothing is done before the browser has had its turn');
  const turns = b.run(); ok(got === 18 && seen.length === 9 && turns > 2 && turns < 9, `in turns: the same answer, ${turns} turns for 10 pieces`);
}
{
  const b = bench(); const seen = []; let got = null; const stop = inSlices(count(50, seen), (v) => { got = v; }, b.opt);
  b.run(2); stop(); const at = seen.length; b.run(); ok(got === null && seen.length === at && at > 0, 'stopped: nothing more is done and nobody is told');
  let said = null; const c = bench(); inSlices((function* bad() { yield; throw new Error('x'); })(), () => { said = 'done'; }, { ...c.opt, failed: (e) => { said = e.message; } }); c.run();
  ok(said === 'x', 'an error is told, once');
}
{
  const store = new Map(); const seen = []; const make = () => count(6, seen);
  const a = once(store, 'k', make); a.next(); a.next(); a.next();
  ok(drain(once(store, 'k', make)) === 12 && seen.length === 6, 'who needs it now takes over what is half done, and nothing is done twice');
  ok(drain(a) === 12 && drain(once(store, 'k', make)) === 12 && seen.length === 6, 'the first one goes on and finds it done');
}
// ── the walk ───────────────────────────────────────────────────────────────────────────────────────────────────────────
{
  const box = (x0, x1, y0, y1, z0, z1) => { const pos = []; for (const y of [y0, y1]) for (const [x, z] of [[x0, z0], [x1, z0], [x1, z1], [x0, z1]]) pos.push(x, y, z); return { pos: Float32Array.from(pos), idx: Uint32Array.from([0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6, 0, 4, 5, 0, 5, 1, 1, 5, 6, 1, 6, 2, 2, 6, 7, 2, 7, 3, 3, 7, 4, 3, 4, 0]) }; };
  const parts = []; const levels = [];
  for (let f = 0; f < 3; f++) {
    const y = f * 10; const lvl = `FLOOR_${f + 1}`; levels.push({ level: lvl, base: y });
    const wall = (x0, x1, z0, z1) => parts.push({ style: 'wall', legendKind: 'wall', lvl, box: { min: { x: x0, y, z: z0 }, max: { x: x1, y: y + 10, z: z1 } }, extras: {}, ...box(x0, x1, y, y + 10, z0, z1), from: 0, to: 12 });
    wall(0, 120, 0, 0.5); wall(0, 120, 90, 90.5); wall(0, 0.5, 0, 90); wall(119.5, 120, 0, 90);
    for (let x = 12; x < 118; x += 12) for (let z = 0; z < 85; z += 15) wall(x, x + 0.4, z, z + 11);
  }
  const cut = (outer) => { const o = []; for (let i = 1; i + 1 < outer.length / 2; i++) o.push([0, i, i + 1]); return o; };
  const make = () => W.makeWorld(parts, levels); const one = make(); const two = make();
  const f1 = W.floorAt(one, 1); const it = W.floorSteps(two, 1); for (let i = 0; i < 25; i++) it.next(); const f2 = W.floorAt(two, 1);
  ok(Buffer.from(f1.free).equals(Buffer.from(f2.free)) && f1.main === f2.main && Buffer.from(f1.far.buffer).equals(Buffer.from(f2.far.buffer)), 'a floor finished in one go after a quarter of it was done in pieces is the same floor');
  const s1 = W.startOn(one, 1); const s2 = W.startOn(two, 1); ok(s1 && s1.x === s2.x && s1.z === s2.z && s1.yaw === s2.yaw, 'and a walk begins at the same spot');
  // timed on this very computer against the whole, so a slow one says the same as a fast one
  const parted = []; const w3 = make(); const work = (function* all() { yield* W.startSteps(w3, 0); yield* H.readySteps(w3, 0, cut); })();
  for (;;) { const t = performance.now(); const r = work.next(); parted.push(performance.now() - t); if (r.done) break; }
  const whole = parted.reduce((a, b) => a + b, 0); const most = Math.max(...parted);
  ok(parted.length > 60 && most < whole * 0.4, `the first floor is worked out in ${parted.length} pieces, the longest ${most.toFixed(0)} of ${whole.toFixed(0)} ms`);
  let n = 0; for (const it2 = H.readySteps(w3, 1, cut, (i) => i === 0); !it2.next().done;) n++;
  ok(n > 30 && !w3.jobs.has('light 2'), 'the next floor too, and no light is worked out that is there already');
}
{
  const read = (p) => fs.readFileSync(path.join(__dirname, '..', p), 'utf8');
  const web = read('components/ModelViewerWalk.web.jsx'); const scene = read('components/modelViewerWalkScene.js');
  ok(/inSlices\(walkSteps\(/.test(web) && /stop\(\); if \(end\) end\(\)/.test(web) && !/makeWorld\(/.test(web), 'the screen goes into the walk in turns, and stops when it is left');
  ok(/inSlices\(readySteps\(/.test(scene) && /rest\(\);/.test(scene), 'and the floors near by are made in turns');
  ok(/if \(!into\) return \{ \.\.\.wares/.test(read('components/modelViewerScene.js')), 'the building keeps its picture until the walk is ready');
  ok(typeof G.distanceSteps === 'function', 'the distances are worked out in rows');
}
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
