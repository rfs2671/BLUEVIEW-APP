// Run: node src/components/modelViewerMemory.test.cjs
// A phone has far less memory than an office computer: what the 3D building holds while it opens, and what the screen does when the phone takes the picture back.
const fs = require('fs'); const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');

let pass = 0; let fail = 0;
function ok(cond, label) { let yes = false; try { yes = typeof cond === 'function' ? cond() : cond; } catch (e) { label += ` (${e.message})`; } if (yes) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const load = (f, o) => { try { return loadEsm(f, o); } catch (e) { return {}; } };
const src = (f) => fs.readFileSync(path.join(__dirname, f), 'utf8');

(async () => {
  // ── one unpacked drawing at a time ──────────────────────────────────────────
  const { planPicture } = load('src/components/modelViewerPicture.js');
  let open = 0; let most = 0; let canvasDots = 0;
  // a white sheet with a black frame from dot 40 to 160 of 200
  const decode = async () => { open += 1; most = Math.max(most, open); let shut = false; return { width: 200, height: 200, close() { if (!shut) { shut = true; open -= 1; } } }; };
  const canvas = () => {
    const c = { width: 0, height: 0, getContext: () => ({ drawImage() { canvasDots = c.width * c.height; }, getImageData(_x, _y, w, h) {
      const data = new Uint8ClampedArray(w * h * 4).fill(255);
      for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) if (x >= 40 && x < 160 && y >= 40 && y < 160 && (x < 44 || x >= 156 || y < 44 || y >= 156)) data[(y * w + x) * 4] = 0;
      return { data };
    } }) };
    canvas.last = c; return c;
  };
  const breath = async () => {};
  const plan = { searched: true, box: { x0: 0, z0: 0, x1: 200, z1: 200 }, known: { x0: 45, z0: 45, x1: 155, z1: 155 } };
  const got = planPicture ? await planPicture({}, plan, { breath, decode, canvas }) : null;
  ok(() => most === 1 && open === 1, 'a plan drawing is unpacked once: no second copy of it is made to trim it');
  ok(() => got.px[0] > 20 && got.px[0] <= 40 && got.px[2] >= 160 && got.px[2] < 180 && Math.abs(got.box.x0 - got.px[0]) < 1.01, 'the piece that is shown is named, with the ground it covers');
  ok(() => canvasDots === 40000 && canvas.last.width === 0, 'the small copy its size is read from goes back at once');
  const whole = planPicture ? await planPicture({}, null, { breath, decode, canvas }) : null;
  ok(() => whole.px === null && whole.box === null && whole.bmp, 'a drawing that needs no trimming is shown whole');
  if (whole) whole.bmp.close(); if (got) got.bmp.close();
  let threw = false; if (planPicture) try { await planPicture({}, plan, { breath, decode, canvas: () => { throw new Error('no room'); } }); } catch (_e) { threw = true; }
  ok(() => threw && open === 0, 'and one that cannot be read is let go of');

  ok(/leave: \(\) => \{ clear\(\); studio\.dropShadow\(\);/.test(src('modelViewerScene.js')), 'the rehearsal gives its shadow picture back before the building makes its own: never two of them on the card');

  // ── a thin line's directions: the same numbers, without a heap of small things ─────────
  const M = load('src/components/modelViewerMerge.js');
  const slow = (pos, nrm) => {
    const at = new Map(); const n = pos.length / 3; const of = [];
    for (let i = 0; i < n; i++) { const key = [0, 1, 2].map((k) => Math.round(pos[i * 3 + k] * 500) + 0).join(); if (!at.has(key)) at.set(key, [0, 0, 0]); const s = at.get(key); for (let k = 0; k < 3; k++) s[k] += nrm[i * 3 + k]; of.push(s); }
    return Float32Array.from(of.flatMap((s, i) => { const l = Math.hypot(...s); return s.map((v, k) => (l > 1e-6 ? v / l : nrm[i * 3 + k])); }));
  };
  let seed = 7; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  let same = true;
  for (let r = 0; r < 60; r++) {
    const n = 1 + Math.floor(rnd() * 900); const pos = new Float32Array(n * 3); const nrm = new Float32Array(n * 3);
    for (let i = 0; i < n * 3; i++) { pos[i] = Math.round((rnd() - 0.5) * 12) * (r % 2 ? 0.5 : 0.0021); nrm[i] = Math.round((rnd() - 0.5) * 2); }
    const a = M.roundLine(pos, nrm); const b = slow(pos, nrm); if (a.length !== b.length || a.some((v, i) => v !== b[i])) same = false;
  }
  ok(same, 'the points of one place get one direction, whatever the shape: the same numbers as when it was worked out the plain way');
  ok(!/new Map|\$\{/.test(M.roundLine.toString()), 'and no word is written for each point of a pipe to find the others (35 MB of them for one building)');

  // ── the phone takes the picture back ────────────────────────────────────────────
  const W = load('src/components/modelViewerWarm.web.js', { stubs: { '../utils/api': { planToolsAPI: {} }, './modelViewerThree': { THREE: {} }, './modelViewerStage': { makeStage: () => null } } });
  const told = []; const stage = (name, gone) => ({ name, lost: () => gone, drop() { told.push(name); } });
  ok(() => W.liveStage(stage('a', false), () => stage('b', false)).name === 'a' && !told.length, 'a good drawing surface is used as it is');
  ok(() => W.liveStage(stage('a', true), () => stage('b', false)).name === 'b' && told.join() === 'a', 'one that was taken back while the building came down is never drawn on: another one is made');
  told.length = 0; let said = false; try { W.liveStage(stage('a', true), () => stage('b', true)); } catch (_e) { said = true; }
  ok(said && told.join() === 'a,b', 'and when that is not to be had either, it is an error the screen can say, and nothing is held');
  const view = src('ModelViewer.web.jsx');
  ok(/stage = liveStage\(stage,[^\n]*\n(?:[^\n]*\n){0,3}?\s*const free = stage\.hand\(\)/.test(view), 'the surface is looked at in the very moment the building takes it over');
  ok(!/canRetry/.test(view), 'whatever went wrong, there is a button to try again');
  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
