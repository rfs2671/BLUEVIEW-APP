/**
 * WALKS EVERY STAIR OF A BUILDING, UP AND DOWN, WITH THE REAL WALK CODE. Not a test: the tests of the walk use it on invented buildings, and a person
 * can run it on a building's own file:
 *
 *   node src/utils/walkRun.cjs <file.glb> ...        one line for every stair
 *
 * On the way it looks, picture by picture, for what must never be: a jump (a gap in the floor), a fall (down while going up), a wall through the body.
 */
const { loadEsm } = require('./esmHarness.cjs');
const DT = 1 / 60;

function runner() {
  const G = loadEsm('src/components/modelViewerWalkGrid.js'); const W = loadEsm('src/components/modelViewerWalkWorld.js'); const K = loadEsm('src/components/modelViewerWalker.js');
  const none = { x: 0, z: 0 };
  /** How near the nearest wall of a floor is to a spot, in feet (columns, stairs and the floor's own edge do not count). */
  const toWall = (f, x, z) => { let d = 9; for (let k = 0; k < f.tris.length; k += 6) if (f.kind[k / 6] === 0 && Math.abs(f.tris[k] - x) < 40) d = Math.min(d, Math.sqrt(G.toTriangle(x, z, f.tris, k, none))); return d; };

  /** One stair, one way: `hand` true walks it with the arrow keys held, else with the button. */
  function climb(w, s, up, hand = false) {
    const me = K.makeWalker(w); const from = up ? s.lo : s.hi; const to = up ? s.hi : s.lo;
    const m = W.floorAt(w, from).mouths.find((q) => q.stair === s && q.end === (up ? 0 : 1));
    const out = { arrived: false, jump: 0, fall: 0, wall: 9, wallAt: null, glide: false, seconds: 0 };
    const line = K.lineOf(w, s); const p = {};
    if (!me.start(from)) return out;
    // on foot from where a walk of this floor begins, to the stair and up it
    if (hand) { me.x = m.gate.x; me.z = m.gate.z; me.yaw = K.yawOf(m.x + m.ix - me.x, m.z + m.iz - me.z); } else me.climb(s, up);
    let x = me.x; let z = me.z; let y = me.y; let along = up ? 0 : line.s[line.s.length - 1]; const ask = { fwd: hand ? 1 : 0, side: 0, turn: 0 };
    for (let t = 0; t < 240; t += DT) {
      if (hand && me.mode === 'stair') {      // looks where the stair goes, as a person does
        let best = Infinity; for (let i = 0; i < line.s.length; i += 1) { const d = Math.hypot(line.x[i] - me.x, line.z[i] - me.z) + Math.abs(line.y[i] - me.y); if (d < best) { best = d; along = line.s[i]; } }
        W.onWay(line, along, p); me.yaw = up ? K.yawOf(p.tx, p.tz) : K.yawOf(-p.tx, -p.tz);
      }
      me.step(DT, ask);
      if (me.mode === 'glide') out.glide = true;
      else {
        out.jump = Math.max(out.jump, Math.hypot(me.x - x, me.z - z), Math.abs(me.y - y));
        out.fall = Math.max(out.fall, up ? y - me.y : me.y - y);
        if (me.mode === 'stair') for (const i of [s.lo, s.hi]) {
          // the walls of the floor above are over the head yet, or those of the floor below end under the feet
          if (i === s.hi ? me.y + 5.5 < s.y1 : me.y > s.y1 - 1) continue;
          const d = toWall(W.floorAt(w, i), me.x, me.z); if (d < out.wall) { out.wall = d; out.wallAt = [w.storeys[i].level, me.x, me.y, me.z]; }
        }
      }
      x = me.x; z = me.z; y = me.y; out.seconds = t;
      if (me.i === to && me.mode === 'floor' && Math.abs(me.y - w.storeys[to].base) < 1e-6) { out.arrived = W.clear(w, W.floorAt(w, to), me.x, me.z); if (hand || !me.busy()) break; } else if (!hand && !me.busy()) break;
    }
    return out;
  }
  /** From the lowest floor to the highest and back with one walker that is never put anywhere: [the floors it was on], by the stairs with steps. */
  function whole(w) {
    const me = K.makeWalker(w); const been = [];
    if (!me.start(0)) return been;
    been.push(0);
    for (const up of [true, false]) for (let n = 0; n < w.storeys.length; n++) {
      const g = W.floorAt(w, me.i).mouths.filter((m) => m.end === (up ? 0 : 1)).sort((a, b) => Math.hypot(a.x - me.x, a.z - me.z) - Math.hypot(b.x - me.x, b.z - me.z))[0];
      if (!g || !me.climb(g.stair, up)) break;
      for (let t = 0; t < 240 && me.busy(); t += DT) me.step(DT, { fwd: 0, side: 0, turn: 0 });
      been.push(me.i);
    }
    return been;
  }
  return { G, W, K, climb, whole, toWall };
}
module.exports = { runner };

if (require.main === module) {
  const fs = require('fs');
  const F = loadEsm('src/components/modelViewerFile.js'); const { partStyle } = loadEsm('src/components/modelViewerLook.js'); const R = runner();
  for (const file of process.argv.slice(2)) {
    const b = fs.readFileSync(file); const { parts } = F.readModelFile(b.buffer.slice(b.byteOffset, b.byteOffset + b.length));
    const base = new Map(); const list = [];
    for (const p of parts) {
      const box = F.boundsOf(p.pos); const s = partStyle(p.extras, p.matName); const lvl = p.extras.level == null ? null : String(p.extras.level);
      list.push({ style: s.style, legendKind: s.legendKind, lvl, box, extras: p.extras, pos: p.pos, idx: p.idx, from: 0, to: p.idx.length / 3 });
      if (lvl && (s.style === 'wall' || s.style === 'stair')) base.set(lvl, Math.min(base.has(lvl) ? base.get(lvl) : Infinity, box.min.y));
    }
    const w = R.W.makeWorld(list, [...base].map(([level, y]) => ({ level, base: y })).sort((p, q) => p.base - q.base));
    console.log(`${file}\n  ${w.storeys.length} floors, ${w.stairs.length} stairs with steps, ${w.places.length} by name only; floors walked in one go: ${R.whole(w).map((i) => w.storeys[i].level).join(' ')}`);
    for (const s of w.stairs) {
      const e = s.ends; const say = (o) => `${o.arrived ? 'arrives' : 'DOES NOT ARRIVE'}${o.glide ? ' (part of the way through a wall)' : ''}, longest step ${o.jump.toFixed(2)} ft, falls ${o.fall.toFixed(2)}, nearest wall ${o.wall.toFixed(2)} ft${o.wall < 0.5 ? ` at ${o.wallAt.map((v) => (v.toFixed ? v.toFixed(1) : v)).join(' ')}` : ''}`;
      console.log(`  stair ${s.no} ${w.storeys[s.lo].level} to ${w.storeys[s.hi].level}: up from (${e[0].x.toFixed(1)}, ${e[0].z.toFixed(1)}) to (${e[1].x.toFixed(1)}, ${e[1].z.toFixed(1)}), ${s.read ? 'way read from the plan' : 'way up not read'}`);
      for (const [word, up, hand] of [['up', true, false], ['down', false, false], ['up by hand', true, true], ['down by hand', false, true]]) console.log(`     ${word}: ${say(R.climb(w, s, up, hand))}`);
    }
  }
}
