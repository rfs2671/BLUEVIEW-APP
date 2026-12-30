// Run: node src/utils/sleeveRisers.test.cjs
// "Add an electric riser" on the sleeve drawing: a tap is the place it looks like, the distances are the server's own, and the words are plain and true.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const R = loadEsm('src/utils/sleeveRisers.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const FIX = JSON.parse(read('scripts/fixtures/sleeve_drawing.json'));
const MAP = FIX.map;
const ZERO = { ...MAP, rulers: { kind: 'zero', at_pt: [100, 400], y_up: true } };

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const near = (a, b, by = 0.02) => Math.abs(a - b) <= by;
const at2 = (a, b, by) => !!a && near(a[0], b[0], by) && near(a[1], b[1], by);

ok(R.feetWords(82.667) === '6\'-10 3/4"' && R.feetWords(12) === '1\'-0"' && R.feetWords(0.5) === '0\'-1/2"' && R.feetWords(11.95) === '1\'-0"', 'feet and inches, to the quarter');
ok(R.inchesOf('6', '10 3/4') === 82.75 && R.inchesOf('', '7.5') === 7.5 && R.inchesOf('3', '') === 36 && R.inchesOf('2', '1/2') === 24.5 && R.inchesOf("6'", '3"') === 75, 'every usual way to type a distance is read');
ok([['', ''], ['a', '2'], ['1', 'x'], ['1', '1/0'], ['-2', '0']].every(([a, b]) => R.inchesOf(a, b) === null), 'a word, a minus or nothing is no distance');
for (let q = 0; q < 700; q += 7) { const b = R.boxesOf(q / 4); if (!near(R.inchesOf(b.feet, b.inches), q / 4, 0.011)) { ok(false, `boxes of ${q / 4}`); break; } }

ok(MAP.said.length >= 3 && MAP.said.every(({ at, dims }) => { const d = R.distances(at, MAP); return ['x', 'y'].every((k) => d[k].grid === dims[k].grid && d[k].side === dims[k].side && near(d[k].inches, dims[k].distance_in) && at2(d[k].foot, dims[k].foot_pt)); }),
  'the distances on the screen are the ones the server prints on the sheet');
const spots = [];
for (let i = 0; i < 60; i++) spots.push([20 + ((i * 137) % 900), 20 + ((i * 89) % 380)]);
ok([MAP, ZERO].every((m) => spots.every((p) => { const d = R.distances(p, m); return d && at2(R.placeAt(d, m), p); })), 'a place, its two distances, and back: the same place');
ok(spots.every((p) => { const d = R.distances(p, MAP); const to = R.placeAt({ ...d, x: { ...d.x, inches: d.x.inches + 6 } }, MAP); return near(Math.abs(to[0] - p[0]), 6 * MAP.ppi) && near(to[1], p[1]); }), 'one distance typed moves it only that way');
ok(R.distances([10, 10], { ...MAP, rulers: { kind: 'none' } }) === null && R.distances(null, MAP) === null, 'no lines or no place: no distance is made up');
ok(R.fromWords(R.distances([130, 340], ZERO).x, ZERO) === 'X: right of the zero point' && R.fromWords(R.distances([130, 340], ZERO).y, ZERO) === 'Y: up from the zero point' && R.fromWords(R.distances([130, 430], ZERO).y, ZERO) === 'Y: down from the zero point', 'the engineer\'s own zero point in words');

ok([[360, 260], [900, 520]].every(([w, h]) => R.ZOOMS.every((z) => spots.every((mid) => {
  const win = R.windowOf(MAP, z, mid, w, h);
  const [x, y] = R.inWindow(MAP, win, mid);
  return at2(R.placeOfTap(MAP, win, x, y), mid) && x >= -0.01 && y >= -0.01 && x <= w + 0.01 && y <= h + 0.01;
}))), 'a tap is the place it looks like, at every zoom, and the riser stays in the window');
ok(R.placeOfTap(ZERO, { left: 0, top: 0, k: 1 }, 0, 0) === null, 'a tap beside the plan is no place');
ok(at2(R.nudged([100, 100], MAP, 1, 0), [100 + MAP.ppi, 100]) && at2(R.nudged([0.1, 5], MAP, -12, 0), [0.1, 5]), 'an arrow is one real inch, and never off the plan');

