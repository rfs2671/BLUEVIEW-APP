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
// The server's own sentence for a floor with two drawings on one sheet, as it is written there: it is only useful with its end.
{
  const py = require('fs').readFileSync(require('path').join(__dirname, '../../../backend/lib/plan_isolation.py'), 'utf8');
  const [, then] = py.match(/def drawn_twice\([^)]*then: str = "([^"]+)"/) || [];
  const [, said] = py.match(/return f"(two drawings of [^"]+)"/) || [];
  const says = (of, on) => String(said).replace('{of}', of).replace('{on}', on).replace('{then}', then);
  const reads = (s) => /^Two drawings of .*\bcounted twice\b/.test(s);
  const one = says('the 1st floor', 'this sheet').replace(/^t/, 'T');
  ok(reads(T.rowWhy({ why: `Not finished. 16 counted so far, not settled: ${one} (sheet A-101.00)` })), 'a floor with two drawings on one sheet: that some may be counted twice stands in the short reason');
  ok(reads(T.rowWhy({ why: `Not finished. 1,026 feet counted so far, not settled: ${one} (sheet A-101.00); Two walls are open. A-102 is unclear` })), '... with another reason after it');
  const many = says('each of floors 1, 3 to 5, 7 and 9 to 12', 'these sheets').replace(/^t/, 'T');
  ok(reads(T.rowWhy({ why: `Not finished. 16 counted so far, not settled: ${many} (sheets A-101.00, A-102.00, A-103.00 and A-104.00)` })), '... and for many floors on many sheets, cut short');
}
const rows = [1, 2, 3].map(() => ({ why: 'the plan is not clear' })).concat([{ why: 'its tag could not be read' }]);
const said = T.reasons(rows);
ok(said.said.join() === 'The plan is not clear.' && said.of(rows[0]) === '' && said.of(rows[3]) === 'Its tag could not be read.', 'the same reason under three rows is said once, over them; another stays with its row');
const g = T.byTrade([{ trade: 'Walls', qty: null, what: 'a' }, { trade: 'Doors', qty: 1, what: 'b' }, { trade: 'Walls', qty: 5, what: 'c' }]);
ok(g.map((x) => `${x.trade}:${x.rows.map((r) => r.what).join('')}`).join() === 'Walls:ca,Doors:b', 'by trade, the numbers first, no row lost');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
