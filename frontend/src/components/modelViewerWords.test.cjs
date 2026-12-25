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
ok(names.join('|') === '1st floor|2nd floor|3rd floor|4th floor|11th floor|12th floor|21st floor|Mezzanine|Roof|Basement|3rd floor', `floor names: ${names.join(', ')}`);
ok(W.floorName(null) === 'Floor not stated' && W.floorName('GARAGE_LEVEL') === 'Garage level', 'no floor, and an unknown floor keeps its own words');

// legend: only what is present, plain words, matching colours, no duplicates
const found = new Map([['wall', '#9e9ea8'], ['shear wall', '#d92626'], ['structural post', '#1a40cc'], ['plumbing stack', '#26a640'], ['hold-down zone', '#bf1a80']]);
const rows = W.legendRows(found);
ok(rows.map((r) => r.label).join('|') === 'Walls|Shear walls (extra-strong walls)|Posts|Anchor spots (where walls are tied down)|Pipes going up through floors', `legend rows: ${rows.map((r) => r.label).join(' | ')}`);
ok(rows[1].color === '#d92626', 'a row carries the colour the model draws it in');
ok(W.legendRows(new Map()).length === 0, 'an empty model has no legend');
ok(W.legendRows(new Map([['post', '#111111'], ['structural post', '#222222']])).length === 1, 'two names for one thing are one row');
ok(W.legendRows(new Map([['gizmo', '#123456']]))[0].label === 'Gizmo', 'a kind nobody listed is still shown, in its own words');

// the not-shown line
ok(W.notShownLine([]) === '' && W.notShownLine(null) === '', 'nothing left out: no line at all');
const refused = [
  { what: '3 beam on S-104', why: 'the outline is not convex' },
  { what: '1 shear wall on S-105', why: 'no model of this kind of element exists' },
  { what: '2 hold-down zone', why: 'the sheet does not register to the base plan: x' },
];
const line = W.notShownLine(refused);
ok(line === 'Some parts are not shown yet (3 beams, 1 shear wall, 2 anchor spots).', `one calm line: ${line}`);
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
for (const w of ['All floors', 'Turn left', 'Turn right', 'Zoom in', 'Zoom out', 'Start over', 'What the colours mean', 'More detail', 'Try again', 'Loading the building']) {
  ok(web.includes(w), `the viewer says "${w}"`);
}
ok(!/\bGLB\b|glyph|registration|hold-down|\bbasis\b/i.test(web.replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, '').replace(/import[^\n]*\n/g, '')), 'no jargon on the viewer screen');
ok(/fontSize: (1[6-9]|2\d)/.test(web) && !/fontSize: (\d|1[0-5])\b/.test(web), 'no text under 16');
ok(!/minHeight: (\d|[1-3]\d|4[0-7])\b/.test(web.replace(/minHeight: 36/, '')), 'touch targets are 48 or more (the legend rows are not buttons)');
ok(/forceContextLoss/.test(web) && /controls\.dispose\(\)/.test(web) && /renderer\.dispose\(\)/.test(web) && /geometry\.dispose/.test(web), 'GPU resources are released on unmount');
ok(/MAX_PIXEL_RATIO = 1\.5/.test(web), 'pixel ratio is capped for a mid phone');
const native = read('src/components/ModelViewer.jsx');
ok(/web browser/.test(native) && /Send the 3D file/.test(native) && /minHeight: 52/.test(native) && !/fontSize: 1[0-5]\b/.test(native), 'the phone version says so in plain words, offers the file, is big enough');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
