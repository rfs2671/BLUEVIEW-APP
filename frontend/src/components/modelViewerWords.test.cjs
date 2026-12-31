// Run: node src/components/modelViewerWords.test.cjs
// The 3D viewer's plain words: floor names, legend, and the "not shown" line.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const W = loadEsm('src/components/modelViewerWords.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// floors
const names = ['FLOOR_1', 'FLOOR_2', 'FLOOR_3', 'FLOOR_4', 'FLOOR_11', 'FLOOR_12', 'FLOOR_21', 'MEZZANINE', 'ROOF', 'CELLAR', '3'].map(W.floorName);
ok(names.join('|') === '1st floor|2nd floor|3rd floor|4th floor|11th floor|12th floor|21st floor|Mezzanine|Roof|Cellar|3rd floor', `floor names: ${names.join(', ')}`);
ok(W.floorName(null) === 'Floor not stated' && W.floorName('GARAGE_LEVEL') === 'Garage level', 'no floor, and an unknown floor keeps its own words');

// legend: only what is present, plain words, matching colours, no duplicates
const found = new Map([['wall', '#9e9ea8'], ['shear wall', '#d92626'], ['structural post', '#1a40cc'], ['plumbing stack', '#26a640'], ['hold-down zone', '#bf1a80']]);
const rows = W.legendRows(found);
ok(rows.map((r) => r.label).join('|') === 'Walls|Shear walls (extra-strong walls)|Posts|Anchor spots (where walls are tied down)|Pipes going up through floors', `legend rows: ${rows.map((r) => r.label).join(' | ')}`);
ok(rows[1].color === '#d92626', 'a row carries the colour the model draws it in');
ok(W.legendRows(new Map()).length === 0, 'an empty model has no legend');
ok(W.legendRows(new Map([['post', '#111111'], ['structural post', '#222222']])).length === 1, 'two names for one thing are one row');
ok(W.legendRows(new Map([['gizmo', '#123456']]))[0].label === 'Gizmo', 'a kind nobody listed is still shown, in its own words');

// a floor's kinds in words
ok(W.kindWords(['door', 'wall', 'lighter wall', 'area label', 'stair treads']).join() === 'walls,doors,stairs' && W.kindWords(null).length === 0, 'the kinds of a floor in words, each once, labels left out');
ok(W.andWords(['a', 'b', 'c']) === 'a, b and c' && W.andWords(['a']) === 'a' && W.andWords([]) === '', 'a list in words');

// what was left out: one figure a kind, the parts of the building before the printed names
const mixed = W.notShownLine([{ what: '4 room label on A-1', why: 'x' }, { what: '200 column on A-1', why: 'x' }, { what: '79 column on A-2', why: 'x' }]);
ok(/\(279 columns, 4 room labels\)/.test(mixed), `279 columns are not hidden behind room labels: ${mixed}`);
ok(W.whyText('no model of this kind: the sheet does not register to the base plan') === 'we could not line this drawing up with the floors under it', 'a roof that could not be lined up says so, not that roofs are never drawn');
ok(!/slab/.test(W.whyText('the run is below the slab')), '"below the slab" is said in plain words');

// a server that says its reasons in plain words itself marks the row: its words stand as they are, and are not guessed again
const own = 'the app could not prove one scale for this sheet, so nothing on it can be measured';
ok(W.notShownRows([{ what: '3 beam on S-1', why: own, plain: true }])[0].why === own && W.notShownRows([{ what: '3 beam on S-1', why: own }])[0].why !== own, 'plain words of the server are shown as written');
ok(W.missingLevelRows([{ level: 'ROOF', label: 'Roof', why: `${own}.`, plain: true }])[0].why === own, 'and so for a floor that is missing');

