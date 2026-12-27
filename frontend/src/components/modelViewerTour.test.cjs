// Run: node src/components/modelViewerTour.test.cjs
// The guided tour of the 3D building, as pure parts: the order of the steps, the captions built from real counts,
// the stair step only when the model carries a proven stair, the timing, and the cuts for reduced motion.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const T = loadEsm('src/components/modelViewerTour.js');
const G = loadEsm('src/components/modelViewerGuide.js');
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

// captions name what is drawn, and never a number a person could take for the floor's own count
ok(T.floorCaption('FLOOR_1', C3.get('FLOOR_1')) === '1st floor: walls, posts and stairs', 'caption: "1st floor: walls, posts and stairs"');
ok(T.floorCaption('FLOOR_3', counts({ 'area label': 4 })) === '3rd floor', 'caption: a floor with nothing named says only its name (labels are not parts)');
ok(T.floorCaption('ROOF', ['wall']) === 'Roof: walls', 'caption: the roof is "Roof"; a plain list of kinds will do');
ok(T.partsLine(counts({ wall: 10, 'structural post': 4, stair: 1, 'shear wall': 2, beam: 9 })) === 'walls, posts, stairs, shear walls and beams', 'caption: five kinds are all named, in a fixed order');
ok(T.partsLine(['wall', 'post', 'stair', 'shear wall', 'beam', 'header']) === 'walls, posts, stairs, shear walls and more', 'caption: with more kinds than fit it says "and more", never a silent cut');
ok(T.partsLine(counts({ post: 2, 'structural post': 3, 'plumbing stack': 3 })) === 'posts and pipes', 'caption: two names for a post are one, and a stack is a pipe');
ok(T.partsLine(null) === '' && T.partsLine(new Map()) === '', 'caption: nothing there, no parts line');

// the order: lowest floor first, each floor in the order given (the viewer gives elevation order), whole building last
const noStairs = T.buildTour(F3, C3, []);
ok(types(noStairs) === 'floor lift floor lift floor whole', `no stairs: floors with a lift between them (${types(noStairs)})`);
ok(noStairs.filter((s) => s.type === 'floor').map((s) => s.level).join() === 'FLOOR_1,FLOOR_2,FLOOR_3', 'it starts at the lowest floor and goes up in order');
ok(noStairs[0].caption === '1st floor: walls, posts and stairs' && noStairs.every((q) => q.type !== 'floor' || !/\d+ (wall|post|door)/.test(q.caption)), 'the first step is the lowest floor, with no figure in it');
ok(noStairs[1].type === 'lift' && noStairs[1].to === 'FLOOR_2' && noStairs[1].caption === 'Going up to the 2nd floor', 'with no proven stair the tour lifts to the next floor and says so');
const last = noStairs[noStairs.length - 1];
ok(last.type === 'whole' && last.caption === "That's the whole building: 3 floors", 'it ends on the whole building: "That\'s the whole building: 3 floors"');
ok(T.wholeCaption(1) === "That's the whole building: 1 floor", 'one floor is "1 floor"');
ok(T.buildTour([], C3, []).length === 0, 'a model with no floors has no tour');

// the stair step exists only when the model carries a stair between the two floors
const withStair = T.buildTour(F3, C3, [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }]);
ok(types(withStair) === 'floor glide rise floor lift floor whole', `a proven stair from the 1st to the 2nd floor: glide to it, rise through it, and only there (${types(withStair)})`);
ok(withStair[1].caption === 'Stair 1 \u2013 goes up to the 2nd floor. Where the drawings name it; its size isn\'t read yet.' && withStair[2].caption === withStair[1].caption, 'the stair is named, and says its size is not read: "Stair 1 \u2013 goes up to the 2nd floor. Where the drawings name it; its size isn\'t read yet."');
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
ok(T.lengthWords(195000) === 'about 3 minutes' && T.lengthWords(80000) === 'about 80 seconds' && T.lengthWords(95000) === 'about 2 minutes', 'a long tour is told in minutes');
ok(T.lengthWords(t6none) === 'about 25 seconds' && /^about \d+ seconds$/.test(T.lengthWords(t6all)), `the button says how long: ${T.lengthWords(t6none)}`);

