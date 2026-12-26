// Run: node src/components/modelViewerLook.test.cjs
// How the 3D building LOOKS, as pure parts: which look each part gets from its kind and status (a door only from a part whose
// kind is "door"), the lighter-walls note, the room names, fitting a floor to the picture, room names that never pile on each
// other, and what a tap on a part says. Plus the wiring in the viewer, and the counts read straight out of the invented model file.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('../utils/esmHarness.cjs');
const L = loadEsm('src/components/modelViewerLook.js');
const W = loadEsm('src/components/modelViewerWords.js');
const T = loadEsm('src/components/modelViewerTour.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// ── which look a part gets ─────────────────────────────────────────────────────────────────────────────────────────────
const st = (x, mat) => L.partStyle(x, mat);
ok(st({ kind: 'wall', status: 'typed' }).style === 'wall' && st({ kind: 'wall', status: 'untyped' }).style === 'wall', 'a typed wall and an untyped wall are the same calm solid wall');
ok(st({ kind: 'wall', status: 'unproven' }).style === 'wall_light' && st({ kind: 'wall', status: 'unproven' }).legendKind === 'lighter wall', 'an unproven wall is the lighter wall');
ok(st({ kind: 'wall', status: 'typed' }, 'wall_read').style === 'wall_light', 'the material "wall_read" is the lighter wall too');
ok(st({ kind: 'wall', status: 'window' }, 'window').style === 'window' && st({ kind: 'window' }).style === 'window', 'a wall piece whose status is "window" is glass');
ok(st({ kind: 'door', width_in: 36 }).style === 'door' && st({ kind: 'door' }).legendKind === 'door', 'a part of kind "door" is a door');
ok(st({ kind: 'opening', width_in: 48 }).style === 'opening' && st({ kind: 'opening' }).legendKind === 'opening', 'a part of kind "opening" is an opening');
// A DOOR IS NEVER MADE FROM ANYTHING BUT A PART OF KIND "door": a gap, a window, a wall, a plain material called door-ish are not doors.
const notDoors = [{ kind: 'opening' }, { kind: 'wall', status: 'window' }, { kind: 'wall', status: 'typed', label: 'door' }, { kind: 'wall', status: 'untyped', tag: 'D1' },
  { kind: 'area label', label: 'area DOOR' }, { kind: 'window' }, { kind: 'stair' }];
ok(notDoors.every((x) => st(x).style !== 'door' && st(x).legendKind !== 'door'), 'a gap, a window, a wall that is labelled "door", an area named "door": none of them is painted or counted as a door');
ok(st({ kind: 'area label' }).style === 'area' && st({ kind: 'stair' }).style === 'stair' && st({ kind: 'stair treads' }).style === 'stair treads', 'areas, stairs and tread lines keep their own looks');
ok(st({ kind: 'shear wall' }).style === 'other' && st({ kind: 'beam' }).style === 'other' && st({ class: 'slab' }).style === 'other', 'a structural kind keeps the colour the model gave it');
ok(st({}, 'wall').style === 'wall' && st({}, 'wall_untyped').style === 'wall', 'an OLD model (no kind, only a wall material) still opens with the wall look');
ok(Object.keys(L.LOOK).every((k) => /^#[0-9A-F]{6}$/i.test(L.LOOK[k].side) && /^#[0-9A-F]{6}$/i.test(L.LOOK[k].top)), 'every look is a real colour');
const lum = (hex) => { const n = parseInt(hex.slice(1), 16); return 0.2126 * (n >> 16) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255); };
ok(lum(L.LOOK.wall.top) < lum(L.LOOK.wall.side) - 100 && lum(L.LOOK.wall_light.top) < lum(L.LOOK.wall_light.side) - 60, 'a wall top is much darker than its side: the plan reads from above');
ok(lum(L.LOOK.wall_light.side) > lum(L.LOOK.wall.side), 'a lighter wall is lighter');
ok(L.LOOK.door.side !== L.LOOK.wall.side && L.LOOK.door.side !== L.LOOK.opening.side && L.LOOK.window.opacity < 1 && L.LOOK.wall.opacity === 1, 'doors have a colour of their own, windows are glass, walls are solid');

// ── the lighter-walls note ──────────────────────────────────────────────────────────────────────────────────────────────
ok(L.LIGHTER_WALLS_LEGEND === 'Lighter walls: read from the drawing, length not confirmed', 'the legend line is the words the operator asked for');
ok(L.lighterNote(0) === '' && L.lighterNote(38) === 'Lighter walls: read from the drawing, length not confirmed. 38 on this floor.' && L.lighterNote(1, 'in the building').endsWith('1 in the building.'), 'the note says it only when there are lighter walls, with the real count');
ok(W.legendRows(new Map([['wall', '#eee'], ['lighter wall', '#fff'], ['door', '#f60'], ['window', '#9ad'], ['opening', '#fc3']])).map((r) => r.label).join('|')
  === `Walls|${L.LIGHTER_WALLS_LEGEND}|Windows|Doors|Openings in walls (no door drawn)`, 'the legend names walls, the lighter walls with their words, windows, doors and openings');

// ── room names ──────────────────────────────────────────────────────────────────────────────────────────────────────────
ok(L.roomName({ tag: '1A', label: 'area 1A' }) === '1A' && L.roomName({ label: 'area MECHANICAL ROOM' }) === 'Mechanical room' && L.roomName({ label: 'area Corridor' }) === 'Corridor', 'a room name is the apartment tag, or the printed words');
ok(L.roomName({ label: 'area' }) === '' && L.roomName({}) === '' && L.roomName(null) === '', 'a label with no words has no name: nothing is invented');
ok(L.roomName({ label: `area ${'LONGNAME '.repeat(6)}` }).length <= 22, 'a very long name is cut');

// ── the opening floor ───────────────────────────────────────────────────────────────────────────────────────────────────
ok(L.openingFloor(['FLOOR_1', 'FLOOR_2']) === 'FLOOR_1' && L.openingFloor(['FLOOR_1']) === 'FLOOR_1' && L.openingFloor([]) === null, 'a building opens on its lowest floor, a one-floor building on its floor');

// ── fitting a floor to the picture ──────────────────────────────────────────────────────────────────────────────────────
const vfov = (40 * Math.PI) / 180;
const box = { min: { x: 0, y: 0, z: 0 }, max: { x: 114, y: 10, z: 84 } };
const centre = { x: 57, y: 5, z: 42 };
const dirN = (() => { const k = 0.8, a = 0.72; const x = k * Math.sin(a), z = k * Math.cos(a); const n = Math.sqrt(x * x + 1 + z * z); return { x: x / n, y: 1 / n, z: z / n }; })();
// the check does the camera by hand: project every corner and see how much of the picture the box takes
function spread(dist, aspect, d) {
  const th = Math.tan(vfov / 2), tw = th * aspect;
  let rx = d.z, rz = -d.x; const rn = Math.hypot(rx, rz); rx /= rn; rz /= rn;
  const ux = d.y * rz, uy = d.z * rx - d.x * rz, uz = -d.y * rx;
  let mx = 0, my = 0;
  for (const p of L.boxCorners(box)) {
    const dx = p.x - centre.x, dy = p.y - centre.y, dz = p.z - centre.z;
    const depth = dist - (dx * d.x + dy * d.y + dz * d.z);
    mx = Math.max(mx, Math.abs(dx * rx + dz * rz) / depth / tw);
    my = Math.max(my, Math.abs(dx * ux + dy * uy + dz * uz) / depth / th);
  }
  return Math.max(mx, my);
}
for (const aspect of [1.6, 0.75, 0.45]) {
  const dist = L.fitDistance(L.boxCorners(box), centre, dirN, vfov, aspect, 0.9);
  const s = spread(dist, aspect, dirN);
  ok(Math.abs(s - 0.9) < 0.01, `a floor fills 90% of a ${aspect} picture (measured ${(s * 100).toFixed(1)}%)`);
  ok(spread(dist * 0.9, aspect, dirN) > 0.9 && spread(dist * 1.3, aspect, dirN) < 0.75, `CONTROL (${aspect}): nearer is cropped, farther leaves it small`);
}

// ── what a tap says ─────────────────────────────────────────────────────────────────────────────────────────────────────
const feet = (n) => (n === 36 ? '3 ft' : `${n} in`);
const door = W.tapSentence({ kind: 'door', width_in: 36, swing: 'drawn', level: 'FLOOR_2', sheet: 'A-102.00', height_confirmed: false }, 'Door', feet);
ok(door === 'Door, 2nd floor. Its size was not read. The open door is shown the way the drawing draws it. Drawing A-102.00.', `a door: what it is, that a width measured off the lines is no size, which floor, what the leaf shows, which drawing ("${door}")`);
const gap = W.tapSentence({ kind: 'opening', width_in: 48, level: 'FLOOR_2', sheet: 'A-102.00' }, 'Opening', feet);
ok(/^Opening in a wall, 2nd floor\. No door is drawn here\. Its size was not read\. Drawing A-102\.00\.$/.test(gap) && !/\bdoor is shown|^Door/i.test(gap), `a gap says it is an opening and that no door is drawn ("${gap}")`);
ok(/^Window, 2nd floor\. Its size was not read\. The window was read from lines, so check it on the drawing\. Drawing A-102\.00\.$/.test(W.tapSentence({ kind: 'wall', status: 'window', level: 'FLOOR_2', sheet: 'A-102.00' }, 'Wall', feet)), 'a window piece says it is a window, and to check it');
ok(/^Wall of type W1, 1st floor\. Drawing A-101\.00\.$/.test(W.tapSentence({ kind: 'wall', status: 'typed', wall_type: 'W1', level: 'FLOOR_1', sheet: 'A-101.00' }, 'Wall', feet)), 'a typed wall says its type');
ok(/Its type is not stated\./.test(W.tapSentence({ kind: 'wall', status: 'untyped', level: 'FLOOR_1', sheet: 'A-101.00' }, 'Wall', feet)), 'an untyped wall says its type is not stated');
const light = W.tapSentence({ kind: 'wall', status: 'unproven', level: 'FLOOR_3', sheet: 'A-103.00' }, 'Wall', feet);
ok(/Lighter wall: read from the drawing, length not confirmed\./.test(light) && /Drawing A-103\.00\.$/.test(light), 'a lighter wall says why it is lighter, and the drawing');
ok(!/Door/.test(W.tapSentence({ kind: 'wall', status: 'untyped', tag: 'D1', label: 'door' }, 'Wall', feet)), 'nothing but kind "door" is ever called a door in a tap');
ok(W.tapSentence({ kind: 'beam', level: 'FLOOR_2', sheet: 'S-102.00' }, 'Beam', feet) === 'Beam, 2nd floor. Drawing S-102.00.' && W.tapSentence({ kind: 'beam', level: 'FLOOR_2' }, 'Beam', feet) === 'Beam, 2nd floor.', 'other parts keep their words and gain the drawing when the model names one');
ok(W.tapSentence({ kind: 'door', level: 'FLOOR_5', typical_note: 'typical floor - drawn once, shown on floors 5, 6, 7' }, 'Door', feet).includes('Typical floor - drawn once, shown on floors 5, 6, 7.'), 'a typical-floor part still says so');
ok(W.tapSentence({ kind: 'door' }, 'Door', feet) === 'Door. Its size was not read.' && W.tapSentence({ kind: 'door', size_w_in: 'x' }, 'Door', feet) === 'Door. Its size was not read.' && !/undefined|null|NaN/.test(W.tapSentence({ kind: 'door', width_in: null, level: null, sheet: null }, 'Door', feet)), 'a door with nothing known says so: no width, floor or sheet is made up');

// ── the tour counts only what the model holds ──────────────────────────────────────────────────────────────────────────
const cm = (o) => new Map(Object.entries(o));
ok(T.partsLine(cm({ wall: 40, door: 6, window: 6, column: 6 })) === 'walls, doors, windows and columns', 'a floor caption names walls, doors, windows and columns from the parts of those kinds (a column is never a wall)');
ok(!/door/.test(T.partsLine(cm({ wall: 40, opening: 3 }))) && T.partsLine(cm({ opening: 3 })) === 'openings', 'openings are openings: never doors');

// ── the counts, from the invented model file itself ────────────────────────────────────────────────────────────────────
function glbNodes(file) {
  const b = fs.readFileSync(file);
  const len = b.readUInt32LE(12);
  const j = JSON.parse(b.slice(20, 20 + len).toString('utf8'));
  return j.nodes.filter((n) => n.mesh != null).map((n) => n.extras || {});
}
const FIX = path.join(ROOT, 'scripts', 'fixtures', 'plan_tools_model_v3.glb');
const nodes = glbNodes(FIX);
const tally = {};
for (const x of nodes) { const k = L.partStyle(x).legendKind; tally[k] = (tally[k] || 0) + 1; }
ok(tally.door === nodes.filter((x) => x.kind === 'door').length && tally.door === 6, `doors in the file = doors the viewer counts (${tally.door})`);
ok(tally.window === nodes.filter((x) => x.status === 'window').length && tally.window === 6, `windows in the file = windows counted (${tally.window})`);
ok(tally['lighter wall'] === nodes.filter((x) => x.status === 'unproven').length && tally['lighter wall'] === 6, `lighter walls in the file = lighter walls counted (${tally['lighter wall']})`);
ok(tally.wall === nodes.filter((x) => x.kind === 'wall' && (x.status === 'typed' || x.status === 'untyped')).length && tally.opening === 3, `walls and openings counted from the file (${tally.wall} walls, ${tally.opening} openings)`);
ok(nodes.filter((x) => x.kind === 'door').every((x) => x.swing === 'drawn' && x.width_in > 0 && x.sheet && x.level), 'every door in the fixture follows the contract (width, swing "drawn", sheet, level)');
// OLD models still open: the first fixture has no kind at all
const OLD = glbNodes(path.join(ROOT, 'scripts', 'fixtures', 'plan_tools_model.glb'));
ok(OLD.length > 0 && OLD.every((x) => !['door', 'window', 'opening', 'wall_light'].includes(L.partStyle(x, 'whatever').style)) && OLD.some((x) => L.partStyle(x).style === 'wall'), 'the older fixture (classes, no kinds, no doors) is read as before: its walls are walls and nothing in it becomes a door or a window');

// ── the viewer is wired to all of it (the picture is modelViewerScene.js, the buttons and the words ModelViewer.web.jsx) ───────────
const web = read('src/components/ModelViewer.web.jsx');
const scene = read('src/components/modelViewerScene.js');
const code = web.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
ok(/openingFloor\(floors\)/.test(scene) && /floor: opens \}/.test(scene) && /viewRef\.current = ctl\.first/.test(web), 'the building opens on one floor');
ok(/type: 'reset', floor: openFloorRef\.current/.test(web), '"Start over" goes back to that floor, not to a heap of every floor');
ok(/mergeParts\(/.test(scene) && /pickPart\(/.test(scene), 'the parts of a floor are one shape, and a tap finds its part in it');
ok(/partStyle\(x, p\.matName\)/.test(scene) && /paintOf\(/.test(scene), 'the look is chosen from the part\'s kind and status');
ok(/drawnStyle = \(pt\) => pt\.style !== 'area' && pt\.style !== 'apartment'/.test(scene) && /roomName\(pt\.extras\)/.test(scene) && /nameTags\(cands\)/.test(scene), 'a printed-area box is not drawn; its name is (apartments first)');
ok(/lighterLine/.test(web) && !/lighterLine[^\n]*more/i.test(web) && web.lastIndexOf('lighterView}') < web.lastIndexOf('{waysView}') && /\{beside && !wide \? null : lighterView\}/.test(web) && /\{wide \? null : lighterView\}/.test(web), 'the lighter-walls note is on the first screen in every layout, above everything folded away');
ok((web.match(/\{stageView\}/g) || []).length === 1, 'the picture stands in one place of the tree: turning the phone or making the window narrow never makes it anew');
ok(/LIGHTER_WALLS_LEGEND/.test(read('src/components/modelViewerWords.js')) && !/lighter walls/i.test(code.slice(code.indexOf('const notShownView'))), 'the lighter-walls legend line is in the legend, not folded away under More detail');
ok(/Hide room names/.test(web) && /Show room names/.test(web) && /setNames\(names\)/.test(web), 'room names can be hidden and shown again');
ok(/bestTags\(items, \{ w: W\.w, h: W\.h, blocks: OBSTACLES/.test(scene), 'room names and stair tags are placed together, so none sits on another');
ok(/if \(touch\) dom\.style\.touchAction = SCROLL_UP_DOWN/.test(scene) && /touchAction: touchScreen\(\) \? SCROLL_UP_DOWN : 'none'/.test(web), 'vertical swipes on a phone still scroll the page (#1123 is kept)');
ok(/touches\.length > 1 && e\.cancelable\) e\.preventDefault\(\)/.test(scene), 'two fingers zoom the building and are not taken for a scroll');
ok(/flushSync\(\(\) => \{ setPictureAspect\(a\);/.test(web) && scene.indexOf('on.shape(bestA)') < scene.indexOf('const firstFrame'), 'a phone\'s picture has its shape before the first picture is drawn');

ok(/above_opening === true\) continue;/.test(scene), 'the piece of wall over a door is never counted as a wall (captions, floor counts)');
ok(/^Wall above a door or opening, 2nd floor\./.test(W.tapSentence({ kind: 'wall', above_opening: true, status: 'typed', level: 'FLOOR_2' }, 'Wall', feet)), 'tapping a header says it is over a gap, not a wall');
// ── apartment names, columns, the picture's shape, muted structure ───────────────────────────────────────────────
ok(st({ kind: 'column' }).style === 'column' && st({ kind: 'column' }).legendKind === 'column', 'a column has a look of its own and is not a wall');
ok(st({ kind: 'apartment label' }).style === 'apartment', 'an apartment label is a label, not drawn');
ok(L.apartmentName({ label: '5M,6M,7M' }, 'FLOOR_5') === '5M' && L.apartmentName({ label: '5M,6M,7M' }, 'FLOOR_7') === '7M' && L.apartmentName({ label: '2M' }, 'FLOOR_2') === '2M', 'a printed box "5M,6M,7M" shows only the floor on screen\'s own name');
ok(L.apartmentName({ label: 'APT # 2M' }, 'FLOOR_2') === '2M' && L.apartmentName({ label: '' }, 'FLOOR_2') === '', 'the "APT #" is dropped; an empty label says nothing');
const nt = L.nameTags([
  { text: '2A', cat: 'tag', slot: 1, x: 0, y: 0, z: 0 }, { text: '2A', cat: 'tag', slot: 1, x: 10, y: 0, z: 10 },
  { text: 'Bathroom', cat: 'room', slot: 1, x: 1, y: 0, z: 1 }, { text: 'Bathroom', cat: 'room', slot: 1, x: 5, y: 0, z: 5 }, { text: 'Corridor', cat: 'room', slot: 1, x: 3, y: 0, z: 3 },
]);
ok(nt.filter((t) => t.tier === 0).length === 1 && nt.find((t) => t.tier === 0).x === 5, 'without apartment labels, a tag is the apartment, once, at the middle of its boxes');
ok(L.roomName({ tag: '(label not read whole)' }) === '' && L.roomName({ label: 'area (label not read whole)' }) === '' && L.roomName({ tag: 'LAUNDRY ROOM' }) === 'Laundry room', 'a note between programs is not a room\'s name');
ok(nt.filter((t) => t.text === 'Bathroom').every((t) => t.tier === 2) && nt.find((t) => t.text === 'Corridor').tier === 1, 'a room name printed more than once is zoom-only; one printed once is shown');
const nt2 = L.nameTags([{ text: '1A', cat: 'apartment', slot: 0, x: 0, y: 0, z: 0 }, { text: '1A', cat: 'tag', slot: 0, x: 3, y: 0, z: 3 }]);
ok(nt2.length === 2 && nt2.find((t) => t.tier === 0) && nt2.find((t) => t.tier === 2), 'where apartment labels exist, a room box\'s tag is a room name (zoom-only), not a second apartment');
{
  const bc = L.boxCorners({ min: { x: 0, y: 0, z: 0 }, max: { x: 60, y: 10, z: 40 } });
  const ctr = { x: 30, y: 5, z: 20 }; const dir = (() => { const k = 0.55; const n = Math.hypot(0.3, k, 1); return { x: 0.3 / n, y: k / n, z: 1 / n }; })();
  const A = L.fitAspect(bc, ctr, dir, 40 * Math.PI / 180, 0.92);
  const dA = L.fitDistance(bc, ctr, dir, 40 * Math.PI / 180, A, 0.92); const dTall = L.fitDistance(bc, ctr, dir, 40 * Math.PI / 180, 1000, 0.92);
  ok(A > 0.5 && A < 3 && Math.abs(dA - dTall) / dTall < 0.01, 'the picture shape that fits a floor is the one where width and height both fill');
  ok(L.fitDistance(bc, ctr, dir, 40 * Math.PI / 180, A * 0.8, 0.92) > dTall * 1.02, 'a narrower picture than that would have to back away');
}
ok(/let full = false/.test(scene) && /Show the structure in colour/.test(web) && /setStructure/.test(web), 'structure is quiet by default, with a button to show it in colour');
ok(!/aspectRatio/.test(web) && !/expectRefit/.test(web + scene) && /stageW \|\| winW - 68\) \/ pictureAspect \+ 104/.test(web) && /fitAspect\(uCorners/.test(scene), 'a phone\'s picture has one height for every floor, for All and for the tour: no button moves away from the finger');
ok(/Column\b/.test(W.tapSentence({ kind: 'column', level: 'FLOOR_1', sheet: 'A-101.00' }, 'Column', feet)) && /^Column, 1st floor\. Drawing A-101\.00\.$/.test(W.tapSentence({ kind: 'column', level: 'FLOOR_1', sheet: 'A-101.00' }, 'Column', feet)), 'tapping a column says it is a column and which drawing');
ok(W.legendRows(new Map([['column', '#aaa'], ['wall', '#bbb']])).some((r) => r.label === 'Columns (concrete)'), 'the legend names columns');

ok(/addPointer\(1\)/.test(scene) && /aimPointer\(g\.tag, p, g\.ax, g\.ay\)/.test(scene), 'every name on the picture has a line to a dot on the place it names');
ok(/Zoom in for more names\./.test(scene) && /Some names do not fit\./.test(scene) && /names-note/.test(scene) && !/ named\. Zoom/.test(scene), 'when not every home\'s name fits the picture says so, with no figure to puzzle over, and asks for a zoom only while there is one');
ok(/tagUnder\(px, py\)/.test(scene) && scene.indexOf('tagUnder(px, py)') < scene.indexOf('let hit = partUnder(') && /nameSentence\(hit\.name\)/.test(web), 'a tap on a name is answered for that name, before anything behind it is looked for');
ok(/if \(!e\.ctrlKey && !e\.metaKey\) return;\s*\n\s*e\.preventDefault\(\)/.test(scene) && /Hold Ctrl and roll the wheel/.test(web), 'the wheel is the page\'s both ways; with Ctrl it zooms, and the words say so');
ok(/labelShort/.test(scene) && /slimStack = W\.w < 600;/.test(scene) && !/slimStack = /.test(scene.slice(scene.indexOf('const placeLabels'), scene.indexOf('let sides'))), 'beside a stack on a small picture the floor names are short, and long or short is never changed while it moves');
ok(/camera\.updateMatrixWorld\(\);\s*\n[^\n]*placeLabels\(\);\s*\n\s*placeNames\([^)]*\);/.test(scene), 'the camera\'s matrix is refreshed BEFORE names are placed (three only does it inside render, so names were a frame late)');
ok(/OBSTACLES\.push/.test(scene) && /note: true/.test(scene), 'no name sits under the floor\'s name, a card or the apartments note');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
