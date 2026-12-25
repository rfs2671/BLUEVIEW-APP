// Run: node src/utils/planEmptyList.test.cjs
// An empty problem list is never a clean bill: it says what was compared, and what was not.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/planTools.js');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const NOW = new Date('2026-12-16T12:00:00Z');
const NONE = 'No problems found in what the app could check';
const clash = (summary) => M.normalizeClash({ status: 'ready', items: [], summary });
const card = (c) => M.problemsCard({ load: 'ok', clash: c, set: 'post_co', now: NOW });

ok(card(clash({ compared: { frames: 4, pipes: 9 } })).badge === NONE, 'compared, nothing found');
ok(card(clash({ compared: { frames: 4, pipes: 9 } })).tone === 'info', 'never the green "good" colour');
ok(card(clash({})).badge === 'Not known what was compared' && card(clash({})).tone === 'warn', 'a list that does not say what it compared is not called empty of problems');
ok(card(clash({ compared: { frames: 4, pipes: 0 } })).badge === 'Nothing was compared: no plumbing plans were read', 'no pipes read');
ok(card(clash({ compared: { frames: 0, pipes: 9 } })).badge === 'Nothing was compared: no steel walls or braces were read', 'no walls read');
ok(card(clash({ compared: { frames: 0, pipes: 9 } })).tone === 'warn', 'nothing compared is a warning');
const gone = M.normalizeClash({ status: 'ready', items: [], floors: [{ status: 'not_checked' }, { status: 'not_checked' }] });
ok(/^Nothing was compared/.test(card(gone).badge), 'every floor not checked is nothing compared');
const said = 'Nothing was compared, so this is not a clean result. Plumbing: no plumbing sheet was found.';
ok(card(M.normalizeClash({ status: 'not_ready', reason: said })).badge === said, 'the server sentence is shown as written');
ok(/pipes on the plumbing plans with the steel walls and braces/.test((M.emptyClashLine || (() => ''))(clash({ compared: { frames: 4, pipes: 9 } }))), 'says what was compared');
const both = M.normalizeClash({ status: 'ready', items: [], summary: { compared: { frames: 0, pipes: 9 } }, comparisons: [{ track: 'post_co', done: ['pipes against concrete walls'] }] });
ok(card(both).badge === NONE && M.emptyClashLine(both, 'post_co') === 'Compared: pipes against concrete walls.', 'a building with no steel, compared with its concrete, is not called "nothing compared"');
ok(/does not mean the drawings are clear/.test((M.emptyClashLine || (() => ''))(clash({}))), 'unknown: says an empty list proves nothing');
const tools = read('app/projects/[id]/plan-tools.jsx');
ok(!/Nothing found for the/.test(tools) && /emptyClashLine/.test(tools) && /What was not checked/.test(tools), 'the panel shows the line and the limits, open');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
