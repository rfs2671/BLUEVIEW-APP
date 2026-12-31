// Run: node src/utils/lookedAt.test.cjs
// One answer for many places: Yes to all of them only when each picture was on the screen, and what nobody opened stays open.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const L = loadEsm('src/utils/lookedAt.js');
const S = loadEsm('src/utils/sleeveDrawing.js');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const q = { id: 'drops', shown: 'm1', choices: ['a', 'b', 'c', 'd'].map((id, i) => ({ id, n: i + 1 })),
  pages: [{ floor: '1st floor', sheet: 'P-1', n: [1, 2] }, { floor: '2nd floor', sheet: 'P-2', n: [3] }, { floor: '3rd floor', sheet: 'P-3', n: [4] }] };
const cards = S.pagesToLook(q, 'read-1');
let looked = {};
ok(!L.everyPlan(cards, looked) && L.nextToLook(cards, looked, 0) === 1 && L.lookedWords(cards, looked) === '0 of 3 looked at', 'nothing was looked at yet');
looked = L.withLooked(looked, cards.plans[0].key, cards.plans[0].picture);
looked = L.withLooked(looked, cards.plans[2].key, cards.plans[2].picture);
ok(L.nextToLook(cards, looked, 2) === 1 && L.nextToLook(cards, looked, 1) === -1 && !L.everyPlan(cards, looked), 'the next one nobody saw is found round the end; the one on the screen is not the next');
ok(L.lookedWords(cards, looked) === '2 of 3 looked at' && S.lookedChoices(q, cards.plans, looked).join() === 'a,b,d', 'what was on the screen, picture by picture');
looked = L.withLooked(looked, cards.plans[1].key, cards.plans[1].picture);
ok(L.everyPlan(cards, looked) && S.lookedChoices(q, cards.plans, looked).length === 4, 'all of them');
ok(!L.everyPlan(S.pagesToLook(q, 'read-2'), looked) && !L.everyPlan(S.pagesToLook({ ...q, shown: 'm2' }, 'read-1'), looked), 'after another reading, or when the question shows something else, each is looked at again');
ok(Object.keys(L.withLooked({ a: '1', b: '1' }, 'c', '1', 2)).join() === 'b,c', 'the oldest go first');
ok(S.leftOpen(0) === '' && /^ The place you did not open stays open/.test(S.leftOpen(1)) && /^ The 3 places you did not open stay open/.test(S.leftOpen(3)), 'the words for what nobody opened');
ok(S.answeredLine({ id: 'drops', text: 'Q?', value: ['a'], of: 4, open: 2 }) === 'Q? Not all: 1 of 4 goes through, 2 not looked at and still open.', 'the kept answer says how many are still open');
const screen = read('src/components/SleeveDrawing.jsx');
ok(/onShown=\{onShown \? \(uri\) => \{ if \(img\.page === page && uri === img\.uri\) onShown\(\); \}/.test(screen), 'a place counts when its picture is drawn, not when it was fetched ahead');
const P = loadEsm('src/utils/planTools.js');
const list = (more) => P.normalizeClash({ status: 'ready', items: [], ...more }).beingUpdated;
ok(list({ being_updated: 'Being taken over.' }) === 'Being taken over.' && list({}) === '', 'the list of problems says that an answer is still being taken over');
const tools = read('app/projects/[id]/plan-tools.jsx');
ok(/clash\.beingUpdated \? <StatusPill/.test(tools) && /summaryPart\.data\.being_updated \? <StatusPill/.test(tools) && /data\.read_again \? <StatusPill/.test(screen),
  'the problems and the quantities show it, and the sleeve screen says when the drawings are to be read again');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