// where a part was read
const inch = (n) => `${n} in`;
ok(W.sheetWords({ sheet: 'A-103.00', label: 'S-104.00 beam', kind: 'beam' }) === 'Read from drawing S-104.00 and placed on the floor plan, drawing A-103.00.', 'a beam names the structural drawing it was read from, and the plan it stands on');
ok(W.sheetWords({ sheet: 'A-103.00', read_sheet: 'S-104.00', kind: 'beam' }) === W.sheetWords({ sheet: 'A-103.00', label: 'S-104.00 beam' }), 'the same when the model says it outright');
ok(W.sheetWords({ sheet: 'A-101.00', label: 'Kitchen' }) === 'Drawing A-101.00.' && W.sheetWords({}) === '' && W.sheetWords({ sheet: 'A-101.00', label: 'A-101.00 wall' }) === 'Drawing A-101.00.', 'one drawing is one drawing; a room name is not one');
for (const t of ['W1', 'P2', 'P1A', 'W-1', 'furring', 'untyped']) {
  ok(W.sheetWords({ sheet: 'A-101.00', label: `${t} wall`, kind: 'wall', wall_type: t }) === 'Drawing A-101.00.', `a wall of type ${t} is read from its own plan: its type is never taken for a drawing`);
}
ok(W.sheetWords({ sheet: 'A-101.00', label: 'SW1 (shear wall)', kind: 'shear wall' }) === 'Drawing A-101.00.' && W.sheetWords({ sheet: 'A-101.00', label: 'HD4 post', kind: 'post' }) === 'Drawing A-101.00.' && /^Read from drawing S101 /.test(W.sheetWords({ sheet: 'A-1', label: 'S101 post', kind: 'post' })), 'a mark on a post or a strong wall is not a drawing either; a drawing number is');
ok(W.nameSentence({ text: '3A', apartment: true, level: 'FLOOR_3', sheet: 'A-103.00' }) === 'Apartment 3A, 3rd floor. Drawing A-103.00.', 'a tap on a home\'s name answers for that home');
ok(/^Refuse rm, 1st floor\. The drawing prints this name here\. The room itself can be right beside it\./.test(W.nameSentence({ text: 'Refuse rm', level: 'FLOOR_1', sheet: 'A-101.00' })), 'a room\'s name is where the drawing prints it, which can be outside the room');
const tap = (x, n) => W.tapSentence(x, n, inch);
ok(/A doorway through it may not be shown\./.test(tap({ kind: 'shear wall', level: 'FLOOR_1' }, 'Shear wall')) && !/doorway/.test(tap({ kind: 'column' }, 'Column')), 'a strong wall is drawn solid, and says a doorway may be missing from it');
ok(/height is not confirmed/.test(tap({ kind: 'shear wall', height_confirmed: false, z_top_ft: 10 }, 'Shear wall')) && /height is not confirmed/.test(tap({ kind: 'structural post', height_confirmed: false, z_top_ft: 10 }, 'Post')) && /height is not confirmed/.test(tap({ kind: 'column', height_confirmed: false }, 'Column')), 'every standing part whose height is not confirmed says so');
ok(/^Pipe, 2nd floor\./.test(tap({ kind: 'plumbing stack', level: 'FLOOR_2' }, 'Plumbing stack')) && /^Floor framing/.test(tap({ kind: 'joist bay' }, 'Joist bay 1')), 'pipes and floor framing in plain words');
ok(/Only its outline is drawn/.test(tap({ kind: 'beam', z_top_ft: null, height_confirmed: false }, 'Beam')) && !/not confirmed/.test(tap({ kind: 'beam', z_top_ft: null, height_confirmed: false }, 'Beam')), 'a beam that is an outline on the floor has no height to confirm');

// the not-shown line
ok(W.notShownLine([]) === '' && W.notShownLine(null) === '', 'nothing left out: no line at all');
const refused = [
  { what: '3 beam on S-104', why: 'the outline is not convex' },
  { what: '1 shear wall on S-105', why: 'no model of this kind of element exists' },
  { what: '2 hold-down zone', why: 'the sheet does not register to the base plan: x' },
];
const line = W.notShownLine(refused);
ok(line === 'Some parts are not shown yet (3 beams, 2 anchor spots, 1 shear wall).', `one calm line: ${line}`);
const detail = W.notShownRows(refused).map((r) => `${r.text}: ${r.why}`).join('\n');
ok(/^3 beams \(drawing S-104\): the shape is too complicated to draw yet$/m.test(detail), 'the detail names the drawing and a plain reason');
ok(!/convex|register|sheet|base plan|element/.test(detail), 'no drawing jargon in the detail');
ok(W.tappedLine('Beam', 'FLOOR_2') === 'Beam, 2nd floor', 'a tapped part says which floor');

