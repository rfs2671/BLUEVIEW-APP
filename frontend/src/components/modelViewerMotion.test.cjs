// Run: node src/components/modelViewerMotion.test.cjs
// The viewer's motion, as pure parts: easing, the state machine, explode offsets, the intro timing.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const A = loadEsm('src/components/modelViewerMotion.js');
const W = loadEsm('src/components/modelViewerWords.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// easing: no jumps, both ends exact, monotone
ok(A.easeInOut(0) === 0 && A.easeInOut(1) === 1 && A.easeInOut(-5) === 0 && A.easeInOut(9) === 1, 'easing: ends are exact and it clamps');
let mono = true; let prev = -1;
for (let i = 0; i <= 100; i++) { const v = A.easeInOut(i / 100); if (v < prev) mono = false; prev = v; }
ok(mono && Math.abs(A.easeInOut(0.5) - 0.5) < 1e-9, 'easing: always moving forward, halfway at half time');
ok(A.progressOf(100, 0, 800) > 0 && A.progressOf(0, 300, 800) === 0 && A.progressOf(2000, 300, 800) === 1 && A.progressOf(5, 0, 0) === 1, 'progress: waits for its delay, finishes, and a zero-length move is done at once');
ok(A.MOVE_MS >= 300 && A.MOVE_MS <= 500, `floor and camera moves take ${A.MOVE_MS} ms (between 300 and 500: nobody waits for a button)`);

// explode offsets
const off = A.explodeOffsets([10, 10, 10, 10, 10, 3]);
ok(off.length === 6 && off[0] === 0 && off.every((v, i) => i === 0 || v > off[i - 1]), 'explode: bottom floor stays, every floor above is higher than the one below');
ok(Math.abs(off[1] - 13) < 1e-9 && Math.abs(off[5] - 65) < 1e-9, 'explode: one gap of 1.3 times a typical floor for each floor up');
ok(A.explodeOffsets([1, 1]).join() === '0,4' && A.explodeOffsets([]).length === 0 && A.explodeOffsets([0, 0, 0]).join() === '0,13,26', 'explode: a floor of no height still gets a clear gap; no floors, no offsets');
ok(A.explodeOffsets([10, 10], 1.3, 30).join() === '0,30', 'explode: a wide floor is given the room it needs, or its board would cover the floor below');
ok(A.gapOf(off) === 13, 'the gap is the step between floors');

// state machine
const s0 = A.initialView();
ok(s0.floor === null && !s0.split && !s0.above && s0.kind === null, 'starts on the whole building, together, from the side, nothing lit');
const sp = A.viewReducer(s0, { type: 'split' });
ok(sp.split && sp.floor === null && A.viewReducer(sp, { type: 'split' }) === sp, 'split pulls the floors apart (and again changes nothing)');
const fl = A.viewReducer(sp, { type: 'floor', level: 'FLOOR_2' });
ok(fl.floor === 'FLOOR_2' && fl.split === false, 'picking a floor from the stack ends the stack: its names, its tags and its ten-foot bar are there again');
ok(A.viewReducer(fl, { type: 'floor', level: 'FLOOR_2' }) === fl, 'picking the same floor changes nothing');
ok(A.viewReducer(s0, { type: 'above' }) === s0, 'look from above needs a floor');
const up = A.viewReducer(fl, { type: 'above' });
ok(up.above && A.viewReducer(up, { type: 'floor', level: 'FLOOR_3' }).above, 'looking from above stays while moving between floors');
ok(!A.viewReducer(up, { type: 'side' }).above && !A.viewReducer(up, { type: 'floor', level: null }).above, 'back to the side, and all floors always looks from the side');
ok(A.viewReducer(up, { type: 'split' }).floor === null && !A.viewReducer(up, { type: 'split' }).above, 'splitting shows every floor again');
ok(A.viewReducer(sp, { type: 'join' }).split === false && A.viewReducer(s0, { type: 'join' }) === s0, 'put back together');
const lit = A.viewReducer(s0, { type: 'kind', kind: 'Posts' });
ok(lit.kind === 'Posts' && A.viewReducer(lit, { type: 'kind', kind: 'Posts' }).kind === null && A.viewReducer(lit, { type: 'kind', kind: 'Beams' }).kind === 'Beams', 'a legend tap lights a kind, the same tap clears it, another tap switches');
ok(JSON.stringify(A.viewReducer(A.viewReducer(up, { type: 'kind', kind: 'Posts' }), { type: 'reset' })) === JSON.stringify(s0), 'start over resets everything');
ok(A.viewReducer(s0, { type: 'nonsense' }) === s0 && A.viewReducer(undefined, { type: 'split' }).split, 'an unknown action changes nothing; no state starts fresh');

// targets for the 588 floors
const levels = ['FLOOR_1', 'FLOOR_2', 'FLOOR_3', 'FLOOR_4', 'MEZZANINE', 'ROOF'];
const o6 = A.explodeOffsets([10, 10, 10, 10, 10, 3]);
const tAll = A.targetsFor(s0, levels, o6);
ok(tAll.alpha.every((a) => a === 1) && tAll.off.every((v) => v === 0) && tAll.ghost === 1 && tAll.labels === 0 && tAll.dim === 0, 'all floors, together: everything shown in place, walls see-through, no names');
const tSplit = A.targetsFor(sp, levels, o6);
ok(tSplit.alpha.every((a) => a === 1) && tSplit.off.join() === o6.join() && tSplit.labels === 1, 'split: everything shown, each floor at its offset, names on');
const tOne = A.targetsFor(A.viewReducer(sp, { type: 'floor', level: 'FLOOR_3' }), levels, o6);
ok(tOne.alpha.join() === '0,0,1,0,0,0' && tOne.ghost === 0 && tOne.labels === 1, 'one floor: the others fade out, walls solid, its name shown');
ok(A.targetsFor(A.viewReducer(A.viewReducer(s0, { type: 'floor', level: 'ROOF' }), { type: 'above' }), levels, o6).above === true, 'above is only passed on with a floor');
ok(A.targetsFor(lit, levels, o6).dim === 1, 'a lit kind dims the rest');

// intro
const d = A.introDelays(6);
ok(d.join() === '0,260,520,780,1040,1300' && d.every((v, i) => i === 0 || v > d[i - 1]), 'intro: floors land bottom first, one after another');
const total = A.introTotalMs(6);
ok(total >= 2000 && total <= 3000, `intro lasts ${total} ms (about 2 to 3 seconds)`);
ok(A.splitLabel(s0) === 'Split floors apart' && A.splitLabel(sp) === 'Put floors back together' && A.aboveLabel(s0) === 'Look from above' && A.aboveLabel(up) === 'Look from the side', 'the toggle words');

// floors group by the model's own level, in building order (shared with the buttons)
ok(W.orderFloors(['ROOF', 'FLOOR_2', 'MEZZANINE', 'FLOOR_4', 'FLOOR_1', 'FLOOR_3'], null).join() === levels.join(), 'floor order for the stack is the same order as the buttons');
ok(W.legendRows(new Map([['post', '#111'], ['structural post', '#222']]))[0].kinds.slice().sort().join() === 'post,structural post', 'a legend row knows every kind it covers');
ok(W.legendNote('Posts', 45, 'FLOOR_2') === 'Posts: 45 drawn on the 2nd floor.' && W.legendNote('Pipes going up through floors', 8, null) === 'Pipes going up through floors: 8 drawn in the whole building.'
  && W.legendNote('Shear walls (extra-strong walls)', 0, 'ROOF') === 'Shear walls: none drawn on the roof.', 'the legend note says how many are drawn, and where');
ok(/3 drawn on the 1st floor\. The drawings may show more\.$/.test(W.legendNote('Doors', 3, 'FLOOR_1')), 'the doors drawn are never given as the doors there are');
ok(/The drawings may show more or fewer\.$/.test(W.legendNote('Windows', 3, 'FLOOR_1')), 'a window is read from lines: there may be fewer, too');

// the top view lines up with the paper plan: yaw 0, straight down, X to the right, -Z (north) up the screen
const topView = A.viewReducer(A.viewReducer(s0, { type: 'floor', level: 'FLOOR_2' }), { type: 'above' });
const dTop = A.viewDirection(topView, 2.3, false);
const upTop = A.screenUp(dTop);
ok(dTop.x === 0 && dTop.z > 0 && dTop.z < 0.1 && dTop.y > 0.99, 'top view: yaw 0 whatever the earlier angle, looking almost straight down');
ok(Math.abs(upTop.x) < 1e-9 && upTop.z < -0.99, 'top view: the sheet\'s up (-Z, north) is up the screen and X is not rotated');
const dSide = A.viewDirection(A.viewReducer(topView, { type: 'side' }), 0.72, false);
ok(Math.abs(dSide.x) > 0.3 && dSide.y < 0.8, 'the side view is the normal slanted angle again, at the angle it had');
{
  const tower = A.explodeOffsets(Array(30).fill(10), 1.3, 12, 130);
  ok(tower[29] <= 29 * A.LEAST_GAP_FT + 1e-9 && A.gapOf(tower) >= 6.5, `a tower of 30 floors is not a thread in the picture: ${tower[29]} ft tall pulled apart, and no floor reaches the board above it`);
  ok(A.explodeOffsets([10, 10, 10], 1.3, 0, 130).join() === A.explodeOffsets([10, 10, 10]).join(), 'a low building is pulled apart as before');
}
ok(A.splitLabel(A.viewReducer(A.viewReducer(s0, { type: 'split' }), { type: 'floor', level: 'FLOOR_2' })) === 'Split floors apart', 'with a floor picked from the stack the floors can be split again');

// the viewer uses them, moves only transforms and opacity, and respects reduced motion
const web = read('src/components/ModelViewer.web.jsx');
const scene = read('src/components/modelViewerScene.js');
ok(/prefers-reduced-motion/.test(web) && /calm: reducedMotion/.test(web) && /instant = !!o\.instant \|\| calm\(\)/.test(scene) && /GLOW_MS \|\| calm\(\)/.test(scene), 'reduced motion: every move is instant');
ok(/Split floors apart|splitLabel/.test(web) && /aboveLabel/.test(web) && /Tap a colour to light those parts up/.test(web), 'the new controls are on the screen in words');
const frameBody = scene.slice(scene.indexOf('frameCb = (now)'), scene.indexOf('// ── which part a finger is on'));
const stepBody = scene.slice(scene.indexOf('const applyLook'), scene.indexOf('// ── turning and tilting by button'));
ok(frameBody.length > 500 && stepBody.length > 1000, 'the frame loop and the moves were found in the file');
ok(!/new THREE\./.test(frameBody + stepBody) && !/\.clone\(\)/.test(frameBody + stepBody) && !/BufferGeometry|computeBoundingBox/.test(frameBody + stepBody), 'nothing is built or cloned while the picture moves');
ok(/mergeParts\(list\.map/.test(scene) && !/mergeParts|setAttribute\(/.test(frameBody + stepBody), 'the parts of a floor are merged once; nothing is merged or rebuilt while the picture moves');
const rs = A.viewReducer({ floor: 'FLOOR_3', split: true, above: true, kind: 'wall' }, { type: 'reset', floor: 'FLOOR_1' });
ok(rs.floor === 'FLOOR_1' && !rs.split && !rs.above && rs.kind === null && A.viewReducer(rs, { type: 'reset' }).floor === null, 'Start over lands on the opening floor (a heap of every floor is not the start)');
ok(A.targetsFor({ floor: null, split: true, above: false, kind: null }, ['FLOOR_1', 'FLOOR_2'], [0, 13]).ghost === 0 && A.targetsFor({ floor: null, split: false, above: false, kind: null }, ['FLOOR_1', 'FLOOR_2'], [0, 13]).ghost === 1, 'floors pulled apart are solid; only floors stacked together are see-through');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