const s = { trade: 'electric', at: [10.123, 20.456], moved: true, size: 4, count: 3, way: 'across', many: true, first: '2', last: '5', onlyHere: false };
ok(JSON.stringify(R.riserBody(s, MAP, '3')) === JSON.stringify({ trade: 'electric', what: null, size_in: 4, count: 3, way: 'across', at: [10.12, 20.46], shown: MAP.shown, first: '2', last: '5', only_here: false }), 'what is sent is what was picked');
ok(R.riserBody({ ...s, many: false, moved: false, seen: 't' }, MAP, '3').first === '3' && R.riserBody({ ...s, moved: false }, MAP, '3').at === null && R.riserBody({ ...s, seen: 't' }, MAP, '3').seen === 't', 'only this floor; a riser not moved sends no place; what was seen goes along');
ok(R.missingWords({ trade: 'electric' }) && !R.missingWords({ trade: 'electric', at: [1, 1] }) && R.missingWords({ trade: 'other', at: [1, 1], what: ' ' }), 'what is missing is said');
ok(/^r-[a-z0-9]+-[a-z0-9]+$/.test(R.newId(1767000000000, 0.42)) && /^[A-Za-z0-9-]{8,40}$/.test(R.newId(1767000000000, 0.42)), 'a riser has a name of its own the server takes');

const two = FIX.added.floors['2'];
ok(/not in this drawing/.test(R.electricTitle(FIX.ready.floors['2'].electric)) && /^1 electric riser put in by a person, not from a drawing$/.test(R.electricTitle(two.electric)), 'electric is said to be missing, or put in by a person');
ok(/lighting plan \(E-100\) but no drawing that shows the electric risers/.test(two.electric.text) || /lighting plan \(E-100\) but no drawing that shows the electric risers/.test(FIX.ready.floors['2'].electric.text), 'a lighting plan is not called "no electrical drawing"');
const line = R.riserLine(two.added[0]);
ok(/3 pipes of 4 inches, 3 holes, 6" round,/.test(line) && /Through the 1st floor to the roof/.test(line) && /Put in by Pat Smith/.test(line) && /right of 2/.test(line), 'an added riser in one plain line');
ok(R.riserLine({ ...two.added[0], size_in: null, count: 1, hole: 'to confirm' }).startsWith('size to confirm, hole to confirm'), 'no size: to confirm, never a number');
ok(R.startPlaces({ rooms: [{ text: 'A', at_pt: [1, 1], answer: null }, { text: 'B', at_pt: [2, 2], answer: 'no' }, { text: 'C', at_pt: [3, 3], answer: 'yes' }] }).map((r) => r.text).join() === 'C,A', 'an electric closet is a place to start at, unless somebody said no');

const src = read('src/components/SleeveRisers.jsx');
ok(/<SleeveRisers /.test(read('src/components/SleeveDrawing.jsx')) && src.indexOf('e.text') > 0, 'the sleeve screen shows it');
ok(!/fontSize:\s*(1[0-5]|[0-9])\b/.test(src), 'no word smaller than 16');

// The words Roy banned (the list is planTools.test.cjs's own), on this screen and in what the server says for it.
const BANNED = eval(read('src/utils/planTools.test.cjs').match(/const BANNED = (\/.*\/i);/)[1]);
const quoted = [src, read('src/utils/sleeveRisers.js'), read('src/utils/sleeveNear.js')].join('\n').replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$|\s\/\/ .*$/gm, '').match(/'(?:[^'\\\n]|\\.)*'|"[^"\n]*"|`[^`]*`|>[^<>{}]*[A-Za-z][^<>{}]*</g).filter((t) => /\s/.test(t));
const told = Object.values(FIX.added.floors).flatMap((f) => [f.electric.head, f.electric.text, ...f.added.flatMap((r) => [R.riserLine(r), ...r.confirm]), ...f.added_open.map((r) => r.why)]);
told.push(...MAP.near.areas.flatMap((a) => [a.what, a.from]), ...MAP.near.members.map((m) => m.what), ...MAP.near.marks.flatMap((m) => [m.name, m.trade]), ...MAP.near.not_checked);
const said = [...quoted, ...told].filter((t) => BANNED.test(t.replace(/'100%'/g, '')));
ok(quoted.length > 40 && told.length > 8 && said.length === 0, `no word Roy banned: ${said.slice(0, 3).join(' | ') || 'clean'}`);

console.log(`\nsleeveRisers.test: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
