// Run: node src/components/modelViewerStairWords.test.cjs
// What is said of a floor's stairs, of the levels the model lacks and of what is left out of it on purpose: plain words, nothing claimed.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
let pass = 0; let fail = 0;
function ok(cond, label) { if (cond) { pass += 1; console.log('PASS', label); } else { fail += 1; console.log('FAIL', label); } }
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');
const T = loadEsm('src/components/modelViewerStairWords.js');
const W = loadEsm('src/components/modelViewerWords.js');
const web = read('src/components/ModelViewer.web.jsx'); const scene = read('src/components/modelViewerScene.js'); const native = read('src/components/ModelViewer.jsx');

ok(/buildingUrl\(projectId, \{ set, level \}\)/.test(native) && /<WebView/.test(native), 'the phone app shows the same building page, so the tour is there too');
ok(/stairsSay\(\[ex\]\)/.test(web) && /glowStair\(\[no\]\)/.test(scene) && /glowNo\.includes\(q\.stair\)/.test(scene) && /stairsSay\(hit\.stairs\)/.test(web), 'tapping a stair lights the whole stair on every floor and says the whole run');

// the legend and the reasons say stairs in plain words
ok(W.legendRows(new Map([['stair', '#804d1f']])).map((r) => r.label).join() === W.STAIR_LABEL && /Stairs/.test(W.STAIR_LABEL), 'a stair in the model has its own legend row');
ok(W.partsText('1 stair on A-100') === '1 stair (drawing A-100)' && W.partsText('2 stair on A-100') === '2 stairs (drawing A-100)', 'a stair left out is counted in plain words');
ok(W.whyText('the stored rows name this stair on only one floor (floor 2 has none): no shaft is drawn') === 'the drawings show this stair on only one floor', 'stair left out: only on one floor, said plainly');
ok(W.whyText('the nearest stair on floor 2 is 4.0 in away; the same stair must sit within 2 in once the plans are registered: no shaft is drawn') === 'the stair is not in the same place on the floor above or below', 'stair left out: not in the same place, said plainly');
ok(!/registered|shaft|tolerance|plans are/.test(W.whyText('the nearest stair on floor 2 is 4.0 in away; registered shaft')), 'and the plain reason has no drawing jargon');

// STAIRS READ FROM THE DRAWINGS: the run line, what a tap says
ok(T.stairRunLine(1, 'FLOOR_1', 'ROOF', 6) === 'Stair 1: from the 1st floor to the roof. Shown on 6 drawings.', 'tapping a stair says the whole run and how many drawings show it');
ok(T.stairRunLine(2, 'FLOOR_1', 'FLOOR_2', 1) === 'Stair 2: from the 1st floor to the 2nd floor. Shown on 1 drawing.', 'one drawing is "1 drawing"');
ok(/Its size was not read/.test(T.stairRunLine(3, 'FLOOR_2', 'FLOOR_3', 2, false)) && /Named on 2 drawings/.test(T.stairRunLine(3, 'FLOOR_2', 'FLOOR_3', 2, false)), 'a stair that is only named says so');
const arr = T.arrivingStairs([{ no: 1, level: 'FLOOR_1', to: 'FLOOR_2' }, { no: 1, level: 'FLOOR_2', to: 'ROOF' }, { no: 2, level: 'FLOOR_2', to: 'ROOF' }]);
ok(arr.size === 1 && arr.get('ROOF').join() === '1,2', 'the floor stairs only come up to is known by their numbers; a floor with a stair of its own is not one of them');
ok(W.whyText('the outline overlaps the nearest stair on floor 2 by 20%') === 'the stair does not line up with the one on the floor above or below' && W.whyText('two different stairs: STAIR 1 and STAIR 2') === 'the drawings name this stair differently on the floor above or below', 'new refusal reasons are said plainly');

// LEVELS THE DRAWINGS PRINT BUT THE MODEL LACKS: it is never called the whole building
const MISSING = [{ level: 'FLOOR_5', label: '5th Floor', why: 'no plan of this level was read' }, { level: 'FLOOR_6' }, { level: 'FLOOR_7' }, { level: 'ROOF' }];
ok(W.missingLevelsList(MISSING) === '5th floor, 6th floor, 7th floor and roof' && W.missingLevelsList([]) === '' && W.missingLevelsList(undefined) === '', 'the missing levels are named in plain words, bottom to top');
ok(/^Not in this model: 5th floor, 6th floor, 7th floor and roof\./.test(W.missingLevelsLine(MISSING)) && W.missingLevelsLine([]) === '', 'one sentence says what is not in the model, and nothing when nothing is missing');
ok(W.missingLevelRows(MISSING)[0].text === '5th floor' && /no plan of it could be read/.test(W.missingLevelRows(MISSING)[0].why), 'each missing level has its reason, said plainly');
const webSrc = read('src/components/ModelViewer.web.jsx');
ok(/levels,\s*notDrawn,\s*scaleNote,\s*typical,\s*onLevelChange/.test(webSrc) && /missingLine \|\| notWhole \? 'This is not the whole building'/.test(webSrc) && /This is not the whole building/.test(webSrc) && /missingView\}/.test(webSrc), 'the viewer takes the missing levels, says so above the building');