// floor order: by height from the model, never by name (588: the mezzanine is above the 4th floor)
const lv588 = ['ROOF', 'FLOOR_2', 'MEZZANINE', 'FLOOR_4', 'FLOOR_1', 'FLOOR_3'];
const elev588 = new Map([['FLOOR_1', 33.37], ['FLOOR_2', 43.37], ['FLOOR_3', 53.37], ['FLOOR_4', 63.37], ['MEZZANINE', 73.37], ['ROOF', 83.37]]);
const want588 = 'FLOOR_1|FLOOR_2|FLOOR_3|FLOOR_4|MEZZANINE|ROOF';
ok(W.orderFloors(lv588, elev588).join('|') === want588, 'with heights: 588 floors bottom to top');
ok(W.orderFloors(lv588, null).join('|') === want588, 'without heights: building order puts the mezzanine after the 4th floor');
ok(W.orderFloors(['BULKHEAD', 'ROOF', 'FLOOR_2', 'CELLAR', 'FLOOR_1'], new Map()).join('|') === 'CELLAR|FLOOR_1|FLOOR_2|ROOF|BULKHEAD', 'cellar, floors, roof, bulkhead');
ok(W.orderFloors(['A', 'B'], new Map([['A', 20], ['B', 10]])).join('|') === 'B|A', 'heights beat names');

// a wall whose tag is not settled says what the takeoff says of it, and is never named as that type
const asked = W.tapSentence({ kind: 'wall', status: 'ambiguous', level: 'FLOOR_2', type_note: 'tagged 2, being asked: drawn thickness differs from the legend' }, 'w', null);
ok(/Tagged 2, being asked: drawn thickness differs from the legend\./.test(asked) && !/Wall of type/.test(asked), 'a wall being asked about says so');
const typed = W.tapSentence({ kind: 'wall', status: 'typed', wall_type: '2', level: 'FLOOR_2' }, 'w', null);
ok(/^Wall of type 2/.test(typed) && !/being asked/.test(typed), 'a settled wall says its type');
ok(/Its type is not stated\./.test(W.tapSentence({ kind: 'wall', status: 'untyped', level: 'FLOOR_2' }, 'w', null)), 'a wall with no tag says its type is not stated');

// the viewers
const web = read('src/components/ModelViewer.web.jsx');
const scene = read('src/components/modelViewerScene.js');
for (const w of ['All floors', 'Turn left', 'Turn right', 'Zoom in', 'Zoom out', 'Start over', 'What the colours mean', 'More detail', 'Try again', 'Loading the building']) {
  ok(web.includes(w), `the viewer says "${w}"`);
}
ok(!/\bGLB\b|glyph|registration|hold-down|\bbasis\b/i.test(web.replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, '').replace(/import[^\n]*\n/g, '')), 'no jargon on the viewer screen');
ok(/fontSize: (1[6-9]|2\d)/.test(web) && !/fontSize: (\d|1[0-5])\b/.test(web), 'no text under 16');
ok(!/minHeight: (\d|[1-3]\d|4[0-7])\b/.test(web.replace(/keyRow: \{[^}]*\}/, '')), 'touch targets are 48 or more (the line of counts under the picture is not a button)');
ok(/forceContextLoss/.test(scene) && /controls\.dispose\(\)/.test(scene) && /renderer\.dispose\(\)/.test(scene) && /for \(const g of geos\) g\.dispose\(\)/.test(scene) && /if \(ctl\) ctl\.dispose\(\)/.test(web), 'GPU resources are released on unmount');
ok(/MAX_PIXEL_RATIO = 1\.5/.test(scene), 'pixel ratio is capped for a mid phone');
const native = read('src/components/ModelViewer.jsx');
ok(/The 3D building did not open/.test(native) && /title="Try again"/.test(native) && /title="Open in the browser"/.test(native) && !/fontSize: 1[0-5]\b/.test(native), 'the phone app opens the building itself, and when it cannot it says so with two ways on');

// ── a sheet of two trades, "SP/SD-004.00", is named whole ──────────────────
for (const n of ['SD-00', 'SP/SD-00']) {
  const row = (k, on) => ({ kind: 'sprinkler run', what: `Sprinkler lines on the ${on} floor`, why: `${n}${k}.00 was not lined up` });
  const said = W.notDrawnLines([row(4, '2nd'), row(5, '3rd')]);
  ok(said.length === 1 && said[0].endsWith(`: ${n}4.00 and ${n}5.00 was not lined up.`), `two floors are one line that names both drawings: ${said}`);
  ok(W.sheetWords({ sheet: 'A-101.00', label: `${n}4.00 pipe`, kind: 'sprinkler run' }) === `Read from drawing ${n}4.00 and placed on the floor plan, drawing A-101.00.`, `${n}4.00 pipe was read from ${n}4.00`);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
