// Run: node src/utils/takeoffPick.test.cjs
// "Only one trade or floor" on the Quantities page: what is asked of the server, and how a row reads. Nothing is counted on this side.
const { loadEsm } = require('./esmHarness.cjs');
const T = loadEsm('src/utils/takeoffPick.js');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const C = { jobs: ['framing', 'sheetrock', 'doors', 'tile'].map((key) => ({ key, label: key[0].toUpperCase() + key.slice(1) })),
  floors: ['1', '2', '3', '4', 'Roof'].map((key) => ({ key, label: key === 'Roof' ? 'Roof' : `Floor ${key}` })) };

ok(T.pickedFile('takeoff.xlsx', [], []) === 'takeoff.xlsx', 'nothing picked: the whole file');
ok(T.pickedFile('takeoff.pdf', ['sheetrock', 'doors'], ['2', 'Roof']) === 'takeoff.pdf?jobs=sheetrock,doors&floors=2,Roof', 'what was picked is in the address');
ok(T.pickedFile('takeoff.pdf', [], ['a b&c']) === 'takeoff.pdf?floors=a%20b%26c', 'a floor with odd letters stays one floor');
ok(T.flipped(C.floors, ['3'], '1').join() === '1,3' && T.flipped(C.floors, ['1', '3'], '3').join() === '1', 'a second tap takes it out; the building\'s own order is kept');
ok(T.pickedWords(C, ['sheetrock'], ['3']) === 'Sheetrock, Floor 3' && T.pickedWords(C, C.jobs.map((j) => j.key), []) === '4 trades', 'the file\'s name says what it holds, and stays short');
ok(T.amount({ qty: null, unit: 'each' }) === 'Not counted' && T.amount({ unit: 'LF' }) === 'Not counted', 'no number is never a zero');
ok(T.amount({ qty: 0, unit: 'each' }) === '0' && T.amount({ qty: 1234.56, unit: 'LF', at_least: true }) === 'At least 1,234.6 LF', 'a number as the server sent it, "at least" and all');
ok(T.amount({ qty: 177, unit: 'LF', so_far: true }) === '177 LF so far, not settled'
  && T.rowWhy({ why: 'Not finished. 177 feet counted so far, not settled: 3rd floor (a person said on Dec 21 that walls are missing or wrong)' }).startsWith('3rd floor (a person said'), 'walls a person said are missing or wrong are not "at least"');
ok(T.rowName({ what: 'Door A (at least)' }) === 'Door A', '"at least" is said once, at the number');
ok(T.rowWhy({ why: 'Not finished. At least 74 feet - two walls are open. A-101 is unclear' }) === 'Two walls are open.', 'one short sentence for the reason');
const rows = [1, 2, 3].map(() => ({ why: 'the plan is not clear' })).concat([{ why: 'its tag could not be read' }]);
const said = T.reasons(rows);
ok(said.said.join() === 'The plan is not clear.' && said.of(rows[0]) === '' && said.of(rows[3]) === 'Its tag could not be read.', 'the same reason under three rows is said once, over them; another stays with its row');
// a number that stands on the plans: calm, not among what is not finished
const LINE = 'Counted on the plans. The app found no second drawing that gives the number.';
const calm = ['W-1', 'W-2', 'W-3'].map((m) => ({ what: `Window ${m}`, qty: 4, unit: 'each', at_least: false, checked: true, on_plans: LINE, beside: '', why: `Window ${m}: counted` }));
const two = T.reasons(calm.slice(0, 2)), many = T.reasons([...calm, ...rows, { ...calm[0], beside: 'the size is not shown' }]);
ok(T.amount(calm[0]) === '4' && T.rowWhy(calm[0]) === LINE && two.plans === '' && two.of(calm[0]) === LINE, 'counted on the plans: the number without "at least", and its line whole');
ok(many.plans === LINE && many.said.join() === 'The plan is not clear.' && many.of(calm[1]) === 'Counted on the plans.', 'many of them: the line once over the list, apart from what is not finished');
ok(many.of({ ...calm[0], beside: 'the size is not shown' }) === 'The size is not shown. Counted on the plans.', 'what else is to be known of the row stays with it');
const g = T.byTrade([{ trade: 'Walls', qty: null, what: 'a' }, { trade: 'Doors', qty: 1, what: 'b' }, { trade: 'Walls', qty: 5, what: 'c' }]);
ok(g.map((x) => `${x.trade}:${x.rows.map((r) => r.what).join('')}`).join() === 'Walls:ca,Doors:b', 'by trade, the numbers first, no row lost');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
