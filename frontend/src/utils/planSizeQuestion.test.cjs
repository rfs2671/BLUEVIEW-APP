// Run: node src/utils/planSizeQuestion.test.cjs
// "Which size will you order?": the answers in rows, the suggested one named in words, and the screen wired to them.
// (Backend: backend/lib/plan_size_questions.py.)
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/planSizeQuestion.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const q = JSON.parse(read('scripts/fixtures/plan_tools.json')).size_question;
const rows = M.sizeRows(q);
ok(JSON.stringify(rows.map((r) => r.map((c) => c.value))) === JSON.stringify([['schedule', 'plan'], ['frame', 'architect'], ['not_sure']]), 'the sizes side by side first, "Not sure" alone at the end');
ok(rows[0][0].note === "Suggested: the schedule's size" && rows[0][1].note === "the plan's size", 'only the schedule\'s size is suggested, in words');
ok(rows[0].every((c) => c.size) && rows.slice(1).flat().every((c) => !c.size && !c.note), 'the sizes are the big buttons');
const three = { ...q, choices: [...q.choices.slice(0, 2), { value: 'plan1', text: '30"', small: "the plan's size" }, ...q.choices.slice(2)] };
ok(M.sizeRows(three).flat().length === 6 && M.sizeRows(three)[1].length === 1, 'a third printed size has its own button');
ok(M.sizeWords(q, 'schedule') === '3\'-2"' && M.sizeWords(q, 'architect') === 'Ask the architect' && M.sizeWords(q, null) === '', 'the words of the tapped button');
const next = M.withPicked([{ a: 1 }, q], 1, 'plan');
ok(next[1].picked === 'plan' && !('picked' in next[0]) && q.picked === null, 'the tapped button is kept on its question only');
ok(!M.isSizeQuestion({ kind: 'spot' }) && !M.isSizeQuestion(null) && M.sizeRows({ kind: 'spot' }).length === 0, 'no other question is one');
const screen = read('app/projects/[id]/plan-questions.jsx');
ok(/isSizeQuestion\(q\) \? \(/.test(screen) && /sizeRows\(q\)\.map/.test(screen) && /withPicked\(next, index, picked\)/.test(screen), 'the screen draws the rows and keeps the tap');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
