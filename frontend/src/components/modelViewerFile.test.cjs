// Run: node src/components/modelViewerFile.test.cjs [more .glb files]
// The viewer's own file reader gives exactly what the general loader gives, or nothing at all; and the plan drawing under a floor
// is only ever the one the server named for that floor.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const F = loadEsm('src/components/modelViewerFile.js');
const P = loadEsm('src/components/modelViewerPlans.js');
const M = loadEsm('src/components/modelViewerMotion.js');
const ROOT = path.join(__dirname, '..', '..');
const VIEWER = fs.readFileSync(path.join(ROOT, 'src/components/ModelViewer.web.jsx'), 'utf8');
const SCENE = fs.readFileSync(path.join(ROOT, 'src/components/modelViewerScene.js'), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const bytes = (f) => { const b = fs.readFileSync(f); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };

/** A small file written by hand: one floor group, two parts. `change` edits the words before they are packed. */
function tiny(change) {
  const pos = new Float32Array([0, 0, 0, 1, 0, 0, 0, 2, 0, 5, 1, 5, 6, 1, 5, 5, 3, 5]);
  const nrm = new Float32Array(18).fill(0).map((_, i) => (i % 3 === 2 ? 1 : 0));
  const idx = new Uint32Array([0, 1, 2, 0, 1, 2]);
  const js = {
    asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0] }],
    nodes: [{ name: 'floor', extras: { level: 'FLOOR_1' }, children: [1, 2] }, { mesh: 0, extras: { kind: 'wall', level: 'FLOOR_1', id: 'a' } }, { mesh: 1 }],
    materials: [{ name: 'wall', pbrMetallicRoughness: { baseColorFactor: [0.5, 0.25, 0.1, 1] } }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, NORMAL: 2 }, indices: 4, material: 0 }] }, { primitives: [{ attributes: { POSITION: 1, NORMAL: 3 }, indices: 5 }] }],
    accessors: [
      { bufferView: 0, byteOffset: 0, componentType: 5126, count: 3, type: 'VEC3' }, { bufferView: 0, byteOffset: 36, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 0, byteOffset: 72, componentType: 5126, count: 3, type: 'VEC3' }, { bufferView: 0, byteOffset: 108, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 1, byteOffset: 0, componentType: 5125, count: 3, type: 'SCALAR' }, { bufferView: 1, byteOffset: 12, componentType: 5125, count: 3, type: 'SCALAR' }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 144 }, { buffer: 0, byteOffset: 144, byteLength: 24 }], buffers: [{ byteLength: 168 }],
  };
  if (change) change(js);
  let t = JSON.stringify(js); while (t.length % 4) t += ' ';
  const out = Buffer.alloc(12 + 8 + t.length + 8 + 168);
  out.writeUInt32LE(0x46546C67, 0); out.writeUInt32LE(2, 4); out.writeUInt32LE(out.length, 8);
  out.writeUInt32LE(t.length, 12); out.writeUInt32LE(0x4E4F534A, 16); out.write(t, 20);
  const b = 20 + t.length;
  out.writeUInt32LE(168, b); out.writeUInt32LE(0x004E4942, b + 4);
  Buffer.from(pos.buffer).copy(out, b + 8); Buffer.from(nrm.buffer).copy(out, b + 80); Buffer.from(idx.buffer).copy(out, b + 152);
  return out.buffer.slice(out.byteOffset, out.byteOffset + out.length);
}

