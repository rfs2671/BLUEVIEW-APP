// Run: node src/utils/usuallyFine.test.cjs
// What people always said is fine stands in one closed line at the end: no place is lost, no count changes, and what is open stays where it is.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const U = loadEsm('src/utils/usuallyFine.js');
const T = loadEsm('src/utils/planTools.js');
const A = loadEsm('src/utils/problemAnswers.js');
const SCREEN = fs.readFileSync(path.join(__dirname, '..', '..', 'app/projects/[id]/plan-tools.jsx'), 'utf8');
let pass = 0, fail = 0;
const ok = (cond, label) => { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } };
const eq = (a, b, label) => ok(JSON.stringify(a) === JSON.stringify(b), `${label}${JSON.stringify(a) === JSON.stringify(b) ? '' : ` (got ${JSON.stringify(a)})`}`);

const place = (id, status = 'within_tolerance', more = {}) => ({ id, status, track: 'filed', title: `Place ${id}`, place: `Sheet P-1, ${id}.`, shown: `s-${id}`, crop: { page_id: 'x', box: [0, 0, 9, 9], marks: [] }, ...more });
const JOBS = 'Not asked one by one: people on your jobs always said these are fine.';
const G = (ids, more = {}) => ({ one: 'pipe drawn beside concrete', many: 'pipes drawn beside concrete', line: JOBS, ids, ...more });
const body = (usual) => ({ status: 'ready', items: [place('e', 'flag'), { ...place('line'), title: '3 places', places: [place('a'), place('b'), place('c')] }, place('d')], usual });
const list = (usual) => T.normalizeClash(body(usual));
const ids = (items) => T.everyPlace(items).map((i) => i.id).sort().join('');

const C = list([G(['a', 'b', 'd'])]);
const r = U.apartUsual(C.items, C.usual, null);
eq(r.line.title, 'Usually fine: 3 pipes drawn beside concrete', 'the line says how many and what');
eq([r.line.place, r.line.id, r.line.places.map((p) => p.id)], [JOBS, U.USUAL_LINE, ['a', 'b', 'd']], 'and why, and holds the places');
ok(ids([...r.items, r.line]) === 'abcde', 'every place is still on the screen, once');
eq(A.tally(C, 'filed', {}), A.tally(list(undefined), 'filed', {}), 'the counts are the same with it and without it');
const c = r.items.find((i) => i.id === 'line');
ok(c.places.length === 1 && c.of === undefined && /^2 of these are at the end of the list/.test(c.above), 'a line that lost two says where they are, not that they are answered');
eq(U.usualWords(r.line), '3 of them are at the end of the list, under \u201cUsually fine\u201d.', 'the top of the list says so');

const kept = U.apartUsual(C.items, C.usual, 'a');
ok(kept.items.find((i) => i.id === 'line').places.some((p) => p.id === 'a') && kept.line.places.length === 2, 'the place a person is looking at does not move');
const two = U.apartUsual(C.items, list([G(['a', 'b']), G(['d'], { one: 'hole drawn right at concrete', many: 'holes drawn right at concrete' })]).usual, null);
eq(two.line.title, 'Usually fine: 2 pipes drawn beside concrete and 1 hole drawn right at concrete', 'two sorts are still one line');
const one = U.apartUsual(C.items, list([G(['d'])]).usual, null);
ok(one.line.id === 'd' && one.line.usual && one.line.above === `Usually fine. ${JOBS}` && !one.line.places.length && /^1 of them is at the end/.test(U.usualWords(one.line)), 'one alone is a line like any other that says why it is down there');
for (const none of [undefined, null, [], 'x', [{ ids: ['a'] }], [G(['gone'])]]) {
  const k = list(none);
  const got = U.apartUsual(k.items, k.usual, null);
  ok(got.line === null && got.items === k.items && U.usualWords(got.line) === '', `nothing usual, nothing moves (${JSON.stringify(none)})`);
}
const left = U.apartUsual(A.openItems(C.items, { a: { answer: 'real_problem' } }), C.usual, null);
ok(left.line.places.length === 2 && !left.items.some((i) => i.id === 'a'), 'an answered one is under "Answered", not in the line');

ok(/\{row\(usualLine\)\}/.test(SCREEN) && SCREEN.indexOf('{row(usualLine)}') > SCREEN.indexOf('Check on site: areas the app could not name'), 'it is the last line of the open list');
ok(/const order = \[(?!.*usualLine)/.test(SCREEN) && /const apart = openOrder\(usualLine/.test(SCREEN), 'it never opens by itself');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
