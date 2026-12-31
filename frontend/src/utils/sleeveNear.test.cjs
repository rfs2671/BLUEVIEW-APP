// Run: node src/utils/sleeveNear.test.cjs
// What a hole that is being placed stands in or near: the screen says what the server writes in the engineer's list, at every place; and the marks can be read.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const N = loadEsm('src/utils/sleeveNear.js');
const R = loadEsm('src/utils/sleeveRisers.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const MAP = JSON.parse(read('scripts/fixtures/sleeve_drawing.json')).map;
const HELD = MAP.held.map((h) => JSON.parse(h));
const at = (x, y) => [x * MAP.ppi, y * MAP.ppi];
const riser = (x, y, more) => ({ at: at(x, y), trade: 'electric', size: 4, count: 1, way: 'across', ...more });

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// the same places, sizes and trades the server was asked about
const HOW = { in: 0, cuts: 1, at: 2 };
const wrong = HELD.filter((h) => {
  const got = N.nearby({ at: h.at, trade: h.trade, size: h.size, count: 1, way: 'across' }, MAP).asks.map((a) => a.key).filter((k) => /^(elevator|stair|shaft|duct_shaft|electric_shaft|chute|opening|edge|around):/.test(k))
    .map((k) => k.replace(/^(\w+):.*:(\d)$/, '$1:$2'));
  const want = h.says.map(([of, how, kind]) => (of === 'area' ? `${kind}:${HOW[how]}` : `${of}:${how}`));
  return JSON.stringify(got.sort()) !== JSON.stringify(want.sort());
});
if (wrong.length) console.log(wrong.slice(0, 3));
const kinds = new Set(HELD.flatMap((h) => h.says.map((t) => t.join())));
ok(HELD.length > 800 && kinds.size >= 7 && !wrong.length, `the screen asks what the server writes, at ${HELD.length} places (${kinds.size} kinds of answer)`);

const lift = N.nearby(riser(505, 50), MAP);
ok(lift.asks[0].text === 'This is inside an elevator shaft. Is that right?' && lift.asks[0].from === 'ELEVATOR on A-102', 'inside an elevator shaft is asked in plain words, and where that is known from');
ok(N.nearby(riser(505, 50), { ...MAP, near: null }).asks.length === 0 && N.nearby({ ...riser(0, 0), at: null }, MAP).asks.length === 0, 'an answer of an older server, or no place yet: nothing is asked');
ok(/^This cuts into an elevator shaft\./.test(N.nearby(riser(542, 50), MAP).asks[0].text) && /^This is at the edge of an elevator shaft, nearer than the drawings can be read\./.test(N.nearby(riser(543.2, 50), MAP).asks[0].text), 'cutting it, and at its edge');
ok(/^This cuts into an elevator shaft\./.test(N.nearby(riser(555, 50, { count: 5 }), MAP).asks[0].text) && !N.nearby(riser(555, 50), MAP).asks.some((a) => /elevator/.test(a.text)), 'a row of pipes is held by all of its length');

const rows = MAP.near.marks.filter((m) => !m.ring && !m.id);
const beside = (m, gap) => ({ at: [m.at[0] + (m.r + 3 + gap) * MAP.ppi, m.at[1]], trade: 'electric', size: 4, count: 1, way: 'across' });
const by4 = MAP.near.hole.by_size['4'] / 2;
const alone = rows.find((m) => MAP.near.marks.every((o) => o === m || Math.hypot(o.at[0] - m.at[0], o.at[1] - m.at[1]) > 30 * MAP.ppi));
const said = (gap) => N.nearby({ ...beside(alone, 0), at: [alone.at[0] + (alone.r + by4 + gap) * MAP.ppi, alone.at[1]] }, MAP).notes.join(' ');
ok(said(0.5).includes(`0'-1/2" from ${alone.name}. At least 1 inch must be left between two holes.`) && said(-1).includes(`It overlaps ${alone.name}.`) && !said(1.5).includes(alone.name), 'the distance to a hole is said under 1 inch, and not above it');
const c = MAP.near.members.find((m) => m.near); const right = Math.max(...c.ring.map((p) => p[0])); const mid = (c.ring[0][1] + c.ring[2][1]) / 2;
const col = (gap) => N.nearby({ trade: 'electric', size: 4, count: 1, way: 'across', at: [right + (gap + by4) * MAP.ppi, mid] }, MAP);
ok(col(24).notes.some((n) => n.startsWith(`2'-0" from ${c.what}. A hole within 3'-0" of a concrete column`)) && !col(37).notes.some((n) => n.includes(c.what)) && col(-8).asks.some((a) => a.text === `This is in ${c.what}. Is that right?`), 'the distance to a concrete column is said within 3 feet, and a hole in one is asked');
const mine = MAP.near.marks.find((m) => m.id);
ok(mine && !N.nearby({ trade: 'electric', size: 4, count: 3, way: 'across', at: mine.at }, MAP, mine.id).notes.some((n) => n.includes(mine.no)) && N.nearby({ trade: 'electric', size: 4, count: 3, way: 'across', at: mine.at }, MAP).notes.some((n) => n.includes('overlaps')), 'a riser that is moved is not held against itself');

// the marks
const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
let bad = 0; let seen = 0; let none = 0;
for (const [w, h] of [[326, 422], [900, 520]]) {
  for (const z of R.ZOOMS.slice(1)) {
    for (const spot of [...MAP.near.marks.map((m) => m.at), at(300, 150)]) {
      const marks = N.marksIn(MAP, R.windowOf(MAP, z, spot, w, h), w, h);
      const labels = marks.filter((m) => m.label); seen += labels.length; none += marks.length - labels.length;
      if (labels.some((m, i) => labels.some((o, j) => j > i && over(m.label, o.label)) || marks.some((o) => o.x + o.w > m.label.x && o.x - o.w < m.label.x + m.label.w && o.y + o.h > m.label.y && o.y - o.h < m.label.y + m.label.h))) bad++;
      if (marks.some((m) => m.r < 8) || N.LETTER < 16) bad++;
    }
  }
}
ok(seen > 500 && !bad, `no number stands on another number or on a mark (${seen} numbers, ${none} had no room)`);
const row = N.marksIn(MAP, R.windowOf(MAP, 12, mine.at, 900, 520), 900, 520).find((m) => m.no === mine.no);
ok(row.ring && row.w > 2 * row.h && N.marksIn(MAP, R.windowOf(MAP, 12, alone.at, 900, 520), 900, 520).find((m) => m.no === alone.no).ring === null, 'a row of pipes is drawn as long as it is');
ok(N.marksIn(MAP, R.windowOf(MAP, 1, null, 326, 422), 326, 422, { numbers: false }).every((m) => !m.label), 'the whole plan has the marks and no numbers');
const legend = N.legendOf(MAP);
ok(legend.length >= 4 && new Set(legend.map((l) => l.word)).size === legend.length && MAP.near.marks.every((m) => legend.some((l) => l.colour === m.colour)), 'every colour has its word');

const src = read('src/components/SleeveRisers.jsx');
ok(/Yes, keep it here/.test(src) && /open\.length \? 'Answer the question/.test(src) && /not_checked/.test(src), 'it can be kept, it is not saved before the answer, and what was not checked is said');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