const t = F.readModelFile(tiny());
ok(t && t.parts.length === 2 && t.parts[0].extras.id === 'a' && t.parts[0].matName === 'wall' && t.parts[0].color[1] === 0.25, 'a plain file is read: parts, what they are, their paint');
ok(t.parts[1].extras.level === 'FLOOR_1' && t.parts[1].color === null, 'a part that says nothing takes its floor from the group it is in');
const b1 = F.boundsOf(t.parts[1].pos);
ok(b1.min.x === 5 && b1.max.x === 6 && b1.min.y === 1 && b1.max.y === 3 && b1.min.z === 5, 'the box round a part');
// A SHAPE THAT REPEATS IS IN THE FILE ONCE, and each part says where it stands and how big it is.
const placed = (j) => {
  j.nodes[0].translation = [0, 10, 0]; j.nodes[0].children = [1, 2, 3];
  j.nodes[1].translation = [3, 0, -4]; j.nodes[1].scale = [2, 5, 1];
  j.nodes[3] = { mesh: 0, translation: [100, 0, 0], scale: [4, 1, 2], extras: { kind: 'wall', level: 'FLOOR_1', id: 'c' } };
  j.meshes[1].primitives[0].attributes = { ...j.meshes[0].primitives[0].attributes };      // another part over the very same numbers
};
{
  const m = F.readModelFile(tiny(placed));
  const box = (i) => { const b = F.boundsOf(m.parts[i].pos); return [b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z].join(); };
  ok(m && m.parts.length === 3, 'a file whose parts share a shape is read');
  if (m) {
    ok(box(0) === '3,10,-4,5,20,-4' && box(2) === '100,10,0,104,12,0' && box(1) === '0,10,0,1,12,0', `each part stands in its own place, at its own size: ${[0, 1, 2].map(box).join(' | ')}`);
    ok(m.parts[0].pos !== m.parts[2].pos && m.parts[0].nrm[2] === 1, 'no part moves another');
  }
}
const odd = {
  'a turned part': (j) => { j.nodes[1].rotation = [0, 1, 0, 0]; }, 'a part turned inside out': (j) => { j.nodes[1].scale = [-1, 1, 1]; }, 'a part of no size': (j) => { j.nodes[1].scale = [1, 0, 1]; },
  'a place that is no number': (j) => { j.nodes[1].translation = [1, null, 0]; }, 'a place written the other way': (j) => { j.nodes[1].matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 5, 0, 0, 1]; }, 'a turned group': (j) => { j.nodes[0].rotation = [0, 1, 0, 0]; },
  'squeezed shapes': (j) => { j.extensionsRequired = ['KHR_draco_mesh_compression']; }, 'a part in two pieces': (j) => { j.meshes[0].primitives.push(j.meshes[0].primitives[0]); },
  'no facing directions': (j) => { delete j.meshes[0].primitives[0].attributes.NORMAL; }, 'numbers in another file': (j) => { j.buffers[0].uri = 'x.bin'; },
  'numbers past the end': (j) => { j.accessors[1].count = 9999; }, 'interleaved numbers': (j) => { j.bufferViews[0].byteStride = 24; }, 'lines, not faces': (j) => { j.meshes[0].primitives[0].mode = 1; },
};
for (const [what, change] of Object.entries(odd)) ok(F.readModelFile(tiny(change)) === null, `not ours to read (${what}): nothing, never half a building`);
ok(F.readModelFile(new ArrayBuffer(0)) === null && F.readModelFile(new TextEncoder().encode('{"detail":"not found, sorry about that"}').buffer) === null, 'an empty or a wrong file is nothing');
ok(/read = readModelFile\(bytes\);[\s\S]{0,80}if \(!read\) \{[\s\S]{0,60}readWithLoader\(lib/.test(VIEWER), 'whatever it cannot read goes to the general loader');

// the floor plans
const box = { x0: 0, z0: -10, x1: 20, z1: 0 };
const rows = [{ level: 'F1', url: '/1', sheet: 'A-1', box_ft: box }, { level: 'F5', url: '/5', sheet: 'A-5', box_ft: box }, { level: 'F6', url: '/5', sheet: 'A-5', box_ft: box },
  { level: 'F2', url: '/2' }, { level: 'F3', url: '/3', box_ft: { x0: 0, z0: 0, x1: NaN, z1: 5 } }, { url: '/9', box_ft: box }, null];
const plans = P.planOrder(rows);
ok(plans.map((p) => p.level).join() === 'F1,F5,F6', 'a floor plan without a floor, an address or a whole place is not used');
ok(P.planOf(plans, 'F2') === null && P.planOf(plans, 'F6').url === '/5' && P.planOf(null, 'F1') === null, 'a floor shows its own drawing or none, never a neighbour\'s');
ok(P.fetchOrder(plans, ['F1', 'F2', 'F3', 'F4', 'F5', 'F6'], 'F5').join() === '/5,/1' && P.fetchOrder(plans, ['F1', 'F2', 'F5', 'F6'], 'F1').join() === '/1,/5', 'the floor on show is fetched first, a shared drawing once');
ok(P.fetchOrder([], ['F1'], 'F1').length === 0 && P.planOrder(undefined).length === 0, 'no drawings, nothing fetched');
ok(/drawing A-1\b/.test(P.planLine(plans, 'F1')) && /do not read sizes/.test(P.planLine(plans, 'F1')), 'under the picture: whose drawing it is, and that sizes are not read from it');
ok(/did not download/.test(P.planLine(plans, 'F1', ['/1'])) && !/Under the model/.test(P.planLine(plans, 'F1', ['/1'])), 'a drawing that did not come down is said so, not called one that does not fit');
ok(/could not line/.test(P.planLine(plans, 'F2')) && P.planLine([], 'F2') === '' && P.planLine(plans, null) === '', 'a floor with no drawing under it says so');
ok(/planAt\[i\]\.url !== url \|\| !studio\.boards\[i\]\) continue;\s*\n\s*studio\.setPlan\(i, tex, planAt\[i\]\.box\)/.test(SCENE), 'the viewer prints a drawing only on its own floor, in the place the server gave');
ok(SCENE.indexOf('begun = true; queue.go(); }, 0)') > SCENE.indexOf('const firstFrame = performance.now()') && SCENE.indexOf('const firstFrame = performance.now()') > SCENE.indexOf("setView(first, { instant: true"), 'the building is on screen before any other drawing is asked for');
ok(/pt\.high = pt\.slot < NF/.test(SCENE) && /pickPart\(o1, ray\.d, may\(i\), \(pt\) => endOf\(pt, i\)\)/.test(SCENE) && /const endOf = \(pt, i\) => \{[^\n]*to\.cut \? Infinity : baseY\[i\] \+ to\.low/.test(SCENE), 'with the walls cut low, the piece over a door cannot be tapped (pickPart is told where the cut is)');

const L = loadEsm('src/components/modelViewerLook.js');
// WHAT IS ON SHOW FITS THE FREE PART OF THE PICTURE, whatever its shape, whichever way it is looked at, whatever stands on the picture.
{
  const seenAt = (corners, r, dir, w, h, vfov) => {        // where each corner lands, in dots from the picture's top left
    const n = Math.hypot(dir.x, dir.z); const rt = { x: dir.z / n, z: -dir.x / n }; const up = M.screenUp(dir); const f = h / 2 / Math.tan(vfov / 2);
    return corners.map((p) => {
      const q = { x: p.x - r.x, y: p.y - r.y, z: p.z - r.z }; const deep = r.dist - (q.x * dir.x + q.y * dir.y + q.z * dir.z);
      return { x: w / 2 + (f * (q.x * rt.x + q.z * rt.z)) / deep, y: h / 2 - (f * (q.x * up.x + q.y * up.y + q.z * up.z)) / deep, deep };
    });
  };
  const vfov = (40 * Math.PI) / 180; let bad = ''; let n = 0; let loose = 0; let off = 0;
  for (const [sx, sy, sz] of [[40, 5, 40], [400, 5, 20], [20, 30, 400], [300, 60, 12], [12, 200, 12], [140, 90, 60], [1, 1, 1]]) {
    const corners = L.boxCorners({ min: { x: -sx / 2 + 7, y: 0, z: -sz / 2 - 3 }, max: { x: sx / 2 + 7, y: sy, z: sz / 2 - 3 } });
    for (const [w, h] of [[390, 420], [300, 320], [750, 330], [1100, 560], [1900, 700]]) for (const free of [{}, { top: 62, bottom: 46, right: 84 }, { top: 54, bottom: 12, right: 150 }]) {
      for (let az = -3; az < 3.2; az += 0.4) for (const view of [{ floor: 'a' }, { floor: 'a', above: true }, { floor: null, split: true }]) for (const tall of [true, false]) {
        const dir = M.viewDirection(view, az, view.floor == null, tall);
        const f = { top: 0, bottom: 0, right: 0, ...free };
        const r = L.fitFrame(corners, dir, vfov, w, h, f, 0.94);
        const at = seenAt(corners, r, dir, w, h, vfov); n += 1;
        const l = Math.min(...at.map((q) => q.x)); const rr = Math.max(...at.map((q) => q.x)); const t = Math.min(...at.map((q) => q.y)); const b = Math.max(...at.map((q) => q.y));
        if (!at.every((q) => q.deep > 0) || l < -0.01 || rr > w - f.right + 0.01 || t < f.top - 0.01 || b > h - f.bottom + 0.01) bad = bad || `${sx}x${sy}x${sz} on ${w}x${h}, turned ${az.toFixed(1)}: ${[l, rr, t, b].map(Math.round)}`;
        const full = Math.max((rr - l) / ((w - f.right) * 0.94), (b - t) / ((h - f.top - f.bottom) * 0.94)); if (full < 0.999) loose += 1;
        off = Math.max(off, Math.abs(l + rr - (w - f.right)) / w, Math.abs(t + b - f.top - (h - f.bottom)) / h);
      }
    }
  }
  ok(!bad, `every corner is on the picture and clear of what stands on it, ${n} cases (${bad || 'none cut off'})`);
  ok(!loose && off < 0.01, `and it is as big as it can be, in the middle of the free part (${loose} too small, ${(off * 100).toFixed(1)}% off)`);
  const tiny = L.fitFrame(L.boxCorners({ min: { x: 0, y: 0, z: 0 }, max: { x: 9, y: 9, z: 9 } }), M.viewDirection({ floor: 'a' }, 0, false), vfov, 200, 100, { top: 62, bottom: 46, right: 190 }, 0.94);
  ok(tiny.dist > 0 && Number.isFinite(tiny.x + tiny.y + tiny.z + tiny.dist), 'a picture too small for its buttons still shows something');
  ok(/fitFrame\(shown\.corners/.test(SCENE), 'the viewer frames with it');
}

(async () => {
  // THE CONTROL: the same file through the general loader gives the same parts in the same order with the same numbers.
  const THREE = await import('three');
  const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js');
  const files = [path.join(ROOT, 'scripts/fixtures/plan_tools_model.glb'), path.join(ROOT, 'scripts/fixtures/plan_tools_model_v3.glb'), ...process.argv.slice(2)];
  // a file with places and sizes, read all three ways: ours, the viewer's own way through the general loader, and the loader's own numbers
  const near = (a, b) => a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) < 1e-5 * Math.max(1, Math.abs(v)));
  const general = await F.readWithLoader({ GLTFLoader }, tiny(placed));
  const own = F.readModelFile(tiny(placed)) || { parts: [] };
  ok(general.parts.length === 3 && own.parts.length === 3 && general.parts.every((p, i) => near([...p.pos], [...own.parts[i].pos]) && near([...p.nrm], [...own.parts[i].nrm]) && p.extras.id === own.parts[i].extras.id && p.extras.level === 'FLOOR_1'),
    'the general loader, when it is used, puts parts that share a shape in the same places');
  for (const f of files) {
    const mine = F.readModelFile(bytes(f));
    if (f.endsWith('plan_tools_model.glb')) { ok(mine === null, 'plan_tools_model.glb: an old file with no facing directions is left to the general loader'); continue; }
    const g = await new Promise((res, rej) => new GLTFLoader().parse(bytes(f), '', res, rej));
    const theirs = [];
    g.scene.updateMatrixWorld(true);
    g.scene.traverse((o) => { if (o.isMesh) theirs.push(o); });
    const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
    let bad = mine && mine.parts.length === theirs.length ? 0 : 1;
    if (!bad) mine.parts.forEach((p, i) => {
      const o = theirs[i];
      const c = o.material.color;
      const own = o.userData && ['level', 'class', 'kind', 'sheet', 'id'].some((k) => o.userData[k] != null);
      const g1 = o.geometry.clone().applyMatrix4(o.matrixWorld);
      const alike = o.matrixWorld.equals(new THREE.Matrix4()) ? same : (a, b) => near([...a], [...b]);
      if (!alike(p.pos, g1.attributes.position.array) || !alike(p.nrm, g1.attributes.normal.array) || !same(p.idx, o.geometry.index.array) || p.matName !== o.material.name
        || (p.color && (Math.abs(p.color[0] - c.r) + Math.abs(p.color[1] - c.g) + Math.abs(p.color[2] - c.b) > 1e-6))
        || (own && Object.keys(p.extras).some((k) => JSON.stringify(p.extras[k]) !== JSON.stringify(o.userData[k])))) bad++;
    });
    ok(!bad, `${path.basename(f)}: ${theirs.length} parts, the same as the general loader's, point for point`);
  }
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