// the clock
const tl = T.timeline(withStair);
ok(tl.steps[0].at === 0 && tl.steps.every((s, i) => i === 0 || s.at === tl.steps[i - 1].at + tl.steps[i - 1].ms), 'steps follow one another with no gap');
ok(T.stepAt(tl, 0).index === 0 && T.stepAt(tl, tl.steps[1].at).index === 1 && T.stepAt(tl, tl.steps[1].at - 1).index === 0, 'the clock finds the step it is in');
ok(T.stepAt(tl, tl.total + 5000).done === true && T.stepAt(tl, tl.total + 5000).index === tl.steps.length - 1 && T.stepAt(tl, tl.total - 1).done === false, 'past the end it is on the last step, and done');
ok(T.stepAt({ steps: [], total: 0 }, 10).index === -1, 'an empty tour is done at once');

// the clock stands still while nobody is looking: a locked phone, a call, another tab
ok(T.tickMs(1000, 900) === 100 && T.tickMs(26000, 1000) <= 1000 && T.tickMs(5, 10) === 0, 'after 25 seconds away the tour goes on from where it was, not five floors on');

{
  const about = { kinds: new Map(), arrive: new Map(), notDrawn: [], all: ['column', 'shear wall', 'stair'] };
  const end = G.guideLine({ type: 'whole', caption: T.wholeCaption(7, '', G.notAll(about.all, [])) }, 9, about);
  ok(/what could be read: 7 floors/.test(end.say) && /Room walls, doors and windows are not drawn\./.test(end.say) && !/whole building/.test(end.say) && end.more === '', 'with no room walls in it the tour does not end by calling it the whole building, and says it once');
}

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
const scene = read('src/components/modelViewerScene.js');
for (const w of ['Take the tour', 'Pause', 'Play', 'Next floor', 'Stop tour', 'Take the tour again']) ok(web.includes(`'${w}'`) || web.includes(`"${w}"`) || web.includes(`>${w}<`) || new RegExp(`title="${w}"`).test(web) || new RegExp(`'${w}'`).test(web), `the viewer says "${w}"`);
ok(/prefers-reduced-motion/.test(web) && /buildTour\(info\.floors, info\.counts, info\.stairs, reducedMotion\(\)(?:, missingList(?:, notDrawnText)?)?\)/.test(web), 'the tour is built with the reduced-motion setting');
ok(/calm: reducedMotion/.test(web) && /instant = !!o\.instant \|\| calm\(\)/.test(scene), 'and every move under it is a cut');
// The controls are PlanButton parts now (src/components/PlanUI.jsx): filled / tinted / plain, not outlined boxes. The tour button is
// filled and stands ON the picture, 48 tall; what the guide says is read from a card on the picture.
const ui = read('src/components/PlanUI.jsx');
ok(/goBtn: \{ minHeight: 48/.test(web) && /tourTitle: \{ fontSize: 20/.test(web) && /<PlanButton variant="primary" title=\{[^}]*'Tour' : 'Take the tour'\}/.test(web) && /styles\.goPlace/.test(web), 'the tour button is filled and stands on the picture');
ok(/ready && hasFloors && !touring/.test(web) && /info\.floors\.length > 1/.test(web) && /if \(!info\.floors \|\| info\.floors\.length < 2\) return/.test(web), 'a one-floor building has no tour button');
// Roy 2026-12-16 dropped the old "bordered = tappable" rule: a real button is filled or tinted, the paused state is a filled Play.
ok(/selected=\{tour\.state === 'paused'\}/.test(web) && /variant=\{tour\.state === 'paused' \? 'primary' : 'tonal'\}/.test(web), 'buttons are filled or tinted; the paused state shows as a filled Play');
ok(/userAct\(\{ type: 'floor', level: f \}\)/.test(web) && /const userAct = \(action, opts\) => \{ if \(tourRef\.current\) endTour\(false\)/.test(web), 'any ordinary button ends the tour first');
ok(/clearInterval\(tourRef\.current\.timer\)/.test(web), 'the tour clock is stopped when the viewer goes away');
const native = read('src/components/ModelViewer.jsx');
ok(/buildingUrl\(projectId, \{ set, level \}\)/.test(native) && /<WebView/.test(native), 'the phone app shows the same building page, so the tour is there too');

// the camera does not drift: no pan to the marker, no close-up; the floor stays solid during its stair step
ok(!/focus|recentre/.test(scene) && !/\bpan\b/.test(scene.replace(/\/\/[^\n]*/g, '')) && !/\bpan\b|recentre/.test(web.replace(/\/\/[^\n]*/g, '')), 'the viewer has no camera aimed at the marker: the building stays where the floor is framed');
const glideBlock = web.slice(web.indexOf("step.type === 'floor' || step.type === 'glide'"), web.indexOf("step.type === 'whole'"));
ok(glideBlock.length > 100 && !/type: 'kind'/.test(glideBlock) && !/STAIR_LABEL/.test(web), 'during a stair step nothing is lit and nothing else is dimmed: the current floor stays solid');
const M = loadEsm('src/components/modelViewerMotion.js');
let v = M.viewReducer(M.initialView(), { type: 'floor', level: 'FLOOR_1' });
const tgt = M.targetsFor(v, ['FLOOR_1', 'FLOOR_2'], [0, 13]);
ok(tgt.alpha[0] === 1 && tgt.dim === 0 && tgt.ghost === 0, 'a floor shown for its stair step is fully solid (alpha 1, no dimming, no see-through walls)');
const rise = M.targetsFor(M.viewReducer(v, { type: 'floor', level: 'FLOOR_2' }), ['FLOOR_1', 'FLOOR_2'], [0, 13]);
ok(rise.alpha[0] === 0 && rise.alpha[1] === 1, 'only at the rise does the floor being left fade, and the next one appear');
ok(/visibilitychange/.test(web) && /T\.elapsed \+= tickMs\(now, T\.last\)/.test(web), 'a locked phone holds the tour where it is');
ok(/stairPlaces\(here\)/.test(scene) && /stairsTag\(p\.nos\)/.test(scene) && /tour \? g\.tour == null \|\| g\.tour !== tour\.no/.test(scene) && /newTag\(`Stair \$\{q\.no\}`/.test(scene), 'the stairs of one shaft share one tag; on the tour the stair being talked about has a tag in the guide\'s own words');
ok(/stairsSay\(\[ex\]\)/.test(web) && /glowStair\(\[no\]\)/.test(scene) && /glowNo\.includes\(q\.stair\)/.test(scene) && /stairsSay\(hit\.stairs\)/.test(web), 'tapping a stair lights the whole stair on every floor and says the whole run');

// THE CAMERA PATH: centred and the same size across a lift (a stair step does not move the camera at all)
const A = { target: { x: 30, y: 105, z: -18 }, dist: 120 };
const B = { target: { x: 30, y: 115, z: -18 }, dist: 120 };
const along = (a, b, n = 40) => Array.from({ length: n + 1 }, (_, i) => { const p = M.easeInOut(i / n); return { target: { x: a.target.x + (b.target.x - a.target.x) * p, y: a.target.y + (b.target.y - a.target.y) * p, z: a.target.z + (b.target.z - a.target.z) * p }, dist: a.dist + (b.dist - a.dist) * p }; });
ok(T.pathProblems(along(A, B), A, B).length === 0, 'the lift: every frame has the target on the line between the two floors, the same distance back');
ok(T.pathProblems(along(A, { target: { x: 30, y: 115, z: -18 }, dist: 130 }), A, { target: { x: 30, y: 115, z: -18 }, dist: 130 }).length === 0, 'floors of slightly different size still pass (within 15%)');
const panned = along(A, B).map((s) => ({ ...s, target: { ...s.target, x: s.target.x - 40, z: s.target.z + 20 } }));
ok(T.pathProblems(panned, A, B).length > 0, 'CONTROL: the old pan to the marker (target 45 off a distance of 120) is caught');
const shrunk = along(A, B).map((s) => ({ ...s, dist: s.dist * 1.5 }));
ok(T.pathProblems(shrunk, A, B).length > 0, 'CONTROL: a camera that backs off 50% (the building shrinks) is caught');
const still = Array.from({ length: 30 }, () => ({ target: A.target, dist: A.dist }));
ok(T.pathProblems(still, A, A).length === 0, 'a stair step: the camera does not move, so the building stays exactly where the floor is framed');
ok(T.framingOf([0, 10, 120, 0, 10, 0]).dist === 120 && T.framingOf([3, 4, 0, 0, 0, 0]).dist === 5, 'a camera reading becomes a framing');

// the legend and the reasons say stairs in plain words
ok(W.legendRows(new Map([['stair', '#804d1f']])).map((r) => r.label).join() === W.STAIR_LABEL && /Stairs/.test(W.STAIR_LABEL), 'a stair in the model has its own legend row');
ok(W.partsText('1 stair on A-100') === '1 stair (drawing A-100)' && W.partsText('2 stair on A-100') === '2 stairs (drawing A-100)', 'a stair left out is counted in plain words');
ok(W.whyText('the stored rows name this stair on only one floor (floor 2 has none): no shaft is drawn') === 'the drawings show this stair on only one floor', 'stair left out: only on one floor, said plainly');
ok(W.whyText('the nearest stair on floor 2 is 4.0 in away; the same stair must sit within 2 in once the plans are registered: no shaft is drawn') === 'the stair is not in the same place on the floor above or below', 'stair left out: not in the same place, said plainly');
ok(!/registered|shaft|tolerance|plans are/.test(W.whyText('the nearest stair on floor 2 is 4.0 in away; registered shaft')), 'and the plain reason has no drawing jargon');

// STAIRS READ FROM THE DRAWINGS: the run line, the caption that says what was read, the floor counts
ok(T.stairRunLine(1, 'FLOOR_1', 'ROOF', 6) === 'Stair 1: from the 1st floor to the roof. Shown on 6 drawings.', 'tapping a stair says the whole run and how many drawings show it');
ok(T.stairRunLine(2, 'FLOOR_1', 'FLOOR_2', 1) === 'Stair 2: from the 1st floor to the 2nd floor. Shown on 1 drawing.', 'one drawing is "1 drawing"');
ok(/Its size was not read/.test(T.stairRunLine(3, 'FLOOR_2', 'FLOOR_3', 2, false)) && /Named on 2 drawings/.test(T.stairRunLine(3, 'FLOOR_2', 'FLOOR_3', 2, false)), 'a stair that is only named says so');
ok(T.stairCaption(1, 'FLOOR_2', { outline: true, readText: 'outline and 14 treads read on A-102; same stair on A-103' }) === 'Stair 1 – goes up to the 2nd floor. Outline and 14 treads read on A-102; same stair on A-103.', 'an outlined stair says what was read');
ok(/size isn't read yet/.test(T.stairCaption(1, 'FLOOR_2', { outline: false, readText: 'x' })) && /size isn't read yet/.test(T.stairCaption(1, 'FLOOR_2')), 'a stair only named keeps the honest old words');
const arr = T.arrivingStairs([{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }, { no: 1, level: 'FLOOR_2', to: 'ROOF' }, { no: 2, level: 'FLOOR_2', to: 'ROOF' }]);
ok(arr.size === 1 && arr.get('ROOF').join() === '1,2', 'the floor stairs only come up to is known by their numbers; a floor with a stair of its own is not one of them');
const stairTour = T.buildTour(['FLOOR_1', 'FLOOR_2'], new Map(), [{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2', outline: true, readText: 'outline and 13 treads read on A-101; same stair on A-102' }]);
ok(stairTour.some((s) => s.type === 'glide' && /Outline and 13 treads read on A-101/.test(s.caption)), 'the tour stair step carries the real reading');
ok(W.whyText('the outline overlaps the nearest stair on floor 2 by 20%') === 'the stair does not line up with the one on the floor above or below' && W.whyText('two different stairs: STAIR 1 and STAIR 2') === 'the drawings name this stair differently on the floor above or below', 'new refusal reasons are said plainly');

// LEVELS THE DRAWINGS PRINT BUT THE MODEL LACKS: the tour must not close on "the whole building"
const MISSING = [{ level: 'FLOOR_5', label: '5th Floor', why: 'no plan of this level was read' }, { level: 'FLOOR_6' }, { level: 'FLOOR_7' }, { level: 'ROOF' }];
ok(W.missingLevelsList(MISSING) === '5th floor, 6th floor, 7th floor and roof' && W.missingLevelsList([]) === '' && W.missingLevelsList(undefined) === '', 'the missing levels are named in plain words, bottom to top');
ok(/^Not in this model: 5th floor, 6th floor, 7th floor and roof\./.test(W.missingLevelsLine(MISSING)) && W.missingLevelsLine([]) === '', 'one sentence says what is not in the model, and nothing when nothing is missing');
const F4 = ['FLOOR_1', 'FLOOR_2', 'FLOOR_3', 'FLOOR_4'];
const partial = T.buildTour(F4, new Map(), [], false, W.missingLevelsList(MISSING));
const closing = partial[partial.length - 1];
ok(closing.type === 'whole' && !/whole building/.test(closing.caption) && /4 floors/.test(closing.caption) && /Not in this model: 5th floor, 6th floor, 7th floor and roof/.test(closing.caption), `a 4-floor model of a 7-storey building does not end "the whole building": "${closing.caption}"`);
ok(T.buildTour(F4, new Map(), [], false)[T.buildTour(F4, new Map(), []).length - 1].caption === "That's the whole building: 4 floors", 'a complete model still ends on the whole building');
ok(W.missingLevelRows(MISSING)[0].text === '5th floor' && /no plan of it could be read/.test(W.missingLevelRows(MISSING)[0].why), 'each missing level has its reason, said plainly');
const webSrc = read('src/components/ModelViewer.web.jsx');
ok(/levels,\s*notDrawn,\s*scaleNote,\s*typical,\s*onLevelChange/.test(webSrc) && /buildTour\(info\.floors, info\.counts, info\.stairs, reducedMotion\(\), missingList, notDrawnText\)/.test(webSrc) && /This is not the whole building/.test(webSrc) && /missingView\}/.test(webSrc), 'the viewer takes the missing levels, says so above the building, and gives them to the tour');

ok(/levels=\{track\.levels\}/.test(read('app/projects/[id]/plan-tools.jsx')), 'the plan-tools screen passes the track levels to the viewer');

// WHAT THE MODEL LEAVES OUT ON PURPOSE (a layerless set has no walls): said plainly, never a "whole building"
const NOT_DRAWN = [{ kind: 'wall', what: 'Walls', why: 'these drawings have no wall layers, so no wall is read from them' }];
ok(W.notDrawnLines(NOT_DRAWN)[0] === 'Walls are not drawn: these drawings have no wall layers, so no wall is read from them.' && W.notDrawnLines([]).length === 0 && W.notDrawnLines(undefined).length === 0 && W.notDrawnLines([{ what: 'Walls' }]).length === 0, 'a kind left out is said as "Walls are not drawn: <why>."');
ok(W.notDrawnLines([{ kind: 'structure', what: 'Posts, beams and braces', why: 'no structural drawing was read into this model' }])[0].startsWith('Posts, beams and braces are not drawn'), 'a plural kind takes "are"');
const walled = T.buildTour(F4, new Map(), [], false, '', W.notDrawnLines(NOT_DRAWN).join(' '));
ok(!/whole building/.test(walled[walled.length - 1].caption) && /4 floors\. Walls are not drawn: these drawings have no wall layers/.test(walled[walled.length - 1].caption), `a model without walls does not end "the whole building": "${walled[walled.length - 1].caption}"`);
const both = T.buildTour(F4, new Map(), [], false, W.missingLevelsList(MISSING), W.notDrawnLines(NOT_DRAWN).join(' '));
ok(/Not in this model: 5th floor, 6th floor, 7th floor and roof\. Walls are not drawn/.test(both[both.length - 1].caption), 'missing levels and missing walls are both said at the end');
ok(W.whatIsHere(['stair', 'stair treads', 'area label']) === 'What you can see: stairs and the room names the plans print.' && W.whatIsHere([]) === '', 'what IS in the model is said too');
ok(!/walls/.test(W.whatIsHere(['stair'])) && /walls/.test(W.whatIsHere(['wall', 'stair'])), 'walls are named as seen only when the model holds some');
ok(W.legendRows(new Map([['area label', '#abc']])).length === 0 && W.legendRows(new Map([['wall', '#abc'], ['area label', '#abc']])).length === 1, 'a printed-area box is not painted, so the legend has no colour row for it (its words are on the picture)');
ok(/no wall layers/.test('x') === false && /table, not on the room/.test(W.whyText('the figure is printed in the apartment table, which has no position in the room: not drawn')), 'the table-figure refusal is plain');
ok(/notDrawn=\{track\.notDrawn\}/.test(read('app/projects/[id]/plan-tools.jsx')) && /notDrawnLines\(notDrawn\)/.test(webSrc) && /whatIsHere\(/.test(webSrc), 'the screen hands what is not drawn to the viewer, which says it above the building');

ok(W.whatIsHere(['column', 'stair']) === 'What you can see: columns and stairs.' && !/post|wall/.test(W.whatIsHere(['column', 'stair', 'area label'])), 'only what is really there is said to be seen');
ok(!/Not in this model[^\n]*per level/.test(webSrc) && !/\{missingRows\.map\(\(r\) => \(\s*<Text key=\{r\.text\}/.test(webSrc) && /Not in this model, \$\{r\.text\}/.test(webSrc), 'the card says the missing levels once; each level\'s reason is under More detail');
ok(/^Not in this model: 5th floor, 6th floor, 7th floor and roof\. The drawings show these floors\./.test(W.missingLevelsLine(MISSING)) && !/could not be read in/.test(W.missingLevelsLine(MISSING)), 'the one line does not claim a reason that is not true of every level');

ok(W.tappedLine('Room area', 'FLOOR_5', 'typical floor - drawn once, shown on floors 5, 6, 7') === 'Room area, 5th floor. Typical floor - drawn once, shown on floors 5, 6, 7.' && W.tappedLine('Room area', 'FLOOR_2') === 'Room area, 2nd floor', 'a part on a typical floor says it is drawn once and shown on each');
ok(/typical=\{track\.typical\}/.test(read('app/projects/[id]/plan-tools.jsx')) && /tapSentence\(ex, part\.name, inchesWords, \{ noWindows \}\)/.test(webSrc) && /share one plan|typical\.map|Array\.isArray\(typical\)/.test(webSrc), 'the viewer says which floors share one plan and says so on a tap');
ok(/if \(!litKinds \|\| !litKinds\.has\(MARKED\)\) return;/.test(scene) && /new THREE\.Points\(/.test(scene) && /unpick\(\); dropMarks\(\);/.test(scene), 'anchor spots wear a mark of one size only while their colour is lit, and the marks go with the building');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