ok(/levels=\{track\.levels\}/.test(read('app/projects/[id]/plan-tools.jsx')), 'the plan-tools screen passes the track levels to the viewer');

// WHAT THE MODEL LEAVES OUT ON PURPOSE (a layerless set has no walls): said plainly, never a "whole building"
const NOT_DRAWN = [{ kind: 'wall', what: 'Walls', why: 'these drawings have no wall layers, so no wall is read from them' }];
ok(W.notDrawnLines(NOT_DRAWN)[0] === 'Walls are not drawn: these drawings have no wall layers, so no wall is read from them.' && W.notDrawnLines([]).length === 0 && W.notDrawnLines(undefined).length === 0 && W.notDrawnLines([{ what: 'Walls' }]).length === 0, 'a kind left out is said as "Walls are not drawn: <why>."');
ok(W.notDrawnLines([{ kind: 'structure', what: 'Posts, beams and braces', why: 'no structural drawing was read into this model' }])[0].startsWith('Posts, beams and braces are not drawn'), 'a plural kind takes "are"');
ok(W.whatIsHere(['stair', 'stair treads', 'area label']) === 'What you can see: stairs and the room names the plans print.' && W.whatIsHere([]) === '', 'what IS in the model is said too');
ok(!/walls/.test(W.whatIsHere(['stair'])) && /walls/.test(W.whatIsHere(['wall', 'stair'])), 'walls are named as seen only when the model holds some');
ok(W.legendRows(new Map([['area label', '#abc']])).length === 0 && W.legendRows(new Map([['wall', '#abc'], ['area label', '#abc']])).length === 1, 'a printed-area box is not painted, so the legend has no colour row for it (its words are on the picture)');
ok(/no wall layers/.test('x') === false && /table, not on the room/.test(W.whyText('the figure is printed in the apartment table, which has no position in the room: not drawn')), 'the table-figure refusal is plain');
ok(/notDrawn=\{track\.notDrawn\}/.test(read('app/projects/[id]/plan-tools.jsx')) && /notDrawnShort\(notDrawn, view\.floor\)/.test(webSrc) && /notDrawnLines\(notDrawnNow\.always\)/.test(webSrc) && /notDrawnLines\(notDrawnNow\.more\)/.test(webSrc) && /whatIsHere\(/.test(webSrc), 'the screen hands what is not drawn to the viewer, which says it above the building');

ok(W.whatIsHere(['column', 'stair']) === 'What you can see: columns and stairs.' && !/post|wall/.test(W.whatIsHere(['column', 'stair', 'area label'])), 'only what is really there is said to be seen');
ok(!/Not in this model[^\n]*per level/.test(webSrc) && !/\{missingRows\.map\(\(r\) => \(\s*<Text key=\{r\.text\}/.test(webSrc) && /Not in this model, \$\{r\.text\}/.test(webSrc), 'the card says the missing levels once; each level\'s reason is under More detail');
ok(/^Not in this model: 5th floor, 6th floor, 7th floor and roof\. The drawings show these floors\./.test(W.missingLevelsLine(MISSING)) && !/could not be read in/.test(W.missingLevelsLine(MISSING)), 'the one line does not claim a reason that is not true of every level');

ok(W.tappedLine('Room area', 'FLOOR_5', 'typical floor - drawn once, shown on floors 5, 6, 7') === 'Room area, 5th floor. Typical floor - drawn once, shown on floors 5, 6, 7.' && W.tappedLine('Room area', 'FLOOR_2') === 'Room area, 2nd floor', 'a part on a typical floor says it is drawn once and shown on each');
ok(/typical=\{track\.typical\}/.test(read('app/projects/[id]/plan-tools.jsx')) && /tapSentence\(ex, part\.name, inchesWords, \{ noWindows \}\)/.test(webSrc) && /share one plan|typical\.map|Array\.isArray\(typical\)/.test(webSrc), 'the viewer says which floors share one plan and says so on a tap');
ok(/if \(!litKinds \|\| !litKinds\.has\(MARKED\)\) return;/.test(scene) && /new THREE\.Points\(/.test(scene) && /unpick\(\); dropMarks\(\);/.test(scene), 'anchor spots wear a mark of one size only while their colour is lit, and the marks go with the building');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
