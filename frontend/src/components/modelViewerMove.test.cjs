// Run: node src/components/modelViewerMove.test.cjs
// Moving the zoomed picture, as pure parts: what is under the fingers stays under them, and the floor can never be lost.
const { loadEsm } = require('../utils/esmHarness.cjs');
const V = loadEsm('src/components/modelViewerMove.js');

let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const near = (a, b, e = 1e-6) => Math.abs(a - b) <= e;
const unit = (x, y, z) => { const n = Math.hypot(x, y, z); return { x: x / n, y: y / n, z: z / n }; };
const at = (p, d, s) => ({ x: p.x + d.x * s, y: p.y + d.y * s, z: p.z + d.z * s });
const UP = { x: 0, y: 1, z: 0 };

// how far it may go
const half = { x: 60, y: 5, z: 40 };
ok(V.keepInside({ x: 50, y: 9, z: -50 }, half, 1).x === 0 && V.keepInside({ x: 50, y: 0, z: -50 }, half, 1.4).z === 0, 'with the whole floor in the picture there is nowhere to go');
const q = V.keepInside({ x: 500, y: 9, z: -500 }, half, 0.4);
ok(q.x > 60 * 0.6 && q.x <= 60 && q.z < -40 * 0.6 && q.z >= -40 && q.y === 0, 'zoomed in, any corner can be brought to the middle, and no further than the floor\'s edge');
ok(V.keepInside({ x: 10, y: 0, z: -7 }, half, 0.4).x === 10, 'inside that room it goes exactly where the hand puts it');
ok(V.keepInside({ x: 0, y: 99, z: 0 }, { x: 60, y: 50, z: 40 }, 0.2, true).y === 50, 'the pulled-apart stack can also be moved up and down');
let mono = true; for (let k = 1; k > 0.15; k -= 0.01) if (V.keepInside({ x: 99, y: 0, z: 0 }, half, k).x > V.keepInside({ x: 99, y: 0, z: 0 }, half, k - 0.01).x) mono = false;
ok(mono, 'the nearer, the further it may go');

// what is under the hand stays under it: from a slant and from above, on the floor and on a stack
let bad = '';
for (const d of [unit(0.2, 1, 0.8), unit(-0.6, 1, 0.3), unit(0, 1, 0.025), unit(0.5, 0.4, 0.9)]) for (const n of [UP, d]) {
  const t0 = { x: 68, y: 3, z: -51 }; const D0 = 230; const eye0 = at(t0, d, D0);
  const g = { x: 30, y: 0, z: -90 };
  for (const [D, shift] of [[230, 0], [120, 0], [60, 0.05], [230, -0.08]]) {
    // the way from the eye to the pinched place, then the fingers moved a little
    const r0 = unit(g.x - eye0.x, g.y - eye0.y, g.z - eye0.z);
    const r1 = unit(r0.x + shift, r0.y, r0.z - shift / 2);
    const t1 = V.holdUnder(g, t0, d, D, r1, n);
    if (!t1) { bad = bad || 'no answer'; continue; }
    const eye1 = at(t1, d, D);
    const s = Math.hypot(g.x - eye1.x, g.y - eye1.y, g.z - eye1.z);
    const seen = at(eye1, r1, s);
    if (!near(seen.x, g.x, 1e-6) || !near(seen.y, g.y, 1e-6) || !near(seen.z, g.z, 1e-6)) bad = bad || `the place slipped away from the fingers (${JSON.stringify(seen)})`;
    if (!near((t1.x - t0.x) * n.x + (t1.y - t0.y) * n.y + (t1.z - t0.z) * n.z, 0, 1e-6)) bad = bad || 'the picture left its own plane';
  }
}
ok(!bad, `the place under the fingers stays there while they close, open and move (${bad || '32 ways'})`);
ok(V.holdUnder({ x: 0, y: 0, z: 0 }, { x: 0, y: 0, z: 0 }, UP, 10, { x: 1, y: 0, z: 0 }, UP) === null, 'a finger on the far distance holds nothing');

// the wheel
ok(V.wheelStep(100) > 1.15 && V.wheelStep(100) < 1.4 && near(V.wheelStep(100) * V.wheelStep(-100), 1) && V.wheelStep(3) < 1.04 && V.wheelStep(3) > 1 && V.wheelStep(5000) === V.wheelStep(100), 'one notch is a step, a trackpad is smooth, back undoes forth');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
