// Run: node src/utils/planWords.test.cjs
// The one list of words for the plan tools: every screen that shows a number says it is beta,
// and nothing promises more than "the app read it", "a person checked it" or "not finished".
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
function section(label, fn) { try { fn(); } catch (e) { ok(false, `${label}: ${e.message}`); } }

const BETA = 'Beta. Check these numbers against the drawings before you order or build.';

section('the words', () => {
  const W = loadEsm('src/utils/planWords.js');
  ok(W.BETA_LINE === BETA, 'one beta line');
  ok(W.LABELS.read === 'Read from the drawings' && W.LABELS.notFinished === 'Not finished', 'read and not finished');
  ok(W.LABELS.checkedBy === 'Checked by {name}' && W.checkedBy(['Ann', 'Bo']) === 'Checked by Ann and Bo', 'checked by names the person');
});

section('the screen', () => {
  const tools = read('app/projects/[id]/plan-tools.jsx');
  ok((tools.match(/<BetaLine\b/g) || []).length === 3 && (tools.match(/<PanelBeta\b/g) || []).length === 2 && /return useIsDesktop\(\) \? null : <BetaLine \/>;/.test(tools),
    'the beta line is under the menu, and on a phone on the problem list and in the 3D panel too, where the menu is not on the screen');
  const line = read('src/components/BetaLine.jsx');
  ok(/BETA_LINE/.test(line) && /if \(!BETA_LINE\) return null/.test(line), 'emptying the constant removes it');
  ok(!/Beta\. Check these/.test(tools), 'the sentence is written in one place only');
});

section('the quantities card', () => {
  const M = loadEsm('src/utils/planTools.js');
  const NOW = new Date('2026-12-16T12:00:00Z');
  const rd = M.describePlanReading({ running: false, last_written_at: '2026-12-15T10:00:00Z', rows: 5, last_result: { result: 'completed' } });
  const card = (data) => M.quantitiesCard({ load: 'ok', reading: rd, now: NOW, takeoff: { load: 'ok', data } });
  ok(card({ checked: 3, not_checked: 0 }).badge === 'Ready: 3 items read from the drawings', 'what the app read is said as read, not as checked');
  ok(card({ checked: 3, not_checked: 0, checked_by_person: 1 }).badge === 'Ready: 2 items read from the drawings, 1 checked by a person', 'what a person confirmed is said apart');
  ok(card({ checked: 1, not_checked: 0, checked_by_person: 1 }).badge === 'Ready: 1 item checked by a person', 'all of it confirmed by a person');
  const none = card({ checked: 0, not_checked: 9 });
  ok(!/checked/i.test(none.badge), 'nothing read: nothing is called checked');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
