// Run: node src/components/modelViewerTour.test.cjs
// The guided tour of the 3D building, as pure parts: the order of the steps, the captions built from real counts,
// the stair step only when the model carries a proven stair, the timing, and the cuts for reduced motion.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const T = loadEsm('src/components/modelViewerTour.js');
const W = loadEsm('src/components/modelViewerWords.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const counts = (o) => new Map(Object.entries(o));
const F3 = ['FLOOR_1', 'FLOOR_2', 'FLOOR_3'];
const C3 = new Map([
  ['FLOOR_1', counts({ wall: 14, 'structural post': 6, stair: 2, 'area label': 5 })],
  ['FLOOR_2', counts({ wall: 12, 'structural post': 1 })],
  ['FLOOR_3', counts({ wall: 9 })],
]);
const types = (steps) => steps.map((s) => s.type).join(' ');

// captions are built from the real counts, in words
ok(T.floorCaption('FLOOR_1', C3.get('FLOOR_1')) === '1st floor: 14 walls, 6 posts, 2 stairs', 'caption: "1st floor: 14 walls, 6 posts, 2 stairs"');
ok(T.floorCaption('FLOOR_2', C3.get('FLOOR_2')) === '2nd floor: 12 walls, 1 post', 'caption: one is "1 post", not "1 posts"');
ok(T.floorCaption('FLOOR_3', counts({ 'area label': 4 })) === '3rd floor', 'caption: a floor with nothing named says only its name (labels are not counted as parts)');
ok(T.floorCaption('ROOF', counts({ wall: 3 })) === 'Roof: 3 walls', 'caption: the roof is "Roof"');
ok(T.partsLine(counts({ wall: 10, 'structural post': 4, stair: 1, 'shear wall': 2, beam: 9 })) === '10 walls, 4 posts, 1 stair', 'caption: at most three kinds, in a fixed order, so it stays one short line');
ok(T.partsLine(counts({ 'plumbing stack': 3, 'shear wall': 1 })) === '1 shear wall, 3 pipe runs', 'caption: other kinds in plain words');
ok(T.partsLine(counts({ post: 2, 'structural post': 3 })) === '5 posts', 'caption: two names for a post are one count');
ok(T.partsLine(null) === '' && T.partsLine(new Map()) === '', 'caption: no counts, no parts line');

// the order: lowest floor first, each floor in the order given (the viewer gives elevation order), whole building last
const noStairs = T.buildTour(F3, C3, []);
ok(types(noStairs) === 'floor lift floor lift floor whole', `no stairs: floors with a lift between them (${types(noStairs)})`);
ok(noStairs.filter((s) => s.type === 'floor').map((s) => s.level).join() === 'FLOOR_1,FLOOR_2,FLOOR_3', 'it starts at the lowest floor and goes up in order');
ok(noStairs[0].caption === '1st floor: 14 walls, 6 posts, 2 stairs', 'the first step is the lowest floor with its real counts');
ok(noStairs[1].type === 'lift' && noStairs[1].to === 'FLOOR_2' && noStairs[1].caption === 'Going up to the 2nd floor', 'with no proven stair the tour lifts to the next floor and says so');
const last = noStairs[noStairs.length - 1];
ok(last.type === 'whole' && last.caption === "That's the whole building: 3 floors", 'it ends on the whole building: "That\'s the whole building: 3 floors"');
ok(T.wholeCaption(1) === "That's the whole building: 1 floor", 'one floor is "1 floor"');
ok(T.buildTour([], C3, []).length === 0, 'a model with no floors has no tour');

// the stair step exists only when the model carries a stair between the two floors
const withStair = T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }]);
ok(types(withStair) === 'floor glide rise floor lift floor whole', `a proven stair from the 1st to the 2nd floor: glide to it, rise through it, and only there (${types(withStair)})`);
ok(withStair[1].caption === 'Stair 1 \u2013 goes up to the 2nd floor. Where the drawings name it; its size isn\'t read yet.' && withStair[2].caption === withStair[1].caption, 'the stair is named, and says its size is not read: "Stair 1 \u2013 goes up to the 2nd floor. Where the drawings name it; its size isn\'t read yet."');
ok(T.stairTag(1) === 'Stair 1', 'the tag beside the marker is "Stair 1"');
ok(withStair.filter((q) => q.type === 'floor').map((q) => !!q.recentre).join() === 'false,true,false', 'the floor after a rise is centred again; the others are not');
ok(withStair[1].stair === 1 && withStair[2].to === 'FLOOR_2', 'the glide knows which stair and the rise which floor it reaches');
ok(/^Stair 2 \u2013 goes up to the roof\./.test(T.stairCaption(2, 'ROOF')), 'a stair to the roof says "the roof"');
ok(types(T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_3' }])) === 'floor lift floor lift floor whole', 'a stair that skips a floor is not a step: the floors are not next to each other');
ok(types(T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_3', to: 'FLOOR_2' }])) === 'floor lift floor lift floor whole', 'a stair on the wrong way round is not a step');
ok(types(T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_2', to: 'FLOOR_1' }, { level: 'FLOOR_1', to: 'FLOOR_2' }])) === 'floor lift floor lift floor whole', 'a stair with no number is not named, so it is not a step');
const two = T.buildTour(F3, C3, [{ no: 2, level: 'FLOOR_1', to: 'FLOOR_2' }, { no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }, { no: 1, level: 'FLOOR_2', to: 'FLOOR_3' }]);
ok(types(two) === 'floor glide rise floor glide rise floor whole' && two[1].stair === 1, 'two stairs between the same floors: the lowest-numbered is shown');
ok(T.stairBetween(null, 'A', 'B') === null && T.stairBetween([], 'A', 'B') === null, 'no stairs given, no stair');

// the timing: a floor is held 3-4 s, a six-floor building takes 20-40 s
ok(T.HOLD_MS >= 3000 && T.HOLD_MS <= 4000, `a floor is held ${T.HOLD_MS} ms (3 to 4 seconds)`);
const F6 = ['FLOOR_1', 'FLOOR_2', 'FLOOR_3', 'FLOOR_4', 'MEZZANINE', 'ROOF'];
const C6 = new Map(F6.map((l, i) => [l, counts({ wall: 10 + i })]));
const s6 = [0, 1, 2, 3, 4].map((i) => ({ no: i + 1, level: F6[i], to: F6[i + 1] }));
const t6none = T.timeline(T.buildTour(F6, C6, [])).total;
const t6all = T.timeline(T.buildTour(F6, C6, s6)).total;
ok(t6none >= 20000 && t6none <= 40000, `six floors, no stairs: ${(t6none / 1000).toFixed(1)} s (20 to 40)`);
ok(t6all >= 20000 && t6all <= 40000, `six floors, a stair at every floor: ${(t6all / 1000).toFixed(1)} s (20 to 40)`);
ok(t6all > t6none, 'a stair step takes longer than a plain lift');
ok(T.lengthWords(t6none) === 'about 25 seconds' && /^about \d+ seconds$/.test(T.lengthWords(t6all)), `the button says how long: ${T.lengthWords(t6none)}`);

// the clock
const tl = T.timeline(withStair);
ok(tl.steps[0].at === 0 && tl.steps.every((s, i) => i === 0 || s.at === tl.steps[i - 1].at + tl.steps[i - 1].ms), 'steps follow one another with no gap');
ok(T.stepAt(tl, 0).index === 0 && T.stepAt(tl, tl.steps[1].at).index === 1 && T.stepAt(tl, tl.steps[1].at - 1).index === 0, 'the clock finds the step it is in');
ok(T.stepAt(tl, tl.total + 5000).done === true && T.stepAt(tl, tl.total + 5000).index === tl.steps.length - 1 && T.stepAt(tl, tl.total - 1).done === false, 'past the end it is on the last step, and done');
ok(T.stepAt({ steps: [], total: 0 }, 10).index === -1, 'an empty tour is done at once');

// "Next floor" jumps to the next floor, skipping the stair step; at the last floor it goes to the whole building
const ni = T.nextFloorStart(tl, 0);
ok(ni.step.type === 'floor' && ni.step.level === 'FLOOR_2', 'next floor from the 1st floor goes to the 2nd, not to the stair');
ok(T.nextFloorStart(tl, 1).step.level === 'FLOOR_2', 'next floor during the stair also goes to the 2nd floor');
const lastFloorIdx = tl.steps.map((s) => s.type).lastIndexOf('floor');
ok(T.nextFloorStart(tl, lastFloorIdx).step.type === 'whole', 'next floor on the top floor goes to the whole building');
ok(T.nextFloorStart(tl, tl.steps.length - 1) === null, 'next floor on the whole building: nothing left');
ok(T.floorNumber(tl.steps, 0) === 1 && T.floorNumber(tl.steps, 4) === 2 && T.floorNumber(tl.steps, tl.steps.length - 1) === 3, 'the "floor 2 of 3" count follows the floors, not the stairs');

// reduced motion: cuts, not moves
const red = T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }], true);
ok(types(red) === types(withStair) && red.map((s) => s.caption).join('|') === withStair.map((s) => s.caption).join('|'), 'reduced motion: the same steps and the same words');
ok(red.every((s) => s.move === 0), 'reduced motion: no step has a move (every change is a cut)');
ok(red.filter((s) => s.type === 'floor').every((s) => s.ms === T.HOLD_MS), 'reduced motion: a floor is still held long enough to read');
ok(red.find((s) => s.type === 'glide').ms >= 1500 && red.find((s) => s.type === 'rise').ms === 0 && red.find((s) => s.type === 'lift').ms === 0, 'reduced motion: the stair caption stays long enough to read, then it cuts to the next floor');
ok(T.timeline(red).total < T.timeline(withStair).total + 1, 'reduced motion is not longer');
ok(withStair.some((s) => s.move > 0) && withStair.find((s) => s.type === 'floor').move > 0, 'with motion on, the first floor is a move');

// the viewer plays it with the buttons the brief names, in words, big enough
const web = read('src/components/ModelViewer.web.jsx');
for (const w of ['Take the tour', 'Pause', 'Play', 'Next floor', 'Stop tour', 'Take the tour again']) ok(web.includes(`'${w}'`) || web.includes(`"${w}"`) || web.includes(`>${w}<`) || new RegExp(`title="${w}"`).test(web) || new RegExp(`'${w}'`).test(web), `the viewer says "${w}"`);
ok(/prefers-reduced-motion/.test(web) && /buildTour\(info\.floors, info\.counts, info\.stairs, reducedMotion\(\)\)/.test(web), 'the tour is built with the reduced-motion setting');
ok(/instant = !!o\.instant \|\| reducedMotion\(\)/.test(web), 'and every move under it is a cut');
ok(/tourBtn: \{\s*minHeight: 72/.test(web) && /btnTall: \{ minHeight: 60 \}/.test(web) && /tourBtnText: \{ fontSize: 22/.test(web) && /tourCaption: \{ fontSize: 20/.test(web), 'the tour button is big (72), its buttons 60, its words 20 and up');
ok(/ready && hasFloors && !touring/.test(web) && /info\.floors\.length > 1/.test(web) && /if \(!info\.floors \|\| info\.floors\.length < 2\) return/.test(web), 'a one-floor building has no tour button');
ok(/borderColor: colors\.primary, backgroundColor: colors\.glass\.background/.test(web) && /selected=\{tour\.state === 'paused'\}/.test(web), 'bordered means tappable; the paused state is shown by tint');
ok(/userAct\(\{ type: 'floor', level: f \}\)/.test(web) && /const userAct = \(action, opts\) => \{ if \(tourRef\.current\) endTour\(false\)/.test(web), 'any ordinary button ends the tour first');
ok(/clearInterval\(tourRef\.current\.timer\)/.test(web), 'the tour clock is stopped when the viewer goes away');
const native = read('src/components/ModelViewer.jsx');
ok(/take the tour/.test(native) && /web browser/.test(native), 'the phone-app version says the tour is in the web browser');

// the camera: the marker is centred and the whole floor stays in frame; no close-up; the rise goes straight up
ok(/pan to the marker/.test(web) && /const d = \(d0 \* \(r0 \+ pan\)\) \/ r0/.test(web) && !/Math\.max\(s\.y \* 2\.3/.test(web), 'a stair step pans to the marker and keeps the floor in frame (no close-up)');
ok(/type === 'rise'\) \{ clearLit\(\); act\(\{ type: 'floor', level: step\.to \}, \{ dur, focus: \{ level: step\.level, no: step\.stair \} \}\)/.test(web), 'the rise keeps the marker centred while it goes up to the next floor');
ok(/data-testid', 'stair-tag'/.test(web) && /stairTag\(q\.no\)/.test(web), 'each stair marker has a "Stair N" tag');
ok(/ex\.kind === 'stair' && ex\.stair_no != null && ex\.level_to != null \? stairCaption\(/.test(web), 'tapping the marker says where it goes and that its size is not read');

// the legend and the reasons say stairs in plain words
ok(W.legendRows(new Map([['stair', '#804d1f']])).map((r) => r.label).join() === W.STAIR_LABEL && /Stairs/.test(W.STAIR_LABEL), 'a stair in the model has its own legend row');
ok(W.partsText('1 stair on A-100') === '1 stair (drawing A-100)' && W.partsText('2 stair on A-100') === '2 stairs (drawing A-100)', 'a stair left out is counted in plain words');
ok(W.whyText('the stored rows name this stair on only one floor (floor 2 has none): no shaft is drawn') === 'the drawings show this stair on only one floor', 'stair left out: only on one floor, said plainly');
ok(W.whyText('the nearest stair on floor 2 is 4.0 in away; the same stair must sit within 2 in once the plans are registered: no shaft is drawn') === 'the stair is not in the same place on the floor above or below', 'stair left out: not in the same place, said plainly');
ok(!/registered|shaft|tolerance|plans are/.test(W.whyText('the nearest stair on floor 2 is 4.0 in away; registered shaft')), 'and the plain reason has no drawing jargon');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
